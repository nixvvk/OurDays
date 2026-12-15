"""Fictional worker output. No detector, album or previous index needed."""
import json
import os
import subprocess
import time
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

    def fake(self, module, *args, **kwargs):
        self.assertEqual(module, 'read')
        self.assertNotIn('--only-these', args)
        opts = dict(zip(args[::2], args[1::2]))
        self.assertNotEqual(opts['--faces'], self.old)
        self.assertNotEqual(opts['--faces'], self.reader.path)
        self.called.extend(json.loads(row)['photo'] for row in opts['--list'].read_text(encoding='utf-8').splitlines())
        self.assertEqual(read.run(opts['--faces'], opts['--list'], (), reader=lambda *_: (30, 20, [])), 0)

    def test_only_stale_worker_scratch_is_swept_even_with_an_empty_cache(self):
        stale = self.root/'.face-abcdefgh'
        other = self.root/'.face-backups'
        fresh = self.root/'.face-12345678'
        for folder in (stale, fresh, other):
            folder.mkdir()
            (folder/'list').write_bytes(b'private')
        for folder in (stale, other):
            if folder == other:
                (folder/'notes').touch()
            os.utime(folder,(1,1))
        self.reader.path.touch()
        with patch.object(self.reader,'child',self.fake):
            self.reader.update(self.data(),['a'])
        self.assertFalse(stale.exists())
        self.assertTrue((other/'notes').exists())
        self.assertTrue(fresh.exists())
        self.assertEqual(self.reader.dirty(self.data()),['b','c'])

    def test_mixed_portion_caches_a_failure_only_for_this_file_revision(self):
        def partial(module,*args,**kwargs):
            opts = dict(zip(args[::2],args[1::2]))
            if os.name != 'nt':
                self.assertEqual(opts['--list'].stat().st_mode & 0o777, 0o600)
            def read_one(path,_):
                if path.name == 'b':
                    raise ValueError('bad file')
                return 30,20,[]
            self.assertEqual(read.run(opts['--faces'],opts['--list'],(),reader=read_one,partial=True),0)
        with patch.object(self.reader,'child',partial):
            self.reader.update(self.data(),list('abc'))
        self.assertEqual(self.reader.dirty(self.data()),[])
        with closing(sqlite3.connect(self.reader.path)) as db:
            self.assertEqual(db.execute('SELECT photo,width,height FROM readings ORDER BY photo').fetchall(),
                             [('a',30,20),('b',None,None),('c',30,20)])
        (self.root/'b').write_bytes(b'fixed')
        self.assertEqual(self.reader.dirty(self.data()),['b'])

    def test_transient_read_failure_retries_without_an_edit(self):
        def transient(module,*args,**kwargs):
            opts = dict(zip(args[::2],args[1::2]))
            def read_one(path,_):
                if path.name == 'b':
                    raise fault
                return 30,20,[]
            if read.run(opts['--faces'],opts['--list'],(),reader=read_one,partial=True):
                raise RuntimeError('Face worker unavailable')
        for fault in (OSError('unavailable'), RuntimeError('detector offline')):
            with patch.object(self.reader,'child',transient), self.assertRaises(RuntimeError):
                self.reader.update(self.data(),list('abc'))
            self.assertEqual(self.reader.dirty(self.data()),list('abc'))
        with patch.object(self.reader,'child',self.fake):
            self.reader.update(self.data(),list('abc'))
        self.assertEqual(self.reader.dirty(self.data()),[])

    def test_bad_dimensions_and_repeated_native_errors_skip_only_this_revision(self):
        calls = []
        def mixed(module,*args,**kwargs):
            opts = dict(zip(args[::2],args[1::2]))
            def native(path,_):
                if path.name == 'b':
                    calls.append(path.name)
                    raise read.FrameError
                return (0,20,[]) if path.name == 'a' else (30,20,[])
            self.assertEqual(read.run(opts['--faces'],opts['--list'],(),reader=native,partial=True),0)
        with patch.object(self.reader,'child',mixed):
            self.reader.update(self.data(),list('abc'))
            self.reader.update(self.data(),list('abc'))
        self.assertEqual(calls,['b']*3)
        with closing(sqlite3.connect(self.reader.path)) as db:
            self.assertEqual(db.execute('SELECT photo,width,height FROM readings ORDER BY photo').fetchall(),
                             [('a',None,None),('b',None,None),('c',30,20)])
        (self.root/'b').write_bytes(b'changed')
        self.assertEqual(self.reader.dirty(self.data()),['b'])

    def test_isolated_child_has_no_inherited_secret_and_a_bounded_timeout(self):
        from hosting.people_worker import check_readings
        with self.assertRaises(ValueError):
            check_readings(b'[]',20,30)
        with patch.dict(os.environ, {'ALBUM_SECRET':'private'}), patch('subprocess.Popen') as start:
            child=start.return_value.__enter__.return_value
            child.wait.return_value=0
            self.reader.child('read','--workers','1',count=32)
            flags=start.call_args.kwargs
            self.assertNotIn('ALBUM_SECRET',flags['env'])
            self.assertIn('-I',start.call_args.args[0])
            self.assertEqual(flags['stdin'],subprocess.PIPE)
            self.assertGreater(child.wait.call_args.kwargs['timeout'],95)
            child.wait.side_effect=[subprocess.TimeoutExpired('private',2),0]
            with self.assertRaisesRegex(RuntimeError,'^Face worker unavailable$'):
                self.reader.child('read')
            child.kill.assert_called_once()

    def test_worker_exits_while_service_keeps_its_pipe_open(self):
        helper=Path(read.__file__).with_name('service_child.py')
        code=("import os,runpy,time; mod=runpy.run_path("+repr(str(helper))+"); "
              "mod['watch_parent'](); time.sleep(.2); "
              "raise SystemExit(5 if os.get_blocking(0) else 0)")
        with subprocess.Popen([sys.executable,'-I','-B','-c',code],stdin=subprocess.PIPE) as worker:
            try:
                self.assertEqual(worker.wait(timeout=6),0)
            finally:
                if worker.poll() is None:
                    worker.kill()

    def test_parent_eof_stops_worker(self):
        helper=Path(read.__file__).with_name('service_child.py')
        code=("import runpy,time; mod=runpy.run_path("+repr(str(helper))+"); "
              "mod['watch_parent'](); print('started',flush=True); time.sleep(20)")
        result=subprocess.run([sys.executable,'-I','-B','-c',code],input=b'',timeout=6,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        self.assertEqual(result.returncode,74)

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

        def racing(*args,**kwargs):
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

        def result(module, *args, **kwargs):
            self.fake(module, *args)
            out = dict(zip(args[::2], args[1::2]))['--faces']
            with closing(sqlite3.connect(out)) as db, db:
                db.execute("UPDATE readings SET faces=? WHERE photo='a'", (json.dumps([value]),))

        for value in ({}, dict(face, path='private', pixels=[1]), dict(face, vector='00'*512), dict(face, y=2),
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
