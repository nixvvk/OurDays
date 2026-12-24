"""One computer connects with a code and then sends for one person (docs/plans/preview-6-people-contract.md, section 2).

A code of 12 digits cannot hold the fingerprint of the album's certificate. So the app and the album each prove that they
know the code and mean the same certificate. A computer in between learns neither the code nor the key.

The key of a connection has no use yet: no other route asks for it.
"""
import hashlib
import hmac
import json
import re
import secrets
import time
from contextlib import closing

APPS = {'mac', 'windows', 'phone'}
FIELDS = {'albumId', 'generation', 'keyHash', 'proof', 'app'}
WRONG, PAUSE = 5, 15 * 60


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS import_connection(id TEXT PRIMARY KEY,member TEXT NOT NULL,key TEXT NOT NULL UNIQUE,
                  app TEXT NOT NULL,fingerprint TEXT NOT NULL,generation INTEGER NOT NULL,created REAL NOT NULL,used REAL)""")


def there(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_connection'").fetchone()


def proof(secret, *parts):
    """`secret`: 64 hex digits, as import_codes.secret returns them."""
    return hmac.new(bytes.fromhex(secret), '\n'.join(parts).encode(), hashlib.sha256).hexdigest()


def app_proof(secret, key_hash):
    return proof(secret, 'app', key_hash)


def album_proof(secret, key_hash, connection, member):
    return proof(secret, 'album', key_hash, connection, member)


class Tries:
    """Five wrong codes stop everybody for a while, like the administrator's sign-in."""

    def __init__(self):
        self.wrong = []

    def open(self):
        now = time.monotonic()
        self.wrong = [at for at in self.wrong if now - at < PAUSE]
        return len(self.wrong) < WRONG

    def failed(self):
        self.wrong.append(time.monotonic())


def checked(body):
    digits = lambda name: isinstance(body[name], str) and re.fullmatch('[0-9a-f]{64}', body[name])
    if not (isinstance(body, dict) and set(body) == FIELDS and isinstance(body['albumId'], str)
            and type(body['generation']) is int and digits('keyHash') and digits('proof')
            and isinstance(body['app'], str) and body['app'] in APPS):
        raise ValueError('Invalid request')
    return body


def connect(codes, body):
    """(status, answer). All that can be wrong with a code gets the same answer."""
    body = checked(body)
    refused = 403, {'code': 'code', 'error': 'This code is not valid. Ask for a new one'}
    with codes.port.lock:           # also guards the tries, and the port stays open for the new connection
        with codes.store.lock, closing(codes.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if codes.scope(db) != (body['albumId'], body['generation']):
                return 409, {'refresh': True}
            if not codes.tries.open():
                return 429, {'error': 'Too many wrong codes. Try again in 15 minutes'}
            codes.running(db)       # removes what has ended
            tables(db)
            found = None
            for member, secret, connection in db.execute('SELECT member,secret,connection FROM import_code').fetchall() if codes.there(db) else ():
                if hmac.compare_digest(app_proof(secret, body['keyHash']), body['proof']):
                    found = member, secret, connection
            if not found:
                codes.tries.failed()
                return refused
            member, secret, connection = found
            row = db.execute('SELECT id FROM import_connection WHERE key=?', (body['keyHash'],)).fetchone()
            if connection or row:   # a used code answers again only for the same key, after a lost answer
                if not connection or not row or row[0] != connection:
                    codes.tries.failed()
                    return refused
                status = 200
            else:
                status, connection, now = 201, secrets.token_hex(16), time.time()
                db.execute('INSERT INTO import_connection VALUES(?,?,?,?,?,?,?,NULL)',
                           (connection, member, body['keyHash'], body['app'], codes.port.fingerprint, body['generation'], now))
                db.execute('UPDATE import_code SET connection=? WHERE member=?', (connection, member))
    if status == 201:
        codes.admin.log('import-connect', member, kind=body['app'])
    return status, {'connection': connection, 'member': member, 'proof': album_proof(secret, body['keyHash'], connection, member)}


def clean(db, people, lost):
    """Remove the connections of people who left the album's list, and those made for another certificate: their apps refuse
    this album. Returns how many are left."""
    if not there(db):
        return 0
    gone = [(i,) for i, member, mark in db.execute('SELECT id,member,fingerprint FROM import_connection') if member not in people or lost(mark)]
    if gone:
        db.executemany('DELETE FROM import_connection WHERE id=?', gone)
    return db.execute('SELECT count(*) FROM import_connection').fetchone()[0]


def view(db, generation, moment):
    """{member: connections}. After a restore they wait: one of them may have been disconnected after the backup."""
    found = {}
    if there(db):
        for i, member, app, scope, created, used in db.execute(
                'SELECT id,member,app,generation,created,used FROM import_connection ORDER BY created,id'):
            found.setdefault(member, []).append({'id': i, 'app': app, 'created': moment(created), 'used': used and moment(used),
                                                 'state': 'active' if scope == generation else 'waiting'})
    return found


def disconnect(codes, ident):
    with codes.store.lock, closing(codes.store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        row = there(db) and isinstance(ident, str) and db.execute('SELECT member,app FROM import_connection WHERE id=?', (ident,)).fetchone()
        if row:
            db.execute('DELETE FROM import_connection WHERE id=?', (ident,))
            db.execute('DELETE FROM import_code WHERE connection=?', (ident,))
    if row:
        codes.admin.log('import-disconnect', row[0], kind=row[1])
    codes.port.settle()
    return {'ok': True}


def confirm(codes, idents):
    if not isinstance(idents, list) or not 0 < len(idents) <= 200 or not all(isinstance(i, str) for i in idents):
        raise ValueError('Invalid request')
    with codes.store.lock, closing(codes.store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        generation, done = codes.scope(db)[1], []
        for ident in dict.fromkeys(idents) if there(db) else ():
            row = db.execute('SELECT member,app FROM import_connection WHERE id=? AND generation!=?', (ident, generation)).fetchone()
            if row:
                db.execute('UPDATE import_connection SET generation=? WHERE id=?', (generation, ident))
                done.append(row)
    for member, app in done:
        codes.admin.log('import-confirm', member, kind=app)
    return {'ok': True}
