"""The review of held videos (hosting/video_review.py): what an administrator sees and decides, and how it is undone.
The held pictures are made-up colours."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import time
import unittest
from unittest.mock import patch

from PIL import Image

from hosting import ffmpeg_tools, video_frames, video_review, videos
from test_video_copies import generate
from test_videos_base import VideoAlbum

TOOLS = ffmpeg_tools.status()
PRIVATE = {'privacy': 'hold', 'found': [{'at': 3.5, 'why': ['private']}]}


class Reviewing(VideoAlbum):
    def held(self, client='v-1', status='similar', batch=None, content=b'copy', **details):
        video = self.start(client.encode() * 50, client=client, batch=batch)[1]['video']
        for size in ('full', 'preview', 'thumb', 'play'):
            target = self.store.videos.target(video, size)
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(content if size == 'play' else size.encode())
        self.file(video).unlink(missing_ok=True)
        self.change('UPDATE video_files SET status=?,offset=size,details=? WHERE id=?', status,
                    json.dumps({'made': 1, 'seconds': 8.0, 'date': '2026-07-04T20:30:00', 'privacy': 'clear', **details}), video)
        return video

    def admin(self, path, payload=None):
        status, body, _ = self.as_admin(path, payload)
        return status, json.loads(body)

    def decide(self, action, video, **more):
        return self.admin('/api/admin/videos/decide', {'action': action, 'video': video, **more})

    def waiting(self, asked=''):
        status, answer = self.admin('/api/admin/videos/held' + asked)
        self.assertEqual(status, 200, answer)
        return answer

    def state(self, video):
        row = self.row(video)
        return row['status'], json.loads(row['details'])


class DecisionTests(Reviewing):
    def test_the_list_says_why_and_when(self):
        private = self.held(**PRIVATE)
        document = self.held('v-2', 'document', found=[{'at': 2, 'why': ['document']}], date='')
        self.held('v-3', 'ready')
        answer = self.waiting()
        self.assertEqual((answer['total'], [card['id'] for card in answer['videos']], answer['last']), (2, [private, document], None))
        first, second = answer['videos']
        self.assertEqual((first['private'], first['document'], first['found'], first['date'][:10], first['seconds']), (True, False, PRIVATE['found'], '2026-07-04', 8.0))
        self.assertEqual((second['private'], second['document'], second['date']), (False, True, ''))
        self.assertEqual(self.as_admin(first['preview'])[:2], (200, b'preview'))
        self.assertEqual(self.as_admin(first['play'])[:2], (200, b'copy'))
        self.assertEqual(self.admin('/api/admin/inbox')[1]['held']['video'], 2)

    def test_many_videos_come_in_pages(self):
        with patch('hosting.video_review.PAGE', 2):
            ids = [self.held(f'v-{number}') for number in range(5)]
            for asked, wanted in ((0, ids[:2]), (3, ids[2:4]), (4, ids[4:]), (99, ids[4:])):
                self.assertEqual([card['id'] for card in self.admin(f'/api/admin/videos/held?offset={asked}')[1]['videos']], wanted)

    def test_only_an_administrator_gets_anything(self):
        video = self.held(**PRIVATE)
        for path, payload in (('/api/admin/videos/held', None), (f'/api/admin/videos/{video}/frame?at=3.5', None),
                              ('/api/admin/videos/decide', {'action': 'allow', 'video': video, 'privacyChecked': True})):
            self.assertEqual(self.ask(path, payload)[0], 401, path)
        self.assertEqual(self.ask(f'/api/upload-media/{video}/play')[0], 404)
        self.assertEqual(self.state(video)[0], 'similar')

    def test_a_private_video_needs_the_word_that_somebody_watched_it(self):
        video = self.held(**PRIVATE)
        for said in ({}, {'privacyChecked': 'yes'}):
            self.assertEqual(self.decide('allow', video, **said)[0], 400)
        self.assertEqual(self.state(video)[0], 'similar')
        self.assertEqual(self.decide('allow', video, privacyChecked=True)[0], 200)
        self.assertEqual(self.state(video)[0], 'ready')
        self.assertEqual(self.decide('allow', video, privacyChecked=True)[0], 404, 'it is decided')
        unread = self.held('v-2', privacy='unavailable', found=[{'at': 0, 'why': ['unavailable']}])
        self.assertEqual(self.decide('allow', unread)[0], 400)
        self.assertEqual(self.decide('allow', self.held('v-3', 'document'))[0], 200, 'a document is not private')
        with closing(self.store.connect()) as db:
            log = db.execute("SELECT action,photo FROM admin_log WHERE action LIKE 'video-%' ORDER BY rowid").fetchall()
        self.assertEqual([tuple(row) for row in log][0], ('video-allow', 'upload-' + video))
        self.assertEqual(len(log), 2)

    def test_a_video_without_a_date_gets_one(self):
        video = self.held(date='')
        for date in ('', 'soon', '2026-13-01', 7):
            self.assertEqual(self.decide('allow', video, date=date)[0], 400, date)
        step = self.decide('allow', video, date='2026-07-04')[1]['batch']
        self.assertEqual((self.state(video)[0], self.state(video)[1]['date']), ('ready', '2026-07-04T00:00:00'))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 200)
        self.assertEqual((self.state(video)[0], self.state(video)[1].get('date'), 'held' in self.state(video)[1]), ('similar', None, False))
        known = self.held('v-2')
        self.decide('allow', known, date='2020-01-01')
        self.assertEqual(self.state(known)[1]['date'], '2026-07-04T20:30:00', 'the date in the file wins')

    def test_a_guess_is_filled_in_and_a_person_keeps_or_changes_it(self):
        video = self.held(date='', guess='2005-07-01T18:30:00')
        card = self.waiting()['videos'][0]
        self.assertEqual((card['date'], card['guess'], card['unnamed']), ('', '2005-07-01T18:30:00', False))
        self.assertEqual(self.decide('allow', video)[0], 400, 'nobody has looked at the day')
        for day, wanted in (('2005-07-01', '2005-07-01T18:30:00'), ('2004-08-02', '2004-08-02T00:00:00')):
            step = self.decide('allow', video, date=day)[1]['batch']
            self.assertEqual((self.state(video)[1]['date'], self.state(video)[1]['dateFrom']), (wanted, 'administrator'))
            self.admin('/api/admin/held/undo', {'batch': step})
            self.assertEqual((self.state(video)[1].get('date'), self.waiting()['videos'][0]['guess']), (None, '2005-07-01T18:30:00'))

    def test_only_an_administrator_reads_that_a_date_is_not_sure(self):
        sure, unsure = self.held(status='published'), self.held('v-2', 'published', dateUncertain=True)
        self.assertEqual([self.admin(f'/api/admin/videos/{video}/date') for video in (sure, unsure, 'a' * 32)],
                         [(200, {'uncertain': ''}), (200, {'uncertain': '2026-07-04T20:30:00'}), (200, {'uncertain': ''})])
        self.assertEqual(self.ask(f'/api/admin/videos/{unsure}/date')[0], 401)

    def test_each_step_can_be_undone(self):
        first, second = self.held(**PRIVATE), self.held('v-2', 'document')
        before = self.state(first), self.state(second)
        self.decide('dismiss', first)
        self.decide('allow', second)
        self.assertEqual((self.state(first)[0], self.state(second)[0]), ('dismissed', 'ready'))
        last = self.waiting()['last']
        self.assertEqual((last['videos'], last['allowed']), (1, 1))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': last['step']})[1]['returned'], 1)
        last = self.waiting()['last']
        self.assertEqual((last['videos'], last['allowed']), (1, 0))
        self.admin('/api/admin/held/undo', {'batch': last['step']})
        self.assertEqual((self.state(first), self.state(second), self.waiting()['last']), (*before, None))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': last['step']})[0], 404)

    def test_what_was_deleted_for_good_does_not_come_back_this_way(self):
        video = self.held()
        self.change('INSERT INTO removed_photos(id,sha,at) VALUES(?,?,?)', 'upload-' + 'b' * 32, self.row(video)['sha256'], '2026-07-05')
        self.assertEqual(self.decide('allow', video)[0], 400)
        self.assertEqual(self.decide('dismiss', video)[0], 200)

    def test_an_allowed_video_is_not_deleted_after_thirty_days(self):
        allowed, unseen = self.held(), self.held('v-2', 'ready')
        self.decide('allow', allowed)
        self.change('UPDATE video_files SET touched=?', time.time() - 31 * 86400)
        self.store.videos.expire()
        self.assertEqual((self.state(allowed)[0], self.row(unseen)), ('ready', None))

    def files(self, video):
        return [path.name for path in (self.root / 'uploads').rglob(f'*{video}*')]

    def later(self, days):
        """Move every decision into the past."""
        self.change("UPDATE video_files SET details=json_set(details,'$.held.at',json_extract(details,'$.held.at')-?) WHERE json_extract(details,'$.held.at')>0", int(days * 86400))

    def test_a_video_set_aside_goes_after_thirty_days_and_no_other(self):
        aside, allowed, waiting = self.held(**PRIVATE, lat=.5), self.held('v-2'), self.held('v-3', 'document')
        for video in (aside, allowed, waiting):
            (self.root / f'uploads/originals/{video}.mp4').write_bytes(b'original')
        self.change("INSERT OR REPLACE INTO upload_hints VALUES(?,'asset-1','1','2026-07-04T20:30:00',.5,-30.5)", aside)
        self.decide('dismiss', aside)
        step = self.waiting()['last']['step']
        self.decide('allow', allowed)
        others = self.state(waiting)
        self.later(29.9)
        self.store.videos.expire()
        self.assertEqual((self.state(aside)[0], len(self.files(aside))), ('dismissed', 5))
        self.later(.2)
        self.store.videos.expire()
        self.assertEqual((self.state(aside), self.files(aside)), (('removed', {}), []))
        with closing(self.store.connect()) as db:
            self.assertEqual(tuple(db.execute('SELECT asset,taken,lat,lon FROM upload_hints WHERE file=?', (aside,)).fetchone()), ('asset-1', None, None, None))
        self.assertEqual((self.state(allowed)[0], len(self.files(allowed)), self.state(waiting), len(self.files(waiting))), ('ready', 5, others, 5))
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': step})[0], 404)
        self.assertEqual(self.as_admin(f'/api/admin/upload-media/{aside}/play')[0], 404)
        again = self.start(b'v-1' * 50, client='v-9')[1]
        self.assertEqual((again['state'], self.state(again['video'])[0]), ('received', 'removed'), 'it stays out')
        self.assertEqual(self.waiting()['last']['allowed'], 1)
        page = (Path(__file__).parent / 'dist/admin-videos.js').read_text(encoding='utf-8')
        self.assertEqual(page.count(f'are deleted after {video_review.ASIDE_DAYS} days.'), 3, 'the page says so each time')
        import build_locales
        _, admin_translated = build_locales.admin_scripts(Path(__file__).parent / 'dist')
        page = '\n'.join((Path(__file__).parent / 'dist' / f'{s}.js').read_text(encoding='utf-8') for s in admin_translated)
        self.assertEqual(page.count(f'The files of its videos are deleted after {video_review.ASIDE_DAYS} days.'), 1, 'and before an import is discarded')

    def test_a_video_that_came_back_from_its_step_has_its_time_again(self):
        video = self.held()
        self.decide('dismiss', video)
        self.later(29)
        self.admin('/api/admin/held/undo', {'batch': self.waiting()['last']['step']})
        self.decide('dismiss', video)
        self.later(2)
        self.store.videos.expire()
        self.assertEqual((self.state(video)[0], len(self.files(video))), ('dismissed', 4))

    def test_a_stop_before_the_files_are_gone_is_made_up_at_the_next_start(self):
        video = self.held()
        self.decide('dismiss', video)
        self.later(31)
        with patch.object(self.store.videos, 'unlink'):
            self.store.videos.expire()
        self.assertEqual((self.state(video)[0], len(self.files(video))), ('removed', 4))
        self.restart()
        self.assertEqual(self.files(video), [])

    def test_a_discarded_import_takes_its_videos_and_gives_them_back(self):
        videos_ = [self.held(**PRIVATE), self.held('v-2', 'document'), self.held('v-3', 'ready')]
        self.change('INSERT INTO import_runs(token,source,library,started) VALUES(?,?,?,?)', 'a' * 64, 'apple-photos', 'LIB-1', 1)
        self.change("INSERT INTO import_dispatch(batch,run,digest,amount,manifest,attempts) VALUES(?,?,'d',3,'{}',5)", self.batch, 'a' * 64)
        blocked = next(run for run in self.admin('/api/admin/imports')[1]['background'] if run.get('dispatchId'))
        status, done = self.admin('/api/admin/imports/dispatch', {'action': 'dismiss', 'dispatchId': blocked['dispatchId'],
                                                                  'ticket': blocked['dispatchTicket'], 'confirmed': True})
        self.assertEqual(status, 200, done)
        self.assertEqual([self.state(video)[0] for video in videos_], ['dismissed'] * 3)
        self.assertEqual(self.waiting()['last']['step'], done['heldBatch'])
        self.assertTrue(all(abs(self.state(video)[1]['held']['at'] - time.time()) < 60 for video in videos_), 'their thirty days begin now')
        self.assertEqual(self.admin('/api/admin/held/undo', {'batch': done['heldBatch']})[1]['returned'], 3)
        self.assertEqual([self.state(video)[0] for video in videos_], ['similar', 'document', 'similar'], 'a person decides about the one that was ready')
        with closing(self.store.connect()) as db:
            self.assertNotIn('discarded', json.loads(db.execute('SELECT payload FROM upload_batches WHERE id=?', (self.batch,)).fetchone()[0]))


class FrameTests(Reviewing):
    def frame(self, video, at):
        return self.as_admin(f'/api/admin/videos/{video}/frame?at={at}')

    def test_the_picture_is_made_when_it_is_opened_and_not_kept(self):
        video, made = self.held(**PRIVATE), []
        def picture(ffmpeg, path, at, out, stop):
            made.append((path, at))
            out.write_bytes(b'picture')
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'ready', 'ffmpeg': 'ffmpeg'})), patch.object(video_frames, 'picture', picture):
            status, body, headers = self.frame(video, 3.5)
            self.assertEqual((status, body, headers['Content-Type'], headers['Cache-Control']), (200, b'picture', 'image/jpeg', 'private, no-store'))
            for other in ('3.4', '0', '-1', 'nan', '', '1e3', '3.5&at=0'):
                self.assertEqual(self.frame(video, other)[0], 200 if other.startswith('3.5') else 404, other)
            self.decide('dismiss', video)
            self.assertEqual(self.frame(video, 3.5)[0], 404)
        self.assertEqual(made, [(self.store.videos.target(video, 'play'), 3.5)] * 2, 'only the pictures that held it start FFmpeg')
        self.assertEqual(list((self.root / 'uploads/video').glob('.work-*')), [])

    def test_a_picture_that_cannot_be_made_says_so(self):
        video = self.held(**PRIVATE)
        with patch.object(video_frames, 'picture', side_effect=video_frames.video_copies.Failed('exit')), \
                patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'ready', 'ffmpeg': 'ffmpeg'})):
            self.assertEqual(self.frame(video, 3.5)[0], 400)
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: {'state': 'missing'})):
            self.assertEqual(self.frame(video, 3.5)[0], 400)
        self.assertEqual(list((self.root / 'uploads/video').glob('.work-*')), [])

    @unittest.skipIf(TOOLS['state'] == 'missing' and os.environ.get('OURDAYS_REQUIRE_FFMPEG') != '1', 'ffmpeg is not installed')
    def test_a_real_picture(self):
        clip = generate(self.base / 'clip.mp4', '-f', 'lavfi', '-i', 'color=blue:size=320x240:rate=25:duration=3', '-f', 'lavfi', '-i', 'color=red:size=320x240:rate=25:duration=3',
                        '-filter_complex', '[0][1]concat=n=2[v]', '-map', '[v]')
        video = self.held(content=clip.read_bytes(), **PRIVATE)
        with patch.object(videos.Videos, 'tools', staticmethod(lambda: TOOLS)):
            status, body, _ = self.frame(video, 3.5)
        self.assertEqual(status, 200, body[:200])
        with Image.open(io.BytesIO(body)) as image:
            red, _, blue = image.convert('RGB').getpixel((160, 120))
        self.assertTrue(red > 180 > 90 > blue)


if __name__ == '__main__':
    unittest.main()
