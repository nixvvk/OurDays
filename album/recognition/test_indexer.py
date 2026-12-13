import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:
    raise unittest.SkipTest("Optional NumPy is absent")

from .indexer import clusters, link, SCHEMA, VERSION


class LinkTests(unittest.TestCase):
    def test_one_face_per_photo_no_chain_and_card_size(self):
        matrix = np.eye(2)[[0] * 30 + [1]]
        photos = np.arange(len(matrix)) // 2
        events = np.arange(len(matrix))
        groups = list(clusters(matrix, photos, events))
        self.assertEqual(sorted(i for group, _ in groups for i in group), list(range(len(matrix))))
        for group, edges in groups:
            self.assertLessEqual(len(group), 12)
            self.assertEqual(len(set(photos[group])), len(group))
            self.assertTrue(all(photos[i] != photos[j] for i, j, score in edges))
        radians = np.radians([0, 40, 80])
        matrix = np.stack((np.cos(radians), np.sin(radians)), axis=1)
        self.assertEqual(len(list(clusters(matrix, np.arange(3), [1, 1, 1]))), 2)

    def test_visible_references_and_cascade(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "index"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(SCHEMA)
                db.execute("INSERT INTO meta VALUES (?,NULL)", (VERSION,))
                data = np.eye(128, dtype="<f4")[0].tobytes()
                for i in range(1, 7):
                    db.execute("INSERT INTO image VALUES (?, 'version', 1)", (str(i),))
                    db.execute("INSERT INTO face VALUES(?,?,0,0,.2,.2,1,?,NULL)", (i, str(i), data))
                db.commit()
            link(path, {str(i): (i, 2000, 1 if i < 4 else 0) for i in range(1, 6)})
            with closing(sqlite3.connect(path)) as db:
                db.execute("PRAGMA foreign_keys=ON")
                self.assertEqual(db.execute("SELECT count(*) FROM face").fetchone()[0], 5)
                self.assertEqual(db.execute("SELECT count(*) FROM hint WHERE query=4").fetchone()[0], 3)
                db.execute("DELETE FROM image WHERE photo='2'")
                for table in ("edge", "hint"):
                    self.assertFalse(db.execute(f"SELECT 1 FROM {table} WHERE query=2 OR ref=2").fetchall())
                self.assertFalse(db.execute("PRAGMA foreign_key_check").fetchall())

    def test_incomplete_index_has_no_generation(self):
        # The CLI is exercised by integration checks. Verify an interrupted
        # rebuild cannot be mistaken for an activated index.
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "index"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(SCHEMA)
                db.execute("INSERT INTO meta VALUES (?, 'old')", (VERSION,))
                db.commit()
            with self.assertRaises(ValueError):
                link(path, {})
            with closing(sqlite3.connect(path)) as db:
                self.assertIsNone(db.execute("SELECT generation FROM meta").fetchone()[0])
