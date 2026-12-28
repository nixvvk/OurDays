"""SQLite WAL, indexes, and lock tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

class SqliteWalIndexesAndLocksTests(AdminBase):
 """Wave 2 regression suite: WAL + backup, deterministic closing, secondary indexes, lock order, atomic deletes, per-IP login."""
 uploads=HAVE_IMAGES

 def _make_upload_jpeg(self,seed,day='2020-05-04T12:00:00'):
  from PIL import Image,ImageDraw
  im=Image.new('RGB',(320,240),((seed*37)%255,(seed*73)%255,(seed*19)%255))
  draw=ImageDraw.Draw(im)
  for k in range(10):
   x=(k*29+seed*7)%260;y=(k*17+seed*11)%170
   draw.rectangle((x,y,x+40,y+40),fill=((seed*13+k*41)%255,(seed*29+k*23)%255,(seed*53+k*17)%255))
  exif=Image.Exif();exif[36867]=day[:10].replace('-')+'' if False else day[:10].replace('-',':')+' '+day[11:19]
  out=io.BytesIO();im.save(out,'JPEG',quality=90,exif=exif);return out.getvalue()

 def _publish_one(self,seed,day='2020-05-04T12:00:00',target='event'):
  u=self.server.uploads
  u.ocr_function=lambda p:{'suspected':False,'reason':''};u.available=True
  b=u.create({'title':'Day' if not target else '','place':'Sea','target':target,'kind':'day'})['id']
  raw=self._make_upload_jpeg(seed,day)
  fid=u.receive(b,f'c-{seed}-{time.time_ns()}',f'p-{seed}.jpg',io.BytesIO(raw),len(raw))['id']
  u.process_one();checked(u,b)
  res=u.publish(b,{'photos':[{'id':fid,'members':['ben'],'date':day,'differentPhoto':True,'notDocument':True}]})
  return res['eventId'],fid,'upload-'+fid,raw

 def test_wal_mode_pragmas_online_backup_legacy_removed_and_concurrent_delete(self):
  from contextlib import closing
  import os
  db_path=self.server.store.db
  with closing(self.server.store.connect()) as db:
   self.assertEqual(db.execute('PRAGMA journal_mode').fetchone()[0].lower(),'wal')
   self.assertEqual(db.execute('PRAGMA synchronous').fetchone()[0],1)
   self.assertEqual(db.execute('PRAGMA busy_timeout').fetchone()[0],15000)
  with opened(db_path,timeout=0.1) as fast:
   self.assertEqual(fast.execute('PRAGMA busy_timeout').fetchone()[0],100)
  with opened(':memory:') as mem:
   self.assertEqual(mem.execute('PRAGMA journal_mode').fetchone()[0].lower(),'memory')
  with opened(db_path.resolve().as_uri()+'?mode=ro',uri=True) as ro:
   self.assertEqual(ro.execute('SELECT count(*) FROM settings').fetchone()[0]>=0,True)
  if not HAVE_IMAGES:return
  import restore_check
  with closing(self.server.uploads.connect()) as ucon:
   self.assertEqual(ucon.execute('PRAGMA journal_mode').fetchone()[0].lower(),'wal')
   self.assertEqual(ucon.execute('PRAGMA synchronous').fetchone()[0],1)
   self.assertEqual(ucon.execute('PRAGMA busy_timeout').fetchone()[0],30000)
  _,fid1,pid1,_=self._publish_one(11,'2020-05-02T11:00:00')
  _,fid2,pid2,_=self._publish_one(12,'2020-05-02T12:00:00')
  drive=self.root.parent/('wal-backup-'+str(time.time_ns()));drive.mkdir()
  self.addCleanup(lambda: __import__('shutil').rmtree(drive,ignore_errors=True))
  keeper=self.server.backup
  keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  keeper.set_folder(str(drive))
  # Keep a live WAL connection open during online backup and verify clean DELETE-mode snapshot + restore_check.
  with closing(self.server.store.connect()) as live_reader:
   live_reader.execute('SELECT count(*) FROM edits').fetchone()
   res=keeper.run()
   self.assertTrue(res['ok'],res)
  backup_root=drive/'album-backup'
  rec=json.loads((backup_root/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  snap_file=backup_root/'database'/rec['database']
  self.assertFalse(Path(str(snap_file)+'-wal').exists())
  self.assertFalse(Path(str(snap_file)+'-shm').exists())
  with closing(sqlite3.connect(snap_file.resolve().as_uri()+'?mode=ro',uri=True)) as check_snap:
   self.assertEqual(check_snap.execute('PRAGMA journal_mode').fetchone()[0].lower(),'delete')
  scratch=drive/'scratch';scratch.mkdir()
  self.assertEqual(restore_check.rehearse(backup_root,scratch)['totalPhotos'],5)
  # Concurrent Admin.delete while Backup is copying files defers local unlink until Backup finishes.
  self.login()
  cur_rev=self.server.store.all().get('event',{}).get('revision',0)
  self.hide([pid2],revision=cur_rev)
  orig_copy_db=keeper.copy_database
  deleted_mid_backup=[]
  def hook_copy_db(target):
   out=orig_copy_db(target)
   code,ans=self.request('/api/admin/delete',{'photo':pid2,'confirm':pid2})
   deleted_mid_backup.append((code,ans,(self.server.uploads.root/'originals'/(fid2+'.jpg')).exists()))
   return out
  with patch.object(keeper,'copy_database',hook_copy_db):
   res4=keeper.run()
  self.assertTrue(res4['ok'],res4)
  self.assertEqual(deleted_mid_backup[0][0],200)
  self.assertTrue(deleted_mid_backup[0][2])  # still on disk while backup finished copying snapshot files
  self.assertFalse((self.server.uploads.root/'originals'/(fid2+'.jpg')).exists())  # unlinked as soon as backup finished
  res5=keeper.run()
  self.assertTrue(res5['ok'],res5)

 def test_secondary_indexes_present_without_schema_bump_or_proof_change(self):
  from contextlib import closing
  from hosting import shared_edits,processing_backup
  self.assertEqual(shared_edits.SCHEMA_VERSION,18)
  expected_store={'idx_admin_log_action_id','idx_photo_stacks_event','idx_photo_stacks_batch',
                  'idx_review_items_state_kind','idx_event_series_choices_event'}
  expected_uploads={'idx_upload_files_status','idx_upload_files_sha','idx_removed_photos_sha'}
  with closing(self.server.store.connect()) as db:
   indexes={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
   self.assertTrue(expected_store<=indexes,indexes)
   if HAVE_IMAGES:self.assertTrue(expected_uploads<=indexes,indexes)
   proof_with=processing_backup.proof(db)
  # Simulate an existing version-18 DB missing the 5 Store indexes: proof matches and Store recreates them.
  copy_db=self.root/'v17_no_idx.sqlite3'
  with opened(self.server.store.db) as src,opened(copy_db) as dst:src.backup(dst)
  with opened(copy_db) as db:
   for name in expected_store:db.execute(f'DROP INDEX IF EXISTS {name}')
   proof_without=processing_backup.proof(db)
  self.assertEqual(proof_with,proof_without)
  Store(self.root,copy_db)
  with opened(copy_db) as db:
   recreated={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
   self.assertTrue(expected_store<=recreated)
   self.assertEqual(processing_backup.proof(db),proof_with)

 def test_deterministic_connection_closing_and_batched_rebuild_index(self):
  from contextlib import closing
  import gc,os
  from hosting import people_input
  fd_dir=next((p for p in ('/dev/fd','/proc/self/fd') if os.path.isdir(p)),None)
  def open_fds():
   if not fd_dir:return 0
   try:return len(os.listdir(fd_dir))
   except OSError:return 0
  # Warm up once before disabling GC so one-time imports/caches settle.
  self.server.store.site_settings();self.server.store.events();self.server.admin.inbox()
  people_input.awaiting(self.server.admin)
  if HAVE_IMAGES:self.server.name_checks.info()
  was_enabled=gc.isenabled()
  gc.disable()
  try:
   baseline=open_fds()
   for n in range(40):
    self.server.store.site_settings()
    self.server.store.set_setting('site.festive',bool(n%2))
    self.server.store.events()
    self.server.store.purged()
    self.server.admin.accounts.all()
    self.server.admin.favourites.years()
    self.server.admin.inbox()
    people_input.awaiting(self.server.admin)
    if HAVE_IMAGES:
     self.server.uploads.list_batches()
     self.server.uploads.trip_review()
     self.server.name_checks.info()
   after=open_fds()
  finally:
   if was_enabled:gc.enable()
  if fd_dir:
   self.assertLessEqual(after-baseline,3,f'FD leak detected: baseline={baseline}, after={after}')
  # Verify Windows-safe immediate database file rename after closing standalone Store + UploadStore.
  sub=self.root/'move_check';sub.mkdir()
  (sub/'assets').mkdir();(sub/'media').mkdir()
  (sub/'index.html').write_text('<html data-album-url="/assets/m.json">',encoding='utf-8')
  (sub/'assets/m.json').write_text(json.dumps({'years':[]}),encoding='utf-8')
  standalone_db=sub/'standalone.sqlite3'
  st=Store(sub,standalone_db);st.set_setting('site.festive',True);st.site_settings()
  if HAVE_IMAGES:
   from hosting.uploads import UploadStore
   up=UploadStore(sub,standalone_db,lambda p:{'suspected':False,'reason':''},start_worker=False)
   up.list_batches();up.events();up.close()
  renamed=sub/'renamed.sqlite3'
  os.replace(standalone_db,renamed)
  self.assertTrue(renamed.is_file())
  os.replace(renamed,standalone_db)
  # Verify UploadStore.rebuild_index batches ~250 rows per transaction instead of 1 commit per photo.
  if HAVE_IMAGES:
   from hosting.uploads import UploadStore
   many=self.root/'batch_idx';(many/'assets').mkdir(parents=True);(many/'media').mkdir()
   (many/'media/sample.jpg').write_bytes(album_jpeg('a'))
   photos=[{'id':f'arch-{i}','src':'/media/sample.jpg','preview':'/media/sample.jpg','thumb':'/media/sample.jpg','date':'2020-05-01T10:00:00'} for i in range(260)]
   (many/'index.html').write_text('<html data-album-url="/assets/m.json">',encoding='utf-8')
   (many/'assets/m.json').write_text(json.dumps({'years':[{'year':'2020','url':'/assets/y.json'}]}),encoding='utf-8')
   (many/'assets/y.json').write_text(json.dumps({'events':[{'id':'ev','title':'Big','place':'Sea','start':'2020-05-01','end':'2020-05-01','cover':'arch-0','photos':photos}]}),encoding='utf-8')
   idx_db=many/'idx.sqlite3'
   up2=UploadStore(many,idx_db,lambda p:{'suspected':False,'reason':''},start_worker=False)
   try:
    up2.load_base()
    real_connect=up2.connect;connect_calls=[];caller=threading.current_thread()
    def counted_connect(*a,**kw):
     if threading.current_thread() is caller:connect_calls.append(1)
     return real_connect(*a,**kw)
    with patch.object(up2,'connect',counted_connect):
     up2.rebuild_index()
    # 1 initial SELECT + 2 batched writes (250 + 10) = 3 connections (far below 260!).
    self.assertLessEqual(len(connect_calls),6,len(connect_calls))
    with closing(up2.connect()) as con:
     self.assertEqual(con.execute('SELECT count(*) FROM photo_fingerprints').fetchone()[0],260)
   finally:up2.close()

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_concurrent_import_update_and_upload_store_no_lock_order_deadlock(self):
  import hashlib
  from concurrent.futures import ThreadPoolExecutor
  from hosting.uploads import clean_hints
  u=self.server.uploads
  u.ocr_function=lambda p:{'suspected':False,'reason':''};u.available=True
  # Verify _base_events() steady-state fast-path does NOT block when another thread holds uploads.lock!
  u._base_events()
  held_lock=threading.Event();release_lock=threading.Event()
  def hold_upload_lock():
   with u.lock:
    held_lock.set()
    release_lock.wait(5)
  holder=threading.Thread(target=hold_upload_lock,daemon=True);holder.start()
  try:
   self.assertTrue(held_lock.wait(2))
   with ThreadPoolExecutor(1) as pool:
    self.assertEqual(len(pool.submit(u._base_events).result(timeout=1.5)),1)
  finally:
   release_lock.set();holder.join(timeout=2)
  # Seed 8 imported published photos with hints for import_update.Checks.preview + change('apply').
  ib=u.create_import({'source':'apple-photos','library':'LIB-LOCK'})['id']
  raws=[]
  for n in range(8):
   raw=self._make_upload_jpeg(30+n,f'2020-05-0{(n%5)+1}T10:0{n}:00')
   raws.append((n,hashlib.sha256(raw).hexdigest(),raw))
   u.receive(ib,f'asset-{n}',f'p{n}.jpg',io.BytesIO(raw),len(raw),clean_hints(f'asset-{n}','2025-01-01T00:00:00Z'))
  for _ in range(12):u.process_one()
  checked(u,ib)
  self.server.admin.import_finish(ib,{'photos':[{'id':f'asset-{n}','members':['anna'],'pet':False} for n,_,_ in raws]})
  token=self.server.admin.accounts.login(PASSWORD)
  checks=self.server.name_checks
  errors=[]
  def run_import_updates():
   try:
    for n,sha,_ in raws:
     for attempt in range(20):
      info=checks.info(secure=True)
      body={'albumId':info['albumId'],'generation':info['generation'],'catalogRevision':info['catalogRevision'],
            'source':'apple-photos','library':'LIB-LOCK',
            'photos':[{'id':f'asset-{n}','rev':'2025-01-01T00:00:00Z','sha':sha,'members':['anna','ben']}]}
      try:
       prev=checks.preview(token,body)
       refs=[r['ref'] for r in prev['results'] if 'ref' in r]
       if not refs:break
       checks.change(token,'apply',{'albumId':info['albumId'],'generation':info['generation'],
                                    'operation':f'op-{n}','token':prev['token'],'refs':refs})
       break
      except FileExistsError:
       time.sleep(0.01)
   except Exception as exc:errors.append(exc)
  ev_a,fid_a,pid_a,_=self._publish_one(71,'2020-06-10T10:00:00',target='')
  def run_upload_moves():
   try:
    cur=ev_a
    for k in range(8):
     nxt=f'uploaded-event-week-move-{k}'
     u.move_photos(cur,nxt,[pid_a],title=f'Week {k}')
     cur=nxt
     u.events()
   except Exception as exc:errors.append(exc)
  with ThreadPoolExecutor(2) as pool:
   f1=pool.submit(run_import_updates)
   f2=pool.submit(run_upload_moves)
   f1.result(timeout=15)
   f2.result(timeout=15)
  self.assertEqual(errors,[])

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_atomic_delete_synchronous_full_fast_delete_many_and_absorb_rollback(self):
  from contextlib import closing
  from hosting.uploads import UploadStore
  self.login()
  u=self.server.uploads
  # 1. Delete path enforces PRAGMA synchronous=FULL (2) before committing and unlinking files.
  seen_sync=[]
  real_store_connect=self.server.store.connect
  class SyncSpyConn:
   def __init__(self,inner):self._inner=inner
   def __getattr__(self,k):return getattr(self._inner,k)
   def __enter__(self):
    seen_sync.append(self._inner.execute('PRAGMA synchronous').fetchone()[0])
    return self._inner.__enter__()
   def __exit__(self,*a):return self._inner.__exit__(*a)
  _,fid_sync,pid_sync,_=self._publish_one(81,'2020-05-04T14:00:00')
  rev0=self.server.store.all().get('event',{}).get('revision',0)
  self.hide([pid_sync],revision=rev0)
  with patch.object(self.server.store,'connect',lambda *a,**kw:SyncSpyConn(real_store_connect(*a,**kw))):
   self.server.admin.delete(pid_sync,pid_sync)
  self.assertIn(2,seen_sync,f'expected PRAGMA synchronous=FULL (2) on delete commit, got {seen_sync}')
  # 2. Crash-consistent Admin.delete: rollback on DB error keeps both DB state and files intact; startup sweep cleans leftovers.
  _,fid_del,pid_del,_=self._publish_one(82,'2020-05-04T15:00:00')
  rev=self.server.store.all().get('event',{}).get('revision',0)
  self.hide([pid_del],revision=rev)
  with opened(self.server.store.db) as db:
   db.execute("CREATE TRIGGER abort_remove BEFORE INSERT ON removed_photos BEGIN SELECT RAISE(ABORT,'boom'); END")
  with self.assertRaises(sqlite3.IntegrityError):
   self.server.admin.delete(pid_del,pid_del)
  with opened(self.server.store.db) as db:
   self.assertIsNone(db.execute('SELECT 1 FROM admin_purged WHERE photo=?',(pid_del,)).fetchone())
   self.assertEqual(db.execute('SELECT status FROM upload_files WHERE id=?',(fid_del,)).fetchone()[0],'published')
   db.execute('DROP TRIGGER abort_remove')
  self.assertTrue((u.root/'originals'/(fid_del+'.jpg')).is_file())
  ans=self.server.admin.delete(pid_del,pid_del)
  self.assertEqual((ans['ok'],ans['kind'],ans['filesKept']),(True,'upload',False))
  with closing(self.server.store.connect()) as db:
   self.assertIsNotNone(db.execute('SELECT 1 FROM admin_purged WHERE photo=?',(pid_del,)).fetchone())
   self.assertEqual(db.execute('SELECT status FROM upload_files WHERE id=?',(fid_del,)).fetchone()[0],'deleted')
   self.assertIsNotNone(db.execute('SELECT 1 FROM removed_photos WHERE id=?',(pid_del,)).fetchone())
  self.assertFalse((u.root/'originals'/(fid_del+'.jpg')).exists())
  # Simulate leftover files after a crash right after DB commit; UploadStore startup sweep removes them.
  leftover_img=u.root/'images'/f'{fid_del}-thumb.jpg';leftover_orig=u.root/'originals'/f'{fid_del}.jpg'
  leftover_img.write_bytes(b'leftover');leftover_orig.write_bytes(b'leftover')
  sweeper=UploadStore(self.root,self.server.store.db,u.ocr_function,start_worker=False)
  sweeper.close()
  self.assertFalse(leftover_img.exists())
  self.assertFalse(leftover_orig.exists())
  # 3. Atomic absorb_event rollback on edits revision conflict (both Python and HTTP 409).
  with closing(self.server.store.connect()) as db,db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES('st-abs','event','photo-a','photo-b','b','[\"photo-a\",\"photo-b\"]',0.1,'2026-01-01','photo-a')")
  cur_rev=self.server.store.all().get('event',{}).get('revision',0)
  with self.assertRaises(FileExistsError):
   u.absorb_event('event','uploaded-event-week-atomic',title='Atomic week',revision=cur_rev+99)
  with closing(self.server.store.connect()) as db:
   self.assertIsNone(db.execute("SELECT 1 FROM upload_events WHERE id='uploaded-event-week-atomic'").fetchone())
   self.assertEqual(db.execute("SELECT event FROM photo_stacks WHERE id='st-abs'").fetchone()[0],'event')
  self.assertFalse(self.server.store.all().get('event',{}).get('deleted',False))
  # Also verify HTTP 409 rollback when edits changes concurrently before absorb commits.
  with opened(self.server.store.db) as db:
   db.execute("CREATE TRIGGER conflict_absorb BEFORE INSERT ON edits WHEN NEW.id='event' AND json_extract(NEW.payload,'$.deleted')=1 BEGIN SELECT RAISE(ABORT,'conflict'); END")
  try:
   orig_all=self.server.store.all
   with patch.object(self.server.store,'all',lambda *a,**kw:{**orig_all(*a,**kw),'event':{'revision':cur_rev+50}}):
    code,body=self.request('/api/uploads/events/event/absorb',{'into':'uploaded-event-week-atomic','title':'Atomic week'})
   self.assertEqual(code,409,body)
   with closing(self.server.store.connect()) as db:
    self.assertIsNone(db.execute("SELECT 1 FROM upload_events WHERE id='uploaded-event-week-atomic'").fetchone())
  finally:
   with opened(self.server.store.db) as db:db.execute('DROP TRIGGER IF EXISTS conflict_absorb')
  # 4. Fast O(N) Admin.delete_many on 53 photos (50 uploaded + 3 archive) + 2 skipped stale IDs.
  b_many=u.create({'title':'Batch50','place':'Sea','target':'event','kind':'day'})['id']
  up_fids=[]
  for k in range(50):
   raw=self._make_upload_jpeg(100+k,f'2020-05-02T13:{k:02d}:00')
   up_fids.append(u.receive(b_many,f'm-{k}',f'm-{k}.jpg',io.BytesIO(raw),len(raw))['id'])
  for _ in range(55):u.process_one()
  checked(u,b_many)
  u.publish(b_many,{'photos':[{'id':f,'members':['ben'],'date':'2020-05-02T13:00:00','differentPhoto':True,'notDocument':True} for f in up_fids]})
  many_ids=['upload-'+f for f in up_fids]+['photo-a','photo-b','photo-c']
  rev=self.server.store.all().get('event',{}).get('revision',0)
  self.hide(many_ids,revision=rev)
  events_calls=[];caller=threading.current_thread()
  real_events=self.server.store.events
  def counted_events(*a,**kw):
   if threading.current_thread() is caller:events_calls.append(1)
   return real_events(*a,**kw)
  req_ids=many_ids+['stale-missing-1','stale-missing-2']
  with patch.object(self.server.store,'events',counted_events):
   out=self.server.admin.delete_many(req_ids,len(req_ids))
  self.assertEqual(out,{'ok':True,'deleted':53,'filesKept':3,'skipped':2})
  self.assertLessEqual(len(events_calls),2,f'delete_many called store.events() {len(events_calls)} times!')
  with closing(self.server.store.connect()) as db:
   self.assertGreaterEqual(db.execute('SELECT count(*) FROM admin_purged').fetchone()[0],55)
   self.assertEqual(db.execute("SELECT count(*) FROM admin_log WHERE action='delete'").fetchone()[0],55)
  self.assertTrue(all(not (u.root/'originals'/(f+'.jpg')).exists() for f in up_fids))

 def test_split_commit_reconciles_purged_and_forgotten_faces_on_startup(self):
  from contextlib import closing
  db_path=Path(self.server.store.db)
  gen_tok='a'*32
  legacy_idx=Path(str(db_path)+'.people.sqlite3')
  modern_idx=Path(str(db_path)+f'.people-v2-{gen_tok}.sqlite3')
  readings_db=Path(str(db_path)+'.readings-v2.sqlite3')
  links_db=Path(str(db_path)+'.readings-v2.links.sqlite3')
  for idx,modern in ((legacy_idx,False),(modern_idx,True)):
   with closing(sqlite3.connect(idx)) as c,c:
    c.executescript("""
     PRAGMA foreign_keys=ON;
     CREATE TABLE meta(kind TEXT,token TEXT);
     CREATE TABLE image(photo TEXT PRIMARY KEY,stamp TEXT);
     CREATE TABLE face(id INTEGER PRIMARY KEY,photo TEXT REFERENCES image(photo) ON DELETE CASCADE,x REAL,y REAL,w REAL,h REAL);
     CREATE TABLE edge(query INTEGER,ref INTEGER);
     CREATE TABLE hint(query INTEGER,ref INTEGER);
    """)
    if modern:
     c.executescript("""
      CREATE TABLE proposal(member TEXT,face INTEGER);
      CREATE TABLE summary(data TEXT);
      CREATE TABLE snapshot(version TEXT);
     """)
     c.execute("INSERT INTO meta VALUES('review-interface-2',?)",(gen_tok,))
     c.execute("INSERT INTO proposal VALUES('ben',20)")
     c.execute("""INSERT INTO summary VALUES('{"ben":{"auditKey":"r1"},"anna":{"auditKey":"r2"}}')""")
     c.execute("INSERT INTO snapshot VALUES('v1')")
    c.executemany('INSERT INTO image VALUES(?,?)',[('photo-a','s1'),('photo-b','s2'),('photo-c','s3')])
    c.executemany('INSERT INTO face VALUES(?,?,?,?,?,?)',[
     (10,'photo-a',10.,10.,40.,40.),
     (20,'photo-b',20.,20.,50.,50.),
     (21,'photo-b',120.,120.,50.,50.),
     (30,'photo-c',15.,15.,45.,45.)
    ])
    c.executemany('INSERT INTO edge VALUES(?,?)',[(10,30),(20,30),(21,30)])
    c.executemany('INSERT INTO hint VALUES(?,?)',[(20,30),(30,21)])
  with closing(sqlite3.connect(readings_db)) as c,c:
   c.execute('CREATE TABLE readings(photo TEXT PRIMARY KEY,stamp TEXT,model TEXT,faces TEXT,width INTEGER,height INTEGER)')
   c.executemany('INSERT INTO readings VALUES(?,?,?,?,?,?)',[
    ('photo-a','s1','m1','[{"x":30,"y":30,"width":40,"height":40}]',200,200),
    ('photo-b','s2','m1','[{"x":45,"y":45,"width":50,"height":50},{"x":145,"y":145,"width":50,"height":50}]',300,300),
    ('photo-c','s3','m1','[{"x":37.5,"y":37.5,"width":45,"height":45}]',200,200)
   ])
  with closing(sqlite3.connect(links_db)) as c,c:
   c.execute('CREATE TABLE ranking(member TEXT,query INTEGER,revision INTEGER,score REAL,examples TEXT)')
   c.execute("INSERT INTO ranking VALUES('ben',20,1,0.9,'[]')")
  # Simulate a split WAL commit: album.sqlite3 committed admin_purged('photo-a') and forget('ben', face 20 on photo-b),
  # while power loss prevented the attached people/readings/links databases from committing their deletions.
  box_20=[45.0,45.0,50.0,50.0]
  with closing(self.server.store.connect()) as db,db:
   db.execute("UPDATE people_generation SET active=?,previous='',ready=revision",(gen_tok,))
   db.execute("INSERT OR REPLACE INTO admin_purged VALUES('photo-a','event','album','2026-05-01T00:00:00Z')")
   db.execute("INSERT OR REPLACE INTO person_forgotten VALUES(20,'photo-b',?)",(json.dumps(box_20),))
   db.execute("INSERT OR REPLACE INTO forget_history VALUES('tok-ben','ben',1.0,?)",(json.dumps([[20,'photo-b',box_20]]),))
  # Restarting Admin (and people_live.configured) reconciles every attached database idempotently.
  from hosting.shared_edits import Admin
  fresh_store=Store(self.root,db_path)
  fresh_admin=Admin(fresh_store,self.password_file)
  from hosting import people_live
  people_live.configured(fresh_admin)
  for idx,modern in ((legacy_idx,False),(modern_idx,True)):
   with closing(sqlite3.connect(idx)) as c:
    c.execute('PRAGMA foreign_keys=ON')
    self.assertEqual([r[0] for r in c.execute('SELECT photo FROM image ORDER BY photo')],['photo-b','photo-c'])
    self.assertEqual([r[0] for r in c.execute('SELECT id FROM face ORDER BY id')],[21,30])
    self.assertEqual(c.execute('SELECT count(*) FROM edge WHERE query IN (10,20) OR ref IN (10,20)').fetchone()[0],0)
    self.assertEqual(c.execute('SELECT count(*) FROM hint WHERE query IN (10,20) OR ref IN (10,20)').fetchone()[0],0)
    if modern:
     self.assertEqual(c.execute("SELECT count(*) FROM proposal WHERE member='ben'").fetchone()[0],0)
     self.assertNotIn('ben',json.loads(c.execute('SELECT data FROM summary').fetchone()[0]))
     self.assertIn('anna',json.loads(c.execute('SELECT data FROM summary').fetchone()[0]))
     self.assertEqual(c.execute('SELECT version FROM snapshot').fetchone()[0],'')
  with closing(sqlite3.connect(readings_db)) as c:
   rows=dict(c.execute('SELECT photo,faces FROM readings'))
   self.assertNotIn('photo-a',rows)
   self.assertEqual(len(json.loads(rows['photo-b'])),1)
   self.assertEqual(json.loads(rows['photo-b'])[0]['x'],145)
   self.assertEqual(len(json.loads(rows['photo-c'])),1)
  with closing(sqlite3.connect(links_db)) as c:
   self.assertEqual(c.execute('SELECT count(*) FROM ranking').fetchone()[0],0)

 def test_restart_mid_face_rebuild_preserves_readings_after_clear(self):
  from contextlib import closing
  from hosting import people_live
  from hosting.shared_edits import Admin
  db_path=self.root/'edits.sqlite3'
  gen_tok='b'*32
  modern_idx=Path(str(db_path)+f'.people-v2-{gen_tok}.sqlite3')
  readings_db=Path(str(db_path)+'.readings-v2.sqlite3')
  links_db=Path(str(db_path)+'.readings-v2.links.sqlite3')
  with closing(sqlite3.connect(modern_idx)) as c,c:
   c.executescript("""
    CREATE TABLE meta(kind TEXT,token TEXT);
    CREATE TABLE image(photo TEXT PRIMARY KEY,stamp TEXT);
    CREATE TABLE face(id INTEGER PRIMARY KEY,photo TEXT,x REAL,y REAL,w REAL,h REAL);
    CREATE TABLE summary(data TEXT);
    CREATE TABLE snapshot(version TEXT);
    INSERT INTO image VALUES('photo-a','s1');
    INSERT INTO face VALUES(1,'photo-a',10,10,40,40);
    INSERT INTO summary VALUES('{"ben":{"auditKey":"r1"}}');
    INSERT INTO snapshot VALUES('v1');
   """)
  with closing(sqlite3.connect(readings_db)) as c,c:
   c.execute('CREATE TABLE readings(photo TEXT PRIMARY KEY,stamp TEXT,model TEXT,faces TEXT,width INTEGER,height INTEGER)')
   c.execute("INSERT INTO readings VALUES('photo-a','s1','m1','[]',200,200)")
  with closing(sqlite3.connect(links_db)) as c,c:
   c.execute('CREATE TABLE ranking(member TEXT,query INTEGER,revision INTEGER,score REAL,examples TEXT)')
   c.execute("INSERT INTO ranking VALUES('ben',1,1,0.9,'[]')")
  # 1. Split commit during forget_history.clear: recognition.cleared matches people_generation.revision.
  with closing(self.server.store.connect()) as db,db:
   db.execute("UPDATE people_generation SET revision=5,ready=-1,active=?",(gen_tok,))
   db.execute("INSERT OR REPLACE INTO settings VALUES('recognition.cleared','5','2026-05-01T00:00:00Z')")
  fresh_store=Store(self.root,db_path)
  fresh_admin=Admin(fresh_store,self.password_file)
  people_live.configured(fresh_admin)
  with closing(sqlite3.connect(modern_idx)) as c:
   self.assertEqual(c.execute('SELECT count(*) FROM image').fetchone()[0],0)
  with closing(sqlite3.connect(readings_db)) as c:
   self.assertEqual(c.execute('SELECT count(*) FROM readings').fetchone()[0],0)
  with closing(fresh_store.connect()) as db:
   self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='recognition.cleared'").fetchone())
  # 2. Now simulate a half-done face rebuild while ready=-1 and all person_* tables are still empty:
  # restarting mid-rebuild must preserve the half-built readings and generation index!
  with closing(sqlite3.connect(readings_db)) as c,c:
   c.executemany('INSERT INTO readings VALUES(?,?,?,?,?,?)',[
    ('photo-a','s1','m1','[{"x":30,"y":30,"width":40,"height":40}]',200,200),
    ('photo-b','s2','m1','[{"x":45,"y":45,"width":50,"height":50}]',300,300),
   ])
  with closing(sqlite3.connect(modern_idx)) as c,c:
   c.execute("INSERT INTO image VALUES('photo-a','s1')")
   c.execute("INSERT INTO face VALUES(11,'photo-a',10,10,40,40)")
  restarted_store=Store(self.root,db_path)
  restarted_admin=Admin(restarted_store,self.password_file)
  people_live.configured(restarted_admin)
  with closing(sqlite3.connect(readings_db)) as c:
   self.assertEqual(c.execute('SELECT count(*) FROM readings').fetchone()[0],2)
  with closing(sqlite3.connect(modern_idx)) as c:
   self.assertEqual(c.execute('SELECT count(*) FROM face').fetchone()[0],1)

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_unrelated_commits_do_not_cause_false_409_and_pet_only_resume_cleared(self):
  import hashlib
  from contextlib import closing
  from hosting import screening
  from hosting.uploads import clean_hints
  u=self.server.uploads
  u.ocr_function=lambda p:{'suspected':False,'reason':''};u.available=True
  # Unrelated SQLite commits (e.g. processing_job heartbeats / admin_log) firing during events() or prepare_page()
  # must never cause false 409 failures in move_photos, merge_event, or import_update.Checks.change('apply').
  ib0=u.create_import({'source':'apple-photos','library':'LIB-NO409'})['id']
  raw0=self._make_upload_jpeg(91,'2020-05-07T10:00:00')
  sha0=hashlib.sha256(raw0).hexdigest()
  u.receive(ib0,'asset-no409','n0.jpg',io.BytesIO(raw0),len(raw0),clean_hints('asset-no409','2025-01-01T00:00:00Z'))
  u.process_one();checked(u,ib0)
  self.server.admin.import_finish(ib0,{'photos':[{'id':'asset-no409','members':['anna'],'pet':False}]})
  token=self.server.admin.accounts.login(PASSWORD)
  checks=self.server.name_checks
  info=checks.info(secure=True)
  prev=checks.preview(token,{'albumId':info['albumId'],'generation':info['generation'],'catalogRevision':info['catalogRevision'],
                             'source':'apple-photos','library':'LIB-NO409',
                             'photos':[{'id':'asset-no409','rev':'2025-01-01T00:00:00Z','sha':sha0,'members':['anna','ben']}]})
  refs=[r['ref'] for r in prev['results'] if 'ref' in r]
  self.assertEqual(len(refs),1)
  # Fire 6 unrelated commits on another connection right before apply: catalogRevision is unchanged, so apply succeeds!
  for k in range(6):
   with closing(self.server.store.connect()) as other,other:
    other.execute('INSERT INTO photo_quality VALUES(?,?)',(f'noise-{k}',float(k)))
  applied=checks.change(token,'apply',{'albumId':info['albumId'],'generation':info['generation'],
                                       'operation':'op-no409','token':prev['token'],'refs':refs})
  self.assertEqual((applied['photos'],applied['names']),(1,1))
  # Pet-only cleared photo (pet=True, members=[]) is placed by resume_cleared and undoable via held/undo.
  worker=u.processing_handlers['nudity']
  scores=dict.fromkeys(screening.FIELDS,0.);scores.update(FEMALE_BREAST_EXPOSED=.1,context=.1)
  class PetReader:
   values=scores
   def check(self,path):return screening.admission(self.values.copy())
   def close(self):pass
  u.screening=PetReader()
  ib=u.create_import({'source':'apple-photos','library':'LIB-PET'})['id']
  raw=self._make_upload_jpeg(95,'2020-05-06T09:30:00')
  with patch.object(worker,'admit',return_value=('hold','clear')):
   pet_fid=u.receive(ib,'pet-1','dog.jpg',io.BytesIO(raw),len(raw))['id']
   u.process_one();checked(u,ib)
  self.assertEqual(u.import_finish(ib,{'photos':[{'id':'pet-1','members':[],'pet':True}]})['waiting'],1)
  self.login()
  state=self.request('/api/admin/held?category=recheck')[1]
  self.assertEqual(state['recheck']['recheck'],1)
  part,=state['resumeParts']
  self.assertEqual(part['photos'],[pet_fid])
  code,res=self.request('/api/admin/held/resume-cleared',dict(part,confirmed=True))
  self.assertEqual((code,res),(200,{'resumed':1,'added':1}))
  placed=[p for e in u.events() for p in e['photos'] if p['id']=='upload-'+pet_fid]
  self.assertEqual(len(placed),1)
  self.assertEqual((placed[0].get('pet'),placed[0].get('people')),(True,[]))
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':part['batch']})[0],200)
  with closing(u.connect()) as con:
   st,priv=con.execute("SELECT status,json_extract(payload,'$.privacy') FROM upload_files WHERE id=?",(pet_fid,)).fetchone()
  self.assertEqual((st,priv),('similar','hold'))

if __name__=='__main__':unittest.main()
