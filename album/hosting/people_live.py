"""Connect the optional, separately provisioned face reader to the album queue."""
from contextlib import closing, contextmanager
from itertools import chain
import json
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
    # Keep the active and rollback generations atomic with the album. An
    # interrupted cleanup may leave arbitrarily many retired generations.
    kept = set(db.execute("SELECT active,previous FROM people_generation").fetchone())
    caches = [(people.original, 'image')] if people.original != people.path else []
    for path, token in files(base):
        if path == people.path:
            continue
        if token in kept:
            caches.append((path, 'image'))
            continue
        # Both locks are held. Dispose of stale copies one at a time, before
        # the album writer starts, without consuming an ATTACH slot for each.
        with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=rw',uri=True)) as old, old:
            old.execute('PRAGMA trusted_schema=OFF')
            old.execute('PRAGMA foreign_keys=ON')
            old.execute('PRAGMA secure_delete=ON')
            if old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='image'").fetchone():
                old.execute('DELETE FROM image WHERE photo=?', (photo,))
    caches.append((Path(str(base)+'.readings-v2.sqlite3'), 'readings'))
    caches.append((Path(str(base)+'.readings-v2.links.sqlite3'), 'ranking'))
    db.execute('PRAGMA foreign_keys=ON')
    attached = []
    for n,(path,table) in enumerate(caches):
        if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
            continue
        db.execute(f'ATTACH DATABASE ? AS prior{n}', (str(path),))
        db.execute(f'PRAGMA prior{n}.secure_delete=ON')
        if db.execute(f"SELECT 1 FROM prior{n}.sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            attached.append((n, table))
    for n, table in attached:
        if table == 'ranking':
            db.execute(f'DELETE FROM prior{n}.ranking')
        else:
            db.execute(f'DELETE FROM prior{n}.{table} WHERE photo=?', (photo,))


class Live:
    job_kinds = ('index-new', 'rescore-all', 'run')
    portion = processing.LIMIT

    def __init__(self, admin, reader):
        self.admin, self.people, self.reader = admin, admin.people, reader
        self.seen = self.batch = self.input = self.checked_imports = None
        if reader:
            reader.sweep()
            with admin.import_review_lock, closing(admin.store.connect()) as db, db:
                generations.observe(db)
        generations.activate(self.people, legacy=reader is None)

    @contextmanager
    def guard(self, ids):
        with self.admin.import_review_lock, self.people.lock, closing(self.admin.store.connect()) as db:
            if self.batch is not None and generations.revision(db)!=self.batch[1]:
                raise processing.FaceRevisionChanged
            if any(db.execute('SELECT 1 FROM admin_purged WHERE photo=?',(p,)).fetchone() for p in ids):
                raise FileExistsError
            yield

    def place_imports(self, db, revision, active):
        """Apply only live decisions, never a proposal or a similarity score."""
        uploads = getattr(self.admin.store, 'uploads', None)
        if not active or not uploads or not uploads.screening:
            return False
        mark = (revision,active,db.execute("SELECT max(id) FROM admin_log").fetchone()[0])
        if mark == self.checked_imports:
            return False
        if not re.fullmatch('[a-f0-9]{32}',active):
            return False
        path = generations.filename(self.admin.store.db,active)
        if not path.is_file() or path.is_symlink():
            return False
        pending = people_input.awaiting(self.admin)
        if not pending:
            self.checked_imports = mark
            return False
        if __package__:
            from . import face_audit, auto_name
            from .shared_edits import before_birth
        else:
            import face_audit, auto_name
            from shared_edits import before_birth
        family = self.admin.store.site_settings()['members']
        members = {m['id'] for m in family if m.get('kind') != 'pet'}
        pets = {m['id'] for m in family if m.get('kind') == 'pet'}
        birthdays = self.admin.store.birthdays()
        with closing(auto_name.read_index(path)) as index:
            # Work outside the write transaction. Confirmations are tied to the
            # exact image version and saved box. Machine names also require
            # the current eligible face, rule and administrator-enabled audit.
            rules = {m:v.get('auditKey') for m,v in
                     json.loads(index.execute('SELECT data FROM summary').fetchone()[0]).items()}
            manual = db.execute("""SELECT c.photo,c.member,c.face,NULL,c.action FROM person_choice c
                     JOIN person_face_link l ON l.photo=c.photo AND l.face=c.face
                     WHERE c.action IN ('confirm','pet') AND l.saved IS NOT NULL""")
            automatic = db.execute("""SELECT s.photo,s.member,s.face,s.rule,'automatic' FROM person_system s
                     JOIN person_audit a USING(member,rule)
                     JOIN person_sample t USING(member,rule,face,photo)
                     WHERE a.enabled=1 AND a.state='passed' AND (t.answer IS NULL OR t.answer='yes')
                     AND NOT EXISTS(SELECT 1 FROM person_choice WHERE photo=s.photo)
                     AND NOT EXISTS(SELECT 1 FROM person_exclusion WHERE photo=s.photo)
                     AND NOT EXISTS(SELECT 1 FROM person_rejected WHERE photo=s.photo)""")
            choices, audited = {}, {}
            for photo,member,face,rule,action in chain(manual,automatic):
                if photo not in pending or member not in (pets if action == 'pet' else members):
                    continue
                if rule is not None:
                    # Releasing an unseen upload needs stronger evidence than
                    # suggesting a name on an already shared photo.
                    if (member,rule) not in audited:
                        stats = face_audit.status(db,member,rule)
                        audited[member,rule] = (stats['checked'] >= 100 and stats['errors'] == 0
                            and stats['bound'] is not None and stats['bound'] <= .01)
                    if not audited[member,rule]:
                        continue
                item = pending[photo][1]
                if member in before_birth(item,birthdays):
                    continue
                row = index.execute("""SELECT stamp,strong,eligible FROM face JOIN image USING(photo)
                               WHERE id=? AND photo=?""",(face,photo)).fetchone()
                if not row or rule is not None and (not row[1] or row[2]!=member or rules.get(member)!=rule):
                    continue
                choices[photo] = row[0]
                if len(choices)>=12:
                    break
        if not choices:
            self.checked_imports = mark
            return False
        with self.admin.import_review_lock, self.people.lock, uploads.lock, closing(uploads.connect()) as con, con:
            con.execute('BEGIN IMMEDIATE')
            current = con.execute('SELECT revision,ready,active FROM people_generation').fetchone()
            if (tuple(current)!=(revision,revision,active) or getattr(self.admin.store,'recognition_block',None)
                    or con.execute('SELECT max(id) FROM admin_log').fetchone()[0]!=mark[2]):
                return False
            events = {e['id']:e for e in uploads.events()}
            count = 0
            for key,expected in choices.items():
                try:
                    if people_input.stamp(self.admin.file_of(pending[key][1],'full')) != expected:
                        continue
                except (OSError,LookupError):
                    continue
                ident = key[7:]
                # Keep the name as a reversible overlay. Do not copy it to
                # library tags where rejecting or forgetting it would fail.
                uploads._place_held(con,events,ident,[],'',False,'',recognized=ident)
                count += 1
        if count:
            self.admin.held_cache = None
        return bool(count)

    def poll(self, db):
        """Detect label-only changes even without an import. Do no work in a request."""
        if not self.reader or getattr(self.admin.store,'recognition_block',None) or not processing.epoch(db):
            return
        sql = 'SELECT revision,active,previous FROM people_generation'
        revision, active, previous = observed = db.execute(sql).fetchone()
        if (active and db.execute('SELECT ready FROM people_generation').fetchone()[0] == revision
                and self.place_imports(db,revision,active)):
            return
        if self.seen == (revision,active) and (not active or self.people.path.is_file()):
            return
        busy = "SELECT 1 FROM processing_job WHERE module='faces' AND state IN ('working','queued') LIMIT 1"
        if db.execute(busy).fetchone():
            return
        with self.admin.import_review_lock, self.people.lock:
            if observed != db.execute(sql).fetchone():
                return
            generations.activate(self.people)
            for path, token in files(self.admin.store.db):
                if token not in (active,previous) and path != self.people.path:
                    try:
                        path.unlink()
                    except PermissionError:
                        pass  # A Windows reader is still finishing.
        source = people_input.snapshot(self.admin,include_pending=True)
        missing = self.reader.dirty(source)
        current = False
        if not missing and isinstance(active,str) and re.fullmatch('[a-f0-9]{32}',active):
            if self.people.path == generations.filename(self.admin.store.db,active):
                try:
                    uri = self.people.path.absolute().as_uri()+'?mode=ro'
                    with closing(sqlite3.connect(uri, uri=True)) as index:
                        current = index.execute('SELECT version FROM snapshot').fetchone() == (source.version,)
                except (sqlite3.Error,OSError):
                    pass
        with self.admin.import_review_lock, self.people.lock, db:
            if observed != db.execute(sql).fetchone() or db.execute(busy).fetchone():
                return
            self.reader.prune(source)
            db.execute('BEGIN IMMEDIATE')
            if observed != db.execute(sql).fetchone() or db.execute(busy).fetchone():
                return
            if current:
                db.execute('UPDATE people_generation SET ready=revision WHERE ready!=revision')
            elif source.files and not db.execute(
                    "SELECT 1 FROM processing_job WHERE module='faces' AND state='failed' AND version=?",
                    (source.version,)).fetchone():
                processing.enqueue(db,'rescore-all','faces','replan:'+secrets.token_hex(16),
                                   source.version,missing or list(source.files)[:1])
        self.seen = revision,active

    def __call__(self, part):
        if not self.reader or getattr(self.admin.store,'recognition_block',None):
            # Optional stage. No weights means no guesses, and later stages still run.
            return lambda db: None
        with closing(self.admin.store.connect()) as db:
            revision = generations.revision(db)
        if self.batch != (part.job,revision) or part.last:
            self.input = people_input.snapshot(self.admin,include_pending=True)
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
