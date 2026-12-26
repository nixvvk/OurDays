"""One question after the first finished import, and a report that a person can copy when an import failed.

The album sends nothing anywhere. It only says whether to ask, and which lines the report has. Every line is made of words
from the lists here and in `processing.py`: a name, a number of photos, an address, a folder or a file name cannot get in.
See docs/guides/talk-to-us.md.
"""
import contextlib
import json
import platform
import re
import sys
import time

if __package__:
    from . import import_queue, processing, unreadable_files
    from .database import now
else:
    import import_queue, processing, unreadable_files
    from database import now

DONE_KEY = 'tellUs.done'
LINES = 12          # of the errors; more of them say nothing new
PROGRAMS = {'linux': 'Linux', 'darwin': 'macOS', 'win32': 'Windows'}
MACHINES = {'x86_64': 'Intel or AMD', 'amd64': 'Intel or AMD', 'arm64': 'ARM', 'aarch64': 'ARM'}
# What a stored reason begins with, and the word for it. A reason can hold other text, so it is never copied.
PHOTO = (('This photo has no capture date', 'no date'), ('Could not read the photo or check it', 'check failed'),
         ('Only JPEG, PNG, HEIC and WebP', 'format'), ('Animated images', 'animation'), ('Could not store the original', 'storage'),
         ('Could not save the result', 'storage'), ('Could not process the file', 'processing'))
VIDEO = (('This video format is not supported', 'format'), ('Could not read this video', 'unreadable'),
         ('This video exceeds the size limit', 'size'), ('Could not process this video', 'processing'))


def busy(db):
    """An import is on its way, or its photos are still being checked."""
    waiting = "status IN ('received','queued','processing')"
    return any(db.execute(f'SELECT 1 FROM {question} LIMIT 1', values).fetchone() for question, values in (
        ('upload_files WHERE ' + waiting, ()), ('video_files WHERE ' + waiting, ()),
        ('import_dispatch WHERE result IS NULL', ()),
        ('import_runs WHERE sealed=0 AND started>?', (time.time() - 86400,)),       # as long as Overview shows it
        ("processing_job WHERE kind='index-new' AND state IN ('queued','working')", ())))


def asks(db):
    if db.execute('SELECT 1 FROM settings WHERE key=?', (DONE_KEY,)).fetchone() or busy(db):
        return False
    return bool(db.execute("""SELECT 1 FROM upload_files WHERE status IN ('published','similar','document')
                              UNION ALL SELECT 1 FROM video_files WHERE status IN ('published','similar','document') LIMIT 1""").fetchone())


def word(text, words):
    return next((code for start, code in words if text.startswith(start)), 'other')


def errors(db):
    """What failed and has not been put aside, each kind once."""
    found = [f"{one['module']}: {one['code']} ({one['errorType']})" for one in processing.failures(db)]
    for run in import_queue.recent(db):
        if run['state'] == 'attention':
            found += ['import: ' + code for code in run.get('failureCodes') or ['unknown']]
    found += [f"{item['kind']}: {word(item['reason'], VIDEO if item['kind'] == 'video' else PHOTO)}"
              for item in unreadable_files.list_items(db)['items']]
    return list(dict.fromkeys(found))[:LINES]


def release(text):
    return text if re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){1,3}(?:-preview\.[0-9]{1,3}(?:\.[0-9]{1,3})*(?:-dev)?)?', text) else 'unknown'


def system(container):
    name = PROGRAMS.get(sys.platform, 'other')
    machine = MACHINES.get(platform.machine().lower(), 'other processor')
    return f'{name}, {machine}' + (', Docker' if container else '')


def report(db, version, schema, container=False):
    failed = errors(db)
    if not failed:
        return []
    return [f'Our Days {release(version)}, database version {int(schema)}', 'System: ' + system(container),
            'Python: ' + '.'.join(map(str, sys.version_info[:3]))] + ['Error: ' + line for line in failed]


def state(admin, version, schema):
    with contextlib.closing(admin.store.connect()) as db:
        if not getattr(admin.store, 'uploads', None):
            return {'ask': False, 'report': []}
        db.execute('BEGIN')
        return {'ask': asks(db), 'report': report(db, version, schema, getattr(getattr(admin.store, 'backup', None), 'container', False))}


def done(admin, payload):
    """Asked and answered, also with "Not now". For all administrators, and for good."""
    if payload != {}:
        raise ValueError('Invalid request')
    with admin.store.lock, contextlib.closing(admin.store.connect()) as db, db:
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)', (DONE_KEY, json.dumps(True), now()))
    return {'ask': False}
