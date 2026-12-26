"""The backup: a second copy of the album in a folder the family chose (`Backup`), and the checks of the album's catalog
that the copy and its restore need. What the copy must hold is counted by `recovery_record` in shared_edits.py."""
import base64,contextlib,datetime,hashlib,json,os,re,secrets,shutil,sqlite3,tempfile,threading,time
from pathlib import Path
if __package__:from .database import now,opened
else:from database import now,opened
BAD_CATALOG='The album catalog or a year file is missing or unreadable. Check the album files and try again'
OUTSIDE_ASSETS='The catalog and its year files must be regular JSON files inside the album assets folder'
CHANGED_CATALOG='The album catalog or a year file changed during backup. Pause updates and try again'
DRILL_VALID_DAYS=90

def catalog_file(web,url):
 # Only local URLs suitable for a generated data-album-url attribute on every platform.
 if not isinstance(url,str) or not re.fullmatch(r'/assets/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json',url):
  raise ValueError(OUTSIDE_ASSETS)
 path=Path(web).resolve()/url[1:]
 if path.resolve()!=path:raise ValueError(OUTSIDE_ASSETS)
 if not path.is_file():raise ValueError(BAD_CATALOG)
 return path

def selected_catalog(web):
 try:
  matches=set(re.findall(r'data-album-url="([^"]+)"',(Path(web)/'index.html').read_text(encoding='utf-8')))
 except (OSError,UnicodeError):raise ValueError(BAD_CATALOG) from None
 if len(matches)!=1:raise ValueError(BAD_CATALOG)
 return matches.pop()

def archive_digests(archive):
 if archive['mode']=='database':return {}
 return {archive['path']:archive['sha256'],**archive['years']}

def check_archive_copy(web,root,archive,staged=None):
 if archive['mode']=='database':return
 if selected_catalog(web)!=archive['path']:raise ValueError(CHANGED_CATALOG)
 for url,expected in archive_digests(archive).items():
  backup=root/'site'/url[1:]
  saved=staged[backup] if staged and backup in staged else catalog_file(root/'site',url)
  if file_sha256(catalog_file(web,url))!=expected or file_sha256(saved)!=expected:raise ValueError(CHANGED_CATALOG)

BACKUP_FOLDER='album-backup'   # the album writes only inside this folder of the place the family chose
BACKUP_MARK='ALBUM-BACKUP.json'
BACKUP_DATABASES=7             # dated copies of the database kept
BACKUP_EVERY=24*3600           # a backup is due this long after the last good one
BACKUP_SILENCE=15*60          # warn after 15 minutes without measurable progress
BACKUP_RETRY=3600              # ... and this long after a failed one (a network folder may be offline for a while)
BACKUP_README="""This folder is a backup of a family photo album, written by the album itself.

private/         private family settings when configured. Keep these out of the web folder.
database/        dated copies of the album database (events, edits, uploads, settings, administrators)
uploads/images/  every uploaded photo, in the sizes the album shows
uploads/music/      music for highlights, without the original tags or artwork
uploads/originals/  uploaded photos as they were received; prints are made from them (they may hold location data)
site/media/      the photos of the first archive
site/assets/     the album files of the first archive

The short way, for the home setup: this puts the backup into a new, empty album and checks it on the way.
   From album/ run python home_album.py --restore "/path/to/album-backup" --folder "/path/to/a new folder"
   With the automatic start: python3 scripts/album-service.py install --restore "/path/to/album-backup"
   In Docker: docker compose run --rm album --restore /data/backup

To restore by hand, for a managed server or an older backup:
1. Stop the album service.
2. Keep the backup read-only and use separate private scratch storage. Follow hosting/README.md.
   From album/ run python restore_check.py --backup "/path/to/album-backup" --scratch "/path/to/scratch"
   Use the archive choice in ALBUM-BACKUP.json. In files mode, rebuild both pages with archive.path. In database mode, keep the archive in the database and ignore stale catalog files. For an older record, supply the independently verified original path to the drill with --catalog /assets/book.json (example only). Never guess from a file name, size or date. If the path is unknown, stop. A completed legacy check prints counts and exits with code 3 (unverified).
   Optional: use --report-dir with a private folder outside this backup. See hosting/README.md.
   If the record contains mediaSHA256, add --verify-media to check every photo file.
3. Stop on any mismatch. The drill checks six counts and visible and hidden photo IDs by digest.
   Older records need an independent comparison of counts and visibility before recovery.
4. Restore the marked database into a new private folder as edits.sqlite3 (quick start uses album.sqlite3).
   Restore private/family.json outside the web folder. Disconnect the backup before startup.
   Copy uploads/images/, uploads/originals/, uploads/video/ and uploads/music/ (if present) into the data folder under the same names.
   Copy site/media/ and site/assets/ into the site folder.
5. Rebuild with the verified path in files mode. Quick start accepts --catalog PATH on the first launch.
   Check the isolated album, access controls and media before reopening it. Verify the backup destination.

Do not edit or delete files here by hand: the next backup would copy them again or report a problem.
"""
MISSING_SOURCE='An album source folder is unavailable. Reconnect the photo drive and try again'
PENDING_UPLOADS="status IN ('queued','processing') OR (status='error' AND json_extract(payload,'$.retryStorage')=1)"

def missing_originals(db):
 # Older versions could publish a picture without ever recording an original.
 # A recorded file that has since disappeared is a separate, blocking error.
 return db.execute("SELECT COUNT(*) FROM upload_files WHERE status='published' AND NOT coalesce(length(json_extract(payload,'$.original')),0)").fetchone()[0]

def tree(folder,keep=None,advance=None):
 """{relative path: (size, whole seconds of the modification time)} for the files under a folder. On an exFAT disk a Mac
 keeps the attributes of a file in a second one, `._name`. It comes and goes with the file and is never an album file."""
 found={};folder=Path(folder)
 if not folder.is_dir():return found
 # An inaccessible subtree is never evidence that its files were deleted.
 def stop(error):raise error
 for base,folders,names in os.walk(folder,onerror=stop):
  folders[:]=[f for f in folders if not f.startswith('.work-')] # a video is being made there, and it can vanish at any time
  for name in names:
   if name.endswith('.part') or name.startswith('._') or (keep and not keep(name)):continue
   path=Path(base)/name
   try:info=path.stat()
   except FileNotFoundError:continue # a file can be replaced during an upload
   found[path.relative_to(folder).as_posix()]=(info.st_size,int(info.st_mtime))
   if advance:advance()
 return found
class Copying:
 """A file on its way into the backup. A video can take an hour on a slow network, so every block is a sign of life."""
 def __init__(self,file,block):self.file=file;self.block=block
 def read(self,length):
  data=self.file.read(length);self.block(len(data));return data
def file_sha256(path,advance=None):
 value=hashlib.sha256()
 with path.open('rb') as f:
  for part in iter(lambda:f.read(1024*1024),b''):
   value.update(part)
   if advance:advance()
 return value.hexdigest()
def media_entry(relative,sha256):
 # Bind bytes to the exact backup-relative POSIX path, without storing names or photo IDs.
 return hashlib.sha256(relative.encode('utf-8','surrogatepass')+b'\0'+bytes.fromhex(sha256)).digest()
def media_list(entries):
 # Preserve multiplicity, independent of filesystem traversal order. The completion
 # marker publishes the entire list atomically and the drill proof covers it too.
 return base64.b64encode(b''.join(sorted(entries))).decode('ascii')
def same_file(name,here,there):
 """Is the copy `there` (size, time) the file `here`? A photo file never changes once written, so its size settles
 it; an album file can change, so its time must match too, within the two seconds some disks round to."""
 return bool(there) and here[0]==there[0] and (not name.endswith('.json') or abs(here[1]-there[1])<=2)
def backup_directory(path):
 # Ask for owner-only access at creation, without changing the service's
 # process-wide umask or chmod'ing a family's chosen parent folder.
 path.mkdir(mode=0o700,exist_ok=True)
 if path.is_symlink() or path.is_junction():raise ValueError('Use a private backup folder without symbolic links')

def backup_opener(path,flags):
 return os.open(path,flags,0o600)

def backup_write(path,data):
 # Replace the previous file with a privately created one, even on a repeat.
 out=tempfile.NamedTemporaryFile(dir=path.parent,suffix='.part',delete=False)
 try:
  with out:out.write(data)
  os.replace(out.name,path)
 except BaseException:
  Path(out.name).unlink(missing_ok=True)
  raise

class Backup:
 """A second copy of the album in a folder the family chose: every uploaded photo, the photos and album files of
 the first archive, and dated copies of the database. It is a plain copy that any file manager can read. The folder
 is on this computer or on a network share this computer has connected; nothing is sent anywhere else.
 Settings and the result of the last run are kept in the album database and are shown to administrators only."""
 def __init__(self,store):
  self.store=store;self.lock=threading.Lock();self.stop=threading.Event();self.progress=None;self.thread=None;self.activity=None
  self.container=False      # set when the album runs in Docker, where paths and disks are not the ones of the computer
  self.defer_lock=threading.Lock();self.copying_files=False;self.deferred_unlinks=set();self.deferred_music=set()
 def unlink_music(self,path):
  with self.defer_lock:
   if self.copying_files:
    self.deferred_music.add(path)
    return
   with contextlib.suppress(OSError):path.unlink(missing_ok=True)
 def unlink_or_defer(self,uploads,idents):
  if not uploads or not idents or not hasattr(uploads,'unlink_deleted_files'):return
  with self.defer_lock:
   if self.copying_files:
    self.deferred_unlinks.update(idents)
    return
   uploads.unlink_deleted_files(idents)
 # --- settings -----------------------------------------------------------------------------------------------
 def read(self,key,default=None):
  with contextlib.closing(self.store.connect()) as db:row=db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
  return json.loads(row[0]) if row else default
 def write(self,key,value):
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   if value is None:db.execute('DELETE FROM settings WHERE key=?',(key,))
   else:db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',(key,json.dumps(value,ensure_ascii=False),now()))
 def folder(self):return self.read('backup.folder','')
 def private_config(self):
  """The build's browser copy omits homes. Only use the explicitly selected private file."""
  source=getattr(self,'family_path',None) or os.environ.get('OURDAYS_BACKUP_FAMILY')
  if not source:return None
  path=Path(source)
  if not path.is_absolute():raise ValueError('The private settings path must be absolute')
  try:
   data=path.read_bytes();raw=json.loads(data.decode('utf-8-sig'))
   if not isinstance(raw,dict) or not isinstance(raw.get('members'),list) or not raw.get('site') or not raw.get('server'):raise ValueError
  except (OSError,ValueError):raise ValueError('Cannot back up the private family settings. Check the configured file')
  return data
 def sources(self):
  """What is copied: (name in the backup, folder, which file names). The pages themselves come from the project and are not copied."""
  uploads=getattr(self.store,'uploads',None);web=Path(self.store.webroot);parts=[]
  if uploads:parts.append(('uploads/images',uploads.root/'images',None));parts.append(('uploads/originals',uploads.root/'originals',None))
  if uploads:parts.append(('uploads/video',uploads.root/'video',None));parts.append(('uploads/music',uploads.root/'music',None))
  parts.append(('site/media',web/'media',None));parts.append(('site/assets',web/'assets',lambda name:name.endswith('.json')))
  return parts
 def check(self,folder):
  """The folder a family typed, checked: it exists on this computer, is not inside the album's own data, and the album can write to it."""
  if not isinstance(folder,str) or not 0<len(folder)<=500 or re.search(r'[\x00-\x1f\x7f]',folder):raise ValueError('Invalid backup folder')
  if not os.path.isabs(os.path.expanduser(folder)):raise ValueError('Give the full path of the backup folder, starting from the disk or the root folder')
  path=Path(os.path.expanduser(folder))
  if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):
   raise ValueError('Use a private backup folder without symbolic links')
  if self.container and not path.is_dir():raise ValueError('This folder does not exist in the container. Write /data/backup, the backup folder of compose.yaml')
  if not path.is_dir():raise ValueError('This folder does not exist on the computer that runs the album. Connect the disk or the network folder first')
  path=path.resolve()
  own=[Path(self.store.db).resolve().parent,Path(self.store.webroot).resolve()]+[p.resolve() for _,p,_ in self.sources()]
  if any(path==p or p in path.parents for p in own):raise ValueError('The backup folder cannot be inside the album’s own folders')
  root=path/BACKUP_FOLDER
  if root.exists() and any(root.iterdir()) and not (root/BACKUP_MARK).is_file():raise ValueError('This folder already holds an “album-backup” folder that this album did not make. Choose another folder')
  try:
   backup_directory(root)
   with tempfile.NamedTemporaryFile(dir=root) as probe:probe.write(b'ok')
  except OSError:
   if self.container:raise ValueError('The album cannot write to this folder. In Docker, user 1000 needs the right to write there, and Docker must be allowed to use the folder. Check both, then start the album again')
   raise ValueError('The album cannot write to this folder. Check that the disk is connected and that the album service is allowed to use it')
  return path
 def disk_check(self,path):
  # Compare the selected destination with every data volume, including
  # separately mounted media. Only the settings or copy worker probes disks.
  try:
   device=os.stat(path).st_dev
   if device==os.stat(self.store.db).st_dev:return True,True
   for _,source,_ in self.sources():
    try:
     if device==os.stat(source).st_dev:return False,True
    except FileNotFoundError:continue # no uploads yet
   return False,False
  except OSError:raise ValueError('The backup disk could not be checked. Reconnect it and try again.') from None
 def set_folder(self,folder):
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  try:
   previous=self.folder()
   saved=self._set_folder(folder)
   if previous!=saved:self.write('backup.last',None)
   return saved
  finally:self.lock.release()
 def album_id(self):
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   db.execute("INSERT OR IGNORE INTO settings VALUES('albumId',?,?)",(json.dumps(secrets.token_hex(16)),now()))
   return json.loads(db.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()[0])
 def initialize_generation(self):
  with self.store.lock,opened(self.store.db,timeout=10) as db:
   db.execute('BEGIN IMMEDIATE')
   row=db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
   db.execute("""INSERT OR REPLACE INTO settings SELECT 'recognition.restore',value,updated_at
               FROM settings WHERE key='restore.pending'""")
   pending=db.execute("DELETE FROM settings WHERE key='restore.pending'").rowcount
   prior=json.loads(row[0]) if row else 0
   if type(prior) is not int or not 0<=prior<2**53-1:raise ValueError('Invalid request')
   if pending:
    try:from . import processing
    except ImportError:import processing
    # A backup carries the review evidence, never authority to resume hiding.
    db.execute("""UPDATE training_module SET revision=revision+1 WHERE module IN
                  (SELECT module FROM training_audit WHERE state='passed')""")
    db.execute("UPDATE training_audit SET enabled=0 WHERE enabled=1")
    processing.restored(db)
    db.execute('INSERT OR REPLACE INTO processing_rebuild VALUES(1,?)',(processing.epoch(db),))
   if not row or pending:
    # A sequence from the snapshot alone would repeat on a second restore.
    # UTC microseconds fit exactly in a JSON number on all current clients.
    value=max(prior+1,time.time_ns()//1000)
    db.execute("INSERT OR REPLACE INTO settings VALUES('generation',?,?)",(str(value),now()))
 def check_owner(self,mark):
  try:
   record=json.loads(mark.read_text(encoding='utf-8'))
   owner=self.read('albumId')
   if owner and isinstance(record,dict) and record.get('albumId')==owner and not mark.is_symlink():return
  except (ValueError,OSError):pass
  raise ValueError('This backup cannot be linked to this album. Keep it and choose a new empty folder')
 def _set_folder(self,folder):
  if folder in ('',None):
   self.write('backup.folder',None);self.write('backup.home',None);self.write('backup.shared',None);return ''
  path=self.check(folder);root=path/BACKUP_FOLDER;mark=root/BACKUP_MARK
  home,shared=self.disk_check(root)
  # The mark says "a backup of this album lives here". Every run looks for it (`connected`), so a disk or network
  # folder that is not connected is never taken for an empty backup folder and filled again on the album's own disk.
  if mark.is_file():self.check_owner(mark)
  else:
   with open(mark,'x',encoding='utf-8',opener=backup_opener) as out:
    json.dump({'album':'family photo album backup','albumId':self.album_id(),'at':now(),'files':0,'bytes':0},out)
  # Keep the original database-disk guard separate from the wider warning.
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   for key,value in [('backup.home',home),('backup.shared',shared)]:
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',(key,json.dumps(value),now()))
   if self.read('backup.folder')!=str(path):
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',('backup.folder',json.dumps(str(path)),now()))
  return str(path)
 def shared_disk(self):
  home=self.read('backup.home')
  if home is not False:return True if home is True else None
  # Older versions only checked the database. Repeat the test on the next run.
  shared=self.read('backup.shared')
  # In a container two folders of one disk can look like two disks. Only "the same" is certain there.
  return None if self.container and not shared else shared
 def connected(self):
  """The backup's own folder, when the backup that was started there can be reached. Saving the folder made its mark;
  a run never makes one. A folder that was on another disk when it was saved and is on the album's disk now is the
  empty place a disconnected disk or network folder leaves behind."""
  folder=self.folder()
  if not folder:raise ValueError('No backup folder is set')
  base=Path(folder)
  if base.is_symlink() or (hasattr(base,'is_junction') and base.is_junction()):
   raise ValueError('Use a private backup folder without symbolic links')
  root=base/BACKUP_FOLDER
  disconnected='The backup folder is not connected. Connect the disk or the network folder. To start a new backup in this folder, save the folder again on the admin page'
  if root.is_symlink() or root.is_junction():raise ValueError('Use a private backup folder without symbolic links')
  if not (root/BACKUP_MARK).is_file():raise ValueError(disconnected)
  home,shared=self.disk_check(root)
  if home and self.read('backup.home') is not True:raise ValueError(disconnected)
  if shared!=self.read('backup.shared'):self.write('backup.shared',shared)
  self.check_owner(root/BACKUP_MARK)
  return root
 def advance(self):
  if self.activity:self.activity=(self.activity[0],time.monotonic())
 def stalled(self):
  current=self.activity
  return bool(current and time.monotonic()-current[1]>=BACKUP_SILENCE)
 def media_digests(self,root,plan,preserved_map=None):
  # Use only the selected snapshot. New files can arrive while these are read.
  entries=[]
  for source,dest,_,_,have,_ in plan:
   prefix=dest.relative_to(root).as_posix()
   if prefix=='site/assets':continue
   source=source.resolve()
   for f in have:
    if self.stop.is_set():raise ValueError('The backup was stopped')
    original=source/f;copy=dest/f
    if any(not p.is_file() or p.resolve()!=p for p in (original,copy)):
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    expected=file_sha256(original,self.advance)
    if file_sha256(copy,self.advance)!=expected:
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    entries.append(media_entry(prefix+'/'+f,expected))
   for f in (preserved_map or {}).get(dest,()):
    if self.stop.is_set():raise ValueError('The backup was stopped')
    copy=dest/f
    if not copy.is_file() or copy.resolve()!=copy:
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    entries.append(media_entry(prefix+'/'+f,file_sha256(copy,self.advance)))
  return media_list(entries)
 def folder_since(self):
  with contextlib.closing(self.store.connect()) as db:
   row=db.execute("SELECT updated_at FROM settings WHERE key='backup.folder'").fetchone()
  if not row or not row[0]:return None
  try:
   since=datetime.datetime.fromisoformat(row[0])
   return since.astimezone(datetime.timezone.utc) if since.tzinfo else None
  except ValueError:return None
 def drill_status(self,proof):
  # Read only a small local file beside the database, never on a backup share.
  # For managed layouts with a web-accessible database choose a private folder.
  try:
   directory=Path(os.environ.get('OURDAYS_DRILL_DIR') or Path(self.store.db).parent)
   if not directory.is_absolute() or directory.resolve().is_relative_to(Path(self.store.webroot).resolve()):return None
   report=directory/'.ourdays-drill.json'
   if report.is_symlink() or not report.is_file():return None
   with report.open('rb') as source:data=source.read(2049)
   if len(data)>2048:return None
   row=json.loads(data)
   allowed={'totalPhotos','totalEvents','stacks','answers','administrators','birthdays','visible photos','hidden photos'}
   if isinstance(row,dict) and row.get('mediaRequested') is True:row.pop('mediaRequested')
   if not isinstance(row,dict) or set(row)!={'at','proof','state','checks'}:return None
   if row['state'] not in ('passed','failed','unverified','incomplete'):return None
   checks=row['checks']
   if not isinstance(checks,list) or len(checks)>len(allowed) or any(c not in allowed for c in checks):return None
   if checks and (row['state']!='failed' or len(set(checks))!=len(checks)):return None
   at=datetime.datetime.fromisoformat(row['at'])
   if not at.tzinfo or not re.fullmatch('[a-f0-9]{64}',row['proof']):return None
   current=row['proof']==proof
   at_utc=at.astimezone(datetime.timezone.utc)
   since=self.folder_since()
   age=(datetime.datetime.now(datetime.timezone.utc)-at_utc).total_seconds()
   fresh=bool(proof) and row['state']=='passed' and (
    current or (-300<=age<=DRILL_VALID_DAYS*86400 and (since is None or at_utc>=since)))
   return {'at':at.isoformat(),'state':row['state'],'checks':checks,'current':current,'fresh':fresh}
  except (OSError,ValueError,TypeError,KeyError,RuntimeError):return None
 def first_videos(self,last):
  """{'count','bytes'} of the videos while no backup in this folder holds any: the first one can take hours and much space."""
  if (last or {}).get('videos') or (last or {}).get('videosMissing'):return None
  try:from . import videos
  except ImportError:import videos
  with contextlib.closing(self.store.connect()) as db:found=videos.backup_files(db)[2]
  return found if found['count'] else None
 def status(self):
  # Never stat the destination from a status request. A stalled network
  # mount can block that call just as long as it blocks the copy.
  folder=self.folder();current=self.activity;last=self.read('backup.last');first=self.first_videos(last) if folder else None
  stalled=self.stalled()
  proof=last.pop('drillProof',None) if last else None
  note=getattr(self.store,'recognition_block',None) or getattr(self.store,'recognition_note',None)
  return {**({'recovery':note} if note else {}),**({'firstVideos':first} if first else {}),'folder':folder,'drill':self.drill_status(proof if last and last.get('ok') and not stalled else None) if folder else None,
          'running':self.lock.locked(),'startedAt':current[0] if current else None,'stalled':stalled,
          'progress':self.progress,'last':last,'sameDisk':self.shared_disk() if folder else False,**({'container':True} if self.container else {}),'everyHours':BACKUP_EVERY//3600}
 # --- one run ------------------------------------------------------------------------------------------------
 def check_sources(self,root):
  # A disconnected mount can leave an empty directory or no directory at all.
  # Allow an unused folder on a new album. Never infer a purge from a lost drive.
  sources=self.sources()
  for name in ('uploads/images','uploads/originals','uploads/video','uploads/music','site/media','site/assets'):
   source=next((path for key,path,_ in sources if key==name),None)
   if (root/name).is_dir() and (source is None or not source.is_dir()):
    if any(tree(root/name,advance=self.advance)):raise ValueError(MISSING_SOURCE)
  return sources
 def copy_database(self,target):
  # SQLite locks belong on the same local disk as the active database. A network drive gets bytes only.
  parent=Path(self.store.db).resolve().parent
  if shutil.disk_usage(parent).free<Path(self.store.db).stat().st_size+50*1024*1024:
   raise ValueError('Free space on the album computer is too low to make a local database copy')
  with tempfile.TemporaryDirectory(dir=parent,prefix='.backup-') as local:
   snapshot=Path(local)/'snapshot.sqlite3';snapshot.touch(mode=0o600,exist_ok=False)
   def copied(status,remaining,total):
    if status in (sqlite3.SQLITE_OK,sqlite3.SQLITE_DONE):self.advance()
   with opened(self.store.db,timeout=30) as src,opened(snapshot) as dst:src.backup(dst,pages=512,progress=copied)
   required={'uploads/music':set(),'uploads/images':set(),'uploads/originals':set(),'uploads/video':set(),'site/media':set()};deleted=set();pending=0;self._videos=0;self._missing=None
   self._retained_tombstones={'uploads/images':set(),'uploads/originals':set()}
   with opened(snapshot) as copy:
    copy.execute('PRAGMA journal_mode=DELETE')
    owner=json.loads(copy.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()[0])
    if not owner or owner!=self.read('albumId'):raise ValueError('This backup cannot be linked to this album. Keep it and choose a new empty folder')
    # Only the copy is marked. Its first startup after recovery consumes
    # the marker atomically, even when restoring the same old backup again.
    copy.execute("INSERT OR REPLACE INTO settings VALUES('restore.pending','true',?)",(now(),))
    try:from . import import_codes
    except ImportError:import import_codes
    import_codes.forget_in(copy)
    self._music_removed=set();self._expired=set()
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_track'").fetchone():
     required['uploads/music']={ident+'.'+ext for ident,ext in copy.execute('SELECT id,format FROM music_track')}
     if required['uploads/music'] and not getattr(self.store,'uploads',None):raise ValueError(MISSING_SOURCE)
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_removed'").fetchone():
     self._music_removed={row[0] for row in copy.execute('SELECT file FROM music_removed')}
    legacy=0
    if hasattr(self.store,'uploads'):
     legacy=missing_originals(copy)
     # Raw staging never travels. Remove these receipts from the local snapshot
     # only, so the very same sender key can be received after recovery.
     unfinished=PENDING_UPLOADS
     copy.execute('DELETE FROM upload_hints WHERE file IN (SELECT id FROM upload_files WHERE '+unfinished+')')
     pending=copy.execute('DELETE FROM upload_files WHERE '+unfinished).rowcount
     try:from . import videos
     except ImportError:import videos
     videos.forget_unfinished(copy)
     files,gone,found=videos.backup_files(copy)
     self._expired=videos.removed_ids(copy);deleted|=gone|self._expired;self._videos=found['count']
     for name in files:required[name]|=files[name]
     uploads_obj=getattr(self.store,'uploads',None)
     img_root=(uploads_obj.root/'images') if uploads_obj else None
     orig_root=(uploads_obj.root/'originals') if uploads_obj else None
     for ident,state,ext,held in copy.execute("SELECT id,status,json_extract(payload,'$.original'),json_extract(payload,'$.held') FROM upload_files"):
      if state=='deleted':deleted.add(ident)
      elif state=='removed':
       imgs=[ident+'-'+size+'.jpg' for size in ('full','preview','thumb')]
       has_imgs=[bool(img_root and (img_root/f).is_file()) for f in imgs]
       has_orig=bool(ext and orig_root and (orig_root/f'{ident}.{ext}').is_file())
       if held is not None or not uploads_obj or any(has_imgs) or has_orig:
        if ext:required['uploads/originals'].add(ident+'.'+ext)
        required['uploads/images'].update(imgs)
       else:
        if ext:self._retained_tombstones['uploads/originals'].add(ident+'.'+ext)
        self._retained_tombstones['uploads/images'].update(imgs)
      elif state in ('published','ready','similar','document','dismissed') or (ext and state not in ('duplicate','error')):
       if ext:required['uploads/originals'].add(ident+'.'+ext)
       required['uploads/images'].update(ident+'-'+size+'.jpg' for size in ('full','preview','thumb'))
    if required['uploads/video']:
     try:from . import video_backup
     except ImportError:import video_backup
     self._missing=video_backup.choose(self,target.parent.parent,copy,snapshot.stat().st_size,required)
     if self._missing:self._videos-=self._missing['count']+self._missing['lost']
    if copy.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
     raise ValueError('The copy of the database did not pass its check; the backup was stopped')
    try:from .shared_edits import recovery_record
    except ImportError:from shared_edits import recovery_record
    try:
     recovery=recovery_record(self.store.webroot,copy,hasattr(self.store,'uploads'),required['site/media'])
    except (KeyError,TypeError,json.JSONDecodeError):raise ValueError(BAD_CATALOG) from None
    try:from . import processing_backup
    except ImportError:import processing_backup
    recovery['processing']=processing_backup.proof(copy)
   digest=file_sha256(snapshot,self.advance)
   part=target.with_name(target.name+'.part')
   recovery.update(albumId=owner,pendingUploads=pending,missingOriginals=legacy)
   if self._missing:recovery['missingVideos']=self._missing['count']+self._missing['lost']
   try:
    with snapshot.open('rb') as source,open(part,'xb',opener=backup_opener) as out:
     for block in iter(lambda:source.read(1024*1024),b''):
      out.write(block);self.advance()
     out.flush();os.fsync(out.fileno())
    if file_sha256(part,self.advance)!=digest:raise ValueError('The saved database differs from its local copy. Check the backup drive and try again')
   except Exception:
    part.unlink(missing_ok=True)
    raise
   return digest,recovery,required,deleted
 def run(self,removals=False):
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  return self._run(removals)
 def _run(self,removals):
  self.activity=(now(),time.monotonic())
  try:return self._locked_run(removals)
  finally:self.activity=None;self.progress=None;self.lock.release()
 def _locked_run(self,removals):
  """Stage the snapshot before replacing files. Approval covers pending removals only.
  Missing sources and required files always block the run."""
  last=self.read('backup.last') or {};videos_before=last.get('videos',0)
  previous=last.get('at') if last.get('ok') else last.get('lastSuccess')
  started=time.time();result={'at':self.activity[0],'ok':False,'files':0,'bytes':0,'copied':0,'removed':0,'heldRemovals':0,'databases':0,'error':''}
  staged=[];part=None;preserved_map={}
  self._retained_tombstones={'uploads/images':set(),'uploads/originals':set()}
  with self.defer_lock:self.copying_files=True
  try:
   root=self.connected();config=self.private_config()
   sources=self.check_sources(root)
   if config is None:raise ValueError('Cannot back up the private family settings. Check the configured file')
   # First take a local snapshot, without locking the live album during the media copy.
   # The photos are listed after it, so every photo the copied database knows is in the listing.
   self.advance();self.progress={'step':'database','done':0,'of':1};backup_directory(root/'database')
   if shutil.disk_usage(root).free<Path(self.store.db).stat().st_size+50*1024*1024:raise ValueError('Not enough free space in the backup folder for the album database')
   target=root/'database'/('edits-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
   digest,recovery,required,deleted=self.copy_database(target)
   part=target.with_name(target.name+'.part')
   result['pendingUploads']=recovery['pendingUploads']
   result['missingOriginals']=recovery['missingOriginals']
   copies=sorted([*(root/'database').glob('edits-*.sqlite3'),target])
   result['databases']=min(len(copies),BACKUP_DATABASES)
   self.advance();self.progress={'step':'compare','done':0,'of':0}
   missing_count=0
   plan=[]  # (source folder, backup folder, files to copy, files to remove, source listing, files in the backup before)
   for name,source,keep in sources:
    try:have=tree(source,keep,self.advance)
    except OSError:raise ValueError(MISSING_SOURCE) from None
    there=tree(root/name,advance=self.advance)
    if there and not source.is_dir():raise ValueError(MISSING_SOURCE)
    if name in required:
     missing_count+=len(required[name]-have.keys())
     if missing_count:continue
     # Only copy the snapshot's files. Later arrivals and half-built previews
     # belong to a future snapshot, never this one.
     if name.startswith('uploads/'):have={f:have[f] for f in required[name]}
    todo=[f for f,info in have.items() if not same_file(f,info,there.get(f))]
    if name=='site/assets':
     # Repair equal-size stale files even when filesystem timestamps are coarse.
     for url,expected in archive_digests(recovery['archive']).items():
      rel=url.removeprefix('/assets/')
      if rel not in have:raise ValueError(BAD_CATALOG)
      if rel in there and rel not in todo and file_sha256(catalog_file(root/'site',url))!=expected:todo.append(rel)
    preserved={f:there[f] for f in getattr(self,'_retained_tombstones',{}).get(name,()) if f in there}
    if preserved:preserved_map[root/name]=preserved
    extra=[f for f in there if f not in have and f not in preserved]
    unexplained=[f for f in extra if not name.startswith('uploads/') or f[:32] not in deleted]
    if name=='uploads/music':unexplained=[f for f in extra if f not in self._music_removed]
    if unexplained and not have:raise ValueError(MISSING_SOURCE)
    if unexplained and not removals:
     result['heldRemovals']+=len(unexplained)
     raise ValueError('An album file is missing. Check the source before backing up again')
    asked=[f for f in extra if not name.startswith('uploads/') or f[:32] not in self._expired]
    if len(asked)>max(20,len(there)//20) and not removals:
     result['heldRemovals']+=len(asked)
     raise ValueError('Check pending removals before completing the backup')
    plan.append((source,root/name,todo,extra,have,len(there)))
   if missing_count:
    raise ValueError(f'Missing source files · {missing_count}. Restore them from a backup or delete the affected photos on the admin page')
   need=sum(have[f][0] for _,_,todo,_,have,_ in plan for f in todo);free=shutil.disk_usage(root).free
   if free<need+50*1024*1024:raise ValueError(f'Not enough free space in the backup folder: {need/1e9:.1f} GB needed, {free/1e9:.1f} GB free')
   total=sum(len(todo) for _,_,todo,_,_,_ in plan);done=0;sent=0
   def block(length):
    nonlocal sent
    if self.stop.is_set():raise ValueError('The backup was stopped')
    sent+=length;self.advance();self.progress={'step':'photos','done':done,'of':total,'bytes':sent,'ofBytes':need}
   prepared=set()
   for source,dest,todo,extra,have,there in plan:
    for f in todo:
     if self.stop.is_set():raise ValueError('The backup was stopped')
     out=dest/f
     if out.parent not in prepared:
      # mkdir(parents=True) gives intermediate folders the default permissions.
      folder=root
      for piece in out.parent.relative_to(root).parts:
       folder=folder/piece
       if folder not in prepared:backup_directory(folder);prepared.add(folder)
     try:
      # Keep the source time for incremental comparison, never its access mode.
      info=(source/f).stat()
      with (source/f).open('rb') as src,tempfile.NamedTemporaryFile(dir=out.parent,suffix='.part',delete=False) as dst:
       tmp=Path(dst.name);staged.append((tmp,out))
       shutil.copyfileobj(Copying(src,block),dst,1024*1024)
      os.utime(tmp,ns=(info.st_atime_ns,info.st_mtime_ns))
     except FileNotFoundError:raise ValueError(MISSING_SOURCE) from None
     done+=1;result['copied']+=1;block(0)
   # Validate every source before installing any new file or removing any old one.
   # Ignore arrivals after the snapshot. A disappeared source aborts even a confirmed prune.
   for (name,source,keep),(_,dest,todo,extra,have,there) in zip(sources,plan):
    try:current=tree(source,keep,self.advance)
    except OSError:raise ValueError(MISSING_SOURCE) from None
    if (there and not source.is_dir()) or any(current.get(f)!=info for f,info in have.items()):
     raise ValueError(MISSING_SOURCE)
   if self.stop.is_set():raise ValueError('The backup was stopped')
   self.check_owner(root/BACKUP_MARK)
   check_archive_copy(self.store.webroot,root,recovery['archive'],{out:tmp for tmp,out in staged if out.suffix=='.json'})
   for tmp,out in staged:os.replace(tmp,out)
   staged.clear()
   for source,dest,todo,extra,have,there in plan:
    for f in extra:(dest/f).unlink(missing_ok=True);self.advance()
    result['removed']+=len(extra)
   self.advance();self.progress={'step':'check','done':0,'of':0}
   for _,dest,_,_,have,_ in plan:
    expected_dest={**have,**preserved_map.get(dest,{})}
    now_there=tree(dest,advance=self.advance)
    missing=[f for f in expected_dest if not same_file(f,expected_dest[f],now_there.get(f))]
    if now_there.keys()-expected_dest.keys():raise ValueError('Check pending removals before completing the backup')
    if missing:raise ValueError(f'After copying, {len(missing)} files in the backup differ from the album; the backup is not complete')
    result['files']+=len(expected_dest);result['bytes']+=sum(size for size,_ in expected_dest.values())
   if os.environ.get('OURDAYS_BACKUP_MEDIA_DIGESTS')=='1':
    if result['heldRemovals']:raise ValueError('Review pending removals before checking every photo')
    recovery['mediaSHA256']=self.media_digests(root,plan,preserved_map)
   backup_write(root/'README.txt',BACKUP_README.encode('utf-8'))
   record={'album':'family photo album backup','at':result['at'],'files':result['files'],'bytes':result['bytes'],'database':target.name,'databaseSHA256':digest}
   if config is not None:
    private=root/'private';backup_directory(private)
    backup_write(private/'family.json',config)
    record['familySHA256']=hashlib.sha256(config).hexdigest()
   self.check_owner(root/BACKUP_MARK)
   os.replace(part,target);part=None
   record.update(recovery)
   evidence=json.dumps(record).encode('utf-8')
   backup_write(root/BACKUP_MARK,evidence)
   for old in copies[:-BACKUP_DATABASES]:
    if old!=target:old.unlink()
   result['ok']=True;result['videos']=self._videos
   if self._missing:result['videosMissing']=self._missing
  except ValueError as e:result['error']=str(e)
  except sqlite3.Error:result['error']='The local database copy failed. Check free space and retry when the album is idle'
  except OSError:result['error']='The backup folder could not be read or written. Check that the disk or the network folder is connected'
  except Exception:result['error']='Backup stopped unexpectedly. Check the album computer and try again'
  finally:
   uploads=getattr(self.store,'uploads',None)
   with self.defer_lock:
    self.copying_files=False
    deferred=list(self.deferred_unlinks);self.deferred_unlinks.clear()
    music=list(self.deferred_music);self.deferred_music.clear()
   for path in music:
    with contextlib.suppress(OSError):path.unlink(missing_ok=True)
   if deferred and uploads and hasattr(uploads,'unlink_deleted_files'):
    uploads.unlink_deleted_files(deferred)
   if part is not None:
    with contextlib.suppress(OSError):part.unlink(missing_ok=True)
   for tmp,_ in staged:
    with contextlib.suppress(OSError):tmp.unlink(missing_ok=True)
  result['seconds']=round(time.time()-started)
  result['lastSuccess']=result['at'] if result['ok'] else previous
  result.setdefault('videos',videos_before)
  # Persist the proof with its result in one write. Never include it in a response.
  stored={**result,'drillProof':hashlib.sha256(evidence).hexdigest()} if result['ok'] else result
  self.write('backup.last',stored);return result
 # --- in the background ----------------------------------------------------------------------------------------
 def begin(self,removals=False):
  """Start a run and return at once; the admin page follows it through status()."""
  if not self.folder():raise ValueError('No backup folder is set')
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  try:threading.Thread(target=self._run,args=(removals,),daemon=True).start()
  except Exception:self.lock.release();raise
 def due(self,at=None):
  if not self.folder():return False
  last=self.read('backup.last')
  if not last:return True
  age=(at or time.time())-datetime.datetime.fromisoformat(last['at']).timestamp()
  return age>=(BACKUP_EVERY if last.get('ok') else BACKUP_RETRY)
 def watch(self):
  """Run in the album service: a backup a day, without anyone asking."""
  def loop():
   while not self.stop.wait(300):
    try:
     if self.due():self.run()
    except Exception:pass
  self.thread=threading.Thread(target=loop,daemon=True);self.thread.start()
