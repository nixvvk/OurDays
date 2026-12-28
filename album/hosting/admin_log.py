"""Who acts on the admin page, and the log of what was done.

The first thing almost every topic of the admin page needs, as one small object: `Admin.journal`. A topic gets this object
and never the whole `Admin`. Files that write their line inside a transaction of their own call `write`."""
import contextlib
import threading

if __package__:
    from .database import now
else:
    from database import now


def create_table(db):
    """Admin records hold IDs, actions and times only; never photo contents."""
    db.execute('CREATE TABLE IF NOT EXISTS admin_log(id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,action TEXT NOT NULL,photo TEXT NOT NULL,event TEXT NOT NULL,kind TEXT NOT NULL)')


def write(db, action, photo='', event='', kind='', who=''):
    """One line, inside the transaction of the caller."""
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)', (now(), action, photo, event, kind, who))


class AdminLog:
    def __init__(self, store):
        self.store = store
        self.actor = threading.local()

    @property
    def who(self):
        """The administrator this thread works for; '' for the shared setup password, an import or nobody."""
        return getattr(self.actor, 'name', '') or ''

    @who.setter
    def who(self, name):
        self.actor.name = name

    def log(self, action, photo='', event='', kind=''):
        """One line in a transaction of its own."""
        with contextlib.closing(self.store.connect()) as db, db:
            write(db, action, photo, event, kind, self.who)
