"""Up to which day the photos and videos of a person's library are in the album (docs/plans/preview-6-people-contract.md,
section 4).

An app reports an import when it handed over everything it had looked for. The album moves the day itself, and only when
every file of that import has arrived and was checked. In doubt the day stays: then the next import begins earlier and finds
the photos again. A day that is too late would hide them without a word.
"""
import datetime
import hashlib
import json
import re
import time
from contextlib import closing

if __package__:
    from . import import_queue, video_backup
else:
    import import_queue, video_backup

FIELDS = {'albumId', 'generation', 'source', 'library', 'start', 'reach', 'photos', 'videos', 'members', 'minimum'}
KINDS = 'photos', 'videos'
KEPT = 500          # reports of one person: one that comes twice must change nothing


class Unknown(LookupError):
    """The app named a photo library that this person does not have."""


def tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS import_days(member TEXT NOT NULL,source TEXT NOT NULL,library TEXT NOT NULL,
                  days TEXT NOT NULL,taken TEXT,PRIMARY KEY(member,source,library))""")
    db.execute("""CREATE TABLE IF NOT EXISTS import_report(run TEXT PRIMARY KEY,member TEXT NOT NULL,source TEXT NOT NULL,
                  library TEXT NOT NULL,body TEXT NOT NULL,applied REAL)""")


def there(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_days'").fetchone()


# Of an import: what is not in the album, and why. Without it a photo that waits looks like one that never arrived.
RESULTS = dict(similar='waiting', document='waiting', duplicate='repeated', dismissed='aside', removed='aside', deleted='aside',
               error='failed')


def results(db, batches):
    """{batch: {'waiting': 3, 'repeated': 1}} for photos and videos, only the numbers above 0."""
    counts = {}
    for table in ('upload_files', 'video_files') if batches else ():
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            continue
        for batch, status, amount in db.execute(f"""SELECT batch,status,count(*) FROM {table}
                WHERE batch IN (SELECT value FROM json_each(?)) GROUP BY batch,status""", (json.dumps(batches),)):
            if status in RESULTS:
                found = counts.setdefault(batch, {})
                found[RESULTS[status]] = found.get(RESULTS[status], 0) + amount
    return counts


# --- The rules. A range is {'from': day or None for the beginning, 'to': day}. Days compare as text. ---------------------

def moved(kept, start, reach):
    """The range after one import from `start` to `reach` that left nothing out. As `ImportDays` in the import apps."""
    if start is not None and start > reach:
        return kept
    if kept is None:
        return {'from': start, 'to': reach}
    if start is not None and start > kept['to']:
        return kept         # the days between were never imported, and the next import has to find them
    first = kept['from']
    if first is not None and reach >= first:
        first = None if start is None else min(start, first)
    return {'from': first, 'to': max(kept['to'], reach)}


def together(one, two):
    """Two ranges of the same library. With a gap between them the earlier one counts."""
    if one is None or two is None:
        return one or two
    early, late = sorted((one, two), key=lambda r: r['to'])
    if late['from'] is not None and late['from'] > early['to']:
        return early
    return {'from': None if None in (one['from'], two['from']) else min(one['from'], two['from']), 'to': late['to']}


def chosen(kept, body):
    """For whom all photos of the kept range were chosen. An import of the last days only cannot add a person to the years
    before it, and an import of old years only cannot add one to the years after it."""
    range_ = kept['photos']
    if kept['members'] is None or range_ is None or body['reach'] >= range_['to'] and (
            body['start'] is None or range_['from'] is not None and body['start'] <= range_['from']):
        return body['members'], body['minimum']
    return [m for m in kept['members'] if m in body['members']], max(kept['minimum'], body['minimum'])


def empty():
    return {'photos': None, 'videos': None, 'members': None, 'minimum': 1, 'last': None}


def joined(one, two):
    """The days of two entries that turned out to be the same library."""
    both = None not in (one['members'], two['members'])
    members = [m for m in one['members'] if m in two['members']] if both else one['members'] or two['members']
    return {**{kind: together(one[kind], two[kind]) for kind in KINDS}, 'members': members, 'minimum': max(one['minimum'], two['minimum']),
            'last': max(filter(None, (one['last'], two['last'])), key=lambda said: said['at'], default=None)}


# --- What the album keeps. -----------------------------------------------------------------------------------------------

def load(db, member, source, library):
    row = db.execute('SELECT days,taken FROM import_days WHERE member=? AND source=? AND library=?', (member, source, library)).fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)


def save(db, member, source, library, days):
    db.execute('INSERT INTO import_days VALUES(?,?,?,?,NULL) ON CONFLICT(member,source,library) DO UPDATE SET days=excluded.days,taken=NULL',
               (member, source, library, json.dumps(days)))


def day(text):
    if not isinstance(text, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
        raise ValueError('Invalid request')
    datetime.date.fromisoformat(text)
    return text


def named(source, library):
    if not (isinstance(source, str) and re.fullmatch('[a-z][a-z0-9-]{0,30}', source)
            and isinstance(library, str) and re.fullmatch('[A-Za-z0-9._:-]{1,100}', library)):
        raise ValueError('Invalid request')
    return source, library


def checked(body, people):
    if not isinstance(body, dict) or set(body) - {'run', 'continues'} != FIELDS:
        raise ValueError('Invalid request')
    source, library = named(body['source'], body['library'])
    # The album does not know the clock of the app: "tomorrow" in UTC is the latest day that has begun anywhere.
    latest = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).date().isoformat()
    if day(body['reach']) > latest or body['start'] is not None and not day(body['start']):
        raise ValueError('Invalid request')
    if not all(type(body[kind]) is bool for kind in KINDS) or type(body['minimum']) is not int or body['minimum'] not in (1, 2):
        raise ValueError('Invalid request')
    members = body['members']
    if not isinstance(members, list) or len(members) > 40 or not all(isinstance(m, str) for m in members):
        raise ValueError('Invalid request')
    if 'continues' in body:
        before = body['continues']
        if not isinstance(before, dict) or set(before) != {'source', 'library'} or named(before['source'], before['library'])[0] != source \
                or before['library'] == library:
            raise ValueError('Invalid request')
    return {**body, 'members': [m for m in dict.fromkeys(members) if m in people]}


def owned(db, token, member, source, library):
    """True when every batch of this run came with a key of this person and from this library."""
    row = db.execute('SELECT source,library FROM import_runs WHERE token=?', (token,)).fetchone()
    if not row or tuple(row) != (source, library):
        return False
    mine = {i for i, in db.execute('SELECT id FROM import_connection WHERE member=?', (member,))}
    for raw, in db.execute('SELECT b.payload FROM import_dispatch d JOIN upload_batches b ON b.id=d.batch WHERE d.run=?', (token,)):
        said = json.loads(raw).get('import', {})
        if 'connection' not in said or said.get('sender') != member and said['connection'] not in mine:
            return False
    return True


def outcome(db, token):
    """None while files of the run are still on their way or being checked. Otherwise (kinds with a failed file, `last`)."""
    state = import_queue.snapshot(db, token)
    if state['state'] != 'complete':
        return None
    failed = {('videos' if json.loads(raw).get('import', {}).get('media') == 'video' else 'photos')
              for raw, result in db.execute('SELECT b.payload,d.result FROM import_dispatch d JOIN upload_batches b ON b.id=d.batch WHERE d.run=?', (token,))
              if json.loads(result)['failed']}
    return failed, told(state['finished'], state)


def told(seconds, state=None):
    at = datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    return {'at': at, **{name: state[key] if state else 0 for name, key in
                         (('added', 'added'), ('already', 'alreadyInAlbum'), ('waiting', 'waiting'), ('failed', 'failed'))}}


def after(days, body, failed, last):
    """The entry after one import. `failed`: kinds of which a file did not arrive whole."""
    # `at` counts whole seconds. Of two imports that ended in the same one, the one told now is the last.
    result = {**days, 'last': max(filter(None, (last, days['last'])), key=lambda said: said['at'])}
    if body['photos'] and 'photos' not in failed or body['videos'] and days['members'] is None and 'videos' not in failed:
        result['members'], result['minimum'] = chosen(days, body)
    for kind in KINDS:
        if body[kind] and kind not in failed:
            result[kind] = moved(days[kind], body['start'], body['reach'])
    return result


def settle(db, member):
    """Apply the reports whose files are all checked by now. Nothing else needs the days, so they move when somebody asks."""
    waiting = set()
    for token, source, library, raw in db.execute(
            'SELECT run,source,library,body FROM import_report WHERE member=? AND applied IS NULL ORDER BY rowid', (member,)).fetchall():
        body, done = json.loads(raw), outcome(db, token)
        if not done:
            waiting.add((source, library))
            continue
        days = load(db, member, source, library)[0] or empty()
        if (source, library) in waiting and any(body[k] and days[k] and body['start'] and body['start'] > days[k]['to'] for k in KINDS):
            continue        # only an earlier import, still being checked, can close this gap
        save(db, member, source, library, after(days, body, *done))
        db.execute('UPDATE import_report SET applied=? WHERE run=?', (time.time(), token))
    db.execute("""DELETE FROM import_report WHERE member=? AND applied IS NOT NULL AND rowid NOT IN
                  (SELECT rowid FROM import_report WHERE member=? ORDER BY rowid DESC LIMIT ?)""", (member, member, KEPT))


def entry(db, videos, source, library, days):
    shown = {'source': source, 'library': library, **days, 'members': days['members'] or []}
    # A restore can come without some videos. They have to be found and sent again, whoever has them (known.py), so no
    # library is complete for videos until they are back.
    if days['videos'] and videos and video_backup.lost(videos, db):
        shown['videos'] = None
    return shown


def libraries(db, videos, member):
    if not there(db):
        return []
    return [entry(db, videos, source, library, json.loads(raw)) for source, library, raw in db.execute(
        'SELECT source,library,days FROM import_days WHERE member=? AND taken IS NULL ORDER BY source,library', (member,)).fetchall()]


def read(codes, member, db):
    """The libraries of one person, after the reports that can be applied by now."""
    if there(db) and db.execute('SELECT 1 FROM import_report WHERE member=? AND applied IS NULL', (member,)).fetchone():
        settle(db, member)
    return libraries(db, codes.videos(), member)


def request(codes, member, body=None):
    """(status, answer) for a computer that is connected for `member`."""
    if body is not None:
        return report(codes, member, body)
    with codes.store.lock, closing(codes.store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        return 200, {'member': member, 'libraries': read(codes, member, db)}


def report(codes, member, body):
    """POST /api/import/history: (status, answer)."""
    with codes.store.lock, closing(codes.store.connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        body = checked(body, codes.people(db))
        if codes.scope(db) != (body['albumId'], body['generation']):
            return 409, {'refresh': True}
        tables(db)
        source, library = body['source'], body['library']
        token = import_queue.key({'run': body['run']}) if 'run' in body else None
        if token and not owned(db, token, member, source, library):
            raise ValueError('Invalid request')
        if 'continues' in body:
            take(db, member, source, body['continues']['library'], library)
        done = True
        if token:
            said = json.dumps({key: body[key] for key in ('start', 'reach', 'photos', 'videos', 'members', 'minimum')})
            db.execute('INSERT OR IGNORE INTO import_report VALUES(?,?,?,?,?,NULL)', (token, member, source, library, said))
            settle(db, member)
            done = db.execute('SELECT applied FROM import_report WHERE run=?', (token,)).fetchone()[0]
        else:
            settle(db, member)
            save(db, member, source, library, after(load(db, member, source, library)[0] or empty(), body, set(), told(time.time())))
        days = load(db, member, source, library)[0] or empty()
        return 200 if done else 202, entry(db, codes.videos(), source, library, days)


def take(db, member, source, old, new):
    """The same library on a new computer. Its days go on under the new name."""
    days, taken = load(db, member, source, old)
    if taken == new:
        return              # said before, and the answer was lost
    if not days or taken:
        raise Unknown('This photo library is not known')
    save(db, member, source, new, joined(days, load(db, member, source, new)[0] or empty()))
    db.execute('UPDATE import_days SET taken=? WHERE member=? AND source=? AND library=?', (new, member, source, old))


def unnamed(db):
    """How many imports arrived without a connected computer."""
    return db.execute("""SELECT count(DISTINCT d.run) FROM import_dispatch d JOIN upload_batches b ON b.id=d.batch
        WHERE d.result IS NOT NULL AND json_extract(b.payload,'$.import.connection') IS NULL""").fetchone()[0]


def clean(db, people):
    """The days of somebody who left the album's list go too."""
    if there(db):
        for table in ('import_days', 'import_report'):
            gone = [(m,) for m, in db.execute(f'SELECT DISTINCT member FROM {table}') if m not in people]
            db.executemany(f'DELETE FROM {table} WHERE member=?', gone)


def merge(db, old, new):
    """Two people of the list were one. Everything goes to the one who stays."""
    if not there(db):
        return
    for source, library, raw, taken in db.execute('SELECT source,library,days,taken FROM import_days WHERE member=?', (old,)).fetchall():
        days, there_taken = load(db, new, source, library)
        db.execute('INSERT OR REPLACE INTO import_days VALUES(?,?,?,?,?)',
                   (new, source, library, json.dumps(joined(json.loads(raw), days) if days else json.loads(raw)), taken and there_taken if days else taken))
    db.execute('DELETE FROM import_days WHERE member=?', (old,))
    db.execute('UPDATE import_report SET member=? WHERE member=?', (new, old))
    for member, source, library, raw in db.execute('SELECT member,source,library,days FROM import_days').fetchall():
        days = json.loads(raw)
        if old in (days['members'] or ()):
            days['members'] = list(dict.fromkeys(new if m == old else m for m in days['members']))
            db.execute('UPDATE import_days SET days=? WHERE member=? AND source=? AND library=?', (json.dumps(days), member, source, library))
