"""Tests of run-tests.py with small made-up suites."""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('run_tests', Path(__file__).resolve().parent / 'run-tests.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class RunTests(unittest.TestCase):
    number = 0

    def check(self, body, *args):
        """Run a made-up suite. Each gets its own name, because a loaded module stays loaded."""
        RunTests.number += 1
        name = f'made_up_{RunTests.number}'
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            Path(folder, name + '.py').write_text('import os,pathlib,sys,time,unittest\n' + body, encoding='utf-8')
            out, path = io.StringIO(), list(sys.path)
            try:
                with contextlib.redirect_stdout(out):
                    code = runner.main([name, '--jobs', '3', *args], Path(folder))
            finally:
                sys.path[:] = path
        return code, out.getvalue()

    def test_every_test_runs_once_and_skips_are_counted(self):
        code, out = self.check('class T(unittest.TestCase):\n'
                               + ''.join(f' def test_{i}(self):pass\n' for i in range(29))
                               + ' @unittest.skip("later")\n def test_skipped(self):pass\n')
        self.assertEqual(code, 0)
        self.assertIn('30 of 30 tests ran', out)
        self.assertIn('1 skipped, 0 groups failed', out)

    def test_a_failure_is_shown_and_fails(self):
        code, out = self.check('class T(unittest.TestCase):\n def test_a(self):pass\n def test_b(self):self.fail("broken on purpose")\n')
        self.assertEqual(code, 1)
        self.assertIn('broken on purpose', out)
        self.assertIn('1 groups failed', out)

    def test_a_group_that_passes_alone_is_named(self):
        code, out = self.check('class T(unittest.TestCase):\n def test_a(self):\n  p=pathlib.Path("seen")\n'
                               '  if not p.exists():p.write_text("x",encoding="utf-8");self.fail("first time")\n')
        self.assertEqual(code, 0)
        self.assertIn('Passed alone, failed beside other tests: made_up_', out)

    def test_a_program_that_ends_early_is_not_a_pass(self):
        code, out = self.check('class T(unittest.TestCase):\n def test_a(self):os._exit(0)\n')
        self.assertEqual(code, 1)
        self.assertIn('0 of 1 tests ran', out)

    def test_a_suite_that_cannot_load_or_is_empty_stops_the_run(self):
        for body in ('import no_such_module\n', ''):
            with self.subTest(body), self.assertRaises(SystemExit):
                self.check(body)

    def test_no_suite_of_the_album_is_forgotten(self):
        # Shared base classes, and one suite that the fast check of the documents runs.
        elsewhere = {'test_admin_base', 'test_videos_base', 'test_video_rule', 'test_restore_guide'}
        self.assertEqual({f.stem for f in runner.ALBUM.glob('test_*.py')} - elsewhere, set(runner.SUITES))


if __name__ == '__main__':
    unittest.main()
