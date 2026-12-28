"""One more look at waiting photos when an update brought new signs for private photos and documents, or their scores are gone.

A photo keeps the scores of the day on which it was checked. Without this, photos that wait in Sort imports would be judged
by the old rule for ever, or until somebody opens a training round. The photos of the album are not read again. Nothing is
added or shared here: a photo can only lose or get its mark, and then it still waits for a person."""
from contextlib import closing
import secrets

try:
    from . import private_answers, processing, training_journal as journal
except ImportError:
    import private_answers
    import processing
    import training_journal as journal

RETRY = 'again:'
MODULES = 'documents', 'nudity'


def unread(worker, db):
    """Waiting photos without saved scores that fit, or whose scores lack a sign that the reader now knows.

    Scores no longer fit after the photo folder moved or came back from a backup. Then no new limit could reach the photo."""
    waiting = worker.waiting(db)
    saved = worker.cached(list(waiting), held=True)
    return sorted(photo for photo in waiting if photo not in saved or
                  worker.has_extra_head and worker._needs_refresh(photo, saved[photo], worker.model))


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
            # An update can also bring other limits for scores that are complete. That needs no reading.
            judged = private_answers.judge_again(worker, None) if module == 'nudity' else None
            if not photos and not judged:
                continue
            with db:
                db.execute('BEGIN IMMEDIATE')
                if not processing.epoch(db):
                    return False    # a restore is not finished
                if judged:
                    judged(db)
                if not photos:
                    continue
                if db.execute("""SELECT 1 FROM processing_job WHERE module=? AND kind='rescore-all'
                        AND state IN ('queued','working') AND retry LIKE ?""", (module, RETRY+'%')).fetchone():
                    continue
                processing.enqueue(db, 'rescore-all', module, RETRY+secrets.token_hex(16), str(journal.rule(db, module)[0]), photos)
    return True
