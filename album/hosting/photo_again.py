"""One more look at waiting photos after an update brought new signs for private photos and documents.

A photo keeps the scores of the day on which it was checked. Without this, photos that wait in Sort imports would be judged
by the old rule for ever, or until somebody opens a training round. The photos of the album are not read again. Nothing is
added or shared here: a photo can only lose or get its mark, and then it still waits for a person."""
from contextlib import closing
import secrets

try:
    from . import processing, training_journal as journal
except ImportError:
    import processing
    import training_journal as journal

RETRY = 'again:'
MODULES = 'documents', 'nudity'


def unread(worker, db):
    """Waiting photos whose saved scores lack a sign that the reader now knows. A photo without scores is not among them."""
    if not worker.has_extra_head:
        return []
    saved = worker.cached(list(worker.waiting(db)), held=True)
    return sorted(photo for photo, values in saved.items() if worker._needs_refresh(photo, values, worker.model))


def begin(uploads):
    """Queue the second look, once after each start. True when nothing is left to queue."""
    if not uploads.screening:
        return True
    for module in MODULES:
        worker = uploads.processing_handlers.get(module)
        if not worker:
            continue
        with closing(worker.store.connect()) as db:
            photos = unread(worker, db)
            if not photos:
                continue
            with db:
                db.execute('BEGIN IMMEDIATE')
                if not processing.epoch(db):
                    return False    # a restore is not finished
                if db.execute("""SELECT 1 FROM processing_job WHERE module=? AND kind='rescore-all'
                        AND state IN ('queued','working') AND retry LIKE ?""", (module, RETRY+'%')).fetchone():
                    continue
                processing.enqueue(db, 'rescore-all', module, RETRY+secrets.token_hex(16), str(journal.rule(db, module)[0]), photos)
    return True
