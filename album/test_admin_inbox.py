"""Admin held-import inbox sorting tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,TRIP_PLACES,album_jpeg,checked,new_event
import types, test_admin_review
HiddenFollowsPhotoTests = types.SimpleNamespace(new_event=test_admin_review.HiddenFollowsPhotoTests.new_event)

def held_scene(seed,px=0,date='2020-06-01T10:00:00',quality=92,paper=False):
 """A made-up scene with a capture date. `px` moves a figure across it (8: another frame of the moment; 10 is close to 8),
 `quality` saves the same picture again, another `seed` is another scene. `paper`: upright, which the tests' stand-in
 for the document check takes for a document."""
 from PIL import Image,ImageDraw
 im=Image.new('RGB',(320,480) if paper else (480,320),(seed*40%255,120,200-seed*30%200));d=ImageDraw.Draw(im)
 for n in range(12):d.rectangle((n*39+seed*5,40+(n*seed*17)%180,n*39+seed*5+20,95+(n*seed*17)%180),fill=((n*60+seed*20)%255,(n*35)%255,90))
 d.ellipse((60+px,200,140+px,280),fill=(250,240,230))
 exif=Image.Exif();exif[36867]=date.replace('-',':').replace('T',' ');out=io.BytesIO();im.save(out,'JPEG',exif=exif,quality=quality);return out.getvalue()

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

 def test_the_history_says_what_became_of_every_photo(self):
  ids=self.pending_import();store=self.server.uploads
  one=lambda:self.server.admin.import_history()['imports'][0]
  # Three photos arrived and none is in the album. "0 photos" alone looked as if nothing had arrived.
  self.assertEqual((one()['photos'],one().get('waiting')),(0,3))
  self.assertEqual(self.server.admin.import_history(3)['imports'][0],one())
  with opened(store.db) as db,db:
   db.execute("INSERT INTO upload_files SELECT lower(hex(randomblob(16))),batch,'again',name,sha,'duplicate',payload FROM upload_files WHERE id=?",(ids[0],))
   db.execute("UPDATE upload_files SET status='error' WHERE id=?",(ids[1],))
   db.execute("UPDATE upload_files SET status='dismissed' WHERE id=?",(ids[2],))
  self.assertEqual({k:one().get(k) for k in ('photos','waiting','repeated','aside','failed')},dict(photos=0,waiting=1,repeated=1,aside=1,failed=1))
  self.login()
  self.assertEqual(self.request('/api/admin/held/add',dict(photo=ids[0],members=['ben']))[0],200)
  self.assertEqual((one()['photos'],one().get('waiting')),(1,None))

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
   worker.extract=lambda path,original:dict(paper=.3)
   worker.score('upload-'+ident,None)
   with patch.object(store,'upload_media',side_effect=AssertionError('one more connection for each file')):
    self.assertEqual(worker.ordinary(db),{ident})
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(ident,))
   self.assertEqual(worker.ordinary(db),set())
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
  other,_,zone=s.ZONES
  def values(value):
   return {**dict.fromkeys(s.FIELDS,0.),zone:value}
  with opened(admin.store.db) as db:
   def learn(photo,score,vote,count=1):
    version=j.rule(db,'nudity')[0]
    private.evidence={}
    for n in range(count):
     key=f'{photo}-{n}'
     training.open_round(db,'nudity',version,'Sky',[training.Card((key,),'border',1,'day')])
     q=training.pending(db,'nudity')[0][0]
     training.answer(db,'nudity',0,version,'Sky',dict(answer=vote,reason='breast',question=q,retry=str(q)))
     private.evidence[key]=values(score)
    j.recalculate(admin,db,'nudity',view=private)
   def active():
    return json.loads(j.rule(db,'nudity')[1])
   learn('photo-a',.62,'keep',5)
   self.assertEqual(active()['thresholds'][zone],.65)
   learn('photo-b',.52,'hide')
   self.assertEqual(active()['ceilings'][zone],.50)
   private.evidence={}
   j.recalculate(admin,db,'nudity',2,view=private)
   self.assertEqual(active()['thresholds'][zone],.50)
   j.recalculate(admin,db,'nudity',1,view=private)
   self.assertEqual(active()['ceilings'][zone],.50)
   learn('photo-c',.60,'keep',9)
   self.assertEqual(active()['thresholds'][zone],.50)
   self.assertEqual(active()['thresholds'][other],.25)
   with patch.object(privacy_rounds.Privacy,'model','other-reader'):
    j.recalculate(admin,db,'nudity',1,view=private)
    self.assertFalse(active())

 def test_private_missing_example_does_not_stop_a_new_round_or_lose_the_cap(self):
  from hosting import screening as s,privacy_rounds,training
  self.server.uploads.close()
  private=privacy_rounds.Privacy(self.server.admin)
  a,_,b=s.ZONES
  old=dict.fromkeys(s.FIELDS,0.)
  old[a]=.47
  prior=dict(privacy_rounds.fit([(old,'hide','female')]),model=private.model)
  with opened(self.server.admin.store.db) as db:
   kept=[f'photo-b{n}' for n in range(5)]
   for photo,ans,reason in [('photo-a','hide','female'),*((p,'keep','breast') for p in kept)]:
    rid=training.open_round(db,'nudity',1,'Sky',[training.Card((photo,),'border',1,'day')])
    q=training.pending(db,'nudity')[0][0]
    training.answer(db,'nudity',0,1,'Sky',dict(answer=ans,reason=reason,question=q,retry=str(q)))
   private.evidence=dict.fromkeys(kept,{**old,a:0.,b:.52})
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
  values[s.ZONES[2]]=.52
  private.extract=lambda *_:values.copy()
  private.index=admin.review_index()
  private.score('photo-a',private.index['photo-a'][1])
  values[s.ZONES[2]]=.34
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
    post=dict(retry='first',revision=0,answer='keep',question=q,reason='breast')
    self.assertTrue(training.request(admin,db,'nudity/answer',True,post)[1]['closed'])
   # One answer is saved but opens nothing. The answers of the last version did, and stay.
   self.assertEqual(private.admit(values)[0],'hold')
   old=dict(thresholds={**dict.fromkeys(s.ZONES,.25),s.ZONES[2]:.45},ceilings=dict.fromkeys(s.ZONES,.70),
            ruleVersion=s.RULE_VERSION,misses=0,model=private.model)
   with db:db.execute("UPDATE training_rule SET rule=? WHERE module='nudity' AND version=2",(json.dumps(old),))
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
   self.assertEqual(row['sensitivity'],dict(female='high',male='high',breast='high'))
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
   def score_during_read(*args,**kwargs):
    result=original(*args,**kwargs)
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
  def regroup(*args,**kwargs):
   result=original(*args,**kwargs)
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
  def regroup(*args,**kwargs):
   result=original(*args,**kwargs)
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
  # A cover choice on an event that only changed kind must not block Undo.
  with opened(u.db) as db:
   db.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES(?,?,?,?)",(groups[1]['id'],groups[1]['photos'][0]['id'],'{}','demo'))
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
  self.assertEqual(set(p),{'before','after','moved','tripsBefore','tripsAfter','typeOnly','mixed','kept','short','pending','shortHomeJoined','shortHomeKept','restedCovers','ticket'})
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
  self.login();before=self.album(event);r=self.decide('add-frames',photos=[frame]);self.assertEqual((r['added'],r['events'],r['stacks'],r['skipped'],r['refused']),(1,1,1,0,0))
  e=self.album(event);self.assertEqual([p['id'] for p in e['photos']],[a1,'upload-'+frame])
  shown,added=e['photos'];self.assertEqual((added['people'],added['place'],added['country'],added['date']),(shown['people'],shown['place'],shown['country'],'2020-06-01T10:00:20'))
  # The album shows the same photo as before; the frame is behind it.
  self.assertEqual([(s['cover'],s['photos']) for s in e['stacks']],[(a1,[a1,'upload-'+frame])]);self.assertEqual(e['cover'],before['cover'])
  self.assertEqual(self.state(frame)[0],'published');self.assertEqual(self.state(later)[0],'similar');self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':1})
  self.assertEqual(self.request('/api/admin/stacks')[1]['total'],1)
  # A second frame of the same moment joins the same stack.
  _,third=self.send(held_scene(1,6,'2020-06-01T10:00:30'));self.assertEqual(self.counts()['frame'],1);r2=self.decide('add-frames',photos=[third]);self.assertEqual((r2['added'],r2['stacks']),(1,1))
  self.assertEqual([(s['cover'],len(s['photos'])) for s in self.album(event)['stacks']],[(a1,3)])
  status,back=self.request('/api/admin/held/undo',{'batch':r2['batch']});self.assertEqual((status,back['taken']),(200,1))
  self.assertEqual([(s['cover'],s['photos']) for s in self.album(event)['stacks']],[(a1,[a1,'upload-'+frame])])
  status,back=self.request('/api/admin/held/undo',{'batch':r['batch']});self.assertEqual((status,back['taken']),(200,1))
  self.assertEqual(self.album(event),before);self.assertEqual(self.request('/api/admin/stacks')[1]['total'],0)
  status,payload=self.state(frame);self.assertEqual(status,'similar');self.assertNotIn('held',payload);self.assertEqual(self.counts()['frame'],2)
  # A frame that an administrator hid after it was added stays where it is.
  r=self.decide('add-frames',photos=[frame,third]);self.assertEqual(r['added'],2);status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':['upload-'+frame],'revision':0});self.assertEqual(status,200,d)
  status,back=self.request('/api/admin/held/undo',{'batch':r['batch']});self.assertEqual((status,back['taken']),(200,1));self.assertEqual(self.state(frame)[0],'published');self.assertEqual(self.state(third)[0],'similar')
 def test_a_frame_is_not_added_into_a_decided_group_or_after_its_picture_was_deleted(self):
  event,a1=self.publish(held_scene(1));_,b1=self.publish(held_scene(1,10,'2020-06-01T10:00:10'),target=event)
  with self.server.store.connect() as db:db.execute('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',('s1',event,a1,b1,'auto-20200101T000000',json.dumps([a1,b1]),.1,'2020-01-01T00:00:00+00:00',a1))
  self.login();self.assertEqual(self.request('/api/admin/stacks/decide',{'stack':'s1','action':'separate'})[0],200)
  _,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  # Its photo sits in a stack the family took apart: the frame waits for a person.
  self.assertEqual(self.counts(),{'copy':0,'frame':0,'unsure':1});self.assertEqual(self.decide('add-frames',photos=[frame])['added'],0);self.assertEqual(self.state(frame)[0],'similar')
 def test_a_frame_of_a_picture_deleted_for_good_is_never_added(self):
  event,a1=self.publish(held_scene(1));_,b1=self.publish(held_scene(1,10,'2020-06-01T10:00:10'),target=event);_,frame=self.send(held_scene(1,8,'2020-06-01T10:00:20'))
  self.login();status,d=self.request('/api/admin/events/'+event,{'hiddenPhotos':[b1],'revision':0});self.assertEqual(status,200,d);self.assertEqual(self.request('/api/admin/delete',{'photo':b1,'confirm':b1})[0],200)
  self.assertEqual(self.counts()['frame'],1);before=self.album(event);r=self.decide('add-frames',photos=[frame]);self.assertEqual((r['added'],r['refused']),(0,1))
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
  # An optional cover question may arrive before this read. It stays visible
  # in Admin (`training`) without adding to the badge total (`total`).
  inbox=self.request('/api/admin/inbox')[1]
  self.assertEqual(inbox['held'],{'copy':0,'frame':0,'unsure':0})
  self.assertEqual(inbox['review'],0)
  self.assertEqual(inbox['total'],0)
  self.assertEqual([(row['action'],row['photo']) for row in self.held_log()],[('held-add','upload-'+paper),('held-add','upload-'+afternoon)])
 def test_optional_training_rounds_stay_visible_in_admin_without_red_badge(self):
  from hosting import training
  self.login()
  with opened(self.server.store.db) as db:
   cards=[training.Card((f'p{n}',),'border',n,f'day-{n}') for n in range(3)]
   training.open_round(db,'documents',1,'Sky',cards)
  inbox=self.request('/api/admin/inbox')[1]
  self.assertGreaterEqual(inbox.get('training',0),2)
  self.assertEqual(inbox['total'],0)
  self.assertEqual(self.request('/api/admin/session')[1]['waiting'],0)
  # Decisions that actually need attention still show on the badge.
  _,paper=self.send(held_scene(7,0,'2020-06-03T09:00:00',paper=True))
  self.assertEqual(self.request('/api/admin/session')[1]['waiting'],1)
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

if __name__=='__main__':unittest.main()
