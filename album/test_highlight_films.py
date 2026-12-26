"""Videos in highlights: which ones take part, how long they play, and that no day and no old highlight is lost."""
from contextlib import closing
import json
import random
import shutil
import subprocess
import unittest
from pathlib import Path

from hosting import highlight_films, highlight_video, highlights
from test_stills import KEY, VIDEO, VideoAlbum

ROOT = Path(__file__).resolve().parent


def one(ident, date, seconds=0, score=1., event='e'):
    return dict(photo=ident, event=event, date=date, year=date[:4] or 'unknown', score=score, seconds=seconds)


class PartTests(unittest.TestCase):
    def test_a_long_video_starts_after_its_first_second_and_a_short_one_plays_whole(self):
        for whole, start, seconds in ((60, 1, 10), (12, 1, 10), (11, .5, 10), (10, 0, 10), (9.57, 0, 9.5), (2.04, 0, 2), (.7, 0, 2),
                                      (None, 0, 10), (0, 0, 10), (True, 0, 10), (float('nan'), 0, 10)):
            part = highlight_films.part({'seconds': whole})
            self.assertEqual((part['from'], part['seconds']), (start, seconds), whole)
            if whole and whole >= 2:
                self.assertLessEqual(part['from'] + part['seconds'], whole)


class MixTests(unittest.TestCase):
    settings = dict(secondsPerPhoto=5, yearCards=True)

    def mix(self, chosen, films, target, pinned=(), cap=None):
        return highlight_films.mix(chosen, films, set(pinned), lambda some: highlights.length(self.settings, some) <= target, cap)

    def test_a_video_takes_the_time_of_the_weakest_photos_of_its_own_day(self):
        photos = [one(f'a{n}', f'2020-05-01T1{n}:00', score=n) for n in range(4)] + [one(f'b{n}', f'2020-05-02T1{n}:00', score=0) for n in range(4)]
        after = self.mix(photos, [one('v', '2020-05-01T19:00', 10)], highlights.length(self.settings, photos))
        self.assertEqual({c['photo'] for c in photos} - {c['photo'] for c in after}, {'a0', 'a1'})
        self.assertIn('v', {c['photo'] for c in after})

    def test_a_day_with_only_photos_stays(self):
        # Every day has one photo and the show is full: a video of another day finds no place.
        photos = [one(f'p{n}', f'2020-05-0{n}T10:00') for n in range(1, 9)]
        full = highlights.length(self.settings, photos)
        self.assertEqual(self.mix(photos, [one('v', '2020-06-01T10:00', 10)], full), photos)
        # A shorter one of a day in the show stands for that day.
        after = self.mix(photos, [one('v', '2020-05-03T12:00', 5)], full)
        self.assertEqual({c['photo'] for c in after}, {f'p{n}' for n in (1, 2, 4, 5, 6, 7, 8)} | {'v'})
        self.assertEqual(self.mix(photos, [one('v', '2020-05-03T12:00', 5)], full, pinned=['p3']), photos)

    def test_no_photo_day_is_lost_whatever_the_album_holds(self):
        dice = random.Random(7)
        for _ in range(300):
            day = lambda: f'20{dice.randint(18, 20)}-05-0{dice.randint(1, 9)}T1{dice.randint(0, 9)}:00'
            photos = [one(f'p{n}', day(), score=dice.random(), event=f'e{dice.randint(0, 9)}') for n in range(dice.randint(0, 24))]
            films = [one(f'v{n}', day(), dice.choice((2, 4.5, 10)), dice.random(), f'e{dice.randint(0, 9)}') for n in range(dice.randint(0, 9))]
            pinned = {c['photo'] for c in photos if dice.random() < .2}
            target = highlights.length(self.settings, photos) + dice.choice((0, 0, 3, 12))
            after = self.mix(photos, films, target, pinned, dice.choice((None, 2)))
            ids = [c['photo'] for c in after]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertLessEqual(pinned, set(ids))
            self.assertLessEqual({c['date'][:10] for c in photos}, {c['date'][:10] for c in after})
            self.assertLessEqual(highlights.length(self.settings, after), target)
            self.assertLessEqual(4 * sum(bool(c['seconds']) for c in after), len(after))

    def test_at_most_a_quarter_and_each_day_before_a_second_video_of_one(self):
        photos = [one(f'p{n}', f'2020-05-{n + 1:02}T10:00') for n in range(9)]
        films = [one('v1', '2020-05-01T11:00', 10, 9), one('v2', '2020-05-01T12:00', 10, 8), one('v3', '2020-05-02T11:00', 10, 1), one('v4', '2020-05-03T11:00', 10, 0)]
        after = self.mix(photos, films, 1000)
        self.assertEqual([c['photo'] for c in after if c['seconds']], ['v1', 'v3', 'v4'])
        self.assertEqual([c['photo'] for c in self.mix(photos[:2], films, 1000) if c['seconds']], [])

    def test_one_event_does_not_crowd_the_show(self):
        photos = [one('a1', '2020-05-01T10:00', event='a'), one('a2', '2020-05-01T11:00', event='a')] + [
            one(f'{name}{n}', f'2020-05-{at:02}T1{n}:00', event=name) for at, name in enumerate('bcd', 2) for n in range(3)]
        film, full = one('v', '2020-05-01T12:00', 5, event='a'), highlights.length(self.settings, photos)
        self.assertIn(film, self.mix(photos, [film], full, cap=2))                          # in place of a photo of its event
        self.assertEqual(self.mix(photos, [film], full, pinned=['a1', 'a2'], cap=2), photos)
        self.assertIn(film, self.mix(photos, [film], full + 5, pinned=['a1', 'a2'], cap=2))   # there is room, nobody leaves


class AlbumTests(VideoAlbum):
    api = '/api/admin/highlights'

    def setUp(self):
        super().setUp()
        self.item |= {'people': ['Mia'], 'seconds': 14.2}
        self.stills = [{'id': f'day{day}-{n}', 'src': '/media/a.jpg', 'preview': '/media/a.jpg', 'thumb': '/media/a.jpg', 'people': ['Mia'],
                        'date': f'2020-05-0{day}T1{n}:00:00'} for day in (1, 2) for n in range(5)]

    def album(self, *more):
        self.put([self.item, *self.stills, *more])

    def make(self, **body):
        code, h = self.request(self.api, {'people': ['mia'], 'minutes': 1, 'yearCards': False, **body})
        self.assertEqual(code, 200, h)
        return h

    def change(self, h, tail, **body):
        code, new = self.request(f"{self.api}/{h['id']}{tail}", {'revision': h['revision'], **body})
        self.assertEqual(code, 200, new)
        return new

    def films(self, h):
        return [i for i in h['items'] if i.get('media')]

    def test_the_administrator_and_the_family_get_the_same_part(self):
        self.album()
        h = self.make()
        film, = self.films(h)
        self.assertEqual({key: film[key] for key in ('photo', 'media', 'play', 'from', 'seconds')},
                         {'photo': KEY, 'media': 'video', 'play': f'/api/admin/upload-media/{VIDEO}/play', 'from': 1, 'seconds': 10})
        for address in (film['play'], film['full'], film['thumb']):
            self.assertEqual(self.request(address, raw=True)[0], 200, address)
        # A minute holds ten photos of 5 s; the video stands for two of them, and both days are still there.
        self.assertEqual({key: h['summary'][key] for key in ('used', 'needed', 'seconds', 'verdict')}, {'used': 9, 'needed': 9, 'seconds': 56, 'verdict': 'ok'})
        self.assertEqual({i['date'][:10] for i in h['items']}, {'2020-05-01', '2020-05-02'})
        self.change(h, '/approve')
        self.cookie = ''
        listed = self.request('/api/highlights')[1]['highlights'][0]
        show = self.request('/api/highlights/' + h['id'])[1]
        self.assertLessEqual({'media', 'play', 'from', 'seconds'}, self.films(show)[0].keys())
        self.assertEqual((listed['videos'], listed['seconds'], listed['itemCount']), (1, h['summary']['seconds'], len(h['items'])))
        self.assertEqual(self.films(show)[0] | {'play': ''}, {key: film[key] for key in self.films(show)[0]} | {
            'play': '', 'full': self.item['preview'], 'thumb': self.item['thumb']})
        self.assertEqual(self.films(show)[0]['play'], self.item['play'])

    def test_an_older_highlight_keeps_its_photos_until_somebody_chooses_again(self):
        self.put(self.stills)
        h = self.change(self.make(), '/approve')
        before = self.request('/api/highlights/' + h['id'])[1]
        self.album()
        self.assertEqual(self.request('/api/highlights/' + h['id'])[1], before)
        now = self.request(f"{self.api}/{h['id']}")[1]
        self.assertEqual({key: now[key] for key in ('items', 'pending', 'rebuild')}, {key: h[key] for key in ('items', 'pending', 'rebuild')})
        self.assertEqual({key: now['summary'][key] for key in ('needed', 'used', 'seconds')}, {'needed': 10, 'used': 10, 'seconds': 56})
        found = self.change(h, '/build', preview=True)
        self.assertEqual((found['diff']['added'], len(found['diff']['removed'])), ([KEY], 2))
        self.assertEqual(len(self.films(self.change(h, '/build', ticket=found['ticket']))), 1)

    def test_a_video_can_be_taken_out_pinned_and_put_in_like_a_photo(self):
        self.album()
        h = self.make()
        out = self.change(h, '/items', action='remove', photo=KEY)
        self.assertEqual((self.films(out), len(out['items']), out['excluded']), ([], 9, [KEY]))
        self.assertEqual(self.films(self.change(out, '/build', preview=True)['proposal']), [])
        back = self.change(out, '/items', action='restore', photo=KEY)
        self.assertEqual(self.films(back), [])
        photo = back['items'][0]['photo']
        offers = self.request(f"{self.api}/{h['id']}/alternatives?limit=10&photo={photo}")[1]['alternatives']
        self.assertEqual([(o['photo'], o['seconds']) for o in offers if o.get('media')], [(KEY, 10)])
        put = self.change(back, '/items', action='replace', photo=photo, **{'with': KEY})
        self.assertEqual((self.films(put)[0]['pinned'], put['summary']['seconds']), (True, 6 + 8 * 5 + 10))
        # What an administrator pinned stays, also when it is more than a quarter.
        short = self.change(put, '', minutes=.5)
        self.assertTrue(short['rebuild'])
        short = self.change(short, '/build')
        self.assertEqual([i['photo'] for i in self.films(short)], [KEY])
        self.assertLessEqual(short['summary']['seconds'], 30)

    def test_a_photo_takes_the_place_of_a_video_that_was_taken_out(self):
        # Three videos with a heart, and room for two: the third is the best item left.
        more = [self.item | {'id': 'upload-' + n * 32, 'date': f'2020-05-01T0{n}:00:00'} for n in '67']
        with closing(self.server.store.connect()) as db, db:
            db.executemany('INSERT INTO favourites VALUES(?,?)', [(item['id'], '2020-06-01') for item in more])
        self.album(*more)
        h = self.make()
        self.assertEqual(len(self.films(h)), 2)
        out = self.change(h, '/items', action='remove', photo=self.films(h)[0]['photo'])
        self.assertEqual((len(self.films(out)), len(out['items'])), (1, len(h['items'])))

    def test_a_hidden_video_leaves_the_show(self):
        self.album()
        h = self.change(self.make(), '/approve')
        self.hide([KEY])
        show = self.request('/api/highlights/' + h['id'])[1]
        self.assertEqual((self.films(show), show.get('videos'), show['itemCount'], show['seconds']), ([], None, 8, 46))
        self.assertNotIn(KEY, json.dumps(show))

    def test_a_video_of_the_same_minute_leaves_the_photo_in(self):
        self.item['date'] = self.stills[0]['date']
        self.album()
        with closing(self.server.store.connect()) as db, db:
            db.execute('INSERT INTO favourites VALUES(?,?)', ('day1-0', '2020-06-01'))
        ids = {i['photo'] for i in self.make(minutes=2)['items']}
        self.assertLessEqual({KEY, 'day1-0'}, ids)

    def test_events_say_how_many_photos_and_videos_they_have(self):
        self.album()
        self.put([self.item | {'id': 'upload-' + '6' * 32}], 'only-a-video')
        events = {e['id']: (e['photos'], e.get('videos')) for e in self.request(self.api + '/options')[1]['events']}
        self.assertEqual((events['event'][1], events['only-a-video']), (1, (0, 1)))
        self.put(self.stills)
        self.assertNotIn('videos', next(e for e in self.request(self.api + '/options')[1]['events'] if e['id'] == 'event'))

    @unittest.skipUnless(shutil.which('node'), 'Node.js runs the page')
    def test_the_page_the_list_and_the_mp4_count_the_same_seconds(self):
        self.item['seconds'] = 7.46
        self.album({**self.item, 'id': 'upload-' + '6' * 32, 'date': '2020-05-02T18:00:00', 'seconds': 3.3})
        h = self.change(self.make(minutes=2, yearCards=True), '/approve')
        show = self.request('/api/highlights/' + h['id'])[1]
        self.assertEqual(sorted(i['seconds'] for i in self.films(show)), [3.3, 7.4])
        script = "const p=require('./dist/highlight-player.js');let s='';process.stdin.on('data',d=>s+=d).on('end',()=>console.log(p.timeline(JSON.parse(s)).length))"
        page = float(subprocess.run(['node', '-e', script], input=json.dumps(show), capture_output=True, text=True, encoding='utf-8', check=True, cwd=ROOT).stdout)
        with closing(self.server.store.connect()) as db:
            made = highlight_video.plan(self.admin, highlights._row(db, h['id']), '1080p')
        self.assertEqual([round(n, 3) for n in (page, made['seconds'], h['summary']['seconds'])], [show['seconds']] * 3)

    def test_closing_the_album_stops_an_active_video_render_promptly(self):
        """Renderer.close() kills the active child process and returns within its short time limit."""
        import sys, threading, time
        started = threading.Event()
        child = []
        def slow_run(_cmd, _seconds, job, _tick):
            proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
            child.append(proc)
            job['proc'] = proc
            started.set()
            try:
                proc.wait()
            finally:
                job['proc'] = None
            if job['stop'].is_set():
                raise highlight_video.Stopped
        self.put(self.stills)
        h = self.change(self.make(minutes=1, yearCards=False, zoom=False), '/approve')
        r = self.admin.highlight_video = highlight_video.Renderer(self.admin, run=slow_run, ffmpeg='ffmpeg')
        st, _ = self.request(f"{self.api}/{h['id']}/render", {'revision': h['revision'], 'quality': '1080p'})
        self.assertEqual(st, 200)
        self.assertTrue(started.wait(10), 'render child did not start')
        t0 = time.monotonic()
        r.close(wait=2)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 2.0)
        self.assertIsNotNone(child[0].poll(), 'active render subprocess must be terminated on close')
        self.assertIsNone(r.job)
        # Even if a worker ignores stop, close(wait=...) bounds shutdown time.
        stuck = threading.Event()
        r.job = {'id': 'stuck', 'stop': threading.Event(), 'proc': None}
        r.thread = threading.Thread(target=stuck.wait, args=(5,), daemon=True)
        r.thread.start()
        try:
            t1 = time.monotonic()
            r.close(wait=0.15)
            self.assertLess(time.monotonic() - t1, 1.0)
        finally:
            stuck.set()
            r.thread.join(2)
            r.job = None


if __name__ == '__main__':
    unittest.main()
