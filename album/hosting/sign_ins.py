"""Sign-ins of named administrators, kept through a restart of the album.

They live in a small file beside the database, never in the database: it does not change the database version, and a
backup cannot carry a sign-in. The file only saves typing the password again. Without it, or with a damaged or locked
one, the album works the same and people sign in again.

A row never lets anybody in by itself. Each request compares it with the account as it is now, so a new password, a
removed account or a restored backup ends the sign-in, also when another process made the change.
"""
import collections
import contextlib
import hashlib
import hmac
import os
import sqlite3
import stat
import threading
import time

COLUMNS = ('digest', 'account', 'proof', 'started', 'ends')
BUSY = (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
RETRY = 60
Row = collections.namedtuple('Row', 'account proof started ends deadline')


def digest(token):
    return hashlib.sha256((token or '').encode()).hexdigest()


class SignIns:
    def __init__(self, store, seconds):
        self.store = store
        self.seconds = seconds
        self.path = str(store.db) + '.sign-ins.sqlite3'
        self.lock = threading.Lock()
        self.rows = {}
        self.unsaved = False        # the file still holds what it should not, and could not be changed or removed
        self.retry = 0
        with self.lock:
            self._load()

    def account(self, key):
        """(name, proof) of an administrator now, or None. The proof changes with the password and with a restore."""
        with contextlib.closing(self.store.connect()) as db:
            row = db.execute("""SELECT name,hash,(SELECT value FROM settings WHERE key='generation')
                                FROM admins WHERE key=?""", (key,)).fetchone()
        return row and (row[0], hashlib.sha256(f'{row[1]} {row[2]}'.encode()).hexdigest())

    def add(self, token, key, account):
        """`account` is what account() said before the password was checked: a change since then ends the sign-in."""
        if account:
            now = time.time()
            with self.lock:
                self.rows[digest(token)] = Row(key, account[1], now, now + self.seconds, time.monotonic() + self.seconds)
                self._save()

    def who(self, token):
        """The administrator's name, or None."""
        with self.lock:
            if self.unsaved and time.monotonic() >= self.retry:
                self._save()
            row = self.rows.get(digest(token))
        if not row or not self._running(row):
            return None
        try:
            account = self.account(row.account)
        except sqlite3.Error:
            return None
        return account[0] if account and hmac.compare_digest(account[1], row.proof) else None

    def end(self, token):
        with self.lock:
            if self.rows.pop(digest(token), None):
                self._save()

    def end_all(self, key=None, keep=''):
        """End every sign-in, or those of one account. `keep` stays signed in with the account's new password."""
        account = self.account(key) if key and keep else None
        with self.lock:
            kept = self.rows.get(digest(keep)) if keep else None
            self.rows = {d: row for d, row in self.rows.items() if key is not None and row.account != key}
            if kept and account and kept.account == key:
                self.rows[digest(keep)] = kept._replace(proof=account[1])
            self._save()

    @staticmethod
    def _running(row):
        return time.monotonic() < row.deadline and time.time() < row.ends

    @contextlib.contextmanager
    def _file(self, create=False):
        """The file, private to the album's account and never through a link."""
        flags = os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | (os.O_CREAT if create else 0)
        handle = os.open(self.path, flags, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(handle).st_mode):
                raise OSError('not a file')
            if os.name == 'posix':
                os.fchmod(handle, 0o600)
        finally:
            os.close(handle)
        with contextlib.closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA journal_mode=MEMORY')        # no second file; a broken one is only thrown away
            db.execute('PRAGMA secure_delete=ON')
            with db:
                yield db

    def _load(self):
        now, clock = time.time(), time.monotonic()
        try:
            with self._file() as db:
                found = db.execute(f"SELECT {','.join(COLUMNS)} FROM sign_in").fetchall()
            for key, account, proof, started, ends in found:
                # A clock that was set back must not make a sign-in longer.
                if started - 300 <= now < ends <= started + self.seconds + 1:
                    self.rows[str(key)] = Row(str(account), str(proof), started, ends, clock + min(ends - now, self.seconds))
        except FileNotFoundError:
            pass
        except (OSError, sqlite3.Error, TypeError, ValueError) as error:
            self.rows = {}
            # A locked file keeps its rows for now. They must be gone before the next start, or a sign-out would not last.
            self.unsaved = getattr(error, 'sqlite_errorcode', 0) & 0xff in BUSY or not self._discard()

    def _save(self):
        """Write all running sign-ins. What cannot be written is removed, so a sign-in that ended never comes back."""
        self.rows = {key: row for key, row in self.rows.items() if self._running(row)}
        for _ in range(2):
            try:
                with self._file(create=True) as db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute(f"CREATE TABLE IF NOT EXISTS sign_in({','.join(COLUMNS)})")
                    db.execute('DELETE FROM sign_in')
                    db.executemany('INSERT INTO sign_in VALUES(?,?,?,?,?)', [(key, *row[:4]) for key, row in self.rows.items()])
                self.unsaved = False
                return
            except (OSError, sqlite3.Error):
                self.unsaved, self.retry = not self._discard(), time.monotonic() + RETRY
                if self.unsaved:
                    return

    def _discard(self):
        try:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(self.path)
            return True
        except OSError:
            return False
