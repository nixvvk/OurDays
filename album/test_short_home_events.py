"""Real-store tests for short home events joining their week with stacks, series, covers and videos."""
import json
import unittest
from unittest.mock import patch

from hosting import cover_evidence, cover_rounds, home_refs, home_rules
from hosting.shared_edits import opened
from test_admin_base import AdminBase, HAVE_IMAGES, checked


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif (.venv-upload)')
class ShortHomeEventsTests(AdminBase):
    """Uses the real SQLite schema, triggers, Store, UploadStore and Admin routes/methods."""
    uploads = True

    def setUp(self):
        super().setUp()
        self.server.uploads.available = True
        self.server.uploads.processing_handlers.clear()
        self.server.uploads.ocr_function = lambda _path: {'suspected': False, 'reason': ''}
        self.login()

    def _import_shots(self, photos):
        import io
        store = self.server.uploads
        batch = store.create_import({'source': 'folder', 'library': 'TestBox', 'sender': 'ben'})['id']
        ids = []
        for n, data in enumerate(photos):
            ids.append('upload-' + store.receive(batch, str(n), 'picture.jpg', io.BytesIO(data), len(data))['id'])
        checked(store, batch)
        store.import_finish(batch, {'photos': [{'id': str(n), 'members': ['ben']} for n in range(len(photos))]})
        return batch, ids

    def _snap_events(self):
        with opened(self.server.uploads.db) as db:
            return dict(db.execute('SELECT id,payload FROM upload_events ORDER BY id'))

    def _snap_refs(self):
        with opened(self.server.uploads.db) as db:
            ids = {r[0] for r in db.execute('SELECT id FROM upload_events')}
            ids |= home_refs.referenced_events(db)
            ids |= {r[0] for r in db.execute('SELECT event FROM automatic_cover')}
            ids |= {r[0] for r in db.execute('SELECT event FROM cover_examples')}
            return home_refs.snapshot(db, ids)

    def test_short_home_events_with_stack_series_vote_video_and_auto_work_undo(self):
        from hosting.uploads import save_homes
        from test_uploads import photo_at

        u = self.server.uploads
        admin = self.server.admin
        api = '/api/admin/homes'
        home = (10.0, 10.0)
        rule = {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview, Homeland', 'lat': 10.0, 'lon': 10.0}],
                'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300}}
        save_homes(u.db, {'homes': []})

        # Create two short home events in the same week (Mon 3 Feb and Wed 5 Feb 2025)
        # using real imports, then add a real video item + video twin stack, photo stack,
        # series, series choice, cover votes on both events, and an automatic cover.
        _, ids1 = self._import_shots([
            photo_at(10, '2025-02-03T10:00:00', home),
            photo_at(12, '2025-02-03T10:02:00', home),
        ])
        _, ids2 = self._import_shots([
            photo_at(20, '2025-02-05T14:00:00', home),
            photo_at(22, '2025-02-05T14:02:00', home),
        ])
        events = {i: json.loads(raw) for i, raw in self._snap_events().items()}
        e1 = next(k for k, e in events.items() if ids1[0] in [p['id'] for p in e['photos']])
        e2 = next(k for k, e in events.items() if ids2[0] in [p['id'] for p in e['photos']])
        self.assertNotEqual(e1, e2)

        # Put a real video item into e1 before its still photos so default-cover preference is tested too.
        video_id = 'upload-video01'
        twin_id = 'upload-video02'
        with opened(u.db) as db:
            ev1 = json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?', (e1,)).fetchone()[0])
            ev1['photos'] = [
                {'id': video_id, 'date': '2025-02-03T09:00:00', 'lat': 10.0, 'lon': 10.0, 'media': 'video',
                 'src': '/api/upload-media/video01/full', 'preview': '/api/upload-media/video01/preview',
                 'thumb': '/api/upload-media/video01/thumb', 'play': '/api/upload-media/video01/play',
                 'seconds': 6.0, 'width': 1280, 'height': 720, 'people': ['Ben']},
                {'id': twin_id, 'date': '2025-02-03T09:00:05', 'lat': 10.0, 'lon': 10.0, 'media': 'video',
                 'src': '/api/upload-media/video02/full', 'preview': '/api/upload-media/video02/preview',
                 'thumb': '/api/upload-media/video02/thumb', 'play': '/api/upload-media/video02/play',
                 'seconds': 6.0, 'width': 1280, 'height': 720, 'people': ['Ben']},
                *ev1['photos'],
            ]
            db.execute('UPDATE upload_events SET payload=? WHERE id=?', (json.dumps(ev1), e1))
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-photo', e1, ids1[0], ids1[1], 'auto-20250203T100000', json.dumps(ids1), 0.05, '2025-02-03', ids1[0]))
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-video', e1, video_id, twin_id, 'video-twin', json.dumps([video_id, twin_id]), 0.0, '2025-02-03', video_id))
            db.execute("INSERT INTO series(id,event,photos,state,created_at) VALUES(?,?,?,?,?)",
                       ('ser-open', e2, json.dumps(ids2), 'open', '2025-02-05'))
            db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,?,?,?,?,?,?,?)",
                       (e2, json.dumps(ids2), json.dumps(ids2[:1]), 'keep', 'Lia', 1, '2025-02-05', 'event'))
            # Real cover_evidence.vote writes both event_cover_vote and cover_examples.
            picks1 = [p for p in ev1['photos'] if p['id'] in ids1]
            cover_evidence.vote(db, e1, ids1[0], picks1, {p['id']: (0.5, 0.5, 0.5, 0.5) for p in picks1}, 'Mum')
            ev2 = json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?', (e2,)).fetchone()[0])
            cover_evidence.vote(db, e2, ids2[1], ev2['photos'], {p['id']: (0.5, 0.5, 0.5, 0.5) for p in ev2['photos']}, 'Dad')
            cover_rounds.update(db, e1, ids1[1])

        before_events = self._snap_events()
        before_refs = self._snap_refs()

        code, preview = self.request(api + '/preview', rule)
        self.assertEqual(code, 200, preview)
        self.assertEqual(preview['shortHomeJoined'], 2)
        self.assertEqual(preview['restedCovers'], 1)
        self.assertEqual(self._snap_events(), before_events)

        code, applied = self.request(api + '/apply', dict(rule, ticket=preview['ticket']))
        self.assertEqual(code, 200, applied)

        after_events = {i: json.loads(raw) for i, raw in self._snap_events().items()}
        week_id = next(k for k in after_events if k.startswith('uploaded-event-week-'))
        week = after_events[week_id]
        self.assertEqual(len(week['photos']), 6)
        # Still photo preferred over video as default cover in payload.
        self.assertNotEqual(week['cover'], video_id)
        self.assertNotEqual(week['cover'], twin_id)

        with opened(u.db) as db:
            # Both photo and video twin stacks moved to the week; newer cover vote (e2 -> ids2[1]) won.
            self.assertEqual({r[0]: r[1] for r in db.execute('SELECT id,event FROM photo_stacks')},
                             {'st-photo': week_id, 'st-video': week_id})
            self.assertEqual(db.execute('SELECT event,photo,actor FROM event_cover_vote').fetchall(),
                             [(week_id, ids2[1], 'Dad')])
            self.assertEqual(db.execute('SELECT event FROM cover_examples').fetchall(), [(week_id,)])
            self.assertEqual(db.execute('SELECT event FROM series WHERE id=?', ('ser-open',)).fetchone(), (week_id,))
            self.assertEqual(db.execute('SELECT event FROM event_series_choices').fetchall(), [(week_id,)])

        # Run album's own automatic work on the new week:
        # 1) automatic cover via cover_rounds.update
        # 2) automatic stacks via admin.stack_run()
        # 3) admin.series_list() quietly closing both ser-open and a late open series to 'gone'
        with opened(u.db) as db:
            cover_rounds.update(db, week_id, ids1[0])
            db.execute("INSERT INTO series(id,event,photos,state,created_at) VALUES(?,?,?,?,?)",
                       ('ser-late-gone', week_id, json.dumps(['upload-missing1', 'upload-missing2']), 'open', '2025-02-06'))
            # Mark one photo of ser-open purged so admin.series_list() closes ser-open -> 'gone' itself.
            db.execute("INSERT INTO admin_purged(photo,event,kind,at) VALUES(?,?,'album','2025-02-07')", (ids2[1], week_id))
        admin.stack_run()
        admin.series_list()
        with opened(u.db) as db:
            self.assertEqual(db.execute("SELECT state FROM series WHERE id='ser-late-gone'").fetchone(), ('gone',))
            self.assertEqual(db.execute("SELECT state FROM series WHERE id='ser-open'").fetchone(), ('gone',))
            db.execute("DELETE FROM admin_purged WHERE photo=?", (ids2[1],))

        # Undo MUST survive all of the album's own automatic work and restore exact pre-Apply state.
        code, undone = self.request(api + '/undo', {'undo': applied['undo']})
        self.assertEqual(code, 200, undone)
        self.assertEqual(self._snap_events(), before_events)
        self.assertEqual(self._snap_refs(), before_refs)

    def test_short_home_event_joins_existing_untouched_week_and_non_cutting_span_splits(self):
        from hosting.uploads import save_homes
        from test_uploads import photo_at

        u = self.server.uploads
        api = '/api/admin/homes'
        home = (10.0, 10.0)
        rule = {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview, Homeland', 'lat': 10.0, 'lon': 10.0}],
                'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300}}
        # Start with homes enabled so the first import creates an untouched auto week event,
        # then disable homes briefly to create a short event in the same week and a Sun-Mon span.
        save_homes(u.db, rule)
        _, w_ids = self._import_shots([photo_at(15, '2025-03-04T10:00:00', home), photo_at(17, '2025-03-04T10:05:00', home)])
        save_homes(u.db, {'homes': []})
        _, s_ids = self._import_shots([photo_at(25, '2025-03-06T12:00:00', home), photo_at(27, '2025-03-06T12:05:00', home)])
        # Sun 16 Mar + Mon 17 Mar with a cover vote on Sun (NO cross-week stack/series -> splits cleanly).
        _, span_ids = self._import_shots([photo_at(35, '2025-03-16T22:00:00', home), photo_at(37, '2025-03-17T08:00:00', home)])

        def owner_of(pid):
            for k, raw in self._snap_events().items():
                if any(p['id'] == pid for p in json.loads(raw)['photos']):
                    return k
            raise AssertionError(pid)

        existing_week = owner_of(w_ids[0])
        short_ev = owner_of(s_ids[0])
        span_ev = owner_of(span_ids[0])
        self.assertTrue(existing_week.startswith('uploaded-event-week-'))
        self.assertFalse(short_ev.startswith('uploaded-event-week-'))
        with opened(u.db) as db:
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-week', existing_week, w_ids[0], w_ids[1], 'auto-1', json.dumps(w_ids), 0.1, 't', w_ids[0]))
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-short', short_ev, s_ids[0], s_ids[1], 'auto-1', json.dumps(s_ids), 0.1, 't', s_ids[0]))
            span_photos = json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?', (span_ev,)).fetchone()[0])['photos']
            cover_evidence.vote(db, span_ev, span_ids[0], span_photos, {p['id']: (0.5, 0.5, 0.5, 0.5) for p in span_photos}, 'Lia')

        before_events = self._snap_events()
        before_refs = self._snap_refs()

        code, p = self.request(api + '/preview', rule)
        self.assertEqual(code, 200, p)
        # short_ev + span_ev both joined (existing_week is already a week, not counted as short).
        self.assertEqual(p['shortHomeJoined'], 2)
        self.assertEqual(p['shortHomeKept'], [])

        code, applied = self.request(api + '/apply', dict(rule, ticket=p['ticket']))
        self.assertEqual(code, 200, applied)
        # short_ev joined the week together with existing_week; both stacks live in that week.
        week_after = owner_of(w_ids[0])
        self.assertEqual(owner_of(s_ids[0]), week_after)
        # Sun-Mon event split into two distinct weeks and its cover vote followed Sun's photo.
        sun_week, mon_week = owner_of(span_ids[0]), owner_of(span_ids[1])
        self.assertNotEqual(sun_week, mon_week)
        with opened(u.db) as db:
            self.assertEqual({r[0]: r[1] for r in db.execute('SELECT id,event FROM photo_stacks')},
                             {'st-week': week_after, 'st-short': week_after})
            self.assertEqual(db.execute('SELECT event,photo FROM event_cover_vote').fetchall(), [(sun_week, span_ids[0])])

        code, undone = self.request(api + '/undo', {'undo': applied['undo']})
        self.assertEqual(code, 200, undone)
        self.assertEqual(self._snap_events(), before_events)
        self.assertEqual(self._snap_refs(), before_refs)

    def test_split_stack_no_location_edited_place_and_undo_blockers(self):
        from hosting.uploads import save_homes
        from test_uploads import photo_at

        u = self.server.uploads
        admin = self.server.admin
        api = '/api/admin/homes'
        home = (10.0, 10.0)
        away = (40.0, 40.0)
        rule = {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview, Homeland', 'lat': 10.0, 'lon': 10.0}],
                'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300}}
        save_homes(u.db, {'homes': []})

        # Short home event with stack (should join) + Sun-Mon spanning event with cross-week stack (stays out: splitStack)
        # + no-location referenced event (stays out: noLocation) + edited home event (stays out: edited)
        # + kept trip + unlocated photo on trip day (open trip question for `place`).
        _, j_ids = self._import_shots([photo_at(11, '2025-02-04T10:00:00', home), photo_at(13, '2025-02-04T10:05:00', home)])
        _, s_ids = self._import_shots([photo_at(21, '2025-02-09T23:50:00', home), photo_at(23, '2025-02-10T00:05:00', home)])
        _, n_ids = self._import_shots([photo_at(31, '2025-02-05T10:00:00'), photo_at(33, '2025-02-05T10:05:00')])
        _, ed_ids = self._import_shots([photo_at(41, '2025-02-06T10:00:00', home)])
        _, tr_ids = self._import_shots([photo_at(51, '2025-02-20T10:00:00', away), photo_at(53, '2025-02-20T11:00:00', away)])

        def owner_of(pid):
            for k, raw in self._snap_events().items():
                if any(p['id'] == pid for p in json.loads(raw)['photos']):
                    return k
            raise AssertionError(pid)

        e_join, e_span, e_noloc, e_edit, e_trip = (owner_of(x[0]) for x in (j_ids, s_ids, n_ids, ed_ids, tr_ids))
        with opened(u.db) as db:
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-join', e_join, j_ids[0], j_ids[1], 'auto-1', json.dumps(j_ids), 0.1, 't', j_ids[0]))
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-span', e_span, s_ids[0], s_ids[1], 'auto-1', json.dumps(s_ids), 0.1, 't', s_ids[0]))
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-noloc', e_noloc, n_ids[0], n_ids[1], 'auto-1', json.dumps(n_ids), 0.1, 't', n_ids[0]))
            db.execute("UPDATE upload_events SET payload=json_set(payload,'$.kind','trip') WHERE id=?", (e_trip,))
        self.server.store.save(e_edit, {'revision': 0, 'title': 'Garden tea'})
        self.server.store.save(e_trip, {'revision': 0, 'title': 'Seaside'})
        # Now import an unlocated photo on the trip day with homes saved so it forms its own open trip question.
        save_homes(u.db, rule)
        _, q_ids = self._import_shots([photo_at(61, '2025-02-20T14:00:00')])
        with opened(u.db) as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('grouping.custom',?,'t0')", (json.dumps(rule),))

        # Addition #1: `questions()` and `place` must NOT touch short home events or fail `placed_only`.
        code, placed = self.request(api + '/place', {'choices': {q_ids[0]: 'kept:' + e_trip}})
        self.assertEqual(code, 200, placed)
        self.assertEqual(placed['placed'], [q_ids[0]])
        self.assertIn(e_join, self._snap_events())

        # Preview reports the joined event and all 3 kept reasons.
        code, p = self.request(api + '/preview', rule)
        self.assertEqual(code, 200, p)
        self.assertEqual(p['shortHomeJoined'], 1)
        self.assertEqual({(r['id'], r['reason']) for r in p['shortHomeKept']}, {
            (e_span, 'splitStack'), (e_noloc, 'noLocation'), (e_edit, 'edited'),
        })

        # Addition #4: Mid-transaction failure leaves the DB completely unchanged.
        before_events = self._snap_events()
        before_refs = self._snap_refs()
        orig_move = home_refs.move
        def boom(db, remove, write, stacks_follow_fn=None):
            orig_move(db, remove, write, stacks_follow_fn=stacks_follow_fn)
            raise RuntimeError('simulated crash mid-apply')
        with patch.object(home_refs, 'move', side_effect=boom):
            code, err = self.request(api + '/apply', dict(rule, ticket=p['ticket']))
            self.assertEqual(code, 503, err)
        self.assertEqual(self._snap_events(), before_events)
        self.assertEqual(self._snap_refs(), before_refs)

        # Apply succeeds cleanly.
        code, applied = self.request(api + '/apply', dict(rule, ticket=p['ticket']))
        self.assertEqual(code, 200, applied)
        week_id = owner_of(j_ids[0])
        self.assertTrue(week_id.startswith('uploaded-event-week-'))

        # Person edits stack cover via real admin.stack_cover -> Undo refuses with clear 409 message.
        admin.stack_cover('st-join', j_ids[1])
        code, refused = self.request(api + '/undo', {'undo': applied['undo']})
        self.assertEqual(code, 409, refused)
        self.assertIn('stack', refused['error'].lower())

        # Put stack cover back, then import a new photo into that week -> Undo refuses with clear 409 message.
        admin.stack_cover('st-join', j_ids[0])
        self._import_shots([photo_at(71, '2025-02-07T10:00:00', home)])
        code, refused = self.request(api + '/undo', {'undo': applied['undo']})
        self.assertEqual(code, 409, refused)
        self.assertIn('import', refused['error'].lower())

    def test_overview_short_home_offer_dismiss_and_apply_clear(self):
        from hosting.uploads import save_homes
        from test_uploads import photo_at

        u = self.server.uploads
        home = (10.0, 10.0)
        rule = {'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview, Homeland', 'lat': 10.0, 'lon': 10.0}],
                'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300}}
        save_homes(u.db, {'homes': []})
        _, ids = self._import_shots([photo_at(14, '2025-04-08T10:00:00', home), photo_at(16, '2025-04-08T10:05:00', home)])
        ev_id = next(k for k, raw in self._snap_events().items() if any(p['id'] == ids[0] for p in json.loads(raw)['photos']))
        with opened(u.db) as db:
            db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)",
                       ('st-offer', ev_id, ids[0], ids[1], 'auto-1', json.dumps(ids), 0.1, 't', ids[0]))
            db.execute("INSERT OR REPLACE INTO settings VALUES('grouping.custom',?,'t0')", (json.dumps(rule),))

        # Overview inbox sees the offer, while session badge does NOT count it as waiting.
        code, inbox = self.request('/api/admin/inbox')
        self.assertEqual(code, 200, inbox)
        self.assertEqual(inbox.get('shortHomeEvents'), 1)
        code, sess = self.request('/api/admin/session')
        self.assertEqual(code, 200, sess)
        self.assertEqual(sess.get('waiting'), 0)

        # Dismissing records the flag and moves nothing.
        before = self._snap_events()
        code, dismissed = self.request('/api/admin/homes/dismiss-short', {})
        self.assertEqual(code, 200, dismissed)
        self.assertEqual(self._snap_events(), before)
        code, inbox2 = self.request('/api/admin/inbox')
        self.assertEqual(code, 200, inbox2)
        self.assertNotIn('shortHomeEvents', inbox2)

        # Clear the flag and verify Apply also clears the offer (and Undo restores it).
        with opened(u.db) as db:
            db.execute("DELETE FROM settings WHERE key='overview.shortHomeOfferDone'")
        self.assertEqual(self.request('/api/admin/inbox')[1].get('shortHomeEvents'), 1)
        p = self.request('/api/admin/homes/preview', rule)[1]
        applied = self.request('/api/admin/homes/apply', dict(rule, ticket=p['ticket']))[1]
        self.assertNotIn('shortHomeEvents', self.request('/api/admin/inbox')[1])
        self.assertEqual(self.request('/api/admin/homes/undo', {'undo': applied['undo']})[0], 200)
        self.assertEqual(self.request('/api/admin/inbox')[1].get('shortHomeEvents'), 1)


if __name__ == '__main__':
    unittest.main()
