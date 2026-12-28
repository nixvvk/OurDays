"""Admin privacy review, uploads, and hidden/stack follow tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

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
 def test_answers_with_the_newer_scores_are_understood(self):
  from hosting import privacy_scan,screening
  # What a present reader sends beyond the nine scores. Such an answer once counted as a failure, so the check gave up.
  calm=dict.fromkeys(screening.FIELDS,0.)
  scene,skin=dict(outdoor=.9,scene_v3=0.),dict(bare=0.,bare_small=0.)
  self.login()
  marked={'a.jpg':dict(calm,**scene,**skin,FEMALE_GENITALIA_EXPOSED=.95),'b.jpg':dict(calm,**scene),'c.jpg':dict(calm,**scene,**skin)}
  with self.reader(lambda path:marked[path.name]):
   self.assertEqual(self.request(self.route,dict(self.start,threshold=.9))[0],200)
   state=self.wait()
  self.assertEqual((state['state'],state['checked'],state['hidden'],state['errors']),('done',3,1,0))
  self.assertEqual(self.visible(),{'photo-b','photo-c'})
  for bad in (dict(calm,outdoor=.9),dict(calm,**skin),dict(calm,**scene,other=0.),dict(calm,**scene,bare=2,bare_small=0.)):
   with self.assertRaises(ValueError):privacy_scan.classify(bad,.9)
 def test_the_chosen_threshold_counts_with_the_newer_scores_too(self):
  from hosting import privacy_scan,screening
  base=dict(dict.fromkeys(screening.FIELDS,0.),outdoor=.9,scene_v3=0.,bare=0.,bare_small=0.)
  says=lambda limit,**scores:privacy_scan.classify(dict(base,**scores),limit)
  for zone in (*screening.ZONES,*dict(screening.DIRECT_EXTRA)):
   for skin in (0.,.9):
    self.assertTrue(says(.9,bare=skin,**{zone:.9}),zone);self.assertFalse(says(.9,bare=skin,**{zone:.89}),zone)
  for zone,(alone,bare) in screening.SECOND.items():    # a weak sign needs a second one, as in an import
   self.assertFalse(says(.25,bare=bare-.01,**{zone:alone-.01}),zone);self.assertTrue(says(.25,bare=bare,**{zone:.25}),zone)
   self.assertTrue(says(.25,**{zone:alone}),zone)
  self.assertTrue(says(.25,bare_small=.7));self.assertFalse(says(.9,bare_small=.89));self.assertTrue(says(.9,bare_small=.9))
  inside=dict(context=.5,outdoor=.1)    # the limit of the scene stays the family's own
  self.assertTrue(says(.9,bare=.15,**inside));self.assertFalse(says(.9,bare=.14,**inside));self.assertFalse(says(.9,bare=.9,context=.5))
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
  begun,release,read,working=(threading.Event() for _ in range(4))
  entered=[];patience=60  # Only a hung album waits this long.
  yielded=threading.Event()
  process=store.process_one
  def observe_admission():
   result=process()
   if begun.is_set() and not result:
    # Look here, in the worker itself: a moment later it may claim the photo again and wait for the slot once more.
    with closing(self.server.store.connect()) as db:
     if db.execute("SELECT 1 FROM upload_files WHERE status='queued'").fetchone():yielded.set()
   return result
  store.process_one=observe_admission
  def compute(part):
   entered.append(('worker',store.model_slot.locked()))
   working.set();begun.set()
   try:
    if not release.wait(patience*3):raise TimeoutError
   finally:working.clear()
   return lambda db:None
  def admit(path):
   entered.append(('admission',working.is_set()))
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
   self.assertTrue(begun.wait(patience))
   batch=store.create({'title':'','place':'','target':'event','kind':'day'})['id']
   content=photo(19)
   store.receive(batch,'second','other.jpg',io.BytesIO(content),len(content))
   with closing(self.server.store.connect()) as db:
    db.execute('BEGIN IMMEDIATE')
    db.rollback()
   self.assertTrue(yielded.wait(patience))
   self.assertFalse(read.is_set())
  finally:release.set()
  self.assertTrue(read.wait(patience))
  self.assertEqual(entered,[('worker',True),('admission',False)])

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
 new_event=new_event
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

if __name__=='__main__':unittest.main()
