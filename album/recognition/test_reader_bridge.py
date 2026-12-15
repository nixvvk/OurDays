"""Fictional worker output. No detector, album or previous index needed."""
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

from hosting.people_input import Snapshot, stamp
from hosting.people_worker import Reader
from . import read


class IncrementalReader(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.database = self.root / 'db'
        self.old = Path(str(self.database)+'.people.sqlite3')
        self.old.write_bytes(b'old index')
        self.reader = Reader(self.database, sys.executable, self.root)
        for key in 'abc':
            (self.root/key).write_bytes(b'demo picture')
        self.called = []

    def data(self):
        return Snapshot('test', {}, {k: (self.root/k, stamp(self.root/k)) for k in 'abc'})

    def fake(self, module, *args):
        self.assertEqual(module, 'read')
        self.assertNotIn('--only-these', args)
        opts = dict(zip(args[::2], args[1::2]))
        self.assertNotEqual(opts['--faces'], self.old)
        self.assertNotEqual(opts['--faces'], self.reader.path)
        self.called.extend(json.loads(row)['photo'] for row in opts['--list'].read_text(encoding='utf-8').splitlines())
        self.assertEqual(read.run(opts['--faces'], opts['--list'], (), reader=lambda *_: (30, 20, [])), 0)

    def test_partial_read(self):
        with patch.object(self.reader, 'child', self.fake):
            self.reader.update(self.data(), ['a', 'b'])
            self.reader.update(self.data(), ['a', 'c'])
            self.assertEqual(self.reader.dirty(self.data()), [])
            (self.root/'c').write_bytes(b'changed')
            self.assertEqual(self.reader.dirty(self.data()), ['c'])
            self.reader.update(self.data(), ['a', 'b', 'c'])
        self.assertEqual(self.called, list('abcc'))
        self.assertEqual(self.old.read_bytes(), b'old index')
        with closing(sqlite3.connect(self.reader.path)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM readings').fetchone()[0], 3)

    def test_changed_during_read_and_failed_worker_leave_previous_rows(self):
        with patch.object(self.reader, 'child', self.fake):
            self.reader.update(self.data(), ['a'])
        (self.root/'a').write_bytes(b'changed')

        def racing(*args):
            self.fake(*args)
            (self.root/'a').write_bytes(b'changed again')
        with patch.object(self.reader, 'child', racing), self.assertRaises(FileExistsError):
            self.reader.update(self.data(), ['a', 'b'])
        with patch.object(self.reader, 'child', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.reader.update(self.data(), ['a'])
        self.assertEqual(self.reader.dirty(self.data()), list('abc'))
        self.assertEqual(self.old.read_bytes(), b'old index')
        self.assertEqual(list(self.root.glob('.face-*')), [])

    def test_incomplete_or_corrupt_output_cannot_replace_a_previous_reading(self):
        import struct
        with patch.object(self.reader, 'child', self.fake):
            self.reader.update(self.data(), ['a'])
        (self.root/'a').write_bytes(b'changed')
        face = dict(x=.5, y=.5, size=.3, width=.3, height=.4, usable=True, strong=True,
                    vector=struct.pack('<128f', 1., *([0.]*127)).hex())

        def result(module, *args):
            self.fake(module, *args)
            out = dict(zip(args[::2], args[1::2]))['--faces']
            with closing(sqlite3.connect(out)) as db, db:
                db.execute("UPDATE readings SET faces=? WHERE photo='a'", (json.dumps([value]),))

        for value in ({}, dict(face, vector='00'*512), dict(face, y=2),
                      dict(face, vector='z'*1024), dict(face, width=0), dict(face, strong=42)):
            with patch.object(self.reader, 'child', result), self.assertRaises(ValueError):
                self.reader.update(self.data(), ['a','b'])
            self.assertEqual(self.reader.dirty(self.data()), list('abc'))
        value = face
        with patch.object(self.reader, 'child', result):
            self.reader.update(self.data(), ['a','b'])
        self.assertEqual(self.reader.dirty(self.data()), ['c'])
        self.assertEqual(self.old.read_bytes(), b'old index')

    def test_offline_child_failure(self):
        with self.assertRaises(RuntimeError):
            self.reader.update(self.data(), ['a'])
        self.assertFalse(self.reader.path.exists())
