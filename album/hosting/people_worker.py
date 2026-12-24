"""Disposable, private readings. The worker sees neither album database nor live index."""
from contextlib import closing, nullcontext
import json
import math
import os
import re
import time
import struct
from pathlib import Path
import sqlite3
import subprocess
import tempfile

try:
    from . import processing
    from .people_input import stamp
except ImportError:
    import processing
    from people_input import stamp

if __package__:
    from recognition.pins import VERSION
else:
    from runpy import run_path
    VERSION = run_path(str(Path(__file__).resolve().parents[1]/'recognition'/'pins.py'))['VERSION']


def check_readings(encoded, width, height):
    """Reject the entire batch before installing an unreadable child result."""
    if any(type(n) is not int or n <= 0 for n in (width, height)):
        raise ValueError
    if not isinstance(encoded, str):
        raise ValueError
    faces = json.loads(encoded)
    if not isinstance(faces, list):
        raise ValueError
    for face in faces:
        keys = {'x', 'y', 'width', 'height', 'size', 'usable', 'strong', 'vector'}
        if type(face) is not dict or set(face) != keys or any(type(face[k]) is not bool for k in ('strong','usable')):
            raise ValueError
        for key in ('x', 'y', 'width', 'height', 'size'):
            n = face.get(key)
            if type(n) not in (int, float) or not math.isfinite(n):
                raise ValueError
            if not (0 <= n <= 1 if key in ('x', 'y') else n > 0):
                raise ValueError
        data = face.get('vector')
        if not isinstance(data, str) or len(data) != 1024:
            raise ValueError
        raw = bytes.fromhex(data)
        if len(raw) != 512:
            raise ValueError
        norm = math.sqrt(sum(x*x for x in struct.unpack('<128f', raw)))
        if not math.isfinite(norm) or abs(norm-1) > .001:
            raise ValueError


class Reader:
    failed = False

    def __init__(self, database, python, models):
        self.path = Path(str(database)+'.readings-v2.sqlite3').absolute()
        self.python, self.models = Path(python).absolute(), Path(models).absolute()

    def command(self, module, *args):
        """(command, options for Popen). The worker gets no variable of the album."""
        script = Path(__file__).resolve().parents[1]/'recognition'/'service_child.py'
        command, flags = processing.worker_command([self.python, '-I', '-B', script, module, *args])
        env = dict(PATH=os.defpath, OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
        if os.name == 'nt':
            env['SYSTEMROOT'] = os.environ['SYSTEMROOT']
        return command, dict(flags, cwd=script.parent, env=env)

    def child(self, module, *args, count=1, stopped=None, seconds=0):
        command, options = self.command(module, *args)
        env = options['env']
        if module == 'video_tracks':
            env.update(OPENCV_FOR_THREADS_NUM='1', OPENCV_FFMPEG_THREADS='1')
        timeout = 95 + 12 * count if module == 'read' else 480
        if module == 'video_tracks':
            # Two pictures of each second. A slow computer needs about a second for each, and more when many people are in it.
            timeout += 10 * seconds
        try:
            with subprocess.Popen(command, stdin=subprocess.PIPE, **options,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
                try:
                    if stopped:
                        deadline = time.monotonic() + timeout
                        while child.poll() is None and time.monotonic() < deadline:
                            if stopped():
                                child.kill()
                                child.wait()
                                raise InterruptedError
                            time.sleep(.2)
                        timeout = 0
                    if child.wait(timeout=timeout) == 0:
                        if module != 'video_match':     # it needs no models
                            self.failed = False
                        return
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
        except InterruptedError:
            raise
        except OSError:
            pass
        # One bad video says nothing about the reader. Photos would show that it is broken.
        if module not in ('video_tracks', 'video_match'):
            self.failed = True
        raise RuntimeError('Face worker unavailable')

    def sweep(self):
        # Only known worker scratch, older than the longest subprocess plus grace.
        for folder in self.path.parent.glob('.face-*'):
            if not re.fullmatch(r'\.face-[a-z0-9_]{8}', folder.name):
                continue
            try:
                if (folder.is_symlink() or not folder.is_dir() or
                        folder.stat().st_mtime >= time.time() - 900):
                    continue
                entries = list(folder.iterdir())
                if any(f.is_symlink() or not f.is_file() or
                       not re.fullmatch(r'list|new(?:-journal|-wal|-shm)?|input|plan', f.name)
                       for f in entries):
                    continue
                for item in entries:
                    item.unlink()
                folder.rmdir()
            except OSError:
                continue

    def check(self):
        if self.path.is_symlink() or self.path.exists() and self.path.stat().st_nlink != 1:
            raise ValueError

    def dirty(self, snapshot, subset=None):
        self.check()
        known = {}
        if self.path.exists():
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='readings'").fetchone():
                    known = dict(db.execute('SELECT photo,stamp FROM readings WHERE model=?', (VERSION,)))
        keys = snapshot.files.keys() if subset is None else dict.fromkeys(subset)
        return [k for k in keys if k in snapshot.files and snapshot.files[k][1] != known.get(k)]

    def update(self, snapshot, subset, guard=None):
        self.sweep()
        missing = self.dirty(snapshot, subset)
        if not missing:
            return
        if len(missing) > processing.LIMIT:
            raise ValueError
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix='.face-') as name:
            folder = Path(name)
            source, out = folder/'list', folder/'new'
            source.touch(mode=0o600, exist_ok=False)
            with source.open('w', encoding='utf-8') as stream:
                for key in missing:
                    path, version = snapshot.files[key]
                    if stamp(path) != version:
                        raise FileExistsError
                    stream.write(json.dumps(dict(photo=key, stamp=version, path=str(path)))+'\n')
            self.child('read', '--list', source, '--faces', out, '--models', self.models, '--workers', '1', count=len(missing))
            if not out.is_file() or out.is_symlink():
                raise ValueError
            with closing(sqlite3.connect(out.as_uri()+'?mode=ro', uri=True)) as source_db:
                rows = source_db.execute('SELECT photo,stamp,model,faces,width,height FROM readings').fetchall()
            if len(rows) != len(missing) or {row[0] for row in rows} != set(missing):
                raise ValueError
            for key, revision, model, faces, w, h in rows:
                path, expected = snapshot.files[key]
                if revision != expected or model != VERSION or stamp(path) != revision:
                    raise FileExistsError
                if (w, h, faces) != (None, None, '[]'):  # failed decode, tied to this revision
                    check_readings(faces, w, h)
            with guard(missing) if guard else nullcontext():
                if __package__:
                    from .forget import mask
                else:
                    from forget import mask
                self.save(mask(rows, getattr(snapshot,'refusals',{})))

    def prune(self, snapshot):
        """Drop readings for photos no longer included in recognition."""
        self.check()
        if self.path.is_file():
            with closing(sqlite3.connect(self.path)) as db, db:
                if not db.execute("SELECT 1 FROM sqlite_master WHERE name='readings'").fetchone():
                    return
                excluded = [(p,) for p, in db.execute('SELECT photo FROM readings') if p not in snapshot.files]
                if excluded:
                    db.execute('PRAGMA secure_delete=ON')
                    db.executemany('DELETE FROM readings WHERE photo=?', excluded)

    def save(self, rows):
        self.check()
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA secure_delete=ON')
            db.execute('''CREATE TABLE IF NOT EXISTS readings(photo TEXT PRIMARY KEY,stamp TEXT,model TEXT,
                          faces TEXT,width INTEGER,height INTEGER)''')
            db.executemany('INSERT OR REPLACE INTO readings VALUES(?,?,?,?,?,?)', rows)

    @property
    def links(self):
        return self.path.with_suffix('.links.sqlite3')

    def plan(self, snapshot):
        """Refresh from saved readings, including when only metadata changed."""
        if self.dirty(snapshot):
            raise FileExistsError
        self.check()
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix='.face-') as name:
            folder = Path(name)
            source, out = folder/'input', folder/'plan'
            source.touch(mode=0o600, exist_ok=False)
            source.write_text(json.dumps(snapshot.data, allow_nan=False), encoding='utf-8')
            self.child('plan', '--faces', self.path, '--input', source, '--output', out, '--links', self.links)
            if self.dirty(snapshot):
                raise FileExistsError
            result = json.loads(out.read_text(encoding='utf-8'))
            if (result['interface'] != 2 or result['rule'] != snapshot.data['rule']['version']
                    or result['names'] != []):
                raise ValueError
            verify_placements(snapshot, result)
            return result


def verify_placements(snapshot, result):
    expected = {r['id']: r['photo'] for r in snapshot.data['saved']}
    found, answered = {}, set()
    ineligible = {p['photo']: p.get('ineligible', ()) for p in snapshot.data['photos']}
    for face in result['faces']:
        key = face['saved']
        if face['photo'] not in snapshot.files:
            raise ValueError
        suggestion = face.get('suggestion')
        if suggestion and (key is not None or suggestion['person'] in ineligible[face['photo']]):
            raise ValueError
        if key is not None:
            answered.add((face['photo'],face['index']))
            if key in found or expected.get(key) != face['photo']:
                raise ValueError
            found[key] = [face['photo'], face['index']]
    for card in result['cards'] + result['unknown']:
        for photo, index in card['faces']:
            if (photo, index) in answered or card.get('person') in ineligible[photo]:
                raise ValueError
    for placement in result['placements']:
        key = placement['id']
        if expected.pop(key, None) is None:
            raise ValueError
        if key in found:
            if 'unplaced' in placement or placement.get('ref') != found[key]:
                raise ValueError
        elif 'ref' in placement or not placement.get('unplaced'):
            raise ValueError
    if expected:
        raise ValueError
