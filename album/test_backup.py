"""The backup: what a copy holds, when it stops, what it never removes, and the backup part of the admin page."""
import datetime,io,json,os,shutil,sqlite3,tempfile,threading,time,urllib.request
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import serve,opened
from test_admin_base import BackupBase,album_jpeg,checked

class BackupTests(BackupBase):
 def test_ready_is_private_ordered_and_does_not_probe_the_backup_drive(self):
  path='/api/admin/ready'
  self.assertEqual(self.request(path)[0],401)
  self.login()
  def points():
   code,body=self.request(path);self.assertEqual(code,200,body)
   self.assertEqual(set(body),{'points'})
   self.assertEqual([r['id'] for r in body['points']],'signIn secure space backupDisk restoreCheck waiting originals documents privacy faces videos'.split())
   for r in body['points']:
    self.assertLessEqual(set(r),{'id','state'}|({'count'} if r['id'] in ('originals','waiting') else {'at'} if r['id']=='restoreCheck' else {'reason','paleHdr'} if r['id']=='videos' else {'free','photos','videos','music'} if r['id']=='space' else set()))
   self.assertNotIn(str(self.root),str(body))
   return {r['id']:r for r in body['points']}
  u=self.server.uploads
  u.document_check=False
  rows=points()
  self.assertEqual(rows['signIn']['state'],'done')
  self.assertEqual(rows['secure']['state'],'needs')
  self.assertEqual(rows['backupDisk']['state'],'off')
  self.assertEqual(rows['restoreCheck']['state'],'off')
  self.assertEqual(rows['privacy']['state'],'off')
  self.assertEqual(rows['documents']['state'],'off')
  self.assertFalse(self.request('/api/uploads/status')[1]['documentCheck'])
  u.document_check=True;u.ocr_function=None;u.available=False
  self.assertFalse(self.request('/api/uploads/status')[1]['documentCheck'])
  self.assertEqual(points()['documents']['state'],'needs')
  u.available=True
  self.assertTrue(self.request('/api/uploads/status')[1]['documentCheck'])
  self.keeper.set_folder(str(self.folder))
  self.keeper.write('backup.last',{'ok':True,'drillProof':'a'*64})
  report={'at':'2026-03-20T14:00:00+00:00','state':'passed','current':True}
  with patch.object(self.keeper,'disk_check',side_effect=AssertionError),patch.object(self.keeper,'connected',side_effect=AssertionError),patch.object(self.keeper,'drill_status',return_value=report):
   rows=points()
   self.assertEqual(rows['documents']['state'],'done')
   self.assertEqual(rows['backupDisk']['state'],'needs')
   self.assertEqual(rows['restoreCheck'],{'id':'restoreCheck','state':'done','at':report['at']})
   self.keeper.write('backup.home',False);self.keeper.write('backup.shared',False)
   report['current']=False
   rows=points()
   self.assertEqual(rows['backupDisk']['state'],'done')
   self.assertEqual(rows['restoreCheck']['state'],'needs')
   # Server decides `fresh` once: stays done while fresh, needs attention on failed backup or stale/failed check.
   now_utc=datetime.datetime.now(datetime.timezone.utc)
   recent_at=(now_utc-datetime.timedelta(days=10)).isoformat(timespec='seconds')
   old_at=(now_utc-datetime.timedelta(days=91)).isoformat(timespec='seconds')
   report.update(at=recent_at,state='passed',current=False,fresh=True)
   self.assertEqual(points()['restoreCheck'],{'id':'restoreCheck','state':'done','at':recent_at})
   # A failed or missing newest backup shows as needing attention at once.
   self.keeper.write('backup.last',{'ok':False,'error':'disk full'})
   self.assertEqual(points()['restoreCheck']['state'],'needs')
   self.keeper.write('backup.last',{'ok':True,'drillProof':'b'*64})
   report.update(at=old_at,state='passed',current=False,fresh=False)
   self.assertEqual(points()['restoreCheck'],{'id':'restoreCheck','state':'needs','at':old_at})
   report.update(at=recent_at,state='failed',current=False,fresh=False)
   self.assertEqual(points()['restoreCheck']['state'],'needs')
  from hosting.uploads import PrivacyGate
  u.screening=PrivacyGate(self.root/'disabled')
  u.document_failed=True
  self.assertFalse(self.request('/api/uploads/status')[1]['documentCheck'])
  rows=points()
  self.assertEqual([rows[k]['state'] for k in ('documents','privacy')],['needs','needs'])
  base=u.screening.root;(base/'venv/bin').mkdir(parents=True)
  (base/'venv/bin/python').touch();(base/'privacy_worker.py').touch();(base/'clip').mkdir()
  self.assertEqual(points()['privacy']['state'],'unknown')
  u.privacy_ok=True;self.assertEqual(points()['privacy']['state'],'done')
  u.privacy_ok=False;self.assertEqual(points()['privacy']['state'],'needs')
  with patch('shutil.disk_usage',side_effect=OSError):
   self.assertEqual(points()['space']['state'],'unknown')
  with patch('shutil.disk_usage') as disk:
   disk.return_value.free=8192;disk.return_value.total=10**12
   self.assertEqual(points()['space']['state'],'needs')

 def test_ready_counts_live_gaps_without_exposing_metadata(self):
  self.login()
  _,photo=self.new_event(22)
  u=self.server.uploads
  with u.connect() as con:
   con.execute("UPDATE upload_files SET payload=json_remove(payload,'$.original') WHERE id=?",(photo.removeprefix('upload-'),))
   con.execute("INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)",('sample','batch','key','file.jpg','sha','error',json.dumps({'retryStorage':True})))
  rows={r['id']:r for r in self.request('/api/admin/ready')[1]['points']}
  for key in ('waiting','originals'):self.assertEqual(rows[key],{'id':key,'state':'needs','count':1})
  self.assertNotIn('file.jpg',json.dumps(rows))
  self.assertNotIn('archive',rows)
  u.index_skipped=2
  points=self.request('/api/admin/ready')[1]['points']
  self.assertEqual(points[[p['id'] for p in points].index('originals')+1],{'id':'archive','state':'needs','count':2})
  u.index_held=True
  self.assertIn({'id':'archive','state':'needs','count':2,'waiting':True},self.request('/api/admin/ready')[1]['points'])

 def test_date_correction_moves_a_stack_and_restores_the_original_event(self):
  import restore_check
  api='/api/admin/dates';admin=self.server.admin
  for path in ('','/preview','/apply','/undo'):
   self.assertEqual(self.request(api+path,{} if path else None)[0],401)
  self.login()
  for invalid in ('1975-02-29','1975-06',1975,'0000',None):
   self.assertEqual(self.request(api+'/preview',{'event':'event','date':invalid})[0],400)
  with self.server.store.connect() as db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('stack','event','photo-a','photo-b','step')")
  admin.favourite({'photo':'photo-a','on':True})
  self.hide(['photo-c'])
  original=self.server.store.events()
  data={'event':'event','photos':['photo-a'],'date':'1975'}
  # A marked stack may include a frame with a date even if the selected
  # frame has none. Browsing by event is required for that correction.
  mixed=json.loads(json.dumps(original))
  source=next(e for e in mixed if e['id']=='event')
  next(p for p in source['photos'] if p['id']=='photo-a')['date']=''
  with patch.object(self.server.store,'events',return_value=mixed):
   self.assertEqual(self.request(api+'/preview',dict(data,onlyUndated=True))[0],409)
  code,preview=self.request(api+'/preview',data);self.assertEqual(code,200,preview)
  self.assertEqual((preview['count'],preview['extra'],preview['year']),(2,1,'1975'))
  self.assertEqual(self.server.store.events(),original)
  dest=preview['event']
  self.assertEqual(self.request(api+'/apply',data)[0],409)
  data.update(ticket=preview['ticket'])
  code,applied=self.request(api+'/apply',data);self.assertEqual(code,200,applied)
  self.assertIn(self.request(api+'/apply',data)[0],(404,409))
  e=self.request('/api/library/year/1975')[1]['events'][0]
  self.assertEqual((e['id'],e['start'],e['end'],e['datePrecision']),(dest,'1975','1975','year'))
  self.assertEqual(e['stacks'][0]['photos'],['photo-a','photo-b'])
  self.assertEqual(admin.favourites()['photo-a'],'1975')
  self.assertEqual(admin.hidden_ids(),{'photo-c'})
  self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  scratch=self.folder/'scratch';scratch.mkdir()
  restore_check.rehearse(self.copy(),scratch)
  self.assertEqual(self.request(api)[1],{'undo':applied['undo']})
  self.assertEqual(self.request(api+'/undo',{'undo':'wrong'})[0],409)
  self.assertEqual(self.request(api+'/undo',{'undo':applied['undo']})[0],200)
  self.assertEqual(self.server.store.events(),original)
  self.assertEqual(admin.favourites()['photo-a'],'2020')
  with opened(self.server.store.db) as db:self.assertIn('stack',admin.active_stacks(db)['event'])
 def test_date_apply_checks_affected_rows_while_index_writes(self):
  from hosting import date_edits
  self.login();api='/api/admin/dates';body={'event':'event','date':'1978'}
  def apply(query):
   ticket=self.request(api+'/preview',body)[1]['ticket']
   original=date_edits.plan
   def concurrent(*args):
    result=original(*args)
    with opened(self.server.store.db) as db:db.execute(query)
    return result
   with patch.object(date_edits,'plan',side_effect=concurrent):
    return self.request(api+'/apply',dict(body,ticket=ticket))[0]
  self.assertEqual(apply("INSERT OR REPLACE INTO photo_quality VALUES('photo-c',0.5)"),200)
  self.assertEqual(apply("INSERT OR REPLACE INTO edits VALUES('event','{}',1,'later')"),409)
 def test_correct_hidden_photo_and_entire_event(self):
  self.login();admin=self.server.admin;api='/api/admin/dates'
  self.hide(['photo-a']);original=self.server.store.events()
  def change(**data):
   p=self.request(api+'/preview',data)[1]
   code,result=self.request(api+'/apply',dict(data,ticket=p['ticket']))
   self.assertEqual(code,200,result);return result
  move=change(event='event',photos=['photo-a','photo-b'],date='')
  self.assertEqual(set(admin.hidden_ids()),{'photo-a'})
  self.assertEqual(admin.entries()['photo-a'][0]['id'],move['event'])
  self.assertEqual(self.request('/api/library/year/unknown')[1]['events'][0]['photos'][0]['date'],'')
  self.assertEqual(self.request(api+'/undo',{'undo':move['undo']})[0],200)
  self.assertEqual(self.server.store.events(),original)
  day=change(event='event',date='1992-02-29')
  self.assertEqual(day['count'],3)
  self.assertEqual(admin.album_index()['photo-b'][0]['start'],'1992-02-29')
  self.assertNotIn('datePrecision',admin.album_index()['photo-b'][1])
  self.assertEqual(self.request(api+'/undo',{'undo':day['undo']})[0],200)
  self.assertEqual(self.server.store.events(),original)
 def test_import_identity_across_real_backup_restart_and_new_album(self):
  import shutil,restore_check
  def scope(info):return info['albumId'],info['generation']
  info=self.request('/api/import/info')[1]
  first=scope(info)
  self.assertNotIn('update',info)  # plain HTTP
  self.assertEqual(scope(self.server.name_checks.info()),first)
  self.assertLess(first[1],2**53)
  self.keeper.set_folder(str(self.folder))
  import os
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):
   self.assertTrue(self.keeper.run()['ok'])
  scratch=self.folder/'scratch';scratch.mkdir()
  record=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  original=self.copy()/'database'/record['database']
  restore_check.rehearse(self.copy(),scratch,verify_media=True)
  self.assertEqual(scope(self.request('/api/import/info')[1]),first)
  self.assertEqual(record['albumId'],first[0])
  def start(db):
   server=serve(self.root,db,0,uploads=True,bind='127.0.0.1')
   try:return scope(server.name_checks.info())
   finally:server.uploads.close();server.server_close()
  db=scratch/'recovered.sqlite3'
  shutil.copyfile(original,db)
  second=start(db)
  self.assertEqual(second[0],first[0]);self.assertGreater(second[1],first[1])
  self.assertEqual(start(db),second) # restart at a different address
  replacement=start(scratch/'new.sqlite3')
  self.assertNotEqual(second[0],replacement[0])
  third=scratch/'earlier.sqlite3'
  shutil.copyfile(original,third)
  self.assertGreater(start(third)[1],second[1])
 def test_backup_during_checks_allows_resend_without_duplicate_receipts(self):
  import shutil,restore_check
  from hosting.uploads import UploadStore,clean_hints
  u=self.server.uploads
  self.keeper.set_folder(str(self.folder))
  self.new_event(22)
  entered=threading.Event();resume=threading.Event()
  def check(path):
   entered.set();resume.wait(30);return {'suspected':False,'reason':''}
  u.ocr_function=check;u.available=True
  batch=u.create_import({'source':'test','library':'drawings'})['id']
  def send(store,name):
   data=album_jpeg(name)
   store.receive(batch,name,'drawing.jpg',io.BytesIO(data),len(data),clean_hints(name,'2025-01-03T00:00:00Z'))
  try:
   send(u,'x');self.assertTrue(entered.wait(8));send(u,'y')
   result=self.keeper.run();self.assertTrue(result['ok'],result['error'])
   self.assertEqual([x['status'] for x in u.batch(batch)['files']],['processing','queued'])
  finally:resume.set()
  scratch=self.folder/'scratch';scratch.mkdir()
  self.assertEqual(restore_check.rehearse(self.copy(),scratch)['totalPhotos'],4)
  record=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  self.assertEqual((record['pendingUploads'],result['pendingUploads']),(2,2))
  self.assertEqual(len(self.files('uploads/images')),3)
  db=scratch/'recovered.sqlite3';shutil.copyfile(self.copy()/'database'/record['database'],db)
  with opened(db) as copy:
   self.assertEqual(copy.execute('SELECT count(*) FROM upload_hints').fetchone()[0],0)
   self.assertEqual(json.loads(copy.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()[0]),record['albumId'])
  recovered=UploadStore(self.root,db,lambda p:{'suspected':False},False)
  try:
   self.assertEqual(recovered.batch(batch)['files'],[])
   for name in ('x','y'):
    send(recovered,name);self.assertTrue(recovered.process_one())
   self.assertEqual(len(recovered.batch(batch)['files']),2)
   for item in recovered.batch(batch)['files']:
    self.assertIn(item['status'],('ready','similar'))
    self.assertEqual(recovered.original(item['id']).read_bytes(),album_jpeg(item['upload']))
  finally:recovered.close()

 def test_store_failed_then_recovery(self):
  import shutil,restore_check
  from test_uploads import checked
  from hosting.uploads import UploadStore,clean_hints
  self.keeper.set_folder(str(self.folder))
  self.new_event(22)
  u=self.server.uploads
  u.ocr_function=lambda p:{'suspected':False,'reason':''}
  u.available=True
  batch=u.create_import({'source':'test','library':'drawings'})['id']
  data=album_jpeg('x')
  def send(store):
   return store.receive(batch,'x','drawing.jpg',io.BytesIO(data),len(data),clean_hints('x','2025-01-03T00:00:00Z'))['id']
  with patch.object(u,'store_original',side_effect=OSError('synthetic refusal')):
   i=send(u)
   checked(u,batch)
  self.assertEqual('error',u.batch(batch)['files'][0]['status'])
  r=self.keeper.run()
  self.assertTrue(r['ok'],r['error'])
  self.assertEqual(1,r['pendingUploads'])
  scratch=self.folder/'scratch';scratch.mkdir()
  self.assertEqual(4,restore_check.rehearse(self.copy(),scratch)['totalPhotos'])
  mark=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  target=scratch/'recovered.sqlite3';shutil.copyfile(self.copy()/'database'/mark['database'],target)
  recovered=UploadStore(self.root,target,u.ocr_function,False)
  try:
   self.assertEqual([],recovered.batch(batch)['files'])
   ident=send(recovered)
   self.assertTrue(recovered.process_one())
   self.assertEqual(data,recovered.original(ident).read_bytes())
   self.assertEqual(1,len(recovered.batch(batch)['files']))
   self.assertEqual(data,(u.root/'raw'/i).read_bytes())
   self.assertEqual('error',u.batch(batch)['files'][0]['status'])
  finally:recovered.close()
 def test_photo_drive_goes_away_during_a_copy(self):
  import shutil,restore_check
  self.new_event(22);self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  before={p:p.read_bytes() for p in self.copy().rglob('*') if p.is_file()}
  self.new_event(41,'Winter')
  drive=self.root/'media';away=self.root/'offline';copy=shutil.copyfileobj
  def disconnect(src,dst,length):
   copied=copy(src,dst,length)
   if drive.exists():drive.rename(away)
   return copied
  try:
   with patch.object(shutil,'copyfileobj',disconnect):failed=self.keeper.run(removals=True)
   self.assertEqual((failed['ok'],failed['removed']),(False,0))
   self.assertIn('source',failed['error'])
   self.assertEqual({p:p.read_bytes() for p in self.copy().rglob('*') if p.is_file()},before)
   self.assertEqual(4,restore_check.rehearse(self.copy(),self.folder)['totalPhotos'])
  finally:
   if away.exists():away.rename(drive)
  self.assertTrue(self.keeper.run()['ok'])
  self.assertEqual(5,restore_check.rehearse(self.copy(),self.folder)['totalPhotos'])
 def test_empty_mount_cannot_clear_a_previously_populated_source(self):
  self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  # Even a catalog with no remaining links cannot authorize removal of a missing tree.
  (self.root/'assets/year.json').write_text('{"events":[]}',encoding='utf-8')
  media=self.root/'media';media.rename(self.root/'away')
  marker=(self.copy()/'ALBUM-BACKUP.json').read_bytes()
  for empty in (False,True):
   if empty:media.mkdir()
   failure=self.keeper.run(removals=True)
   self.assertEqual((failure['ok'],failure['removed'],failure['heldRemovals']),(False,0,0))
   self.assertEqual(self.files('site/media'),['a.jpg','b.jpg','c.jpg'])
   self.assertEqual((self.copy()/'ALBUM-BACKUP.json').read_bytes(),marker)
 def test_other_album_marker_refused_even_after_folder_was_saved(self):
  import hashlib,restore_check
  self.keeper.set_folder(str(self.folder));self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json'
  before=json.loads(marker.read_text(encoding='utf-8'))
  for foreign in ('a'*32,None):
   other=dict(before,albumId=foreign)
   marker.write_text(json.dumps(other),encoding='utf-8')
   with self.assertRaises(ValueError):self.keeper.set_folder(str(self.folder))
   self.assertFalse(self.keeper.run()['ok'])
   self.assertEqual(json.loads(marker.read_text(encoding='utf-8')),other)
   with self.assertRaisesRegex(restore_check.DrillFailure,'different albums'):
    restore_check.rehearse(self.copy(),self.folder,report_dir=self.folder)
   report=json.loads((self.folder/'.ourdays-drill.json').read_text(encoding='ascii'))
   self.assertEqual(report['state'],'failed')
   self.assertEqual(report['proof'],hashlib.sha256(marker.read_bytes()).hexdigest())

 def test_missing_archive_picture_or_private_settings_cannot_complete(self):
  self.keeper.set_folder(str(self.folder))
  with patch.dict('os.environ',{'OURDAYS_BACKUP_FAMILY':''}):
   with patch.object(self.keeper,'family_path',None):self.assertFalse(self.keeper.run()['ok'])
  (self.root/'media/a.jpg').unlink()
  (self.root/'media/b.jpg').unlink()
  failed=self.keeper.run(removals=True)
  self.assertFalse(failed['ok'])
  self.assertRegex(failed['error'],'2.*backup.*admin')

 def test_older_upload_without_original_keeps_three_copies_and_reports_the_gap(self):
  import restore_check
  _,photo=self.new_event(22);key=photo.removeprefix('upload-')
  with self.server.uploads.connect() as con:
   con.execute("UPDATE upload_files SET payload=json_remove(payload,'$.original') WHERE id=?",(key,))
  (self.root/'uploads/originals'/(key+'.jpg')).unlink()
  self.keeper.set_folder(str(self.folder))
  result=self.keeper.run()
  self.assertTrue(result['ok'],result['error'])
  marker=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  self.assertEqual((1,1,1),(result['missingOriginals'],marker['missingOriginals'],self.keeper.status()['last']['missingOriginals']))
  for size in ('full','preview','thumb'):
   path='uploads/images/'+key+'-'+size+'.jpg'
   self.assertEqual((self.root/path).read_bytes(),(self.copy()/path).read_bytes())
  self.assertEqual(4,restore_check.rehearse(self.copy(),self.folder)['totalPhotos'])
  (self.root/path).unlink()
  self.assertFalse(self.keeper.run(removals=True)['ok'])

 def test_missing_original_is_not_a_deletion(self):
  _,item=self.new_event(21);self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json';before=marker.read_bytes()
  name=item.removeprefix('upload-')+'.jpg'
  source=self.root/'uploads/originals'/name;original=source.read_bytes();source.unlink()
  for confirm in (False,True):
   failed=self.keeper.run(removals=confirm)
   self.assertFalse(failed['ok'])
   self.assertRegex(failed['error'],'1.*backup.*admin')
   self.assertEqual(marker.read_bytes(),before)
   self.assertEqual((self.copy()/'uploads/originals'/name).read_bytes(),original)

 def test_completion_record_is_from_one_snapshot_and_contains_no_photo_ids(self):
  import hashlib
  from restore_check import totals
  self.keeper.set_folder(str(self.folder))
  self.hide(['photo-c'])
  event,extra=self.new_event(3)
  before=totals(self.server.store.db,self.server.server_port)
  # Commit another edit after the local snapshot, before the backup copies the files.
  original=self.keeper.copy_database
  def change_after_snapshot(target):
   saved=original(target)
   self.hide(['photo-a','photo-c'],revision=1)
   return saved
  with patch.object(self.keeper,'copy_database',change_after_snapshot):
   self.assertTrue(self.keeper.run()['ok'])
  marker=(self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8')
  record=json.loads(marker)
  self.assertEqual(record['version'],2)
  self.assertEqual(record['counts'],before)
  self.assertEqual(record['archive'],{'mode':'files','path':'/assets/index.json',
   'sha256':hashlib.sha256((self.root/'assets/index.json').read_bytes()).hexdigest(),
   'years':{'/assets/year.json':hashlib.sha256((self.root/'assets/year.json').read_bytes()).hexdigest()}})
  def ids(items):return hashlib.sha256(json.dumps(sorted(items),separators=(',',':')).encode('ascii')).hexdigest()
  self.assertEqual(record['visibleSHA256'],ids(['photo-a','photo-b',extra]))
  self.assertEqual(record['hiddenSHA256'],ids(['photo-c']))
  for key in ('photo-a','photo-c',extra):self.assertNotIn(key,marker)
  self.assertNotIn('visibleSHA256',json.dumps(self.keeper.status()))
 def test_restore_check_workspace_errors_are_not_backup_failures(self):
  import shutil,restore_check as rc
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  self.keeper.set_folder(str(self.folder));self.assertTrue(self.keeper.run()['ok'])
  scratch=self.folder/'scratch';scratch.mkdir()
  reports=self.folder/'private';reports.mkdir()
  report=reports/'.ourdays-drill.json'
  raw=(self.copy()/'ALBUM-BACKUP.json').read_bytes()
  rc.save_report(reports,raw,'passed');before=report.read_bytes()
  for folder,label in [(scratch,'scratch'),(reports,'report')]:
   with self.subTest(folder=label):
    absent=self.folder/'missing'
    with self.assertRaisesRegex(rc.DrillFailure,label):
     rc.rehearse(self.copy(),absent if folder==scratch else scratch,report_dir=absent if folder==reports else reports)
    usage=shutil.disk_usage
    with patch.object(shutil,'disk_usage',side_effect=lambda p:usage(p)._replace(free=0) if p==folder else usage(p)):
     with self.assertRaisesRegex(rc.DrillFailure,label):rc.rehearse(self.copy(),scratch,report_dir=reports)
    probe=tempfile.NamedTemporaryFile
    def refuse(*a,**kw):
     if kw['dir']==folder:raise PermissionError
     return probe(*a,**kw)
    with patch.object(tempfile,'NamedTemporaryFile',refuse):
     with self.assertRaisesRegex(rc.DrillFailure,label):rc.rehearse(self.copy(),scratch,report_dir=reports)
    self.assertEqual(report.read_bytes(),before)
  with patch.object(shutil,'copyfile',side_effect=OSError(28,'full')):
   with self.assertRaisesRegex(rc.DrillFailure,'did not finish'):rc.rehearse(self.copy(),scratch,report_dir=reports)
  with patch.dict('os.environ',OURDAYS_DRILL_DIR=str(reports)):
   self.assertEqual(self.keeper.status()['drill']['state'],'incomplete')
  with patch.object(rc,'check_copy',return_value={'totalPhotos':3}),patch.object(rc,'save_report',side_effect=OSError):
   with self.assertRaises(rc.ReportError) as caught:rc.rehearse(self.copy(),scratch,report_dir=reports)
   self.assertEqual({'totalPhotos':3},caught.exception.counts)
  for damage in ('short','missing'):
   picture=self.copy()/'site/media/a.jpg'
   if damage=='short':picture.write_bytes(b'bad')
   else:picture.unlink()
   with self.assertRaises(rc.DrillFailure):rc.rehearse(self.copy(),scratch,report_dir=reports)
   self.assertEqual(json.loads(report.read_bytes())['state'],'failed')
  self.assertEqual(list(scratch.iterdir()),[])
 def test_private_drill_report_is_bound_to_one_completion_record(self):
  import os,restore_check as rc
  private=self.folder/'local';private.mkdir()
  path=private/'.ourdays-drill.json'
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  self.keeper.set_folder(str(self.folder));self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json'
  with patch.dict(os.environ,OURDAYS_DRILL_DIR=str(private)):
   self.assertEqual(self.request('/api/admin/backup')[0],401)
   self.login()
   def read():return self.request('/api/admin/backup')[1]['drill']
   self.assertIsNone(read())
   with self.assertRaises(rc.DrillFailure):rc.rehearse(self.copy(),private,report_dir=self.copy())
   rc.rehearse(self.copy(),private,report_dir=private)
   passed=read();self.assertEqual((passed['current'],passed['state']),(True,'passed'))
   result=json.loads(path.read_bytes())
   self.assertEqual(set(result),{'at','state','checks','proof'})
   self.assertNotIn('proof',passed)
   self.assertNotIn(result['proof'],json.dumps(self.keeper.status()))
   with patch.object(rc,'check_copy',side_effect=rc.Mismatch(['totalPhotos','hidden photos'])):
    with self.assertRaises(rc.Mismatch):rc.rehearse(self.copy(),private,report_dir=private)
   self.assertEqual((read()['current'],read()['state'],read()['checks']),(True,'failed',['totalPhotos','hidden photos']))
   with patch('os.replace',side_effect=OSError('unavailable')):
    with self.assertRaises(OSError):rc.save_report(private,marker.read_bytes(),'passed')
   self.assertEqual(read()['state'],'failed')
   self.assertEqual(list(private.iterdir()),[path])
   path.write_bytes(json.dumps(result).encode())
   with patch.dict(os.environ,OURDAYS_DRILL_DIR=str(self.root)):
    self.assertIsNone(read())
   with patch.object(self.keeper,'disk_check',side_effect=AssertionError):
    self.assertTrue(read()['current'])
   if os.name!='nt':self.assertEqual(path.stat().st_mode&0o077,0)
   self.assertTrue(self.keeper.run()['ok'])
   after=read()
   self.assertFalse(after['current'])
   self.assertTrue(after['fresh'])
   ready_pts={r['id']:r for r in self.request('/api/admin/ready')[1]['points']}
   self.assertEqual(ready_pts['restoreCheck'],{'id':'restoreCheck','state':'done','at':after['at']})
   # After 90 days the passed check expires to Check needed.
   aged=json.loads(path.read_bytes())
   aged['at']=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(days=91)).isoformat()
   path.write_bytes(json.dumps(aged).encode())
   self.assertFalse(read()['fresh'])
   self.assertEqual({r['id']:r for r in self.request('/api/admin/ready')[1]['points']}['restoreCheck']['state'],'needs')
   path.write_bytes(json.dumps(result).encode())
   # Choosing a new backup folder invalidates the earlier folder's passed check even after a backup there works.
   other_folder=self.folder/'second-drive';other_folder.mkdir()
   self.keeper.set_folder(str(other_folder))
   self.assertTrue(self.keeper.run()['ok'])
   after_new=read()
   self.assertFalse(after_new['current'])
   self.assertFalse(after_new['fresh'])
   ready_new={r['id']:r for r in self.request('/api/admin/ready')[1]['points']}
   self.assertEqual(ready_new['restoreCheck']['state'],'needs')
   # Restore the first folder so the rest of the test inspects `self.copy()` as before.
   self.keeper.set_folder(str(self.folder))
   self.assertTrue(self.keeper.run()['ok'])
   rec=json.loads(marker.read_bytes());rec['counts']['totalEvents']+=1
   marker.write_text(json.dumps(rec),encoding='utf-8')
   with self.assertRaises(rc.Mismatch):rc.rehearse(self.copy(),private,report_dir=private)
   self.assertEqual(read()['checks'],['totalEvents'])
   self.assertEqual(read()['state'],'failed')
   self.assertNotIn('photo-a',path.read_text(encoding='utf-8'))
   self.assertNotIn(rec['database'],path.read_text(encoding='utf-8'))
   for broken in (b'{',b'[]',b' '*5000,json.dumps({**result,'checks':['private example']}).encode()):
    path.write_bytes(broken);self.assertIsNone(read())
   path.write_bytes(b'old');rc.save_report(private,b'legacy','unverified')
   self.assertEqual(read()['state'],'unverified')
   self.keeper.set_folder('')
   self.assertIsNone(read())
 def test_mixed_year_projection_matches_the_running_album(self):
  import hashlib
  from hosting.shared_edits import recovery_record
  from restore_check import totals
  # The same event spans the file archive and next year's import. Both
  # the uploaded row and a later edit contribute hidden photos.
  incoming={'id':'event','start':'2021-01-01','end':'2021-01-02','title':'Snow',
   'photos':[{'id':'new-'+c,'date':'2021-01-01T10:00:00','src':'/media/a.jpg'} for c in 'de'],
   'hiddenPhotos':['new-e'],'cover':'new-d'}
  self.hide(['photo-c'])
  with self.server.store.connect() as db:
   db.execute('INSERT INTO upload_events VALUES(?,?)',('event',json.dumps(incoming)))
  with self.server.store.connect() as db:record=recovery_record(self.root,db,True)
  self.assertEqual(record['counts'],totals(self.server.store.db,self.server.server_port))
  status,catalog=self.request('/api/library');self.assertEqual(status,200)
  self.assertEqual([(y['year'],y['events']) for y in catalog['years']],[('2020',1)])
  events=self.request(catalog['years'][0]['url'])[1]['events']
  shown={p['id'] for e in events for p in e['photos']}
  hidden=self.server.admin.hidden_ids()
  self.assertEqual(shown,{'photo-a','photo-b','new-d'})
  self.assertEqual(hidden,{'photo-c','new-e'})
  for key,ids in [('visibleSHA256',shown),('hiddenSHA256',hidden)]:
   self.assertEqual(record[key],hashlib.sha256(json.dumps(sorted(ids),separators=(',',':')).encode('ascii')).hexdigest())
 def test_bad_catalog_references_are_refused_without_replacing_the_marker(self):
  self.keeper.set_folder(str(self.folder));self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json';before=marker.read_bytes()
  page=self.root/'index.html';manifest=self.root/'assets/index.json'
  for link,reason in [('/assets/not-found.json','missing'),('/assets/../index.json','inside'),
                      ('/other/collection.json','inside'),('/assets/C:other.json','inside')]:
   for main in (True,False):
    with self.subTest(link=link,main=main):
     page.write_text('<html data-album-url="'+(link if main else '/assets/index.json')+'">',encoding='utf-8')
     manifest.write_text(json.dumps({'years':[{'url':link}]}),encoding='utf-8')
     result=self.keeper.run()
     self.assertFalse(result['ok'])
     self.assertIn(reason,result['error'])
     self.assertNotIn(link,result['error'])
     self.assertEqual(marker.read_bytes(),before)
 def test_catalog_must_stay_stable_and_equal_size_stale_copy_is_repaired(self):
  import os
  self.keeper.set_folder(str(self.folder));self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json';before=marker.read_bytes()
  year=self.root/'assets/year.json';old=year.read_bytes();stamp=year.stat()
  changed=old.replace(b'Summer',b'Autumn')
  self.assertNotEqual(old,changed)
  previous=(self.copy()/'site/assets/year.json').read_bytes()
  original=self.keeper.copy_database
  def change_year(target):
   saved=original(target)
   year.write_bytes(changed);os.utime(year,ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
   return saved
  with patch.object(self.keeper,'copy_database',change_year):
   result=self.keeper.run()
  self.assertFalse(result['ok']);self.assertIn('changed during backup',result['error'])
  self.assertEqual(marker.read_bytes(),before)
  self.assertEqual((self.copy()/'site/assets/year.json').read_bytes(),previous)
  self.assertTrue(self.keeper.run()['ok'])
  self.assertEqual((self.copy()/'site/assets/year.json').read_bytes(),changed)
 def test_catalog_selector_must_stay_stable(self):
  self.keeper.set_folder(str(self.folder))
  original=self.keeper.copy_database
  def switch(target):
   saved=original(target)
   (self.root/'index.html').write_text('<html data-album-url="/assets/next.json">',encoding='utf-8')
   return saved
  with patch.object(self.keeper,'copy_database',switch):
   result=self.keeper.run()
  self.assertFalse(result['ok']);self.assertIn('changed during backup',result['error'])
 def test_sign_in_is_needed_and_the_folder_is_checked(self):
  for path,payload in (('/api/admin/backup',None),('/api/admin/backup',{'folder':str(self.folder)}),('/api/admin/backup/run',{})):self.assertEqual(self.request(path,payload)[0],401)
  self.login();status,d=self.request('/api/admin/backup');self.assertEqual((status,d['folder'],d['last'],d['running']),(200,'',None,False))
  self.assertEqual(self.request('/api/admin/backup/run',{})[1]['error'],'No backup folder is set')
  foreign=self.folder/'other';(foreign/'album-backup').mkdir(parents=True);(foreign/'album-backup/holiday.txt').write_text('not ours',encoding='utf-8')
  for folder,error in (('backups','Give the full path'),(str(self.folder/'missing'),'does not exist'),(str(self.root),'inside the album'),(str(self.root/'uploads/images'),'inside the album'),(str(foreign),'did not make'),(5,'Invalid backup folder')):
   status,d=self.request('/api/admin/backup',{'folder':folder});self.assertEqual(status,400,folder);self.assertIn(error,d['error'])
  self.assertEqual((foreign/'album-backup/holiday.txt').read_text(encoding='utf-8'),'not ours')
  status,d=self.request('/api/admin/backup',{'folder':str(self.folder)});self.assertEqual((status,d['folder']),(200,str(self.folder)))
  self.assertIs(d['sameDisk'],True)   # the test folders share one disk, as a folder next to the album would
  # Nothing public tells where the backup is, and the log records the change without the folder.
  for path in ('/api/settings','/api/settings.js','/api/library','/api/uploads/status'):self.assertNotIn(self.folder.name.encode(),self.request(path,raw=True)[1],path)
  log=self.request('/api/admin/hidden')[1]['log'];self.assertEqual(log[0]['action'],'backup-folder');self.assertNotIn(self.folder.name,json.dumps(log))
  self.assertEqual(self.request('/api/admin/backup',{'folder':''})[1]['folder'],'')
 def test_private_modes_on_new_backup_files(self):
  import os,stat
  if os.name!='posix':self.skipTest('Needs POSIX file modes')
  mode=lambda p:stat.S_IMODE(p.stat().st_mode)
  source=self.root/'media'/'a.jpg'
  source.chmod(0o644)
  self.new_event(22)
  parent_mode=mode(self.folder)
  self.keeper.set_folder(str(self.folder))
  self.assertEqual(mode(self.copy()),0o700)
  self.assertEqual(mode(self.copy()/'ALBUM-BACKUP.json'),0o600)
  for _ in range(2):
   saved=self.keeper.run()
   self.assertTrue(saved['ok'],saved)
   for path in [self.copy(),*self.copy().rglob('*')]:
    with self.subTest(path=path.relative_to(self.folder)):
     self.assertEqual(mode(path),0o700 if path.is_dir() else 0o600)
  self.assertEqual(mode(source),0o644)
  self.assertEqual(mode(self.folder),parent_mode)
  self.assertEqual(len(self.files('database')),2)
 def test_network_drive_gets_only_plain_writes(self):
  real=sqlite3.connect
  def local_only(path,*args,**kw):
   if self.folder in Path(path).resolve().parents:raise sqlite3.OperationalError('No database locks here')
   return real(path,*args,**kw)
  self.keeper.set_folder(str(self.folder))
  with patch('sqlite3.connect',side_effect=local_only):
   self.assertTrue(self.keeper.run()['ok'])
  self.assertEqual(len(self.files('database')),1)
  self.assertFalse(any(Path(self.keeper.store.db).parent.glob('.backup-*')))
 def test_stalled_share_is_reported_without_reading_the_mount_or_unlocking(self):
  self.login();keeper=self.keeper;keeper.set_folder(str(self.folder))
  saved=keeper.run();self.assertTrue(saved['ok'])
  before=self.request('/api/admin/inbox')[1]['total']
  entered=threading.Event();resume=threading.Event();connected=keeper.connected
  def pause():
   entered.set()
   if not resume.wait(20):raise TimeoutError()
   return connected()
  results=[]
  with patch.object(keeper,'connected',side_effect=pause):
   worker=threading.Thread(target=lambda:results.append(keeper.run()))
   worker.start()
   try:
    self.assertTrue(entered.wait(5))
    with patch.object(keeper,'disk_check',side_effect=AssertionError('Status must never query the share')):
     initial=self.request('/api/admin/backup')[1]
     self.assertTrue(initial['running']);self.assertFalse(initial['stalled'])
     self.assertTrue(initial['startedAt'])
     keeper.activity=(initial['startedAt'],time.monotonic()-901)
     stalled=self.request('/api/admin/backup')[1]
     self.assertTrue(stalled['stalled']);self.assertTrue(stalled['running'])
     self.assertEqual(stalled['last'],saved)
     with self.assertRaisesRegex(ValueError,'already running'):keeper.begin()
     for _ in range(2):
      inbox=self.request('/api/admin/inbox')[1]
      self.assertEqual(inbox['total'],before+1);self.assertTrue(inbox['backupFailed'])
     keeper.advance()
     self.assertFalse(keeper.status()['stalled'])
     self.assertEqual(self.request('/api/admin/inbox')[1]['total'],before)
   finally:
    resume.set();worker.join(15)
  self.assertFalse(worker.is_alive());self.assertTrue(results[0]['ok'])
  self.assertIsNone(keeper.status()['startedAt']);self.assertFalse(keeper.status()['stalled'])
  self.assertEqual(results[0]['at'],initial['startedAt'])
 def test_failed_flush_reports_once_and_does_not_replace_the_last_copy(self):
  self.login();self.keeper.set_folder(str(self.folder))
  baseline=self.request('/api/admin/inbox')[1]['total']
  with patch('os.fsync',side_effect=OSError('private data')):
   failure=self.keeper.run()
  self.assertFalse(failure['ok']);self.assertIsNone(failure['lastSuccess'])
  self.assertNotIn('private data',failure['error']);self.assertFalse(self.files('database'))
  self.assertEqual(self.request('/api/admin/inbox')[1]['total'],baseline+1)
  saved=self.keeper.run();self.assertTrue(saved['ok'])
  self.assertEqual(self.request('/api/admin/inbox')[1]['total'],baseline)
  before=(self.copy()/'ALBUM-BACKUP.json').read_bytes()
  with patch('os.fsync',side_effect=OSError()):
   self.keeper.run();self.keeper.run()
  self.assertEqual(self.request('/api/admin/backup')[1]['last']['lastSuccess'],saved['at'])
  self.assertEqual(self.request('/api/admin/inbox')[1]['total'],baseline+1)
  self.assertEqual((self.copy()/'ALBUM-BACKUP.json').read_bytes(),before)
  self.assertEqual(len(self.files('database')),1)
 def test_disconnected_photo_drive_keeps_last_recoverable_backup(self):
  import restore_check
  self.new_event(22)  # Just four files on the removable drive, below the old threshold.
  drive=self.root/'uploads';away=self.root/'offline'
  self.keeper.set_folder(str(self.folder))
  good=self.keeper.run();self.assertTrue(good['ok'],good['error'])
  def snapshot():
   return {p.relative_to(self.copy()):p.read_bytes() for p in self.copy().rglob('*') if p.is_file()}
  saved=snapshot()
  self.assertEqual(len([p for p in saved if p.parts[0]=='uploads']),4)
  drive.rename(away)
  try:
   for confirm in (False,True):
    if confirm:drive.mkdir()  # An empty mount point is still a missing source.
    failed=self.keeper.run(removals=confirm)
    self.assertEqual((failed['ok'],failed['removed'],failed['heldRemovals']),(False,0,0))
    self.assertIn('source',failed['error'])
    self.assertEqual(failed['lastSuccess'],good['at'])
    self.assertEqual(snapshot(),saved)
   self.assertEqual(4,restore_check.rehearse(self.copy(),self.folder)['totalPhotos'])
  finally:
   if drive.exists():drive.rmdir()
   away.rename(drive)
  again=self.keeper.run()
  self.assertEqual((again['ok'],again['copied'],again['files']),(True,0,good['files']))
 def test_a_backup_holds_the_whole_album_and_follows_it(self):
  event,first=self.new_event(3);_,hidden=self.new_event(5,'Other');status,d=self.request('/api/admin/events/'+_,{'hiddenPhotos':[hidden],'revision':0});self.assertEqual(status,200,d)
  self.keeper.set_folder(str(self.folder));done=self.keeper.run()
  self.assertEqual((done['ok'],done['error'],done['heldRemovals'],done['removed'],done['databases']),(True,'',0,0,1))
  # Three photos of the first archive, two album files, and three sizes plus the original of each uploaded photo, hidden ones too.
  self.assertEqual((done['files'],done['copied']),(3+2+6+2,3+2+6+2))
  self.assertEqual(self.files('uploads/originals'),sorted(i.removeprefix('upload-')+'.jpg' for i in (first,hidden)))
  self.assertEqual(self.files('site/media'),['a.jpg','b.jpg','c.jpg']);self.assertEqual(self.files('site/assets'),['index.json','year.json'])
  self.assertEqual(len(self.files('uploads/images')),6);self.assertIn(hidden.removeprefix('upload-')+'-full.jpg',self.files('uploads/images'))
  self.assertTrue((self.copy()/'README.txt').is_file());self.assertEqual(json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))['files'],13)
  # Nothing to copy the second time; a new photo is copied the third time; the database is copied every time.
  self.assertEqual(self.keeper.run()['copied'],0)
  _,third=self.new_event(7,'Third');again=self.keeper.run();self.assertEqual((again['ok'],again['copied'],again['files']),(True,4,17))
  # A photo deleted for good leaves the backup at the next run.
  self.login();status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':[first],'revision':0});self.assertEqual(status,200,d)
  self.assertEqual(self.request('/api/admin/delete',{'photo':first,'confirm':first})[0],200)
  after=self.keeper.run();self.assertEqual((after['ok'],after['removed'],after['files']),(True,4,13))
  self.assertNotIn(first.removeprefix('upload-')+'-full.jpg',self.files('uploads/images'));self.assertNotIn(first.removeprefix('upload-')+'.jpg',self.files('uploads/originals'))
  # The record of the last run is what the admin page shows.
  self.assertEqual(self.request('/api/admin/backup')[1]['last']['files'],13)
 def test_many_files_missing_from_the_album_wait_for_an_administrator(self):
  self.new_event(3);self.keeper.set_folder(str(self.folder));self.keeper.run()
  for n in range(30):(self.copy()/'uploads/images'/f'gone-{n}-full.jpg').write_bytes(b'x')
  held=self.keeper.run();self.assertEqual((held['ok'],held['heldRemovals'],held['removed']),(False,30,0));self.assertEqual(len(self.files('uploads/images')),33)
  freed=self.keeper.run(removals=True);self.assertEqual((freed['heldRemovals'],freed['removed']),(0,30));self.assertEqual(len(self.files('uploads/images')),3)
 def test_media_list_covers_all_three_trees_and_checks_incremental_copies(self):
  import base64,hashlib,os,restore_check as rc
  self.new_event(3)
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  self.keeper.set_folder(str(self.folder))
  marker=self.copy()/'ALBUM-BACKUP.json'
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):
   self.assertTrue(self.keeper.run()['ok'])
   raw=marker.read_bytes();packed=json.loads(raw)['mediaSHA256']
   expected=[]
   for part in ('uploads/images','uploads/originals','site/media'):
    for path in (self.copy()/part).rglob('*'):
     if path.is_file():
      key=path.relative_to(self.copy()).as_posix().encode('utf-8')
      expected.append(hashlib.sha256(key+b'\0'+hashlib.sha256(path.read_bytes()).digest()).digest())
      self.assertNotIn(path.name.encode('utf-8'),raw)
   self.assertEqual(len(expected),7)
   self.assertEqual(base64.b64decode(packed),b''.join(sorted(expected)))
   self.assertNotIn(packed,json.dumps(self.keeper.status()))
   with patch('sys.stderr',new=io.StringIO()):
    with patch.dict(os.environ,OURDAYS_DRILL_DIR=str(self.folder)):
     rc.rehearse(self.copy(),self.folder,report_dir=self.folder,verify_media=True)
     public=self.keeper.status()['drill']
     self.assertTrue(public['current'])
     self.assertEqual(public['state'],'passed')
     self.assertEqual(set(public),{'at','current','fresh','state','checks'})
    for part in ('uploads/originals','uploads/images'):
     target=next((self.copy()/part).iterdir());saved=target.read_bytes()
     target.write_bytes(bytes([saved[0]^1])+saved[1:])
     with self.assertRaisesRegex(rc.DrillFailure,'Media digest mismatch'):
      rc.rehearse(self.copy(),self.folder,verify_media=True)
     # The size-only incremental copy skipped it. Never bless the damaged bytes.
     failed=self.keeper.run()
     self.assertFalse(failed['ok']);self.assertIn('differ from the album',failed['error'])
     self.assertNotIn(target.name,failed['error'])
     self.assertEqual(marker.read_bytes(),raw)
     target.write_bytes(saved)
   for n in range(25):(self.copy()/'uploads/images'/f'held-{n}.jpg').write_bytes(b'x')
   held=self.keeper.run()
   self.assertEqual((held['ok'],held['heldRemovals']),(False,25))
   self.assertEqual(marker.read_bytes(),raw)
   self.assertTrue(self.keeper.run(removals=True)['ok'])
   self.assertEqual(json.loads(marker.read_bytes())['mediaSHA256'],packed)
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='0'):
   self.assertTrue(self.keeper.run()['ok'])
   self.assertNotIn('mediaSHA256',json.loads(marker.read_bytes()))
 def test_a_failed_backup_says_why_and_is_tried_again_sooner(self):
  import time,datetime,shutil
  self.assertIs(self.keeper.due(),False)   # no folder, nothing to do
  disk=self.folder/'disk';away=self.folder/'unplugged';disk.mkdir()
  self.keeper.set_folder(str(disk));self.assertIs(self.keeper.due(),True)
  good=self.keeper.run();at=datetime.datetime.fromisoformat(good['at']).timestamp()
  self.assertEqual([self.keeper.due(at+h*3600) for h in (1,23,25)],[False,False,True])
  disk.rename(away);failed=self.keeper.run()   # the disk was unplugged
  self.assertEqual((failed['ok'],failed['error'][:34]),(False,'The backup folder is not connected'))
  at=datetime.datetime.fromisoformat(failed['at']).timestamp();self.assertEqual([self.keeper.due(at+m*60) for m in (30,61)],[False,True])
  self.login();last=self.request('/api/admin/backup')[1]['last'];self.assertEqual((last['ok'],last['error']),(False,failed['error']))
  # The empty place an unplugged disk or a network folder leaves behind is not the backup: nothing is written there.
  disk.mkdir();empty=self.keeper.run();self.assertEqual((empty['ok'],empty['error'][:34]),(False,'The backup folder is not connected'));self.assertEqual(list(disk.iterdir()),[])
  # The disk is back: the backup goes on, and nothing is copied again.
  disk.rmdir();away.rename(disk);back=self.keeper.run();self.assertEqual((back['ok'],back['copied']),(True,0))
 def test_backup_volume_warning_and_disconnected_destination(self):
  from types import SimpleNamespace
  self.login()
  def fake_volume(path):
   return SimpleNamespace(st_dev=2 if Path(path) in same else 1)
  same={self.folder}
  with patch('hosting.shared_edits.os.stat',side_effect=fake_volume):
   self.assertEqual(self.keeper.disk_check(self.folder),(False,False))
   same.add(self.root/'media')
   self.assertEqual(self.keeper.disk_check(self.folder),(False,True))
  with patch.object(self.keeper,'disk_check',return_value=(False,True)):
   status,d=self.request('/api/admin/backup',{'folder':str(self.folder)})
   self.assertIs(d['sameDisk'],True)
   self.assertTrue(self.keeper.run()['ok'])
  # Sharing a photo volume did not grant permission to fall back to the database disk.
  self.assertFalse(self.keeper.run()['ok'])
  with patch.object(self.keeper,'disk_check',return_value=(False,False)):
   status,d=self.request('/api/admin/backup',{'folder':str(self.folder)})
   self.assertEqual(status,200);self.assertIs(d['sameDisk'],False)
   self.keeper.write('backup.shared',None) # prior version checked the database alone
   self.assertIsNone(self.keeper.status()['sameDisk'])
   self.assertTrue(self.keeper.run()['ok'])
   self.assertIs(self.keeper.status()['sameDisk'],False)
  with patch.object(self.keeper,'disk_check',side_effect=AssertionError):
   self.assertIs(self.request('/api/admin/backup')[1]['sameDisk'],False)
  with patch('hosting.shared_edits.os.stat',side_effect=PermissionError()):
   with self.assertRaisesRegex(ValueError,'could not be checked'):self.keeper.disk_check(self.folder)
  moved=self.folder/'disconnected'
  self.copy().rename(moved)
  self.assertFalse(self.keeper.run()['ok'])
  self.assertFalse(self.copy().exists())
  self.assertIn('not connected',self.request('/api/admin/backup')[1]['last']['error'])
  self.keeper.write('backup.home',None)
  self.assertIsNone(self.request('/api/admin/backup')[1]['sameDisk'])
 def test_in_a_container_only_the_same_disk_is_certain(self):
  self.login();self.keeper.container=True
  for shared,answer,state in ((False,None,'unknown'),(True,True,'needs')):
   with patch.object(self.keeper,'disk_check',return_value=(False,shared)):
    status,d=self.request('/api/admin/backup',{'folder':str(self.folder)});self.assertEqual(status,200,d)
   self.assertIs(d['sameDisk'],answer);self.assertIs(d['container'],True)
   point=next(p for p in self.request('/api/admin/ready')[1]['points'] if p['id']=='backupDisk')
   self.assertEqual(point,{'id':'backupDisk','state':state,'container':True})
  self.keeper.container=False
  self.assertNotIn('container',self.request('/api/admin/backup')[1])
 def test_in_a_container_a_refused_folder_says_what_to_do_there(self):
  self.login();self.keeper.container=True
  status,d=self.request('/api/admin/backup',{'folder':str(self.folder/'on-the-computer')})
  self.assertEqual(status,400);self.assertIn('Write /data/backup',d['error'])
  with patch('hosting.backup.backup_directory',side_effect=PermissionError):
   status,d=self.request('/api/admin/backup',{'folder':str(self.folder)})
   self.assertEqual(status,400);self.assertIn('user 1000',d['error'])
   self.keeper.container=False
   self.assertNotIn('Docker',self.request('/api/admin/backup',{'folder':str(self.folder)})[1]['error'])
 def test_a_folder_that_fell_back_to_the_albums_own_disk_is_not_used(self):
  disk=self.folder/'disk';disk.mkdir();self.new_event(2);self.login()
  self.request('/api/admin/backup',{'folder':str(disk)});self.assertTrue((disk/'album-backup/ALBUM-BACKUP.json').is_file())   # saving the folder marks it
  self.assertIs(self.keeper.run()['ok'],True)
  # The folder was saved while it was on another disk; now the same path is on the album's own disk.
  self.keeper.write('backup.home',False);fallen=self.keeper.run()
  self.assertEqual((fallen['ok'],fallen['error'][:34]),(False,'The backup folder is not connected'))
  # Saving the folder again is the family's word that the backup belongs here (the page warns about the same disk).
  status,d=self.request('/api/admin/backup',{'folder':str(disk)});self.assertEqual((status,d['sameDisk']),(200,True));self.assertIs(self.keeper.run()['ok'],True)
  # Clearing the folder forgets where it was.
  self.request('/api/admin/backup',{'folder':''});self.assertIsNone(self.keeper.read('backup.home'));self.assertEqual(self.keeper.run()['error'],'No backup folder is set')
 def test_a_folder_the_album_cannot_write_to_is_refused(self):
  import os
  if os.name=='nt' or os.geteuid()==0:self.skipTest('folder permissions do not stop writes here (Windows, or running as root)')
  self.folder.chmod(0o555)
  try:
   self.login();status,d=self.request('/api/admin/backup',{'folder':str(self.folder)});self.assertEqual(status,400);self.assertIn('cannot write to this folder',d['error'])
  finally:self.folder.chmod(0o755)
 def test_back_up_now_runs_in_the_background_and_is_logged(self):
  import time
  self.new_event(3);self.login();self.request('/api/admin/backup',{'folder':str(self.folder)})
  status,d=self.request('/api/admin/backup/run',{});self.assertEqual(status,200,d)
  for _ in range(100):
   d=self.request('/api/admin/backup')[1]
   if not d['running'] and d['last']:break
   time.sleep(.05)
  self.assertEqual((d['last']['ok'],d['last']['files'],d['progress']),(True,9,None))
  # An automatic series decision can be logged while the backup is running.
  # Check every backup entry, including its order and any duplicates.
  log=self.request('/api/admin/hidden')[1]['log']
  self.assertEqual([entry['action'] for entry in log if entry['action'].startswith('backup-')],['backup-run','backup-folder'])
 def test_the_album_can_be_restored_from_its_backup(self):
  import shutil
  event,kept=self.new_event(3);_,hidden=self.new_event(5,'Other');self.request('/api/admin/events/'+_,{'hiddenPhotos':[hidden],'revision':0})
  status,d=self.request('/api/admin/events/event',{'title':'Renamed by the family','revision':0});self.assertEqual(status,200,d)
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  self.keeper.set_folder(str(self.folder));self.assertIs(self.keeper.run()['ok'],True)
  def album(base):
   req=urllib.request.urlopen(base+'/api/library/year/2020');return [(e['id'],e.get('title'),[p['id'] for p in e['photos']],e.get('hiddenPhotos')) for e in json.load(req)['events']]
  original=album(self.url)
  kept_bytes=(self.root/'uploads/originals'/(kept.removeprefix('upload-')+'.jpg')).read_bytes()
  download=urllib.request.urlopen(self.url+'/api/download/photo/'+kept).read()
  # A legacy record needs the fixture's explicitly supplied catalog path.
  marker=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  selector=marker['archive']['path'] if 'version' in marker else '/assets/index.json'
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as fresh:
   fresh=Path(fresh)
   (fresh/'index.html').write_text('<html data-album-url="'+selector+'">',encoding='utf-8')
   shutil.copy(self.copy()/'database'/marker['database'],fresh/'edits.sqlite3')
   shutil.copytree(self.copy()/'uploads/images',fresh/'uploads/images');shutil.copytree(self.copy()/'uploads/originals',fresh/'uploads/originals');shutil.copytree(self.copy()/'site/media',fresh/'media');shutil.copytree(self.copy()/'site/assets',fresh/'assets')
   server=serve(fresh,fresh/'edits.sqlite3',0,uploads=True);thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
   try:
    base='http://127.0.0.1:'+str(server.server_address[1]);self.assertEqual(album(base),original)
    for size in ('full','preview','thumb'):self.assertEqual(urllib.request.urlopen(base+'/api/upload-media/'+kept.removeprefix('upload-')+'/'+size).status,200)
    # the originals came back too: a download is made from the same file as before
    self.assertEqual((fresh/'uploads/originals'/(kept.removeprefix('upload-')+'.jpg')).read_bytes(),kept_bytes)
    self.assertEqual(urllib.request.urlopen(base+'/api/download/photo/'+kept).read(),download)
   finally:server.uploads.close();server.shutdown();server.server_close();thread.join()
