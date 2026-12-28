"""The one-time code that lets the person who started a new album make its first administrator in the browser.

Anyone at home can open a new album first, so the page alone must not hand it out. The code is shown only where the
album was started: in the terminal or in the container log. The album keeps a hash of it, in memory; a restart makes
a new one. Once an album had an administrator it never makes a code again, also when all of them are removed later.
"""
import contextlib
import hashlib
import hmac
import re
import secrets
import threading
import time

TRIES = 10
MARK = 'setup.finished'


def digest(code):
    """Digits only, so spaces do not matter and no keyboard layout gets in the way."""
    return hashlib.sha256(re.sub('[^0-9]', '', code if isinstance(code, str) else '').encode()).digest()


def finished(db):
    """An album from before this mark shows in its log that somebody signed in."""
    return bool(db.execute('SELECT 1 FROM admins LIMIT 1').fetchone()
                or db.execute('SELECT 1 FROM settings WHERE key=?', (MARK,)).fetchone()
                or db.execute("SELECT 1 FROM admin_log WHERE action IN ('login','admin-added') LIMIT 1").fetchone())


class SetupCode:
    def __init__(self, admin, now):
        self.admin = admin
        self.now = now
        self.lock = threading.Lock()
        self.hash = None
        self.wrong = 0

    def finish(self, db, happened=True):
        """Remember, in the caller's transaction, that this album has had an administrator."""
        if happened:
            db.execute("INSERT OR IGNORE INTO settings VALUES(?,'true',?)", (MARK, self.now()))

    def make(self):
        """A new code to show to the person at the terminal, or None when this album needs none."""
        self.hash = None
        if self.admin.accounts.hashes() or self.over():
            return None
        code = f'{secrets.randbelow(10 ** 8):08d}'
        with self.lock:
            self.hash, self.wrong = digest(code), 0
        return code[:4] + ' ' + code[4:]

    def over(self):
        with contextlib.closing(self.admin.store.connect()) as db:
            return finished(db)

    def open(self):
        """Another process can add an administrator while the album runs, so the database is asked each time."""
        return self.hash is not None and not self.over()

    def sign_up(self, handler, payload):
        """The answer to POST /api/admin/setup: a session for the new first administrator."""
        scheme = 'https://' if handler.secure_request() else 'http://'
        if handler.headers.get_all('Origin') != [scheme + handler.headers.get('Host', '')]:
            raise PermissionError('Invalid request origin')
        name = self.use(payload.get('code'), payload.get('name'), payload.get('password'))
        self.admin.actor.name = name
        self.admin.log('admin-added', name)
        return self.admin.accounts.open_session(name)

    def use(self, code, name, password):
        """Make the first administrator and return the name. A wrong name or password does not use the code up."""
        gone = 'There is no setup code to use. Sign in, or start the album again for a new code.'
        if not self.open():
            raise LookupError(gone)
        with self.lock:
            if self.hash is None:
                raise LookupError(gone)
            right = hmac.compare_digest(digest(code), self.hash)
            if not right:
                self.wrong += 1
                if self.wrong >= TRIES:
                    self.hash = None
            cancelled = self.hash is None
        if not right:
            time.sleep(1)
            raise PermissionError('Too many wrong tries: this setup code is cancelled. Start the album again for a new one.'
                                  if cancelled else 'Wrong setup code. It is shown where the album was started.')
        name = self.admin.accounts.account_name(name)
        stored = self.admin.accounts.new_password(password)
        with self.admin.store.lock, contextlib.closing(self.admin.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if finished(db):
                raise LookupError(gone)
            self.admin.accounts.insert_account(db, name, stored, self.now())
        self.hash = None
        return name
