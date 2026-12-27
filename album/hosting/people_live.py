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
        if not db.in_transaction:
            db.execute(f'PRAGMA prior{n}.synchronous=FULL')
        if db.execute(f"SELECT 1 FROM prior{n}.sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
            attached.append((n, table))
    for n, table in attached:
        if table == 'ranking':
            db.execute(f'DELETE FROM prior{n}.ranking')
        else:
            db.execute(f'DELETE FROM prior{n}.{table} WHERE photo=?', (photo,))


def reconcile_erased_faces(people):
    """Idempotently finish any purged-photo or forgotten-person face erasure interrupted by a split WAL commit."""
    from collections import defaultdict
    try:
        from . import forget
    except ImportError:
        import forget
    admin = people.admin
    lock_guard = getattr(admin, 'import_review_lock', None)
    if lock_guard is None:
        return
    with lock_guard, people.lock, closing(people.store.connect()) as db:
        has_table = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'admin_purged' not in has_table:
            return
        purged = {p for p, in db.execute('SELECT photo FROM admin_purged')}
        forgotten = defaultdict(list)
        if 'person_forgotten' in has_table:
            for p, boxes in forget.refusals(db).items():
                forgotten[p].extend(boxes)
        forgotten_members = []
        if 'forget_history' in has_table:
            for raw, in db.execute('SELECT scope FROM forget_history'):
                for _, p, box in json.loads(raw):
                    if box not in forgotten[p]:
                        forgotten[p].append(box)
            for m, in db.execute('SELECT DISTINCT member FROM forget_history'):
                if not db.execute("""SELECT 1 FROM person_choice WHERE member=?
                    UNION ALL SELECT 1 FROM person_system WHERE member=?
                    UNION ALL SELECT 1 FROM person_audit WHERE member=?""", (m, m, m)).fetchone():
                    forgotten_members.append(m)
        cleared_row = (
            db.execute("SELECT value FROM settings WHERE key='recognition.cleared'").fetchone()
            if 'settings' in has_table else None
        )
        cur_rev = (
            db.execute('SELECT revision FROM people_generation').fetchone()
            if 'people_generation' in has_table else None
        )
        cleared_all = bool(cleared_row and cur_rev and json.loads(cleared_row[0]) == cur_rev[0])
        if not purged and not forgotten and not forgotten_members and not cleared_all:
            if cleared_row:
                with db:
                    db.execute("DELETE FROM settings WHERE key='recognition.cleared'")
            return

        any_cleaned = False
        base = Path(people.store.db)
        index_paths = list(dict.fromkeys([people.original, people.path, *(p for p, _ in files(base))]))
        for path in index_paths:
            if not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1:
                continue
            is_modern = path != people.original
            with closing(sqlite3.connect(path.absolute().as_uri() + '?mode=rw', uri=True)) as idx:
                idx.execute('PRAGMA trusted_schema=OFF')
                tables = {r[0] for r in idx.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if 'image' not in tables or 'face' not in tables:
                    continue
                if cleared_all:
                    if not idx.execute('SELECT 1 FROM image LIMIT 1').fetchone():
                        continue
                    idx.execute('PRAGMA foreign_keys=ON')
                    idx.execute('PRAGMA secure_delete=ON')
                    idx.execute('PRAGMA synchronous=FULL')
                    with idx:
                        for tbl in ('edge', 'hint', 'proposal', 'face', 'image'):
                            if tbl in tables:
                                idx.execute(f'DELETE FROM {tbl}')
                        if is_modern and 'snapshot' in tables:
                            idx.execute("UPDATE snapshot SET version=''")
                        if is_modern and 'summary' in tables:
                            idx.execute("UPDATE summary SET data='{}'")
                    any_cleaned = True
                    continue

                stale_images = [p for p, in idx.execute('SELECT photo FROM image') if p in purged] if purged else []
                stale_faces = []
                if forgotten:
                    for fid, p, x, y, w, h in idx.execute('SELECT id,photo,x,y,w,h FROM face'):
                        if p in forgotten and p not in purged and any(
                                not box or (w and h and forget.matches(x + w / 2, y + h / 2, w, h, box))
                                for box in forgotten[p]):
                            stale_faces.append(fid)
                stale_members = []
                if is_modern and forgotten_members:
                    summary_keys = set()
                    if 'summary' in tables:
                        row = idx.execute('SELECT data FROM summary LIMIT 1').fetchone()
                        if row and row[0]:
                            summary_keys = set(json.loads(row[0]))
                    for m in forgotten_members:
                        has_prop = 'proposal' in tables and idx.execute(
                            'SELECT 1 FROM proposal WHERE member=? LIMIT 1', (m,)).fetchone()
                        if has_prop or m in summary_keys:
                            stale_members.append(m)
                if not stale_images and not stale_faces and not stale_members:
                    continue
                idx.execute('PRAGMA foreign_keys=ON')
                idx.execute('PRAGMA secure_delete=ON')
                idx.execute('PRAGMA synchronous=FULL')
                with idx:
                    if stale_images:
                        idx.executemany('DELETE FROM image WHERE photo=?', [(p,) for p in stale_images])
                        idx.executemany('DELETE FROM face WHERE photo=?', [(p,) for p in stale_images])
                    for fid in stale_faces:
                        idx.execute('DELETE FROM face WHERE id=?', (fid,))
                    if stale_images or stale_faces:
                        for tbl in ('edge', 'hint'):
                            if tbl in tables:
                                idx.execute(f'DELETE FROM {tbl} WHERE query NOT IN (SELECT id FROM face) OR ref NOT IN (SELECT id FROM face)')
                        if 'proposal' in tables:
                            idx.execute('DELETE FROM proposal WHERE face NOT IN (SELECT id FROM face)')
                    for m in stale_members:
                        for tbl in ('proposal', 'sure'):
                            if tbl in tables:
                                idx.execute(f'DELETE FROM {tbl} WHERE member=?', (m,))
                        if 'summary' in tables:
                            idx.execute('UPDATE summary SET data=json_remove(data,?)', ('$.' + json.dumps(m),))
                    if is_modern and (stale_faces or stale_members) and 'snapshot' in tables:
                        idx.execute("UPDATE snapshot SET version=''")
                any_cleaned = True

        readings_path = Path(str(base) + '.readings-v2.sqlite3')
        if readings_path.is_file() and not readings_path.is_symlink() and readings_path.stat().st_nlink == 1:
            with closing(sqlite3.connect(readings_path.absolute().as_uri() + '?mode=rw', uri=True)) as rdb:
                rdb.execute('PRAGMA trusted_schema=OFF')
                if rdb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='readings'").fetchone():
                    if cleared_all:
                        if rdb.execute('SELECT 1 FROM readings LIMIT 1').fetchone():
                            rdb.execute('PRAGMA secure_delete=ON')
                            rdb.execute('PRAGMA synchronous=FULL')
                            with rdb:
                                rdb.execute('DELETE FROM readings')
                            any_cleaned = True
                    else:
                        stale_r = [p for p, in rdb.execute('SELECT photo FROM readings') if p in purged] if purged else []
                        masked_updates = []
                        if forgotten:
                            for p_id, raw_faces in rdb.execute('SELECT photo,faces FROM readings'):
                                if p_id not in forgotten or p_id in purged:
                                    continue
                                items = json.loads(raw_faces)
                                kept_items = [
                                    f for f in items
                                    if not any(
                                        not box or forget.matches(f['x'], f['y'], f['width'], f['height'], box)
                                        for box in forgotten[p_id]
                                    )
                                ]
                                if len(kept_items) != len(items):
                                    masked_updates.append((json.dumps(kept_items), p_id))
                        if stale_r or masked_updates:
                            rdb.execute('PRAGMA secure_delete=ON')
                            rdb.execute('PRAGMA synchronous=FULL')
                            with rdb:
                                if stale_r:
                                    rdb.executemany('DELETE FROM readings WHERE photo=?', [(p,) for p in stale_r])
                                if masked_updates:
                                    rdb.executemany('UPDATE readings SET faces=? WHERE photo=?', masked_updates)
                            any_cleaned = True

        links_path = Path(str(base) + '.readings-v2.links.sqlite3')
        if (any_cleaned or cleared_all) and links_path.is_file() and not links_path.is_symlink() and links_path.stat().st_nlink == 1:
            with closing(sqlite3.connect(links_path.absolute().as_uri() + '?mode=rw', uri=True)) as ldb:
                ldb.execute('PRAGMA trusted_schema=OFF')
                if (ldb.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ranking'").fetchone()
                        and ldb.execute('SELECT 1 FROM ranking LIMIT 1').fetchone()):
                    ldb.execute('PRAGMA secure_delete=ON')
                    ldb.execute('PRAGMA synchronous=FULL')
                    with ldb:
                        ldb.execute('DELETE FROM ranking')

        if cleared_row:
            with db:
                db.execute("DELETE FROM settings WHERE key='recognition.cleared'")
        if any_cleaned:
            people.base_key = people.queue_key = None


class Live:
    job_kinds = ('index-new', 'rescore-all', 'run')
    portion = processing.LIMIT

    def __init__(self, admin, reader):
        self.admin, self.people, self.reader = admin, admin.people, reader
        self.seen = self.batch = self.input = self.checked_imports = self.verified_version = None
        self.restart_retry = None
        if reader:
            reader.sweep()
            with admin.import_review_lock, closing(admin.store.connect()) as db, db:
                generations.observe(db)
                self.restart_retry = db.execute("""SELECT max(id) FROM processing_job WHERE module='faces'
                    AND state='failed' AND kind='rescore-all' AND retry LIKE 'replan:%'""").fetchone()[0]
        generations.activate(self.people, legacy=reader is None)
        reconcile_erased_faces(self.people)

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
            from . import face_audit, auto_name, library_names, own_adds
            from .shared_edits import before_birth
        else:
            import face_audit, auto_name, library_names, own_adds
            from shared_edits import before_birth
        # A photo that was sent back waits for a person, also when one of its faces is confirmed.
        for photo in own_adds.sent_back(db) & pending.keys():
            del pending[photo]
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
            choices, audited, named, own = {}, {}, {}, set()
            for photo,member,face,rule,action in chain(manual,automatic):
                # An undated import needs a separate album placement decision.
                # A name alone cannot authorize adding it to Old photos.
                if (photo not in pending or not pending[photo][1].get('date')
                        or member not in (pets if action == 'pet' else members)):
                    continue
                if rule is not None:
                    # Apply the same independent accuracy check on both paths.
                    if (member,rule) not in audited:
                        audited[member,rule] = face_audit.qualified(db,member,rule)
                    if not audited[member,rule]:
                        continue
                item = pending[photo][1]
                if member in before_birth(item,birthdays):
                    continue
                row = index.execute("""SELECT stamp,strong,eligible FROM face JOIN image USING(photo)
                               WHERE id=? AND photo=?""",(face,photo)).fetchone()
                if not row or rule is not None and (not row[1] or row[2]!=member or rules.get(member)!=rule):
                    continue
                # The sender may ask for at least two family members. Count each person once, however many faces.
                # Pets do not count towards it.
                named.setdefault(photo,set()).add(member)
                if rule is not None:
                    own.add(photo)
                if len(named[photo]-pets) < item.get('needPeople',0):
                    continue
                choices[photo] = row[0]
                if len(choices)>=12:
                    break
            learned = {p:v for p,v in library_names.choose(db,index,pending,birthdays,rules,
                                                           12-len(choices)).items() if p not in choices}
            choices.update((p,stamp) for p,(stamp,_) in learned.items())
        if not choices:
            self.checked_imports = mark
            return False
        with self.admin.import_review_lock, self.people.lock, uploads.lock, closing(uploads.connect()) as con, con:
            con.execute('BEGIN IMMEDIATE')
            current = con.execute('SELECT revision,ready,active FROM people_generation').fetchone()
            if (tuple(current)!=(revision,revision,active) or generations.comparing(con)
                    or generations.failed(con,self.verified_version) or getattr(self.admin.store,'recognition_block',None)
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
                if key in learned:
                    library_names.give(con,key,learned[key][1])
                if key in learned or key in own:
                    own_adds.mark(con,ident)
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
        # A previous release may have left ready=revision with different comparison rules.
        # Only a successful input check in this process authorizes either placement path.
        if generations.comparing(db):
            self.seen = self.checked_imports = None
            return
        if (active and self.seen == (revision,active) and self.people.path.is_file()
                and not self.people.path.is_symlink()
                and not generations.failed(db,self.verified_version)
                and db.execute('SELECT ready FROM people_generation').fetchone()[0] == revision):
            self.place_imports(db,revision,active)
            return
        self.seen = self.checked_imports = None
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
            if self.people.path == generations.filename(self.admin.store.db,active) and not self.people.path.is_symlink():
                try:
                    uri = self.people.path.absolute().as_uri()+'?mode=ro'
                    with closing(sqlite3.connect(uri, uri=True)) as index:
                        current = index.execute('SELECT version FROM snapshot').fetchone() == (source.version,)
                except (sqlite3.Error,OSError):
                    pass
        with self.admin.import_review_lock, self.people.lock, db:
            if observed != db.execute(sql).fetchone() or generations.comparing(db):
                return
            self.reader.prune(source)
            db.execute('BEGIN IMMEDIATE')
            if observed != db.execute(sql).fetchone() or generations.comparing(db):
                return
            failed = generations.failed(db,source.version)
            if failed:
                # A restart permits one more attempt of the same background comparison.
                # A failure during this process must not start an endless loop.
                if failed == self.restart_retry:
                    db.execute("UPDATE processing_job SET state='queued',attempts=2 WHERE id=?", (failed,))
                    self.restart_retry = None
                return
            if current:
                db.execute('UPDATE people_generation SET ready=revision WHERE ready!=revision')
            elif source.files:
                processing.enqueue(db,'rescore-all','faces','replan:'+secrets.token_hex(16),
                                   source.version,missing or list(source.files)[:1])
        if current:
            self.verified_version = source.version
            self.seen = revision,active
            self.place_imports(db,revision,active)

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
