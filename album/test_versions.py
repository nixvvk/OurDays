"""The version of the album and of its database: one place as text, one file that reads it, one way to pretend another."""
import contextlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from hosting import shared_edits, versions

HOSTING = Path(__file__).parent / 'hosting'


@contextlib.contextmanager
def pretend(schema):
    """The album as it was with an older database version, in every file that reads the number."""
    with patch.object(versions, 'SCHEMA_VERSION', schema), patch.object(shared_edits, 'SCHEMA_VERSION', schema):
        yield


class Versions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / 'album.sqlite3'

    def schema(self):
        with versions.opened(self.db) as db:
            return versions.schema_number(db)

    def test_the_numbers_are_those_of_the_service(self):
        self.assertEqual((versions.ALBUM_VERSION, versions.SCHEMA_VERSION), (shared_edits.ALBUM_VERSION, shared_edits.SCHEMA_VERSION))

    def test_the_numbers_stand_as_text_in_one_file_only(self):
        for name in ('ALBUM_VERSION', 'SCHEMA_VERSION'):
            holds = [p.name for p in HOSTING.glob('*.py') if re.search(rf"^{name}=['\d]", p.read_text(encoding='utf-8'), re.M)]
            self.assertEqual(holds, ['shared_edits.py'], name)

    def test_the_service_starts_as_a_program_too(self):
        done = subprocess.run([sys.executable, '-B', str(HOSTING / 'shared_edits.py'), 'list-admins', '--db', str(self.db)],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertNotIn('Traceback', done.stderr)

    def test_an_older_version_makes_an_older_database_and_refuses_a_newer_one(self):
        with pretend(17):
            shared_edits.Store(self.root, self.db)
            self.assertEqual(self.schema(), 17)
        shared_edits.Store(self.root, self.db)
        self.assertEqual(self.schema(), versions.SCHEMA_VERSION)
        with pretend(17):
            for refuse in (lambda: versions.check_compatible(self.db), self.schema, lambda: shared_edits.Store(self.root, self.db)):
                with self.assertRaisesRegex(RuntimeError, 'supports up to 17'):
                    refuse()


if __name__ == '__main__':
    unittest.main()
