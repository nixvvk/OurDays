from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
try:
    from .rebuild_check import old_index
except ModuleNotFoundError as e:
    if e.name != 'numpy':
        raise
    raise unittest.SkipTest('optional recognition dependencies')


class OldIndex(unittest.TestCase):
    def test_truth_and_original_format(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'fixture'
            truth = old_index(path, {'move':'replacement'})
            with self.assertRaises(FileExistsError):
                old_index(path)
            with closing(sqlite3.connect(path)) as db:
                rows = db.execute('SELECT photo,x,y,w,h FROM face ORDER BY id').fetchall()
                self.assertEqual(len(rows), len(truth))
                self.assertEqual(db.execute("SELECT stamp FROM image WHERE photo='move'").fetchone()[0],
                                 'replacement')
                for t,(photo,x,y,w,h) in zip(truth,rows):
                    self.assertEqual(photo,t['photo'])
                    self.assertAlmostEqual(x+w/2,t['x'])
                    self.assertAlmostEqual(y+h/2,t['y'])
                    self.assertAlmostEqual(max(w*800,h*600)/800,t['size'])
