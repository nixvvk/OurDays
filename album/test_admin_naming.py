"""Face audit, personal automatic naming, and recurring face tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event
import types, test_admin_people
PeopleReviewTests = types.SimpleNamespace(index=test_admin_people.PeopleReviewTests.index)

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

if __name__=='__main__':unittest.main()
