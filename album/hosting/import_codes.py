"""Codes for the import apps: an administrator makes one for a person, and one computer then sends for this person
(docs/plans/preview-6-people-contract.md, sections 2 and 5). So far the album only makes and ends codes. No app can use
one yet, and GET /api/import/info does not offer it.

The code itself is shown once and not kept. The album keeps the secret that both sides make from it. It holds the
fingerprint of the encrypted port, so it is worth nothing for another certificate.
"""
import datetime
import hashlib
import json
import secrets
import time
from contextlib import closing

LIFE = 7 * 24 * 3600
ROUNDS = 600_000
ROUTE = '/api/admin/import/people'
REASONS = {
    'compose': 'Docker does not open the port for the apps. Add its line to compose.yaml and start the album again',
    'port': 'The album cannot open its port for the apps. Another program may use it',
    'certificate': 'The album cannot make or read its certificate for the apps. Check the free space and the album folder',
}


def secret(code, album, fingerprint):
    """`fingerprint`: SHA-256 of the certificate in lower-case hex digits. Empty when the album itself answers over HTTPS or
    on this computer only."""
    salt = '\n'.join(('ourdays-connect-1', album, fingerprint))
    return hashlib.pbkdf2_hmac('sha256', code.encode(), salt.encode(), ROUNDS).hex()


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS import_code(member TEXT PRIMARY KEY,secret TEXT NOT NULL,
                  fingerprint TEXT NOT NULL,generation INTEGER NOT NULL,created REAL NOT NULL,ends REAL NOT NULL)""")


def forget_in(copy):
    """A backup carries no codes."""
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_code'").fetchone():
        copy.execute('DELETE FROM import_code')


def moment(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class Codes:
    def __init__(self, admin, port):
        self.admin, self.store, self.port = admin, admin.store, port

    def people(self, db):
        return [m['id'] for m in self.store.site_settings(db)['members'] if m.get('kind') != 'pet']

    def scope(self, db):
        found = dict(db.execute("SELECT key,value FROM settings WHERE key IN ('albumId','generation')"))
        return json.loads(found['albumId']), json.loads(found.get('generation', '0'))

    def running(self, db):
        """{member: end} of the codes that still count. The others are removed: too old, from before a restore, for
        somebody who is no longer in the album's list, or made for another certificate."""
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_code'").fetchone():
            return {}
        now, people, (_, generation) = time.time(), self.people(db), self.scope(db)
        port, found, gone = self.port, {}, []
        for member, mark, scope, created, ends in db.execute('SELECT member,fingerprint,generation,created,ends FROM import_code'):
            lost = mark != port.fingerprint if port.fingerprint or not port.needed else False
            # A clock that was set back must not make a code longer.
            if not lost and member in people and scope == generation and created - 300 <= now < ends <= created + LIFE + 1:
                found[member] = ends
            else:
                gone.append((member,))
        if gone:
            db.executemany('DELETE FROM import_code WHERE member=?', gone)
        return found

    def waiting(self):
        with self.store.lock, closing(self.store.connect()) as db, db:
            return self.running(db)

    def view(self):
        with self.store.lock, closing(self.store.connect()) as db, db:
            codes = self.running(db)
            people = [{'member': m, 'code': {'until': moment(codes[m])} if m in codes else None} for m in self.people(db)]
        problem = 'compose' if self.port.needed and self.port.missing else self.port.problem
        return {'people': people, **({'problem': problem, 'error': REASONS[problem]} if problem else {})}

    def make(self, member):
        with self.port.lock:        # the port must not close between its opening and the new code
            with closing(self.store.connect()) as db:
                if not isinstance(member, str) or member not in self.people(db):
                    raise LookupError('This person is not in the album’s list')
            if not self.port.open():
                return None
            code = f'{secrets.randbelow(10**12):012}'
            fingerprint = self.port.fingerprint
            with closing(self.store.connect()) as db:
                value = secret(code, self.scope(db)[0], fingerprint)
            with self.store.lock, closing(self.store.connect()) as db, db:
                db.execute('BEGIN IMMEDIATE')
                tables(db)
                generation, start = self.scope(db)[1], time.time()
                db.execute('INSERT OR REPLACE INTO import_code VALUES(?,?,?,?,?,?)',
                           (member, value, fingerprint, generation, start, start + LIFE))
            self.admin.log('import-code', member)
            return {'code': code, 'until': moment(start + LIFE)}

    def cancel(self, member):
        with self.store.lock, closing(self.store.connect()) as db, db:
            ended = isinstance(member, str) and member in self.running(db)
            if ended:
                db.execute('DELETE FROM import_code WHERE member=?', (member,))
        if ended:
            self.admin.log('import-code-cancel', member)
        self.port.settle()
        return {'ok': True}

    def request(self, method, path, payload):
        """(status, answer) for a signed-in administrator."""
        what = path[len(ROUTE):]
        if method == 'GET' and not what:
            return 200, self.view()
        if method == 'POST' and what in ('/code', '/code/cancel'):
            if set(payload) != {'member'}:
                raise ValueError('Invalid request')
            if what == '/code/cancel':
                return 200, self.cancel(payload['member'])
            made = self.make(payload['member'])
            if made:
                return 200, made
            return 409, {'problem': self.port.problem, 'error': REASONS[self.port.problem]}
        return 404, {'error': 'Not found'}
