"""Real-store tests for photo shoots: separate events, single shoot date, order, held photos,
home weeks, on/off/on toggling, merge/separate, move-out, and Preview 5 compatibility."""
import io
import json
import unittest
from contextlib import closing
from unittest.mock import patch

from hosting import home_refs, home_rules, photo_shoots
from hosting.shared_edits import SCHEMA_VERSION, opened
from hosting.uploads import clean_homes, save_homes
from test_admin_base import AdminBase, HAVE_IMAGES, checked
from test_uploads import photo, photo_at


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif')
class PhotoShootsTests(AdminBase):
    uploads = True
    HOME = (10.0, 10.0)
    AWAY = (40.0, 40.0)
    HOME_RULE = {
        'homes': [{'id': 'nest', 'name': 'Hillview', 'place': 'Hillview, Homeland', 'lat': 10.0, 'lon': 10.0}],
        'grouping': {'weeklyHomeGroups': True, 'awayKm': 60, 'bridgeKm': 300},
    }

    @classmethod
    def _clean_homes(cls):
        return clean_homes(cls.HOME_RULE['homes'])

    def setUp(self):
        super().setUp()
        self.server.uploads.available = True
        self.server.uploads.processing_handlers.clear()
        self.server.uploads.ocr_function = lambda _path: {'suspected': False, 'reason': ''}
        self.login()
        save_homes(self.server.uploads.db, self.HOME_RULE)

    def _upload_shoot(self, files, *, shoot_date='2027-05-14', title='Photo shoot · 14 May 2027',
                      target='', place='', publish_date=None, publish_title=None):
        """Upload `files` as `(name, bytes)` via the upload-page batch API and publish."""
        u = self.server.uploads
        spec = {'title': title, 'place': place, 'notes': '', 'target': target, 'kind': 'shoot'}
        if shoot_date is not None:
            spec['shootDate'] = shoot_date
        batch = u.create(spec)['id']
        ids = []
        for idx, (name, data) in enumerate(files):
            rec = u.receive(batch, f's-{idx}', name, io.BytesIO(data), len(data))
            ids.append(rec['id'])
        checked(u, batch)
        pub = {'photos': [{'id': i, 'members': ['ben'], 'differentPhoto': True} for i in ids]}
        if publish_date is not None:
            pub['shootDate'] = publish_date
        if publish_title is not None:
            pub['title'] = publish_title
        res = u.publish(batch, pub, browser=True)
        return batch, ids, res

    def _import_photos(self, files):
        """Import `(name, bytes)` via the import-app API (auto_groups)."""
        u = self.server.uploads
        batch = u.create_import({'source': 'folder', 'library': 'PhoneBox', 'sender': 'ben'})['id']
        ids = []
        for idx, (name, data) in enumerate(files):
            rec = u.receive(batch, str(idx), name, io.BytesIO(data), len(data))
            ids.append('upload-' + rec['id'])
        checked(u, batch)
        u.import_finish(batch, {'photos': [{'id': str(idx), 'members': ['ben']} for idx in range(len(files))]})
        return batch, ids

    def _event(self, event_id):
        return next(e for e in self.server.uploads.events() if e['id'] == event_id)

    def test_a_home_week_that_became_something_else_does_not_stop_later_imports(self):
        """The event of a week can be joined with a trip, or deleted. New photos from home get one week beside it."""
        u = self.server.uploads
        self._import_photos([('mon.jpg', photo_at(61, '2027-03-01T10:00:00', self.HOME))])
        self._import_photos([('fri.jpg', photo_at(62, '2027-03-05T10:00:00', self.AWAY))])
        week = next(e for e in u.events() if '-week-' in e['id'])
        trip = next(e for e in u.events() if e['kind'] == 'trip')
        u.merge_events(week['id'], trip['id'])
        self.assertEqual(self._event(week['id'])['kind'], 'trip')
        for seed, day in ((63, '02'), (64, '03')):          # the import finishes, and the second one joins the first
            self._import_photos([('home.jpg', photo_at(seed, f'2027-03-{day}T10:00:00', self.HOME))])
        beside = self._event(week['id'] + '-2')
        self.assertEqual((beside['kind'], beside['title'], len(beside['photos'])), ('day', week['title'], 2))
        self.assertEqual(len(self._event(week['id'])['photos']), 2)

        self.server.store.save(week['id'] + '-2', {'revision': 0, 'deleted': True}, True)
        self._import_photos([('home.jpg', photo_at(65, '2027-03-04T10:00:00', self.HOME))])
        self.assertEqual(len(self._event(week['id'] + '-3')['photos']), 1)

    def test_shoot_single_day_order_originals_isolation_and_home_weeks(self):
        """Core cases: single day, time-of-day + filename order, untouched originals,
        same-day phone, home, and trip isolation, and home-week regroup leaving shoot untouched."""
        u = self.server.uploads
        wrong_date_bytes = photo_at(11, '2025-01-03T09:15:00', self.HOME)
        same_day_bytes = photo_at(12, '2027-05-14T10:30:00', self.HOME)
        undated_10 = photo(13, date=False)
        undated_2 = photo(14, date=False)

        batch, raw_ids, res = self._upload_shoot([
            ('DSC_0010.jpg', undated_10),
            ('IMG_late.jpg', same_day_bytes),
            ('DSC_0002.jpg', undated_2),
            ('IMG_early.jpg', wrong_date_bytes),
        ])
        shoot_id = res['eventId']
        shoot = self._event(shoot_id)
        self.assertTrue(shoot.get('separate'))
        self.assertEqual(shoot['kind'], 'day')
        self.assertEqual(shoot['titleSource'], 'person')
        self.assertEqual(shoot['start'], '2027-05-14')
        self.assertEqual(shoot['end'], '2027-05-14')
        self.assertEqual(len(shoot['photos']), 4)

        # Timed photos first by time-of-day (09:15 before 10:30), then untimed by natural filename (DSC_0002 before DSC_0010).
        ordered_ids = [p['id'] for p in shoot['photos']]
        self.assertEqual(
            ordered_ids,
            ['upload-' + raw_ids[3], 'upload-' + raw_ids[1], 'upload-' + raw_ids[2], 'upload-' + raw_ids[0]],
        )
        self.assertEqual(shoot['photos'][0]['date'], '2027-05-14T09:15:00')
        self.assertEqual(shoot['photos'][1]['date'], '2027-05-14T10:30:00')
        self.assertEqual(shoot['photos'][2]['date'], '2027-05-14')
        self.assertEqual(shoot['photos'][3]['date'], '2027-05-14')

        # Original files and upload_files payload dates stay untouched; awaitPeople is never set.
        with opened(u.db) as db:
            rows = {r[0]: json.loads(r[1]) for r in db.execute(
                'SELECT id,payload FROM upload_files WHERE batch=?', (batch,))}
        self.assertEqual(rows[raw_ids[3]]['date'], '2025-01-03T09:15:00')
        self.assertEqual(rows[raw_ids[0]].get('date', ''), '')
        self.assertTrue(all(not r.get('awaitPeople') for r in rows.values()))
        self.assertEqual(u.original(raw_ids[3]).read_bytes(), wrong_date_bytes)

        snap_before_imports = json.dumps(shoot, sort_keys=True)

        # 1) Unlocated phone photo on the same day must NOT join the shoot.
        _, phone_ids = self._import_photos([('phone.jpg', photo_at(21, '2027-05-14T16:00:00'))])
        self.assertEqual(json.dumps(self._event(shoot_id), sort_keys=True), snap_before_imports)
        phone_event = next(e for e in u.events() if phone_ids[0] in [p['id'] for p in e['photos']])
        self.assertNotEqual(phone_event['id'], shoot_id)

        # 2) Located home photo on the same day must NOT join the shoot.
        _, home_ids = self._import_photos([('home.jpg', photo_at(22, '2027-05-14T17:00:00', self.HOME))])
        self.assertEqual(json.dumps(self._event(shoot_id), sort_keys=True), snap_before_imports)
        home_event = next(e for e in u.events() if home_ids[0] in [p['id'] for p in e['photos']])
        self.assertNotEqual(home_event['id'], shoot_id)

        # 3) Same-day trip stays its own trip and leaves the shoot untouched.
        _, trip_ids = self._import_photos([
            ('away1.jpg', photo_at(123, '2027-05-14T18:00:00', self.AWAY)),
            ('away2.jpg', photo_at(247, '2027-05-14T18:10:00', self.AWAY)),
        ])
        self.assertEqual(json.dumps(self._event(shoot_id), sort_keys=True), snap_before_imports)
        trip_event = next(e for e in u.events() if trip_ids[0] in [p['id'] for p in e['photos']])
        self.assertEqual(trip_event['kind'], 'trip')
        self.assertNotEqual(trip_event['id'], shoot_id)

        # 4) Home-week regroup: shoot is untouched, not in short_home_offer, and its day is NOT reserved
        # (so an unlocated same-day phone photo joins home week when regrouped with no trip on that day).
        with opened(u.db) as db:
            self.assertEqual(home_refs.short_home_offer(db, u, self.server.admin.hidden_ids()), 0)
            counts, remove, write = home_rules.regroup(
                db, u, self.HOME_RULE['grouping'], self._clean_homes(),
                self.server.admin.hidden_ids(), include_referenced_home=True,
            )
        self.assertNotIn(shoot_id, remove)
        self.assertNotIn(shoot_id, write)
        self.assertEqual(json.dumps(self._event(shoot_id), sort_keys=True), snap_before_imports)

    def test_shoot_phone_photo_and_home_weeks_without_trip(self):
        """ODlead's explicit sequence: upload a shoot, import an unlocated phone photo of the same day,
        and run home weeks — shoot is unchanged after each step and phone photo is not held uncertain."""
        u = self.server.uploads
        # Start with weekly home groups off so phone photo forms a short day event, then enable home weeks.
        save_homes(u.db, {
            'homes': self.HOME_RULE['homes'],
            'grouping': {'weeklyHomeGroups': False, 'awayKm': 60, 'bridgeKm': 300},
        })
        _, _, res = self._upload_shoot([
            ('s1.jpg', photo_at(31, '2027-05-14T10:00:00', self.HOME)),
            ('s2.jpg', photo_at(32, '2027-05-14T10:05:00', self.HOME)),
        ])
        shoot_id = res['eventId']
        with opened(u.db) as db:
            raw_before = db.execute('SELECT payload FROM upload_events WHERE id=?', (shoot_id,)).fetchone()[0]
        snap = json.dumps(self._event(shoot_id), sort_keys=True)

        _, phone_ids = self._import_photos([('phone.jpg', photo_at(33, '2027-05-14T15:00:00'))])
        self.assertEqual(json.dumps(self._event(shoot_id), sort_keys=True), snap)
        self.assertNotIn(phone_ids[0], [p['id'] for p in self._event(shoot_id)['photos']])

        # Now apply home weeks via /api/admin/homes.
        status, preview = self.request('/api/admin/homes/preview', self.HOME_RULE)
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview.get('pending', []), [])
        status, applied = self.request('/api/admin/homes/apply', {**self.HOME_RULE, 'ticket': preview['ticket']})
        self.assertEqual(status, 200, applied)
        with opened(u.db) as db:
            raw_after = db.execute('SELECT payload FROM upload_events WHERE id=?', (shoot_id,)).fetchone()[0]
        self.assertEqual(raw_after, raw_before)
        phone_ev = next(e for e in u.events() if phone_ids[0] in [p['id'] for p in e['photos']])
        self.assertTrue(phone_ev['id'].startswith('uploaded-event-week-'))
        self.assertNotEqual(phone_ev['id'], shoot_id)

    def test_second_batch_into_existing_shoot_and_held_photos(self):
        """Batch 2 (>300 photos) targeting a shoot stays on the shoot date; held shoot photo goes
        into its shoot when released; ordinary held photo never auto-joins the shoot."""
        u = self.server.uploads
        _, _, res1 = self._upload_shoot([
            ('01.jpg', photo_at(41, '2027-05-14T11:00:00', self.HOME)),
        ])
        shoot_id = res1['eventId']

        # Batch 2 targeting the existing shoot with a wrong-dated and an undated file.
        _, ids2, res2 = self._upload_shoot([
            ('02.jpg', photo_at(42, '2024-03-01T10:00:00')),
            ('03.jpg', photo(43, date=False)),
        ], shoot_date=None, title='', target=shoot_id)
        self.assertEqual(res2['eventId'], shoot_id)
        shoot = self._event(shoot_id)
        self.assertEqual((shoot['start'], shoot['end']), ('2027-05-14', '2027-05-14'))
        self.assertEqual(len(shoot['photos']), 3)
        self.assertEqual(shoot['photos'][0]['date'], '2027-05-14T10:00:00')
        self.assertEqual(shoot['photos'][1]['date'], '2027-05-14T11:00:00')
        self.assertEqual(shoot['photos'][2]['date'], '2027-05-14')

        # Held shoot photo (flagged as document) released by admin goes into THIS shoot on the shoot date.
        u.ocr_function = lambda _path: {'suspected': True, 'reason': 'Text in frame'}
        held_batch = u.create({'title': '', 'place': '', 'notes': '', 'target': shoot_id, 'kind': 'day'})['id']
        held_shoot_id = u.receive(held_batch, 'h1', '04.jpg', io.BytesIO(photo_at(44, '2023-07-07T08:00:00')), len(photo_at(44, '2023-07-07T08:00:00')))['id']
        checked(u, held_batch)
        with closing(u.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            cur = {e['id']: e for e in u.events(db)}
            u._place_held(db, cur, held_shoot_id, ['ben'], '', True, '')
        shoot = self._event(shoot_id)
        self.assertIn('upload-' + held_shoot_id, [p['id'] for p in shoot['photos']])
        self.assertEqual((shoot['start'], shoot['end']), ('2027-05-14', '2027-05-14'))
        self.assertEqual(shoot['photos'][0]['id'], 'upload-' + held_shoot_id)
        self.assertEqual(shoot['photos'][0]['date'], '2027-05-14T08:00:00')

        # Ordinary held photo on 2027-05-14 released via _place_held must NOT join the shoot.
        imp_batch = u.create_import({'source': 'folder', 'library': 'OtherPhone', 'sender': 'ben'})['id']
        other_bytes = photo_at(45, '2027-05-14T15:00:00')
        other_held_id = u.receive(imp_batch, 'o1', 'other.jpg', io.BytesIO(other_bytes), len(other_bytes))['id']
        checked(u, imp_batch)
        with closing(u.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            cur = {e['id']: e for e in u.events(db)}
            u._place_held(db, cur, other_held_id, ['ben'], '', True, '')
        self.assertNotIn('upload-' + other_held_id, [p['id'] for p in self._event(shoot_id)['photos']])

    def test_on_off_and_on_again_off_wins(self):
        """Decision #2: separate: false in edits beats separate: true from upload, and an auto-titled
        home event toggled on -> off -> on again behaves cleanly in all four places."""
        u = self.server.uploads
        # Part A: auto-titled home event toggled on -> off -> on.
        save_homes(u.db, {'homes': []})
        _, home_ids = self._import_photos([
            ('h1.jpg', photo_at(51, '2027-06-02T10:00:00', self.HOME)),
            ('h2.jpg', photo_at(52, '2027-06-02T10:05:00', self.HOME)),
        ])
        home_ev_id = next(e['id'] for e in u.events() if home_ids[0] in [p['id'] for p in e['photos']])
        save_homes(u.db, self.HOME_RULE)

        # Initially eligible for home-week offer & regroup.
        with opened(u.db) as db:
            self.assertEqual(home_refs.short_home_offer(db, u, self.server.admin.hidden_ids()), 1)

        # Non-admin cannot set separate.
        with self.assertRaises(PermissionError):
            self.server.store.save(home_ev_id, {'revision': 0, 'separate': True}, admin=False)

        # ON: leaves home-week offer, regroup, auto_groups, and _place_held.
        saved1 = self.server.store.save(home_ev_id, {'revision': 0, 'separate': True}, admin=True)
        self.assertTrue(self._event(home_ev_id).get('separate'))
        with opened(u.db) as db:
            self.assertEqual(home_refs.short_home_offer(db, u, self.server.admin.hidden_ids()), 0)
            _, remove, write = home_rules.regroup(
                db, u, self.HOME_RULE['grouping'], self._clean_homes(),
                self.server.admin.hidden_ids(), include_referenced_home=True,
            )
        self.assertNotIn(home_ev_id, remove)
        self.assertNotIn(home_ev_id, write)
        groups_on = u.auto_groups([{'id': 'upload-extra1', 'date': '2027-06-02T12:00:00', 'people': ['Ben']}], 't1')
        self.assertNotEqual(groups_on[0]['target'], home_ev_id)

        # OFF: ordinary again in all four places!
        saved2 = self.server.store.save(home_ev_id, {'revision': saved1['revision'], 'separate': False}, admin=True)
        self.assertFalse(self._event(home_ev_id).get('separate'))
        with opened(u.db) as db:
            self.assertEqual(home_refs.short_home_offer(db, u, self.server.admin.hidden_ids()), 1)
            _, remove, _ = home_rules.regroup(
                db, u, self.HOME_RULE['grouping'], self._clean_homes(),
                self.server.admin.hidden_ids(), include_referenced_home=True,
            )
        self.assertIn(home_ev_id, remove)
        groups_off = u.auto_groups([{'id': 'upload-extra2', 'date': '2027-06-02T12:00:00', 'people': ['Ben'],
                                     'lat': self.HOME[0], 'lon': self.HOME[1]}], 't2')
        self.assertEqual(groups_off[0]['target'], home_ev_id)

        # ON again: separate again in all four places!
        self.server.store.save(home_ev_id, {'revision': saved2['revision'], 'separate': True}, admin=True)
        self.assertTrue(self._event(home_ev_id).get('separate'))
        with opened(u.db) as db:
            self.assertEqual(home_refs.short_home_offer(db, u, self.server.admin.hidden_ids()), 0)

        # Part B: uploaded photo shoot (upload_events.separate=True) turned OFF via edits -> Off wins!
        _, _, res = self._upload_shoot([
            ('p1.jpg', photo_at(55, '2027-07-10T10:00:00', self.HOME)),
        ], shoot_date='2027-07-10', title='Photo shoot · 10 July 2027')
        shoot_id = res['eventId']
        self.assertTrue(self._event(shoot_id).get('separate'))

        s1 = self.server.store.save(shoot_id, {'revision': 0, 'separate': False}, admin=True)
        self.assertFalse(self._event(shoot_id).get('separate'))
        # auto_groups now joins it again.
        g_join = u.auto_groups([{'id': 'upload-join1', 'date': '2027-07-10T11:00:00', 'people': ['Ben'],
                                 'lat': self.HOME[0], 'lon': self.HOME[1]}], 't3')
        self.assertEqual(g_join[0]['target'], shoot_id)
        # _place_held also treats it as an ordinary event again.
        u.ocr_function = lambda _path: {'suspected': True, 'reason': 'Text'}
        hb = u.create_import({'source': 'folder', 'library': 'HoldBox', 'sender': 'ben'})['id']
        hb_bytes = photo_at(56, '2027-07-10T12:00:00', self.HOME)
        hid = u.receive(hb, 'x1', 'x.jpg', io.BytesIO(hb_bytes), len(hb_bytes))['id']
        checked(u, hb)
        with closing(u.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            cur = {e['id']: e for e in u.events(db)}
            u._place_held(db, cur, hid, ['ben'], '', True, '')
        self.assertIn('upload-' + hid, [p['id'] for p in self._event(shoot_id)['photos']])

        # ON again via HTTP /api/admin/events/<id> -> separate again; unauthenticated returns 401.
        status, s2 = self.request(f'/api/admin/events/{shoot_id}', {'revision': s1['revision'], 'separate': True})
        self.assertEqual(status, 200, s2)
        self.assertTrue(self._event(shoot_id).get('separate'))
        status_unauth, _ = self.request(f'/api/admin/events/{shoot_id}', {'revision': s2['revision'], 'separate': False}, headers={'Cookie': ''})
        self.assertEqual(status_unauth, 401)
        g_out = u.auto_groups([{'id': 'upload-join2', 'date': '2027-07-10T13:00:00', 'people': ['Ben'],
                                'lat': self.HOME[0], 'lon': self.HOME[1]}], 't4')
        self.assertNotEqual(g_out[0]['target'], shoot_id)

    def test_merge_and_separate_preserve_flag(self):
        u = self.server.uploads
        _, _, res = self._upload_shoot([
            ('m1.jpg', photo_at(61, '2027-08-05T10:00:00', self.HOME)),
        ], shoot_date='2027-08-05', title='Photo shoot · 5 August 2027')
        shoot_id = res['eventId']
        _, other_ids = self._import_photos([('m2.jpg', photo_at(62, '2027-08-05T14:00:00', self.HOME))])
        other_id = next(e['id'] for e in u.events() if other_ids[0] in [p['id'] for p in e['photos']])

        merged = u.merge_events(shoot_id, other_id)
        merged_id = merged['id']
        self.assertTrue(self._event(merged_id).get('separate'))
        self.assertEqual(len(self._event(merged_id)['photos']), 2)

        sep = u.separate_events(merged_id)
        self.assertTrue(sep['ok'])
        self.assertTrue(self._event(shoot_id).get('separate'))
        self.assertFalse(self._event(other_id).get('separate'))

    def test_move_out_of_separate_event(self):
        """Decision #3: move-out only works in a separate event, refuses moving all photos,
        and moves mixed-in uploaded photos out into their normal home/day event (never back)."""
        u = self.server.uploads
        # Ordinary event with mixed photos -> move-out refused before marking separate.
        _, _, res = self._upload_shoot([
            ('shoot1.jpg', photo_at(71, '2027-09-10T10:00:00', self.HOME)),
            ('shoot2.jpg', photo_at(72, '2027-09-10T10:05:00', self.HOME)),
            ('stray.jpg', photo_at(73, '2027-09-10T16:00:00', self.HOME)),
        ], shoot_date='2027-09-10', title='Photo shoot · 10 September 2027')
        shoot_id = res['eventId']
        all_ids = [p['id'] for p in self._event(shoot_id)['photos']]

        # Refused if ALL photos are chosen.
        status, err = self.request(f'/api/admin/events/{shoot_id}/move-out', {'photos': all_ids})
        self.assertEqual(status, 400)
        self.assertIn('at least one', err['error'].lower())

        # Fault if auto_groups ever routed a moved photo back into the same separate event.
        stray_id = all_ids[2]
        with patch.object(u, 'auto_groups', return_value=[{'target': shoot_id, 'photoIds': [stray_id.removeprefix('upload-')]}]):
            with self.assertRaises(RuntimeError):
                photo_shoots.move_out(u, self.server.admin, shoot_id, [stray_id], '2027-09-10T17:00:00Z')

        # Move stray photo out -> leaves shoot and lands in home week (NOT back in shoot).
        status, out = self.request(f'/api/admin/events/{shoot_id}/move-out', {'photos': [stray_id]})
        self.assertEqual(status, 200, out)
        self.assertEqual(out['moved'], 1)
        self.assertEqual(out['left'], 2)
        shoot_after = self._event(shoot_id)
        self.assertNotIn(stray_id, [p['id'] for p in shoot_after['photos']])
        self.assertEqual(len(shoot_after['photos']), 2)
        dest_ev = next(e for e in u.events() if stray_id in [p['id'] for p in e['photos']])
        self.assertNotEqual(dest_ev['id'], shoot_id)
        self.assertTrue(dest_ev['id'].startswith('uploaded-event-week-'))

        # Non-separate event refuses move-out.
        status, err2 = self.request(f'/api/admin/events/{dest_ev["id"]}/move-out', {'photos': [stray_id]})
        self.assertEqual(status, 400)

    def test_move_out_logs_each_photo_so_own_adds_sees_it_was_worked_on(self):
        from hosting import own_adds
        u = self.server.uploads
        _, _, res = self._upload_shoot([
            ('keep.jpg', photo_at(91, '2027-09-12T10:00:00', self.HOME)),
            ('m1.jpg', photo_at(92, '2027-09-12T11:00:00', self.HOME)),
            ('m2.jpg', photo_at(93, '2027-09-12T12:00:00', self.HOME)),
        ], shoot_date='2027-09-12', title='Photo shoot · 12 September 2027')
        shoot_id = res['eventId']
        ids = [p['id'] for p in self._event(shoot_id)['photos']]
        moved = ids[1:]
        with opened(u.db) as db:
            db.execute('BEGIN IMMEDIATE')
            for pid in moved:
                own_adds.mark(db, pid.removeprefix('upload-'))
            db.commit()
            steps = {pid: json.loads(db.execute("SELECT json_extract(payload,'$.ownStep') FROM upload_files WHERE id=?", (pid[7:],)).fetchone()[0]) for pid in moved}
        status, out = self.request(f'/api/admin/events/{shoot_id}/move-out', {'photos': moved})
        self.assertEqual(status, 200, out)
        with opened(u.db) as db:
            self.assertEqual(own_adds.worked_on(db, steps), set(moved))

    def test_preview5_compatibility_no_schema_step(self):
        """No schema bump (SCHEMA_VERSION stays 18) and Preview 5 reads/edits a shoot without losing separate."""
        u = self.server.uploads
        self.assertEqual(SCHEMA_VERSION, 18)
        with opened(u.db) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0], 18)

        _, _, res = self._upload_shoot([
            ('v1.jpg', photo_at(81, '2027-10-01T10:00:00', self.HOME)),
        ], shoot_date='2027-10-01', title='Photo shoot · 1 October 2027')
        shoot_id = res['eventId']

        # Edit separate=True into edits, then simulate a Preview 5 save() that only updates title/notes.
        s1 = self.server.store.save(shoot_id, {'revision': 0, 'separate': True}, admin=True)
        s2 = self.server.store.save(shoot_id, {'revision': s1['revision'], 'notes': 'Updated in Preview 5'}, admin=True)
        self.assertTrue(s2.get('separate'))
        ev = self._event(shoot_id)
        self.assertEqual(ev['kind'], 'day')
        self.assertTrue(ev.get('separate'))
        self.assertEqual(self.server.store.all()[shoot_id]['notes'], 'Updated in Preview 5')

    def test_a_picture_without_people_goes_into_a_shoot_but_not_into_an_ordinary_event(self):
        """A photo shoot has pictures of details. An ordinary event still asks who is in the photo."""
        u = self.server.uploads
        for kind, title in (('shoot', ''), ('day', 'A day out')):
            batch = u.create({'title': title, 'kind': kind, **({'shootDate': '2027-05-14'} if kind == 'shoot' else {})})['id']
            data = photo(70 + len(kind))
            ident = u.receive(batch, 'one', 'rings.jpg', io.BytesIO(data), len(data))['id']
            checked(u, batch)
            chosen = {'photos': [{'id': ident, 'members': [], 'differentPhoto': True}]}
            if kind == 'day':
                with self.assertRaisesRegex(ValueError, 'Tag the people'):
                    u.publish(batch, chosen, browser=True)
                continue
            with self.assertRaisesRegex(ValueError, 'Tag the people'):
                u.publish(batch, {'photos': [{'id': ident, 'members': ['stranger'], 'differentPhoto': True}]}, browser=True)
            shoot = self._event(u.publish(batch, chosen, browser=True)['eventId'])
            self.assertEqual((shoot['photos'][0]['people'], shoot['start']), ([], '2027-05-14'))

    def test_screening_mode_undated_shoot_photo_publishes_directly(self):
        """With privacy screening on, an undated photo in a shoot publishes directly onto the shoot date
        without awaitPeople, and /api/uploads/events exposes separate=True for target picking."""
        u = self.server.uploads
        class ClearScreening:
            def check(self, _path):
                return 'clear'
            def close(self):
                pass
        u.screening = ClearScreening()
        try:
            batch, ids, res = self._upload_shoot([
                ('export_001.jpg', photo(91, date=False)),
            ], shoot_date=None, title='', publish_date='2027-11-20', publish_title='')
        finally:
            u.screening = None
        shoot_id = res['eventId']
        ev = self._event(shoot_id)
        self.assertTrue(ev.get('separate'))
        self.assertEqual(ev['title'], 'Photo shoot · 20 November 2027')
        self.assertEqual((ev['start'], ev['end']), ('2027-11-20', '2027-11-20'))
        self.assertEqual(ev['photos'][0]['date'], '2027-11-20')
        status, listed = self.request('/api/uploads/events')
        self.assertEqual(status, 200, listed)
        entry = next(e for e in listed['events'] if e['id'] == shoot_id)
        self.assertTrue(entry.get('separate'))

    def test_move_out_refuses_hidden_photo_without_changing_events(self):
        """Moving a hidden photo out of a photo shoot is refused cleanly and leaves events unchanged."""
        _, ids, res = self._upload_shoot([
            ('hidden_01.jpg', photo(95, date='2027:08:10 10:00:00')),
            ('visible_02.jpg', photo(96, date='2027:08:10 10:05:00')),
        ], shoot_date='2027-08-10', title='Studio session')
        shoot_id = res['eventId']
        pid_hidden = 'upload-' + ids[0]
        events_before = {e['id'] for e in self.server.uploads.events()}
        st_hide, hide_res = self.request(f'/api/admin/events/{shoot_id}', {'hiddenPhotos': [pid_hidden], 'revision': 0})
        self.assertEqual(st_hide, 200, hide_res)
        st, body = self.request(f'/api/admin/events/{shoot_id}/move-out', {'photos': [pid_hidden]})
        self.assertEqual((st, body.get('error')), (400, 'Hidden photos cannot be moved out of a photo shoot. Refresh the page.'))
        self.assertEqual({e['id'] for e in self.server.uploads.events()}, events_before)
        self.assertEqual(len(self._event(shoot_id)['photos']), 2)


if __name__ == '__main__':
    unittest.main()
