"""Where a face is in its photo, saved with the answer about it, so that the answer outlives the index of faces."""
import contextlib,json,re,secrets
from pathlib import Path
if __package__:
 from .database import now,opened
 from .store import archive_key,archive_load,face_tables
else:
 from database import now,opened
 from store import archive_key,archive_load,face_tables


def upright_size(path,revision):
 """Read the same upright geometry as the old detector without decoding pixels."""
 from PIL import Image
 def current():
  st=path.stat()
  return f'{st.st_size}-{st.st_mtime_ns}'==revision
 if not current():return None
 with Image.open(path) as image:
  w,h=image.size
  orientation=image.getexif().get(274,1)
  if orientation not in range(1,9):return None
 if not current():return None
 return (h,w) if orientation>=5 else (w,h)

def old_position(index,face,photo,resolve):
 row=index.execute("""SELECT f.photo,x,y,w,h,stamp FROM face f
  JOIN image USING(photo) WHERE f.id=?""",(face,)).fetchone() if index is not None else None
 if not row:return None,'no_detection'
 detected,x,y,w,h,revision=row
 if detected!=photo:return None,'photo_mismatch'
 if (not all(type(n) in (float,int) for n in (x,y,w,h)) or not 0<w<=1 or not 0<h<=1
     or not 0<=x+w/2<1 or not 0<=y+h/2<1):return None,'no_detection'
 try:shape=upright_size(resolve(photo),revision)
 except (FileNotFoundError,LookupError,PermissionError):return None,'file_missing'
 except (OSError,ValueError,TypeError,SyntaxError):return None,'file_changed'
 if shape is None:return None,'file_changed'
 width,height=shape
 size=max(w*width,h*height)/max(width,height)
 return (x+w/2,y+h/2,size,width,height,revision),None

def save_position(db,index,face,photo,position,reason):
 if reason:
  db.execute('INSERT INTO person_face_link VALUES(?,?,NULL,?)',(face,photo,reason))
  return
 x,y,size,width,height,revision=position
 convention='upright-center-long-v1'
 candidates=[]
 for ident,a,b,s in db.execute("""SELECT id,x,y,size FROM person_face
   WHERE photo=? AND revision=? AND convention=? AND width=? AND height=?""",
   (photo,revision,convention,width,height)):
  # A second detection still in this index can never reuse the first one's link.
  if not .67<=size/s<=1.5 or ((x-a)*width)**2+((y-b)*height)**2>(.25*s*max(width,height))**2:continue
  linked=db.execute('SELECT face FROM person_face_link WHERE saved=?',(ident,)).fetchall()
  if not any(index.execute('SELECT 1 FROM face WHERE id=? AND photo=?',(old,photo)).fetchone() for old, in linked):
   candidates.append(ident)
 ident=candidates[0] if len(candidates)==1 else None
 if ident is not None:
  # Require uniqueness in the reverse direction too, including unanswered faces.
  a,b,s=db.execute('SELECT x,y,size FROM person_face WHERE id=?',(ident,)).fetchone()
  for ox,oy,ow,oh in index.execute('SELECT x,y,w,h FROM face WHERE photo=? AND id!=?',(photo,face)):
   if None in (ox,oy,ow,oh):continue
   other=max(ow*width,oh*height)/max(width,height)
   if .67<=other/s<=1.5 and ((ox+ow/2-a)*width)**2+((oy+oh/2-b)*height)**2<=(.25*s*max(width,height))**2:
    ident=None;break
 if ident is None:
  ident='f'+secrets.token_hex(8)
  db.execute('INSERT INTO person_face VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,photo,*position,convention,now()))
 db.execute('INSERT INTO person_face_link VALUES(?,?,?,NULL) ON CONFLICT(face) DO UPDATE SET saved=excluded.saved,reason=NULL',
            (face,photo,ident))

def migrate_faces(database,webroot,apply=False):
 """Only this command backfills existing answers. Opening a dry run never initializes the service."""
 database=Path(database).resolve()
 webroot=Path(webroot).resolve()
 sidecar=Path(str(database)+'.people.sqlite3')
 if not database.is_file() or sidecar.is_symlink():raise ValueError
 counts=dict(placed=0,no_detection=0,photo_mismatch=0,file_changed=0,file_missing=0,already=0)
 mode='rw' if apply else 'ro'
 with opened(database.as_uri()+'?mode='+mode,uri=True,timeout=10) as db,contextlib.ExitStack() as stack:
  if not apply:db.execute('PRAGMA query_only=ON')
  db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
  if apply:face_tables(db)
  def has(table):
   return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
  linked={i for i, in db.execute('SELECT face FROM person_face_link')} if has('person_face_link') else set()
  answers=db.execute("""SELECT face,min(photo),max(photo) FROM
   (SELECT face,photo FROM person_choice UNION SELECT face,photo FROM person_exclusion)
   GROUP BY face ORDER BY face""").fetchall()
  index=None
  if sidecar.is_file():
   index=stack.enter_context(opened(sidecar.as_uri()+'?mode=ro',uri=True))
   index.execute('BEGIN')
  sources={}
  if index is not None and any(i not in linked for i,_,_ in answers):
   try:_,events=archive_load(webroot,db,archive_key(webroot,db))
   except FileNotFoundError:events=[]
   if has('upload_folders'):events.extend(json.loads(row) for row, in db.execute('SELECT payload FROM upload_folders'))
   if has('upload_events'):events.extend(json.loads(row) for row, in db.execute('SELECT payload FROM upload_events'))
   sources={p['id']:p['src'] for event in events for p in event['photos']}
  def resolve(photo):
   url=sources[photo]
   match=re.fullmatch('/api/upload-media/([a-f0-9]{32})/full',url)
   if match:
    root=database.parent/'uploads'/'images'
    path=(root/(match[1]+'-full.jpg')).resolve()
   else:
    root=webroot
    path=(webroot/url.lstrip('/')).resolve()
   if not path.is_relative_to(root):raise LookupError
   return path
  for face,photo,last in answers:
   if face in linked:
    counts['already']+=1
    continue
   position,reason=old_position(index,face,photo,resolve) if photo==last else (None,'photo_mismatch')
   counts[reason or 'placed']+=1
   if apply:save_position(db,index,face,photo,position,reason)
 return counts
