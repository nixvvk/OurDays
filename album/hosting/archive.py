"""The first archive as a whole: folding it into the database, and the record of what a backup holds."""
import contextlib,hashlib,json,re,tempfile
from pathlib import Path
from urllib.parse import unquote
if __package__:
 from .backup import BAD_CATALOG,catalog_file,selected_catalog
 from .database import now,opened
 from .store import Store,archive_key,archive_load
else:
 from backup import BAD_CATALOG,catalog_file,selected_catalog
 from database import now,opened
 from store import Store,archive_key,archive_load


def album_snapshot(webroot,db):
 """Everything the album serves from its events, as one text: used to prove that a change of storage changed nothing."""
 store=Store(webroot,db);ids,redirects=store.catalog();shown={'ids':sorted(ids),'redirects':redirects}
 try:
  try:from .uploads import UploadStore
  except ImportError:from uploads import UploadStore
 except ImportError:shown['events']=store.events()   # no image libraries here: the album without its uploads
 else:
  store.uploads=UploadStore(webroot,db,start_worker=False);store.uploads.edits_store=store
  shown['events']=store.uploads.events();shown['catalog']=store.uploads.catalog()
 return json.dumps(shown,sort_keys=True,ensure_ascii=False)

def archive_fold(webroot,db,apply=False,undo=False):
 """Fold the first archive (the album files a computer built once) into the album database, every ID kept, or take that
 back with undo. Nothing but the place the events are read from changes: before anything is written the album is
 computed both ways on a private copy of the database and must come out identical, and again after writing; a
 difference undoes the step. The album files and the photos stay where they are."""
 db=Path(db);store=Store(webroot,db)
 with contextlib.closing(store.connect()) as con:
  key=archive_key(webroot,con);folded=key.startswith('db:')
  match=re.search(r'data-album-url="([^"]+)"',(Path(webroot)/'index.html').read_text(encoding='utf-8'))
  try:manifest,events=archive_load(webroot,con,match[1]) if match else (None,None)
  except (OSError,ValueError,KeyError):manifest,events=None,None
 report={'folded':folded,'applied':False,'albumFiles':events is not None}
 if events is not None:
  photos=[p['id'] for e in events for p in e.get('photos',[])]
  report.update(events=len(events),photos=len(photos),redirects=len(manifest.get('eventRedirects',{})))
  if len({e['id'] for e in events})!=len(events) or len(set(photos))!=len(photos):raise ValueError('The album files hold the same event or photo twice')
 if undo and not folded:return {**report,'note':'The first archive is not folded into the database: nothing to undo'}
 if not undo and folded:
  with contextlib.closing(store.connect()) as con:same=events is None or archive_load(webroot,con,key)[1]==events
  return {**report,'sameAsFiles':same,'note':'The first archive is already folded into the database'}
 if events is None:raise ValueError('The album files of the first archive are not there' if undo else 'Album manifest missing')
 def write(con):
  if undo:con.execute('DELETE FROM archive_events');con.execute("DELETE FROM settings WHERE key IN ('archive.folded','archive.manifest')");return
  con.execute('DELETE FROM archive_events')
  con.executemany('INSERT INTO archive_events(id,position,payload) VALUES(?,?,?)',[(e['id'],n,json.dumps(e,ensure_ascii=False)) for n,e in enumerate(events)])
  for name,value in (('archive.manifest',{**manifest,'years':[]}),('archive.folded',{'at':now(),'from':key,'events':len(events),'photos':len(photos)})):
   con.execute('INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)',(name,json.dumps(value,ensure_ascii=False),now()))
 before=album_snapshot(webroot,db)
 with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:   # the trial: a private copy of the database
  trial=Path(folder)/'trial.sqlite3'
  with opened(db) as source,opened(trial) as target:source.backup(target)
  with opened(trial) as con:write(con)
  report['identical']=album_snapshot(webroot,trial)==before
 if not report['identical']:raise ValueError('The album would not come out the same: nothing was changed')
 if not apply:return report
 copy_to=db.with_name('edits-before-archive-fold.sqlite3')
 with opened(db) as source,opened(copy_to) as target:source.backup(target);target.execute('PRAGMA journal_mode=DELETE')
 with contextlib.closing(store.connect()) as con,con:
  write(con);con.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'archive-unfold' if undo else 'archive-fold','','','',''))
 if album_snapshot(webroot,db)!=before:   # must not happen after the trial; take it back rather than leave a doubt
  with opened(copy_to) as source,opened(db) as target:
   rows=list(source.execute('SELECT id,position,payload FROM archive_events'));kept=list(source.execute("SELECT key,value,updated_at FROM settings WHERE key IN ('archive.folded','archive.manifest')"))
   target.execute('DELETE FROM archive_events');target.execute("DELETE FROM settings WHERE key IN ('archive.folded','archive.manifest')")
   target.executemany('INSERT INTO archive_events VALUES(?,?,?)',rows);target.executemany('INSERT INTO settings VALUES(?,?,?)',kept)
  raise ValueError('The album did not come out the same after the change: it was taken back')
 return {**report,'applied':True,'folded':not undo,'databaseCopy':str(copy_to)}

BACKUP_VERSION=2

def backup_archive(web,db):
 """Read the exact bytes that supply the snapshot's events. Never infer a selector from a listing."""
 if db.execute("SELECT 1 FROM settings WHERE key='archive.folded'").fetchone():
  try:
   meta=json.loads(db.execute("SELECT value FROM settings WHERE key='archive.folded'").fetchone()[0])
   manifest,events=archive_load(web,db,'db:'+meta['at'])
   if not isinstance(manifest,dict) or meta['events']!=len(events) or meta['photos']!=sum(len(e['photos']) for e in events):
    raise ValueError
  except (TypeError,KeyError,ValueError):raise ValueError(BAD_CATALOG) from None
  return {'mode':'database'},events
 def read(url):
  path=catalog_file(web,url)
  try:
   data=path.read_bytes()
   return json.loads(data.decode('utf-8')),hashlib.sha256(data).hexdigest()
  except (OSError,ValueError):raise ValueError(BAD_CATALOG) from None
 url=selected_catalog(web);manifest,digest=read(url)
 if not isinstance(manifest,dict) or not isinstance(manifest.get('years'),list):raise ValueError(BAD_CATALOG)
 years={};events=[]
 for year in manifest['years']:
  if not isinstance(year,dict):raise ValueError(BAD_CATALOG)
  link=year.get('url');part,sha=read(link)
  if link in years or link==url or not isinstance(part,dict) or not isinstance(part.get('events'),list):
   raise ValueError(BAD_CATALOG)
  years[link]=sha;events.extend(part['events'])
 return {'mode':'files','path':url,'sha256':digest,'years':years},events

def id_digest(ids):
 return hashlib.sha256(json.dumps(sorted(ids),separators=(',',':')).encode('ascii')).hexdigest()

def recovery_record(web,db,uploads,media=None):
 """Project only membership from the local snapshot. No server, worker or network SQLite connection."""
 archive,events=backup_archive(web,db)
 if media is not None:
  for event in events:
   for photo in event.get('photos',[]):
    for field in ('src','preview','thumb'):
     url=photo.get(field,'')
     if url.startswith('/media/'):media.add(unquote(url[7:]))
 counts={label:db.execute('SELECT count(*) FROM '+table).fetchone()[0] for label,table in (
  ('stacks','photo_stacks'),('answers','person_choice'),('administrators','admins'),('birthdays','person_birthday'))}
 # Mirror UploadStore.events and Admin.hidden_ids. A merged event retains the
 # hidden lists from both sources. A saved edit can also hide a photo globally.
 if uploads:
  merged={e['id']:e for e in events}
  for raw, in db.execute('SELECT payload FROM upload_timeline'):
   e=json.loads(raw);base=merged.get(e['id'])
   if base is None:merged[e['id']]=e
   else:
    base['photos'].extend(e['photos'])
    base.setdefault('hiddenPhotos',[]).extend(e.get('hiddenPhotos',[]))
  try:from . import date_edits
  except ImportError:import date_edits
  date_edits.project(db,merged)
  events=list(merged.values())
 photos={};hidden_by={};deleted={};hidden={row[0] for row in db.execute('SELECT photo FROM admin_purged')}
 for e in events:
  key=e['id']
  photos.setdefault(key,[]).extend(p['id'] for p in e['photos'])
  hidden_by.setdefault(key,set()).update(e.get('hiddenPhotos',[]))
  deleted.setdefault(key,e.get('deleted',False))
 for key,data in db.execute('SELECT id,payload FROM edits'):
  if key not in photos:continue
  edit=json.loads(data)
  if 'hiddenPhotos' in edit:
   prior=hidden_by[key].intersection(photos[key]) if uploads else set()
   hidden_by[key]=prior.union(edit['hiddenPhotos'])
  deleted[key]=edit.get('deleted',deleted[key])
 if db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_hold'").fetchone():hidden.update(Store.active_holds(db))
 for ids in hidden_by.values():hidden.update(ids)
 visible=set();removed=set();counts.update(totalPhotos=0,totalEvents=0)
 for key,ids in photos.items():
  if deleted[key]:removed.update(ids);continue
  shown=[i for i in ids if i not in hidden]
  visible.update(shown);counts['totalPhotos']+=len(shown);counts['totalEvents']+=bool(shown)
 # A photo moved out of a deleted event can still be visible elsewhere.
 return {'version':BACKUP_VERSION,'archive':archive,'counts':counts,
         'visibleSHA256':id_digest(visible),'hiddenSHA256':id_digest(hidden|(removed-visible))}
