"""Admin people review tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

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
  self.assertFalse(cache.all('documents','v1',current=lambda p:('mark','mark')))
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

if __name__=='__main__':unittest.main()
