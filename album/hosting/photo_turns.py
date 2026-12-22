"""Display-only rotations. Scan visible album thumbnails on explicit request."""
from contextlib import closing
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading

if __package__:
    from . import processing, stills
else:
    import processing, stills

PREFIX = 'photo.turn.'
BATCH = 96
VALID = re.compile(r'[A-Za-z0-9_-]{1,160}')


def choices(db):
    return {key[len(PREFIX):]:int(value) for key,value in
            db.execute("SELECT key,value FROM settings WHERE key GLOB 'photo.turn.*'")}


def display(photo, q):
    """Project a choice onto the display copy only, after visibility filtering."""
    if not q:
        return photo
    p = dict(photo,turn=q)
    for size,field in [('full','src'),('preview','preview'),('thumb','thumb')]:
        if p.get(field):
            p[field] = f"/api/rotated/{p['id']}/{q}/{size}"
    if q % 2 and 'width' in p and 'height' in p:
        p['width'],p['height'] = p['height'],p['width']
    if p.get('focus'):
        x,y = p['focus']
        for _ in range(q):
            x,y = 1-y,x
        p['focus'] = [round(x,4),round(y,4)]
    return p


def jpeg(admin, photo, q, size):
    """The URL is not authority. Recheck both the saved choice and visibility."""
    with closing(admin.store.connect()) as db:
        row = db.execute('SELECT value FROM settings WHERE key=?',(PREFIX+photo,)).fetchone()
    if not row or int(row[0]) != q:
        raise LookupError
    admin.hidden_ids()
    if photo not in admin.live_photos:
        raise LookupError
    if re.fullmatch('upload-[a-f0-9]{32}',photo):
        path = admin.store.uploads.upload_media(photo[7:],size,visible=True)
    else:
        entry = admin.album_index().get(photo)
        if not entry or entry[2]:
            raise LookupError
        path = admin.file_of(entry[1],size)
    return rotate_jpeg(path, q)


def rotate_jpeg(path, q):
    from PIL import Image,ImageOps
    with Image.open(path) as source:
        op = (None,Image.Transpose.ROTATE_270,Image.Transpose.ROTATE_180,Image.Transpose.ROTATE_90)[q]
        image = ImageOps.exif_transpose(source).transpose(op)
        if image.mode not in ('L','RGB'):
            image = image.convert('RGB')
        result = io.BytesIO()
        image.save(result,format='JPEG',quality=95,subsampling=0,icc_profile=source.info.get('icc_profile'))
        return result.getvalue()


def detect(reader, paths):
    script = Path(__file__).resolve().parents[1]/'recognition'/'turns.py'
    command,flags = processing.worker_command([reader.python,'-I','-B',script,reader.models])
    env = dict(PATH=os.defpath,OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1')
    if os.name == 'nt':
        env['SYSTEMROOT'] = os.environ['SYSTEMROOT']
    source = b''.join(json.dumps(str(path)).encode('ascii')+b'\n' for path in paths)
    job = subprocess.run(command,input=source,env=env,cwd=script.parent,timeout=120,
                         stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,check=True,**flags)
    results = [int(x) for x in job.stdout.splitlines()]
    if len(results) != len(paths) or any(x not in range(-1,4) for x in results):
        raise ValueError
    return results


class Review:
    def __init__(self,admin):
        self.admin = admin
        self.lock = threading.Lock()
        self.status = 'idle'
        self.hints = {}
        self.checked = self.total = self.errors = 0

    def reader(self):
        if getattr(self.admin.store,'recognition_block',None):
            return None
        uploads = getattr(self.admin.store,'uploads',None)
        return getattr(uploads.processing_handlers.get('faces'),'reader',None) if uploads else None

    def start(self):
        reader = self.reader()
        if reader is None:
            raise ValueError('Invalid request')
        with self.lock:
            if self.status in ('running','stopping'):
                return
            self.status = 'running'
            self.hints.clear()
            self.checked = self.total = self.errors = 0
            threading.Thread(target=self.run,args=(reader,),daemon=True,name='orientation').start()

    def stop(self):
        with self.lock:
            if self.status=='running':
                self.status='stopping'

    def run(self,reader):
        finish = 'failed'
        try:
            admin = self.admin
            with closing(admin.store.connect()) as db:
                saved = choices(db)
            work = [(i,p) for i,(_,p,hidden) in admin.album_index().items()
                    if not hidden and i not in saved and VALID.fullmatch(i) and stills.is_still(p)]
            with self.lock:
                self.total = len(work)
            for offset in range(0,len(work),BATCH):
                with self.lock:
                    if self.status=='stopping' or reader is not self.reader():
                        finish = 'stopped'
                        return
                admin.hidden_ids()
                batch = work[offset:offset+BATCH]
                paths = {}
                for ident,p in batch:
                    if ident not in admin.live_photos:
                        continue
                    try:
                        paths[ident] = admin.file_of(p,'thumb')
                    except (OSError,LookupError):
                        continue
                turns = detect(reader,list(paths.values())) if paths else []
                with self.lock:
                    self.checked += len(batch)
                    self.errors += len(batch)-len(paths)+turns.count(-1)
                    photos = dict(batch)
                    for i,q in zip(paths,turns):
                        if q > 0:
                            p = photos[i]
                            self.hints[i] = dict(id=i,suggested=q,date=p.get('date',''),
                                                 thumb=p.get('thumb') or p['src'],
                                                 preview=p.get('preview') or p['src'])
            finish = 'done'
        except (OSError,ValueError,RuntimeError,sqlite3.Error,subprocess.SubprocessError):
            pass
        finally:
            with self.lock:
                self.status = finish

    def state(self, offset=0):
        if type(offset) is not int or offset < 0:
            raise ValueError('Invalid request')
        with self.lock:
            hints = self.hints.copy()
            result = dict(state=self.status,checked=self.checked,total=self.total,
                          errors=self.errors,available=self.reader() is not None)
        with closing(self.admin.store.connect()) as db:
            saved = choices(db)
        self.admin.hidden_ids()
        current = self.admin.live_photos
        suggestions = [p for i,p in hints.items() if i in current and i not in saved]
        offset = min(offset//24, max(0,len(suggestions)-1)//24)*24
        result.update(suggestions=suggestions[offset:offset+24],offset=offset,remaining=len(suggestions),
                      changed=sum(q>0 and i in current for i,q in saved.items()))
        return result

    def save(self,body):
        self.save_many([body])
        return {'ok':True,'turn':body['turn']}

    def save_many(self, changes):
        if not isinstance(changes,list) or not 1 <= len(changes) <= 2000:
            raise ValueError('Invalid request')
        pending = {}
        for item in changes:
            if not isinstance(item,dict):
                raise ValueError('Invalid request')
            photo,q,before = item.get('photo'),item.get('turn'),item.get('before')
            if (not isinstance(photo,str) or not VALID.fullmatch(photo) or photo in pending
                    or any(type(n) is not int or n not in range(4) for n in (before,q))):
                raise ValueError('Invalid request')
            pending[photo] = (before,q)
        self.admin.hidden_ids()
        if not pending.keys() <= self.admin.live_stills:
            raise LookupError('Photo not found')
        expected = self.admin.cache_key
        with closing(self.admin.store.connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if expected != self.admin.fingerprint(db):
                raise FileExistsError
            saved = choices(db)
            if any(saved.get(key,0) != before for key,(before,_) in pending.items()):
                raise FileExistsError
            db.executemany("INSERT OR REPLACE INTO settings VALUES(?,?,datetime('now'))",
                           ((PREFIX+key,str(q)) for key,(_,q) in pending.items()))
        with self.lock:
            for key in pending:
                self.hints.pop(key,None)
        return {'ok':True,'saved':len(pending)}
