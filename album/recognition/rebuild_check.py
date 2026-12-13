"""Run with python -m recognition.rebuild_check after installing both interface 2 PRs.

Only fictional readings. This test exercises both worker commands' storage path.
"""
from contextlib import closing, redirect_stdout
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from . import indexer, plan, read

# Original normalized top-left boxes. Two are on the same picture.
BOXES = [('pair', .1), ('pair', .7), ('move', .3), ('gone', .2),
         ('crop', .25), ('near', .4), ('outside', .3)]


def old_index(path, stamps=None):
    """Create a fresh SQLite fixture using the old writer's actual schema."""
    with Path(path).open('xb'):
        pass
    truth = []
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(indexer.SCHEMA)
        db.execute('INSERT INTO meta VALUES(?,?)', (indexer.VERSION, 'fictional'))
        for photo in dict(BOXES):
            stamp = (stamps or {}).get(photo, 'original')
            db.execute('INSERT INTO image VALUES(?,?,?)',
                       (photo, stamp, sum(p == photo for p, _ in BOXES)))
        for face, (photo, x) in enumerate(BOXES, 1):
            vector = np.eye(1, 128, face, dtype='<f4').tobytes()
            db.execute('INSERT INTO face VALUES(?,?,?,?,?,?,?,?,?)',
                       (face, photo, x, .2, .15, .16, 1, vector, face))
            truth.append(dict(id=f'f{face:016x}', photo=photo, x=x+.075, y=.28,
                              size=.15, width=800, height=600,
                              **{'is': None if face > 2 else str(face)},
                              is_not=['1'] if face == 3 else [], nobody=face == 4))
    return truth


def detection(i, shift=0.):
    return dict(x=BOXES[i-1][1]+.075+shift, y=.28, width=.15, height=.16, size=.15,
                usable=True, strong=True, vector=np.eye(1, 128, i, dtype='<f4').tobytes().hex())


class Rebuild(unittest.TestCase):
    def test_rebuild(self):
        with tempfile.TemporaryDirectory() as work, redirect_stdout(io.StringIO()):
            root = Path(work)
            saved = old_index(root/'old')
            photos = [dict(photo=k, year=2020, names=[], named=False, event=k)
                      for k in dict(BOXES) if k != 'outside']
            source, db, manifest, output = (root/n for n in ('plan', 'db', 'list', 'out'))
            source.write_text(json.dumps(dict(interface=2, photos=photos, saved=saved, hints=[],
                people=[dict(id=str(n), kind='member') for n in (1, 2)],
                rule=dict(version='test', score=.68, margin=.1, line=.4))), encoding='utf-8')
            files = [root/p['photo'] for p in photos]
            for f in files:
                f.write_bytes(b'old')

            def jobs():
                manifest.write_text(''.join(json.dumps(dict(photo=f.name, stamp=f.read_bytes().hex(),
                                path=str(f)))+'\n' for f in files), encoding='utf-8')

            def reader(path, weights):
                if path.read_bytes() == b'old':
                    return 800, 600, [detection(i) for i,(p,_) in enumerate(BOXES,1) if p == path.name]
                return {'pair': (800,600,[detection(2), detection(1)]),
                        'move': (800,600,[detection(3,.01)]), 'gone': (800,600,[]),
                        'crop': (600,600,[detection(5)]),
                        'near': (800,600,[detection(6),detection(6,.05)])}[path.name]

            def snapshot():
                with closing(sqlite3.connect(db)) as con:
                    return con.execute('SELECT * FROM readings ORDER BY photo').fetchall()

            jobs()
            with patch.object(read, 'VERSION', 'previous'):
                self.assertEqual(read.run(db, manifest, (), reader=reader), 0)
            before = snapshot()
            for f in files:
                f.write_bytes(b'rewritten')
            jobs()

            def interrupted(path, weights):
                if path.name == 'gone':
                    self.assertEqual(snapshot(), before)
                    raise KeyboardInterrupt
                return reader(path, weights)

            with self.assertRaises(KeyboardInterrupt):
                read.run(db, manifest, (), workers=1, reader=interrupted, only=True)
            self.assertEqual(snapshot(), before)
            self.assertEqual(read.run(db, manifest, (), reader=lambda *_: 1/0), 3)
            self.assertEqual(snapshot(), before)
            for attempt in range(2):
                self.assertEqual(read.run(db, manifest, (), reader=reader), 0)
                plan.execute(db, source, output)
                if attempt:
                    self.assertEqual(output.read_bytes(), original)
                original = output.read_bytes()
            result = json.loads(original)
            expected = [['pair',1], ['pair',0], ['move',0], 'missing', 'geometry',
                        'ambiguous', 'not_in_plan']
            self.assertEqual(result['placements'], [
                dict(id=s['id'], **({'unplaced':v} if isinstance(v,str) else {'ref':v}))
                for s,v in zip(saved,expected)])
            self.assertEqual(result['names'], [])
            # Rewriting just one file with no model change must also be noticed.
            files[0].write_bytes(b'old')
            jobs()
            self.assertEqual(read.run(db, manifest, (), reader=reader), 0)
            plan.execute(db, source, output)
            self.assertEqual(json.loads(output.read_bytes())['placements'][0]['ref'], ['pair',0])


if __name__ == '__main__':
    unittest.main()
