"""One computer connects with a code and then sends for one person (docs/plans/preview-6-people-contract.md, section 2).

A code of 12 digits cannot hold the fingerprint of the album's certificate. So the app and the album each prove that they
know the code and mean the same certificate. A computer in between learns neither the code nor the key.

Afterwards the key goes with every call of the app (section 3). It says for whom the photos are, and gives no other right.
"""
import hashlib
import hmac
import json
import re
import secrets
import time
import unicodedata
from contextlib import closing

APPS = {'mac', 'windows', 'phone'}
FIELDS = {'albumId', 'generation', 'keyHash', 'proof', 'app', 'name'}
NAME = 60           # characters as Unicode counts them (code points)
WRONG, PAUSE = 5, 15 * 60
USED = 600         # seconds: `used` is for people, so it is not written with every photo


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS import_connection(id TEXT PRIMARY KEY,member TEXT NOT NULL,key TEXT NOT NULL UNIQUE,
                  app TEXT NOT NULL,name TEXT NOT NULL,fingerprint TEXT NOT NULL,generation INTEGER NOT NULL,
                  created REAL NOT NULL,used REAL)""")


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


def named(text):
    """True for a computer's name that the page can show in one line: no control characters, no line ends, and nothing that turns
    the direction of the text around it. An empty name is fine."""
    return isinstance(text, str) and len(text) <= NAME and not any(
        unicodedata.category(c) in ('Cc', 'Cs', 'Zl', 'Zp') or '\u202a' <= c <= '\u202e' or '\u2066' <= c <= '\u2069' for c in text)


def checked(body):
    digits = lambda name: isinstance(body[name], str) and re.fullmatch('[0-9a-f]{64}', body[name])
    if not (isinstance(body, dict) and set(body) == FIELDS and isinstance(body['albumId'], str)
            and type(body['generation']) is int and digits('keyHash') and digits('proof')
            and isinstance(body['app'], str) and body['app'] in APPS and named(body['name'])):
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
                # The same computer with its new code: its old line in the list has done its work.
                old = db.execute("SELECT id,fingerprint FROM import_connection WHERE member=? AND app=? AND name=? AND name!=''",
                                 (member, body['app'], body['name'])).fetchall()
                db.executemany('DELETE FROM import_connection WHERE id=?', [(i,) for i, mark in old if codes.lost(mark)])
                db.execute('INSERT INTO import_connection VALUES(?,?,?,?,?,?,?,?,NULL)',
                           (connection, member, body['keyHash'], body['app'], body['name'], codes.port.fingerprint, body['generation'], now))
                db.execute('UPDATE import_code SET connection=? WHERE member=?', (connection, member))
    if status == 201:
        codes.admin.log('import-connect', member, kind=body['app'])
    return status, {'connection': connection, 'member': member, 'proof': album_proof(secret, body['keyHash'], connection, member)}


def sender(codes, key):
    """(connection, None), or (None, why not): `key` when nobody may send with it any more, `waiting` after a restore."""
    digest = hashlib.sha256(key.encode()).hexdigest()
    with closing(codes.store.connect()) as db:
        row = there(db) and db.execute('SELECT id,member,fingerprint,generation,used FROM import_connection WHERE key=?', (digest,)).fetchone()
        if not row or codes.lost(row[2]) or row[1] not in codes.people(db):
            return None, 'key'
        if row[3] != codes.scope(db)[1]:
            return None, 'waiting'
    now = time.time()
    if not row[4] or abs(now - row[4]) >= USED:
        with codes.store.lock, closing(codes.store.connect()) as db, db:
            db.execute('UPDATE import_connection SET used=? WHERE id=?', (now, row[0]))
    return {'id': row[0], 'member': row[1]}, None


def clean(db, people, lost):
    """Remove the connections of people who left the album's list. Returns how many of the others can still reach the album.
    Those made for another certificate cannot: their apps refuse this album. They stay in the list until their new code."""
    if not there(db):
        return 0
    rows = db.execute('SELECT id,member,fingerprint FROM import_connection').fetchall()
    gone = [(i,) for i, member, _ in rows if member not in people]
    if gone:
        db.executemany('DELETE FROM import_connection WHERE id=?', gone)
    return sum(member in people and not lost(mark) for _, member, mark in rows)


def merge(db, old, new):
    """Two people of the list were one: the computers go to the one who stays. An unused code ends."""
    if there(db):
        db.execute('UPDATE import_connection SET member=? WHERE member=?', (new, old))


def view(db, generation, lost, moment):
    """{member: connections}. `renew`: made for another certificate, so it needs a new code. `waiting`: after a restore, because
    it may have been disconnected after the backup."""
    found = {}
    if there(db):
        for i, member, app, name, mark, scope, created, used in db.execute(
                'SELECT id,member,app,name,fingerprint,generation,created,used FROM import_connection ORDER BY created,id'):
            found.setdefault(member, []).append({'id': i, 'app': app, 'name': name, 'created': moment(created), 'used': used and moment(used),
                                                 'state': 'renew' if lost(mark) else 'active' if scope == generation else 'waiting'})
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
