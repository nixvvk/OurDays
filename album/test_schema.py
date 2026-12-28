"""hosting/schema.py: the whole database in one place, exactly as a real start makes it."""
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path

from hosting import schema, shared_edits

HERE = Path(__file__).resolve().parent
# Tables that are not in the album's database: file of the code -> names.
ELSEWHERE = {
    'people_generation.py': {'meta', 'image', 'face', 'edge', 'hint', 'proposal', 'sure', 'doubt', 'summary',
                             'snapshot'},                                   # the index of the faces
    'video_matching.py': {'track', 'photo', 'born', 'away', 'twice', 'ask', 'example'},     # the exchange with the reader
    'document_scores.py': {'photo_score'}, 'people_worker.py': {'readings'}, 'sign_ins.py': {'sign_in'},
    'forget_history.py': {'ledger.request'},
}
# In the album's database, but made by a step in the middle of its work: file -> names.
IN_PASSING = {'uploads.py': {'event_merge_undo'}, 'store.py': {'processing_rebuild'},
              'forget_history.py': {'restored_marks'}}


def everything(path):
    db = sqlite3.connect(path)
    try:
        return (db.execute('PRAGMA user_version').fetchone()[0],
                db.execute('SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY rowid').fetchall())
    finally:
        db.close()


class SchemaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def made(self, name, **options):
        path = self.root / name
        db = sqlite3.connect(path)
        with db:
            schema.create(db, **options)
        db.close()
        return path

    def test_it_makes_what_a_start_of_the_album_makes(self):
        (self.root / 'index.html').write_text('<html data-album-url="/a.json">', encoding='utf-8')
        (self.root / 'a.json').write_text('{"years":[]}', encoding='utf-8')
        server = shared_edits.serve(self.root, self.root / 'real.sqlite3', 0, uploads=True)
        server.uploads.close()
        server.server_close()
        real, own = everything(self.root / 'real.sqlite3'), everything(self.made('own.sqlite3'))
        self.assertEqual(own[0], real[0])
        self.assertEqual([row[:3] for row in own[1]], [row[:3] for row in real[1]])
        self.assertEqual(own[1], real[1])

    def test_a_second_time_changes_nothing(self):
        path = self.made('album.sqlite3', used=True)
        version, before = everything(path)
        self.made('album.sqlite3', used=True)
        again, after = everything(path)
        self.assertEqual(again, version)
        self.assertEqual(sorted(after), sorted(before))     # some triggers are made anew at every start: another order

    def test_tables_of_unused_parts_are_not_in_a_new_album(self):
        names = lambda path: {row[1] for row in everything(path)[1] if row[0] == 'table'}
        new, used = names(self.made('new.sqlite3')), names(self.made('used.sqlite3', used=True))
        self.assertLess(new, used)
        self.assertLessEqual({'highlight', 'music_track', 'music_removed', 'recognition_undo', 'import_code',
                              'import_connection', 'import_days', 'import_report'}, used - new)

    def test_every_table_in_the_code_is_known_here(self):
        """A new table belongs to a part that `create` calls, or into one of the two lists above."""
        made = {row[1] for row in everything(self.made('used.sqlite3', used=True))[1] if row[0] == 'table'}
        unknown, named = [], 0
        for path in sorted((HERE / 'hosting').glob('*.py')):
            apart = ELSEWHERE.get(path.name, set()) | IN_PASSING.get(path.name, set())
            found = set(re.findall(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([a-z_][a-z_.]*[a-z])\s*\(',
                                   path.read_text(encoding='utf-8')))
            named += len(found)
            unknown += [f'{path.name}: {name}' for name in sorted(found - apart - made)]
            self.assertEqual(sorted(apart - found), [], f'{path.name} no longer makes these')
        self.assertEqual(unknown, [])
        self.assertGreater(named, 80)


if __name__ == '__main__':
    unittest.main()
