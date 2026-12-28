"""Tests of scripts/check-architecture.py on a synthetic repository and on the real repo."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
spec = importlib.util.spec_from_file_location('check_architecture', HERE / 'check-architecture.py')
arch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(arch)


class CheckArchitecture(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.exceptions()

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding='utf-8')

    def exceptions(self, *rows: str) -> None:
        self.write(arch.LIST, '\n'.join((*arch.HEADER, '', *rows)) + '\n')

    def run_check(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = arch.main(list(args), self.root)
        return code, buf.getvalue()

    def test_clean_repo_passes(self):
        self.write('album/hosting/a.py', 'def init(db):\n    db.execute("CREATE TABLE items(id INT)")\n    db.execute("INSERT INTO items VALUES(1)")\n')
        self.write('album/hosting/b.py', 'from . import a\ndef use(): return a\n')
        self.write('album/recognition/model.py', 'def score(x): return x\n')
        code, out = self.run_check()
        self.assertEqual(code, 0, out)
        self.assertIn('0 new architecture violation(s)', out)

    def test_top_level_import_loop_fails_even_if_in_local_cycle_list(self):
        self.write('album/hosting/a.py', 'from . import b\n')
        self.write('album/hosting/b.py', 'from . import a\n')
        # Even if listed under local `cycle`, a top-level loop must still fail.
        self.exceptions('cycle a', 'cycle b')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('TOP-LEVEL import loop', out)
        self.assertIn('Extract shared code', out)

    def test_function_local_import_loop_allowed_when_listed_and_fails_on_new_module(self):
        self.write('album/hosting/a.py', 'def f():\n    from . import b\n    return b\n')
        self.write('album/hosting/b.py', 'def g():\n    from . import a\n    return a\n')
        self.exceptions('cycle a', 'cycle b')
        self.assertEqual(self.run_check()[0], 0)

        # A new module joining the loop must fail.
        self.write('album/hosting/b.py', 'def g():\n    from . import c\n    return c\n')
        self.write('album/hosting/c.py', 'def h():\n    from . import a\n    return a\n')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('album/hosting/c.py joined the hosting import loop', out)

    def test_table_write_from_non_owner_fails_and_suggests_owner(self):
        self.write('album/hosting/owner.py', 'def init(db): db.execute("CREATE TABLE notes(id INT, body TEXT)")\n')
        self.write('album/hosting/rogue.py', 'def bad(db): db.execute("UPDATE notes SET body=? WHERE id=1", ("x",))\n')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("album/hosting/rogue.py writes to table 'notes' owned by album/hosting/owner.py", out)
        self.assertIn('Call a write helper in owner.py', out)

        # Comments and docstrings mentioning SQL are ignored.
        self.write('album/hosting/rogue.py', '"""DELETE FROM notes is never run here."""\n# INSERT INTO notes VALUES(1)\nx = 1\n')
        self.assertEqual(self.run_check()[0], 0)

    def test_recognition_importing_hosting_fails_but_tests_are_ignored(self):
        self.write('album/hosting/a.py', 'X = 1\n')
        self.write('album/recognition/test_a.py', 'from hosting import a\n')
        self.assertEqual(self.run_check()[0], 0)

        self.write('album/recognition/worker.py', 'from hosting import a\n')
        code, out = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn('album/recognition/worker.py imports hosting', out)
        self.assertIn('independent of album/hosting', out)

    def test_write_only_shortens_list_and_never_adds_new_exceptions(self):
        self.write('album/hosting/owner.py', 'def init(db): db.execute("CREATE TABLE items(id INT)")\n')
        self.write('album/hosting/other.py', 'x = 1\n')
        self.write('album/hosting/new_bad.py', 'def w(db): db.execute("DELETE FROM items")\n')
        self.write('album/recognition/old.py', 'x = 1\n')
        self.exceptions(
            'top-cycle owner',
            'cycle owner',
            'table-write items other.py',
            'recognition-hosting album/recognition/old.py',
        )
        code, out = self.run_check('--write')
        # Fails because of new_bad.py, AND removes the 4 fixed exceptions, NEVER adding new_bad.py.
        self.assertEqual(code, 1, out)
        saved = arch.load_exceptions(self.root)
        self.assertEqual(saved['top_cycle'], set())
        self.assertEqual(saved['cycle'], set())
        self.assertEqual(saved['table_writes'], set())
        self.assertEqual(saved['recognition_hosting'], set())

    def test_moved_carries_only_old_exceptions_and_drops_unused_old_entries(self):
        # third.py owns table_a and table_b; old.py had exception for table_a and local cycle with peer.py.
        # Move table_a write into new.py; keep cycle on both old.py and new.py; drop table_a from old.py.
        self.write('album/hosting/third.py',
                   'def init(db):\n    db.execute("CREATE TABLE table_a(id INT)")\n    db.execute("CREATE TABLE table_b(id INT)")\n')
        self.write('album/hosting/peer.py', 'def p():\n    from . import old, new_mod\n    return old, new_mod\n')
        self.write('album/hosting/old.py', 'def o():\n    from . import peer\n    return peer\n')
        self.write('album/hosting/new_mod.py',
                   'def n(db):\n    from . import peer\n    db.execute("UPDATE table_a SET id=2")\n    return peer\n')
        self.exceptions('cycle old', 'cycle peer', 'table-write table_a old.py')

        code, out = self.run_check('--moved', 'old.py', 'new_mod.py')
        self.assertEqual(code, 0, out)
        self.assertIn('carried: cycle new_mod (from old)', out)
        self.assertIn('carried: table-write table_a new_mod.py (from old.py)', out)
        saved = arch.load_exceptions(self.root)
        # old.py still needs cycle (still in loop with peer), no longer needs table_a write.
        self.assertEqual(saved['cycle'], {'old', 'peer', 'new_mod'})
        self.assertEqual(saved['table_writes'], {('table_a', 'new_mod.py')})

    def test_moved_rejects_write_or_loop_that_old_never_had(self):
        # third.py owns table_a (old had exception) and table_b (old NEVER had exception).
        # old.py was NOT in any loop.
        self.write('album/hosting/third.py',
                   'def init(db):\n    db.execute("CREATE TABLE table_a(id INT)")\n    db.execute("CREATE TABLE table_b(id INT)")\n')
        self.write('album/hosting/old.py', 'X = 1\n')
        self.write('album/hosting/new_mod.py',
                   'def f(db):\n    from . import peer\n    db.execute("UPDATE table_a SET id=1")\n    db.execute("DELETE FROM table_b")\n    return peer\n')
        self.write('album/hosting/peer.py', 'def g():\n    from . import new_mod\n    return new_mod\n')
        self.exceptions('table-write table_a old.py')

        code, out = self.run_check('--moved', 'old.py', 'new_mod.py')
        self.assertEqual(code, 1, out)
        # table_a was carried from old.py, while table_b and the new loop remain violations!
        self.assertIn('carried: table-write table_a new_mod.py (from old.py)', out)
        self.assertIn("writes to table 'table_b'", out)
        self.assertIn('album/hosting/new_mod.py joined the hosting import loop', out)
        saved = arch.load_exceptions(self.root)
        self.assertEqual(saved['table_writes'], {('table_a', 'new_mod.py')})
        self.assertEqual(saved['cycle'], set())

    def test_moved_handles_table_owned_by_old_or_moved_to_new(self):
        # Case 1: CREATE TABLE stays in old.py, write moved to new_mod.py.
        self.write('album/hosting/old.py', 'def init(db): db.execute("CREATE TABLE owned(id INT)")\n')
        self.write('album/hosting/new_mod.py', 'def w(db): db.execute("INSERT INTO owned VALUES(1)")\n')
        self.exceptions()
        code, out = self.run_check('--moved', 'old.py', 'new_mod.py')
        self.assertEqual(code, 0, out)
        self.assertIn('carried: table-write owned new_mod.py (from owner old.py)', out)

        # Case 2: CREATE TABLE moved to new_mod.py, a remaining write stays in old.py.
        self.write('album/hosting/old.py', 'def w(db): db.execute("UPDATE owned SET id=2")\n')
        self.write('album/hosting/new_mod.py', 'def init(db): db.execute("CREATE TABLE owned(id INT)")\n')
        self.exceptions()
        code, out = self.run_check('--moved', 'old.py', 'new_mod.py')
        self.assertEqual(code, 0, out)
        self.assertIn('carried: table-write owned old.py (owner moved to new_mod.py)', out)

    def test_real_repository_passes(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = arch.main([], REPO)
        self.assertEqual(code, 0, buf.getvalue())


if __name__ == '__main__':
    unittest.main()
