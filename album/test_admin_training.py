"""Admin training rounds and audit tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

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
   with patch.object(document_rounds.scores,'stamps',return_value=('new-source','old-source')):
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
  from hosting import privacy_rounds,private_answers,processing,screening,training_journal as journal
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
   with patch.object(private_answers,'judge_again',return_value=lambda db:None):  # this album has no uploads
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

if __name__=='__main__':unittest.main()
