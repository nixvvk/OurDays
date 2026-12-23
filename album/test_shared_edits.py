import json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
import test_kept_files  # refuses writes into kept originals from here on
from unittest.mock import patch
from hosting.shared_edits import serve,Store


def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.lock:
        server.admin.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return 'album_admin=' + token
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
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);(self.root/'assets').mkdir();(self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8');(self.root/'assets/index.json').write_text(json.dumps({'years':[{'url':'/assets/year.json'}],'eventRedirects':{'old':{'id':'event','year':'2020'}}}),encoding='utf-8');(self.root/'assets/year.json').write_text(json.dumps({'events':[{'id':'event','photos':[{'id':'photo-1'},{'id':'photo-2'}]}]}),encoding='utf-8');self.server=serve(self.root,self.root/'edits.sqlite3',0);self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
 def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,payload=None,headers=None):
  headers=dict(headers or ({'Content-Type':'application/json'} if payload is not None else {}))
  if path.startswith('/api/admin/events/') and 'Cookie' not in headers:headers['Cookie']=admin_cookie(self.server)
  req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers)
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
 def test_only_a_signed_in_administrator_edits_events(self):
  # Visitors look at the album; editing an event needs an administrator signed in on the admin page.
  for path in ('/api/events/event','/api/admin/events/event'):
   status,d=self.request(path,{'title':'Changed','revision':0},{'Content-Type':'application/json','Cookie':''})
   self.assertEqual(status,401,(path,d))
  self.assertEqual(self.request('/api/album-edits')[1]['edits'],{})
  status,d=self.request('/api/admin/events/event',{'title':'Changed','revision':0});self.assertEqual(status,200,d)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['title'],'Changed')
  self.assertEqual(self.request('/api/events/event',{'title':'Again','revision':1},{'Content-Type':'application/json','Cookie':admin_cookie(self.server)})[0],401)
 def test_shared_fields_persist_across_connections(self):
  self.assertEqual(self.request('/api/admin/events/event',{'title':'Поїздка','place':'Рим','notes':'Наш день','revision':0})[0],200);data=self.request('/api/album-edits')[1]['edits']['event'];self.assertEqual(data['notes'],'Наш день');self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['title'],'Поїздка')
 def test_assistant_client_connects_to_home_api(self):
  from hosting.agent_upload import Client
  from hosting.shared_edits import ALBUM_VERSION,SCHEMA_VERSION
  health=Client(self.url).request('/api/health')
  self.assertTrue(health['ok'])
  self.assertEqual((health['version'],health['schema']),(ALBUM_VERSION,SCHEMA_VERSION))
 def test_conflict_does_not_overwrite(self):
  self.request('/api/admin/events/event',{'notes':'A','revision':0});self.assertEqual(self.request('/api/admin/events/event',{'notes':'B','revision':0})[0],409);self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['notes'],'A')
 def test_foreign_origin_and_host_rejected(self):
  self.assertEqual(self.request('/api/admin/events/event',{'notes':'bad','revision':0},{'Content-Type':'application/json','Origin':'http://evil.example'})[0],403);self.assertEqual(self.request('/api/album-edits',headers={'Host':'evil.example'})[0],403)
 def test_validation_and_unknown_event(self):
  self.assertEqual(self.request('/api/admin/events/unknown',{'title':'X','revision':0})[0],404);self.assertEqual(self.request('/api/admin/events/event',{'title':'','revision':0})[0],400);self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['foreign-photo'],'revision':0})[0],400)
 def test_photo_removal_restore_conflict_and_reopen(self):
  status,d=self.request('/api/admin/events/event',{'hiddenPhotos':['photo-1'],'revision':0});self.assertEqual(status,200)
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':[],'revision':0})[0],409)
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-2','photo-2'],'revision':1})[0],400)
  # Restoring hidden photos moved to the password-protected admin page (test_admin.py).
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':[],'revision':1})[0],403)
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-1','photo-2'],'revision':1})[0],200)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['hiddenPhotos'],['photo-1','photo-2'])
 def test_delete_whole_event_preserves_photos_and_edits(self):
  self.assertEqual(self.request('/api/admin/events/event',{'title':'Our trip','notes':'Keep me','hiddenPhotos':['photo-1'],'revision':0})[0],200)
  self.assertEqual(self.request('/api/admin/events/event',{'deleted':'true','revision':1})[0],400)
  self.assertEqual(self.request('/api/admin/events/event',{'deleted':True,'revision':1})[0],200)
  restored=Store(self.root,self.root/'edits.sqlite3').all()['event'];self.assertTrue(restored['deleted']);self.assertEqual(restored['notes'],'Keep me');self.assertEqual(restored['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/admin/events/event',{'deleted':False,'revision':1})[0],409)
  # Bringing a removed event back is the administrator's job (admin page), not the public page's.
  status,d=self.request('/api/admin/events/event',{'deleted':False,'revision':2});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.assertTrue(Store(self.root,self.root/'edits.sqlite3').all()['event']['deleted'])
 def test_old_id_redirect_and_redeploy_preserve_edits(self):
  self.assertEqual(self.request('/api/admin/events/old',{'title':'Old link','revision':0})[0],200);self.assertIn('event',self.request('/api/album-edits')[1]['edits']);(self.root/'assets/index2.json').write_text((self.root/'assets/index.json').read_text(encoding='utf-8'),encoding='utf-8');(self.root/'index.html').write_text('<html data-album-url="/assets/index2.json">',encoding='utf-8');self.assertEqual(self.request('/api/admin/events/event',{'notes':'After deploy','revision':1})[0],200)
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

class FaceGenerationTriggerTests(unittest.TestCase):
 def setUp(self):
  from hosting import people_generation as gen, people_input
  from hosting.shared_edits import Admin, opened, store_suggestion
  from hosting.uploads import UploadStore
  self.gen=gen
  self.people_input=people_input
  self.opened=opened
  self.store_suggestion=store_suggestion
  self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
  self._open_dbs=[]
  self.addCleanup(lambda:[c.close() for c in self._open_dbs])
  (self.root/'assets').mkdir()
  (self.root/'media').mkdir()
  for n in ('1','2','3'):
   (self.root/'media'/f'p{n}.jpg').write_bytes(b'JPEG-'+n.encode())
  (self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8')
  (self.root/'assets/index.json').write_text(json.dumps({'years':[{'url':'/assets/year.json'}]}),encoding='utf-8')
  (self.root/'assets/year.json').write_text(json.dumps({'events':[
   {'id':'day-1','title':'Morning Walk','titleSource':'auto','start':'2024-05-01','end':'2024-05-01',
    'photos':[{'id':'photo-1','date':'2024-05-01','src':'/media/p1.jpg'},
              {'id':'photo-2','date':'2024-05-01','src':'/media/p2.jpg'}]},
   {'id':'day-2','title':'Garden','start':'2024-05-02','end':'2024-05-02',
    'photos':[{'id':'photo-3','date':'2024-05-02','src':'/media/p3.jpg'}]}]}),encoding='utf-8')
  self.db_path=self.root/'edits.sqlite3'
  self.store=Store(self.root,self.db_path)
  self.uploads=UploadStore(self.root,self.db_path,start_worker=False)
  self.addCleanup(self.uploads.close)
  for obj in (self.store,self.uploads):
   orig=obj.connect
   obj.connect=lambda orig=orig:self._track(orig())
  self.store.uploads=self.uploads
  self.uploads.edits_store=self.store
  self.admin=Admin(self.store)

 def _track(self,con):
  self._open_dbs.append(con)
  return con

 def revision(self):
  with self.opened(self.db_path) as db:
   return self.gen.revision(db)

 def test_text_and_cover_edits_do_not_advance_face_revision(self):
  before=self.revision()
  snap_before=self.people_input.snapshot(self.admin).version
  # Title, place, notes and auto-title recipes on a clean event do not touch face inputs.
  with self.opened(self.db_path) as db,db:
   event=next(e for e in self.store.events() if e['id']=='day-1')
   db.execute('BEGIN IMMEDIATE')
   suggestion={'title':'Sunny Walk','titleUk':'Прогулянка',
               'recipe':{'pattern':'plain','wording':0,'slots':{}}}
   self.assertTrue(self.store_suggestion(db,event,suggestion,0))
  self.assertEqual(self.revision(),before)
  self.store.save('day-1',{'title':'Harbor Walk','place':'Harbor','notes':'Clear sky','revision':1})
  self.assertEqual(self.revision(),before)
  with self.opened(self.db_path) as db,db:
   db.execute("INSERT OR REPLACE INTO event_cover_vote(event,photo,delta,actor) VALUES('day-1','photo-2','{}','admin')")
  self.assertEqual(self.revision(),before)
  self.assertEqual(self.people_input.snapshot(self.admin).version,snap_before)

  # Hiding a photo bumps revision; subsequent title/place/notes edits via INSERT OR REPLACE do not.
  self.store.save('day-1',{'hiddenPhotos':['photo-1'],'revision':2})
  after_hide=self.revision()
  snap_hidden=self.people_input.snapshot(self.admin).version
  self.assertGreater(after_hide,before)
  self.assertNotEqual(snap_hidden,snap_before)
  self.store.save('day-1',{'title':'Evening Harbor','place':'Pier','notes':'Windy','revision':3})
  self.assertEqual(self.revision(),after_hide)
  self.assertEqual(self.people_input.snapshot(self.admin).version,snap_hidden)

  # Clearing hiddenPhotos via INSERT OR REPLACE alone must still advance revision.
  with self.opened(self.db_path) as db,db:
   payload=json.loads(db.execute("SELECT payload FROM edits WHERE id='day-1'").fetchone()[0])
   payload['hiddenPhotos']=[]
   db.execute("INSERT OR REPLACE INTO edits VALUES('day-1',?,4,'now')",(json.dumps(payload),))
  after_unhide=self.revision()
  self.assertEqual(after_unhide,after_hide+1)

  # Deleting an event bumps revision; editing notes while deleted does not; restoring bumps revision.
  self.store.save('day-2',{'deleted':True,'revision':0})
  self.assertEqual(self.revision(),after_unhide+1)
  self.store.save('day-2',{'notes':'Keep note while removed','revision':1})
  self.assertEqual(self.revision(),after_unhide+1)
  self.store.save('day-2',{'deleted':False,'revision':2},admin=True)
  self.assertEqual(self.revision(),after_unhide+2)

  # Deleting a text-only edits row is a no-op; deleting an active visibility row bumps revision.
  with self.opened(self.db_path) as db,db:
   db.execute("DELETE FROM edits WHERE id='day-2'")
  self.assertEqual(self.revision(),after_unhide+2)
  with self.opened(self.db_path) as db,db:
   db.execute("INSERT INTO edits VALUES('day-3','{\"title\":\"Plain\"}',1,'now')")
   self.assertEqual(self.gen.revision(db),after_unhide+2)
   db.execute("UPDATE edits SET payload='{\"title\":\"Renamed\",\"cover\":\"photo-1\"}' WHERE id='day-3'")
   self.assertEqual(self.gen.revision(db),after_unhide+2)
   db.execute("UPDATE edits SET id='day-4' WHERE id='day-3'")
   self.assertEqual(self.gen.revision(db),after_unhide+3)
   db.execute("UPDATE edits SET payload='{\"deleted\":true}' WHERE id='day-4'")
   self.assertEqual(self.gen.revision(db),after_unhide+4)
   db.execute("DELETE FROM edits WHERE id='day-4'")
   self.assertEqual(self.gen.revision(db),after_unhide+5)

 def test_upload_event_and_folder_metadata_edits_preserve_face_revision(self):
  trip_id='uploaded-event-trip-coast'
  folder_id='uploaded-event-folder-box'
  trip={'id':trip_id,'title':'Coast','titleSource':'auto','place':'Bay','notes':'','kind':'day',
        'start':'2024-06-01','end':'2024-06-02','cover':'upload-a',
        'photos':[{'id':'upload-a','date':'2024-06-01','people':[]}],'hiddenPhotos':[]}
  folder={'id':folder_id,'title':'Box','titleSource':'person','place':'','notes':'','kind':'day',
          'start':'','end':'','datePrecision':'unknown','cover':'upload-b',
          'photos':[{'id':'upload-b','date':'','datePrecision':'unknown'}],'hiddenPhotos':[]}
  before=self.revision()
  with self.opened(self.db_path) as db,db:
   db.execute('INSERT INTO upload_events VALUES(?,?)',(trip_id,json.dumps(trip)))
   db.execute('INSERT INTO upload_folders VALUES(?,?)',(folder_id,json.dumps(folder)))
  inserted=self.revision()
  self.assertEqual(inserted,before+2)

  # In-place regrouping rename/place/kind and timeline text/cover updates do not invalidate faces.
  res=self.uploads.absorb_event(trip_id,trip_id,title='Summer Coast',place='Cove',kind='trip')
  self.assertTrue(res['retitled'])
  self.assertEqual(self.revision(),inserted)
  with self.opened(self.db_path) as db,db:
   for ident in (trip_id,folder_id):
    row=json.loads(db.execute('SELECT payload FROM upload_timeline WHERE id=?',(ident,)).fetchone()[0])
    row.update(title='Edited Title',notes='Added memory',place='New Place',cover='other-cover')
    db.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(row),ident))
   folder_row=json.loads(db.execute('SELECT payload FROM upload_folders WHERE id=?',(folder_id,)).fetchone()[0])
   folder_row['notes']='Replaced folder note'
   db.execute('INSERT OR REPLACE INTO upload_folders VALUES(?,?)',(folder_id,json.dumps(folder_row)))
  self.assertEqual(self.revision(),inserted)

  # Real face-input mutations on upload_events and upload_folders still fence in-flight plans.
  with self.opened(self.db_path) as db:
   def expect_bump(fn):
    cur=self.gen.revision(db)
    draft=self.gen.Generation('a'*32,self.root,cur,())
    with db:fn()
    self.assertEqual(self.gen.revision(db),cur+1)
    with self.assertRaises(self.gen.FaceRevisionChanged):draft(db)

   expect_bump(lambda:db.execute(
    "UPDATE upload_timeline SET payload=json_set(payload,'$.photos[0].people',json_array('Anna')) WHERE id=?",(trip_id,)))
   expect_bump(lambda:db.execute(
    "UPDATE upload_timeline SET payload=json_set(payload,'$.hiddenPhotos',json_array('upload-a')) WHERE id=?",(trip_id,)))
   expect_bump(lambda:db.execute(
    "UPDATE upload_events SET payload=json_set(payload,'$.deleted',json('true')) WHERE id=?",(trip_id,)))
   expect_bump(lambda:db.execute(
    "UPDATE upload_events SET payload=json_set(payload,'$.end','2024-06-03') WHERE id=?",(trip_id,)))
   def replace_trip_end():
    row=json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?',(trip_id,)).fetchone()[0])
    row['end']='2024-06-04'
    db.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(trip_id,json.dumps(row)))
   expect_bump(replace_trip_end)
   expect_bump(lambda:db.execute(
    "UPDATE upload_folders SET payload=json_set(payload,'$.datePrecision','year','$.start','1999') WHERE id=?",(folder_id,)))
   expect_bump(lambda:db.execute(
    "UPDATE upload_folders SET payload=json_set(payload,'$.end','1999') WHERE id=?",(folder_id,)))
   def replace_folder_end():
    row=json.loads(db.execute('SELECT payload FROM upload_folders WHERE id=?',(folder_id,)).fetchone()[0])
    row['end']='2000'
    db.execute('INSERT OR REPLACE INTO upload_folders VALUES(?,?)',(folder_id,json.dumps(row)))
   expect_bump(replace_folder_end)
   expect_bump(lambda:db.execute('DELETE FROM upload_timeline WHERE id=?',(folder_id,)))

 def test_existing_unconditional_triggers_upgrade_idempotently_on_startup(self):
  from hosting import processing_backup
  # Simulate a database created with the old unconditional AFTER triggers.
  with self.opened(self.db_path) as db,db:
   for table in ('edits','upload_events','upload_folders'):
    for op in ('INSERT','UPDATE','DELETE'):
     db.execute(f'DROP TRIGGER IF EXISTS plan_on_{table}_{op}')
     db.execute(f'''CREATE TRIGGER plan_on_{table}_{op} AFTER {op} ON {table}
                    BEGIN UPDATE people_generation SET revision=revision+1; END''')
   start_rev=self.gen.revision(db)
   db.execute("INSERT INTO edits VALUES('legacy','{\"title\":\"Before upgrade\"}',1,'now')")
   self.assertEqual(self.gen.revision(db),start_rev+1)
   proof_before=processing_backup.proof(db)

  # Re-opening Store and UploadStore upgrades the legacy triggers in place.
  Store(self.root,self.db_path)
  with self.opened(self.db_path) as db:
   self.gen.observe(db)
   schema_ver=db.execute('PRAGMA schema_version').fetchone()[0]
   # Subsequent observe() calls perform zero DDL writes when triggers already match.
   self.gen.observe(db)
   self.assertEqual(db.execute('PRAGMA schema_version').fetchone()[0],schema_ver)
   self.assertEqual(processing_backup.proof(db),proof_before)
   upgraded_rev=self.gen.revision(db)
   with db:
    db.execute("INSERT OR REPLACE INTO edits VALUES('legacy','{\"title\":\"After upgrade\",\"notes\":\"Quiet\"}',2,'now')")
   self.assertEqual(self.gen.revision(db),upgraded_rev)
   with db:
    db.execute("INSERT OR REPLACE INTO edits VALUES('legacy','{\"deleted\":true}',3,'now')")
   self.assertEqual(self.gen.revision(db),upgraded_rev+1)

class N6ProxyBackupAndDispatchRecoveryTests(unittest.TestCase):
 def setUp(self):
  import shutil
  self.shutil=shutil
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
  self.root=Path(self.tmp.name)
  self.web=self.root/'web'
  (self.web/'assets').mkdir(parents=True)
  (self.web/'media').mkdir()
  import local_album
  (self.web/'media/a.jpg').write_bytes(local_album.picture(5,'2025-07-10T10:00:00'))
  ev={'id':'ev-1','title':'Harbour Walk','place':'Acorn Quay','kind':'day','start':'2025-07-10','end':'2025-07-10','cover':'p-1',
      'photos':[{'id':'p-1','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2025-07-10T10:00:00','country':'Farland','people':['Anna']}]}
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8')
  (self.web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':'2025','url':'/assets/year-2025.json'}]}),encoding='utf-8')
  (self.web/'assets/year-2025.json').write_text(json.dumps({'events':[ev]}),encoding='utf-8')
  shutil.copy2(Path(__file__).resolve().parent/'config/family.example.json',self.web/'family.json')
 def tearDown(self):
  self.tmp.cleanup()

 def test_future_db_rejected_without_flipping_journal_header_bytes(self):
  import sqlite3
  from hosting import shared_edits,uploads
  for mode,expected_hdr in (('DELETE',b'\x01\x01'),('WAL',b'\x02\x02')):
   future_db=self.root/f'future-{mode.lower()}.sqlite3'
   con=sqlite3.connect(future_db)
   try:
    con.execute(f'PRAGMA journal_mode={mode}')
    con.execute('CREATE TABLE sample(x INTEGER)')
    con.execute(f'PRAGMA user_version={shared_edits.SCHEMA_VERSION+20}')
    con.commit()
   finally:
    con.close()
   before=future_db.read_bytes()
   self.assertEqual(before[18:20],expected_hdr)
   with self.assertRaisesRegex(RuntimeError,'Unsupported album database version'):
    shared_edits.Store(self.web,future_db)
   self.assertEqual(future_db.read_bytes(),before)
   self.assertFalse(Path(str(future_db)+'-wal').exists())
   self.assertFalse(Path(str(future_db)+'-shm').exists())
   with self.assertRaisesRegex(RuntimeError,'Unsupported album database version'):
    uploads.UploadStore(self.web,future_db,lambda p:{'suspected':False,'reason':''},False)
   self.assertEqual(future_db.read_bytes(),before)
   self.assertFalse(Path(str(future_db)+'-wal').exists())
   self.assertFalse(Path(str(future_db)+'-shm').exists())

 def test_backup_rejects_symlink_target_and_tolerates_legacy_removed_upload_missing_files(self):
  import io,local_album
  from contextlib import closing
  from hosting import shared_edits,uploads as umod
  members,aliases=umod.MEMBERS,umod.ALIASES
  self.addCleanup(lambda:(setattr(umod,'MEMBERS',members),setattr(umod,'ALIASES',aliases)))
  album_dir=self.root/'album-data';album_dir.mkdir()
  db_path=album_dir/'backup.sqlite3'
  server=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost'},uploads=True,rehearsal=True)
  self.addCleanup(lambda:(server.server_close(),server.uploads.close()))
  server.uploads.ocr_function=lambda p:{'suspected':False,'reason':''};server.uploads.available=True
  server.uploads.rebuild_index()
  family_src=self.root/'private-family.json'
  self.shutil.copy2(Path(__file__).resolve().parent/'config/family.example.json',family_src)
  server.backup.family_path=family_src

  real_dest=self.root/'real-backup';real_dest.mkdir()
  link_dest=self.root/'link-backup'
  try:link_dest.symlink_to(real_dest,target_is_directory=True)
  except OSError:link_dest=None
  if link_dest is not None:
   with self.assertRaisesRegex(ValueError,'symbolic links'):
    server.backup.check(str(link_dest))

  # Add one live published upload, one undoable removed held upload ($.held.as='similar'),
  # and one fully absent legacy status='removed' tombstone whose files were intentionally unlinked.
  batch=server.uploads.create_import({'source':'test','library':'lib1'})['id']
  pic=local_album.picture(31,'2025-07-12T10:00:00')
  ans=server.uploads.receive(batch,'c1','c1.jpg',io.BytesIO(pic),len(pic),umod.clean_hints('c1','2025-07-12T10:00:00Z'))
  server.uploads.process_one()
  server.admin.import_finish(batch,{'photos':[{'id':'c1','members':['anna'],'pet':False}]})

  held_batch=server.uploads.create_import({'source':'test','library':'lib1'})['id']
  pic_held=local_album.picture(35,'2025-07-13T10:00:00')
  held_ans=server.uploads.receive(held_batch,'h1','h1.jpg',io.BytesIO(pic_held),len(pic_held),umod.clean_hints('h1','2025-07-13T10:00:00Z'))
  server.uploads.process_one()
  held_id=held_ans['id']
  with closing(server.uploads.connect()) as con,con:
   cur_payload=json.loads(con.execute('SELECT payload FROM upload_files WHERE id=?',(held_id,)).fetchone()[0])
   cur_payload['held']={'batch':'held-step-1','as':'similar'}
   cur_payload['reason']=umod.REMOVED_REASON
   con.execute("UPDATE upload_files SET status='removed',payload=? WHERE id=?",(json.dumps(cur_payload),held_id))

  legacy_id='f'*32
  with closing(server.uploads.connect()) as con,con:
   con.execute("INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)",
               (legacy_id,batch,'legacy-client','old.jpg','sha-legacy','removed',
                json.dumps({'original':'jpg','reason':'Removed earlier'})))

  server.backup.set_folder(str(real_dest))
  done=server.backup.run()
  self.assertTrue(done['ok'],done)
  backup_root=real_dest/shared_edits.BACKUP_FOLDER
  held_backed_orig=backup_root/'uploads/originals'/f'{held_id}.jpg'
  held_backed_imgs=[backup_root/'uploads/images'/f'{held_id}-{sz}.jpg' for sz in ('full','preview','thumb')]
  self.assertTrue(held_backed_orig.is_file())
  for p in held_backed_imgs:self.assertTrue(p.is_file(),p)

  # Partial loss on an undoable held removed upload (e.g. only thumb missing) MUST fail and keep all 4 backed-up files.
  src_thumb=server.uploads.root/'images'/f'{held_id}-thumb.jpg'
  aside_thumb=self.root/'aside-thumb.jpg'
  src_thumb.rename(aside_thumb)
  partial_held=server.backup.run()
  self.assertFalse(partial_held['ok'],partial_held)
  self.assertIn('Missing source files',partial_held['error'])
  self.assertTrue(held_backed_orig.is_file(),'Original in previous backup must be preserved on partial loss')
  for p in held_backed_imgs:self.assertTrue(p.is_file(),p)

  # Missing the entire recoverable held set ($.held.as='similar') also fails and preserves the previous backup.
  aside_rest=[]
  for p in [server.uploads.root/'originals'/f'{held_id}.jpg',
            server.uploads.root/'images'/f'{held_id}-full.jpg',
            server.uploads.root/'images'/f'{held_id}-preview.jpg']:
   dst=self.root/('aside-'+p.name)
   p.rename(dst)
   aside_rest.append((dst,p))
  missing_held_set=server.backup.run()
  self.assertFalse(missing_held_set['ok'],missing_held_set)
  self.assertIn('Missing source files',missing_held_set['error'])
  self.assertTrue(held_backed_orig.is_file())
  for p in held_backed_imgs:self.assertTrue(p.is_file(),p)
  aside_thumb.rename(src_thumb)
  for dst,p in aside_rest:dst.rename(p)
  self.assertTrue(server.backup.run()['ok'])

  # Partial loss on a non-held legacy status='removed' row (only original present, renders missing) also fails.
  partial_legacy='e'*32
  partial_orig=server.uploads.root/'originals'/f'{partial_legacy}.jpg'
  partial_orig.write_bytes(pic_held)
  with closing(server.uploads.connect()) as con,con:
   con.execute("INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)",
               (partial_legacy,batch,'partial-legacy','old2.jpg','sha-legacy-2','removed',
                json.dumps({'original':'jpg','reason':'Removed earlier'})))
  partial_tombstone=server.backup.run()
  self.assertFalse(partial_tombstone['ok'],partial_tombstone)
  self.assertIn('Missing source files',partial_tombstone['error'])
  partial_orig.unlink()
  self.assertTrue(server.backup.run()['ok'])

  # Already-backed-up legacy non-held tombstone whose 4 local files are later lost MUST keep its existing backup copies
  # (never flagged as unexplained extras, and never pruned even when run(removals=True) or OURDAYS_BACKUP_MEDIA_DIGESTS=1 runs).
  backed_legacy='d'*32
  src_legacy_files=[
   server.uploads.root/'originals'/f'{backed_legacy}.jpg',
   *(server.uploads.root/'images'/f'{backed_legacy}-{sz}.jpg' for sz in ('full','preview','thumb'))
  ]
  for p in src_legacy_files:p.write_bytes(pic_held)
  with closing(server.uploads.connect()) as con,con:
   con.execute("INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)",
               (backed_legacy,batch,'backed-legacy','old3.jpg','sha-legacy-3','removed',
                json.dumps({'original':'jpg','reason':'Removed earlier'})))
  first_tomb=server.backup.run()
  self.assertTrue(first_tomb['ok'],first_tomb)
  dst_legacy_files=[
   backup_root/'uploads/originals'/f'{backed_legacy}.jpg',
   *(backup_root/'uploads/images'/f'{backed_legacy}-{sz}.jpg' for sz in ('full','preview','thumb'))
  ]
  for p in dst_legacy_files:self.assertTrue(p.is_file(),p)

  for p in src_legacy_files:p.unlink()
  after_local_loss=server.backup.run()
  self.assertTrue(after_local_loss['ok'],after_local_loss)
  self.assertEqual((after_local_loss['heldRemovals'],after_local_loss['removed']),(0,0))
  for p in dst_legacy_files:self.assertTrue(p.is_file(),p)

  import os
  with patch.dict(os.environ,{'OURDAYS_BACKUP_MEDIA_DIGESTS':'1'}):
   after_prune_run=server.backup.run(removals=True)
  self.assertTrue(after_prune_run['ok'],after_prune_run)
  self.assertEqual(after_prune_run['removed'],0)
  for p in dst_legacy_files:self.assertTrue(p.is_file(),'Existing backup copy of legacy tombstone must never be pruned')

  # Replacing the configured backup folder with a symlink before the next run is also refused.
  if link_dest is not None:
   moved=self.root/'moved-backup'
   real_dest.rename(moved)
   real_dest.symlink_to(moved,target_is_directory=True)
   failed=server.backup.run()
   self.assertFalse(failed['ok'])
   self.assertIn('symbolic links',failed['error'])
   real_dest.unlink()
   moved.rename(real_dest)

  # Missing a live published photo file on disk still blocks backup as expected.
  (server.uploads.root/'images'/f"{ans['id']}-full.jpg").unlink()
  missing_live=server.backup.run()
  self.assertFalse(missing_live['ok'])
  self.assertIn('Missing source files',missing_live['error'])

 def test_standalone_loopback_https_proxy_and_strict_lan_write_guards(self):
  import http.client
  from hosting import shared_edits,uploads as umod
  members,aliases=umod.MEMBERS,umod.ALIASES
  self.addCleanup(lambda:(setattr(umod,'MEMBERS',members),setattr(umod,'ALIASES',aliases)))
  self.assertTrue(shared_edits.lan_ip('10.20.30.40'))
  self.assertTrue(shared_edits.lan_ip('172.20.1.5'))
  self.assertTrue(shared_edits.lan_ip('fd12:3456::1'))
  self.assertFalse(shared_edits.lan_ip('8.8.8.8'))
  self.assertFalse(shared_edits.lan_ip('203.0.113.9'))

  db_path=self.root/'proxy.sqlite3'
  server=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost','photos.local'},uploads=True,rehearsal=True)
  server.backup.initialize_generation()
  server.uploads.ocr_function=lambda p:{'suspected':False,'reason':''};server.uploads.available=True
  server.uploads.rebuild_index()
  with server.store.connect() as db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('anna','Anna',shared_edits.hash_password('made-up pass 42',rounds=100000),shared_edits.now(),shared_edits.now()))
  thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.addCleanup(lambda:(server.shutdown(),server.server_close(),server.uploads.close(),thread.join()))
  port=server.server_address[1]

  def req(method,path,payload=None,headers=None):
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
   try:
    hdrs=dict(headers or {})
    body=None
    if payload is not None:
     body=json.dumps(payload).encode('utf-8')
     hdrs.setdefault('Content-Type','application/json')
    con.request(method,path,body=body,headers=hdrs)
    r=con.getresponse()
    return r.status,dict(r.getheaders()),json.loads(r.read())
   finally:con.close()

  proxy_lan={'Host':'photos.local','X-Forwarded-Proto':'https','X-Real-IP':'10.20.30.40'}
  st,hdrs,_=req('POST','/api/admin/login',{'name':'Anna','password':'made-up pass 42'},proxy_lan)
  self.assertEqual(st,200)
  self.assertIn('; Secure',hdrs.get('Set-Cookie',''))
  cookie=hdrs['Set-Cookie'].split(';',1)[0]

  st,_,ready=req('GET','/api/admin/ready',headers={**proxy_lan,'Cookie':cookie})
  self.assertEqual(st,200)
  https_item=next(item for item in ready['points'] if item['id']=='secure')
  self.assertEqual(https_item['state'],'done')

  st,_,info=req('GET','/api/import/info',headers=proxy_lan)
  self.assertEqual((st,info.get('createMembers')),(200,True))

  member_payload={
   'albumId':info['albumId'],
   'generation':info['generation'],
   'members':[{'sourceKey':'a'*64,'name':'Milo','kind':'person','group':'family'}]
  }
  st,_,added=req('POST','/api/admin/import/members',member_payload,
                 headers={**proxy_lan,'Cookie':cookie,'Origin':'https://photos.local'})
  self.assertEqual((st,added['members'][0]['name']),(200,'Milo'))

  # X-Forwarded-Proto alone without a forwarded LAN client header is not trusted on standalone HTTP.
  st,_,_=req('POST','/api/admin/import/members',
             {**member_payload,'members':[{'sourceKey':'b'*64,'name':'Nora','kind':'person','group':'family'}]},
             headers={'Host':'photos.local','X-Forwarded-Proto':'https','Cookie':cookie,'Origin':'https://photos.local'})
  self.assertEqual(st,403)

  # TEST-NET-3 (203.0.113.9) and public IPs (8.8.8.8) are blocked on Admin AND on event/import/favourite write routes.
  for ext_ip in ('203.0.113.9','8.8.8.8'):
   ext={'Host':'photos.local','X-Forwarded-Proto':'https','X-Real-IP':ext_ip}
   self.assertEqual(req('GET','/api/admin/session',headers=ext)[0],403,ext_ip)
   self.assertEqual(req('POST','/api/admin/events/ev-1',{'revision':0,'title':'Blocked'},headers=ext)[0],403,ext_ip)
   self.assertEqual(req('POST','/api/import/batches',{'source':'app','library':'l1'},headers=ext)[0],403,ext_ip)
   self.assertEqual(req('POST','/api/favourites',{'photo':'p-1','favourite':True},headers=ext)[0],403,ext_ip)

 def test_blocked_import_dispatch_retry_after_member_restore_and_dismiss(self):
  import http.client,io,local_album,time
  from contextlib import closing
  from hosting import shared_edits,uploads as umod
  members,aliases=umod.MEMBERS,umod.ALIASES
  self.addCleanup(lambda:(setattr(umod,'MEMBERS',members),setattr(umod,'ALIASES',aliases)))

  db_path=self.root/'dispatch.sqlite3'
  server=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost'},uploads=True,rehearsal=True)
  server.uploads.ocr_function=lambda p:{'suspected':False,'reason':''};server.uploads.available=True
  server.uploads.rebuild_index()
  server.uploads.finish_in_background=server.admin.import_finish
  with server.store.connect() as db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('anna','Anna',shared_edits.hash_password('made-up pass 42',rounds=100000),shared_edits.now(),shared_edits.now()))
  thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.addCleanup(lambda:(server.shutdown(),server.server_close(),server.uploads.close(),thread.join()))
  port=server.server_address[1]

  def req(method,path,payload=None,cookie=''):
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=10)
   try:
    hdrs={'Cookie':cookie} if cookie else {}
    body=None
    if payload is not None:
     body=json.dumps(payload).encode('utf-8')
     hdrs['Content-Type']='application/json'
    con.request(method,path,body=body,headers=hdrs)
    r=con.getresponse()
    return r.status,dict(r.getheaders()),json.loads(r.read())
   finally:con.close()

  _,hdrs,_=req('POST','/api/admin/login',{'name':'Anna','password':'made-up pass 42'})
  cookie=hdrs['Set-Cookie'].split(';',1)[0]

  run_tok='1'*32
  lib_id='c'*64
  cur_init=req('GET','/api/admin/members',cookie=cookie)[2]
  milo={'id':'milo','name':{'en':'Milo','uk':'Міло'},'group':'family','aliases':[]}
  self.assertEqual(req('POST','/api/admin/members',{'members':[*cur_init['members'],milo],'revision':cur_init['revision']},cookie=cookie)[0],200)

  b_retry=server.uploads.create_import({'source':'windows-folder','library':lib_id})['id']
  b_dismiss=server.uploads.create_import({'source':'windows-folder','library':lib_id})['id']
  b_late=server.uploads.create_import({'source':'windows-folder','library':lib_id})['id']
  p1=local_album.picture(41,'2025-08-01T10:00:00')
  p2=local_album.picture(42,'2025-08-02T10:00:00')
  p3=local_album.picture(43,'2025-08-03T10:00:00')
  server.uploads.receive(b_retry,'u1','u1.jpg',io.BytesIO(p1),len(p1),umod.clean_hints('u1','2025-08-01T10:00:00Z'))
  server.uploads.receive(b_dismiss,'u2','u2.jpg',io.BytesIO(p2),len(p2),umod.clean_hints('u2','2025-08-02T10:00:00Z'))
  server.uploads.receive(b_late,'u3','u3.jpg',io.BytesIO(p3),len(p3),umod.clean_hints('u3','2025-08-03T10:00:00Z'))
  while server.uploads.process_one():pass

  self.assertEqual(req('POST',f'/api/import/batches/{b_retry}/queue',{'run':run_tok,'photos':[{'id':'u1','members':['zoe'],'pet':False}]})[0],202)
  self.assertEqual(req('POST',f'/api/import/batches/{b_dismiss}/queue',{'run':run_tok,'photos':[{'id':'u2','members':['milo'],'pet':False}]})[0],202)
  self.assertEqual(req('POST',f'/api/import/batches/{b_late}/queue',{'run':run_tok,'photos':[{'id':'u3','members':['milo'],'pet':False}]})[0],202)
  self.assertEqual(req('POST','/api/import/runs/status',{'run':run_tok,'seal':3})[0],200)

  # Remove 'zoe' and 'milo' before placement; exhaust 5 attempts on b_retry and b_dismiss while b_late is still retrying.
  cur_members=req('GET','/api/admin/members',cookie=cookie)[2]
  without_both=[m for m in cur_members['members'] if m['id'] not in ('zoe','milo')]
  self.assertEqual(req('POST','/api/admin/members',{'members':without_both,'revision':cur_members['revision']},cookie=cookie)[0],200)
  for _ in range(5):
   with closing(server.uploads.connect()) as con,con:
    con.execute('UPDATE import_dispatch SET retry=0 WHERE batch IN (?,?) AND result IS NULL',(b_retry,b_dismiss))
    con.execute('UPDATE import_dispatch SET retry=? WHERE batch=? AND result IS NULL',(int(time.time())+3600,b_late))
   while server.uploads.dispatch.step(server.uploads,server.admin.import_finish):pass

  # Sender status omits admin handles; Admin progress exposes failureCodes + opaque 24-hex dispatchId without leaking batch IDs.
  _,_hdrs,sender_snap=req('POST','/api/import/runs/status',{'run':run_tok})
  self.assertEqual((sender_snap['state'],sender_snap['blocked'],sender_snap.get('failureCodes')),('attention',2,['member_changed']))
  self.assertNotIn('dispatchId',sender_snap)

  st,_,prog=req('GET','/api/admin/imports/progress',cookie=cookie)
  self.assertEqual(st,200)
  bg=prog['background'][0]
  self.assertEqual((bg['state'],bg['blocked'],bg['failureCodes']),('attention',2,['member_changed']))
  self.assertRegex(bg.get('dispatchId',''),r'^[a-f0-9]{24}$')
  self.assertRegex(bg.get('dispatchTicket',''),r'^[a-f0-9]{24}$')
  for bid in (b_retry,b_dismiss,b_late,run_tok):
   self.assertNotIn(bid,json.dumps(prog))

  # Dismiss without explicit confirmation, without ticket, or via raw batch/batches is rejected (400).
  self.assertEqual(req('POST','/api/admin/imports/dispatch',{'action':'dismiss','dispatchId':bg['dispatchId']},cookie=cookie)[0],400)
  self.assertEqual(req('POST','/api/admin/imports/dispatch',{'action':'dismiss','dispatchId':bg['dispatchId'],'confirmed':True},cookie=cookie)[0],400)
  self.assertEqual(req('POST','/api/admin/imports/dispatch',{'action':'dismiss','batches':[b_dismiss],'confirmed':True},cookie=cookie)[0],400)
  self.assertEqual(req('POST','/api/admin/imports/dispatch',{'action':'dismiss','batch':b_dismiss,'ticket':bg['dispatchTicket'],'confirmed':True},cookie=cookie)[0],400)

  # Restore 'zoe' (leaving 'milo' removed) and retry b_retry so b_retry places cleanly while b_dismiss remains blocked.
  cur2=req('GET','/api/admin/members',cookie=cookie)[2]
  self.assertEqual(req('POST','/api/admin/members',{'members':cur_init['members'],'revision':cur2['revision']},cookie=cookie)[0],200)
  st,_,retried=req('POST','/api/admin/imports/dispatch',{'action':'retry','batches':[b_retry]},cookie=cookie)
  self.assertEqual((st,retried['batches']),(200,1))
  self.assertTrue(server.uploads.dispatch.step(server.uploads,server.admin.import_finish))

  # Stale ticket from before b_retry resolved is rejected with 409 and leaves b_dismiss untouched.
  st_stale,_,err_stale=req('POST','/api/admin/imports/dispatch',
                           {'action':'dismiss','dispatchId':bg['dispatchId'],'ticket':bg['dispatchTicket'],'confirmed':True},
                           cookie=cookie)
  self.assertEqual(st_stale,409,err_stale)

  # Read fresh ticket for b_dismiss (blocked == 1), then let b_late ALSO exhaust 5 attempts before confirmation -> 409!
  _,_hdrs,prog_one=req('GET','/api/admin/imports/progress',cookie=cookie)
  bg_one=prog_one['background'][0]
  self.assertEqual(bg_one['blocked'],1)

  for _ in range(5):
   with closing(server.uploads.connect()) as con,con:
    con.execute('UPDATE import_dispatch SET retry=0 WHERE batch=? AND result IS NULL',(b_late,))
   while server.uploads.dispatch.step(server.uploads,server.admin.import_finish):pass

  st_grown,_,_=req('POST','/api/admin/imports/dispatch',
                   {'action':'dismiss','dispatchId':bg_one['dispatchId'],'ticket':bg_one['dispatchTicket'],'confirmed':True},
                   cookie=cookie)
  self.assertEqual(st_grown,409)
  with closing(server.uploads.connect()) as con:
   still_open=[r[0] for r in con.execute('SELECT batch FROM import_dispatch WHERE batch IN (?,?,?) AND result IS NULL ORDER BY rowid',(b_retry,b_dismiss,b_late))]
  self.assertEqual(still_open,[b_dismiss,b_late])

  # Refresh progress -> sees blocked == 2 and fresh ticket; confirming with fresh ticket dismisses both cleanly.
  _,_hdrs,prog_two=req('GET','/api/admin/imports/progress',cookie=cookie)
  bg_two=prog_two['background'][0]
  self.assertEqual(bg_two['blocked'],2)
  for bid in (b_retry,b_dismiss,b_late,run_tok):
   self.assertNotIn(bid,json.dumps(prog_two))
  st,_,dismissed=req('POST','/api/admin/imports/dispatch',
                     {'action':'dismiss','dispatchId':bg_two['dispatchId'],'ticket':bg_two['dispatchTicket'],'confirmed':True},
                     cookie=cookie)
  self.assertEqual((st,dismissed['batches'],dismissed['files']),(200,2,2))
  self.assertRegex(dismissed.get('heldBatch',''),r'^held-[0-9]{8}T[0-9]{12}$')
  self.assertEqual(req('POST','/api/admin/imports/dispatch',
                       {'action':'dismiss','dispatchId':bg_two['dispatchId'],'ticket':bg_two['dispatchTicket'],'confirmed':True},
                       cookie=cookie)[0],404)

  # Import preflight now treats the dismissed files as already known until undone in Sort imports.
  known_ids=server.uploads.known({
   'source':'windows-folder','library':lib_id,
   'photos':[{'id':'u2','rev':'2025-08-02T10:00:00Z'},{'id':'u3','rev':'2025-08-03T10:00:00Z'}]
  })['known']
  self.assertEqual(len(known_ids),2)

  _,_hdrs,final_prog=req('GET','/api/admin/imports/progress',cookie=cookie)
  final_bg=final_prog['background'][0]
  self.assertEqual((final_bg['state'],final_bg['added'],final_bg['failed'],final_bg['blocked']),('complete',1,2,0))
  hist=req('GET','/api/admin/imports',cookie=cookie)[2]['imports']
  self.assertEqual([h['batch'] for h in hist],[b_retry])
  with server.store.connect() as db:
   logged=[r[0] for r in db.execute("SELECT action FROM admin_log WHERE action IN ('import-retry','import-dismiss') ORDER BY id")]
  self.assertEqual(logged,['import-retry','import-dismiss','import-dismiss'])

  # Sort imports exposes the heldBatch as the latest undoable step, and Undo reopens both dismissed files for placement!
  held_before=req('GET','/api/admin/held',cookie=cookie)[2]
  self.assertEqual(held_before['last']['batch'],dismissed['heldBatch'])
  st_undo,_,undone=req('POST','/api/admin/held/undo',{'batch':dismissed['heldBatch']},cookie=cookie)
  self.assertEqual((st_undo,undone['returned']),(200,2))
  held_after=req('GET','/api/admin/held',cookie=cookie)[2]
  self.assertEqual(len(held_after['unsure']),2)
  first_unsure=held_after['unsure'][0]['id']
  st_add,_,added_held=req('POST','/api/admin/held/add-many',
                          {'photos':[{'photo':first_unsure,'members':['anna'],'differentPhoto':True,'notDocument':True}]},
                          cookie=cookie)
  self.assertEqual((st_add,added_held['added']),(200,1))

 def test_separate_admin_cookies_for_two_albums_on_one_host(self):
  import http.client
  from hosting import shared_edits

  def start_album(tag,admin_name,password):
   db_path=self.root/f'{tag}.sqlite3'
   srv=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost'},uploads=True,rehearsal=True)
   with srv.store.connect() as db:
    db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',(admin_name.lower(),admin_name,shared_edits.hash_password(password,rounds=100000),shared_edits.now(),shared_edits.now()))
   t=threading.Thread(target=srv.serve_forever,args=(.02,),daemon=True);t.start()
   self.addCleanup(lambda:(srv.shutdown(),srv.server_close(),srv.uploads.close(),t.join()))
   return srv

  first=start_album('first','Anna','first made-up pass')
  second=start_album('second','Ben','second made-up pass')
  self.assertNotEqual(first.admin_cookie,second.admin_cookie)
  self.assertTrue(first.admin_cookie.startswith(f'album_admin_{first.server_port}_'))
  self.assertTrue(second.admin_cookie.startswith(f'album_admin_{second.server_port}_'))

  def call(srv,method,path,payload=None,cookie=''):
   con=http.client.HTTPConnection('127.0.0.1',srv.server_port,timeout=10)
   try:
    hdrs={'Cookie':cookie} if cookie else {}
    body=None
    if payload is not None:
     body=json.dumps(payload).encode('utf-8')
     hdrs['Content-Type']='application/json'
    con.request(method,path,body=body,headers=hdrs)
    r=con.getresponse()
    return r.status,r.headers.get_all('Set-Cookie') or [],json.loads(r.read())
   finally:con.close()

  st_a,set_a,_=call(first,'POST','/api/admin/login',{'name':'Anna','password':'first made-up pass'})
  st_b,set_b,_=call(second,'POST','/api/admin/login',{'name':'Ben','password':'second made-up pass'})
  self.assertEqual((st_a,st_b),(200,200))
  ck_a=set_a[0].split(';',1)[0]
  ck_b=set_b[0].split(';',1)[0]
  self.assertTrue(ck_a.startswith(first.admin_cookie+'='))
  self.assertTrue(ck_b.startswith(second.admin_cookie+'='))

  # A browser sends every cookie for 127.0.0.1 to both ports; each album reads its own.
  both=f'{ck_a}; {ck_b}'
  self.assertEqual(call(first,'GET','/api/admin/session',cookie=both)[2]['name'],'Anna')
  self.assertEqual(call(second,'GET','/api/admin/session',cookie=both)[2]['name'],'Ben')

  # Signing out of the second album clears only its own cookie and leaves the first signed in.
  st_out,out_hdrs,_=call(second,'POST','/api/admin/logout',{},cookie=both)
  self.assertEqual(st_out,200)
  self.assertEqual(len(out_hdrs),1)
  self.assertTrue(out_hdrs[0].startswith(second.admin_cookie+'=;'))
  self.assertFalse(call(second,'GET','/api/admin/session',cookie=ck_a)[2]['authenticated'])
  self.assertEqual(call(first,'GET','/api/admin/session',cookie=ck_a)[2]['name'],'Anna')

  # A pre-upgrade browser holding the legacy album_admin cookie stays signed in and clears it on logout.
  legacy='album_admin='+ck_a.split('=',1)[1]
  self.assertEqual(call(first,'GET','/api/admin/session',cookie=legacy)[2]['name'],'Anna')
  st_out_legacy,legacy_hdrs,_=call(first,'POST','/api/admin/logout',{},cookie=legacy)
  self.assertEqual(st_out_legacy,200)
  cleared={h.split('=',1)[0] for h in legacy_hdrs}
  self.assertEqual(cleared,{first.admin_cookie,'album_admin'})
  self.assertFalse(call(first,'GET','/api/admin/session',cookie=legacy)[2]['authenticated'])

if __name__=='__main__':unittest.main()
