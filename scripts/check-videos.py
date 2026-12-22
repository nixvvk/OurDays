"""The whole way of a video, with nothing replaced: the engine of the Mac app, the album, FFmpeg, text recognition, the
local privacy check, the face reader and a browser. The library is invented and is drawn here.

    album/.venv/bin/python scripts/check-videos.py [--readers MARKER] [--measure]

Needs a Mac with Swift, FFmpeg with x264, Tesseract, Google Chrome, Node, and the readers of `album/setup_readers.py`.
Takes more than two minutes, so no workflow runs it: start it by hand after a change to the way of a video.
`--measure` sends one minute in 1080p, one in 4K and one with two people instead, and prints the time and the largest memory use.
"""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'album'))
import local_album
import readers
from hosting import people_worker, video_copies
from drawn_people import ANNA, BEN, person

SMALL = 2                                               # threads for FFmpeg on a computer with little memory
BAY, HOME = (39.2, -30.2), (51.45, -2.59)               # a made-up bay in the ocean, and the home of the example family
NOON = 1783166400                                       # 4 July 2026, 12:00 UTC
STOPPED = 73                                            # what the client answers when it was told to leave
OTHERS = ('VideoJourney', 'play-videos', 'ps -axo')      # programs of this check, not of the album
WAITS = ('receiving', 'received', 'queued', 'processing')


def ffmpeg(*args):
    subprocess.run([os.environ['OURDAYS_FFMPEG'], '-v', 'error', '-y', *map(str, args)], check=True)


def film(path, picture, seconds, rate='6M', sound=True, grain=0):
    tone = ('-f', 'lavfi', '-i', f'sine=frequency=330:duration={seconds}') if sound else ()
    ffmpeg('-f', 'lavfi', '-i', f'{picture}:rate=30', *tone, '-t', seconds, '-vf', f'noise=alls={grain}:allf=t', '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', rate,
           '-maxrate', rate, '-bufsize', rate, '-pix_fmt', 'yuv420p', *(('-c:a', 'aac') if sound else ()), '-movflags', '+faststart', path)


def card(path, when, place, people=()):
    """The JSON file that Google puts beside each picture."""
    spot = {'geoData': {'latitude': place[0], 'longitude': place[1], 'altitude': 0}} if place else {}
    path.with_name(path.name + '.json').write_text(json.dumps({'title': path.name, 'photoTakenTime': {'timestamp': str(when)}, **spot,
                                                               'people': [{'name': name} for name in people]}), encoding='utf-8')


def still(path, number, *facts, face=None):
    """A drawn landscape, another one for each number, and maybe a drawn person in it."""
    image = Image.new('RGB', (1600, 1200), (120 + 20 * number, 190, 230))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 700, 1600, 1200), fill=(60, 110 + 25 * number, 90))
    for i in range(number + 2):
        draw.polygon([(150 + i * 300 * number, 760), (320 + i * 300, 300 + 60 * number), (560 + i * 260, 760)], fill=(90 + 30 * i, 80, 120))
    if face:
        drawn = person(*face).resize((800, 800))
        image.paste(drawn, (300 + 60 * number, 380), drawn)
        # With the grain of a camera, or the album can take a flat drawing for a paper.
        image = Image.blend(image, Image.effect_noise(image.size, 60).convert('RGB'), .2)
    image.save(path, quality=92)
    card(path, *facts)


def people(path, seconds, *faces, size='1280x720', rate='6M'):
    """Drawn people who sway in front of a calm background, each in a part of the picture of their own."""
    width, height = map(int, size.split('x'))
    inputs, chain = [], '[0:v]null[v0]'
    for i, face in enumerate(faces):
        picture = path.with_name(f'{path.stem}-{i}.png')
        person(*face).resize((height // 2, height // 2)).save(picture)
        inputs += ['-loop', '1', '-i', picture]
        x = width * (i + 1) // (len(faces) + 1) - height // 4
        chain += f";[v{i}][{i + 1}:v]overlay=x='{x}+{height // 12}*sin(t*{1 + i / 3:.2f})':y='{height // 3}+{height // 40}*sin(t*2)'[v{i + 1}]"
    ffmpeg('-f', 'lavfi', '-i', f'gradients=size={size}:speed=0.01:c0=0x6f8fa8:c1=0x8fa87f:rate=30', *inputs, '-filter_complex', chain, '-map', f'[v{len(faces)}]',
           '-t', seconds, '-c:v', 'libx264', '-preset', 'veryfast', '-b:v', rate, '-pix_fmt', 'yuv420p', '-movflags', '+faststart', path)
    for i in range(len(faces)):
        path.with_name(f'{path.stem}-{i}.png').unlink()


def notice(path):
    """A letter that fills the picture, as when somebody films a paper."""
    image = Image.new('RGB', (1280, 720), 'white')
    draw = ImageDraw.Draw(image)
    lines = ['INVOICE No. 20417', 'Customer number: 55 0142', 'Date of issue: 4 July 2026', 'Payment due within 14 days', 'Garden chairs, set of four     180.00',
             'Delivery to the front door      12.50', 'Total amount to pay            192.50', 'Bank transfer reference: 20417-55', 'Thank you for your order']
    for i, line in enumerate(lines):
        draw.text((90, 50 + i * 70), line, fill='black', font=ImageFont.load_default(size=44))
    image.save(path.with_suffix('.png'))
    ffmpeg('-loop', '1', '-i', path.with_suffix('.png'), '-t', '5', '-r', '30', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', path)
    path.with_suffix('.png').unlink()


def first_library(folder):
    """Two days at the bay and one at home, on the first phone."""
    folder.mkdir(parents=True)
    still(folder / 'bay-1.jpg', 1, NOON, BAY, ['Anna', 'Ben'])
    still(folder / 'bay-2.jpg', 2, NOON + 86400, BAY, ['Ben'])
    still(folder / 'garden.jpg', 3, NOON + 7 * 86400, HOME, ['Anna'])
    film(folder / 'waves.mp4', 'mandelbrot=size=1920x1080', 12)
    card(folder / 'waves.mp4', NOON + 600, BAY)
    film(folder / 'cliff.mov', 'mandelbrot=size=3840x2160:start_x=-0.7436:start_y=-0.1318:start_scale=2', 10, rate='30M', grain=12)
    card(folder / 'cliff.mov', NOON + 86400 + 900, BAY)
    film(folder / 'upright.mp4', 'gradients=size=720x1280:speed=0.05', 6, sound=False)
    card(folder / 'upright.mp4', NOON + 7 * 86400 + 60, HOME)
    notice(folder / 'letter.mp4')
    card(folder / 'letter.mp4', NOON + 7 * 86400 + 1200, HOME)


def second_library(folder, first):
    """The second phone got the video of the waves in a smaller size."""
    folder.mkdir(parents=True)
    still(folder / 'evening.jpg', 4, NOON + 30000, BAY, ['Anna'])
    ffmpeg('-i', first / 'waves.mp4', '-vf', 'scale=854:-2', '-c:v', 'libx264', '-crf', '30', '-c:a', 'aac', folder / 'sent-to-me.mp4')
    card(folder / 'sent-to-me.mp4', NOON + 601, None)


class Watch(threading.Thread):
    """The largest memory use of the programs that the album starts, and of the album with all of them."""

    def __init__(self):
        super().__init__(daemon=True)
        self.done, self.peaks = threading.Event(), {'ffmpeg': 0, 'faces': 0, 'all': 0}

    def run(self):
        while not self.done.wait(.2):
            rows = subprocess.run(['ps', '-axo', 'pid=,ppid=,rss=,command='], capture_output=True, text=True, errors='replace').stdout
            found = {}
            for row in rows.splitlines():
                pid, parent, size, command = row.split(None, 3)
                found[int(pid)] = (int(parent), int(size) // 1024, command)
            family = {os.getpid()}
            for _ in range(4):                          # the programs that they start in turn
                family |= {pid for pid, (parent, _, command) in found.items() if parent in family and not any(name in command for name in OTHERS)}
            for name, word in (('ffmpeg', 'ffmpeg'), ('faces', 'video_tracks')):
                self.peaks[name] = max(self.peaks[name], 0, *(found[pid][1] for pid in family if pid in found and word in found[pid][2]))
            self.peaks['all'] = max(self.peaks['all'], sum(found[pid][1] for pid in family if pid in found))


class Journey:
    def __init__(self, root, client):
        self.root, self.client = root, client
        self.server, self.facts = local_album.build(root / 'album', empty=True, port=0)
        self.store = self.server.uploads
        assert self.store.screening and self.facts['documentCheck'].startswith('on'), 'The album runs without its checks'
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.browser = build_opener(ProxyHandler({}), HTTPCookieProcessor())
        self.ask('/api/admin/login', {'name': self.facts['admin'], 'password': self.facts['password']})
        (root / 'state').mkdir()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.thread.join()

    def ask(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        with self.browser.open(Request(self.facts['address'] + path, data, {'Content-Type': 'application/json'}), timeout=60) as answer:
            return json.load(answer)

    def send(self, library, stop_at=0):
        """One import with the engine of the app. With `stop_at` it leaves at that percentage of a video."""
        result = subprocess.run([self.client, str(self.server.server_port), library, self.root / 'state', str(stop_at)],
                                stdout=subprocess.PIPE, text=True, timeout=1200, env={**os.environ, 'TZ': 'Europe/London'})
        assert result.returncode == (STOPPED if stop_at else 0), result
        return None if stop_at else json.loads(result.stdout.splitlines()[-1])

    def videos(self):
        with closing(self.store.connect()) as db:
            # What the pictures look like is long, and no check here reads it.
            return [{**{key: said for key, said in json.loads(row['details']).items() if key != 'prints'}, **{key: row[key] for key in ('id', 'name', 'size', 'offset', 'status')}}
                    for row in db.execute('SELECT * FROM video_files ORDER BY rowid')]

    def album(self):
        """{event id: event} as the album page gets it."""
        return {event['id']: event for year in self.ask('/api/library')['years'] for event in self.ask(f"/api/library/year/{year['year']}")['events']}

    def shown(self):
        return {item['id']: event for event in self.album().values() for item in event['photos']}

    def settle(self):
        until = time.monotonic() + 600
        while any(video['status'] in (*WAITS, 'ready') for video in self.videos()):
            assert time.monotonic() < until, self.videos()
            time.sleep(.2)

    def read(self):
        """Wait until the face reader has seen every video. Returns the faces that have no name."""
        until = time.monotonic() + 1200
        while (state := self.ask('/api/admin/people/videos'))['unread']:
            assert state['reader'] and not state['failed'] and time.monotonic() < until, state
            time.sleep(.5)
        assert not state['failed'], state
        return state['faces']

    def suggested(self, *members):
        """Wait until the list asks about these people."""
        until = time.monotonic() + 300
        while (faces := self.read()) and sorted(face['suggested'] or '' for face in faces) != sorted(members):
            assert time.monotonic() < until, [{key: face[key] for key in ('video', 'suggested')} for face in faces]
            time.sleep(1)
        return faces

    def allow(self, unnamed):
        """What an administrator does under "Videos to check": with `unnamed`, "Add all on this page", and otherwise one
        decision for each video that a check held. Returns their ids."""
        chosen = [video for video in self.ask('/api/admin/videos/held')['videos'] if video['unnamed'] == unnamed]
        for video in chosen:
            self.ask('/api/admin/videos/decide', {'video': video['id'], 'action': 'allow', **({} if unnamed else {'privacyChecked': video['private']})})
        self.settle()
        return [video['id'] for video in chosen]


class Reading:
    """How long the face reader works on each video, once it has read the whole of it."""

    def __init__(self):
        self.times, child = {}, people_worker.Reader.child

        def timed(reader, module, *args, **more):
            began = time.monotonic()
            child(reader, module, *args, **more)
            if module == 'video_tracks':
                self.times[Path(args[1]).stem] = time.monotonic() - began
        self.patch = patch.object(people_worker.Reader, 'child', timed)


def check(journey, root, watch, reading):
    first, second = root / 'one/Google Photos', root / 'two/Google Photos'
    first_library(first)
    second_library(second, first)
    watch.start()                                       # not before: drawing takes more memory than the album

    journey.send(first, stop_at=30)
    half, = [video for video in journey.videos() if 0 < video['offset'] < video['size']]
    answer = journey.send(first)
    print('First library:', answer)
    # The export for the stopped video was kept, so the app did not prepare it again.
    assert (answer['found'], answer['exported']) == (4, answer['sent'] - 1), answer
    sent = journey.videos()
    assert len(sent) == 4 and next(video for video in sent if video['id'] == half['id'])['offset'] == half['size'], sent
    assert answer['all']['failed'] == answer['all']['unavailable'] == 0

    letter, = [video for video in sent if video['status'] == 'document']
    assert 'upload-' + letter['id'] not in journey.shown(), 'The letter is visible before somebody allowed it'
    assert answer['all']['waiting'] == sum(video['status'] in ('similar', 'document') for video in sent), (answer, sent)

    again = journey.send(first)
    assert (again['sent'], again['known'], again['photos']['added'], len(journey.videos())) == (0, 4, 0, 4), again
    print('The same library again: nothing is sent twice.')

    clear = journey.allow(unnamed=True)
    assert sorted(clear) == sorted(video['id'] for video in sent if video is not letter), 'Only the letter needs a decision of its own'
    assert 'upload-' + letter['id'] not in journey.shown(), 'The letter came along with the others'
    assert journey.allow(unnamed=False) == [letter['id']] and 'upload-' + letter['id'] in journey.shown(), 'One decision is not enough'

    other = journey.send(second)
    print('Second library:', other)
    assert (other['sent'], other['all']['failed']) == (1, 0), other
    assert len(journey.allow(unnamed=True)) == 1

    events, videos = journey.album(), journey.videos()
    home = journey.shown()
    assert {video['status'] for video in videos} == {'published'} and len(videos) == 5, videos
    assert all('upload-' + video['id'] in home for video in videos), 'A video is in no event'
    small, = [video for video in videos if video['id'] not in {video['id'] for video in sent}]
    waves, = [video for video in sent if video['seconds'] > 11]
    stack, = home['upload-' + small['id']]['stacks']
    assert stack['photos'] == ['upload-' + waves['id'], 'upload-' + small['id']], stack
    assert len(home) == 4 + 5 == answer['found'] + 3 + other['found'] + 1, 'The app and the album count differently'

    result = subprocess.run(['node', ROOT / 'scripts/play-videos.mjs', journey.facts['address'] + '/', root / 'chrome'],
                            stdout=subprocess.PIPE, text=True, timeout=120, check=True)
    seen = json.loads(result.stdout)
    assert not seen['errors'] and set(seen['played']) == {'upload-' + video['id'] for video in videos}, seen
    assert all(video['at'] >= 1 and video['width'] for video in seen['played'].values()), seen
    print(f"{len(videos)} videos are in {len(events)} events and play in the browser. The smaller copy is behind the first one.")
    name(journey, root)


def name(journey, root):
    """The faces of drawn people in a film: the reader finds them, the album suggests who they are from photos with one
    person each, an administrator confirms it, and the album finds the film by them."""
    folder = root / 'three/Google Photos'
    folder.mkdir(parents=True)
    still(folder / 'kitchen.jpg', 5, NOON + 9 * 86400, HOME)
    for week in range(3):                               # a suggestion needs three events
        for day, who, face in ((1, 'Ben', BEN), (2, 'Anna', ANNA)):
            still(folder / f'{who}-{week}.jpg', week, NOON + (7 * week + 9 + day) * 86400, HOME, [who], face=face)
    people(folder / 'hello.mp4', 8, BEN, ANNA)
    card(folder / 'hello.mp4', NOON + 9 * 86400 + 60, HOME)
    before = {video['id'] for video in journey.videos()}
    assert not journey.read(), 'A face in a film without people'
    journey.send(folder)
    for unnamed in (False, True):                       # a drawn film can look like a paper
        journey.allow(unnamed)
    video, = {video['id'] for video in journey.videos()} - before
    faces = journey.read()
    assert [face['video'] for face in faces] == [video] * 2, faces
    assert not any(face['member'] or face['automatic'] for face in journey.suggested('ben', 'anna')), 'A suggestion counts as a name'
    for face in journey.suggested('ben', 'anna'):       # "Is this the right person?" - "Yes"
        journey.ask('/api/admin/people/videos', {'action': 'teach', 'face': face['id'], 'member': face['suggested']})
    item, = [item for item in journey.shown()['upload-' + video]['photos'] if item['id'] == 'upload-' + video]
    assert len(item['people']) == 2, item
    for member in ('ben', 'anna'):
        results = journey.ask(f'/api/admin/recognition/results/{member}?view=confirmed')['photos']
        assert [(card['photo'], card['fixIn']) for card in results] == [('upload-' + video, 'videos')], results
    print('Two drawn people in a film are found, suggested from their photos, named, and lead to the film.')


def measure(journey, root, watch, reading):
    folder = root / 'long/Google Photos'
    folder.mkdir(parents=True)
    still(folder / 'bay.jpg', 1, NOON, BAY, ['Anna'])     # the client reads the photos too, and needs one
    for name, size, rate in (('1080p.mp4', '1920x1080', '12M'), ('4K.mov', '3840x2160', '45M')):
        film(root / name, f'mandelbrot=size={size}:start_x=-0.7436:start_y=-0.1318:start_scale=2', 6, rate=rate, grain=12)
        ffmpeg('-stream_loop', '9', '-i', root / name, '-c', 'copy', '-t', '60', folder / name)
        card(folder / name, NOON + 86400 * len(size), BAY)
    people(folder / 'people.mp4', 60, BEN, ANNA, size='1920x1080', rate='12M')
    card(folder / 'people.mp4', NOON + 7 * 86400, HOME)
    watch.start()
    seen, done = {}, threading.Event()

    def clock():
        while not done.wait(.1):
            for video in journey.videos():
                if video['status'] in ('queued', 'processing'):
                    seen.setdefault(video['id'], [time.monotonic(), 0, 0])
                    if video.get('made') and not seen[video['id']][1]:
                        seen[video['id']][1] = time.monotonic()
                elif video['id'] in seen and not seen[video['id']][2]:
                    seen[video['id']][2] = time.monotonic()
    timer = threading.Thread(target=clock)
    timer.start()
    try:
        journey.send(folder)
        journey.settle()
        for unnamed in (False, True):                   # a drawn film can look like a paper, and only a cleared one is read
            journey.allow(unnamed)
        found = [face['video'] for face in journey.read()]
    finally:
        done.set()
        timer.join()
    for video in journey.videos():
        start, made, end = seen[video['id']]
        minutes = video['seconds'] / 60
        name = '4K' if video['name'].endswith('.mov') else '1080p with two people' if video['id'] in found else '1080p'
        print(f"{name}, {video['size'] >> 20} MB: {(made - start) / minutes:.0f} s per minute for the copy, {(end - made) / minutes:.0f} s for the check of its pictures, "
              f"{reading.times[video['id']] / minutes:.0f} s to look for faces. Faces to name: {found.count(video['id'])}.")


def main():
    options = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    options.add_argument('--readers', type=Path, default=readers.MARKER, help='the file that setup_readers.py wrote')
    options.add_argument('--measure', action='store_true', help='three films of one minute, with time and memory')
    chosen = options.parse_args()
    if not __debug__:
        raise SystemExit('Run without -O, or nothing is checked.')
    readers.activate(chosen.readers)
    if os.environ.get('OURDAYS_PRIVACY_STATE') != 'ready' or not os.environ.get('OURDAYS_FFMPEG'):
        raise SystemExit('The privacy check or FFmpeg is missing. Run album/setup_readers.py first, or name its file with --readers.')
    subprocess.run(['swift', 'build', '--product', 'VideoJourney'], cwd=ROOT, check=True)
    client = Path(subprocess.check_output(['swift', 'build', '--show-bin-path'], cwd=ROOT, text=True).strip()) / 'VideoJourney'
    watch, reading, began = Watch(), Reading(), time.monotonic()
    with tempfile.TemporaryDirectory(prefix='ourdays-videos-') as temp, patch.object(video_copies, 'threads', lambda: SMALL), reading.patch:
        journey = Journey(Path(temp), client)
        try:
            (measure if chosen.measure else check)(journey, Path(temp), watch, reading)
        finally:
            watch.done.set()
            journey.close()
    print(f"{time.monotonic() - began:.0f} seconds. Largest memory use with {SMALL} threads: FFmpeg {watch.peaks['ffmpeg']} MB, the face reader {watch.peaks['faces']} MB, the album with all its programs {watch.peaks['all']} MB.")


if __name__ == '__main__':
    main()
