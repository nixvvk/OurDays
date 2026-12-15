"""Disposable local ranking cache. Keep aggregate evidence, never vectors or pair matrices."""
from hashlib import sha256
import json
import sqlite3

from .matcher import Evidence, Gallery
from .pins import VERSION


class Links:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        if self.path.is_symlink() or self.path.exists() and self.path.stat().st_nlink != 1:
            raise ValueError
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=False)
        self.db = sqlite3.connect(self.path)
        try:
            self.db.execute('PRAGMA secure_delete=ON')
            self.db.execute('''CREATE TABLE IF NOT EXISTS ranking(
                member TEXT,query TEXT,revision TEXT,score REAL,examples TEXT,
                PRIMARY KEY(member,query)) WITHOUT ROWID''')
            self.db.execute('BEGIN IMMEDIATE')
            self.db.execute('CREATE TEMP TABLE live(member TEXT,query TEXT,PRIMARY KEY(member,query)) WITHOUT ROWID')
            return self
        except BaseException:
            self.db.close()
            raise

    def __exit__(self, typ, value, tb):
        try:
            if typ is None:
                self.db.execute('DELETE FROM ranking WHERE (member,query) NOT IN (SELECT member,query FROM live)')
                self.db.commit()
        finally:
            self.db.close()

    def rank(self, queries, selected, examples, faces, photos, events, code):
        def signature(key):
            photo = photos[key[0]]
            value = (VERSION, key, photo['year'], photo['event'])
            return sha256(json.dumps(value).encode()+faces[key]['vector'].tobytes()).hexdigest()

        hashes = {k: signature(k) for k in queries + selected}
        result = {k: [] for k in queries}
        case = {k: n for n,k in enumerate(selected, 1)}

        def info(keys):
            return dict(years=[max(1,photos[p]['year']) for p,_ in keys],
                        blocks=[events[photos[p]['event']] for p,_ in keys])

        for member in sorted(set(examples[k] for k in selected)):
            refs = [k for k in selected if examples[k] == member]
            revision = sha256(''.join(hashes[k] for k in refs).encode()).hexdigest()
            identity = sha256(member.encode()).hexdigest()
            existing = {k: (s, ids) for k,s,ids in self.db.execute(
                'SELECT query,score,examples FROM ranking WHERE member=? AND revision=?', (identity, revision))}
            missing = [k for k in queries if hashes[k] not in existing]
            if missing:
                gallery = Gallery([faces[k]['vector'] for k in refs], members=[code[member]]*len(refs),
                                  cases=list(range(1,len(refs)+1)), **info(refs))
                for k, row in zip(missing, gallery.rank([faces[k]['vector'] for k in missing], **info(missing))):
                    score, ids = (row[0].score, json.dumps(row[0].examples)) if row else (None, '[]')
                    existing[hashes[k]] = score, ids
                    self.db.execute('INSERT OR REPLACE INTO ranking VALUES(?,?,?,?,?)',
                                    (identity,hashes[k],revision,score,ids))
            self.db.executemany('INSERT INTO live VALUES(?,?)', ((identity,hashes[k]) for k in queries))
            for k in queries:
                score, ids = existing[hashes[k]]
                if score is not None:
                    mapped = tuple(case[refs[i-1]] for i in json.loads(ids))
                    result[k].append(Evidence(code[member],score,mapped))
        for row in result.values():
            row.sort(key=lambda e: (-e.score,e.member))
        return result
