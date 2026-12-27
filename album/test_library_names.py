"""Automatic names from the exam: the permission, and the photos in Sort imports that it may place."""
import json,sqlite3,time,unittest
from unittest.mock import patch
from hosting import face_audit as audit,library_names as names,people_input,people_live
from hosting.shared_edits import opened
from test_admin_base import AdminBase,HAVE_IMAGES
import test_admin_inbox

RULE=names.RULE
def exam(checked=200,passed=True,proven=False):return dict(checked=checked,wrong=0,passed=passed,proven=proven,why='passed' if passed else 'shared')

class PermissionTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close);audit.migrate(self.db)
 def record(self,**k):names.record(self.db,'m',{'m':'blind'},exam(**k))
 def row(self):
  r=names.row(self.db,'m');return r and tuple(r.values())
 def blind(self,state,enabled,rule='blind'):self.db.execute('INSERT INTO person_audit VALUES(?,?,0,1000,238,?,?)',('m',rule,state,enabled))
 def test_pass_allows_and_too_few_leaves_no_trace(self):
  self.record(checked=90,passed=False);self.assertIsNone(self.row())
  self.record();self.assertEqual(self.row(),(200,1,'passed',1));self.assertEqual(names.allowed(self.db),{'m'})
 def test_who_failed_the_first_exam_passes_the_shared_one_with_the_same_photos(self):
  self.db.execute("INSERT INTO person_audit VALUES('m',?,1,200,0,'insufficient',0)",(RULE,))
  self.record(passed=False,proven=True);self.assertEqual(self.row(),(200,0,'insufficient',0))
  self.record(checked=40);self.assertEqual(self.row(),(40,1,'passed',1));self.assertEqual(names.allowed(self.db),{'m'})
 def test_who_passed_stays_passed_with_enough_evidence_of_their_own(self):
  # Another person of the family fails the shared exam for everybody. It gives nobody a new permission.
  self.record(passed=False,proven=True);self.assertIsNone(self.row())
  self.record();self.record(passed=False,proven=True);self.assertEqual(names.allowed(self.db),{'m'})
  names.stop(self.db,'m','paused');self.record(passed=False,proven=True);self.assertEqual(self.row(),(200,1,'paused',0))
  audit.toggle(self.db,'m','blind',True);self.record(passed=False);self.assertEqual(names.allowed(self.db),set())
  self.record(passed=False,proven=True);self.assertEqual(names.allowed(self.db),set())
 def test_failing_later_ends_new_names_and_keeps_the_given_ones(self):
  # At once, also with nearly the same photos, and with fewer after names were corrected.
  for checked in (201,190,90):
   self.db.execute('DELETE FROM person_audit');self.record();self.record(checked=checked,passed=False)
   self.assertEqual(self.row(),(checked,0,'passed',1));self.assertEqual(names.allowed(self.db),set())
   self.record(checked=checked);self.assertEqual(names.allowed(self.db),{'m'})
 def test_wrong_name_pauses_until_the_administrator_turns_it_on(self):
  self.record();names.give(self.db,'p',[(1,'m'),(2,'n')]);audit.remove(self.db,'m',1)
  self.assertEqual(self.row(),(200,1,'paused',0))
  self.assertEqual(self.db.execute('SELECT face,photo,member FROM person_rejected').fetchall(),[(1,'p','m')])
  self.record(checked=900);self.assertEqual(self.row(),(900,1,'paused',0))
  audit.toggle(self.db,'m','blind',True);self.assertEqual(names.allowed(self.db),{'m'})
 def test_wrong_name_before_the_first_pass_also_pauses(self):
  self.db.execute("INSERT INTO person_system VALUES(1,'p','m','blind',1,0)")
  self.record(passed=False);audit.remove(self.db,'m',1);self.record(checked=300)
  self.assertEqual(self.row(),(300,1,'paused',0))
 def test_a_wrong_answer_in_a_running_blind_check_pauses_too(self):
  self.record();pool={i:'p'+str(i) for i in range(1,1001)}
  audit.start(self.db,'m','blind',pool);page=audit.page(self.db,'m','blind')
  names.give(self.db,page[0][1],[(page[0][0],'m')])
  audit.check(self.db,'m','blind',[(i,'no' if not n else 'yes') for n,(i,_) in enumerate(page)])
  self.assertEqual(self.row()[2:],('paused',0));self.assertEqual(audit.status(self.db,'m','blind')['state'],'running')
 def test_a_wrong_answer_about_a_face_without_a_name_pauses_too(self):
  self.record();audit.start(self.db,'m','blind',{i:'p'+str(i) for i in range(1,1001)})
  while audit.status(self.db,'m','blind')['state']=='running':audit.check(self.db,'m','blind',[(i,'no') for i,_ in audit.page(self.db,'m','blind')])
  self.assertEqual(audit.status(self.db,'m','blind')['state'],'insufficient')
  self.assertEqual(self.row()[2:],('paused',0));self.assertEqual(names.allowed(self.db),set())
 def test_a_wrong_answer_from_before_the_exam_counts_and_off_stays_off(self):
  self.blind('insufficient',0);self.db.execute("INSERT INTO person_sample VALUES('m','blind',1,'p',0,'no')")
  self.record();self.assertEqual(self.row()[2],'paused')
  names.stop(self.db,'m','off');names.stop(self.db,'m','paused');self.assertEqual(self.row()[2],'off')
 def test_switch_covers_both_permissions(self):
  self.record();self.blind('passed',1)
  audit.toggle(self.db,'m','blind',False)
  self.assertEqual(self.db.execute('SELECT sum(enabled) FROM person_audit').fetchone(),(0,));self.assertEqual(self.row()[2],'off')
  self.record(checked=900);self.assertEqual(self.row(),(900,1,'off',0))
  audit.toggle(self.db,'m','blind',True);self.assertEqual(names.allowed(self.db),{'m'})
  self.assertFalse(audit.enabled(self.db,'m','blind'))  # this blind check was never answered
 def test_off_before_the_first_exam_stays_off(self):
  audit.toggle(self.db,'m','blind',False);self.record();self.assertEqual(self.row(),(200,1,'off',0))
 def test_turning_on_needs_a_check_or_an_exam(self):
  with self.assertRaises(FileExistsError):audit.toggle(self.db,'m','blind',True)
  self.record(passed=False)
  with self.assertRaises(FileExistsError):audit.toggle(self.db,'m','blind',True)
 def test_earlier_decisions_about_the_blind_check_count(self):
  for state,enabled,rule,expected in (('paused',0,'blind','paused'),('paused',0,'older','paused'),('passed',0,'blind','off'),
    ('passed',1,'blind','passed'),('passed',0,'older','off'),('paused',0,'previous:1:blind','passed'),('running',0,'blind','passed')):
   self.db.execute('DELETE FROM person_audit');self.blind(state,enabled,rule);self.record();self.assertEqual(self.row()[2],expected,(state,rule))
 def test_a_new_index_ends_the_blind_permission_only(self):
  from hosting import auto_name
  self.record();self.blind('passed',1,'older')
  with patch.object(auto_name,'log'):auto_name.checkpoint(self.db,lambda db:None,{},{},{'m':exam()})
  self.assertEqual(self.db.execute('SELECT rule,enabled FROM person_audit ORDER BY rule').fetchall(),[(RULE,1),('older',0)])

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class WaitingPhotoTests(AdminBase):
 uploads=True
 def setUp(self):
  super().setUp();store=self.server.uploads   # the document reader is not on every computer
  store.ocr_function=lambda path:{'suspected':False,'reason':''};store.available=True
 pending_import=test_admin_inbox.HeldInboxTests.pending_import
 recognition_fixture=test_admin_inbox.HeldInboxTests.recognition_fixture
 def waiting(self,undated=False,born='1980-01-01',exams=None,sure='ben',started=True,**rule):
  """One waiting photo of 1 June 2018 on which the index is sure of Ben."""
  from hosting import auto_name,people_generation as gen,people_input
  self.live,self.key,_,_,source,self.result,_=self.recognition_fixture(undated=undated,**rule)
  self.admin=self.server.admin
  with opened(self.admin.store.db) as db:
   if born:db.execute("INSERT OR REPLACE INTO person_birthday VALUES('ben',?)",(born,))
   if started:db.execute("INSERT INTO settings VALUES('people.announced','[]','')")
   db.commit()
  self.result['people']={m:dict(exam=e) for m,e in (exams or {'ben':exam()}).items()}
  self.result['cards']=[];self.result['faces'][0]['sure']=sure
  self.install()
 def install(self):
  from hosting import auto_name,people_generation as gen,people_input
  source=people_input.snapshot(self.admin,include_pending=True)
  self.generation=gen.prepare(self.admin.store.db,self.live.reader.path,source,self.result,self.revision())
  with opened(self.admin.store.db) as db:
   auto_name.prepare(self.admin.store,self.generation)(db)
   # This fixture installs the completed comparison in place of the photo worker.
   db.execute("UPDATE processing_job SET state='done',cursor=total WHERE module='faces' AND state='queued' AND kind='index-new'")
   db.commit()
  gen.activate(self.admin.people)
 def revision(self):
  with opened(self.admin.store.db) as db:return db.execute('SELECT revision FROM people_generation').fetchone()[0]
 def add_face(self,member=None):
  with opened(self.generation.path) as index:
   cur=index.execute('SELECT * FROM face');row=dict(zip([d[0] for d in cur.description],cur.fetchone()))
   row['id']=index.execute('SELECT max(id)+1 FROM face').fetchone()[0]
   index.execute(f"INSERT INTO face({','.join(row)}) VALUES({','.join('?'*len(row))})",list(row.values()))
   index.execute('UPDATE image SET detections=detections+1 WHERE photo=?',(row['photo'],))
   if member:index.execute('INSERT INTO sure VALUES(?,?)',(row['id'],member))
   index.commit()
  return row['id']
 def place(self,sql=None,*args):
  with opened(self.admin.store.db) as db:
   if sql:db.execute(sql,args)
   db.execute('UPDATE people_generation SET revision=?,ready=?',(self.generation.revision,self.generation.revision));db.commit()
   self.live.checked_imports=None
   return self.live.place_imports(db,self.generation.revision,self.generation.token)
 def system(self):
  with opened(self.admin.store.db) as db:return sorted(tuple(r) for r in db.execute('SELECT photo,member,rule FROM person_system'))
 def shown(self):
  store=self.admin.store
  return {n for e in store.confirmed_names(store.events()) for p in e['photos'] if p['id']==self.key for n in p.get('people',[])}
 def test_a_sure_photo_is_placed_named_and_survives_a_new_index(self):
  self.waiting()
  self.assertTrue(self.place());self.assertIn(self.key,self.admin.album_index())
  self.assertEqual(self.system(),[(self.key,'ben',RULE)]);self.assertEqual(len(self.shown()),1)
  # A new index has a new key for the blind check. This name does not depend on it, and a placed photo gets no further ones.
  self.result['people']['ben']['agreement']=dict(score=.9,margin=.2);self.install()
  self.assertEqual(len(self.shown()),1);self.assertEqual(self.system(),[(self.key,'ben',RULE)])
  with opened(self.generation.path) as index:self.assertIsNone(index.execute('SELECT 1 FROM sure').fetchone())
  self.assertFalse(self.place())
  person=next(p for p in self.request('/api/admin/people/auto-name')[1]['people'] if p['member']=='ben')
  self.assertEqual((person['enabled'],person['paused'],person['canTurnOn'],person['total'],person['library']['state']),(True,False,True,1,'passed'))
 def test_not_this_person_takes_the_name_back_pauses_and_can_be_undone(self):
  self.waiting();self.assertTrue(self.place());self.install()
  with opened(self.admin.store.db) as db:face=db.execute('SELECT face FROM person_system').fetchone()[0]
  from hosting import recognition_results as results
  def current():
   with opened(self.admin.store.db) as db:return results.revision(db)
  done=results.not_this(self.admin,'ben',dict(photo=self.key,face=str(face),view='found',revision=current()),'2026-01-01')
  self.assertTrue(done['paused']);self.assertEqual((self.system(),self.shown()),([],set()))
  with opened(self.admin.store.db) as db:self.assertEqual(names.allowed(db),set())
  # The photo came in because of this name, so it waits again (test_own_adds). Undo gives the permission back, not the place.
  results.undo(self.admin,dict(batch=done['batch']),'2026-01-01')
  self.assertEqual((self.system(),self.shown()),([],set()))
  with opened(self.admin.store.db) as db:self.assertEqual(names.allowed(db),{'ben'})
 def test_a_face_without_a_name_does_not_hold_the_photo(self):
  self.waiting(exams={'ben':exam(),'anna':exam(passed=False)});face=self.add_face()
  with opened(self.generation.path) as index:index.execute("INSERT INTO sure VALUES(?,'anna')",(face,));index.commit()
  self.assertTrue(self.place());self.assertIn(self.key,self.admin.album_index())
  self.assertEqual(self.system(),[(self.key,'ben',RULE)])  # Anna has not passed, so her face stays without a name
 def test_two_people_who_passed_get_both_names(self):
  self.waiting(exams={'ben':exam(),'anna':exam()});self.add_face('anna');self.add_face()
  self.assertTrue(self.place("INSERT OR REPLACE INTO person_birthday VALUES('anna','1981-01-01')"))
  self.assertEqual(self.system(),[(self.key,'anna',RULE),(self.key,'ben',RULE)])
 def test_only_faces_without_a_sure_name_wait(self):
  self.waiting(sure=None);self.add_face();self.assertFalse(self.place());self.assertNotIn(self.key,self.admin.album_index())
 def test_a_name_from_before_the_birth_holds_the_photo(self):
  self.waiting(exams={'ben':exam(),'anna':exam()});self.add_face('anna')
  self.assertFalse(self.place("INSERT OR REPLACE INTO person_birthday VALUES('anna','2019-01-01')"));self.assertEqual(self.system(),[])
 def test_a_face_that_cannot_be_compared_does_not_hold_the_photo(self):
  self.waiting()
  with opened(self.live.reader.path) as db:
   raw=json.loads(db.execute('SELECT faces FROM readings WHERE photo=?',(self.key,)).fetchone()[0])
   raw.append(dict(raw[0],x=.2,usable=False,strong=False));db.execute('UPDATE readings SET faces=? WHERE photo=?',(json.dumps(raw),self.key));db.commit()
  self.result['faces'].append(dict(photo=self.key,index=1,usable=False,saved=None));self.install()
  self.assertTrue(self.place());self.assertEqual(self.system(),[(self.key,'ben',RULE)])
 def test_the_same_person_twice_waits(self):
  self.waiting();self.add_face('ben');self.assertFalse(self.place());self.assertEqual(self.system(),[])
 def test_two_family_members_when_the_sender_asked_for_them(self):
  self.waiting(minimumMembers=2,exams={'ben':exam(),'anna':exam()});self.assertFalse(self.place())
  self.add_face('anna')
  self.assertTrue(self.place("INSERT OR REPLACE INTO person_birthday VALUES('anna','1981-01-01')"))
 def test_a_confirmed_face_counts_beside_a_sure_one(self):
  self.waiting(minimumMembers=2);face=self.add_face()
  with opened(self.admin.store.db) as db:
   db.execute("INSERT INTO person_choice VALUES(?,?,'confirm','anna',1,'Test','2026-01-01','')",(face,self.key));db.commit()
  self.assertFalse(self.place())  # the decision is not tied to a face of this index
  self.assertTrue(self.place("INSERT INTO person_face_link(photo,face,saved) VALUES(?,?,'1')",self.key,face))
  self.assertEqual(self.system(),[(self.key,'ben',RULE)])
 def hide_mixed(self):
  import io
  from test_admin_base import checked
  from test_uploads import photo_at
  from hosting import screening,people_input
  store=self.server.uploads
  finish=store.import_finish
  def mixed(batch, payload):
   self.batch=batch
   store.screening.values=dict.fromkeys(screening.FIELDS,0.)
   data=photo_at(89,'2019-08-03T11:00:00')
   store.receive(batch,'f','extra.jpg',io.BytesIO(data),len(data))
   checked(store,batch)
   payload['photos'].append(dict(id='f',members=['ben']))
   return finish(batch,payload)
  with patch.object(store,'import_finish',mixed):
   self.waiting()
  status,preview=self.request('/api/admin/imports/preview',dict(batch=self.batch))
  self.assertEqual((preview['count'],preview['waiting']),(1,3))
  status,done=self.request('/api/admin/imports/hide',dict(batch=self.batch,ticket=preview['ticket']))
  self.assertEqual(done['count'],1)
  self.assertNotIn(self.key,people_input.awaiting(self.admin))
  self.assertIn(self.key,people_input.awaiting(self.admin,held=True))
  return done['undo']
 def test_hidden_import_blocks_automatic_placement_until_undo(self):
  undo=self.hide_mixed()
  self.install()
  self.assertFalse(self.place())
  with self.server.uploads.connect() as db:
   with self.assertRaises(ValueError):
    self.server.uploads._place_held(db,{},self.key[7:],[],'',False,'',recognized=self.key[7:])
  self.assertNotIn(self.key,self.admin.album_index())
  self.assertEqual(self.request('/api/admin/imports/undo',dict(batch=self.batch,undo=undo))[0],200)
  self.install()
  self.assertTrue(self.place())
  self.assertIn(self.key,self.admin.album_index())
 def test_hidden_import_allows_individual_add(self):
  self.hide_mixed()
  self.assertEqual(self.request('/api/admin/held/add',dict(photo=self.key[7:],members=['ben']))[0],200)
  self.assertIn(self.key,self.admin.album_index())
 def test_undated_waits(self):
  self.waiting(undated=True);self.assertFalse(self.place());self.assertEqual(self.system(),[])
 def test_decisions_and_look_alikes_wait(self):
  self.waiting()
  with opened(self.generation.path) as index:face=index.execute('SELECT id FROM face').fetchone()[0]
  for add,args,undo in (("INSERT INTO person_exclusion VALUES(?,?,'anna',1)",(face,self.key),'DELETE FROM person_exclusion'),
    ("INSERT INTO person_rejected VALUES(?,?,'ben')",(face,self.key),'DELETE FROM person_rejected'),
    ("INSERT INTO person_choice VALUES(?,?,'dismiss','',1,'Test','2026-01-01','')",(face,self.key),'DELETE FROM person_choice'),
    ("INSERT INTO person_system VALUES(?,?,'ben','older',1,0)",(face,self.key),'DELETE FROM person_system'),
    ("UPDATE upload_files SET payload=json_set(payload,'$.similar',json('[{\"id\":\"x\"}]')) WHERE 'upload-'||id=?",(self.key,),"UPDATE upload_files SET payload=json_set(payload,'$.similar',json('[]')) WHERE json_array_length(payload,'$.similar')>0"),
    *((f"INSERT INTO person_sample VALUES('ben','blind',?,?,0,'{answer}')",(face,self.key),'DELETE FROM person_sample') for answer in ('no','unsure')),
    ("UPDATE person_audit SET planned=0",(),"UPDATE person_audit SET planned=1"),
    ("UPDATE person_audit SET enabled=0,state='paused'",(),"UPDATE person_audit SET enabled=1,state='passed'"),
    ("UPDATE person_birthday SET born='2019-01-01' WHERE member='ben'",(),"UPDATE person_birthday SET born='1980-01-01' WHERE member='ben'")):
   self.assertFalse(self.place(add,*args),add);self.assertNotIn(self.key,self.admin.album_index())
   with opened(self.admin.store.db) as db:db.execute(undo);db.commit()
  self.assertTrue(self.place())
 def test_a_photo_in_a_running_check_waits(self):
  self.waiting()
  with opened(self.generation.path) as index:face=index.execute('SELECT id FROM face').fetchone()[0]
  with opened(self.admin.store.db) as db:db.execute("INSERT INTO person_audit VALUES('ben','blind',1,1000,238,'running',0)");db.commit()
  self.assertFalse(self.place("INSERT INTO person_sample VALUES('ben','blind',?,?,3,NULL)",face,self.key))
  self.assertTrue(self.place('UPDATE person_sample SET number=238'))  # not among the questions
 def keeps(self,born):
  """The index is only sure after comparing with photos from about that time. No library photo of that year is needed here."""
  self.waiting(born=born);self.assertTrue(self.place());self.assertEqual(len(self.shown()),1)
 def test_the_age_of_a_child_does_not_take_back_what_the_index_allowed(self):
  self.keeps('2012-01-01')
  with opened(self.admin.store.db) as db:db.execute("UPDATE person_birthday SET born='2019-01-01'");db.commit()
  self.assertEqual(self.shown(),set())  # from before the birth: not shown
 def test_nor_does_a_year_of_birth(self):self.keeps('2012')
 def test_nor_does_an_unknown_birthday(self):self.keeps(None)
 def test_the_rows_of_the_first_exam_after_the_update(self):
  """One person in each state of the first exam. The update compares all faces again, and the shared exam decides."""
  from hosting import people_input
  before={'anna':(200,1,'passed',1),'ben':(90,0,'insufficient',0),'leo':(200,1,'paused',0),'mia':(200,1,'off',0)}
  self.waiting(sure=None)
  for name,result,after in (
    ('passed',exam(300),{'anna':(300,1,'passed',1),'ben':(300,1,'passed',1),'leo':(300,1,'paused',0),'mia':(300,1,'off',0)}),
    ('only their own evidence is enough',exam(300,False,True),{**before,'anna':(300,1,'passed',1),'leo':(300,1,'paused',0),'mia':(300,1,'off',0)}),
    # No new names. Those on photos stay, because the row stays "passed" and enabled.
    ('failed',exam(300,False),{**before,'anna':(300,0,'passed',1),'leo':(300,0,'paused',0),'mia':(300,0,'off',0)})):
   with self.subTest(name):
    with patch.object(people_input,'EXAM','older'):self.install()
    with opened(self.admin.store.db) as db:
     db.execute('DELETE FROM person_audit')
     db.executemany('INSERT INTO person_audit VALUES(?,?,1,?,?,?,?)',[(m,RULE,*row) for m,row in before.items()]);db.commit()
    self.result['people']={m:dict(exam=result) for m in before};self.install()
    with opened(self.admin.store.db) as db:
     self.assertEqual({m:tuple(names.row(db,m).values()) for m in before},after)
     self.assertEqual(names.allowed(db),{m for m,row in after.items() if row[1:]==(1,'passed',1)})
     names.start(db,'leo');self.assertEqual('leo' in names.allowed(db),bool(after['leo'][1]))   # an administrator turns it on
 def test_an_updated_album_compares_again_by_itself(self):
  """Without a new import, and without ending a check that an administrator has begun: its key stays the same."""
  from hosting import auto_name,people_input,people_live
  self.waiting(sure=None);keys=[]
  for exam_of,jobs in ((people_input.EXAM,0),('older',1)):
   with patch.object(people_input,'EXAM',exam_of):self.install()
   with opened(self.generation.path) as index:keys.append(json.loads(index.execute('SELECT data FROM summary').fetchone()[0])['ben']['auditKey'])
   with opened(self.admin.store.db) as db:
    db.execute('UPDATE people_generation SET ready=revision');db.commit()
    live=people_live.Live(self.admin,self.live.reader)     # the album starts
    live.poll(db);live.poll(db)
    self.assertEqual(db.execute("SELECT count(*) FROM processing_job WHERE kind='rescore-all' AND module='faces' AND state='queued'").fetchone()[0],jobs,exam_of)
  self.assertEqual(keys[0],keys[1])

 def test_old_child_waits_for_current_rules(self):
  with patch.object(people_input,'EXAM','older'):
   self.waiting(born='2012-01-01')
  with opened(self.admin.store.db) as db:
   self.assertTrue(db.execute('SELECT revision=ready FROM people_generation').fetchone()[0])
   with opened(self.generation.path) as index:
    self.assertNotEqual(index.execute('SELECT version FROM snapshot').fetchone()[0],
                        people_input.snapshot(self.admin,include_pending=True).version)
   people_live.Live(self.admin,self.live.reader).poll(db)
   jobs=db.execute("SELECT count(*) FROM processing_job WHERE kind='rescore-all' AND module='faces'").fetchone()[0]
  status,page=self.request('/api/library/year/2018')
  self.assertEqual(status,200)
  self.assertNotIn(self.key,[p['id'] for e in page['events'] for p in e['photos']])
  self.assertEqual((jobs,self.system()),(1,[]))

 def change_permission(self, enabled, page, retry):
  return self.request('/api/admin/people/auto-name/toggle',
      dict(member='ben',enabled=enabled,retry=retry,revision=page['revision']))[0]

 def test_toggle_while_queued(self):
  with patch.object(people_input,'EXAM','older'):
   self.waiting()
  page=lambda:self.request('/api/admin/people/auto-name')[1]
  first=page()
  self.assertEqual(self.change_permission(False,first,'stop1'),200)
  self.assertEqual(self.change_permission(True,first,'old1'),409)
  live=people_live.Live(self.admin,self.live.reader)
  with opened(self.admin.store.db) as db:
   live.poll(db)
   self.assertNotIn(self.key,self.admin.album_index())
   self.assertTrue(db.execute("SELECT 1 FROM processing_job WHERE kind='rescore-all' AND module='faces' AND state='queued'").fetchone())
   self.assertEqual(self.change_permission(True,page(),'on2'),200)
   live.poll(db)
  status,page=self.request('/api/library/year/2018')
  self.assertEqual(status,200)
  self.assertNotIn(self.key,[p['id'] for e in page['events'] for p in e['photos']],self.system())

 def test_recompared_without_a_sure_name_stays_out(self):
  with patch.object(people_input,'EXAM','older'):
   self.waiting()
  self.result['faces'][0]['sure']=None
  self.install()
  with opened(self.admin.store.db) as db:
   live=people_live.Live(self.admin,self.live.reader)
   live.poll(db)
   live.poll(db)
  self.assertNotIn(self.key,self.admin.album_index())
  self.assertEqual(self.system(),[])

 def test_job_queued_after_choice_blocks_the_write(self):
  self.waiting()
  def choose(*args):
   result=original(*args)
   self.assertIn(self.key,result)
   with opened(self.admin.store.db) as other:
    other.execute("INSERT INTO processing_job(kind,module,retry,version,digest,total) VALUES('rescore-all','faces','race','v','x',1)")
    other.commit()
   return result
  original=names.choose
  with opened(self.admin.store.db) as db,patch.object(names,'choose',side_effect=choose) as decision:
   self.live.poll(db)
   decision.assert_called_once()
  self.assertNotIn(self.key,self.admin.album_index())
  self.assertEqual(self.system(),[])

 def test_only_a_verified_snapshot_is_reused_and_jobs_block_placement(self):
  self.waiting(started=False)
  live=self.live
  with opened(self.admin.store.db) as db,patch.object(people_input,'snapshot',wraps=people_input.snapshot) as snapshot:
   live.poll(db);live.poll(db)
   self.assertEqual(snapshot.call_count,1)
   db.execute("INSERT INTO settings VALUES('people.announced','[]','')")
   db.execute("INSERT INTO processing_job(kind,module,retry,version,digest,total) VALUES('rescore-all','faces','x',?,'x',1)",(live.verified_version,))
   for state in ('queued','working','failed'):
    db.execute("UPDATE processing_job SET state=? WHERE retry='x'",(state,));db.commit()
    live.poll(db)
    self.assertIsNone(live.seen)
    self.assertNotIn(self.key,self.admin.album_index())
   db.execute("UPDATE processing_job SET state='done' WHERE retry='x'");db.commit()
   live.poll(db)
   self.assertEqual(snapshot.call_count,3)
   self.assertIn(self.key,self.admin.album_index())

 def test_failed_comparison_before_the_update_does_not_block_a_current_index(self):
  self.waiting()
  with opened(self.admin.store.db) as db:
   db.execute("""INSERT INTO processing_job(kind,module,retry,version,digest,total,state,attempts)
                 VALUES('rescore-all','faces','replan:old','old','x',1,'failed',3)""")
   db.commit()
   people_live.Live(self.admin,self.live.reader).poll(db)
   self.assertEqual(db.execute("SELECT state FROM processing_job WHERE retry='replan:old'").fetchone()[0],'failed')
  self.assertIn(self.key,self.admin.album_index())

 def failed_comparison(self,db):
  self.live.poll(db)
  job,version=db.execute("SELECT id,version FROM processing_job WHERE retry LIKE 'replan:%'").fetchone()
  db.execute("UPDATE processing_job SET state='failed',attempts=3 WHERE id=?",(job,));db.commit()
  self.live.poll(db)
  self.assertIsNone(self.live.seen)
  self.assertNotIn(self.key,self.admin.album_index())
  return job,version

 def test_changed_answer_after_failure_queues_the_new_version(self):
  with patch.object(people_input,'EXAM','older'):self.waiting()
  with opened(self.admin.store.db) as db:
   job,old=self.failed_comparison(db)
   db.execute("UPDATE person_birthday SET born='1982' WHERE member='ben'");db.commit()
   version=people_input.snapshot(self.admin,include_pending=True).version
   self.assertNotEqual(version,old)
   self.live.poll(db)
   self.assertEqual(db.execute("SELECT version FROM processing_job WHERE module='faces' AND state='queued'").fetchall(),[(version,)])
   self.assertNotIn(self.key,self.admin.album_index())

 def test_restart_retries_the_same_failed_input_once(self):
  with patch.object(people_input,'EXAM','older'):self.waiting()
  with opened(self.admin.store.db) as db:
   job,_=self.failed_comparison(db)
   live=people_live.Live(self.admin,self.live.reader)
   live.poll(db)
   self.assertEqual(db.execute("SELECT state,attempts FROM processing_job WHERE id=?",(job,)).fetchone(),('queued',2))
   db.execute("UPDATE processing_job SET state='failed',attempts=3 WHERE id=?",(job,));db.commit()
   live.poll(db);live.poll(db)
   self.assertEqual(db.execute("SELECT state FROM processing_job WHERE id=?",(job,)).fetchone()[0],'failed')
   self.assertIsNone(live.seen)
  self.assertNotIn(self.key,self.admin.album_index())

 def test_new_photo_after_failure_gets_a_new_comparison_and_placement(self):
  from hosting.people_worker import VERSION
  from test_admin_base import new_event
  from hosting import screening
  with patch.object(people_input,'EXAM','older'):self.waiting()
  with opened(self.admin.store.db) as db:
   job,old=self.failed_comparison(db)
   self.server.uploads.screening.values=dict.fromkeys(screening.FIELDS,0.)
   _,new=new_event(self,4)
   source=people_input.snapshot(self.admin,include_pending=True)
   self.assertNotEqual(source.version,old)
   self.assertIn(new,source.files)
   self.assertTrue(db.execute("SELECT 1 FROM processing_job WHERE kind='index-new' AND module='faces' AND state='queued'").fetchone())
   self.live.poll(db)
   self.assertNotIn(self.key,self.admin.album_index())
   # Complete the reading for the new arrival. The earlier failed version still exists.
   self.live.reader.save([(new,source.files[new][1],VERSION,'[]',300,200)])
   self.install()
   self.live.poll(db)
   self.assertEqual(db.execute("SELECT state FROM processing_job WHERE id=?",(job,)).fetchone()[0],'failed')
  self.assertIn(self.key,self.admin.album_index())

if __name__=='__main__':unittest.main()
