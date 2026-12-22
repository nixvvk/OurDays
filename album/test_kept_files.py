"""The album never writes into a file that is already in `uploads/originals` or `uploads/video`. It makes a new file and
moves it there. A full update relies on it: its rollback copy may hold the same file under a second name.

The other suites import this module. From then on every such write by album code fails, whatever test causes it."""
import atexit
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest

KEPT = re.compile(r'[/\\]uploads[/\\](originals|video)[/\\](?!\.work-)')
ALBUM = Path(__file__).resolve().parent
WRITES = os.O_WRONLY | os.O_RDWR
found = []


def by_the_album(frame):
    """Whether album code asks, and not a test. The first file that is not a part of Python decides."""
    while frame:
        path = Path(frame.f_code.co_filename)
        if path.is_relative_to(ALBUM) and '.venv' not in path.parts:
            return not path.name.startswith('test_')
        frame = frame.f_back
    return False


def watch(event, args):
    if event == 'open':
        path, _, flags = args
        writes = (flags or 0) & WRITES
    elif event == 'os.truncate':
        path, writes = args[0], True
    else:
        return
    if writes and isinstance(path, (str, bytes)) and KEPT.search(os.fsdecode(path)) and os.path.exists(path) and by_the_album(sys._getframe(1)):
        found.append(os.fsdecode(path))
        raise AssertionError('The album writes into a kept file. Make a new one and use os.replace.')


def report():
    """The album may catch the refusal and go on. The run fails all the same."""
    if found:
        print('The album wrote into kept files:', *found, sep='\n', file=sys.stderr, flush=True)
        os._exit(1)


sys.addaudithook(watch)
atexit.register(report)


class KeptFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(found.clear)
        self.kept = Path(tmp.name) / 'uploads/originals/a.jpg'
        self.kept.parent.mkdir(parents=True)
        self.kept.write_bytes(b'a test may do this')

    def album(self, code):
        """Run a line as if it stood in a file of the album."""
        exec(compile(code, str(ALBUM / 'hosting/made_up.py'), 'exec'), {'path': self.kept, 'os': os, 'Path': Path})

    def test_a_write_into_a_kept_file_is_refused(self):
        for code in ("path.write_bytes(b'x')", "open(path, 'r+b')", "open(path, 'ab')", 'os.open(path, os.O_RDWR)', 'os.truncate(path, 1)'):
            with self.subTest(code), self.assertRaisesRegex(AssertionError, 'os.replace'):
                self.album(code)
        self.assertEqual(self.kept.read_bytes(), b'a test may do this')
        self.assertEqual(len(found), 5)

    def test_a_new_file_a_move_a_removal_and_reading_are_fine(self):
        self.album("path.read_bytes(); new = path.with_name('b.part'); new.write_bytes(b'new'); os.replace(new, path); path.unlink()")
        self.album("work = path.parents[1] / 'video/.work-a'; work.mkdir(parents=True); [(work / 'c').write_bytes(b'x') for _ in 'ab']")
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
