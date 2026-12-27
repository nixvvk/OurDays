"""Tests for hosting.home_refs and pure-SQLite home_rules regroup/apply/undo behaviour."""
import datetime as dt
import json
import sqlite3
import types
import unittest
from unittest.mock import patch

from hosting import home_refs, home_rules


def _test_stacks_follow(db, source, into, moved):
    try:
        from hosting.uploads import stacks_follow
        if stacks_follow is not _test_stacks_follow:
            return stacks_follow(db, source, into, moved)
    except ImportError:
        pass
    rows = db.execute('SELECT id,cover,alternate,members FROM photo_stacks WHERE event=?', (source,)).fetchall()
    moved = set(moved)
    touched = 0
    for ident, cover, alternate, members in rows:
        ids = json.loads(members) if members else [cover, alternate]
        if not moved.intersection(ids):
            continue
        touched += 1
        others = [i for i in ids if i != cover and (i in moved) == (cover in moved)]
        if not others:
            db.execute('DELETE FROM photo_stacks WHERE id=?', (ident,))
        else:
            db.execute('UPDATE photo_stacks SET event=?,alternate=?,members=? WHERE id=?',
                       (into if cover in moved else source, others[0], json.dumps([cover, *others]), ident))
    return touched


def make_db():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT NOT NULL, at TEXT NOT NULL);
        CREATE TABLE upload_events(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE trip_questions(photo TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE edits(id TEXT PRIMARY KEY, payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0, at TEXT NOT NULL DEFAULT '');
        CREATE TABLE photo_dates(photo TEXT PRIMARY KEY, source TEXT NOT NULL, target TEXT NOT NULL, at TEXT NOT NULL DEFAULT '');
        CREATE TABLE home_undo(token TEXT PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE admin_log(id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, action TEXT, photo TEXT, event TEXT, kind TEXT, admin TEXT);
        CREATE TABLE photo_stacks(
            id TEXT PRIMARY KEY, event TEXT NOT NULL, cover TEXT NOT NULL, alternate TEXT NOT NULL,
            batch TEXT NOT NULL, members TEXT NOT NULL DEFAULT '', score REAL,
            at TEXT NOT NULL DEFAULT '', picked TEXT NOT NULL DEFAULT '');
        CREATE TABLE series(
            id TEXT PRIMARY KEY, event TEXT NOT NULL, photos TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open',
            created_at TEXT NOT NULL, decided_at TEXT NOT NULL DEFAULT '', admin TEXT NOT NULL DEFAULT '',
            proposed TEXT NOT NULL DEFAULT '', kept TEXT NOT NULL DEFAULT '');
        CREATE TABLE event_series_choices(
            id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, photos TEXT NOT NULL, kept TEXT NOT NULL,
            action TEXT NOT NULL, admin TEXT NOT NULL, revision INTEGER NOT NULL, at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'event');
        CREATE TABLE event_cover_vote(
            id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT UNIQUE NOT NULL, photo TEXT NOT NULL,
            delta TEXT NOT NULL, actor TEXT NOT NULL);
        CREATE TABLE cover_examples(event TEXT PRIMARY KEY, version INTEGER, choices TEXT);
        CREATE TRIGGER forget_cover_choices AFTER DELETE ON event_cover_vote
        BEGIN DELETE FROM cover_examples WHERE event=OLD.event; END;
        CREATE TABLE automatic_cover(event TEXT PRIMARY KEY, photo TEXT, version INTEGER);
        CREATE TRIGGER expire_automatic AFTER INSERT ON event_cover_vote
        BEGIN DELETE FROM automatic_cover WHERE event=NEW.event; END;
    """)
    return db


def ev_json(eid, photo_ids, *, kind='day', media=None, dates=None, where=None, title_source='auto', extra=None):
    media = media or {}
    dates = dates or {}
    where = where or {}
    photos = []
    for pid in photo_ids:
        p = {'id': pid, 'date': dates.get(pid, '2025-02-05T10:00:00'), 'thumb': '/t/' + pid, 'people': []}
        if pid in media:
            p['media'] = media[pid]
        if pid in where and where[pid] is not None:
            p['lat'], p['lon'] = where[pid]
        photos.append(p)
    start = min(p['date'][:10] for p in photos)
    end = max(p['date'][:10] for p in photos)
    payload = {'id': eid, 'kind': kind, 'title': eid, 'titleSource': title_source, 'place': '', 'notes': '',
               'start': start, 'end': end, 'photos': photos, 'cover': photo_ids[0], 'hiddenPhotos': []}
    if extra:
        payload.update(extra)
    return json.dumps(payload)


def _fake_uploads_module():
    """Minimal stdlib-only stand-in for hosting.uploads so home_rules logic runs even without Pillow."""
    def located(p):
        return 'lat' in p and 'lon' in p and p['lat'] is not None and p['lon'] is not None

    def home_on(date, homes):
        day = date[:10]
        for h in homes:
            if h['from'] <= day <= h['until']:
                return h
        return None

    def distance(a, b):
        if not (located(a) and located(b)):
            return None
        return ((a['lat'] - b['lat']) ** 2 + (a['lon'] - b['lon']) ** 2) ** 0.5 * 111.0

    def whereabouts(p, homes, away_km):
        if not located(p):
            return ''
        h = home_on(p['date'], homes)
        if not h:
            return ''
        return 'home' if distance(p, h) <= away_km else 'away'

    def clean_homes(homes):
        out = []
        for h in homes:
            out.append({'id': h['id'], 'name': h.get('name', ''), 'place': h.get('place', ''),
                        'lat': float(h['lat']), 'lon': float(h['lon']),
                        'from': h.get('from') or '0001-01-01', 'until': h.get('until') or '9999-12-31'})
        return out

    return types.SimpleNamespace(
        whereabouts=whereabouts,
        NO_LOCATION='No location',
        trip_evidence=types.SimpleNamespace(metadata=lambda db: {}),
        located=located,
        home_on=home_on,
        distance=distance,
        family=lambda p: p.get('people', ()),
        clean_homes=clean_homes,
        stacks_follow=_test_stacks_follow,
    )


class _StubUploadStore:
    def __init__(self, db, mod):
        self.db = db
        self.mod = mod
        self.stacks_follow = _test_stacks_follow

    def events(self):
        return [json.loads(r) for (r,) in self.db.execute('SELECT payload FROM upload_events ORDER BY id')]

    def trip_settings(self, db=None):
        return [], 60

    def group_settings(self):
        return 300, True

    def country(self, p):
        return ''

    def country_from_place(self, place):
        return ''

    def auto_groups(self, photos, tag, *, rules, data=None, review=None, choices=None, inferred=None, reserved=None):
        homes, away_km, _bridge_km, weekly = rules
        groups = []
        weeks = {}
        pending = []
        used = set()
        for p in sorted(photos, key=lambda q: (q['date'], q['id'])):
            short = p['id'].removeprefix('upload-')
            d = dt.date.fromisoformat(p['date'][:10])
            h = self.mod.home_on(p['date'], homes)
            where = self.mod.whereabouts(p, homes, away_km)
            if where == 'home' and weekly:
                mon = d - dt.timedelta(days=d.weekday())
                ident = f"uploaded-event-week-{h['id']}-{mon.isoformat()}"
                if ident not in weeks:
                    weeks[ident] = {'id': ident, 'title': f'Family days · {mon.isoformat()}', 'place': '',
                                    'kind': 'day', 'photoIds': []}
                    groups.append(weeks[ident])
                weeks[ident]['photoIds'].append(short)
            elif where == 'away':
                groups.append({'id': '', 'title': 'Trip ' + p['date'][:10], 'place': 'Seaside',
                               'kind': 'trip', 'photoIds': [short]})
            elif not self.mod.located(p) and h and p['date'][:10] in (reserved or set()):
                pick = (choices or {}).get(p['id'])
                if pick:
                    used.add(p['id'])
                if pick == 'home' and weekly:
                    mon = d - dt.timedelta(days=d.weekday())
                    ident = f"uploaded-event-week-{h['id']}-{mon.isoformat()}"
                    if ident not in weeks:
                        weeks[ident] = {'id': ident, 'title': f'Family days · {mon.isoformat()}', 'place': '',
                                        'kind': 'day', 'photoIds': []}
                        groups.append(weeks[ident])
                    weeks[ident]['photoIds'].append(short)
                else:
                    groups.append({'id': '', 'title': 'Day ' + p['date'][:10], 'place': '', 'kind': 'day', 'photoIds': [short]})
                    if not pick:
                        pending.append({'photo': p['id'], 'date': p['date'], 'options': []})
            elif h and weekly:
                mon = d - dt.timedelta(days=d.weekday())
                ident = f"uploaded-event-week-{h['id']}-{mon.isoformat()}"
                if ident not in weeks:
                    weeks[ident] = {'id': ident, 'title': f'Family days · {mon.isoformat()}', 'place': '',
                                    'kind': 'day', 'photoIds': []}
                    groups.append(weeks[ident])
                weeks[ident]['photoIds'].append(short)
            else:
                groups.append({'id': '', 'title': 'Day ' + p['date'][:10], 'place': '', 'kind': 'day', 'photoIds': [short]})
        if review is not None:
            review.update(pending=pending, used=used, short=[])
        return groups


class HomeRefsTests(unittest.TestCase):
    def test_move_and_exact_undo_with_stacks_series_choices_votes_and_video(self):
        db = make_db()
        e1 = 'uploaded-event-short-1'
        e2 = 'uploaded-event-short-2'
        week = 'uploaded-event-week-home-2025-02-03'
        before = {
            e1: ev_json(e1, ['upload-p1', 'upload-p2', 'upload-v1', 'upload-v2'],
                        media={'upload-v1': 'video', 'upload-v2': 'video'}),
            e2: ev_json(e2, ['upload-p3', 'upload-p4']),
        }
        after = {
            week: ev_json(week, ['upload-p1', 'upload-p2', 'upload-v1', 'upload-v2', 'upload-p3', 'upload-p4'],
                          media={'upload-v1': 'video', 'upload-v2': 'video'}),
        }
        with db:
            db.execute("INSERT INTO photo_stacks VALUES('st-photo',?, 'upload-p1','upload-p2','auto-20250205T100000','[\"upload-p1\",\"upload-p2\"]',0.05,'2025-02-05','upload-p1')", (e1,))
            db.execute("INSERT INTO photo_stacks VALUES('st-video',?, 'upload-v1','upload-v2','video-123','[\"upload-v1\",\"upload-v2\"]',0.0,'2025-02-05','upload-v1')", (e1,))
            db.execute("INSERT INTO series VALUES('ser-1',?,'[\"upload-p3\",\"upload-p4\"]','done','2025-02-05','2025-02-06','Lia','','[\"upload-p3\"]')", (e2,))
            db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,'[\"upload-p3\",\"upload-p4\"]','[\"upload-p3\"]','keep','Lia',1,'2025-02-06','event')", (e2,))
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(10,?,'upload-p1','{}','Lia')", (e1,))
            db.execute("INSERT INTO cover_examples VALUES(?,1,'[\"upload-p1\",\"upload-p2\"]')", (e1,))
            db.execute("INSERT INTO automatic_cover VALUES(?,'upload-p3',2)", (e2,))

        initial = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual(home_refs.rested_covers(db, before, after), 0)

        with db:
            refs_undo = home_refs.move(db, before, after, stacks_follow_fn=_test_stacks_follow)

        self.assertEqual(refs_undo['rested'], 0)
        moved = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual({r[1] for r in moved['stacks']}, {week})
        self.assertEqual(len(moved['stacks']), 2)
        self.assertEqual([r[1] for r in moved['series']], [week])
        self.assertEqual([r[1] for r in moved['choices']], [week])
        self.assertEqual([(r[0], r[1], r[2]) for r in moved['votes']], [(10, week, 'upload-p1')])
        self.assertEqual(moved['examples'], [[week, 1, '["upload-p1","upload-p2"]']])
        self.assertEqual(moved['autoCovers'], [])

        with db:
            home_refs.restore(db, refs_undo, before, after)
        self.assertEqual(home_refs.snapshot(db, {e1, e2, week}), initial)

    def test_two_cover_votes_in_one_week_keep_newest_and_restore_both(self):
        db = make_db()
        e1 = 'uploaded-event-short-1'
        e2 = 'uploaded-event-short-2'
        week = 'uploaded-event-week-home-2025-02-03'
        before = {
            e1: ev_json(e1, ['upload-p1']),
            e2: ev_json(e2, ['upload-p2']),
            week: ev_json(week, ['upload-p3']),
        }
        after = {week: ev_json(week, ['upload-p1', 'upload-p2', 'upload-p3'])}
        with db:
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(5,?,'upload-p3','{\"a\":1}','Mum')", (week,))
            db.execute("INSERT INTO cover_examples VALUES(?,1,'[\"upload-p3\"]')", (week,))
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(12,?,'upload-p1','{\"b\":2}','Dad')", (e1,))
            db.execute("INSERT INTO cover_examples VALUES(?,2,'[\"upload-p1\"]')", (e1,))
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(8,?,'upload-p2','{\"c\":3}','Lia')", (e2,))
            db.execute("INSERT INTO cover_examples VALUES(?,3,'[\"upload-p2\"]')", (e2,))

        initial = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual(home_refs.rested_covers(db, before, after), 2)

        with db:
            refs_undo = home_refs.move(db, before, after, stacks_follow_fn=_test_stacks_follow)
        self.assertEqual(refs_undo['rested'], 2)
        post = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual([(r[0], r[1], r[2], r[4]) for r in post['votes']], [(12, week, 'upload-p1', 'Dad')])
        self.assertEqual(post['examples'], [[week, 2, '["upload-p1"]']])

        with db:
            home_refs.restore(db, refs_undo, before, after)
        self.assertEqual(home_refs.snapshot(db, {e1, e2, week}), initial)

    def test_would_cut_detects_cross_week_stack_series_and_choice(self):
        db = make_db()
        e1 = 'uploaded-event-span'
        w1, w2 = 'uploaded-event-week-1', 'uploaded-event-week-2'
        split_map = {'upload-sun': w1, 'upload-mon': w2, 'upload-sun2': w1}

        with db:
            db.execute("INSERT INTO photo_stacks VALUES('s-ok',?,'upload-sun','upload-sun2','auto-1','[\"upload-sun\",\"upload-sun2\"]',0.1,'t','upload-sun')", (e1,))
        self.assertFalse(home_refs.would_cut(db, e1, split_map))

        with db:
            db.execute("INSERT INTO photo_stacks VALUES('s-cut',?,'upload-sun','upload-mon','auto-1','[\"upload-sun\",\"upload-mon\"]',0.1,'t','upload-sun')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))
        with db:
            db.execute("DELETE FROM photo_stacks WHERE id='s-cut'")

        with db:
            db.execute("INSERT INTO series VALUES('ser-cut',?,'[\"upload-sun\",\"upload-mon\"]','open','t','','','','')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))
        with db:
            db.execute("DELETE FROM series WHERE id='ser-cut'")

        with db:
            db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,'[\"upload-sun\",\"upload-mon\"]','[\"upload-sun\"]','keep','Lia',1,'t','event')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))

    def test_undo_survives_album_auto_work_and_open_to_gone_series(self):
        db = make_db()
        e1, e2 = 'uploaded-event-short-1', 'uploaded-event-short-2'
        week = 'uploaded-event-week-home-2025-02-03'
        before = {
            e1: ev_json(e1, ['upload-p1', 'upload-p2']),
            e2: ev_json(e2, ['upload-p3', 'upload-p4']),
        }
        after = {week: ev_json(week, ['upload-p1', 'upload-p2', 'upload-p3', 'upload-p4'])}
        with db:
            db.execute("INSERT INTO series VALUES('pre-open',?,'[\"upload-p1\",\"upload-p2\"]','open','t0','','','','')", (e1,))
            refs_undo = home_refs.move(db, before, after, stacks_follow_fn=_test_stacks_follow)

        with db:
            # Album closes pre-existing open series to 'gone', adds a late 'gone' series,
            # adds automatic cover, automatic stacks and open series.
            db.execute("UPDATE series SET state='gone',decided_at='t2' WHERE id='pre-open'")
            db.execute("INSERT INTO series VALUES('late-gone',?,'[\"upload-p1\",\"upload-p3\"]','gone','t1','t2','','','')", (week,))
            db.execute("INSERT INTO automatic_cover VALUES(?,'upload-p1',3)", (week,))
            db.execute("INSERT INTO photo_stacks VALUES('auto-same',?,'upload-p1','upload-p2','auto-20250206T000000','[\"upload-p1\",\"upload-p2\"]',0.08,'t','upload-p1')", (week,))
            db.execute("INSERT INTO photo_stacks VALUES('auto-split',?,'upload-p2','upload-p3','scene-0123456789abcdef01234567','[\"upload-p2\",\"upload-p3\"]',0.09,'t','upload-p2')", (week,))
            db.execute("INSERT INTO series VALUES('open-same',?,'[\"upload-p3\",\"upload-p4\"]','open','t','','','','')", (week,))
            db.execute("INSERT INTO series VALUES('open-split',?,'[\"upload-p1\",\"upload-p4\"]','open','t','','','','')", (week,))

        with db:
            home_refs.restore(db, refs_undo, before, after)

        restored = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual(restored['autoCovers'], [])
        self.assertEqual([(r[0], r[1], r[2], r[3]) for r in restored['stacks']],
                         [('auto-same', e1, 'upload-p1', 'upload-p2')])
        self.assertEqual([(r[0], r[1], r[3]) for r in restored['series']],
                         [('open-same', e2, 'open'), ('pre-open', e1, 'open')])

    def test_undo_blocks_on_person_changes_after_apply(self):
        for kind, mutate in (
            ('cover_vote', lambda db, w: db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,'upload-p1','{}','Lia')", (w,))),
            ('series_choice', lambda db, w: db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,'[\"upload-p1\",\"upload-p2\"]','[\"upload-p1\"]','keep','Lia',1,'t','event')", (w,))),
            ('manual_stack', lambda db, w: db.execute("INSERT INTO photo_stacks VALUES('m1',?,'upload-p1','upload-p2','choice-1','[\"upload-p1\",\"upload-p2\"]',0.0,'t','upload-p1')", (w,))),
            ('stack_cover_picked', lambda db, w: db.execute("INSERT INTO photo_stacks VALUES('a1',?,'upload-p2','upload-p1','auto-20250206T000000','[\"upload-p2\",\"upload-p1\"]',0.05,'t','upload-p1')", (w,))),
            ('decided_series_done', lambda db, w: db.execute("INSERT INTO series VALUES('s1',?,'[\"upload-p1\",\"upload-p2\"]','done','t','t','Lia','','[\"upload-p1\"]')", (w,))),
            ('decided_series_skipped', lambda db, w: db.execute("INSERT INTO series VALUES('s2',?,'[\"upload-p1\",\"upload-p2\"]','skipped','t','t','Lia','','')", (w,))),
        ):
            with self.subTest(kind=kind):
                db = make_db()
                e1, week = 'uploaded-event-short-1', 'uploaded-event-week-home-2025-02-03'
                before = {e1: ev_json(e1, ['upload-p1', 'upload-p2'])}
                after = {week: ev_json(week, ['upload-p1', 'upload-p2'])}
                with db:
                    refs_undo = home_refs.move(db, before, after, stacks_follow_fn=_test_stacks_follow)
                with db:
                    mutate(db, week)
                with self.assertRaises(home_refs.UndoBlocked) as err:
                    with db:
                        home_refs.restore(db, refs_undo, before, after)
                self.assertTrue(getattr(err.exception, 'user_message', False))
                self.assertTrue(str(err.exception))

    def test_apply_is_atomic_on_mid_transaction_error(self):
        db = make_db()
        e1, week = 'uploaded-event-short-1', 'uploaded-event-week-home-2025-02-03'
        before = {e1: ev_json(e1, ['upload-p1', 'upload-p2'])}
        after = {week: ev_json(week, ['upload-p1', 'upload-p2'])}
        with db:
            db.execute("INSERT INTO upload_events VALUES(?,?)", (e1, before[e1]))
            db.execute("INSERT INTO photo_stacks VALUES('st-1',?,'upload-p1','upload-p2','auto-1','[\"upload-p1\",\"upload-p2\"]',0.05,'t','upload-p1')", (e1,))
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(7,?,'upload-p1','{}','Lia')", (e1,))
            db.execute("INSERT INTO cover_examples VALUES(?,1,'[\"upload-p1\"]')", (e1,))
        initial_events = db.execute('SELECT id,payload FROM upload_events ORDER BY id').fetchall()
        initial_refs = home_refs.snapshot(db, {e1, week})

        with self.assertRaises(RuntimeError):
            with db:
                home_refs.move(db, before, after, stacks_follow_fn=_test_stacks_follow)
                db.execute('DELETE FROM upload_events WHERE id=?', (e1,))
                raise RuntimeError('simulated crash mid-apply')

        self.assertEqual(db.execute('SELECT id,payload FROM upload_events ORDER BY id').fetchall(), initial_events)
        self.assertEqual(home_refs.snapshot(db, {e1, week}), initial_refs)


class HomeRulesShortHomeStubTests(unittest.TestCase):
    """Stdlib-only tests of home_rules.regroup and home_rules.change with a minimal uploads stub."""

    def _setup(self):
        db = make_db()
        mod = _fake_uploads_module()
        store = _StubUploadStore(db, mod)
        admin = types.SimpleNamespace(store=types.SimpleNamespace(uploads=store), hidden_ids=lambda: set(),
                                      actor=types.SimpleNamespace(name='Lia'), cache_key='k')
        rule = {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview', 'lat': 10.0, 'lon': 10.0, 'from': None, 'until': None}],
                'grouping': {'awayKm': 60, 'bridgeKm': 300, 'weeklyHomeGroups': True}}
        return db, mod, store, admin, rule

    def test_short_home_events_join_kept_reasons_rested_covers_place_and_undo(self):
        db, mod, store, admin, rule = self._setup()
        home = (10.0, 10.0)
        away = (40.0, 40.0)
        with db:
            # 1) Short home event with video + photo stack + older cover vote.
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-short-1', ev_json(
                'uploaded-event-short-1', ['upload-v1', 'upload-p1', 'upload-p2'],
                media={'upload-v1': 'video'},
                dates={'upload-v1': '2025-02-04T09:00:00', 'upload-p1': '2025-02-04T10:00:00', 'upload-p2': '2025-02-04T10:01:00'},
                where={'upload-v1': home, 'upload-p1': home, 'upload-p2': home})))
            db.execute("INSERT INTO photo_stacks VALUES('st1','uploaded-event-short-1','upload-p1','upload-p2','auto-1','[\"upload-p1\",\"upload-p2\"]',0.1,'t','upload-p1')")
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(5,'uploaded-event-short-1','upload-p1','{}','Mum')")
            db.execute("INSERT INTO cover_examples VALUES('uploaded-event-short-1',1,'[\"upload-p1\"]')")

            # 2) Second short home event same week with newer cover vote.
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-short-2', ev_json(
                'uploaded-event-short-2', ['upload-p3'],
                dates={'upload-p3': '2025-02-06T11:00:00'}, where={'upload-p3': home})))
            db.execute("INSERT INTO event_cover_vote(id,event,photo,delta,actor) VALUES(9,'uploaded-event-short-2','upload-p3','{}','Dad')")
            db.execute("INSERT INTO cover_examples VALUES('uploaded-event-short-2',2,'[\"upload-p3\"]')")

            # 3) Sun-Mon spanning short home event whose stack would be cut -> stays out (splitStack).
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-span-cut', ev_json(
                'uploaded-event-span-cut', ['upload-sun', 'upload-mon'],
                dates={'upload-sun': '2025-02-09T23:50:00', 'upload-mon': '2025-02-10T00:10:00'},
                where={'upload-sun': home, 'upload-mon': home})))
            db.execute("INSERT INTO photo_stacks VALUES('st-cut','uploaded-event-span-cut','upload-sun','upload-mon','auto-1','[\"upload-sun\",\"upload-mon\"]',0.1,'t','upload-sun')")

            # 4) No-location referenced short event -> stays out (noLocation).
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-noloc', ev_json(
                'uploaded-event-noloc', ['upload-n1', 'upload-n2'],
                dates={'upload-n1': '2025-02-05T12:00:00', 'upload-n2': '2025-02-05T12:01:00'})))
            db.execute("INSERT INTO photo_stacks VALUES('st-nl','uploaded-event-noloc','upload-n1','upload-n2','auto-1','[\"upload-n1\",\"upload-n2\"]',0.1,'t','upload-n1')")

            # 5) Person-edited short home event -> stays out (edited).
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-edited', ev_json(
                'uploaded-event-edited', ['upload-e1'], dates={'upload-e1': '2025-02-05T15:00:00'},
                where={'upload-e1': home}, title_source='person')))

            # 6) Kept trip + unlocated photo on the trip day (open trip question for `place`).
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-trip', ev_json(
                'uploaded-event-trip', ['upload-t1'], kind='trip', dates={'upload-t1': '2025-02-20T10:00:00'},
                where={'upload-t1': away}, title_source='person')))
            db.execute('INSERT INTO upload_events VALUES(?,?)', ('uploaded-event-ask', ev_json(
                'uploaded-event-ask', ['upload-q1'], dates={'upload-q1': '2025-02-20T14:00:00'})))

        with patch.dict('sys.modules', {'hosting.uploads': mod, 'uploads': mod}):
            # Save the rule first without applying short-home rule, then verify `place` succeeds
            # while short home events exist (include_referenced_home=False).
            with db:
                db.execute("INSERT INTO settings VALUES('grouping.custom',?, 't0')", (json.dumps(rule),))
            qs = home_rules.questions(admin, db)
            self.assertEqual([q['photo'] for q in qs], ['upload-q1'])
            with db:
                placed = home_rules.change(admin, db, 'place', {'choices': {'upload-q1': 'home'}}, 't1')
            self.assertEqual(placed['placed'], ['upload-q1'])
            # Short home events stayed untouched by `place`.
            ids_after_place = {r[0] for r in db.execute('SELECT id FROM upload_events')}
            self.assertIn('uploaded-event-short-1', ids_after_place)
            self.assertIn('uploaded-event-short-2', ids_after_place)

            # Now Preview with full rule.
            preview = home_rules.change(admin, db, 'preview', rule, 't2')
            self.assertEqual(preview['shortHomeJoined'], 2)
            self.assertEqual(preview['restedCovers'], 1)
            self.assertEqual({(r['id'], r['reason']) for r in preview['shortHomeKept']}, {
                ('uploaded-event-span-cut', 'splitStack'),
                ('uploaded-event-noloc', 'noLocation'),
                ('uploaded-event-edited', 'edited'),
            })

            # Apply in one transaction.
            before_events = dict(db.execute('SELECT id,payload FROM upload_events'))
            before_refs = home_refs.snapshot(db, set(before_events) | {f"uploaded-event-week-{home_rules.digest('nest')[:16]}-2025-02-03"})
            with db:
                applied = home_rules.change(admin, db, 'apply', dict(rule, ticket=preview['ticket']), 't3')
            week_id = f"uploaded-event-week-{home_rules.digest('nest')[:16]}-2025-02-03"
            week_payload = json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?', (week_id,)).fetchone()[0])
            # Still photo preferred over video as default cover.
            self.assertEqual(week_payload['cover'], 'upload-p1')
            # Newer cover vote (id 9) stayed; stack moved to week.
            self.assertEqual(db.execute('SELECT id,event,photo FROM event_cover_vote WHERE event=?', (week_id,)).fetchall(),
                             [(9, week_id, 'upload-p3')])
            self.assertEqual(db.execute('SELECT event FROM photo_stacks WHERE id=?', ('st1',)).fetchone(), (week_id,))
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='overview.shortHomeOfferDone'").fetchone(), ('true',))

            # New import into week blocks Undo with clear user-facing UndoBlocked message.
            saved_week = db.execute('SELECT payload FROM upload_events WHERE id=?', (week_id,)).fetchone()[0]
            with db:
                grown = json.loads(saved_week)
                grown['photos'].append({'id': 'upload-late', 'date': '2025-02-07T10:00:00', 'thumb': '/t/late', 'people': []})
                db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(grown), week_id))
            with self.assertRaises(home_refs.UndoBlocked) as err:
                with db:
                    home_rules.change(admin, db, 'undo', {'undo': applied['undo']}, 't4')
            self.assertIn('new import', str(err.exception))

            # Restore week row and confirm exact Undo succeeds.
            with db:
                db.execute('UPDATE upload_events SET payload=? WHERE id=?', (saved_week, week_id))
            with db:
                home_rules.change(admin, db, 'undo', {'undo': applied['undo']}, 't5')
            self.assertEqual(dict(db.execute('SELECT id,payload FROM upload_events')), before_events)
            self.assertEqual(home_refs.snapshot(db, set(before_events) | {week_id}), before_refs)
            self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='overview.shortHomeOfferDone'").fetchone())


if __name__ == '__main__':
    unittest.main()
