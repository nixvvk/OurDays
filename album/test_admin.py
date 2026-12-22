import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import serve,Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth


def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.lock:
        server.admin.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return 'album_admin=' + token
try:
 import PIL,pillow_heif
 HAVE_IMAGES=True
except ImportError:HAVE_IMAGES=False
PASSWORD='correct horse battery'
def album_jpeg(name):
 """A real small JPEG when Pillow is available (the upload index opens archive files), plain bytes otherwise."""
 if not HAVE_IMAGES:return b'JPEG-'+name.encode()
 from PIL import Image,ImageDraw
 seed=ord(name);im=Image.new('RGB',(300,200),(seed*3%255,60,140));d=ImageDraw.Draw(im)
 for n in range(8):d.ellipse((n*35,(n*seed)%120,n*35+30,(n*seed)%120+60),fill=((n*53+seed*7)%255,(seed*11)%255,n*29))
 out=io.BytesIO();im.save(out,'JPEG',quality=90);return out.getvalue()

class FaceAuditTests(unittest.TestCase):
 def setUp(self):
  from hosting import face_audit as audit
  self.a=audit
  self.db=sqlite3.connect(':memory:')
  self.addCleanup(self.db.close)
  audit.migrate(self.db)
  self.pool={i:'p'+str(i) for i in range(1,1001)}
 def answer(self,kind='yes'):
  group=self.a.page(self.db,'m','r')
  self.a.check(self.db,'m','r',[(i,kind) for i,p in group])
 def status(self):
  return self.a.status(self.db,'m','r')
 def finish(self):
  for _ in range(31):
   if self.status()['state']!='running':return
   self.answer()
  self.fail('audit did not finish')
 def test_advance_consent_cannot_override_a_wrong_or_unsure_answer(self):
  a,db=self.a,self.db
  with self.assertRaises(ValueError):a.start(db,'m','r',self.pool,apply_after='yes')
  for answer in ('no','unsure'):
   a.start(db,'m','r',self.pool,apply_after=True)
   self.assertTrue(self.status()['applyAfter'])
   group=a.page(db,'m','r')
   a.check(db,'m','r',[(i,answer if not n else 'yes') for n,(i,_) in enumerate(group)])
   self.finish()
   self.assertEqual(self.status()['state'],'insufficient')
   self.assertFalse(self.status()['applyAfter'])
   self.assertFalse(a.enabled(db,'m','r'))
   a.install(db,'m','r',self.pool)
   self.assertIsNone(db.execute('SELECT 1 FROM person_system').fetchone())
 def test_freeze_check_enable_then_pause(self):
  a,db=self.a,self.db
  with self.assertRaises(FileExistsError):a.toggle(db,'m','r',True)
  a.start(db,'m','r',self.pool)
  self.assertEqual(self.status()['planned'],238)
  with self.assertRaises(FileExistsError):a.start(db,'m','r',self.pool)
  first=a.page(db,'m','r')
  self.assertEqual(len(first),10)
  with self.assertRaises(ValueError):a.check(db,'m','r',[(i,'yes') for i,p in first[:-1]])
  for n in range(9):self.answer()
  self.assertEqual(self.status()['checked'],90)
  self.assertIsNone(self.status()['bound'])
  self.assertEqual(a.status(db,'m','new')['state'],'none')
  with self.assertRaises(FileExistsError):a.toggle(db,'m','r',True)
  self.finish()
  self.assertEqual(self.status()['bound'],.01)
  self.assertFalse(a.enabled(db,'m','r'))
  a.toggle(db,'m','r',True)
  self.assertFalse(a.enabled(db,'m','new'))
  self.assertTrue(a.enabled(db,'m','r'))
  a.install(db,'m','r',self.pool)
  self.assertEqual(len(a.page(db,'m','r')),5)
  a.install(db,'m','r',self.pool)
  self.answer('no')
  self.assertEqual(self.status()['state'],'paused')
  self.assertFalse(a.enabled(db,'m','r'))
  with self.assertRaises(FileExistsError):a.toggle(db,'m','r',True)
  self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],995)
  self.assertEqual(db.execute('SELECT count(*) FROM person_rejected').fetchone()[0],5)
 def test_recheck_can_reject_an_existing_system_name(self):
  a,db=self.a,self.db
  a.start(db,'m','r',self.pool)
  self.finish()
  a.toggle(db,'m','r',True)
  a.install(db,'m','r',self.pool)
  controls=a.page(db,'m','r')
  a.check(db,'m','r',[(i,'no' if n==0 else 'yes') for n,(i,p) in enumerate(controls)])
  self.assertEqual(self.status()['state'],'paused')
  a.start(db,'m','r',self.pool)
  page=a.page(db,'m','r')
  face,photo=page[0]
  self.assertEqual(db.execute('SELECT member FROM person_system WHERE face=?',(face,)).fetchone(),('m',))
  for i,p in page[1:3]:db.execute('UPDATE person_system SET control=1 WHERE face=?',(i,))
  a.check(db,'m','r',[(i,'no' if not n else 'unsure' if n==1 else 'yes') for n,(i,p) in enumerate(page)])
  self.assertIsNone(db.execute('SELECT 1 FROM person_system WHERE face=?',(face,)).fetchone())
  self.assertEqual(db.execute('SELECT member,photo FROM person_rejected WHERE face=?',(face,)).fetchone(),('m',photo))
  for n in (1,2):
   self.assertEqual(db.execute('SELECT control FROM person_system WHERE face=?',(page[n][0],)).fetchone(),(n+1,))
  self.assertEqual(self.status()['state'],'running')
  self.finish()
  self.assertEqual(self.status()['state'],'insufficient')
  self.assertFalse(a.enabled(db,'m','r'))

 def test_followup_prefers_not_to_repeat_the_sample(self):
  a,db=self.a,self.db
  a.start(db,'m','r',self.pool)
  self.finish()
  a.toggle(db,'m','r',True)
  checked=[i for i, in db.execute('SELECT face FROM person_sample WHERE answer IS NOT NULL')]
  fresh=[i for i in self.pool if i not in checked][:5]
  with patch.object(a.random.SystemRandom,'sample',lambda _,items,n:items[:n]):
   a.install(db,'m','r',{i:self.pool[i] for i in checked+fresh})
  self.assertEqual(set(dict(a.page(db,'m','r'))),set(fresh))

 def test_pass_covers_only_the_original_face_photo_pairs(self):
  a,db=self.a,self.db
  a.start(db,'m','r',self.pool)
  self.finish()
  a.toggle(db,'m','r',True)
  a.install(db,'m','r',{1:'other',3000:'p2',4000:'late',4:'p4'})
  self.assertEqual(list(db.execute('SELECT face,photo FROM person_system')),[(4,'p4')])
  self.assertEqual(a.page(db,'m','r'),[(4,'p4')])

 def test_answered_controls_are_not_blind_examples_after_a_pause(self):
  a,db=self.a,self.db
  a.start(db,'m','r',self.pool)
  self.finish()
  a.toggle(db,'m','r',True)
  fresh=a.fresh_pool(db,'m',self.pool)
  a.install(db,'m','r',fresh)
  controls=dict(a.page(db,'m','r'))
  self.assertEqual(len(controls),5)
  a.check(db,'m','r',[(i,'yes' if n else 'unsure') for n,i in enumerate(controls)])
  self.assertFalse(a.page(db,'m','r'))
  victim=next(i for i in fresh if i not in controls)
  a.remove(db,'m',victim)
  self.assertEqual(self.status()['state'],'paused')
  # A rebuilt index can assign a different integer to the same picture.
  moved={i+1000:p for i,p in fresh.items()}
  again=a.fresh_pool(db,'m',moved)
  self.assertTrue(set(controls.values()).isdisjoint(again.values()))
  self.assertEqual(len(again),len(fresh)-6)
  self.assertTrue(set(controls).isdisjoint(dict(a.page(db,'m','r'))))
  self.assertEqual(a.fresh_pool(db,'other',moved),moved)
 def test_undersized_and_uncertain(self):
  a,db=self.a,self.db
  a.start(db,'m','r',{1:'p'})
  self.assertEqual(a.status(db,'m','r',1)['state'],'insufficient')
  a.start(db,'m','r',self.pool)
  self.answer('unsure')
  self.finish()
  self.assertEqual(self.status()['checked'],228)
  self.assertIsNone(self.status()['bound'])
  self.assertEqual(self.status()['state'],'insufficient')
  # A smaller retry must leave the fixed sample and its answers intact.
  with self.assertRaises(FileExistsError):a.start(db,'m','r',{1:'other'})
  self.assertEqual(self.status()['checked'],228)
  self.assertEqual(a.required(100000),298)
 def test_retry_uses_fresh_photos_keeps_failed_answers_and_requires_enable(self):
  a,db=self.a,self.db
  a.start(db,'m','r',self.pool)
  top=a.page(db,'m','r')
  a.check(db,'m','r',[(i,kind) for (i,p),kind in zip(top,['no','unsure']+['yes']*8)])
  self.finish()
  self.assertEqual(self.status()['state'],'insufficient')
  seen=dict(db.execute("SELECT face,photo FROM person_sample WHERE answer IS NOT NULL"))
  moved=dict(self.pool)
  del moved[top[0][0]]
  moved[1001]=top[0][1]
  a.start(db,'m','r',moved)
  self.assertEqual((self.status()['checked'],self.status()['candidates']),(0,762))
  self.assertEqual(db.execute("SELECT count(*) FROM person_sample WHERE answer IS NOT NULL").fetchone()[0],238)
  for _ in range((self.status()['planned']+9)//10):
   page=a.page(db,'m','r')
   self.assertTrue(all(i not in seen and p not in seen.values() for i,p in page))
   self.answer()
  self.assertFalse(a.enabled(db,'m','r'))
  a.toggle(db,'m','r',True)
  a.install(db,'m','r',moved)
  for _,p in top[:2]:self.assertIsNone(db.execute("SELECT 1 FROM person_system WHERE photo=?",(p,)).fetchone())
  victim=db.execute("SELECT face FROM person_system LIMIT 1").fetchone()[0]
  a.remove(db,'m',victim)
  self.assertEqual(self.status()['state'],'paused')
  a.start(db,'m','r',moved)
  self.assertFalse(a.enabled(db,'m','r'))
  self.assertEqual((self.status()['state'],self.status()['checked']),('running',0))
  self.assertFalse(db.execute("SELECT 1 FROM person_sample WHERE rule='r' AND face=?",(victim,)).fetchone())
  with self.assertRaises(FileExistsError):a.toggle(db,'m','r',True)
 def test_startup_without_optional_recognition_package(self):
  import importlib.util,sys
  spec=importlib.util.find_spec('hosting.face_candidates')
  module=importlib.util.module_from_spec(spec)
  with patch.dict(sys.modules,{'hosting.people_worker':None,'recognition.pins':None}):
   spec.loader.exec_module(module)
   self.assertTrue(callable(module.inventory))
 def test_prebirth_example_cannot_verify_a_childhood_match(self):
  from hosting.face_candidates import plan
  from types import SimpleNamespace
  photos=[dict(photo=p,names=[],event=p,date=d) for p,d in [('earlier','1999-06-01'),('later','2001-06-01')]]
  data=dict(photos=photos,rule={'version':'v'},saved=[{'is':'m','photo':'earlier'}])
  source=SimpleNamespace(data=data,birthdays={'m':'2000-01-01'},calendar={p['photo']:p for p in photos})
  out=dict(faces=[dict(photo='later',index=0,eligible='m')],people={'m':{}})
  first,targets=plan(source,out)
  self.assertEqual(targets,{})
  source.birthdays['m']='2000'
  self.assertFalse(plan(source,out)[1])
  source.birthdays['m']='1999-06-02'
  self.assertFalse(plan(source,out)[1])
  source.birthdays['m']='1999-06-01'
  self.assertEqual(plan(source,out)[1],{('later',0):'m'})
  photos[0]['ineligible']=['m']
  self.assertFalse(plan(source,out)[1])

 def test_independent_candidate_pool(self):
  from hosting.face_candidates import plan
  from types import SimpleNamespace
  photos=[dict(photo=str(i),names=[],date='2030-07-14',event=str(i)) for i in range(7)]
  photos[0]['names']=['m']
  photos[1]['event']='0'
  photos[2]['links']=photos[3]['links']=['same']
  photos[5]['date']='2029-01-03'
  photos[6]['links']=photos[0]['links']=['duplicate']
  source=SimpleNamespace(data=dict(photos=photos,rule={'version':'v'},saved=[]),birthdays={'m':'2000'},calendar={p['photo']:p for p in photos},
                         files={str(i):(None,'1') for i in range(7)})
  rows=[dict(photo=str(i),index=0,eligible='m' if i else None,person=None if i else 'm',reference=not i)
        for i in range(7)]
  out=dict(faces=rows,people={'m':{}})
  first,targets=plan(source,out)
  self.assertEqual(set(targets),{('2',0),('4',0),('5',0)})
  source.birthdays['m']='2020'
  second,targets=plan(source,out)
  self.assertFalse(targets)
  self.assertNotEqual(first,second)
  source.data['saved']=[{'is':'m','photo':'0'}]
  second,targets=plan(source,out)
  self.assertEqual(len(targets),3)
  source.files['0']=(None,'2')
  self.assertNotEqual(second,plan(source,out)[0])
 def test_age(self):
  a=self.a.eligible_age
  day={'date':'2016-05-04'}
  self.assertFalse(a(day,None,[2015]))
  self.assertTrue(a(day,None,[2016]))
  self.assertFalse(a(day,'2017',[]))
  self.assertFalse(a(day,'2000',[2016]))
  self.assertFalse(a(day,'2003-10-11',[2020]))
  self.assertTrue(a(day,'2003-10-11',[2018]))
  self.assertTrue(a(day,'1998',[]))
  self.assertFalse(a(dict(day,dateFrom='event'),'1998',[2016]))
  self.assertFalse(a({'date':'2016'},'1998',[2016]))

class AdminBase(unittest.TestCase):
 uploads=False
 rehearsal=False
 def extra_events(self,photos):return []
 def manifest(self):return {'years':[{'year':'2020','url':'/assets/year.json'}]}
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);(self.root/'assets').mkdir();(self.root/'media').mkdir()
  for name in ('a','b','c'):(self.root/f'media/{name}.jpg').write_bytes(album_jpeg(name))
  photos=[{'id':f'photo-{n}','src':f'/media/{n}.jpg','preview':f'/media/{n}.jpg','thumb':f'/media/{n}.jpg','date':f'2020-05-0{i+1}T10:00:00'} for i,n in enumerate('abc')]
  (self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8');(self.root/'assets/index.json').write_text(json.dumps(self.manifest()),encoding='utf-8')
  events=[{'id':'event','title':'Summer','place':'Sea','start':'2020-05-01','end':'2020-05-03','cover':'photo-a','photos':photos}]+self.extra_events(photos)
  (self.root/'assets/year.json').write_text(json.dumps({'events':events}),encoding='utf-8')
  self.password_file=self.root/'admin-password';self.password_file.write_text('# admin\n'+hash_password(PASSWORD,rounds=100000)+'\n',encoding='utf-8')
  self.server=serve(self.root,self.root/'edits.sqlite3',0,uploads=self.uploads,admin_password_file=self.password_file,rehearsal=self.rehearsal);self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1]);self.cookie=''
 def tearDown(self):
  if getattr(self.server,'uploads',None):self.server.uploads.close()
  self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,payload=None,headers=None,raw=False):
  h={'Content-Type':'application/json'} if payload is not None else {}
  if self.cookie:h['Cookie']=self.cookie
  elif path.startswith('/api/admin/events/'):h['Cookie']=admin_cookie(self.server)
  h.update(headers or {})
  req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=h)
  try:
   with urllib.request.urlopen(req) as r:
    if r.headers.get('Set-Cookie'):self.cookie=r.headers['Set-Cookie'].split(';')[0]
    return (r.status,r.read()) if raw else (r.status,json.load(r))
  except urllib.error.HTTPError as e:return e.code,(e.read() if raw else json.load(e))
 def login(self):
  status,_=self.request('/api/admin/login',{'password':PASSWORD});self.assertEqual(status,200);self.assertTrue(self.cookie.startswith('album_admin='))
 def hide(self,ids,revision=0):
  status,d=self.request('/api/admin/events/event',{'hiddenPhotos':ids,'revision':revision});self.assertEqual(status,200,d);return d
class TrainingTests(AdminBase):
 root_url='/api/admin/training'
 def test_face_dashboard_distinguishes_unconfigured_reader_from_empty_album(self):
  from types import SimpleNamespace
  self.assertEqual(self.request(self.root_url)[0],401)
  self.login()
  def module():
   return next(m for m in self.request(self.root_url)[1]['modules'] if m['module']=='faces')
  self.assertIs(module()['readerConfigured'],False)
  self.assertEqual(module()['readerState'],'off')
  self.assertIs(module()['startingParameters'],True)
  handler=SimpleNamespace(reader=None)
  service=SimpleNamespace(processing_handlers={'faces':handler})
  with patch.object(self.server.store,'uploads',service,create=True):
   self.assertIs(module()['readerConfigured'],False)
   handler.reader=object()
   self.assertIs(module()['readerConfigured'],True)
   self.assertEqual(module()['readerState'],'unknown')
   handler.reader=SimpleNamespace(failed=True)
   self.assertEqual(module()['readerState'],'needs')
   self.assertEqual(module()['agreement'],[])

 def test_retry_is_private_and_resumes_once_from_last_committed_position(self):
  from contextlib import closing
  from hosting import processing as q
  api='/api/admin/processing'
  self.assertEqual(self.request(api+'/retry',{})[0],401)
  self.login()
  with closing(self.server.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    q.published(db,['sample-a','sample-b'])
   self.assertTrue(q.finish(db,q.take(db,q.STAGES,limit=1),lambda conn:None))
   def exhaust():
    for _ in range(3):q.finish(db,q.take(db,q.STAGES),None)
   exhaust()
   jobs=self.request(self.root_url)[1]['jobs']
   self.assertNotIn('sample',str(jobs))
   first=jobs['revision']
   self.assertEqual(first,self.request(api)[1]['revision'])
   self.assertTrue(0<=first<2**53)
   def retry(key,rev=first):
    return self.request(api+'/retry',{'revision':rev,'retry':key})
   self.assertEqual(retry('bad',True)[0],400)
   self.assertEqual(retry('one'),(200,{'ok':True,'retried':1}))
   self.assertNotIn('revision',self.request(api)[1])
   self.assertNotIn('revision',self.request(self.root_url)[1]['jobs'])
   exhaust()
   later=self.request(api)[1]['revision']
   self.assertNotEqual(first,later)
   self.assertEqual(retry('one'),(200,{'ok':True,'retried':1}))
   self.assertEqual(retry('one',later)[0],409)
   self.assertEqual(retry('two'),(409,{'refresh':True}))
   with db:
    db.execute('UPDATE training_receipt SET created=0')
    q.save_receipt(db,'Fern','other','hash',{})
   # Another identical failure must not look like the original after receipt pruning.
   self.assertEqual(self.request(api)[1]['revision'],later)
   self.assertEqual(retry('one')[0],409)
   self.assertEqual(retry('two',later)[0],200)
   task=q.take(db,q.STAGES)
   self.assertEqual(task.photos,('upload-sample-b',))
   self.assertTrue(q.finish(db,task,lambda conn:None))
   self.assertEqual(q.take(db,q.STAGES).module,q.STAGES[1])
 def test_retry_skips_superseded_and_undone_rules(self):
  from contextlib import closing
  from hosting import processing as q,training_journal as journal
  self.login()
  with closing(self.server.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    ids=[journal.start(db,m,['sample']) for m in q.STAGES[:3]]
   runs={('run',m) for m in q.STAGES}
   for _ in range(9):q.finish(db,q.take(db,runs),None)
   with db:
    db.execute('BEGIN IMMEDIATE')
    journal.start(db,q.STAGES[0],[])
    journal.undo(None,db,q.STAGES[1],ids[1],'admin')
   api='/api/admin/processing'
   rev=self.request(api)[1]['revision']
   self.assertEqual(self.request(api+'/retry',dict(revision=rev,retry='again')),(200,dict(ok=True,retried=1)))
   self.assertEqual(db.execute('SELECT state FROM training_run ORDER BY id').fetchall(),
                    [('stale',),('undone',),('running',),('done',)])
   self.assertEqual(q.take(db,runs).module,q.STAGES[2])
 def test_failed_training_withdrawal_resumes_only_unfinished_survivors(self):
  from hosting import processing as q,training_journal as j
  from contextlib import closing
  self.login()
  api='/api/admin/processing'
  handlers={('run','documents')}
  with closing(self.server.store.connect()) as db:
   with db:old=j.start(db,'documents',['a','b','c'])
   self.assertTrue(q.finish(db,q.take(db,handlers,limit=1),lambda conn:None))
   for _ in range(3):q.finish(db,q.take(db,handlers),None)
   old_revision=q.failure_revision(db)
   with db:q.invalidate(db,['c'])
   self.assertIsNone(q.take(db,handlers))
   fresh=self.request(api)[1]
   self.assertEqual(fresh.get('failed'),1)
   self.assertNotEqual(fresh['revision'],old_revision)
   self.assertEqual(self.request(api+'/retry',dict(revision=old_revision,retry='old'))[0],409)
   self.assertEqual(self.request(api+'/retry',dict(revision=fresh['revision'],retry='new'))[1]['retried'],1)
   part=q.take(db,handlers)
   self.assertEqual(part.photos,('b',))
   self.assertNotEqual(part.retry,'run:'+str(old))
   self.assertTrue(q.finish(db,part,lambda conn:None))
   self.assertIsNone(q.take(db,handlers))
 def test_superseded_failure_is_not_recreated_and_pending_restore_cannot_retry(self):
  from hosting import processing as q,training_journal as j,training
  with self.server.store.connect() as db:
   with db:j.start(db,'documents',['a','b'])
   for _ in range(3):q.finish(db,q.take(db,{('run','documents')}),None)
   with db:db.execute("INSERT INTO settings VALUES('restore.pending','1','now')")
   self.assertIsNone(q.failure_revision(db))
   self.assertNotIn('revision',training.dashboard(db)['jobs'])
   with db:
    db.execute("DELETE FROM settings WHERE key='restore.pending'")
    j.start(db,'documents',['other'])
    q.invalidate(db,['a'])
   self.assertIsNone(q.failure_revision(db))
   self.assertEqual(q.take(db,{('run','documents')}).photos,('other',))
 def test_retry_after_a_withdrawal_only_requeues_the_survivors(self):
  from contextlib import closing
  from hosting import processing as q
  self.login()
  with closing(self.server.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    q.published(db,['sample-a','sample-b'])
   for _ in range(3):q.finish(db,q.take(db,q.STAGES),None)
   with db:q.invalidate(db,['upload-sample-b'])
   self.assertIsNone(q.take(db,q.STAGES))
   api='/api/admin/processing'
   rev=self.request(api)[1]['revision']
   self.assertEqual(self.request(api+'/retry',dict(revision=rev,retry='new'))[0],200)
   for module in q.STAGES:
    part=q.take(db,q.STAGES)
    self.assertEqual((part.module,part.photos),(module,('upload-sample-a',)))
    q.finish(db,part,lambda conn:None)
 def test_filter_pass_batches_saved_scores_but_yields_after_each_new_image(self):
  from contextlib import closing
  from hosting import processing,document_rounds,training_journal
  admin=self.server.admin
  handler=document_rounds.Documents(admin)
  handlers={'documents':handler}
  with closing(admin.store.connect()) as db:
   photos=['photo-a','photo-b','photo-c']
   with db:
    db.execute('BEGIN IMMEDIATE')
    training_journal.start(db,'documents',photos)
   part=processing.take(db,handlers)
   self.assertEqual(part.photos,tuple(photos))
   with patch.object(handler,'score',side_effect=AssertionError):
    self.assertTrue(processing.finish(db,part,handler(part)))
   with db:
    db.execute('BEGIN IMMEDIATE')
    processing.enqueue(db,'rescore-all','documents','cache-test','1',photos)
   scan=processing.take(db,handlers)
   self.assertEqual(scan.photos,('photo-a',))

 def test_face_retry_delay_and_training_counts_survive_reopening(self):
  from hosting import processing
  self.login()
  def conflict(part):
   raise processing.FaceRevisionChanged
  handlers={'faces':conflict,'documents':lambda part:lambda con:None}
  with opened(self.server.store.db) as db,patch.object(processing,'time',wraps=time) as clock:
   clock.time.return_value=100
   with db:
    db.execute('BEGIN IMMEDIATE')
    first=processing.enqueue(db,'index-new','faces','first','1',['private-a'])
    processing.enqueue(db,'index-new','faces','next','1',['private-b'])
    processing.enqueue(db,'index-new','documents','other','1',['private-c'])
   self.assertFalse(processing.work(db,handlers))
   self.assertTrue(processing.work(db,handlers))  # Other stages stay available.
   self.assertIsNone(processing.take(db,handlers))
   with opened(self.server.store.db) as fresh:
    self.assertIsNone(processing.take(fresh,handlers,clock=159))
    clock.time.return_value=160
    self.assertFalse(processing.work(fresh,handlers))
   self.assertEqual(self.request(self.root_url)[1]['jobs']['faceRevisionRetries'],[2])
   self.assertEqual(db.execute("SELECT cursor,attempts FROM processing_job WHERE id=?",(first,)).fetchone(),(0,0))
   clock.time.return_value=220
   handlers['faces']=lambda part:lambda con:None
   self.assertTrue(processing.work(db,handlers))
   self.assertNotIn('faceRevisionRetries',self.request(self.root_url)[1]['jobs'])
   handlers['faces']=conflict
   self.assertFalse(processing.work(db,handlers))
   self.assertEqual(self.request(self.root_url)[1]['jobs']['faceRevisionRetries'],[1])

 def test_pending_face_job_survives_revision_delay_upgrade(self):
  from hosting import processing,shared_edits
  with patch.object(shared_edits,'SCHEMA_VERSION',16):
   old=Store(self.root,self.root/'before.sqlite3')
  with opened(old.db) as db:
   db.execute('BEGIN IMMEDIATE')
   job=processing.enqueue(db,'index-new','faces','first','1',['photo-a'])
  Store(self.root,old.db)
  with opened(old.db) as db:
   self.assertEqual(db.execute('SELECT revision_retries,resume_after FROM processing_job').fetchone(),(0,0))
   self.assertEqual(processing.take(db,['faces']).job,job)
 def test_failed_stage_shows_which_jobs_cannot_start(self):
  from hosting import processing
  self.login()
  with opened(self.server.store.db,timeout=10) as db:
   db.execute('BEGIN IMMEDIATE')
   processing.published(db,['sample'])
   db.commit()
   for _ in range(3):processing.finish(db,processing.take(db,processing.STAGES),None)
  jobs=self.request(self.root_url)[1]['jobs']
  self.assertEqual((jobs['failed'],jobs['blocked']),(1,4))
  self.assertEqual((jobs['failedJobs'],jobs['fileErrors']),(1,0))
  self.assertEqual(set(jobs['blockedModules']),set(processing.STAGES[1:]))
  self.assertNotIn('sample',str(jobs))
 def test_document_stop_counts_consecutive_rounds_and_needs_two_misses(self):
  from hosting import training as t
  with opened(self.server.admin.store.db) as db:
   for v in range(1,8):
    cards=[t.Card((f'p{v}-{i}',),'border',.35,'day') for i in range(2)]
    selected=t.choose(db,'documents',cards)
    follow=v not in (1,6)
    t.save_round(db,'documents',v,'',selected,follow=follow)
    for _ in range(2):
     q=t.current(db,'documents',0)['question']
     t.answer(db,'documents',0,v,'Sky',dict(answer='ordinary' if v==7 else 'document',question=q['id'],retry=str(q['id'])))
    db.execute("INSERT INTO training_rule VALUES('documents',?,'{}',1,'answers',2)",(v+1,))
    fresh=[t.Card(('fresh',),'border',.35,'next')]
    self.assertEqual(bool(t.follow_up(db,'documents',v+1,fresh)),v not in (5,7))
 def test_stop_after_five_or_after_eight_with_one_miss(self):
  from hosting import training as t
  self.assertTrue(t.should_continue(3,[False]*7))
  self.assertFalse(t.should_continue(2,[False]*7+[True]))
  self.assertTrue(t.should_continue(4,[False]*8+[True]*2))
  self.assertFalse(t.should_continue(5,[True]*10))
 def test_audit_sample_does_not_block_an_edit_and_discards_the_stale_pool(self):
  self.login()
  admin=self.server.admin
  url=self.root_url+'/documents/audit'
  def source(db):
   with opened(admin.store.db,timeout=.15) as second:
    second.execute("INSERT INTO admin_purged VALUES('removed','day','admin','now')")
   return {'removed':('document','moment')},set()
  admin.training_candidates={'documents':source}
  body=dict(retry='audit-edit',revision=0)
  self.assertEqual(self.request(url,body)[0],409)
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM training_audit').fetchone()[0],0)
  admin.training_candidates={'documents':lambda db:({'sample':('document','moment')},set())}
  self.assertEqual(self.request(url,body)[0],200)

 def test_audit_freezes_independent_cases_and_never_uses_partial_results(self):
  from contextlib import closing
  from hosting import filter_audit as audit,training
  from recognition.evaluation import _upper_count
  self.login()
  api=self.root_url+'/documents'
  admin=self.server.admin
  from types import SimpleNamespace
  admin.training_snapshots={'documents':SimpleNamespace(model='test',failures=set(),snapshot=lambda db,extra:None)}
  fixtures={f'item-{i}':('document',f'scene-{i}') for i in range(1000)}
  fixtures.update({'sibling':('document','scene-3'),'related':('document','seen')})
  admin.training_candidates={'documents':lambda db: (fixtures,{'seen'})}
  with closing(admin.store.connect()) as db:
   for wrong in (0,1,7,60):
    self.assertEqual(audit.bound(1000,60,wrong),_upper_count(1000,60,wrong)/1000)
   start=dict(retry='first-audit',revision=0)
   result=self.request(api+'/audit',start)
   self.assertEqual(result[0],200,result)
   self.assertEqual(result,self.request(api+'/audit',start))
   self.assertEqual(self.request(api+'/audit',dict(start,retry='again',revision=1))[0],409)
   fixtures['late']=('document','late')
   saved=[]
   for n in range(60):
    row=self.request(api+'/round')[1]
    q=row['question']
    self.assertLessEqual(row['total'],10)
    self.assertEqual(q['kind'],'audit')
    saved.extend(q['photos'])
    state=training.dashboard(db,admin)['modules'][0]['audit']
    self.assertEqual((state['state'],state['checked'],state['bound']),('running',n,None))
    self.assertFalse(audit.approved(db,'documents',admin))
    body=dict(retry='vote-'+str(n),revision=row['revision'],question=q['id'],answer='document')
    self.assertEqual(self.request(api+'/answer',body)[0],200)
   self.assertEqual(len(set(saved)),60)
   item=training.dashboard(db,admin)['modules'][0]
   self.assertFalse(item['audit']['enabled'])
   self.assertFalse(audit.approved(db,'documents',admin))
   self.assertEqual(db.execute("SELECT count(*) FROM training_run").fetchone()[0],0)
   body=dict(enabled=True,revision=item['revision'],retry='enable')
   code,first=self.request(api+'/toggle',body)
   self.assertEqual(code,200,first)
   self.assertTrue(first['enabled'])
   self.assertEqual(self.request(api+'/toggle',body),(code,first))
   self.assertEqual(self.request(api+'/toggle',dict(body,retry='stale'))[0],409)
   jobs=db.execute("SELECT photo FROM processing_item JOIN processing_job ON job=id WHERE retry=?",
                   ('run:'+str(first['run']),)).fetchall()
   self.assertEqual(len(jobs),940)
   self.assertFalse(set(saved).intersection(p for p, in jobs))
   allowed=audit.approved(db,'documents',admin)
   self.assertEqual(len(allowed),1000)
   with patch.dict(vars(admin),training_snapshots={'documents':SimpleNamespace(model='changed')}):
    self.assertFalse(audit.approved(db,'documents',admin))
    self.assertEqual(audit.status(db,'documents',admin)['state'],'paused')
   self.assertFalse({'late','related'}.intersection(allowed))
   self.assertFalse({'item-3','sibling'}.issubset(allowed))
   self.assertEqual(audit.approved(db,'nudity',admin),{})
   item=training.dashboard(db,admin)['modules'][0]
   self.assertEqual((item['audit']['state'],item['audit']['bound']),('passed',.047))
   self.assertEqual((item['rounds'],item['answers'],item['version']),(0,0,1))
   with db:db.execute("UPDATE training_module SET version=2 WHERE module='documents'")
   self.assertFalse(audit.approved(db,'documents',admin))

 def test_documents_check_all_photos_again_hides_matches_keeps_decisions_and_stops(self):
  import threading
  from hosting import document_rounds,document_scan
  route='/api/admin/document-scan'
  self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],401)
  self.login()
  admin=self.server.admin
  self.assertFalse(self.request(route)[1]['available'])
  worker=document_rounds.Documents(admin)
  gate=threading.Event();gate.set();seen=[]
  def extract(path,original):
   seen.append(path.name);gate.wait(5)
   return dict(mrz=1) if path.name.startswith('a') else dict()
  worker.extract=extract
  def wait():
   for _ in range(250):
    state=self.request(route)[1]
    if state['state'] not in ('running','stopping'):return state
    time.sleep(.02)
   self.fail('Check never stopped')
  with patch.object(document_scan.Scan,'worker',lambda self:worker):
   self.assertTrue(self.request(route)[1]['available'])
   for body in (dict(action='start'),dict(action='start',confirmed=1),dict(action='start',confirmed=True,extra=1)):
    self.assertEqual(self.request(route,body)[0],400)
   self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],200)
   state=wait()
   self.assertEqual((state['state'],state['found'],state['errors']),('done',1,0))
   self.assertEqual(state['checked'],state['total'])
   self.assertNotIn('photo-',json.dumps(state))
   self.assertIn('photo-a',admin.hidden_ids())
   hidden=self.request('/api/admin/training/hidden?module=documents')[1]
   self.assertEqual([i['photo'] for i in hidden['items']],['photo-a'])
   # Shown in the album again: a second check leaves it alone, and checks nothing that is still hidden.
   r=self.request('/api/admin/training/hidden/return',dict(module='documents',photos=['photo-a'],revision=hidden['revision'],retry='return-a'))
   self.assertEqual(r[0],200,r)
   self.assertNotIn('photo-a',admin.hidden_ids())
   self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],200)
   state=wait()
   self.assertEqual((state['state'],state['found']),('done',0))
   self.assertNotIn('photo-a',admin.hidden_ids())
   # One check at a time, and Stop ends it after the photo being read.
   gate.clear();del seen[:]
   score=worker.score
   def slow(photo,entry):
    seen.append(photo);gate.wait(5);return score(photo,entry)
   worker.score=slow
   self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],200)
   for _ in range(250):
    if seen:break
    time.sleep(.02)
   self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],409)
   self.assertEqual(self.request(route,dict(action='stop'))[1]['state'],'stopping')
   gate.set()
   self.assertEqual(wait()['state'],'stopped')
   self.assertNotIn('photo-a',admin.hidden_ids())
   # A Stop while the last photo is read still ends as stopped, not done.
   total=state['total'];gate.clear();del seen[:]
   def last(photo,entry):
    seen.append(photo)
    if len(seen)==total:gate.wait(5)
    return score(photo,entry)
   worker.score=last
   self.assertEqual(self.request(route,dict(action='start',confirmed=True))[0],200)
   for _ in range(250):
    if len(seen)==total:break
    time.sleep(.02)
   self.assertEqual(self.request(route,dict(action='stop'))[1]['state'],'stopping')
   gate.set()
   self.assertEqual(wait()['state'],'stopped')
 def test_small_verification_applies_hides_without_a_pass_and_binds_restored_rules(self):
  from hosting import document_rounds,filter_audit,processing_backup,training_journal
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda *_:dict(dense=1)
  worker.score('photo-a',admin.review_index()['photo-a'][1])
  api=self.root_url+'/documents'
  self.assertEqual(self.request(api+'/audit',dict(retry='first',revision=0))[0],200)
  q=self.request(api+'/round')[1]['question']
  self.assertEqual(self.request(api+'/answer',dict(retry='once',revision=1,question=q['id'],answer='document'))[0],200)
  self.assertIn('photo-a',admin.hidden_ids())
  with opened(admin.store.db) as db:
   self.assertEqual(filter_audit.status(db,'documents',admin)['state'],'insufficient')
   self.assertFalse(filter_audit.approved(db,'documents',admin))
   before=processing_backup.proof(db)['decisionsSHA256']
   db.execute("UPDATE training_audit SET policy='tampered'")
   self.assertNotEqual(before,processing_backup.proof(db)['decisionsSHA256'])
   db.rollback()
   db.execute("INSERT INTO training_rule VALUES('documents',2,'{}',1,'answers',1)")
   db.execute("UPDATE training_module SET version=2 WHERE module='documents'")
   training_journal.recalculate(admin,db,'documents',1)
   self.assertEqual(filter_audit.status(db,'documents',admin)['state'],'paused')
   self.assertEqual(filter_audit.status(db,'documents',admin)['planned'],1)
   db.execute("UPDATE training_run SET state='done'")
  self.assertEqual(self.request(api+'/audit',dict(retry='again',revision=2))[0],409)

 def test_wrong_answer_fails_without_training_and_preserves_a_manual_hold(self):
  from hosting import document_rounds,filter_audit
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  admin.training_candidates={'documents':lambda db:({f'photo-{x}':('document',x) for x in 'abc'},set())}
  api=self.root_url+'/documents'
  self.assertEqual(self.request(api+'/audit',dict(retry='test',revision=0))[0],200)
  for _ in range(3):
   row=self.request(api+'/round')[1]
   q=row['question']
   vote={'photo-a':'ordinary','photo-b':'unsure','photo-c':'screenshot'}[q['photos'][0]]
   if vote=='ordinary':
    with opened(admin.store.db) as db:
     admin.decide_holds(db,admin.store.events(),'manual',{'photo-a'},set(),'Sky')
   self.assertEqual(self.request(api+'/answer',dict(retry=str(q['id']),revision=row['revision'],question=q['id'],answer=vote))[0],200)
  self.assertEqual(admin.hidden_ids(),{'photo-a','photo-c'})
  with opened(admin.store.db) as db:
   audit=filter_audit.status(db,'documents',admin)
   self.assertEqual((audit['errors'],audit['unsure'],audit['state']),(3,1,'insufficient'))
   self.assertEqual(worker.learn(db,{}),{})

 def test_changed_reader_cannot_inherit_a_filter_audit(self):
  from hosting import document_rounds,filter_audit
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda *_:dict(dense=1)
  worker.score('photo-a',admin.review_index()['photo-a'][1])
  api=self.root_url+'/documents'
  self.assertEqual(self.request(api+'/audit',dict(retry='start',revision=0))[0],200)
  q=self.request(api+'/round')[1]['question']
  with patch.object(document_rounds.Documents,'model','changed'):
   post=dict(retry='last',revision=1,question=q['id'],answer='document')
   result=self.request(api+'/answer',post)
   self.assertEqual(result[0],200)
   self.assertIsNone(result[1]['run'])
   with opened(admin.store.db) as db:
    self.assertFalse(filter_audit.approved(db,'documents',admin))
    self.assertEqual(filter_audit.status(db,'documents')['state'],'paused')

 def test_unsure_does_not_pass_a_complete_sample_or_allow_rerolling(self):
  from contextlib import closing
  from hosting import filter_audit as audit
  self.login()
  api=self.root_url+'/nudity'
  admin=self.server.admin
  admin.training_candidates={'nudity':lambda db: ({'sample':('sensitive','test-day')},set())}
  self.assertEqual(self.request(api+'/audit',dict(retry='begin',revision=0))[0],200)
  q=self.request(api+'/round')[1]['question']
  self.assertEqual(self.request(api+'/answer',dict(retry='one',revision=1,question=q['id'],answer='unsure'))[0],200)
  self.assertEqual(self.request(api+'/audit',dict(retry='restart',revision=2))[0],409)
  with closing(admin.store.connect()) as db:
   self.assertFalse(audit.approved(db,'nudity',admin))
   self.assertEqual(audit.status(db,'nudity')['state'],'insufficient')

 def test_check_minimum_and_equivalent_default_limits(self):
  from hosting import filter_audit,privacy_rounds
  self.login()
  modules=self.request(self.root_url)[1]['modules']
  for m in modules:
   if m['module'] in ('documents','nudity'):
    self.assertEqual(m['audit']['minimum'],60)
  with opened(self.server.admin.store.db) as db:
   old=filter_audit.policy(db,'nudity','example')
   rule=privacy_rounds.fit([])
   db.execute("UPDATE training_rule SET rule=? WHERE module='nudity'",(json.dumps(rule),))
   self.assertEqual(filter_audit.policy(db,'nudity','example'),old)

 def test_verification_only_stats_possible_holds_and_rejects_stale_ones(self):
  from contextlib import closing
  from hosting import document_rounds
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  index=admin.review_index()
  for photo,(_,entry,_) in index.items():
   worker.extract=lambda path,original:dict(dense=int(photo=='photo-a'))
   worker.score(photo,entry)
  with closing(admin.store.connect()) as db,patch.object(worker,'paths',wraps=worker.paths) as read:
   self.assertEqual(set(worker.audit_pool(db)[0]),{'photo-a'})
   self.assertEqual([call.args[0] for call in read.call_args_list],['photo-a'])
   with patch.object(document_rounds.scores,'stamp',return_value='new-source'):
    self.assertFalse(worker.audit_pool(db)[0])

 def checked_filter(self,db,worker,photos):
  from hosting import filter_audit,training_journal as j
  sample=[f'checked-{n}' for n in range(60)]
  candidates=dict.fromkeys([*sample,*photos],worker.review_kind)
  version=j.rule(db,worker.module)[0]
  policy=filter_audit.policy(db,worker.module,worker.model)
  db.execute("""INSERT INTO training_audit(module,version,created,admin,candidates,sample,state,
   reader,policy,checked,bound,enabled) VALUES(?,?,1,'Sky',?,?,'passed',?,?,60,0,1)""",
   (worker.module,version,json.dumps(candidates),json.dumps(sample),worker.model,policy))

 def test_passed_filter_upgrade_requires_a_fresh_opt_in(self):
  from hosting import filter_audit,shared_edits,processing_backup,document_rounds
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  with patch.object(shared_edits,'SCHEMA_VERSION',15):
   old=Store(self.root,self.root/'old.sqlite3')
  with opened(old.db) as db:
   key=filter_audit.policy(db,'documents',worker.model)
   db.execute("""INSERT INTO training_audit(module,version,reader,policy,state,sample,candidates,checked,bound)
        VALUES('documents',1,?,?,'passed','[]','{"item":"document"}',60,0)""",(worker.model,key))
   proof=processing_backup.proof(db)
  Store(self.root,old.db)
  with opened(old.db) as db:
   self.assertEqual(proof,processing_backup.proof(db,15))
   audit=filter_audit.status(db,'documents',admin)
   self.assertEqual((audit['state'],audit['enabled']),('passed',False))
   self.assertFalse(filter_audit.approved(db,'documents',admin))

 def test_filter_switches_are_independent_and_restore_revokes_both(self):
  from hosting import filter_audit,document_rounds,privacy_rounds,processing_backup
  admin=self.server.admin
  docs=document_rounds.Documents(admin)
  from types import SimpleNamespace
  privacy=privacy_rounds.Privacy(admin)
  privacy.uploads=SimpleNamespace(screening=False)
  api=self.root_url+'/documents/toggle'
  body=dict(retry='first',revision=0,enabled=True)
  self.assertEqual(self.request(api,body)[0],401)
  self.login()
  for bad in (None,1,'true'):
   self.assertEqual(self.request(api,dict(body,enabled=bad))[0],400)
  self.assertEqual(self.request(self.root_url+'/series/toggle',body)[0],400)
  self.assertEqual(self.request(api,body)[0],409)
  with opened(admin.store.db) as db:
   for w in (docs,privacy):self.checked_filter(db,w,['photo-a'])
   db.execute('UPDATE training_audit SET enabled=0')
  with opened(admin.store.db) as db:
   first=processing_backup.proof(db)
   with patch.object(document_rounds.Documents,'model','different'):
    self.assertEqual(self.request(api,body)[0],409)
   self.assertEqual(self.request(api,body)[0],200)
   self.assertTrue(filter_audit.approved(db,'documents',admin))
   self.assertFalse(filter_audit.approved(db,'nudity',admin))
   self.assertNotEqual(first['decisionsSHA256'],processing_backup.proof(db)['decisionsSHA256'])
   private=self.root_url+'/nudity/toggle'
   self.assertEqual(self.request(private,dict(body,retry='second'))[0],409)
   self.assertEqual(filter_audit.status(db,'nudity',admin)['state'],'paused')
   privacy.uploads.screening=True
   self.assertEqual(self.request(private,dict(body,retry='second'))[0],200)
   self.assertTrue(filter_audit.approved(db,'nudity',admin))
   again=self.request(private,dict(body,revision=1,retry='repeat'))
   self.assertEqual((again[0],again[1]['run']),(200,None))
   self.assertEqual(db.execute("SELECT count(*) FROM admin_log WHERE action='filter-automatic'").fetchone()[0],2)
   db.execute("INSERT INTO settings VALUES('restore.pending','true','2030-01-01')")
  self.server.backup.initialize_generation()
  with opened(admin.store.db) as db:
   for w in (docs,privacy):
    audit=filter_audit.status(db,w.module,admin)
    self.assertEqual((audit['state'],audit['enabled']),('passed',False))
    self.assertFalse(filter_audit.approved(db,w.module,admin))
   self.assertEqual(self.request(api,dict(body,retry='old-screen',revision=1))[0],409)

 def test_dashboard_allows_catalogue_writer_to_commit_before_count(self):
  self.login()
  admin=self.server.admin
  attempts=[]
  def pool(db):
   try:
    with opened(admin.store.db,timeout=.1) as peer:
     peer.execute("INSERT OR REPLACE INTO photo_quality VALUES('photo-b',1)")
   except sqlite3.OperationalError:attempts.append(False)
   else:attempts.append(True)
   return {'photo-a':('document','day')},set()
  admin.training_candidates={'documents':pool}
  with opened(admin.store.db) as db:
   db.execute("UPDATE training_module SET version=2,revision=1 WHERE module='documents'")
   db.execute("INSERT INTO training_rule VALUES('documents',2,'{}',1,'answers',1)")
  item=self.request(self.root_url)[1]['modules'][0]
  self.assertEqual(attempts,[True])
  self.assertEqual((item['audit']['candidates'],item['audit']['state']),(1,'none'))

 def test_undo_restores_the_original_inbox_and_pauses_a_passed_rule(self):
  from hosting import document_rounds,processing,training_journal as journal
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda path,original:dict(dense=1)
  keys=['photo-a','photo-b']
  for p in keys:worker.score(p,admin.review_index()[p][1])
  with opened(admin.store.db) as db:
   with db:
    db.execute("INSERT INTO review_items(kind,photo,score,source,created_at) VALUES('document','photo-a',.91,'reader','earlier')")
    old=db.execute('SELECT * FROM review_items').fetchall()
    self.checked_filter(db,worker,keys)
    rid=journal.start(db,'documents',keys)
   while processing.work(db,{'documents':worker}):pass
   item=self.request(self.root_url)[1]['modules'][0]
   self.assertEqual(item['hiddenCount'],2)
   path=self.root_url+f'/documents/runs/{rid}/undo'
   self.assertEqual(self.request(path,dict(retry='undo',revision=item['revision']))[1]['restored'],2)
   self.assertEqual(db.execute('SELECT * FROM review_items').fetchall(),old)
   self.assertEqual(db.execute("SELECT count(*) FROM photo_hold WHERE released IS NOT NULL").fetchone()[0],2)
   self.assertEqual(self.request(self.root_url)[1]['modules'][0]['audit']['state'],'paused')

 def test_privacy_return_without_worker_preserves_newer_check(self):
  from hosting import privacy_rounds,processing,screening,training_journal as journal
  from types import SimpleNamespace
  admin=self.server.admin
  self.login()
  worker=privacy_rounds.Privacy(admin)
  worker.uploads=SimpleNamespace(screening=True)
  worker.waiting=lambda db:{}
  worker.extract=lambda *args:{**dict.fromkeys(screening.FIELDS,0.),screening.ZONES[0]:.95}
  worker.score('photo-a',admin.review_index()['photo-a'][1])
  with opened(admin.store.db) as db:
   with db:
    self.checked_filter(db,worker,['photo-a'])
    journal.start(db,'nudity',['photo-a'])
   while processing.work(db,{'nudity':worker}):pass
   page=self.request(self.root_url+'/hidden?module=nudity')[1]
   self.assertEqual(page['total'],1)
   with db:
    db.execute("INSERT INTO training_audit(module,version,state,policy) VALUES('nudity',2,'running','next')")
    db.execute("INSERT INTO training_rule VALUES('nudity',2,'{}',1,'answers',1)")
    db.execute("UPDATE training_module SET version=2 WHERE module='nudity'")
   del admin.training_snapshots['nudity']
   answer=dict(revision=page['revision'],module='nudity',photos=['photo-a'],retry='return')
   self.assertEqual(self.request(self.root_url+'/hidden/return',answer)[1]['returned'],1)
   self.assertEqual(dict(db.execute("SELECT version,state FROM training_audit")),{1:'paused',2:'running'})
   self.assertEqual(db.execute("SELECT signal,answer FROM training_answer").fetchone(),('photo-a','keep'))
   self.assertFalse(admin.hidden_ids())

 def test_general_return_also_pauses_an_automatic_filter(self):
  from hosting import document_rounds,processing,training_journal as journal
  admin=self.server.admin
  self.login()
  worker=document_rounds.Documents(admin)
  worker.extract=lambda *args:dict(dense=1)
  worker.score('photo-a',admin.review_index()['photo-a'][1])
  with opened(admin.store.db) as db:
   with db:
    self.checked_filter(db,worker,['photo-a'])
    journal.start(db,'documents',['photo-a'])
   while processing.work(db,{'documents':worker}):pass
   event,photo,hidden=admin.review_index()['photo-a']
   with patch.object(admin,'review_index',return_value={'photo-a':(dict(event,deleted=True),photo,hidden)}):
    self.assertEqual(self.request(self.root_url+'/hidden')[1]['total'],0)
    self.assertEqual(self.request(self.root_url)[1]['modules'][0]['hiddenCount'],0)
   self.assertEqual(self.request('/api/admin/restore-many',dict(photos=['photo-a']))[0],200)
   self.assertEqual(db.execute('SELECT state FROM review_items').fetchone(),('kept',))
   self.assertEqual(db.execute('SELECT state FROM training_audit').fetchone(),('paused',))

 def test_verified_filter_run_return_overlap_and_undo(self):
  from contextlib import closing
  from hosting import document_rounds,processing,training_journal as journal
  admin=self.server.admin
  self.login()
  api=self.root_url+'/documents'
  hidden=self.root_url+'/hidden'
  worker=document_rounds.Documents(admin)
  worker.extract=lambda path,original:dict(dense=1)
  index=admin.review_index()
  with closing(admin.store.connect()) as db:
   for photo in index:worker.score(photo,index[photo][1])
   with db:run=journal.start(db,'documents',list(index))
   while processing.work(db,{'documents':worker}):pass
   self.assertEqual(self.request(hidden)[1]['total'],0)
   self.assertEqual(self.request(self.root_url)[1]['modules'][0]['audit']['candidates'],3)
   # The sampled examples are separate from the three eligible album photos.
   pool,used=worker.audit_pool(db)
   sample=[f'check-{i}' for i in range(60)]
   pool.update({p:('document',p) for p in sample})
   admin.training_candidates['documents']=lambda db:(pool,used)
   with patch('hosting.filter_audit.random.SystemRandom.sample',return_value=sample):
    self.assertEqual(self.request(api+'/audit',dict(revision=0,retry='start'))[0],200)
   for i in range(60):
    q=self.request(api+'/round')[1]
    result=self.request(api+'/answer',dict(revision=q['revision'],retry='doc'+str(i),
        question=q['question']['id'],answer='document'))[1]
   admin.training_candidates['documents']=worker.audit_pool
   self.assertIsNone(result['run'])
   while processing.work(db,{'documents':worker}):pass
   self.assertFalse(admin.hidden_ids())
   result=self.request(api+'/toggle',dict(enabled=True,revision=result['revision'],retry='on'))[1]
   while processing.work(db,{'documents':worker}):pass
   page=self.request(hidden+'?module=documents&limit=2&offset=0')[1]
   self.assertEqual((page['total'],len(page['items'])),(3,2))
   self.assertTrue(all(i['private'] and i['run']==result['run'] for i in page['items']))
   self.assertTrue(set(index)<=admin.hidden_ids())
   self.assertEqual(self.request(self.root_url+'/photo/photo-a/preview',raw=True)[0],200)
   with db:
    db.execute('BEGIN IMMEDIATE')
    admin.decide_holds(db,admin.store.events(),'manual',{'photo-a'},set(),'Sky')
   req=dict(module='documents',photos=['photo-a'],revision=page['revision'],retry='return')
   previous=admin.store.events
   committed=set()
   def verify_writer_free():
    # Allow one real commit per decision. Its version change forces a fresh snapshot.
    if not committed:
     with opened(admin.store.db,timeout=.1) as peer:
      peer.execute("INSERT OR REPLACE INTO photo_quality VALUES('photo-c',.5)")
     committed.add(True)
    return previous()
   with patch.object(admin.store,'events',verify_writer_free):
    received=self.request(hidden+'/return',req)
   self.assertTrue(committed)
   committed.clear()
   self.assertEqual(received,self.request(hidden+'/return',req))
   self.assertEqual((received[1]['returned'],received[1]['stillHidden']),(1,1))
   self.assertEqual(self.request(hidden+'/return',dict(req,retry='other'))[0],409)
   item=self.request(self.root_url)[1]['modules'][0]
   self.assertEqual((item['audit']['state'],item['hiddenCount']),('paused',2))
   self.assertFalse(item['audit']['enabled'])
   self.assertEqual(self.request(api+'/toggle',dict(enabled=True,revision=item['revision'],retry='again'))[0],409)
   with patch.object(admin.store,'events',verify_writer_free):
    undo=self.request(api+'/runs/'+str(result['run'])+'/undo',dict(revision=item['revision'],retry='undo'))[1]
   self.assertTrue(committed)
   self.assertEqual((undo['restored'],len(undo['skipped'])),(2,1))
   self.assertEqual(set(admin.hidden_ids()),{'photo-a'})
   self.assertEqual(self.request(hidden)[1]['total'],0)
   self.assertEqual(self.request(self.root_url+'/photo/photo-a/preview',raw=True)[0],404)
   self.assertIn('file:photo-a',worker.audit_pool(db)[1])

 def test_run_retry_keeps_a_manual_return_between_scoring_and_commit(self):
  from contextlib import closing
  from hosting import document_rounds,processing,training_journal as j
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda path,original:dict(dense=1)
  photos=['photo-a','photo-b']
  for p in photos:worker.score(p,admin.review_index()[p][1])
  handlers={'documents':worker}
  with closing(admin.store.connect()) as db,closing(admin.store.connect()) as writer:
   with db:
    db.execute("BEGIN IMMEDIATE")
    self.checked_filter(db,worker,photos)
    run=j.start(db,'documents',photos)
   part=processing.take(db,handlers)
   apply=worker(part)
   with writer:
    writer.execute("BEGIN IMMEDIATE")
    admin.store.hold(writer,['photo-a'],'manual','Sky')
    admin.store.release(writer,['photo-a'],'manual')
   self.assertFalse(processing.finish(db,part,apply))
   self.assertFalse(admin.hidden_ids())
   self.assertTrue(processing.work(db,handlers))
   self.assertEqual(admin.hidden_ids(),{'photo-b'})
   row=db.execute('SELECT state,report FROM training_run WHERE id=?',(run,)).fetchone()
   self.assertEqual((row[0],json.loads(row[1])),('done',{'hide':1}))

 def test_filter_action_prepared_before_rule_restore_cannot_publish(self):
  from contextlib import closing
  from types import SimpleNamespace
  from hosting import document_rounds,filter_holds,training_journal as j
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda path,original:dict(dense=1)
  worker.index=admin.review_index()
  worker.score('photo-a',worker.index['photo-a'][1])
  part=SimpleNamespace(kind='run',photos=['photo-a'],version='2',retry='run:1')
  api=self.root_url+'/documents'
  with closing(admin.store.connect()) as db:
   with db:j.signal(admin,db,'documents','manual','ordinary','Sky','prior')
   with db:j.recalculate(admin,db,'documents')
   self.assertIsNone(filter_holds.prepare(worker,part))
   with db:
    db.execute("UPDATE training_run SET state='done'")
    self.checked_filter(db,worker,['photo-a'])
   self.assertTrue(filter_holds.allowed(db,'documents',2,worker.model))
   self.assertFalse(filter_holds.allowed(db,'nudity',2,worker.model))
   # A previous score can never authorize a hold on a replacement file.
   admin.file_of(worker.index['photo-a'][1],'full').write_bytes(album_jpeg('c'))
   self.assertIsNone(filter_holds.prepare(worker,part))
   worker.score('photo-a',worker.index['photo-a'][1])
   work=filter_holds.prepare(worker,part)
   self.assertIsNotNone(work)
   rev=self.request(api+'/runs')[1]['revision']
   off=self.request(api+'/toggle',dict(enabled=False,revision=rev,retry='off'))[1]
   self.assertFalse(off['enabled'])
   with db:work(db)
   self.assertFalse(admin.hidden_ids())
   self.assertIsNone(filter_holds.prepare(worker,part))
   self.assertEqual(self.request(api+'/toggle',dict(enabled=True,revision=off['revision'],retry='on'))[0],200)
   with patch.object(document_rounds.Documents,'model','changed'),db:
    work(db)
   self.assertFalse(admin.hidden_ids())
   rev=self.request(api+'/runs')[1]['revision']
   result=self.request(api+'/restore',dict(version=1,revision=rev,retry='restore'))
   self.assertEqual(result[0],200,result)
   self.assertEqual(j.rule(db,'documents')[0],3)
   self.assertFalse(filter_holds.allowed(db,'documents',2,worker.model))
   self.assertFalse(filter_holds.allowed(db,'documents',3,worker.model))
   with db:
    db.execute('BEGIN IMMEDIATE')
    work(db)
   self.assertFalse(admin.hidden_ids())
   self.assertIsNone(filter_holds.prepare(worker,part))

 def test_new_photo_uses_verified_version_only_and_never_rehides_a_return(self):
  from contextlib import closing
  from hosting import document_rounds,processing,training_journal as journal
  self.login()
  admin=self.server.admin
  worker=document_rounds.Documents(admin)
  worker.extract=lambda path,original:dict(dense=1)
  api=self.root_url+'/documents'
  hidden=self.root_url+'/hidden'
  worker.score('photo-a',admin.review_index()['photo-a'][1])
  with closing(admin.store.connect()) as db:
   def drain():
    while processing.work(db,{'documents':worker}):pass
   def arrived(photo,key):
    with db:
     db.execute('BEGIN IMMEDIATE')
     processing.enqueue(db,'index-new','documents',key,'generation',[photo])
    drain()
   with db:
    self.checked_filter(db,worker,['photo-a'])
    journal.start(db,'documents',['photo-a'])
   drain()
   arrived('photo-b','second')
   self.assertEqual([x['photo'] for x in self.request(hidden)[1]['items']],['photo-a'])
   with db:journal.start(db,'documents',['photo-b'])
   drain()
   self.assertEqual(admin.hidden_ids(),{'photo-a'})
   page=self.request(hidden)[1]
   req=dict(module='documents',photos=['photo-a'],revision=page['revision'],retry='return')
   self.assertEqual(self.request(hidden+'/return',req)[0],200)
   arrived('photo-c','third')
   self.assertFalse(admin.hidden_ids())
   # Even a new independently verified rule must respect the manual return.
   from hosting import document_scores
   rule=dict(model=worker.model,count=1,document=[0.]*(1+len(document_scores.FIELDS)))
   with db:
    db.execute("INSERT INTO training_rule VALUES('documents',2,?,1,'answers',1)",(json.dumps(rule),))
    db.execute("UPDATE training_module SET version=2 WHERE module='documents'")
    self.checked_filter(db,worker,['photo-a','photo-c'])
    journal.start(db,'documents',['photo-a','photo-c'])
   drain()
   self.assertEqual(admin.hidden_ids(),{'photo-c'})
   self.cookie=''
   self.assertEqual(self.request(hidden)[0],401)
   self.assertEqual(self.request(self.root_url+'/photo/photo-c/preview',raw=True)[0],401)
 def test_get_is_private_read_only_and_retries_do_not_duplicate(self):
  api=self.root_url;module=api+'/documents';photo=api+'/photo/photo-a/preview'
  self.assertEqual(self.request(api)[0],401)
  self.login()
  for _ in range(2):
   self.assertIsNone(self.request(module+'/round')[1]['round'])
   self.assertEqual(self.request(api)[1]['modules'][0]['revision'],0)
  self.assertEqual(self.request(photo)[0],404)
  from hosting import training
  self.server.admin.training_sources={'documents':lambda db: [
    training.Card(('photo-'+p,), 'border',.42,'day',p) for p in 'abc']}
  more={'retry':'first','revision':0}
  result=self.request(module+'/more',more)
  self.assertEqual(result[0],200)
  self.assertEqual(result,self.request(module+'/more',more))
  self.assertEqual(self.request(module+'/more',dict(more,retry='again'))[0],409)
  current=self.request(module+'/round')[1];card=current['question']
  self.assertEqual(current['total'],2)
  self.assertTrue(card['private'])
  preview=api+'/photo/'+card['photos'][0]+'/preview'
  self.assertEqual(self.request(preview,raw=True)[0],200)
  answer={'revision':1,'retry':'step','question':card['id'],'answer':'unsure'}
  sent=self.request(module+'/answer',answer)
  self.assertEqual(sent[0],200)
  self.assertEqual(sent,self.request(module+'/answer',answer))
  self.assertEqual(self.request(preview)[0],404)
  resumed=self.request(module+'/round')[1]
  self.assertEqual((resumed['canBack'],resumed['lastQuestion']),(True,card['id']))
  self.assertNotEqual(resumed['question']['id'],resumed['lastQuestion'])
  with patch.object(self.server.admin,'who',return_value='Fern'):
   other=self.request(module+'/round')[1]
   self.assertEqual((other['canBack'],other['lastQuestion']),(False,None))
   status,other=self.request(module+'/answer',dict(answer,retry='other',answer='document'))
   self.assertEqual((status,other['answer'],other['answeredBy']),(409,'unsure',''))
   self.assertEqual(self.request(module+'/back',{'retry':'back','revision':2,'question':card['id']})[0],409)
  self.assertEqual(self.request(module+'/back',{'retry':'back','revision':2,'question':card['id']})[0],200)
  self.assertFalse(self.request(module+'/round')[1]['canBack'])
  for n in range(2):
   q=self.request(module+'/round')[1]['question']
   self.assertEqual(self.request(module+'/answer',dict(answer,retry=str(n),revision=3+n,question=q['id']))[0],200)
  self.assertIsNone(self.request(module+'/round')[1]['round'])
  self.assertEqual(self.request(api)[1]['modules'][0]['answers'],0)
  self.assertEqual(self.request(module+'/runs')[1]['versions'],[1])

 def test_sample_and_concurrent_administrators(self):
  from hosting import training as t
  from concurrent.futures import ThreadPoolExecutor
  cards=[t.Card((str(n),),k,.2,str(n)) for n in range(60) for k in [['border','sure-yes','sure-no'][n%3]]]
  sample=list(t.select(cards,set()))
  self.assertEqual([k for _,k in sample],['random']+['sure-yes']*2+['border']*5+['sure-no']*2)
  faces=[t.Card(('a',),'border',.2,'day',face=f) for f in ('one','two')]
  self.assertEqual(len(list(t.select(faces,set()))),2)
  admin=self.server.admin
  with opened(admin.store.db,timeout=10) as db:
   t.open_round(db,'documents',1,'Sky',cards)
   q=t.current(db,'documents',0)['question']['id']
  def submit(name):
   admin.actor.name=name
   with opened(admin.store.db,timeout=10) as db:
    return t.request(admin,db,'documents/answer',True,dict(revision=0,question=q,answer='document',retry='click'))
  with ThreadPoolExecutor(2) as pool:
   results=list(pool.map(submit,('Fern','Sky')))
  self.assertEqual(sorted(status for status,_ in results),[200,409])
  self.assertEqual(dict(results)[409]['answeredBy'],('Fern','Sky')[[s for s,_ in results].index(200)])
 def test_removed_input_restarts_a_run_and_an_exhausted_job_stops_reporting_running(self):
  from hosting import processing as q,training_journal as j,training
  from contextlib import closing
  with closing(self.server.store.connect()) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    j.start(db,'documents',['photo-a','photo-b'])
   lease=q.take(db,{('run','documents')})
   with db:q.invalidate(db,['photo-a'])
   self.assertFalse(q.finish(db,lease,self.fail))
   self.assertEqual(list(db.execute('SELECT state FROM training_run ORDER BY id')),[('stale',),('running',)])
   part=q.take(db,{('run','documents')})
   self.assertEqual(part.photos,('photo-b',))
   self.assertNotEqual(part.job,lease.job)
   with db:q.invalidate(db,['photo-b'])
   self.assertIsNone(q.take(db,{('run','documents')}))
   self.assertFalse(training.dashboard(db)['modules'][0]['running'])
   with db:
    db.execute('BEGIN IMMEDIATE')
    j.start(db,'documents',['photo-c'])
   for _ in range(3):q.finish(db,q.take(db,{('run','documents')}),None)
   self.assertEqual(q.progress(db)['failed'],1)
   self.assertFalse(training.dashboard(db)['modules'][0]['running'])

 def test_real_hold_write_can_be_undone_but_a_later_rehide_wins(self):
  from hosting import processing as q,training_journal as j
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    run=j.start(db,'series',['photo-a','photo-b'])
   part=q.take(db,{('run','series')})
   def publish(con):
    Store.hold(con,{'photo-a','photo-b'},'series','automatic')
    for photo in part.photos:
     j.record(con,'series','hold',photo,'hide',False,True,run=run,expected=0)
   self.assertTrue(q.finish(db,part,publish))
   self.assertEqual(j.latest(db,'series','hold','photo-b')[1],1)
   with db:
    Store.release(db,{'photo-b'},'series')
    Store.hold(db,{'photo-b'},'series','manual')
   def restore(con,kind,key,current,previous):
    return key in Store.release(con,{key},'series')
   admin.training_restore={'series':restore}
   with db:result=j.undo(admin,db,'series',run,'Sky')
   self.assertEqual(result,dict(restored=1,skipped=[dict(type='hold',id='photo-b',reason='laterEdit')]))
   self.assertEqual(Store.active_holds(db),{'photo-b'})

 def test_run_owns_the_object_write_and_rollback_restores_manual_tracking(self):
  from hosting import processing as q,training_journal as j
  with opened(self.server.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    run=j.start(db,'documents',['photo-a'])
   part=q.take(db,{('run','documents')})
   def publish(con):
    Store.hold(con,{'photo-a'},'documents','automatic')
    j.record(con,'documents','hold','photo-a','hide',False,True,run=run,expected=0)
   def fail(con):
    publish(con)
    raise RuntimeError()
   with self.assertRaises(RuntimeError):q.finish(db,part,fail)
   self.assertFalse(Store.active_holds(db))
   self.assertTrue(q.finish(db,part,publish))
   self.assertEqual(j.latest(db,'documents','hold','photo-a')[1:],(1,'run:'+str(run)))
  self.login()
  self.hide(['photo-c'])
  self.assertEqual(self.request('/api/admin/restore',dict(photo='photo-c'))[0],200)
  with opened(self.server.store.db) as db:
   for module in ('documents','nudity','series'):
    self.assertEqual(j.latest(db,module,'hold','photo-c')[1],2)
    self.assertEqual(db.execute("""SELECT count(*) FROM training_action
                    WHERE module=? AND object_id='photo-c' AND action='edit'""",(module,)).fetchone()[0],1)

 def test_index_only_worker_cannot_claim_a_training_job(self):
  from hosting import processing as q,training_journal as j
  with opened(self.server.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    run=j.start(db,'documents',['photo-a'])
    q.published(db,['other'])
   seen=[]
   def visit(part):
    seen.append(part.kind)
    return lambda con:None
   self.assertTrue(q.work(db,{'documents':visit}))
   self.assertEqual(seen,['index-new'])
   self.assertFalse(q.work(db,{'documents':visit}))
   self.assertEqual(db.execute("SELECT state FROM training_run WHERE id=?",(run,)).fetchone()[0],'running')
   self.assertTrue(q.work(db,{('run','documents'):visit}))
   self.assertEqual(seen,['index-new','run'])

 def test_stack_cover_returns_to_the_same_value_and_still_blocks_undo(self):
  from hosting import training_journal as j
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('one','event','photo-a','photo-b','sample')")
   run=j.start(db,'series',['photo-a'])
   version=j.latest(db,'series','stack','one')[1]
   j.record(db,'series','stack','one','combine',None,'photo-a',run=run,expected=version)
   j.complete(db,run)
   stamp=j.latest(db,'series','stack','one')[1]
  for photo in ('photo-b','photo-a'):
   self.assertEqual(self.request('/api/admin/stacks/cover',dict(stack='one',photo=photo))[0],200)
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT cover FROM photo_stacks WHERE id='one'").fetchone()[0],'photo-a')
   self.assertGreater(j.latest(db,'series','stack','one')[1],stamp)
   with self.assertRaises(FileExistsError):
    j.record(db,'series','stack','one','stale',None,'photo-a',admin='Sky',expected=stamp)
  admin.training_restore={'series':self.fail}
  path=self.root_url+f'/series/runs/{run}/undo'
  code,reply=self.request(path,dict(revision=0,retry='undo'))
  self.assertEqual((code,reply['restored'],reply['skipped'][0]['id']),(200,0,'one'))
  report=self.request(self.root_url+'/series/runs')[1]['runs'][0]['report']
  self.assertTrue(report['undone'])

 def test_queue_fences_run_completion_and_distinguishes_new_photos(self):
  from hosting import processing as q,training_journal as j
  with opened(self.server.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    run=j.start(db,'documents',['one','two'])
    q.published(db,['sample'])
   def state():return db.execute('SELECT state FROM training_run WHERE id=?',(run,)).fetchone()[0]
   first=q.take(db,{('run','documents')},limit=1)
   self.assertEqual((first.kind,first.last),('run',False))
   self.assertTrue(q.finish(db,first,lambda con:None))
   self.assertEqual(state(),'running')
   last=q.take(db,{('run','documents')})
   self.assertTrue(last.last)
   with self.assertRaises(RuntimeError):
    q.finish(db,last,lambda con:(_ for _ in ()).throw(RuntimeError()))
   self.assertEqual(state(),'running')
   self.assertTrue(q.finish(db,last,lambda con:None))
   self.assertEqual(state(),'done')
   self.assertEqual(q.take(db,{'documents'}).kind,'index-new')

 def test_older_undo_explains_a_newer_undo(self):
  from hosting import training_journal as j
  admin=self.server.admin
  admin.training_restore={'series':lambda *args:True}
  with opened(admin.store.db) as db:
   for n in range(2):
    run=j.start(db,'series',['photo-a'])
    j.record(db,'series','stack','sample','combine',n,n+1,run=run,expected=n)
    j.complete(db,run)
   self.assertEqual(j.undo(admin,db,'series',run,'Sky')['restored'],1)
   old=j.undo(admin,db,'series',run-1,'Sky')
   self.assertEqual(old['skipped'],[dict(type='stack',id='sample',reason='laterUndo')])

 def test_deferred_provider_drops_withdrawals_and_schedules_only_one_job(self):
  from hosting import training as t
  admin=self.server.admin
  self.login()
  def source(db):
   with opened(admin.store.db,timeout=.15) as second:
    second.execute("INSERT OR IGNORE INTO admin_purged VALUES('removed','day','admin','now')")
   return t.Rescore(('photo-a','removed'))
  admin.training_sources={'documents':source}
  url=self.root_url+'/documents/more'
  request={'retry':'first','revision':0}
  first=self.request(url,request)
  self.assertEqual(first[0],200)
  self.assertIsNone(first[1]['round'])
  self.assertTrue(first[1]['running'])
  self.assertTrue(self.request(self.root_url)[1]['modules'][0]['running'])
  self.assertEqual(self.request(url,request),first)
  self.assertEqual(self.request(url,{'retry':'second','revision':1})[0],409)
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT photo FROM processing_item").fetchall(),[('photo-a',)])
   from hosting import processing
   self.assertIn(processing.epoch(db),db.execute("SELECT retry FROM processing_job").fetchone()[0])
   db.execute("UPDATE processing_job SET state='working'")
  self.assertTrue(self.request(self.root_url)[1]['modules'][0]['running'])
  with opened(admin.store.db) as db:db.execute("UPDATE processing_job SET state='failed'")
  self.assertFalse(self.request(self.root_url)[1]['modules'][0]['running'])
  self.assertEqual(self.request(url,{'retry':'third','revision':1})[0],409)

 def changed_during_sampling(self,sql):
  from hosting import training as t
  admin=self.server.admin
  self.login()
  def source(db):
   self.assertFalse(db.in_transaction)
   with opened(admin.store.db,timeout=.15) as second:second.execute(sql)
   return [t.Card(('photo-a',),'border',.5,'day')]
  admin.training_sources={'documents':source}
  self.assertEqual(self.request(self.root_url+'/documents/more',dict(revision=0,retry='race'))[0],409)
  with opened(admin.store.db) as db:
   self.assertEqual(t.pending(db,'documents'),[])
   self.assertEqual(db.execute("SELECT count(*) FROM training_receipt").fetchone()[0],0)

 def test_hide_during_sampling_rejects_even_the_selected_card(self):
  self.changed_during_sampling("INSERT INTO photo_hold VALUES('photo-a','manual','admin','now',NULL)")

 def test_purge_during_sampling_rejects_even_the_selected_card(self):
  self.changed_during_sampling("INSERT INTO admin_purged VALUES('photo-a','day','admin','now')")

 def test_provider_and_sampling_allow_writes_and_recheck_conflicts(self):
  from hosting import training as t
  admin=self.server.admin
  admin.actor.name='Sky'
  payload=dict(retry='first',revision=0)
  steps=[]
  def other_writer(step,advance=False):
   with opened(admin.store.db,timeout=.15) as second:
    second.execute('BEGIN IMMEDIATE')
    if advance:
     second.execute("UPDATE training_module SET revision=revision+1 WHERE module='documents'")
    steps.append(step)
  def source(db):
   other_writer('build')
   yield t.Card(('photo-a',),'border',.5,'day')
  def choose(cards,seen):
   other_writer('sample',advance=True)
   yield cards[0],'border'
  admin.training_sources={'documents':source}
  def send():
   with opened(admin.store.db) as db:
    return t.request(admin,db,'documents/more',True,payload)
  with patch.object(t,'select',side_effect=choose),self.assertRaises(FileExistsError):send()
  self.assertEqual(steps,['build','sample'])
  with opened(admin.store.db) as db:
   self.assertEqual(t.pending(db,'documents'),[])
   self.assertEqual(db.execute('SELECT count(*) FROM training_receipt').fetchone()[0],0)
  payload['revision']=1
  success=send()
  self.assertEqual(success[0],200)
  self.assertEqual(send(),success)
  self.assertEqual(steps,['build','sample','build'])

 def test_two_identical_requests_prepare_without_a_lock_and_commit_once(self):
  from hosting import training as t
  from concurrent.futures import ThreadPoolExecutor
  barrier=threading.Barrier(2,timeout=3)
  admin=self.server.admin
  def source(db):
   barrier.wait()
   return [t.Card(('photo-a',),'border',.5,'day')]
  admin.training_sources={'documents':source}
  def send(_):
   admin.actor.name='Sky'
   with opened(admin.store.db) as db:
    return t.request(admin,db,'documents/more',True,dict(retry='first',revision=0))
  with ThreadPoolExecutor(2) as pool:
   left,right=pool.map(send,[0,1])
  self.assertEqual(left,right)
  self.assertIsNotNone(left[1]['round'])
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM training_round').fetchone()[0],1)

 def test_back_accepts_the_open_card_only_for_the_last_answerer(self):
  from hosting import training as t
  self.login()
  url=self.root_url+'/documents'
  self.server.admin.training_sources={'documents':lambda db:[
    t.Card((p,), 'border',.42,p) for p in 'abc']}
  self.assertEqual(self.request(url+'/more',{'revision':0,'retry':'start'})[0],200)
  q=self.request(url+'/round')[1]['question']['id']
  self.assertEqual(self.request(url+'/answer',{'revision':1,'retry':'first','question':q,'answer':'unsure'})[0],200)
  current=self.request(url+'/round')[1]
  body={'revision':current['revision'],'retry':'back','question':current['question']['id']}
  self.assertNotEqual(body['question'],q)
  with patch.object(self.server.admin,'who',return_value='Fern'):
   self.assertEqual(self.request(url+'/back',body)[0],409)
  self.assertEqual(self.request(url+'/back',dict(body,question=body['question']+1))[0],409)
  self.assertEqual(self.request(url+'/back',dict(body,revision=1))[0],409)
  done=self.request(url+'/back',body)
  self.assertEqual(done[0],200)
  self.assertEqual(self.request(url+'/back',body),done)
  self.assertEqual(self.request(url+'/round')[1]['question']['id'],q)

 def test_upgrade_preserves_existing_retry_receipts(self):
  from contextlib import closing
  from hosting import processing,training,training_journal
  with closing(sqlite3.connect(':memory:')) as db:
   processing.migrate(db)
   training.migrate(db)
   db.execute("INSERT INTO training_receipt VALUES('Sky','key','hash','{}')")
   now=int(time.time())
   training_journal.migrate(db)
   processing.save_receipt(db,'Fern','key','other',{})
   old=db.execute("SELECT digest,response,created FROM training_receipt WHERE admin='Sky'").fetchone()
   self.assertEqual(old[:2],('hash','{}'))
   self.assertGreaterEqual(old[2],now)

 def test_receipt_expiry_preserves_decisions_and_recent_retries(self):
  from hosting import training as t
  self.login()
  url=self.root_url+'/documents'
  self.server.admin.training_sources={'documents':lambda db:[
    t.Card((p,), 'border',.4,p) for p in 'abc']}
  start={'revision':0,'retry':'start'}
  self.assertEqual(self.request(url+'/more',start)[0],200)
  first=self.request(url+'/round')[1]['question']['id']
  answer={'revision':1,'retry':'one','question':first,'answer':'document'}
  done=self.request(url+'/answer',answer)
  self.assertEqual(done[0],200)
  with opened(self.server.store.db,timeout=10) as db:
   db.execute("UPDATE training_receipt SET created=created-31*86400 WHERE retry='start'")
  second=self.request(url+'/round')[1]['question']['id']
  self.assertEqual(self.request(url+'/answer',dict(answer,retry='two',question=second,revision=2))[0],200)
  self.assertEqual(self.request(url+'/more',start)[0],409)
  self.assertEqual(self.request(url+'/answer',answer),done)
  with opened(self.server.store.db,timeout=10) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM training_answer').fetchone()[0],2)
   self.assertEqual(db.execute('SELECT count(*) FROM training_receipt').fetchone()[0],2)

 def test_undo_skips_later_runs_and_manual_edits_even_when_values_match(self):
  from hosting import training_journal as j
  self.login()
  admin=self.server.admin
  def restore(db,kind,key,expected,before):
   return bool(db.execute('UPDATE examples SET value=? WHERE id=? AND value=?',(before,key,expected)).rowcount)
  admin.training_restore={'series':restore}
  with admin.store.connect() as db:
   db.execute("CREATE TABLE examples(id PRIMARY KEY,value)")
   db.executemany("INSERT INTO examples VALUES(?,?)",[(n,1) for n in 'abcd'])
   a=j.start(db,'series',['photo-a'])
   for key in 'abcd':j.record(db,'series','stack',key,'combine',0,1,run=a,expected=0)
   j.complete(db,a)
   b=j.start(db,'series',['photo-b'])
   j.record(db,'series','stack','a','combine',1,1,run=b,expected=1)
   j.complete(db,b)
   j.record(db,'series','stack','b','split',1,0,admin='Sky')
   j.record(db,'series','stack','b','combine',0,1,admin='Sky')
   db.execute("DELETE FROM examples WHERE id='d'")
  base=self.root_url+'/series'
  history=self.request(base+'/runs')[1]
  path=base+'/runs/'+str(a)+'/undo'
  payload={'retry':'undo','revision':history['revision']}
  result=self.request(path,payload)
  self.assertEqual(result[0],200)
  self.assertEqual(result,self.request(path,payload))
  self.assertEqual(result[1]['restored'],1)
  self.assertEqual(sorted(x['id'] for x in result[1]['skipped']),['a','b','d'])
  with admin.store.connect() as db:
   self.assertEqual(dict(db.execute("SELECT id,value FROM examples")),dict(a=1,b=1,c=0))
   self.assertEqual(db.execute("SELECT count(*) FROM training_action WHERE undo_of IS NOT NULL").fetchone()[0],1)
  self.assertEqual(self.request(path,dict(payload,retry='again',revision=result[1]['revision']))[0],409)

 def test_last_answer_signals_and_rule_restore_create_independent_versions(self):
  from hosting import training as t, training_journal as j
  self.login()
  admin=self.server.admin
  admin.training_sources={'documents':lambda db:[t.Card(('photo-a',),'border',.5,'day')]}
  admin.training_learners={'documents':lambda db,old:dict(level=old.get('level',0)+1)}
  admin.training_targets={'documents':lambda db:['photo-a']}
  base=self.root_url+'/documents'
  self.request(base+'/more',dict(revision=0,retry='first'))
  key=self.request(base+'/round')[1]['question']['id']
  self.assertEqual(self.request(base+'/answer',dict(question=key,answer='document',revision=1,retry='a'))[0],200)
  self.assertEqual(self.request(base+'/runs')[1]['versions'],[1,2])
  with admin.store.connect() as db:
   for n in range(10):
    j.signal(admin,db,'documents','photo-'+str(n),'ordinary','Sky','click-'+str(n))
   j.signal(admin,db,'documents','photo-1','ordinary','Sky','click-1')
  runs=self.request(base+'/runs')[1]
  self.assertEqual(runs['versions'],[1,2,3])
  self.assertEqual(runs['runs'][1]['state'],'stale')
  change=dict(version=1,retry='old',revision=runs['revision'])
  self.assertEqual(self.request(base+'/restore',change)[0],200)
  with admin.store.connect() as db:
   self.assertEqual(db.execute("SELECT rule,source FROM training_rule WHERE module='documents' AND version=4").fetchone(),('{}','restore'))
   self.assertEqual(db.execute("SELECT count(*) FROM training_answer WHERE module='documents'").fetchone()[0],11)
   self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='run' AND state='queued'").fetchone()[0],1)
class PersonalNamingTests(AdminBase):
 # Serve the real family endpoints while the tests drive each processing step.
 uploads=True
 rehearsal=True
 api='/api/admin/people/auto-name'
 def extra_events(self,photos):
  return [dict(id=f'visit-{i}',title='Visit',start='2020-05-01',end='2020-05-01',place='',cover=f'pic-{i}',
               photos=[dict(photos[0],id=f'pic-{i}')]) for i in range(110)]
 def index(self):
  from hosting import people_generation as gen
  from hosting.people_input import snapshot
  admin=self.server.admin
  with opened(admin.store.db) as db:db.execute("INSERT OR REPLACE INTO person_birthday(member,born) VALUES('anna','1998')")
  source=snapshot(admin)
  readings=Path(str(admin.store.db)+'.readings-v2.sqlite3')
  with opened(readings) as db:
   db.execute('CREATE TABLE IF NOT EXISTS readings(photo PRIMARY KEY,stamp,model,faces,width,height)')
   for k,(_,stamp) in source.files.items():
    db.execute('INSERT OR REPLACE INTO readings VALUES(?,?,?,?,300,200)',(k,stamp,'test',json.dumps([dict(x=.45,y=.5,width=.4,height=.5,strong=True)])))
  out=dict(faces=[dict(photo=k,index=0,usable=True,saved=None,eligible='anna' if k.startswith('pic-') else None)
                  for k in source.files],cards=[],people={'anna':{}},placements=[],names=[],unknown=[])
  from hosting import auto_name
  with opened(admin.store.db) as db:
   generation=gen.prepare(admin.store.db,readings,source,out,gen.revision(db))
   auto_name.prepare(admin.store,generation)(db)
  self.assertTrue(gen.activate(admin.people))
 def post(self,path,**data):
  panel=self.request(self.api)[1]
  body=dict(member='anna',retry='check-'+panel['revision'][:24],revision=panel['revision'],**data)
  result=self.request(self.api+'/'+path,body)
  self.assertEqual(result[0],200,result)
  self.assertEqual(self.request(self.api+'/'+path,body),result)
 def test_system_rejection_preserves_an_existing_position(self):
  self.index()
  self.login()
  admin=self.server.admin
  with opened(admin.people.path) as index,opened(admin.store.db) as db:
   for photo in ('pic-55','pic-56'):
    i=index.execute('SELECT id FROM face WHERE photo=?',(photo,)).fetchone()[0]
    db.execute("INSERT INTO person_system VALUES(?,?,'anna','test',1,0)",(i,photo))
    db.execute("INSERT INTO person_face VALUES(?,?,.45,.5,.4,300,200,'v','upright-center-long-v1','now')",(photo,photo))
    db.execute("INSERT INTO person_face_link VALUES(?,?,?,NULL)",(i,photo if photo=='pic-55' else 'pic-99',photo))
  with opened(admin.store.db) as db:
   first=db.execute("SELECT face FROM person_system WHERE photo='pic-55'").fetchone()[0]
   self.post('remove',photo='pic-55',face=str(first))
   self.assertEqual(db.execute('SELECT count(*) FROM person_face').fetchone()[0],2)
   self.assertEqual(db.execute('SELECT saved FROM person_face_link WHERE face=?',(first,)).fetchone(),('pic-55',))
   panel=self.request(self.api)[1]
   body=dict(member='anna',retry='mismatch',revision=panel['revision'],photo='pic-56',face=str(i))
   self.assertEqual(self.request(self.api+'/remove',body)[0],409)
   self.assertEqual(db.execute('SELECT photo FROM person_system').fetchall(),[('pic-56',)])

 def test_verification_preserves_date_precision_and_prefers_the_photo_place(self):
  self.index()
  self.login()
  self.post('audit')
  path=self.api+'/check?member=anna'
  first=self.request(path)[1]['items'][0]
  event,photo=self.server.admin.people.visible[first['photo']]
  with patch.dict(event,place='Hillside'),patch.dict(photo,place='Pond',datePrecision='year'):
   shown=self.request(path)[1]['items'][0]
   self.assertEqual((shown['place'],shown['datePrecision']),('Pond','year'))
   photo['place']=''
   self.assertEqual(self.request(path)[1]['items'][0]['place'],'Hillside')

 def test_second_check_remembers_the_position_of_an_existing_name(self):
  self.index()
  self.login()
  self.post('audit')
  page=self.request(self.api+'/check?member=anna')[1]
  first=page['items'][0]
  with opened(self.server.admin.store.db) as db:
   db.execute("INSERT INTO person_system VALUES(?,?,'anna','old',1,0)",(int(first['face']),first['photo']))
  self.post('check',answers=[dict(face=q['face'],answer='no' if n<2 else 'yes') for n,q in enumerate(page['items'])])
  with opened(self.server.admin.store.db) as db:
   self.assertEqual(db.execute('SELECT face,photo FROM person_face_link WHERE saved IS NOT NULL').fetchall(),
                    [(int(first['face']),first['photo'])])

 def family_labels(self):
  code,year=self.request('/api/library/year/2020')
  self.assertEqual(code,200)
  return {p['id'] for e in year['events'] for p in e['photos'] if p['id'].startswith('pic-') and p.get('people')}

 def test_system_labels_require_a_matching_pass_and_permission(self):
  store=self.server.admin.store
  with opened(store.db) as db:
   db.execute("INSERT INTO person_birthday VALUES('anna','1998')")
   db.execute("INSERT INTO person_system VALUES(4,'pic-1','anna','test',1,0)")
   db.execute("INSERT INTO person_choice VALUES(8,'pic-2','confirm','anna',1,'user','time','')")
  self.assertEqual(self.family_labels(),{'pic-2'})
  with opened(store.db) as db:
   db.executemany("INSERT INTO person_audit VALUES(?,?,0,100,100,'passed',1)",
                  [('anna','other'),('someone','test')])
  self.assertEqual(self.family_labels(),{'pic-2'})
  with opened(store.db) as db:
   db.execute("INSERT INTO person_audit VALUES('anna','test',0,100,100,'paused',1)")
  self.assertEqual(self.family_labels(),{'pic-2'})
  with opened(store.db) as db:
   db.execute("UPDATE person_audit SET state='passed',enabled=0 WHERE member='anna' AND rule='test'")
  self.assertEqual(self.family_labels(),{'pic-2'})
  with opened(store.db) as db:
   db.execute("UPDATE person_audit SET enabled=1 WHERE member='anna' AND rule='test'")
  self.assertEqual(self.family_labels(),{'pic-1','pic-2'})

 def test_changed_unsampled_candidate_revokes_pending_application(self):
  from hosting import auto_name,face_audit
  with opened(self.server.admin.store.db) as db:
   pool={i:'item-'+str(i) for i in range(500)}
   face_audit.start(db,'anna','rule',pool,apply_after=True)
   face,=db.execute('SELECT face FROM person_sample WHERE number=499').fetchone()
   del pool[face]
   auto_name.checkpoint(db,lambda db:None,{'anna':'rule'},{'anna':pool})
   status=face_audit.status(db,'anna','rule')
   self.assertFalse(status['applyAfter'])
   self.assertEqual(status['state'],'insufficient')

 def test_missing_policy_turns_automatic_naming_off(self):
  from hosting import auto_name
  with opened(self.server.admin.store.db) as db:
   db.execute("INSERT INTO person_birthday VALUES('anna','1998')")
   db.execute("INSERT INTO person_system VALUES(4,'pic-1','anna','earlier',1,0)")
   db.execute("INSERT INTO person_audit VALUES('anna','earlier',0,100,100,'passed',1)")
  self.assertEqual(self.family_labels(),{'pic-1'})
  with opened(self.server.admin.store.db) as db:
   auto_name.checkpoint(db,lambda db:None,{}, {})
   self.assertEqual(db.execute("SELECT enabled FROM person_audit").fetchone(),(0,))
   self.assertEqual(db.execute("SELECT count(*) FROM person_system").fetchone(),(1,))
  self.assertEqual(self.family_labels(),set())

 def test_automatic_checkpoint_rechecks_the_completed_generation_before_publish(self):
  from hosting import auto_name,people_generation as gen
  self.index()
  store=self.server.admin.store
  path=self.server.admin.people.path
  stamp=path.stat()
  with opened(store.db) as db:
   current=db.execute('SELECT active FROM people_generation').fetchone()
   token=current[0]
   generation=gen.Generation(token,path,gen.revision(db),(stamp.st_size,stamp.st_mtime_ns))
   apply=auto_name.prepare(store,generation)
   # Simulate another file taking its place after the inventory was read.
   path.rename(self.root/'removed-index')
   path.write_bytes(b'changed')
   with self.assertRaises(FileExistsError):apply.before_write()
   self.assertEqual(db.execute('SELECT active FROM people_generation').fetchone(),current)

 def test_unavailable_blind_sample_cannot_be_substituted_or_pass(self):
  self.index()
  self.login()
  self.post('audit')
  page=self.request(self.api+'/check?member=anna')[1]
  self.post('check',answers=[dict(face=item['face'],answer='yes') for item in page['items']])
  photo=self.request(self.api+'/check?member=anna')[1]['items'][0]['photo']
  self.assertEqual(self.request('/api/admin/events/'+photo.replace('pic-','visit-'),dict(hiddenPhotos=[photo],revision=0))[0],200)
  self.index()
  info=self.request(self.api+'?member=anna')[1]['people'][0]
  self.assertEqual(info['audit']['state'],'insufficient')
  self.assertEqual(info['audit']['checked'],10)
  self.assertEqual(info['audit']['remaining'],10)
  self.assertFalse(info['enabled'])
  self.assertIsNone(info['audit']['bound'])
  self.assertEqual(self.request(self.api+'/check?member=anna')[1]['items'],[])
 def test_hidden_followup_does_not_block_the_visible_controls(self):
  self.index()
  self.login()
  admin=self.server.admin
  self.request(self.api)
  with opened(admin.store.db) as db:
   for i,row in admin.people.frames.items():
    if row[0] in ('pic-1','pic-2'):
     db.execute("INSERT INTO person_system VALUES(?,?,'anna','test',1,1)",(i,row[0]))
  self.assertEqual(len(self.request(self.api+'/check?member=anna')[1]['items']),2)
  self.assertEqual(self.request('/api/admin/events/visit-1',dict(hiddenPhotos=['pic-1'],revision=0))[0],200)
  def panel():return self.request(self.api+'?member=anna')[1]['people'][0]
  self.assertEqual(panel()['controls'],1)
  code,page=self.request(self.api+'/check?member=anna')
  self.assertEqual(code,200,page)
  self.assertEqual([item['photo'] for item in page['items']],['pic-2'])
  # Hiding schedules a new generation. The old one must still refuse writes.
  stale=dict(member='anna',retry='stale',revision=page['revision'],
             answers=[dict(face=page['items'][0]['face'],answer='yes')])
  self.assertEqual(self.request(self.api+'/check',stale)[0],409)
  self.index()
  self.assertEqual(panel()['controls'],1)
  page=self.request(self.api+'/check?member=anna')[1]
  self.post('check',answers=[dict(face=page['items'][0]['face'],answer='yes')])
  self.assertEqual(panel()['controls'],0)
  self.assertEqual(self.request('/api/admin/restore',dict(photo='pic-1'))[0],200)
  self.index()
  self.assertEqual(panel()['controls'],1)
 def test_updated_dates_hide_ineligible_system_names_only(self):
  store=self.server.admin.store
  with opened(store.db) as db:
   db.execute("INSERT INTO person_audit VALUES('anna','test',0,100,100,'passed',1)")
   db.execute("INSERT INTO person_birthday VALUES('anna','1998')")
   db.execute("INSERT INTO person_system VALUES(4,'pic-1','anna','test',1,0)")
   db.execute("INSERT INTO person_choice VALUES(8,'pic-2','confirm','anna',1,'user','time','')")
  def labels(**capture):
   events=store.events()
   photos={p['id']:p for e in events for p in e['photos']}
   photos['pic-1'].update(capture)
   photos['pic-3']['people']=['Source label']
   store.confirmed_names(events)
   self.assertTrue(photos['pic-2']['people'])
   self.assertEqual(photos['pic-3']['people'],['Source label'])
   return bool(photos['pic-1'].get('people'))
  self.assertTrue(labels())
  self.assertFalse(labels(date='1997-12-31'))
  self.assertFalse(labels(dateFrom='estimated'))
  with opened(store.db) as db:db.execute("UPDATE person_birthday SET born='2021' WHERE member='anna'")
  self.assertFalse(labels())
  with opened(store.db) as db:db.execute("UPDATE person_birthday SET born='2011' WHERE member='anna'")
  self.assertTrue(labels(date='2022-01-03'))
  self.assertFalse(labels(date='2023-01-03'))
  with opened(store.db) as db:db.execute("DELETE FROM person_birthday")
  self.assertTrue(labels())
  self.assertFalse(labels(date='2021-01-03'))
  with opened(store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],1)

 def test_new_blind_cohort_from_a_failed_check(self):
  from contextlib import closing
  from hosting import auto_name,face_audit
  self.index()
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db,closing(auto_name.read_index(admin.people.path)) as index:
   rules,_=auto_name.candidates.inventory(index,db)
   rule=rules['anna']
   old={i+10000:f'earlier-{i}' for i in range(100)}
   face_audit.start(db,'anna',rule,old)
   for n in range(10):
    page=face_audit.page(db,'anna',rule)
    face_audit.check(db,'anna',rule,[(i,'unsure' if not n else 'yes') for i,p in page])
  def status():return self.request(self.api+'?member=anna')[1]['people'][0]['audit']
  self.assertEqual(status()['state'],'insufficient')
  self.post('audit')
  self.assertEqual((status()['state'],status()['checked']),('running',0))
  self.assertEqual(status()['remaining'],10)

 def test_forget_suppresses_relearn_and_keeps_source(self):
  self.index()
  self.login()
  admin=self.server.admin
  with opened(admin.people.path) as index,opened(admin.store.db) as db:
   i=index.execute("SELECT id FROM face WHERE photo='photo-a'").fetchone()[0]
   index.execute("UPDATE face SET example='anna' WHERE id=?",(i,))
   db.execute("INSERT INTO person_choice VALUES(?,'photo-a','confirm','anna',1,'user','time','')",(i,))
   db.execute("INSERT INTO person_choice VALUES(2,'photo-c','confirm','ben',2,'user','time','')")
   from hosting.people_input import stamp
   version=stamp(admin.file_of(admin.album_index()['photo-a'][1],'full'))
   db.execute("INSERT INTO person_face VALUES('old','photo-a',.45,.50,.40,300,200,?,'upright-center-long-v1','now')",(version,))
   db.execute("INSERT INTO person_face_link VALUES(?,'photo-a','old',NULL)",(i,))
   for person in ('anna','ben'):
    db.execute("INSERT INTO person_exclusion VALUES(?,'photo-a',?,1)",(i,person))
    db.execute("INSERT INTO person_rejected VALUES(?,'photo-a',?)",(i,person))
   db.execute("UPDATE people_generation SET previous=?",('%032x'%0,))
  import shutil
  from hosting import people_generation as gen
  copies=[gen.filename(admin.store.db,'%032x'%n) for n in range(13)]
  for n,file in enumerate(copies):
   shutil.copyfile(admin.people.path,file)
   with opened(file) as old:old.execute('UPDATE meta SET generation=?',('%032x'%n,))
  path=self.api+'/forget'
  preview=self.request(path+'?member=anna')[1]
  self.assertEqual((preview['examples'],preview['prints'],preview['confirmations'],preview['automatic']),(1,1,1,0))
  data=dict(member='anna',retry='forget-1',revision=preview['revision'])
  self.assertEqual(self.request(path,data)[0],400)
  data['confirm']=True
  self.assertEqual(self.request(path,dict(data,revision='stale'))[0],409)
  from hosting import processing
  with opened(admin.store.db) as db:
   db.execute("BEGIN IMMEDIATE")
   job=processing.enqueue(db,'rescore-all','faces','writing','mock',['photo-a'])
   db.execute("UPDATE processing_job SET state='working' WHERE id=?",(job,))
  self.assertEqual(self.request(path,data)[0],409)
  self.assertTrue(all(f.exists() for f in copies))
  with opened(admin.store.db) as db:db.execute("UPDATE processing_job SET state='failed' WHERE id=?",(job,))
  data['revision']=self.request(path+'?member=anna')[1]['revision']
  from hosting import forget
  calls=[]
  attach=forget.attach
  def record(db,file,alias):
   calls.append(db.in_transaction)
   return attach(db,file,alias)
  with patch.object(forget,'attach',record):
   result=self.request(path,data)
  self.assertEqual(result[0],200,result)
  self.assertTrue(calls)
  self.assertFalse(any(calls))
  self.assertLessEqual(len(calls),7)
  self.assertTrue(copies[0].exists())
  for file in [admin.people.path,*copies]:
   if file.exists():
    with opened(file) as old:
     self.assertFalse(old.execute("SELECT id FROM face WHERE photo='photo-a'").fetchone())
     self.assertTrue(old.execute("SELECT id FROM face WHERE photo='photo-b'").fetchone())
  self.assertEqual(self.request(path,data),result)
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT member FROM person_choice').fetchall(),[('ben',)])
   self.assertEqual(db.execute('SELECT face FROM person_forgotten').fetchall(),[(i,)])
   for table in ('person_exclusion','person_rejected'):
    self.assertEqual(db.execute('SELECT face,member FROM '+table).fetchall(),[(i,'ben')])
   stamp=db.execute("SELECT at FROM admin_log WHERE kind='forget'").fetchone()[0]
   self.assertRegex(stamp,r'^\d{4}-\d\d-\d\dT.*(Z|\+00:00)$')
   self.assertTrue(db.execute("SELECT 1 FROM person_birthday WHERE member='anna'").fetchone())
  from hosting import people_input,forget
  source=people_input.snapshot(admin)
  raw=json.dumps([dict(x=.45,y=.5,width=.4,height=.5,strong=True,vector='fictional'),
                  dict(x=.88,y=.35,width=.14,height=.18,strong=True,vector='other')])
  row=('photo-a',source.files['photo-a'][1],'test',raw,300,200)
  # A single physical face may have links in both the previous and current index.
  repeated={'photo-a':source.refusals['photo-a']*2}
  duplicate=forget.mask([row],repeated)
  self.assertEqual([r['vector'] for r in json.loads(duplicate[0][3])],['other'])
  masked=forget.mask([row],source.refusals)
  self.assertEqual([r['vector'] for r in json.loads(masked[0][3])],['other'])
  self.assertEqual(next(p for p in source.data['photos'] if p['photo']=='photo-a')['names'],[])
  with opened(Path(str(admin.store.db)+'.readings-v2.sqlite3')) as cache:
   self.assertEqual(json.loads(cache.execute("SELECT faces FROM readings WHERE photo='photo-a'").fetchone()[0]),[])
   self.assertTrue(json.loads(cache.execute("SELECT faces FROM readings WHERE photo='photo-b'").fetchone()[0]))
 def test_forget_history_does_not_activate_or_deactivate_upload_screening(self):
  from hosting import forget_history,uploads
  admin=self.server.admin
  self.server.backup.album_id()
  forget_history.inspect(admin,restored=True)
  self.assertTrue(forget_history.path(admin.store).is_file())
  for enabled in (False,True):
   if enabled:
    with opened(admin.store.db) as db:db.execute('INSERT INTO privacy_gate VALUES(1)')
   store=uploads.UploadStore(self.root,admin.store.db,start_worker=False)
   try:
    with opened(admin.store.db) as db:
     self.assertEqual(bool(db.execute('SELECT 1 FROM privacy_gate').fetchone()),enabled)
    self.assertEqual(store.screening is not None,enabled)
   finally:
    store.close()

 def test_history_upgrade_preserves_existing_refusals(self):
  from hosting import forget,forget_history
  with opened(':memory:') as db:
   forget.migrate(db)
   db.execute("INSERT INTO person_forgotten VALUES(3,'photo-a','null')")
   forget_history.migrate(db)
   db.execute("INSERT OR REPLACE INTO person_forgotten VALUES(3,'photo-b','[1,2,3,4]')")
   self.assertEqual(forget.refusals(db),{'photo-a':[None],'photo-b':[[1,2,3,4]]})

 def test_reapply_reads_legacy_labels_before_first_review_after_restart(self):
  self.restored_legacy(999)

 def test_reapply_handles_a_legacy_id_reused_on_another_photo(self):
  self.restored_legacy(2)

 def restored_legacy(self,recorded_id):
  from hosting import forget_history as history
  self.login()
  admin=self.server.admin
  self.people=admin.people
  PeopleReviewTests.index(self)
  year=self.root/'assets/year.json'
  page=json.loads(year.read_text(encoding='utf-8'))
  page['events'][0]['photos'][1]['people']=['Anna']
  year.write_text(json.dumps(page),encoding='utf-8')
  admin.store.catalog_key=None
  with opened(admin.store.db) as db:
   history.attach(db,history.path(admin.store))
   history.record(db,'anna',[(recorded_id,'photo-a',[.8,.8,.1,.1])])
   db.execute('DELETE FROM forget_history')
  history.inspect(admin,restored=True)
  result=self.request(self.api)[1]
  self.assertFalse(getattr(self.people,'anchors',{}))
  data=dict(action='reapply',retry='legacy',revision=result['revision'],confirm=True)
  self.assertEqual(self.request(self.api+'/recover',data)[0],200)
  with opened(admin.store.db) as db, opened(self.people.path) as index:
   self.assertEqual(db.execute('SELECT photo FROM person_forgotten ORDER BY photo').fetchall(),
                    [('photo-a',),('photo-b',)])
   self.assertEqual(db.execute("SELECT face FROM person_forgotten WHERE photo='photo-b'").fetchone(),(2,))
   self.assertEqual(index.execute('SELECT id FROM face ORDER BY id').fetchall(),[(1,),(3,)])
  self.assertEqual(self.request(self.api+'/recover',data)[0],200)

 def test_pending_recovery_blocks_face_training_until_reapply(self):
  self.check_recovery_round('reapply')

 def test_pending_recovery_blocks_face_training_until_clear(self):
  self.check_recovery_round('clear')

 def check_recovery_round(self,action):
  from hosting import forget_history as history,training
  self.index()
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db:
   training.open_round(db,'faces',1,'admin',[training.Card(('photo-a',),'border',.35,'day',face='one')])
   training.open_round(db,'documents',1,'admin',[training.Card(('photo-b',),'border',.35,'day')])
   history.attach(db,history.path(admin.store))
   history.record(db,'anna',[(999,'photo-a',[.8,.8,.1,.1])])
   db.execute('DELETE FROM forget_history')
  root='/api/admin/training'
  def preview(photo):return self.request(root+'/photo/'+photo+'/preview',raw=True)[0]
  prior=self.request(root+'/faces/round')[1]
  answer=dict(revision=prior['revision'],question=prior['question']['id'],answer='yes',retry='before')
  self.assertEqual(preview('photo-a'),200)
  history.inspect(admin,restored=True)
  self.assertEqual(self.request(root+'/faces/round')[0],409)
  self.assertEqual(self.request(root+'/faces/runs')[0],409)
  self.assertEqual(self.request(root+'/faces/answer',answer)[0],409)
  self.assertEqual(preview('photo-a'),404)
  self.assertEqual(preview('photo-b'),200)
  modules={m['module']:m for m in self.request(root)[1]['modules']}
  self.assertEqual(modules['faces']['pending'],0)
  self.assertNotIn('agreement',modules['faces'])
  self.assertEqual(modules['documents']['pending'],1)
  revision=self.request(self.api)[1]['revision']
  body=dict(retry='protect-round',revision=revision,action=action,confirm=True)
  self.assertEqual(self.request(self.api+'/recover',body)[0],200)
  after=self.request(root+'/faces/round')[1]
  self.assertIsNone(after['question'])
  self.assertGreater(after['revision'],prior['revision'])
  self.assertEqual(self.request(root+'/faces/answer',answer)[0],409)
  self.assertEqual(preview('photo-a'),404)
  self.assertEqual(preview('photo-b'),200)
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT count(*) FROM training_answer WHERE module='faces'").fetchone()[0],0)

 def test_restore_cannot_resurrect_a_forgotten_person(self):
  from hosting import forget_history as history
  self.index()
  self.login()
  admin=self.server.admin
  self.server.backup.album_id()
  original=self.root/'before.sqlite3'
  with opened(admin.people.path) as index,opened(admin.store.db) as db, opened(original) as copy:
   i=index.execute("SELECT id FROM face WHERE photo='photo-a'").fetchone()[0]
   db.execute("INSERT INTO person_choice VALUES(?,'photo-a','confirm','anna',1,'user','time','')",(i,))
   db.execute("INSERT INTO person_choice VALUES(2,'photo-c','confirm','ben',2,'user','time','')")
   db.execute("INSERT INTO person_audit VALUES('ben','rule',0,100,100,'passed',1)")
   db.commit()
   db.backup(copy)
  path=self.api+'/forget'
  rev=self.request(path+'?member=anna')[1]['revision']
  self.assertEqual(self.request(path,dict(member='anna',retry='forget-2',revision=rev,confirm=True))[0],200)
  with opened(admin.store.db) as db,opened(original) as copy:copy.backup(db)
  history.inspect(admin,restored=True)
  result=self.request(self.api)[1]
  self.assertEqual(result['recovery']['count'],1)
  self.assertEqual(result['people'],[])
  self.assertEqual(self.request('/api/admin/people')[0],409)
  self.assertEqual(self.server.backup.status()['recovery'],result['recovery'])
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT enabled FROM person_audit').fetchone()[0],0)
  data=dict(action='reapply',retry='protect',revision=result['revision'],confirm=True)
  phases=[]
  attach,targets=history.forget.attach,history.forget.targets
  def observe(db,path,alias):
   phases.append(db.in_transaction)
   return attach(db,path,alias)
  def inspect_targets(people,db,member):
   phases.append(db.in_transaction)
   return targets(people,db,member)
  with patch.object(history.forget,'attach',observe),patch.object(history.forget,'targets',inspect_targets):
   self.assertEqual(self.request(self.api+'/recover',data)[0],200)
  self.assertTrue(phases)
  self.assertFalse(any(phases))
  history.inspect(admin)
  self.assertNotIn('recovery',self.request(self.api)[1])
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT member FROM person_choice').fetchall(),[('ben',)])
   self.assertEqual(db.execute('SELECT face FROM person_forgotten').fetchall(),[(i,)])
  # A new computer without the current ledger cannot certify the old examples.
  history.path(admin.store).rename(self.root/'away.sqlite3')
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO settings VALUES('restore.pending','true','2030-07-14')")
  self.server.backup.initialize_generation()
  history.inspect(admin)
  self.assertEqual(self.server.backup.status()['recovery']['at'],'2030-07-14')
  self.assertTrue(self.server.backup.status()['recovery']['missing'])
  self.assertNotIn('recovery',self.request(self.api)[1])
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT member FROM person_choice').fetchall(),[('ben',)])
   self.assertTrue(db.execute('SELECT * FROM person_birthday').fetchall())
  with opened(history.path(admin.store)) as ledger:
   self.assertEqual(ledger.execute("SELECT member FROM request").fetchall(),[('anna',)])
  with opened(admin.store.db) as db,opened(original) as copy:copy.backup(db)
  history.inspect(admin,restored=True)
  result=self.request(self.api)[1]
  with opened(admin.people.path) as index,opened(admin.store.db) as db:
   other=index.execute("SELECT id FROM face WHERE photo='photo-b'").fetchone()[0]
   index.execute('INSERT INTO edge VALUES(?,?,.9)',(other,other))
   index.execute('INSERT INTO hint VALUES(?,?,.9,.2)',(other,other))
   index.execute("INSERT OR REPLACE INTO proposal VALUES(?,'ben','ask')",(other,))
   db.execute("INSERT INTO person_rejected VALUES(?,'photo-b','ben')",(other,))
  data.update(retry='clear-history',revision=result['revision'],action='clear')
  self.assertEqual(self.request(self.api+'/recover',data)[0],200)
  self.assertEqual(self.request(self.api+'/recover',data)[0],200)
  with opened(admin.people.path) as index,opened(admin.store.db) as db:
   for table in ('edge','hint','proposal','face','image'):
    self.assertFalse(index.execute('SELECT * FROM '+table).fetchall(),table)
   self.assertEqual(index.execute('SELECT version FROM snapshot').fetchone(),('',))
   self.assertFalse(db.execute('SELECT * FROM person_rejected').fetchall())
   self.assertIn('T',db.execute("SELECT at FROM admin_log WHERE kind='recovery'").fetchone()[0])
  with opened(admin.store.db) as db:
   self.assertFalse(db.execute('SELECT * FROM person_choice').fetchall())
   self.assertTrue(db.execute('SELECT * FROM person_birthday').fetchall())
 def test_preapproved_naming_waits_for_an_independent_one_percent_pass(self):
  self.index();self.login()
  self.post('audit',applyAfter=True)
  for n in range(10):
   page=self.request(self.api+'/check?member=anna')[1]
   self.assertTrue(page['audit']['applyAfter'])
   self.assertEqual(page['audit']['target'],.01)
   self.assertFalse(self.family_labels())
   self.post('check',answers=[dict(face=q['face'],answer='yes') for q in page['items']])
  self.assertEqual(len(self.family_labels()),110)
  info=self.request(self.api+'?member=anna')[1]['people'][0]
  self.assertTrue(info['enabled'])
  self.assertFalse(info['audit']['applyAfter'])
  self.assertLessEqual(info['audit']['bound'],.01)
  self.post('toggle',enabled=False)
  self.assertFalse(self.family_labels())

 def test_cancel_preapproval_before_the_result(self):
  self.index();self.login()
  self.post('audit',applyAfter=True)
  self.post('toggle',enabled=False)
  page=self.request(self.api+'/check?member=anna')[1]
  self.assertFalse(page['audit']['applyAfter'])
  self.assertFalse(self.family_labels())

 def test_manual_switch_control_and_rejection(self):
  self.index()
  self.assertEqual(self.request(self.api)[0],401)
  self.login()
  old=self.request(self.api)[1]['revision']
  self.assertEqual(self.request(self.api+'/toggle',dict(enabled=True,member='anna',retry='premature',revision=old))[0],409)
  self.post('audit')
  for n in range(10):
   page=self.request(self.api+'/check?member=anna')[1]
   self.assertEqual(len(page['items']),10)
   self.assertIsNone(page['audit']['bound'])
   self.post('check',answers=[dict(face=item['face'],answer='yes') for item in page['items']])
  admin=self.server.admin
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],0)
   self.post('toggle',enabled=True)
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],110)
   self.assertFalse(db.execute('SELECT * FROM person_choice').fetchall())
   pictures=admin.store.events()
   admin.store.confirmed_names(pictures)
   self.assertEqual(sum(bool(p.get('people')) for e in pictures for p in e['photos']),110)
   self.assertEqual(len(self.family_labels()),110)
   self.post('toggle',enabled=False)
   self.assertEqual(self.family_labels(),set())
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],110)
   self.post('toggle',enabled=True)
   self.assertEqual(len(self.family_labels()),110)
   page=self.request(self.api+'/check?member=anna')[1]
   self.assertEqual(len(page['items']),5)
   self.post('check',answers=[dict(face=item['face'],answer='no' if not n else 'yes') for n,item in enumerate(page['items'])])
   card=next(m for m in self.request(self.api)[1]['people'] if m['member']=='anna')
   self.assertIsInstance(card['name'],str)
   self.assertGreater(card['controls'],0)
   self.assertTrue(card['paused'])
   self.assertFalse(card['enabled'])
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],109)
   self.assertEqual(self.family_labels(),set())
   shown=[]
   for start,count in ((0,50),(50,50),(100,9)):
    cards=self.request(self.api+f'?member=anna&offset={start}')[1]['people']
    self.assertEqual(len(cards),1)
    row=cards[0]
    self.assertEqual((row['total'],len(row['recent'])),(109,count))
    self.assertEqual(row['nextOffset'],start+50 if start<100 else None)
    shown.extend(row['recent'])
   self.assertEqual(len({s['face'] for s in shown}),109)
   for query in ('?offset=50','?member=anna&offset=-1','?member=anna&offset=0&offset=50'):
    self.assertEqual(self.request(self.api+query)[0],400)
   row=shown[-1]
   panel=self.request(self.api)[1]
   body=dict(member='anna',retry='oversize',revision=panel['revision'],photo=row['photo'],face=str(2**63))
   self.assertEqual(self.request(self.api+'/remove',body)[0],400)
   self.post('remove',face=row['face'],photo=row['photo'])
   self.assertEqual(db.execute('SELECT count(*) FROM person_rejected').fetchone()[0],2)
   self.index()
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],108)
   self.assertEqual(db.execute('SELECT count(*) FROM person_choice').fetchone()[0],0)
class RecurringFacesTests(AdminBase):
 def extra_events(self,photos):
  p=photos.pop()
  return [dict(id='second',title='Visit',place='',start='2020-05-03',end='2020-05-03',cover=p['id'],photos=[p])]
 def recurring_group(self):
  self.people=self.server.admin.people
  self.route='/api/admin/people'
  from hosting import people_generation as gen
  from hosting.people_input import snapshot
  source=snapshot(self.people.admin)
  readings=self.root/'readings'
  with opened(readings) as db:
   db.execute('CREATE TABLE readings(photo,stamp,model,faces,width,height)')
   for k,(_,stamp) in source.files.items():
    db.execute('INSERT INTO readings VALUES(?,?,?,?,300,200)',(k,stamp,'test',json.dumps([dict(x=.45,y=.5,width=.4,height=.5,strong=True)])))
  keys=[[k,0] for k in source.files]
  out=dict(faces=[dict(photo=k,index=0,usable=True,saved=None) for k,_ in keys],cards=[],people={},placements=[],names=[],
           unknown=[dict(members=keys,faces=keys[:2],uncertain=keys[1:2],occasions=2)])
  with opened(self.people.store.db) as db:
   gen.prepare(self.people.store.db,readings,source,out,gen.revision(db))(db)
  self.assertTrue(gen.activate(self.people))

 def test_only_selected_examples_get_a_name(self):
  self.recurring_group()
  route=self.route+'/other-faces'
  self.assertEqual(self.request(route)[0],401)
  self.login()
  panel=self.request(route)[1]
  item=panel['items'][0]
  self.assertEqual((item['photos'],len(item['faces'])),(3,2))
  self.assertTrue(item['faces'][1]['uncertain'])
  # Each face carries its photo's date and place, so similar photos can be told apart.
  self.assertTrue(all({'date','place'}<=set(f) and isinstance(f['place'],str) for f in item['faces']))
  # The photo's own place wins over its event's, and a year-only date says so.
  event,photo=self.people.visible[item['faces'][0]['photo']]
  with patch.dict(photo,place='Hillview',datePrecision='year'),patch.dict(event,place='Seaside'):
   shown=next(f for f in self.request(route)[1]['items'][0]['faces'] if f['face']==item['faces'][0]['face'])
  self.assertEqual((shown['place'],shown['datePrecision']),('Hillview','year'))
  data=dict(action='new',id=item['id'],revision=panel['revision'],retry='fictional-attempt',name='Robin',
            faces=[item['faces'][0]['face']])
  bad=dict(data,faces=['12345'])
  self.assertIn(self.request(route+'/decide',bad)[0],(400,409))
  code,result=self.request(route+'/decide',data)
  self.assertEqual(code,200,result)
  self.assertEqual(self.request(route+'/decide',data),(code,result))
  self.assertEqual(self.request(route+'/decide',dict(data,retry='another-attempt'))[0],409)
  with opened(self.people.store.db) as db:
   self.assertEqual(db.execute('SELECT member,photo FROM person_choice').fetchall(),[(result['member'],'photo-a')])
   self.assertEqual(db.execute("SELECT count(*) FROM person_other WHERE action='follow'").fetchone()[0],2)
   family=json.loads(db.execute("SELECT value FROM settings WHERE key='members'").fetchone()[0])
   self.assertEqual(family[-1]['group'],'relatives')
   self.assertEqual(len([m for m in family if m['id']==result['member']]),1)
  follow=self.request(self.route+'?view=focus&person='+result['member'])[1]
  self.assertFalse(follow['refreshing'])
  self.assertEqual(follow['card']['member'],result['member'])
  # Focus prioritises the unseen event. Both candidates are in the full pool.
  self.assertEqual(len(follow['card']['faces']),1)
  full=self.request(self.route)[1]
  self.assertEqual(len(full['card']['faces']),2)
  self.assertTrue(all({'date','place','event'}<=set(f) for f in full['card']['faces']))
  self.assertEqual(full['card']['member'],result['member'])
  self.assertFalse(full['refreshing'])
  self.assertIsNone(full['counts']['next'])
  self.assertEqual(self.request(self.route+'?person='+result['member'])[1]['card'],full['card'])
  waiting=self.request(self.route+'?offset=3')[1]
  self.assertEqual((waiting['offset'],waiting['refreshing'],waiting['card']),(3,True,None))
  self.assertEqual(follow['examples'][result['member']],1)

 def test_reconfirm_uses_existing_position_and_rejects_another_photo(self):
  self.recurring_group()
  self.login()
  route=self.route+'/other-faces'
  def choose(key,**values):
   page=self.request(route)[1]
   card=page['items'][0]
   return self.request(route+'/decide',dict(id=card['id'],revision=page['revision'],
                       retry=key,faces=[card['faces'][0]['face']],**values))
  def undo():
   page=self.request(self.route)[1]
   req={k:page[k] for k in ('view','person','revision','offset')}
   status,result=self.request(self.route+'/decide',dict(req,action='undo',batch=page['undo'],faces=[]))
   self.assertEqual(status,200,result)
  def rows():
   with opened(self.people.store.db) as db:
    return db.execute('SELECT id,photo FROM person_face').fetchall()
  status,result=choose('add',action='new',name='Верба')
  self.assertEqual(status,200,result)
  person=result['member']
  first=rows()
  self.assertEqual(len(first),1)
  undo()
  self.assertEqual(choose('again',action='assign',member=person)[0],200)
  self.assertEqual(rows(),first)
  undo()
  with opened(self.people.store.db) as db:
   self.assertIn('Верба',db.execute("SELECT value FROM settings WHERE key='members'").fetchone()[0])
   db.execute("UPDATE person_face_link SET photo='photo-c'")
  self.assertEqual(choose('wrong-picture',action='assign',member=person)[0],409)
  self.assertEqual(rows(),first)

 def test_changed_review_input_cannot_name_an_old_group(self):
  from hosting import other_faces
  self.recurring_group()
  self.login()
  route=self.route+'/other-faces'
  panel=self.request(route)[1]
  item=panel['items'][0]
  data=dict(action='new',id=item['id'],revision=panel['revision'],retry='before-change',
            name='Willow',faces=[item['faces'][0]['face']])
  inventory=other_faces.inventory
  def changed(people,db):
   result=inventory(people,db)
   with opened(people.store.db,timeout=.1) as peer:
    peer.execute('UPDATE people_generation SET revision=revision+1')
   return result
  with patch.object(other_faces,'inventory',changed):
   self.assertEqual(self.request(route+'/decide',data)[0],409)
  with opened(self.people.store.db) as db:
   for table in ('person_choice','person_request','person_other'):
    self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)
   self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='members'").fetchone())

 def test_set_aside_and_return_recurring_group(self):
  self.recurring_group()
  route=self.route+'/other-faces'
  self.login()
  for action in ('later','not_relative'):
   panel=self.request(route)[1]
   key=panel['items'][0]['id']
   # Existing clients send checked examples even for a group-wide deferral.
   data=dict(id=key,action=action,revision=panel['revision'],retry='plan-test-'+action,
             faces=[panel['items'][0]['faces'][0]['face']] if action=='later' else [])
   self.assertEqual(self.request(route+'/decide',data)[0],200)
   self.assertEqual(self.request(route)[1]['items'],[])
   skipped=self.request(route+'?state='+action)[1]
   self.assertEqual(skipped['total'],1)
   back=dict(data,revision=skipped['revision'],action='return',retry='plan-back-'+action,faces=[])
   selected=[skipped['items'][0]['faces'][0]['face']]
   self.assertEqual(self.request(route+'/decide',dict(back,faces=selected))[0],400)
   self.assertEqual(self.request(route+'/decide',back)[0],200)
   self.assertEqual(self.request(route)[1]['total'],1)

class PeopleReviewTests(AdminBase):
 """No face model or real people needed. Numeric links stand in for the offline worker."""
 def setUp(self):
  super().setUp()
  self.people=self.server.admin.people
  self.route='/api/admin/people'

 def index(self):
  # Generate two groups and one directed edge from a different photo.
  with sqlite3.connect(self.people.path) as db:
   db.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE meta(version,generation);
    INSERT INTO meta VALUES('sface-2021dec-yunet-2023mar-v1','test');
    CREATE TABLE image(photo TEXT PRIMARY KEY,stamp,detections);
    CREATE TABLE face(id INTEGER PRIMARY KEY,photo REFERENCES image(photo) ON DELETE CASCADE,
     x,y,w,h,strong,vector,cluster);
    CREATE TABLE edge(query REFERENCES face(id) ON DELETE CASCADE,ref REFERENCES face(id) ON DELETE CASCADE,score);
    CREATE TABLE hint(query REFERENCES face(id) ON DELETE CASCADE,ref REFERENCES face(id) ON DELETE CASCADE,score,gap);
   """)
   for k,n in enumerate('abc',1):
    stat=(self.root/f'media/{n}.jpg').stat()
    db.execute('INSERT INTO image VALUES(?,?,1)',('photo-'+n,f'{stat.st_size}-{stat.st_mtime_ns}'))
    db.execute("INSERT INTO face VALUES(?,?,.25,.25,.4,.5,1,'private-vector',?)",(k,'photo-'+n,1 if k<3 else 3))
   db.execute('INSERT INTO edge VALUES(3,1,.75)')
  db.close()

 def step(self,state,action,ids=None,member='',status=200):
  request={k:state[k] for k in ('revision','view','person','offset')}
  request.update(action=action,member=member,faces=ids,batch=state['undo'])
  result,body=self.request(self.route+'/decide',request)
  self.assertEqual(result,status,body)
  return body

 def test_off_by_default_and_auth_required(self):
  for url in (self.route,self.route+'/1/crop',self.route+'/1/picture'):
   self.assertEqual(self.request(url)[0],401)
  self.assertEqual(self.request(self.route+'/decide',{})[0],401)
  self.login()
  self.assertEqual(self.request(self.route)[1],{'available':False})
  self.assertEqual(self.request(self.route+'/1/crop')[0],404)
  self.assertEqual(self.request(self.route+'?offset=bad')[0],400)
  self.index()
  self.assertEqual(self.request(self.route+'/decide',{},headers={'Origin':'https://example.invalid'})[0],403)

 def birthday(self,born):
  members=self.request('/api/admin/members')[1]['members']
  next(m for m in members if m['id']=='anna')['birthday']=born
  self.assertEqual(self.request('/api/admin/members',{'members':members})[0],200)

 def test_delete_while_old_reader_files_are_waiting_for_cleanup(self):
  import shutil
  from hosting import people_generation as gen
  from hosting.people_worker import Reader
  self.login();self.index()
  store=self.people.store
  paths=[gen.filename(store.db,'%032x'%n) for n in range(13)]
  for f in paths:
   shutil.copyfile(self.people.original,f)
  reader=Reader(store.db,self.root/'python',self.root/'models')
  reader.save([(p,'stamp','demo','[]',2,2) for p in ('photo-a','photo-b')])
  links=reader.path.with_suffix('.links.sqlite3')
  with opened(links) as db:
   db.execute('CREATE TABLE ranking(member,query,revision,score,examples)')
   db.execute("INSERT INTO ranking VALUES('anna','photo-a',1,.5,'[]')")
  self.hide(['photo-a'])
  self.people.admin.delete('photo-a','photo-a')
  for f in paths+[self.people.original]:
   with opened(f) as db:
    self.assertEqual(db.execute('SELECT photo FROM face ORDER BY photo').fetchall(),[('photo-b',),('photo-c',)])
  with opened(links) as db:self.assertFalse(db.execute('SELECT 1 FROM ranking').fetchall())
  with opened(reader.path) as db:self.assertEqual(db.execute('SELECT photo FROM readings').fetchall(),[('photo-b',)])

 def test_live_reader_rechecks_revision_outside_the_writer(self):
  from hosting import people_live,processing
  from hosting.people_worker import Reader
  self.login();self.index()
  store=self.people.store
  reader=Reader(store.db,self.root/'python',self.root/'models')
  engine=people_live.Live(self.people.admin,reader)
  with opened(store.db) as db:
   def during(source):
    self.assertFalse(db.in_transaction)
    self.birthday('2022')
    return list(source.files)
   with patch.object(reader,'dirty',during),patch.object(reader,'prune') as stale:
    engine.poll(db)
   stale.assert_not_called()
   self.assertFalse(db.execute("SELECT id FROM processing_job WHERE module='faces'").fetchall())
   def check_prune(source):
    self.assertFalse(db.in_transaction)
    self.assertTrue(self.people.admin.import_review_lock._is_owned())
    self.assertTrue(self.people.lock._is_owned())
   with patch.object(reader,'prune',check_prune):
    engine.poll(db)
   self.assertTrue(db.execute("SELECT id FROM processing_job WHERE module='faces'").fetchall())

 def test_live_reader_purges_held_readings_and_recovers_from_a_bad_pointer(self):
  from hosting import people_live
  from hosting.people_worker import Reader
  self.login();self.index()
  store=self.people.store
  reader=Reader(store.db,self.root/'python',self.root/'models')
  engine=people_live.Live(self.people.admin,reader)
  reader.save([('photo-a','stamp','demo','[]',2,2)])
  self.hide(['photo-a'])
  with opened(store.db) as db:
   db.execute("UPDATE people_generation SET active='bad'")
   db.commit()
   engine.poll(db)
   self.assertTrue(db.execute("SELECT id FROM processing_job WHERE module='faces'").fetchall())
  with opened(reader.path) as cache:self.assertEqual(cache.execute('SELECT count(*) FROM readings').fetchone()[0],0)

 @patch('hosting.processing.REVISION_WAIT',0)
 def test_face_portion_survives_three_album_changes_but_not_reader_failure(self):
  from hosting import people_live,processing
  from hosting.people_worker import Reader
  self.index()
  store=self.people.store
  reader=Reader(store.db,self.root/'python',self.root/'models')
  engine=people_live.Live(self.people.admin,reader)
  handlers={'faces':engine}
  with opened(store.db) as db:
   def submit(key):
    with db:
     db.execute('BEGIN IMMEDIATE')
     return processing.enqueue(db,'index-new','faces',key,'1',['photo-a'])
   def state(job):
    return db.execute('SELECT state,cursor,attempts FROM processing_job WHERE id=?',(job,)).fetchone()
   job=submit('reading')
   accepted=[]
   def update(snapshot,photos,guard):
    with db:
     db.execute('UPDATE people_generation SET revision=revision+1')
    with guard(photos):
     accepted.extend(photos)
   with patch.object(reader,'update',update):
    for _ in range(3):
     self.assertFalse(processing.work(db,handlers))
   self.assertEqual(accepted,[])
   self.assertEqual(state(job),('queued',0,0))
   with patch.object(reader,'update'),patch.object(reader,'dirty',return_value=['photo-b']):
    self.assertTrue(processing.work(db,handlers))
   self.assertEqual(state(job),('done',1,0))
   bad=submit('read-error')
   with patch.object(reader,'update',side_effect=FileExistsError):
    self.assertFalse(processing.work(db,handlers))
   with patch.object(reader,'update',update):
    self.assertFalse(processing.work(db,handlers))
   self.assertEqual(state(bad),('queued',0,1))
   with patch.object(reader,'update',side_effect=FileExistsError):
    for _ in range(2):self.assertFalse(processing.work(db,handlers))
   self.assertEqual(state(bad),('failed',0,3))

 @patch('hosting.processing.REVISION_WAIT',0)
 def test_stale_face_generation_cannot_publish_or_exhaust_attempts(self):
  from hosting import people_generation as gen,processing
  with opened(self.people.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    job=processing.enqueue(db,'index-new','faces','late-plan','1',['photo-a'])
   def late(part):
    before=gen.revision(db)
    with db:db.execute('UPDATE people_generation SET revision=revision+1')
    path=self.root/'draft'
    path.write_bytes(b'fake')
    meta=path.stat()
    return gen.Generation('a'*32,path,before,(meta.st_size,meta.st_mtime_ns))
   for _ in range(3):
    self.assertFalse(processing.work(db,{'faces':late}))
   self.assertIsNone(db.execute('SELECT active FROM people_generation').fetchone()[0])
   self.assertEqual(db.execute('SELECT state,cursor,attempts FROM processing_job WHERE id=?',(job,)).fetchone(),
                    ('queued',0,0))
   self.assertTrue(processing.work(db,{'faces':lambda part:lambda con:None}))

 def test_live_reader_only_reopens_changed_visible_files(self):
  from hosting import people_live,processing
  from hosting.people_worker import Reader
  self.login();self.index()
  store=self.people.store
  reader=Reader(store.db,self.root/'python',self.root/'models')
  called=[]
  def fake(module,*args,**kwargs):
   options=dict(zip(args[::2],args[1::2]))
   if module=='read':
    with opened(options['--faces']) as cache:
     cache.execute('CREATE TABLE readings(photo,stamp,model,faces,width,height)')
     from recognition.pins import VERSION
     for line in options['--list'].read_text(encoding='utf-8').splitlines():
      item=json.loads(line);called.append(item['photo'])
      cache.execute('INSERT INTO readings VALUES(?,?,?,?,300,200)',(called[-1],item['stamp'],VERSION,'[]'))
   else:
    options['--output'].write_text(json.dumps(dict(interface=2,rule='review-2',names=[],placements=[],people={},
                                                 cards=[],unknown=[],faces=[])),encoding='utf-8')
  reader.child=fake
  engine=people_live.Live(self.people.admin,reader)
  handlers={'faces':engine}
  with opened(store.db) as db:
   engine.poll(db)
   self.assertTrue(processing.work(db,handlers))
   engine.poll(db)
   self.assertEqual(called,['photo-a','photo-b','photo-c'])
   first=self.people.path
   self.assertNotEqual(first,self.people.original)
   self.birthday('2022')
   engine.poll(db)
   self.assertTrue(processing.work(db,handlers))
   engine.poll(db)
   self.assertEqual(len(called),3)
   second=self.people.path
   self.assertNotEqual(first,second)
   self.assertFalse(processing.work(db,handlers))
   (self.root/'media/b.jpg').write_bytes(b'changed')
   db.execute('BEGIN IMMEDIATE')
   processing.enqueue(db,'index-new','faces','new-file','1',['photo-b'])
   db.commit()
   self.assertTrue(processing.work(db,handlers))
   engine.poll(db)
   self.assertEqual(called,['photo-a','photo-b','photo-c','photo-b'])
   self.assertFalse(first.exists())
   self.assertTrue(second.is_file())
   self.hide(['photo-a'])
   self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})[0],200)
   for file in (second,self.people.original,self.people.path,reader.path):
    table='readings' if file==reader.path else 'image'
    with opened(file) as con:self.assertFalse(con.execute("SELECT photo FROM "+table+" WHERE photo='photo-a'").fetchall())
   fallback=people_live.Live(self.people.admin,None)
   self.assertEqual(self.people.path,self.people.original)
   self.assertIsNotNone(fallback(None))

 def pet_review(self):
  self.index()
  self.login()
  members=self.server.store.site_settings()['members']
  members.append(dict(id='fern-pet',kind='pet',group='pets',aliases=['Fern'],name={'en':'Fern','uk':'Ферн'}))
  self.server.store.set_setting('members',members)
  return self.request(self.route+'?view=discover')[1]

 def test_pet_answers_are_manual_and_separate(self):
  from hosting.people_input import snapshot
  first=self.pet_review()
  pet='fern-pet'
  self.assertNotIn(pet,first['examples'])
  self.assertEqual(first['pets'][pet]['examples'],0)
  self.assertEqual(self.request(self.route+'?view=focus&person='+pet)[0],400)
  self.step(first,'pet',['1'],pet,400)
  after=self.step(first,'confirm',['1'],pet)
  self.assertEqual(after['examples'],first['examples'])
  self.assertEqual(after['pets'][pet]['examples'],1)
  saved=snapshot(self.people.admin).data['saved']
  self.assertEqual(len(saved),1)
  self.assertIsNone(saved[0]['is'])
  self.assertIsInstance(saved[0]['pet'],int)
  self.assertFalse(saved[0]['nobody'])
  def tags():
   rows=[dict(photos=[dict(id='photo-'+i,people=[]) for i in 'abc'])]
   return [p['people'] for p in self.server.store.confirmed_names(rows)[0]['photos']]
  self.assertEqual(tags(),[['Fern'],[],[]])
  hint=self.request(self.route+'?person='+pet)[1]
  self.assertEqual(hint['card']['member'],pet)
  self.assertTrue(hint['card']['learned'])
  self.assertEqual([f['id'] for f in hint['card']['faces']],['3'])
  self.step(hint,'reject',['3'],pet)
  self.assertFalse(self.request(self.route+'?view=later')[1]['card']['member'])
  self.assertEqual(tags(),[['Fern'],[],[]])
  done=self.request(self.route+'?view=done')[1]
  self.step(done,'reopen',['1'])
  self.assertEqual(tags(),[[],[],[]])
  self.assertEqual(self.request(self.route)[1]['pets'][pet]['examples'],0)

 def test_pet_group_undo_removes_the_examples(self):
  after=self.step(self.pet_review(),'confirm',['1','2'],'fern-pet')
  self.assertEqual(after['pets']['fern-pet']['examples'],2)
  before=self.step(after,'undo')
  self.assertEqual(before['pets']['fern-pet']['examples'],0)
  self.assertEqual(before['groups'][0]['count'],2)
  self.assertFalse(self.request(self.route+'?person=fern-pet')[1]['card'])

 def test_pet_generation_links_require_a_live_pet_example(self):
  from hosting import people_generation as gen
  from hosting.people_input import snapshot
  self.step(self.pet_review(),'confirm',['1'],'fern-pet')
  source=snapshot(self.people.admin)
  store=self.people.store
  with opened(store.db) as db:revision=gen.revision(db)
  saved=source.data['saved'][0]['id']
  readings=Path(str(store.db)+'.readings-v2.sqlite3')
  with opened(readings) as db:
   db.execute('CREATE TABLE readings(photo,stamp,model,faces,width,height)')
   for k,(_,stamp) in source.files.items():
    db.execute('INSERT INTO readings VALUES(?,?,?,?,300,200)',(k,stamp,'test',json.dumps([dict(x=.45,y=.50,width=.40,height=.50,strong=True)])))
  output=dict(faces=[dict(photo=k,index=0,usable=True,saved=saved if k=='photo-a' else None,suggestion=None)
                     for k in source.files],cards=[],unknown=[],people={},placements=[dict(id=saved,ref=['photo-a',0])],
              petLinks=[[['photo-b',0],saved,.8]],names=[])
  draft=gen.prepare(store.db,readings,source,output,revision)
  with opened(store.db) as db:draft(db)
  self.assertTrue(gen.activate(self.people))
  hint=self.request(self.route+'?person=fern-pet')[1]
  self.assertEqual(hint['card']['member'],'fern-pet')
  self.assertEqual(hint['pets']['fern-pet']['examples'],1)
  with opened(store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_system').fetchone()[0],0)
   db.execute('UPDATE people_generation SET revision=revision+1')
  self.assertEqual(hint['byMember']['fern-pet'],hint['total'])
  waiting=self.request(self.route+'?person=fern-pet')[1]
  self.assertIsNone(waiting['card'])
  self.assertTrue(waiting['refreshing'])
  self.assertIsNone(waiting['counts']['next'])

 def test_refresh_status_distinguishes_waiting_running_and_failed(self):
  from types import SimpleNamespace
  from hosting import processing
  store=self.people.store
  uploads=SimpleNamespace(processing_handlers={'faces':SimpleNamespace(reader=True)})
  with opened(store.db) as db,patch.object(store,'uploads',uploads,create=True):
   status=lambda:self.people.refresh_status(db)
   self.assertEqual(status(),'waiting')
   with db:
    db.execute('BEGIN IMMEDIATE')
    cover=processing.enqueue(db,'index-new','covers','a','1',['photo-a'])
    db.execute("UPDATE processing_job SET state='failed' WHERE id=?",(cover,))
    self.assertEqual(status(),'waiting')
    job=processing.enqueue(db,'index-new','faces','b','1',['photo-b'])
    self.assertEqual(status(),'queued')
    db.execute("UPDATE processing_job SET predecessor=? WHERE id=?",(cover,job))
    self.assertEqual(status(),'blocked')
    for phase in ('working','failed'):
     db.execute("UPDATE processing_job SET state=?,predecessor=NULL WHERE id=?",(phase,job))
     self.assertEqual(status(),phase)
    uploads.processing_error=True
    self.assertEqual(status(),'retrying')
    uploads.processing_handlers.clear()
    self.assertEqual(status(),'off')

 def test_switch_immutable_face_generations(self):
  from hosting import people_generation as gen
  from hosting.people_input import snapshot
  self.index()
  self.login()
  people=self.people
  store=people.store
  original=people.path
  self.step(self.request(self.route)[1],'confirm',['1'],'anna')
  with opened(store.db) as db:
   revision=gen.revision(db)
   saved=db.execute('SELECT saved FROM person_face_link WHERE face=1').fetchone()[0]
  source=snapshot(people.admin)
  readings=Path(str(store.db)+'.readings-v2.sqlite3')
  with opened(readings) as db:
   db.execute('CREATE TABLE readings(photo,stamp,model,faces,width,height)')
   for k,(_,stamp) in source.files.items():
    db.execute('INSERT INTO readings VALUES(?,?,?,?,300,200)',(k,stamp,'test',json.dumps([dict(x=.45,y=.50,width=.40,height=.50,strong=True)])))
  output=dict(faces=[dict(photo=k,index=0,usable=True,saved=saved if k=='photo-a' else None,suggestion=None)
                     for k in source.files],cards=[dict(faces=[['photo-b',0],['photo-c',0]],person='anna')],
              unknown=[],people={'anna':dict(agreement=dict(per100=0,checked=125,wrong=0,policy='family',score=.7))},
              placements=[dict(id=saved,ref=['photo-a',0])],names=[])
  draft=gen.prepare(store.db,readings,source,output,revision)
  with opened(original) as legacy,opened(store.db) as db:
   db.execute("INSERT INTO favourites VALUES('photo-b','now')")
   with patch.object(Path,'stat',side_effect=AssertionError('file read under the writer')):
    draft(db)
   db.commit()
   self.assertTrue(gen.activate(people))
   self.assertNotEqual(original,people.path)
   self.assertEqual(legacy.execute('SELECT generation FROM meta').fetchone()[0],'test')
   self.assertEqual(self.request(self.route+'?view=done')[1]['examples']['anna'],1)
   self.assertEqual(self.request(self.route)[1]['card']['member'],'anna')
   focus=self.route+'?view=focus&person=anna'
   self.assertFalse(self.request(focus)[1]['refreshing'])
   db.execute('UPDATE people_generation SET revision=revision+1')
   db.commit()
   for route in [focus,self.route+'?view=guided',self.route+'?view=discover',self.route,
                 self.route+'?view=next&person=anna&offset=8']:
    state=self.request(route)[1]
    self.assertTrue(state['refreshing'])
    self.assertFalse(state['guided']['ready'])
    self.assertFalse(state['guided']['more'])
    self.assertIsNone(state['card'])
    self.assertIsNone(state['counts']['next'])
    self.assertNotIn('byMember',state)
   self.assertEqual((state['person'],state['offset']),('anna',8))
   self.assertTrue(self.request(self.route+'?view=done')[1]['card'])
   db.execute('UPDATE people_generation SET ready=revision')
   db.commit()
   self.assertFalse(self.request(focus)[1]['refreshing'])
   full=self.request(self.route)[1]
   filtered=self.request(self.route+'?view=next&person=anna&offset=8')[1]
   self.assertEqual(full['byMember']['anna'],filtered['total'])
   self.assertEqual(sum(full['byMember'].values()),full['total'])
   self.assertEqual(filtered['card'],full['card'])
   self.assertFalse(filtered['refreshing'])
   self.assertEqual(filtered['offset'],0)
   panel=self.request('/api/admin/training')[1]['modules']
   report=next(m for m in panel if m['module']=='faces')
   self.assertEqual(report['agreement'],[dict(member='anna',per100=0,checked=125,wrong=0,policy='family')])
   from hosting import training
   with opened(people.store.db) as dashboard_db:
    check=people.available
    def guard():
     self.assertFalse(dashboard_db.in_transaction)
     return check()
    with patch.object(people,'available',guard),patch.object(people,'lock') as lock:
     training.dashboard(dashboard_db,self.people.admin,begin=True)
     lock.__enter__.assert_called_once()
   self.assertEqual(report['audit']['state'],'none')
   with db:db.execute("INSERT INTO photo_hold VALUES('unrelated','manual','admin','now',NULL)")
   people.queue()
   # The unnamed group remains reviewable, only the stale name disappears.
   self.assertFalse(any(row[1] for row in people.cards['next']))
   with db:db.execute("UPDATE people_generation SET ready=revision")
   people.queue()
   self.assertEqual([row[1] for row in people.cards['next']],['anna'])
   revision=gen.revision(db)
   with opened(people.path) as old:
    self.assertEqual(old.execute('SELECT photo FROM face WHERE id=1').fetchone()[0],'photo-a')
    retry=gen.prepare(store.db,readings,source,output,revision)
    self.birthday('2021')
    with self.assertRaises(FileExistsError):retry(db)
    self.assertEqual(old.execute('SELECT count(*) FROM face').fetchone()[0],3)
    self.assertEqual(db.execute('SELECT active FROM people_generation').fetchone()[0],draft.token)
   self.assertTrue(gen.activate(people))
   self.assertEqual(people.path,draft.path)
   # An additional link would let the same generation change from another path.
   with db:db.execute("UPDATE people_generation SET previous=active,active=?",(retry.token,))
   alias=self.root/'external-link'
   alias.hardlink_to(retry.path)
   try:
    self.assertTrue(gen.activate(people))
    self.assertEqual(people.path,draft.path)
   finally:
    alias.unlink()
   with db:db.execute("UPDATE people_generation SET active=previous")
   # A damaged pointer or an incomplete generation must not take over.
   with db:db.execute("UPDATE people_generation SET previous=active,active='invalid'")
   self.assertTrue(gen.activate(people))
   self.assertEqual(people.path,draft.path)
   retry.before_write()
   with opened(retry.path) as broken:broken.execute('DROP TABLE proposal')
   with self.assertRaises(FileExistsError):retry.before_write()
   with db:db.execute("UPDATE people_generation SET active=?",(retry.token,))
   self.assertTrue(gen.activate(people))
   self.assertEqual(people.path,draft.path)
   gen.activate(people,legacy=True)
   self.assertEqual(people.path,original)
  with opened(store.db) as db:
   db.execute('DELETE FROM person_face_link WHERE face=1')
  with self.assertRaises(FileExistsError):
   gen.prepare(store.db,readings,source,output,revision)
  bad=dict(output,names=['unapproved'])
  with self.assertRaises(ValueError):gen.prepare(store.db,readings,source,bad,revision)

 def test_generation_observes_late_tables_and_fences_old_plans(self):
  from hosting import people_generation as gen
  from hosting.uploads import UploadStore
  store=self.people.store
  uploads=UploadStore(self.root,store.db,start_worker=False)
  self.addCleanup(uploads.close)
  with opened(store.db) as db:
   for table,values in [
     ('edits',('event',json.dumps({'deleted':True}),1,'now')),
     ('upload_events',('trip',json.dumps({'photos':[{'id':'photo-a'}]}))),
     ('upload_folders',('day',json.dumps({'photos':[{'id':'photo-c'}]}))),
     ('import_operations',(1,'op','user','sum','{}','local','test','[]','[]',0)),
     ('person_face',('pos','photo-a',.45,.5,.4,300,200,'v','upright-center-long-v1','now')),
     ('person_face_link',(1,'photo-a','pos',None))]:
    with self.subTest(table=table):
     before=gen.revision(db)
     draft=gen.Generation('a'*32,self.root,before,())
     db.execute('INSERT INTO '+table+' VALUES('+','.join('?'*len(values))+')',values)
     with self.assertRaises(FileExistsError):draft(db)
   before=gen.revision(db)
   db.execute("INSERT INTO favourites VALUES('photo-c','now')")
   self.assertEqual(gen.revision(db),before)

 def _stamp(self,n):
  from hosting.people_input import stamp
  return stamp(self.root/f'media/{n}.jpg')

 def test_face_input_does_not_guess_ambiguous_names_or_include_hidden_files(self):
  from hosting.people_input import snapshot
  admin=self.people.admin
  settings=admin.store.site_settings()
  lang=settings['site']['sourceLanguage']
  settings['members']=[dict(id=k,aliases=['Shared'],name={lang:k}) for k in ('one','two')]
  settings['members'].append(dict(id='pet',kind='pet',aliases=['Paws'],name={lang:'pet'}))
  rows=admin.album_index()
  rows['photo-a'][1]['people']=['Shared']
  rows['photo-b'][1]['people']=['Paws','one']
  rows['photo-c']=(*rows['photo-c'][:2],True)
  with patch.object(admin.store,'site_settings',return_value=settings),patch.object(admin,'album_index',return_value=rows):
   snap=snapshot(admin)
  self.assertEqual(set(snap.files),{'photo-a','photo-b'})
  self.assertEqual([p['id'] for p in snap.data['people']],['one','two'])
  self.assertEqual([(p['named'],p['names']) for p in snap.data['photos']],[(True,[]),(True,[])])
  self.assertNotIn('Shared',json.dumps(snap.data))

 def test_face_input_postponed_and_reopened_are_still_eligible(self):
  from hosting.people_input import snapshot
  self.index();self.login()
  ids=['1','2']
  def eligible():
   source=snapshot(self.people.admin)
   self.assertEqual(source.data['saved'],[])
   self.assertEqual((len(source.files),source.unplaced),(3,0))
  self.step(self.request(self.route)[1],'later',ids)
  eligible()
  self.step(self.request(self.route+'?view=later')[1],'confirm',ids,'anna')
  self.step(self.request(self.route+'?view=done')[1],'reopen',ids)
  eligible()
  with self.people.store.connect() as db:db.execute('DELETE FROM person_face_link')
  eligible()

 def test_face_input_confirm_after_rejection_updates_only_that_name(self):
  from hosting.people_input import snapshot
  self.library_suggestions();self.login()
  ids=['1','2']
  self.step(self.request(self.route)[1],'reject',ids,'anna')
  later=self.request(self.route+'?view=later')[1]
  self.step(later,'confirm',['1'],'anna')
  source=snapshot(self.people.admin)
  self.assertEqual((len(source.files),source.unplaced),(6,0))
  self.assertEqual([(r['photo'],r['is'],r['is_not']) for r in source.data['saved']],
                   [('photo-a','anna',[]),('photo-b',None,['anna'])])
  self.step(self.request(self.route+'?view=done')[1],'undo')
  self.assertEqual([r['is_not'] for r in snapshot(self.people.admin).data['saved']],[['anna'],['anna']])

 def test_face_input_conflicting_positions_are_not_missing(self):
  from hosting.people_input import snapshot
  self.index();self.login()
  self.step(self.request(self.route)[1],'confirm',['1'],'anna')
  with opened(self.people.store.db) as db:
   db.execute("INSERT INTO person_face_link SELECT 44,photo,saved,reason FROM person_face_link WHERE face=1")
   db.execute("INSERT INTO person_choice VALUES(44,'photo-a','confirm','ben',45,'admin','','{}')")
  for action in ('confirm','dismiss'):
   with opened(self.people.store.db) as db:db.execute("UPDATE person_choice SET action=? WHERE face=44",(action,))
   source=snapshot(self.people.admin)
   self.assertEqual((source.conflicts,source.unplaced),(1,0))
   self.assertNotIn('photo-a',source.files)

 def test_face_input(self):
  from hosting.people_input import snapshot
  self.index()
  self.login()
  self.birthday('2020-05-02')
  with self.people.store.connect() as db:
   for i,n in enumerate('abc',1):
    db.execute("INSERT INTO person_face VALUES(?,?,.45,.50,.40,300,200,?,'upright-center-long-v1','now')",
               ('saved'+n,'photo-'+n,self._stamp(n)))
    db.execute("INSERT INTO person_face_link VALUES(?,?,?,NULL)",(i,'photo-'+n,'saved'+n))
   db.execute("INSERT INTO person_choice VALUES(2,'photo-b','confirm','anna',1,'admin','','{}')")
   db.execute("INSERT INTO person_choice VALUES(3,'photo-c','dismiss','',2,'admin','','{}')")
   db.execute("INSERT INTO person_exclusion VALUES(1,'photo-a','anna',3)")
  before=snapshot(self.people.admin)
  a,b,c=before.data['saved']
  self.assertEqual((a['id'],a['is_not'],b['is'],c['nobody']),('saveda',['anna'],'anna',True))
  self.assertIn('anna',before.data['photos'][0]['ineligible'])
  self.assertNotIn('anna',before.data['photos'][1]['ineligible'])
  self.assertNotIn('2020-05-02',json.dumps(before.data))
  self.assertNotIn('private-vector',repr(before))
  self.assertEqual(len(before.files),3)
  with self.people.store.connect() as db:
   db.execute("INSERT INTO favourites VALUES('photo-b','now')")
  self.assertEqual(snapshot(self.people.admin).version,before.version)
  self.birthday('2021')
  changed=snapshot(self.people.admin)
  self.assertNotEqual(changed.version,before.version)
  self.assertIsNone(changed.data['saved'][1]['is'])
  with self.people.store.connect() as db:
   db.execute("DELETE FROM person_face_link WHERE face=1")
   self.assertEqual(db.execute("SELECT member FROM person_choice WHERE face=2").fetchone()[0],'anna')
  blocked=snapshot(self.people.admin)
  self.assertNotIn('photo-a',blocked.files)
  self.assertEqual(blocked.unplaced,1)
  (self.root/'media/b.jpg').write_bytes(b'changed')
  self.assertNotEqual(blocked.version,snapshot(self.people.admin).version)
  self.assertNotIn('photo-b',snapshot(self.people.admin).files)

 def test_birth_date_uses_shared_precision_and_local_capture_day(self):
  def blocked(date,born,**extra):return 'a' in before_birth(dict(date=date,**extra),{'a':born})
  self.assertTrue(blocked('2007-12-31','2008'))
  self.assertFalse(blocked('2008-01-01','2008'))
  self.assertTrue(blocked('2008-01-31T23:59:00-11:00','2008-02-01'))
  self.assertFalse(blocked('2008-02-01T00:01:00+12:00','2008-02-01'))
  self.assertTrue(blocked('2007','2008-02-01'))
  self.assertTrue(blocked('2008-01','2008-02-01'))
  for uncertain in ('2008','2008-02','2007-02-29','2007-invalid','',None):
   self.assertFalse(blocked(uncertain,'2008-02-01'))
  self.assertFalse(blocked('2007-01-01','2008',dateFrom='estimated'))
  self.assertFalse(before_birth({'date':'2007-01-01'},{}))

 def test_birthday_refreshes_library_matches_and_only_restricts_suggestions(self):
  self.library_suggestions(reference_date='2020-05-03');self.login()
  old=self.request(self.route+'?person=anna')[1]
  self.assertEqual(len(old['card']['faces']),2)
  self.birthday('2020-05-02')
  self.step(old,'confirm',['1'],'anna',409)
  page=self.request(self.route+'?person=anna')[1]
  self.assertEqual([x['id'] for x in page['card']['faces']],['2'])
  self.assertNotIn('birthday',json.dumps(page))
  self.birthday('2020')
  self.assertEqual(len(self.request(self.route+'?person=anna')[1]['card']['faces']),2)
  self.birthday('2022')
  self.assertIsNone(self.request(self.route+'?person=anna')[1]['card'])
  self.assertIsNone(self.request(self.route+'?view=focus&person=anna')[1]['card'])
  self.birthday('')
  self.assertEqual(len(self.request(self.route+'?person=anna')[1]['card']['faces']),2)

 def test_prebirth_confirmations_stay_without_teaching_or_rewriting_answers(self):
  self.index();self.login()
  page=self.request(self.route)[1]
  self.step(page,'confirm',['1'],'anna')
  self.assertEqual(self.request(self.route+'?person=anna')[1]['card']['faces'][0]['id'],'3')
  self.birthday('2020-05-02')
  self.assertIsNone(self.request(self.route+'?person=anna')[1]['card'])
  self.assertEqual(self.request(self.route+'?view=done')[1]['card']['member'],'anna')
  self.assertEqual(self.request(self.route)[1]['examples']['anna'],1)
  self.birthday('')
  self.assertEqual(self.request(self.route+'?person=anna')[1]['card']['faces'][0]['id'],'3')

 def test_prebirth_checks_skip_pending_rows_and_preserve_verification(self):
  self.mixed_gallery();self.login()
  page=self.request(self.route+'?view=checks')[1]
  page=self.step(page,'later',['104'])
  page=self.step(page,'reject',['105'],'anna')
  self.birthday('2022')
  self.step(page,'confirm',['106'],'anna',409)
  info=self.request(self.route+'?view=checks')[1]['checks']
  self.assertEqual(info['skipped'],9)
  self.assertEqual(info['done'],2)
  self.assertEqual(info['verification']['anna']['wrong'],1)
  self.assertTrue(info['more'])
  self.assertFalse(info['automatic'])

 def test_partial_confirmation_teaches_next_card_and_undo_removes_evidence(self):
  self.index();self.login()
  page=self.request(self.route)[1]
  self.assertEqual(page['counts']['next'],1)
  self.assertEqual(self.request('/api/admin/inbox')[1]['people'],1)
  self.assertNotIn('vector',json.dumps(page))
  self.assertNotIn('photo-a',json.dumps(page))
  self.assertEqual({x['id'] for x in page['card']['faces']},{'1','2'})
  self.step(page,'confirm',['1','1'],'anna',400)
  self.step(page,'confirm',['3'],'anna',409)
  self.step(page,'confirm',['1'],'no-such-member',400)
  nxt=self.step(page,'confirm',['1'],'anna')
  self.assertEqual(nxt['total'],2)  # the unselected face is still reviewable
  self.assertTrue(nxt['card']['learned'])
  self.assertEqual(nxt['card']['member'],'anna')
  self.assertEqual(nxt['examples']['anna'],1)
  self.assertEqual(nxt['card']['faces'][0]['id'],'3')
  self.step(page,'dismiss',['1'],status=409)
  self.assertEqual(self.request(self.route+'?person=anna')[1]['total'],1)
  self.assertEqual(self.request(self.route+'?person=ben')[1]['total'],0)
  album=self.server.store.events()
  album[0]['photos'][0]['people']=['Ben']
  self.assertEqual(self.server.admin.public_year(album)[0]['photos'][0]['people'],['Ben','Anna'])
  self.assertNotIn('people',self.server.store.events()[0]['photos'][0])
  self.assertEqual(self.request(self.route+'?view=done')[1]['total'],1)
  undone=self.step(nxt,'undo')
  self.assertEqual(undone['examples']['anna'],0)
  self.assertEqual(len(undone['card']['faces']),2)
  self.assertNotIn('people',self.server.admin.public_year(self.server.store.events())[0]['photos'][0])

 def library_suggestions(self,reference_date=None):
  # Two untagged faces, three individual library references to the example family.
  self.index()
  path=self.root/'assets/year.json'
  year=json.loads(path.read_text(encoding='utf-8'))
  photos=year['events'][0]['photos']
  with sqlite3.connect(self.people.path) as db:
   for n in (4,5,6):
    photo=f'reference-{n}'
    photos.append({**photos[0],'id':photo,'people':['Anna'],'date':reference_date or photos[0]['date']})
    db.execute("INSERT INTO image VALUES(?, 'test', 1)",(photo,))
    db.execute("INSERT INTO face VALUES(?,?,.25,.25,.4,.5,1,'test',?)",(n,photo,n))
    for query in (1,2):db.execute("INSERT INTO hint VALUES(?,?,.62,.11)",(query,n))
  db.close()
  path.write_text(json.dumps(year),encoding='utf-8')
  self.server.store.catalog_key=None

 def round_gallery(self):
  # Five fictional relatives. One has already been confirmed on many days.
  self.index()
  path=self.root/'assets/year.json'
  year=json.loads(path.read_text(encoding='utf-8'))
  original=year['events'][0]['photos'][0]
  stat=(self.root/'media/a.jpg').stat()
  stamp=f'{stat.st_size}-{stat.st_mtime_ns}'
  with sqlite3.connect(self.people.path) as db,self.server.store.connect() as main:
   def example(i,tag=None):
    photo={**original,'id':f'example-{i}','date':f'{2000+i%21}-01-01T10:00:00'}
    if tag:photo['people']=[tag]
    year['events'].append(dict(id=f'day-{i}',title='A day',start=photo['date'][:10],end=photo['date'][:10],
                               photos=[photo],cover=photo['id']))
    db.execute('INSERT INTO image VALUES(?,?,1)',(photo['id'],stamp))
    db.execute("INSERT INTO face VALUES(?,?,.25,.25,.4,.5,1,'test',?)",(i,photo['id'],i))
    return photo['id']
   for n,member in enumerate(('Anna','Ben','Mia','Leo','Zoe')):
    refs=list(range(10+n*3,13+n*3))
    for ref in refs:example(ref,member)
    for k in range(32):
     face=100+n*40+k
     example(face,member if k<4 else None)
     for ref in refs:db.execute('INSERT INTO hint VALUES(?,?,.62,.12)',(face,ref))
   for i in range(400,430):
    pid=example(i)
    main.execute("INSERT INTO person_choice VALUES(?,?,'confirm','anna',?,'old','test','')",(i,pid,-i))
  db.close()
  path.write_text(json.dumps(year),encoding='utf-8')
  self.server.store.catalog_key=None

 def mixed_gallery(self):
  self.round_gallery()
  with opened(self.server.store.db) as db, opened(self.people.path) as index:
   db.execute("INSERT INTO person_check_run VALUES(1,'test','fixed',1)")
   for n in range(12):
    i=104+n
    stamp=index.execute('SELECT stamp FROM image WHERE photo=?',(f'example-{i}',)).fetchone()[0]
    db.execute('INSERT INTO person_check VALUES(?,?,?,?,?,?,NULL,NULL)',
               (n,i,f'example-{i}','anna' if n<11 else 'ben',int(n in (1,2,4,11)),stamp))

 def test_blind_checks_are_per_person_and_explicit(self):
  self.mixed_gallery()
  self.assertEqual(self.request(self.route+'?view=checks')[0],401)
  self.login()
  page=self.request(self.route+'?view=start')[1]
  self.assertEqual(page['view'],'checks')
  self.assertFalse(page['checks']['automatic'])
  self.assertEqual(page['checks']['verification'],{})
  self.assertEqual(self.request('/api/admin/inbox')[1]['peopleChecks'],12)
  self.assertEqual(self.request(self.route+'?view=checks&offset=1')[0],400)
  self.assertEqual(self.request(self.route+'?view=checks&person=anna')[0],400)
  self.step(page,'confirm',['105'],'anna',409)
  self.step(page,'advance',status=409)
  before=page['examples']['anna']
  old=page
  page=self.step(page,'confirm',['104'],'anna')
  self.step(old,'confirm',['104'],'anna',409)
  self.assertEqual(page['examples']['anna'],before+1)
  self.assertEqual(page['checks']['verification'],{})
  self.assertEqual(set(page['card']),set(old['card']))
  page=self.step(page,'reject',['105'],'anna')
  page=self.step(page,'undo')
  self.assertEqual(page['card']['faces'][0]['id'],'105')
  page=self.step(page,'reject',['105'],'anna')
  page=self.step(page,'later',['106'])
  page=self.step(page,'confirm',['107'],'ben')
  for i in range(108,114):
   page=self.step(page,'confirm',[str(i)],'anna')
  self.assertIsNone(page['card'])
  self.assertEqual(page['checks']['verification']['anna'],dict(right=1,wrong=1,unsure=1))
  self.assertEqual(page['checks']['done'],10)
  self.assertTrue(page['checks']['more'])
  self.assertEqual(self.request(self.route+'?view=start')[1]['checks'],page['checks'])
  page=self.step(page,'advance')
  self.assertEqual(page['checks']['number'],2)
  self.assertFalse(page['undo'])
  page=self.step(page,'later',['114'])
  page=self.step(page,'confirm',['115'],'anna')
  self.assertTrue(page['checks']['ready'])
  self.assertEqual(page['checks']['verification']['ben'],dict(right=0,wrong=1,unsure=0))
  self.assertFalse(page['checks']['automatic'])
  self.assertEqual(self.request(self.route+'?view=start')[1]['view'],'guided')
  self.assertEqual(self.request(self.route+'?view=checks')[1]['checks']['done'],12)
  page=self.step(page,'undo')
  self.assertEqual(page['checks']['remaining'],1)
  self.assertEqual(page['card']['member'],'ben')

 def test_checks_hold_out_random_examples_until_complete(self):
  self.index();self.login()
  with opened(self.server.store.db) as db, opened(self.people.path) as index:
   db.execute("INSERT INTO person_check_run VALUES(1,'test','fixed',1)")
   for i,p,stamp in index.execute('SELECT id,photo,stamp FROM face JOIN image USING(photo) WHERE id<3'):
    db.execute('INSERT INTO person_check VALUES(?,?,?,?,?,?,NULL,NULL)',(i-1,i,p,'anna',int(i==1),stamp))
  page=self.request(self.route+'?view=checks')[1]
  page=self.step(page,'confirm',['1'],'anna')
  self.assertEqual(page['examples']['anna'],1)
  self.assertNotIn(3,self.people.quality)
  page=self.step(page,'later',['2'])
  self.assertTrue(page['checks']['ready'])
  self.assertEqual(self.people.quality[3],.75)
  self.step(page,'undo')
  self.assertNotIn(3,self.people.quality)

 def test_checks_skip_stale_media_and_keep_failed_checks_after_later_edits(self):
  self.mixed_gallery();self.login()
  page=self.request(self.route+'?view=checks')[1]
  for i in range(104,114):
   page=self.step(page,'reject' if i==105 else 'confirm',[str(i)],'anna')
  self.assertEqual(page['checks']['verification']['anna'],dict(right=2,wrong=1,unsure=0))
  self.assertFalse(self.request(self.route+'?view=guided')[1]['undo'])
  with opened(self.server.store.db) as db:
   db.execute("UPDATE person_choice SET action='next',batch=-1 WHERE face IN (105,106)")
   db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES('now','person-reopen','','','','')")
  page=self.request(self.route+'?view=checks')[1]
  self.assertEqual(page['checks']['verification']['anna'],dict(right=1,wrong=1,unsure=1))
  page=self.step(page,'advance')
  (self.root/'media/a.jpg').write_bytes(b'replaced')
  self.step(page,'confirm',['114'],'anna',409)
  page=self.request(self.route+'?view=checks')[1]
  self.assertIsNone(page['card'])
  self.assertEqual(page['checks']['skipped'],2)

 def test_mixed_draw_ignores_hidden_answered_and_rebuilt_faces(self):
  self.library_suggestions();self.login()
  self.assertEqual(self.request(self.route+'?view=start')[1]['view'],'guided')
  old=self.request(self.route)[1]
  with opened(self.server.store.db) as db, opened(self.people.path) as index:
   db.execute("INSERT INTO person_check_run VALUES(1,'test','fixed',1)")
   for i,p,stamp in index.execute('SELECT id,photo,stamp FROM face JOIN image USING(photo)'):
    db.execute('INSERT INTO person_check VALUES(?,?,?,?,?,?,NULL,NULL)',(i-1,i,p,'anna',1,stamp))
  self.step(old,'confirm',['1'],'anna',409)
  page=self.request(self.route+'?view=checks')[1]
  self.hide(['photo-a'])
  self.step(page,'confirm',['1'],'anna',409)
  page=self.request(self.route+'?view=checks')[1]
  self.assertEqual(page['card']['faces'][0]['id'],'2')
  normal=self.request(self.route+'?view=next')[1]
  self.step(normal,'confirm',[normal['card']['faces'][0]['id']],'anna')
  page=self.request(self.route+'?view=checks')[1]
  self.assertFalse(page['checks']['done'])
  with opened(self.people.path) as index:
   index.execute("UPDATE meta SET generation='other'")
  self.assertEqual(self.request(self.route+'?view=checks')[0],409)
  self.assertEqual(self.request(self.route+'?view=start')[1]['view'],'guided')

 def test_review_marks_two_faces_in_one_photo_without_sharing_its_id(self):
  self.index()
  with opened(self.people.path) as db:
   db.execute('DELETE FROM edge')
   db.execute('DELETE FROM face WHERE id=3')
   db.execute("UPDATE face SET photo='photo-a',x=.6 WHERE id=2")
   db.execute("UPDATE image SET detections=2 WHERE photo='photo-a'")
  self.login()
  state=self.request(self.route)[1]
  first,second=state['card']['faces']
  self.assertNotIn('samePhotoAs',first)
  self.assertEqual(second['samePhotoAs'],1)
  self.assertNotIn('photo-a',json.dumps(state['card']))
  self.step(state,'confirm',[first['id'],second['id']],'anna',status=400)
  self.step(state,'confirm',[second['id']],'anna')
  remaining=self.request(self.route)[1]
  self.assertEqual([f['id'] for f in remaining['card']['faces']],[first['id']])
  self.assertIn('anna',remaining['card']['faces'][0]['assigned'])
  self.step(remaining,'confirm',[first['id']],'anna',status=400)
  self.step(remaining,'later',[first['id']])
  self.people.queue_key=None
  for route in (self.route,self.route+'?view=people'):
   self.assertIsNone(self.request(route)[1]['card'])
  later=self.request(self.route+'?view=later')[1]
  self.assertEqual([f['id'] for f in later['card']['faces']],[first['id']])
  with opened(self.server.store.db) as db:
   self.assertCountEqual(db.execute('SELECT face,action,member FROM person_choice').fetchall(),
                         [(int(second['id']),'confirm','anna'),(int(first['id']),'later','')])

 def test_unavailable_face_rolls_back_the_batch_and_allows_explicit_retry(self):
  self.index()
  with opened(self.people.path) as db:
   db.execute('UPDATE face SET x=-1 WHERE id=2')
  self.login()
  state=self.request(self.route)[1]
  failed=self.step(state,'confirm',['1','2'],'anna',status=409)
  self.assertEqual(failed,{'unavailableFace':'2'})
  with opened(self.server.store.db) as db:
   for table in ('person_choice','person_face_link','person_face'):
    self.assertEqual(db.execute('SELECT count(*) FROM '+table).fetchone(),(0,))
  saved=self.step(state,'confirm',['1'],'anna')
  self.assertEqual(saved['examples']['anna'],1)
  self.assertNotIn('unavailableFace',self.step(state,'confirm',['1'],'anna',status=409))
  self.assertEqual(self.request(self.route)[1]['examples']['anna'],1)

 def test_unavailable_suggestion_cannot_rule_out_a_name_but_can_be_postponed(self):
  self.index()
  with opened(self.people.path) as db:
   db.execute('UPDATE face SET x=-1 WHERE id=3')
  self.login()
  self.step(self.request(self.route)[1],'confirm',['1'],'anna')
  route=self.route+'?person=anna'
  first=self.request(route)[1]
  self.assertEqual(self.step(first,'reject',['3'],'anna',409),{'unavailableFace':'3'})
  self.step(first,'later',['3'])
  self.assertIsNone(self.request(route)[1]['card'])
  with opened(self.server.store.db) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_exclusion').fetchone(),(0,))

 def test_unavailable_face_can_leave_the_queue_without_naming_or_a_fake_position(self):
  self.index()
  with opened(self.people.path) as db:
   db.execute('DELETE FROM edge')
   db.execute('DELETE FROM face WHERE id!=1')
   db.execute('UPDATE face SET x=-1')
  self.login()
  groups=self.route+'?view=people'
  first=self.request(groups)[1]
  self.assertEqual(first['total'],1)
  self.assertEqual(self.step(first,'confirm',['1'],'anna',409),{'unavailableFace':'1'})
  self.assertEqual(self.step(first,'later',['1'])['total'],0)
  self.people.queue_key=None
  self.assertIsNone(self.request(groups)[1]['card'])
  later=self.request(self.route+'?view=later')[1]
  self.assertEqual([f['id'] for f in later['card']['faces']],['1'])
  self.step(later,'dismiss',['1'])
  self.assertIsNone(self.request(groups)[1]['card'])
  self.assertIsNone(self.request(self.route+'?view=later')[1]['card'])
  done=self.request(self.route+'?view=done')[1]
  self.assertEqual([f['id'] for f in done['card']['faces']],['1'])
  with opened(self.server.store.db) as db:
   self.assertEqual(db.execute('SELECT saved,reason FROM person_face_link').fetchall(),[(None,'no_detection')])
   self.assertEqual(db.execute('SELECT count(*) FROM person_face').fetchone(),(0,))
   self.assertEqual(db.execute('SELECT action,member FROM person_choice').fetchall(),[('dismiss','')])
  self.step(done,'undo')
  self.assertEqual(self.request(self.route+'?view=later')[1]['total'],1)
  self.assertIsNone(self.request(groups)[1]['card'])

 def test_one_directory_browses_named_unnamed_and_postponed_groups(self):
  self.round_gallery()
  with opened(self.people.path) as db:
   db.execute('DELETE FROM hint WHERE query BETWEEN 106 AND 131')
   db.execute('UPDATE face SET cluster=910 WHERE id BETWEEN 106 AND 119')
  self.login()
  route=self.route+'?view=people'
  all_rows=self.request(route)[1]
  counts=all_rows['directory']
  self.assertEqual(all_rows['total'],counts['@named']+counts['@unknown'])
  self.assertGreater(counts['@named'],0)
  first=all_rows['groups'][0]
  self.assertEqual((first['count'],first['events']),(14,14))
  self.assertEqual(len(all_rows['card']['faces']),12)
  last=self.request(route+'&offset=12')[1]
  self.assertEqual(last['groups'][0]['offset'],12)
  self.assertEqual(last['groups'][-1]['count'],1)
  named=self.request(route+'&person=@named')[1]
  self.assertTrue(all(g['member'] for g in named['groups']))
  name=named['card']['member']
  individual=self.request(route+'&person='+name)[1]
  self.assertEqual(individual['total'],named['byMember'][name])
  self.assertEqual(individual['card']['member'],name)
  empty=self.request(route+'&person=@unknown')[1]
  self.assertTrue(all(not g['member'] for g in empty['groups']))
  self.step(empty,'later',[empty['card']['faces'][0]['id']])
  later=self.request(route+'&person=@later')[1]
  self.assertEqual(later['directory']['@later'],1)
  self.assertEqual(later['total'],1)
  result=self.step(later,'reopen',[later['card']['faces'][0]['id']])
  self.assertEqual(result['total'],0)
  self.assertEqual(self.request(route+'&person=@invalid')[0],400)

 def test_discover_counts_whole_groups_and_pages_single_photos_last(self):
  self.round_gallery()
  with opened(self.people.path) as db:
   db.execute('DELETE FROM hint WHERE query BETWEEN 100 AND 131')
   # Four photos with a sole library name are not new faces. The next
   # fourteen span more than one review card. One picture has two boxes.
   db.execute('UPDATE face SET cluster=910 WHERE id BETWEEN 100 AND 117')
   db.execute("INSERT INTO face VALUES(980,'example-104',.1,.1,.2,.3,1,'test',910)")
   db.execute('UPDATE face SET cluster=911 WHERE id IN (118,119,120)')
  self.login()
  route=self.route+'?view=discover'
  first=self.request(route)[1]
  self.assertEqual(first['total'],15)
  self.assertEqual([g['count'] for g in first['groups']],[14,3,2]+[1]*9)
  self.assertEqual(first['groups'][0]['events'],14)
  self.assertEqual(len(first['card']['faces']),12)
  self.assertNotIn('980',[f['id'] for f in first['card']['faces']])
  last=self.request(route+'&offset=12')[1]
  self.assertEqual([g['offset'] for g in last['groups']],[12,13,14])
  self.assertEqual(first['revision'],last['revision'])
  self.assertEqual(len(last['card']['faces']),1)
  self.assertEqual(len({g['face'] for g in first['groups']+last['groups']}),15)
  self.assertEqual(self.request(route+'&offset=999')[1]['offset'],14)
  self.step(first,'confirm',['117'],'ben',409)
  self.step(last,'later',[last['card']['faces'][0]['id']])
  self.assertEqual(self.request(route)[1]['total'],14)
  self.step(first,'confirm',['104'],'ben',409)

 def test_discover_relative_and_learn_separately(self):
  self.index()
  self.assertEqual(self.request(self.route+'/relative',{'name':'Mel'})[0],401)
  self.login()
  initial=self.request(self.route+'?view=discover')[1]
  self.assertEqual(initial['groups'],[{'offset':0,'face':'1','count':2,'events':1},
                                      {'offset':1,'face':'3','count':1,'events':1}])
  self.assertEqual(self.request(self.route+'?view=focus&person=missing')[0],400)
  self.assertEqual(self.request(self.route+'/relative',{'name':''})[0],400)
  status,added=self.request(self.route+'/relative',{'name':'Mel'})
  self.assertEqual(status,200,added)
  m=added['id']
  self.assertEqual(self.server.store.site_settings()['members'][-1]['group'],'relatives')
  self.assertEqual(self.request(self.route+'/relative',{'name':'Mel'})[0],400)
  self.step(initial,'confirm',['1'],m,409)
  state=self.request(self.route+'?view=discover')[1]
  self.assertEqual(state['examples'][m],0)
  next_state=self.step(state,'confirm',['1'],m)
  self.assertEqual(next_state['examples'][m],1)
  self.assertEqual(next_state['groups'],[])
  focus=self.route+'?view=focus&person='+m
  step=self.request(focus)[1]
  self.assertEqual(step['card']['member'],m)
  self.assertEqual(step['card']['faces'][0]['id'],'3')
  self.step(step,'confirm',['3'],'anna',400)
  complete=self.step(step,'confirm',['3'],m)
  self.assertEqual((complete['guided']['used'],complete['guided']['ready'],complete['examples'][m]),(2,True,2))
  self.assertEqual(self.request(self.route+'?view=guided')[1]['guided']['used'],0)
  self.assertEqual(self.request(focus)[1]['guided']['used'],2)
  self.assertEqual(self.step(complete,'undo')['guided']['used'],1)

 def test_discovery_credits_groups_once_across_visits_and_does_not_repeat_a_cluster(self):
  self.round_gallery();self.login()
  with opened(self.people.path) as index:
   index.execute('DELETE FROM hint')
   index.execute('UPDATE face SET cluster=CASE WHEN id BETWEEN 104 AND 117 THEN 40 ELSE 100+id/2 END WHERE id BETWEEN 104 AND 131')
  discover=self.route+'?view=discover'
  focus=self.route+'?view=focus&person=ben'
  s=self.request(discover)[1]
  chosen,=[g for g in s['groups'] if 104<=int(g['face'])<=117]
  s=self.request(discover+'&offset='+str(chosen['offset']))[1]
  self.assertTrue(104<=int(s['card']['faces'][0]['id'])<=117)
  s=self.step(s,'confirm',[s['card']['faces'][0]['id']],'ben')
  self.assertFalse(any(104<=int(g['face'])<=117 for g in s['groups']))
  self.assertEqual(self.request(focus)[1]['guided']['used'],1)
  s=self.step(s,'undo')
  self.assertEqual(self.request(focus)[1]['guided']['used'],0)
  with opened(self.server.store.db) as db:
   for n in range(10):db.execute("INSERT INTO person_focus_step VALUES(?,1,'discover','ben')",(-n-1,))
  self.people.queue_key=None
  s=self.request(discover)[1]
  self.step(s,'confirm',[f['id'] for f in s['card']['faces']],'ben')
  self.people.queue_key=None
  progress=self.request(focus)[1]['guided']
  self.assertEqual((progress['number'],progress['used']),(2,1))

 def test_switching_back_to_family_does_not_restart_the_person_limit(self):
  self.round_gallery();self.login()
  route=self.route+'?view=guided'
  initial=self.request(route)[1]
  first=initial['card']['member']
  with self.people.store.connect() as db:
   for n in range(1,6):db.execute("INSERT INTO person_focus_step VALUES(?,?,?,?)",(n,n,'later',first))
  self.people.queue_key=None
  self.assertNotEqual(self.request(route)[1]['card']['member'],first)
 def test_rounds_balance_people_update_and_stop_at_five(self):
  self.round_gallery();self.login()
  guided=self.route+'?view=guided'
  s=self.request(guided)[1]
  self.assertEqual(s['examples']['anna'],30)
  self.assertEqual(s['guided']['used'],0)
  self.assertEqual(self.request('/api/admin/inbox')[1]['people'],10)
  self.assertEqual(self.request(guided+'&person=anna')[0],400)
  self.step(s,'advance',status=409)
  seen=set()
  for number in range(1,6):
   targets=[]
   for n in range(10):
    self.assertEqual((s['guided']['number'],s['guided']['used']),(number,n))
    card=s['card'];target=card['member']
    self.assertNotEqual(target,'anna')
    targets.append(target)
    ids=[f['id'] for f in card['faces']]
    self.assertFalse(seen.intersection(ids))
    seen.update(ids)
    old=s
    s=self.step(s,'confirm',ids,target)
    if n==0:
     self.step(old,'confirm',ids,target,409)
     self.people.base_key=None
     self.assertEqual(self.request(guided)[1]['guided'],s['guided'])
   self.assertEqual(len(set(targets[:4])),4)
   self.assertFalse(s['card'])
   self.assertEqual(s['guided']['more'],number<5)
   self.assertEqual(s['guided']['ready'],number>=3)
   self.assertEqual(s['guided']['events'],10)
   self.assertEqual(self.request('/api/admin/inbox')[1]['people'],0)
   if number>=3:self.assertEqual(s['guided']['newNames'],10)
   if number<5:
    previous=s
    s=self.step(s,'advance')
    self.step(previous,'advance',status=409)
  self.step(s,'advance',status=409)
  self.assertGreater(self.request(self.route)[1]['total'],50)
  self.assertEqual(sum(s['examples'].values()),80)
  for person in set(targets):
   focused=self.request(self.route+'?view=focus&person='+person)[1]
   self.assertEqual(focused['guided']['prior'],5)
   self.assertTrue(focused['guided']['ready'])
   self.assertFalse(focused['card'])
   self.step(focused,'advance',status=409)
  undone=self.step(s,'undo')
  self.assertEqual(undone['guided']['used'],9)
  self.assertTrue(undone['card'])

 def test_rounds_stop_on_stalled_coverage_and_keep_manual_review_separate(self):
  self.round_gallery();self.login()
  guided=self.route+'?view=guided'
  s=self.request(guided)[1]
  for number in (1,2):
   for _ in range(10):
    s=self.step(s,'later',[f['id'] for f in s['card']['faces']])
   if number==1:s=self.step(s,'advance')
  self.assertTrue(s['guided']['ready'])
  self.assertFalse(s['guided']['more'])
  self.assertEqual(s['guided']['newNames'],0)
  self.assertEqual(s['counts']['later'],20)
  manual=self.request(self.route+'?person=anna')[1]
  self.step(manual,'advance',status=409)
  self.step(manual,'confirm',[f['id'] for f in manual['card']['faces']],'anna')
  self.assertEqual(self.request(guided)[1]['guided'],s['guided'])

 def test_guided_partial_does_not_repeat_the_cluster_and_undo_restores_it(self):
  self.library_suggestions();self.login()
  guided=self.route+'?view=guided'
  original=self.request(guided)[1]
  self.assertEqual(original['card']['member'],'anna')
  page=self.step(original,'confirm',['1'],'anna')
  self.assertEqual(page['guided']['used'],1)
  self.assertEqual(page['guided']['newNames'],1)
  self.assertEqual(page['card']['faces'][0]['id'],'3')
  self.assertTrue(page['card']['learned'])
  manual=self.request(self.route)[1]
  self.assertGreater(manual['total'],1)
  undo=self.step(page,'undo')
  self.assertEqual(undo['guided'],original['guided'])
  self.assertEqual(undo['card'],original['card'])
  rejected=self.step(undo,'reject',['1','2'],'anna')
  self.assertTrue(rejected['guided']['ready'])
  self.assertEqual(rejected['counts']['later'],1)
  self.assertEqual(rejected['guided']['events'],0)
  self.assertEqual(self.step(rejected,'undo')['card'],original['card'])


 def test_reject_whole_suggestion_is_scoped_undoable_and_never_a_confirmation(self):
  self.library_suggestions();self.login()
  before=self.server.admin.public_year(self.server.store.events())
  page=self.request(self.route+'?person=anna')[1]
  self.assertEqual(page['card']['member'],'anna')
  self.assertFalse(page['card']['learned'])
  ids=[f['id'] for f in page['card']['faces']]
  self.assertEqual(set(ids),{'1','2'})
  self.step(page,'reject',[],'anna',400)
  self.step(page,'reject',ids[:1],'anna',409)
  self.step(page,'reject',ids,'ben',409)
  self.step(page,'reject',['1','3'],'anna',409)
  rejected=self.step(page,'reject',ids,'anna')
  self.assertIsNone(rejected['card'])
  self.assertEqual(rejected['counts'],{'next':0,'later':1,'done':0})
  self.assertEqual(sum(rejected['examples'].values()),0)
  self.assertEqual(self.server.admin.public_year(self.server.store.events()),before)
  self.step(page,'reject',ids,'anna',409)
  later=self.request(self.route+'?view=later')[1]
  self.assertEqual(later['card']['member'],'')
  self.step(later,'reject',ids,'anna',409)
  undone=self.step(rejected,'undo')
  self.assertEqual(undone['card'],page['card'])
  with self.server.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM person_exclusion').fetchone()[0],0)

 def test_rejection_survives_reopen_but_another_person_can_be_confirmed(self):
  self.library_suggestions();self.login()
  page=self.request(self.route)[1]
  ids=['1','2']
  self.step(page,'later',ids)
  later=self.request(self.route+'?view=later')[1]
  rejected=self.step(later,'reject',ids,'anna')
  self.assertEqual(rejected['card']['member'],'')
  restored=self.step(rejected,'undo')
  self.assertEqual(restored['card'],later['card'])
  rejected=self.step(restored,'reject',ids,'anna')
  from hosting import training_journal as j
  with opened(self.server.store.db) as db:
   self.assertGreaterEqual(j.latest(db,'faces','face','1')[1],3)
  self.step(rejected,'reopen',ids)
  self.people.base_key=None
  new=self.request(self.route)[1]
  self.assertEqual(new['card']['member'],'')
  fixed=self.step(new,'confirm',ids,'ben')
  self.assertEqual(fixed['examples']['ben'],2)
  self.assertEqual(fixed['examples']['anna'],0)
  self.assertEqual(fixed['card']['member'],'ben')
  self.assertEqual(self.step(fixed,'undo')['card']['member'],'')
  self.hide(['photo-a'])
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})[0],200)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute('SELECT face,member FROM person_exclusion').fetchall(),[(2,'anna')])

 def test_reject_learned_suggestion_preserves_the_original_confirmation(self):
  self.index();self.login()
  learned=self.step(self.request(self.route)[1],'confirm',['1'],'anna')
  self.assertTrue(learned['card']['learned'])
  rejected=self.step(learned,'reject',['3'],'anna')
  self.assertEqual(rejected['examples']['anna'],1)
  self.assertEqual(self.request(self.route+'?view=later')[1]['card']['member'],'')
  self.assertEqual(self.step(rejected,'undo')['card'],learned['card'])

 def test_defer_dismiss_reopen_and_change(self):
  self.index();self.login()
  first=self.request(self.route)[1]
  self.assertEqual(self.step(first,'later',['1','2'])['counts']['later'],1)
  later=self.request(self.route+'?view=later')[1]
  self.assertEqual(self.step(later,'dismiss',['1','2'])['counts']['done'],1)
  reviewed=self.request(self.route+'?view=done')[1]
  self.assertEqual(self.step(reviewed,'reopen',['1','2'])['counts']['next'],1)
  fresh=self.request(self.route)[1]
  self.assertEqual(self.step(fresh,'confirm',['1','2'],'ben')['card']['member'],'ben')
  with self.assertRaises(ValueError):
   self.server.admin.save_members([m for m in self.server.store.site_settings()['members'] if m['id']!='ben'])

 def test_saved_faces_and_dry_run_during_review(self):
  from hosting.shared_edits import migrate_faces,opened
  self.index();self.login()
  dbpath=self.server.store.db
  with opened(dbpath) as db:
   db.execute("INSERT INTO person_choice VALUES(3,'photo-c','later','',19,'','test','')")
   db.execute("INSERT INTO person_exclusion VALUES(3,'photo-c','anna',19)")
  page=self.request(self.route)[1]
  original=dbpath.read_bytes()
  preview=migrate_faces(dbpath,self.root)
  self.assertEqual(preview['placed'],1)
  import subprocess,sys
  command=[sys.executable,str(Path(__file__).parent/'hosting/shared_edits.py'),'people-faces',
           '--db',str(dbpath),'--webroot',str(self.root)]
  report=json.loads(subprocess.check_output(command))
  self.assertEqual(report,preview)
  self.assertTrue(all(type(n) is int for n in report.values()))
  self.assertEqual(original,dbpath.read_bytes())
  self.assertEqual(migrate_faces(dbpath,self.root,True),preview)
  second=migrate_faces(dbpath,self.root,True)
  self.assertEqual((second['placed'],second['already']),(0,1))
  after=self.step(page,'confirm',['1'],'anna')
  with opened(dbpath) as db:
   row=db.execute("SELECT id,x,y,size,width,height FROM person_face WHERE photo='photo-a'").fetchone()
   self.assertRegex(row[0],r'^f[0-9a-f]{16}$')
   self.assertEqual(row[1:],(.45,.5,.4,300,200))
   self.assertEqual(db.execute('SELECT saved FROM person_face_link WHERE face=1').fetchone()[0],row[0])
  self.step(after,'undo')
  with opened(dbpath) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_face').fetchone()[0],2)

 def test_migration_accounts_for_unplaced_and_rolls_back(self):
  from hosting.shared_edits import migrate_faces,opened
  self.index()
  dbpath=self.server.store.db
  with opened(dbpath) as db:
   for face,photo in [(1,'photo-a'),(2,'photo-b'),(3,'photo-b'),(77,'photo-c')]:
    db.execute("INSERT INTO person_exclusion VALUES(?,?,'anna',1)",(face,photo))
  (self.root/'media/a.jpg').write_bytes(b'changed')
  (self.root/'media/b.jpg').unlink()
  expected=dict(already=0,placed=0,no_detection=1,photo_mismatch=1,file_missing=1,file_changed=1)
  self.assertEqual(migrate_faces(dbpath,self.root),expected)
  with opened(dbpath) as db:
   db.execute("""CREATE TRIGGER broken BEFORE INSERT ON person_face_link
     WHEN NEW.face=3 BEGIN SELECT RAISE(ABORT,'test failure'); END""")
  with self.assertRaises(sqlite3.IntegrityError):migrate_faces(dbpath,self.root,True)
  with opened(dbpath) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM person_face_link').fetchone()[0],0)
   db.execute('DROP TRIGGER broken')
  self.assertEqual(migrate_faces(dbpath,self.root,True),expected)
  self.assertEqual(migrate_faces(dbpath,self.root)['already'],4)

 def test_link_reuse_requires_one_distinct_detection(self):
  from hosting.shared_edits import migrate_faces,opened
  self.index()
  dbpath=self.server.store.db
  def answer(n):
   with opened(dbpath) as db:
    db.execute("INSERT INTO person_exclusion VALUES(?,'photo-a','anna',1)",(n,))
   self.assertEqual(migrate_faces(dbpath,self.root,True)['placed'],1)
   with opened(dbpath) as db:return db.execute('SELECT saved FROM person_face_link WHERE face=?',(n,)).fetchone()[0]
  original=answer(1)
  with opened(self.people.path) as index:
   index.execute('UPDATE face SET id=11,x=x+.01 WHERE id=1')
  self.assertEqual(answer(11),original)
  with opened(self.people.path) as index:
   index.execute("INSERT INTO face VALUES(12,'photo-a',.30,.25,.4,.5,1,'test',12)")
  self.assertNotEqual(answer(12),original)
  with opened(self.people.path) as index:
   index.execute("DELETE FROM face WHERE photo='photo-a'")
   index.execute("INSERT INTO face VALUES(13,'photo-a',.27,.25,.4,.5,1,'test',13)")
  self.assertNotEqual(answer(13),original)

 def test_upright_size_from_header(self):
  from hosting.shared_edits import upright_size
  from PIL import Image
  path=self.root/'header.jpg'
  for mark in range(1,9):
   tags=Image.Exif();tags[274]=mark
   Image.new('RGB',(140,70)).save(path,exif=tags)
   st=path.stat()
   with patch('PIL.JpegImagePlugin.JpegImageFile.load',side_effect=AssertionError):
    self.assertEqual(upright_size(path,f'{st.st_size}-{st.st_mtime_ns}'),(70,140) if mark>=5 else (140,70))
    self.assertIsNone(upright_size(path,'stale'))

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_delete_logged_when_screening_cache_unavailable(self):
  from hosting import document_scores
  self.index();self.login();self.hide(['photo-a'])
  store=self.server.store
  cache=document_scores.Cache(store.db)
  cache.write('photo-a','documents','v1','mark',{'ocr':1})
  with patch.object(document_scores,'Cache',side_effect=sqlite3.OperationalError('database is locked')) as attempt:
   code,result=self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})
  attempt.assert_called_once()
  self.assertEqual(code,200,result)
  self.assertIn('photo-a',store.purged())
  self.assertIsNone(cache.read('photo-a','documents','v1','mark'))
  self.assertFalse(cache.all('documents','v1',current=lambda p:'mark'))
  with store.connect() as db:
   self.assertEqual(db.execute("SELECT COUNT(*) FROM admin_log WHERE action='delete' AND photo='photo-a'").fetchone()[0],1)

 def test_hide_purge_and_stale_tabs(self):
  self.index();self.login()
  if HAVE_IMAGES:
   from hosting.document_scores import Cache
   cache=Cache(self.server.store.db)
   cache.write('photo-a','documents','v1','mark',{'ocr':1})
  page=self.request(self.route)[1]
  if HAVE_IMAGES:
   for kind in ('crop','picture'):
    code,jpeg=self.request(self.route+'/1/'+kind,raw=True)
    self.assertEqual(code,200)
    self.assertTrue(jpeg.startswith(b'\xff\xd8'))
  self.step(page,'confirm',['1'],'anna')
  self.hide(['photo-a'])
  self.assertEqual(self.request(self.route+'/1/crop')[0],404)
  self.assertEqual(self.request(self.route)[1]['total'],0)
  self.assertEqual(self.request(self.route+'?view=done')[1]['total'],0)
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})[0],200)
  if HAVE_IMAGES:
   with opened(cache.path) as db:self.assertIsNone(db.execute('SELECT 1 FROM photo_score WHERE photo=?',('photo-a',)).fetchone())
  with sqlite3.connect(self.people.path) as db:
   self.assertEqual(db.execute('SELECT count(*) FROM face WHERE id=1').fetchone()[0],0)
   self.assertEqual(db.execute('SELECT count(*) FROM edge').fetchone()[0],0)
  db.close()
  with self.server.store.connect() as db:
   for table in ('person_choice','person_face_link','person_face'):
    self.assertFalse(db.execute('SELECT * FROM '+table).fetchall())

 def test_deleted_event_and_changed_picture(self):
  self.index();self.login()
  page=self.request(self.route)[1]
  (self.root/'media/a.jpg').write_bytes(b'replaced')
  self.step(page,'confirm',['1'],'anna',409)
  self.assertEqual(self.request(self.route+'/1/crop')[0],404)
  self.assertEqual(self.request('/api/admin/events/event',{'revision':0,'deleted':True})[0],200)
  self.step(page,'confirm',['1'],'anna',409)
  self.assertEqual(self.request(self.route)[1]['counts']['next'],0)
  self.assertEqual(self.request(self.route+'/2/crop')[0],404)


class RotationPagesTests(AdminBase):
 route='/api/admin/turns'
 def extra_events(self,photos):
  photos.extend(dict(photos[0],id=f'sample-{n}') for n in range(117))
  return []
 def seed(self):
  admin=self.server.admin
  admin.turns.hints={i:dict(id=i,suggested=1,thumb=p['thumb'],preview=p['preview'],date=p['date'])
                     for i,(_,p,h) in admin.album_index().items() if not h}
  admin.turns.status='done'
 def test_all_pages_and_one_atomic_save(self):
  self.seed()
  self.assertEqual(self.request(self.route+'?offset=24')[0],401)
  self.assertEqual(self.request(self.route,dict(action='save-many',changes=[]))[0],401)
  self.login()
  for opt in ('-1','abc','1&offset=0',''):
   self.assertEqual(self.request(self.route+'?offset='+opt)[0],400)
  keys=[]
  for offset in range(0,120,24):
   page=self.request(self.route+'?offset='+str(offset))[1]
   self.assertEqual((page['offset'],page['remaining'],len(page['suggestions'])),(offset,120,24))
   keys.extend(p['id'] for p in page['suggestions'])
  self.assertEqual(len(set(keys)),120)
  changes=[dict(photo=i,before=0,turn=3) for i in keys]
  self.assertEqual(self.request(self.route,dict(action='save-many',changes=changes)),(200,dict(ok=True,saved=120)))
  again=self.request(self.route+'?offset=96')[1]
  self.assertEqual((again['remaining'],again['changed'],again['offset'],again['suggestions']),(0,120,0,[]))
  with opened(self.server.store.db) as db:
   from hosting.photo_turns import choices
   self.assertEqual(choices(db),dict.fromkeys(keys,3))
 def test_changed_or_hidden_item_rejects_whole_selection_and_last_page_clamps(self):
  self.seed()
  self.login()
  item=dict(photo='photo-a',before=0,turn=2)
  def save(*items):
   return self.request(self.route,dict(action='save-many',changes=items))[0]
  self.assertEqual(save(),400)
  self.assertEqual(save(item,item),400)
  self.assertEqual(save(item,dict(item,photo='photo-b',turn=False)),400)
  self.assertEqual(save(item,dict(item,photo='photo-b',before=1)),409)
  self.hide(['photo-c'])
  self.assertEqual(save(item,dict(item,photo='photo-c')),404)
  self.assertEqual(self.request(self.route)[1]['changed'],0)
  first=self.request(self.route)[1]['suggestions']
  self.assertEqual(save(*(dict(item,photo=p['id']) for p in first)),200)
  last=self.request(self.route+'?offset=96')[1]
  self.assertEqual((last['offset'],last['remaining'],len(last['suggestions'])),(72,95,23))
  self.assertNotIn('photo-c',{p['id'] for p in last['suggestions']})

class AdminAlbumTests(AdminBase):
 def test_named_administrators_replace_the_shared_password(self):
  self.login();self.assertEqual(self.request('/api/admin/accounts')[1],{'me':'','shared':True,'accounts':[]})
  # the first account needs the shared password again, and a decent new password
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':'wrong'})[0],403)
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'short','current':PASSWORD})[0],400)
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'<b>','password':'long enough 1','current':PASSWORD})[0],400)
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':PASSWORD,'password':'long enough 2'})[0],400)
  status,r=self.request('/api/admin/accounts/add',{'name':' Мама ','password':'long enough 1','current':PASSWORD});self.assertEqual(status,200,r);self.assertTrue(r['signedOut'])
  # everyone is signed out, and the shared password no longer opens the page
  self.assertEqual(self.request('/api/admin/hidden')[0],401);self.assertEqual(self.request('/api/admin/session')[1]['accounts'],True)
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 1'})[0],403)
  self.assertEqual(self.request('/api/admin/login',{'name':'мама','password':'long enough 1'})[0],200);self.assertEqual(self.request('/api/admin/session')[1]['name'],'Мама')
  # a second administrator, added by the first
  self.server.admin.failures.clear()  # this test makes more wrong tries than the lockout allows
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 3','current':'long enough 1'})[0],400)
  status,r=self.request('/api/admin/accounts/add',{'name':'Тато','password':'long enough 3','current':'long enough 1'});self.assertEqual(status,200,r);self.assertFalse(r['signedOut']);self.assertEqual([a['name'] for a in r['accounts']],['Мама','Тато'])
  mama=self.cookie;self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],200);papa=self.cookie
  # changing a password signs that administrator's other devices out, not this one and not the other administrator
  self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],200);other=self.cookie;self.cookie=papa
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':'wrong','password':'long enough 4'})[0],403)
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':'long enough 3','password':'long enough 4'})[0],200)
  self.assertEqual(self.request('/api/admin/hidden')[0],200);self.cookie=other;self.assertEqual(self.request('/api/admin/hidden')[0],401);self.cookie=mama;self.assertEqual(self.request('/api/admin/hidden')[0],200)
  self.server.admin.failures.clear()
  self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 4'})[0],200)
  # the log says who acted and holds no password
  self.server.admin.failures.clear()  # this test makes more wrong tries than the lockout allows
  log=self.request('/api/admin/hidden')[1]['log'];self.assertEqual((log[0]['action'],log[0]['admin']),('login','Тато'));self.assertIn(('password-changed','Тато','Тато'),[(l['action'],l['photo'],l['admin']) for l in log]);self.assertNotIn('long enough',json.dumps(log,ensure_ascii=False))
  with self.server.store.connect() as db:self.assertTrue(all(h.startswith('pbkdf2_sha256$') and 'long enough' not in h for (h,) in db.execute('SELECT hash FROM admins')))
  # removing: needs the password, signs the removed administrator out, and the last one stays
  self.server.admin.failures.clear()  # this test makes more wrong tries than the lockout allows
  self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Мама','current':'wrong'})[0],403);self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Ніхто','current':'long enough 4'})[0],404)
  status,r=self.request('/api/admin/accounts/remove',{'name':'Мама','current':'long enough 4'});self.assertEqual(status,200,r);self.assertFalse(r['signedOut'])
  papa=self.cookie;self.cookie=mama;self.assertEqual(self.request('/api/admin/hidden')[0],401);self.cookie=papa
  self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Тато','current':'long enough 4'})[0],400);self.assertEqual(self.request('/api/admin/hidden')[0],200)
 def test_wrong_current_password_counts_towards_the_lockout(self):
  self.login()
  with patch('hosting.shared_edits.time.sleep'):
   for _ in range(5):self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':'wrong'})[0],403)
   self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':PASSWORD})[0],429)
  self.assertEqual(self.request('/api/admin/accounts')[1]['accounts'],[])
 def test_admin_terminal_uses_two_hidden_prompts(self):
  from hosting.shared_edits import administrator_passwords
  with patch('sys.stdin') as stream,patch('getpass.getpass',side_effect=['first','second']) as prompt:
   stream.isatty.return_value=True
   self.assertEqual(administrator_passwords(),('first','second'))
   self.assertEqual(prompt.call_count,2)
   stream.readline.assert_not_called()
 def test_setup_commands_create_and_remove_administrators(self):
  import subprocess,sys
  import os
  def run(*args,text='',language='en'):
   cmd=[sys.executable,'-B','-X','utf8','hosting/shared_edits.py',*args,'--db',str(self.root/'edits.sqlite3')]
   return subprocess.run(cmd,input=text,capture_output=True,encoding='utf-8',cwd=Path(__file__).parent,
                         env=dict(os.environ,LANGUAGE=language),timeout=20)
  missing=run('add-admin','Test',text='incomplete example\n')
  self.assertNotEqual(missing.returncode,0)
  self.assertIn('Reading the password from standard input',missing.stderr)
  self.assertNotIn('incomplete example',missing.stdout+missing.stderr)
  self.assertNotIn('GetPassWarning',missing.stderr)
  self.assertIn('Зчитуємо пароль',run('add-admin','Test',language='uk').stderr)
  self.assertNotEqual(run('add-admin','Бабуся',text='short\nshort\n').returncode,0);self.assertNotEqual(run('add-admin','Бабуся',text='long enough 1\nlong enough 2\n').returncode,0)
  done=run('add-admin','Бабуся',text='long enough 1\nlong enough 1\n');self.assertEqual(done.returncode,0,done.stderr);self.assertNotIn('long enough',done.stdout+done.stderr)
  self.assertEqual(done.stderr.strip(),'Reading the password from standard input. Supply it twice, one line at a time.')
  self.assertEqual(run('list-admins').stdout.strip(),'Бабуся')
  # the running service sees the new administrator at once; the same command sets a new password
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Бабуся','password':'long enough 1'})[0],200)
  self.assertEqual(run('add-admin','бабуся',text='long enough 9\nlong enough 9\n').returncode,0);self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Бабуся','password':'long enough 9'})[0],200)
  # with no administrators left, the shared setup password works again
  self.assertEqual(run('remove-admin','Бабуся').returncode,0);self.assertNotEqual(run('remove-admin','Бабуся').returncode,0);self.cookie='';self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],200)
 def test_birthday_private_optional_and_compatible_with_old_editors(self):
  self.login()
  route='/api/admin/members'
  members=self.request(route)[1]['members']
  first=members[0]
  first['birthday']='2008-02-29'
  self.assertEqual(self.request(route,{'members':members})[0],200)
  for path in ('/api/settings','/api/settings.js','/api/admin/settings','/api/admin/hidden'):
   code,content=self.request(path,raw=True)
   self.assertEqual(code,200)
   self.assertNotIn(b'2008-02-29',content)
   self.assertNotIn(b'birthday',content)
  del first['birthday']
  self.assertEqual(self.request(route,{'members':members})[1]['members'][0]['birthday'],'2008-02-29')
  for invalid in ('2007-02-29','9999','20','2008-02','2008-2-9','invalid',[],False,2008,None):
   first['birthday']=invalid
   self.assertEqual(self.request(route,{'members':members})[0],400)
  self.assertEqual(self.request(route)[1]['members'][0]['birthday'],'2008-02-29')
  first['birthday']=''
  self.assertEqual(self.request(route,{'members':members})[1]['members'][0]['birthday'],'')
  self.assertEqual(self.server.store.birthdays(),{})

 def test_members_can_be_added_and_renamed_but_names_on_photos_stay(self):
  self.assertEqual(self.request('/api/admin/members')[0],401);self.assertEqual(self.request('/api/admin/members',{'members':[]})[0],401)
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']];first=members[0];old_name=first['name'][source]
  self.assertEqual(self.request('/api/admin/members',{'members':members})[1]['changed'],[])
  renamed={**first,'name':{**first['name'],source:'Тато'}};added={'id':'nora','name':{source:'Нора'},'aliases':['Anna S.']}
  status,r=self.request('/api/admin/members',{'members':[renamed,*members[1:],added]});self.assertEqual(status,200,r);self.assertEqual(r['changed'],['added: nora','changed: '+first['id']])
  saved={m['id']:m for m in r['members']};self.assertIn('Тато',saved[first['id']]['aliases']);self.assertIn(old_name,saved[first['id']]['aliases']);self.assertEqual(saved['nora']['aliases'],['Anna S.','Нора'])
  with urllib.request.urlopen(self.url+'/api/settings') as page:live=json.load(page)
  self.assertEqual([m['id'] for m in live['members']][-1],'nora');self.assertEqual(Store(self.root,self.root/'edits.sqlite3').site_settings()['members'][0]['name'][source],'Тато')
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo']),('members','added: nora; changed: '+first['id']));self.assertNotIn('Нора',json.dumps(log,ensure_ascii=False))
  # a member nobody is tagged as can be removed again
  status,r=self.request('/api/admin/members',{'members':[renamed,*members[1:]]});self.assertEqual(status,200,r);self.assertEqual(r['changed'],['removed: nora'])
 def test_relatives_and_friends_can_be_kept_out_of_the_album_but_family_cannot(self):
  # Highlights need many recognised people; the album and the TV only need the close family.
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  friend={'id':'kim','name':{source:'Kim'},'aliases':[],'group':'friends','album':False}
  close={'id':'ola','name':{source:'Ola'},'aliases':[],'group':'family','album':False}
  status,r=self.request('/api/admin/members',{'members':[*members,friend,close]});self.assertEqual(status,200,r)
  saved={m['id']:m for m in r['members']}
  self.assertIs(saved['kim']['album'],False);self.assertNotIn('album',saved['ola'])
  with urllib.request.urlopen(self.url+'/api/settings.js') as page:script=page.read().decode()
  live={m['id']:m for m in json.loads(script.split('=',1)[1].rstrip().rstrip(';'))['members']}
  self.assertIs(live['kim']['album'],False);self.assertNotIn('album',live['ola'])
  # The add-relative flow and older editors send no choice: the stored one stays.
  status,r=self.request('/api/admin/members',{'members':[*members,{k:v for k,v in friend.items() if k!='album'},close]});self.assertEqual(status,200,r)
  self.assertIs({m['id']:m for m in r['members']}['kim']['album'],False)
  # Moved into the family, the person is always shown; back on, the mark is gone.
  status,r=self.request('/api/admin/members',{'members':[*members,dict(friend,group='family'),close]});self.assertEqual(status,200,r)
  self.assertNotIn('album',{m['id']:m for m in r['members']}['kim'])
  status,r=self.request('/api/admin/members',{'members':[*members,dict(friend,album=True),close]});self.assertEqual(status,200,r)
  self.assertNotIn('album',{m['id']:m for m in r['members']}['kim'])
  self.assertEqual(self.request('/api/admin/members',{'members':[*members,dict(friend,album='no')]})[0],400)
 def test_family_counts_confirmed_faces_and_found_photos_not_only_library_names(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  d=self.request('/api/admin/members')[1];counts={m['id']:m['counts'] for m in d['members']}
  self.assertEqual(counts['nora'],{'tagged':0,'confirmed':0,'found':0,'waiting':0})
  import contextlib;admin=self.server.admin;uploads=getattr(admin.store,'uploads',None)
  if uploads:events=uploads.events()
  else:admin.store.catalog();events=admin.store.base_events
  photos=[p['id'] for e in events if not e.get('deleted') for p in e['photos']]
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(91,?,'confirm','nora',1,'user','time','')",(photos[0],))
   db.execute("INSERT INTO person_system VALUES(93,?,'nora','test',1,0)",(photos[1],))
  again=self.request('/api/admin/members')[1];nora=next(m for m in again['members'] if m['id']=='nora')
  # A photo the album found waits for the accuracy check before it is named, and Grandma has no library names at all.
  self.assertEqual(nora['counts'],{'tagged':0,'confirmed':1,'found':0,'waiting':1})
  self.assertEqual(again['revision'],d['revision'])
  # Once her accuracy check passes, the album names that photo: it moves from waiting to found.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("INSERT INTO person_audit VALUES('nora','test',0,20,20,'passed',1)")
  nora=next(m for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora')
  self.assertEqual(nora['counts'],{'tagged':0,'confirmed':1,'found':1,'waiting':0})
  # Grandma is on photos now, so the family page keeps her: the server refuses to drop her.
  status,r=self.request('/api/admin/members',{'members':members,'revision':again['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
 def test_a_person_only_the_album_found_stays_in_the_family(self):
  # No library name and no confirmed face: only names the album found, active, paused or not yet checked.
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  for state,enabled in (('running',1),('passed',0),('passed',1)):
   with self.subTest(state=state,enabled=enabled):
    import contextlib;admin=self.server.admin
    status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
    photo=next(p['id'] for e in (admin.store.uploads.events() if getattr(admin.store,'uploads',None) else (admin.store.catalog(),admin.store.base_events)[1]) if not e.get('deleted') for p in e['photos'])
    with contextlib.closing(admin.store.connect()) as db,db:
     db.execute("INSERT INTO person_system VALUES(97,?,'nora','test',1,0)",(photo,))
     db.execute("INSERT INTO person_audit VALUES('nora','test',0,20,20,?,?)",(state,enabled))
    snap=self.request('/api/admin/members')[1]
    self.assertTrue(next(m for m in snap['members'] if m['id']=='nora')['linked'])
    status,r=self.request('/api/admin/members',{'members':members,'revision':snap['revision']})
    self.assertEqual(status,400,r);self.assertIn('found this person',r['error'])
    status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet'}],'revision':snap['revision']})
    self.assertEqual(status,400,r)
    self.assertIn('nora',[m['id'] for m in self.request('/api/admin/members')[1]['members']])
    with contextlib.closing(admin.store.connect()) as db,db:
     db.execute("DELETE FROM person_system WHERE member='nora'");db.execute("DELETE FROM person_audit WHERE member='nora'")
  # A decision saved after the page loaded still counts: the write lock checks again.
  snap=self.request('/api/admin/members')[1]
  with patch.object(self.server.admin,'validate_members',wraps=self.server.admin.validate_members) as checked:
   def late(*args,**kwargs):
    result=checked._mock_wraps(*args,**kwargs)
    with contextlib.closing(admin.store.connect()) as db,db:db.execute("INSERT INTO person_system VALUES(98,?,'nora','test',1,0)",(photo,))
    return result
   checked.side_effect=late
   status,r=self.request('/api/admin/members',{'members':members,'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('found this person',r['error'])
  self.assertIn('nora',[m['id'] for m in self.request('/api/admin/members')[1]['members']])
 def test_rows_left_for_a_removed_member_do_not_block_other_family_edits(self):
  import contextlib
  self.login();admin=self.server.admin;d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  photo=next(p['id'] for e in (admin.store.uploads.events() if getattr(admin.store,'uploads',None) else (admin.store.catalog(),admin.store.base_events)[1]) if not e.get('deleted') for p in e['photos'])
  # An earlier version removed "ghost" but left found names, an audit and a confirmed face behind.
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_system VALUES(95,?,'ghost','test',1,0)",(photo,))
   db.execute("INSERT INTO person_audit VALUES('ghost','test',0,20,20,'passed',1)")
   db.execute("INSERT INTO person_choice VALUES(96,?,'confirm','ghost',1,'user','time','')",(photo,))
  edited=[dict(m,aliases=[*m['aliases'],'Nickname '+str(i)]) if i==0 else m for i,m in enumerate(members)]
  status,r=self.request('/api/admin/members',{'members':edited,'revision':d['revision']});self.assertEqual(status,200,r)
  status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  # Turning a person with a confirmed face into a pet is still refused, and so is removing her.
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(94,?,'confirm','nora',1,'user','time','')",(photo,))
  snap=self.request('/api/admin/members')[1]
  status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet'}],'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
  status,r=self.request('/api/admin/members',{'members':edited,'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
  self.assertNotIn('pet',[m.get('kind') for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora'])
  # Approved name updates block removing that member and converting them, not other edits.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("DELETE FROM person_choice WHERE face=94")
  with patch.object(type(admin.store),'approved_names',staticmethod(lambda db:{(photo,'nora')})):
   snap=self.request('/api/admin/members')[1]
   status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet','group':'pets'}],'revision':snap['revision']})
   self.assertEqual(status,400,r);self.assertIn('approved name',r['error'])
   status,r=self.request('/api/admin/members',{'members':edited,'revision':snap['revision']})
   self.assertEqual(status,400,r);self.assertIn('approved name',r['error'])
   status,r=self.request('/api/admin/members',{'members':[*[dict(m,aliases=m['aliases'][:1]) if i==0 else m for i,m in enumerate(edited)],{'id':'nora','name':{source:'Grandma'},'aliases':[]}],'revision':snap['revision']})
   self.assertEqual(status,200,r)
 def test_recognition_results_list_people_and_undo_a_not_this_person(self):
  import contextlib
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  admin=self.server.admin;uploads=getattr(admin.store,'uploads',None)
  if uploads:events=uploads.events()
  else:admin.store.catalog();events=admin.store.base_events
  photos=[p['id'] for e in events if not e.get('deleted') for p in e['photos']]
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(91,?,'confirm','nora',1,'user','time','')",(photos[0],))
   db.execute("INSERT INTO person_system VALUES(93,?,'nora','test',1,0)",(photos[1],))
   db.execute("INSERT INTO person_audit VALUES('nora','test',0,120,100,'passed',1)")
  api='/api/admin/recognition/results'
  self.assertEqual(self.request(api+'?kind=cats')[0],400)
  code,res=self.request(api+'?kind=people');self.assertEqual(code,200,res)
  self.assertEqual(set(res),{'revision','scan','members','folds'})
  self.assertEqual(set(res['scan']),{'state','done','total','finished','job'})
  self.assertEqual(set(res['folds']),{'notFamily','later'})
  nora=next(m for m in res['members'] if m['id']=='nora')
  self.assertEqual((nora['name'],nora['confirmed'],nora['found'],nora['waiting']),('Grandma',1,1,0))
  self.assertEqual(self.request(api+'?kind=pets')[1]['folds'].keys(),{'notOurs','later'})
  # Without a finished face pass for the index in use, nothing claims "all photos checked".
  self.assertFalse(res['scan']['finished'] and res['scan']['job']=='')
  # The photo list: newest first, each with its face, date and place, and full-size links for administrators.
  code,page=self.request(api+'/nora?view=confirmed');self.assertEqual(code,200,page)
  self.assertEqual((page['total'],page['photos'][0]['photo'],page['photos'][0]['face']),(1,photos[0],'91'))
  self.assertTrue({'date','place','event','full','crop','datePrecision'}<=set(page['photos'][0]))
  self.assertEqual((page['photos'][0]['canRemove'],page['photos'][0]['fixIn']),(True,None))
  # A hidden photo stays out of Results, before paging, while Family still counts it for its removal guard.
  with patch.object(type(admin),'review_index',lambda self,_o=type(admin).review_index:{k:(e,p,True if k==photos[0] else h) for k,(e,p,h) in _o(self).items()}):
   self.assertEqual(self.request(api+'/nora?view=confirmed')[1]['total'],0)
   self.assertEqual(next(m for m in self.request(api)[1]['members'] if m['id']=='nora')['confirmed'],0)
   self.assertEqual(next(m for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora')['counts']['confirmed'],1)
  pets=self.request(api+'?kind=pets')[1]
  self.assertEqual(set(pets['scan']),{'state','done','total','finished','job'})
  self.assertEqual(pets['folds']['later'],{'photos':0})
  from hosting import pet_review
  admin.pet_scan=pet_review.Backfill(admin)
  with patch.object(pet_review.Backfill,'reader',lambda self:object()),patch.object(pet_review.Backfill,'candidates',lambda self,db:{'a':1,'b':2}):
   for progress,want in (('idle','paused'),('stopped','paused'),('failed','failed'),('updateReader','failed'),('running','running')):
    admin.pet_scan.progress=dict(admin.pet_scan.progress,state=progress)
    self.assertEqual(self.request(api+'?kind=pets')[1]['scan']['state'],want,progress)
  with patch.object(pet_review.Backfill,'reader',lambda self:object()),patch.object(pet_review.Backfill,'candidates',lambda self,db:{}):
   admin.pet_scan.progress=dict(admin.pet_scan.progress,state='done')
   self.assertTrue(self.request(api+'?kind=pets')[1]['scan']['finished'])
  self.assertEqual(self.request(api+'/nora?view=everything')[0],400)
  self.assertEqual(self.request(api+'/nora?view=found&limit=7')[0],400)
  self.assertEqual(self.request(api+'/nobody')[0],404)
  # A library name is fixed in the library, not here.
  self.assertEqual(self.request(api+'/nora/not',dict(view='tagged',photo=photos[0],face='91',revision=res['revision']))[0],400)
  # "Not Grandma" on a confirmed face: stale revision refused, then removed, learned and exactly undone.
  with contextlib.closing(admin.store.connect()) as db:before=db.execute('SELECT * FROM person_choice WHERE face=91').fetchall()
  self.assertEqual(self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision='old'))[0],409)
  code,done=self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision=res['revision']));self.assertEqual(code,200,done)
  self.assertEqual(done['removed'],1)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT action,prior FROM person_choice WHERE face=91').fetchone(),('later','confirm'))
   self.assertTrue(db.execute("SELECT 1 FROM person_exclusion WHERE face=91 AND member='nora'").fetchone())
  self.assertEqual(next(m for m in self.request(api)[1]['members'] if m['id']=='nora')['confirmed'],0)
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],200)
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT * FROM person_choice WHERE face=91').fetchall(),before)
   self.assertFalse(db.execute("SELECT 1 FROM person_exclusion WHERE face=91").fetchone())
  # "Not Grandma" on a name the album found pauses her automatic names; undo restores the check as it was.
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='found',photo=photos[1],face='93',revision=res['revision']));self.assertEqual(code,200,done)
  self.assertTrue(done['paused'])
  with contextlib.closing(admin.store.connect()) as db:
   self.assertFalse(db.execute('SELECT 1 FROM person_system WHERE face=93').fetchone())
   self.assertEqual(db.execute("SELECT state,enabled FROM person_audit WHERE member='nora'").fetchone(),('paused',0))
  # Undo restores, it never merges: a later change to the same decisions refuses it.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("UPDATE person_audit SET state='running' WHERE member='nora'")
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("UPDATE person_audit SET state='paused' WHERE member='nora'")
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],200)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT face,photo,member,rule,control FROM person_system WHERE face=93').fetchone(),(93,photos[1],'nora','test',0))
   self.assertEqual(db.execute("SELECT state,enabled FROM person_audit WHERE member='nora'").fetchone(),('passed',1))
   self.assertFalse(db.execute('SELECT 1 FROM person_rejected WHERE face=93').fetchone())
  # Undo keeps only what the correction changed, and is dropped when the name could come back another way.
  from hosting import forget,recognition_results as rr
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='found',photo=photos[1],face='93',revision=res['revision']));self.assertEqual(code,200,done)
  with contextlib.closing(admin.store.connect()) as db:
   saved=json.loads(db.execute('SELECT after FROM recognition_undo WHERE batch=?',(done['batch'],)).fetchone()[0])
   self.assertEqual(saved['system'],[]);self.assertIsNone(saved['systemRow'])
  with contextlib.closing(admin.store.connect()) as db,db:admin.people.erase_many(db,[photos[1]])
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision=res['revision']));self.assertEqual(code,200,done)
  with contextlib.closing(admin.store.connect()) as db,db:rr.forget_undo(db,member='nora')
  with contextlib.closing(admin.store.connect()) as db:self.assertFalse(db.execute('SELECT 1 FROM recognition_undo').fetchone())
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  self.assertIn('recognition_results.forget_undo(db,member=member)',Path(forget.__file__).read_text(encoding='utf-8'))
 def test_family_correction_keeps_tags_and_can_be_reversed_only_at_reviewed_revision(self):
  self.login()
  route='/api/admin/members'
  def save(snapshot,members):
   return self.request(route,{'revision':snapshot['revision'],'members':members})
  with patch.object(self.server.admin,'name_use',return_value={}) as counts:
   initial=self.request(route)[1]
   a,b,*others=initial['members']
   counts.return_value={a['aliases'][0].lower():2,b['aliases'][0].lower():4}
   before=self.request(route)[1]
   combined=[{**b,'aliases':b['aliases']+a['aliases']},*others]
   self.assertEqual(save(initial,combined)[0],409)
   status,after=save(before,combined)
   self.assertEqual(status,200,after)
   self.assertEqual(sum(after['members'][0]['use'].values()),6)
   self.assertEqual(save(before,before['members'])[0],409)
   status,restored=save(after,before['members'])
   self.assertEqual(status,200,restored)
   self.assertEqual(restored['members'],before['members'])
 def test_name_that_photos_carry_cannot_be_dropped(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  n,who=next((n,m) for n,m in enumerate(members) if any(a!=m['name'][source] for a in m['aliases']));alias=next(a for a in who['aliases'] if a!=who['name'][source]);rest=members[:n]+members[n+1:]
  with patch.object(self.server.admin,'name_use',return_value={alias.lower():3}):
   self.assertEqual(self.request('/api/admin/members')[1]['members'][n]['use'][alias],3)
   without_alias={**who,'aliases':[a for a in who['aliases'] if a!=alias]}
   for attempt in (rest,[without_alias,*rest]):
    status,r=self.request('/api/admin/members',{'members':attempt});self.assertEqual(status,400,r);self.assertIn('3 photos',r['error'])
   # giving the name to another member keeps those photos matched, so that is allowed
   other={**rest[0],'aliases':rest[0]['aliases']+[alias]};status,r=self.request('/api/admin/members',{'members':[without_alias,other,*rest[1:]]});self.assertEqual(status,200,r)
 def test_members_refuse_bad_values(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']];a,b=members[0],members[1]
  for bad in ([],'x',[{**a,'id':'Nora'},*members[1:]],[a,a],[{**a,'name':{source:''}},*members[1:]],[{**a,'name':{'xx':'A',source:'A'}},*members[1:]],[{**a,'aliases':a['aliases']+[b['aliases'][0].upper()]},*members[1:]],[{**a,'aliases':['<b>']},*members[1:]],[{**a,'name':{source:'A,B'}},*members[1:]]):
   status,r=self.request('/api/admin/members',{'members':bad});self.assertEqual(status,400,(bad,r))
  self.assertEqual([m['id'] for m in self.request('/api/admin/members')[1]['members']],[m['id'] for m in members])
 def test_settings_need_sign_in_and_changes_reach_pages(self):
  self.assertEqual(self.request('/api/admin/settings')[0],401);self.assertEqual(self.request('/api/admin/settings',{'festive':False})[0],401)
  self.login();status,d=self.request('/api/admin/settings');self.assertEqual(status,200);source=d['site']['sourceLanguage'];self.assertEqual(d['site'],{**d['site'],**d['base']})
  title={**d['site']['title'],source:'  Дім   біля моря '};status,r=self.request('/api/admin/settings',{'title':title,'festive':not d['site']['festive'],'caption':d['site']['caption']})
  self.assertEqual(status,200,r);self.assertEqual(r['changed'],['title','festive']);self.assertEqual(r['site']['title'][source],'Дім біля моря')
  # Every page picks the change up from the settings script, and it survives a restart of the service.
  with urllib.request.urlopen(self.url+'/api/settings.js') as page:live=json.loads(page.read().decode()[len('window.AlbumSettings='):-2])
  self.assertEqual(live['site']['title'][source],'Дім біля моря');self.assertEqual(live['site']['festive'],not d['site']['festive'])
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').site_settings()['site']['title'][source],'Дім біля моря')
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo']),('settings','title, festive'));self.assertNotIn('Дім',json.dumps(log,ensure_ascii=False))
  self.assertEqual(self.request('/api/admin/settings',{'title':title})[1]['changed'],[])
  status,r=self.request('/api/admin/settings/reset',{});self.assertEqual(status,200);self.assertEqual(r['site'],{**r['site'],**d['base']})
 def test_design_choice_and_legacy_settings(self):
  self.assertEqual(self.request('/api/admin/settings',{'design':'dark'})[0],401)
  self.login()
  route='/api/admin/settings'
  base=self.request(route)[1]['base']
  self.assertEqual(base['design'],'christmas' if base['festive'] else 'light')
  store=Store(self.root,self.root/'edits.sqlite3')
  for festive in (True,False):
   store.set_setting('site.festive',festive)
   self.assertEqual(self.request(route)[1]['site']['design'],'christmas' if festive else 'light')
  for name in ('dark','christmas','light','dark'):
   status,res=self.request(route,{'design':name})
   self.assertEqual(status,200,res)
   self.assertEqual(res['changed'],['design'])
   self.assertEqual(self.request('/api/settings')[1]['site']['design'],name)
   self.assertEqual(store.site_settings()['site']['festive'],name=='christmas')
   with sqlite3.connect(store.db) as db:
    self.assertEqual(json.loads(db.execute("SELECT value FROM settings WHERE key='site.festive'").fetchone()[0]),name=='christmas')
  # A page with just the old checkbox can still change a saved design.
  self.assertEqual(self.request(route,{'festive':True})[1]['site']['design'],'christmas')
  self.assertEqual(self.request(route,{'festive':False})[1]['site']['design'],'light')
  self.assertEqual(self.request(route,{'design':'dark','festive':True})[1]['site']['design'],'dark')
  store.set_setting('site.festive',True)  # a later edit on the previous service version
  self.assertEqual(store.site_settings()['site']['design'],'christmas')
  for unknown in ('other',None,[]):
   self.assertEqual(self.request(route,{'design':unknown})[1]['site']['design'],'light')
  store.set_setting('site.design','other')
  self.assertEqual(store.site_settings()['site']['design'],'light')
  self.assertEqual(self.request(route+'/reset',{})[1]['site']['design'],base['design'])
 def test_settings_refuse_bad_values(self):
  self.login();d=self.request('/api/admin/settings')[1]['site'];source=d['sourceLanguage']
  for bad in ({'title':{source:''}},{'title':{source:'x'*61}},{'caption':{source:'<b>album</b>'}},{'title':{'xx':'Name',source:'Name'}},{'title':'Name'},{'uploadNote':{source:'a\u0000b'}},{'festive':'yes'}):
   status,r=self.request('/api/admin/settings',bad);self.assertEqual(status,400,(bad,r))
  self.assertEqual(self.request('/api/admin/settings')[1]['site'],d)
  # The note may be cleared; name and caption may drop a translation but not the main language.
  status,r=self.request('/api/admin/settings',{'uploadNote':{},'caption':{source:d['caption'][source]}});self.assertEqual(status,200,r);self.assertEqual(r['site']['uploadNote'],{});self.assertEqual(list(r['site']['caption']),[source])
 def test_restore_and_delete_several_photos_at_once(self):
  self.hide(['photo-a','photo-b','photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a']})[0],401)
  self.login()
  for bad in (None,[],['photo-a','photo-a'],['../x'],[1]):self.assertEqual(self.request('/api/admin/restore-many',{'photos':bad})[0],400,bad)
  status,d=self.request('/api/admin/restore-many',{'photos':['photo-a','photo-b','photo-z']});self.assertEqual((status,d['restored'],d['skipped']),(200,2,1))
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a','photo-b']})[0],404)
  self.hide(['photo-c','photo-a','photo-b'],2)
  # Deleting needs the count as confirmation.
  self.assertEqual(self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b']})[0],400)
  self.assertEqual(self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b'],'confirm':3})[0],400)
  status,d=self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b'],'confirm':2});self.assertEqual((status,d['deleted']),(200,2),d)
  listed=[p['id'] for y in self.request('/api/admin/hidden')[1]['years'] for e in y['events'] for p in e['photos']];self.assertEqual(listed,['photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a']})[0],404)
  log=self.request('/api/admin/hidden')[1]['log'];self.assertEqual([l['action'] for l in log[:4]],['delete','delete','restore','restore'])
 def test_removed_event_is_restored_only_by_admin(self):
  self.hide(['photo-a'])
  status,d=self.request('/api/admin/events/event',{'deleted':True,'revision':1});self.assertEqual(status,200,d)
  # The public page can remove an event but cannot bring it back.
  status,d=self.request('/api/admin/events/event',{'deleted':False,'revision':2});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],401)
  self.login();listed=self.request('/api/admin/hidden')[1]['removedEvents']
  self.assertEqual([(e['id'],e['title'],e['photos']) for e in listed],[('event','Summer',3)])
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event'})[0],400)
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'other','confirm':'other'})[0],404)
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],200)
  saved=Store(self.root,self.root/'edits.sqlite3').all()['event'];self.assertFalse(saved['deleted']);self.assertEqual(saved['hiddenPhotos'],['photo-a'])
  d=self.request('/api/admin/hidden')[1];self.assertEqual(d['removedEvents'],[]);self.assertEqual((d['log'][0]['action'],d['log'][0]['event']),('restore-removed-event','event'))
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],404)
 def test_password_hash_roundtrip(self):
  h=hash_password('secret-pass',rounds=100000);self.assertTrue(check_password('secret-pass',h));self.assertFalse(check_password('other',h));self.assertNotIn('secret-pass',h);self.assertFalse(check_password('x','garbage'))
 def test_not_configured(self):
  self.password_file.unlink()
  self.assertEqual(self.request('/api/admin/session'),(200,{'configured':False,'authenticated':False,'accounts':False,'name':''}))
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],503)
 def test_requires_login_and_rejects_wrong_password_with_lockout(self):
  self.hide(['photo-a'])
  self.assertEqual(self.request('/api/admin/hidden')[0],401);self.assertEqual(self.request('/api/admin/media/photo-a/thumb')[0],401)
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],401)
  with patch('hosting.shared_edits.time.sleep'):
   for _ in range(5):self.assertEqual(self.request('/api/admin/login',{'password':'wrong'})[0],403)
   self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],429)
  self.assertEqual(self.cookie,'')
 def test_forged_cookie_and_foreign_client_rejected(self):
  self.cookie='album_admin=forged';self.assertEqual(self.request('/api/admin/hidden')[0],401)
  self.cookie='';self.login()
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Real-IP':'8.8.8.8'})[0],403)
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Forwarded-For':'192.168.0.20, 8.8.4.4'})[0],403)
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Real-IP':'192.168.0.20'})[0],200)
  self.assertEqual(self.request('/api/admin/hidden',headers={'Origin':'http://evil.example'})[0],403)
 def test_listing_grouped_and_logout(self):
  self.hide(['photo-a','photo-c']);self.login()
  status,d=self.request('/api/admin/hidden');self.assertEqual(status,200);self.assertEqual(d['total'],2)
  self.assertEqual(d['years'][0]['year'],'2020');ev=d['years'][0]['events'][0];self.assertEqual((ev['id'],ev['title']),('event','Summer'))
  self.assertEqual([p['id'] for p in ev['photos']],['photo-a','photo-c']);self.assertEqual(ev['photos'][0]['kind'],'album')
  # Each hidden photo says why, from its active holds; one hidden without a hold (before holds existed) says nothing rather than guess.
  self.assertEqual([p['reasons'] for p in ev['photos']],[['manual'],['manual']])
  with sqlite3.connect(self.root/'edits.sqlite3') as db:
   Store.hold(db,{'photo-a'},'documents','filter-documents')
   db.execute("DELETE FROM photo_hold WHERE photo='photo-c'")
  ev=self.request('/api/admin/hidden')[1]['years'][0]['events'][0]
  self.assertEqual([p['reasons'] for p in ev['photos']],[['documents','manual'],[]])
  self.assertEqual(ev['photos'][1]['holds'],[])
  self.assertIn(('documents','filter-documents'),[(h['reason'],h['source']) for h in ev['photos'][0]['holds']])
  self.assertTrue(all(h['at'] for h in ev['photos'][0]['holds']))
  status,body=self.request('/api/admin/media/photo-a/thumb',raw=True);self.assertEqual((status,body),(200,(self.root/'media/a.jpg').read_bytes()))
  # Review pages (Pets, training rounds) open visible photos full size too, so the admin route serves them as well.
  status,body=self.request('/api/admin/media/photo-b/full',raw=True);self.assertEqual(status,200);self.assertEqual(body,(self.root/'media/b.jpg').read_bytes())
  self.assertEqual(self.request('/api/admin/media/photo-x/full')[0],404)
  self.assertEqual(self.request('/api/admin/media/..%2Fedits/thumb')[0],404)
  self.assertEqual([e['action'] for e in d['log']],['login'])
  self.request('/api/admin/logout',{});self.assertEqual(self.request('/api/admin/hidden')[0],401)
 def test_public_cannot_unhide_admin_restores_one_photo(self):
  self.hide(['photo-a','photo-c'])
  status,d=self.request('/api/admin/events/event',{'hiddenPhotos':['photo-c'],'revision':1});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.hide(['photo-a','photo-c','photo-b'],1)
  self.login();self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],200)
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c','photo-b'])
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],404)
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo'],log['event'],log['kind']),('restore','photo-a','event','album'))
 def test_restore_all_photos_of_an_event(self):
  self.hide(['photo-a','photo-b','photo-c']);self.login()
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-c','confirm':'photo-c'})[0],200)
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'event'})[0],400)
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'other','confirm':'other'})[0],404)
  status,d=self.request('/api/admin/restore-event',{'event':'event','confirm':'event'});self.assertEqual((status,d['restored']),(200,2))
  # The photo hidden for good stays hidden; the other two are public again.
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c'])
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],0)
  self.assertEqual(sorted(l['photo'] for l in listing['log'] if l['action']=='restore'),['photo-a','photo-b'])
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'event','confirm':'event'})[0],404)
 def test_restore_event_requires_login(self):
  self.hide(['photo-a']);self.assertEqual(self.request('/api/admin/restore-event',{'event':'event','confirm':'event'})[0],401)
 def test_delete_album_photo_needs_confirmation_and_only_keeps_it_hidden(self):
  self.hide(['photo-a','photo-b']);self.login()
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a'})[0],400)
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-b'})[0],400)
  status,d=self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'});self.assertEqual(status,200);self.assertTrue(d['filesKept'])
  self.assertTrue((self.root/'media/a.jpg').exists())
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-a','photo-b'])
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],1);self.assertEqual(listing['albumDeletionsPending'],1)
  self.assertEqual(self.request('/api/admin/album-deletions')[1],{'photos':['photo-a']})
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],404)
  self.assertEqual(self.request('/api/admin/media/photo-a/thumb')[0],404)
  # A public editor may still drop the purged id from its list; the photo stays hidden anyway.
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-b'],'revision':1})[0],200)
  self.assertEqual(sorted(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos']),['photo-a','photo-b'])
 def test_saves_survive_rebuild_that_excluded_a_hidden_photo(self):
  self.hide(['photo-a','photo-b'])
  year=json.loads((self.root/'assets/year.json').read_text(encoding='utf-8'));year['events'][0]['photos']=year['events'][0]['photos'][1:]
  (self.root/'assets/year2.json').write_text(json.dumps(year),encoding='utf-8');(self.root/'assets/index2.json').write_text(json.dumps({'years':[{'year':'2020','url':'/assets/year2.json'}]}),encoding='utf-8');(self.root/'index.html').write_text('<html data-album-url="/assets/index2.json">',encoding='utf-8')
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-a','photo-b','photo-c'],'revision':1})[0],200)
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-a','photo-b','photo-c','unknown'],'revision':2})[0],400)
@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
def checked(store,batch):
 """The service's own worker runs beside the test and may take a file before the test's process_one():
 wait until the album is indexed and every file of the batch has been checked, so publish() cannot race it."""
 import time
 for _ in range(400):
  with store.connect() as con:busy=con.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",(batch,)).fetchone()
  if store.index_ready and not busy:return
  time.sleep(.05)
 raise AssertionError('upload check did not finish in 20 s')

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class AlbumExposureTests(AdminBase):
 uploads=True
 route='/api/admin/privacy-scan'
 start=dict(action='start',confirmed=True,threshold=.35)
 def visible(self):
  return {p['id'] for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
 def proposals(self):
  return self.request('/api/admin/review')[1]['kinds']['sensitive']['items']
 def wait(self):
  for _ in range(250):
   state=self.request(self.route)[1]
   if state['state'] not in ('running','stopping'):return state
   time.sleep(.02)
  self.fail('Check never stopped')
 def reader(self,fn):
  from types import SimpleNamespace
  return patch.object(self.server.uploads,'screening',SimpleNamespace(exchange=fn))
 def scores(self,score):
  from hosting import screening
  # Every other signal is maximal except the private scene, which holds on its own from .40.
  return dict(dict.fromkeys(screening.FIELDS,1),context=0,**dict.fromkeys(screening.ZONES,score))
 def test_only_admin_can_start_with_consent_and_real_threshold(self):
  for payload in (None,self.start,dict(action='stop')):
   self.assertEqual(self.request(self.route,payload)[0],401)
  self.login()
  self.assertFalse(self.request(self.route)[1]['available'])
  self.assertEqual(self.request(self.route,self.start)[0],400)
  with self.reader(lambda _:self.scores(1)):
   for body in [dict(self.start,confirmed=1)]+[dict(self.start,threshold=v) for v in (None,True,0,'0.5',-1,1.1)]:
    self.assertEqual(self.request(self.route,body)[0],400)
   self.assertEqual(self.request(self.route)[1]['state'],'idle')
 def test_fresh_results_reopen_kept_and_cannot_be_cleared_by_an_old_tab(self):
  self.login()
  self.hide(['photo-c'])
  read=[]
  def score(path):
   read.append(path.name)
   return self.scores(.35 if path.name=='a.jpg' else .349)
  with self.reader(score):
   self.assertEqual(self.request(self.route,dict(self.start,threshold=.6))[0],200)
   self.assertEqual(self.wait()['hidden'],0)
   self.assertEqual(self.proposals(),[])
   for n in range(2):
    self.assertEqual(self.request(self.route,self.start)[0],200)
    state=self.wait()
    self.assertEqual((state['state'],state['total'],state['checked'],state['hidden'],state['errors']),('done',2,2,1,0))
    self.assertNotIn('photo-',json.dumps(state))
    self.assertEqual(self.visible(),{'photo-b'})
    item,=self.proposals()
    self.assertEqual((item['photo'],item['hidden'],item['score']),('photo-a',True,None))
    self.assertEqual(self.request(item['preview'],raw=True)[0],200)
    body=dict(kind='sensitive',photos=['photo-a'],action='keep')
    if n:body['scans']=prior
    self.assertEqual(self.request('/api/admin/review/decide',body)[0],409)
    self.assertEqual(self.visible(),{'photo-b'})
    prior={'photo-a':item['scan']}
    if n:body['action']='hide'
    self.assertEqual(self.request('/api/admin/review/decide',dict(body,scans=prior))[0],200)
    self.assertEqual(self.visible(),{'photo-b'} if n else {'photo-a','photo-b'})
   self.assertEqual(sorted(read),['a.jpg']*3+['b.jpg']*3)
   self.assertEqual(self.proposals(),[])
 def test_failed_checks_are_not_clear_and_independent_holds_survive(self):
  self.login()
  def score(path):
   return {'a.jpg':self.scores(.8),'b.jpg':'unavailable','c.jpg':self.scores(True)}[path.name]
  with self.reader(score):
   self.assertEqual(self.request(self.route,self.start)[0],200)
   state=self.wait()
  self.assertEqual((state['checked'],state['hidden'],state['errors']),(1,1,2))
  item,=self.proposals()
  self.server.store.review_add([dict(kind='document',photo='photo-a',score=.5)],'test')
  decide='/api/admin/review/decide'
  self.assertEqual(self.request(decide,dict(kind='document',photos=['photo-a'],action='hide'))[0],200)
  result=self.request(decide,dict(kind='sensitive',photos=['photo-a'],action='keep',scans={'photo-a':item['scan']}))
  self.assertEqual(result[1]['stillHidden'],1)
  self.assertNotIn('photo-a',self.visible())
 def test_stop_and_concurrent_hide_do_not_overwrite_or_lock_writers(self):
  self.login()
  entered=threading.Event()
  ready=threading.Event()
  def score(path):
   entered.set()
   ready.wait(8)
   return self.scores(.99)
  with self.reader(score):
   try:
    self.assertEqual(self.request(self.route,self.start)[0],200)
    self.assertTrue(entered.wait(4))
    self.assertEqual(self.request(self.route,self.start)[0],409)
    self.hide(['photo-a','photo-b','photo-c'])
    self.assertEqual(self.request(self.route,dict(action='stop'))[0],200)
   finally:ready.set()
   state=self.wait()
  self.assertEqual((state['state'],state['skipped'],state['hidden']),('stopped',1,0))
  self.assertEqual(self.visible(),set())
  self.assertEqual(self.proposals(),[])
 def test_background_index_writes_do_not_lose_holds_or_reload_the_album(self):
  from hosting import privacy_scan
  self.login()
  admin=self.server.admin
  refresh=privacy_scan.Visible.refresh
  reads=[]
  def concurrent(instance):
   refresh(instance)
   # Imitate a background writer after every snapshot read.
   admin.log('test-write')
   reads.append(True)
  with patch.object(privacy_scan.Visible,'refresh',concurrent), self.reader(lambda _:self.scores(.8)):
   self.assertEqual(self.request(self.route,self.start)[0],200)
   state=self.wait()
  self.assertEqual((state['checked'],state['hidden'],state['errors']),(3,3,0))
  self.assertEqual(len(reads),1)
  self.assertFalse(self.visible())
 def test_every_match_remains_hidden_even_in_one_event(self):
  self.login()
  with self.reader(lambda p:self.scores(.4)):
   self.assertEqual(self.request(self.route,self.start)[0],200)
   self.assertEqual(self.wait()['hidden'],3)
   self.assertEqual(self.visible(),set())
   self.assertEqual(self.request(self.route,self.start)[0],200)
   self.assertEqual(self.wait()['total'],0)
   self.assertEqual(len(self.proposals()),3)
  self.server.admin.restore('photo-a')
  self.assertEqual(self.visible(),{'photo-a'})
  self.assertEqual(len(self.proposals()),2)

class ReviewListTests(AdminBase):
 """"Needs review": checks propose, an administrator decides, and nothing is hidden before that."""
 uploads=True
 def visible(self):return {p['id'] for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
 def propose(self,*items,source='test'):return self.server.store.review_add([{'kind':k,'photo':p,'score':s} for k,p,s in items],source)
 def test_proposals_hide_nothing_and_need_sign_in(self):
  self.assertEqual(self.propose(('document','photo-a',.9),('document','photo-b',.6),('sensitive','photo-b',.7),('document','photo-zzz',.99)),{'added':4,'known':0})
  self.assertEqual(self.visible(),{'photo-a','photo-b','photo-c'})
  self.assertEqual(self.request('/api/admin/review')[0],401);self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-a'],'action':'hide'})[0],401)
  self.login();r=self.request('/api/admin/review')[1]['kinds']
  # strongest first; the photo that is in no event is dropped and closed
  self.assertEqual([(p['photo'],p['score'],p['hidden'],p['eventTitle']) for p in r['document']['items']],[('photo-a',.9,False,'Summer'),('photo-b',.6,False,'Summer')]);self.assertEqual(r['document']['total'],2)
  self.assertEqual([p['photo'] for p in r['sensitive']['items']],['photo-b']);self.assertEqual(r['document']['items'][0]['thumb'],'/media/a.jpg')
  with self.server.store.connect() as db:self.assertEqual(db.execute("SELECT state FROM review_items WHERE photo='photo-zzz'").fetchone()[0],'gone')
  # the same proposal again is not queued twice, whatever its score
  self.assertEqual(self.propose(('document','photo-a',.2)),{'added':0,'known':1})
 def test_hide_and_keep_decisions(self):
  self.propose(('document','photo-a',.9),('document','photo-b',.6),('sensitive','photo-b',.7));self.login()
  status,r=self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-a','photo-c'],'action':'hide'});self.assertEqual((status,r['decided'],r['changed'],r['skipped']),(200,1,1,1),r)
  self.assertEqual(self.visible(),{'photo-b','photo-c'})
  # it is now an ordinary hidden photo: listed, shown only to the administrator, and it can be returned
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],1);self.assertEqual(listing['log'][0]['action'],'review-hide');self.assertEqual(listing['log'][0]['kind'],'document')
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],200);self.assertEqual(self.visible(),{'photo-a','photo-b','photo-c'})
  # decided once, never proposed again
  self.assertEqual([p['photo'] for p in self.request('/api/admin/review')[1]['kinds']['document']['items']],['photo-b']);self.assertEqual(self.propose(('document','photo-a',.95)),{'added':0,'known':1})
  self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-a'],'action':'hide'})[0],404)
  # keeping a photo leaves it in the album and closes only that kind of proposal
  self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-b'],'action':'keep'})[1]['changed'],0);self.assertIn('photo-b',self.visible())
  r=self.request('/api/admin/review')[1]['kinds'];self.assertEqual(r['document']['total'],0);self.assertEqual(r['sensitive']['total'],1)
 def test_archive_fingerprints_wait_only_when_committing(self):
  from concurrent.futures import ThreadPoolExecutor
  from contextlib import closing
  from hosting import uploads
  u=self.server.uploads
  checked(u,'none')
  with closing(u.connect()) as db,db:db.execute('DELETE FROM photo_fingerprints')
  guard=self.server.admin.import_review_lock
  self.assertIs(u.processing_commit,guard)
  reached=threading.Event()
  rebuilding=None
  class Probe:
   def __enter__(self):
    # A background queue poll takes this guard too. Only the indexer's
    # acquisition tells us it has finished reading the first picture.
    if threading.current_thread() is rebuilding:reached.set()
    guard.acquire()
   def __exit__(self,*args):guard.release()
  def rebuild():
   nonlocal rebuilding
   rebuilding=threading.current_thread()
   try:u.rebuild_index()
   finally:reached.set()
  with ThreadPoolExecutor(1) as pool,patch.object(u,'processing_commit',Probe()),patch.object(uploads,'fingerprint',wraps=uploads.fingerprint) as read:
   with guard:
    future=pool.submit(rebuild)
    self.assertTrue(reached.wait(5))
    self.assertEqual(read.call_count,1)
    with closing(u.connect()) as db:self.assertEqual(db.execute('SELECT count(*) FROM photo_fingerprints').fetchone()[0],0)
   future.result(timeout=5)
   self.assertEqual(read.call_count,3)
 def test_unrelated_score_writes_during_a_decision(self):
  self.login()
  self.propose(('sensitive','photo-b',.8))
  events=self.server.store.events
  pending=[1,2]
  def scan():
   result=events()
   if pending:
    with opened(self.server.store.db) as db:
     db.execute("INSERT OR REPLACE INTO photo_quality VALUES('photo-c',?)",(pending.pop()/4,))
   return result
  with patch.object(self.server.store,'events',side_effect=scan):
   status,result=self.request('/api/admin/review/decide',dict(kind='sensitive',photos=['photo-b'],action='hide'))
  self.assertEqual(status,200,result)
  self.assertNotIn('photo-b',self.visible())
  self.assertEqual(result['changed'],1)
 def test_independent_hides_in_both_orders(self):
  self.login()
  for photo,first,other in [('photo-a','document','sensitive'),('photo-b','sensitive','document')]:
   self.propose((first,photo,.9),(other,photo,.8))
   def decide(kind,action):
    status,r=self.request('/api/admin/review/decide',dict(kind=kind,photos=[photo],action=action))
    self.assertEqual(status,200,r)
    return r
   self.assertEqual(decide(first,'hide')['changed'],1)
   reply=decide(other,'keep')
   self.assertNotIn(photo,self.visible())
   self.assertEqual((reply['changed'],reply['stillHidden']),(0,1))
 def test_keep_releases_its_own_hold_only_after_reopening(self):
  from hosting.shared_edits import Store
  store=self.server.store
  with store.connect() as db:
   store.hold(db,{'photo-a','photo-b'},'documents','run')
   store.hold(db,{'photo-b'},'nudity','run')
  self.assertEqual(self.visible(),{'photo-c'})
  Store(store.webroot,store.db)
  self.propose(('document','photo-a',.9),('document','photo-b',.8))
  self.login()
  response=self.request('/api/admin/review/decide',dict(kind='document',photos=['photo-a','photo-b'],action='keep'))[1]
  self.assertEqual((response['changed'],response['stillHidden']),(1,1))
  self.assertEqual(self.visible(),{'photo-a','photo-c'})
  self.assertEqual(self.request('/api/admin/restore',dict(photo='photo-b'))[0],200)
  self.assertIn('photo-b',self.visible())
 def test_keep_does_not_override_an_earlier_manual_hide(self):
  self.hide(['photo-c']);self.propose(('document','photo-c',.8));self.login()
  item=self.request('/api/admin/review')[1]['kinds']['document']['items'][0];self.assertTrue(item['hidden']);self.assertEqual(item['thumb'],'/api/admin/media/photo-c/thumb')
  self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-c'],'action':'hide'})[1]['changed'],0);self.assertNotIn('photo-c',self.visible())
  self.propose(('sensitive','photo-c',.8));self.assertEqual(self.request('/api/admin/review/decide',{'kind':'sensitive','photos':['photo-c'],'action':'keep'})[1]['changed'],0);self.assertNotIn('photo-c',self.visible())
  with self.server.store.connect() as db:
   self.assertEqual(set(db.execute("SELECT reason FROM photo_hold WHERE photo='photo-c' AND released IS NULL")),{('manual',),('documents',)})
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-c'})[0],200)
  self.assertIn('photo-c',self.visible())
 def test_a_photo_deleted_for_good_is_never_offered_or_returned(self):
  self.hide(['photo-b']);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-b','confirm':'photo-b'})[0],200)
  self.assertEqual(self.propose(('document','photo-b',.9))['added'],0)
  with self.server.store.connect() as db:
   self.server.store.hold(db,{'photo-b'},'documents','late')
   self.assertNotIn('photo-b',self.server.store.active_holds(db))
  self.assertEqual(self.request('/api/admin/review')[1]['kinds']['document']['total'],0)
  self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':['photo-b'],'action':'keep'})[0],404);self.assertNotIn('photo-b',self.visible())
 def test_bad_proposals_and_decisions_are_refused(self):
  for bad in ([],[{'kind':'series','photo':'photo-a','score':.5}],[{'kind':'document','photo':'../x','score':.5}],[{'kind':'document','photo':'photo-a','score':2}],[{'kind':'document','photo':'photo-a','score':.5,'note':'text'}]):
   with self.assertRaises(ValueError):self.server.store.review_add(bad,'test')
  with self.assertRaises(ValueError):self.server.store.review_add([{'kind':'document','photo':'photo-a','score':.5}],'Bad Source')
  self.propose(('document','photo-a',.9));self.login()
  for body in ({'kind':'series','photos':['photo-a'],'action':'hide'},{'kind':'document','photos':['photo-a'],'action':'delete'},{'kind':'document','photos':[],'action':'hide'},{'kind':'document','photos':['photo-a','photo-a'],'action':'hide'}):
   self.assertEqual(self.request('/api/admin/review/decide',body)[0],400,body)
  self.assertEqual(self.visible(),{'photo-a','photo-b','photo-c'})
 def test_long_selections_fit_in_one_request(self):
  # 1,500 uploaded-photo IDs is about 65 KB; the photo-list routes used to refuse anything over 4 KB
  self.login();ids=[f'upload-{n:032x}' for n in range(1500)]
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':ids})[0],404);self.assertEqual(self.request('/api/admin/review/decide',{'kind':'document','photos':ids,'action':'hide'})[0],404)
 def test_queue_command_adds_proposals(self):
  import subprocess,sys
  listing=self.root/'list.jsonl';listing.write_text('{"kind":"document","photo":"photo-a","score":0.75}\n\n{"kind":"sensitive","photo":"photo-b","score":0.5}\n',encoding='utf-8')
  run=lambda *a:subprocess.run([sys.executable,'-X','utf8','hosting/shared_edits.py','review-add',*a,'--db',str(self.root/'edits.sqlite3')],capture_output=True,text=True,encoding='utf-8',errors='replace')
  done=run(str(listing),'--source','trial');self.assertEqual((done.returncode,done.stdout.strip()),(0,'Added for review: 2; already known: 0'),done.stderr)
  listing.write_text('{"kind":"document","photo":"photo-c","score":0.75}\n{"kind":"document","photo":"photo-c","score":7}\n',encoding='utf-8')
  bad=run(str(listing),'--source','trial');self.assertNotEqual(bad.returncode,0);self.assertIn('Nothing was added',bad.stderr)
  self.login();self.assertEqual(self.request('/api/admin/review')[1]['kinds']['document']['total'],1);self.assertEqual(self.visible(),{'photo-a','photo-b','photo-c'})
def series_jpeg(seed,shift=0,blur=False):
 """Frames of one made-up scene: `shift` moves a detail slightly (a near-identical frame), `blur` softens it, another `seed` is another scene."""
 from PIL import Image,ImageDraw,ImageFilter
 im=Image.new('RGB',(400,300),(seed*40%255,120,200-seed*30%200));d=ImageDraw.Draw(im)
 for n in range(12):d.rectangle((n*33+seed*5,40+(n*seed*17)%180,n*33+seed*5+18,90+(n*seed*17)%180),fill=((n*60+seed*20)%255,(n*35)%255,90))
 d.ellipse((190+shift,140,200+shift,150),fill=(255,255,255))
 if blur:im=im.filter(ImageFilter.GaussianBlur(2))
 out=io.BytesIO();im.save(out,'JPEG',quality=92);return out.getvalue()
@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class SeriesReviewTests(AdminBase):
 """"Similar frames": the finder proposes, the administrator chooses which frames stay, and nothing is hidden before that."""
 uploads=True
 def extra_events(self,photos):
  # one event: a three-frame series (s2 is the blurred one), a different scene seconds later, and the first scene again an hour on
  frames=[('s1',1,0,False,'10:00:00'),('s2',1,1,True,'10:00:02'),('s3',1,2,False,'10:00:04'),('other',5,0,False,'10:00:06'),('later',1,0,False,'11:30:00')]
  for name,seed,shift,blur,_ in frames:(self.root/f'media/{name}.jpg').write_bytes(series_jpeg(seed,shift,blur))
  return [{'id':'burst','title':'Burst','place':'Sea','start':'2020-06-01','end':'2020-06-01','cover':'photo-other','photos':[{'id':f'photo-{n}','src':f'/media/{n}.jpg','preview':f'/media/{n}.jpg','thumb':f'/media/{n}.jpg','date':f'2020-06-01T{t}','people':[]} for n,_,_,_,t in frames]}]
 def setUp(self):
  super().setUp()
  for _ in range(200):
   if self.server.uploads.status()['indexReady']:break
   __import__('time').sleep(.05)
 def visible(self):return {p['id'] for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
 def scan(self):
  status,r=self.request('/api/admin/series/scan',{});self.assertEqual(status,200,r);return r
 def test_series_decision_finishes_before_a_waiting_score(self):
  from concurrent.futures import ThreadPoolExecutor
  self.login()
  self.scan()
  key=self.request('/api/admin/series')[1]['series'][0]['id']
  admin=self.server.admin
  acquire=admin.locked_events
  attempted=threading.Event()
  waiters=[]
  def score():
   guard=self.server.uploads.processing_commit
   entered=guard.acquire(blocking=False)
   attempted.set()
   if entered:
    guard.release()
    return 'too early'
   if not guard.acquire(timeout=5):return 'never released'
   guard.release()
   return 'after decision'
  def snapshot(db):
   waiters.append(writer.submit(score))
   if not attempted.wait(5):raise AssertionError('No score attempted')
   return acquire(db)
  with ThreadPoolExecutor(1) as writer,patch.object(admin,'locked_events',side_effect=snapshot):
   self.assertEqual(self.request('/api/admin/series/decide',dict(series=key,keep=['photo-s1']))[0],200)
   # Observe the same waiter. A different worker may already own the lock
   # by the time the client reads the HTTP response.
   self.assertEqual([w.result(timeout=6) for w in waiters],['after decision'])
 def insert_stack(self,first,second):
  with opened(self.server.store.db) as db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('prior','burst',?,?,'original')",
              ('photo-'+first,'photo-'+second))
 def burst_stacks(self):
  events=self.request('/api/library/year/2020')[1]['events']
  return next(e for e in events if e['id']=='burst').get('stacks',[])
 def test_series_choice_allows_a_real_commit_while_reading_candidates(self):
  self.login()
  admin=self.server.admin
  candidates=admin.event_candidates
  api='/api/admin/event-series/burst'
  group=self.request(api)[1]['series'][0]
  seen=[]
  def read(db,*args,**kwargs):
   value=candidates(db,*args,**kwargs)
   if not seen:
    with opened(admin.store.db,timeout=.1) as peer:
     peer.execute("INSERT OR REPLACE INTO photo_quality VALUES('photo-other',.75)")
   seen.append(db.in_transaction)
   return value
  with patch.object(admin,'event_candidates',side_effect=read):
   code,_=self.request(api+'/decide',dict(series=group['id'],keep=['photo-s3']))
   self.assertEqual(code,200)
   self.assertGreaterEqual(len(seen),2)
   seen.clear()
   token=self.request(api)[1]['undo']
   seen.clear()
   self.assertEqual(self.request(api+'/undo',dict(choice=token))[0],200)
   self.assertGreaterEqual(len(seen),2)
   self.assertFalse(any(seen))
  self.assertFalse(self.burst_stacks())
 def test_group_over_a_separated_stack_collapses_and_returns(self):
  self.login()
  api='/api/admin/series/wider'
  self.insert_stack('later','s3')
  self.server.admin.stack_decide('prior','separate')
  group=self.request(api)[1]['series'][0]
  choice=dict(series=group['id'],event='burst',keep=['photo-s2'])
  self.assertEqual(self.request(api+'/decide',choice)[0],200)
  self.assertEqual(self.burst_stacks()[0]['photos'],['photo-s2','photo-s1','photo-s3'])
  self.assertEqual(self.request(api+'/undo',self.request(api)[1]['undo'])[0],200)
  self.assertFalse(self.burst_stacks())

 def test_ended_cover_does_not_pull_an_extra_frame_back_into_a_choice(self):
  self.login()
  self.insert_stack('s1','later')
  self.server.admin.stack_decide('prior','separate')
  api='/api/admin/event-series/burst'
  group=self.request(api+'?match=wider')[1]['series'][0]
  choice=dict(series=group['id'],keep=['photo-s2'])
  self.assertEqual(self.request(api+'/decide?match=wider',choice)[0],200)
  self.assertEqual(self.burst_stacks()[0]['photos'],['photo-s2','photo-s1','photo-s3'])
  self.assertTrue('photo-later' in self.visible())
  done=self.request(api+'?match=wider')[1]
  self.assertEqual(self.request(api+'/undo?match=wider',dict(choice=done['undo']))[0],200)
  self.assertFalse(self.burst_stacks())

 def test_choice_does_not_restore_an_alternate_hidden_on_a_stack(self):
  self.login()
  self.insert_stack('s1','later')
  self.server.admin.stack_decide('prior','hide')
  api='/api/admin/event-series/burst'
  group=self.request(api)[1]['series'][0]
  choice=dict(series=group['id'],keep=['photo-s3'])
  self.assertEqual(self.request(api+'/decide',choice)[0],200)
  self.assertEqual(self.burst_stacks()[0]['photos'],['photo-s3','photo-s1','photo-s2'])
  self.assertEqual(self.server.admin.hidden_ids(),{'photo-later'})
  self.assertEqual(self.request(api+'/undo',dict(choice=self.request(api)[1]['undo']))[0],200)
  self.assertFalse(self.burst_stacks())
  self.assertNotIn('photo-later',self.visible())
 def test_never_offer_an_alternate_without_its_standing_cover(self):
  self.login()
  api='/api/admin/series/wider'
  group=self.request(api)[1]['series'][0]
  self.insert_stack('later','s3')
  for path in (api,'/api/admin/event-series/burst','/api/admin/event-series/burst?match=wider'):
   self.assertEqual(self.request(path)[1]['open'],0,path)
  choice=dict(series=group['id'],event='burst',keep=['photo-s1'])
  self.assertEqual(self.request(api+'/decide',choice)[0],409)
  self.assertEqual(self.burst_stacks()[0]['cover'],'photo-later')
  with opened(self.server.store.db) as db:
   pending=json.dumps(dict(pending=[['burst',[p['id'] for p in group['photos']]]]))
   db.execute("INSERT INTO scene_review VALUES('fixture',?,'{}',0)",(pending,))
  self.assertEqual(self.request(api)[1]['open'],0)

 def test_event_collapse_inherits_a_standing_stack_and_restores_it_exactly(self):
  self.login()
  self.insert_stack('s1','later')
  old=self.burst_stacks()
  api='/api/admin/event-series/burst'
  group=self.request(api)[1]['series'][0]
  keep=['photo-s1','photo-s3']
  self.assertEqual(self.request(api+'/decide',dict(series=group['id'],keep=keep))[0],200)
  stack,=self.burst_stacks()
  self.assertEqual(stack['photos'],['photo-s1','photo-later','photo-s2'])
  self.assertIn('photo-s3',self.visible())
  self.assertEqual(self.request(api+'/undo',dict(choice=self.request(api)[1]['undo']))[0],200)
  self.assertEqual(self.burst_stacks(),old)

 def test_finder_reports_the_series_and_hides_nothing(self):
  self.assertEqual(self.request('/api/admin/series')[0],401);self.assertEqual(self.request('/api/admin/series/scan',{})[0],401)
  before=self.visible();self.login();r=self.scan();self.assertEqual((r['found'],r['added'],r['open']),(1,1,1));self.assertEqual(self.visible(),before)
  listing=self.request('/api/admin/series')[1];self.assertEqual((listing['open'],listing['decided'],listing['available']),(1,0,True))
  s=listing['series'][0];self.assertEqual([p['id'] for p in s['photos']],['photo-s1','photo-s2','photo-s3']);self.assertEqual(s['eventTitle'],'Burst')
  # the blurred frame is never the proposed keeper, and exactly one frame of three is proposed
  self.assertEqual(sum(p['keep'] for p in s['photos']),1);self.assertFalse(s['photos'][1]['keep']);self.assertLess(s['photos'][1]['sharp'],s['photos'][0]['sharp'])
  # looking again finds nothing new
  self.assertEqual(self.scan()['added'],0)
 def test_choice_hides_the_other_frames_and_is_remembered(self):
  self.login();self.scan();s=self.request('/api/admin/series')[1]['series'][0];proposed=[p['id'] for p in s['photos'] if p['keep']]
  for bad in ({'series':s['id']},{'series':s['id'],'keep':'photo-s1'},{'series':s['id'],'keep':['photo-a']},{'series':s['id'],'keep':['photo-s1','photo-s1']}):self.assertEqual(self.request('/api/admin/series/decide',bad)[0],400,bad)
  self.assertEqual(self.request('/api/admin/series/decide',{'series':'0'*24,'keep':['photo-s1']})[0],404)
  # the administrator overrules the proposal and keeps the blurred frame
  status,r=self.request('/api/admin/series/decide',{'series':s['id'],'keep':['photo-s2']});self.assertEqual((status,r['hidden'],r['returned']),(200,2,0),r)
  self.assertEqual(self.visible()&{'photo-s1','photo-s2','photo-s3','photo-other','photo-later'},{'photo-s2','photo-other','photo-later'})
  with self.server.store.connect() as db:row=db.execute('SELECT state,proposed,kept FROM series').fetchone()
  self.assertEqual((row[0],json.loads(row[1]),json.loads(row[2])),('done',proposed,['photo-s2']))
  # hidden frames are ordinary hidden photos; the series is closed and is not found again
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],2);self.assertEqual({l['action'] for l in listing['log'][:2]},{'series-hide'})
  self.assertEqual(self.request('/api/admin/series')[1]['open'],0);self.assertEqual(self.scan()['added'],0);self.assertEqual(self.request('/api/admin/series/decide',{'series':s['id'],'keep':['photo-s1']})[0],404)
 def test_no_frame_may_be_kept(self):
  self.login();self.scan();s=self.request('/api/admin/series')[1]['series'][0]
  status,r=self.request('/api/admin/series/decide',{'series':s['id'],'keep':[]});self.assertEqual((status,r['hidden']),(200,3),r)
  self.assertEqual(self.visible()&{'photo-s1','photo-s2','photo-s3','photo-other'},{'photo-other'});self.assertEqual(self.request('/api/admin/hidden')[1]['total'],3)
  with self.server.store.connect() as db:self.assertEqual(json.loads(db.execute('SELECT kept FROM series').fetchone()[0]),[])
 def test_second_look_offers_only_series_with_something_left(self):
  # two of three frames hidden by hand: one frame is left in the album, so there is nothing to compact
  self.request('/api/admin/events/burst',{'hiddenPhotos':['photo-s1','photo-s2'],'revision':0});self.login();self.assertEqual(self.scan()['added'],0)
  # one returned: two frames are in the album again, and the whole series is offered, with the suggestion among those two
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-s1'})[0],200);self.assertEqual(self.scan()['added'],1)
  s=self.request('/api/admin/series')[1]['series'][0];self.assertEqual([(p['id'],p['hidden']) for p in s['photos']],[('photo-s1',False),('photo-s2',True),('photo-s3',False)])
  self.assertFalse(s['photos'][1]['keep']);self.assertEqual(sum(p['keep'] for p in s['photos']),1)
 def test_long_burst_stays_one_series(self):
  from hosting.uploads import find_series
  # six frames two seconds apart; each differs from the one before by 6 of 64 hash bits, so the first and last are far apart
  fp=lambda bits:{'hash':f'{(1<<bits)-1:016x}','rgb':[100]*768,'ratio':1.5}
  frames=[{'id':f'f{n}','date':f'2021-03-01T09:00:{n*2:02d}','people':[]} for n in range(6)]
  prints={f['id']:fp(n*6) for n,f in enumerate(frames)};prints['far']=fp(60);prints['late']=fp(30)
  event={'id':'e','photos':frames+[{'id':'far','date':'2021-03-01T09:00:12','people':[]},{'id':'late','date':'2021-03-01T09:05:00','people':[]}]}
  found=find_series([event],prints);self.assertEqual([s['photos'] for s in found],[['f0','f1','f2','f3','f4','f5']])
  # a frame deleted for good is left out, and a removed event is not looked at
  self.assertEqual([s['photos'] for s in find_series([event],prints,skip={'f0'})],[['f1','f2','f3','f4','f5']]);self.assertEqual(find_series([{**event,'deleted':True}],prints),[])
 def test_keep_all_and_skip_leave_the_album_alone(self):
  self.login();self.scan();s=self.request('/api/admin/series')[1]['series'][0];before=self.visible()
  self.assertEqual(self.request('/api/admin/series/decide',{'series':s['id'],'skip':True})[1]['hidden'],0);self.assertEqual(self.visible(),before)
  self.assertEqual(self.request('/api/admin/series')[1],{'open':0,'decided':1,'series':[],'available':True})
 def test_keep_frame_preserves_manual_hide(self):
  status,d=self.request('/api/admin/events/burst',{'hiddenPhotos':['photo-s3'],'revision':0});self.assertEqual(status,200,d)
  self.login();self.scan();s=self.request('/api/admin/series')[1]['series'][0];self.assertEqual([p['hidden'] for p in s['photos']],[False,False,True])
  self.assertEqual(s['photos'][2]['preview'],'/api/admin/media/photo-s3/preview')
  r=self.request('/api/admin/series/decide',{'series':s['id'],'keep':['photo-s3']})[1];self.assertEqual((r['hidden'],r['returned']),(2,0))
  self.assertFalse(self.visible()&{'photo-s1','photo-s2','photo-s3'})
 def test_frame_deleted_for_good_leaves_the_series(self):
  self.request('/api/admin/events/burst',{'hiddenPhotos':['photo-s1'],'revision':0});self.login();self.scan()
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-s1','confirm':'photo-s1'})[0],200)
  s=self.request('/api/admin/series')[1]['series'][0];self.assertEqual([p['id'] for p in s['photos']],['photo-s2','photo-s3'])
  self.assertEqual(self.request('/api/admin/series/decide',{'series':s['id'],'keep':['photo-s1']})[0],400)
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-s2','confirm':'photo-s2'})[0],404)  # not hidden, so it cannot be deleted
 def test_event_finder_bounds_drift_and_handles_interleaving(self):
  from hosting.uploads import event_series, similarity
  def fp(bits,colour=100):
   return {'ratio':1.5,'hash':format((1<<bits)-1,'016x'),'rgb':[colour]*768}
  def frame(ident,sec,tags=()):
   return {'id':ident,'date':f'2026-08-12T10:00:{sec:02}','people':list(tags)}
  photos=[frame('a',0),frame('other',1),frame('b',2),frame('c',4),frame('d',6),
          frame('late',20),frame('tags',3,['Ben']),{'id':'date-only','date':'2026-08-12'}]
  fps={p['id']:fp(0) for p in photos}
  fps.update(other=fp(60), b=fp(12), c=fp(24), d=fp(36),late=fp(36))
  self.assertIsNone(similarity(fps['a'],fps['b']))
  self.assertEqual(event_series(photos,fps,{}),[['a','b','c']])
  prior={'a':{'c'},'c':{'a'}}
  self.assertFalse(any('a' in group and 'c' in group for group in event_series(photos,fps,prior)))
  pair=[frame('a',0),frame('b',10)]
  self.assertEqual(event_series(pair,{'a':fp(0),'b':fp(12,131)},{}),[['a','b']])
  for bad in [fp(13),fp(12,132),dict(fp(12),ratio=2)]:
   self.assertEqual(event_series(pair,{'a':fp(0),'b':bad},{}),[])
  self.assertEqual(event_series([frame('a',0),frame('b',11)],fps,{}),[])

 def test_wider_event_matches_movement_and_requires_closer_matches_after_ten_seconds(self):
  from hosting.uploads import event_series
  def matches(seconds, bits, colour, **kwargs):
   photos = [{'id':'a','date':'2026-08-12T10:00:00'},
             {'id':'b','date':f'2026-08-12T10:{seconds//60:02}:{seconds%60:02}'}]
   fps = {'a':{'hash':'0','ratio':1.5,'rgb':[100]*768},
          'b':{'hash':format((1<<bits)-1,'x'),'ratio':1.5,'rgb':[100+colour]*768}}
   return bool(event_series(photos,fps,{},**kwargs))
  self.assertFalse(matches(5,20,47))
  self.assertTrue(matches(10,20,47,wider=True))
  for seconds,bits,colour in [(10,21,30),(10,20,48),(11,17,30),(11,16,40),(61,0,0)]:
   self.assertFalse(matches(seconds,bits,colour,wider=True))
  self.assertTrue(matches(60,16,39,wider=True))

 def test_wider_review_after_standard_decisions(self):
  self.login()
  url='/api/admin/event-series/burst'
  # Give a fourth frame a fingerprint just outside the original group.
  with self.server.uploads.connect() as db:
   for name,bits in [('s1',0),('s2',0),('s3',0),('other',18)]:
    fp={'hash':format((1<<bits)-1,'x'),'ratio':1.5,'rgb':[100]*768}
    db.execute('UPDATE photo_fingerprints SET payload=? WHERE id=?',(json.dumps(fp),'photo-'+name))
  group=self.request(url)[1]['series'][0]
  self.assertEqual(self.request(url+'/decide',{'series':group['id'],'hide':True,'keep':['photo-s1']})[0],200)
  before=self.visible()
  self.assertEqual(self.request(url)[1]['open'],0)
  wider=self.request(url+'?match=wider')[1]
  group=wider['series'][0]
  self.assertEqual({p['id'] for p in group['photos']},{'photo-s1','photo-other'})
  self.assertTrue(all(p['keep'] for p in group['photos']))
  self.assertEqual(self.visible(),before)
  choice={'series':group['id'],'hide':True,'keep':['photo-s1']}
  self.assertEqual(self.request(url+'/decide',choice)[0],409)
  self.assertEqual(self.request(url+'/decide?match=wider',choice)[0],200)
  done=self.request(url+'?match=wider')[1]
  self.assertEqual(done['open'],0)
  self.assertEqual(self.visible(),before-{'photo-other'})
  self.assertEqual(self.request(url+'/undo?match=wider',{'choice':done['undo']})[0],200)
  self.assertEqual(self.visible(),before)
  self.assertEqual(self.request(url)[1]['open'],0)
  self.assertEqual(self.request(url+'?match=wider')[1]['groups'],wider['groups'])

 def test_event_review_is_private_scoped_resumable_and_undoable(self):
  url='/api/admin/event-series/burst'
  self.assertEqual(self.request(url)[0],401)
  self.assertEqual(self.request(url+'/undo',{'choice':1})[0],401)
  self.login()
  self.assertEqual(self.request('/api/admin/event-series/unknown')[0],404)
  before=self.visible()
  status,queue=self.request(url)
  self.assertEqual((status,queue['open'],queue['title']),(200,1,'Burst'))
  self.assertEqual(self.visible(),before)
  self.assertEqual(self.request('/api/admin/series')[1]['open'],0)
  group=queue['series'][0]
  ids=[p['id'] for p in group['photos']]
  choice={'series':group['id'],'hide':True,'keep':ids[:1]}
  self.assertEqual(self.request('/api/admin/event-series/event/decide',choice)[0],409)
  self.assertEqual(self.request(url+'/decide',{**choice,'keep':['photo-other']})[0],400)
  self.assertEqual(self.request(url+'/decide',choice)[0],200)
  self.assertEqual(self.visible(),before-set(ids[1:]))
  self.assertEqual(self.request(url+'/decide',choice)[0],409)
  after=self.request(url)[1]
  self.assertEqual(after['open'],0);self.assertIsInstance(after['undo'],int)
  self.assertEqual(self.request(url+'/undo',{'choice':after['undo']})[0],200)
  self.assertEqual(self.visible(),before);again=self.request(url)[1]
  self.assertEqual(again['groups'],queue['groups'])
  self.assertEqual(self.request(url+'/decide',{**choice,'different':True,'keep':ids})[0],200)
  self.assertEqual(self.request(url)[1]['open'],0);self.assertEqual(self.visible(),before)
  self.assertEqual(self.request(url+'/undo',{'choice':after['undo']})[0],409)

 def test_event_queue_honours_existing_groups_and_manual_edits(self):
  self.login();url='/api/admin/event-series/burst'
  self.scan()
  self.assertEqual(self.request(url)[1]['open'],0)
  strict=self.request('/api/admin/series')[1]['series'][0]
  self.request('/api/admin/series/decide',{'series':strict['id'],'keep':[p['id'] for p in strict['photos']]})
  self.assertEqual(self.request(url)[1]['open'],0)

 def test_new_comparison_preserves_previously_kept_frame(self):
  self.login()
  with self.server.store.connect() as db:
   # The sharper frame is new; preserve the earlier choice unless an admin changes it.
   db.execute("INSERT INTO series(id,event,photos,state,created_at,kept) VALUES(?,?,?,'done','',?)",
              ('an-old-set','burst',json.dumps(['photo-s2','old-frame']),json.dumps(['photo-s2'])))
  group=self.request('/api/admin/event-series/burst')[1]['series'][0]
  self.assertEqual([p['id'] for p in group['photos'] if p['keep']],['photo-s2'])

 def test_event_decision_rejects_stale_visible_set_and_undo(self):
  self.login();url='/api/admin/event-series/burst';group=self.request(url)[1]['series'][0]
  self.request('/api/admin/events/burst',{'hiddenPhotos':['photo-s1'],'revision':0})
  self.assertEqual(self.request(url+'/decide',{'series':group['id'],'hide':True,'keep':[]})[0],409)
  group=self.request(url)[1]['series'][0]
  self.assertNotIn('photo-s1',[p['id'] for p in group['photos']])
  self.assertEqual(self.request(url+'/decide',{'series':group['id'],'hide':True,'keep':[]})[0],200)
  token=self.request(url)[1]['undo']
  self.request('/api/admin/events/burst',{'notes':'Manual edit','revision':2})
  self.assertEqual(self.request(url+'/undo',{'choice':token})[0],409)
  self.assertIsNone(self.request(url)[1]['undo'])

class CoverJourney(AdminBase):
 uploads=True
 api='/api/admin/training/covers'
 def extra_events(self,photos):
  result=[]
  for n in range(34):
   keys=[f'sky-{n}',f'group-{n}']
   rows=[dict(photos[0],id=keys[0],width=900,height=600),
         dict(photos[1],id=keys[1],width=600,height=900,people=['Guest A'])]
   result.append(dict(id=f'day-{n}',title='A day',place='',start='2020-05-01',end='2020-05-01',photos=rows,cover=keys[0]))
  del photos[1:]
  return result
 def test_cover_worker_ignores_titles_and_never_asks_outside_the_scored_event(self):
  from hosting import processing
  self.login()
  admin,store=self.server.admin,self.server.uploads
  store.rebuild_index()
  store.close()
  handler=store.processing_handlers['covers']
  with opened(admin.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    processing.enqueue(db,'rescore-all','covers','round:trial','1',['sky-1'])
   def change(part):
    apply=handler(part)
    with db:
     # A reader can be absent while the generation counter advances on
     # event edits. An unready index supplied no face boxes to this pass.
     db.execute("UPDATE people_generation SET revision=revision+1")
     db.execute("""INSERT INTO edits VALUES('day-1','{"title":"Another day","notes":"Example"}',1,'now')""")
     db.execute("""INSERT INTO edits VALUES('day-2','{"deleted":true}',1,'now')""")
    return apply
   change.admin=admin
   self.assertTrue(processing.work(db,{('rescore-all','covers'):change}))
   questions=db.execute("SELECT subject FROM training_question").fetchall()
   self.assertEqual([json.loads(r[0])['event'] for r in questions],['day-1'])
 def test_cover_worker_rechecks_real_inputs_without_needing_a_reader(self):
  admin=self.server.admin
  self.server.uploads.close()
  scope=({'day-1'},{'sky-1','group-1'})
  with opened(admin.store.db) as db:
   previous=admin.cover_stamp(db,scope)
   db.execute("UPDATE people_generation SET revision=revision+1")
   self.assertEqual(previous,admin.cover_stamp(db,scope))
   db.execute("INSERT INTO person_birthday VALUES('anna','2001')")
   born=admin.cover_stamp(db,scope)
   self.assertNotEqual(previous,born)
   db.execute("INSERT INTO person_exclusion VALUES(1,'sky-1','anna',1)")
   changed=admin.cover_stamp(db,scope)
   self.assertNotEqual(born,changed)
   db.execute("UPDATE people_generation SET active='current',ready=revision")
   with_index=admin.cover_stamp(db,scope)
   self.assertNotEqual(changed,with_index)
   db.execute("UPDATE people_generation SET revision=revision+1")
   self.assertNotEqual(with_index,admin.cover_stamp(db,scope))

 def test_cover_pass_preserves_manual_history_repeats_and_undo(self):
  from hosting import processing,training_journal as journal
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  store.rebuild_index()
  store.close()
  modules=self.request('/api/admin/training')[1]['modules']
  self.assertTrue(next(m for m in modules if m['module']=='covers')['questions'])
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES('day-33','sky-33','[0,0,0,0]','first')")
   db.commit()
   def drain():
    while processing.work(db,store.processing_handlers):pass
    self.assertFalse(db.execute("SELECT id FROM processing_job WHERE state!='done'").fetchall())
   def more():
    rev=db.execute("SELECT revision FROM training_module WHERE module='covers'").fetchone()[0]
    code,res=self.request(self.api+'/more',dict(revision=rev,retry='more-'+str(rev)))
    self.assertEqual(code,200,res)
    drain()
   more()
   applied=[]
   for step in range(3):
    page=self.request(self.api+'/round')[1]
    if not page['round']:
     more()
     page=self.request(self.api+'/round')[1]
    self.assertEqual(page['total'],10,page)
    for _ in range(10):
     page=self.request(self.api+'/round')[1]
     q=page['question']
     self.assertEqual(q['current'],q['photos'][0])
     pick=next((i for i,p in enumerate(q['photos']) if p.startswith('group-')),0)
     result=self.request(self.api+'/answer',dict(question=q['id'],revision=page['revision'],
                       answer=['first','second','third'][pick],retry='cover-'+str(q['id'])))
     self.assertEqual(result[0],200,result)
    applied.append(result[1]['run'])
    drain()
   self.assertEqual(db.execute('SELECT count(*) FROM event_cover_vote').fetchone()[0],31)
   self.assertEqual(db.execute("SELECT photo FROM event_cover_vote WHERE event='day-33'").fetchone()[0],'sky-33')
   changed=dict(db.execute('SELECT event,photo FROM automatic_cover'))
   self.assertTrue(any(p.startswith('group-') for p in changed.values()))
   events=admin.public_year(admin.store.events())
   self.assertTrue(all(e['cover'].startswith('group-') for e in events if e['id'].startswith('day-') and e['id']!='day-33'))
   with db:run=journal.start(db,'covers',['photo-a'])
   drain()
   self.assertEqual(json.loads(db.execute('SELECT report FROM training_run WHERE id=?',(run,)).fetchone()[0]),{'changed':0})
   with db:
    restored=sum(journal.undo(admin,db,'covers',r,'second')['restored'] for r in applied[::-1])
   self.assertGreater(restored,0)
   self.assertEqual(db.execute("SELECT count(*) FROM event_cover_vote").fetchone()[0],31)
   self.assertFalse(db.execute("""SELECT 1 FROM automatic_cover WHERE event NOT IN (SELECT event FROM event_cover_vote)""").fetchall())

class YearCoverTests(AdminBase):
 uploads=True
 rehearsal=True
 def event(self):
  code,year=self.request('/api/library/year/2020')
  self.assertEqual(code,200)
  return year['events'][0]
 def automatic(self):
  from hosting import cover_rounds
  with opened(self.server.store.db) as db:
   cover_rounds.update(db,'event','photo-b')
  self.assertEqual(self.event()['cover'],'photo-b')
 def empty(self):
  event=self.event()
  self.assertEqual(event['photos'],[])
  self.assertIsNone(event['cover'])
  for photo in ('photo-a','photo-b','photo-c'):self.assertNotIn(photo,json.dumps(event))
 def test_automatic_cover_follows_holds_and_returns_after_release(self):
  self.automatic()
  store=self.server.store
  with opened(store.db) as db:store.hold(db,['photo-b'],'documents','test')
  self.assertEqual(self.event()['cover'],'photo-a')
  with opened(store.db) as db:
   store.hold(db,['photo-a','photo-b','photo-c'],'nudity','test')
  self.empty()
  with opened(store.db) as db:store.release(db,['photo-b'],'nudity')
  self.empty()
  with opened(store.db) as db:store.release(db,['photo-b'],'documents')
  self.assertEqual(self.event()['cover'],'photo-b')
 def test_automatic_cover_is_absent_when_the_last_frame_is_hidden(self):
  self.automatic()
  self.assertEqual(self.request('/api/admin/events/event',dict(revision=0,hiddenPhotos=['photo-b']))[0],200)
  self.assertEqual(self.event()['cover'],'photo-a')
  ids=['photo-a','photo-b','photo-c']
  self.assertEqual(self.request('/api/admin/events/event',dict(revision=1,hiddenPhotos=ids))[0],200)
  self.empty()
  self.assertCountEqual(self.server.store.all()['event']['hiddenPhotos'],ids)

class EventCoverTests(AdminBase):
 uploads=True
 path='/api/admin/event-covers'
 def test_initial_document_and_cover_parameters_are_announced(self):
  self.login()
  row=self.request(TrainingTests.root_url)[1]
  self.assertEqual({m['module'] for m in row['modules'] if m.get('startingParameters')
                    and m['module'] in ('documents','covers')},{'documents','covers'})

 def test_first_event_pick_distinguishes_sharp_frames_without_changing_saved_features(self):
  from hosting import processing,cover_evidence,cover_rounds
  store=self.server.uploads
  store.close()
  with opened(self.server.store.db) as db:
   def submit(retry,sharp,fresh=None):
    with db:
     db.executemany("INSERT OR REPLACE INTO photo_quality VALUES(?,?)",sharp.items())
     processing.enqueue(db,'index-new','covers',retry,'1',fresh or list(sharp))
    self.assertTrue(processing.work(db,store.processing_handlers))
   a,b,c='photo-a','photo-b','photo-c'
   submit('late-addition',{a:250,b:7000,c:250},[c])
   self.assertIsNone(cover_rounds.automatic(db,'event'))
   submit('initial',{a:250,b:7000,c:250})
   self.assertEqual(cover_rounds.automatic(db,'event'),b)
   submit('again',{a:7000,b:250,c:250})
   self.assertEqual(cover_rounds.automatic(db,'event'),b)
   rows=cover_evidence.features([dict(id=a),dict(id=b)],{},set(),{a:250,b:7000},{},{})
   self.assertEqual(rows[a][3],rows[b][3])
   self.assertGreater(cover_evidence.first_score(rows[b],7000),cover_evidence.first_score(rows[a],250))
   with db:
    cover_evidence.vote(db,'event',a,[dict(id=a),dict(id=b)],rows,'review')
   submit('after-vote',{a:250,b:7000,c:250})
   self.assertIsNone(cover_rounds.automatic(db,'event'))
   self.assertEqual(cover_rounds.manual(db,'event')[0],a)

 def test_explicit_covers_shared_protected_and_reversible(self):
  self.assertEqual(self.request(self.path)[0],401)
  self.assertEqual(self.request(self.path,{'action':'pick'})[0],401)
  self.login()
  def current():return self.request('/api/library/year/2020')[1]['events'][0]['cover']
  state=self.request(self.path)[1]
  self.assertEqual(current(),'photo-a')
  self.assertEqual(state['card']['photos'][0]['id'],'photo-a')
  req={'action':'pick','event':'event','revision':state['revision'],'photo':'stranger'}
  self.assertEqual(self.request(self.path,req)[0],400)
  req['photo']='photo-b'
  code,saved=self.request(self.path,req)
  self.assertEqual(code,200,saved)
  self.assertEqual(current(),'photo-b')
  from hosting import training_journal as j
  with opened(self.server.store.db) as db:
   self.assertEqual(j.latest(db,'covers','event','event')[1],1)
  self.assertEqual(self.request(self.path,req)[0],409)
  self.assertEqual(saved['answered'],1)
  self.assertIsNone(saved['card'])
  back=self.request(self.path,{'action':'undo','revision':saved['revision'],'undo':saved['undo']})[1]
  self.assertEqual(back['answered'],0)
  self.assertEqual(current(),'photo-a')
  with opened(self.server.store.db) as db:
   self.assertEqual(j.latest(db,'covers','event','event')[1],2)
  self.hide(['photo-b'])
  req['revision']=back['revision']
  self.assertEqual(self.request(self.path,req)[0],409)
  self.assertNotIn('photo-b',str(self.request(self.path)[1]))
 def test_evidence_keeps_old_votes_and_learns_from_stack_at_half_weight(self):
  from hosting import cover_evidence as c
  photos=[dict(id='first',people=['Fiction','Guest']),dict(id='middle',people=['Fiction','Second']),
          dict(id='last',people=['Guest'])]
  members=[dict(id=n,name={'en':n},aliases=[],group='friends' if n=='Guest' else 'family')
           for n in ('Fiction','Second','Guest')]
  data=c.features(photos,c.family(members),set(),{},dict(first=(0.6,.2)),{'middle':.21})
  self.assertEqual([data[p['id']][5] for p in photos],[.5,1,0])
  self.assertEqual(data['middle'][4],.21)
  self.assertEqual(data['last'][4],0)
  self.assertEqual(data['middle'][-1],1.)
  self.assertEqual(data['first'][-1],0.)
  row=c.delta(data,'middle',['first','middle'])
  prior=c.weights([],[])
  old=c.weights([[0,1,0,0]],[])
  self.assertGreater(old[1],prior[1])
  self.assertEqual(old[4:],prior[4:])
  ordinary=c.weights([row],[])
  weak=c.weights([],[row])
  self.assertAlmostEqual(ordinary[4]-prior[4],2*(weak[4]-prior[4]))
 def test_preferences_need_improvement_on_distinct_unseen_events(self):
  from hosting import cover_evidence as c
  with opened(self.server.store.db) as db:
   votes=[]
   def row(n,pick):
    event='trip-'+str(n)
    keys=[event+'a',event+'b']
    values={keys[0]:[0.,1.]+[0.]*7,keys[1]:[.25]+[0.]*8}
    chosen=keys[pick]
    db.execute('INSERT OR REPLACE INTO cover_examples VALUES(?,2,?)',(event,json.dumps(values)))
    return (n,event,chosen,json.dumps(c.delta(values,chosen,keys)),'review')
   for n in range(24):votes.append(row(n,1))
   self.assertEqual(list(c.PRIORS),c.checked(db,votes[:7],[]))
   self.assertNotEqual(list(c.PRIORS),c.checked(db,votes,[]))
   for n in range(24):votes[n]=row(n,0)
   self.assertEqual(list(c.PRIORS),c.checked(db,votes,[]))

 def test_saved_cover_rule_cannot_learn_from_a_held_pick(self):
  from hosting import cover_evidence as c
  learn=self.server.admin.training_learners['covers']
  with opened(self.server.store.db) as db:
   for n in range(16):
    event='walk-'+str(n)
    a,b=event+'a',event+'b'
    values={a:[0.,1.]+[0.]*7,b:[.25]+[0.]*8}
    c.vote(db,event,b,[dict(id=a),dict(id=b)],values,'review')
   first=learn(db,None)['weights']
   self.assertNotEqual(first,list(c.PRIORS))
   for reason in ('documents','manual'):
    db.execute("INSERT INTO photo_hold VALUES(?,?,'test','now',NULL)",(b,reason))
   db.execute("UPDATE photo_hold SET released='later' WHERE reason='documents' AND photo=?",(b,))
   self.assertEqual(learn(db,None)['weights'],list(c.PRIORS))
   self.assertEqual(db.execute('SELECT count(*) FROM event_cover_vote').fetchone()[0],16)
   db.execute("UPDATE photo_hold SET released='finally' WHERE photo=?",(b,))
   self.assertEqual(learn(db,None)['weights'],first)

 def test_records_all_shown_features_and_removes_them_on_undo(self):
  self.login()
  row=self.request(self.path)[1]
  answer=self.request(self.path,dict(action='pick',revision=row['revision'],event='event',photo='photo-c'))[1]
  with opened(self.server.store.db) as db:
   version,raw=db.execute('SELECT version,choices FROM cover_examples').fetchone()
   self.assertEqual(version,2)
   self.assertEqual(set(json.loads(raw)),{'photo-a','photo-b','photo-c'})
   self.assertEqual(len(json.loads(raw)['photo-a']),9)
   self.request(self.path,dict(action='undo',undo=answer['undo'],revision=answer['revision']))
   self.assertFalse(db.execute('SELECT * FROM cover_examples').fetchall())
 def test_cover_feedback_changes_ranking_but_never_another_live_event(self):
  admin=self.server.admin;self.login()
  for i in range(7):
   with admin.store.connect() as db:
    db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,'')",('event-'+str(i),'example-'+str(i),'[0,-1,0,0]'))
  pictures=self.server.uploads.events()
  pictures[0]['photos'][1].update(width=1000,height=500)
  with patch.object(self.server.store,'events',return_value=pictures):
   # Seven historical deltas alone cannot provide a blind comparison.
   card=admin.cover_review()['card']
   self.assertEqual([p['id'] for p in card['photos']],['photo-a','photo-b','photo-c'])
   from hosting import cover_evidence as c
   with admin.store.connect() as db:
    for n in range(16):
     event=f'trip-{n}'
     values={event+'-wide':[0.,1.]+[0.]*7,event+'-tall':[0.]*9}
     c.vote(db,event,event+'-tall',[dict(id=k) for k in values],values,'review')
   card=admin.cover_review()['card']
   self.assertEqual([p['id'] for p in card['photos']],['photo-a','photo-c','photo-b'])
  self.assertEqual(self.request('/api/library/year/2020')[1]['events'][0]['cover'],'photo-a')

 def test_hidden_choice_becomes_ineligible(self):
  self.login()
  req={'action':'pick','event':'event','photo':'photo-b','revision':self.request(self.path)[1]['revision']}
  self.assertEqual(self.request(self.path,req)[0],200)
  self.hide(['photo-b'])
  self.assertEqual(self.request('/api/library/year/2020')[1]['events'][0]['cover'],'photo-a')
  self.assertNotIn('photo-b',str(self.request(self.path)[1]))

class SeriesRoundsJourney(AdminBase):
 uploads=True
 def test_ten_independent_changes_queue_a_pass_but_do_not_complete_width_training(self):
  admin=self.server.admin
  self.server.uploads.close()
  events=[e for e in admin.store.events() if e['id'].startswith('scene-')][:10]
  with opened(admin.store.db) as db:
   with db:
    for event in events:
     a,b=[p['id'] for p in event['photos']]
     db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES(?,?,?,?,'demo')",(event['id'],event['id'],a,b))
   for event in events:
    admin.stack_cover(event['id'],event['photos'][1]['id'])
   self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='run' AND module='series'").fetchone()[0],1)
   rule=json.loads(db.execute("SELECT rule FROM training_rule WHERE module='series' ORDER BY version DESC").fetchone()[0])
   self.assertEqual(rule['rounds'],0)
   self.assertFalse(rule.get('manual'))

 def test_checkpoint_avoids_catalog_lock(self):
  admin=self.server.admin
  with opened(admin.store.db) as db:
   before=admin.scene_version(db),admin.cover_stamp(db)
   db.execute('BEGIN IMMEDIATE')
   # Backup setup can already hold the catalogue lock while waiting for this writer.
   with patch.object(admin.store,'catalog',side_effect=AssertionError('reversed lock order')):
    self.assertEqual((admin.scene_version(db),admin.cover_stamp(db)),before)
    db.execute("INSERT INTO favourites VALUES('photo-b','today')")
    self.assertNotEqual(admin.scene_version(db),before[0])
    self.assertNotEqual(admin.cover_stamp(db),before[1])

 def extra_events(self,photos):
  result=[]
  for w in range(5):
   for j in range(7):
    key=f'scene-{w}-{j}'
    pair=[dict(photos[0],id=key+'-'+str(i),people=['Ben'],date='2020-05-01T10:00:0'+str(i)) for i in range(2)]
    result.append(dict(id=key,title='Day',place='Sea',start='2020-05-01',end='2020-05-01',cover=pair[0]['id'],photos=pair))
  return result

 def test_three_short_rounds_then_a_repeatable_pass_over_untouched_events(self):
  self.try_policy(False)

 def test_reversing_answers_changes_which_untouched_series_are_collapsed(self):
  self.try_policy(True)

 def try_policy(self,inverse):
  from contextlib import closing
  from hosting import processing
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  store.rebuild_index()
  store.close()
  def prints(items):
   result={}
   for item in items:
    key=item['id']
    if not key.startswith('scene-'):continue
    _,width,day,second=key.split('-')
    bits=(2,10,16,20,28)[int(width)]*int(second)
    colour=(1,10,19,32,40)[int(width)]*int(second)
    result[key]=dict(hash=format((1<<bits)-1,'x'),rgb=[colour]*768,ratio=1.5)
   return result
  api='/api/admin/training/series'
  with closing(admin.store.connect()) as db,patch.object(store,'event_fingerprints',side_effect=prints):
   self.assertEqual(self.request(api+'/more',dict(revision=0,retry='begin'))[0],200)
   for step in range(3):
    while processing.work(db,store.processing_handlers):pass
    for _ in range(10):
     row=self.request(api+'/round')[1]
     self.assertEqual(row['total'],10,row)
     question=row['question']
     answer='compact' if (question['kind'] in ('width-1','width-2'))!=inverse else 'all'
     self.assertEqual(self.request(api+'/answer',dict(question=question['id'],revision=row['revision'],
                       answer=answer,retry=str(question['id'])))[0],200)
   while processing.work(db,store.processing_handlers):pass
   self.assertFalse(db.execute("SELECT id FROM processing_job WHERE state!='done'").fetchall())
   self.assertEqual(self.request(api+'/round')[1]['round'],None)
   depths=db.execute("""SELECT json_extract(subject,'$.depth') FROM training_question
                      WHERE position=1 AND kind LIKE 'width-%' ORDER BY id""").fetchall()
   self.assertEqual(depths,[(1,),(2,),(3,)])
   stacks=admin.active_stacks(db)
   self.assertEqual(['scene-'+str(i)+'-6' in stacks for i in range(4)],
                    [not inverse,not inverse,inverse,inverse])
   self.assertNotIn('scene-4-6',stacks)  # visual difference still protects this pair
   self.assertEqual(admin.hidden_ids(),set())
   state=self.request(api+'/runs')[1]
   latest=state['runs'][0]
   self.assertGreaterEqual(latest['report']['answers'],16)
   admin.scene_run()
   self.assertEqual(stacks,admin.active_stacks(db))
   revision=self.request(api+'/runs')[1]['revision']
   code,undo=self.request(api+'/runs/'+str(latest['id'])+'/undo',dict(revision=revision,retry='undo'))
   self.assertEqual((code,undo['restored'],undo['skipped']),(200,2,[]))
   remaining=admin.active_stacks(db)
   self.assertEqual(len(remaining),18 if inverse else 12)
   self.assertTrue(all(not key.endswith('-6') for key in remaining))
   revision=self.request(api+'/runs')[1]['revision']
   self.assertEqual(self.request(api+'/restore',dict(revision=revision,version=1,retry='restore'))[0],200)
   while processing.work(db,store.processing_handlers):pass
   self.assertIsNone(self.request(api+'/round')[1]['round'])
   self.assertFalse(db.execute("SELECT id FROM processing_job WHERE state!='done'").fetchall())
   self.assertEqual(self.request(api+'/runs')[1]['runs'][0]['report']['answers'],0)


class AllYearsSeriesTests(AdminBase):
 uploads=True
 queue='/api/admin/series/wider'
 def extra_events(self,photos):
  events=[]
  for year in (2014,2026):
   frames=[{**photos[0],'id':f'frame-{year}-{n}','date':f'{year}-08-01T10:00:0{n}'} for n in range(3)]
   events.append({'id':f'trip-{year}','title':'Test trip','start':f'{year}-08-01','end':f'{year}-08-01',
                  'photos':frames,'cover':frames[0]['id']})
  return events
 def setUp(self):
  super().setUp()
  self.server.uploads.rebuild_index()
 def first_series(self,db,photos,key='first-import'):
  from hosting import processing
  with db:
   db.execute('BEGIN IMMEDIATE')
   processing.enqueue(db,'index-new','series',key,'1',photos)
  self.assertTrue(processing.work(db,self.server.uploads.processing_handlers))

 def test_first_import_stacks_are_expandable_and_one_undo_restores_both_events(self):
  self.login()
  admin=self.server.admin
  self.server.uploads.close()
  api='/api/admin/training/series/runs'
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT count(*) FROM training_round").fetchone()[0],0)
   self.first_series(db,['frame-2014-0','frame-2026-2'])
   stacks=admin.active_stacks(db)
   self.assertEqual(set(stacks),{'trip-2014','trip-2026'})
   for year in (2014,2026):
    (shown,others),=stacks['trip-'+str(year)].values()
    self.assertEqual({shown,*others},{f'frame-{year}-{n}' for n in range(3)})
   self.assertFalse(admin.hidden_ids())
   view=self.request(api)[1]
   run,=view['runs']
   result=self.request(api+'/'+str(run['id'])+'/undo',dict(revision=view['revision'],retry='undo-first'))[1]
   self.assertEqual((result['restored'],result['skipped']),(2,[]))
   self.assertFalse(admin.active_stacks(db))
   self.assertFalse(admin.hidden_ids())

 def test_first_import_undo_keeps_a_subsequent_cover_choice(self):
  self.login()
  admin=self.server.admin
  self.server.uploads.close()
  with opened(admin.store.db) as db:
   self.first_series(db,['frame-2014-0','frame-2026-0'])
   stacks=admin.active_stacks(db)
   self.assertIn('trip-2014',stacks)
   ident,=stacks['trip-2014']
   other=stacks['trip-2014'][ident][1][-1]
   batch=db.execute("SELECT batch FROM scene_restore").fetchone()[0]
   admin.stack_cover(ident,other)
   change=admin.scene_undo(batch)
   self.assertEqual((len(change['skipped']),change['removed']),(1,1))
   self.assertEqual(set(admin.active_stacks(db)),{'trip-2014'})
   self.assertEqual(admin.active_stacks(db)['trip-2014'][ident][0],other)
   self.assertFalse(admin.hidden_ids())

 def test_first_import_question_survives_arrivals_and_the_answer_trains_the_rule(self):
  from hosting import uploads,training_journal
  self.login()
  admin=self.server.admin
  self.server.uploads.close()
  api='/api/admin/training/series'
  with opened(admin.store.db) as db:
   # One doubtful burst and one confident one in the same import.
   with patch.object(uploads,'several_probability',side_effect=[.42,.01]):
    self.first_series(db,['frame-2014-0','frame-2026-0'])
   self.assertEqual(len(admin.active_stacks(db)),1)
   row=self.request(api+'/round')[1]
   question=row['question']
   self.assertTrue(question)
   subject=json.loads(db.execute('SELECT subject FROM training_question WHERE id=?',(question['id'],)).fetchone()[0])
   self.assertEqual(len(subject['photos']),3)
   self.assertNotIn(subject['event'],admin.active_stacks(db))
   self.first_series(db,subject['photos'],'another-arrival')
   self.assertNotIn(subject['event'],admin.active_stacks(db))
   row=self.request(api+'/round')[1]
   self.assertEqual(row['question']['id'],question['id'])
   status,_=self.request(api+'/answer',dict(question=question['id'],revision=row['revision'],answer='all',retry='keep-all'))
   self.assertEqual(status,200)
   self.assertEqual(json.loads(training_journal.rule(db,'series')[1])['rounds'],1)
   self.assertEqual(db.execute("SELECT count(*) FROM event_series_choices WHERE action='series-keep'").fetchone()[0],1)
   admin.scene_run()
   self.assertNotIn(subject['event'],admin.active_stacks(db))
   self.assertFalse(admin.hidden_ids())

 def test_ready_series_asks_only_about_doubtful_arrivals(self):
  from hosting import processing, uploads
  admin,store=self.server.admin,self.server.uploads
  store.close()
  def pair(photos,prints):
   return [[p['id'] for p in photos[:2]]] if len(photos)>=2 else []
  with opened(admin.store.db) as db,patch.object(uploads,'scene_candidates',pair), \
       patch.object(uploads,'group_features',return_value=[1.]), \
       patch.object(uploads,'several_probability',return_value=.42), \
       patch.object(uploads,'scene_partition',side_effect=lambda group,*a:[group]), \
       patch.object(uploads,'scene_change',return_value=.9):
   with db:
    db.execute("UPDATE training_rule SET rule=? WHERE module='series'",(json.dumps({'rounds':3}),))
    processing.enqueue(db,'index-new','series','new-pair','1',['frame-2014-0'])
   self.assertTrue(processing.work(db,store.processing_handlers))
   subjects=[json.loads(s) for s, in db.execute('SELECT subject FROM training_question')]
   self.assertEqual(len(subjects),1)
   self.assertEqual(set(subjects[0]['photos']),{'frame-2014-0','frame-2014-1'})
   self.assertEqual(subjects[0]['depth'],1)
   self.assertFalse(admin.active_stacks(db))
   with db:
    db.execute('BEGIN IMMEDIATE')
    processing.enqueue(db,'index-new','series','new-pair-again','1',['frame-2014-0'])
   self.assertTrue(processing.work(db,store.processing_handlers))
   self.assertEqual(db.execute('SELECT count(*) FROM training_round').fetchone()[0],1)
   self.assertEqual(db.execute('SELECT count(*) FROM training_question').fetchone()[0],1)

 def test_series_worker_keeps_a_scoped_plan_through_unrelated_edits(self):
  from hosting import processing
  self.login()
  admin,store=self.server.admin,self.server.uploads
  store.close()
  handler=store.processing_handlers['series']
  with opened(admin.store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    processing.enqueue(db,'index-new','series','first','1',['frame-2014-0'])
   def change(part):
    apply=handler(part)
    with db:
     db.execute("""INSERT INTO edits VALUES('trip-2014','{"title":"Another day","notes":"Example"}',1,'now')""")
     db.execute("""INSERT INTO edits VALUES('trip-2026','{"deleted":true}',1,'now')""")
    return apply
   change.admin=admin
   self.assertTrue(processing.work(db,{'series':change}))
   # This burst is identical. It now receives a stack on first import.
   self.assertEqual(set(admin.active_stacks(db)),{'trip-2014'})
   self.assertFalse(db.execute('SELECT subject FROM training_question').fetchall())
 def test_series_lists_advertise_expandable_choices_at_the_top_level(self):
  self.login()
  for url in (self.queue,'/api/admin/event-series/trip-2014','/api/admin/event-series/trip-2014?match=wider'):
   with self.subTest(url=url):
    status,page=self.request(url)
    self.assertEqual(status,200)
    self.assertIs(page.get('collapse'),True)
    self.assertTrue(all('collapse' not in group for group in page['series']))
 def test_new_review_collapses_without_hiding_and_undo_respects_later_edits(self):
  self.login()
  admin=self.server.admin
  q=self.request(self.queue)[1]['series'][0]
  ids=[p['id'] for p in q['photos']]
  choice=dict(event=q['event'],series=q['id'],keep=[ids[-1]])
  def stacks():
   with self.server.store.connect() as db:return admin.active_stacks(db).get(q['event'],{})
  def undo():
   return self.request(self.queue+'/undo',self.request(self.queue)[1]['undo'])
  for invalid in (dict(collapse=True,hide=True),dict(hide=1),dict(collapse=True,keep=[])):
   self.assertEqual(self.request(self.queue+'/decide',dict(choice,**invalid))[0],400)
  for flags in ({},dict(collapse=True,hide=False)):
   result=self.request(self.queue+'/decide',dict(choice,**flags))[1]
   self.assertEqual(result['hidden'],0)
   self.assertTrue(admin.hidden_ids().isdisjoint(ids))
   self.assertEqual(list(stacks().values()),[(ids[-1],ids[:-1])])
   self.assertEqual(undo()[0],200)
   self.assertEqual(stacks(),{})
  self.assertEqual(self.request(self.queue+'/decide',dict(choice,hide=True))[1]['hidden'],len(ids)-1)
  self.assertEqual(undo()[0],200)
  self.assertEqual(self.request(self.queue+'/decide',choice)[0],200)
  ident=next(iter(stacks()))
  token=self.request(self.queue)[1]['undo']
  admin.stack_cover(ident,ids[0])
  self.assertEqual(self.request(self.queue+'/undo',token)[0],409)
  self.assertIsNone(self.request(self.queue)[1]['undo'])
  self.assertIsNone(self.request('/api/admin/event-series/'+q['event'])[1]['undo'])
  self.assertEqual(stacks()[ident][0],ids[0])
  admin.stack_decide(ident,'separate')
  self.assertEqual(stacks(),{})
  admin.scene_run()
  self.assertEqual(stacks(),{})
 def test_series_and_cover_checkpoints_never_open_the_catalogue_in_a_writer(self):
  admin=self.server.admin
  with opened(admin.store.db) as db:
   before=admin.scene_version(db),admin.cover_stamp(db)
   db.execute('BEGIN IMMEDIATE')
   with patch.object(admin.store,'catalog',side_effect=AssertionError('reversed lock order')),patch.object(Path,'read_text',side_effect=AssertionError('archive opened under write lock')):
    self.assertEqual((admin.scene_version(db),admin.cover_stamp(db)),before)
    db.execute("INSERT INTO favourites VALUES('photo-b','today')")
    self.assertNotEqual(admin.scene_version(db),before[0])
    self.assertNotEqual(admin.cover_stamp(db),before[1])

 def test_undo_restores_the_overwritten_review_and_legacy_receipt(self):
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db:
   with db:
    db.execute("INSERT INTO scene_restore VALUES('prior','time','[]','[]')")
    db.execute("INSERT INTO scene_review VALUES('prior',?,'{}',0)",(json.dumps(dict(pending=[],retained=[])),))
   def state():return [db.execute('SELECT * FROM '+t).fetchall() for t in ('scene_review','scene_restore')]
   old=state()
   self.assertEqual(admin.scene_run()['stacked'],2)
   batch=admin.stack_list()['last']['batch']
   self.assertNotEqual(old,state())
   self.assertEqual(admin.stack_undo(batch)['removed'],2)
   self.assertEqual(old,state())

 def test_connected_partition_journal_keeps_a_merge_and_split_together(self):
  from hosting import scene_journal
  def row(key,*photos):
   return [key,'trip-2014',*photos[:2],'batch',json.dumps(photos),.2,'time',photos[0]]
  before=[row('old','a','b'),row('other','c','d'),row('alone','e','f')]
  after=[row('new','a','c'),row('split','b','d'),row('neighbour','e','f','g')]
  groups=list(scene_journal.partitions(before,after))
  self.assertEqual(len(groups),2)
  self.assertEqual(sorted(len(members) for members,old,new in groups),[3,4])
  for photos,old,new in groups:
   self.assertEqual({p for r in old+new for p in json.loads(r[5])},set(photos))

 def test_old_undo_receipt_survives_upgrade_and_journal_undo_skips_a_changed_cover(self):
  self.login()
  admin=self.server.admin
  admin.scene_run()
  batch=admin.stack_list()['last']['batch']
  with admin.store.connect() as db:
   db.execute("DELETE FROM training_action WHERE module='series'")
   db.execute("DELETE FROM training_run WHERE module='series'")
  self.assertEqual(admin.stack_undo(batch)['removed'],2)
  admin.scene_run()
  path='/api/admin/training/series'
  state=self.request(path+'/runs')[1]
  run=state['runs'][0]
  self.assertEqual(run['report']['collapsed'],2)
  admin.scene_run()  # A newer empty pass can leave stale questions.
  card=admin.stack_list()['stacks'][0]
  cover=next(p['id'] for p in card['photos'] if p['shown'])
  other=next(p['id'] for p in card['photos'] if not p['shown'])
  admin.stack_cover(card['id'],other)
  admin.stack_cover(card['id'],cover)
  undo=path+'/runs/'+str(run['id'])+'/undo'
  revision=self.request(path+'/runs')[1]['revision']
  code,result=self.request(undo,dict(retry='recover',revision=revision))
  self.assertEqual(code,200,result)
  self.assertEqual((result['restored'],len(result['skipped'])),(1,1))
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT count(*) FROM admin_log WHERE action='scene-undo'").fetchone()[0],2)
   self.assertIsNone(db.execute("SELECT batch FROM scene_review").fetchone())
  self.assertEqual(admin.stack_list()['total'],1)
  self.assertIsNone(admin.stack_list()['last'])
 def test_series_widths_and_explicit_cover_do_not_hide_any_frame(self):
  from contextlib import closing
  from collections import Counter
  from hosting import processing,series_rounds as series,training
  self.login()
  admin=self.server.admin
  cards=[training.Card(tuple(f'p-{w}-{i}-{j}' for j in range((2,4,7)[(i+w)%3])),
                       series.band(width),width,f'event-{w}-{i}')
         for w,width in enumerate((.05,.34,.65,.93,1.31)) for i in range(5)]
  selected=list(series.select(cards,set()))
  self.assertEqual(sorted(Counter(kind for c,kind in selected).values()),[2]*5)
  self.assertEqual({len(c.photos) for c,k in selected},{2,4,7})
  self.assertEqual(len({c.event for c,k in selected}),10)
  store=self.server.uploads
  store.close()
  api='/api/admin/training/series'
  with closing(admin.store.connect()) as db:
   def drain():
    while processing.work(db,store.processing_handlers):pass
   self.assertTrue(self.request(api+'/more',dict(revision=0,retry='widths'))[1]['running'])
   drain()
   row=self.request(api+'/round')[1]
   self.assertEqual(row['total'],2)
   first=row['question']
   cover=first['photos'][-1]
   data=dict(revision=row['revision'],question=first['id'],answer='compact',retry='pick')
   self.assertEqual(self.request(api+'/answer',dict(data,cover='unknown'))[0],400)
   self.assertEqual(self.request(api+'/answer',dict(data,cover=cover))[0],200)
   row=self.request(api+'/round')[1]
   previous=admin.store.events
   committed=[]
   def publish_before_deciding():
    if not committed:
     with opened(admin.store.db,timeout=.1) as peer:
      peer.execute("INSERT OR REPLACE INTO photo_quality VALUES('other-frame',.5)")
     committed.append(True)
    return previous()
   with patch.object(admin.store,'events',publish_before_deciding):
    self.assertEqual(self.request(api+'/answer',dict(revision=row['revision'],question=row['question']['id'],
                      answer='different',retry='different'))[0],200)
   self.assertTrue(committed)
   drain()
   self.assertEqual([c for stacks in admin.active_stacks(db).values() for c,r in stacks.values()],[cover])
   self.assertEqual(admin.hidden_ids(),set())
   self.assertEqual(self.request(api+'/runs')[1]['runs'][0]['state'],'done')
   self.assertIsNone(self.request(api+'/round')[1]['round'])
   self.assertEqual(admin.scene_run()['tucked'],0)
 def test_only_newer_queued_runs_or_versions_supersede_a_failed_series_job(self):
  from hosting import processing as q,training_journal as j
  self.server.uploads.close()
  admin=self.server.admin
  with opened(admin.store.db) as db:
   def fail(keys):
    rid=j.start(db,'series',keys)
    db.execute("UPDATE training_run SET state='stale' WHERE id=?",(rid,))
    db.execute("UPDATE processing_job SET state='failed' WHERE retry=?",('run:'+str(rid),))
    db.commit()
    return rid
   def retry(key):
    with db:return q.retry(db,'Sky',dict(revision=q.failure_revision(db),retry=key))['retried']
   rid=fail(['photo-a','photo-b'])
   admin.scene_run()
   self.assertEqual(retry('after-scene'),1)
   self.assertEqual(db.execute('SELECT state FROM training_run WHERE id=?',(rid,)).fetchone(),('running',))
   rid=fail(['photo-a','photo-b'])
   with db:j.start(db,'series',['photo-b'])
   self.assertEqual(retry('after-replacement'),0)
   rid=fail(['photo-a','photo-b'])
   with db:db.execute("INSERT INTO training_run(module,version,started,state,report) SELECT module,version,0,'done',? FROM training_run WHERE id=?",('{"batch":"scene-away"}',rid))
   with db:q.invalidate(db,['photo-b'])
   self.assertEqual(retry('after-edit'),1)
   self.assertEqual(db.execute("SELECT photo FROM processing_item WHERE job=(SELECT max(id) FROM processing_job WHERE kind='run')").fetchall(),[('photo-a',)])

 def test_cover_learning_needs_independent_improvement_and_enough_examples(self):
  from hosting import series_rounds as series
  examples=[dict(event='day-'+str(i),photos=[f'a-{i}',f'b-{i}'],cover=f'b-{i}') for i in range(60)]
  self.assertFalse(any(series.preference(examples[:1],{},{})))
  burst=[dict(e,event='day-'+str(i%5)) for i,e in enumerate(examples)]
  self.assertFalse(any(series.preference(burst,{},{})))
  self.assertFalse(any(series.preference([dict(e,event='one') for e in examples],{},{})))
  self.assertFalse(any(series.preference([dict(e,photos=['a','b'],cover='b') for e in examples],{},{})))
  self.assertFalse(any(series.preference(examples,{e['cover']:1. for e in examples},{})))
  self.assertGreater(series.preference(examples,{}, {})[-1],0)

 def test_series_restore_respects_cover_cutoff_and_empty_round(self):
  from hosting import series_rounds as series,training
  self.server.uploads.close()
  admin=self.server.admin
  admin.scene_run()
  cards=admin.stack_list()['stacks']
  def flip(c):
   admin.stack_cover(c['id'],next(p['id'] for p in c['photos'] if not p['shown']))
  flip(cards[0])
  with opened(admin.store.db) as db:
   first=series.cover_examples(db)
   learned=self.server.uploads.processing_handlers['series'].learn(db,{})
   self.assertEqual(len(first),1)
   flip(cards[1])
   self.assertEqual(len(series.cover_examples(db)),2)
   with db:
    db.execute("INSERT INTO training_rule VALUES('series',2,?,0,'restore',1)",(json.dumps(learned),))
    db.execute("UPDATE training_module SET version=2 WHERE module='series'")
   self.assertEqual(series.cover_examples(db),first)
   with db:
    db.execute("UPDATE training_rule SET rule='{}' WHERE module='series' AND version=2")
   self.assertEqual(series.cover_examples(db),[])
   before=list(db.execute("SELECT id FROM training_round"))
   self.assertIsNone(training.save_round(db,'series',2,'',(),follow=True))
   self.assertEqual(list(db.execute("SELECT id FROM training_round")),before)

 def test_returning_to_the_automatic_cover_cancels_the_signal(self):
  from hosting.series_rounds import cover_examples
  self.server.uploads.close()
  admin=self.server.admin
  admin.scene_run()
  card=admin.stack_list()['stacks'][0]
  original=next(p['id'] for p in card['photos'] if p['shown'])
  alternate=next(p['id'] for p in card['photos'] if not p['shown'])
  with opened(admin.store.db) as db:
   admin.stack_cover(card['id'],alternate)
   admin.stack_cover(card['id'],original)
   self.assertEqual(cover_examples(db),[])
   self.assertEqual(db.execute('SELECT cover FROM photo_stacks WHERE id=?',(card['id'],)).fetchone()[0],original)

 def test_repeated_cover_changes_leave_one_current_signal(self):
  admin=self.server.admin
  self.server.uploads.close()
  admin.scene_run()
  card=admin.stack_list()['stacks'][0]
  keys=[p['id'] for p in card['photos']]
  keys.sort(key=lambda k:next(p['shown'] for p in card['photos'] if p['id']==k))
  for i in range(11):
   admin.stack_cover(card['id'],keys[i%2])
  with opened(admin.store.db) as db:
   self.assertEqual(db.execute("SELECT count(*) FROM training_answer WHERE module='series' AND undone IS NULL").fetchone()[0],1)
   self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='run' AND module='series'").fetchone()[0],0)

 def test_undo_also_withdraws_the_signal_for_this_choice(self):
  admin=self.server.admin
  admin.actor.name='Sky'
  admin.scene_run()
  card=admin.stack_list()['stacks'][0]
  with opened(admin.store.db) as db:
   for action in ('hide','separate','hide'):
    admin.stack_decide(card['id'],action)
    choice=db.execute('SELECT max(id) FROM event_series_choices').fetchone()[0]
    def count():
     return db.execute("SELECT count(*) FROM training_answer WHERE module='series' AND signal IS NOT NULL AND undone IS NULL").fetchone()[0]
    self.assertEqual(count(),1)
    admin.event_series_change(card['event'],dict(choice=choice),undo=True)
    self.assertEqual(count(),0)
    self.assertEqual(admin.hidden_ids(),set())

 def test_stack_updates_take_snapshot_outside_the_writer(self):
  admin=self.server.admin
  admin.scene_run()
  card=admin.stack_list()['stacks'][0]
  other=next(p['id'] for p in card['photos'] if not p['shown'])
  prior=admin.store.events
  updates=[]
  def publish():
   if not updates:
    with opened(admin.store.db,timeout=.1) as peer:
     peer.execute("INSERT OR REPLACE INTO photo_quality VALUES('other-frame',.5)")
    updates.append(True)
   return prior()
  with patch.object(admin.store,'events',publish):
   admin.stack_cover(card['id'],other)
   self.assertTrue(updates)
   updates.clear()
   admin.stack_decide(card['id'],'separate')
   self.assertTrue(updates)
   with self.assertRaises(LookupError):admin.stack_cover(card['id'],other)

 def test_one_stack_action_one_signal_and_no_training_from_unrelated_hides(self):
  from contextlib import closing
  from hosting import series_rounds as series
  admin=self.server.admin
  self.login()
  admin.scene_run()
  stacks=admin.stack_list()['stacks']
  self.hide(['photo-a'])
  with closing(admin.store.connect()) as db:
   def signals():return list(db.execute("SELECT answer FROM training_answer WHERE module='series' AND signal IS NOT NULL"))
   self.assertEqual(signals(),[])
   ident=stacks[0]['id']
   next_cover=next(p['id'] for p in stacks[0]['photos'] if not p['shown'])
   admin.stack_cover(ident,next_cover)
   admin.stack_cover(ident,next_cover)
   self.assertEqual(signals(),[('cover',)])
   examples=series.cover_examples(db)
   self.assertEqual(len(examples),1)
   self.assertEqual(examples[0]['cover'],next_cover)
   shifts=series.preference(examples,{}, {next_cover:True})
   self.assertFalse(any(shifts))
   admin.stack_decide(ident,'separate')
   admin.stack_decide(stacks[1]['id'],'hide')
   self.assertCountEqual(signals(),[('cover',),('different',),('compact',)])
   self.assertEqual(db.execute('SELECT count(*) FROM event_series_choices').fetchone()[0],2)
   self.assertEqual(len(series.cover_examples(db)),1)

 def test_compact_first_reuses_stacks_and_undo_restores_the_original_partition(self):
  self.assertEqual(self.request('/api/admin/stacks/compact',{})[0],401)
  self.login();admin=self.server.admin
  with self.server.store.connect() as db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('earlier','trip-2014','frame-2014-0','frame-2014-1','initial')")
  preview=admin.scene_run(apply=False)
  self.assertEqual((preview['stacked'],preview['tucked'],preview['replaced']),(2,3,1),preview)
  self.assertIsNone(self.request(self.queue)[1]['compact'])
  self.assertEqual(self.request('/api/admin/stacks/compact',{})[0],200)
  for _ in range(100):
   state=self.request('/api/admin/stacks/compact')[1]
   if not state['busy']:break
   time.sleep(.025)
  self.assertEqual(state,{'busy':False,**preview})
  q=self.request(self.queue)[1];self.assertEqual(q['open'],0);self.assertEqual(q['compact']['tucked'],3)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute('SELECT count(*) FROM event_series_choices').fetchone()[0],0)
  first=self.request('/api/admin/stacks')[1]
  self.assertEqual(first['tucked'],4)
  self.assertEqual(admin.scene_run()['tucked'],0)
  self.assertEqual(self.request('/api/admin/stacks/undo',{'batch':first['last']['batch']})[1]['restored'],1)
  self.assertEqual(self.request('/api/admin/stacks')[1]['tucked'],1)
  self.assertEqual(len(self.request('/api/library/year/2014')[1]['events'][0]['photos']),3)
 def test_manual_choices_take_priority_and_a_stale_plan_is_refused(self):
  self.login();admin=self.server.admin
  def race(pos,n):
   if pos==1:
    with self.server.store.connect() as db:db.execute("INSERT INTO favourites(photo,at) VALUES('frame-2014-2','now')")
  with self.assertRaises(FileExistsError):admin.scene_run(progress=race)
  self.assertEqual(self.request('/api/admin/stacks')[1]['total'],0)
  r=admin.scene_run()
  self.assertEqual(r['tucked'],3)
  self.assertEqual(self.request(self.queue)[1]['open'],0)
  listing=self.request('/api/admin/stacks')[1]
  card=next(s for s in listing['stacks'] if s['event']=='trip-2026')
  other=next(p['id'] for p in card['photos'] if not p['shown'])
  self.assertEqual(self.request('/api/admin/stacks/cover',{'stack':card['id'],'photo':other})[0],200)
  result=admin.stack_undo(listing['last']['batch'])
  self.assertEqual((result['removed'],len(result['skipped'])),(1,1))
  self.assertEqual(self.request('/api/admin/stacks/decide',{'stack':card['id'],'action':'separate'})[0],200)
  self.assertEqual(admin.scene_run()['tucked'],1)  # Only the untouched earlier group was undone.
  self.assertEqual(self.request('/api/library/year/2026')[1]['events'][0].get('stacks',[]),[])
 def test_series_rounds_count_only_ten_new_album_choices_once(self):
  self.login();admin=self.server.admin
  admin.scene_run()
  def record(n,source='album'):
   with admin.store.connect() as db:
    db.executemany("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES('sample','[]','','different','',0,'test',?)",[(source,)]*n)
  record(9);record(1,'event')
  self.assertEqual(self.request(self.queue)[1]['compact']['newAnswers'],9)
  record(1)
  self.assertEqual(admin.scene_run()['rounds'],1)
  self.assertEqual(admin.scene_run()['rounds'],1)
  record(10)
  self.assertEqual(admin.scene_run()['rounds'],2)

 def test_rejected_series_model_is_reported_to_admin(self):
  from hosting.uploads import SEVERAL_DEFAULT
  self.login()
  admin=self.server.admin
  with patch('hosting.uploads.scene_model',return_value=dict(SEVERAL_DEFAULT,fallback=True)):
   self.assertTrue(admin.scene_run()['fallback'])
   item=next(m for m in self.request('/api/admin/training')[1]['modules'] if m['module']=='series')
   self.assertTrue(item['fallback'])
   self.assertTrue(admin.stack_run(apply=False)['fallback'])
   admin.stack_undo(admin.stack_list()['last']['batch'])
   def fallback():
    return next(m['fallback'] for m in self.request('/api/admin/training')[1]['modules'] if m['module']=='series')
   self.assertTrue(fallback())
   admin.stack_run()
   self.assertTrue(fallback())
  with patch.object(admin,'several_model',return_value=SEVERAL_DEFAULT):
   admin.stack_run(apply=False)
   self.assertTrue(fallback())
   admin.stack_run()
   self.assertFalse(fallback())

 def test_different_moments_stay_decided_without_teaching_frame_count(self):
  self.login();admin=self.server.admin
  with patch('hosting.uploads.several_probability',return_value=.55):
   r=admin.scene_run()
  self.assertEqual((r['pending'],r['settled']),(2,0))
  q=self.request(self.queue)[1];g=q['series'][0]
  answer={'event':g['event'],'series':g['id'],'keep':[f['id'] for f in g['photos']],'different':True}
  self.assertEqual(self.request(self.queue+'/decide',answer)[0],200)
  self.assertEqual(self.request(self.queue+'/decide',answer)[0],409)
  self.assertEqual(self.request(self.queue)[1]['compact']['newAnswers'],1)
  r=admin.scene_run()
  self.assertEqual((r['answers'],r['stacked']),(0,1))
  self.assertEqual(self.request(self.queue)[1]['open'],0)
 def test_diverse_covers_and_scene_boundaries(self):
  from hosting.uploads import scene_candidates,scene_partition,scene_model,several_probability,SEVERAL_DEFAULT
  photos=[{'id':str(i),'date':f'2020-06-02T10:00:0{i}','people':['Ben']} for i in range(6)]
  ids=[p['id'] for p in photos]
  fp={k:{'hash':'a'*16,'rgb':[110]*768,'ratio':1} for k in ids}
  quality={k:10 for k in ids}
  details={k:(.2 if int(k)<3 else .6,.5,.3,(0,)*120) for k in ids}
  details['5']=(.6,.5,.3,(80,)*120)
  groups=scene_partition(ids,fp,details,quality,{'0'},.45)
  self.assertEqual(len(groups),3);self.assertEqual(sorted(sum(groups,[])),ids)
  self.assertEqual(groups[0][0],'0')
  photos[-1]['date']='2020-06-03T10:00:00'
  photos[-2].update(lat=30.,lon=30.)
  for p in photos[:4]:p.update(lat=10.,lon=10.)
  self.assertEqual(list(scene_candidates(photos,fp)),[ids[:4]])
  f=[2,10,10,20,20,1,1]
  self.assertGreater(several_probability(scene_model([(f,True)]),f),several_probability(SEVERAL_DEFAULT,f))
 def test_photo_stacks_apply_review_undo_and_withdraw(self):
  self.login();admin=self.server.admin
  # Only close pre-cutoff pairs from the live finder can be installed.
  pending=[]
  for year in (2014,2026):
   event='trip-'+str(year);url='/api/admin/event-series/'+event+'?match=wider'
   triple=self.request(url)[1]['series'][0]
   self.request('/api/admin/events/'+event,{'revision':0,'hiddenPhotos':[triple['photos'][2]['id']]})
   pair=self.request(url)[1]['series'][0];a,b=[p['id'] for p in pair['photos']]
   pending.append({'event':event,'id':pair['id'],'cover':b,'alternate':a})
  item=pending[0];event=item['event'];url='/api/admin/event-series/'+event+'?match=wider'
  def stacks():return self.request('/api/library/year/2014')[1]['events'][0].get('stacks',[])
  self.assertEqual(admin.import_stacks(pending,'test',2026),{'eligible':1,'skipped':1,'existing':0})
  self.assertEqual(stacks(),[])
  self.assertEqual(admin.import_stacks(pending,'test',2026,apply=True)['added'],1)
  self.assertEqual(admin.import_stacks(pending,'test',2026,apply=True)['existing'],1)
  self.assertEqual(stacks(),[{'id':item['id'],'cover':item['alternate'],'alternate':item['cover'],'photos':[item['alternate'],item['cover']]}])
  self.assertEqual(len(self.request('/api/library/year/2014')[1]['events'][0]['photos']),2)
  self.assertEqual(self.request(self.queue)[1]['open'],1)
  self.assertEqual(self.request(url)[1]['open'],0)
  g=self.request(url+'&focus='+item['id'])[1]['series'][0]
  self.assertTrue(all(p['keep'] for p in g['photos']))
  self.request('/api/admin/event-series/'+event+'/decide?match=wider',{'series':g['id'],'keep':[p['id'] for p in g['photos']],'different':True})
  self.assertEqual(stacks(),[])
  last=self.request(url)[1]['undo'];self.assertEqual(self.request('/api/admin/event-series/'+event+'/undo?match=wider',{'choice':last})[0],200)
  self.assertEqual(len(stacks()),1)
  year=self.request('/api/library/year/2014')[1]['events'][0]
  revision=self.server.store.all()[event]['revision']
  self.request('/api/admin/events/'+event,{'revision':revision,'hiddenPhotos':year['hiddenPhotos']+[item['cover']]})
  self.assertEqual(stacks(),[])
  with self.server.store.connect() as db:db.execute('DELETE FROM photo_stacks WHERE batch=?',('test',))
  self.assertEqual(len(self.request('/api/library/year/2014')[1]['events'][0]['photos']),1)
 def test_automatic_stacks_show_one_photo_hide_nothing_and_can_be_corrected(self):
  self.assertEqual(self.request('/api/admin/stacks')[0],401)
  self.assertEqual(self.request('/api/admin/stacks/run',{})[0],401)
  self.login()
  def event(year):return self.request(f'/api/library/year/{year}')[1]['events'][0]
  first=self.request('/api/admin/stacks/run',{})[1]
  self.assertEqual((first['stacked'],first['photos'],first['more']),(2,6,False))
  # A whole run can be taken back, and run again.
  self.assertEqual(self.request('/api/admin/stacks/undo',{'batch':first['batch']})[1]['removed'],2)
  self.assertEqual(event(2014).get('stacks',[]),[])
  self.assertEqual(self.request('/api/admin/stacks/run',{})[1]['stacked'],2)
  self.assertEqual(self.request('/api/admin/stacks/run',{})[1]['stacked'],0)
  # Nothing is hidden: the event keeps its three photos, one stack stands for them, and the event cover is the shown photo.
  shown=event(2014);stack=shown['stacks'][0]
  self.assertEqual((len(shown['photos']),len(stack['photos']),stack['cover']),(3,3,shown['cover']))
  self.assertEqual(self.request(self.queue)[1]['open'],0)
  listing=self.request('/api/admin/stacks')[1]
  self.assertEqual((listing['total'],listing['tucked'],len(listing['stacks'])),(2,4,2))
  # Another photo can be shown instead; a photo from outside the stack cannot.
  card=next(s for s in listing['stacks'] if s['event']=='trip-2014');other=next(p['id'] for p in card['photos'] if not p['shown'])
  self.assertEqual(self.request('/api/admin/stacks/cover',{'stack':card['id'],'photo':other})[0],200)
  self.assertEqual(event(2014)['stacks'][0]['cover'],other)
  self.assertNotEqual(self.request('/api/admin/stacks/cover',{'stack':card['id'],'photo':'frame-2026-0'})[0],200)
  self.assertEqual(self.request('/api/admin/stacks?focus='+card['id'])[1]['stacks'][0]['id'],card['id'])
  # "Show all separately" ends the stack for good; "Hide the others" keeps the shown photo only.
  self.assertEqual(self.request('/api/admin/stacks/decide',{'stack':card['id'],'action':'separate'})[1]['hidden'],0)
  self.assertEqual((event(2014).get('stacks',[]),len(event(2014)['photos'])),([],3))
  self.assertEqual(self.request('/api/admin/stacks/run',{})[1]['stacked'],0)
  self.assertNotEqual(self.request('/api/admin/stacks/decide',{'stack':card['id'],'action':'separate'})[0],200)
  late=next(s for s in self.request('/api/admin/stacks')[1]['stacks'] if s['event']=='trip-2026')
  self.assertEqual(self.request('/api/admin/stacks/decide',{'stack':late['id'],'action':'hide'})[1]['hidden'],2)
  self.assertEqual([p['id'] for p in event(2026)['photos']],[p['id'] for p in late['photos'] if p['shown']])
  self.assertEqual(self.request('/api/admin/stacks')[1]['total'],0)
  with self.server.store.connect() as db:
   actions=[r[0] for r in db.execute("SELECT action FROM admin_log WHERE kind='series' ORDER BY id")]
   self.assertEqual(db.execute("SELECT count(*) FROM event_series_choices WHERE source='stack'").fetchone()[0],2)
  self.assertEqual([a for a in actions if a.startswith('stack')],['stack-auto','stack-undo','stack-auto','stack-cover'])
 def test_all_years_reopens_standard_and_respects_pilot_and_prior_visibility(self):
  self.assertEqual(self.request(self.queue)[0],401)
  self.login()
  older=['frame-2014-'+str(n) for n in range(3)]
  newer=['frame-2026-'+str(n) for n in range(3)]
  with self.server.store.connect() as db:
   db.execute("INSERT INTO series(id,event,photos,state,created_at,kept) VALUES(?,?,?,'done','',?)",
              ('old-main','trip-2026',json.dumps(newer),json.dumps(newer)))
   # Rows saved before the upgrade retain the event pilot decisions.
   db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at) VALUES(?,?,?,'series-different','',0,'')",
              ('trip-2014',json.dumps(older),json.dumps(older)))
  self.assertEqual(self.request('/api/admin/events/trip-2026',{'hiddenPhotos':newer[-1:],'revision':0})[0],200)
  q=self.request(self.queue)[1];self.assertEqual(q['open'],1)
  group=q['series'][0]
  self.assertEqual(group['event'],'trip-2026')
  self.assertEqual([p['id'] for p in group['photos'] if p['keep']],newer[:2])
  choice={'event':group['event'],'series':group['id'],'keep':newer[:1]}
  self.assertEqual(self.request(self.queue+'/decide',choice)[0],200)
  self.assertEqual(self.request(self.queue+'/decide',choice)[0],409)
  done=self.request(self.queue+'?refresh=1')[1];self.assertEqual(done['open'],0)
  event='/api/admin/event-series/trip-2026?match=wider'
  self.assertEqual(self.request(event)[1]['open'],0)
  self.assertEqual(self.request(self.queue+'/undo',done['undo'])[0],200)
  self.assertEqual(self.request(self.queue)[1]['open'],1)
  self.assertEqual([p['id'] for p in self.request(event)[1]['series'][0]['photos']],newer[:2])
  self.assertEqual(self.request('/api/admin/event-series/trip-2026/decide?match=wider',
                                {**choice,'keep':newer[:2],'different':True})[0],200)
  self.assertEqual(self.request(self.queue)[1]['open'],0)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute("SELECT state FROM series WHERE id='old-main'").fetchone()[0],'done')
 def test_new_event_standard_choice_is_also_respected_in_main(self):
  self.login();url='/api/admin/event-series/trip-2014'
  group=self.request(url)[1]['series'][0]
  ids=[p['id'] for p in group['photos']]
  self.assertEqual(self.request(url+'/decide',{'series':group['id'],'keep':ids,'different':True})[0],200)
  self.assertEqual(self.request(self.queue)[1]['open'],1)
  self.assertEqual(self.request(url+'?match=wider')[1]['open'],0)
 def test_review_later_crosses_years_and_manual_edits_invalidate_cached_groups(self):
  self.login();q=self.request(self.queue)[1]
  self.assertEqual(q['open'],2);self.assertEqual(q['series'][0]['event'],'trip-2026')
  following=self.request(self.queue+'?focus='+q['next'])[1]
  self.assertEqual(following['series'][0]['event'],'trip-2014')
  self.assertEqual(following['next'],q['series'][0]['id'])
  self.assertEqual(self.request('/api/admin/events/trip-2014',{'deleted':True,'revision':0})[0],200)
  self.assertEqual(self.request(self.queue)[1]['open'],1)
  group=q['series'][0]
  self.assertEqual(self.request('/api/admin/events/trip-2026',{'hiddenPhotos':['frame-2026-2'],'revision':0})[0],200)
  self.assertEqual(self.request(self.queue+'/decide',{'event':group['event'],'series':group['id'],'keep':[]})[0],409)
  self.assertEqual(len(self.request(self.queue)[1]['series'][0]['photos']),2)

class HiddenCoverTests(AdminBase):
 """The same photo represents a three-frame stack and its event."""
 uploads=True
 extra_events=AllYearsSeriesTests.extra_events
 def setUp(self):
  super().setUp()
  self.server.uploads.rebuild_index()
  self.login()
  status,result=self.request('/api/admin/stacks/run',{})
  self.assertEqual(status,200,result)
  self.cookie=''  # Read and hide as an ordinary album visitor.
  def event():
   status,year=self.request('/api/library/year/2014')
   self.assertEqual(status,200,year)
   return next(e for e in year['events'] if e['id']=='trip-2014')
  before=event()
  stack,=before['stacks']
  self.assertEqual(stack['cover'],before['cover'])
  self.assertCountEqual(stack['photos'],[p['id'] for p in before['photos']])
  self.remaining=set(stack['photos'])-{stack['cover']}
  self.assertEqual(len(self.remaining),2)
  status,result=self.request('/api/admin/events/trip-2014',{'revision':0,'hiddenPhotos':[stack['cover']]})
  self.assertEqual(status,200,result)
  self.after=event()
 def test_event_immediately_uses_a_visible_cover(self):
  self.assertCountEqual([p['id'] for p in self.after['photos']],self.remaining)
  self.assertIn(self.after['cover'],self.remaining)
  for stack in self.after.get('stacks',[]):
   self.assertCountEqual(stack['photos'],self.remaining)
   self.assertEqual({stack['cover'],stack['alternate']},self.remaining)
 def test_two_visible_frames_stay_stacked_with_a_new_cover(self):
  self.assertEqual(len(self.after.get('stacks',[])),1)

class LargeStackTests(AdminBase):
 uploads=True
 def extra_events(self,photos):
  frames=[{**photos[0],'id':f'frame-{n}','date':f'2014-08-01T10:00:{n:02d}'} for n in range(12)]
  return [{'id':'trip','title':'Park','start':'2014-08-01','end':'2014-08-01','photos':frames,'cover':frames[0]['id']}]
 def test_saved_choice_returns_and_hidden_members_never_show(self):
  self.server.uploads.rebuild_index()
  order=[f'frame-{n}' for n in reversed(range(12))]
  with sqlite3.connect(self.root/'edits.sqlite3') as db:
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,members,batch) VALUES('stack','trip',?,?,?,'example')",(order[0],order[1],json.dumps(order)))
  self.login()
  self.assertEqual(self.request('/api/admin/stacks/cover',{'stack':'stack','photo':order[4]})[0],200)
  self.cookie=''
  def current():
   year=self.request('/api/library/year/2014')[1]
   return next(e for e in year['events'] if e['id']=='trip')
  saved,=current()['stacks']
  self.assertEqual(saved['cover'],order[4])
  for rev,n in enumerate((1,3,11)):
   remaining=saved['photos'][n:]
   code,res=self.request('/api/admin/events/trip',{'revision':rev,'hiddenPhotos':saved['photos'][:n]})
   self.assertEqual(code,200,res)
   now=current()
   self.assertCountEqual([p['id'] for p in now['photos']],remaining)
   if len(remaining)==1:self.assertFalse(now.get('stacks'))
   else:
    self.assertEqual(now['stacks'],[{**saved,'cover':remaining[0],'alternate':remaining[1],'photos':remaining}])
  self.login()
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':saved['photos'][:11]})[0],200)
  self.cookie=''
  self.assertEqual(current()['stacks'],[saved])

class AdminUploadTests(AdminBase):
 uploads=True
 def test_upload_checks_use_members_changed_on_the_admin_page(self):
  import hosting.uploads as uploads
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  self.assertNotIn('nora',uploads.MEMBERS)
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Нора'},'aliases':['Anna S.']}]});self.assertEqual(status,200,r)
  self.assertEqual(uploads.MEMBERS['nora'],'Нора');self.assertEqual(uploads.family({'people':['anna s.']}),['nora'])
 def publish_upload(self):
  from test_uploads import photo
  store=self.server.uploads;store.ocr_function=lambda p:{'suspected':False,'reason':''};store.available=True
  b=store.create({'title':'','place':'','target':'event','kind':'day'})['id'];content=photo(7);i=store.receive(b,'x','f.jpg',io.BytesIO(content),len(content))['id'];store.process_one();checked(store,b)
  store.rebuild_index();checked(store,b);store.publish(b,{'photos':[{'id':i,'members':['ben'],'date':'2020-05-02T12:00:00','differentPhoto':True}]});return i
 def test_busy_background_does_not_block_admission_or_publish_private_details(self):
  from test_uploads import photo
  import threading
  store=self.server.uploads
  begun,release=threading.Event(),threading.Event()
  def handler(part):
   begun.set()
   if not release.wait(12):raise TimeoutError
   return lambda db:None
  original=store.processing_handlers['documents']
  class Slow:
   uses_model=False  # Slow bookkeeping, no model slot needed.
   def __getattr__(self,key):return getattr(original,key)
   def __call__(self,part):return handler(part)
  store.processing_handlers['documents']=Slow()
  try:
   self.publish_upload()
   store.wake.set()
   self.assertTrue(begun.wait(6))
   api='/api/admin/processing'
   self.assertEqual(self.request(api)[0],401)
   self.login()
   self.assertEqual(self.request(api),(200,{'working':1,'queued':4}))
   batch=store.create({'title':'','place':'','target':'event','kind':'day'})['id']
   content=photo(19)
   seen=threading.Event()
   def read(path):
    seen.set()
    return {'suspected':False,'reason':''}
   store.ocr_function=read
   store.receive(batch,'second','other.jpg',io.BytesIO(content),len(content))
   self.assertTrue(seen.wait(6))
   self.assertFalse(store.index_error)
  finally:release.set()

 def test_upload_and_background_model_share_one_slot_outside_writes(self):
  from contextlib import closing
  from hosting import processing
  from test_uploads import photo
  store=self.server.uploads
  begun,release,read=threading.Event(),threading.Event(),threading.Event()
  entered=[]
  yielded=threading.Event()
  process=store.process_one
  def observe_admission():
   result=process()
   if begun.is_set() and not result:
    with closing(self.server.store.connect()) as db:
     if db.execute("SELECT 1 FROM upload_files WHERE status='queued'").fetchone():yielded.set()
   return result
  store.process_one=observe_admission
  def compute(part):
   entered.append(('worker',store.model_slot.locked()))
   begun.set()
   if not release.wait(12):raise TimeoutError
   return lambda db:None
  def admit(path):
   entered.append(('admission',release.is_set()))
   read.set()
   return {'suspected':False,'reason':''}
  store.ocr_function=admit
  store.available=True
  store.processing_handlers['faces']=compute
  with closing(self.server.store.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   processing.enqueue(db,'index-new','faces','overlap','1',['photo-a'])
  store.wake.set()
  try:
   self.assertTrue(begun.wait(6))
   batch=store.create({'title':'','place':'','target':'event','kind':'day'})['id']
   content=photo(19)
   store.receive(batch,'second','other.jpg',io.BytesIO(content),len(content))
   with closing(self.server.store.connect()) as db:
    db.execute('BEGIN IMMEDIATE')
    db.rollback()
   self.assertTrue(yielded.wait(6))
   self.assertFalse(read.is_set())
   with closing(self.server.store.connect()) as db:
    self.assertEqual(db.execute("SELECT status FROM upload_files WHERE batch=?",(batch,)).fetchone()[0],'queued')
  finally:release.set()
  self.assertTrue(read.wait(6))
  self.assertEqual(entered,[('worker',True),('admission',True)])

 def test_admin_progress_tracks_last_stage_without_photo_ids(self):
  from contextlib import closing
  from hosting import processing
  self.server.uploads.processing_handlers.clear()
  ident=self.publish_upload()
  self.login()
  def status():
   code,result=self.request('/api/admin/imports/progress')
   self.assertEqual(code,200)
   self.assertNotIn(ident,str(result))
   return result['processing']
  with closing(self.server.store.connect()) as db:
   for index,stage in enumerate(processing.STAGES):
    current=status()
    self.assertEqual(current['state'],'processing')
    self.assertEqual([(r['module'],r['done'],r['total']) for r in current['stages']],
                     [(m,0,1) for m in processing.STAGES[index:]])
    part=processing.take(db,processing.STAGES)
    self.assertEqual(part.module,stage)
    self.assertTrue(processing.finish(db,part,lambda db:None))
   self.assertEqual(processing.progress(db),{'done':len(processing.STAGES)})
  final=status()
  self.assertEqual(final['state'],'complete')
  self.assertEqual(final['stages'],[])
  self.assertEqual((final['fileErrors'],final['waitingReview']),(0,0))

 def test_published_upload_queues_ordered_work_once(self):
  self.server.uploads.processing_handlers.clear()
  from hosting import processing
  ident=self.publish_upload()
  with self.server.store.connect() as db:
   self.assertEqual(processing.progress(db),{'queued':5})
   db.execute('BEGIN IMMEDIATE')
   processing.published(db,[ident])
   db.commit()
   for stage in processing.STAGES:
    part=processing.take(db,processing.STAGES)
    self.assertEqual((part.module,part.photos),(stage,('upload-'+ident,)))
    self.assertTrue(processing.finish(db,part,lambda db:None))
   self.assertEqual(processing.progress(db),{'done':5})
 def test_hidden_upload_kept_out_of_public_and_deleted_for_good(self):
  i=self.publish_upload();pid='upload-'+i
  self.assertEqual(self.request(f'/api/upload-media/{i}/thumb',raw=True)[0],200)
  self.hide([pid])
  year=self.request('/api/library/year/2020')[1]['events'][0];self.assertNotIn(pid,[p['id'] for p in year['photos']]);self.assertEqual(year['hiddenPhotos'],[pid])
  self.assertEqual(self.request(f'/api/upload-media/{i}/thumb')[0],404)
  self.login();listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['years'][0]['events'][0]['photos'][0]['kind'],'upload')
  self.assertEqual(self.request(f'/api/admin/media/{pid}/thumb',raw=True)[0],200)
  status,d=self.request('/api/admin/delete',{'photo':pid,'confirm':pid});self.assertEqual(status,200);self.assertFalse(d['filesKept'])
  self.assertFalse(any((self.server.uploads.root/'images').glob(i+'-*')))
  self.assertEqual(self.server.uploads.batch(self.server.uploads.list_batches()[0]['id'])['files'][0]['status'],'deleted')
  self.assertNotIn(pid,[p['id'] for e in self.server.uploads.events() for p in e['photos']])
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],[])
  self.assertEqual(self.request('/api/admin/album-deletions')[1],{'photos':[]})
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':[pid],'revision':2})[0],200)
 def upload(self,content,name='again.jpg'):
  store=self.server.uploads;b=store.create({'title':'Again','place':'','kind':'day'})['id']
  i=store.receive(b,name.replace('.','-'),name,io.BytesIO(content),len(content))['id'];store.process_one();checked(store,b)
  return b,i,next(f for f in store.batch(b)['files'] if f['id']==i)
 def test_deleted_upload_cannot_come_back(self):
  # upload -> publish -> hide -> delete for good -> upload again: not publishable.
  from test_uploads import photo
  from PIL import Image
  i=self.publish_upload();pid='upload-'+i;self.hide([pid]);self.login()
  self.assertEqual(self.request('/api/admin/delete',{'photo':pid,'confirm':pid})[0],200)
  b,j,f=self.upload(photo(7));self.assertEqual(f['status'],'removed');self.assertEqual(f['removedAs'],pid)
  self.assertFalse(any((self.server.uploads.root/'images').glob(j+'-*')))
  with self.assertRaisesRegex(ValueError,'deleted from the album for good'):
   self.server.uploads.publish(b,{'photos':[{'id':j,'members':['ben'],'date':'2020-05-02T12:00:00','differentPhoto':True,'notDocument':True}]})
  # A re-saved copy (different bytes, same picture) is caught by the pixel fingerprint.
  out=io.BytesIO();Image.open(io.BytesIO(photo(7))).save(out,'JPEG',quality=70)
  f=self.upload(out.getvalue(),'resaved.jpg')[2];self.assertEqual(f['status'],'removed')
  # A different picture is still accepted.
  self.assertIn(self.upload(photo(2),'other.jpg')[2]['status'],('ready','similar'))
 def test_copy_checked_before_deletion_cannot_be_published_after(self):
  from test_uploads import photo
  i=self.publish_upload();pid='upload-'+i
  store=self.server.uploads;b=store.create({'title':'Copy','place':'','kind':'day'})['id']
  # Same picture re-saved, checked as "similar" while the original was still in the album.
  from PIL import Image
  out=io.BytesIO();Image.open(io.BytesIO(photo(7))).save(out,'JPEG',quality=70);content=out.getvalue()
  j=store.receive(b,'c','c.jpg',io.BytesIO(content),len(content))['id'];store.process_one();checked(store,b)
  self.assertEqual(store.batch(b)['files'][0]['status'],'similar')
  self.hide([pid]);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':pid,'confirm':pid})[0],200)
  with self.assertRaisesRegex(ValueError,'deleted from the album for good'):
   store.publish(b,{'photos':[{'id':j,'members':['ben'],'date':'2020-05-02T12:00:00','differentPhoto':True}]})
 def test_archive_photo_hidden_for_good_cannot_be_uploaded_again(self):
  store=self.server.uploads;store.ocr_function=lambda p:{'suspected':False,'reason':''};store.available=True;store.rebuild_index()
  self.hide(['photo-a']);self.login()
  status,d=self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'});self.assertEqual(status,200);self.assertTrue(d['filesKept'])
  self.assertTrue((self.root/'media/a.jpg').exists())
  f=self.upload((self.root/'media/a.jpg').read_bytes())[2];self.assertEqual((f['status'],f['removedAs']),('removed','photo-a'))
 def test_restore_upload_makes_it_public_again(self):
  i=self.publish_upload();pid='upload-'+i;self.hide([pid]);self.login()
  self.assertEqual(self.request('/api/admin/restore',{'photo':pid})[0],200)
  self.assertEqual(self.request(f'/api/upload-media/{i}/thumb',raw=True)[0],200)
  self.assertIn(pid,[p['id'] for p in self.request('/api/library/year/2020')[1]['events'][0]['photos']])
class AdminSharedPhotoTests(AdminBase):
 # A weekly group or joined trip refers to the same photos as the original event.
 uploads=True
 def extra_events(self,photos):return [{'id':'week','title':'Week','place':'','start':'2020-05-01','end':'2020-05-02','cover':'photo-a','photos':photos[:2]}]
 def test_year_list_counts_match_year_page(self):
  # Photo hidden in one event is left out of every event on the year page; the year list must count it the same way.
  self.hide(['photo-a'])
  year=self.request('/api/library/year/2020')[1]['events']
  shown=sum(len(e['photos']) for e in year if not e.get('deleted'))
  self.assertEqual(shown,3)
  entry=self.request('/api/library')[1]['years'][0]
  self.assertEqual((entry['year'],entry['photos'],entry['events']),('2020',shown,2))
  self.assertEqual(sum(n for groups in entry['facets'].values() for n in groups.values()),shown)
  self.assertEqual(sum(entry['places'].values()),shown)
@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class HiddenFollowsPhotoTests(AdminBase):
 # A hidden photo must stay hidden when it is moved, merged or absorbed into another event.
 uploads=True
 def new_event(self,seed,title='Day',*,hour=12):
  from test_uploads import photo
  store=self.server.uploads;store.ocr_function=lambda p:{'suspected':False,'reason':''};store.available=True
  b=store.create({'title':title,'place':'','target':'','kind':'day'})['id'];content=photo(seed);i=store.receive(b,'x'+str(seed),'f.jpg',io.BytesIO(content),len(content))['id'];store.process_one();checked(store,b)
  checked(store,b)
  event=store.publish(b,{'photos':[{'id':i,'members':['ben'],'date':f'2020-05-02T{hour:02d}:00:00','differentPhoto':True}]})['eventId'];return event,'upload-'+i
 def hide_in(self,event,ids):
  status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':ids,'revision':0});self.assertEqual(status,200,d)
 def visible(self):return {p['id'] for e in self.request('/api/library/year/2020')[1]['events'] if not e.get('deleted') for p in e['photos']}
 def listed(self):return {p['id'] for y in self.request('/api/admin/hidden')[1]['years'] for e in y['events'] for p in e['photos']}
 def check_hidden_then_restore(self,pid):
  self.assertNotIn(pid,self.visible())
  self.assertEqual(self.request('/api/upload-media/'+pid.removeprefix('upload-')+'/thumb')[0],404)
  self.login();self.assertIn(pid,self.listed())
  self.assertEqual(self.request('/api/admin/restore',{'photo':pid})[0],200)
  self.assertIn(pid,self.visible())
 def test_name_recipe_round_trip_and_literal_rename_survives_regroup(self):
  from hosting.shared_edits import store_suggestion
  u=self.server.uploads
  target='uploaded-event-week-example'
  source,photo=self.new_event(1)
  old='Family day · 2 May 2020'
  u.move_photos(source,target,[photo],title=old)
  def raw():
   return next(e for e in u.events() if e['id']==target)
  def public():
   return next(e for e in self.request('/api/library/year/2020')[1]['events'] if e['id']==target)
  def suggest(revision):
   record=raw()
   with self.server.store.connect() as db:
    db.execute('BEGIN IMMEDIATE')
    return store_suggestion(db,record,proposal,revision)
  proposal={'title':'Family day','titleUk':'Родинний день','recipe':{'pattern':'plain','wording':0,'slots':{'place':['Family day','Родинний день']}}}
  self.assertTrue(suggest(0))
  self.assertFalse(suggest(1))
  with self.assertRaises(FileExistsError):suggest(0)
  event=public()
  self.assertEqual((event['title'],event['titleUk'],event['titleSource']),('Family day','Родинний день','auto'))
  self.assertNotIn('titleRecipe',event)
  route='/api/admin/events/'+target
  self.assertEqual(self.request(route,{'revision':1,'titleSource':'auto'})[0],400)
  self.assertEqual(self.request(route,{'revision':1,'titleRecipe':proposal['recipe']})[0],400)
  status,saved=self.request(route,{'revision':1,'notes':'A day to remember'})
  self.assertEqual(status,200)
  self.assertNotIn('titleRecipe',saved)
  with self.server.store.connect() as db:
   saved=json.loads(db.execute('SELECT payload FROM edits WHERE id=?',(target,)).fetchone()[0])
   self.assertEqual(saved['titleRecipe'],proposal['recipe'])
  restarted=Store(self.root,self.root/'edits.sqlite3').all()[target]
  self.assertNotIn('titleRecipe',restarted)
  self.assertEqual(restarted['titleUk'],proposal['titleUk'])
  # A human can type the exact legacy title. The marker must still win.
  self.assertEqual(self.request(route,{'revision':2,'title':old})[0],200)
  self.assertFalse(suggest(3))
  self.assertEqual(self.request(route,{'revision':2,'title':'Out of date'})[0],409)
  source,photo=self.new_event(2)
  u.move_photos(source,target,[photo],title='Regrouped')
  source,photo=self.new_event(4)
  u.absorb_event(source,target,title='New week')
  again=public()
  self.assertEqual((again['title'],again['titleSource'],len(again['photos'])),(old,'person',3))
  self.assertNotIn('titleUk',again)
  self.assertFalse(suggest(3))
  edit=self.request('/api/album-edits')[1]['edits'][target]
  self.assertEqual(edit['notes'],'A day to remember')
  self.assertNotIn('titleRecipe',edit)
  self.assertNotIn('titleUk',edit)
 def test_legacy_and_entered_titles_prefer_people(self):
  from hosting.uploads import title_source
  base={'place':'Graz','title':'Graz · 2 May 2020','start':'2020-05-02','end':'2020-05-02'}
  self.assertEqual(title_source(base),'auto')
  for patch in [{'title':base['title']+' '},{'title':'Graz'},{'titleSource':'person'},{'start':'bad'},{'place':''}]:
   self.assertEqual(title_source({**base,**patch}),'person')
  event,pid=self.new_event(7,'Family day · 2 May 2020')
  store=self.server.uploads
  self.assertEqual(next(e for e in store.events() if e['id']==event)['titleSource'],'person')
  target='uploaded-event-week-literal'
  store.move_photos(event,target,[pid],title='Home movies')
  self.assertFalse(store.absorb_event(target,target,'Replacement')['retitled'])
  self.assertEqual(next(e for e in store.events() if e['id']==target)['title'],'Home movies')
 def test_move_into_new_group_keeps_photo_hidden(self):
  event,pid=self.new_event(7);self.hide_in(event,[pid])
  self.server.uploads.move_photos(event,'uploaded-event-week-test',[pid],title='Week')
  self.check_hidden_then_restore(pid)
 def test_merge_into_album_event_keeps_photo_hidden(self):
  event,pid=self.new_event(7);self.hide_in(event,[pid])
  self.server.uploads.merge_event(event,'event')
  self.check_hidden_then_restore(pid)
 def test_absorb_into_group_with_its_own_edit_keeps_photo_hidden(self):
  first,other=self.new_event(3,'First');self.server.uploads.move_photos(first,'uploaded-event-week-test',[other],title='Week')
  self.hide_in('uploaded-event-week-test',[])
  event,pid=self.new_event(7,'Second');self.hide_in(event,[pid])
  self.server.uploads.absorb_event(event,'uploaded-event-week-test')
  self.assertIn(other,self.visible());self.check_hidden_then_restore(pid)
 def test_move_part_of_event_keeps_photo_hidden_and_others_visible(self):
  event,pid=self.new_event(7);other_event,other=self.new_event(3,'Other')
  self.server.uploads.merge_event(other_event,event);self.hide_in(event,[pid])
  self.server.uploads.move_photos(event,'uploaded-event-week-test',[pid,other],title='Week')
  self.assertIn(other,self.visible());self.check_hidden_then_restore(pid)
class StackFollowsPhotoTests(AdminBase):
 # A stack of similar photos must stay with its photos when they are moved, merged or absorbed into another event.
 uploads=True
 new_event=HiddenFollowsPhotoTests.new_event
 def event_of(self,seeds):
  """One uploaded event holding a photo per seed; returns (event id, photo ids)."""
  # These tests supply their own stacks. Space the fixtures far enough apart
  # that a background series pass cannot form a second stack during a move.
  made=[self.new_event(s,'Day %d'%s,hour=s) for s in seeds]
  for other,_ in made[1:]:self.server.uploads.merge_event(other,made[0][0])
  return made[0][0],[pid for _,pid in made]
 def stack(self,event,ids,ident='stack-1'):
  with self.server.store.connect() as db:
   db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',(ident,event,ids[0],ids[1],'test',json.dumps(ids),0.9,'2026-01-01T00:00:00+00:00',ids[0]))
 def shown(self):
  """{event: [photo ids of each stack the album shows there]} and the photos the album shows, for the test year."""
  events=[e for e in self.request('/api/library/year/2020')[1]['events'] if not e.get('deleted')]
  return {e['id']:[s['photos'] for s in e['stacks']] for e in events if e.get('stacks')},{p['id'] for e in events for p in e['photos']}
 def test_a_stack_moved_whole_goes_along(self):
  event,(a,b,c)=self.event_of((3,5,7));self.stack(event,[a,b])
  self.assertEqual(self.shown()[0],{event:[[a,b]]})
  self.server.uploads.move_photos(event,'uploaded-event-week-test',[a,b],title='Week')
  stacks,photos=self.shown();self.assertEqual(stacks,{'uploaded-event-week-test':[[a,b]]});self.assertEqual(photos&{a,b,c},{a,b,c})
  # ... and back again, through the route the pages use.
  status,d=self.request('/api/uploads/events/uploaded-event-week-test/move',{'into':event,'photos':[a,b]});self.assertEqual(status,200,d)
  self.assertEqual(self.shown()[0],{event:[[a,b]]})
 def test_a_split_stack_stays_with_its_shown_photo(self):
  event,(a,b,c)=self.event_of((3,5,7));self.stack(event,[a,b,c])
  # One of the others leaves: the stack keeps the two photos that stayed.
  self.server.uploads.move_photos(event,'uploaded-event-week-test',[c],title='Week')
  stacks,photos=self.shown();self.assertEqual(stacks,{event:[[a,b]]});self.assertIn(c,photos)
  # The shown photo leaves alone: nothing is left to stand behind it, so the stack ends and nothing is hidden.
  self.server.uploads.move_photos(event,'uploaded-event-week-other',[a],title='Other week')
  stacks,photos=self.shown();self.assertEqual(stacks,{});self.assertEqual(photos&{a,b,c},{a,b,c})
  with self.server.store.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM photo_stacks').fetchone()[0],0)
 def test_the_shown_photo_takes_the_stack_with_it(self):
  event,(a,b,c)=self.event_of((3,5,7));self.stack(event,[a,b,c])
  self.server.uploads.move_photos(event,'uploaded-event-week-test',[a,b],title='Week')
  stacks,photos=self.shown();self.assertEqual(stacks,{'uploaded-event-week-test':[[a,b]]});self.assertIn(c,photos)
 def test_merge_and_absorb_take_stacks_along(self):
  event,(a,b)=self.event_of((3,5));self.stack(event,[a,b])
  self.server.uploads.merge_event(event,'event')
  self.assertEqual(self.shown()[0],{'event':[[a,b]]})
  other,(c,d)=self.event_of((7,9));self.stack(other,[c,d],'stack-2')
  self.server.uploads.absorb_event(other,'uploaded-event-week-test',title='Week')
  self.assertEqual(self.shown()[0],{'event':[[a,b]],'uploaded-event-week-test':[[c,d]]})
  # An event of the album that is absorbed takes its stacks along too.
  self.server.uploads.absorb_event('event','uploaded-event-week-test')
  self.assertEqual(sorted(self.shown()[0]['uploaded-event-week-test']),sorted([[a,b],[c,d]]))
 def test_stacks_left_behind_by_earlier_moves_are_put_back(self):
  from hosting.shared_edits import Admin
  event,(a,b,c)=self.event_of((3,5,7));other,(d,e)=self.event_of((9,11));lone,(f,g)=self.event_of((13,15))
  self.stack(event,[a,b]);self.stack(other,[d,e,c],'stack-2');self.stack(lone,[f,a],'stack-3')
  with self.server.store.connect() as db:   # as an earlier move left them: the stack still names the event the photos came from
   db.execute("UPDATE photo_stacks SET event='uploaded-event-gone' WHERE id IN ('stack-1','stack-3')")
  self.assertEqual(self.shown()[0],{other:[[d,e]]})
  admin=Admin(self.server.store);count=admin.stack_relink()
  # stack-1 sits whole in another event; stack-2 has one photo elsewhere; stack-3's shown photo is alone in its event.
  self.assertEqual(count,{'ok':True,'stacks':3,'moved':1,'trimmed':1,'ended':1,'applied':False})
  self.assertEqual(self.shown()[0],{other:[[d,e]]})   # counting changed nothing
  self.assertEqual(admin.stack_relink(apply=True)['applied'],True)
  self.assertEqual(self.shown()[0],{event:[[a,b]],other:[[d,e]]})
  self.assertEqual(admin.stack_relink(apply=True),{'ok':True,'stacks':2,'moved':0,'trimmed':0,'ended':0,'applied':True})
  with self.server.store.connect() as db:self.assertEqual([r[0] for r in db.execute("SELECT photo FROM admin_log WHERE action='stack-relink'")],['3'])
 def test_relink_command_counts_then_applies(self):
  import subprocess,sys
  event,(a,b)=self.event_of((3,5));self.stack(event,[a,b])
  with self.server.store.connect() as db:db.execute("UPDATE photo_stacks SET event='uploaded-event-gone'")
  run=lambda *args:subprocess.run([sys.executable,'-X','utf8','hosting/shared_edits.py','stacks-relink',*args,'--db',str(self.root/'edits.sqlite3'),'--webroot',str(self.root)],capture_output=True,text=True,encoding='utf-8',errors='replace',cwd=Path(__file__).parent)
  first=run();self.assertEqual(first.returncode,0,first.stderr);self.assertEqual(json.loads(first.stdout),{'ok':True,'stacks':1,'moved':1,'trimmed':0,'ended':0,'applied':False})
  self.assertEqual(self.shown()[0],{})
  self.assertEqual(json.loads(run('--apply').stdout)['moved'],1);self.assertEqual(self.shown()[0],{event:[[a,b]]})
def held_scene(seed,px=0,date='2020-06-01T10:00:00',quality=92,paper=False):
 """A made-up scene with a capture date. `px` moves a figure across it (8: another frame of the moment; 10 is close to 8),
 `quality` saves the same picture again, another `seed` is another scene. `paper`: upright, which the tests' stand-in
 for the document check takes for a document."""
 from PIL import Image,ImageDraw
 im=Image.new('RGB',(320,480) if paper else (480,320),(seed*40%255,120,200-seed*30%200));d=ImageDraw.Draw(im)
 for n in range(12):d.rectangle((n*39+seed*5,40+(n*seed*17)%180,n*39+seed*5+20,95+(n*seed*17)%180),fill=((n*60+seed*20)%255,(n*35)%255,90))
 d.ellipse((60+px,200,140+px,280),fill=(250,240,230))
 exif=Image.Exif();exif[36867]=date.replace('-',':').replace('T',' ');out=io.BytesIO();im.save(out,'JPEG',exif=exif,quality=quality);return out.getvalue()
# An invented gazetteer for trip names: two regions on a coast and an island, far out in the ocean.
TRIP_PLACES={'cities':[['Seaside','Морське',10.0,-30.0,'XA','01',50000],['Harbourview','',10.1,-30.0,'XA','01',5000],
 ['Hillview','Пагорбове',12.0,-32.0,'XA','02',20000],['Fernport','',14.0,-34.0,'XA','03',16000]],
 'regions':{'XA.01':['Coastland','Узбережжя'],'XA.02':['Hill Country','Пагорби'],'XA.03':['Isles','Острови']},
 'islands':[{'country':'XA','name':'Fern Isle','uk':'Острів Папороті','box':[13.5,-34.5,14.5,-33.5]}]}

class TripPlaceTests(unittest.TestCase):
 def test_city_then_island_then_region_else_country(self):
  from hosting import trip_places
  g=trip_places.Gazetteer(TRIP_PLACES)
  self.assertEqual(g.name([(10.0,-30.0),(10.02,-30.01),(10.05,-29.98)]),('Seaside','Морське','city'))
  # A suburb counts for the larger city next to it.
  self.assertEqual(g.name([(10.12,-30.0),(10.1,-30.02),(10.0,-30.0)])[0],'Seaside')
  # Spread over the island, far from its town: the island beats its region.
  self.assertEqual(g.name([(13.6,-34.4),(14.4,-33.6),(13.7,-33.7)]),('Fern Isle','Острів Папороті','island'))
  # Spread over one region, away from any city.
  self.assertEqual(g.name([(12.4,-32.0),(11.6,-32.0),(12.0,-32.4)]),('Hill Country','Пагорби','region'))
  # Half in one city and half in another region: keep the country.
  self.assertIsNone(g.name([(10.0,-30.0),(12.0,-32.0)]))
  self.assertIsNone(g.name([]))
  title=trip_places.trip_title([{'lat':10.0,'lon':-30.0},{'id':'unlocated'}],'1–3 June 2020',g)
  self.assertEqual(title,('Seaside','Seaside · 1–3 June 2020','Морське · 1–3 червня 2020'))
  self.assertEqual(trip_places.ukrainian('Fernport','','30 June — 2 July 2020'),'Fernport · 30 червня — 2 липня 2020')
  with patch.object(trip_places,'gazetteer',lambda path=None:None):
   self.assertIsNone(trip_places.trip_title([{'lat':10.0,'lon':-30.0}],'1 June 2020'))
  self.assertIsNone(trip_places.gazetteer(Path(tempfile.gettempdir())/'no-such-places.json.gz'))
 def test_search_finds_places_by_their_first_letters_in_either_language(self):
  from hosting import trip_places
  g=trip_places.Gazetteer(TRIP_PLACES);where=lambda lat,lon:'Oceania' if lat<13 else 'Fernland'
  first=lambda q:[(p['name'],p['kind']) for p in trip_places.search(q,where,gaz=g)]
  found=trip_places.search('sea',where,gaz=g)[0]
  self.assertEqual(found,{'kind':'city','name':'Seaside','nameUk':'Морське','region':'Coastland','regionUk':'Узбережжя','country':'Oceania','lat':10.0,'lon':-30.0})
  self.assertEqual(first('Морс')[0],('Seaside','city'))
  # Another Cyrillic spelling of the same name meets it by its consonants.
  self.assertEqual(first('Морское')[0],('Seaside','city'))
  self.assertEqual(first('hill')[:2],[('Hillview','city'),('Hill Country','region')])
  self.assertEqual(first('Пагорби')[0],('Hill Country','region'))
  self.assertIn(('Fern Isle','island'),first('fern'))
  isle=[p for p in trip_places.search('fern isle',where,gaz=g) if p['kind']=='island'][0]
  self.assertEqual((isle['lat'],isle['lon'],isle['country']),(14.0,-34.0,'Fernland'))
  self.assertEqual(first('s'),[]);self.assertEqual(first(''),[]);self.assertEqual(first('zzz'),[])
  self.assertEqual(len(trip_places.search('e',where,gaz=g)),0)
  self.assertLessEqual(len(trip_places.search('ea',where,limit=1,gaz=g)),1)
  with patch.object(trip_places,'gazetteer',lambda path=None:None):self.assertEqual(trip_places.search('sea'),[])
 def test_borders_distant_photos_and_the_date_line(self):
  from hosting import trip_places
  # A large city across a border does not absorb a town on this side.
  border=trip_places.Gazetteer({'cities':[['Hillview','',0,0,'XA','01',30000],['Vale','',0,.17,'XB','01',900000]]})
  self.assertEqual(border.name([(0,0)])[0],'Hillview')
  # One photo near a town and one far from any city: no region.
  partial=trip_places.Gazetteer({'cities':[['Hillview','',0,0,'XA','01',30000]],'regions':{'XA.01':['Hill Country','']}})
  self.assertIsNone(partial.name([(.5,.5),(20,20)]))
  self.assertEqual(partial.name([(.5,.5),(-.5,-.5)])[0],'Hill Country')
  # A town just across the date line is found.
  line=trip_places.Gazetteer({'cities':[['Fernport','',0,179.96,'XA','01',30000]]})
  self.assertEqual(line.name([(0,-179.96)])[0],'Fernport')
  self.assertLess(trip_places.km((0,-179.96),(0,179.96)),10)

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class HeldInboxTests(AdminBase):
 """Uploads held back at upload time wait for an administrator. Copies of album photos are set aside, other frames of a
 moment go behind the photo they repeat, the rest can be reviewed together. Nothing is erased and each step can be undone."""
 uploads=True
 def setUp(self):
  super().setUp();store=self.server.uploads;store.available=True
  def upright(path):
   from PIL import Image
   with Image.open(path) as im:return {'suspected':im.height>im.width,'reason':''}
  store.ocr_function=upright
 def send(self,content,target=''):
  # The service's own worker checks the file; the test only waits for it, so no file is checked twice.
  store=self.server.uploads;b=store.create({'title':'' if target else 'Day','place':'','target':target,'kind':'day'})['id']
  i=store.receive(b,'f','f.jpg',io.BytesIO(content),len(content))['id'];checked(store,b);return b,i
 def publish(self,content,target=''):
  b,i=self.send(content,target=target);return self.server.uploads.publish(b,{'photos':[{'id':i,'members':['ben'],'differentPhoto':True}]})['eventId'],'upload-'+i
 def state(self,ident):
  with self.server.uploads.connect() as con:r=con.execute('SELECT status,payload FROM upload_files WHERE id=?',(ident,)).fetchone()
  return r['status'],json.loads(r['payload'])
 def album(self,event):return next(e for e in self.request('/api/library/year/2020')[1]['events'] if e['id']==event)
 def counts(self):return self.request('/api/admin/inbox')[1]['held']
 def decide(self,action,**more):
  status,r=self.request('/api/admin/held/decide',{'action':action,**more});self.assertEqual(status,200,r);return r
 def test_pet_scan_existing_uploads_is_explicit_and_never_renames(self):
  from hosting import screening
  route='/api/admin/pets/scan'
  start={'action':'start','confirmed':True}
  self.assertEqual(self.request(route)[0],401)
  self.assertEqual(self.request(route,start)[0],401)
  self.login()
  uploads=self.server.uploads
  _,a=self.publish(held_scene(31))
  _,b=self.publish(held_scene(34))
  _,hidden=self.publish(held_scene(37))
  _,paper=self.publish(held_scene(41))
  _,held=self.publish(held_scene(43))
  _,existing=self.publish(held_scene(48))
  _,other=self.send(held_scene(49))
  self.server.admin.hide({hidden})
  def snapshot():
   with uploads.connect() as db:return dict(db.execute('SELECT id,payload FROM upload_events'))
  def results():
   with uploads.connect() as db:return dict(db.execute('SELECT file,candidate FROM pet_visual'))
  with uploads.connect() as db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','clear','$.document.suspected',0)")
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.document.suspected',1) WHERE id=?",(paper[7:],))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(held[7:],))
   db.execute("INSERT INTO pet_visual VALUES(?,-1,?)",(existing[7:],bytes(512)))
  before=snapshot()
  self.assertEqual(self.request(route,{'action':'start'})[0],400)
  entered,release=threading.Event(),threading.Event()
  class Reader:
   def check(self,path):
    entered.set();release.wait(6)
    result=screening.admission(dict.fromkeys(screening.FIELDS,0.))
    result.pet=(True,bytes([255]+[128]*511))
    return result
   def close(self):pass
  def finish():
   for _ in range(200):
    state=self.request(route)[1]
    if state['state'] not in ('running','stopping'):return state
    time.sleep(.02)
   self.fail('Scan still running')
  uploads.screening=Reader()
  try:
   self.assertEqual(self.request(route,start)[0],200)
   self.assertTrue(entered.wait(5))
   self.assertEqual(self.request(route,start)[0],409)
   self.assertEqual(self.request(route,{'action':'stop'})[0],200)
  finally:release.set()
  self.assertEqual(finish()['state'],'stopped')
  self.assertEqual(results(),{existing[7:]:-1})
  self.assertEqual(self.request(route,start)[0],200)
  state=finish()
  self.assertEqual((state['state'],state['total'],state['saved'],state['errors']),('done',2,2,0))
  self.assertEqual(state['candidates'],2)
  self.assertEqual(results(),{a[7:]:1,b[7:]:1,existing[7:]:-1})
  self.assertEqual(snapshot(),before)
  info=self.request('/api/admin/pets')[1]
  self.assertTrue(info['photos'][a]['suggested'])
  self.assertFalse(info['photos'][a]['names'])
  self.assertNotIn(hidden,json.dumps(info))
  self.assertEqual(self.request(route,start)[0],200)
  self.assertEqual(finish()['total'],0)
  with uploads.connect() as db:db.execute('DELETE FROM pet_visual WHERE file=?',(a[7:],))
  entered.clear();release.clear()
  try:
   self.assertEqual(self.request(route,start)[0],200)
   self.assertTrue(entered.wait(5))
   self.server.admin.hide({a})
  finally:release.set()
  self.assertEqual(finish()['saved'],0)
  self.assertNotIn(a[7:],results())
 def test_pet_scan_rechecks_admission_and_reports_reader_problems(self):
  from hosting import screening, pet_review
  self.login()
  uploads=self.server.uploads
  _,photo=self.publish(held_scene(31))
  with uploads.connect() as db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','clear','$.document.suspected',0)")
  scan=pet_review.Backfill(self.server.admin)
  class Reader:
   scores={}
   available=True
   modern=True
   def check(self,path):
    if self.modern is None:return 'clear'
    if not self.available:return 'unavailable'
    result=screening.admission({**dict.fromkeys(screening.FIELDS,0.),**self.scores})
    result.pet=(False,bytes([255]+[128]*511)) if self.modern else None
    return result
   def close(self):pass
  uploads.screening=reader=Reader()
  def check():
   scan.progress.update(checked=0,errors=0,saved=0,candidates=0)
   scan.run(reader)
   return scan.request(None)
  for scores in ({'screen':1.},{'paper':1.},{'context':1.}):
   reader.scores=scores
   self.assertEqual(check()['saved'],0)
  reader.scores={}
  reader.available=False
  state=check()
  self.assertEqual((state['errors'],state['state']),(1,'failed'))
  reader.available=True
  reader.modern=None
  self.assertEqual(check()['state'],'updateReader')
  reader.modern=False
  self.assertEqual(check()['state'],'updateReader')
  reader.modern=True
  self.assertEqual(check()['saved'],1)
  self.assertEqual(check()['total'],0)
  self.assertNotIn(photo,self.request('/api/admin/pets')[1]['photos'])
 def test_unmarked_pet_candidates_from_local_reader(self):
  from hosting import screening
  from hosting.pet_review import group
  self.login()
  api='/api/admin/pets'
  uploads=self.server.uploads
  class Reader:
   scores={}
   candidate=True
   vector=bytes([255]+[128]*511)
   def check(self,path):
    admission=screening.admission({**dict.fromkeys(screening.FIELDS,0.),**self.scores})
    admission.pet=(self.candidate,self.vector)
    return admission
   def close(self):pass
  uploads.screening=reader=Reader()
  _,a=self.publish(held_scene(31))
  first=reader.vector
  reader.vector=bytes([248,168]+[128]*510)
  _,b=self.publish(held_scene(34))
  self.assertNotEqual(first,reader.vector)
  self.assertEqual(group(['a'],{'b':'one','c':'two'}, {},
                         {'a':first,'b':reader.vector,'c':first})[0]['hint'],'')
  reader.candidate=False
  _,other=self.publish(held_scene(37))
  reader.candidate=True
  reader.scores=dict(paper=.94)
  _,paper=self.send(held_scene(39))
  reader.scores=dict(FEMALE_BREAST_EXPOSED=.90)
  _,private=self.send(held_scene(41))
  def state():return self.request(api)[1]
  def decide(action,k,**kwargs):
   status,d=self.request(api,dict(revision=state()['revision'],photos=[k],action=action,**kwargs))
   self.assertEqual(status,200,d)
  info=state()
  self.assertEqual(set(info['photos']),{a,b})
  self.assertEqual(len(info['groups']),1)
  self.assertNotIn('vector',json.dumps(info))
  self.assertNotIn('vector',json.dumps(self.state(a[7:])))
  self.assertNotIn('petFound',self.state(b[7:])[1])
  with uploads.connect() as db:
   for file in (paper,private):
    self.assertFalse(db.execute('SELECT 1 FROM pet_visual WHERE file=?',(file,)).fetchone())
  decide('name',a,name='Fern')
  pet=state()['photos'][a]['manual']
  self.assertEqual(state()['groups'][0]['hint'],pet)
  self.assertFalse(state()['photos'][b]['names'])
  decide('skip',b)
  self.assertEqual(state()['groups'],[])
  self.assertIn(b,self.server.admin.album_index())
  decide('restore',b)
  self.assertEqual(state()['groups'][0]['ids'],[b])
  self.server.admin.hide({a})
  self.assertEqual(state()['groups'][0]['hint'],'')
  with uploads.connect() as db:
   db.execute("UPDATE upload_files SET status='deleted' WHERE id=?",(b[7:],))
   self.assertFalse(db.execute('SELECT 1 FROM pet_visual WHERE file=?',(b[7:],)).fetchone())

 def test_pet_bulk_labels_and_unavailable_removal(self):
  self.login()
  api='/api/admin/pets'
  def state():return self.request(api)[1]
  _,i=self.send(held_scene(81))
  keys=[('%032x'%n) for n in range(1,201)]
  with self.server.uploads.connect() as db:
   db.executemany("""INSERT INTO upload_files SELECT ?,batch,?,name,sha,'similar',
    json_set(payload,'$.petFound',1,'$.privacy','clear','$.document.suspected',0)
    FROM upload_files WHERE id=?""",[(k,k,i) for k in keys])
  photos=['upload-'+k for k in keys]
  self.assertEqual(self.request(api,dict(action='name',revision=state()['revision'],photos=photos,name='Maple'))[0],200)
  before=state()
  member=before['photos'][photos[-1]]['manual']
  with self.server.uploads.connect() as db:
   db.execute("DELETE FROM upload_files WHERE id=?",(keys[0],))
   db.execute("UPDATE upload_files SET status='dismissed' WHERE id=?",(keys[1],))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(keys[2],))
  panel=state()
  self.assertEqual(panel['unavailable'],{member:3})
  for k in keys[:3]:self.assertNotIn(k,json.dumps(panel))
  def clear(snapshot):
   return self.request(api,dict(action='clearUnavailable',member=member,revision=snapshot['revision']))
  self.assertEqual(clear(before)[0],409)
  self.assertEqual(clear(panel),(200,dict(ok=True,changed=3)))
  panel=state()
  self.assertEqual(panel['unavailable'],{})
  self.assertEqual(panel['photos'][photos[-1]]['manual'],member)
  family=self.request('/api/admin/members')[1]['members']
  reduced=dict(members=[m for m in family if m['id']!=member])
  self.assertEqual(self.request('/api/admin/members',reduced)[0],400)
  self.assertEqual(self.request(api,dict(action='remove',revision=panel['revision'],photos=photos[3:]))[0],200)
  self.assertEqual(self.request('/api/admin/members',reduced)[0],200)
 def test_not_our_pet_leaves_the_queue_and_can_come_back(self):
  self.login()
  api='/api/admin/pets'
  def state():return self.request(api)[1]
  _,i=self.send(held_scene(82))
  keys=[('%032x'%n) for n in range(301,305)]
  with self.server.uploads.connect() as db:
   db.executemany("""INSERT INTO upload_files SELECT ?,batch,?,name,sha,'similar',
    json_set(payload,'$.petFound',1,'$.privacy','clear','$.document.suspected',0,'$.date','2016-05-04T09:00:00')
    FROM upload_files WHERE id=?""",[(k,k,i) for k in keys])
  photos=['upload-'+k for k in keys]
  panel=state()
  self.assertTrue(all(panel['photos'][k]['full']=='/api/admin/held-media/'+k[7:]+'/full' for k in photos))
  # A photo still waiting has no event yet: its date comes from the upload, and its place is unknown.
  self.assertTrue(all((panel['photos'][k]['date'],panel['photos'][k]['place'])==('2016-05-04T09:00:00','') for k in photos))
  self.assertEqual(self.request(api,dict(action='notOurs',revision=panel['revision'],photos=photos[:2]))[0],200)
  self.assertEqual(self.request(api,dict(action='notOurs',revision=panel['revision'],photos=photos[2:]))[0],409)
  panel=state()
  self.assertEqual([k for k in photos if panel['photos'][k]['notOurs']],photos[:2])
  queued={k for g in panel['groups'] for k in g['ids']}
  self.assertFalse(queued&set(photos[:2]))
  self.assertTrue(set(photos[2:])<=queued)
  # Not our pet is no pet label: the family list and labels stay as they were.
  with self.server.store.connect() as db:
   self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='pet.labels'").fetchone())
  self.assertEqual(self.request(api,dict(action='name',revision=panel['revision'],photos=photos[:1],name='Maple'))[0],409)
  self.assertEqual(self.request(api,dict(action='ours',revision=panel['revision'],photos=photos[2:3]))[0],409)
  self.assertEqual(self.request(api,dict(action='ours',revision=panel['revision'],photos=photos[:1]))[0],200)
  panel=state()
  self.assertFalse(panel['photos'][photos[0]]['notOurs'])
  self.assertIn(photos[0],{k for g in panel['groups'] for k in g['ids']})
 def test_pet_groups_across_imports(self):
  api='/api/admin/pets'
  self.assertEqual(self.request(api)[0],401)
  self.login()
  uploads=self.server.uploads
  _,a=self.publish(held_scene(31))
  _,b=self.publish(held_scene(32))
  _,c=self.publish(held_scene(33))
  _,d=self.send(held_scene(34))
  _,private=self.send(held_scene(35))
  def state():return self.request(api)[1]
  with uploads.connect() as db:
   for key in (a,b,c):
    db.execute("UPDATE upload_files SET payload=json_set(payload,'$.petFound',1) WHERE id=?",(key[7:],))
   for key,privacy in [(d,'clear'),(private,'hold')]:
    db.execute("UPDATE upload_files SET status='similar',payload=json_set(payload,'$.petFound',1,'$.privacy',?,'$.document.suspected',0) WHERE id=?",(privacy,key))
   db.execute("""UPDATE upload_files SET payload=json_set(payload,'$.fingerprint',
    json((SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=?))) WHERE id IN (?,?)""",(a[7:],b[7:],d))
  panel=state()
  self.assertNotIn(private,json.dumps(panel))
  self.assertEqual(len(panel['groups'][0]['ids']),3)
  self.assertEqual(panel['groups'][0]['hint'],'')
  def update(panel,ids,**kw):
   return self.request(api,dict(revision=panel['revision'],photos=ids,action=kw.pop('action','name'),**kw))
  self.assertEqual(update(panel,[a],member='ben')[0],400)
  status,result=update(panel,[a],name='Pepper')
  self.assertEqual(status,200,result)
  self.assertEqual(update(panel,[b],name='Stale')[0],409)
  panel=state()
  pet=next(m['id'] for m in panel['pets'] if 'Pepper' in m['aliases'])
  self.assertEqual(panel['groups'][0]['hint'],pet)
  self.assertEqual(sum(r['learned'] for r in panel['imports']),1)
  self.assertEqual(update(panel,[b,c,'upload-'+d],member=pet)[0],200)
  self.assertEqual(self.state(d)[0],'similar')
  panel=state()
  self.assertEqual(panel['groups'],[])
  self.assertEqual(sum(r['learned'] for r in panel['imports']),3)
  self.assertEqual(update(panel,[c],action='remove')[0],200)
  self.assertEqual(state()['groups'][0]['ids'],[c])
  photos={p['id']:p for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
  for key in (a,b):self.assertIn('Pepper',photos[key]['people'])
  self.assertNotIn('Pepper',photos[c]['people'])
  self.assertNotIn('upload-'+d,photos)
  self.assertEqual(update(state(),['upload-'+private],member=pet)[0],400)
  panel=state()
  with uploads.connect() as db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(d,))
  self.assertNotIn('upload-'+d,state()['photos'])
  self.assertEqual(update(panel,['upload-'+d],action='remove')[0],409)
 def test_ambiguous_pet_examples_do_not_suggest_a_name(self):
  from hosting.pet_review import group
  fp={'ratio':1,'hash':'ff00','rgb':[64]*768}
  self.assertEqual(group({'candidate'}, {'first':'p1','second':'p2'},dict.fromkeys(['first','second','candidate'],fp)),
                   [dict(hint='',ids=['candidate'])])
 def test_explain_photo_counts_includes_only_aggregate_admin_data(self):
  from test_uploads import photo
  path='/api/admin/photo-counts'
  self.assertEqual(self.request(path)[0],401)
  self.login()
  baseline=self.request('/api/library')[1]['totalPhotos']
  _,first=self.publish(photo(1))
  _,second=self.publish(photo(2))
  self.server.admin.hide({first})
  public=self.request('/api/library')[1]
  self.assertNotIn('published',public)
  code,c=self.request(path)
  self.assertEqual(code,200,c)
  self.assertEqual((c['published'],c['hidden'],c['other']),(2,1,baseline))
  self.assertEqual(c['totalPhotos'],public['totalPhotos'])
  self.assertEqual(c['totalPhotos'],baseline+1)
  self.assertTrue(all(type(v) is int for v in c.values()))
  self.assertNotIn(second,str(c))
 def test_count_reconciliation_excludes_each_photo_only_once(self):
  def event(*ids,deleted=False,hidden=()):
   return dict(photos=[dict(id=k) for k in ids],deleted=deleted,hiddenPhotos=hidden)
  events=[event('a','b','c','d','x'),event('a','b','e','f',deleted=True,hidden=['b','c']),event('a','e')]
  counts=self.server.admin.count_placements(events,set('abcdefg'),{'b','d'})
  self.assertEqual(counts,dict(published=7,purged=2,hidden=1,removed=1,unlinked=1,
                               other=1,distinct=3,repeated=1,totalPhotos=4))
 def pending_import(self,undated=False,**rule):
  from test_uploads import photo_at,photo
  from hosting import screening
  store=self.server.uploads
  class Reader:
   def check(self,path):return screening.admission(self.values)
   def close(self):pass
  store.screening=reader=Reader()
  batch=store.create_import({'source':'photo-folder','library':'TestBox',**rule})['id']
  ids=[]
  for n,scores in enumerate(({},dict(paper=.94),dict(FEMALE_BREAST_EXPOSED=.8))):
   reader.values={**dict.fromkeys(screening.FIELDS,0.),**scores}
   data=photo(13+9*n,False) if undated else photo_at(13+9*n,'2018-06-01T10:00:00')
   ids.append(store.receive(batch,str(n),'sample.jpg',io.BytesIO(data),len(data))['id'])
   checked(store,batch)
  self.assertEqual(store.import_finish(batch,dict(photos=[dict(id=str(n),members=[],recognize=True)
                                            for n in range(3)]))['waiting'],3)
  store.close()
  return ids

 def test_unlabelled_is_only_visible_to_admin_after_filters(self):
  from hosting import people_input
  self.assertTrue(self.request('/api/import/info')[1]['unlabelledImport'])
  admin=self.server.admin
  a,b,c=self.pending_import()
  key='upload-'+a
  self.assertNotIn(key,admin.album_index())
  self.assertNotIn(key,people_input.snapshot(admin).files)
  self.assertEqual(set(people_input.awaiting(admin)),{key})
  self.assertIn(key,people_input.snapshot(admin,include_pending=True).files)
  for item in (a,b,c):
   self.assertEqual(self.request('/api/upload-media/'+item+'/full',raw=True)[0],404)
  self.login()
  items=self.request('/api/admin/held')[1]['unsure']
  self.assertEqual({i['id'] for i in items if i.get('awaitPeople')},{a,b,c})
  self.assertEqual(self.request('/api/admin/held/add',dict(photo=a,members=['ben']))[0],200)
  self.assertNotIn(key,people_input.awaiting(admin))
  self.assertIn(key,admin.album_index())

 def recognition_fixture(self,automatic=False,undated=False,**rule):
  import struct
  from hosting import people_input,people_live,people_generation as gen
  from hosting.people_worker import Reader,VERSION
  admin=self.server.admin
  a,b,c=self.pending_import(undated,**rule)
  self.login()
  key='upload-'+a
  reader=Reader(admin.store.db,self.root/'python',self.root/'models')
  live=people_live.Live(admin,reader)
  if automatic:
   with opened(admin.store.db) as db:db.execute("INSERT INTO person_birthday VALUES('ben','1980')")
  source=people_input.snapshot(admin,include_pending=True)
  face=dict(x=.5,y=.5,width=.28,height=.32,size=45,usable=True,strong=True,vector=struct.pack('<128f',1,*([0]*127)).hex())
  reader.save([(p,stamp,VERSION,json.dumps([face] if p==key else []),300,200) for p,(_,stamp) in source.files.items()])
  result=dict(names=[],placements=[],people={},cards=[dict(faces=[[key,0]],person='ben')],unknown=[],
              faces=[dict(photo=key,index=0,usable=True,saved=None,suggestion=dict(person='ben',strength='sure'))])
  def install(current=None):
   with opened(admin.store.db) as db:
    generation=gen.prepare(admin.store.db,reader.path,current or source,result,gen.revision(db))
    generation(db)
   gen.activate(admin.people)
   return generation
  if automatic:
   result['people']={'ben':{}}
   result['faces'][0]['eligible']='ben'
  return live,key,b,c,source,result,install

 def test_exposure_check_reads_uploaded_photo_and_saved_display_rotation(self):
  from test_uploads import photo
  from types import SimpleNamespace
  from hosting import screening
  self.login()
  event,key=self.publish(photo(4))
  route='/api/admin/privacy-scan'
  self.assertEqual(self.request('/api/admin/turns',dict(action='save',photo=key,turn=1,before=0))[0],200)
  url='/api/rotated/'+key+'/1/full'
  self.assertEqual(self.request(url,raw=True)[0],200)
  def score(value):
   return dict.fromkeys(screening.FIELDS,.75 if isinstance(value,bytes) else .01)
  with patch.object(self.server.uploads,'screening',SimpleNamespace(exchange=score)):
   self.assertEqual(self.request(route,dict(action='start',confirmed=True,threshold=.5))[0],200)
   for _ in range(200):
    state=self.request(route)[1]
    if state['state']!='running':break
    time.sleep(.02)
   self.assertEqual((state['state'],state['hidden'],state['errors']),('done',1,0))
  self.assertEqual(self.request(url,raw=True)[0],404)
  self.assertEqual(self.request('/api/upload-media/'+key[7:]+'/full',raw=True)[0],404)
  self.assertEqual(self.request('/api/admin/media/'+key+'/preview',raw=True)[0],200)

 def test_rotation_is_visible_in_year_without_changing_original_or_releasing_holds(self):
  from test_uploads import photo
  from PIL import Image
  route='/api/admin/turns'
  raw=photo(4);event,key=self.publish(raw)
  ident=key[7:]
  _,waiting=self.send(photo(6))
  save=dict(action='save',photo=key,turn=1,before=0)
  for body in (None,save,dict(action='start')):
   self.assertEqual(self.request(route,body)[0],401)
  self.login()
  admin=self.server.admin
  with opened(admin.store.db) as db:db.execute('INSERT OR REPLACE INTO photo_focus VALUES(?,?,?)',(key,.2,.3))
  self.assertEqual(self.request(route,dict(save,photo='upload-'+waiting))[0],404)
  self.assertEqual(self.request(route,dict(save,turn=True))[0],400)
  self.assertEqual(self.request(route,dict(save,turn=4))[0],400)
  def current():
   return next(p for e in self.request('/api/library/year/2025')[1]['events'] for p in e['photos'] if p['id']==key)
  before=current()
  initial=self.request(before['src'],raw=True)[1]
  self.assertEqual(self.request(route,save),(200,dict(ok=True,turn=1)))
  self.assertEqual(self.request(route,save)[0],409)
  p=current()
  self.assertEqual((p['width'],p['height'],p['focus']),(320,480,[.7,.2]))
  self.assertEqual(self.server.uploads.original(ident).read_bytes(),raw)
  for field in ('src','thumb','preview'):
   code,data=self.request(p[field],raw=True)
   self.assertEqual(code,200)
   with Image.open(io.BytesIO(data)) as im:
    if field=='src':self.assertEqual(im.size,(320,480))
  self.assertEqual(self.request(route,dict(save,before=1,turn=0))[0],200)
  self.assertEqual(current()['src'],before['src'])
  self.assertEqual(self.request(before['src'],raw=True)[1],initial)
  self.assertEqual(self.request(p['src'],raw=True)[0],404)
  self.assertEqual(self.request(route,save)[0],200)
  admin.hide({key})
  self.assertEqual(self.request(p['src'],raw=True)[0],404)
  self.assertEqual(self.request(route,dict(save,before=1,turn=0))[0],404)
  self.assertEqual(self.request(route)[1]['changed'],0)
  self.assertEqual(self.request('/api/upload-media/'+waiting+'/full',raw=True)[0],404)

 def test_rotation_check_is_optional_and_never_changes_a_photo(self):
  from types import SimpleNamespace
  from hosting import photo_turns
  route='/api/admin/turns'
  self.login()
  store=self.server.uploads
  self.hide(['photo-c'])
  review=self.server.admin.turns
  self.assertFalse(self.request(route)[1]['available'])
  self.assertEqual(self.request(route,dict(action='start'))[0],400)
  def wait():
   for _ in range(150):
    state=self.request(route)[1]
    if state['state'] not in ('running','stopping'):return state
    time.sleep(.015)
   self.fail('rotation check did not stop')
  with patch.dict(store.processing_handlers,faces=SimpleNamespace(reader=object())):
   with patch.object(photo_turns,'detect',side_effect=lambda r,p:[3]*len(p)):
    self.assertEqual(self.request(route,dict(action='start'))[0],200)
    state=wait()
    self.assertEqual((state['state'],state['checked'],state['changed']),('done',2,0))
    self.assertEqual({p['id'] for p in state['suggestions']},{'photo-a','photo-b'})
    self.assertEqual(self.request('/api/rotated/photo-a/3/full',raw=True)[0],404)
    self.assertEqual(self.request(route,dict(action='save',photo='photo-a',turn=0,before=0))[0],200)
    self.assertEqual(self.request(route,dict(action='start'))[0],200)
    self.assertEqual([p['id'] for p in wait()['suggestions']],['photo-b'])
   self.assertEqual(self.request(route,dict(action='save',photo='photo-b',turn=2,before=0))[0],200)
   self.assertEqual(self.request('/api/rotated/photo-b/2/full',raw=True)[0],200)
   self.assertEqual(self.request(route)[1]['remaining'],0)
   self.hide(['photo-b','photo-c'],revision=1)
   self.assertEqual(self.request('/api/rotated/photo-b/2/full',raw=True)[0],404)

 def test_rotation_handles_detector_failure_and_stop_without_editing(self):
  from types import SimpleNamespace
  from hosting import photo_turns
  review=self.server.admin.turns
  reader=object()
  with patch.dict(self.server.uploads.processing_handlers,faces=SimpleNamespace(reader=reader)):
   with patch.object(photo_turns,'detect',side_effect=OSError):
    review.run(reader)
   self.assertEqual(review.state()['state'],'failed')
   with patch.object(photo_turns,'BATCH',1),patch.object(photo_turns,'detect',side_effect=lambda r,p:review.stop() or [0]) as check:
    review.status='running'
    review.run(reader)
   self.assertEqual(review.state()['state'],'stopped')
   self.assertEqual(check.call_count,1)
   self.assertEqual(review.state()['changed'],0)
   self.assertEqual(review.state()['remaining'],0)
   self.assertEqual(review.state()['checked'],1)

 def test_rotation_detector_abstains_on_weak_ambiguous_or_already_upright_faces(self):
  from recognition import turns
  self.assertEqual(turns.suggest([0,.87,0,0]),0)
  self.assertEqual(turns.suggest([.8,.99,0,0]),0)
  self.assertEqual(turns.suggest([0,.97,.94,0]),0)
  for n in (1,2,3):
   scores=[0]*4;scores[n]=.91
   self.assertEqual(turns.suggest(scores),n)
  row=[0,0,60,80,10,20,40,20,25,40,12,56,38,56,.95]
  self.assertEqual(turns.upright(row),.95)
  # A clockwise rotation is applied once per step. No identity model is used.
  from types import SimpleNamespace
  class Finder:
   def setInputSize(self,size):self.size=size
   def detect(self,image):return None,[row] if image.angle==1 else None
  def rotate(image,code):return SimpleNamespace(shape=(200,320,3),angle=image.angle+1)
  cv=SimpleNamespace(rotate=rotate,ROTATE_90_CLOCKWISE=1)
  self.assertEqual(turns.check(cv,Finder(),SimpleNamespace(shape=(320,200,3),angle=0)),1)
  row[11]=10
  self.assertEqual(turns.upright(row),0)

 def archive_prints(self):
  import struct
  from PIL import Image,ImageDraw
  from hosting import screening,people_input,people_live,people_generation as gen
  from hosting.people_worker import Reader,VERSION
  admin=self.server.admin
  store=self.server.uploads
  class Screen:
   def check(self,path):return screening.admission(dict.fromkeys(screening.FIELDS,0.))
   def close(self):pass
  store.screening=Screen()
  batch=store.create_import({'source':'photo-folder','library':'TestBox'})['id']
  ids=[]
  for n in range(4):
   im=Image.new('RGB',(480,320),[(205,205,205),(210,190,170),(20,95,205),(225,225,225)][n])
   pen=ImageDraw.Draw(im)
   for i in range(5):pen.rectangle((65*i+12,26+n*15,65*i+40,271),fill=(43,42,39))
   data=io.BytesIO();im.save(data,'JPEG');size=data.tell();data.seek(0)
   ids.append(store.receive(batch,str(n),'sample.jpg',data,size)['id'])
   checked(store,batch)
  result=store.import_finish(batch,dict(photos=[dict(id=str(n),members=[],recognize=True) for n in range(4)]))
  self.assertEqual(result['waiting'],4)
  store.close()
  reader=Reader(admin.store.db,self.root/'python',self.root/'models')
  live=people_live.Live(admin,reader)
  source=people_input.snapshot(admin,include_pending=True)
  detected=['upload-'+i for i in ids[:3]]
  face=dict(x=.5,y=.5,width=.28,height=.32,size=45,usable=True,strong=True,vector=struct.pack('<128f',1,*([0]*127)).hex())
  reader.save([(p,stamp,VERSION,json.dumps([face] if p in detected else []),480,320) for p,(_,stamp) in source.files.items()])
  out=dict(names=[],placements=[],people={},cards=[],unknown=[],faces=[dict(photo=p,index=0,usable=True,saved=None) for p in detected])
  with opened(admin.store.db) as db:
   draft=gen.prepare(admin.store.db,reader.path,source,out,gen.revision(db))
   draft(db)
  gen.activate(admin.people)
  return ids,live,draft

 def test_undated_face_confirmation_is_not_permission_to_publish(self):
  from hosting import people_input
  live,key,b,c,source,result,install=self.recognition_fixture(undated=True)
  install()
  admin=self.server.admin
  state=admin.people.state()
  post={k:state[k] for k in ('revision','view','person','offset')}
  post.update(action='confirm',member='ben',faces=[state['card']['faces'][0]['id']],batch=state['undo'])
  self.assertEqual(self.request('/api/admin/people/decide',post)[0],200)
  source=people_input.snapshot(admin,include_pending=True)
  self.assertEqual(source.data['saved'][0]['is'],'ben')
  result.update(cards=[],faces=[dict(photo=key,index=0,usable=True,saved=source.data['saved'][0]['id'])])
  draft=install(source)
  with opened(admin.store.db) as db:self.assertFalse(live.place_imports(db,draft.revision,draft.token))
  self.assertNotIn(key,admin.album_index())
  items=self.request('/api/admin/held')[1]['unsure']
  self.assertEqual([p['id'] for p in items if p.get('printKind')],[key[7:]])
  self.assertTrue(all('printProof' not in p for p in items))

 def test_fix_dates_starts_from_undated_prints_and_preserves_known_dates(self):
  ids,_,_=self.archive_prints()
  self.login()
  route='/api/admin/held'
  cards=self.request(route+'?category=prints')[1]['unsure']
  chosen=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards]
  self.assertEqual(self.request(route+'/add-many',dict(photos=chosen,oldPhotos=True))[0],200)
  event=self.request('/api/library/year/unknown')[1]['events'][0]
  dates='/api/admin/dates'
  payload=dict(event=event['id'],photos=['upload-'+ids[0]],date='1960',onlyUndated=True)
  code,plan=self.request(dates+'/preview',payload)
  self.assertEqual((code,plan['count']),(200,1))
  self.assertEqual(self.request(dates+'/preview',dict(event=event['id'],date='1960',onlyUndated=True))[0],409)
  self.assertEqual(self.request(dates+'/preview',dict(payload,date=''))[0],409)
  code,added=self.request(dates+'/apply',dict(payload,ticket=plan['ticket']))
  self.assertEqual(code,200,added)
  self.assertEqual(self.request('/api/library/year/unknown')[1]['events'][0]['photos'][0]['id'],'upload-'+ids[1])
  known=dict(payload,event=added['event'],date='1970')
  self.assertEqual(self.request(dates+'/preview',known)[0],409)
  self.assertEqual(self.request(dates+'/preview',dict(known,onlyUndated=False))[0],200)
  self.assertEqual(self.request(dates+'/undo',dict(undo=added['undo']))[0],200)
  self.assertEqual(len(self.request('/api/library/year/unknown')[1]['events'][0]['photos']),2)

 def test_old_prints_keep_the_other_suggestions_after_an_approval(self):
  ids,_,_=self.archive_prints()
  self.login()
  path='/api/admin/held'
  first,second=self.request(path+'?category=prints')[1]['unsure']
  chosen=dict(photo=first['id'],members=[],differentPhoto=True,printProof=first['printProof'])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[chosen],oldPhotos=True))[0],200)
  state=self.request(path+'?category=prints')[1]
  self.assertEqual(state['totals']['prints'],1)
  self.assertEqual([p['id'] for p in state['unsure']],[second['id']])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[chosen],oldPhotos=True))[0],404)
  self.assertNotIn('upload-'+second['id'],self.server.admin.album_index())

 def test_old_prints_respect_manual_holds_and_changed_previews(self):
  ids,_,_=self.archive_prints()
  self.login()
  path='/api/admin/held'
  cards=self.request(path+'?category=prints')[1]['unsure']
  payload=dict(photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards],oldPhotos=True)
  store=self.server.uploads
  with opened(store.db) as db:
   db.execute("INSERT INTO photo_hold VALUES(?,'manual','test','now',NULL)",('upload-'+ids[0],))
  self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  self.assertEqual([p['id'] for p in self.request(path+'?category=prints')[1]['unsure']],[ids[1]])
  with opened(store.db) as db:db.execute("UPDATE photo_hold SET released='now' WHERE reason='manual'")
  with store.media(ids[1],'thumb').open('ab') as thumb:thumb.write(b'changed')
  self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))

 def document_prints(self):
  ids,_,_=self.archive_prints()
  with opened(self.server.admin.store.db) as db,db:
   for n,i in enumerate(ids):
    db.execute("""UPDATE upload_files SET status='document',payload=json_set(payload,
          '$.document.suspected',json('true'),'$.document.screenshot',json(?),'$.date',?) WHERE id=?""",
          ('true' if n==1 else 'false','2020-06-02' if n==1 else '',i))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(ids[2],))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacyReview','hidden') WHERE id=?",(ids[3],))
  return ids

 def test_review_document_prints_together_with_optional_names_and_preserved_source_date(self):
  ids=self.document_prints()
  path='/api/admin/held'
  self.assertEqual(self.request(path+'?category=document')[0],401)
  self.login()
  all_cards=self.request(path+'?category=all')[1]['unsure']
  self.assertEqual({p['id'] for p in all_cards if p.get('documentPrintProof')},set(ids[:2]))
  for kind in ('prints','undated','sensitive'):
   self.assertFalse(any('documentPrintProof' in p for p in self.request(path+'?category='+kind)[1]['unsure']))
  def cards():return {p['id']:p for p in self.request(path+'?category=document')[1]['unsure']}
  page=cards()
  self.assertEqual({i for i in page if page[i].get('documentPrintProof')},set(ids[:2]))
  rows=[dict(photo=i,members=[],printProof=page[i]['documentPrintProof'],notDocument=True,differentPhoto=True) for i in ids[:2]]
  rows[1]['members']=['ben']
  def submit(**options):return self.request(path+'/add-many',dict(photos=rows,**options))
  self.assertEqual(submit(oldPhotos=True,documentPrints=True)[0],409)  # acknowledge the recorded date
  rows[1]['ignoreCaptureDate']=True
  self.assertEqual(submit(oldPhotos=True)[0],409)
  self.assertEqual(submit(documentPrints=True)[0],400)
  rows[0]['notDocument']=False
  self.assertEqual(submit(oldPhotos=True,documentPrints=True)[0],400)
  rows[0]['notDocument']=True
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))
  code,result=submit(oldPhotos=True,documentPrints=True)
  self.assertEqual(code,200,result)
  self.assertEqual(result['added'],2)
  photos={p['id']:p for e in self.request('/api/library/year/unknown')[1]['events'] for p in e['photos']}
  for n,i in enumerate(ids[:2]):
   p=photos['upload-'+i]
   self.assertEqual((p['date'],p['datePrecision'],len(p['people'])),('','unknown',n))
  self.assertEqual(self.request(path+'/undo',dict(batch=result['batch']))[0],200)
  restored=cards()
  self.assertEqual(restored[ids[1]]['date'],'2020-06-02')
  self.assertTrue(restored[ids[0]]['document'])
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))

 def test_all_waiting_prints_validate_together_and_undo_to_each_category(self):
  ids=self.document_prints()
  self.login()
  path='/api/admin/held'
  with opened(self.server.admin.store.db) as db:
   db.execute("""UPDATE upload_files SET status='similar',payload=json_set(payload,
       '$.document.suspected',json('false')) WHERE id=?""",(ids[0],))
  def cards():return {p['id']:p for p in self.request(path+'?category=all')[1]['unsure']}
  page=cards()
  rows=[dict(photo=ids[0],members=[],printProof=page[ids[0]]['archiveProof'],differentPhoto=True),
        dict(photo=ids[1],members=[],printProof=page[ids[1]]['documentPrintProof'],ignoreCaptureDate=True,notDocument=True,differentPhoto=True)]
  def add():return self.request(path+'/add-many',dict(photos=rows,oldPhotos=True,documentPrints=True))
  rows[0]['printProof']='stale'
  self.assertEqual(add()[0],409)
  self.assertTrue(set(ids[:2])<=set(cards()))
  rows[0]['printProof']=page[ids[0]]['archiveProof']
  code,data=add()
  self.assertEqual(code,200,data)
  self.assertEqual(data['added'],2)
  self.assertEqual(self.request(path+'/undo',dict(batch=data['batch']))[0],200)
  restored=cards()
  self.assertFalse(restored[ids[0]]['document'])
  self.assertTrue(restored[ids[1]]['document'])
  self.assertEqual(restored[ids[1]]['date'],'2020-06-02')

 def test_document_prints_recheck_a_changed_document_and_keep_independent_holds(self):
  ids=self.document_prints()
  self.login()
  path='/api/admin/held'
  page=self.request(path+'?category=document')[1]
  rows=[dict(photo=p['id'],members=[],printProof=p['documentPrintProof'],notDocument=True,
             differentPhoto=True,ignoreCaptureDate=True) for p in page['unsure'] if p.get('documentPrintProof')]
  self.assertEqual(len(rows),2)
  with opened(self.server.admin.store.db) as db,db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.documentReview','document') WHERE id=?",(rows[-1]['photo'],))
  for items in (rows,[dict(rows[0],photo=ids[2])],[dict(rows[0],photo=ids[3])]):
   self.assertEqual(self.request(path+'/add-many',dict(photos=items,oldPhotos=True,documentPrints=True))[0],409)
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))
  self.assertEqual(self.request(path+'/add-many',dict(photos=rows[:1],oldPhotos=True,documentPrints=True))[0],200)

 def test_old_prints_require_approval_but_no_date_or_name(self):
  ids,live,draft=self.archive_prints()
  admin=self.server.admin
  with opened(admin.store.db) as db:self.assertFalse(live.place_imports(db,draft.revision,draft.token))
  path='/api/admin/held'
  self.assertEqual(self.request(path+'?category=prints')[0],401)
  self.assertEqual(self.request(path+'/name-old',{})[0],401)
  self.login()
  response=self.request(path+'?category=prints')
  self.assertEqual(response[0],200,response)
  state=response[1];cards=state['unsure']
  self.assertEqual({p['id']:p['printKind'] for p in cards},{ids[0]:'mono',ids[1]:'sepia'})
  self.assertEqual(state['totals']['prints'],2)
  self.assertEqual({p['id'] for p in self.request(path+'?category=undated')[1]['unsure']},set(ids[2:]))
  for i in ids:
   self.assertNotIn('upload-'+i,admin.album_index())
   self.assertEqual(self.request('/api/upload-media/'+i+'/thumb',raw=True)[0],404)
  payload=dict(photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards])
  self.assertEqual(self.request(path+'/add-many',payload)[0],400)
  code,added=self.request(path+'/add-many',dict(payload,oldPhotos=True))
  self.assertEqual(code,200,added)
  self.assertEqual(added['added'],2)
  published=self.request('/api/library/year/unknown')[1]['events']
  self.assertEqual(len(published),1)
  self.assertEqual({p['id'] for p in published[0]['photos']},{'upload-'+i for i in ids[:2]})
  for p in published[0]['photos']:
   self.assertEqual((p['datePrecision'],p['date'],p['people']),('unknown','',[]))
  self.assertEqual(self.request(path+'/undo',dict(batch=added['batch']))[0],200)
  self.assertFalse(any('upload-'+i in admin.album_index() for i in ids))
  # A name-plan update must not make unrelated, unchanged scans vanish.
  self.assertEqual(len(self.request(path+'?category=prints')[1]['unsure']),2)
  # If no face index exists yet, manual review remains available.
  with opened(admin.store.db) as db:db.execute('UPDATE people_generation SET active=NULL')
  self.assertEqual(self.request(path+'?category=prints')[1]['unsure'],[])
  again=self.request(path+'?category=undated')[1]['unsure']
  self.assertEqual({p['id'] for p in again},set(ids))
  photo=again[0]
  data=dict(photo=photo['id'],members=['ben'],differentPhoto=True,printProof=photo['printProof'])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[data],oldPhotos=True))[0],200)
  key='upload-'+photo['id']
  code,r=self.request(path+'/name-old',dict(photos=[key],member='anna'))
  self.assertEqual((code,r.get('changed')),(200,1),r)
  self.assertEqual(len(admin.album_index()[key][1]['people']),2)
  self.assertNotIn('upload-'+again[1]['id'],admin.album_index())
  self.assertEqual(self.request(path+'/name-old',dict(photos=['upload-'+ids[3]],member='ben'))[0],409)

 def test_old_prints_revalidate_before_any_selected_photo_is_published(self):
  ids,live,draft=self.archive_prints()
  self.login()
  path='/api/admin/held'
  cards=self.request(path+'?category=prints')[1]['unsure']
  self.assertEqual(len(cards),2)
  photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards]
  payload=dict(photos=photos,oldPhotos=True)
  self.assertEqual(self.request(path+'/add-many',dict(payload,photos=[dict(photos[0],printProof='wrong')]))[0],409)
  store=self.server.uploads
  with opened(store.db) as db:
   for key,value in [('privacy','hold'),('privacy','unknown'),('date','1970'),('date','2009-01-03T11:00:00')]:
    db.execute("UPDATE upload_files SET payload=json_set(payload,?,?) WHERE id=?",('$.'+key,value,photos[-1]['photo']))
    db.commit()
    self.assertEqual(self.request(path+'/add-many',payload)[0],409)
    self.assertTrue(all(self.state(i)[0]!='published' for i in ids))
    db.execute("UPDATE upload_files SET payload=json_set(payload,?,?) WHERE id=?",('$.'+key,'clear' if key=='privacy' else '',photos[-1]['photo']))
   db.execute("""UPDATE upload_files SET payload=json_set(payload,'$.document.suspected',json('true')) WHERE id=?""",(photos[-1]['photo'],))
   db.commit()
   self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  # An outdated face detection does not qualify as a suggestion.
  with store.media(photos[0]['photo'],'full').open('ab') as image:image.write(b'changed')
  self.assertFalse(self.request(path+'?category=prints')[1]['unsure'])

 def test_unlabelled_auto_release_needs_strict_individual_audit(self):
  from hosting import people_input
  live,key,b,c,source,result,install=self.recognition_fixture(automatic=True)
  generation=install()
  with opened(generation.path) as index:
   face=index.execute("SELECT id FROM face WHERE eligible='ben'").fetchone()[0]
   rule=json.loads(index.execute('SELECT data FROM summary').fetchone()[0])['ben']['auditKey']
  admin=self.server.admin
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO person_audit VALUES('ben',?,0,1000,100,'passed',1)",(rule,))
   db.executemany("INSERT INTO person_sample VALUES('ben',?,?,?,?,'yes')",
                   [(rule,face if i==0 else i,key if i==0 else 'fixture-'+str(i),i) for i in range(100)])
   db.execute("INSERT INTO person_system VALUES(?,?,'ben',?,0,0)",(face,key,rule))
   db.commit()
   self.assertFalse(live.place_imports(db,generation.revision,generation.token))
   self.assertNotIn(key,admin.album_index())
   db.execute("UPDATE person_audit SET total=100,enabled=0")
   db.commit()
   live.checked_imports=None
   self.assertFalse(live.place_imports(db,generation.revision,generation.token))
   db.execute("UPDATE person_audit SET enabled=1")
   db.commit()
   live.checked_imports=None
   self.assertTrue(live.place_imports(db,generation.revision,generation.token))
  self.assertIn(key,admin.album_index())
  self.assertFalse(people_input.awaiting(admin))

 def test_unlabelled_waits_for_two_different_family_members(self):
  from hosting import people_input
  admin=self.server.admin
  self.assertIs(self.request('/api/import/info')[1]['minimumMembers'],True)
  live,key,b,c,source,result,install=self.recognition_fixture(minimumMembers=2)
  first=install()
  self.assertEqual(admin.people.state()['card']['faces'][0]['needPeople'],2)
  card=next(p for p in self.request('/api/admin/held')[1]['unsure'] if 'upload-'+p['id']==key)
  self.assertEqual(card['needPeople'],2)
  pet='fern-pet'
  family=self.request('/api/admin/members')[1]
  members=[{k:m[k] for k in ('id','name','aliases','kind','group') if k in m} for m in family['members']]
  members.append(dict(id=pet,kind='pet',group='pets',aliases=['Fern'],name={'en':'Fern','uk':'Ферн'}))
  self.assertEqual(self.request('/api/admin/members',{'members':members,'revision':family['revision']})[0],200)
  def confirmed(*names):
   """The index as it is after an administrator named one face for each of these."""
   with opened(admin.store.db) as db:
    db.execute("DELETE FROM person_choice");db.execute("DELETE FROM person_face_link")
    for n,name in enumerate(names):
     db.execute("INSERT INTO person_choice VALUES(?,?,?,?,1,'Test','2026-01-01','')",(faces[n],key,'pet' if name==pet else 'confirm',name))
     db.execute("INSERT INTO person_face_link(photo,face,saved) VALUES(?,?,?)",(key,faces[n],str(n+1)))
    # Naming starts a new round of reading. Here the same reading stays valid.
    db.execute('UPDATE people_generation SET revision=?,ready=?',(first.revision,first.revision))
    db.commit()
    live.checked_imports=None
    return live.place_imports(db,first.revision,first.token)
  with opened(first.path) as index:
   row=dict(zip([d[0] for d in index.execute('SELECT * FROM face').description],index.execute('SELECT * FROM face').fetchone()))
   faces=[row['id'],row['id']+100001,row['id']+100002]
   for n in faces[1:]:
    index.execute(f"INSERT INTO face({','.join(row)}) VALUES({','.join('?'*len(row))})",list({**row,'id':n}.values()))
   index.commit()
  self.assertFalse(confirmed('ben'))
  self.assertFalse(confirmed('ben',pet))  # a pet does not count
  self.assertNotIn(key,admin.album_index())
  self.assertIn(key,people_input.awaiting(admin))
  self.assertTrue(confirmed('ben','anna'))
  self.assertIn(key,admin.album_index())
  self.assertFalse(people_input.awaiting(admin))

 def test_unlabelled_recognition_needs_an_actual_decision_and_current_image(self):
  from hosting import people_input
  admin=self.server.admin
  live,key,b,c,source,result,install=self.recognition_fixture()
  first=install()
  with opened(admin.store.db) as db:
   self.assertFalse(live.place_imports(db,first.revision,first.token))
   self.assertNotIn(key,admin.album_index())
  state=admin.people.state()
  self.assertTrue(state['card']['faces'][0]['awaitPeople'])
  item=state['card']['faces'][0]['id']
  post={k:state[k] for k in ('revision','view','person','offset')}
  post.update(action='confirm',member='ben',faces=[item],batch=state['undo'])
  self.assertEqual(self.request('/api/admin/people/decide',post)[0],200)
  source=people_input.snapshot(admin,include_pending=True)
  self.assertEqual(source.data['saved'][0]['is'],'ben')
  result.update(cards=[],faces=[dict(photo=key,index=0,usable=True,saved=source.data['saved'][0]['id'])])
  second=install(source)
  with opened(admin.store.db) as db:
   self.assertFalse(live.place_imports(db,first.revision,first.token))
   with patch.object(people_input,'stamp',return_value='stale'):
    self.assertFalse(live.place_imports(db,second.revision,second.token))
   self.assertTrue(live.place_imports(db,second.revision,second.token))
  self.assertIn(key,admin.album_index())
  self.assertFalse(people_input.awaiting(admin))
  self.assertEqual([self.state(i)[0] for i in [b,c]],['document','similar'])

 def test_face_work_resumes_after_three_concurrent_publications(self):
  from hosting import people_live,processing
  from hosting.people_worker import Reader
  store=self.server.uploads
  checked(store,'')
  store.close()  # Drive both workers explicitly so the interleaving is deterministic.
  reader=Reader(store.db,self.root/'python',self.root/'models')
  live=people_live.Live(self.server.admin,reader)
  with opened(store.db) as db:
   with db:
    db.execute('BEGIN IMMEDIATE')
    first=processing.enqueue(db,'index-new','faces','first','1',['photo-a'])
    after=processing.enqueue(db,'index-new','series','after','1',['photo-a'],first)
   incoming=iter((3,5,7))
   published=[]
   def during_read(snapshot,photos,guard):
    published.append(HiddenFollowsPhotoTests.new_event(self,next(incoming))[1])
    with guard(photos):
     self.fail('Accepted a stale face reading')
   def state(job):
    return db.execute('SELECT state,cursor,attempts FROM processing_job WHERE id=?',(job,)).fetchone()
   handlers={'faces':live,'series':lambda part:lambda con:None}
   clock=self.enterContext(patch.object(processing,'time',wraps=time))
   clock.time.return_value=100
   with patch.object(reader,'update',during_read):
    for _ in range(3):
     self.assertFalse(processing.work(db,handlers))
     self.assertIsNone(processing.take(db,{'faces':live}))
     clock.time.return_value+=60
   self.assertEqual(len(set(published)),3)
   self.assertEqual(state(first),('queued',0,0))
   self.assertEqual(state(after),('queued',0,0))
   with patch.object(reader,'update'),patch.object(reader,'dirty',return_value=published):
    self.assertTrue(processing.work(db,handlers))
   self.assertEqual(state(first),('done',1,0))
   self.assertTrue(processing.work(db,handlers))
   self.assertEqual(state(after),('done',1,0))
 def test_upload_admission_preserves_uncertain_holds_and_records_the_rule(self):
  from hosting import document_scores as d,uploads
  from test_uploads import photo_at
  store=self.server.uploads
  store.ocr_function=None
  store.document_check=True
  docs=store.processing_handlers['documents']
  def read(path,languages,features):
   features.update(fields=2,billing=1)
   return dict(suspected=True,reason='test')
  def send(n,raw,version=1):
   with opened(store.db) as db:
    if raw is not None:
     db.execute("INSERT INTO training_rule VALUES('documents',?,?,0,'answers',120)",(n,raw))
    db.execute("UPDATE training_module SET version=? WHERE module='documents'",(n,))
   with patch.object(uploads,'ocr',read):
    batch,ident=self.send(photo_at(n,'2020-05-04T11:00:00'))
   status,data=self.state(ident)
   self.assertEqual(status,'document',data.get('reason'))
   self.assertEqual(data['documentRule'],version)
   self.assertNotIn('documentRule',json.dumps(store.batch(batch)))
   return ident
  rule=dict(document=[-1.]+[0.]*len(d.FIELDS),count=120,model=docs.model)
  self.assertEqual(d.verdict(dict(fields=2,billing=1),rule),'question')
  ident=send(2,json.dumps(rule),2)
  # A second reader set, a broken model and a missing row must all use the starter.
  clear=dict(rule,document=[-20.]+[0.]*len(d.FIELDS),count=600)
  self.assertEqual(d.verdict(dict(fields=2,billing=1),clear),'clear')
  send(3,json.dumps(dict(clear,model='different')))
  send(4,'{broken')
  send(5,json.dumps(dict(clear,document=[0.])))
  send(6,None)
  send(7,json.dumps(dict(clear,document=[float('nan')]*len(clear['document']))))
  send(8,json.dumps(dict(clear,model=None)))
  self.assertEqual(self.state(ident)[1]['documentRule'],2)
  # A matching clear rule can still release a weak starter hit.
  with opened(store.db) as db:
   db.execute("INSERT INTO training_rule VALUES('documents',9,?,0,'answers',600)",(json.dumps(clear),))
   db.execute("UPDATE training_module SET version=9 WHERE module='documents'")
  with patch.object(uploads,'ocr',read):
   _,ident=self.send(photo_at(9,'2020-05-04T11:00:00'))
  status,data=self.state(ident)
  self.assertIn(status,('ready','similar'))
  self.assertEqual(data['documentRule'],9)

 def test_capture_marker_does_not_save_unread_ocr(self):
  from hosting import uploads
  from test_uploads import photo_at
  store=self.server.uploads
  store.ocr_function=None
  store.document_check=True
  docs=store.processing_handlers['documents']
  with patch.object(uploads,'capture_marker',return_value=True),patch.object(uploads,'ocr') as reader:
   _,ident=self.send(photo_at(54,'2020-05-04T11:00:00'))
  with store.connect() as db:
   self.assertIsNone(db.execute("SELECT 1 FROM processing_item WHERE photo=?",('upload-'+ident,)).fetchone())
  reader.assert_not_called()
  self.assertEqual(self.state(ident)[0],'document')
  self.assertNotIn('upload-'+ident,docs.cached())

 def test_upload_document_evidence_is_private_and_preserves_a_second_hold(self):
  from hosting import screening
  from test_uploads import photo_at
  store=self.server.uploads
  values=dict.fromkeys(screening.FIELDS,0.)
  values.update(paper=.9,erotic=.85,FEMALE_BREAST_EXPOSED=.85)
  class Reader:
   def check(self,path):return screening.admission(values)
   def close(self):pass
  store.ocr_function=lambda p:{'suspected':False,'reason':''}
  store.screening=Reader()
  batch,ident=self.send(photo_at(77,'2020-05-04T11:00:00'))
  status,data=self.state(ident)
  self.assertEqual((status,data['privacy']),('document','hold'))
  self.assertNotIn('paper',json.dumps(data))
  docs=store.processing_handlers['documents']
  saved=docs.cached()['upload-'+ident]
  self.assertEqual((saved['ocr'],saved['paper']),(0,.9))
  self.assertNotIn('erotic',saved)
  full=store.media(ident,'full')
  observed=docs.observation(full)
  with patch.object(Path,'glob',side_effect=AssertionError('unexpected full directory scan')):
   docs.remember(ident,saved,observed)
  full.write_bytes(album_jpeg('c'))
  docs.remember(ident,saved,observed)
  self.assertNotIn('upload-'+ident,docs.cached())
  self.assertEqual(self.request(f'/api/upload-media/{ident}/preview',raw=True)[0],404)
 def test_held_answers_stay_private_and_new_evidence_wins(self):
  from hosting import document_rounds
  from test_uploads import photo_at
  store=self.server.uploads
  store.processing_handlers.clear()
  store.ocr_function=lambda p:dict(suspected=True,reason='')
  batch,ident=self.send(photo_at(54,'2020-05-04T11:00:00'))
  store.close()
  worker=document_rounds.Documents(self.server.admin)
  with store.connect() as db:
   worker.decide_waiting(db,'upload-'+ident,'ordinary')
  with store.connect() as db:
   for key in ('mrz','identity','bank'):
    with self.subTest(key=key),patch.object(worker,'cached',return_value={'upload-'+ident:{key:1}}):
     self.assertNotIn(ident,worker.ordinary(db))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(ident,))
  self.assertRaises(LookupError,store.upload_media,ident,'thumb',batch=batch)
  with self.assertRaisesRegex(ValueError,'private review'):
   store.publish(batch,dict(photos=[dict(id=ident,members=['ben'],differentPhoto=True,notDocument=True)]))
  self.assertNotIn('documentReview',store.sender_batch(batch)['files'][0])

 def test_held_card_cannot_hide_a_later_publication_or_consume_an_undo(self):
  from hosting import document_rounds,training
  from test_uploads import photo_at
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  store.processing_handlers.clear()
  store.ocr_function=lambda p:dict(suspected=True,reason='')
  ids=[self.send(photo_at(k,'2020-05-04T11:00:00'))[1] for k in (18,29)]
  store.close()
  worker=document_rounds.Documents(admin)
  worker.extract=lambda p,o:dict(paper=.3)
  photos=['upload-'+i for i in ids]
  with opened(admin.store.db) as db:
   worker.index={}
   for photo in photos:worker.score(photo,None)
   version,cards=worker.candidates(db,photos)
   self.assertEqual(len(cards),2)
   training.open_round(db,'documents',version,'Sky',cards)
  self.assertEqual(self.request('/api/admin/held/add-many',dict(photos=[
   dict(photo=ids[0],members=['ben'],notDocument=True,differentPhoto=True)]))[0],200)
  with opened(admin.store.db) as db:db.execute("UPDATE upload_files SET status='dismissed' WHERE id=?",(ids[1],))
  api='/api/admin/training/documents'
  for _ in range(2):
   row=self.request(api+'/round')[1]
   q=row['question']['id']
   self.assertEqual(self.request(api+'/answer',dict(question=q,revision=row['revision'],answer='document',retry=str(q)))[0],200)
  self.assertNotIn(photos[0],admin.hidden_ids())
  with opened(admin.store.db) as db:
   db.execute("UPDATE upload_files SET status='document' WHERE id=?",(ids[1],))
   self.assertTrue(training.choose(db,'documents',[c for c in cards if c.photos[0]==photos[1]]))

 def test_new_document_hold_is_offered_without_publication(self):
  from hosting import document_rounds,processing
  from test_uploads import photo_at
  store=self.server.uploads
  store.ocr_function=lambda p:dict(suspected=True,reason='')
  worker=document_rounds.Documents(self.server.admin)
  store.processing_handlers={'documents':worker}
  worker.extract=lambda p,o:dict(paper=.3)
  with patch.object(worker,'remember'):
   _,ident=self.send(photo_at(51,'2020-05-04T11:00:00'))
  store.close()
  with opened(self.server.admin.store.db) as db:
   while processing.work(db,store.processing_handlers):pass
   card=db.execute("SELECT subject FROM training_question").fetchone()
   self.assertIsNotNone(card)
   self.assertEqual(json.loads(card[0])['photos'],['upload-'+ident])
   self.assertEqual(self.state(ident)[0],'document')

 def test_old_documents_round_and_bulk_suggestion_still_require_a_person(self):
  from contextlib import closing
  from hosting import processing,document_rounds
  from test_uploads import photo_at
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  store.processing_handlers.clear()
  store.ocr_function=lambda p:dict(suspected=True,reason='')
  ids=[self.send(photo_at(k,'2020-05-04T11:00:00'))[1] for k in (47,51,59,62)]
  worker=document_rounds.Documents(admin)
  store.close()  # Drive the queue explicitly, without a second worker.
  rows=dict(zip(ids,[dict(mrz=1),dict(paper=.3),dict(lines=0),dict(lines=0)]))
  worker.extract=lambda path,original:rows.get(path.name[:32],dict(lines=0))
  handlers={'documents':worker}
  store.processing_handlers=handlers
  api='/api/admin/training/documents'
  path='/api/admin/held?category=ordinary'
  with closing(admin.store.connect()) as db:
   with db:db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(ids[-1],))
   self.assertEqual(self.request(path)[1]['filtered'],0)
   self.assertTrue(self.request(api+'/more',dict(revision=0,retry='begin'))[1]['running'])
   while processing.work(db,handlers):pass
   row=self.request(api+'/round')[1]
   answered=[]
   while row['question']:
    q=row['question']
    item=q['photos'][0]
    answered.append(item)
    self.assertEqual(self.request('/api/admin/training/photo/'+item+'/preview',raw=True)[0],200)
    answer='ordinary' if item=='upload-'+ids[1] else 'unsure'
    self.assertEqual(self.request(api+'/answer',dict(revision=row['revision'],question=q['id'],answer=answer,retry=str(q['id'])))[0],200)
    row=self.request(api+'/round')[1]
   self.assertIn('upload-'+ids[1],answered)
   self.assertTrue(db.execute("SELECT 1 FROM admin_log WHERE action='review-upload' AND photo=?",('upload-'+ids[1],)).fetchone())
   while processing.work(db,handlers):pass
   # One ordinary answer covers only the exact photo. An independently
   # validated two-sided rule can suggest another, never publish it.
   self.assertEqual({i['id'] for i in self.request(path)[1]['unsure']},{ids[1]})
   from hosting import document_scores
   rule=document_scores.fit([({'ocr':0,'paper':.34,'ratio':1.65},'document'),({'ocr':0,'paper':.2,'ratio':1.3},'ordinary')]*15)
   self.assertIn('document',rule)
   with db:db.execute("UPDATE training_rule SET rule=? WHERE module='documents' AND version=2",(json.dumps(rule),))
   # A model lacking a matching reader signature must not suggest releases.
   self.assertEqual({i['id'] for i in self.request(path)[1]['unsure']},{ids[1]})
   rule.update(model=worker.model)
   with db:db.execute("UPDATE training_rule SET rule=? WHERE module='documents' AND version=2",(json.dumps(rule),))
   page=self.request(path)[1]
   self.assertEqual({i['id'] for i in page['unsure']},set(ids[1:3]))
   self.assertEqual(self.request('/api/admin/training/photo/upload-'+ids[1]+'/preview',raw=True)[0],404)
   self.assertTrue(all(self.state(i)[0]=='document' for i in ids))
   selected=[dict(photo=i,notDocument=True,differentPhoto=True,members=['ben']) for i in ids[1:3]]
   self.assertEqual(self.request('/api/admin/held/add-many',dict(photos=selected))[1]['added'],2)
   self.assertEqual(self.request(path)[1]['filtered'],0)
   self.assertEqual(self.state(ids[-1])[0],'document')
 def test_restoring_a_privacy_rule_keeps_later_caps_without_the_photos(self):
  from hosting import screening as s,privacy_rounds,training,training_journal as j
  admin=self.server.admin
  self.server.uploads.close()
  private=privacy_rounds.Privacy(admin)
  private.scope=set()
  zone,other,_=s.ZONES
  def values(value):
   return {**dict.fromkeys(s.FIELDS,0.),zone:value}
  with opened(admin.store.db) as db:
   def learn(photo,score,vote):
    version=j.rule(db,'nudity')[0]
    training.open_round(db,'nudity',version,'Sky',[training.Card((photo,),'border',1,'day')])
    q=training.pending(db,'nudity')[0][0]
    training.answer(db,'nudity',0,version,'Sky',dict(answer=vote,reason='female',question=q,retry=str(q)))
    private.evidence={photo:values(score)}
    j.recalculate(admin,db,'nudity',view=private)
   def active():
    return json.loads(j.rule(db,'nudity')[1])
   learn('photo-a',.62,'keep')
   self.assertEqual(active()['thresholds'][zone],.65)
   learn('photo-b',.52,'hide')
   self.assertEqual(active()['ceilings'][zone],.50)
   private.evidence={}
   j.recalculate(admin,db,'nudity',2,view=private)
   self.assertEqual(active()['thresholds'][zone],.50)
   j.recalculate(admin,db,'nudity',1,view=private)
   self.assertEqual(active()['ceilings'][zone],.50)
   learn('photo-c',.60,'keep')
   self.assertEqual(active()['thresholds'][zone],.50)
   self.assertEqual(active()['thresholds'][other],.25)
   with patch.object(privacy_rounds.Privacy,'model','other-reader'):
    j.recalculate(admin,db,'nudity',1,view=private)
    self.assertFalse(active())

 def test_private_missing_example_does_not_stop_a_new_round_or_lose_the_cap(self):
  from hosting import screening as s,privacy_rounds,training
  self.server.uploads.close()
  private=privacy_rounds.Privacy(self.server.admin)
  a,b,_=s.ZONES
  old=dict.fromkeys(s.FIELDS,0.)
  old[a]=.47
  prior=dict(privacy_rounds.fit([(old,'hide','female')]),model=private.model)
  with opened(self.server.admin.store.db) as db:
   for photo,ans,reason in [('photo-a','hide','female'),('photo-b','keep','male')]:
    rid=training.open_round(db,'nudity',1,'Sky',[training.Card((photo,),'border',1,'day')])
    q=training.pending(db,'nudity')[0][0]
    training.answer(db,'nudity',0,1,'Sky',dict(answer=ans,reason=reason,question=q,retry=str(q)))
   private.evidence={'photo-b':{**old,b:.52}}
   changed=private.learn(db,prior)
   self.assertEqual(changed['thresholds'][b],.55)
   self.assertEqual(changed['ceilings'][a],.45)
   self.assertNotIn('.47',json.dumps(changed))
   self.assertNotIn('.52',json.dumps(changed))

 def test_privacy_audit_does_not_transfer_from_previous_default(self):
  from hosting import filter_audit as audit,screening,training_journal
  import hashlib
  store=self.server.uploads
  worker=store.processing_handlers['nudity']
  sig=worker.model
  with opened(store.db) as db:
   old=hashlib.sha256(json.dumps([sig,{}],separators=(',',':')).encode()).hexdigest()
   current=audit.policy(db,'nudity',sig)
   self.assertTrue(current)
   self.assertNotEqual(current,old)
   version=training_journal.rule(db,'nudity')[0]
   prior=dict(thresholds=dict.fromkeys(screening.ZONES,.25),ceilings=dict.fromkeys(screening.ZONES,.70))
   db.execute("UPDATE training_rule SET rule=? WHERE module='nudity' AND version=?",(json.dumps(prior),version))
   self.assertEqual(audit.policy(db,'nudity',sig),current)
   prior['ceilings'][screening.ZONES[0]]=.20
   db.execute("UPDATE training_rule SET rule=? WHERE module='nudity' AND version=?",(json.dumps(prior),version))
   self.assertNotEqual(audit.policy(db,'nudity',sig),current)

 def held_recheck_import(self,count=5):
  from hosting import screening
  from test_uploads import photo_at
  store=self.server.uploads
  store.ocr_function=lambda p:dict(suspected=False,reason='')
  worker=store.processing_handlers['nudity']
  class Reader:
   def check(self,path):return screening.admission(self.values)
   def close(self):pass
  store.screening=reader=Reader()
  batch=store.create_import({'source':'photo-folder','library':'TestBox'})['id']
  ids=[]
  for n in range(count):
   reader.values=dict.fromkeys(screening.FIELDS,0.)
   reader.values.update(FEMALE_BREAST_EXPOSED=.85 if n==1 else .1,context=.30)
   data=photo_at(20+n,'2020-05-04T11:00:00')
   with patch.object(worker,'admit',return_value=('hold','document' if n==2 else 'clear')):
    ids.append(store.receive(batch,str(n),'sample.jpg',io.BytesIO(data),len(data))['id'])
    checked(store,batch)
  photos=[dict(id=str(n),members=[] if n==3 else ['ben'],recognize=n==3) for n in range(count)]
  self.assertEqual(store.import_finish(batch,dict(photos=photos))['waiting'],count)
  store.close()
  if count>=5:worker.cache.erase('upload-'+ids[4])
  return ids

 def test_private_tab_returns_a_read_only_comparison_and_one_batch_action(self):
  ids=self.held_recheck_import()
  path='/api/admin/held'
  self.assertEqual(self.request(path+'?category=sensitive')[0],401)
  self.login()
  before=[self.state(i) for i in ids]
  all_photos=self.request(path+'?category=all')[1]
  self.assertNotIn('resumeParts',all_photos)
  self.assertTrue(all('privacyResult' not in p for p in all_photos['unsure']))
  private=self.request(path+'?category=sensitive')[1]
  self.assertEqual([self.state(i) for i in ids],before)
  self.assertEqual(private['recheck'],dict(recheck=3,flagged=1,unverified=1))
  verdicts={p['id']:p['privacyResult'] for p in private['unsure']}
  self.assertEqual([verdicts[i] for i in ids],['recheck','flagged','recheck','recheck','unverified'])
  part,=private['resumeParts']
  self.assertEqual(set(part['photos']),{ids[0],ids[2],ids[3]})
  self.assertEqual(self.request(path+'/resume-cleared',dict(part,confirmed=True))[1],dict(resumed=3,added=1))
  for i in (ids[1],ids[4]):
   self.assertEqual(self.state(i),before[ids.index(i)])
   self.assertEqual(self.request('/api/upload-media/'+i+'/thumb',raw=True)[0],404)
  self.assertEqual(self.request(path+'?category=sensitive')[1]['resumeParts'],[])

 def test_resume_recheck_keeps_all_other_gates_and_restores_hold_on_undo(self):
  from hosting.people_input import awaiting
  ids=self.held_recheck_import()
  route='/api/admin/held'
  post=route+'/resume-cleared'
  self.assertEqual(self.request(post,{})[0],401)
  self.login()
  def view():return self.request(route+'?category=recheck')[1]
  state=view()
  self.assertEqual(state['recheck'],dict(recheck=3,flagged=1,unverified=1))
  part,=state['resumeParts']
  self.assertEqual(set(part['photos']),{ids[0],ids[2],ids[3]})
  self.assertEqual(self.request(post,part)[0],400)
  payload=dict(part,confirmed=True)
  self.assertEqual(self.request(post,dict(payload,photos=[ids[1]]))[0],409)
  self.assertEqual(self.request(post,dict(payload,ticket='old'))[0],409)
  self.assertTrue(all(self.state(i)[1]['privacy']=='hold' for i in ids))
  code,result=self.request(post,payload)
  self.assertEqual(code,200,result)
  self.assertEqual(result,dict(resumed=3,added=1))
  self.assertEqual(self.request(post,payload)[0],409)
  self.assertEqual(self.state(ids[0])[0],'published')
  self.assertEqual(self.state(ids[2])[0],'document')
  self.assertIn('upload-'+ids[3],awaiting(self.server.admin))
  for i in ids[1:]:
   self.assertNotEqual(self.state(i)[0],'published')
   self.assertEqual(self.request('/api/upload-media/'+i+'/thumb',raw=True)[0],404)
  self.assertEqual(view()['recheck'],dict(recheck=0,flagged=1,unverified=1))
  self.assertEqual(self.request(route+'/undo',dict(batch=part['batch']))[0],200)
  self.assertEqual(self.state(ids[0])[1]['privacy'],'hold')
  self.assertEqual(self.state(ids[0])[0],'similar')

 def test_resume_recheck_across_pages_uses_only_the_previewed_photos(self):
  ids=self.held_recheck_import(28)
  self.login()
  route='/api/admin/held'
  state=self.request(route+'?category=recheck&limit=24')[1]
  self.assertEqual(len(state['unsure']),24)
  self.assertEqual([len(p['photos']) for p in state['resumeParts']],[24,2])
  added=0
  for part in state['resumeParts']:
   code,result=self.request(route+'/resume-cleared',dict(part,confirmed=True))
   self.assertEqual(code,200,result)
   added+=result['added']
  self.assertEqual(added,24)
  self.assertEqual(self.request(route+'/undo',dict(batch=part['batch']))[0],200)
  self.assertTrue(all(self.state(i)[0]!='published' for i in ids))

 def test_resume_recheck_detects_changed_media_and_manual_holds(self):
  ids=self.held_recheck_import(3)
  self.login()
  route='/api/admin/held'
  def part():return dict(self.request(route+'?category=recheck')[1]['resumeParts'][0],confirmed=True)
  before=part()
  store=self.server.uploads
  store.media(ids[0],'full').touch()
  self.assertEqual(self.request(route+'/resume-cleared',before)[0],409)
  after=part()
  self.assertEqual(after['photos'],[ids[2]])
  with opened(store.db) as db:
   store.processing_handlers['nudity'].decide_waiting(db,'upload-'+ids[2],'hide')
  self.assertEqual(self.request(route+'/resume-cleared',after)[0],409)
  self.assertTrue(all(self.state(i)[1]['privacy']=='hold' for i in ids))

 def test_private_recheck_is_admin_only_read_only_and_respects_decisions(self):
  from hosting import screening
  from test_uploads import photo_at
  store=self.server.uploads
  worker=store.processing_handlers['nudity']
  store.ocr_function=lambda p:dict(suspected=False,reason='')
  values=dict.fromkeys(screening.FIELDS,0.)
  class Reader:
   def check(self,path):return screening.admission(values.copy())
   def close(self):pass
  store.screening=Reader()
  # Make four existing holds using the previous broad policy.
  ids=[]
  with patch.object(worker,'admit',return_value=('hold','clear')):
   for i in range(4):
    values.update(context=.39,erotic=.99,FEMALE_BREAST_EXPOSED=.25 if i==1 else .249)
    ids.append(self.send(photo_at(37+i,'2020-05-04T11:00:00'))[1])
  store.close()
  worker.cache.erase('upload-'+ids[2])
  with opened(store.db) as db:
   worker.decide_waiting(db,'upload-'+ids[3],'hide')
   db.commit()
  prior=[self.state(i) for i in ids]
  self.assertTrue(all(d['privacy']=='hold' for _,d in prior))
  route='/api/admin/held?category='
  self.assertEqual(self.request(route+'recheck')[0],401)
  self.login()
  with patch.object(worker,'extract',side_effect=AssertionError('unexpected image read')):
   for category,expected in [('recheck',ids[:1]),('flagged',ids[1:2]),('unverified',ids[2:])]:
    status,result=self.request(route+category)
    self.assertEqual(status,200,result)
    self.assertEqual(result['recheck'],dict(recheck=1,flagged=1,unverified=2))
    self.assertEqual([p['id'] for p in result['unsure']],expected)
    self.assertTrue(all(p['private'] for p in result['unsure']))
    self.assertNotIn('0.39',json.dumps(result))
  self.assertEqual([self.state(i) for i in ids],prior)
  for i in ids:self.assertEqual(self.request('/api/upload-media/'+i+'/thumb',raw=True)[0],404)
  self.assertNotIn('recheck',self.request(route+'all')[1])
  with patch.object(worker.cache,'all',side_effect=sqlite3.OperationalError('busy')):
   self.assertEqual(self.request(route+'unverified')[1]['recheck']['unverified'],4)
  store.media(ids[0],'full').touch()
  self.assertEqual(self.request(route+'recheck')[1]['filtered'],0)
  self.assertEqual([self.state(i) for i in ids],prior)

 def test_pose_and_a_weak_scene_neither_block_intake_nor_hide_existing_items(self):
  from hosting import screening
  from test_uploads import photo_at
  values=dict.fromkeys(screening.FIELDS,0.)
  # Below both starting levels: a direct zone from .25 or a private scene from .40 would hold.
  values.update(context=.30,erotic=1.,BUTTOCKS_EXPOSED=1.,FEMALE_BREAST_EXPOSED=.15)
  class Reader:
   def check(self,path):return screening.admission(values)
   def close(self):pass
  store=self.server.uploads
  store.screening=Reader()
  batch,key=self.send(photo_at(17,'2020-05-04T11:00:00'))
  status,data=self.state(key)
  self.assertEqual((status,data['privacy']),('ready','clear'))
  worker=store.processing_handlers['nudity']
  self.assertEqual(worker.rating(values,{}),('sure-no',0))
  self.assertIsNone(worker.auto_kind(values,{}))
  self.assertNotIn('context',json.dumps(data))
  with store.connect() as db:
   self.assertNotIn('upload-'+key,worker.waiting(db))
   self.assertFalse(db.execute("SELECT count(*) FROM photo_hold WHERE reason='nudity'").fetchone()[0])

 def test_private_round_hides_one_and_releases_only_its_own_reason(self):
  from hosting import privacy_rounds,training
  admin=self.server.admin
  self.server.uploads.close()
  private=privacy_rounds.Privacy(admin)
  with opened(admin.store.db) as db:
   for reason in ('manual','nudity'):
    admin.decide_holds(db,admin.store.events(),reason,{'photo-b'},set(),'Sky')
   cards=[training.Card((p,),'border',1,'day') for p in ('photo-a','photo-b')]
   rid=training.open_round(db,'nudity',1,'Sky',cards)
   db.commit()
   for _ in range(2):
    q=training.current(db,'nudity',0)['question']
    training.answer(db,'nudity',0,1,'Sky',dict(question=q['id'],retry=str(q['id']),
        answer='hide' if q['photos']==['photo-a'] else 'keep'))
   db.commit()
   view=private.snapshot(db)
   db.execute('BEGIN IMMEDIATE')
   view.decide(db,rid,'Sky')
   self.assertEqual(set(db.execute("SELECT photo,reason FROM photo_hold WHERE released IS NULL")),
                    {('photo-a','nudity'),('photo-b','manual')})

 def test_unavailable_private_reader_retains_document_verdict_and_review_path(self):
  from hosting import screening,privacy_rounds
  from test_uploads import photo_at
  store=self.server.uploads
  admin=self.server.admin
  scores=dict.fromkeys(screening.FIELDS,0.)
  scores['paper']=.90
  class Reader:
   def check(self,path):return screening.admission(scores)
   def exchange(self,path):return scores
   def close(self):pass
  store.screening=Reader()
  store.ocr_function=lambda p:dict(suspected=False,reason='')
  private=privacy_rounds.Privacy(admin)
  store.processing_handlers={'nudity':private}
  with patch.object(private,'admit',return_value='unavailable'):
   batch,ident=self.send(photo_at(54,'2020-05-04T11:00:00'))
  store.close()
  with patch.object(admin.store,'connect',side_effect=sqlite3.OperationalError('busy')):
   self.assertEqual(private.admit(scores),'unavailable')
  with opened(admin.store.db) as db:
   self.assertIn('upload-'+ident,private.waiting(db))
   self.assertEqual(self.state(ident)[0],'document')
   private.decide_waiting(db,'upload-'+ident,'hide')
  self.assertNotIn('privacyReview',store.sender_batch(batch)['files'][0])

 def test_privacy_close_uses_prepared_evidence_and_respects_the_learned_zone(self):
  from hosting import screening as s,training,privacy_rounds
  store=self.server.uploads
  admin=self.server.admin
  admin.actor.name='Fern'
  store.close()
  private=privacy_rounds.Privacy(admin)
  values=dict.fromkeys(s.FIELDS,0.)
  values[s.ZONES[0]]=.52
  private.extract=lambda *_:values.copy()
  private.index=admin.review_index()
  private.score('photo-a',private.index['photo-a'][1])
  values[s.ZONES[0]]=.34
  private.score('photo-b',private.index['photo-b'][1])
  with opened(admin.store.db) as db:
   c=training.Card(('photo-a',),'border',1,'event')
   with db:training.save_round(db,'nudity',1,'Fern',[(c,'border')])
   q=training.pending(db,'nudity')[0][0]
   prior=private.cache.all
   def read(*args,**kwargs):
    self.assertFalse(db.in_transaction)
    return prior(*args,**kwargs)
   with patch.object(private.cache,'all',read),db:
    post=dict(retry='first',revision=0,answer='keep',question=q,reason='female')
    self.assertTrue(training.request(admin,db,'nudity/answer',True,post)[1]['closed'])
   self.assertEqual(private.admit(values)[0],'clear')
   cards={c.photos[0]:c for c in private.candidates(db)[1]}
   self.assertEqual(cards['photo-b'].kind,'sure-no')
   with db:db.execute("UPDATE training_rule SET rule='broken' WHERE module='nudity' AND version=2")
   self.assertEqual(private.admit(values),'unavailable')

 def test_privacy_round_on_held_upload_reuses_scores_without_publishing(self):
  from contextlib import closing
  from hosting import screening,processing
  from test_uploads import photo_at
  self.login()
  admin=self.server.admin
  store=self.server.uploads
  values=dict.fromkeys(screening.FIELDS,0.)
  values.update(paper=.9,erotic=.85,FEMALE_BREAST_EXPOSED=.85)
  class Reader:
   calls=0
   def check(self,path):
    self.calls+=1
    return screening.admission(values)
   def close(self):pass
  store.ocr_function=lambda p:dict(suspected=False,reason='')
  store.screening=Reader()
  batch,ident=self.send(photo_at(52,'2020-05-04T11:00:00'))
  store.close()
  photo='upload-'+ident
  with closing(admin.store.connect()) as db:
   while processing.work(db,store.processing_handlers):pass
   api='/api/admin/training/nudity'
   row=self.request(api+'/round')[1]
   self.assertEqual(row['question']['photos'],[photo])
   self.assertTrue(row['question']['private'])
   self.assertNotIn('0.85',json.dumps(row))
   self.assertEqual(self.request('/api/admin/training/photo/'+photo+'/preview',raw=True)[0],200)
   post=dict(retry='answer',revision=row['revision'],question=row['question']['id'],answer='keep')
   self.assertEqual(self.request(api+'/answer',dict(post,reason='random'))[0],400)
   self.assertTrue(self.request(api+'/answer',post)[1]['closed'])
   while processing.work(db,store.processing_handlers):pass
   self.assertEqual(store.screening.calls,1)
   self.assertEqual(self.state(ident)[0],'document')
   self.assertEqual(self.state(ident)[1]['privacy'],'clear')
   self.assertEqual(self.request(f'/api/upload-media/{ident}/full',raw=True)[0],404)
   self.assertEqual(self.request('/api/admin/held?category=ordinary')[1]['filtered'],0)
   modules=self.request('/api/admin/training')[1]['modules']
   row=next(i for i in modules if i['module']=='nudity')
   self.assertTrue(row['enabled'])
   self.assertEqual(row['sensitivity'],dict(female='high',male='high',breast='low'))
   self.assertNotIn('thresholds',row)
 def test_viewer_sender_and_admin_have_distinct_media_access(self):
  from test_uploads import photo_at
  store=self.server.uploads
  self.login();admin=self.cookie;self.cookie=''
  self.assertEqual(self.request('/api/uploads/batches')[0],401)
  batch,ident=self.send(photo_at(37,'2020-05-04T11:00:00'))
  other,copy=self.send(photo_at(37,'2020-05-04T11:00:00'))
  self.assertNotIn(batch,json.dumps(self.request('/api/uploads/batches/'+other)[1]))
  row=self.request('/api/uploads/batches/'+batch)[1]['files'][0]
  self.assertIn(batch,row['thumb'])
  def access(public,sender):
   for size in ('full','preview','thumb','print'):
    path=f'/api/upload-media/{ident}/{size}'
    for key,allowed in (('',public),(other,public),(batch,sender)):
     url=path+('?batch='+key if key else '')
     self.assertEqual(self.request(url,raw=True)[0],200 if allowed else 404,(size,allowed))
    private=f'/api/admin/upload-media/{ident}/{size}'
    self.assertEqual(self.request(private,raw=True)[0],401)
    self.assertEqual(self.request(private,headers={'Cookie':admin},raw=True)[0],200)
   self.assertEqual(self.request('/api/download/photo/upload-'+ident,raw=True)[0],200 if public else 404)
  access(False,True)
  with store.connect() as con:con.execute("UPDATE upload_files SET status='document' WHERE id=?",(ident,))
  access(False,True)
  with store.connect() as con:con.execute('UPDATE upload_batches SET published=1 WHERE id=?',(batch,))
  access(False,False)
  self.assertNotIn('thumb',self.request('/api/uploads/batches/'+batch)[1]['files'][0])
  with store.connect() as con:con.execute("UPDATE upload_files SET status='dismissed' WHERE id=?",(ident,))
  access(False,False)
  batch,ident=self.send(photo_at(49,'2020-05-05T13:00:00'))
  event=store.publish(batch,{'photos':[{'id':ident,'members':['ben'],'differentPhoto':True}]})['eventId']
  self.assertNotIn(batch,event)
  access(True,True)
  self.assertEqual(self.request('/api/admin/events/'+event,{'revision':0,'hiddenPhotos':['upload-'+ident]})[0],200)
  access(False,False)
  self.assertEqual(self.request('/api/admin/restore',{'photo':'upload-'+ident},headers={'Cookie':admin})[0],200)
  access(True,True)
  self.assertEqual(self.request('/api/admin/events/'+event,{'revision':2,'title':'Private outing','deleted':True})[0],200)
  access(False,False)
  view=self.request('/api/library/year/2020')[1]['events']
  self.assertEqual(next(e for e in view if e['id']==event),{'id':event,'deleted':True,'photos':[]})
  self.assertNotIn('Private outing',json.dumps(self.request('/api/album-edits')[1]))
  # A separate visible copy of the event can still reference the same photo.
  with store.connect() as con:
   original=json.loads(con.execute('SELECT payload FROM upload_events WHERE id=?',(event,)).fetchone()[0])
   con.execute('INSERT INTO upload_events VALUES(?,?)',('another-day',json.dumps(dict(original,id='another-day'))))
  access(True,True)
  self.assertEqual(self.request('/api/admin/uploads/batches',headers={'Cookie':admin})[0],200)

 def test_older_browser_draft_is_admin_only(self):
  from test_uploads import photo_at
  batch,ident=self.send(photo_at(61,'2020-05-04T11:00:00'))
  with self.server.uploads.connect() as db:
   db.execute("UPDATE upload_batches SET payload=json_remove(payload,'$.privateDraft') WHERE id=?",(batch,))
  path='/api/uploads/batches/'+batch
  self.assertEqual(self.request(path)[0],404)
  self.assertEqual(self.request(path+'/plan')[0],404)
  with self.assertRaises(LookupError):
   self.server.uploads.receive(batch,'new','sample.jpg',None,8)
  self.assertEqual(self.request(path+'/discard',{})[0],404)
  self.assertEqual(self.request('/api/upload-media/'+ident+'/thumb?batch='+batch,raw=True)[0],404)
  self.login()
  self.assertEqual(self.request('/api/admin/uploads/batches/'+batch+'/discard',{})[0],200)

 def test_discard_forgets_failed_staging_only_for_its_own_sender(self):
  from test_uploads import photo_at
  from hosting.uploads import clean_hints
  u=self.server.uploads
  picture=photo_at(64,'2020-05-05T11:00:00')
  def send(batch):
   i=u.receive(batch,'sample','sample.jpg',io.BytesIO(picture),len(picture),clean_hints('sample','2025-01-03T00:00:00Z'))['id']
   checked(u,batch)
   return i
  first,second,alone=[u.create({'title':'Day','kind':'day'})['id'] for _ in range(3)]
  with patch.object(u,'store_original',side_effect=OSError('synthetic refusal')):
   a=send(first);b=send(second)
   self.assertTrue(self.state(a)[1]['retryStorage'] and self.state(b)[1]['retryStorage'])
  raw=u.root/'raw'
  # checked() observes the committed status. The worker finishes staging
  # file cleanup under the upload lock after that commit, as discard expects.
  with u.lock:
   self.assertFalse((raw/a).exists());self.assertEqual((raw/b).read_bytes(),picture)
  self.assertEqual(self.request('/api/uploads/batches/'+second+'/discard',{})[0],200)
  self.assertFalse((raw/b).exists());self.assertEqual((raw/a).read_bytes(),picture)
  self.assertNotIn('retryStorage',self.state(b)[1])
  with u.connect() as con:
   self.assertIsNone(con.execute('SELECT file FROM upload_hints WHERE file=?',(b,)).fetchone())
   self.assertIsNotNone(con.execute('SELECT file FROM upload_hints WHERE file=?',(a,)).fetchone())
  self.assertEqual(send(first),a)
  self.assertEqual(u.original(a).read_bytes(),picture)
  picture=photo_at(68,'2020-05-06T11:00:00')
  with patch.object(u,'store_original',side_effect=OSError('synthetic refusal')):c=send(alone)
  self.assertTrue((raw/c).is_file())
  self.login()
  self.assertEqual(self.request('/api/admin/uploads/batches/'+alone+'/discard',{})[0],200)
  self.assertFalse((raw/c).exists())
  self.assertNotIn('retryStorage',self.state(c)[1])

 def test_discard_closes_one_browser_draft_without_publishing(self):
  from test_uploads import photo_at
  batch,ident=self.send(photo_at(59,'2020-05-05T11:00:00'))
  url='/api/uploads/batches/'+batch
  self.assertEqual(self.request(url+'/discard',{})[0],200)
  self.assertEqual(self.request(url)[0],404)
  self.assertEqual(self.request('/api/upload-media/'+ident+'/thumb?batch='+batch,raw=True)[0],404)
  self.assertEqual(self.request(url+'/publish',{'photos':[{'id':ident,'members':['ben']}]})[0],404)
  self.assertFalse(any('upload-'+ident==p['id'] for e in self.server.uploads.events() for p in e['photos']))
  self.assertTrue(self.server.uploads.original(ident).is_file())

 def finished_import(self,photos,sender='ben'):
  store=self.server.uploads
  batch=store.create_import({'source':'folder','library':'TestBox','sender':sender})['id']
  ids=[]
  for n,data in enumerate(photos):
   ids.append('upload-'+store.receive(batch,str(n),'picture.jpg',io.BytesIO(data),len(data))['id'])
  checked(store,batch)
  store.import_finish(batch,{'photos':[{'id':str(n),'members':['ben']} for n in range(len(photos))]})
  return batch,ids
 def test_hide_while_a_quality_score_arrives(self):
  self.login()
  self.assertIs(self.server.admin.import_review_lock,self.server.uploads.processing_commit)
  self.server.uploads.processing_handlers.clear()
  batch,ids=self.finished_import([held_scene(31)])
  api='/api/admin/imports/'
  body={'batch':batch}
  preview=self.request(api+'preview',body)[1]
  store=self.server.store;original=store.events
  pending=[True,True,True]
  def events():
   result=original()
   if pending:
    pending.pop()
    with opened(store.db) as db:db.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,0.5)',(ids[0],))
   return result
  with patch.object(store,'events',side_effect=events):
   code,receipt=self.request(api+'hide',dict(body,ticket=preview['ticket']))
  self.assertFalse(pending)
  self.assertEqual((code,receipt.get('count')),(200,1))
 def test_import_undo_keeps_a_separate_review_decision(self):
  self.login()
  batch,ids=self.finished_import([held_scene(31),held_scene(411),held_scene(132)])
  store=self.server.store
  store.review_add([{'kind':k,'photo':p,'score':.8} for k,p in zip(('sensitive','document'),ids)],'test')
  def change(action,**more):
   return self.request('/api/admin/imports/'+action,{'batch':batch,**more})
  preview=change('preview')[1]
  status,result=change('hide',ticket=preview['ticket'])
  self.assertEqual(status,200,result)
  self.assertEqual(result['count'],3)
  for kind,photo in zip(('sensitive','document'),ids):
   code,review=self.request('/api/admin/review/decide',{'kind':kind,'photos':[photo],'action':'hide'})
   self.assertEqual((code,review['decided'],review['changed']),(200,1,0))
  self.assertEqual(change('undo',undo=result['undo']),(200,{'count':1}))
  self.assertEqual(self.server.admin.hidden_ids(),set(ids[:2]))
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':ids[:2]})[0],200)
  self.assertEqual(self.server.admin.hidden_ids(),set())
 def test_last_reviewed_photo_retires_the_import_undo(self):
  self.login()
  batch,ids=self.finished_import([held_scene(31)])
  store=self.server.store
  store.review_add([{'kind':'sensitive','photo':ids[0],'score':.8}],'test')
  api='/api/admin/imports/'
  preview=self.request(api+'preview',{'batch':batch})[1]
  receipt=self.request(api+'hide',{'batch':batch,'ticket':preview['ticket']})[1]
  self.assertEqual(self.request('/api/admin/review/decide',{'kind':'sensitive','photos':ids,'action':'hide'})[0],200)
  self.assertIsNone(self.request('/api/admin/imports')[1]['imports'][0]['undo'])
  self.assertEqual(self.request(api+'undo',{'batch':batch,'undo':receipt['undo']})[0],409)
  self.assertEqual(self.server.admin.hidden_ids(),set(ids))
 def test_import_date_edit_survives_repeat_and_rejects_stale_undo(self):
  self.login();admin=self.server.admin;api='/api/admin/dates'
  data=held_scene(8)
  _,ids=self.finished_import([data])
  source=admin.album_index()[ids[0]][0]['id'];body={'event':source,'date':'1964'}
  ticket=self.request(api+'/preview',body)[1]['ticket']
  saved=self.request(api+'/apply',dict(body,ticket=ticket))[1]
  self.finished_import([data])
  self.assertEqual(admin.album_index()[ids[0]][1]['date'],'1964')
  self.assertEqual(sum(p['id']==ids[0] for e in self.server.store.events() for p in e['photos']),1)
  self.server.store.save(source,{'notes':'Later','revision':0})
  self.assertEqual(self.request(api+'/undo',{'undo':saved['undo']})[0],409)
  self.assertEqual(admin.album_index()[ids[0]][1]['date'],'1964')
 def test_private_homes_leave_a_manual_split_alone(self):
  self.login();u=self.server.uploads
  from hosting.uploads import save_homes
  save_homes(u.db,{'homes':[{'id':'one','lat':10,'lon':10}]})
  _,ids=self.finished_import([held_scene(n,date=f'2020-06-0{d}T08:00:00') for n,d in ((3,1),(9,2),(12,3))])
  src=self.server.admin.album_index()[ids[0]][0]['id'];dst='uploaded-event-two'
  u.move_photos(src,dst,ids[:1],title='Afternoon')
  before=u.events()
  rule={'homes':[],'grouping':{'weeklyHomeGroups':False,'awayKm':60,'bridgeKm':300}}
  api='/api/admin/homes'
  p=self.request(api+'/preview',rule)[1];self.assertEqual(p['moved'],0)
  self.assertEqual(self.request(api+'/apply',dict(rule,ticket=p['ticket']))[0],200)
  self.assertEqual(before,u.events())
 def test_previews_during_continuous_quality_writes(self):
  from hosting import home_rules
  self.login()
  # Only the preview may call the instrumented reader. Its test double writes
  # twice on every invocation, so an unrelated index read would skew the count.
  self.server.uploads.processing_handlers.clear()
  batch,ids=self.finished_import([held_scene(31)])
  store=self.server.store
  def preview(page,body,target,method):
   original=getattr(target,method)
   def score_during_read(*args):
    result=original(*args)
    # Independent commits during every calculation, even if it is retried.
    for score in (0.25,0.75):
     with opened(store.db) as db:db.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,?)',(ids[0],score))
    return result
   with patch.object(target,method,side_effect=score_during_read) as read:
    code,plan=self.request('/api/admin/'+page+'/preview',body)
   self.assertEqual(code,200,plan)
   self.assertEqual(read.call_count,1)
   self.assertTrue(plan['ticket'])
   return plan
  with self.subTest(page='homes'):
   preview('homes',{'homes':[],'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}},home_rules,'regroup')
  with self.subTest(page='imports'):
   self.assertEqual(preview('imports',{'batch':batch},store,'events')['count'],1)
  self.assertEqual(self.server.admin.hidden_ids(),set())
 def test_apply_homes_while_a_quality_score_arrives(self):
  from hosting import home_rules
  self.login()
  api='/api/admin/homes/'
  body={'homes':[],'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}}
  preview=self.request(api+'preview',body)[1]
  original=home_rules.regroup
  pending=[True,True]
  def regroup(*args):
   result=original(*args)
   if pending:
    pending.pop()
    with opened(self.server.store.db) as db:db.execute("INSERT OR REPLACE INTO photo_quality VALUES('photo-c',0.5)")
   return result
  with patch.object(home_rules,'regroup',side_effect=regroup):
   code,receipt=self.request(api+'apply',dict(body,ticket=preview['ticket']))
  # A quality score touches nothing a regroup reads, so the apply goes through on the first calculation.
  self.assertEqual(pending,[True])
  self.assertEqual(code,200,receipt)
 def test_pending_checkpoints_do_not_starve_home_apply(self):
  from hosting import home_rules
  import threading
  self.login()
  body={'homes':[],'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}}
  preview=self.request('/api/admin/homes/preview',body)[1]
  original=home_rules.regroup
  attempts=[]
  def checkpoint():
   guard=self.server.admin.import_review_lock
   acquired=guard.acquire(blocking=False)
   attempts.append(acquired)
   if acquired:
    try:
     with opened(self.server.store.db) as db:
      db.execute("INSERT OR REPLACE INTO photo_quality VALUES('other',?)",(len(attempts)/10,))
    finally:guard.release()
  def regroup(*args):
   result=original(*args)
   worker=threading.Thread(target=checkpoint)
   worker.start();worker.join(3)
   return result
  with patch.object(home_rules,'regroup',side_effect=regroup):
   code,receipt=self.request('/api/admin/homes/apply',dict(body,ticket=preview['ticket']))
  self.assertEqual(code,200,receipt)
  self.assertEqual(attempts,[False])

 def trip_question_fixture(self,n=2):
  from hosting.uploads import save_homes
  self.login()
  u=self.server.uploads
  u.processing_handlers.clear()
  rule={'homes':[{'id':'nest','lat':12,'lon':12}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  save_homes(u.db,rule)
  def shot(i,**where):
   return dict(id='upload-'+i,date='2018-02-01T10:00:00',thumb='/thumb/'+i,preview='/small/'+i,src='/full/'+i,people=['Jo'],**where)
  def event(key,photos,**attrs):
   e=dict(id=key,kind='day',title='Round',titleSource='auto',place='',photos=photos,
          cover=photos[0]['id'],start='2018-02-01',end='2018-02-01',hiddenPhotos=[],notes='')
   e.update(attrs)
   with opened(u.db) as db:db.execute('INSERT INTO upload_events VALUES(?,?)',(key,json.dumps(e)))
  event('uploaded-event-coast',[shot('x',lat=40,lon=40),shot('y',lat=40,lon=40.1)],
        kind='trip',title='Tide pools',titleSource='manual')
  event('uploaded-event-wait',[shot(str(i).zfill(3)) for i in range(n)])
  def snap():
   with opened(u.db) as db:return dict(db.execute('SELECT id,payload FROM upload_events'))
  return '/api/admin/homes/questions',snap,rule
 def test_trip_question_queue_without_preview_later_bulk_and_exact_undo(self):
  api,snap,rule=self.trip_question_fixture(15)
  start=snap()
  self.assertEqual(self.request('/api/admin/inbox')[1]['tripQuestions'],15)
  self.assertEqual(self.request(api+'?count=1')[1],{'total':15})
  code,q=self.request(api)
  self.assertEqual(code,200,q)
  self.assertEqual((q['total'],len(q['rows']),q['suggestedCount']),(15,12,15))
  self.assertEqual(len(self.request(api+'?offset=12')[1]['rows']),3)
  self.assertEqual(self.request(api+'?offset=-1')[0],400)
  r=q['rows'][0]
  self.assertEqual(r['suggested'],'kept:uploaded-event-coast')
  self.assertEqual(r['full'],'/full/000')
  self.assertIn('no_location',r['reason'])
  self.assertEqual(r['people'],['Jo'])
  self.assertEqual(snap(),start)
  later=dict(photo=r['photo'],choice='later',version=q['version'])
  self.assertEqual(self.request(api+'/apply',dict(later,choice='kept:wrong'))[0],409)
  self.assertEqual(self.request(api+'/apply',later)[0],200)
  self.assertEqual(self.request(api+'/apply',later)[0],409)
  saved=self.request(api)[1]
  self.assertEqual(saved['suggestedCount'],14)
  self.assertTrue(self.request(api+'?offset=12')[1]['rows'][-1]['later'])
  self.assertEqual(snap(),start)
  self.assertEqual(self.request(api+'/undo',dict(undo=saved['undo']))[0],200)
  q=self.request(api)[1]
  self.assertEqual(q['suggestedCount'],15)
  self.assertEqual(self.request(api+'/apply',dict(later,version=q['version']))[0],200)
  saved=self.request(api)[1]
  code,added=self.request(api+'/apply',dict(all=True,version=saved['version']))
  self.assertEqual(code,200,added)
  self.assertEqual(added['changed'],14)
  self.assertEqual(len(json.loads(snap()['uploaded-event-coast'])['photos']),16)
  q=self.request(api+'?offset=12')[1]
  self.assertEqual((q['total'],q['offset'],q['suggestedCount']),(1,0,0))
  self.assertTrue(q['rows'][0]['later'])
  self.assertEqual(self.request(api+'/undo',dict(undo=saved['undo']))[0],409)
  self.assertEqual(self.request(api+'/undo',dict(undo=q['undo']))[0],200)
  self.assertEqual(snap(),start)
  self.assertEqual(self.request(api)[1]['suggestedCount'],14)
 def test_trip_answers_go_through_while_the_album_works_in_the_background(self):
  # On a busy album, recognition and pet checks commit all the time. An answer was refused as stale on every try.
  from hosting import home_rules
  api,snap,rule=self.trip_question_fixture(3)
  u=self.server.uploads;original=home_rules.regroup
  def busy(key):
   # One background commit between the list and the answer. A real writer waits for the write lock; this fake
   # writes only on the first regroup, before the answer takes the lock.
   calls=[]
   def run(*args,**kwargs):
    if not calls:
     with opened(u.db) as other:other.execute("INSERT INTO settings VALUES(?,'1','') ON CONFLICT(key) DO UPDATE SET value=value+1",(key,))
    calls.append(1)
    return original(*args,**kwargs)
   return run
  q=self.request(api)[1];r=q['rows'][0]
  with patch('hosting.home_rules.regroup',side_effect=busy('revision.people')):
   code,done=self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))
  self.assertEqual(code,200,done);self.assertEqual(done['changed'],1)
  self.assertIn(r['photo'],[p['id'] for p in json.loads(snap()['uploaded-event-coast'])['photos']])
  q=self.request(api)[1]
  with patch('hosting.home_rules.regroup',side_effect=busy('revision.people')):
   code,done=self.request(api+'/apply',dict(all=True,version=q['version']))
  self.assertEqual(code,200,done);self.assertEqual(done['changed'],2)
  self.assertEqual(self.request(api+'/undo',dict(undo=done['undo']))[0],200)
  # Background cover and privacy passes change what a regroup reads, but not the stored events: on the owner's
  # album every answer and "Add all" was refused while they ran. The answer is checked again under the lock.
  for key in ('revision.covers','revision.holds','revision.uploads'):
   with self.subTest(key=key):
    q=self.request(api)[1];r=q['rows'][0]
    with patch('hosting.home_rules.regroup',side_effect=busy(key)):
     code,done=self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))
    self.assertEqual(code,200,done)
    self.assertIn(r['photo'],[p['id'] for p in json.loads(snap()['uploaded-event-coast'])['photos']])
    self.assertEqual(self.request(api+'/undo',dict(undo=done['undo']))[0],200)
  q=self.request(api)[1]
  with patch('hosting.home_rules.regroup',side_effect=busy('revision.covers')):
   code,done=self.request(api+'/apply',dict(all=True,version=q['version']))
  self.assertEqual(code,200,done);self.assertEqual(done['changed'],q['suggestedCount'])
  self.assertEqual(self.request(api+'/undo',dict(undo=done['undo']))[0],200)
  # A real edit to the photo's own event between the list and the answer still stops it, and nothing moves.
  q=self.request(api)[1];r=q['rows'][0]
  edited=[]
  def hide_it(*args,**kwargs):
   # The edit lands after the answer was calculated and before it takes the write lock.
   result=original(*args,**kwargs)
   if not edited:
    home=next(k for k,v in snap().items() if r['photo'] in [p['id'] for p in json.loads(v)['photos']])
    with opened(u.db) as other:
     self.assertEqual(other.execute("UPDATE upload_events SET payload=json_set(payload,'$.notes','edited') WHERE id=?",(home,)).rowcount,1)
    edited.append(1)
   return result
  with patch('hosting.home_rules.regroup',side_effect=hide_it):
   code,_=self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))
  self.assertEqual(code,409)
  self.assertNotIn(r['photo'],[p['id'] for p in json.loads(snap()['uploaded-event-coast'])['photos']])
 def test_trip_answer_refused_when_an_event_changes_just_before_the_regroup(self):
  # An edit between the list check and the regroup's own snapshot is checked again. A renamed destination is
  # the same trip, so the answer goes there; a destination that is gone refuses the answer, and nothing moves.
  from hosting import home_rules
  api,snap,rule=self.trip_question_fixture(3)
  u=self.server.uploads;original=home_rules.change
  def edit_first(change):
   def run(*args,**kwargs):
    with opened(u.db) as other:
     raw=other.execute("SELECT payload FROM upload_events WHERE id='uploaded-event-coast'").fetchone()[0]
     other.execute("UPDATE upload_events SET payload=? WHERE id='uploaded-event-coast'",(json.dumps(dict(json.loads(raw),**change)),))
    return original(*args,**kwargs)
   return run
  for body in ('one','all'):
   with self.subTest(body=body):
    q=self.request(api)[1];r=q['rows'][0]
    request=dict(photo=r['photo'],choice=r['suggested'],version=q['version']) if body=='one' else dict(all=True,version=q['version'])
    with patch('hosting.home_rules.change',side_effect=edit_first(dict(title='Rock pools'))):
     code,done=self.request(api+'/apply',request)
    self.assertEqual(code,200,done)
    coast=json.loads(snap()['uploaded-event-coast'])
    self.assertEqual(coast['title'],'Rock pools')
    self.assertIn(r['photo'],[p['id'] for p in coast['photos']])
    self.assertEqual(self.request(api+'/undo',dict(undo=done['undo']))[0],200)
  for body in ('one','all'):
   with self.subTest(body=body,gone=True):
    q=self.request(api)[1];r=q['rows'][0]
    request=dict(photo=r['photo'],choice=r['suggested'],version=q['version']) if body=='one' else dict(all=True,version=q['version'])
    with patch('hosting.home_rules.change',side_effect=edit_first(dict(deleted=True))):
     code,_=self.request(api+'/apply',request)
    self.assertEqual(code,409)
    self.assertTrue(all(p['id']!=r['photo'] for p in json.loads(snap()['uploaded-event-coast'])['photos']))
    with opened(u.db) as other:
     raw=other.execute("SELECT payload FROM upload_events WHERE id='uploaded-event-coast'").fetchone()[0]
     other.execute("UPDATE upload_events SET payload=? WHERE id='uploaded-event-coast'",(json.dumps({k:v for k,v in json.loads(raw).items() if k!='deleted'}),))
 def test_add_all_places_the_rest_when_one_suggested_trip_is_no_longer_offered(self):
  # "Add all" sent every suggestion at once. When one kept trip was no longer offered for its photo, the whole
  # answer was refused and the same list came back on every click. Now that photo stays open and the rest go.
  from hosting import home_rules
  api,snap,rule=self.trip_question_fixture(4)
  u=self.server.uploads
  far=dict(id='uploaded-event-far',kind='trip',title='Fern Isle',titleSource='manual',place='',hiddenPhotos=[],notes='',
           photos=[dict(id='upload-f1',date='2019-07-01T10:00:00',thumb='/thumb/f1',lat=-40,lon=-40,people=['Jo'])],
           cover='upload-f1',start='2019-07-01',end='2019-07-01')
  with opened(u.db) as db:db.execute('INSERT INTO upload_events VALUES(?,?)',(far['id'],json.dumps(far)))
  q=self.request(api)[1]
  self.assertEqual(q['suggestedCount'],4)
  stale=q['rows'][0]['photo']
  # The regroup names exactly the photo whose kept trip is not offered.
  with opened(u.db) as db:
   new,clean=home_rules.check(home_rules.settings(db,u))
   with self.assertRaises(home_rules.Stale) as caught:
    home_rules.regroup(db,u,new['grouping'],clean,self.server.admin.hidden_ids(),
                       {stale:'kept:uploaded-event-far',q['rows'][1]['photo']:'kept:uploaded-event-coast'})
  self.assertEqual(caught.exception.ids,{stale})
  with opened(u.db) as db:
   db.execute("UPDATE trip_questions SET payload=json_set(payload,'$.suggested','kept:uploaded-event-far') WHERE photo=?",(stale,))
  code,done=self.request(api+'/apply',dict(all=True,version=q['version']))
  self.assertEqual(code,200,done)
  self.assertEqual((done['changed'],done['skipped']),(3,1))
  coast=[p['id'] for p in json.loads(snap()['uploaded-event-coast'])['photos']]
  self.assertNotIn(stale,coast)
  self.assertEqual(len(coast),5)
  self.assertNotIn(stale,[p['id'] for p in json.loads(snap()['uploaded-event-far'])['photos']])
  left=self.request(api)[1]
  self.assertEqual([r['photo'] for r in left['rows']],[stale])
  # The skipped photo is still a question with its real suggestion, and one answer places it.
  code,one=self.request(api+'/apply',dict(photo=stale,choice=left['rows'][0]['suggested'],version=left['version']))
  self.assertEqual(code,200,one)
  self.assertIn(stale,[p['id'] for p in json.loads(snap()['uploaded-event-coast'])['photos']])
  # When none of the picks fits any more, the answer is refused and nothing moves.
  self.assertEqual(self.request(api+'/undo',dict(undo=one['undo']))[0],200)
  q=self.request(api)[1]
  before=snap()
  with opened(u.db) as db:db.execute("UPDATE trip_questions SET payload=json_set(payload,'$.suggested','kept:uploaded-event-far')")
  self.assertEqual(self.request(api+'/apply',dict(all=True,version=q['version']))[0],409)
  self.assertEqual(snap(),before)
 def test_trip_answer_uses_the_fresh_calculation_when_the_destination_changed_meanwhile(self):
  # Between the first calculation and the write lock, another change to the destination trip (a new name, another
  # placed photo) made the events to write differ, and the answer was refused. The fresh calculation is applied.
  from hosting import home_rules
  api,snap,rule=self.trip_question_fixture(3)
  u=self.server.uploads;original=home_rules.regroup
  q=self.request(api)[1];r=q['rows'][0]
  renamed=[]
  def rename_after(*args,**kwargs):
   result=original(*args,**kwargs)
   if not renamed:
    with opened(u.db) as other:
     self.assertEqual(other.execute("""UPDATE upload_events SET payload=json_set(payload,'$.title','Rock pools')
      WHERE id='uploaded-event-coast'""").rowcount,1)
    renamed.append(1)
   return result
  with patch('hosting.home_rules.regroup',side_effect=rename_after):
   code,done=self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))
  self.assertEqual(code,200,done)
  coast=json.loads(snap()['uploaded-event-coast'])
  self.assertEqual(coast['title'],'Rock pools')
  self.assertIn(r['photo'],[p['id'] for p in coast['photos']])
  self.assertEqual(len(coast['photos']),3)
 def test_admin_counter_does_not_outdate_the_trip_list_on_screen(self):
  # Opening the admin page counts trip questions and rebuilds the list when background passes changed the album.
  # An answer to the list on screen was then refused although the list itself was the same.
  api,snap,rule=self.trip_question_fixture(3)
  u=self.server.uploads
  q=self.request(api)[1];r=q['rows'][0]
  with opened(u.db) as db:db.execute("INSERT INTO settings VALUES('revision.covers','7','') ON CONFLICT(key) DO UPDATE SET value=value+1")
  self.assertEqual(self.request('/api/admin/inbox')[1]['tripQuestions'],3)
  self.assertEqual(self.request(api)[1]['version'],q['version'])
  code,done=self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))
  self.assertEqual(code,200,done)
  # A list that really changed still gets a new version, and an answer to the old one is refused.
  q=self.request(api)[1]
  self.assertEqual(self.request(api+'/undo',dict(undo=done['undo']))[0],200)
  self.assertNotEqual(self.request(api)[1]['version'],q['version'])
  self.assertEqual(self.request(api+'/apply',dict(photo=r['photo'],choice=r['suggested'],version=q['version']))[0],409)
 def test_trip_question_all_uses_server_picks_with_no_page_or_request_body_limit(self):
  api,snap,rule=self.trip_question_fixture(501)
  start=snap()
  q=self.request(api+'?offset=492')[1]
  self.assertEqual(len(q['rows']),9)
  code,r=self.request(api+'/apply',dict(all=True,version=q['version']))
  self.assertEqual(code,200,r)
  self.assertEqual(r['changed'],501)
  self.assertEqual(self.request(api+'?count=1')[1],{'total':0})
  self.assertEqual(self.request(api+'/undo',dict(undo=r['undo']))[0],200)
  self.assertEqual(snap(),start)
 def test_trip_question_survives_lock_and_never_serves_hidden_photos(self):
  api,snap,rule=self.trip_question_fixture()
  q=self.request(api)[1]
  self.assertEqual(q['total'],2)
  key='uploaded-event-wait'
  with opened(self.server.uploads.db) as db:
   db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES(?,?,?,?,?)',
              ('pair',key,'upload-000','upload-001','batch'))
  self.assertEqual(self.request(api+'/apply',dict(version=q['version'],all=True))[0],409)
  locked=self.request(api)[1]
  self.assertEqual((locked['total'],locked['suggestedCount']),(2,0))
  self.assertTrue(all(r['protected'] and r['event']==key for r in locked['rows']))
  with opened(self.server.uploads.db) as db:
   saved=json.loads(db.execute("SELECT payload FROM trip_questions WHERE photo='upload-000'").fetchone()[0])
   self.assertEqual(saved['options'][0]['key'],'kept:uploaded-event-coast')
   db.execute("UPDATE upload_events SET payload=json_set(payload,'$.hiddenPhotos',json_array('upload-000')) WHERE id=?",(key,))
  current=self.request(api)[1]
  self.assertEqual(current['total'],1)
  self.assertNotIn('/full/000',json.dumps(current))
  self.assertEqual(self.request(api+'/apply',dict(photo='upload-000',choice='own',version=current['version']))[0],409)
  with opened(self.server.uploads.db) as db:
   db.execute("DELETE FROM photo_stacks WHERE id='pair'")
   db.execute("UPDATE upload_events SET payload=json_set(payload,'$.hiddenPhotos',json_array()) WHERE id=?",(key,))
  self.assertEqual(self.request(api)[1]['suggestedCount'],2)
 def test_trip_question_admin_only_cache_refresh_and_deleted_destination(self):
  from hosting import home_rules
  base='/api/admin/homes/questions'
  self.assertEqual(self.request(base)[0],401)
  self.assertEqual(self.request(base+'/apply',dict(all=True))[0],401)
  self.assertEqual(self.request(base+'/undo',dict(undo='stale'))[0],401)
  api,snap,rule=self.trip_question_fixture(1)
  with patch.object(home_rules,'questions',side_effect=AssertionError('session discovery')):
   before=self.request('/api/admin/session')[1]['waiting']
  q=self.request(api)[1]
  self.assertEqual(self.request('/api/admin/session')[1]['waiting'],before+1)
  with patch.object(home_rules,'questions',side_effect=AssertionError('unexpected rediscovery')):
   self.assertEqual(self.request(api+'?count=1')[1],{'total':1})
   self.assertEqual(self.request(api)[1],q)
  self.server.store.save('uploaded-event-coast',dict(revision=0,title='The bay'))
  renamed=self.request(api)[1]
  self.assertEqual(renamed['rows'][0]['trip'],'The bay')
  self.assertEqual(self.request(api+'/apply',dict(all=True,version=q['version']))[0],409)
  self.server.store.save('uploaded-event-coast',dict(revision=1,deleted=True))
  current=self.request(api)[1]
  self.assertNotIn('The bay',json.dumps(current))
  self.assertNotIn('Tide pools',json.dumps(current))
  self.assertEqual(current['suggestedCount'],0)
  self.assertEqual(self.request(api+'/apply',dict(all=True,version=current['version']))[0],409)
 def test_trip_question_single_and_regroup_undo_restore_queue(self):
  api,snap,rule=self.trip_question_fixture(1)
  homes='/api/admin/homes/'
  before=snap()
  for choice in ('home','own','kept:uploaded-event-coast'):
   q=self.request(api)[1]
   code,action=self.request(api+'/apply',dict(photo='upload-000',choice=choice,version=q['version']))
   self.assertEqual(code,200,(choice,action))
   self.assertEqual(self.request(api)[1]['total'],0)
   self.assertNotIn('tripQuestions',self.request('/api/admin/inbox')[1])
   self.assertFalse(self.request(homes[:-1])[1]['undo'])
   self.assertEqual(self.request(api+'/undo',dict(undo=action['undo']))[0],200)
   self.assertEqual(snap(),before)
  q=self.request(api)[1]
  body=dict(rule,choices={'upload-000':'separate'})
  code,p=self.request(homes+'preview',body)
  self.assertEqual(code,200,p)
  self.assertEqual(self.request(api)[1],q)
  code,r=self.request(homes+'apply',dict(body,ticket=p['ticket']))
  self.assertEqual(code,200,r)
  self.assertEqual(self.request(api)[1]['total'],0)
  self.assertEqual(self.request(homes+'undo',dict(undo=r['undo']))[0],200)
  self.assertEqual(self.request(api)[1]['total'],1)
  self.assertEqual(snap(),before)
 def test_many_trip_choices_stay_independent_across_rounds(self):
  self.login()
  api='/api/admin/homes/'
  u=self.server.uploads
  u.processing_handlers.clear()
  rule={'homes':[{'id':'nest','lat':12,'lon':12}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  def shot(n,**location):
   return dict(id='upload-'+str(n).zfill(32),date='2018-02-01T10:00:00',thumb='/thumb',people=[],**location)
  first=shot(1,lat=40,lon=40)
  home=shot(2,lat=12,lon=12)
  mobile=shot(3,lat=12,lon=12.4)
  unknown=[shot(i) for i in range(10,110)]
  key='uploaded-event-round'
  event=dict(id=key,kind='day',title='One day',titleSource='auto',place='',photos=[first,home,mobile,*unknown],
             cover=first['id'],start='2018-02-01',end='2018-02-01')
  with opened(u.db) as db:db.execute("INSERT INTO upload_events VALUES(?,?)",(key,json.dumps(event)))
  def snapshot():
   with opened(u.db) as db:return dict(db.execute('SELECT id,payload FROM upload_events'))
  def place():
   return {p['id']:e for e in map(json.loads,snapshot().values()) for p in e['photos']}
  def apply(choices):
   body=dict(rule,choices=choices)
   code,p=self.request(api+'preview',body)
   self.assertEqual(code,200,p)
   code,r=self.request(api+'apply',dict(body,ticket=p['ticket']))
   self.assertEqual(code,200,r)
   return r
  picks={p['id']:'separate' for p in unknown[:-2]}
  picks[unknown[-2]['id']]='home'
  picks[first['id']]='confirm'
  self.assertGreater(len(json.dumps(picks)),4096)
  apply(picks)
  saved=snapshot()
  grouped=place()
  self.assertEqual(len(grouped),103)
  self.assertEqual(len(grouped[unknown[0]['id']]['photos']),1)
  self.assertEqual(grouped[unknown[-2]['id']]['id'],grouped[home['id']]['id'])
  rule['grouping']['awayKm']=10
  later=apply({})
  self.assertEqual([q['photo'] for q in later['pending']],[unknown[-1]['id']])
  self.assertEqual(place()[mobile['id']]['kind'],'trip')
  self.assertEqual(place()[unknown[-2]['id']]['kind'],'day')
  self.assertNotEqual(place()[unknown[-1]['id']]['id'],place()[home['id']]['id'])
  self.assertEqual(self.request(api+'undo',dict(undo=later['undo']))[0],200)
  self.assertEqual(saved,snapshot())

 def test_short_trip_growing_through_manual_paths(self):
  from test_uploads import photo_at
  u=self.server.uploads
  def make(key,short):
   key='uploaded-event-trip-'+key
   photo=dict(id='upload-'+key,date='2018-02-01T10:00:00',thumb='/thumb',lat=40,lon=40,people=[])
   event=dict(id=key,title='Trip',titleSource='auto',kind='trip',photos=[photo],place='',
              start='2018-02-01',end='2018-02-01',cover=photo['id'])
   if short:event['shortTrip']=True
   with opened(u.db) as db:db.execute('INSERT INTO upload_events VALUES(?,?)',(key,json.dumps(event)))
   return key,photo['id']
  for action in ('merge','move','absorb','held'):
   with self.subTest(action=action):
    dst,twin=make(action,True)
    if action=='held':
     _,i=self.send(photo_at(39,'2018-02-01T10:00:00',(40,40)))
     with opened(u.db) as db:db.execute("UPDATE upload_files SET status='similar' WHERE id=?",(i,))
     u.held_add_behind([(i,twin)],'batch',set())
    else:
     src,p=make(action+'-src',False)
     if action=='merge':u.merge_event(src,dst,on_trip=True)
     elif action=='move':u.move_photos(src,dst,[p],on_trip=True)
     else:u.absorb_event(src,dst)
    with opened(u.db) as db:event=json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?',(dst,)).fetchone()[0])
    self.assertEqual(len(event['photos']),2)
    self.assertNotIn('shortTrip',event)

 def test_short_trip_manual_title_and_protected_kind_flip(self):
  from hosting.uploads import edited_event
  u=self.server.uploads
  self.login()
  api='/api/admin/homes/'
  key='uploaded-event-trip-short'
  shot=dict(id='upload-a',date='2018-02-01T10:00:00',thumb='/thumb',lat=40,lon=40,people=[])
  event=dict(id=key,title='One trip',titleSource='auto',kind='trip',shortTrip=True,photos=[shot],
             place='',start='2018-02-01',end='2018-02-01',cover=shot['id'])
  self.assertNotIn('shortTrip',json.loads(edited_event(dict(event,photos=[shot,dict(shot,id='b')]))))
  self.assertNotIn('shortTrip',json.loads(edited_event(dict(event,kind='day'))))
  with opened(u.db) as db:
   db.execute("INSERT INTO upload_events VALUES(?,?)",(key,json.dumps(event)))
   db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,?)",(key,shot['id'],'{}','demo'))
  def current():
   with opened(u.db) as db:return json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?',(key,)).fetchone()[0])
  rule={'homes':[{'id':'nest','lat':40,'lon':40}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  for manual in (False,True):
   if manual:
    self.server.store.save(key,dict(revision=0,title='Edited'))
    rule.update(choices={shot['id']:'confirm'})
   code,p=self.request(api+'preview',rule)
   self.assertEqual(code,200,p)
   self.assertEqual(len(p['short']),int(manual))
   code,receipt=self.request(api+'apply',dict(rule,ticket=p['ticket']))
   self.assertEqual(code,200,receipt)
   self.assertNotIn('shortTrip',current())
   self.assertEqual(current()['kind'],'trip' if manual else 'day')
   self.assertEqual(self.request(api+'undo',dict(undo=receipt['undo']))[0],200)
   self.assertEqual(current(),event)

 def test_trip_review_choices_are_previewed_validated_and_reversible(self):
  from hosting.uploads import save_homes
  from test_uploads import photo_at
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  self.login()
  api='/api/admin/homes'
  rule={'homes':[{'id':'nest','lat':12,'lon':12}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  _,ids=self.finished_import([photo_at(4,'2018-02-01T10:00:00',(40,40)),
                              photo_at(15,'2018-02-01T20:00:00'),
                              photo_at(31,'2018-03-08T10:00:00',(35,35))])
  def snap():
   with opened(u.db) as db:return dict(db.execute('SELECT id,payload FROM upload_events'))
  start=snap()
  def preview(**kw):
   status,p=self.request(api+'/preview',dict(rule,**kw))
   self.assertEqual(status,200,p)
   return p
  p=preview()
  self.assertCountEqual([s['photo'] for s in p['short']],[ids[0],ids[2]])
  self.assertEqual([s['photo'] for s in p['pending']],[ids[1]])
  self.assertEqual(self.request(api+'/preview',dict(rule,choices={ids[1]:'invalid'}))[0],409)
  choices={ids[1]:p['pending'][0]['options'][0]['key'],ids[2]:'confirm'}
  self.assertEqual(self.request(api+'/apply',dict(rule,ticket=p['ticket'],choices=choices))[0],409)
  second=preview(choices=choices)
  self.assertEqual(snap(),start)
  code,r=self.request(api+'/apply',dict(rule,ticket=second['ticket'],choices=choices))
  self.assertEqual(code,200,r)
  events=[json.loads(raw) for raw in snap().values()]
  self.assertEqual(sorted(len(e['photos']) for e in events if e['kind']=='trip'),[1,2])
  self.assertFalse(any(e.get('shortTrip') for e in events))
  self.assertEqual(self.request(api+'/undo',{'undo':r['undo']})[0],200)
  self.assertEqual(snap(),start)
  code,r=self.request(api+'/apply',dict(rule,ticket=p['ticket']))
  self.assertEqual(code,200,r)
  self.assertEqual(sum(bool(json.loads(raw).get('shortTrip')) for raw in snap().values()),2)
  self.assertEqual(self.request(api+'/undo',{'undo':r['undo']})[0],200)

 def test_referenced_auto_events_keep_members_and_undo_type_only(self):
  from hosting.uploads import save_homes
  from test_uploads import photo_at
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  self.login()
  api='/api/admin/homes'
  rule={'homes':[{'id':'nest','lat':12,'lon':12}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  for month in range(1,6):
   self.finished_import([photo_at(3+month*15+j*6,f'2018-{month:02d}-03T08:0{j}:00',(40,40)) for j in range(2)])
  def snapshot():
   with opened(u.db) as db:
    return {i:json.loads(raw) for i,raw in db.execute('SELECT id,payload FROM upload_events')}
  groups=sorted(snapshot().values(),key=lambda e:e['start'])
  self.assertEqual(len(groups),5)
  with opened(u.db) as db:
   for n,e in enumerate(groups):
    key=e['id'];a,b=[p['id'] for p in e['photos']]
    if n==0:
     db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,?)",(key,a,'{}','demo'))
    elif n==1:
     db.execute("INSERT INTO series(id,event,photos,created_at) VALUES(?,?,?,?)",('series',key,json.dumps([a,b]),'now'))
    elif n==2:
     db.execute("INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at) VALUES(?,?,?,?,?,?,?)",
                (key,json.dumps([a,b]),'[]','keep','demo',1,'now'))
    else:
     db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES(?,?,?,?,?)',(str(n),key,a,b,'batch'))
     if n==4:
      e['photos'][0].update(lat=12,lon=12)
      db.execute('UPDATE upload_events SET payload=? WHERE id=?',(json.dumps(e),key))
  before=snapshot()
  code,plan=self.request(api+'/preview',rule)
  self.assertEqual(code,200,plan)
  self.assertEqual(snapshot(),before)
  self.assertEqual((plan['typeOnly'],plan['moved'],plan['tripsAfter']-plan['tripsBefore']),(4,0,4))
  self.assertEqual(plan['mixed'],[dict(id=key,title=e['title'],home=1,away=1,unknown=0)])
  code,r=self.request(api+'/apply',dict(rule,ticket=plan['ticket']))
  self.assertEqual(code,200,r)
  self.assertEqual(snapshot(),{i:(e if i==key else dict(e,kind='trip')) for i,e in before.items()})
  again=self.request(api+'/preview',rule)[1]
  self.assertEqual((again['typeOnly'],again['moved']),(0,0))
  self.assertEqual(self.request(api+'/undo',{'undo':r['undo']})[0],200)
  self.assertEqual(snapshot(),before)

 def test_kept_events_follow_located_photos_and_take_doubtful_photos(self):
  # Fictional copies of the owner's Preview 4 cases: a referenced trip with one photo without a location, a trip
  # before any home is known, an edited trip, a lone photo next to it and a photo without a location on its dates.
  from hosting.uploads import save_homes
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  self.login()
  api='/api/admin/homes'
  rule={'homes':[{'id':'nest','lat':12,'lon':12,'from':'2018-01-01','until':None}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':60,'bridgeKm':300}}
  def shot(i,date,where=None):
   s=dict(id='upload-'+i,date=date,thumb='/t/'+i,preview='/p/'+i,src='/s/'+i,people=[])
   if where:s.update(lat=where[0],lon=where[1])
   return s
  def put(key,shots,**extra):
   e=dict(id=key,title=extra.pop('title','Auto · '+shots[0]['date'][:10]),titleSource='auto',kind=extra.pop('kind','day'),
          place='',start=shots[0]['date'][:10],end=shots[-1]['date'][:10],photos=shots,cover=shots[0]['id'],
          hiddenPhotos=[],notes='',**extra)
   with opened(u.db) as db:db.execute('INSERT INTO upload_events VALUES(?,?)',(key,json.dumps(e)))
  put('uploaded-event-stacked',[shot('a1','2018-05-02T08:00:00',(40,40)),shot('a2','2018-05-02T09:00:00',(40,40.01)),
                                shot('a3','2018-05-02T10:00:00')])
  put('uploaded-event-early',[shot('b1','2017-06-01T08:00:00',(40,40)),shot('b2','2017-06-01T09:00:00',(40,40))])
  put('uploaded-event-edited',[shot('c1','2018-08-01T08:00:00',(35,35)),shot('c2','2018-08-01T09:00:00',(35,35))])
  put('uploaded-event-lone',[shot('l','2018-08-02T08:00:00',(35,35))],kind='trip',shortTrip=True)
  put('uploaded-event-nogps',[shot('m','2018-08-01T12:00:00')])
  with opened(u.db) as db:
   for n,key in enumerate(('uploaded-event-stacked','uploaded-event-early')):
    e=json.loads(db.execute('SELECT payload FROM upload_events WHERE id=?',(key,)).fetchone()[0])
    db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES(?,?,?,?,?)',
               (str(n),key,e['photos'][0]['id'],e['photos'][1]['id'],'batch'))
  self.server.store.save('uploaded-event-edited',dict(revision=0,title='Seaside'))
  def snap():
   with opened(u.db) as db:return {i:json.loads(raw) for i,raw in db.execute('SELECT id,payload FROM upload_events')}
  start=snap()
  code,p=self.request(api+'/preview',rule)
  self.assertEqual(code,200,p)
  self.assertEqual(snap(),start)
  self.assertEqual(p['typeOnly'],2)
  self.assertEqual([(k['id'],k['reason'],k['start']) for k in p['kept']],[('uploaded-event-early','noHome','2017-06-01')])
  rows={r['photo']:r for r in p['pending']}
  self.assertEqual(set(rows),{'upload-m','upload-l'})
  for pid,reason in (('upload-m',['no_location','trip_dates']),('upload-l',['near_trip'])):
   self.assertEqual(rows[pid]['suggested'],'kept:uploaded-event-edited')
   self.assertEqual(rows[pid]['reason'],reason)
   self.assertIn(dict(key='kept:uploaded-event-edited',place='',date='2018-08-01',kept=True,title='Seaside'),rows[pid]['options'])
  self.assertEqual(rows['upload-m']['full'],'/s/m')
  self.assertFalse(any(s['photo']=='upload-l' for s in p['short']))
  self.assertEqual(self.request(api+'/preview',dict(rule,choices={'upload-m':'kept:uploaded-event-early'}))[0],409)
  # A saved title shows in the offer; a removed trip is never offered.
  self.server.store.save('uploaded-event-lone',dict(revision=0,deleted=True))
  removed=self.request(api+'/preview',rule)[1]
  self.assertFalse(any(r['photo']=='upload-l' for r in removed['pending']+removed['short']))
  with opened(self.server.store.db) as db:db.execute("DELETE FROM edits WHERE id='uploaded-event-lone'")
  self.server.store.save('uploaded-event-stacked',dict(revision=0,deleted=True))
  self.assertFalse(any(o['key']=='kept:uploaded-event-stacked' for r in self.request(api+'/preview',rule)[1]['pending'] for o in r['options']))
  self.server.store.save('uploaded-event-edited',dict(revision=1,title='Seaside days'))
  self.assertEqual({r['trip'] for r in self.request(api+'/preview',rule)[1]['pending']},{'Seaside days'})
  with opened(self.server.store.db) as db:db.execute("DELETE FROM edits WHERE id='uploaded-event-stacked'")
  start=snap()
  choices={pid:'kept:uploaded-event-edited' for pid in rows}
  second=self.request(api+'/preview',dict(rule,choices=choices))[1]
  code,r=self.request(api+'/apply',dict(rule,ticket=second['ticket'],choices=choices))
  self.assertEqual(code,200,r)
  after=snap()
  edited=after['uploaded-event-edited']
  self.assertEqual((edited['kind'],[q['id'] for q in edited['photos']],edited['end']),
                   ('trip',['upload-c1','upload-c2','upload-m','upload-l'],'2018-08-02'))
  self.assertEqual(after['uploaded-event-stacked']['kind'],'trip')
  self.assertEqual(after['uploaded-event-early']['kind'],'day')
  self.assertNotIn('uploaded-event-lone',after)
  self.assertNotIn('uploaded-event-nogps',after)
  with opened(self.server.store.db) as db:
   self.assertEqual(json.loads(db.execute("SELECT payload FROM edits WHERE id='uploaded-event-edited'").fetchone()[0])['title'],'Seaside days')
  self.assertEqual(self.request(api+'/undo',{'undo':r['undo']})[0],200)
  self.assertEqual(snap(),start)
  # One answer at a time, with the saved rules: no preview, its own undo, and nothing else moves.
  code,r=self.request(api+'/apply',dict(rule,ticket=self.request(api+'/preview',rule)[1]['ticket']))
  self.assertEqual(code,200,r)
  settled=snap()
  self.assertEqual(self.request(api+'/place',{'choices':{'upload-m':'later'}})[0],400)
  # An unrelated event that a full regroup would rebuild stays byte for byte as stored.
  with self.server.uploads.connect() as db:
   raw=db.execute("SELECT payload FROM upload_events WHERE id='uploaded-event-lone'").fetchone()[0]
   db.execute("UPDATE upload_events SET payload=? WHERE id='uploaded-event-lone'",(json.dumps(dict(json.loads(raw),place='Old place')),))
   stale=db.execute("SELECT payload FROM upload_events WHERE id='uploaded-event-lone'").fetchone()[0]
  settled=snap()
  code,one=self.request(api+'/place',{'choices':{'upload-m':'kept:uploaded-event-edited'}})
  self.assertEqual(code,200,one)
  placed=snap()
  self.assertEqual([q['id'] for q in placed['uploaded-event-edited']['photos']],['upload-c1','upload-c2','upload-m'])
  self.assertEqual({k:v for k,v in placed.items() if k!='uploaded-event-edited'},
                   {k:v for k,v in settled.items() if k!='uploaded-event-edited' and 'upload-m' not in [q['id'] for q in v['photos']]})
  with self.server.uploads.connect() as db:
   self.assertEqual(db.execute("SELECT payload FROM upload_events WHERE id='uploaded-event-lone'").fetchone()[0],stale)
  code,again=self.request(api+'/place',{'choices':{'upload-m':'home'}})
  self.assertEqual(code,400,again)
  self.assertIn('no longer an open trip question',again['error'])
  self.assertEqual(self.request(api+'/preview',rule)[1]['pending'][0]['choices'],['kept:uploaded-event-edited','own','later'])
  code,own=self.request(api+'/place',{'choices':{'upload-l':'own'}})
  self.assertEqual(code,200,own)
  self.assertFalse(snap()['uploaded-event-lone'].get('shortTrip'))
  self.assertEqual(self.request(api+'/undo',{'undo':own['undo']})[0],200)
  self.assertEqual(snap(),placed)
  self.assertEqual(self.request(api+'/undo',{'undo':one['undo']})[0],409)

 def test_homes_preview_counts_visible_trips_with_fractional_coordinates(self):
  from hosting.uploads import save_homes
  from test_uploads import photo_at
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  for day,seed in [(1,3),(2,9),(3,12)]:
   self.finished_import([photo_at(seed,f'2020-06-0{day}T08:00:00',(38.1,-29.8))])
  self.finished_import([photo_at(22,'2021-08-03T08:00:00',(10.1,-11.8))])
  self.login()
  hidden=next(e for e in u.events() if e['start']=='2021-08-03')
  self.server.store.save(hidden['id'],{'revision':0,'hiddenPhotos':[p['id'] for p in hidden['photos']]})
  api='/api/admin/homes'
  rule={'homes':[{'name':'Nest','id':'sample','place':'','lat':12.12345,'lon':-30.67891}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}}
  trips=lambda:sum(e.get('kind')=='trip' and not e.get('deleted') for e in u.events())
  prior=trips()
  code,p=self.request(api+'/preview',rule)
  self.assertEqual(code,200,p)
  self.assertEqual((p['tripsBefore'],p['tripsAfter']),(prior,prior+1))
  self.assertEqual(p['before'],self.request('/api/library')[1]['totalEvents'])
  self.assertEqual(trips(),prior)
  code,r=self.request(api+'/apply',dict(rule,ticket=p['ticket']))
  self.assertEqual(code,200,r)
  self.assertEqual(r['tripsAfter'],p['tripsAfter'])
  self.assertEqual(trips(),p['tripsAfter'])
  self.assertEqual(self.request('/api/library')[1]['totalEvents'],p['after'])
  self.assertEqual(self.request(api)[1]['homes'],rule['homes'])
  self.assertEqual(self.request(api+'/undo',{'undo':r['undo']})[0],200)
  self.assertEqual(trips(),prior)
 def test_trip_names_rename_album_named_trips_with_covers_stacks_or_other_edits(self):
  # On a real album almost every trip had a cover vote, a series, stacked shots or a saved edit, and Update trip
  # names counted all of them as titles the family had changed. Only a title a person gave is kept now.
  from hosting import trip_places
  from hosting.uploads import save_homes
  from test_uploads import photo_at
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  for day,seed,place in [(1,3,(10.0,-30.0)),(2,9,(10.02,-30.01)),(8,14,(12.0,-32.0)),(20,15,(12.01,-32.0))]:
   self.finished_import([photo_at(seed,f'2020-06-{day:02d}T08:00:00',place)])
  self.login()
  api='/api/admin/homes'
  rule={'homes':[{'name':'Nest','id':'sample','place':'','lat':30.0,'lon':-30.0}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}}
  fixture=trip_places.Gazetteer(TRIP_PLACES)
  with patch.object(trip_places,'gazetteer',lambda path=None:None):
   code,p=self.request(api+'/preview',rule);self.assertEqual(code,200,p)
   self.assertEqual(self.request(api+'/apply',dict(rule,ticket=p['ticket']))[0],200)
  trips={e['start']:e for e in u.events() if e.get('kind')=='trip' and not e.get('deleted')}
  self.assertEqual(sorted(trips),['2020-06-01','2020-06-08','2020-06-20'])
  seaside,hill,late=trips['2020-06-01'],trips['2020-06-08'],trips['2020-06-20']
  with opened(self.server.store.db) as db:
   db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,'{}','Lia')",(seaside['id'],seaside['photos'][0]['id']))
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('s1',?,?,?,'b1')",(seaside['id'],seaside['photos'][0]['id'],seaside['photos'][-1]['id']))
  # A saved edit without a title (here a note) keeps the photos, not the name; a title a person wrote is kept.
  self.server.store.save(hill['id'],{'revision':0,'notes':'Picnic'})
  self.server.store.save(late['id'],{'revision':0,'title':'Our walk'})
  with patch.object(trip_places,'gazetteer',lambda path=None:fixture):
   # A place a person set in the editor (as the page sends it when only the place changes) keeps the trip's name.
   self.server.store.save(hill['id'],{'revision':1,'place':'Orchard'})
   code,p=self.request(api+'/names/preview',{});self.assertEqual(code,200,p)
   self.assertEqual((p['renamed'],p['manual'],p['familyPlace']),(1,1,1))
   self.assertEqual([c['id'] for c in p['changes']],[seaside['id']])
   with opened(self.server.store.db) as db:
    (raw,),=db.execute('SELECT payload FROM edits WHERE id=?',(hill['id'],)).fetchall()
    db.execute('UPDATE edits SET payload=? WHERE id=?',(json.dumps({k:v for k,v in json.loads(raw).items() if k!='place'}),hill['id']))
   code,p=self.request(api+'/names/preview',{});self.assertEqual(code,200,p)
   self.assertEqual((p['renamed'],p['manual']),(2,1))
   self.assertEqual(sorted(c['id'] for c in p['changes']),sorted([seaside['id'],hill['id']]))
   # A background pass between the preview and Apply does not refuse it when the same renames are due.
   with opened(u.db) as db:db.execute("INSERT INTO settings VALUES('revision.covers','5','') ON CONFLICT(key) DO UPDATE SET value=value+1")
   code,r=self.request(api+'/names/apply',{'ticket':p['ticket']});self.assertEqual(code,200,r)
  shown={e['id']:e['title'] for e in u.events()}
  self.assertEqual(shown[seaside['id']],'Seaside · 1–2 June 2020')
  self.assertTrue(shown[hill['id']].startswith('Hillview · '))
  self.assertEqual(shown[late['id']],'Our walk')
  public={e['id']:e['title'] for e in self.request('/api/library/year/2020')[1]['events']}
  self.assertEqual(public[hill['id']],shown[hill['id']])
  self.assertEqual(public[late['id']],'Our walk')
 def test_trip_names_by_city_with_preview_apply_undo_and_later_regroup(self):
  from hosting import trip_places
  from hosting.uploads import save_homes
  from test_uploads import photo_at
  u=self.server.uploads
  u.processing_handlers.clear()
  save_homes(u.db,{'homes':[]})
  for day,seed,place in [(1,3,(10.0,-30.0)),(2,9,(10.02,-30.01)),(3,12,(10.05,-29.98)),(8,14,(12.0,-32.0))]:
   self.finished_import([photo_at(seed,f'2020-06-0{day}T08:00:00',place)])
  api='/api/admin/homes'
  for path in ('/names/preview','/names/apply','/names/undo'):
   self.assertEqual(self.request(api+path,{})[0],401)
  self.login()
  rule={'homes':[{'name':'Nest','id':'sample','place':'','lat':30.0,'lon':-30.0}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':100,'bridgeKm':300}}
  fixture=trip_places.Gazetteer(TRIP_PLACES)
  def regroup():
   code,p=self.request(api+'/preview',rule);self.assertEqual(code,200,p)
   code,r=self.request(api+'/apply',dict(rule,ticket=p['ticket']));self.assertEqual(code,200,r)
  trips=lambda:sorted((e['start'],e['title'],e.get('titleUk')) for e in u.events() if e.get('kind')=='trip' and not e.get('deleted'))
  # Without the place list, trips keep today's names.
  with patch.object(trip_places,'gazetteer',lambda path=None:None):
   regroup()
   before=trips()
   self.assertEqual([t[1] for t in before],['Family days · 1–3 June 2020','Family day · 8 June 2020'])
   self.assertEqual(self.request(api+'/names/preview',{}),(400,{'error':'The place list is missing from this installation.'}))
  with patch.object(trip_places,'gazetteer',lambda path=None:fixture):
   for body in ({'x':1},):
    self.assertEqual(self.request(api+'/names/preview',body)[0],400)
   code,p=self.request(api+'/names/preview',{});self.assertEqual(code,200,p)
   self.assertEqual((p['renamed'],p['manual']),(2,0))
   self.assertEqual(sorted(c['title'] for c in p['changes']),['Hillview · 8 June 2020','Seaside · 1–3 June 2020'])
   self.assertEqual(trips(),before)
   # A family title is never renamed.
   lone=next(e for e in u.events() if e.get('kind')=='trip' and e['start']=='2020-06-08')
   self.server.store.save(lone['id'],{'revision':0,'title':'Our walk'})
   self.assertEqual(self.request(api+'/names/apply',{'ticket':p['ticket']})[0],409)
   code,p=self.request(api+'/names/preview',{});self.assertEqual(code,200,p)
   self.assertEqual((p['renamed'],p['manual']),(1,1))
   for body in ({},{'ticket':1},{'ticket':p['ticket'],'x':1}):
    self.assertEqual(self.request(api+'/names/apply',body)[0],400)
   code,r=self.request(api+'/names/apply',{'ticket':p['ticket']});self.assertEqual(code,200,r)
   renamed=trips()
   self.assertEqual(renamed[0][1:],('Seaside · 1–3 June 2020','Морське · 1–3 червня 2020'))
   self.assertEqual(next(e for e in u.events() if e['id']==lone['id'])['title'],'Our walk')
   self.assertEqual(self.request(api+'/names/preview',{})[1]['renamed'],0)
   self.assertEqual(self.request(api+'/names/undo',{'undo':r['undo']})[0],200)
   self.assertEqual(trips()[0],before[0])
   self.assertEqual(self.request(api+'/names/undo',{'undo':r['undo']})[0],409)
   # Rename again. A later regroup keeps the trip regroupable and names it the same way.
   code,p=self.request(api+'/names/preview',{})
   code,r=self.request(api+'/names/apply',{'ticket':p['ticket']});self.assertEqual(code,200,r)
   regroup()
   self.assertEqual(trips()[0][1:],('Seaside · 1–3 June 2020','Морське · 1–3 червня 2020'))
   public=[e for e in self.request('/api/library/year/2020')[1]['events'] if e['start']=='2020-06-01']
   self.assertEqual([(e['title'],e.get('titleUk'),e.get('titleSource')) for e in public],
                    [('Seaside · 1–3 June 2020','Морське · 1–3 червня 2020','auto')])
   # The undo point keeps only the four name fields, no photos or coordinates.
   with opened(u.db) as db:
    (saved,),=db.execute('SELECT payload FROM trip_name_undo').fetchall()
   self.assertEqual({k for v in json.loads(saved).values() for k in v['before']},{'title','place'})
   self.assertNotIn('upload-',saved);self.assertNotIn('lat',saved)
   # An apply that renames nothing keeps the latest rename's undo.
   p=self.request(api+'/names/preview',{})[1];self.assertEqual(p['renamed'],0)
   self.assertEqual(self.request(api+'/names/apply',{'ticket':p['ticket']})[1]['undo'],r['undo'])
   # The regroup left that trip as it was, so the rename can still be undone.
   self.assertEqual(self.request(api+'/names/undo',{'undo':r['undo']})[0],200)
   self.assertEqual(trips()[0],before[0])
   renamed_event=next(e for e in u.events() if e['start']=='2020-06-01')
   self.assertNotIn('titleUk',renamed_event);self.assertNotIn('placeSource',renamed_event)
   # Undo points older than 30 days are gone.
   p=self.request(api+'/names/preview',{})[1];r=self.request(api+'/names/apply',{'ticket':p['ticket']})[1]
   with opened(u.db) as db:db.execute('UPDATE trip_name_undo SET at=at-31*86400')
   self.assertEqual(self.request(api+'/names/undo',{'undo':r['undo']})[0],409)
   # Regroup with country names, rename, undo the rename: the regroup can still be undone.
   with patch.object(trip_places,'gazetteer',lambda path=None:None):regroup()
   p=self.request(api+'/names/preview',{})[1];self.assertGreater(p['renamed'],0)
   r=self.request(api+'/names/apply',{'ticket':p['ticket']})[1]
   self.assertEqual(self.request(api+'/names/undo',{'undo':r['undo']})[0],200)
   code,h=self.request(api);self.assertEqual(code,200,h)
   code,back=self.request(api+'/undo',{'undo':h['undo']});self.assertEqual(code,200,back)
   # A new import names its trip the same way.
   self.finished_import([photo_at(21,'2020-07-10T08:00:00',(13.6,-34.4)),photo_at(23,'2020-07-11T08:00:00',(14.4,-33.6))])
   self.assertIn(('2020-07-10','Fern Isle · 10–11 July 2020','Острів Папороті · 10–11 липня 2020'),trips())
   # A later trip at the same places is named from the list again, not from the first trip's name.
   self.finished_import([photo_at(25,'2020-09-10T08:00:00',(13.6,-34.4)),photo_at(27,'2020-09-11T08:00:00',(14.4,-33.6))])
   self.assertIn(('2020-09-10','Fern Isle · 10–11 September 2020','Острів Папороті · 10–11 вересня 2020'),trips())
   self.assertEqual(self.request(api+'/names/preview',{})[1]['familyPlace'],0)
   # A retitle drops the Ukrainian title and the place-list mark of the old name.
   isle=next(e for e in u.events() if e['start']=='2020-09-10')
   u.absorb_event(isle['id'],isle['id'],'Walk in the ferns','Ferns','trip')
   isle=next(e for e in u.events() if e['id']==isle['id'])
   self.assertEqual((isle['title'],isle.get('titleUk'),isle.get('placeSource')),('Walk in the ferns',None,None))
 def test_private_homes_preview_apply_undo(self):
  api='/api/admin/homes';u=self.server.uploads
  for path in ('','/preview','/apply','/undo'):
   self.assertEqual(self.request(api+path,{} if path else None)[0],401)
  self.login()
  from hosting.uploads import save_homes
  save_homes(u.db,{'homes':[]})
  for day,seed in [(1,3),(2,9),(3,12)]:
   self.finished_import([held_scene(seed,date=f'2020-06-0{day}T08:00:00')])
  events=lambda:[e for e in u.events() if e['id'].startswith('uploaded-event')]
  original=events();self.assertEqual(len(original),3,[(e['title'],len(e['photos'])) for e in original])
  special=original[0]['id'];self.server.store.save(special,{'revision':0,'title':'Keep this'})
  original=events();prior=self.request(api)[1]
  rule={'homes':[{'name':'Private nest','id':'secret','place':'Secret lane','lat':10,'lon':10}],
        'grouping':{'weeklyHomeGroups':True,'awayKm':2000,'bridgeKm':300}}
  for bad in [dict(rule,grouping={'awayKm':2001}),dict(rule,homes=[{'lat':91,'lon':-60}]),dict(rule,homes=rule['homes']*2)]:
   self.assertEqual(self.request(api+'/preview',bad)[0],400)
  code,p=self.request(api+'/preview',rule);self.assertEqual(code,200,p)
  self.assertEqual(set(p),{'before','after','moved','tripsBefore','tripsAfter','typeOnly','mixed','kept','short','pending','ticket'})
  self.assertEqual(p['before']-p['after'],1);self.assertEqual(p['moved'],2)
  self.assertEqual(events(),original)
  apply=lambda:self.request(api+'/apply',dict(rule,ticket=p['ticket']))
  self.assertEqual(self.request(api+'/apply',rule)[0],409)
  code,receipt=apply();self.assertEqual(code,200,receipt)
  self.assertEqual(apply()[0],409)
  self.assertEqual(len(events()),2)
  self.assertIn('Keep this',[e['title'] for e in events()])
  self.assertEqual(u.trip_settings()[1],2000)
  save_homes(u.db,{},startup=True)
  current=self.request(api)[1];self.assertEqual(current['homes'][0]['name'],'Private nest')
  self.assertEqual(current['undo'],receipt['undo'])
  signed=self.cookie;self.cookie=''
  for path in ('/api/library','/api/library/year/2020','/api/uploads/status'):
   body=json.dumps(self.request(path)[1]).lower()
   for value in ('private nest','secret','grouping.homes'):self.assertNotIn(value,body)
  self.cookie=signed
  self.assertEqual(self.request(api+'/undo',{'undo':'wrong'})[0],409)
  self.assertEqual(self.request(api+'/undo',{'undo':receipt['undo']})[0],200)
  self.assertEqual(events(),original);self.assertEqual(self.request(api)[1],prior)
  p=self.request(api+'/preview',rule)[1];receipt=apply()[1]
  changed=next(e['id'] for e in events() if e['id']!=special)
  self.server.store.save(changed,{'revision':0,'notes':'Later note'})
  self.assertEqual(self.request(api+'/undo',{'undo':receipt['undo']})[0],409)
  self.assertEqual(self.server.store.all()[changed]['notes'],'Later note')
 def test_manual_restore_has_priority_over_background_scores(self):
  from concurrent.futures import ThreadPoolExecutor
  self.login()
  admin=self.server.admin
  self.server.uploads.processing_handlers.clear()
  batch,ids=self.finished_import([held_scene(31)])
  api='/api/admin/imports/'
  ticket=self.request(api+'preview',dict(batch=batch))[1]['ticket']
  self.assertEqual(self.request(api+'hide',dict(batch=batch,ticket=ticket))[0],200)
  snapshot,events=admin.locked_events,admin.store.events
  guard=self.server.uploads.processing_commit
  attempts=[]
  def score():
   if not guard.acquire(blocking=False):return False
   try:
    with opened(admin.store.db) as db:db.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,0.5)',(ids[0],))
    return True
   finally:guard.release()
  def read():
   result=events()
   attempts.append(writer.submit(score).result(timeout=5))
   return result
  def during(db):
   with patch.object(admin.store,'events',side_effect=read):return snapshot(db)
  with ThreadPoolExecutor(1) as writer,patch.object(admin,'locked_events',side_effect=during):
   code,body=self.request('/api/admin/restore-many',dict(photos=ids))
   self.assertEqual((code,body.get('restored')),(200,1))
   self.assertTrue(attempts)
   self.assertFalse(any(attempts))
   self.assertTrue(writer.submit(score).result(timeout=5))
  self.assertTrue(admin.hidden_ids().isdisjoint(ids))
 def test_private_import_log_and_undo(self):
  api='/api/admin/imports';store=self.server.uploads
  for path in ('','/preview','/hide','/undo'):
   self.assertEqual(self.request(api+path,{} if path else None)[0],401)
  self.login()
  shared=held_scene(31)
  b,ids=self.finished_import([shared,held_scene(411),held_scene(132),held_scene(45,paper=True)])
  def log():
   status,body=self.request(api)
   self.assertEqual(status,200);self.assertNotIn('TestBox',json.dumps(body))
   return {item['batch']:item for item in body['imports']}
  entry=log()[b]
  self.assertEqual((entry['sender']['id'],entry['photos'],entry['undo']),('ben',3,None))
  self.assertNotIn('sender',store.sender_view(b)['import'])
  card=self.request('/api/admin/held?category=document')[1]['unsure'][0]
  self.assertEqual((card['batch'],card['sender']),(b,entry['sender']))
  def ask(verb='preview',**more):return self.request(api+'/'+verb,{'batch':b,**more})
  first=ask()[1];self.assertEqual(first['count'],3)
  other,_=self.finished_import([shared],sender=None)
  self.assertIsNone(log()[other]['sender'])
  self.assertEqual(ask('hide',ticket=first['ticket'])[0],409)
  plan=ask()[1];self.assertEqual((plan['count'],plan['shared']),(2,1))
  result=ask('hide',ticket=plan['ticket'])[1];self.assertEqual(result['count'],2)
  self.assertEqual(log()[b]['undo'],result['undo'])
  self.assertEqual(ask('hide',ticket=plan['ticket'])[0],409)
  self.assertEqual(ask('undo',undo='wrong')[0],409)
  self.assertEqual(set(self.server.admin.hidden_ids()),set(ids[1:3]))
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':[ids[1]]})[0],200)
  event=self.server.admin.album_index()[ids[1]][0]['id'];edits=self.server.admin.store
  edits.save(event,{'revision':edits.all()[event]['revision'],'notes':'Keep this','hiddenPhotos':ids[1:3]},admin=True)
  self.assertEqual(ask('undo',undo=result['undo']),(200,{'count':1}))
  self.assertIsNone(log()[b]['undo'])
  self.assertEqual(edits.all()[event]['notes'],'Keep this')
  self.assertEqual(set(self.server.admin.hidden_ids()),{ids[1]})
  self.assertEqual(ask('undo',undo=result['undo'])[0],409)
  self.assertEqual(ask()[1]['count'],1)
 def test_screenshot_is_reviewed_as_a_document_without_losing_private_hold(self):
  from hosting.uploads import PrivacyGate
  self.login();store=self.server.uploads
  store.screening=PrivacyGate(store.db.parent/'missing')
  for seed,verdict in [(5,'clear'),(6,'hold')]:
   store.screening.check=lambda path:verdict
   data=held_scene(seed)
   b=store.create_import({'source':'folder','library':'Test'})['id']
   store.receive(b,'id','Screenshot_001.png',io.BytesIO(data),len(data));checked(store,b)
   result=store.import_finish(b,{'photos':[{'id':'id','members':['ben']}]})
   self.assertEqual((result['added'],result['waiting']),(0,1))
  page=self.request('/api/admin/held?category=document')[1]
  self.assertEqual(page['totals'],{'document':1,'unmatched':0,'sensitive':1})
  self.assertTrue(page['unsure'][0]['screenshot'])
  hidden=self.request('/api/admin/held?category=sensitive')[1]['unsure'][0]
  self.assertNotIn('screenshot',hidden)
  self.assertTrue(hidden['private'])
 def test_dog_or_cat_needed_for_selection_waits_for_an_admin(self):
  from hosting.uploads import PrivacyGate
  store=self.server.uploads
  store.screening=PrivacyGate(store.db.parent/'missing')
  for seed,verdict in [(5,'clear'),(6,'hold')]:
   store.screening.check=lambda path:verdict
   data=held_scene(seed,date='')
   b=store.create_import({'source':'folder','library':'Test'})['id']
   i=store.receive(b,'id','example.jpg',io.BytesIO(data),len(data))['id'];checked(store,b)
   # A named companion may still require an animal to reach the minimum.
   item={'id':'id','members':['ben'],'petFound':True}
   for _ in range(2):
    result=self.server.admin.import_finish(b,{'photos':[item]})
    self.assertEqual((result['added'],result['waiting']),(0,1))
    item.pop('petFound',None)
   with self.assertRaisesRegex(ValueError,'private review'):
    store.publish(b,{'photos':[dict(item,id=i,notDocument=True,differentPhoto=True)]})
  self.assertEqual(self.request('/api/admin/held')[0],401)
  self.login()
  cards=self.request('/api/admin/held')[1]['unsure']
  self.assertEqual(len(cards),2)
  for card in cards:
   self.assertIs(card['petFound'],True)
   self.assertEqual(card['suggested'],['ben'])
   payload={'photo':card['id'],'members':['ben']}
   self.assertEqual(self.request('/api/admin/held/add',payload)[0],400 if card['private'] else 200)
  self.assertEqual(self.counts()['unsure'],1)
 def test_private_hold_is_admin_only_and_cannot_be_released_in_bulk(self):
  store=self.server.uploads
  from hosting.uploads import PrivacyGate
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'hold'
  b,i=self.send(held_scene(1))
  media='/api/admin/held-media/'+i+'/thumb'
  public='/api/upload-media/'+i+'/thumb'
  self.assertEqual(self.request(media)[0],401)
  self.assertEqual(self.request(public)[0],404)
  for size in ('full','preview','thumb','print'):
   self.assertEqual(self.request('/api/upload-media/'+i+'/'+size+'?batch='+b,raw=True)[0],404)
  item=self.request('/api/uploads/batches/'+b)[1]['files'][0]
  self.assertEqual(item['status'],'private')
  self.assertFalse(set(item)&{'thumb','preview','src','privacy','date','lat','lon','similar'})
  guess={'id':i,'members':['ben'],'privacyChecked':True,'differentPhoto':True,'notDocument':True}
  with self.assertRaises(ValueError):store.publish(b,{'photos':[guess]})
  self.login()
  self.assertEqual(self.request(media,raw=True)[0],200)
  result=self.request('/api/admin/held?category=sensitive')[1]
  self.assertEqual(result['totals'],{'document':0,'unmatched':0,'sensitive':1})
  self.assertEqual(result['unsure'][0]['thumb'],media)
  self.assertNotIn('twin',result['unsure'][0])
  self.assertEqual(self.request('/api/admin/held/add-many',{'photos':[dict(guess,photo=i)]})[0],400)
  for bad in (False,1,'true'):
   self.assertEqual(self.request('/api/admin/held/add',{'photo':i,'members':['ben'],'privacyChecked':bad})[0],400)
  self.assertEqual(self.request(public)[0],404)
  self.assertEqual(self.request('/api/admin/held/add',{'photo':i,'members':['ben'],'privacyChecked':True})[0],200)
  self.assertEqual(self.request(public,raw=True)[0],200)
  self.assertEqual(self.request(media)[0],404)
 def test_individual_private_confirmations_are_bound_to_viewer_and_photo(self):
  from hosting.uploads import PrivacyGate
  store=self.server.uploads
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'hold'
  a,b=[self.send(held_scene(n))[1] for n in (1,7)]
  path='/api/admin/held/'
  def check(i,ok=True):return self.request(path+'confirm',{'photo':i,'privacyChecked':ok})
  def view(i):self.assertEqual(self.request('/api/admin/held-media/'+i+'/thumb',raw=True)[0],200)
  def add(x,y):
   return self.request(path+'add-many',{'photos':[dict(photo=p,members=['ben'],differentPhoto=True,
     notDocument=True,confirmation=proof) for p,proof in [(a,x),(b,y)]]})
  self.assertEqual(check(a)[0],401)
  self.login()
  self.assertEqual(check(a)[0],400)
  view(a)
  for bad in (False,1,'true'):self.assertEqual(check(a,bad)[0],400)
  first=check(a)[1]['confirmation']
  view(b)
  self.assertEqual(add(first,first)[0],400)
  self.assertEqual(add(first,True)[0],400)
  second=check(b)[1]['confirmation']
  self.assertEqual(add(second,first)[0],400)
  previous=self.cookie
  self.login()
  self.assertEqual(check(a)[0],400)
  self.assertEqual(add(first,second)[0],400)
  self.cookie=previous
  self.assertEqual([self.state(i)[0] for i in (a,b)],['similar','similar'])
  status,result=add(first,second)
  self.assertEqual((status,result.get('added')),(200,2),result)
  self.assertEqual(self.request(path+'undo',{'batch':result['batch']})[1]['taken'],2)
  self.assertEqual(add(first,second)[0],400)
  self.assertEqual([self.state(i)[1]['privacy'] for i in (a,b)],['hold','hold'])
  view(a)
  with patch('time.monotonic',return_value=time.monotonic()+3601):
   with self.assertRaises(ValueError):
    self.server.admin.held_confirm(previous.split('=',1)[1],dict(photo=a,privacyChecked=True))
 def test_import_app_stacks_once_and_preserves_a_changed_frame(self):
  from hosting import processing
  from hosting.uploads import PrivacyGate
  self.login();store=self.server.uploads
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'clear'
  b=store.create_import({'source':'folder','library':'Test'})['id']
  ids={}
  for name,content in [('first',held_scene(1)),('copy',held_scene(1,quality=80)),('pose',held_scene(1,12))]:
   ids[name]='upload-'+store.receive(b,name,name+'.jpg',io.BytesIO(content),len(content))['id']
  checked(store,b)
  # Finish checks the import itself. Keep the independent series pass from
  # running between the stack and wider-queue requests, then drive it below.
  store.close()
  for _ in range(2):
   result=store.import_finish(b,{'photos':[{'id':i,'members':['ben']} for i in ('pose','copy','first')]})
   self.assertEqual((result['added'],result['waiting']),(3,0))
   card=self.request('/api/admin/stacks')[1]['stacks'][0]
   event=self.album(card['event'])
   self.assertEqual((len(event['photos']),len(event['stacks']),len(card['photos'])),(3,1,2))
   self.assertEqual(set(event['stacks'][0]['photos']),{ids['first'],ids['copy']})
   queue=self.request('/api/admin/series/wider')[1]
   self.assertEqual(queue['open'],1)
   self.assertEqual({p['id'] for p in queue['series'][0]['photos']},{ids['pose'],event['stacks'][0]['cover']})
  with opened(store.db) as db:
   while processing.work(db,store.processing_handlers):pass
  # This scene is then compacted. All three original frames stay reachable.
  event=self.album(card['event'])
  self.assertEqual({p['id'] for p in event['photos']},set(ids.values()))
  self.assertEqual(len(event['stacks']),1)
  self.assertEqual(set(event['stacks'][0]['photos']),set(ids.values()))
  self.assertEqual(self.request('/api/admin/series/wider')[1]['open'],0)
 def test_verified_copy_stacks_and_another_pose_still_reaches_review(self):
  self.login()
  store=self.server.uploads
  from hosting.uploads import PrivacyGate
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'clear'
  event,original=self.publish(held_scene(1))
  with store.connect() as db:db.execute("INSERT INTO scene_review VALUES('fixture',?, '{}',0)",(json.dumps({'pending':[]}),))
  b,i=self.send(held_scene(1,quality=80),event)
  self.assertEqual(self.state(i)[1].get('renditions'),[original])
  self.assertNotIn('renditions',store.sender_view(b)['files'][0])
  store.publish(b,{'photos':[{'id':i,'members':['ben']}]})
  same='upload-'+i
  e=self.album(event)
  self.assertEqual([(s['cover'],s['photos']) for s in e.get('stacks',[])],[(original,[original,same])])
  self.assertEqual({p['id'] for p in e['photos']},{original,same})
  self.assertEqual(self.request('/api/admin/series/wider')[1]['open'],0)
  event,pose=self.publish(held_scene(1,12),event)
  queue=self.request('/api/admin/series/wider')[1]
  self.assertEqual(queue['open'],1,queue)
  group=queue['series'][0]
  ids=[p['id'] for p in group['photos']]
  self.assertEqual(set(ids),{original,pose})
  self.assertEqual(self.request('/api/admin/series/wider/decide',{'event':event,'series':group['id'],'keep':ids,'different':True})[0],200)
  self.assertEqual(self.request('/api/admin/series/wider')[1]['open'],0)
  card=self.request('/api/admin/stacks')[1]['stacks'][0]
  self.assertEqual(self.request('/api/admin/stacks/cover',{'stack':card['id'],'photo':same})[0],200)
  self.assertEqual(self.album(event)['stacks'][0]['cover'],same)
  self.assertEqual(self.request('/api/admin/series/wider')[1]['open'],0)
 def test_rendition_needs_a_same_capture_and_cannot_override_a_decision(self):
  self.login()
  from hosting.uploads import PrivacyGate
  store=self.server.uploads
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'clear'
  event,first=self.publish(held_scene(1))
  event,second=self.publish(held_scene(1,date='2020-06-01T10:00:01',quality=80),event)
  self.assertFalse(self.album(event).get('stacks'))
  group=self.request('/api/admin/series/wider')[1]['series'][0]
  self.assertEqual(self.request('/api/admin/series/wider/decide',{'event':event,'series':group['id'],'keep':[first,second],'different':True})[0],200)
  self.publish(held_scene(1,quality=85),event)
  self.assertFalse(self.album(event).get('stacks'))
 def test_rendering_rejects_small_local_change(self):
  from hosting.uploads import same_rendering
  from PIL import Image,ImageDraw
  original=Image.open(io.BytesIO(held_scene(1))).convert('RGB')
  resized=original.resize((360,240),Image.Resampling.LANCZOS)
  self.assertTrue(same_rendering(original,resized))
  self.assertFalse(same_rendering(original,original.crop((0,0,440,320))))
  changed=original.copy()
  ImageDraw.Draw(changed).arc((94,240,106,246),0,180,fill='black',width=2)
  self.assertFalse(same_rendering(original,changed))
 def test_new_frames_reach_an_existing_series_queue_and_saved_answer_stands(self):
  self.login()
  store=self.server.uploads
  from hosting.uploads import PrivacyGate
  store.screening=PrivacyGate(store.db.parent/'missing')
  store.screening.check=lambda path:'clear'
  event,original=self.publish(held_scene(1))
  with store.connect() as db:db.execute("INSERT INTO scene_review VALUES('fixture',?, '{}',0)",(json.dumps({'pending':[]}),))
  b,i=self.send(held_scene(1,12),event)
  self.assertEqual(self.state(i)[0],'ready')
  store.publish(b,{'photos':[{'id':i,'members':['ben']}]})
  _,duplicate=self.send(held_scene(1,12),event)
  self.assertEqual(self.state(duplicate)[0],'duplicate')
  held=self.request('/api/admin/held')[1]
  self.assertEqual((held['exact'],held['total']),(1,0))
  reply=self.request('/api/admin/series/wider')[1]
  self.assertEqual(reply['open'],1,reply)
  group=reply['series'][0]
  ids=[p['id'] for p in group['photos']]
  self.assertEqual(set(ids),{original,'upload-'+i})
  self.assertEqual(self.request('/api/admin/series/wider/decide',{'event':event,'series':group['id'],'keep':ids,'different':True})[0],200)
  self.assertEqual(self.request('/api/admin/series/wider')[1]['open'],0)
 def test_waiting_import_filters_compare_only_visible_matches(self):
  self.login()
  event,other=self.publish(held_scene(1))
  _,match=self.send(held_scene(1,12,'2020-06-02T15:00:00'))
  _,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  view='/api/admin/held?category='
  self.assertEqual(self.request(view+'bad')[0],400)
  row=self.request(view+'match')[1]
  self.assertEqual(row['totals'],{'match':1,'unmatched':0,'document':1})
  self.assertEqual(row['filtered'],1)
  self.assertEqual(row['unsure'][0]['twin']['photo'],other)
  # Lose the upload-time neighbour. A fresh comparison still finds it
  # without making this photo a candidate for bulk publication.
  with self.server.uploads.connect() as db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.similar',json('[]')) WHERE id=?",(match,))
  self.server.admin.held_cache=None
  fresh=self.request(view+'match')[1]
  self.assertGreater(fresh['compared'],0)
  self.assertEqual(fresh['unsure'][0]['twin']['photo'],other)
  self.assertEqual(fresh['counts']['frame'],0)
  self.assertEqual([i['id'] for i in self.request(view+'document')[1]['unsure']],[paper])
  self.assertEqual(self.request('/api/admin/events/'+event,{'revision':0,'hiddenPhotos':[other]})[0],200)
  unmatched=self.request(view+'unmatched')[1]['unsure']
  self.assertEqual([i['id'] for i in unmatched],[match])
  self.assertNotIn('twin',unmatched[0])

 def test_experimental_tools_off_and_private_by_default(self):
  from hosting.uploads import PrivacyGate
  path='/api/admin/optional-tools'
  self.assertEqual(self.request(path)[0],401)
  self.login()
  self.assertEqual(self.request(path),(200,{'people':'off','screening':'off'}))
  self.server.uploads.screening=PrivacyGate(self.root/'missing')
  with opened(self.server.admin.people.path) as db:db.execute('CREATE TABLE face(id INTEGER)')
  self.assertEqual(self.request(path),(200,{'people':'empty','screening':'incomplete'}))
  with opened(self.server.admin.people.path) as db:db.execute('INSERT INTO face VALUES(1)')
  self.assertEqual(self.request(path),(200,{'people':'indexed','screening':'incomplete'}))
  self.assertIsNone(self.server.uploads.screening.child)
 def test_held_uploads_are_sorted_and_counted_for_administrators_only(self):
  event,a1=self.publish(held_scene(1))
  _,copy=self.send(held_scene(1,quality=70));_,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  _,later=self.send(held_scene(1,12,'2020-06-02T15:00:00'));_,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  self.assertEqual([self.state(i)[0] for i in (copy,frame,later,paper)],['similar','similar','similar','document'])
  for path,payload in (('/api/admin/inbox',None),('/api/admin/held',None),('/api/admin/held/decide',{'action':'dismiss-copies'}),('/api/admin/held/add',{'photo':paper,'members':['ben']}),('/api/admin/held/undo',{'batch':'held-20200101T000000000000'})):self.assertEqual(self.request(path,payload)[0],401,path)
  self.assertNotIn('waiting',self.request('/api/admin/session')[1])
  self.login();self.assertEqual(self.request('/api/admin/inbox')[1],{'review':0,'held':{'copy':1,'frame':1,'unsure':2},'total':4})
  self.assertEqual(self.request('/api/admin/session')[1]['waiting'],4)
  listing=self.request('/api/admin/held')[1];self.assertEqual((listing['available'],listing['counts'],listing['total'],listing['last']),(True,{'copy':1,'frame':1,'unsure':2},4,None))
  cards={c['id']:c for c in listing['unsure']};self.assertEqual(set(cards),{later,paper})
  self.assertEqual((cards[later]['twin']['photo'],cards[later]['twin']['event'],cards[later]['twin']['eventTitle'],cards[later]['document']),(a1,event,'Day',False))
  self.assertEqual((cards[paper].get('twin'),cards[paper]['document'],cards[paper]['date'][:10]),(None,True,'2020-06-03'))
  for bad in ({'action':'erase'},{'action':'dismiss'},{'action':'dismiss','photos':['x']},{'action':'dismiss','photos':[paper]*501}):self.assertEqual(self.request('/api/admin/held/decide',bad)[0],400,bad)
  self.assertEqual(self.request('/api/admin/held/decide',{'action':'dismiss','photos':['0'*32]})[0],404)
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':'x'})[0],400)
 def held_log(self):
  # Incoming series processing can add an audit entry between any two actions.
  return [row for row in self.request('/api/admin/hidden')[1]['log'] if row['action'].startswith('held-')]
 def test_copies_are_set_aside_kept_on_disk_and_can_come_back(self):
  event,a1=self.publish(held_scene(1));again=held_scene(1,quality=70);_,copy=self.send(again);_,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  self.login();before=self.album(event);r=self.decide('dismiss-copies');self.assertEqual(r['dismissed'],1)
  status,payload=self.state(copy);self.assertEqual((status,payload['held']),('dismissed',{'batch':r['batch'],'as':'similar'}))
  self.assertEqual(self.state(frame)[0],'similar');self.assertEqual(self.counts(),{'copy':0,'frame':1,'unsure':0});self.assertEqual(self.album(event),before)
  for size in ('full','preview','thumb'):self.assertTrue((self.root/'uploads/images'/f'{copy}-{size}.jpg').is_file())
  # The same file sent again is recognised and not held a second time.
  _,second=self.send(again);status,payload=self.state(second);self.assertEqual((status,payload['duplicateOf']),('duplicate',copy))
  last=self.request('/api/admin/held')[1]['last'];self.assertEqual((last['batch'],last['photos'],last['added']),(r['batch'],1,0))
  status,back=self.request('/api/admin/held/undo',{'batch':r['batch']});self.assertEqual((status,back['returned'],back['taken']),(200,1,0))
  status,payload=self.state(copy);self.assertEqual(status,'similar');self.assertNotIn('held',payload);self.assertEqual(self.counts()['copy'],1)
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':r['batch']})[0],404)
  # One unsure photo set aside by hand works the same way.
  _,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True));r=self.decide('dismiss',photos=[paper]);self.assertEqual((r['dismissed'],self.state(paper)[0]),(1,'dismissed'))
  self.assertEqual([row['action'] for row in self.held_log()],['held-dismiss','held-undo','held-dismiss'])
 def test_frames_of_a_moment_go_behind_their_photo_and_can_be_taken_back(self):
  event,a1=self.publish(held_scene(1));_,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'));_,later=self.send(held_scene(1,12,'2020-06-02T15:00:00'))
  self.login();before=self.album(event);r=self.decide('add-frames');self.assertEqual((r['added'],r['events'],r['stacks'],r['skipped'],r['refused']),(1,1,1,0,0))
  e=self.album(event);self.assertEqual([p['id'] for p in e['photos']],[a1,'upload-'+frame])
  shown,added=e['photos'];self.assertEqual((added['people'],added['place'],added['country'],added['date']),(shown['people'],shown['place'],shown['country'],'2020-06-01T10:00:20'))
  # The album shows the same photo as before; the frame is behind it.
  self.assertEqual([(s['cover'],s['photos']) for s in e['stacks']],[(a1,[a1,'upload-'+frame])]);self.assertEqual(e['cover'],before['cover'])
  self.assertEqual(self.state(frame)[0],'published');self.assertEqual(self.state(later)[0],'similar');self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':1})
  self.assertEqual(self.request('/api/admin/stacks')[1]['total'],1)
  # A second frame of the same moment joins the same stack.
  _,third=self.send(held_scene(1,6,'2020-06-01T10:00:30'));self.assertEqual(self.counts()['frame'],1);r2=self.decide('add-frames');self.assertEqual((r2['added'],r2['stacks']),(1,1))
  self.assertEqual([(s['cover'],len(s['photos'])) for s in self.album(event)['stacks']],[(a1,3)])
  status,back=self.request('/api/admin/held/undo',{'batch':r2['batch']});self.assertEqual((status,back['taken']),(200,1))
  self.assertEqual([(s['cover'],s['photos']) for s in self.album(event)['stacks']],[(a1,[a1,'upload-'+frame])])
  status,back=self.request('/api/admin/held/undo',{'batch':r['batch']});self.assertEqual((status,back['taken']),(200,1))
  self.assertEqual(self.album(event),before);self.assertEqual(self.request('/api/admin/stacks')[1]['total'],0)
  status,payload=self.state(frame);self.assertEqual(status,'similar');self.assertNotIn('held',payload);self.assertEqual(self.counts()['frame'],2)
  # A frame that an administrator hid after it was added stays where it is.
  r=self.decide('add-frames');self.assertEqual(r['added'],2);status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':['upload-'+frame],'revision':0});self.assertEqual(status,200,d)
  status,back=self.request('/api/admin/held/undo',{'batch':r['batch']});self.assertEqual((status,back['taken']),(200,1));self.assertEqual(self.state(frame)[0],'published');self.assertEqual(self.state(third)[0],'similar')
 def test_a_frame_is_not_added_into_a_decided_group_or_after_its_picture_was_deleted(self):
  event,a1=self.publish(held_scene(1));_,b1=self.publish(held_scene(1,10,'2020-06-01T10:00:10'),target=event)
  with self.server.store.connect() as db:db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',('s1',event,a1,b1,'auto-20200101T000000',json.dumps([a1,b1]),.1,'2020-01-01T00:00:00+00:00',a1))
  self.login();self.assertEqual(self.request('/api/admin/stacks/decide',{'stack':'s1','action':'separate'})[0],200)
  _,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  # Its photo sits in a stack the family took apart: the frame waits for a person.
  self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':1});self.assertEqual(self.decide('add-frames')['added'],0);self.assertEqual(self.state(frame)[0],'similar')
 def test_a_frame_of_a_picture_deleted_for_good_is_never_added(self):
  event,a1=self.publish(held_scene(1));_,b1=self.publish(held_scene(1,10,'2020-06-01T10:00:10'),target=event);_,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  self.login();status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':[b1],'revision':0});self.assertEqual(status,200,d);self.assertEqual(self.request('/api/admin/delete',{'photo':b1,'confirm':b1})[0],200)
  self.assertEqual(self.counts()['frame'],1);before=self.album(event);r=self.decide('add-frames');self.assertEqual((r['added'],r['refused']),(0,1))
  self.assertEqual(self.album(event),before);self.assertEqual(self.state(frame)[0],'removed');self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':0})
 def test_an_unsure_photo_is_added_with_the_people_the_administrator_names(self):
  event,a1=self.publish(held_scene(1));_,afternoon=self.send(held_scene(1,12,'2020-06-01T15:00:00'));_,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  self.login();self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':2})
  for bad in ([],['nobody'],'ben'):self.assertEqual(self.request('/api/admin/held/add',{'photo':afternoon,'members':bad})[0],400,bad)
  self.assertEqual(self.request('/api/admin/held/add',{'photo':'x','members':['ben']})[0],400)
  # The only event of its day takes it.
  status,r=self.request('/api/admin/held/add',{'photo':afternoon,'members':['ben']});self.assertEqual((status,r.get('event'),r.get('eventTitle')),(200,event,'Day'),r)
  e=self.album(event);self.assertEqual([p['id'] for p in e['photos']],[a1,'upload-'+afternoon]);self.assertEqual(e['photos'][1]['people'],e['photos'][0]['people']);self.assertNotIn('stacks',e)
  # No event of that day: it starts a day of its own.
  status,r=self.request('/api/admin/held/add',{'photo':paper,'members':['ben']});self.assertEqual((status,r.get('eventTitle'),r.get('year')),(200,'Family day · 3 June 2020','2020'),r)
  self.assertEqual([p['id'] for p in self.album(r['event'])['photos']],['upload-'+paper])
  self.assertEqual(self.request('/api/admin/held/add',{'photo':paper,'members':['ben']})[0],404)
  # A cover question may arrive before this read. It counts in the inbox,
  # independently of the two resolved uploads.
  inbox=self.request('/api/admin/inbox')[1]
  self.assertEqual(inbox['held'],{'copy':0,'frame':0,'unsure':0})
  self.assertEqual(inbox['review'],0)
  self.assertEqual(inbox['total'],inbox.get('training',0))
  self.assertEqual([(row['action'],row['photo']) for row in self.held_log()],[('held-add','upload-'+paper),('held-add','upload-'+afternoon)])
 def test_bulk_add_is_explicit_atomic_and_reversible_across_batches(self):
  event,original=self.publish(held_scene(1))
  _,late=self.send(held_scene(1,12,'2020-06-01T15:00:00'))
  _,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  def add(*items):return self.request('/api/admin/held/add-many',{'photos':list(items)})
  a={'photo':late,'members':['ben'],'differentPhoto':True}
  b={'photo':paper,'members':['anna'],'notDocument':True,'differentPhoto':True}
  self.assertEqual(add(a,b)[0],401)
  self.login()
  for bad in [(),(a,)*97,(a,a),(a,{**b,'notDocument':False}),({**a,'differentPhoto':False},b),(a,{**b,'members':['nobody']})]:
   self.assertEqual(add(*bad)[0],400)
  self.assertEqual([self.state(i)[0] for i in (late,paper)],['similar','document'])
  self.assertEqual([p['id'] for p in self.album(event)['photos']],[original])
  status,r=add(a,b)
  self.assertEqual((status,r.get('added'),r.get('events')),(200,2,2),r)
  self.assertEqual([self.state(i)[0] for i in (late,paper)],['published','published'])
  self.assertEqual(add(a,b)[0],404)
  self.assertEqual(self.counts()['unsure'],0)
  first,second=self.album(event)['photos']
  self.assertEqual(first['people'],second['people'])
  other=next(p for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos'] if p['id']=='upload-'+paper)
  self.assertNotEqual(first['people'],other['people'])
  self.assertTrue(self.request('/api/admin/held')[1]['last']['manual'])
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':r['batch']})[1]['taken'],2)
  self.assertEqual([self.state(i)[0] for i in (late,paper)],['similar','document'])
  self.assertEqual([p['id'] for p in self.album(event)['photos']],[original])
  self.assertEqual(self.counts()['unsure'],2)
 def test_bulk_set_aside_only_applies_to_the_reviewed_list(self):
  self.publish(held_scene(1))
  _,copy=self.send(held_scene(1,quality=70))
  _,later=self.send(held_scene(1,12,'2020-06-02T15:00:00'))
  _,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  self.login()
  page=self.request('/api/admin/held?offset=99&limit=48')[1]
  self.assertEqual((page['offset'],page['page'],page['counts']['unsure']),(0,48,2))
  self.assertEqual(self.request('/api/admin/held?limit=999')[1]['page'],24)
  for ids in [[later,later],[copy,paper]]:
   self.assertEqual(self.request('/api/admin/held/decide',{'action':'dismiss','photos':ids})[0],404)
  one=self.decide('dismiss',photos=[later])
  self.assertEqual(self.request('/api/admin/held/decide',{'action':'dismiss-unsure','ticket':page['ticket']})[0],409)
  self.assertEqual(self.state(paper)[0],'document')
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':one['batch']})[0],200)
  both=self.decide('dismiss-unsure',ticket=self.request('/api/admin/held')[1]['ticket'])
  self.assertEqual(both['dismissed'],2)
  self.assertEqual(self.counts(),{'copy':1,'frame':0,'unsure':0})
  self.assertEqual(self.request('/api/admin/held/undo',{'batch':both['batch']})[1]['returned'],2)
  self.assertEqual(self.counts(),{'copy':1,'frame':0,'unsure':2})
class BackupTests(AdminBase):
 # A second copy of the album in a folder the family chose: complete, checked, restorable, and private to administrators.
 uploads=True
 new_event=HiddenFollowsPhotoTests.new_event
 def setUp(self):
  super().setUp();self.place=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.place.name).resolve();self.keeper=self.server.backup
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
 def tearDown(self):
  super().tearDown();self.place.cleanup()
 def copy(self):return self.folder/'album-backup'
 def files(self,part):return sorted(p.name for p in (self.copy()/part).iterdir())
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
   admin.live_photos={'photo-a','legacy/key'}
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
 def test_ready_is_private_ordered_and_does_not_probe_the_backup_drive(self):
  path='/api/admin/ready'
  self.assertEqual(self.request(path)[0],401)
  self.login()
  def points():
   code,body=self.request(path);self.assertEqual(code,200,body)
   self.assertEqual(set(body),{'points'})
   self.assertEqual([r['id'] for r in body['points']],'signIn secure space backupDisk restoreCheck waiting originals documents privacy faces'.split())
   for r in body['points']:
    self.assertLessEqual(set(r),{'id','state'}|({'count'} if r['id'] in ('originals','waiting') else {'at'} if r['id']=='restoreCheck' else set()))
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
   disk.return_value.free=8192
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
   self.assertFalse(read()['current'])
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
     self.assertEqual(set(public),{'at','current','state','checks'})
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
           'from test_admin import make_restore_source; '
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

class FavouritesTests(AdminBase):
 """A heart on a photo: one list for the whole family, set without signing in, never showing a hidden photo."""
 def marked(self):return self.request('/api/favourites')[1]['photos']
 def rows(self):
  with self.server.store.connect() as db:return [r[0] for r in db.execute('SELECT photo FROM favourites ORDER BY photo')]
 def test_a_heart_is_set_listed_with_its_year_and_taken_off(self):
  self.assertEqual(self.request('/api/favourites'),(200,{'photos':{}}))
  status,d=self.request('/api/favourites',{'photo':'photo-a','on':True});self.assertEqual((status,d),(200,{'photo':'photo-a','on':True,'photos':{'photo-a':'2020'}}))
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-c','on':True})   # a second heart on the same photo changes nothing
  self.assertEqual(self.marked(),{'photo-a':'2020','photo-c':'2020'});self.assertEqual(self.rows(),['photo-a','photo-c'])
  status,d=self.request('/api/favourites',{'photo':'photo-a','on':False});self.assertEqual((status,d['photos']),(200,{'photo-c':'2020'}))
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':False})[0],200)   # taking off a heart that is not there is fine
 def test_only_photos_the_album_shows_and_only_well_formed_requests(self):
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-nowhere','on':True}),(404,{'error':'Photo not found'}))
  for payload in ({'photo':'photo-a'},{'photo':'photo-a','on':'yes'},{'photo':5,'on':True},{'photo':'','on':True},{'photo':'x'*201,'on':True},['photo-a']):
   self.assertEqual(self.request('/api/favourites',payload)[0],400,payload)
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True,'note':'x'*2000})[0],400)   # too large
  req=urllib.request.Request(self.url+'/api/favourites',data=b'{"photo":"photo-a","on":true}',headers={'Content-Type':'text/plain'})
  with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
  self.assertEqual(e.exception.code,415)
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True},headers={'Origin':'http://elsewhere.example'})[0],403)   # another site cannot set hearts
  self.assertEqual(self.rows(),[])
 def test_a_hidden_photo_is_not_listed_and_its_heart_returns_with_it(self):
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-b','on':True})
  self.hide(['photo-a']);self.assertEqual(self.marked(),{'photo-b':'2020'})
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True})[0],404)   # no heart for a hidden photo
  self.login();self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],200)
  self.assertEqual(self.marked(),{'photo-a':'2020','photo-b':'2020'})
 def test_a_photo_deleted_for_good_loses_its_heart(self):
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-b','on':True})
  self.hide(['photo-a']);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})[0],200)
  self.assertEqual(self.rows(),['photo-b']);self.assertEqual(self.marked(),{'photo-b':'2020'})
@unittest.skipUnless(HAVE_IMAGES,'needs Pillow')
class DownloadTests(AdminBase):
 """Photos as files, for printing: only what the album shows, named by capture time, with nothing descriptive inside."""
 def extra_events(self,photos):
  return [{'id':'twins','title':'Twins','place':'Sea','start':'2020-07-01','end':'2020-07-01','cover':'photo-x','photos':[{'id':f'photo-{n}','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2020-07-01T09:30:00'} for n in 'xy']}]
 def setUp(self):
  super().setUp();global Image,ImageOps,PngInfo;from PIL import Image,ImageOps;from PIL.PngImagePlugin import PngInfo
 def stored(self,name):return Image.open(io.BytesIO((self.root/f'media/{name}.jpg').read_bytes()))
 def fetch(self,path):
  try:
   with urllib.request.urlopen(self.url+path) as r:return r.status,dict(r.headers),r.read()
  except urllib.error.HTTPError as e:return e.code,dict(e.headers),e.read()
 def archive(self,photos,title='Summer'):
  status,d=self.request('/api/download',{'photos':photos,'title':title});self.assertEqual(status,200,d);return d
 def names(self,url):
  status,headers,body=self.fetch(url);self.assertEqual(status,200);z=zipfile.ZipFile(io.BytesIO(body));self.assertIsNone(z.testzip());return [i.filename for i in z.infolist()]
 def test_one_photo_is_saved_under_its_capture_time(self):
  status,headers,body=self.fetch('/api/download/photo/photo-a');self.assertEqual(status,200)
  self.assertEqual(headers['Content-Type'],'image/jpeg');self.assertIn('attachment; filename="2020-05-01_10-00-00.jpg"',headers['Content-Disposition']);self.assertEqual(headers['Cache-Control'],'no-store')
  self.assertEqual(Image.open(io.BytesIO(body)).size,self.stored('a').size)
  self.assertEqual(self.fetch('/api/download/photo/photo-nowhere')[0],404);self.assertEqual(self.fetch('/api/download/photo/..%2Fedits.sqlite3')[0],404)
  self.assertTrue(self.request('/api/album-edits')[1]['downloads'])
 def test_a_downloaded_file_carries_no_location_camera_or_comment(self):
  picture=Image.new('RGB',(64,48),(90,120,150));exif=Image.Exif();exif[0x010F]='Camera';exif[0x8825]={1:'N',2:(38.0,43.0,0.0),3:'W',4:(9.0,8.0,0.0)}
  picture.save(self.root/'media/a.jpg','JPEG',exif=exif,comment=b'made at home');stored=self.stored('a')
  self.assertTrue(stored.getexif().get_ifd(0x8825));self.assertIn(b'made at home',(self.root/'media/a.jpg').read_bytes())
  for body in (self.fetch('/api/download/photo/photo-a')[2],zipfile.ZipFile(io.BytesIO(self.fetch(self.archive(['photo-a'])['url'])[2])).read('2020-05-01_10-00-00.jpg')):
   saved=Image.open(io.BytesIO(body));self.assertEqual(len(saved.getexif()),0);self.assertFalse(saved.getexif().get_ifd(0x8825))
   self.assertEqual([k for k,_ in saved.applist],['APP0']);self.assertNotIn(b'made at home',body);self.assertNotIn(b'Camera',body)
   self.assertEqual(saved.tobytes(),stored.tobytes())   # the picture itself is untouched
 def test_a_picture_stored_turned_keeps_only_the_mark_that_turns_it(self):
  exif=Image.Exif();exif[0x0112]=6;exif[0x010F]='Camera';exif[0x8825]={1:'N'};Image.new('RGB',(64,48),(10,20,30)).save(self.root/'media/b.jpg','JPEG',exif=exif)
  body=self.fetch('/api/download/photo/photo-b')[2];saved=Image.open(io.BytesIO(body))
  self.assertEqual(dict(saved.getexif()),{0x0112:6});self.assertFalse(saved.getexif().get_ifd(0x8825));self.assertNotIn(b'Camera',body)
  self.assertEqual(saved.tobytes(),self.stored('b').tobytes());self.assertEqual(ImageOps.exif_transpose(saved).size,(48,64))
 def test_a_file_with_more_than_one_picture_inside_is_redrawn(self):
  def jpeg(colour,**more):
   out=io.BytesIO();Image.new('RGB',(64,48),colour).save(out,'JPEG',**more);return out.getvalue()
  exif=Image.Exif();exif[0x8825]={1:'N'}
  for name,content in (('a',jpeg((200,10,10))+jpeg((10,200,10),exif=exif,comment=b'SECOND PICTURE')),('b',jpeg((10,10,200))+b'MOVING-PHOTO-DATA'*20),('c',None)):
   if content is None:   # another format behind a .jpg name
    out=io.BytesIO();info=PngInfo();info.add_text('Location','SECRET PLACE');Image.new('RGB',(64,48),(9,9,9)).save(out,'PNG',pnginfo=info);content=out.getvalue()
   (self.root/f'media/{name}.jpg').write_bytes(content);body=self.fetch(f'/api/download/photo/photo-{name}')[2];saved=Image.open(io.BytesIO(body))
   self.assertEqual((saved.format,saved.size,len(saved.getexif())),('JPEG',(64,48),0));self.assertEqual(body.count(b'\xff\xd8\xff'),1)
   for secret in (b'SECOND PICTURE',b'MOVING-PHOTO-DATA',b'SECRET PLACE'):self.assertNotIn(secret,body)
  # a phone's HDR photo: the picture and a second one (a gain map) in one file
  out=io.BytesIO();Image.new('RGB',(64,48),(200,200,10)).save(out,'MPO',save_all=True,append_images=[Image.new('RGB',(32,24),(1,2,3))]);(self.root/'media/a.jpg').write_bytes(out.getvalue())
  self.assertEqual(Image.open(io.BytesIO(out.getvalue())).format,'MPO');body=self.fetch('/api/download/photo/photo-a')[2];saved=Image.open(io.BytesIO(body))
  self.assertEqual((saved.format,saved.size,body.count(b'\xff\xd8\xff')),('JPEG',(64,48),1))
 def test_an_archive_too_big_for_a_plain_zip_says_what_it_left_out(self):
  d=self.archive(['photo-a','photo-b','photo-c']);two=sum(len(self.fetch(f'/api/download/photo/photo-{n}')[2]) for n in 'ab')
  with patch('hosting.shared_edits.DOWNLOAD_ROOM',two+2048+100):status,headers,body=self.fetch(d['url'])   # room for two photos
  z=zipfile.ZipFile(io.BytesIO(body));self.assertIsNone(z.testzip())
  self.assertEqual([i.filename for i in z.infolist()],['2020-05-01_10-00-00.jpg','2020-05-02_10-00-00.jpg','NOT-ALL-PHOTOS.txt']);self.assertIn(b'1 photos did not fit',z.read('NOT-ALL-PHOTOS.txt'))
 def test_a_set_of_photos_comes_as_one_archive_named_by_capture_time(self):
  d=self.archive(['photo-c','photo-a','photo-a','photo-nowhere','photo-x','photo-y'],'Porto · 1–3 May 2020 / ..\\x');self.assertEqual(d['photos'],4);self.assertRegex(d['url'],'^/api/download/[A-Za-z0-9_-]{20,40}$')
  self.assertEqual(d['bytes'],sum((self.root/f'media/{n}.jpg').stat().st_size for n in 'caaa'))
  status,headers,body=self.fetch(d['url']);self.assertEqual(status,200);self.assertEqual(headers['Content-Type'],'application/zip')
  self.assertIn('attachment; filename="photos.zip"',headers['Content-Disposition']);self.assertIn("filename*=UTF-8''"+urllib.parse.quote('Porto · 1–3 May 2020 .. x.zip'),headers['Content-Disposition'])
  z=zipfile.ZipFile(io.BytesIO(body));self.assertIsNone(z.testzip())
  self.assertEqual([i.filename for i in z.infolist()],['2020-05-03_10-00-00.jpg','2020-05-01_10-00-00.jpg','2020-07-01_09-30-00.jpg','2020-07-01_09-30-00_2.jpg'])   # the order asked for; the same second twice gets a number
  self.assertEqual(z.infolist()[0].date_time,(2020,5,3,10,0,0));self.assertEqual(Image.open(io.BytesIO(z.read('2020-05-03_10-00-00.jpg'))).size,self.stored('c').size)
  self.assertEqual(self.names(d['url']),[i.filename for i in z.infolist()])   # the address works again within its minutes
 def test_hidden_photos_never_leave_the_album(self):
  d=self.archive(['photo-a','photo-b','photo-c']);self.hide(['photo-b'])
  self.assertEqual(self.names(d['url']),['2020-05-01_10-00-00.jpg','2020-05-03_10-00-00.jpg'])   # hidden after the archive was prepared
  self.assertEqual(self.fetch('/api/download/photo/photo-b')[0],404)
  self.assertEqual(self.request('/api/download',{'photos':['photo-b'],'title':''}),(404,{'error':'Photo not found'}))
  self.assertEqual(self.archive(['photo-a','photo-b'])['photos'],1)
 def test_only_well_formed_requests_and_addresses_that_are_still_valid(self):
  for payload in ({'photos':[]},{'photos':'photo-a'},{'photos':['photo-a',5]},{'photos':['']},{'photos':['photo-a'],'title':5},{'photos':['photo-a'],'title':'x'*301},{'title':'x'},['photo-a']):
   self.assertEqual(self.request('/api/download',payload),(400,{'error':'Invalid request'}),payload)
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']})[0],200)   # a title is optional
  self.assertEqual(self.request('/api/download',{'photos':[f'photo-{n}' for n in range(2001)]}),(400,{'error':'Too many photos for one download'}))
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']},{'Origin':'http://elsewhere.example'})[0],403)
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']},{'Content-Type':'text/plain'})[0],415)
  self.assertEqual(self.fetch('/api/download/'+'a'*24)[0],404);self.assertEqual(self.fetch('/api/download/short')[0],404)
  d=self.archive(['photo-a']);token=d['url'].rsplit('/',1)[1];admin=self.server.admin;admin.downloads[token]=(time.time()-1,*admin.downloads[token][1:])
  status,headers,body=self.fetch(d['url']);self.assertEqual((status,json.loads(body)),(404,{'error':'This download is no longer available. Start it again'}))
  for n in range(60):self.archive(['photo-a'])
  self.assertLessEqual(len(admin.downloads),50)   # prepared archives are not remembered without end
@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class OriginalsTests(AdminBase):
 """The file as it was uploaded stays as the original: prints are made from it, and it is never served as it is."""
 uploads=True
 fetch=DownloadTests.fetch
 def setUp(self):
  super().setUp();global Image,ImageDraw,ImageOps,PngInfo;from PIL import Image,ImageDraw,ImageOps;from PIL.PngImagePlugin import PngInfo
  self.store=self.server.uploads;self.store.ocr_function=lambda p:{'suspected':False,'reason':''};self.store.available=True
 def picture(self,seed=1,size=(3000,2000),kind='JPEG',turn=6):
  """A large made-up photo with a place, a camera name and a comment inside."""
  im=Image.new('RGB',size,(40+seed*20,90,130));d=ImageDraw.Draw(im)
  for n in range(14):d.rectangle((n*size[0]//14,60+n*40*seed%900,n*size[0]//14+90,size[1]-80-n*30),fill=((n*37+seed*61)%255,(seed*83)%255,n*17))
  exif=Image.Exif();exif[0x010F]='SECRET CAMERA';exif[36867]='2020:05:02 12:00:00';exif[0x8825]={1:'N',2:(38.0,43.0,0.0),3:'W',4:(9.0,8.0,0.0)}
  if turn:exif[0x0112]=turn
  out=io.BytesIO()
  if kind=='JPEG':im.save(out,'JPEG',quality=92,exif=exif,comment=b'SECRET COMMENT')
  elif kind=='PNG':info=PngInfo();info.add_text('Location','SECRET PLACE');im.save(out,'PNG',pnginfo=info)
  else:im.save(out,kind,exif=exif.tobytes())
  return out.getvalue()
 def receive(self,content,name='f.jpg'):
  b=self.store.create({'title':'','place':'','target':'event','kind':'day'})['id'];i=self.store.receive(b,name.replace('.','-'),name,io.BytesIO(content),len(content))['id'];self.store.process_one();checked(self.store,b)
  return b,i,next(f for f in self.store.batch(b)['files'] if f['id']==i)
 def publish(self,content,name='f.jpg'):
  b,i,f=self.receive(content,name);self.store.rebuild_index();checked(self.store,b)
  self.store.publish(b,{'photos':[{'id':i,'members':['ben'],'date':'2020-05-02T12:00:00','differentPhoto':True}]});return i
 def originals(self):return sorted(p.name for p in (self.store.root/'originals').iterdir())
 def test_the_uploaded_file_is_kept_as_it_was_and_is_never_served(self):
  content=self.picture();i=self.publish(content)
  self.assertEqual(self.originals(),[i+'.jpg']);self.assertEqual((self.store.root/'originals'/(i+'.jpg')).read_bytes(),content);self.assertEqual(list((self.store.root/'raw').iterdir()),[])
  self.assertTrue(self.request('/api/uploads/status')[1]['keepsOriginals'])
  # what the album shows is still its own small copy, without any descriptive data
  status,headers,shown=self.fetch(f'/api/upload-media/{i}/full');self.assertEqual(status,200);self.assertEqual(max(Image.open(io.BytesIO(shown)).size),2000)
  for secret in (b'SECRET CAMERA',b'SECRET COMMENT',b'GPS'):self.assertNotIn(secret,shown)
  # ... and no address hands out the original itself
  for path in (f'/api/upload-media/{i}/original',f'/api/upload-media/{i}/raw',f'/uploads/originals/{i}.jpg',f'/api/uploads/originals/{i}.jpg',f'/api/admin/media/upload-{i}/original'):self.assertIn(self.fetch(path)[0],(401,404),path)
 def test_a_download_is_made_from_the_original_at_full_size(self):
  content=self.picture();i=self.publish(content);source=Image.open(io.BytesIO(content))
  status,headers,body=self.fetch(f'/api/download/photo/upload-{i}');self.assertEqual(status,200);saved=Image.open(io.BytesIO(body))
  self.assertEqual(saved.size,(3000,2000));self.assertEqual(saved.tobytes(),source.tobytes())   # the picture of the original, not recompressed
  self.assertEqual(dict(saved.getexif()),{0x0112:6});self.assertEqual(ImageOps.exif_transpose(saved).size,(2000,3000))   # only the mark that turns it
  for secret in (b'SECRET CAMERA',b'SECRET COMMENT',b'GPS',b'2020:05:02'):self.assertNotIn(secret,body)
  status,d=self.request('/api/download',{'photos':['upload-'+i,'photo-a'],'title':'Mixed'});self.assertEqual((status,d['photos']),(200,2))
  z=zipfile.ZipFile(io.BytesIO(self.fetch(d['url'])[2]));self.assertEqual(z.read('2020-05-02_12-00-00.jpg'),body);self.assertEqual(len(z.infolist()),2)
 def test_other_formats_are_handed_out_as_jpeg_at_full_size(self):
  for kind,name,secrets in (('PNG','p.png',(b'SECRET PLACE',)),('HEIF','h.heic',(b'SECRET CAMERA',b'GPS'))):
   content=self.picture(3 if kind=='PNG' else 5,(2400,1600),kind,turn=0);i=self.publish(content,name)
   self.assertIn(i+('.png' if kind=='PNG' else '.heic'),self.originals())
   body=self.fetch(f'/api/download/photo/upload-{i}')[2];saved=Image.open(io.BytesIO(body))
   self.assertEqual((saved.format,saved.size,len(saved.getexif())),('JPEG',(2400,1600),0))
   for secret in secrets:self.assertNotIn(secret,body)
 def test_duplicates_and_unreadable_files_leave_nothing_behind(self):
  content=self.picture();i=self.publish(content)
  b,again,f=self.receive(content,'again.jpg');self.assertEqual(f['status'],'duplicate')
  b,bad,f=self.receive(b'this is not a picture','bad.jpg');self.assertEqual(f['status'],'error')
  self.assertEqual(self.originals(),[i+'.jpg']);self.assertEqual(list((self.store.root/'raw').iterdir()),[])
 def test_deleting_a_photo_for_good_erases_its_original(self):
  i=self.publish(self.picture());pid='upload-'+i;self.hide([pid]);self.assertEqual(self.originals(),[i+'.jpg'])   # hidden: still kept, it can come back
  self.assertEqual(self.fetch('/api/download/photo/'+pid)[0],404)
  self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':pid,'confirm':pid})[0],200);self.assertEqual(self.originals(),[])
 def test_a_photo_uploaded_before_originals_were_kept_downloads_as_the_albums_copy(self):
  i=self.publish(self.picture());(self.store.root/'originals'/(i+'.jpg')).unlink()
  saved=Image.open(io.BytesIO(self.fetch(f'/api/download/photo/upload-{i}')[2]));self.assertEqual(max(saved.size),2000);self.assertEqual(len(saved.getexif()),0)
class FocusTests(AdminBase):
 """Where crops of photos should stay: stored as numbers, served with the photo, gone with the photo."""
 uploads=HAVE_IMAGES
 def year(self):return {p['id']:p for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
 def test_focus_points_are_checked_stored_and_served(self):
  store=self.server.store
  for bad in ([{'photo':'photo-a','x':1.2,'y':.5}],[{'photo':'photo-a','x':'left','y':.5}],[{'photo':'../a','x':.5,'y':.5}],[{'photo':'photo-a','x':True,'y':.5}],['photo-a'],[{'x':.5,'y':.5}]):
   with self.assertRaises(ValueError):store.focus_add(bad,apply=True)
  rows=[{'photo':'photo-a','x':.5,'y':.2},{'photo':'photo-b','x':.25,'y':.75},{'photo':'not-in-the-album','x':.5,'y':.5}]
  self.assertEqual(store.focus_add(rows),{'rows':3,'new':3,'changed':0,'applied':False})   # a dry run stores nothing
  if self.uploads:self.assertNotIn('focus',self.year()['photo-a'])
  self.assertEqual(store.focus_add(rows,apply=True)['applied'],True)
  self.assertEqual(store.focus_add([{'photo':'photo-a','x':.5,'y':.3}],apply=True),{'rows':1,'new':0,'changed':1,'applied':True})
  with sqlite3.connect(self.root/'edits.sqlite3') as con:
   self.assertEqual(dict((p,(x,y)) for p,x,y in con.execute('SELECT photo,x,y FROM photo_focus'))['photo-a'],(.5,.3))
   self.assertEqual([r[0] for r in con.execute("SELECT kind FROM admin_log WHERE action='focus-add'")],['3','1'])
  if not self.uploads:return
  shown=self.year();self.assertEqual((shown['photo-a']['focus'],shown['photo-b']['focus']),([.5,.3],[.25,.75]));self.assertNotIn('focus',shown['photo-c'])
  # A photo deleted for good takes its focus point with it.
  self.hide(['photo-b']);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-b','confirm':'photo-b'})[0],200)
  with sqlite3.connect(self.root/'edits.sqlite3') as con:self.assertEqual(sorted(r[0] for r in con.execute('SELECT photo FROM photo_focus')),['not-in-the-album','photo-a'])
 def test_cover_fits_groups_and_prefers_larger_faces_when_space_is_tight(self):
  from hosting.cover_evidence import face_focus
  self.assertIsNone(face_focus([(.1,.2,0,.2),(1,.1,.4,.4),(float('nan'),0,1,1)],1))
  boxes=[(.04,.1,.08,.2),(.13,.1,.08,.2),(.43,.1,.09,.2)]
  self.assertEqual(face_focus(boxes,2),[.28,.2])
  # A wide frame cannot show both ends of this portrait.
  self.assertEqual(face_focus([(.35,.03,.3,.28),(.44,.8,.12,.1)],.75),[.5,.17])
  self.assertEqual(face_focus([(-.05,.2,.3,.3)],1),[.125,.35])
  side_by_side=[(.05,.4,.24,.2),(.85,.45,.10,.10)]
  self.assertEqual(face_focus(side_by_side,1),[.5,.5])
  self.assertEqual(face_focus(side_by_side,1,1),[.17,.5])
  # Three small background detections on the far edge must not win on count.
  portrait=[(.1,.2,.3,.4),(.77,.74,.03,.04),(.83,.71,.04,.06),(.9,.69,.03,.05)]
  for turn in (0,1):
   self.assertEqual(face_focus(portrait,2,turn),[.25,.4])

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_live_crop_point_tracks_the_pass_but_keeps_manual_focus_and_cover(self):
  admin=self.server.admin
  people=admin.people
  chosen=self.request('/api/library/year/2020')[1]['events'][0]['cover']
  self.assertNotIn('focus',self.year()['photo-a'])
  people.path=self.root/'crop-index.sqlite3'
  with opened(people.path) as index:
   index.executescript("""
    CREATE TABLE meta(generation);
    INSERT INTO meta VALUES('ready');
    CREATE TABLE face(photo,x,y,w,h,vector);
    INSERT INTO face VALUES('photo-a',.1,.2,.2,.2,'test-only');
    INSERT INTO face VALUES('photo-b',.4,.1,.1,.2,'test-only');
   """)
  def active(token):
   with opened(admin.store.db) as db:
    db.execute('UPDATE people_generation SET active=?,ready=revision',(token,))
  active('previous')
  self.assertNotIn('focus',self.year()['photo-a'])
  active('ready')
  self.assertEqual(self.year()['photo-a']['focus'],[.2,.3])
  admin.store.focus_add([dict(photo='photo-b',x=.8,y=.1)],apply=True)
  self.assertEqual(self.year()['photo-b']['focus'],[.8,.1])
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO settings VALUES('photo.turn.photo-a','1','now')")
   db.execute('UPDATE people_generation SET ready=revision')
  self.assertEqual(self.year()['photo-a']['focus'],[.7,.2])
  events=self.request('/api/library/year/2020')[1]['events']
  self.assertEqual(events[0]['cover'],chosen)
  self.assertNotIn('test-only',json.dumps(events))
  with opened(admin.store.db) as db:db.execute('UPDATE people_generation SET revision=revision+1')
  self.assertNotIn('focus',self.year()['photo-a'])
  self.assertEqual(self.year()['photo-b']['focus'],[.8,.1])
  self.hide(['photo-a'])
  active('ready')
  self.assertNotIn('photo-a',self.year())
class ArchiveFoldTests(AdminBase):
 """The first archive moves from the album files into the database: every ID kept, nothing the album serves changes."""
 uploads=HAVE_IMAGES
 def extra_events(self,photos):
  return [{'id':'trip','title':'Trip','place':'Hills','kind':'trip','start':'2020-06-01','end':'2020-06-02','cover':'photo-t','photos':[{'id':'photo-t','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2020-06-01T09:00:00'}]}]
 def manifest(self):
  # Install the final manifest before the background upload worker can cache it.
  return {**super().manifest(),'schema':2,'title':'Album','eventRedirects':{'old-trip':{'id':'trip','year':'2020'}}}
 def setUp(self):
  super().setUp();self.db=self.root/'edits.sqlite3'
 def served(self):
  out={'edits':self.request('/api/album-edits')[1]['edits']}
  if self.uploads:out.update(library=self.request('/api/library')[1],year=self.request('/api/library/year/2020')[1])
  return out
 def settings(self):
  with sqlite3.connect(self.db) as con:return {k for k,_ in con.execute("SELECT key,value FROM settings WHERE key LIKE 'archive.%'")},con.execute('SELECT count(*) FROM archive_events').fetchone()[0]
 def test_a_dry_run_checks_and_changes_nothing(self):
  d=archive_fold(self.root,self.db);self.assertEqual((d['folded'],d['applied'],d['identical'],d['events'],d['photos'],d['redirects']),(False,False,True,2,4,1))
  self.assertEqual(self.settings(),(set(),0));self.assertFalse((self.root/'edits-before-archive-fold.sqlite3').exists())
 def test_folding_keeps_what_the_album_serves_and_the_files_are_no_longer_needed(self):
  self.hide(['photo-b']);before=self.served()
  d=archive_fold(self.root,self.db,apply=True);self.assertEqual((d['applied'],d['folded'],d['identical']),(True,True,True));self.assertTrue(Path(d['databaseCopy']).is_file())
  self.assertEqual(self.settings(),({'archive.folded','archive.manifest'},2));self.assertEqual(self.served(),before)
  # The album files can go: the running service and a fresh one read the database.
  for name in ('index.json','year.json'):(self.root/'assets'/name).unlink()
  (self.root/'index.html').write_text('<html>',encoding='utf-8');self.assertEqual(self.served(),before)
  fresh=Store(self.root,self.db);ids,redirects=fresh.catalog();self.assertEqual((ids,redirects),({'event','trip'},{'old-trip':{'id':'trip','year':'2020'}}))
  # Edits of an archive event work as before, and an old address of an event still leads to it.
  status,d=self.request('/api/admin/events/old-trip',{'title':'Renamed','revision':0});self.assertEqual(status,200,d)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['trip']['title'],'Renamed')
  again=archive_fold(self.root,self.db,apply=True);self.assertEqual((again['applied'],again['folded'],again['albumFiles']),(False,True,False));self.assertIn('already folded',again['note'])
  with self.assertRaisesRegex(ValueError,'are not there'):archive_fold(self.root,self.db,apply=True,undo=True)   # no way back without the files
  self.assertEqual(self.served()['edits']['trip']['title'],'Renamed')
  with sqlite3.connect(self.db) as con:self.assertEqual([r[0] for r in con.execute("SELECT action FROM admin_log WHERE action LIKE 'archive-%'")],['archive-fold'])
 def test_undo_goes_back_to_the_album_files(self):
  before=self.served();archive_fold(self.root,self.db,apply=True)
  self.assertEqual(archive_fold(self.root,self.db,undo=True)['identical'],True);self.assertEqual(self.settings()[1],2)   # a dry run of the undo
  d=archive_fold(self.root,self.db,apply=True,undo=True);self.assertEqual((d['applied'],d['folded']),(True,False));self.assertEqual(self.settings(),(set(),0));self.assertEqual(self.served(),before)
  self.assertIn('nothing to undo',archive_fold(self.root,self.db,apply=True,undo=True)['note'])
 def test_a_fold_that_would_change_the_album_is_refused(self):
  real=archive_load
  def lossy(webroot,con,key):
   m,events=real(webroot,con,key);return (m,events[:-1]) if key.startswith('db:') else (m,events)
  before=self.served()
  with patch('hosting.shared_edits.archive_load',lossy):
   with self.assertRaisesRegex(ValueError,'nothing was changed'):archive_fold(self.root,self.db,apply=True)
  self.assertEqual(self.settings(),(set(),0));self.assertEqual(self.served(),before)
 def test_album_files_with_a_repeated_id_are_refused(self):
  year=json.loads((self.root/'assets/year.json').read_text(encoding='utf-8'));year['events'].append(year['events'][0]);(self.root/'assets/year.json').write_text(json.dumps(year),encoding='utf-8')
  with self.assertRaisesRegex(ValueError,'twice'):archive_fold(self.root,self.db,apply=True)
  self.assertEqual(self.settings(),(set(),0))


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
  self.assertEqual(shared_edits.SCHEMA_VERSION,17)
  expected_store={'idx_admin_log_action_id','idx_photo_stacks_event','idx_photo_stacks_batch',
                  'idx_review_items_state_kind','idx_event_series_choices_event'}
  expected_uploads={'idx_upload_files_status','idx_upload_files_sha','idx_removed_photos_sha'}
  with closing(self.server.store.connect()) as db:
   indexes={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
   self.assertTrue(expected_store<=indexes,indexes)
   if HAVE_IMAGES:self.assertTrue(expected_uploads<=indexes,indexes)
   proof_with=processing_backup.proof(db)
  # Simulate an existing version-17 DB missing the 5 Store indexes: proof matches and Store recreates them.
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
    self.server.admin.accounts()
    self.server.admin.favourites()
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
  token=self.server.admin.login(PASSWORD)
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
  token=self.server.admin.login(PASSWORD)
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


class MusicTests(AdminBase):
 uploads=True
 api='/api/admin/music'
 def extra_events(self,photos):
  photos[0]['people']=['Mia']
  return []
 def send_track(self,file=b'sound',origin=True):
  boundary='----sample'
  data=(b'------sample\r\nContent-Disposition: form-data; name="title"\r\n\r\nSong\r\n'
        b'------sample\r\nContent-Disposition: form-data; name="file"; filename="private.mp3"\r\n'
        b'Content-Type: audio/mpeg\r\n\r\n'+file+b'\r\n------sample--\r\n')
  headers={'Content-Type':'multipart/form-data; boundary='+boundary,'Cookie':self.cookie}
  if origin:headers['Origin']=self.url
  req=urllib.request.Request(self.url+self.api,data=data,headers=headers)
  try:
   with urllib.request.urlopen(req) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:
   with e:return e.code,json.load(e)
 def add(self):
  def prepare(folder,data):
   self.assertEqual(bytes(data),b'sound')
   path=folder/'checked.mp3';path.write_bytes(b'0123456789')
   return path,'mp3',35.5
  with patch('hosting.music.prepare',prepare):code,added=self.send_track()
  self.assertEqual(code,200,added)
  self.assertNotIn('private.mp3',str(added))
  return added['track']['id']
 def test_upload_and_edit(self):
  from hosting import music
  self.assertEqual(self.send_track()[0],401)
  self.assertEqual(self.request(self.api)[0],401)
  self.login()
  self.assertEqual(self.send_track(origin=False)[0],403)
  with patch.object(music,'MAX_BYTES',4):
   self.assertEqual(self.send_track()[0],400)
  with patch('hosting.music.subprocess.run',side_effect=FileNotFoundError):
   self.assertEqual(self.send_track()[0],503)
  with patch('hosting.music._run',return_value=b'{}'):
   self.assertEqual(self.send_track()[0],400)
  self.assertEqual(self.request(self.api),(200,{'tracks':[]}))
  ident=self.add();url=self.api+'/'+ident
  self.assertEqual(self.request(url,{'title':'  '})[0],400)
  self.assertEqual(self.request(url,{'artist':'x'*121})[0],400)
  self.assertEqual(self.request(url,{'format':'wav'})[0],400)
  code,data=self.request(url,{'title':'A tune','artist':'Singer'})
  self.assertEqual(code,200)
  self.assertEqual(self.request(self.api)[1]['tracks'],[data['track']])
  self.assertEqual(data['track']['artist'],'Singer')
  self.assertEqual(self.request(url+'/audio',raw=True),(200,b'0123456789'))
  self.cookie=''
  self.assertEqual(self.request(url+'/audio')[0],401)
 def test_approved_audio_and_ranges(self):
  self.login();a=self.add();b=self.add()
  code,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[a]})
  self.assertEqual(code,200,h)
  admin='/api/admin/highlights/'+h['id'];family='/api/highlights/'+h['id']+'/audio/'
  self.assertEqual(self.request(family+a)[0],404)
  code,h=self.request(admin+'/approve',{'revision':h['revision']})
  self.assertEqual(code,200,h)
  code,h=self.request(admin,{'revision':h['revision'],'tracks':[b]})
  self.assertEqual(code,200,h)
  self.assertEqual(self.request(family+b,headers={'Range':'bytes=0-1'})[0],404)
  self.assertEqual(self.request(family+a,raw=True),(200,b'0123456789'))
  for header,expected,position in [('1-2',b'12','1-2'),('8-',b'89','8-9'),('-3',b'789','7-9'),('7-19',b'789','7-9')]:
   with urllib.request.urlopen(urllib.request.Request(self.url+family+a,headers={'Range':'bytes='+header})) as r:
    self.assertEqual((r.status,r.read()),(206,expected))
    self.assertEqual(r.headers['Content-Range'],'bytes '+position+'/10')
    self.assertIn('no-store',r.headers['Cache-Control'])
  for header in ['10-','1-0','-0','0-2,5-8','-','xxx']:
   self.assertEqual(self.request(family+a,headers={'Range':'bytes='+header},raw=True),(416,b''))
  code,d=self.request(self.api+'/'+a+'/delete',{})
  self.assertEqual((code,d['usedBy']),(409,[h['id']]))
  self.assertEqual(self.request(admin+'/delete',{'revision':h['revision']})[0],200)
  self.assertEqual(self.request(family+a,headers={'Range':'bytes=0-'})[0],404)
 def test_read_only_tv_preview_of_highlights(self):
  import tv_preview
  self.login();track=self.add()
  status,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[track]})
  self.assertEqual(status,200,h)
  admin='/api/admin/highlights/'+h['id'];family='/api/highlights/'+h['id']
  with tv_preview.ThreadingHTTPServer(('127.0.0.1',0),tv_preview.Preview) as preview:
   preview.album_url=self.url
   base='http://127.0.0.1:'+str(preview.server_port)
   thread=threading.Thread(target=preview.serve_forever,args=(.02,),daemon=True);thread.start()
   def get(path,**headers):
    try:r=urllib.request.urlopen(urllib.request.Request(base+path,headers=headers),timeout=10)
    except urllib.error.HTTPError as error:r=error
    with r:return r.status,r.read(),r.headers
   try:
    for path in ('/api/library/trips','/api/library/year/unknown'):
     self.assertEqual(get(path)[:2],self.request(path,raw=True))
    audio=family+'/audio/'+track
    self.assertEqual(get(family)[0],404)
    self.assertEqual(get(audio)[0],404)
    code,h=self.request(admin+'/approve',{'revision':h['revision']})
    self.assertEqual(code,200,h)
    self.assertEqual(json.loads(get('/api/highlights')[1])['highlights'][0]['id'],h['id'])
    self.assertEqual(json.loads(get(family)[1])['id'],h['id'])
    code,data,headers=get(audio,Range='bytes=1-2')
    self.assertEqual((code,data,headers['Content-Range']),(206,b'12','bytes 1-2/10'))
    self.assertIn('no-store',headers['Cache-Control'])
    code,data,headers=get(audio,Range='bytes=10-')
    self.assertEqual((code,data,headers['Content-Range']),(416,b'','bytes */10'))
    for path in (admin,self.api+'/'+track+'/audio',family+'/other'):
     self.assertEqual(get(path)[0],404)
    watch=json.loads(get('/api/highlights?watch=1')[1])['watch']
    code,h=self.request(admin+'/unpublish',{'revision':h['revision']});self.assertEqual(code,200,h)
    self.assertNotEqual(json.loads(get('/api/highlights?after='+watch)[1])['watch'],watch)
    self.assertEqual(json.loads(get('/api/highlights')[1]),{'highlights':[]})
    self.assertEqual(get(family)[0],404)
    self.assertEqual(get(audio)[0],404)
    self.assertEqual(self.request(admin+'/delete',{'revision':h['revision']})[0],200)
    self.assertEqual(get(audio)[0],404)
   finally:preview.shutdown();thread.join()
 def test_backup_music_without_videos_and_remove_last_track(self):
  import os,restore_check
  self.login();ident=self.add()
  code,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[ident],'fitMusic':True})
  self.assertEqual(code,200,h)
  keeper=self.server.backup
  keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  video=self.server.uploads.root/'highlights'/'video.mp4'
  video.parent.mkdir(exist_ok=True);video.write_bytes(b'video')
  with tempfile.TemporaryDirectory() as drive:
   keeper.set_folder(str(Path(drive).resolve()));dest=Path(drive)/'album-backup'
   with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):
    result=keeper.run();self.assertTrue(result['ok'],result)
   file=dest/'uploads/music'/(ident+'.mp3')
   self.assertEqual(file.read_bytes(),b'0123456789')
   self.assertFalse((dest/'uploads/highlights').exists())
   scratch=Path(drive)/'scratch';scratch.mkdir()
   restore_check.rehearse(dest,scratch,verify_media=True)
   source=self.server.uploads.root/'music'/file.name
   source.unlink()
   self.assertFalse(keeper.run()['ok'])
   self.assertTrue(file.exists())
   source.write_bytes(b'0123456789')
   self.assertEqual(self.request(self.api+'/'+ident+'/delete',{})[0],200)
   current=self.request('/api/admin/highlights/'+h['id'])[1]
   self.assertEqual(current['tracks'],[])
   self.assertFalse(current['fitMusic'])
   self.assertGreater(current['revision'],h['revision'])
   self.assertFalse(source.exists())
   self.assertTrue(keeper.run()['ok'])
   self.assertFalse(file.exists())
 def test_music_finds_the_recorded_tools_off_path(self):
  import os
  from hosting import ffmpeg_tools,music
  suffix='.exe' if os.name=='nt' else ''
  encoder=self.root/('ffmpeg'+suffix)
  probe=self.root/('ffprobe'+suffix)
  encoder.touch(mode=0o700)
  with patch.dict(os.environ,{'OURDAYS_FFMPEG':str(encoder),'PATH':''}),patch.object(ffmpeg_tools,'USUAL',()):
   self.assertEqual(music._binary('ffmpeg'),str(encoder))
   self.assertEqual(music._binary('ffprobe'),'ffprobe')
   probe.touch(mode=0o700)
   self.assertEqual(music._binary('ffprobe'),str(probe))
 def test_real_audio_when_available(self):
  import shutil,wave
  if not all(shutil.which(x) for x in ('ffmpeg','ffprobe')):self.skipTest('Optional local audio tools')
  self.login()
  data=io.BytesIO()
  with wave.open(data,'wb') as f:
   f.setparams((1,2,16000,0,'NONE',''));f.writeframes(bytes(32000))
  code,result=self.send_track(data.getvalue())
  self.assertEqual(code,200,result)
  self.assertEqual(result['track']['format'],'m4a')
  self.assertAlmostEqual(result['track']['seconds'],1,delta=.2)
  self.assertEqual(self.send_track(b'invalid audio')[0],400)


class HighlightsTests(AdminBase):
 """4.3 Highlights: selection by people, period and occasion, the published version family members see, and edits."""
 def extra_events(self,photos):
  def ph(ident,date,people):return {'id':ident,'src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':date,'people':people}
  out=[]
  for y in range(2015,2021):
   # Four photos on the evening of 31 December, one that morning, one on 1 January morning and one that afternoon.
   ps=[ph(f'ny{y}-{n}',f'{y}-12-31T2{n}:00:00',['Mia']) for n in range(4)]
   ps+=[ph(f'ny{y}-am',f'{y}-12-31T10:00:00',['Mia']),ph(f'ny{y}-jan',f'{y+1}-01-01T09:00:00',['Mia']),ph(f'ny{y}-pm',f'{y+1}-01-01T15:00:00',['Mia'])]
   out.append({'id':f'ny{y}','title':'Night','place':'Hillview','start':f'{y}-12-31','end':f'{y+1}-01-01','photos':ps})
  out.append({'id':'xmas','title':'Winter','place':'Hillview','start':'2019-12-24','end':'2019-12-26',
              'photos':[ph('xm-1','2019-12-24T18:00:00',['Mia']),ph('xm-2','2019-12-25T10:00:00',['Mia']),ph('xm-3','2019-12-26T10:00:00',['Mia'])]})
  out.append({'id':'trip','title':'Fern Isle','place':'Fern Isle','kind':'trip','start':'2018-07-01','end':'2018-07-03',
              'photos':[ph(f'tr-{n}',f'2018-07-0{n+1}T12:00:00',['Leo']) for n in range(3)]})
  out.append({'id':'home','title':'Garden','place':'Seaside','start':'2018-07-10','end':'2018-07-10','photos':[ph('home-1','2018-07-10T12:00:00',['Leo'])]})
  out.append({'id':'bday','title':'Party','place':'Seaside','start':'2018-03-11','end':'2018-03-20',
              'photos':[ph('bd-in','2018-03-11T12:00:00',['Mia']),ph('bd-out','2018-03-20T12:00:00',['Mia'])]})
  # Ten events of Zoe in one year, six photos each, for the per-event cap.
  for e in range(10):
   out.append({'id':f'zoe{e}','title':'Day','place':'Seaside','start':f'2021-0{e%9+1}-1{e%9}','end':f'2021-0{e%9+1}-1{e%9}',
               'photos':[ph(f'z{e}-{n}',f'2021-0{e%9+1}-1{e%9}T1{n}:00:00',['Zoe']) for n in range(6)]})
  # Events that name an occasion, far from its dates.
  out.append({'id':'named-ny','title':'New Year party','place':'Seaside','start':'2019-06-01','end':'2019-06-01','photos':[ph('nm-ny','2019-06-01T12:00:00',['Leo'])]})
  out.append({'id':'named-xm','title':'Lunch','titleUk':'Різдво в саду','place':'Seaside','start':'2019-07-01','end':'2019-07-01','photos':[ph('nm-xm','2019-07-01T12:00:00',['Leo'])]})
  out.append({'id':'named-bd','title':'Garden','titleUk':'День народження','place':'Seaside','start':'2019-08-01','end':'2019-08-01','photos':[ph('nm-bd','2019-08-01T12:00:00',['Leo'])]})
  out.append({'id':'pair','title':'Walk','place':'Seaside','start':'2017-05-01','end':'2017-05-01',
              'photos':[ph('pr-both','2017-05-01T10:00:00',['Anna','Ben']),ph('pr-anna','2017-05-01T11:00:00',['Anna'])]})
  return out
 api='/api/admin/highlights'
 def make(self,**body):
  code,h=self.request(self.api,{'people':['mia'],**body});self.assertEqual(code,200,h);return h
 def photos(self,h):return {i['photo'] for i in h['items']}
 def test_auth_validation_and_options(self):
  self.assertEqual(self.request(self.api)[0],401)
  self.assertEqual(self.request(self.api,{'people':['mia']})[0],401)
  self.assertEqual(self.request('/api/highlights'),(200,{'highlights':[]}))
  self.login()
  for body in ({},{'people':[]},{'people':['nobody']},{'people':['mia'],'minutes':0.1},{'people':['mia'],'secondsPerPhoto':1},
               {'people':['mia'],'secondsPerPhoto':2.5},{'people':['mia'],'occasion':'easter'},{'people':['mia'],'occasion':'birthday'},
               {'people':['mia'],'title':'x'*121},{'people':['mia'],'colour':'red'},{'people':['mia'],'events':['e']*201},
               {'people':['mia'],'tracks':['nope']},{'people':['mia'],'from':'2020-01-02','to':'2020-01-01'},
               {'people':['mia'],'from':'2020-02-30'},{'people':['mia'],'occasion':'events'},{'people':['mia'],'fitMusic':True},
               {'people':['mia'],'musicEnd':'fit'},{'people':['mia'],'together':1}):
   self.assertEqual(self.request(self.api,body)[0],400,body)
  code,o=self.request(self.api+'/options');self.assertEqual(code,200,o)
  self.assertIn('mia',{p['id'] for p in o['people']});self.assertIn('trip',{e['id'] for e in o['events']})
  self.assertEqual({e['id'] for e in self.request(self.api+'/options?from=2021-01-01')[1]['events']},{f'zoe{e}' for e in range(10)}|{'ny2020'})
  self.assertEqual(self.request(self.api+'/0123456789abcdef')[0],404)
 def test_occasions_people_and_verdicts(self):
  self.login()
  h=self.make(occasion='newyear',minutes=60,secondsPerPhoto=2)
  evening={f'ny{y}-{n}' for y in range(2015,2021) for n in range(4)}|{f'ny{y}-jan' for y in range(2015,2021)}
  self.assertEqual(self.photos(h),evening)
  self.assertEqual((h['summary']['verdict'],h['summary']['found'],h['summary']['used']),('few',30,30))
  self.assertEqual(h['title'],'New Year: Mia')
  self.assertEqual([i['photo'] for i in h['items']],sorted(evening,key=lambda p:next(i['date'] for i in h['items'] if i['photo']==p)))
  self.assertEqual(self.photos(self.make(occasion='christmas')),{'xm-1','xm-2'})
  self.assertEqual(self.photos(self.make(occasion='holidays',minutes=60,secondsPerPhoto=2)),evening|{'xm-1','xm-2'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='trips')),{'tr-0','tr-1','tr-2'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='newyear')),{'nm-ny'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='christmas')),{'nm-xm'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='holidays')),{'nm-ny','nm-xm'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='events',events=['home'])),{'home-1'})
  self.assertEqual(self.photos(self.make(people=['anna','ben'],together=True)),{'pr-both'})
  self.assertEqual(self.photos(self.make(people=['anna','ben'])),{'pr-both','pr-anna'})
  self.assertEqual(self.photos(self.make(occasion='newyear',**{'from':'2020-01-01','to':'2020-12-31'})),{f'ny2020-{n}' for n in range(4)}|{'ny2019-jan'})
  # A birthday: two days around it, from the Family page.
  members=self.request('/api/admin/members')[1]['members']
  next(m for m in members if m['id']=='mia')['birthday']='2016-03-10'
  self.assertEqual(self.request('/api/admin/members',{'members':members})[0],200)
  b=self.make(occasion='birthday')
  self.assertEqual(self.photos(b),{'bd-in'});self.assertEqual(b['items'][0]['caption'],{'person':'mia','years':2})
  # Sixty photos of Zoe in ten events, one year: the cap keeps any event to 15% of the show.
  z=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  self.assertEqual((z['summary']['needed'],z['summary']['used'],z['summary']['found'],z['summary']['verdict']),(20,20,60,'many'))
  per={};[per.__setitem__(i['event'],per.get(i['event'],0)+1) for i in z['items']]
  self.assertLessEqual(max(per.values()),3);self.assertEqual(len(per),10)
  ok=self.make(people=['zoe'],minutes=1.5,secondsPerPhoto=2)
  self.assertEqual((ok['summary']['needed'],ok['summary']['used'],ok['summary']['verdict']),(41,41,'ok'))
  self.assertEqual(ok['summary']['seconds'],3+3+2+41*2)
  # Fewer than seven events: no cap.
  few=self.make(people=['leo'],minutes=0.5,secondsPerPhoto=2)
  self.assertEqual(few['summary']['verdict'],'few')
 def test_edits_preview_ticket_and_revision(self):
  self.login()
  h=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  url=f"{self.api}/{h['id']}"
  code,stale=self.request(url,{'revision':h['revision']-1,'minutes':1})
  self.assertEqual(code,409);self.assertEqual(stale['highlight']['revision'],h['revision'])
  # Settings change: nothing is rebuilt until asked.
  code,h2=self.request(url,{'revision':h['revision'],'minutes':1.5});self.assertEqual(code,200,h2)
  self.assertTrue(h2['rebuild']);self.assertEqual(self.photos(h2),self.photos(h))
  code,p=self.request(url+'/build',{'revision':h2['revision'],'preview':True});self.assertEqual(code,200,p)
  self.assertEqual(len(p['proposal']['items']),41);self.assertEqual(len(p['diff']['added'])-len(p['diff']['removed']),21)
  self.assertEqual(self.photos(self.request(url)[1]),self.photos(h))
  # A ticket from before another change is refused, not merged.
  first=h2['items'][0]['photo']
  code,pinned=self.request(url+'/items',{'revision':h2['revision'],'action':'pin','photo':first});self.assertEqual(code,200,pinned)
  self.assertEqual(self.request(url+'/build',{'revision':pinned['revision'],'ticket':p['ticket']})[0],409)
  code,p=self.request(url+'/build',{'revision':pinned['revision'],'preview':True})
  code,built=self.request(url+'/build',{'revision':pinned['revision'],'ticket':p['ticket']});self.assertEqual(code,200,built)
  self.assertEqual(len(built['items']),41);self.assertFalse(built['rebuild']);self.assertIn(first,self.photos(built))
  self.assertEqual(self.request(url+'/build',{'revision':built['revision'],'ticket':p['ticket']})[0],409)
  # Remove: the photo stays out of every rebuild until restored; the next best fills its place.
  gone=next(i['photo'] for i in built['items'] if i['photo']!=first)
  code,r=self.request(url+'/items',{'revision':built['revision'],'action':'remove','photo':gone});self.assertEqual(code,200,r)
  self.assertNotIn(gone,self.photos(r));self.assertEqual(len(r['items']),41);self.assertEqual(r['excluded'],[gone])
  code,r=self.request(url+'/build',{'revision':r['revision']});self.assertEqual(code,200,r)
  self.assertNotIn(gone,self.photos(r))
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'restore','photo':gone});self.assertEqual(r['excluded'],[])
  # Alternatives, replace, move, cover.
  target=r['items'][1]['photo']
  code,alt=self.request(f"{url}/alternatives?photo={target}&limit=3");self.assertEqual(code,200,alt)
  self.assertEqual(len(alt['alternatives']),3);self.assertTrue(set(a['photo'] for a in alt['alternatives']).isdisjoint(self.photos(r)))
  new=alt['alternatives'][0]['photo']
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'replace','photo':target,'with':new});self.assertEqual(code,200,r)
  self.assertIn(new,self.photos(r));self.assertIn(target,r['excluded'])
  self.assertEqual(self.request(url+'/items',{'revision':r['revision'],'action':'replace','photo':new,'with':'nope'})[0],400)
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'move','photo':new,'to':0});self.assertEqual(r['items'][0]['photo'],new)
  self.assertEqual(self.request(url+'/items',{'revision':r['revision'],'action':'move','photo':new,'to':99})[0],400)
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'cover','photo':new});self.assertEqual(r['cover'],new)
  # A draft has no video: approve it first (H5).
  self.assertEqual(self.request(url+'/render',{'revision':r['revision'],'quality':'1080p'})[0],400)
  self.assertEqual(self.request(url+'/video')[0],404)
  self.assertEqual(self.request(url+'/delete',{'revision':r['revision']-1})[0],409)
  self.assertEqual(self.request(url+'/delete',{'revision':r['revision']}),(200,{'ok':True}))
  self.assertEqual(self.request(url)[0],404)
 def test_family_sees_only_the_approved_version_without_hidden_photos(self):
  self.login()
  self.hide([],0)
  code,_=self.request('/api/admin/events/ny2016',{'hiddenPhotos':['ny2016-0'],'revision':0});self.assertEqual(code,200,_)
  h=self.make(occasion='newyear',minutes=60,secondsPerPhoto=2)
  self.assertNotIn('ny2016-0',self.photos(h))
  url=f"{self.api}/{h['id']}"
  self.assertEqual(self.request(f"/api/highlights/{h['id']}")[0],404)
  code,a=self.request(url+'/approve',{'revision':h['revision']});self.assertEqual(code,200,a)
  self.assertEqual(a['state'],'approved');self.assertFalse(a['pending'])
  code,fam=self.request('/api/highlights');self.assertEqual(code,200)
  self.assertEqual([(x['id'],x['title'],x['itemCount']) for x in fam['highlights']],[(h['id'],'New Year: Mia',29)])
  self.assertEqual(fam['highlights'][0]['timing'],{'title':3,'year':2,'end':3,'crossfade':0.8,'photo':2})
  # Pending edits stay with the administrator until approved again.
  code,e=self.request(url,{'revision':a['revision'],'title':'Our New Years'});self.assertTrue(e['pending'])
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['title'],'New Year: Mia')
  code,d=self.request(url+'/discard',{'revision':e['revision']});self.assertEqual((d['title'],d['pending']),('New Year: Mia',False))
  code,e=self.request(url,{'revision':d['revision'],'title':'Our New Years'})
  code,a=self.request(url+'/approve',{'revision':e['revision']})
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['title'],'Our New Years')
  # A photo hidden after approval leaves the family's show at once.
  code,one=self.request(f"/api/highlights/{h['id']}");self.assertEqual(code,200,one)
  self.assertIn('ny2017-1',{i['photo'] for i in one['items']})
  self.assertEqual(set(one['items'][0]),{'photo','full','thumb','date','year'})
  code,_=self.request('/api/admin/events/ny2017',{'hiddenPhotos':['ny2017-1'],'revision':0});self.assertEqual(code,200,_)
  one=self.request(f"/api/highlights/{h['id']}")[1]
  self.assertNotIn('ny2017-1',{i['photo'] for i in one['items']});self.assertEqual(one['itemCount'],28)
 def test_review_fixes(self):
  from hosting import highlights as H
  self.login()
  def write(h,route,**body):
   code,a=self.request(f"{self.api}/{h['id']}{route}",dict(body,revision=h['revision']));return code,a
  # Discard brings back the approved version whole, its left-out list too, so a rebuild loses nothing.
  h=self.make(people=['leo'],occasion='trips');code,h=write(h,'/approve');self.assertEqual(code,200,h)
  before=self.photos(h)
  code,e=write(h,'/items',action='remove',photo=h['items'][0]['photo']);self.assertEqual(len(e['excluded']),1)
  code,back=write(e,'/discard');self.assertEqual((self.photos(back),back['excluded']),(before,[]))
  code,p=write(back,'/build',preview=True);self.assertEqual(p['diff'],{'added':[],'removed':[]})
  # Changing who or when is on the photos needs a rebuild before approval; a title does not.
  code,s=write(back,'',people=['zoe'],occasion='');self.assertTrue(s['rebuild'])
  code,a=write(s,'/approve');self.assertEqual(code,400,a);self.assertIn('Choose the photos again',a['error'])
  code,s=write(s,'/build');self.assertFalse(s['rebuild'])
  code,s=write(s,'/approve');self.assertEqual(code,200,s)
  code,s=write(s,'',title='Zoe days');self.assertFalse(s['rebuild'])
  code,s=write(s,'/approve');self.assertEqual(code,200,s)
  code,s=write(s,'',secondsPerPhoto=20);self.assertTrue(s['rebuild'])
  # No approval when no photo of the highlight is visible.
  h=self.make(people=['leo'],occasion='events',events=['home'])
  self.assertEqual(self.request('/api/admin/events/home',{'hiddenPhotos':['home-1'],'revision':0})[0],200)
  self.assertEqual(write(h,'/approve')[0],400)
  # Remove keeps the order the administrator set; the next best photo takes the free place.
  z=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  first,last=z['items'][0]['photo'],z['items'][-1]['photo']
  code,z=write(z,'/items',action='move',photo=last,to=0)
  order=[i['photo'] for i in z['items']]
  code,z=write(z,'/items',action='remove',photo=first)
  after=[i['photo'] for i in z['items']]
  self.assertEqual(after[0],last);self.assertEqual(after[:1]+after[2:],order[:1]+order[2:]);self.assertNotIn(after[1],order)
  # The show never runs past its length because of year cards.
  y=self.make(minutes=0.5,secondsPerPhoto=5)
  self.assertLessEqual(y['summary']['seconds'],30);self.assertGreater(y['summary']['used'],0)
  exact=self.make(people=['zoe'],minutes=0.5,secondsPerPhoto=2)
  self.assertEqual((exact['summary']['used'],exact['summary']['seconds'],exact['summary']['verdict']),(11,30,'many'))
  # Birthdays two real days either side, across the turn of the year and on 29 February.
  for day,born,near in [('2020-12-29','2000-01-01',False),('2020-12-30','2000-01-01',True),('2021-01-02','2000-12-31',True),
                        ('2021-01-03','2000-12-31',False),('2020-03-02','2000-02-29',True),('2020-02-26','2000-02-29',False),
                        ('2021-03-02','2000-02-29',True),('2021-03-03','2000-02-29',False),('2021-02-26','2000-02-29',True),
                        ('1999-01-01','2000-01-01',False)]:
   self.assertEqual(H._near_birthday(day,born),near,(day,born))
  members=self.request('/api/admin/members')[1]['members']
  next(m for m in members if m['id']=='leo')['birthday']='2015-02-01'
  self.assertEqual(self.request('/api/admin/members',{'members':members})[0],200)
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='birthday')),{'nm-bd'})
  # A track deleted by the music page while the request was being read is refused inside the write.
  real=H.context
  def stale():
   ctx=real(self.server.admin);ctx['tracks']['gone']=30.0;return ctx
  with patch.object(H,'context',lambda admin:stale()):
   self.assertEqual(self.request(self.api,{'people':['mia'],'tracks':['gone']})[0],400)
   self.assertEqual(write(z,'',tracks=['gone'])[0],400)
  self.assertFalse([x['id'] for x in self.request(self.api)[1]['highlights'] if x['tracks']])
 def test_unpublish_pending_and_undo_preserve_two_distinct_versions(self):
  self.login()
  h=self.make(title='Early')
  url=f"{self.api}/{h['id']}";family='/api/highlights'
  def write(h,path,**args):
   code,out=self.request(url+path,dict(revision=h['revision'],**args))
   self.assertEqual(code,200,out)
   return out
  self.assertFalse(h['undo'])
  self.assertEqual(self.request(url+'/unpublish',{'revision':h['revision']})[0],400)
  approved=write(h,'/approve')
  before=self.request(family+'?watch=1')[1]
  self.assertNotIn('undo',before['highlights'][0])
  self.assertEqual(before['highlights'][0]['title'],'Early')
  pending=write(approved,'',title='Later')
  self.assertTrue(pending['pending'])
  self.assertEqual(self.request(family+'?watch=1')[1],before)
  self.assertEqual(self.request(url+'/unpublish',{'revision':approved['revision']})[0],409)
  private=write(pending,'/unpublish')
  self.assertEqual((private['state'],private['pending'],private['title'],private['approved']),('draft',False,'Later',None))
  self.assertEqual(private['undo'],'unpublish')
  self.assertEqual(self.request(family)[1],{'highlights':[]})
  self.assertEqual(self.request(family+'/'+h['id'])[0],404)
  self.assertNotEqual(self.request(family+'?after='+before['watch'])[1]['watch'],before['watch'])
  with opened(self.server.store.db) as db:
   self.assertEqual(db.execute('SELECT published FROM highlight WHERE id=?',(h['id'],)).fetchone()[0],None)
   self.assertEqual(db.execute("SELECT kind FROM admin_log WHERE action='highlight-unpublish'").fetchone()[0],h['id'])
  back=write(private,'/undo')
  self.assertTrue(back['pending']);self.assertEqual(back['title'],'Later')
  self.assertEqual(self.request(family)[1]['highlights'],before['highlights'])
  self.assertEqual(self.request(url+'/undo',{'revision':private['revision']})[0],409)
  code,error=self.request(url+'/undo',{'revision':back['revision']})
  self.assertEqual(code,400);self.assertIn('no change left',error['error'])
  after=write(back,'/approve')
  self.assertEqual(after['undo'],'reapprove')
  self.assertEqual(self.request(family)[1]['highlights'][0]['title'],'Later')
  back=write(after,'/undo')
  self.assertEqual(self.request(family)[1]['highlights'],before['highlights'])
  original=write(back,'/discard')
  self.assertEqual(original['title'],'Early')
  self.assertEqual(write(original,'/undo')['title'],'Later')
 def test_undo_approval_to_draft_and_no_snapshot_after_delete(self):
  self.login()
  h=self.make();url=f"{self.api}/{h['id']}"
  code,a=self.request(url+'/approve',{'revision':h['revision']});self.assertEqual(code,200,a)
  self.assertEqual(a['undo'],'approve')
  code,u=self.request(url+'/undo',{'revision':a['revision']});self.assertEqual(code,200,u)
  self.assertEqual((u['state'],u['pending'],u['items'],u['undo']),('draft',False,h['items'],''))
  self.assertFalse(self.request('/api/highlights')[1]['highlights'])
  code,a=self.request(url+'/approve',{'revision':u['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request(url+'/delete',{'revision':a['revision']})[0],200)
  with opened(self.server.store.db) as db:
   self.assertFalse(db.execute('SELECT 1 FROM highlight_undo WHERE highlight=?',(h['id'],)).fetchall())
 def test_one_step_undo_restores_exact_selection_and_never_rewinds_revision(self):
  self.login()
  h=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  url=f"{self.api}/{h['id']}"
  def write(h,path,**args):
   code,out=self.request(url+path,dict(revision=h['revision'],**args))
   self.assertEqual(code,200,out);return out
  def stable(row):return {k:v for k,v in row.items() if k not in ('revision','updated','undo','diff')}
  photo=h['items'][1]['photo']
  spare=self.request(url+'/alternatives?photo='+photo)[1]['alternatives'][0]['photo']
  for action,data in [('remove',{}),('cover',{}),('move',{'to':4}),('replace',{'with':spare}),('pin',{})]:
   with self.subTest(action=action):
    edit=write(h,'/items',photo=photo,action=action,**data)
    self.assertEqual(edit['undo'],action)
    self.assertIn(self.request(url+'/items',{'action':'move','photo':photo,'to':-1,'revision':edit['revision']})[0],(400,404))
    self.assertEqual(self.request(url)[1]['undo'],action)
    restored=write(edit,'/undo')
    self.assertGreater(restored['revision'],edit['revision'])
    self.assertEqual(stable(restored),stable(h));h=restored
  settings=write(h,'',minutes=1.5)
  ticket=write(settings,'/build',preview=True)['ticket']
  self.assertEqual(self.request(url)[1]['undo'],'settings')
  built=write(settings,'/build',ticket=ticket)
  self.assertEqual(built['undo'],'build')
  self.assertEqual(stable(write(built,'/undo')),stable(settings))
 def test_a_removed_track_cannot_return_through_undo(self):
  from hosting import highlights
  self.login()
  with opened(self.server.store.db) as db:
   highlights.migrate(db)
   db.execute('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',('t1','Tune','Band',60.,1000,'mp3',0))
  h=self.make(tracks=['t1']);url=f"{self.api}/{h['id']}"
  code,e=self.request(url,{'revision':h['revision'],'tracks':[]});self.assertEqual(code,200,e)
  with opened(self.server.store.db) as db:
   self.assertEqual(highlights.detach_music(db,'t1'),[])
   db.execute("DELETE FROM music_track WHERE id='t1'")
  self.assertFalse(self.request(url)[1]['undo'])
  self.assertEqual(self.request(url+'/undo',{'revision':e['revision']})[0],400)
 def test_music_detach_and_published_tracks(self):
  from hosting import highlights
  self.login()
  with opened(self.server.store.db) as db:
   highlights.migrate(db)
   db.executemany('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',[('t1','Song','Band',60.0,1000,'mp3',0),('t2','Tune','Band',90.0,2000,'m4a',0)])
  draft=self.make(tracks=['t1'],fitMusic=True,minutes=1)
  self.assertEqual(draft['summary']['musicSeconds'],60)
  shown=self.make(tracks=['t2'])
  code,a=self.request(f"{self.api}/{shown['id']}/approve",{'revision':shown['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['tracks'],[{'id':'t2','seconds':90.0}])
  with opened(self.server.store.db) as db:
   self.assertEqual(highlights.published_tracks(db,shown['id']),['t2'])
   self.assertIsNone(highlights.published_tracks(db,draft['id']))
   self.assertEqual(highlights.detach_music(db,'t2'),[shown['id']])
   self.assertEqual(highlights.detach_music(db,'t1'),[])
  d=self.request(f"{self.api}/{draft['id']}")[1]
  self.assertEqual((d['tracks'],d['fitMusic'],d['revision']),([],False,draft['revision']+1))
  self.assertEqual(self.request(f"{self.api}/{shown['id']}")[1]['tracks'],['t2'])

class HighlightVideoTests(AdminBase):
 """4.3 H5: an approved highlight exported as an MP4. ffmpeg is swapped for a fake that records each command and
 writes the output file; the real render test runs only where ffmpeg is installed."""
 api='/api/admin/highlights'
 def setUp(self):
  super().setUp()
  if HAVE_IMAGES:
   # A photo that carries a date, a camera and a GPS position in its EXIF: none of it may reach a frame or the video.
   from PIL import Image
   im=Image.new('RGB',(400,300),(30,120,200));exif=Image.Exif()
   exif[0x010F]='CameraMaker';exif[0x0132]='2019:12:31 22:00:00'
   exif[0x8825]={1:'N',2:(38.0,42.0,0.0),3:'W',4:(9.0,8.0,0.0)}
   im.save(self.root/'media/gps.jpg','JPEG',exif=exif.tobytes())
 def extra_events(self,photos):
  def ph(ident,date):return {'id':ident,'src':'/media/gps.jpg','preview':'/media/gps.jpg','thumb':'/media/gps.jpg','date':date,'people':['Mia']}
  return [{'id':'v1','title':'Night','place':'Hillview','start':'2018-12-31','end':'2018-12-31','photos':[ph(f'v1-{n}',f'2018-12-31T2{n}:00:00') for n in range(2)]},
          {'id':'v2','title':'Night','place':'Hillview','start':'2019-12-31','end':'2019-12-31','photos':[ph('v2-0','2019-12-31T21:00:00')]}]
 def fake(self,hold=None):
  """A stand-in for ffmpeg: records the command, checks that its input frames carry no metadata, writes the output."""
  from hosting import highlight_video
  self.commands=[];self.frames_clean=[]
  def run(cmd,seconds,job,tick):
   self.commands.append(cmd)
   if HAVE_IMAGES:
    from PIL import Image
    for i,a in enumerate(cmd):
     if a=='-i' and cmd[i+1].endswith('.jpg'):
      with Image.open(cmd[i+1]) as im:self.frames_clean.append((not im.getexif(),'exif' not in im.info,im.size))
   tick(0.5)
   if hold:
    hold['started'].set()
    while not hold['go'].wait(0.02):
     if job['stop'].is_set():raise highlight_video.Stopped
   if job['stop'].is_set():raise highlight_video.Stopped
   Path(cmd[-1]).write_bytes(b'MP4-'+cmd[-1].encode()[-20:])
   tick(1.0)
  r=highlight_video.Renderer(self.server.admin,run=run,ffmpeg='/fake/ffmpeg')
  self.server.admin.highlight_video=r
  return r
 def approved(self,**body):
  code,h=self.request(self.api,{'people':['mia'],'minutes':0.5,'secondsPerPhoto':2,**body});self.assertEqual(code,200,h)
  code,a=self.request(f"{self.api}/{h['id']}/approve",{'revision':h['revision']});self.assertEqual(code,200,a);return a
 def render(self,h,quality='1080p'):
  return self.request(f"{self.api}/{h['id']}/render",{'revision':h['revision'],'quality':quality})
 def wait(self,r):
  if r.thread:r.thread.join(20)
 def get(self,h):return self.request(f"{self.api}/{h['id']}")[1]
 def test_auth_validation_render_and_download(self):
  self.assertEqual(self.request(f'{self.api}/0123456789abcdef/render',{'revision':1,'quality':'1080p'})[0],401)
  self.assertEqual(self.request(f'{self.api}/0123456789abcdef/video')[0],401)
  self.login();r=self.fake()
  code,draft=self.request(self.api,{'people':['mia'],'minutes':0.5,'secondsPerPhoto':2});self.assertEqual(code,200,draft)
  self.assertEqual(self.render(draft)[0],400)  # not approved yet
  h=self.approved()
  for body in ({'revision':h['revision']},{'revision':h['revision'],'quality':'8k'},{'revision':h['revision'],'quality':'1080p','extra':1},
               {'revision':str(h['revision']),'quality':'1080p'}):
   self.assertEqual(self.request(f"{self.api}/{h['id']}/render",body)[0],400,body)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/render",{'revision':h['revision']-1,'quality':'1080p'})[0],409)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
  code,started=self.render(h);self.assertEqual(code,200,started)
  self.assertIn(started['render']['state'],('running','done'));self.assertNotIn('digest',started['render'])
  self.wait(r)
  done=self.get(h)['render']
  self.assertEqual((done['state'],done['quality'],done['progress']),('done','1080p',1),done)
  # The page names the stage: every one of the 7 frames was prepared before ffmpeg ran.
  self.assertEqual((done['stage'],done['step'],done['steps']),('finish',7,7),done)
  self.assertEqual(done['download'],f"/api/admin/highlights/{h['id']}/video");self.assertGreater(done['bytes'],0)
  code,body=self.request(f"{self.api}/{h['id']}/video",raw=True);self.assertEqual(code,200);self.assertTrue(body.startswith(b'MP4-'))
  # The family reads the same file while the approved version is shown.
  fam=self.request('/api/highlights')[1]['highlights'][0];self.assertEqual(fam['video'],f"/api/highlights/{h['id']}/video")
  self.assertEqual(self.request(fam['video'],raw=True)[0],200)
  files=list((self.root/'uploads/highlights').glob('*.mp4'))
  self.assertEqual([f.name for f in files],[f"{h['id']}-{h['revision']}-1080p.mp4"])
  self.assertEqual(list((self.root/'uploads/highlights').glob('.work-*')),[])
  if HAVE_IMAGES:
   self.assertTrue(self.frames_clean);self.assertTrue(all(a and b and s==(1920,1080) for a,b,s in self.frames_clean),self.frames_clean)
  # Three photos over two years: title, year, two photos, year, one photo, end.
  chunk=self.commands[0];self.assertEqual(chunk.count('-i'),7)
  self.assertIn('-map_metadata',self.commands[-1]);self.assertIn('+faststart',self.commands[-1]);self.assertIn('anullsrc=r=48000:cl=stereo',self.commands[-1])
  # A 4K video replaces the 1080p one.
  code,_=self.render(h,'4k');self.assertEqual(code,200,_);self.wait(r)
  self.assertEqual(self.get(h)['render']['quality'],'4k')
  self.assertEqual([f.name for f in (self.root/'uploads/highlights').glob('*.mp4')],[f"{h['id']}-{h['revision']}-4k.mp4"])
  if HAVE_IMAGES:self.assertEqual(self.frames_clean[-1][2],(3840,2160))
  # render/delete removes the file and the download.
  code,gone=self.request(f"{self.api}/{h['id']}/render/delete",{'revision':h['revision']});self.assertEqual(code,200,gone)
  self.assertEqual(gone['render']['state'],'none');self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
 def test_a_photo_that_cannot_be_read_is_left_out_not_the_whole_video(self):
  from hosting import highlight_video
  self.login();r=self.fake();h=self.approved()
  real=highlight_video.photo_frame;first=[]
  def broken(path,source,size,caption):
   if not first:first.append(source);raise OSError('cannot identify image file')
   return real(path,source,size,caption) if HAVE_IMAGES else Path(path).write_bytes(b'jpg')
  logs=io.StringIO()
  with patch.object(highlight_video,'photo_frame',broken),patch('sys.stderr',logs):
   self.assertEqual(self.render(h)[0],200);self.wait(r)
  done=self.get(h)['render'];self.assertEqual((done['state'],done['skipped']),('done',1),done)
  self.assertIn('left out',logs.getvalue())
  # Three photos become two: 7 inputs minus one in the first part.
  self.assertEqual(self.commands[0].count('-i'),6)
  # No photo readable: the video fails with a message the page can show, and no file is kept.
  with patch.object(highlight_video,'photo_frame',lambda *a:(_ for _ in ()).throw(OSError('bad'))),patch('sys.stderr',io.StringIO()):
   self.assertEqual(self.render(self.get(h),'4k')[0],200);self.wait(r)
  failed=self.get(h)['render'];self.assertEqual((failed['state'],failed['error']),('failed','None of the photos in this highlight could be read.'),failed)
 def test_one_render_at_a_time_and_stop_leaves_no_file(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  a=self.approved();b=self.approved(title='Second')
  self.assertEqual(self.render(a)[0],200);self.assertTrue(hold['started'].wait(10))
  # While ffmpeg runs the page sees that stage, with the photos' share of the bar already filled.
  running=self.get(a)['render'];self.assertEqual((running['state'],running['stage']),('running','video'),running)
  self.assertGreaterEqual(running['progress'],0.25);self.assertEqual(running['step'],running['steps'])
  code,busy=self.render(b);self.assertEqual((code,busy.get('busy')),(409,a['id']),busy)
  self.assertEqual(self.request(f"{self.api}/{a['id']}/render/stop",{'revision':a['revision']-1})[0],409)
  code,stopped=self.request(f"{self.api}/{a['id']}/render/stop",{'revision':a['revision']});self.assertEqual(code,200,stopped)
  self.assertEqual(self.get(a)['render']['state'],'none')
  self.assertEqual(list((self.root/'uploads/highlights').iterdir()),[])
  # The album is free again.
  hold['go'].set();self.assertEqual(self.render(b)[0],200);self.wait(r)
  self.assertEqual(self.get(b)['render']['state'],'done')
 def test_a_change_during_the_render_makes_it_stale(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.assertTrue(hold['started'].wait(10))
  code,e=self.request(f"{self.api}/{h['id']}",{'revision':h['revision'],'title':'Renamed'});self.assertEqual(code,200,e)
  hold['go'].set();self.wait(r)
  self.assertEqual(self.get(h)['render']['state'],'stale')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_a_photo_hidden_during_the_render_makes_it_stale(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.assertTrue(hold['started'].wait(10))
  code,_=self.request('/api/admin/events/v2',{'hiddenPhotos':['v2-0'],'revision':0});self.assertEqual(code,200,_)
  hold['go'].set();self.wait(r)
  after=self.get(h);self.assertEqual(after['revision'],h['revision'])
  self.assertEqual(after['render']['state'],'stale');self.assertNotIn('download',after['render'])
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_private_export_survives_unpublish_and_restart_but_never_a_photo_hide(self):
  from hosting import highlight_video
  self.login();r=self.fake();h=self.approved()
  url=f"{self.api}/{h['id']}";family=f"/api/highlights/{h['id']}/video"
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  code,d=self.request(url+'/unpublish',{'revision':h['revision']});self.assertEqual(code,200,d)
  self.assertEqual(d['render']['download'],url+'/video')
  self.assertEqual(self.request(family,raw=True)[0],404)
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  self.assertEqual(self.request(url+'/video',raw=True)[0],200)
  code,a=self.request(url+'/undo',{'revision':d['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request(family,raw=True)[0],200)
  code,d=self.request(url+'/unpublish',{'revision':a['revision']});self.assertEqual(code,200,d)
  self.assertEqual(self.request('/api/admin/events/v1',{'hiddenPhotos':['v1-1'],'revision':0})[0],200)
  self.assertEqual(self.request(url+'/video',raw=True)[0],404)
  code,a=self.request(url+'/undo',{'revision':d['revision']});self.assertEqual(code,200,a)
  self.assertNotIn('download',a['render'])
  self.assertEqual(self.request(family,raw=True)[0],404)
 def test_download_refused_after_a_hide_and_delete_removes_the_video(self):
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],200)
  code,_=self.request('/api/admin/events/v1',{'hiddenPhotos':['v1-1'],'revision':0});self.assertEqual(code,200,_)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],404)
  self.assertEqual(self.request(f"/api/highlights/{h['id']}/video",raw=True)[0],404)
  self.assertEqual(self.get(h)['render']['state'],'stale');self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  # Deleting the highlight removes the file.
  self.assertTrue(list((self.root/'uploads/highlights').glob('*.mp4')))
  self.assertEqual(self.request(f"{self.api}/{h['id']}/delete",{'revision':h['revision']}),(200,{'ok':True}))
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_an_edit_after_the_video_withdraws_it_and_a_restart_removes_the_file(self):
  from hosting import highlight_video
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  code,e=self.request(f"{self.api}/{h['id']}",{'revision':h['revision'],'title':'Renamed'});self.assertEqual(code,200,e)
  self.assertEqual(e['render']['state'],'stale');self.assertNotIn('download',e['render'])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],404)
  # The family still sees the approved version, but its video no longer matches the highlight.
  self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  self.assertEqual(len(list((self.root/'uploads/highlights').glob('*.mp4'))),1)
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_the_video_belongs_to_the_photos_in_its_plan(self):
  # A photo hidden right after the plan is made: the video is labelled with the plan's photos, so it ends stale.
  from hosting import highlight_video,highlights
  self.login();r=self.fake()
  h=self.approved()
  made=[];real_plan=highlight_video.plan;real_index=highlights.visible_index
  def plan(*a):
   out=real_plan(*a);made.append(1);return out
  def index(admin,db):
   out=real_index(admin,db)
   return {k:v for k,v in out.items() if k!='v2-0'} if made else out
  with patch.object(highlight_video,'plan',plan),patch.object(highlights,'visible_index',index):
   self.assertEqual(self.render(h)[0],200);self.wait(r)
   self.assertEqual(self.get(h)['render']['state'],'stale')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_one_year_card_per_distinct_year_even_after_a_move(self):
  from hosting import highlight_video
  self.assertEqual(highlight_video.year_cards(['2018','2019','2018','unknown','2019','unknown']),[0,1,3])
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual([i['year'] for i in h['items']],['2018','2018','2019'])
  url=f"{self.api}/{h['id']}"
  code,m=self.request(url+'/items',{'revision':h['revision'],'action':'move','photo':'v2-0','to':1});self.assertEqual(code,200,m)
  code,a=self.request(url+'/approve',{'revision':m['revision']});self.assertEqual(code,200,a)
  self.assertEqual([i['year'] for i in a['items']],['2018','2019','2018'])
  self.assertEqual(self.render(a)[0],200);self.wait(r)
  # Title, 2018, photo, 2019, photo, photo, end: no second 2018 card. 3+2+2+2+2+2+3 seconds, crossfades inside.
  chunk=self.commands[0];self.assertEqual(chunk.count('-i'),7)
  lengths=[float(c) for i,c in enumerate(chunk) if chunk[i-1]=='-t']
  self.assertAlmostEqual(sum(lengths)-0.8*6,16,places=3)
 def test_a_missing_file_offers_no_download(self):
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  for f in (self.root/'uploads/highlights').glob('*.mp4'):f.unlink()
  after=self.get(h)['render'];self.assertEqual(after['state'],'none');self.assertNotIn('download',after)
  self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
 @unittest.skipUnless(HAVE_IMAGES,'needs Pillow')
 def test_long_titles_stay_inside_the_frame(self):
  from PIL import Image,ImageDraw
  from hosting import highlight_video
  title=' '.join(['Grandmother']*10)[:120]
  for quality in ('1080p','4k'):
   size=highlight_video.SIZES[quality];path=str(self.root/f'card-{quality}.jpg')
   highlight_video.card(path,size,[(title,0.07),('2015 – 2020',0.035)])
   with Image.open(path) as im:
    g=im.convert('L');w,h=size;edge=int(w*0.04)
    self.assertLess(g.crop((0,0,edge,h)).getextrema()[1],60,quality);self.assertLess(g.crop((w-edge,0,w,h)).getextrema()[1],60,quality)
    self.assertGreater(g.getextrema()[1],200)
  d=ImageDraw.Draw(Image.new('RGB',(10,10)))
  for text in ('x'*120,title):
   f,lines=highlight_video.wrap(d,text,75,1689);self.assertLessEqual(len(lines),3)
   self.assertTrue(all(d.textlength(l,font=f)<=1689 for l in lines))
 def test_run_ffmpeg_closes_its_pipe_and_reports_progress(self):
  import gc,sys,warnings
  from hosting import highlight_video
  work=self.root/'w';work.mkdir()
  ticks=[];job=dict(work=str(work),stop=threading.Event(),proc=None)
  cmd=[sys.executable,'-c','print("out_time_us=500000");print("progress=end")','out.mp4']
  gc.collect()  # leftovers of earlier tests are collected before warnings are recorded
  with warnings.catch_warnings(record=True) as caught:
   warnings.simplefilter('always',ResourceWarning)
   highlight_video.run_ffmpeg(cmd,1,job,ticks.append)
   with self.assertRaises(RuntimeError):highlight_video.run_ffmpeg([sys.executable,'-c','import sys;sys.exit(3)','out.mp4'],1,job,ticks.append)
   gc.collect()
  self.assertEqual(ticks,[0.5]);self.assertIsNone(job['proc'])
  # Only this test's pipes and files count: a database another test left to the collector is not about ffmpeg.
  self.assertEqual([str(w.message) for w in caught if issubclass(w.category,ResourceWarning) and 'database' not in str(w.message)],[])
 def test_restart_marks_a_running_render_failed(self):
  from hosting import highlight_video
  self.login();r=self.fake()
  h=self.approved()
  root=self.root/'uploads/highlights';(root/f".work-{h['id']}").mkdir(parents=True);(root/f"{h['id']}-9-1080p.part.mp4").write_bytes(b'x')
  (root/'0000000000000000-1-1080p.mp4').write_bytes(b'orphan')
  with opened(self.server.store.db) as db:
   db.execute('UPDATE highlight SET render=? WHERE id=?',(json.dumps({'state':'running','quality':'1080p','progress':0.4,'bytes':0,'revision':h['revision']}),h['id']))
  # Seen before the renderer starts again: nothing is making it, so it has failed.
  self.assertEqual(self.get(h)['render']['state'],'failed')
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  with opened(self.server.store.db) as db:
   stored=json.loads(db.execute('SELECT render FROM highlight WHERE id=?',(h['id'],)).fetchone()[0])
  self.assertEqual(stored['state'],'failed');self.assertEqual(list(root.iterdir()),[])
 def test_missing_ffmpeg_is_explained(self):
  from hosting import highlight_video
  self.login()
  self.server.admin.highlight_video=highlight_video.Renderer(self.server.admin)
  h=self.approved()
  with patch.object(highlight_video,'ffmpeg_path',return_value=None):
   code,e=self.render(h)
  self.assertEqual(code,503);self.assertIn('ffmpeg',e['error'])
 def test_commands_for_sizes_and_music_ends(self):
  from hosting import highlight_video as v
  frames=[{'path':'/w/a.jpg','zoom':True},{'path':'/w/b.jpg','zoom':False}]
  for quality,size in (('1080p','1920x1080'),('4k','3840x2160')):
   cmd=v.chunk_command('ffmpeg',frames,[3,2],[3.8,2],v.SIZES[quality],'/w/p.mp4')
   graph=cmd[cmd.index('-filter_complex')+1]
   self.assertIn(f's={size}',graph);self.assertIn(f"scale=w={size.replace('x',':h=')}:in_range=full:out_range=tv",graph)
   self.assertEqual(cmd[cmd.index('-color_range')+1],'tv');self.assertEqual(cmd[cmd.index('-colorspace')+1],'bt709')
   self.assertIn('xfade=transition=fade:duration=0.8:offset=3.000',graph)
   self.assertEqual(cmd[cmd.index('-t')+1],'3.800')
  p=dict(seconds=20,musicSeconds=12,musicEnd='loop')
  loop=v.final_command('ffmpeg',['/w/p.mp4'],[20],[20],'/w/m.m4a',p,'/w/out.mp4')
  self.assertIn('-stream_loop',loop);graph=loop[loop.index('-filter_complex')+1]
  self.assertIn('atrim=0:20.000',graph);self.assertIn('afade=t=out:st=18.000:d=2',graph)
  once=v.final_command('ffmpeg',['/w/p.mp4'],[20],[20],'/w/m.m4a',dict(p,musicEnd='once'),'/w/out.mp4')
  self.assertNotIn('-stream_loop',once);self.assertIn('afade=t=out:st=10.000:d=2',once[once.index('-filter_complex')+1])
  for cmd in (loop,once):
   for flag in ('-map_metadata','-map_chapters','+faststart','libx264','yuv420p','aac','-color_range','bt709'):self.assertIn(flag,cmd)
   self.assertEqual(cmd[cmd.index('-map_metadata')+1],'-1')
  two=v.final_command('ffmpeg',['/w/a.mp4','/w/b.mp4'],[10,10],[10.8,10],None,dict(p,seconds=20),'/w/out.mp4')
  self.assertIn('[p0][p1]xfade=transition=fade:duration=0.8:offset=10.000[v]',two[two.index('-filter_complex')+1])
  self.assertEqual(v.age_text(1,'uk',{'{n} year old':'{n} рік'}),'1 рік');self.assertEqual(v.age_text(3,'en',{}),'3 years old')
 def test_real_render_of_a_long_show_joins_its_parts(self):
  # Past CHUNK slides the video is made in parts and joined with the crossfade. Real ffmpeg, made-up cards, with music.
  from hosting import highlight_video as v
  if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and HAVE_IMAGES):
   if os.environ.get('OURDAYS_REQUIRE_FFMPEG')=='1':self.fail('OURDAYS_REQUIRE_FFMPEG is set but ffmpeg, ffprobe or Pillow is missing')
   self.skipTest('needs ffmpeg, ffprobe and Pillow')
  r=v.Renderer(self.server.admin);r._current=lambda job:(job['revision'],job['digest'])
  count=2*v.CHUNK+5;segments=[dict(kind='card',seconds=1,lines=[(f'Slide {n}',0.1)]) for n in range(count)]
  music=self.root/'tone.m4a'
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=440:duration=20','-c:a','aac',str(music)],check=True)
  p=dict(size=(640,360),quality='1080p',segments=segments,photos=[],seconds=count,tracks=[str(music)],musicSeconds=20,musicEnd='loop')
  ident='0123456789abcdef';work=v.video_root(self.server.admin)/f'.work-{ident}';work.mkdir(parents=True)
  job=dict(id=ident,revision=1,quality='1080p',digest='x',stop=threading.Event(),proc=None,work=str(work),progress=0.0,saved=0.0,
           render=dict(state='running',quality='1080p',progress=0,stage='photos',step=0,steps=count))
  stages=[];job['tick']=lambda share,stage=None,step=None:stages.append(stage) if stage and (not stages or stages[-1]!=stage) else None
  logs=io.StringIO()
  with patch('sys.stderr',logs):r._work(job,p,shutil.which('ffmpeg'))
  self.assertEqual(stages,['photos','video','music','finish'],logs.getvalue())
  path=v.video_path(self.server.admin,ident,1,'1080p');self.assertTrue(path.is_file(),logs.getvalue()[-3000:])
  info=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,check=True).stdout)
  self.assertAlmostEqual(float(info['format']['duration']),count,delta=0.4)
  self.assertEqual(sorted(s['codec_type'] for s in info['streams']),['audio','video'])
 def test_real_render_has_the_size_codecs_and_no_metadata(self):
  from hosting import highlight_video
  if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and HAVE_IMAGES):
   # CI installs ffmpeg on one job and sets this flag there, so a missing ffmpeg cannot hide a regression.
   if os.environ.get('OURDAYS_REQUIRE_FFMPEG')=='1':self.fail('OURDAYS_REQUIRE_FFMPEG is set but ffmpeg, ffprobe or Pillow is missing')
   self.skipTest('needs ffmpeg, ffprobe and Pillow')
  self.login()
  r=self.server.admin.highlight_video=highlight_video.Renderer(self.server.admin)
  h=self.approved(yearCards=False,zoom=False)
  code,_=self.render(h);self.assertEqual(code,200,_);r.thread.join(300)
  out=self.get(h)['render'];self.assertEqual(out['state'],'done',out)
  path=next((self.root/'uploads/highlights').glob('*.mp4'))
  info=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,check=True).stdout)
  video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
  self.assertEqual((video['codec_name'],video['width'],video['height'],video['pix_fmt']),('h264',1920,1080,'yuv420p'))
  self.assertEqual((video.get('color_range'),video.get('color_space')),('tv','bt709'))
  self.assertEqual(audio['codec_name'],'aac')
  # Title 3 s, three photos of 2 s, end 3 s.
  self.assertAlmostEqual(float(info['format']['duration']),12,delta=0.3)
  tags={k.lower() for s in [info['format'],video,audio] for k in s.get('tags',{})}
  self.assertFalse(tags & {'location','location-eng','com.apple.quicktime.location.iso6709','creation_time','date','make','model'},tags)
  self.assertNotIn(b'+38.',path.read_bytes());self.assertNotIn(b'CameraMaker',path.read_bytes())

if __name__=='__main__':unittest.main()
