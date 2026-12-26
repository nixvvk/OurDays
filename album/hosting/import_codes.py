"""Codes for the import apps: an administrator makes one for a person, and one computer then sends for this person
(docs/plans/preview-6-people-contract.md, sections 2 and 5; import_connect.py takes the code). GET /api/import/info does not
offer it to the apps yet.

The code itself is shown once and not kept. The album keeps the secret that both sides make from it. It holds the
fingerprint of the encrypted port, so it is worth nothing for another certificate.
"""
import datetime
import hashlib
import json
import secrets
import time
from contextlib import closing

if __package__:
    from . import import_connect, import_history
    from .shared_edits import person_key
else:
    import import_connect, import_history
    from shared_edits import person_key

LIFE = 7 * 24 * 3600
ROUNDS = 600_000
ROUTE = '/api/admin/import/people'
OFFERED = True      # True when the key of a connection opens the import routes, and `info` says `people` to the apps
REASONS = {
    'compose': 'Docker does not open the port for the apps. Add both OURDAYS_APPS_PORT lines (under environment: and ports:) to compose.yaml and start the album again',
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
                  fingerprint TEXT NOT NULL,generation INTEGER NOT NULL,created REAL NOT NULL,ends REAL NOT NULL,
                  connection TEXT)""")


def forget_in(copy):
    """A backup carries no codes."""
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_code'").fetchone():
        copy.execute('DELETE FROM import_code')


def moment(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')


class Codes:
    def __init__(self, admin, port):
        self.admin, self.store, self.port, self.tries = admin, admin.store, port, import_connect.Tries()

    def videos(self):
        return getattr(getattr(self.port.album, 'uploads', None), 'videos', None)

    @staticmethod
    def there(db):
        return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_code'").fetchone()

    def lost(self, mark):
        """True for something made for another certificate than the album has now."""
        return mark != self.port.fingerprint if self.port.fingerprint or not self.port.needed else False

    def people(self, db):
        return [m['id'] for m in self.store.site_settings(db)['members'] if m.get('kind') != 'pet']

    def scope(self, db):
        found = dict(db.execute("SELECT key,value FROM settings WHERE key IN ('albumId','generation')"))
        return json.loads(found['albumId']), json.loads(found.get('generation', '0'))

    def running(self, db):
        """{member: end} of the codes that still wait for a computer. Those that no longer count are removed: too old, from before a restore, for
        somebody who is no longer in the album's list, or made for another certificate."""
        if not self.there(db):
            return {}
        now, people, (_, generation) = time.time(), self.people(db), self.scope(db)
        found, gone = {}, []
        for member, mark, scope, created, ends, connection in db.execute(
                'SELECT member,fingerprint,generation,created,ends,connection FROM import_code'):
            # A clock that was set back must not make a code longer.
            if not self.lost(mark) and member in people and scope == generation and created - 300 <= now < ends <= created + LIFE + 1:
                if not connection:      # a used one stays for an app that missed the answer
                    found[member] = ends
            else:
                gone.append((member,))
        if gone:
            db.executemany('DELETE FROM import_code WHERE member=?', gone)
        return found

    def waiting(self):
        with self.store.lock, closing(self.store.connect()) as db, db:
            return self.running(db)

    def needed(self):
        """True while the encrypted port has a purpose: a code waits, or a computer is connected."""
        with self.store.lock, closing(self.store.connect()) as db, db:
            codes = self.running(db)
            import_history.clean(db, self.people(db))
            return import_connect.clean(db, self.people(db), self.lost) > 0 or bool(codes)

    def view(self):
        with self.store.lock, closing(self.store.connect()) as db, db:
            codes, listed = self.running(db), self.people(db)
            import_connect.clean(db, listed, self.lost)
            computers = import_connect.view(db, self.scope(db)[1], self.lost, moment)
            people = [{'member': m, 'code': {'until': moment(codes[m])} if m in codes else None, 'connections': computers.get(m, []),
                       'libraries': import_history.read(self, m, db)} for m in listed]
            unnamed = import_history.unnamed(db)
        problem = 'compose' if self.port.needed and self.port.missing else self.port.problem
        return {'offered': OFFERED, 'people': people, 'unnamed': unnamed, **({'problem': problem, 'error': REASONS[problem]} if problem else {})}

    def family(self, before):
        """The album's list was saved. Whoever left it loses computers, codes and days at once, so that nothing comes back
        with a person of the same code. When the names of somebody who left all went to one other person, the two were one."""
        with self.store.lock, closing(self.store.connect()) as db, db:
            now = [m for m in self.store.site_settings(db)['members'] if m.get('kind') != 'pet']
            names = {m['id']: {person_key(a) for a in m['aliases']} for m in now}
            for old in before:
                if old.get('kind') != 'pet' and old['id'] not in names:
                    given = {person_key(a) for a in old['aliases']}
                    into = [i for i, has in names.items() if given and given <= has]
                    if len(into) == 1:
                        import_connect.merge(db, old['id'], into[0])
                        import_history.merge(db, old['id'], into[0])
        self.waiting()
        self.port.settle()
        self.needed()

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
                db.execute('INSERT OR REPLACE INTO import_code VALUES(?,?,?,?,?,?,NULL)',
                           (member, value, fingerprint, generation, start, start + LIFE))
            self.admin.log('import-code', member)
            answer = {'code': code, 'until': moment(start + LIFE)}
            if self.port.needed and self.port.port:
                answer['port'] = self.port.port
            return answer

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
        for name, field, action in (('/disconnect', 'connection', import_connect.disconnect), ('/confirm', 'connections', import_connect.confirm)):
            if method == 'POST' and what == name:
                if set(payload) != {field}:
                    raise ValueError('Invalid request')
                return 200, action(self, payload[field])
        return 404, {'error': 'Not found'}
