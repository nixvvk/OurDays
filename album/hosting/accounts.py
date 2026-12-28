"""Administrators: their accounts and passwords, and who is signed in on the admin page.

One topic of the admin page as its own object, `Admin.accounts`. Only this file writes to the table `admins`. A sign-in with
a name is kept through a restart by sign_ins.py; one with the shared setup password lives in memory only. The first
administrator is made by setup_code.py, the names of the cookies come from admin_cookies.py."""
import contextlib
import hashlib
import hmac
import os
from pathlib import Path
import re
import secrets
import threading
import time

if __package__:
    from . import sign_ins
    from .database import now
    from .edit_rules import person_key
else:
    import sign_ins
    from database import now
    from edit_rules import person_key

# Admin password hashes, one per line (created by the administrator with `shared_edits.py hash-password`).
ADMIN_PASSWORD_FILE = Path(os.environ.get('FAMILY_ALBUM_ADMIN_PASSWORD_FILE', '/etc/family-album/admin-password'))
ADMIN_SESSION_SECONDS = 12*3600
ADMIN_MAX_FAILURES = 5
ADMIN_FAILURE_WINDOW = 900
PBKDF2_ROUNDS = 600000


def create_table(db):
    """Administrators who sign in by name. Only password hashes are stored, never passwords."""
    db.execute('CREATE TABLE IF NOT EXISTS admins(key TEXT PRIMARY KEY,name TEXT NOT NULL,hash TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)')


def hash_password(password, salt=None, rounds=PBKDF2_ROUNDS):
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt, rounds)
    return f'pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}'


def check_password(password, stored):
    try:
        algo, rounds, salt, digest = stored.strip().split('$')
        if algo != 'pbkdf2_sha256' or not 100000 <= int(rounds) <= 10000000:
            return False
        return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), int(rounds)).hex(), digest)
    except (ValueError, TypeError):
        return False


class Accounts:
    def __init__(self, store, journal, finish_setup, password_file=None):
        """`journal`: who acts in this thread, and the log (admin_log.py). `finish_setup(db)`: the album has had an
        administrator, so it makes no setup code again."""
        self.store, self.actor, self.log, self.finish_setup = store, journal.actor, journal.log, finish_setup
        self.password_file = Path(password_file) if password_file else None
        self.sessions = {}
        self.failures = []
        self.lock = threading.Lock()
        self.sign_ins = sign_ins.SignIns(store, ADMIN_SESSION_SECONDS)

    def hashes(self):
        path = self.password_file or ADMIN_PASSWORD_FILE
        try:
            return [l.strip() for l in path.read_text(encoding='utf-8').splitlines() if l.strip() and not l.lstrip().startswith('#')]
        except OSError:
            return []

    def all(self):
        with contextlib.closing(self.store.connect()) as db:
            return [dict(zip(('key', 'name', 'hash', 'created', 'updated'), r)) for r in db.execute('SELECT key,name,hash,created_at,updated_at FROM admins ORDER BY created_at,key')]

    def configured(self):
        return bool(self.all() or self.hashes())

    def guard(self):
        with self.lock:
            moment = time.monotonic()
            self.failures = [t for t in self.failures if moment-t < ADMIN_FAILURE_WINDOW]
            if len(self.failures) >= ADMIN_MAX_FAILURES:
                raise TimeoutError('Too many wrong attempts. Wait 15 minutes.')

    def verify(self, name, password, message='Wrong name or password'):
        """Check a password; returns the administrator's name ('' for the shared setup password). Wrong tries count
        against the same limit whether they come from the sign-in form or from a form that asks for the current password."""
        self.guard()
        accounts = self.all()
        found = None
        if isinstance(password, str) and 0 < len(password) <= 1000:
            if accounts:
                account = next((a for a in accounts if isinstance(name, str) and a['key'] == person_key(name)), None)
                # Hash against something even for an unknown name, so the reply takes as long either way.
                if check_password(password, account['hash'] if account else accounts[0]['hash']) and account:
                    found = account['name']
            elif any(check_password(password, h) for h in self.hashes()):
                found = ''
        if found is None:
            with self.lock:
                self.failures.append(time.monotonic())
            self.log('login-failed')
            time.sleep(1)
            raise PermissionError(message)
        return found

    @staticmethod
    def new_password(password):
        if not isinstance(password, str) or not 10 <= len(password) <= 1000:
            raise ValueError('The new password must be at least 10 characters')
        return hash_password(password)

    @staticmethod
    def account_name(name):
        name = ' '.join(name.split()) if isinstance(name, str) else ''
        if not re.fullmatch(r"[^\W_][\w .'-]{0,29}", name):
            raise ValueError('Administrator name: up to 30 characters; letters, digits, space, full stop, hyphen')
        return name

    def insert_account(self, db, name, stored, moment):
        db.execute('INSERT INTO admins VALUES(?,?,?,?,?)', (person_key(name), name, stored, moment, moment))
        self.finish_setup(db)

    def account_list(self):
        accounts = self.all()
        return {'me': getattr(self.actor, 'name', ''), 'shared': not accounts, 'accounts': [{k: a[k] for k in ('name', 'created', 'updated')} for a in accounts]}

    def drop_sessions(self, name=None, keep=''):
        kept = hashlib.sha256(keep.encode()).hexdigest() if keep else None
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if k == kept or (name is not None and v[1] != name)}
        self.sign_ins.end_all(None if name is None else person_key(name), keep)

    def add_account(self, name, password, current):
        """Add an administrator. Asks for the acting administrator's own password again. The first account replaces the
        shared setup password: from then on everyone signs in by name."""
        me = getattr(self.actor, 'name', '')
        self.verify(me, current, 'Wrong current password')
        name = self.account_name(name)
        stored = self.new_password(password)
        first = not self.all()
        with self.store.lock, contextlib.closing(self.store.connect()) as db, db:
            if db.execute('SELECT 1 FROM admins WHERE key=?', (person_key(name),)).fetchone():
                raise ValueError('An administrator with this name already exists')
            self.insert_account(db, name, stored, now())
        self.log('admin-added', name)
        if first:
            self.drop_sessions()
        return {'ok': True, 'signedOut': first, **self.account_list()}

    def change_password(self, current, new, token):
        me = getattr(self.actor, 'name', '')
        if not me:
            raise ValueError('Create your own administrator account first')
        self.verify(me, current, 'Wrong current password')
        stored = self.new_password(new)
        with self.store.lock, contextlib.closing(self.store.connect()) as db, db:
            db.execute('UPDATE admins SET hash=?,updated_at=? WHERE key=?', (stored, now(), person_key(me)))
        # Other devices signed in as this administrator must sign in again with the new password.
        self.drop_sessions(me, keep=token)
        self.log('password-changed', me)
        return {'ok': True, **self.account_list()}

    def remove_account(self, name, current):
        me = getattr(self.actor, 'name', '')
        self.verify(me, current, 'Wrong current password')
        accounts = self.all()
        account = next((a for a in accounts if isinstance(name, str) and a['key'] == person_key(name)), None)
        if not account:
            raise LookupError('Administrator not found')
        if len(accounts) == 1:
            raise ValueError('The only administrator cannot be removed')
        with self.store.lock, contextlib.closing(self.store.connect()) as db, db:
            db.execute('DELETE FROM admins WHERE key=?', (account['key'],))
        self.drop_sessions(account['name'])
        self.log('admin-removed', account['name'])
        return {'ok': True, 'signedOut': account['name'] == me, **self.account_list()}

    def login(self, password, name=None):
        if not self.configured():
            raise RuntimeError('Administrator sign-in is not set up yet. Ask the person who installed the album to create an administrator.')
        account = self.sign_ins.account(person_key(name)) if isinstance(name, str) else None
        return self.open_session(self.verify(name, password), account)

    def open_session(self, who, account=None):
        """Named sign-ins are kept through a restart (sign_ins.py). One with the shared setup password is not."""
        token = secrets.token_urlsafe(32)
        if who:
            self.sign_ins.add(token, person_key(who), account or self.sign_ins.account(person_key(who)))
        else:
            with self.lock:
                moment = time.monotonic()
                self.sessions = {k: v for k, v in self.sessions.items() if v[0] > moment}
                self.sessions[hashlib.sha256(token.encode()).hexdigest()] = (moment+ADMIN_SESSION_SECONDS, who)
        self.actor.name = who
        self.log('login')
        return token

    def who(self, token):
        """The signed-in administrator's name ('' for the shared setup password), or None when not signed in."""
        if not token:
            return None
        with self.lock:
            expires, name = self.sessions.get(hashlib.sha256(token.encode()).hexdigest(), (0, ''))
        return name if expires > time.monotonic() else self.sign_ins.who(token)

    def valid(self, token):
        return self.who(token) is not None

    def logout(self, token):
        with self.lock:
            self.sessions.pop(hashlib.sha256((token or '').encode()).hexdigest(), None)
        self.sign_ins.end(token)
        self.log('logout')

    # The two commands of the terminal, for the first setup and for a forgotten password. Sign-ins of a running album end
    # by themselves, because each request compares them with the account (sign_ins.py).
    def terminal_remove(self, key):
        with contextlib.closing(self.store.connect()) as db, db:
            removed = db.execute('DELETE FROM admins WHERE key=?', (key,)).rowcount
            self.finish_setup(db, removed)
        return removed

    def terminal_password(self, key, name, password):
        """A new password for an administrator, or a new administrator."""
        moment = now()
        with contextlib.closing(self.store.connect()) as db, db:
            if db.execute('UPDATE admins SET hash=?,updated_at=? WHERE key=?', (hash_password(password), now(), key)).rowcount == 0:
                self.insert_account(db, name, hash_password(password), moment)
