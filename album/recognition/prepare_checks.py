"""Prepare one opt-in review draw from the installed local face index.

Requires the interface-2 planner and the mixed-review service schema. An
existing draw is never replaced. Default operation prints only counts.
"""
import argparse
from collections import defaultdict
from contextlib import closing
from importlib.util import find_spec
import json
import os
from pathlib import Path
import secrets
import sqlite3

import numpy as np

from hosting.home_rules import primary_name
from hosting.shared_edits import archive_key, archive_load, before_birth, family_file, person_key
from .checks import draw, screen
from .evaluation import Case, split
from .nearcopy import nearcopy_links
from .plan import plan


def metadata(db, webroot):
    cfg = family_file(webroot)
    stored = db.execute("SELECT value FROM settings WHERE key='members'").fetchone()
    family = json.loads(stored[0]) if stored else cfg['members']
    people = {m['id']: m for m in family if m.get('kind') != 'pet'}
    lang = cfg['site']['sourceLanguage']
    aliases = {person_key(a): m['id'] for m in people.values() for a in m['aliases']+[primary_name(m['name'], lang)]}
    _, base = archive_load(webroot, db, archive_key(webroot, db))
    events = {e['id']: e for e in base}
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    birthdays = dict(db.execute('SELECT member,born FROM person_birthday')) if 'person_birthday' in tables else {}
    if 'upload_events' in tables:
        for payload, in db.execute('SELECT payload FROM upload_events'):
            e = json.loads(payload)
            if e['id'] not in events:
                events[e['id']] = e
                continue
            old = events[e['id']]
            old['photos'].extend(e['photos'])
            old['hiddenPhotos'] = old.get('hiddenPhotos', []) + e.get('hiddenPhotos', [])
            old['start'] = min(old['start'], e['start'])
            old['end'] = max(old['end'], e['end'])
    hidden = {k for k, in db.execute('SELECT photo FROM admin_purged')}
    for k, raw in db.execute('SELECT id,payload FROM edits'):
        if k not in events:
            continue
        edit = json.loads(raw)
        events[k]['deleted'] = edit.get('deleted', events[k].get('deleted', False))
        hidden.update(edit.get('hiddenPhotos', []))
    for e in events.values():
        hidden.update(e.get('hiddenPhotos', []))
    photos = {}
    for e in sorted(events.values(), key=lambda e: (e['start'], e['end']), reverse=True):
        if e.get('deleted'):
            continue
        for p in e['photos']:
            k = p['id']
            if k in hidden or k in photos:
                continue
            names = {aliases.get(person_key(a)) for a in p.get('people', [])+p.get('selections', []) if a}
            names.discard(None)
            blocked = before_birth(p, birthdays)
            # Never turn a group tag into a new single-person reference.
            if len(names) == 1 and not names.isdisjoint(blocked):
                names.clear()
            year = str(p.get('date') or '')[:4]
            year = int(year) if year.isascii() and year.isdigit() else int(e['start'][:4])
            photos[k] = dict(photo=k, event=e['id'], year=year, ineligible=blocked,
                             names=sorted(names), named=bool(names))
    return people, photos, tables


def related(db, photos, tables):
    nums = {p: n for n, p in enumerate(photos, 1)}
    events = {e: n for n, e in enumerate(sorted({r['event'] for r in photos.values()}), 1)}
    hashes = []
    if 'photo_fingerprints' in tables:
        for p, h in db.execute("SELECT id,json_extract(payload,'$.hash') FROM photo_fingerprints"):
            if p in nums and isinstance(h, str) and len(h) == 16:
                hashes.append((nums[p], events[photos[p]['event']], bytes.fromhex(h)))
    links, _ = nearcopy_links(hashes)
    series = defaultdict(list)
    for n, (a, b, raw) in enumerate(db.execute('SELECT cover,alternate,members FROM photo_stacks'), len(nums)+1):
        for p in (json.loads(raw) if raw else (a, b)):
            if p in nums:
                series[p].append(n)
    layout = split([Case(n, n, events[photos[p]['event']], photos[p]['year']//5,
                         links.get(n, ()) + tuple(series.get(p, ()))) for p, n in nums.items()], 1)
    return {p: layout[n].block for p, n in nums.items()}


def build(db, webroot):
    from . import sources
    if not hasattr(sources, 'place') or not find_spec(__package__+'.questions'):
        raise RuntimeError('Install the interface-2 planner and missing-name scheduler first')
    people, all_photos, tables = metadata(db, webroot)
    indexed = {p: (stamp, n) for p, stamp, n in db.execute('SELECT photo,stamp,detections FROM idx.image')
               if p in all_photos}
    photos = {p: all_photos[p] for p in sorted(indexed)}
    readings = {p: [] for p in photos}
    keys = {}
    for i, p, x, y, w, h, strong, raw in db.execute('SELECT id,photo,x,y,w,h,strong,vector FROM idx.face ORDER BY id'):
        if p not in photos:
            continue
        vec = np.frombuffer(raw, dtype='<f4')
        norm = np.linalg.norm(vec)
        if vec.shape != (128,) or not np.isfinite(norm) or norm < .00001:
            raise ValueError('Invalid index')
        keys[i] = p, len(readings[p])
        readings[p].append(dict(x=x+w/2, y=y+h/2, width=w, height=h, size=max(w, h),
                                strong=bool(strong), usable=True, vector=vec/norm))
    # A missing unusable detection must not turn a group into single-face evidence.
    for p, (_, n) in indexed.items():
        if n > 1 and len(readings[p]) == 1:
            readings[p].append(dict(x=-1., y=-1., size=.01, strong=False, usable=False))
    saved = {}
    answered = set()
    for i, p, action, m in db.execute('SELECT face,photo,action,member FROM person_choice'):
        if p not in photos:
            continue
        if i not in keys or keys[i][0] != p:
            raise ValueError('Stale decision')
        answered.add(i)
        if action in ('confirm', 'later', 'dismiss', 'pet'):
            # Preserve the decision and its position, without training on a conflicting date.
            positive = action == 'confirm' and m not in photos[p]['ineligible']
            saved[i] = {'is': m if positive else None, 'nobody': action=='dismiss', 'is_not': []}
    for i, p, m in db.execute('SELECT face,photo,member FROM person_exclusion'):
        if p not in photos or m not in people:
            continue
        if i not in keys or keys[i][0] != p:
            raise ValueError('Stale exclusion')
        a = saved.setdefault(i, {'is': None, 'nobody': False, 'is_not': []})
        if m != a['is']:
            a['is_not'].append(m)
    # This is an identity mapping within one immutable index generation.
    # No dimensions or positions are migrated to a different reader.
    for i, a in saved.items():
        p, j = keys[i]
        f = readings[p][j]
        a.update(id=str(i), photo=p, width=1, height=1, x=f['x'], y=f['y'], size=f['size'])
    data = dict(interface=2, rule=dict(version='checks-v1', score=.68, margin=.10, line=.40),
                people=[dict(id=m, kind='member', automatic='off') for m in sorted(people)],
                photos=list(photos.values()), hints=[], saved=[saved[i] for i in sorted(saved)])
    result = plan(data, readings, {p: (1, 1) for p in photos})
    if any(entry['automatic'] != 'off' for entry in result['people'].values()):
        raise ValueError('Automatic names must be disabled')
    offers, verified = screen(result, people, photos, related(db, photos, tables), readings,
                              {a['id']: a for a in saved.values()})
    reverse = {key: i for i, key in keys.items() if i not in answered and i not in saved}
    eligible = {k: m for k, m in offers.items() if k in reverse}
    controls = verified.intersection(eligible)
    chosen = draw(eligible, controls)
    rows = [(n, reverse[k], k[0], m, int(control), indexed[k[0]][0])
            for n, (k, m, control) in enumerate(chosen)]
    return rows, (len(eligible)-len(controls), len(controls))


def prepare(webroot, path, save=False, expected_pools=None):
    index = Path(str(path)+'.people.sqlite3')
    if not path.is_file() or index.is_symlink() or not index.is_file():
        raise ValueError('Missing database')
    with closing(sqlite3.connect(path.resolve().as_uri() + ('?mode=rw' if save else '?mode=ro'), uri=True)) as db:
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('ATTACH DATABASE ? AS idx', (index.resolve().as_uri()+'?mode=ro',))
        db.execute('PRAGMA query_only=ON')
        version = db.execute('PRAGMA data_version').fetchone()
        db.execute('BEGIN')
        if db.execute('SELECT 1 FROM person_check_run').fetchone():
            raise FileExistsError('Review already prepared')
        generation, = db.execute("SELECT generation FROM idx.meta WHERE version=?",
                                 ('sface-2021dec-yunet-2023mar-v1',)).fetchone()
        stamp = index.stat()
        rows, pools = build(db, webroot)
        db.rollback()
        if expected_pools is not None and pools != tuple(expected_pools):
            raise ValueError('The eligible pools have changed')
        if save and rows:
            db.execute('DETACH DATABASE idx')
            db.execute('PRAGMA query_only=OFF')
            with db:
                db.execute('BEGIN IMMEDIATE')
                current = index.stat()
                if (version != db.execute('PRAGMA data_version').fetchone() or
                        (stamp.st_ino,stamp.st_mtime_ns) != (current.st_ino,current.st_mtime_ns)):
                    raise ValueError('Snapshot changed')
                db.execute('INSERT INTO person_check_run VALUES(1,?,?,1)', (generation, secrets.token_hex(16)))
                db.executemany('INSERT INTO person_check(position,face,photo,member,verify,stamp) VALUES(?,?,?,?,?,?)', rows)
        controls = sum(r[4] for r in rows)
        return dict(questions=len(rows)-controls, checks=controls, saved=bool(save and rows),
                    uncertainPool=pools[0], confidentPool=pools[1])


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--webroot', type=Path, required=True)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--save', action='store_true')
    parser.add_argument('--expected-pools', nargs=2, type=int, metavar=('UNCERTAIN', 'CONFIDENT'))
    args = parser.parse_args()
    print(json.dumps(prepare(args.webroot, args.db, args.save, args.expected_pools)))
