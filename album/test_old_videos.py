"""Old family videos: AVI, 3GP, WMV, camcorders, tape, MKV (hosting/video_copies.py). The clips are made by the ffmpeg of this
computer with the codecs of that time; a codec that it cannot write is left out."""
import re
import subprocess
import threading
import unittest
from unittest.mock import patch

from hosting import ffmpeg_tools, video_copies
from test_video_copies import TOOLS, Clips, generate, picture, sound

TV = ('-s', '720x576', '-aspect', '4:3')
LACED = ('-flags', '+ildct+ilme')
# name: (what container() says, how to make it)
FILMS = {
    'mjpeg.avi': ('avi', ('-c:v', 'mjpeg', '-pix_fmt', 'yuvj422p', '-c:a', 'pcm_u8', '-ar', '11025')),
    'divx.avi': ('avi', ('-c:v', 'mpeg4', '-vtag', 'DIVX', '-bf', '2', '-c:a', 'mp2')),
    'older.divx': ('avi', ('-c:v', 'msmpeg4', '-c:a', 'mp2', '-f', 'avi')),
    'phone.3gp': ('mp4', ('-s', '176x144', '-c:v', 'h263', '-c:a', 'aac', '-ar', '16000', '-ac', '1')),
    'voice.3gp': ('mp4', ('-s', '176x144', '-c:v', 'h263', '-c:a', 'libopencore_amrnb', '-ar', '8000', '-ac', '1', '-b:a', '12.2k')),
    'phone.3g2': ('mp4', ('-s', '176x144', '-c:v', 'mpeg4', '-c:a', 'aac', '-ar', '16000', '-ac', '1')),
    'film.wmv': ('wmv', ('-c:v', 'wmv2', '-c:a', 'wmav2')),
    'film.asf': ('wmv', ('-c:v', 'wmv1', '-c:a', 'wmav1')),
    'film.mpg': ('mpg', ('-c:v', 'mpeg1video', '-c:a', 'mp2')),
    'disc.mpg': ('mpg', (*TV, '-c:v', 'mpeg2video', *LACED, '-c:a', 'ac3', '-ar', '48000', '-f', 'vob')),
    'camera.mts': ('mts', ('-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'ac3', '-ar', '48000', '-f', 'mpegts', '-mpegts_m2ts_mode', '1')),
    'plain.mts': ('mts', ('-c:v', 'mpeg2video', '-c:a', 'mp2', '-f', 'mpegts')),
    'tape.dv': ('dv', (*TV, '-pix_fmt', 'yuv420p', '-c:v', 'dvvideo', '-ar', '48000', '-ac', '2', '-f', 'dv')),
    'film.mkv': ('mkv', ('-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'ac3')),
    'film.webm': ('mkv', ('-c:v', 'libvpx', '-c:a', 'libvorbis')),
}
CODECS = ffmpeg_tools._names(TOOLS['ffmpeg'], '-encoders') if TOOLS['ffmpeg'] else {}


class OldVideoTests(Clips):
    def film(self, name):
        kind, codec = FILMS[name]
        wanted = [codec[at + 1] for at, part in enumerate(codec) if part in ('-c:v', '-c:a')]
        return None if set(wanted) - set(CODECS) - {'pcm_u8'} else generate(self.clips / name, *picture('352x288'), *sound(), codec=codec)

    def test_each_kind_gets_a_poster_and_a_copy(self):
        made = 0
        for name, (kind, _) in FILMS.items():
            with self.subTest(name):
                clip = self.film(name)
                if not clip:
                    continue
                made += 1
                facts, folder = self.make(clip)
                self.assertEqual(facts['kind'], kind)
                self.assertAlmostEqual(facts['seconds'], 2, delta=.2)
                streams = self.look(folder / 'play.mp4')[0]['streams']
                self.assertEqual([s['codec_name'] for s in streams], ['h264', 'aac'])
                self.assertEqual((facts['width'], facts['height']), {'3gp': (176, 144), '3g2': (176, 144)}.get(name[-3:], (768, 576) if name in ('disc.mpg', 'tape.dv') else (352, 288)))
                self.assertTrue((folder / 'full.jpg').is_file())
        self.assertGreater(made, 8)

    def test_the_name_says_nothing_and_the_original_keeps_its_kind(self):
        content = self.film('mjpeg.avi').read_bytes()
        video = self.arrive(content)            # it arrives as clip.mov
        self.wait_made(video)
        self.assertEqual(self.details(video)['kind'], 'avi')
        self.assertEqual(self.store.videos.original(video).suffix, '.avi')
        self.assertEqual(self.store.videos.original(video).read_bytes(), content)

    def test_a_day_that_is_a_guess_waits_for_a_person(self):
        for number, (name, more, wanted) in enumerate((('camera.avi', {'fileTime': '2005-07-01T18:30:00+03:00'}, '2005-07-01T18:30:00'), ('camera.avi', {}, None),
                                                       ('phone.3gp', {'fileTime': '2005-07-01T18:30:00+03:00'}, '2005-07-01T18:30:00'))):
            film = self.film('mjpeg.avi' if name.endswith('avi') else 'phone.3gp')
            if not film:
                continue
            content = film.read_bytes() + bytes([0] * number)
            video = self.arrive(content, f'day-{number}', name=name, **more)
            self.wait_made(video)
            self.assertEqual((self.details(video).get('date'), self.details(video).get('guess'), self.details(video).get('fileTime')), (None, wanted, None))

    def test_the_date_of_recording_in_an_old_film_is_a_guess(self):
        for kind, name, known in (('mjpeg.avi', 'camera.avi', False), ('film.mkv', 'film.mkv', False), ('phone.3gp', 'phone.3gp', False), ('phone.3gp', 'phone.mp4', True)):
            film = self.film(kind)
            if not film:
                continue
            with patch.object(video_copies, 'probe', lambda *asked, real=video_copies.probe: {**real(*asked), 'tags': {'creation_time': '2005-07-01T12:00:00Z'}}):
                video = self.arrive(film.read_bytes() + (b'\0' if known else b''), 'made-' + str(known) + name[-3:], name=name)
                self.wait_made(video)
            self.assertEqual(('date' in self.details(video), 'guess' in self.details(video)), (known, not known), name)

    def test_a_list_of_other_files_is_no_film(self):
        whole = self.film('mjpeg.avi')
        for number, text in enumerate((f"ffconcat version 1.0\nfile '{whole}'\n", f'#EXTM3U\n#EXTINF:2,\n{whole}\n#EXT-X-ENDLIST\n')):
            (self.clips / 'film.avi').write_text(text, encoding='utf-8')
            self.arrive((self.clips / 'film.avi').read_bytes(), f'list-{number}', 'error')
            self.assertEqual(self.listed()[f'list-{number}']['code'], 'format')

    def test_half_pictures_are_joined(self):
        if 'libx264' not in CODECS or not TOOLS['joins']:
            self.skipTest('needs libx264 and a filter that joins')
        clip = generate(self.clips / 'laced.mts', *picture('720x576', rate=50, seconds=3), codec=(
            '-vf', 'interlace=scan=tff:lowpass=0', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', *LACED, '-x264opts', 'tff=1', '-f', 'mpegts'))

        def teeth(path, reader):
            said = subprocess.run([TOOLS['ffmpeg'], '-hide_banner', '-nostdin', '-f', reader, '-i', str(path), '-vf', 'idet', '-an', '-f', 'null', '-'],
                                  check=True, capture_output=True, encoding='utf-8', timeout=60).stderr
            top, bottom = re.findall(r'Multi frame detection: TFF: *(\d+) BFF: *(\d+)', said)[-1]
            return int(top) + int(bottom)
        self.assertGreater(teeth(clip, 'mpegts'), 60)
        self.assertLess(teeth(self.make(clip)[1] / 'play.mp4', 'mov'), 10)

    def test_the_readers_are_a_closed_list(self):
        self.assertEqual(set(video_copies.READERS.values()), {'mov', 'avi', 'matroska', 'asf', 'mpeg', 'mpegts', 'dv'})
        self.assertLessEqual({reader for _, reader, _ in ffmpeg_tools.OLD}, set(video_copies.READERS.values()))
        for kind in video_copies.READERS:
            self.assertEqual(video_copies.reading(kind)[:3], ('-protocol_whitelist', 'file', '-f'))

    def test_a_film_that_does_not_say_its_length_is_asked_itself(self):
        # As a live recording writes it: into a pipe, so nobody can go back and fill in the length.
        for name, codec in (('live.webm', ('-c:v', 'libvpx', '-c:a', 'libvorbis', '-f', 'webm')), ('live.wmv', ('-c:v', 'wmv2', '-c:a', 'wmav2', '-f', 'asf')),
                            ('live.mkv', ('-c:v', 'libx264', '-bf', '2', '-pix_fmt', 'yuv420p', '-c:a', 'ac3', '-f', 'matroska'))):
            if {codec[1], codec[3]} - set(CODECS) and name != 'live.mkv':
                continue
            with self.subTest(name):
                clip = self.clips / name
                clip.write_bytes(subprocess.run([TOOLS['ffmpeg'], '-v', 'error', '-nostdin', *picture('352x288', seconds=3), *sound(3), *codec, 'pipe:1'],
                                                check=True, capture_output=True, timeout=60).stdout)
                said = self.look(clip)[0]
                self.assertNotIn('duration', said['format'], 'the header is silent')
                self.assertAlmostEqual(video_copies.probe(TOOLS['ffprobe'], clip, threading.Event())['seconds'], 3, delta=.1)
                self.assertAlmostEqual(self.make(clip)[0]['seconds'], 3, delta=.2)
                with patch.object(video_copies, 'length', return_value=0), self.assertRaises(video_copies.Unusable) as refused:
                    video_copies.probe(TOOLS['ffprobe'], clip, threading.Event())
                self.assertEqual(refused.exception.code, 'length')

    def test_a_cut_film_is_used_or_refused_and_never_asked_for_again(self):
        for name in ('mjpeg.avi', 'film.mpg', 'film.mkv', 'film.wmv'):
            clip = self.film(name)
            if not clip:
                continue
            with self.subTest(name):
                content = clip.read_bytes()
                (self.clips / ('cut-' + name)).write_bytes(content[:len(content) * 3 // 4])
                try:
                    facts, _ = self.make(self.clips / ('cut-' + name))
                    self.assertLess(facts['seconds'], 2)
                except video_copies.Unusable as refused:
                    self.assertIn(refused.code, ('unreadable', 'length'))


if __name__ == '__main__':
    unittest.main()
