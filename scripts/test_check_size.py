"""Tests of check-size.py on a made-up repository."""
import contextlib
import importlib.util
import io
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('check_size', HERE / 'check-size.py')
size = importlib.util.module_from_spec(spec)
spec.loader.exec_module(size)


class CheckSize(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        subprocess.run(['git', 'init', '-q', str(self.root)], check=True, capture_output=True)
        self.limits('  1200   30 old.py')

    def limits(self, *rows):
        self.write(size.LIST, '\n'.join(('# lines, KB, file', *rows)) + '\n')

    def write(self, name, text):
        (self.root / name).parent.mkdir(parents=True, exist_ok=True)
        (self.root / name).write_bytes(text.encode('utf-8'))

    def run_check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = size.main(list(args), self.root)
        return code, out.getvalue()

    def test_a_new_file_over_the_limit_fails_and_one_at_the_limit_passes(self):
        self.write('new.py', 'x\n' * size.LINES)
        self.assertEqual(self.run_check()[0], 0)
        self.write('new.py', 'x\n' * (size.LINES + 1))
        code, said = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('new.py: 1,001 lines', said)

    def test_joining_lines_does_not_help(self):
        self.write('dense.js', 'x' * (size.KB * 1024 + 1))
        code, said = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('dense.js: 1 lines and 65 KB', said)

    def test_a_large_file_may_be_fixed_but_not_grow_past_its_ceiling(self):
        self.write('old.py', 'x\n' * 1200)
        self.assertEqual(self.run_check()[0], 0)
        self.write('old.py', 'x\n' * 1201)
        self.assertEqual(self.run_check()[0], 1)

    def test_write_lowers_a_ceiling_and_never_raises_one(self):
        self.write('old.py', 'x\n' * 1100)
        self.assertEqual(self.run_check('--write')[0], 0)
        self.assertEqual(size.ceilings(self.root), {'old.py': (1150, 6)})
        self.write('old.py', 'x\n' * 1300)
        self.assertEqual(self.run_check('--write')[0], 1)
        self.assertEqual(size.ceilings(self.root), {'old.py': (1150, 6)})

    def test_write_forgets_a_file_that_is_small_or_gone(self):
        self.write('old.py', 'x\n' * 10)
        self.run_check('--write')
        self.assertEqual(size.ceilings(self.root), {})
        self.assertIn('# lines, KB, file', (self.root / size.LIST).read_text(encoding='utf-8'))

    def test_generated_pages_and_other_kinds_of_files_are_left_alone(self):
        self.write('album/dist/admin.uk.js', 'x\n' * 5000)
        self.write('notes.md', 'x\n' * 5000)
        self.assertEqual(self.run_check()[0], 0)

    def test_windows_line_ends_do_not_change_the_size(self):
        self.write('a.cs', 'x\r\n' * 100)
        self.write('b.cs', 'x\n' * 100)
        found = size.sizes(self.root)
        self.assertEqual(found['a.cs'], found['b.cs'])


if __name__ == '__main__':
    unittest.main()
