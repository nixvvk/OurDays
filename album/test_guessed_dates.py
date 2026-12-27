"""Real-store tests for photos with a guessed date (X-File-Time): waiting in Sort imports,
bad-clock filtering, EXIF / X-Taken-At priority, confirmed names waiting only for the day,
one-click group acceptance, editing the day, and Undo."""
import io
import json
import unittest
import urllib.request

from hosting import guessed_dates
from hosting.shared_edits import SCHEMA_VERSION, opened
from test_admin_base import AdminBase, HAVE_IMAGES, checked
from test_uploads import photo, photo_at


@unittest.skipUnless(HAVE_IMAGES, 'needs Pillow and pillow-heif')
class GuessedDatesTests(AdminBase):
    uploads = True

    def setUp(self):
        super().setUp()
        self.server.uploads.available = True
        self.server.uploads.processing_handlers.clear()
        self.server.uploads.ocr_function = lambda _path: {'suspected': False, 'reason': ''}
        self.login()

    def _upload_file(self, batch, upload_id, name, data, headers=None):
        h = {
            'Content-Type': 'application/octet-stream',
            'X-Upload-Id': upload_id,
            'X-File-Name': name,
            **(headers or {}),
        }
        req = urllib.request.Request(f'{self.url}/api/uploads/batches/{batch}/files', data=data, headers=h)
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)

    def test_import_info_advertises_file_time_and_no_schema_bump(self):
        self.assertEqual(SCHEMA_VERSION, 18)
        status, body = self.request('/api/import/info')
        self.assertEqual(status, 200, body)
        self.assertIs(body.get('fileTime'), True)

    def test_file_time_waits_in_sort_imports_and_accept_or_change_and_undo(self):
        """A dateless photo sent with X-File-Time never enters an event on its own;
        it waits in Sort imports with `guess`, preserves time when the guessed day is kept,
        accepts a typed replacement day, and Undo returns it with `guess` intact."""
        u = self.server.uploads
        batch = u.create_import({'source': 'apple-photos', 'library': 'PhoneLib', 'sender': 'ben'})['id']
        # 1) Dateless photo with valid X-File-Time -> waits with guess.
        code, r1 = self._upload_file(batch, 'g1', 'wa_1.jpg', photo(101, date=False),
                                     {'X-File-Time': '2026-05-03T14:25:00+02:00'})
        self.assertEqual(code, 202)
        # 2) Dateless photo with another valid X-File-Time -> will be given a different day.
        code, r2 = self._upload_file(batch, 'g2', 'wa_2.jpg', photo(102, date=False),
                                     {'X-File-Time': '2026-05-04T09:10:00+02:00'})
        self.assertEqual(code, 202)
        # 3) Photo with real EXIF date + X-File-Time -> EXIF wins, goes straight in!
        code, r3 = self._upload_file(batch, 'g3', 'cam_3.jpg', photo_at(103, '2026-05-01T11:00:00'),
                                     {'X-File-Time': '2026-05-05T18:00:00+02:00'})
        self.assertEqual(code, 202)
        # 4) Dateless photo with X-Taken-At + X-File-Time -> X-Taken-At wins, goes straight in!
        code, r4 = self._upload_file(batch, 'g4', 'lib_4.jpg', photo(104, date=False),
                                     {'X-Taken-At': '2026-05-02T12:00:00+02:00',
                                      'X-File-Time': '2026-05-06T18:00:00+02:00'})
        self.assertEqual(code, 202)
        checked(u, batch)

        summary = u.import_finish(batch, {'photos': [
            {'id': 'g1', 'members': ['ben']},
            {'id': 'g2', 'members': ['ben']},
            {'id': 'g3', 'members': ['ben']},
            {'id': 'g4', 'members': ['ben']},
        ]})
        self.assertEqual(summary['added'], 2)
        self.assertEqual(summary['waiting'], 2)

        # Neither guessed photo entered any event.
        all_photo_ids = {p['id'] for e in u.events() for p in e['photos']}
        self.assertNotIn('upload-' + r1['id'], all_photo_ids)
        self.assertNotIn('upload-' + r2['id'], all_photo_ids)
        self.assertIn('upload-' + r3['id'], all_photo_ids)
        self.assertIn('upload-' + r4['id'], all_photo_ids)

        # Sort imports lists both with date='' and their exact `guess`.
        status, held = self.request('/api/admin/held')
        self.assertEqual(status, 200, held)
        by_id = {c['id']: c for c in held['unsure']}
        self.assertEqual(by_id[r1['id']]['date'], '')
        self.assertEqual(by_id[r1['id']]['guess'], '2026-05-03T14:25:00')
        self.assertEqual(by_id[r2['id']]['date'], '')
        self.assertEqual(by_id[r2['id']]['guess'], '2026-05-04T09:10:00')

        # Accept g1's guessed day (keeps 14:25:00 time!) and change g2 to 2026-04-20 in one group call.
        status, added = self.request('/api/admin/held/add-many', {'photos': [
            {'photo': r1['id'], 'members': ['ben'], 'date': '2026-05-03', 'notDocument': True, 'differentPhoto': True},
            {'photo': r2['id'], 'members': ['ben'], 'date': '2026-04-20', 'notDocument': True, 'differentPhoto': True},
        ]})
        self.assertEqual(status, 200, added)
        self.assertEqual(added['added'], 2)
        placed = {p['id']: p for e in u.events() for p in e['photos']}
        self.assertEqual(placed['upload-' + r1['id']]['date'], '2026-05-03T14:25:00')
        self.assertEqual(placed['upload-' + r2['id']]['date'][:10], '2026-04-20')

        # Undo returns both to Sort imports with their original guesses intact.
        status, undone = self.request('/api/admin/held/undo', {'batch': added['batch']})
        self.assertEqual(status, 200, undone)
        status, held_again = self.request('/api/admin/held')
        self.assertEqual(status, 200, held_again)
        by_id2 = {c['id']: c for c in held_again['unsure']}
        self.assertEqual(by_id2[r1['id']]['guess'], '2026-05-03T14:25:00')
        self.assertEqual(by_id2[r2['id']]['guess'], '2026-05-04T09:10:00')

    def test_bad_clock_dates_are_ignored_and_screening_keeps_guessed_out_of_old_prints(self):
        """1 Jan 1970/1980/2000, <1990, and future X-File-Time values are discarded as broken clocks;
        with screening on, a guessed-date photo waits for recognition & day without becoming an Old print."""
        for bad in ('1970-01-01T00:00:00', '1980-01-01T12:00:00', '2000-01-01T00:00:00',
                    '1989-12-31T23:59:59', '2099-01-01T10:00:00'):
            self.assertEqual(guessed_dates.usable_guess(bad), '', bad)
        self.assertEqual(guessed_dates.usable_guess('2026-05-03T14:25:00'), '2026-05-03T14:25:00')

        u = self.server.uploads
        class ClearScreening:
            def check(self, _path):
                return 'clear'
            def close(self):
                pass
        u.screening = ClearScreening()
        try:
            batch = u.create_import({'source': 'photo-folder', 'library': 'WhatsApp', 'sender': 'ben'})['id']
            _, r_ok = self._upload_file(batch, 'w1', 'wa.jpg', photo(201, date=False),
                                        {'X-File-Time': '2026-05-03T08:00:00Z'})
            _, r_bad = self._upload_file(batch, 'w2', 'broken.jpg', photo(202, date=False),
                                         {'X-File-Time': '2000-01-01T00:00:00Z'})
            checked(u, batch)
            summary = u.import_finish(batch, {'photos': [
                {'id': 'w1', 'members': [], 'recognize': True},
                {'id': 'w2', 'members': [], 'recognize': True},
            ]})
            self.assertEqual(summary['added'], 0)
            self.assertEqual(summary['waiting'], 2)

            status, held = self.request('/api/admin/held')
            self.assertEqual(status, 200, held)
            by_id = {c['id']: c for c in held['unsure']}
            self.assertEqual(by_id[r_ok['id']]['guess'], '2026-05-03T08:00:00')
            self.assertTrue(by_id[r_ok['id']].get('awaitPeople'))
            self.assertNotIn('printKind', by_id[r_ok['id']])
            self.assertNotIn('guess', by_id[r_bad['id']])

            # The day of saving is no reason to keep an old picture out of Old photos: the card has the button.
            for tab in ('prints', 'undated'):
                listed = self.request('/api/admin/held?category='+tab)[1]
                self.assertNotIn(r_ok['id'], [c['id'] for c in listed['unsure']])
            old = dict(photo=r_ok['id'], members=[], differentPhoto=True, printProof=by_id[r_ok['id']]['archiveProof'])
            status, done = self.request('/api/admin/held/add-many', {'photos': [old], 'oldPhotos': True})
            self.assertEqual((status, done.get('added')), (200, 1), done)
            event, shown, _ = self.server.admin.album_index()['upload-'+r_ok['id']]
            self.assertFalse(shown.get('date'))
            self.assertFalse(event.get('start'))
            # Undo: it waits again and still knows the day it was saved.
            status, _ = self.request('/api/admin/held/undo', {'batch': done['batch']})
            self.assertEqual(status, 200)
            again = {c['id']: c for c in self.request('/api/admin/held')[1]['unsure']}[r_ok['id']]
            self.assertEqual(again['guess'], '2026-05-03T08:00:00')
        finally:
            u.screening = None


if __name__ == '__main__':
    unittest.main()
