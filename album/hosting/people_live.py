"""Connect the optional, separately provisioned face reader to the album queue."""
from contextlib import closing, contextmanager
import os
from pathlib import Path
import re
import secrets
import sqlite3

try:
    from . import people_generation as generations, people_input, processing
except ImportError:
    import people_generation as generations, people_input, processing


def configured(admin):
    # The presence of an old offline index is not permission to start a new reader.
    python = os.environ.get('OURDAYS_FACE_PYTHON')
    models = os.environ.get('OURDAYS_FACE_MODELS')
    reader = None
    if python and models and Path(python).is_absolute() and Path(models).is_absolute():
        if __package__:
            from .people_worker import Reader
        else:
            from people_worker import Reader
        reader = Reader(admin.store.db, python, models)
    return Live(admin, reader)


def files(database):
    base = Path(database)
    pattern = re.escape(base.name)+r'\.people-v2-([0-9a-f]{32})\.sqlite3'
    for path in base.parent.iterdir():
        hit = re.fullmatch(pattern, path.name)
        if hit and not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1:
            yield path, hit[1]


def erase(people, db, photo):
    """Also remove the picture from the rollback reader and disposable readings."""
    base = people.store.db
    caches = [(p, 'image') for p in (people.original, *(p for p,_ in files(base))) if p != people.path]
    caches.append((Path(str(base)+'.readings-v2.sqlite3'), 'readings'))
    caches.append((Path(str(base)+'.readings-v2.links.sqlite3'), 'ranking'))
    db.execute('PRAGMA foreign_keys=ON')
    for n,(path,table) in enumerate(caches):
        if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
            continue
        db.execute(f'ATTACH DATABASE ? AS prior{n}', (str(path),))
        db.execute(f'PRAGMA prior{n}.secure_delete=ON')
        if table == 'ranking':
            db.execute(f'DELETE FROM prior{n}.ranking')
        else:
            db.execute(f'DELETE FROM prior{n}.{table} WHERE photo=?', (photo,))


class Live:
    portion = processing.LIMIT

    def __init__(self, admin, reader):
        self.admin, self.people, self.reader = admin, admin.people, reader
        self.seen = self.batch = self.input = None
        if reader:
            with closing(admin.store.connect()) as db, db:
                generations.observe(db)
        generations.activate(self.people, legacy=reader is None)

    @contextmanager
    def guard(self, ids):
        with self.people.lock, closing(self.admin.store.connect()) as db:
            if self.batch is not None and generations.revision(db)!=self.batch[1]:
                raise FileExistsError
            if any(db.execute('SELECT 1 FROM admin_purged WHERE photo=?',(p,)).fetchone() for p in ids):
                raise FileExistsError
            yield

    def poll(self, db):
        """Detect label-only changes even without an import. Do no work in a request."""
        if not self.reader or getattr(self.admin.store,'recognition_block',None) or not processing.epoch(db):
            return
        revision, active, previous = db.execute('SELECT revision,active,previous FROM people_generation').fetchone()
        if self.seen == (revision,active):
            return
        generations.activate(self.people)
        with self.people.lock:
            for path, token in files(self.admin.store.db):
                if token not in (active,previous) and path != self.people.path:
                    try:
                        path.unlink()
                    except PermissionError:
                        pass  # A Windows reader is still finishing.
        if db.execute("""SELECT 1 FROM processing_job WHERE module='faces'
                         AND state IN ('working','queued') LIMIT 1""").fetchone():
            return
        source = people_input.snapshot(self.admin)
        self.seen = revision,active
        if active and self.people.path == generations.filename(self.admin.store.db,active):
            with closing(sqlite3.connect(self.people.path.absolute().as_uri()+'?mode=ro', uri=True)) as index:
                if index.execute('SELECT version FROM snapshot').fetchone() == (source.version,) and not self.reader.dirty(source):
                    with db:
                        db.execute('UPDATE people_generation SET ready=revision WHERE revision=? AND ready!=revision',
                                   (revision,))
                    return
        if source.files:
            if db.execute("SELECT 1 FROM processing_job WHERE module='faces' AND state='failed' AND version=?",
                          (source.version,)).fetchone():
                return
            with db:
                db.execute('BEGIN IMMEDIATE')
                processing.enqueue(db,'rescore-all','faces','replan:'+secrets.token_hex(16),
                                   source.version,self.reader.dirty(source) or list(source.files)[:1])

    def __call__(self, part):
        if not self.reader or getattr(self.admin.store,'recognition_block',None):
            # Optional stage. No weights means no guesses, and later stages still run.
            return lambda db: None
        with closing(self.admin.store.connect()) as db:
            revision = generations.revision(db)
        if self.batch != (part.job,revision) or part.last:
            self.input = people_input.snapshot(self.admin)
            self.batch = part.job,revision
        source = self.input
        self.reader.update(source,part.photos,self.guard)
        if not part.last:
            return lambda db: None
        self.batch = self.input = self.seen = None
        if not source.files or self.reader.dirty(source):
            return lambda db: None  # poll enqueues any readings missing after a restore.
        result = self.reader.plan(source)
        if __package__:
            from . import auto_name
        else:
            import auto_name
        generation = generations.prepare(self.admin.store.db,self.reader.path,source,result,revision)
        return auto_name.prepare(self.admin.store,generation)
