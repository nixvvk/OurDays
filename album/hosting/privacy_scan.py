"""On-demand, local exposure review of photos visible when the administrator starts it."""
from contextlib import closing
import datetime
import sqlite3
import threading

if __package__:
    from . import photo_turns, screening, stills, training_journal as journal
else:
    import photo_turns, screening, stills, training_journal as journal


SOURCE = 'album-exposure-v1'
ACTIVE = ('running', 'stopping')


def classify(scores, threshold, context=None):
    if (type(scores) is not dict or set(scores) != set(screening.FIELDS)
            or not all(type(v) in (float, int) and 0 <= v <= 1 for v in scores.values())):
        raise ValueError('Invalid reply')
    levels = dict.fromkeys(screening.ZONES, threshold)
    if context is not None:
        levels['context'] = context
    return screening.classify(scores, levels) == 'hold'


class Visible:
    """Invalidate the snapshot on album changes, not unrelated index or progress writes."""
    def __init__(self, admin, db):
        self.admin, self.db = admin, db
        self.refresh()
        self.start = dict(db.execute("SELECT photo,decided_at FROM review_items WHERE kind='sensitive'"))

    def refresh(self):
        db = self.db
        version = self.admin.fingerprint(db)
        events = self.admin.store.events()
        hidden = self.admin.store.purged(db)
        self.photos, self.events = {}, {}
        for event in events:
            hidden.update(event.get('hiddenPhotos', ()))
            for photo in event['photos']:
                key = photo['id']
                self.events.setdefault(key, []).append(event)
                if not event.get('deleted') and stills.is_still(photo):
                    self.photos[key] = photo
        for key in hidden:
            self.photos.pop(key, None)
        self.version = version

    def hold(self, photo):
        admin, db, key = self.admin, self.db, photo['id']
        # Never hold a write lock while reading the album or running inference.
        for attempt in range(5):
            if attempt:
                self.refresh()
            with admin.import_review_lock, db:
                db.execute('BEGIN IMMEDIATE')
                if self.version != admin.fingerprint(db):
                    db.rollback()
                    continue
                current = self.photos.get(key)
                if current is None or current['src'] != photo['src']:
                    return False
                row = db.execute("SELECT decided_at FROM review_items WHERE kind='sensitive' AND photo=?",
                                 (key,)).fetchone()
                if row and row[0] and row[0] != self.start.get(key):
                    return False
                events = self.events[key]
                added, _, _ = admin.decide_holds(db, events, 'nudity', {key}, set(), SOURCE)
                if not added:
                    raise RuntimeError('No hold')
                # A fresh id prevents an older review page from clearing this new hold.
                db.execute("""INSERT OR REPLACE INTO review_items(kind,photo,score,source,created_at)
                              VALUES('sensitive',?,0,?,?)""",
                           (key, SOURCE, datetime.datetime.now(datetime.timezone.utc).isoformat()))
                self.version = admin.fingerprint(db)
            for event in events:
                event['hiddenPhotos'] = event.get('hiddenPhotos', []) + [key]
            return True
        raise FileExistsError


class Scan:
    def __init__(self, admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.progress = dict(state='idle', threshold=screening.DEFAULT_EXPOSURE,
                             total=0, checked=0, hidden=0, errors=0, skipped=0)

    def reader(self):
        reader = getattr(getattr(self.admin.store, 'uploads', None), 'screening', None)
        return reader if callable(getattr(reader, 'exchange', None)) else None

    def scene(self, db):
        """The administrator chooses the limit of the zones. The one of the scene is what the family has taught."""
        worker = self.admin.store.uploads.processing_handlers.get('nudity')
        saved = journal.rule(db, 'nudity') if worker else None
        rule = worker.read_rule(saved[1]) if saved else None
        return screening.limits(rule)['context'] if rule else None

    def state(self):
        with self.lock:
            return dict(self.progress, available=self.reader() is not None)

    def change(self, body):
        with self.lock:
            if body == {'action':'stop'}:
                if self.progress['state'] == 'running':
                    self.progress['state'] = 'stopping'
                return
            reader = self.reader()
            limit = body.get('threshold')
            if (body.get('action') != 'start' or body.get('confirmed') is not True
                    or type(limit) not in (int, float) or not .01 <= limit <= 1 or reader is None):
                raise ValueError('Invalid request')
            if self.progress['state'] in ACTIVE:
                raise FileExistsError
            self.progress = dict(state='running', threshold=limit, total=0, checked=0,
                                 hidden=0, errors=0, skipped=0)
            threading.Thread(target=self.run, args=(reader, limit), daemon=True, name='album-exposure').start()

    def run(self, reader, limit):
        final = 'failed'
        try:
            with closing(self.admin.store.connect()) as db:
                visible = Visible(self.admin, db)
                scene = self.scene(db)
                work = list(visible.photos.values())
                turns = photo_turns.choices(db)
                with self.lock:
                    self.progress['total'] = len(work)
                failures = 0
                for photo in work:
                    with self.lock:
                        if self.progress['state'] == 'stopping' or reader is not self.reader():
                            final = 'stopped'
                            return
                    try:
                        path = self.admin.file_of(photo, 'full')
                        flag = classify(reader.exchange(path), limit, scene)
                        turn = turns.get(photo['id'])
                        if turn and not flag:
                            flag = classify(reader.exchange(photo_turns.rotate_jpeg(path, turn)), limit, scene)
                        counter = 'checked'
                        if flag:
                            counter = 'hidden' if visible.hold(photo) else 'skipped'
                        failures = 0
                    except (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error):
                        counter = 'errors'
                        failures += 1
                    with self.lock:
                        if counter in ('checked', 'hidden'):
                            self.progress['checked'] += 1
                        if counter != 'checked':
                            self.progress[counter] += 1
                    if failures >= 5:
                        return
                final = 'done'
        except (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error):
            pass
        finally:
            with self.lock:
                self.progress['state'] = final
