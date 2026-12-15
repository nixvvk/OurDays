import json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import serve,Store
class ProcessingQueueTests(unittest.TestCase):
 def setUp(self):
  from hosting import processing
  from contextlib import closing
  root=self.enterContext(tempfile.TemporaryDirectory())
  self.store=Store(root,Path(root)/'test.db')
  self.db=self.enterContext(closing(self.store.connect()))
  self.queue=processing

 def submit(self,key='one',version='1',ids=('p1','p2','p3')):
  with self.db:
   self.db.execute('BEGIN IMMEDIATE')
   return self.queue.enqueue(self.db,'run','documents',key,version,ids)

 def test_restore_failure_releases_waiting_run_and_reports_the_wait(self):
  db,q=self.db,self.queue
  run={('run','documents')}
  handlers=run|{('rescore-all','documents')}
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.enqueue(db,'rescore-all','documents','restore:x','v1',['p1'])
  self.submit()
  for _ in range(3):
   part=q.take(db,handlers)
   self.assertEqual(part.kind,'rescore-all')
   self.assertEqual(q.progress(db,handlers)['blockedModules'],['documents'])
   q.finish(db,part,None)
  progress=q.progress(db,handlers)
  self.assertEqual((progress['failed'],progress['blocked']),(1,0))
  self.assertEqual(q.take(db,handlers).kind,'run')

 def test_restore_unavailable_on_this_machine_does_not_block(self):
  db,q=self.db,self.queue
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.enqueue(db,'rescore-all','documents','restore:x','v1',['p1'])
  self.submit()
  available={('run','documents'),('rescore-all','faces')}
  self.assertEqual(q.progress(db,available),{'queued':2})
  self.assertEqual(q.take(db,available).kind,'run')

 def test_retry_expiry_restart_and_atomic_progress(self):
  job=self.submit()
  self.assertEqual(self.submit(),job)
  with self.assertRaises(ValueError):self.submit(ids=('p4',))
  q=self.queue
  first=q.take(self.db,{('run','documents')},limit=2,clock=1)
  self.assertEqual(first.photos,('p1','p2'))
  self.assertIsNone(q.take(self.db,{('run','documents')},clock=2))
  replacement=q.take(self.db,{('run','documents')},limit=2,clock=400)
  self.assertEqual(replacement.photos,('p1',))
  self.assertFalse(q.finish(self.db,first,self.fail,clock=401))
  def apply(db):
   self.assertTrue(db.in_transaction)
   db.execute("INSERT INTO settings VALUES('result','1','now')")
  self.assertTrue(q.finish(self.db,replacement,apply,clock=401))
  self.assertFalse(q.finish(self.db,replacement,self.fail,clock=402))
  from contextlib import closing
  with closing(Store(self.store.webroot,self.store.db).connect()) as db:
   last=q.take(db,{('run','documents')},clock=403)
   self.assertEqual(last.photos,('p2','p3'))
   self.assertTrue(q.finish(db,last,lambda db:None,clock=404))
   self.assertIsNone(q.take(db,{('run','documents')},clock=405))
   self.assertEqual(q.progress(db),{'done':1})
  self.assertEqual(self.submit(),job)

 def test_restore_fences_snapshot_and_expired_worker(self):
  q=self.queue
  self.submit()
  task=q.take(self.db,{('run','documents')},clock=1)
  with self.db:self.db.execute("INSERT INTO settings VALUES('restore.pending','true','now')")
  self.assertFalse(q.finish(self.db,task,self.fail,clock=2))
  self.assertIsNone(q.take(self.db,{('run','documents')},clock=3))
  from hosting.shared_edits import Backup
  Backup(self.store).initialize_generation()
  self.assertFalse(q.finish(self.db,task,self.fail,clock=4))
  fresh=q.take(self.db,{('run','documents')},clock=4)
  self.assertNotEqual(fresh.epoch,task.epoch)
  self.assertEqual(fresh.photos,task.photos)

 def test_priority_and_input_version(self):
  self.submit()
  q=self.queue
  with self.db:
   self.db.execute("CREATE TABLE upload_files(status TEXT)")
   self.db.execute("INSERT INTO upload_files VALUES('queued')")
  self.assertIsNone(q.take(self.db,{('run','documents')}))
  with self.db:self.db.execute("UPDATE upload_files SET status='published'")
  task=q.take(self.db,{('run','documents')})
  with self.db:q.invalidate(self.db,('other',))
  with self.db:q.invalidate(self.db,('p2',))
  self.assertFalse(q.finish(self.db,task,self.fail))
  self.assertEqual(q.progress(self.db),{'stale':1})
  self.assertIsNone(q.take(self.db,{('run','documents')}))

 def test_removed_photo_fences_its_lease_but_other_photos_finish_in_order(self):
  q,db=self.queue,self.db
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.published(db,['a','b','c','d'])
  handlers=set(q.STAGES)
  first=q.take(db,handlers,limit=1)
  self.assertEqual(first.photos,('upload-a',))
  self.assertTrue(q.finish(db,first,lambda db:None))
  old=q.take(db,handlers)
  with db:q.invalidate(db,['upload-b'])
  self.assertFalse(q.finish(db,old,self.fail))
  next_part=q.take(db,handlers)
  self.assertIsNotNone(next_part)
  self.assertEqual((next_part.module,next_part.photos),('documents',('upload-c','upload-d')))
  # A second deletion before commit must invalidate only the removed input.
  with db:db.execute("INSERT INTO admin_purged VALUES('upload-c','sample','upload','today')")
  self.assertFalse(q.finish(db,next_part,self.fail))
  for module in q.STAGES:
   work=q.take(db,handlers)
   self.assertEqual((work.module,work.photos),(module,('upload-d',) if module=='documents' else ('upload-a','upload-d')))
   self.assertTrue(q.finish(db,work,lambda db:None))
  self.assertIsNone(q.take(db,handlers))
  self.assertEqual(q.progress(db),{'done':5,'stale':10})

 def test_hold_move_merge_date_and_people_fence_just_the_current_inputs(self):
  import sqlite3
  from hosting.uploads import UploadStore
  from contextlib import closing
  # Check deterministic close even on systems that allow deleting an open file.
  schema_connection=self.enterContext(closing(sqlite3.connect(self.store.db)))
  with patch.object(UploadStore,'connect',return_value=schema_connection):
   uploads=UploadStore(self.store.webroot,self.store.db,start_worker=False)
  self.addCleanup(uploads.close)
  with self.assertRaises(sqlite3.ProgrammingError):schema_connection.execute('SELECT 1')
  db,q=self.db,self.queue
  with db:
   for name in ('one','two'):
    db.execute('INSERT INTO upload_events VALUES(?,?)',(name,json.dumps({'photos':[{'id':'p1' if name=='one' else 'p3'}]})))
  self.submit(ids=['p1'])
  def race(operation):
   old=q.take(db,{('run','documents')})
   self.assertIsNotNone(old)
   with db:operation()
   self.assertFalse(q.finish(db,old,self.fail))
  race(lambda:self.store.hold(db,{'p1'},'manual','admin'))
  race(lambda:self.store.release(db,{'p1'},'manual'))
  race(lambda:db.execute("INSERT INTO photo_dates VALUES('one','p1','two','2023-08-01')"))
  race(lambda:db.execute("UPDATE upload_timeline SET payload=json_set(payload,'$.photos[0].people',json_array('Example')) WHERE id='one'"))
  race(lambda:db.execute("UPDATE upload_events SET payload=json_remove(payload,'$.photos[0]') WHERE id='one'"))
  race(lambda:db.execute("INSERT OR REPLACE INTO upload_events VALUES('two',?)",(json.dumps({'photos':[{'id':'p1'}]}),)))
  race(lambda:db.execute("DELETE FROM upload_events WHERE id='two'"))
  last=q.take(db,{('run','documents')})
  with db:
   self.store.hold(db,{'p3'},'manual','admin')
   db.execute("INSERT INTO edits VALUES('one','{}',1,'now')")
  self.assertTrue(q.finish(db,last,lambda db:None))

 def test_republish_after_completed_undo_and_blocked_stages(self):
  db,q=self.db,self.queue
  def publish():
   with db:
    db.execute('BEGIN IMMEDIATE')
    q.published(db,['abc'])
  publish()
  for _ in q.STAGES:q.finish(db,q.take(db,set(q.STAGES)),lambda db:None)
  publish()
  self.assertEqual(q.progress(db),{'done':5})
  with db:q.invalidate(db,['upload-abc'])
  publish()
  for _ in range(3):q.finish(db,q.take(db,set(q.STAGES)),None)
  progress=q.progress(db)
  self.assertEqual((progress['failed'],progress['blocked']),(1,4))
  self.assertEqual(set(progress['blockedModules']),set(q.STAGES[1:]))

 def test_long_portion_renews_until_takeover_and_rejects_an_early_commit(self):
  db,q=self.db,self.queue
  self.submit()
  with db:
   db.execute("CREATE TABLE upload_files(status TEXT)")
   db.execute("INSERT INTO upload_files VALUES('queued')")
  lease=q.take(db,{('run','documents')},clock=0,admission=False)
  self.assertTrue(q.renew(db,lease,clock=110))
  self.assertIsNone(q.take(db,{('run','documents')},clock=125,admission=False))
  self.assertFalse(q.renew(db,lease,clock=231))
  other=q.take(db,{('run','documents')},clock=232,admission=False)
  self.assertFalse(q.renew(db,lease,clock=233))
  def commit(db):
   db.execute("INSERT INTO settings VALUES('early','1','now')")
   db.commit()
  import sqlite3
  with self.assertRaises(sqlite3.DatabaseError):q.finish(db,other,commit,clock=234)
  self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='early'").fetchone())

 def test_deadlines_retry_smaller_portions_before_blocking_a_chain(self):
  q,db=self.queue,self.db
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.published(db,[str(i) for i in range(12)])
  handlers=set(q.STAGES)
  for attempt,size in enumerate((12,8,4)):
   start=attempt*700
   part=q.take(db,handlers,clock=start,limit=16)
   self.assertEqual(len(part.photos),size)
   for t in range(100,600,100):self.assertTrue(q.renew(db,part,clock=start+t))
   self.assertFalse(q.renew(db,part,clock=start+600))
   self.assertFalse(q.finish(db,part,self.fail,clock=start+601))
   self.assertEqual(q.progress(db).get('failed',0),int(attempt==2))
   self.assertEqual(db.execute("SELECT cursor,attempts FROM processing_job WHERE id=?",(part.job,)).fetchone(),(0,attempt+1))
  self.assertEqual(q.progress(db)['blocked'],4)

 def test_wait_for_slot_does_not_consume_the_deadline(self):
  from unittest.mock import Mock
  q,db=self.queue,self.db
  self.submit()
  elapsed=[25.]
  slot=Mock()
  def enter(timeout):
   elapsed[0]+=q.MAX_SECONDS+42
   return True
  slot.acquire.return_value=False
  self.assertFalse(q.work(db,{('run','documents'):self.fail},model_slot=slot))
  self.assertEqual(db.execute("SELECT state,attempts FROM processing_job").fetchone(),('queued',0))
  slot.acquire.side_effect=enter
  seen=[]
  def compute(part):
   seen.append(part.deadline-elapsed[0])
   # Simulate an overrun while the stored lease still has time left.
   elapsed[0]+=q.MAX_SECONDS+1
   return self.fail
  with patch.object(q.time,'monotonic',side_effect=lambda:elapsed[0]):
   self.assertFalse(q.work(db,{('run','documents'):compute},model_slot=slot))
  self.assertEqual(seen,[q.MAX_SECONDS])
  self.assertEqual(q.progress(db),{'queued':1})
  slot.release.assert_called_once()

 def test_cover_and_event_edits_fence_late_series_and_cover_updates(self):
  q,db=self.queue,self.db
  for module in ('series','covers'):
   for change in (
       "INSERT OR REPLACE INTO edits VALUES('day',json_object('deleted',1),1,'now')",
       "UPDATE edits SET revision=revision+1,payload=json_object('hiddenPhotos',json_array('photo-b')) WHERE id='day'",
       "INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at) VALUES('day','[]','[]','keep','editor',1,'now')",
       "INSERT OR REPLACE INTO series(id,event,photos,created_at) VALUES('set','day','[]','now')",
       "UPDATE series SET state='skipped',decided_at='then' WHERE id='set'",
       "UPDATE series SET state='done',decided_at='later' WHERE id='set'",
       "INSERT OR REPLACE INTO photo_hold VALUES('photo-b','manual','admin','now',NULL)",
       "DELETE FROM photo_hold",
       "INSERT OR REPLACE INTO event_cover_vote(event,photo,delta,actor) VALUES('day','photo-a','{}','admin')",
       "DELETE FROM event_cover_vote WHERE event='day'"):
    with db:
     db.execute('BEGIN IMMEDIATE')
     q.enqueue(db,'run',module,module+change,'1',['photo-a'])
    part=q.take(db,{('run',module)})
    with db:db.execute(change)
    self.assertFalse(q.finish(db,part,self.fail),change)
    self.assertTrue(q.finish(db,q.take(db,{('run',module)}),lambda con:None))
   with db:db.execute("DELETE FROM edits")

 def test_steady_title_and_notes_edits_allow_all_event_jobs_to_finish(self):
  from types import SimpleNamespace
  q,db=self.queue,self.db
  events=[dict(id='day',photos=[dict(id='one'),dict(id='two')]),dict(id='else',photos=[dict(id='three')])]
  with db:db.executemany("INSERT INTO edits VALUES(?,'{}',1,'now')",[('day',),('else',)])
  def compute(part):
   with db:
    db.execute("UPDATE edits SET revision=revision+1,payload=json_object('title',revision,'notes',revision)")
    db.execute("UPDATE edits SET payload=json_set(payload,'$.deleted',revision%2) WHERE id='else'")
   return lambda conn:applied.append(part.job)
  compute.admin=SimpleNamespace(store=SimpleNamespace(events=lambda:events))
  for module in ('series','covers'):
   for kind in ('index-new','rescore-all','run'):
    applied=[]
    with db:
     db.execute('BEGIN IMMEDIATE')
     job=q.enqueue(db,kind,module,module+kind,'1',['one'])
    self.assertTrue(q.work(db,{(kind,module):compute}),(module,kind))
    self.assertEqual(applied,[job])
  # Even without a catalogue, a title-only insertion carries no visibility decision.
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.enqueue(db,'rescore-all','covers','plain','1',['one'])
  def title(part):
   with db:db.execute("""INSERT INTO edits VALUES('new','{"title":"Another day"}',1,'now')""")
   return lambda conn:None
  self.assertTrue(q.work(db,{('rescore-all','covers'):title}))

 def test_repeated_visibility_changes_cannot_loop_or_apply_stale_work(self):
  q,db=self.queue,self.db
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.enqueue(db,'rescore-all','covers','visibility','1',['one'])
  applied=[]
  def compute(part):
   with db:db.execute("INSERT OR REPLACE INTO event_cover_vote(event,photo,delta,actor) VALUES('day','one','{}','admin')")
   return lambda conn:applied.append(1)
  for _ in range(5):self.assertFalse(q.work(db,{('rescore-all','covers'):compute}))
  self.assertEqual(applied,[])
  self.assertEqual(db.execute('SELECT state,attempts FROM processing_job').fetchone(),('failed',3))
  self.assertEqual(db.execute('SELECT max(id) FROM event_cover_vote').fetchone()[0],3)

 def test_incoming_work_only_observes_its_events_and_includes_siblings(self):
  from types import SimpleNamespace
  q,db=self.queue,self.db
  events=[dict(id='day',photos=[dict(id='one'),dict(id='two')]),dict(id='else',photos=[dict(id='three')])]
  with db:
   db.execute('BEGIN IMMEDIATE')
   q.enqueue(db,'index-new','covers','incoming','1',['one'])
  commits=[]
  def work(part):
   with db:db.execute("INSERT INTO photo_hold VALUES(?,'manual','admin','now',NULL)",(next(changes),))
   return lambda conn:commits.append(1)
  changes=iter(['two','three'])
  work.admin=SimpleNamespace(store=SimpleNamespace(events=lambda:events))
  self.assertFalse(q.work(db,{'covers':work}))
  self.assertTrue(q.work(db,{'covers':work}))
  self.assertEqual(commits,[1])

 def test_child_priority_never_changes_the_parent(self):
  import os
  argv,kwargs=self.queue.worker_command(['worker','--check'])
  self.assertEqual(argv[-2:],['worker','--check'])
  if os.name=='nt':self.assertIn('creationflags',kwargs)
  else:self.assertEqual(argv[:3],['nice','-n','10'])

 def test_failure_rolls_back_result_and_retries_portion(self):
  self.submit()
  def compute(part):
   self.assertFalse(self.db.in_transaction)
   def bad(db):
    db.execute("INSERT INTO settings VALUES('mistake','1','now')")
    raise RuntimeError('private detail')
   return bad
  for _ in range(3):self.queue.work(self.db,{('run','documents'):compute})
  jobs=self.queue.progress(self.db)
  self.assertIsInstance(jobs.pop('revision'),int)
  self.assertEqual(jobs,{'failed':1,'blocked':0,'blockedModules':[]})
  self.assertIsNone(self.db.execute("SELECT value FROM settings WHERE key='mistake'").fetchone())

class VersionTests(unittest.TestCase):
 def test_both_steps_and_reopen(self):
  from hosting.shared_edits import opened,SCHEMA_VERSION
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'old.db'
   with opened(path) as con:
    con.execute('CREATE TABLE photo_stacks(id TEXT PRIMARY KEY,event TEXT,cover TEXT,alternate TEXT,batch TEXT)')
    con.execute("INSERT INTO photo_stacks VALUES('s','event','cover','other','b')")
   with patch.object(Store,'_schema_2',side_effect=RuntimeError('test interruption')):
    with self.assertRaises(RuntimeError):Store(folder,path)
   with opened(path) as con:
    self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],0)
    self.assertFalse(con.execute("SELECT 1 FROM sqlite_master WHERE name='admins'").fetchone())
   Store(folder,path)
   with opened(path) as con:
    self.assertEqual(con.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
    self.assertEqual(con.execute('SELECT cover,members FROM photo_stacks').fetchall(),[('cover','')])
   with patch.object(Store,'_schema_1',side_effect=AssertionError),patch.object(Store,'_schema_2',side_effect=AssertionError):
    Store(folder,path)
 def test_old_hidden_photos_gain_one_manual_hold_on_upgrade(self):
  from hosting.shared_edits import opened
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'old.db'
   with opened(path) as db:
    Store._schema_1(db)
    Store._schema_2(db)
    db.execute('PRAGMA user_version=2')
    db.execute('INSERT INTO edits VALUES(?,?,?,?)',('event',json.dumps({'hiddenPhotos':['alpha','beta']}),1,'before'))
    db.execute('INSERT INTO admin_purged VALUES(?,?,?,?)',('beta','event','album','before'))
   for _ in range(2):
    Store(folder,path)
    with opened(path) as db:
     self.assertEqual(db.execute('SELECT photo,reason FROM photo_hold WHERE released IS NULL').fetchall(),[('alpha','manual')])
 def test_series_undo_after_upgrade_preserves_other_reasons_and_refuses_missing_holds(self):
  import sqlite3
  from hosting.shared_edits import opened,Admin
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'prior.db'
   with opened(path) as db:
    Store._schema_1(db);Store._schema_2(db);db.execute('PRAGMA user_version=2')
    db.execute('INSERT INTO edits VALUES(?,?,?,?)',('day',json.dumps({'hiddenPhotos':['b','c','d','e']}),2,'before'))
    for i,ids in enumerate([['a','e'],['a','b','c']],1):
     db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at) VALUES(?,?,?,'series-hide','Sky',?,'before')",
                ('day',json.dumps(ids),'["a"]',i))
    db.execute("""INSERT INTO series(id,event,photos,state,created_at,kept)
                  VALUES('old','day','["a","d","visible"]','done','before','["a"]')""")
   store=Store(folder,path);admin=Admin(store,None);admin.actor.name='Sky'
   event={'photos':[{'id':i} for i in 'abcde'],'hiddenPhotos':['b','c','d','e']}
   with patch.object(admin,'event_candidates',return_value=(event,{},set(),{},set())) as candidates:
    with opened(path) as db:
     self.assertEqual(dict(db.execute("SELECT photo,reason FROM photo_hold")),dict(b='series',c='series',d='series',e='manual'))
     Store.hold(db,{'c'},'documents','other')
     Store.release(db,{'b'},'series')
    with self.assertRaises(FileExistsError):admin.event_series_change('day',{'choice':2},undo=True)
    with opened(path) as db:
     self.assertEqual(db.execute('SELECT max(id) FROM event_series_choices').fetchone()[0],2)
     self.assertEqual(db.execute('SELECT count(*) FROM admin_log').fetchone()[0],0)
     Store.hold(db,{'b'},'series','migration')
    result=admin.event_series_change('day',{'choice':2},undo=True)
    self.assertEqual(result['returned'],1)
    # The mock retains both handles. Both must already be closed, including on conflict.
    for call in candidates.call_args_list:
     with self.assertRaises(sqlite3.ProgrammingError):call.args[0].execute('SELECT 1')
    self.assertEqual(store.all()['day']['hiddenPhotos'],['c','d','e'])
    with opened(path) as db:self.assertEqual(Store.active_holds(db),{'c','d','e'})
 def test_future_database_refused_without_writes(self):
  from hosting.shared_edits import opened
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'new.db'
   with opened(path) as con:con.execute('PRAGMA user_version=9999')
   before=path.read_bytes()
   with self.assertRaisesRegex(RuntimeError,'compatible release'):serve(folder,path,0)
   self.assertEqual(before,path.read_bytes())

class SharedEditsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);(self.root/'assets').mkdir();(self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8');(self.root/'assets/index.json').write_text(json.dumps({'years':[{'url':'/assets/year.json'}],'eventRedirects':{'old':{'id':'event','year':'2020'}}}),encoding='utf-8');(self.root/'assets/year.json').write_text(json.dumps({'events':[{'id':'event','photos':[{'id':'photo-1'},{'id':'photo-2'}]}]}),encoding='utf-8');self.server=serve(self.root,self.root/'edits.sqlite3',0);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
 def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,payload=None,headers=None):
  req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers or ({'Content-Type':'application/json'} if payload is not None else {}))
  try:
   with urllib.request.urlopen(req) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 def test_public_ca_download_and_no_private_key_route(self):
  public=self.root/'public.crt';public.write_bytes(b'PUBLIC TEST CERTIFICATE')
  with patch('hosting.shared_edits.PUBLIC_CA',public):
   with urllib.request.urlopen(self.url+'/api/tls/ca') as response:
    self.assertEqual(response.read(),b'PUBLIC TEST CERTIFICATE');self.assertIn('family-album-ca.crt',response.headers['Content-Disposition'])
   self.assertEqual(self.request('/api/tls/ca.key')[0],404)
   self.assertEqual(self.request('/api/tls/ca',headers={'Host':'evil.example'})[0],403)
  with patch('hosting.shared_edits.PUBLIC_CA',self.root/'missing.crt'):self.assertEqual(self.request('/api/tls/ca')[0],404)
 def test_shared_fields_persist_across_connections(self):
  self.assertEqual(self.request('/api/events/event',{'title':'Поїздка','place':'Рим','notes':'Наш день','revision':0})[0],200);data=self.request('/api/album-edits')[1]['edits']['event'];self.assertEqual(data['notes'],'Наш день');self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['title'],'Поїздка')
 def test_assistant_client_connects_to_home_api(self):
  from hosting.agent_upload import Client
  from hosting.shared_edits import ALBUM_VERSION,SCHEMA_VERSION
  health=Client(self.url).request('/api/health')
  self.assertTrue(health['ok'])
  self.assertEqual((health['version'],health['schema']),(ALBUM_VERSION,SCHEMA_VERSION))
 def test_conflict_does_not_overwrite(self):
  self.request('/api/events/event',{'notes':'A','revision':0});self.assertEqual(self.request('/api/events/event',{'notes':'B','revision':0})[0],409);self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['notes'],'A')
 def test_foreign_origin_and_host_rejected(self):
  self.assertEqual(self.request('/api/events/event',{'notes':'bad','revision':0},{'Content-Type':'application/json','Origin':'http://evil.example'})[0],403);self.assertEqual(self.request('/api/album-edits',headers={'Host':'evil.example'})[0],403)
 def test_validation_and_unknown_event(self):
  self.assertEqual(self.request('/api/events/unknown',{'title':'X','revision':0})[0],404);self.assertEqual(self.request('/api/events/event',{'title':'','revision':0})[0],400);self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['foreign-photo'],'revision':0})[0],400)
 def test_photo_removal_restore_conflict_and_reopen(self):
  status,d=self.request('/api/events/event',{'hiddenPhotos':['photo-1'],'revision':0});self.assertEqual(status,200)
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':[],'revision':0})[0],409)
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['photo-2','photo-2'],'revision':1})[0],400)
  # Restoring hidden photos moved to the password-protected admin page (test_admin.py).
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':[],'revision':1})[0],403)
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['photo-1','photo-2'],'revision':1})[0],200)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['hiddenPhotos'],['photo-1','photo-2'])
 def test_delete_whole_event_preserves_photos_and_edits(self):
  self.assertEqual(self.request('/api/events/event',{'title':'Our trip','notes':'Keep me','hiddenPhotos':['photo-1'],'revision':0})[0],200)
  self.assertEqual(self.request('/api/events/event',{'deleted':'true','revision':1})[0],400)
  self.assertEqual(self.request('/api/events/event',{'deleted':True,'revision':1})[0],200)
  restored=Store(self.root,self.root/'edits.sqlite3').all()['event'];self.assertTrue(restored['deleted']);self.assertEqual(restored['notes'],'Keep me');self.assertEqual(restored['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/events/event',{'deleted':False,'revision':1})[0],409)
  # Bringing a removed event back is the administrator's job (admin page), not the public page's.
  status,d=self.request('/api/events/event',{'deleted':False,'revision':2});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.assertTrue(Store(self.root,self.root/'edits.sqlite3').all()['event']['deleted'])
 def test_old_id_redirect_and_redeploy_preserve_edits(self):
  self.assertEqual(self.request('/api/events/old',{'title':'Old link','revision':0})[0],200);self.assertIn('event',self.request('/api/album-edits')[1]['edits']);(self.root/'assets/index2.json').write_text((self.root/'assets/index.json').read_text(encoding='utf-8'),encoding='utf-8');(self.root/'index.html').write_text('<html data-album-url="/assets/index2.json">',encoding='utf-8');self.assertEqual(self.request('/api/events/event',{'notes':'After deploy','revision':1})[0],200)
class EventNameTests(unittest.TestCase):
 def setUp(self):
  from hosting import event_names as names
  import datetime
  self.names=names
  self.city=('Vienna','Відень')
  self.person=names.Person(('Ola','Оля'),3,'1992-02-29')
  self.date=datetime.date.fromisoformat
 def facts(self,days=1,start='2024-02-27',**more):
  from datetime import timedelta
  a=self.date(start)
  return self.names.Facts('fictional',a,a+timedelta(days=days-1),**{'place':self.city,**more})
 def check_name(self,pattern,**data):
  facts=self.facts(**data)
  suggestion=self.names.suggest(facts)
  self.assertEqual(pattern,suggestion['recipe']['pattern'])
  self.assertEqual(suggestion,self.names.suggest(facts))
  recipe=json.loads(json.dumps(suggestion['recipe']))
  for key,language in [('title','en'),('titleUk','uk')]:
   self.assertEqual(suggestion[key],self.names.render(recipe,language))
   self.assertLessEqual(len(suggestion[key]),40)
  return suggestion
 def test_calendar_requires_explicit_facts(self):
  self.check_name('plain',location='home',start='2024-01-01')
  self.check_name('plain',location='home',start='2023-12-30',days=2,country_code='AT')
  self.check_name('home.holiday',location='home',start='2023-12-30',days=3,country_code='AT')
  self.check_name('trip.holiday',trip=True,location='away',start='2024-12-25',country_code='AT')
  custom=(('02-29',('Reunion','Зустріч')),)
  self.check_name('plain',days=2,location='home',family_dates=custom)
  chosen=self.check_name('home.holiday',days=3,location='home',family_dates=custom)
  self.assertIn('Зустріч',chosen['titleUk'])
  self.check_name('plain',days=3,start='2023-02-27',location='home',family_dates=custom)
 def test_birthday_is_private_by_default_and_never_uses_year_only(self):
  from dataclasses import replace
  valid={'people':(self.person,), 'total':15,'days':3,'birthdays':True}
  result=self.check_name('person.birthday',**valid)
  self.assertIn('Оля',result['titleUk'])
  self.assertNotIn('1992',json.dumps(result))
  self.assertEqual(set(result['recipe']['slots']),{'person'})
  for update in ({'birthdays':False},{'people':()},{'people':(replace(self.person,confirmed=2),)},
                 {'people':(replace(self.person,born='1992'),)},{'total':16},{'days':2},
                 {'start':'1991-02-27'},{'start':'1988-02-27'}):
   with self.subTest(update=update):
    plain=self.check_name('plain',**{**valid,**update})
    self.assertNotIn('Ola',json.dumps(plain))
 def test_only_confirmed_frequent_faces_of_infrequent_visitors(self):
  from dataclasses import replace
  guest=replace(self.person,earlier_home_events=1)
  inputs={'people':(guest,), 'total':5,'earlier_home_events':10,'location':'home'}
  self.check_name('home.guest',**inputs)
  for update in ({'total':6},{'earlier_home_events':9},{'people':(self.person,)},
                 {'people':(replace(guest,earlier_home_events=2),)}):
   self.check_name('plain',**{**inputs,**update})
  self.check_name('home.season',home_week=True,days=7,location='home')
  self.check_name('plain',home_week=True,days=7)
 def test_away_days_routes_and_history(self):
  trip={'trip':True,'location':'away'}
  route=(self.city,('Graz','Ґрац'),('Linz','Лінц'))
  result=self.check_name('trip.route',days=4,stops=route,**trip)
  self.assertEqual(result['titleUk'],'Відень → Ґрац → Лінц')
  self.check_name('plain',stops=route[:2],**trip)
  self.check_name('plain',stops=(self.city,)*3,**trip)
  self.check_name('trip.back',earlier_trip=True,**trip)
  self.check_name('plain',earlier_trip=True)
  self.check_name('day.out',location='away')
  self.assertIn('Ранок',self.check_name('day.out',location='away',period='morning')['titleUk'])
  self.assertIn('Winter',self.check_name('trip.back',earlier_trip=True,same_season_return=True,hemisphere='N',**trip)['title'])
  self.assertNotIn('Winter',self.check_name('trip.back',earlier_trip=True,hemisphere='N',**trip)['title'])
  self.check_name('plain',location='away',days=2)
  self.check_name('trip.weekend',start='2024-03-02',days=2,**trip)
  self.check_name('trip.weekend',start='2024-03-01',days=3,**trip)
  self.check_name('plain',start='2024-03-01',days=2,**trip)
  self.check_name('plain',start='2024-03-02',days=2,trip=True)
 def test_duration_and_hemisphere_are_not_guesses(self):
  trip={'trip':True,'location':'away','start':'2024-02-02'}
  country=('Austria','Австрія')
  self.assertIn('8 days',self.check_name('trip.long',days=8,country_code='AT',country=country,**trip)['title'])
  self.assertIn('два тижні',self.check_name('trip.long',days=14,country_code='AT',country=country,**trip)['titleUk'])
  self.check_name('plain',days=8,country=country,**trip)
  self.check_name('plain',days=4,**trip)
  self.check_name('plain',days=5,trip=True,location='away',hemisphere='N')
  for hemisphere,season in [('N','Winter'),('S','Summer')]:
   result=self.check_name('trip.season',days=7,hemisphere=hemisphere,**trip)
   self.assertIn(season,result['title'])
 def test_neighbours_and_both_language_limits(self):
  from dataclasses import replace
  plain=self.facts()
  self.assertEqual(self.names.suggest(plain)['title'],'Vienna')
  self.check_name('plain',location='away',place=('Tiny','В'*41))
  for facts in (plain,replace(plain,location='away'),replace(plain,place=('X'*41,'В'*41)),
                replace(plain,place=('','')),replace(plain,location='home',home_week=True)):
   previous={}
   for n in range(10):
    result=self.names.suggest(replace(facts,key=str(n)),previous)
    for k in ('title','titleUk'):
     self.assertNotEqual(result[k],previous.get(k))
     self.assertLessEqual(len(result[k]),40)
    previous=result

if __name__=='__main__':unittest.main()
