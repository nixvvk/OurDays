"""Tests for hosting.home_refs: moving, snapshotting and restoring event references."""
import json
import sqlite3
import unittest

from hosting import home_refs


def make_db():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        CREATE TABLE upload_events(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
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


def ev_json(eid, photo_ids, *, kind='day', media=None):
    media = media or {}
    photos = [{'id': pid, 'date': '2025-02-05T10:00:00', **({'media': media[pid]} if pid in media else {})}
              for pid in photo_ids]
    return json.dumps({'id': eid, 'kind': kind, 'title': eid, 'titleSource': 'auto',
                       'start': '2025-02-05', 'end': '2025-02-05', 'photos': photos, 'cover': photo_ids[0]})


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
            refs_undo = home_refs.move(db, before, after)

        self.assertEqual(refs_undo['rested'], 0)
        moved = home_refs.snapshot(db, {e1, e2, week})
        self.assertEqual({r[1] for r in moved['stacks']}, {week})
        self.assertEqual(len(moved['stacks']), 2)
        self.assertEqual([r[1] for r in moved['series']], [week])
        self.assertEqual([r[1] for r in moved['choices']], [week])
        self.assertEqual([(r[0], r[1], r[2]) for r in moved['votes']], [(10, week, 'upload-p1')])
        # Winning vote moved via UPDATE, never DELETE, so cover_examples survived intact.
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
            refs_undo = home_refs.move(db, before, after)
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

        # Same-side stack is NOT cut.
        with db:
            db.execute("INSERT INTO photo_stacks VALUES('s-ok',?,'upload-sun','upload-sun2','auto-1','[\"upload-sun\",\"upload-sun2\"]',0.1,'t','upload-sun')", (e1,))
        self.assertFalse(home_refs.would_cut(db, e1, split_map))

        # Cross-week stack IS cut.
        with db:
            db.execute("INSERT INTO photo_stacks VALUES('s-cut',?,'upload-sun','upload-mon','auto-1','[\"upload-sun\",\"upload-mon\"]',0.1,'t','upload-sun')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))
        with db:
            db.execute("DELETE FROM photo_stacks WHERE id='s-cut'")

        # Cross-week series IS cut.
        with db:
            db.execute("INSERT INTO series VALUES('ser-cut',?,'[\"upload-sun\",\"upload-mon\"]','open','t','','','','')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))
        with db:
            db.execute("DELETE FROM series WHERE id='ser-cut'")

        # Cross-week event_series_choices IS cut.
        with db:
            db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,'[\"upload-sun\",\"upload-mon\"]','[\"upload-sun\"]','keep','Lia',1,'t','event')", (e1,))
        self.assertTrue(home_refs.would_cut(db, e1, split_map))

    def test_undo_survives_album_auto_work_stacks_and_auto_covers(self):
        db = make_db()
        e1, e2 = 'uploaded-event-short-1', 'uploaded-event-short-2'
        week = 'uploaded-event-week-home-2025-02-03'
        before = {
            e1: ev_json(e1, ['upload-p1', 'upload-p2']),
            e2: ev_json(e2, ['upload-p3', 'upload-p4']),
        }
        after = {week: ev_json(week, ['upload-p1', 'upload-p2', 'upload-p3', 'upload-p4'])}
        with db:
            refs_undo = home_refs.move(db, before, after)

        # Album background passes run after Apply:
        # 1) automatic cover on week;
        # 2) automatic stack within e1's photos (should follow back to e1);
        # 3) automatic stack spanning e1 + e2 (should end on Undo);
        # 4) open series within e2's photos (should follow back to e2) and spanning e1+e2 (dropped).
        with db:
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
        self.assertEqual([(r[0], r[1]) for r in restored['series']], [('open-same', e2)])

    def test_undo_blocks_on_person_changes_after_apply(self):
        for kind, mutate in (
            ('cover_vote', lambda db, w: db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,'upload-p1','{}','Lia')", (w,))),
            ('series_choice', lambda db, w: db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,'[\"upload-p1\",\"upload-p2\"]','[\"upload-p1\"]','keep','Lia',1,'t','event')", (w,))),
            ('manual_stack', lambda db, w: db.execute("INSERT INTO photo_stacks VALUES('m1',?,'upload-p1','upload-p2','choice-1','[\"upload-p1\",\"upload-p2\"]',0.0,'t','upload-p1')", (w,))),
            ('stack_cover_picked', lambda db, w: db.execute("INSERT INTO photo_stacks VALUES('a1',?,'upload-p2','upload-p1','auto-20250206T000000','[\"upload-p2\",\"upload-p1\"]',0.05,'t','upload-p1')", (w,))),
            ('decided_series', lambda db, w: db.execute("INSERT INTO series VALUES('s1',?,'[\"upload-p1\",\"upload-p2\"]','done','t','t','Lia','','[\"upload-p1\"]')", (w,))),
        ):
            with self.subTest(kind=kind):
                db = make_db()
                e1, week = 'uploaded-event-short-1', 'uploaded-event-week-home-2025-02-03'
                before = {e1: ev_json(e1, ['upload-p1', 'upload-p2'])}
                after = {week: ev_json(week, ['upload-p1', 'upload-p2'])}
                with db:
                    refs_undo = home_refs.move(db, before, after)
                with db:
                    mutate(db, week)
                with self.assertRaises(home_refs.UndoBlocked) as err:
                    with db:
                        home_refs.restore(db, refs_undo, before, after)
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
                home_refs.move(db, before, after)
                db.execute('DELETE FROM upload_events WHERE id=?', (e1,))
                raise RuntimeError('simulated crash mid-apply')

        self.assertEqual(db.execute('SELECT id,payload FROM upload_events ORDER BY id').fetchall(), initial_events)
        self.assertEqual(home_refs.snapshot(db, {e1, week}), initial_refs)


if __name__ == '__main__':
    unittest.main()
