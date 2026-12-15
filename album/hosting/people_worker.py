"""Disposable, private readings. The worker sees neither album database nor live index."""
from contextlib import closing, nullcontext
import json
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
    # Direct invocation of the hosting script has only hosting/ on sys.path.
    from runpy import run_path
    VERSION = run_path(str(Path(__file__).resolve().parents[1]/'recognition'/'pins.py'))['VERSION']


class Reader:
    def __init__(self, database, python, models):
        self.path = Path(str(database)+'.readings-v2.sqlite3').absolute()
        self.python, self.models = Path(python).absolute(), Path(models).absolute()

    def child(self, module, *args):
        command, flags = processing.worker_command([self.python, '-B', '-m', 'recognition.'+module, *args])
        child = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], timeout=95, **flags,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if child.returncode:
            raise RuntimeError('Face worker unavailable')

    def check(self):
        if self.path.is_symlink() or self.path.exists() and self.path.stat().st_nlink != 1:
            raise ValueError

    def dirty(self, snapshot, subset=None):
        self.check()
        known = {}
        if self.path.exists():
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro', uri=True)) as db:
                known = dict(db.execute('SELECT photo,stamp FROM readings WHERE model=?', (VERSION,)))
        keys = snapshot.files.keys() if subset is None else dict.fromkeys(subset)
        return [k for k in keys if k in snapshot.files and snapshot.files[k][1] != known.get(k)]

    def update(self, snapshot, subset, guard=None):
        missing = self.dirty(snapshot, subset)
        if not missing:
            return
        if len(missing) > processing.LIMIT:
            raise ValueError
        with tempfile.TemporaryDirectory(dir=self.path.parent, prefix='.face-') as name:
            folder = Path(name)
            source, out = folder/'list', folder/'new'
            with source.open('x', encoding='utf-8') as stream:
                for key in missing:
                    path, version = snapshot.files[key]
                    if stamp(path) != version:
                        raise FileExistsError
                    stream.write(json.dumps(dict(photo=key, stamp=version, path=str(path)))+'\n')
            self.child('read', '--list', source, '--faces', out, '--models', self.models, '--workers', '1')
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
                if type(json.loads(faces)) is not list or min(w, h) <= 0:
                    raise ValueError
            with guard(missing) if guard else nullcontext():
                if __package__:
                    from .forget import mask
                else:
                    from forget import mask
                self.save(mask(rows, getattr(snapshot,'refusals',{})))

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
            source.write_text(json.dumps(snapshot.data, allow_nan=False), encoding='utf-8')
            self.child('plan', '--faces', self.path, '--input', source, '--output', out, '--links', self.links)
            result = json.loads(out.read_text(encoding='utf-8'))
            if (result['interface'] != 2 or result['rule'] != snapshot.data['rule']['version']
                    or result['names'] != [] or {r['id'] for r in result['placements']} !=
                    {r['id'] for r in snapshot.data['saved']}):
                raise ValueError
            return result
