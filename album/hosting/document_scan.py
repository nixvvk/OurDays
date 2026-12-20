"""On-demand check of all visible photos for documents and screenshots, started by an administrator.

It uses the same reader, cache and rule as the document check of new photos. A match is hidden as a
document until someone looks at it in Documents and screenshots, where "Show in the album" returns it
and teaches the check. Photos someone already decided on are left alone.
"""
from contextlib import closing
import sqlite3
import threading
import time

if __package__:
    from . import document_scores as scores, privacy_scan, training_journal as journal
else:
    import document_scores as scores, privacy_scan, training_journal as journal


MODULE = 'documents'
ACTIVE = ('running', 'stopping')
ERRORS = (OSError, ValueError, LookupError, RuntimeError, sqlite3.Error)


def decided(db, photo):
    """A person already said something about this photo: kept it, returned it, or answered a question."""
    if db.execute("SELECT 1 FROM photo_hold WHERE reason=? AND photo=? AND released IS NULL", (MODULE, photo)).fetchone():
        return True
    if db.execute("SELECT 1 FROM review_items WHERE kind='document' AND photo=? AND state='kept'", (photo,)).fetchone():
        return True
    return bool(db.execute("""SELECT 1 FROM training_answer a LEFT JOIN training_question q ON a.question=q.id
        WHERE a.module=? AND a.undone IS NULL AND coalesce(a.signal,json_extract(q.subject,'$.photos[0]'))=?""",
                           (MODULE, photo)).fetchone())


class Scan:
    def __init__(self, admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.progress = dict(state='idle', total=0, checked=0, found=0, unsure=0, skipped=0, errors=0)

    def worker(self):
        worker = getattr(self.admin, 'training_snapshots', {}).get(MODULE)
        uploads = getattr(worker, 'uploads', None)
        return worker if uploads and (worker.ocr or uploads.screening) else None

    def state(self):
        with self.lock:
            return dict(self.progress, available=self.worker() is not None)

    def change(self, body):
        with self.lock:
            if body == {'action': 'stop'}:
                if self.progress['state'] == 'running':
                    self.progress['state'] = 'stopping'
                return
            worker = self.worker()
            if (not isinstance(body, dict) or set(body) != {'action', 'confirmed'} or body['action'] != 'start'
                    or body['confirmed'] is not True or worker is None):
                raise ValueError('Invalid request')
            if self.progress['state'] in ACTIVE:
                raise FileExistsError
            self.progress = dict(state='running', total=0, checked=0, found=0, unsure=0, skipped=0, errors=0)
            run = int(time.time() * 1000)
            threading.Thread(target=self.run, args=(worker, run), daemon=True, name='album-documents').start()

    def stopping(self, worker):
        with self.lock:
            return self.progress['state'] == 'stopping' or worker is not self.worker()

    def count(self, key):
        with self.lock:
            self.progress[key] += 1

    def run(self, worker, run):
        final = 'failed'
        try:
            with closing(self.admin.store.connect()) as db:
                visible = privacy_scan.Visible(self.admin, db)
                work = list(visible.photos.values())
                saved = journal.rule(db, MODULE)
                rule = scores.compatible(saved[1], worker.model) if saved else {}
                with self.lock:
                    self.progress['total'] = len(work)
                failures = 0
                for photo in work:
                    if self.stopping(worker):
                        final = 'stopped'
                        return
                    key = photo['id']
                    try:
                        worker.score(key, photo)
                        values = worker.cached([key], {key: (visible.events[key][0], photo, False)}).get(key)
                        if values is None:
                            raise LookupError('No reading')
                        decision = scores.verdict(values, rule)
                        if decision in ('document', 'screenshot'):
                            self.count('found' if self.hold(visible, photo, decision, run) else 'skipped')
                        elif decision == 'question':
                            self.count('unsure')
                        self.count('checked')
                        failures = 0
                    except ERRORS:
                        self.count('errors')
                        failures += 1
                    if failures >= 5:
                        return
                # A Stop that arrives while the last photo is read still ends as stopped.
                final = 'stopped' if self.stopping(worker) else 'done'
        except ERRORS:
            pass
        finally:
            with self.lock:
                self.progress['state'] = final

    def hold(self, visible, photo, kind, run):
        """Hide one match as a document, under the write lock, if nothing changed and nobody decided on it."""
        admin, db, key = self.admin, visible.db, photo['id']
        actor = 'document-check'
        for attempt in range(5):
            if attempt:
                visible.refresh()
            with admin.import_review_lock, db:
                db.execute('BEGIN IMMEDIATE')
                if visible.version != admin.fingerprint(db):
                    db.rollback()
                    continue
                current = visible.photos.get(key)
                if current is None or current['src'] != photo['src'] or decided(db, key):
                    return False
                events = visible.events[key]
                added, _, _ = admin.decide_holds(db, events, MODULE, {key}, set(), f'filter-{MODULE}:{run}:{kind}')
                if not added:
                    return False
                prior = db.execute("""SELECT score,source,state,created_at,decided_at,admin FROM review_items
                                      WHERE kind='document' AND photo=?""", (key,)).fetchone()
                journal.record(db, MODULE, 'hold', key, 'hide', prior, True, admin=actor)
                db.execute("""INSERT INTO review_items(kind,photo,score,source,state,created_at)
                    VALUES('document',?,0,?,'hidden',?) ON CONFLICT(kind,photo) DO UPDATE SET
                    source=excluded.source,state='hidden',score=0""", (key, 'filter-'+MODULE, str(time.time())))
                visible.version = admin.fingerprint(db)
            for event in events:
                event['hiddenPhotos'] = event.get('hiddenPhotos', []) + [key]
            return True
        raise FileExistsError
