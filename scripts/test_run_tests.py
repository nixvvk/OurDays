"""Tests of run-tests.py with small made-up suites."""
import ast
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('run_tests', Path(__file__).resolve().parent / 'run-tests.py')
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class RunTests(unittest.TestCase):
    number = 0

    def setUp(self):
        # The strict job in CI sets this for everything it runs, also for these made-up suites.
        strict = patch.dict(os.environ)
        strict.start()
        self.addCleanup(strict.stop)
        os.environ.pop('OURDAYS_SKIPS', None)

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
        with patch.dict(runner.skips.REASONS, {'later': lambda: True}):
            code, out = self.check('class T(unittest.TestCase):\n'
                                   + ''.join(f' def test_{i}(self):pass\n' for i in range(29))
                                   + ' @unittest.skip("later")\n def test_skipped(self):pass\n')
        self.assertEqual(code, 0)
        self.assertIn('30 of 30 tests ran', out)
        self.assertIn('1 skipped, 0 groups failed', out)

    def test_the_parts_together_are_every_test_once(self):
        body = ('class T(unittest.TestCase):\n'
                + ''.join(f' def test_{i}(self):pass\n' for i in range(40)))
        ran = []
        for part in ('1/2', '2/2'):
            before = len(ran)
            with patch.object(runner, 'run', side_effect=lambda tests, folder: (ran.extend(tests), (True, len(tests), [], ''))[1]):
                self.assertEqual(self.check(body, '--part', part)[0], 0)
            self.assertGreaterEqual(len(ran) - before, 16)
        self.assertEqual(sorted(name.split('.')[-1] for name in ran), sorted(f'test_{i}' for i in range(40)))

    def test_a_part_that_does_not_exist_or_is_empty_stops_the_run(self):
        for part in ('0/2', '3/2', '1', '1/x', '', '2/2'):     # the last one: a single test is one group
            with self.subTest(part), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.check('class T(unittest.TestCase):\n def test_a(self):pass\n', '--part', part)

    def test_every_skipped_test_is_named_and_its_reason_must_hold(self):
        body = ('class T(unittest.TestCase):\n def test_a(self):pass\n'
                ' @unittest.skip("needs git and\\n two lines")\n def test_b(self):pass\n'
                ' def test_c(self):self.skipTest("needs git, too")\n')
        with patch.dict(runner.skips.REASONS, {'needs git': lambda: True}):
            code, out = self.check(body)
            self.assertEqual(code, 0, out)
            self.assertRegex(out, r'(?m)^skipped: made_up_\d+\.T\.test_b · needs git and two lines$')
            self.assertRegex(out, r'(?m)^skipped: made_up_\d+\.T\.test_c · needs git, too$')
        with patch.dict(runner.skips.REASONS, {'needs git': lambda: False}):
            code, out = self.check(body)
            self.assertEqual(code, 1)
            self.assertIn('Skipped although the reason does not hold here: made_up_', out)
        code, out = self.check(body)
        self.assertEqual(code, 1)
        self.assertIn('This reason is not in scripts/skips.py: made_up_', out)

    def test_where_everything_is_installed_no_test_may_be_skipped(self):
        body = 'class T(unittest.TestCase):\n def test_a(self):self.skipTest("later")\n'
        with patch.dict(runner.skips.REASONS, {'later': lambda: True}):
            self.assertEqual(self.check(body)[0], 0)
            with patch.dict(os.environ, {'OURDAYS_SKIPS': 'none'}):
                code, out = self.check(body)
        self.assertEqual(code, 1)
        self.assertIn('No test may be skipped here: made_up_', out)

    def test_a_suite_with_its_own_command_is_as_strict(self):
        class T(unittest.TestCase):
            def test_a(self):
                self.skipTest('later')
        for holds in (True, False):
            with self.subTest(holds), patch.dict(runner.skips.REASONS, {'later': lambda: holds}):
                out = io.StringIO()
                result = runner.skips.Strict(stream=out).run(unittest.defaultTestLoader.loadTestsFromTestCase(T))
                self.assertEqual(result.wasSuccessful(), holds)
                self.assertRegex(out.getvalue(), r'(?m)^skipped: .*T\.test_a · later$')
                self.assertEqual('does not hold here' in out.getvalue(), not holds)

    def test_every_reason_in_the_tests_is_known(self):
        found = {}
        for path in [*runner.ALBUM.glob('test_*.py'), *runner.SCRIPTS.glob('test*.py')]:
            if path == Path(__file__).resolve():
                continue
            for call in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                name = getattr(getattr(call, 'func', None), 'attr', getattr(getattr(call, 'func', None), 'id', ''))
                if name in ('skip', 'skipIf', 'skipUnless', 'skipTest', 'SkipTest') and call.args:
                    text = [n.value for n in sorted((n for n in ast.walk(call.args[-1]) if isinstance(n, ast.Constant)),
                                                    key=lambda n: (n.lineno, n.col_offset))]
                    found[text[0] if text else f'{path.name}:{call.lineno}'] = path.name
        self.assertGreater(len(found), 15)
        # 'Fetch ' stands before the name of a version.
        self.assertEqual({r: f for r, f in found.items()
                          if not any((r + 'v' if r == 'Fetch ' else r).startswith(start) for start in runner.skips.REASONS)}, {})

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
