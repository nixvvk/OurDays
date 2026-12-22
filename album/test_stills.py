"""A video lies among the photos of an event. No photo feature may take its poster for a photo."""
from contextlib import closing, suppress
import io
import json
import sqlite3
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import urllib.request
import zipfile

from PIL import Image

from hosting import highlights, people_input, photo_turns, privacy_scan, processing_backup, stills
from test_admin_base import AdminBase, album_jpeg

VIDEO = '5' * 32
KEY = 'upload-' + VIDEO
PHOTOS = ['photo-a', 'photo-b', 'photo-c']


class CoverTests(unittest.TestCase):
    def test_a_video_is_the_cover_only_without_a_photo(self):
        film, first, second = {'id': 'v', 'media': 'video'}, {'id': 'a'}, {'id': 'b'}
        for chosen, items, wanted in (('v', [film, first, second], 'a'), ('b', [film, first, second], 'b'), ('gone', [film, first], 'a'),
                                      (None, [film], 'v'), ('v', [film], 'v'), ('gone', [first, second], 'a')):
            self.assertEqual(stills.cover(chosen, items), wanted)


class VideoAlbum(AdminBase):
    """One event with three photos and a video that comes first, is the saved cover and has a heart."""
    uploads = True

    def setUp(self):
        super().setUp()
        self.admin, self.store = self.server.admin, self.server.uploads
        self.wait(lambda: self.store.index_ready)
        self.store.available, self.store.ocr_function = True, lambda path: {'suspected': False, 'reason': ''}      # no Tesseract needed
        for size in ('full', 'preview', 'thumb'):
            (self.store.root / f'images/{VIDEO}-{size}.jpg').write_bytes(album_jpeg('v'))
        (self.store.root / 'video').mkdir(exist_ok=True)
        (self.store.root / f'video/{VIDEO}.mp4').write_bytes(b'copy')
        (self.store.root / f'originals/{VIDEO}.mov').write_bytes(b'original')
        base = f'/api/upload-media/{VIDEO}/'
        self.item = {'id': KEY, 'src': base + 'full', 'preview': base + 'preview', 'thumb': base + 'thumb', 'media': 'video', 'seconds': 9.5,
                     'play': base + 'play', 'date': '2020-05-01T08:00:00', 'people': [], 'selections': []}
        with closing(self.store.connect()) as db, db:
            batch = self.store.create({'title': 'Seaside', 'place': '', 'target': '', 'kind': 'day'})['id']
            known = {row[1] for row in db.execute('PRAGMA table_info(video_files)')}
            row = {'id': VIDEO, 'batch': batch, 'client': 'v-1', 'name': 'clip.mov', 'sha256': 'a' * 64, 'size': 8, 'offset': 8,
                   'status': 'published', 'details': '{"made":1}', 'created': '2020-06-01', 'touched': 0}
            self.assertLessEqual(row.keys(), known)
            db.execute(f"INSERT INTO video_files({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values()))
        self.put([self.item])
        with closing(self.server.store.connect()) as db, db:
            db.execute('INSERT INTO favourites VALUES(?,?)', (KEY, '2020-06-01'))
            db.execute("INSERT INTO automatic_cover VALUES('event',?,1)", (KEY,))
        self.login()
        # Whatever a feature opens as a picture is written down.
        self.opened, real = [], Image.open
        def spy(file, *args, **more):
            self.opened.append(str(getattr(file, 'name', file)))
            return real(file, *args, **more)
        self.enterContext(patch.object(Image, 'open', spy))
        self.addCleanup(lambda: self.assertEqual([path for path in self.opened if VIDEO in path], [], 'the poster was read as a photo'))

    def put(self, items, event='event'):
        with closing(self.store.connect()) as db, db:
            db.execute('INSERT OR REPLACE INTO upload_events(id,payload) VALUES(?,?)', (event, json.dumps(
                {'id': event, 'title': 'Summer', 'place': 'Sea', 'start': '2020-05-01', 'end': '2020-05-01', 'kind': 'day', 'cover': items[0]['id'],
                 'photos': items, 'hiddenPhotos': []})))

    def wait(self, ready):
        for _ in range(400):
            if ready():
                return
            time.sleep(.02)
        self.fail('It did not happen in time')


class FeatureTests(VideoAlbum):
    def test_the_family_sees_the_video_and_a_photo_as_cover(self):
        event = self.request('/api/library/year/2020')[1]['events'][0]
        self.assertEqual([item['id'] for item in event['photos']], [KEY, *PHOTOS])
        self.assertEqual((event['photos'][0]['media'], event['cover']), ('video', 'photo-a'))
        self.assertIn(KEY, self.request('/api/favourites')[1]['photos'])
        self.put([self.item | {'date': '2020-07-04T10:00:00'}], 'only-a-video')
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM upload_events WHERE id='event'")
        covers = {event['id']: event['cover'] for event in self.request('/api/library/year/2020')[1]['events']}
        self.assertEqual(covers, {'event': 'photo-a', 'only-a-video': KEY})

    def test_the_tv_preview_passes_a_part_of_a_video_on(self):
        import tv_preview
        with tv_preview.ThreadingHTTPServer(('127.0.0.1', 0), tv_preview.Preview) as preview:
            preview.album_url = self.url
            threading.Thread(target=preview.serve_forever, args=(.02,), daemon=True).start()
            try:
                ask = urllib.request.Request(f'http://127.0.0.1:{preview.server_port}{self.item["play"]}', headers={'Range': 'bytes=1-2'})
                with urllib.request.urlopen(ask, timeout=10) as answer:
                    self.assertEqual((answer.status, answer.read(), answer.headers['Content-Range']), (206, b'op', 'bytes 1-2/4'))
            finally:
                preview.shutdown()

    def test_counts_say_how_many_are_videos(self):
        year = lambda: next(y for y in self.request('/api/library')[1]['years'] if y['year'] == '2020')
        count = lambda facets: sum(sum(people.values()) for people in facets.values())
        self.assertEqual((year()['photos'], count(year()['facets']), count(year()['videoFacets'])), (4, 4, 1))
        self.assertEqual(self.request('/api/favourites')[1], {'photos': {KEY: '2020'}, 'videos': [KEY]})
        answer = self.request('/api/favourites', {'photo': 'photo-a', 'on': True})[1]
        self.assertEqual((sorted(answer['photos']), answer['videos']), (['photo-a', KEY], [KEY]))
        self.put([self.item], 'near')
        for event, found in (('event', (1, 1)), ('near', (4, 1))):
            near = self.request(f'/api/admin/events/{event}/nearby')[1]['events']
            self.assertEqual([(other['photos'], other['videos']) for other in near], [found])
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM upload_events WHERE id='near'")
        self.hide([KEY])
        self.assertNotIn('videoFacets', year())
        self.assertEqual(self.request('/api/favourites')[1], {'photos': {'photo-a': '2020'}})

    def test_faces_and_names(self):
        self.assertEqual(sorted(people_input.snapshot(self.admin).files), PHOTOS)
        self.admin.people.path.touch()
        with suppress(sqlite3.OperationalError):        # no reader and no index here; its list of pictures comes first
            self.admin.people.refresh(self.admin.people.version()[0])
        self.assertEqual(sorted(self.admin.people.visible), PHOTOS)

    def test_covers(self):
        card = self.admin.cover_review()['card']
        self.assertEqual(sorted(photo['id'] for photo in card['photos']), PHOTOS)
        with closing(self.server.store.connect()) as db, db:
            db.execute('DELETE FROM automatic_cover')
        # The heart would make the video win.
        done = self.store.processing_handlers['covers'](SimpleNamespace(last=True, scope=None, kind='rescore-all', retry='', job=0))
        with closing(self.server.store.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            done(db)
            self.assertNotIn((KEY,), [tuple(row) for row in db.execute('SELECT photo FROM automatic_cover')])
            self.assertNotIn(KEY, json.dumps([row[0] for row in db.execute('SELECT subject FROM training_question')]))

    def test_similar_photos(self):
        series = self.store.processing_handlers['series']
        with closing(self.server.store.connect()) as db, db:
            self.assertEqual(sorted(series.targets(db)), PHOTOS)
            self.assertEqual(sorted(series.snapshot(db).targets(db)), PHOTOS)
        self.assertNotIn(KEY, json.dumps([self.admin.stack_run(), self.admin.series_scan()]))
        with closing(self.server.store.connect()) as db, db:
            self.assertEqual([row for row in db.execute('SELECT members FROM photo_stacks') if KEY in row[0]], [])

    def test_turning(self):
        with patch.dict(self.store.processing_handlers, faces=SimpleNamespace(reader=object())), \
                patch.object(photo_turns, 'detect', side_effect=lambda reader, paths: [3] * len(paths)):
            self.admin.turns.start()
            self.wait(lambda: self.admin.turns.state()['state'] == 'done')
            self.assertEqual({hint['id'] for hint in self.admin.turns.state()['suggestions']}, set(PHOTOS))
        answer = self.request('/api/admin/turns', {'action': 'save', 'photo': KEY, 'turn': 1, 'before': 0})
        self.assertEqual(answer[0], 404)

    def test_documents_and_private_photos(self):
        with closing(self.server.store.connect()) as db, db:
            self.assertEqual(sorted(privacy_scan.Visible(self.admin, db).photos), PHOTOS)
            for module in ('documents', 'nudity'):
                self.assertEqual(sorted(self.store.processing_handlers[module].eligible(db)), PHOTOS)

    def test_pets(self):
        from hosting import pet_review
        with closing(self.server.store.connect()) as db, db:
            self.assertNotIn(KEY, json.dumps(pet_review.review(self.admin, db, None, '')))

    def test_old_photos(self):
        self.put([self.item | {'date': ''}])
        status, _ = self.request('/api/admin/held/name-old', {'photos': [KEY], 'member': self.server.store.site_settings()['members'][0]['id']})
        self.assertEqual(status, 409)

    def test_the_date_and_place_tools_move_a_video_and_keep_it_one(self):
        dates = '/api/admin/dates/'
        change = {'event': 'event', 'date': '2019-08-02', 'photos': [KEY]}
        ticket = self.request(dates + 'preview', change)[1]['ticket']
        status, done = self.request(dates + 'apply', change | {'ticket': ticket})
        self.assertEqual(status, 200, done)
        moved = self.request('/api/library/year/2019')[1]['events'][0]
        self.assertEqual((moved['cover'], moved['photos'][0]['media'], moved['photos'][0]['play']), (KEY, 'video', self.item['play']))
        self.assertEqual(self.request(dates + 'undo', {'undo': done['undo']})[0], 200)
        # An event the album made itself is grouped again from the start.
        with closing(self.store.connect()) as db, db:
            db.execute("DELETE FROM upload_events WHERE id='event'")
        self.put([self.item | {'lat': .5, 'lon': -30.5}], 'uploaded-event-1')
        with closing(self.store.connect()) as db, db:
            db.execute("UPDATE upload_events SET payload=json_set(payload,'$.titleSource','auto')")
        homes = {'homes': [{'id': 'home-1', 'name': 'Home', 'place': 'Seaside', 'lat': .6, 'lon': -30.4, 'from': None, 'until': None}],
                 'grouping': {'weeklyHomeGroups': True, 'awayKm': 100, 'bridgeKm': 300}}
        status, plan = self.request('/api/admin/homes/preview', homes)
        self.assertEqual(status, 200, plan)
        status, done = self.request('/api/admin/homes/apply', homes | {'ticket': plan['ticket']})
        self.assertEqual(status, 200, done)
        items = [item for event in self.request('/api/library/year/2020')[1]['events'] for item in event['photos'] if item['id'] == KEY]
        self.assertEqual([(item['media'], item['play'], item['seconds']) for item in items], [('video', self.item['play'], 9.5)])

    def test_the_work_after_a_restore(self):
        with closing(self.server.store.connect()) as db, db:
            db.execute("INSERT INTO processing_rebuild VALUES(1,'first')")
        processing_backup.rebuild(self.admin)
        with closing(self.server.store.connect()) as db, db:
            self.assertEqual([photo for photo, in db.execute('SELECT DISTINCT photo FROM processing_item ORDER BY photo')], PHOTOS)

    def test_highlights(self):
        with closing(self.server.store.connect()) as db, db:
            self.assertEqual(sorted(highlights.visible_index(self.admin, db)), PHOTOS)
        self.assertEqual(sorted(highlights.context(self.admin)['index']), PHOTOS)

    def test_printing_and_downloads(self):
        self.assertEqual(self.request(f'/api/upload-media/{VIDEO}/print', raw=True)[0], 404)
        self.assertEqual(self.request('/api/download/photo/' + KEY, raw=True)[0], 404)
        self.assertEqual(self.request('/api/download', {'photos': [KEY], 'title': 'Summer'})[0], 404)
        status, answer = self.request('/api/download', {'photos': [KEY, *PHOTOS], 'title': 'Summer'})
        self.assertEqual((status, answer['photos']), (200, 3))
        with zipfile.ZipFile(io.BytesIO(self.request(answer['url'], raw=True)[1])) as archive:
            self.assertEqual(len(archive.namelist()), 3)


if __name__ == '__main__':
    unittest.main()
