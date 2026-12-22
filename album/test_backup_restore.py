"""A restored backup: the album that starts from it (AfterRestoreTests) and the check of a backup without the album
(restore_check.py)."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import serve,Store,archive_fold,opened
from test_admin_base import BackupBase,HAVE_IMAGES,album_jpeg,checked

class AfterRestoreTests(BackupBase):
 # What the album does with the database of a backup: work it repeats, decisions it keeps, and what stays off.
 def test_rebuild_keeps_the_rest_and_yields_to_new_work(self):
  from hosting import processing as q,processing_backup as pb
  from contextlib import closing
  admin=self.server.admin
  self.server.uploads.processing_handlers.clear()
  with closing(admin.store.connect()) as db:
   def restore(epoch):
    with db:db.execute('INSERT INTO processing_rebuild VALUES(1,?)',(epoch,))
    pb.rebuild(admin)
   restore('one')
   routes={('rescore-all',m) for m in ['documents','nudity','faces']}
   first=q.take(db,routes,limit=1)
   self.assertEqual(first.photos,('photo-a',))
   self.assertTrue(q.finish(db,first,lambda db:None))
   pending=q.take(db,routes,limit=1)
   with db:q.invalidate(db,['photo-b'])
   self.assertFalse(q.finish(db,pending,self.fail))
   with db:
    db.execute('BEGIN IMMEDIATE')
    q.enqueue(db,'run','covers','train','1',['photo-a'])
    q.enqueue(db,'index-new','documents','fresh','1',['photo-c'])
   kinds=routes|{('run','covers'),('index-new','documents')}
   for _ in range(2):
    item=q.take(db,kinds)
    self.assertIn(item.kind,('index-new','run'))
    self.assertTrue(q.finish(db,item,lambda db:None))
   with db:
    db.execute('BEGIN IMMEDIATE')
    q.enqueue(db,'run','documents','score-dependent','1',['photo-a'])
   self.assertEqual(q.progress(db)['blockedModules'],['documents'])
   left={}
   while item:=q.take(db,routes):
    left[item.module]=item.photos
    self.assertTrue(q.finish(db,item,lambda db:None))
    if item.module=='documents':
     next_run=q.take(db,{('run','documents')})
     self.assertEqual(next_run.retry,'score-dependent')
     self.assertTrue(q.finish(db,next_run,lambda db:None))
   self.assertEqual(left,dict(documents=('photo-c',),nudity=('photo-a','photo-c'),faces=('photo-a','photo-c')))
   restore('two')
   restore('three')
   self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='rescore-all' AND state='queued'").fetchone()[0],3)

 def test_rebuild_skips_an_unsupported_archive_key(self):
  from hosting import processing_backup as pb
  admin=self.server.admin
  with admin.store.connect() as db:db.execute("INSERT INTO processing_rebuild VALUES(1,'first')")
  with patch.object(admin,'hidden_ids'):
   admin.live_stills={'photo-a','legacy/key'}
   pb.rebuild(admin)
  with admin.store.connect() as db:
   self.assertEqual(db.execute('SELECT DISTINCT photo FROM processing_item').fetchall(),[('photo-a',)])

 def test_restore_proof_survives_reordering_and_new_columns(self):
  import restore_check as rc
  from hosting import processing_backup as pb
  from hosting.shared_edits import SCHEMA_VERSION
  with self.server.store.connect() as db:
   db.executemany("INSERT INTO person_birthday VALUES(?, '2001')",[('sky',),('cloud',)])
   first=pb.proof(db)
   db.execute("DELETE FROM person_birthday WHERE member='sky'")
   db.execute("INSERT INTO person_birthday VALUES('sky','2001')")
   db.execute("ALTER TABLE person_birthday ADD COLUMN extra TEXT DEFAULT 'later'")
   self.assertEqual(first,pb.proof(db))
   with self.assertRaisesRegex(rc.BackupFault,'newer.*2'):
    rc.verify_processing(db,{'processing':dict(first,version=2)})
   db.execute(f'PRAGMA user_version={SCHEMA_VERSION+1}')
   with self.assertRaisesRegex(rc.BackupFault,'newer.*'+str(SCHEMA_VERSION+1)):
    rc.verify_processing(db,{'processing':first})

 def test_restore_checks_recorded_choices_including_the_safety_switch(self):
  from hosting import processing_backup as pb
  import restore_check as rc
  cases=[
   ("INSERT INTO removed_photos VALUES('p','x','{}','now')","UPDATE removed_photos SET sha='y'"),
   ("INSERT INTO photo_dates VALUES('e','p','e','2000-01-01')","UPDATE photo_dates SET day='2000-01-02'"),
   ("INSERT INTO favourites VALUES('p','now')","UPDATE favourites SET photo='q'"),
   ("INSERT INTO import_hidden VALUES('b','p','t')","UPDATE import_hidden SET photo='q'"),
   ("INSERT INTO upload_files VALUES('u','b','c','x','hash','document','{}')","UPDATE upload_files SET status='dismissed' WHERE id='u'"),
   ("INSERT OR IGNORE INTO privacy_gate VALUES(1)","DELETE FROM privacy_gate"),
   ("INSERT INTO scene_review(batch,choice) VALUES('b',1)","UPDATE scene_review SET choice=2"),
   ("INSERT INTO review_items(kind,photo,score,source,state,created_at) VALUES('document','p',1,'x','kept','now')",
    "UPDATE review_items SET decided_at='then',admin='editor'"),
   ("INSERT INTO photo_hold VALUES('p','manual','test','now','then')","UPDATE photo_hold SET released='later'")]
  with self.server.store.connect() as db:
   for setup,change in cases:
    with self.subTest(change=change):
     db.execute(setup)
     before=pb.proof(db)
     db.execute(change)
     with self.assertRaisesRegex(rc.Mismatch,'holds' if 'photo_hold' in change else 'decisions'):
      rc.verify_processing(db,{'processing':before})
   for name in ('privacy_gate','removed_photos','photo_dates','import_hidden'):
    db.execute('DROP TABLE '+name)
   self.assertTrue(pb.proof(db)['decisionsSHA256'])
 def test_bulk_scores_never_list_the_originals_directory(self):
  from hosting import document_rounds
  worker=document_rounds.Documents(self.server.admin)
  original=self.server.uploads.root/'originals'
  ident='c'*32
  entry={'src':'/media/a.jpg'}
  with patch.object(Path,'glob',side_effect=AssertionError('unexpected full directory scan')):
   for ext in ('jpg','png','heic','webp'):
    p=original/(ident+'.'+ext)
    p.write_bytes(b'example')
    self.assertEqual(worker.paths('upload-'+ident,entry)[1],p)
    p.unlink()
   self.assertIsNone(worker.paths('upload-'+ident,entry)[1])
   self.assertIsNone(worker.paths('upload-../invalid',entry)[1])

 def test_rebuild_commits_cannot_starve_the_final_training_answer(self):
  from queue import Queue
  from hosting import document_rounds,training
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  store.processing_handlers.clear()
  worker=document_rounds.Documents(admin)
  with opened(admin.store.db) as db:
   card=training.Card(('photo-a',),'border',.5,'event')
   training.save_round(db,'documents',1,'Fern',[(card,'border')])
   q=training.pending(db,'documents')[0][0]
  # Commit one background checkpoint at each snapshot, unless the request
  # has priority. The blocked checkpoint must see the committed answer.
  work=Queue()
  commits=[]
  def rebuild():
   while (done:=work.get(timeout=10)) is not None:
    lock=store.processing_commit
    owns=lock.acquire(blocking=False)
    if not owns:
     done.set()
     if not lock.acquire(timeout=5):return
    try:
     with opened(admin.store.db,timeout=.5) as db:
      commits.append(db.execute('SELECT closed IS NOT NULL FROM training_round').fetchone()[0])
      db.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,?)',('photo-a',len(commits)))
    finally:
     lock.release()
     done.set()
  background=threading.Thread(target=rebuild)
  original=worker.snapshot
  def during(*args):
   view=original(*args)
   done=threading.Event()
   work.put(done)
   self.assertTrue(done.wait(5))
   return view
  background.start()
  try:
   with patch.object(worker,'snapshot',during):
    status,result=self.request('/api/admin/training/documents/answer',
       dict(retry='during-rebuild',revision=0,question=q,answer='document'))
  finally:
   work.put(None)
   background.join(6)
  self.assertFalse(background.is_alive())
  self.assertEqual(status,200,result)
  self.assertTrue(result['closed'])
  self.assertEqual(commits,[1])

 def test_document_close_retries_before_writing_and_logs_the_actual_hold(self):
  from hosting import document_rounds,training
  self.server.uploads.processing_handlers.clear()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  admin.actor.name='Fern'
  cards=[training.Card(('photo-'+n,),'border',.5,'event') for n in 'abc']
  admin.store.review_add([dict(kind='document',photo=c.photos[0],score=.5) for c in cards],'starter')
  worker.extract=lambda *_:{'lines':1}
  for c in cards:worker.score(c.photos[0],admin.review_index()[c.photos[0]][1])
  with opened(admin.store.db) as db:
   with db:
    for why in ('manual','documents'):
     admin.decide_holds(db,admin.store.events(),why,{'photo-c'},set(),'editor')
    training.save_round(db,'documents',1,'Fern',[(c,'border') for c in cards])
   def send(n,answer,action='answer'):
    q=training.pending(db,'documents')[0][0]
    with db:
     return training.request(admin,db,'documents/'+action,True,
      dict(retry='r'+str(n),revision=n,question=q,answer=answer))[1]
   send(0,'ordinary')
   send(1,'','back')
   send(2,'document')
   send(3,'screenshot')
   self.assertEqual(Store.active_holds(db),{'photo-c'})
   original=admin.store.events
   attempts=[]
   def snapshot():
    self.assertFalse(db.in_transaction)
    result=original()
    if not attempts:
     with opened(admin.store.db,timeout=.1) as other:
      other.execute("UPDATE review_items SET score=.4 WHERE photo='photo-a'")
    attempts.append(True)
    return result
   def check(*args,**kwargs):
    self.assertFalse(db.in_transaction)
    return cache_read(*args,**kwargs)
   cache_read=worker.cache.all
   with patch.object(admin.store,'events',snapshot),patch.object(worker.cache,'all',check):
    self.assertTrue(send(4,'ordinary')['closed'])
   self.assertGreaterEqual(len(attempts),2)
   self.assertEqual(Store.active_holds(db),{'photo-a','photo-b','photo-c'})
   self.assertEqual(db.execute("SELECT after FROM training_action WHERE object_id='photo-c' ORDER BY rowid DESC LIMIT 1").fetchone(),('true',))
   self.assertEqual(db.execute("SELECT count(*) FROM review_items WHERE decided_at IS NOT NULL AND admin='Fern'").fetchone(),(3,))
   self.assertEqual(db.execute("SELECT count(*) FROM admin_log WHERE action IN ('review-keep','review-hide') AND admin='Fern'").fetchone(),(3,))
   with patch.object(admin.store,'events',snapshot),db:
    training.request(admin,db,'documents/restore',True,dict(revision=5,version=1,retry='restore'))

 def test_document_errors_skip_one_file_and_rescore_only_gaps(self):
  import subprocess
  from hosting import document_rounds,processing,training
  self.server.uploads.processing_handlers.clear()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  uploads=self.server.uploads
  uploads.available=uploads.document_check=True
  uploads.ocr_function=None
  original=worker.model
  uploads.document_failed=True
  self.assertEqual(worker.model,original)
  uploads.document_failed=False
  checked=[]
  def read(path,original):
   checked.append(path.stem)
   if path.stem=='b':raise subprocess.TimeoutExpired('reader',1)
   return {'dense':1}
  worker.extract=read
  with opened(admin.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    processing.enqueue(db,'rescore-all','documents','round:fixture','1',['photo-a','photo-b','photo-c'])
   for _ in range(8):
    if not processing.work(db,{'documents':worker}):break
   self.assertEqual(checked,['a','b','c'])
   self.assertEqual(db.execute("SELECT state FROM processing_job WHERE retry='round:fixture'").fetchone(),('done',))
   self.assertTrue(training.pending(db,'documents'))
   self.assertEqual(set(worker.cached()),{'photo-a','photo-c'})
   self.assertEqual(training.dashboard(db,admin)['modules'][0]['unreadable'],1)
   self.assertEqual(worker.request(db).photos,('photo-b',))
   worker.extract=lambda *_:{'lines':4}
   worker.score('photo-b',admin.review_index()['photo-b'][1])
   self.assertEqual(training.dashboard(db,admin)['modules'][0]['unreadable'],0)
   self.assertLessEqual(len(worker.request(db).photos),1)
   entry=admin.review_index()['photo-a'][1]
   path=admin.file_of(entry,'full')
   path.write_bytes(b'damaged')
   worker.extract=document_rounds.Documents.extract.__get__(worker)
   worker.score('photo-a',entry)
   path.unlink()
   worker.score('photo-a',entry)
   self.assertEqual(set(worker.cached()),{'photo-b','photo-c'})
   with patch.object(document_rounds.uploads,'ocr',side_effect=subprocess.TimeoutExpired('reader',1)):
    with self.assertRaises(subprocess.TimeoutExpired):worker.extract(self.root/'media/b.jpg',None)
   self.assertFalse(uploads.checking_documents)
   self.assertEqual(worker.model,original)
   with patch.object(document_rounds.uploads,'ocr',return_value={}):worker.extract(self.root/'media/c.jpg',None)
   self.assertTrue(uploads.checking_documents)
   uploads.reader_version='upgraded'
   self.assertNotEqual(worker.model,original)
   self.assertFalse(worker.cached())

 def test_document_features_follow_the_file_and_detector(self):
  from hosting import document_rounds
  admin=self.server.admin
  self.server.uploads.processing_handlers.clear()
  worker=document_rounds.Documents(admin)
  name='photo-a'
  index=admin.review_index()
  entry=index[name][1]
  path=admin.file_of(entry,'full')
  def replace(path,source):
   path.write_bytes(album_jpeg('b'))
   return {'dense':1}
  worker.extract=replace
  with self.assertRaises(FileExistsError):worker.score(name,entry)
  worker.extract=lambda *_:{'dense':0}
  worker.score(name,entry)
  self.assertEqual(worker.cached([name],index),{name:{'dense':0}})
  with patch.object(document_rounds.Documents,'model','other'):
   self.assertEqual(worker.cached(),{})
  path.write_bytes(album_jpeg('c'))
  self.assertEqual(worker.cached([name],index),{})
  worker.score(name,entry)
  path.unlink()
  self.assertEqual(worker.cached(),{})

 def test_document_round_restarts_and_returns_only_its_hold_after_restore(self):
  from contextlib import closing
  import restore_check,shutil
  from hosting import processing,training,document_rounds
  from hosting.shared_edits import Backup,Admin
  admin=self.server.admin
  # The worker is driven explicitly, so the snapshot always lands between two answers.
  self.server.uploads.processing_handlers.clear()
  worker=document_rounds.Documents(admin)
  scores={'a':dict(dense=1),'b':dict(clock=1),'c':dict(lines=8)}
  worker.extract=lambda path,original:scores[path.stem]
  handlers={'documents':worker}
  self.login()
  api='/api/admin/training/documents'
  with closing(admin.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    admin.decide_holds(db,admin.store.events(),'documents',{'photo-a','photo-b'},set(),'review')
    admin.decide_holds(db,admin.store.events(),'manual',{'photo-b'},set(),'editor')
   self.assertIsNone(self.request(api+'/round')[1]['round'])
   self.assertFalse(processing.work(db,handlers))
   self.assertTrue(self.request(api+'/more',dict(revision=0,retry='start'))[1]['running'])
   module=self.request('/api/admin/training')[1]['modules'][0]
   self.assertEqual((module['running'],module['progress']),(True,dict(done=0,total=3)))
   selected=[]
   sampler=training.select
   def while_sampling(cards, seen):
    with opened(admin.store.db,timeout=.15) as second:
     second.execute('BEGIN IMMEDIATE')
     selected.append(True)
    yield from sampler(cards,seen)
   with patch.object(training,'select',side_effect=while_sampling):
    while processing.work(db,handlers):pass
   self.assertTrue(selected)
   card=self.request(api+'/round')[1]
   self.assertEqual(card['total'],2)
   self.assertTrue(card['question']['private'])
   self.assertEqual(self.request('/api/admin/training/photo/'+card['question']['photos'][0]+'/preview',raw=True)[0],200)
   first=dict(retry='first',revision=card['revision'],question=card['question']['id'],answer='ordinary')
   self.assertEqual(self.request(api+'/answer',first)[0],200)
   with patch.object(admin,'who',return_value='Fern'):
    self.assertEqual(self.request(api+'/answer',dict(first,retry='second'))[0],409)
   self.assertEqual(Store.active_holds(db),{'photo-a','photo-b'})
   with patch.object(admin,'who',return_value='Fern'):
    second=self.request(api+'/round')[1]
  self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  self.assertEqual(restore_check.rehearse(self.copy(),self.folder)['totalPhotos'],1)
  saved=json.loads((self.copy()/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
  restored=self.folder/'clean.sqlite3'
  shutil.copyfile(self.copy()/'database'/saved['database'],restored)
  store=Store(self.root,restored)
  Backup(store).initialize_generation()
  again=Admin(store,self.password_file)
  again.actor.name='Fern'
  worker=document_rounds.Documents(again)
  worker.extract=lambda path,original:scores[path.stem]
  with closing(store.connect()) as db:
   from hosting import processing_backup
   processing_backup.rebuild(again)
   while processing.work(db,{'documents':worker}):pass
   with db:self.assertEqual(training.request(again,db,'documents/round',False,{}),(200,second))
   final=dict(retry='last',revision=second['revision'],question=second['question']['id'],answer='ordinary')
   with db:status,result=training.request(again,db,'documents/answer',True,final)
   self.assertEqual((status,result['closed']),(200,True))
   with db:self.assertEqual(training.request(again,db,'documents/answer',True,final),(status,result))
   self.assertEqual(Store.active_holds(db),{'photo-b'})
   self.assertEqual(again.hidden_ids(),{'photo-b'})
   while processing.work(db,{'documents':worker}):pass
   self.assertEqual(db.execute('SELECT state FROM training_run').fetchone(),('done',))
   self.assertEqual(db.execute("SELECT answers FROM training_rule WHERE version=2").fetchone(),(2,))

 def test_processing_snapshot_is_private_and_resumes_once_without_models(self):
  self.server.uploads.processing_handlers.clear()
  import restore_check as rc,shutil
  from contextlib import closing
  from hosting import processing as q,training_journal as j
  from hosting.shared_edits import Backup
  self.hide(['photo-c'])
  with closing(self.server.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    run=j.start(db,'documents',['photo-a','photo-b'])
   first=q.take(db,{('run','documents')},limit=1)
   def save(con,key):j.record(con,'documents','hold',key,'suggest',False,True,run=run,expected=0)
   self.assertTrue(q.finish(db,first,lambda con:save(con,'photo-a')))
   old=q.take(db,{('run','documents')},limit=1)
  self.keeper.set_folder(str(self.folder))
  self.assertTrue(self.keeper.run()['ok'])
  marker=self.copy()/'ALBUM-BACKUP.json'
  saved=json.loads(marker.read_text(encoding='utf-8'))
  self.assertEqual((saved['version'],saved['processing']['version']),(2,1))
  self.assertNotIn('photo-a',str(saved['processing']))
  self.assertFalse(any(p.name.endswith(('.people.sqlite3','.screening.sqlite3')) for p in self.copy().rglob('*')))
  self.assertEqual(rc.rehearse(self.copy(),self.folder)['totalPhotos'],2)
  for change in ('remove','digest'):
   bad=json.loads(json.dumps(saved))
   if change=='remove':bad.pop('processing')
   else:bad['processing']['decisionsSHA256']='0'*64
   marker.write_text(json.dumps(bad),encoding='utf-8')
   with self.assertRaises(rc.BackupFault):rc.rehearse(self.copy(),self.folder)
  restored=self.folder/'clean.sqlite3'
  shutil.copyfile(self.copy()/'database'/saved['database'],restored)
  store=Store(self.root,restored)
  with closing(store.connect()) as db:
   self.assertEqual(set(Store.active_holds(db)),{'photo-c'})
   self.assertIsNone(q.take(db,{('run','documents')}))
   Backup(store).initialize_generation()
   self.assertFalse(q.finish(db,old,self.fail))
   part=q.take(db,{('run','documents')},limit=1)
   self.assertEqual(part.photos,('photo-b',))
   self.assertTrue(q.finish(db,part,lambda con:save(con,'photo-b')))
   self.assertIsNone(q.take(db,{('run','documents')}))
   self.assertEqual(db.execute('SELECT count(*) FROM training_action WHERE run=?',(run,)).fetchone()[0],2)
   self.assertEqual(db.execute("SELECT state FROM training_run WHERE id=?",(run,)).fetchone()[0],'done')
   from hosting import processing_backup as pb
   from hosting.shared_edits import Admin
   fresh=Admin(store,None)
   pb.rebuild(fresh);pb.rebuild(fresh)
   self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='rescore-all'").fetchone()[0],3)
   self.assertFalse(db.execute("SELECT 1 FROM processing_item WHERE photo='photo-c'").fetchone())

 def test_existing_family_decisions_are_covered_even_if_counts_do_not_change(self):
  from hosting import processing_backup as pb
  cases=[
   ("INSERT INTO person_birthday VALUES('sky','2000')","UPDATE person_birthday SET born='2001'"),
   ("INSERT INTO person_check VALUES(1,1,'photo-a','sky',1,'x',1,'yes')","UPDATE person_check SET result='no'"),
   ("INSERT INTO series(id,event,photos,state,created_at,kept) VALUES('s','event','[]','done','now','[]')",
    "UPDATE series SET kept='[\"photo-b\"]'"),
   ("INSERT INTO admin_purged VALUES('photo-c','event','old','now')","UPDATE admin_purged SET photo='photo-b'"),
   ("INSERT INTO edits VALUES('event','{}',1,'now')","UPDATE edits SET payload='{\"deleted\":true}'")]
  with self.server.store.connect() as db:
   for setup,change in cases:
    with self.subTest(change=change):
     db.execute(setup)
     before=pb.proof(db)['decisionsSHA256']
     db.execute(change)
     self.assertNotEqual(pb.proof(db)['decisionsSHA256'],before)

 def test_original_recurring_face_schema_protects_the_selected_photo(self):
  from hosting import processing_backup as pb,shared_edits
  import restore_check as rc
  from contextlib import closing
  with closing(sqlite3.connect(':memory:')) as db:
   with patch.object(shared_edits,'SCHEMA_VERSION',10),db:
    Store.upgrade(db)
    db.execute("INSERT INTO person_other VALUES(1,'photo-a','sky','later','',1)")
   saved={'processing':pb.proof(db)}
   with db:Store.upgrade(db)
   self.assertEqual(rc.verify_processing(db,saved,10),saved['processing'])
   db.execute("UPDATE person_other SET photo='photo-b'")
   with self.assertRaises(rc.Mismatch):rc.verify_processing(db,saved,10)

 def test_processing_proof_stays_bound_to_the_source_schema_after_an_upgrade(self):
  from hosting import processing_backup as pb,shared_edits
  import restore_check as rc
  from contextlib import closing
  for source in range(pb.FIRST_SCHEMA,shared_edits.SCHEMA_VERSION):
   with self.subTest(source=source),closing(sqlite3.connect(':memory:')) as db:
    with patch.object(shared_edits,'SCHEMA_VERSION',source),db:
     Store.upgrade(db)
     db.execute("INSERT INTO person_choice VALUES(1,'photo-a','confirm','member',1,'','now','{}')")
    saved={'processing':pb.proof(db)}
    self.assertEqual(rc.verify_processing(db,saved),saved['processing'])
    with db:Store.upgrade(db)
    self.assertEqual(rc.verify_processing(db,saved,source),saved['processing'])
    db.execute("UPDATE person_choice SET photo='photo-b'")
    with self.assertRaises(rc.Mismatch):rc.verify_processing(db,saved,source)

 def test_decision_identity_changes_with_constant_totals_and_old_source_is_allowed(self):
  import restore_check as rc
  from hosting import processing_backup as pb
  with self.server.store.connect() as db:
   db.execute("INSERT INTO person_choice VALUES(1,'photo-a','confirm','member',1,'','now','{}')")
   first=pb.proof(db)
   db.execute("UPDATE person_choice SET photo='photo-b'")
   self.assertNotEqual(first['decisionsSHA256'],pb.proof(db)['decisionsSHA256'])
   with self.assertRaises(rc.BackupFault):rc.verify_processing(db,{'processing':first})
  db=sqlite3.connect(':memory:');self.addCleanup(db.close)
  db.execute('PRAGMA user_version=2')
  self.assertIsNone(rc.verify_processing(db,{}))

def make_restore_source(source,drive,empty,folded,no_default,empty_media):
 """Build and back up the fictional source in a short-lived service process."""
 import restore_check
 tempfile.tempdir=str(source)
 def write(path,value):
  path.write_text(json.dumps(value),encoding='utf-8')
 web=source/'web';assets=web/'assets';assets.mkdir(parents=True)
 (web/'media').mkdir()
 if not empty_media:
  for n in 'abc':(web/'media'/f'{n}.jpg').write_bytes(album_jpeg(n))
 (web/'index.html').write_text('<html data-album-url="/assets/book.json">',encoding='utf-8')
 photos=[{'id':f'frame-{n}','src':f'/media/{n}.jpg','date':'2024-01-02T10:00:00'} for n in 'abc']
 event={'id':'winter','title':'Snow','start':'2024-01-02','end':'2024-01-02','cover':'frame-a','photos':photos}
 # The decoy has exactly the same number of events and visible photos.
 for book,year,hidden in [('book','winter','c'),('manifest','decoy','b')]:
  write(assets/(book+'.json'),{'schema':2,'years':[] if empty and book=='book' else
             [{'year':'2024','url':'/assets/'+year+'.json'}]})
  write(assets/(year+'.json'),{'events':[{**event,'hiddenPhotos':['frame-'+hidden]}]})
 if no_default:(assets/'manifest.json').unlink()
 db=source/'edits.sqlite3'
 if folded:
  if not archive_fold(web,db,apply=True)['applied']:raise AssertionError('Fixture archive was not folded')
  (assets/'book.json').unlink();(assets/'winter.json').unlink()
 server=serve(web,db,0,uploads=True)
 thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
 try:
  keeper=server.backup;keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  keeper.set_folder(str(drive))
  expected=restore_check.totals(db,server.server_port)
  result=keeper.run()
  if not result['ok']:raise AssertionError(result['error'])
 finally:
  server.shutdown();thread.join();server.server_close();server.uploads.close()
 return expected

class RestoreFromBackupTests(unittest.TestCase):
 """Run the actual checker on the backup after the original service tree has gone."""
 def setUp(self):
  import restore_check
  from hosting import shared_edits
  if not hasattr(shared_edits,'BACKUP_VERSION') or not hasattr(restore_check,'archive_choice'):
   self.skipTest('The versioned backup writer and restore reader must both be installed for this integration test')
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.base=Path(self.tmp.name).resolve()
  self.scratch=self.base/'scratch';self.scratch.mkdir()
  self.drive=self.base/'drive';self.drive.mkdir()
  self.backup=self.drive/'album-backup';self.mark=self.backup/'ALBUM-BACKUP.json'

 def write(self,path,value):
  path.write_text(json.dumps(value),encoding='utf-8')

 def prepare(self,empty=False,folded=False,no_default=False,empty_media=False):
  import hashlib,subprocess,sys
  # The source process must exit before its database is deleted. Otherwise Windows
  # may still see SQLite handles even after the HTTP and upload threads have stopped.
  command=('import sys,json; from pathlib import Path; sys.path.insert(0,sys.argv[1]); '
           'from test_backup_restore import make_restore_source; '
           'print(json.dumps(make_restore_source(Path(sys.argv[2]),Path(sys.argv[3]),*json.loads(sys.argv[4]))))')
  with tempfile.TemporaryDirectory(dir=self.base) as temp:
   result=subprocess.run([sys.executable,'-I','-B','-c',command,str(Path(__file__).resolve().parent),
                          temp,str(self.drive),json.dumps([empty,folded,no_default,empty_media])],capture_output=True,timeout=90)
   self.assertEqual(result.returncode,0,result.stderr)
   self.expected=json.loads(result.stdout)
   self.assertTrue((Path(temp)/'edits.sqlite3').is_file())
  self.assertFalse(Path(temp).exists())
  self.assertFalse((self.backup/'site/index.html').exists())
  self.record=json.loads(self.mark.read_text(encoding='utf-8'))
  self.assertEqual(self.record['version'],2)
  self.assertEqual(self.record['counts'],self.expected)
  self.assertEqual(self.expected['totalPhotos'],0 if empty else 2)
  self.assertEqual(self.expected['totalEvents'],0 if empty else 1)
  for key,ids in [('visibleSHA256',['frame-a','frame-b']),('hiddenSHA256',['frame-c'])]:
   self.assertEqual(self.record[key],hashlib.sha256(json.dumps([] if empty else ids,separators=(',',':')).encode('ascii')).hexdigest())

 def drill(self,*args,errors=(),exit_code=0):
  import subprocess,sys
  marker=self.mark.read_bytes()
  cmd=[sys.executable,'-I','-B',str(Path(__file__).resolve().parent/'restore_check.py'),
       '--backup',str(self.backup),'--scratch',str(self.scratch),*args]
  result=subprocess.run(cmd,capture_output=True,timeout=90)
  self.assertEqual(self.mark.read_bytes(),marker)
  self.assertEqual(list(self.scratch.iterdir()),[])
  for private in [b'frame-',b'book.json',b'winter.json',self.record.get('visibleSHA256','private').encode('ascii')]:
   self.assertNotIn(private,result.stdout+result.stderr)
  if errors:
   self.assertNotEqual(result.returncode,0)
   self.assertEqual(result.stdout,b'')
   for word in errors:self.assertIn(word,result.stderr)
  else:
   self.assertEqual(result.returncode,exit_code,result.stderr)
   self.assertEqual(json.loads(result.stdout),self.expected)
  return result.stderr

 def test_full_media_drill_accepts_an_explicit_empty_list(self):
  import os
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):self.prepare(empty=True,empty_media=True)
  self.assertEqual(self.record['mediaSHA256'],'')
  self.drill('--verify-media')

 def test_full_media_drill_refuses_colliding_scratch_paths(self):
  import os,restore_check as rc,shutil
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):self.prepare()
  copy=shutil.copyfile
  def collide(source,target):
   copy(source,target)
   if source.parent==self.backup/'site/media':
    # Simulate another filename resolving to the file just written on this volume.
    for name in ('a.jpg','b.jpg','c.jpg'):
     if name!=source.name:target.with_name(name).write_bytes(b'collision')
  with patch.object(shutil,'copyfile',collide),patch('sys.stderr',new=io.StringIO()):
   with self.assertRaisesRegex(rc.DrillFailure,'collide'):
    rc.rehearse(self.backup,self.scratch,verify_media=True)
  self.assertEqual(list(self.scratch.iterdir()),[])

 def test_full_media_drill_detects_silent_damage_and_records_only_a_private_result(self):
  import base64,hashlib,os
  with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):self.prepare(folded=True)
  args=('--verify-media','--report-dir',str(self.base))
  report=self.base/'.ourdays-drill.json'
  stderr=self.drill(*args)
  self.assertTrue(stderr.startswith(b'Estimated extra media check time'))
  self.assertIn(b'100 MiB/s',stderr)
  passed=json.loads(report.read_bytes())
  self.assertEqual((passed['state'],passed['mediaRequested']),('passed',True))
  self.assertEqual(passed['proof'],hashlib.sha256(self.mark.read_bytes()).hexdigest())
  photo=self.backup/'site/media/c.jpg' # hidden
  saved=photo.read_bytes()
  # Change the low byte of the JFIF horizontal density, leaving the picture readable.
  if HAVE_IMAGES:self.assertEqual(saved[6:11],b'JFIF\x00')
  pos=13 if HAVE_IMAGES else 0
  photo.write_bytes(saved[:pos]+bytes([saved[pos]^2])+saved[pos+1:])
  changed=photo.read_bytes()
  self.assertEqual(len(changed),len(saved))
  self.assertNotEqual(changed,saved)
  if HAVE_IMAGES:
   # A fresh index may have to decode the photo even without a digest check.
   from PIL import Image
   with Image.open(photo) as image:image.load()
  self.assertEqual(self.drill(),b'') # no extra hash pass unless requested
  stderr=self.drill(*args,errors=(b'Media digest mismatch',))
  self.assertTrue(stderr.startswith(b'Estimated extra media check time'))
  self.assertNotIn(b'c.jpg',stderr+report.read_bytes())
  failed=json.loads(report.read_bytes())
  self.assertEqual(failed,dict(passed,state='failed',at=failed['at']))
  photo.write_bytes(saved)
  renamed=photo.with_name('orphan.jpg');photo.rename(renamed)
  self.drill(*args,errors=(b'Media digest mismatch',))
  renamed.rename(photo)
  packed=base64.b64decode(self.record['mediaSHA256'])
  for bad in (b'',packed[:-32],packed+packed[:32],packed[:32]+packed[:32]+packed[64:]):
   self.write(self.mark,{**self.record,'mediaSHA256':base64.b64encode(bad).decode('ascii')})
   self.drill(*args,errors=(b'Media digest mismatch',))
  self.write(self.mark,self.record);photo.unlink()
  self.drill(*args,errors=(b'Media digest mismatch',))

 def test_no_full_media_pass_without_a_list_even_for_an_explicit_legacy_catalog(self):
  import os
  with patch.dict(os.environ):
   os.environ.pop('OURDAYS_BACKUP_MEDIA_DIGESTS',None)
   self.prepare()
  self.assertNotIn('mediaSHA256',self.record)
  self.drill('--verify-media',errors=(b'No media digest list',))
  for key in ('version','archive','counts','visibleSHA256','hiddenSHA256'):self.record.pop(key)
  self.write(self.mark,self.record)
  self.drill('--verify-media','--catalog','/assets/book.json',errors=(b'No media digest list',))

 def test_nonstandard_catalog_and_mismatched_count(self):
  self.prepare(no_default=True)
  self.assertEqual(self.record['archive']['path'],'/assets/book.json')
  self.drill()
  self.record['counts']['answers']+=1;self.write(self.mark,self.record)
  self.drill(errors=(b'answers',))

 def test_swapping_visibility_with_equal_totals_is_rejected(self):
  import restore_check
  self.prepare()
  # Make all catalog file checks agree with the wrong selection. The two
  # independently recorded ID sets must still catch the swap.
  assets=self.backup/'site/assets'
  self.record['archive']={'mode':'files','path':'/assets/manifest.json',
   'sha256':restore_check.digest(assets/'manifest.json'),
   'years':{'/assets/decoy.json':restore_check.digest(assets/'decoy.json')}}
  self.write(self.mark,self.record)
  self.drill(errors=(b'visible photos',b'hidden photos'))

 def test_empty_first_archive(self):
  self.prepare(empty=True)
  self.assertEqual(self.record['archive']['years'],{})
  self.drill()

 def test_database_archive_ignores_stale_catalog(self):
  self.prepare(folded=True)
  self.assertEqual(self.record['archive'],{'mode':'database'})
  self.drill()

 def test_missing_year_stops_even_when_totals_on_disk_match(self):
  self.prepare()
  year=self.backup/'site/assets/winter.json'
  year.rename(year.with_name('orphan.json'))
  self.drill(errors=(b'year file',))

 def test_legacy_record_requires_the_explicit_catalog(self):
  self.prepare()
  for key in ('version','archive','counts','visibleSHA256','hiddenSHA256'):self.record.pop(key)
  self.write(self.mark,self.record)
  self.drill(errors=(b'--catalog',))
  self.assertIn(b'Older backup',self.drill('--catalog','/assets/book.json','--report-dir',str(self.base),exit_code=3))
  self.assertEqual(json.loads((self.base/'.ourdays-drill.json').read_bytes())['state'],'unverified')
