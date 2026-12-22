"""Videos in the MP4 of a highlight: the part the pages play, its sound, and an export that leaves the computer to imports."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

from hosting import highlight_clips, highlight_video, highlights
from test_admin_base import AdminBase
from test_stills import KEY, VIDEO, VideoAlbum

TOOLS = shutil.which('ffmpeg') and shutil.which('ffprobe')


class TrackTests(unittest.TestCase):
    def test_the_sounds_lie_at_their_places_in_silence(self):
        with tempfile.TemporaryDirectory() as folder:
            parts = [Path(folder, name) for name in 'ab']
            for part, byte in zip(parts, (b'\1', b'\2')):
                part.write_bytes(byte * 4 * 4800)
            out = Path(highlight_clips.sound_track([(.5, parts[0]), (1, parts[1])], 2, Path(folder, 'out'))).read_bytes()
        second = 4 * 48000
        self.assertEqual(len(out), 2 * second)
        self.assertEqual((out.index(b'\1'), out.index(b'\2'), out.count(b'\1'), out.count(b'\2')), (second // 2, second, 19200, 19200))


class ExportTests(VideoAlbum):
    api = '/api/admin/highlights'

    def setUp(self):
        super().setUp()
        self.addCleanup(self.opened.clear)      # an export does open the poster: it stands for a video that cannot be read
        self.item |= {'people': ['Mia'], 'seconds': 14.2}
        stills = [{'id': f'p-{n}', 'src': '/media/a.jpg', 'preview': '/media/a.jpg', 'thumb': '/media/a.jpg', 'people': ['Mia'],
                   'date': f'2020-05-01T1{n}:00:00'} for n in range(5)]
        self.put([self.item, *stills])

    def fake(self, broken=''):
        """FFmpeg that writes down its commands. A command with `broken` in it fails."""
        self.commands = []
        def run(cmd, seconds, job, tick):
            self.commands.append(cmd)
            if broken and any(broken in str(part) for part in cmd):
                raise RuntimeError('no')
            Path(cmd[-1]).write_bytes(b'\1' * 4 * 48000)
        self.admin.highlight_video = highlight_video.Renderer(self.admin, run=run, ffmpeg='ffmpeg')

    def approved(self, **body):
        code, h = self.request(self.api, {'people': ['mia'], 'minutes': 1, 'yearCards': False, 'ageCaptions': False, **body})
        self.assertEqual(code, 200, h)
        code, h = self.request(f"{self.api}/{h['id']}/approve", {'revision': h['revision']})
        self.assertEqual(code, 200, h)
        self.assertEqual([i['photo'] for i in h['items'] if i.get('media')], [KEY])
        return h

    def render(self, h):
        code, answer = self.request(f"{self.api}/{h['id']}/render", {'revision': h['revision'], 'quality': '1080p'})
        self.assertEqual(code, 200, answer)

    def finished(self, h):
        self.admin.highlight_video.thread.join(60)
        done = self.request(f"{self.api}/{h['id']}")[1]['render']
        self.assertEqual(done['state'], 'done', done)
        return done

    def named(self, word):
        return [cmd for cmd in self.commands if word in Path(cmd[-1]).name]

    def test_the_part_comes_from_the_copy_for_watching(self):
        self.fake()
        h = self.approved()
        self.render(h)
        self.assertNotIn('skipped', self.finished(h))
        (clip,), (sound,), parts, (final,) = self.named('clip-00001.mp4'), self.named('.pcm'), self.named('part-'), self.named('.part.')
        for cmd in (clip, sound):
            self.assertEqual([cmd[cmd.index(key) + 1] for key in ('-ss', '-t', '-i')], ['1.000', '10.000', str(self.store.root / f'video/{VIDEO}.mp4')])
            self.assertIn('file', cmd[cmd.index('-protocol_whitelist') + 1])
        self.assertEqual(clip[clip.index('-frames:v') + 1], str(round(10.8 * 30)))       # it stands still while the next one fades in
        self.assertIn(clip[-1], parts[0])
        self.assertIn('s16le', final)
        for cmd in self.commands:
            self.assertIn('-filter_threads', cmd)

    def test_with_music_a_video_brings_no_sound(self):
        self.fake()
        song = 'ab' * 16
        music = highlights.music_root(self.store)
        music.mkdir(parents=True, exist_ok=True)
        (music / f'{song}.m4a').write_bytes(b'music')
        with closing(self.server.store.connect()) as db, db:
            highlights.migrate(db)
            db.execute('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)', (song, 'Tone', '', 20, 5, 'm4a', 0))
        h = self.approved(tracks=[song])
        self.render(h)
        self.finished(h)
        self.assertEqual((len(self.named('clip-')), self.named('.pcm')), (1, []))
        self.assertNotIn('s16le', self.named('.part.')[0])

    def test_a_video_that_cannot_be_read_is_its_picture(self):
        for broken, silent in (('tpad', True), ('s16le', False)):
            self.fake(broken)
            h = self.approved()
            self.render(h)
            self.assertNotIn('skipped', self.finished(h))
            part, final = self.named('part-000')[0], self.named('.part.')[0]
            self.assertEqual(sum(str(arg).endswith('.jpg') for arg in part), 8 if silent else 7, broken)
            self.assertTrue(any('anullsrc' in str(arg) for arg in final) or not silent)
        (self.store.root / f'video/{VIDEO}.mp4').unlink()
        self.fake()
        h = self.approved()
        self.render(h)
        self.finished(h)
        self.assertEqual(self.named('clip-'), [])

    def test_new_photos_and_videos_go_first(self):
        self.fake()
        h = self.approved()
        busy = threading.Event()
        busy.set()
        with patch.object(self.store.videos, 'photos_wait', busy.is_set):
            self.render(h)
            self.wait(lambda: self.request(f"{self.api}/{h['id']}")[1]['render'].get('stage') == 'waiting')
            self.assertEqual(self.commands, [])
            busy.clear()
            self.finished(h)
            self.assertTrue(self.commands)
            # Stop works while it waits.
            busy.set()
            self.render(h)
            self.wait(lambda: self.request(f"{self.api}/{h['id']}")[1]['render'].get('stage') == 'waiting')
            self.assertEqual(self.request(f"{self.api}/{h['id']}/render/stop", {'revision': h['revision']})[0], 200)
            self.assertEqual(self.request(f"{self.api}/{h['id']}")[1]['render']['state'], 'none')
            # Work that hangs does not hold it for ever.
            with patch.object(highlight_clips, 'PATIENCE', 0):
                self.render(h)
                self.finished(h)
        with closing(self.store.connect()) as db, db:
            self.assertFalse(highlight_clips.importing(self.store))
            db.execute("UPDATE video_files SET status='processing'")
        self.assertTrue(highlight_clips.importing(self.store))

    def test_the_steps_of_one_export_share_the_limit_of_waiting(self):
        clock, seen = [0], []

        class Stop:
            def wait(self, seconds):
                clock[0] += seconds

        def step(job, until=10 ** 6):
            before = clock[0]
            with patch.object(highlight_clips, 'importing', lambda uploads: clock[0] < until), \
                    patch.object(highlight_clips.time, 'monotonic', lambda: clock[0]):
                highlight_clips.give_way(self.store, job, RuntimeError)
            return clock[0] - before

        def new():
            job = dict(render={'stage': 'photos'}, progress=0, stop=Stop())
            job['tick'] = lambda progress, stage: (job['render'].update(stage=stage), seen.append(stage))
            return job

        job, limit = new(), highlight_clips.PATIENCE
        self.assertEqual(step(job, until=1000), 1000)
        clock[0] += 5000        # a step at work is no waiting
        self.assertEqual([step(job), step(job), step(job)], [limit - 1000, 0, 0])
        self.assertEqual((seen[0], job['render']['stage']), ('waiting', 'photos'))
        self.assertEqual(step(new()), limit)       # the next export has its own


class RealTests(AdminBase):
    """A made-up video through the real FFmpeg, played to its end."""

    def film(self, sound=True, size='360x640'):
        out = self.root / 'film.mp4'
        # Red in its first second, green to second 11, then blue: only green may be seen.
        colours = ''.join(f"drawbox=c={c}:t=fill:enable='between(t,{a},{b})'," for c, a, b in (('red', 0, .99), ('lime', 1, 10.99), ('blue', 11, 20)))
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=black:size={size}:rate=25:duration=14',
                        *(['-f', 'lavfi', '-i', 'sine=frequency=440:duration=14', '-c:a', 'aac'] if sound else []),
                        '-vf', colours + 'format=yuv420p', '-c:v', 'libx264', '-preset', 'ultrafast', str(out)], check=True)
        return str(out)

    def export(self, film, **more):
        """The finished file of a show: title 1 s, video 10 s, photo 2 s, end 1 s."""
        Image.new('RGB', (300, 200), 'white').save(self.root / 'p.jpg')
        photo = dict(kind='photo', photo='p', source=str(self.root / 'p.jpg'), caption='', zoom=False)
        segments = [dict(kind='card', seconds=1, lines=[('Seaside', .1)]), dict(photo, seconds=10, play=film, caption='Lia', **{'from': 1}),
                    dict(photo, seconds=2), dict(kind='card', seconds=1, lines=[('Our Days', .1)])]
        plan = dict(size=(640, 360), quality='1080p', segments=segments, photos=[], seconds=14, tracks=[], musicSeconds=0, musicEnd='loop') | more
        renderer, ident = highlight_video.Renderer(self.server.admin), '0123456789abcdef'
        renderer._current = lambda job: (job['revision'], job['digest'])
        work = highlight_video.video_root(self.server.admin) / f'.work-{ident}'
        work.mkdir(parents=True)
        job = dict(id=ident, revision=1, quality='1080p', digest='x', stop=threading.Event(), proc=None, work=str(work), progress=0., saved=0.,
                   render={'state': 'running'}, tick=lambda *a: None)
        log = io.StringIO()
        with patch('sys.stderr', log):
            renderer._work(job, plan, shutil.which('ffmpeg'))
        path = highlight_video.video_path(self.server.admin, ident, 1, '1080p')
        self.assertTrue(path.is_file(), log.getvalue()[-2000:])
        return path

    def colour(self, path, at):
        data = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(at), '-i', str(path), '-frames:v', '1', '-vf', 'crop=20:20', '-f', 'rawvideo',
                               '-pix_fmt', 'rgb24', '-'], capture_output=True, check=True).stdout
        return tuple(round(sum(data[n::3]) / (len(data) / 3)) for n in range(3))

    def loud(self, path, at):
        """The loudest sample of a tenth of a second."""
        data = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(at), '-t', '0.1', '-i', str(path), '-vn', '-ac', '1', '-f', 's16le', '-'],
                              capture_output=True, check=True).stdout
        return max(abs(int.from_bytes(data[n:n + 2], 'little', signed=True)) for n in range(0, len(data), 2))

    def setUp(self):
        super().setUp()
        if not TOOLS:
            if os.environ.get('OURDAYS_REQUIRE_FFMPEG') == '1':
                self.fail('OURDAYS_REQUIRE_FFMPEG is set but ffmpeg or ffprobe is missing')
            self.skipTest('needs ffmpeg and ffprobe')

    def test_the_part_its_sound_and_its_end(self):
        path = self.export(self.film())
        said = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-of', 'json', str(path)], capture_output=True, check=True).stdout)
        self.assertEqual([s['nb_frames'] for s in said['streams'] if s['codec_type'] == 'video'], [str(14 * 30)])
        for at in (2, 6, 10.9):
            red, green, blue = self.colour(path, at)
            self.assertTrue(green > 200 and red < 60 and blue < 60, (at, red, green, blue))
        self.assertGreater(min(self.colour(path, 12.5)), 200)              # the photo after it
        self.assertGreater(self.loud(path, 6), 1000)
        for at in (.5, 11.5, 13):
            self.assertLess(self.loud(path, at), 60, at)

    def test_parts_follow_each_other_without_a_seam(self):
        # Five photos from dark to light, two in a part. Each starts on time, and each fade shows both, also between parts.
        grey, segments = [20, 220, 60, 180, 100], []
        for n, light in enumerate(grey):
            Image.new('RGB', (640, 360), (light,) * 3).save(self.root / f'{n}.jpg')
            segments.append(dict(kind='photo', photo=str(n), source=str(self.root / f'{n}.jpg'), caption='', zoom=n % 2 == 0, seconds=2))
        with patch.dict(highlight_video.CHUNK, {'1080p': 2}):
            path = self.export('', segments=segments, seconds=10)
        for n, light in enumerate(grey):
            self.assertAlmostEqual(self.colour(path, 2 * n + 1.4)[0], light, delta=6, msg=n)
            if n:
                self.assertAlmostEqual(self.colour(path, 2 * n + .4)[0], (light + grey[n - 1]) / 2, delta=12, msg=n)

    def test_under_music_and_without_a_sound_track(self):
        tone = self.root / 'tone.m4a'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo', '-t', '5', '-c:a', 'aac', str(tone)], check=True)
        path = self.export(self.film(), tracks=[str(tone)], musicSeconds=5)
        self.assertGreater(self.colour(path, 6)[1], 200)
        self.assertLess(self.loud(path, 6), 60)                            # the music is silence, so nothing of the video is heard
        path.unlink()
        path = self.export(self.film(sound=False))
        self.assertGreater(self.colour(path, 6)[1], 200)
        self.assertLess(self.loud(path, 6), 60)


if __name__ == '__main__':
    unittest.main()
