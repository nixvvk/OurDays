"""Does a photo without names show the family? Made-up vectors and drawn pictures. No model and no person."""
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import warnings

try:
    with warnings.catch_warnings():
        # OpenCV opens its own settings without an encoding.
        warnings.filterwarnings('ignore', category=EncodingWarning, module=r'^cv2(?:\.|$)')
        import cv2
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest('optional recognition dependencies')

from hosting import people_look
from hosting.people_input import month
from hosting.people_worker import Reader
from . import look
from .opencv import Face

TABLE = json.loads((Path(__file__).resolve().parents[2] / 'Fixtures/FamilyLook.json').read_text(encoding='utf-8'))
LOOKS = sorted({row[1] for row in TABLE['examples']})
UNIT = np.eye(128, dtype=np.float32)
#                     confidence, width, eyes, sharpness
QUALITY = dict(clear=(.95, 120, 50, 60), fair=(.85, 45, 13, 18), poor=(.90, 30, 9, 9), doubtful=(.65, 30, 9, 9))


def vector(looks, own):
    """Unit length, as similar to each kind of example as `looks` says, and unlike every other face."""
    value = sum((share * UNIT[LOOKS.index(name)] for name, share in looks.items()), np.zeros(128, np.float32))
    return value + max(0, 1 - float(value @ value)) ** .5 * UNIT[own]


def examples():
    return [(person, f'{person} {looks} {n}', month(day), UNIT[LOOKS.index(looks)])
            for person, looks, count, day in TABLE['examples'] for n in range(count)]


def jpeg(width, height, colour=0):
    return cv2.imencode('.jpg', np.full((height, width, 3), colour, np.uint8))[1].tobytes()


class Answers(unittest.TestCase):
    def test_the_shared_cases(self):
        known = look.learn(examples(), {person: month(day, 12) for person, day in TABLE['born'].items()})
        for case in TABLE['cases']:
            faces = []
            for n, face in enumerate(case['faces']):
                confidence, width, eyes, sharpness = QUALITY[face['quality']]
                faces.append(Face((0, 0, width, width), confidence, eyes, sharpness, vector(face['looks'], 100 + n)))
            ask = look.Ask(frozenset(case['wanted']), frozenset(case['keepOut']), case['need'], month(case['date']) or 0, case['guess'])
            with self.subTest(case['id']):
                self.assertEqual(look.judge(faces, known, ask), case['answer'])

    def test_one_wrong_example_teaches_nothing(self):
        rows = examples() + [('anna', 'a wrong name', month('2023-06'), UNIT[90])]
        self.assertEqual(look.learn(rows, {}).occasions, dict(anna=12, ben=12, zoe=4, kim=12, leo=24))

    def test_the_names_of_the_album_say_how_much_others_look_alike(self):
        def people(alike):
            # Bea has 60 examples that are as similar to Anna's as `alike` says.
            side = (1 - alike ** 2) ** .5
            rows = [('anna', f'a{n}', 24000, UNIT[0]) for n in range(12)]
            return look.learn(rows + [('bea', f'b{n}', 24000, alike * UNIT[0] + side * UNIT[1]) for n in range(60)], {}).alike

        for alike, limit in ((.2, look.ALIKE), (.55, .55), (.9, look.HIGHEST)):
            with self.subTest(alike):
                found = people(alike)
                self.assertAlmostEqual(found['anna'], limit, places=5)
                self.assertEqual(found['bea'], look.ALIKE, 'twelve faces of others say too little')

    def test_both_sides_know_the_same_limits(self):
        for module in (look, people_look):
            self.assertEqual((module.BYTES, module.PICTURES, module.OCCASIONS), (TABLE['sizes']['bytes'], TABLE['sizes']['pictures'], 10))
        self.assertEqual((look.SIDE, look.WORDS), (TABLE['sizes']['longSide'], people_look.WORDS))


class Pictures(unittest.TestCase):
    def test_a_large_picture_is_refused_before_it_is_opened(self):
        with patch.object(cv2, 'imdecode', side_effect=AssertionError('opened')):
            for data in (jpeg(1601, 20), jpeg(20, 1601), jpeg(8, 8) + bytes(look.BYTES), b'', b'\xff\xd8', b'\xff\xd8\xff\xe0', b'GIF89a',
                         b'\x89PNG' + bytes(40)):
                self.assertIsNone(look.picture(cv2, data))

    def test_the_size_in_the_header(self):
        self.assertEqual(look.size(jpeg(123, 45)), (123, 45))
        # A preview inside the details of a photo has a size of its own.
        inner = jpeg(9, 9)
        self.assertEqual(look.size(b'\xff\xd8\xff\xe1' + (len(inner) + 2).to_bytes(2, 'big') + inner + jpeg(123, 45)[2:]), (123, 45))

    def test_the_reader_sees_only_a_few_sizes(self):
        found = {look.picture(cv2, jpeg(w, h)).shape[:2] for w in range(100, 1601, 125) for h in range(100, 1601, 125)}
        self.assertEqual(found, {(480, 640), (640, 480), (960, 1280), (1280, 960), (1200, 1600), (1600, 1200)})

    def test_a_broken_picture_is_refused_and_the_next_one_is_not(self):
        good = jpeg(64, 48)
        reader = SimpleNamespace(cv=cv2, extract=lambda image: (b'', []))
        words = [look.look(reader, data, None, None) for data in (good[:len(good) // 4], good)]
        self.assertEqual(words, ['refused', 'no'])

    def test_the_command_for_a_measurement(self):
        clear = Face((0, 0, 120, 120), .95, 50, 60, UNIT[0])
        reader = SimpleNamespace(cv=cv2, extract=lambda image: (b'', [clear] if image[5, 5].max() > 100 else []))
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'anna').mkdir()
            for n in range(11):
                (root / 'anna' / f'{n}.jpg').write_bytes(jpeg(64, 48, 150 if n else 0))
            args = SimpleNamespace(examples=root, wanted=None, keep_out=[], need=1, month=None, guess=False,
                                   picture=[root / 'anna' / '1.jpg', root / 'anna' / '0.jpg'])
            with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()) as notes:
                look.measure(args, reader)
        self.assertEqual((output.getvalue().split(), notes.getvalue().strip()), (['family', 'no'], '{"anna": 10}'))


# The real worker with an invented reader of faces. It ends at once when anything tries to write a file.
STUB = '''
import os, sys
def watch(event, args):
    writes = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
    if event == 'open' and args[2] & writes or event in ('os.mkdir', 'os.rename', 'os.link', 'os.symlink', 'sqlite3.connect', 'socket.connect'):
        os._exit(9)
sys.addaudithook(watch)
sys.path.insert(0, sys.argv.pop(1))
import numpy as np, cv2
from recognition import look, read
from recognition.opencv import Face
class Extractor:
    cv = cv2
    def extract(self, image):
        if image[5, 5].max() > 200:
            sys.stderr.write('a private word')
            open('kept', 'wb')
        return b'', [Face((0, 0, 120, 120), .95, 50, 60, np.eye(128, dtype='f4')[0])] if image[5, 5].max() > 100 else []
read.models, read.load_model = lambda folder: folder, lambda weights: Extractor()
sys.argv.pop(1)
raise SystemExit(look.main())
'''


class NothingStays(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'stub.py').write_text(STUB, encoding='utf-8')
        self.reader = Reader(self.root / 'album.sqlite3', sys.executable, self.root)
        plain = self.reader.command

        def command(module, *args):
            line, options = plain(module, *args)
            at = next(n for n, part in enumerate(line) if str(part).endswith('service_child.py'))
            line[at:at + 1] = [self.root / 'stub.py', Path(look.__file__).resolve().parents[1]]
            return line, dict(options, cwd=self.root, env=dict(options['env'], TMPDIR=str(self.root), TEMP=str(self.root), TMP=str(self.root)))

        self.reader.command = command
        self.admin = SimpleNamespace(store=SimpleNamespace(birthdays=lambda: {'anna': '1985-03-01'}))
        rows = [('anna', f'{n}', 24000, UNIT[0].tobytes().hex()) for n in range(10)]
        for name, value in (('faces', {'anna': [None] * 10}), ('examples', rows)):
            patcher = patch.object(people_look, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def files(self):
        return {str(path): path.read_bytes() for path in self.root.rglob('*')}

    def test_pictures_go_through_memory_only(self):
        before = self.files()
        pictures = [(jpeg(1600, 1200, 150), '2024-04-01', False), (jpeg(300, 200), '', False), (b'no picture', '', True)]
        self.assertEqual(people_look.ask(self.admin, self.reader, pictures, wanted=['anna']), ['family', 'no', 'refused'])
        self.assertEqual(self.files(), before)

    def test_the_test_would_notice_a_file(self):
        with self.assertRaisesRegex(RuntimeError, '^Face worker unavailable$'):
            people_look.ask(self.admin, self.reader, [(jpeg(300, 200, 250), '', False)], wanted=['anna'])

    def test_a_wrong_request_ends_without_a_word(self):
        for data in (b'', b'{}\n', json.dumps(dict(pictures=[{}] * 9, need=1)).encode() + b'\n'):
            output = StringIO()
            with self.assertRaises((ValueError, KeyError)):
                look.serve(BytesIO(data), output, None)
            self.assertEqual(output.getvalue(), '')


if __name__ == '__main__':
    unittest.main()
