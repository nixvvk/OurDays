"""The album's side of the import contract (IMPORT.md): what an import app is told, what it may send with a file,
which photos the album already knows, and how the album places new photos into events by itself."""
import io,json,tempfile,threading,time,unittest
from pathlib import Path
from PIL import Image,ImageDraw
import hosting.uploads as u
from hosting.uploads import UploadStore,clean_hints,span
from hosting.shared_edits import serve
import album_config
import test_uploads as base

COUNTS=('added','alreadyInAlbum','waiting','failed')
NOT_A_DOCUMENT=lambda p:{'suspected':False,'reason':''}
LOOKS_LIKE_A_DOCUMENT=lambda p:{'suspected':True,'reason':'Text'}

def frame(content,size=20):
 """Another frame of the same moment: the same picture with a small change, taken in the same second."""
 im=Image.open(io.BytesIO(content));exif=im.getexif();im=im.convert('RGB');ImageDraw.Draw(im).rectangle((400,260,400+size,260+size),fill=(250,250,20))
 out=io.BytesIO();im.save(out,'JPEG',quality=95,exif=exif);return out.getvalue()
def resaved(content):
 """The same picture saved again: other bytes and slightly other pixels."""
 im=Image.open(io.BytesIO(content));out=io.BytesIO();im.save(out,'JPEG',quality=100,exif=im.getexif());return out.getvalue()

class ImportTests(unittest.TestCase):
 """An album with a home, a trip in its archive and one everyday event at home."""
 HOME=(10.0,10.0);AWAY=(40.0,40.0);FAR=(44.5,44.0)
 SETTINGS={'homes':[{'id':'hometown','name':'Hometown','place':'Hometown, Homeland','lat':10.0,'lon':10.0,'from':None,'until':None}],'grouping':{'awayKm':60,'bridgeKm':300,'weeklyHomeGroups':True}}
 def setUp(self):
  # This album's world is invented, so the real place list must not name its trips.
  from unittest.mock import patch
  from hosting import trip_places
  off=patch.object(trip_places,'gazetteer',lambda path=None:None);off.start();self.addCleanup(off.stop)
  self.ids=sorted(u.MEMBERS)[:3];self.names=[u.MEMBERS[i] for i in self.ids]   # one who travels, two who stay at home
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);self.web=self.root/'web';(self.web/'assets').mkdir(parents=True);(self.web/'media').mkdir()
  (self.web/'media/base.jpg').write_bytes(base.photo(1))
  shot=lambda n:{'id':f'trip-{n}','src':'/media/base.jpg','preview':'/media/base.jpg','thumb':'/media/base.jpg','date':f'2015-09-1{n}T10:00:00','country':'Farland','place':'Far city, Farland','people':[self.names[0]],'lat':self.AWAY[0],'lon':self.AWAY[1]}
  trip={'id':'archive-trip','title':'Far city','place':'Far city, Farland','kind':'trip','start':'2015-09-10','end':'2015-09-15','cover':'trip-0','photos':[shot(n) for n in range(6)]}
  week={'id':'archive-week','title':'Hometown week','place':'Hometown, Homeland','kind':'day','start':'2015-09-14','end':'2015-09-20','cover':'home-0','photos':[{**shot(0),'id':'home-0','date':'2015-09-14T09:00:00','lat':self.HOME[0],'lon':self.HOME[1],'people':[self.names[1]]}]}
  square=lambda x,y,s:[[[x,y],[x+s,y],[x+s,y+s],[x,y+s],[x,y]]]
  (self.web/'world.json').write_text(json.dumps({'features':[{'properties':{'name':'Homeland'},'geometry':{'type':'Polygon','coordinates':square(5,5,10)}},{'properties':{'name':'Farland'},'geometry':{'type':'Polygon','coordinates':square(35,35,10)}}]}),encoding='utf-8')
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8');(self.web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':'2015','url':'/assets/year.json'}]}),encoding='utf-8');(self.web/'assets/year.json').write_text(json.dumps({'events':[trip,week]}),encoding='utf-8')
  self.db=self.root/'db.sqlite3';self.store=UploadStore(self.web,self.db,NOT_A_DOCUMENT,False);self.store.rebuild_index()
  u.save_homes(self.db,self.SETTINGS)
 def tearDown(self):self.store.close();self.tmp.cleanup()
 def open(self,library='LIB-1'):return self.store.create_import({'source':'apple-photos','library':library})['id']
 def send(self,batch,upload,content,**said):
  """One file as an import app sends it; returns the file as the batch then shows it to its sender."""
  hints=clean_hints(said.get('asset',upload+'/L0/001'),said.get('rev','2021-05-05T10:00:00Z'),said.get('taken'),said.get('location'))
  self.store.receive(batch,upload,upload+'.jpg',io.BytesIO(content),len(content),hints);self.store.process_one();base.checked(self.store,batch)
  return next(f for f in self.store.sender_view(batch)['files'] if f['id']==upload)
 def finish(self,batch,photos):return self.store.import_finish(batch,{'photos':[{'id':k,'members':v,'pet':False} for k,v in photos.items()]})
 def event(self,ident):return next(e for e in self.store.events() if e['id']==ident)
 def counts(self,answer):return tuple(answer[k] for k in COUNTS)

 def test_unlabelled_requires_explicit_opt_in_and_pending_cannot_be_bypassed(self):
  store=self.store
  b=self.open()
  self.send(b,'new',base.photo_at(11,'2018-06-01T10:00:00',self.HOME))
  blank=dict(id='new',members=[],pet=False)
  for bad in [blank,dict(blank,recognize=1),dict(blank,recognize=True,members=self.ids[:1]),
              dict(blank,recognize=True,pet=True),dict(blank,recognize=True,petFound=True)]:
   with self.assertRaises(ValueError):store.import_finish(b,dict(photos=[bad]))
  req=dict(photos=[dict(blank,recognize=True)])
  for _ in range(2):
   self.assertEqual(self.counts(store.import_finish(b,req)),(0,0,1,0))
  self.assertEqual(self.counts(self.finish(b,{'new':self.ids[:1]})),(0,0,1,0))
  self.assertEqual(len(store.held({})),1)
  other=self.open('another-computer')
  self.send(other,'copy',base.photo_at(11,'2018-06-01T10:00:00',self.HOME))
  self.assertEqual(self.counts(store.import_finish(other,dict(photos=[dict(blank,id='copy',recognize=True)]))),(0,1,0,0))
  self.assertEqual(len(store.held({})),1)

 def test_minimum_members_is_two_or_absent(self):
  spec=dict(source='apple-photos',library='LIB-1')
  for bad in (1,3,0,True,'2',2.0,None):
   with self.subTest(bad),self.assertRaises(ValueError):self.store.create_import(dict(spec,minimumMembers=bad))
  batch=self.store.create_import(dict(spec,minimumMembers=2))['id']
  for i in (0,1):self.send(batch,str(i),base.photo_at(15+21*i,'2018-06-01T10:00:00',self.HOME))
  # The rule is about photos without names. The app has already counted the named ones.
  body=dict(photos=[dict(id='0',members=self.ids[:1]),dict(id='1',members=[],recognize=True)])
  self.assertEqual(self.counts(self.store.import_finish(batch,body)),(1,0,1,0))

 def test_unlabelled_mixed_batch_interrupted_after_publication(self):
  from unittest.mock import patch
  store=self.store
  batch=self.open()
  for i in (0,1):self.send(batch,str(i),base.photo_at(15+21*i,'2018-06-01T10:00:00',self.HOME))
  body=dict(photos=[dict(id='0',members=self.ids[:1]),dict(id='1',members=[],recognize=True)])
  publish=store.publish
  def interrupted(*args,**kwargs):
   publish(*args,**kwargs)
   raise InterruptedError()
  with patch.object(store,'publish',interrupted),self.assertRaises(InterruptedError):
   store.import_finish(batch,body)
  self.assertEqual(self.counts(self.finish(batch,{'0':self.ids[:1],'1':self.ids[:1]})),(1,0,1,0))
  self.assertEqual(len(store.held({})),1)

 def test_unlabelled_in_background_never_published_by_handoff(self):
  store=self.store
  batch=self.open()
  for i in (0,1):self.send(batch,str(i),base.photo_at(15+21*i,'2018-06-01T10:00:00',self.HOME))
  body=dict(run='c'*32,photos=[dict(id='0',members=self.ids[:1]),dict(id='1',members=[],recognize=True)])
  q=store.dispatch
  self.assertEqual(q.enqueue(store,batch,body),{'accepted':2})
  q.status(store,dict(run=body['run'],seal=2))
  self.assertTrue(q.step(store,store.import_finish))
  result=q.status(store,dict(run=body['run']))
  self.assertEqual((result['state'],result['added'],result['waiting']),('complete',1,1))
  self.assertEqual(q.enqueue(store,batch,body),{'accepted':2})
  self.assertFalse(q.step(store,store.import_finish))
  self.assertEqual(len(store.held({})),1)

 def test_handoff_estimate_recovery_and_stale_reply(self):
  from unittest.mock import patch
  from contextlib import closing
  store=self.store;dispatch=store.dispatch
  b=self.open();token='f'*32;body={'run':token}
  photos=[{'id':str(i),'members':self.ids[:1]} for i in range(20)]
  for i in range(20):store.receive(b,str(i),'test.jpg',io.BytesIO(b'fixture'),7)
  dispatch.enqueue(store,b,dict(body,photos=photos))
  self.assertEqual(dispatch.status(store,dict(body,batch=b)),{'accepted':20})
  self.assertEqual(dispatch.status(store,dict(body,seal=20))['secondsRemaining'],None)
  with closing(store.connect()) as db,db:
   db.execute('UPDATE import_runs SET started=1000')
   db.execute("UPDATE upload_files SET status='ready' WHERE CAST(client AS INTEGER)<10")
  with patch.object(dispatch.time,'time',return_value=1030):
   result=dispatch.status(store,body)
   self.assertEqual((result['checked'],result['secondsRemaining']),(10,30))
  with closing(store.connect()) as db,db:db.execute("UPDATE upload_files SET status='error'")
  def broken(*args,**kwargs):raise RuntimeError('private diagnostic')
  for i in range(5):
   with patch.object(dispatch.time,'time',return_value=1100+100*i):self.assertTrue(dispatch.step(store,broken))
  result=dispatch.status(store,body)
  self.assertEqual((result['state'],result['blocked']),('attention',20))
  self.assertNotIn('private diagnostic',str(result))
  self.assertFalse(dispatch.step(store,broken))

 def test_storage_errors_do_not_create_receipts(self):
  import errno
  from unittest.mock import patch
  move=Path.replace
  for seed,fault in enumerate(('full','refused','corrupt'),41):
   with self.subTest(fault=fault):
    def fail(source,dst):
     if Path(dst).parent.name!='originals':return move(source,dst)
     if fault=='full':raise OSError(errno.ENOSPC,'Disk full')
     if fault=='refused':raise PermissionError('Move refused')
     target=move(source,dst);target.write_bytes(b'changed');return target
    content=base.photo_at(seed,'2018-06-08T12:00:00')
    batch=self.open();asset='item-'+fault
    with patch.object(Path,'replace',fail):
     item=self.send(batch,asset,content)
    self.assertEqual(item['status'],'error')
    self.assertNotIn('thumb',item)
    staged=self.store.root/'raw'/item['file']
    self.assertEqual(staged.read_bytes(),content)
    self.assertIsNone(self.store.original(item['file']))
    self.assertEqual(self.counts(self.finish(batch,{asset:self.ids[:1]})),(0,0,0,1))
    query={'source':'apple-photos','library':'LIB-1','photos':[{'id':asset+'/L0/001','rev':'2021-05-05T10:00:00Z'}]}
    self.assertEqual(self.store.known(query)['known'],[])
    retry=self.open();stored=self.send(retry,asset,content)
    self.assertEqual(self.store.original(stored['file']).read_bytes(),content)
    self.assertEqual(self.counts(self.finish(retry,{asset:self.ids[:1]})),(1,0,0,0))
    self.assertEqual(self.store.known(query)['known'],[asset+'/L0/001'])
    self.assertFalse(staged.exists())

 def test_visual_reader_can_only_add_document_holds(self):
  from privacy_worker import paper_or_screen
  self.assertEqual(paper_or_screen(.99,.001),'document')
  self.assertEqual(paper_or_screen(.001,.99),'screenshot')
  self.assertEqual(paper_or_screen(.001,.001),'clear')
  with self.assertRaises(ValueError):paper_or_screen(float('nan'),0)
  self.store.screening=u.PrivacyGate(self.root/'privacy')
  me=[self.ids[1]];b=self.open()
  for seed,verdict in enumerate(('screenshot','document','clear'),11):
   self.store.screening.check=lambda path:verdict
   if verdict=='clear':self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT
   result=self.send(b,verdict,base.photo_at(seed,'2018-06-01T10:00:00',self.HOME))
   self.assertEqual(result['status'],'document')
   self.assertEqual(result['document'].get('screenshot',False),verdict=='screenshot')
  self.assertEqual(self.counts(self.finish(b,{tag:me for tag in ('screenshot','document','clear')})),(0,0,3,0))
 def test_both_visual_reasons_survive_sender_and_finish(self):
  self.store.screening=u.PrivacyGate(self.root/'privacy')
  self.store.screening.check=lambda path:('hold','document')
  batch=self.open()
  view=self.send(batch,'both',base.photo_at(35,'2018-06-01T10:00:00',self.HOME))
  self.assertNotIn('thumb',view)
  self.assertNotIn('scores',str(view))
  with self.store.connect() as db:
   state,raw=db.execute("SELECT status,payload FROM upload_files WHERE batch=?",(batch,)).fetchone()
   self.assertEqual((state,json.loads(raw)['privacy']),('document','hold'))
   self.assertNotIn('scores',raw)
  self.assertEqual(self.counts(self.finish(batch,{'both':self.ids[:1]})),(0,0,1,0))

 def test_privacy_signals_cannot_cancel_other_holds(self):
  from privacy_worker import flag, EXPOSED, SENSITIVE, BACKGROUND
  # Synthetic scores. A higher covered-label score must not suppress a hold.
  covered=[('FEMALE_BREAST_COVERED',.98),('MALE_BREAST_EXPOSED',.99)]
  self.assertFalse(flag(covered,.01))
  for label in EXPOSED:
   self.assertFalse(flag(covered+[(label,.249)],0))
   self.assertTrue(flag(covered+[(label,.25)],0))
   self.assertTrue(flag([(label,.78)],.38,.01))
  self.assertEqual((len(SENSITIVE),len(BACKGROUND)),(9,30))
  self.assertIn('a person taking a bath',SENSITIVE)
  self.assertIn('a family at the beach in swimwear',BACKGROUND)
  self.assertTrue(flag([],0,.80))
  self.assertTrue(flag([],.40,0))
  self.assertFalse(flag([],.39,.79))
  for scores in ((0,float('nan')),(0,-.1),(1.2,0)):
   with self.assertRaises(ValueError):flag([],*scores)
  with self.assertRaises(ValueError):flag([('ANUS_EXPOSED',.9),('other',float('nan'))],0)

 def test_scored_import_finishes_only_the_clear_photo_at_the_boundary(self):
  from hosting import screening
  class Reader:
   def check(self,path):return screening.admission(self.values)
   def close(self):pass
  self.store.screening=reader=Reader()
  batch=self.open()
  for tag,n,score in [('below',11,.249),('at',33,.25)]:
   reader.values=dict.fromkeys(screening.FIELDS,0.)
   reader.values.update(context=.39,erotic=1.,BUTTOCKS_EXPOSED=1.,MALE_GENITALIA_EXPOSED=score)
   reply=self.send(batch,tag,base.photo_at(n,'2018-06-01T10:00:00',self.HOME))
   self.assertEqual(reply['status']=='ready',tag=='below')
  manifest={tag:[self.ids[1]] for tag in ('below','at')}
  for _ in range(2):
   self.assertEqual(self.counts(self.finish(batch,manifest)),(1,0,1,0))
  self.assertEqual([(x['private'],x['unavailable']) for x in self.store.held({})],[(True,False)])

 def test_offline_gate_and_mixed_import(self):
  from privacy_worker import flag
  self.assertTrue(flag([],0.41))
  self.assertTrue(flag([('BUTTOCKS_EXPOSED',.26)],0.01))
  self.assertFalse(flag([('FACE_MALE',.99)],.01))
  with self.assertRaises(ValueError):flag([],float('nan'))
  (self.root/'privacy').mkdir()
  self.store.close();self.store=UploadStore(self.web,self.db,NOT_A_DOCUMENT,False)
  self.assertIsNotNone(self.store.screening)
  (self.root/'privacy').rmdir()
  self.store.close();self.store=UploadStore(self.web,self.db,NOT_A_DOCUMENT,False);self.store.rebuild_index()
  b=self.open();me=[self.ids[1]]
  shot=base.photo_at(11,'2018-06-01T10:00:00',self.HOME)
  held=self.send(b,'offline',base.photo_at(33,'2018-06-01T11:00:00',self.HOME))
  self.assertNotIn('thumb',held)
  self.assertTrue(self.store.status()['privacyGate'])
  self.assertEqual(self.store.plan(b)['unresolved'][0]['status'],'private')
  self.store.screening.check=lambda path:'clear'
  for tag,photo in [('one',shot),('two',frame(shot)),('dup',shot)]:self.send(b,tag,photo)
  self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT
  self.send(b,'paper',frame(shot,30))
  data={tag:me for tag in ['offline','one','two','dup','paper']}
  self.assertEqual(self.counts(self.finish(b,data)),(2,1,2,0))
  self.assertEqual(self.counts(self.finish(b,data)),(2,1,2,0))
  waiting=self.store.held({})
  self.assertEqual(sorted(x['private'] for x in waiting),[False,True])
  self.assertTrue(next(x for x in waiting if x['private'])['unavailable'])
  self.assertEqual(next(x for x in waiting if not x['private'])['status'],'document')
 def test_camera_only_neighbours_and_partial_week(self):
  from hosting import trip_evidence
  class Camera:
   def getexif(self):
    class Exif(dict):
     def get_ifd(self,key):
      return {42033:'A011234'} if key==34665 else {31:1100}
    return Exif({271:'demo',34665:1})
  info=trip_evidence.capture(Camera())
  self.assertEqual(len(info['cameraKey']),64)
  self.assertNotIn('A011234',str(info))
  self.assertEqual(info['gpsErrorM'],1100)
  rules=(u.clean_homes(self.SETTINGS['homes']),60,300,True)
  data={}
  def shot(key,time,place=None,camera=None):
   key='upload-'+key
   if camera:data[key]=(camera,None)
   return dict(id=key,date='2019-03-07T'+time+':00',people=self.names,
     **(dict(lat=place[0],lon=place[1]) if place else {}))
  def classify(photos):
   inferred=set();review={}
   groups=self.store.auto_groups(photos,'tag',rules=rules,data=data,inferred=inferred,review=review)
   self.assertCountEqual([k for g in groups for k in g['photoIds']],[p['id'][7:] for p in photos])
   return {k:g['kind'] for g in groups for k in g['photoIds']},inferred,review
  route=[shot('before','12:00',self.AWAY,'a'),shot('between','12:30',None,'a'),shot('after','13:00',self.AWAY,'a'),
         shot('other','12:20',None,'b'),shot('later','18:15',None,'a'),shot('unknown','12:05')]
  kinds,inferred,review=classify(route)
  self.assertEqual(inferred,{'upload-between'})
  self.assertEqual(kinds['between'],'trip')
  self.assertEqual({q['photo'] for q in review['pending']},{'upload-unknown','upload-other','upload-later'})
  kinds,inferred,review=classify(route+[shot('home','12:00',self.HOME,'b')])
  self.assertEqual((kinds['other'],kinds['later']),('day','trip'))
  self.assertEqual(inferred,{'upload-between','upload-other','upload-later'})
  self.assertEqual([q['photo'] for q in review['pending']],['upload-unknown'])
  data['upload-before']=('a',1001)
  self.assertEqual(classify(route[:1])[0]['before'],'day')
  data['upload-before']=('a',1000)
  self.assertEqual(len(classify(route[:1])[2]['short']),1)
  together=route[:1]+[shot('parallel','13:05',self.AWAY,'b')]
  for order in (together,together[::-1]):
   groups=self.store.auto_groups(order,'tag',rules=rules,data=data,review={})
   self.assertEqual([(g['kind'],g['photoIds']) for g in groups],[('trip',['before','parallel'])])
  self.assertEqual(len(classify(route[:1]+[shot('distant','13:05',self.FAR,'b')])[2]['short']),2)
  data['upload-before']=('a',1001)
  kinds,inferred,review=classify(route[:2]+[shot('home','12:00',self.HOME,'b')])
  self.assertNotIn('trip',kinds.values())
  self.assertFalse(inferred)
  self.assertFalse(review['pending']+review['short'])

 def test_partial_week_two_journeys_and_no_name_only_placement(self):
  homes=u.clean_homes(self.SETTINGS['homes'])
  rules=(homes,60,300,True)
  photos=[]
  def add(key,day,point):
   p={'id':'upload-'+key,'date':f'2018-04-{day:02d}T12:15:00','people':self.names}
   if point:p.update(lat=point[0],lon=point[1])
   photos.append(p)
  for day in range(2,9):
   add('home'+str(day),day,self.HOME)
   if 3<=day<=5:
    add('north'+str(day),day,self.AWAY)
    add('south'+str(day),day,(self.AWAY[0]+1,self.AWAY[1]))
  add('unknown',4,None)
  def result(items):
   groups=self.store.auto_groups(items,'tag',rules=rules)
   self.assertCountEqual([k for g in groups for k in g['photoIds']],[p['id'][7:] for p in photos])
   return [(g['kind'],sorted(g['photoIds'])) for g in groups]
  expected=[('day',['home'+str(d) for d in range(2,9)]),('day',['unknown'])]+[
   ('trip',[prefix+str(d) for d in range(3,6)]) for prefix in ('north','south')]
  self.assertCountEqual(result(photos),expected)
  self.assertEqual(result(photos),result(photos[::-1]))
  p=photos[1]
  radius=u.distance(p,homes[0])
  self.assertEqual(u.whereabouts(p,homes,radius),'home')
  self.assertEqual(u.whereabouts(p,homes,radius-.001),'away')

 def test_two_distant_stays_one_local_evening_and_doubtful_frames(self):
  homes=u.clean_homes(self.SETTINGS['homes'])
  def p(key,day,point):
   return dict(id='upload-'+key,date=f'2019-03-{day:02d}T10:12:00',people=self.names,
               **(dict(lat=point[0],lon=point[1]) if point else {}))
  photos=[p('one',2,self.AWAY),p('two',7,self.FAR),p('family',7,self.HOME)]
  photos.extend(p('third'+str(i),11,self.AWAY) for i in range(4))
  photos.append(p('evening',11,None))
  groups=self.store.auto_groups(photos,'tag',rules=(homes,60,300,True))
  self.assertEqual(sorted(len(g['photoIds']) for g in groups if g['kind']=='trip'),[1,1,4])
  self.assertCountEqual([g['photoIds'] for g in groups if g['kind']=='day'],[['family'],['evening']])

 def test_photos_taken_at_home_gather_in_the_week_of_that_home(self):
  b=self.open();me=[self.ids[1]];week='uploaded-event-week-hometown-2016-03-07'
  for n,day in enumerate(('2016-03-08','2016-03-10')):self.assertEqual(self.send(b,f'h{n}',base.photo_at(11+6*n,day+'T10:00:00',self.HOME))['status'],'ready')
  answer=self.finish(b,{'h0':me,'h1':me});self.assertEqual(self.counts(answer),(2,0,0,0))
  self.assertEqual(answer['events'],[{'id':week,'title':'Hometown · 7–13 March 2016','new':True,'photos':2}])
  made=self.event(week);self.assertEqual((made['kind'],made['place'],made['start'],made['end']),('day','Hometown, Homeland','2016-03-08','2016-03-10'))
  self.assertEqual({tuple(p['people']) for p in made['photos']},{(self.names[1],)})
  # A later import finds the same week, and so does a photo of that week that carries no place.
  later=self.open();self.send(later,'h2',base.photo_at(23,'2016-03-12T09:00:00',self.HOME));self.send(later,'h3',base.photo_at(31,'2016-03-09T09:00:00'))
  answer=self.finish(later,{'h2':me,'h3':[self.ids[2]]})
  self.assertEqual(answer['events'],[{'id':week,'title':'Hometown · 7–13 March 2016','new':False,'photos':2}]);self.assertEqual(len(self.event(week)['photos']),4)
  # A photo of a day that an everyday event at home already covers joins that event.
  third=self.open();self.send(third,'h4',base.photo_at(37,'2015-09-16T09:00:00',self.HOME))
  self.assertEqual(self.finish(third,{'h4':me})['events'],[{'id':'archive-week','title':'Hometown week','new':False,'photos':1}])

 def test_late_away_photo_respects_a_manual_split_on_the_same_day(self):
  first=self.open();me=[self.ids[0]]
  for n in range(2):self.send(first,str(n),base.photo_at(11+6*n,f'2017-05-0{n+1}T12:00:00',self.AWAY))
  self.finish(first,{'0':me,'1':me})
  trip='uploaded-event-trip-2017-05-01-'+first[:8]
  split='uploaded-event-week-evening'
  self.store.move_photos(trip,split,[self.event(trip)['photos'][-1]['id']],title='Evening')
  second=self.open()
  self.send(second,'late',base.photo_at(39,'2017-05-02T13:00:00',self.AWAY))
  self.send(second,'local',base.photo_at(55,'2017-05-02T14:00:00',self.HOME))
  self.finish(second,{'late':me,'local':me})
  self.assertEqual(len(self.event(trip)['photos']),1)
  self.assertEqual(len(self.event(split)['photos']),2)
  self.assertEqual({u.whereabouts(p,*self.store.trip_settings()) for p in self.event(split)['photos']},{'away'})

 def test_photos_taken_away_start_a_trip_and_home_photos_stay_at_home(self):
  b=self.open();traveller,stays=[self.ids[0]],[self.ids[1]];trip='uploaded-event-trip-2017-05-01-'+b[:8];week='uploaded-event-week-hometown-2017-05-01'
  for n in range(3):self.send(b,f't{n}',base.photo_at(11+6*n,f'2017-05-0{n+1}T12:00:00',self.AWAY))
  self.send(b,'home',base.photo_at(37,'2017-05-02T18:00:00',self.HOME))
  self.send(b,'with',base.photo_at(43,'2017-05-02T20:00:00'));self.send(b,'without',base.photo_at(53,'2017-05-03T20:00:00'))   # no place in either
  answer=self.finish(b,{'t0':traveller,'t1':traveller,'t2':traveller,'home':stays,'with':traveller+[self.ids[2]],'without':stays})
  self.assertEqual(self.counts(answer),(6,0,0,0))
  self.assertEqual(sorted(e['photos'] for e in answer['events']),[1,1,1,3])
  self.assertEqual((self.event(trip)['kind'],self.event(week)['kind']),('trip','day'))
  self.assertEqual({u.whereabouts(p,*self.store.trip_settings()) for p in self.event(trip)['photos']},{'away'})
  self.assertEqual(len(self.event(week)['photos']),1)

 def test_a_trip_the_album_has_takes_the_photos_of_its_days_and_the_days_next_to_it(self):
  b=self.open();who=[self.ids[0]]
  self.send(b,'during',base.photo_at(11,'2015-09-12T12:00:00',self.AWAY));self.send(b,'dayafter',base.photo_at(17,'2015-09-16T12:00:00',self.AWAY))
  self.send(b,'bridged',base.photo_at(23,'2015-09-18T12:00:00',(41.0,40.0)))   # one empty day, about 110 km on
  self.send(b,'elsewhere',base.photo_at(31,'2015-09-20T12:00:00',self.FAR))    # one empty day, about 400 km on
  answer=self.finish(b,{k:who for k in ('during','dayafter','bridged','elsewhere')});events={e['id']:e for e in answer['events']}
  self.assertEqual(events.pop('archive-trip'),{'id':'archive-trip','title':'Far city','new':False,'photos':3});self.assertEqual(self.event('archive-trip')['end'],'2015-09-18')
  (ident,other),=events.items();self.assertEqual((other['title'],other['new'],other['photos']),('Farland · 20 September 2015',True,1))
  self.assertEqual(self.event(ident)['kind'],'trip')    # one located frame is enough

 def test_late_photo_joins_the_original_trip_after_a_manual_split(self):
  from unittest.mock import patch
  first=u.dt.datetime(2021,12,5,12,tzinfo=u.dt.timezone.utc)
  delivery=u.dt.datetime(2022,4,5,12,tzinfo=u.dt.timezone.utc)
  traveller=[self.ids[0]]
  with patch.object(u.dt,'datetime',wraps=u.dt.datetime) as clock:
   clock.now.return_value=first
   batch=self.open()
   photos={}
   for day,seed in enumerate((11,17,23),1):
    shot=self.send(batch,f'day{day}',base.photo_at(seed,f'2021-12-0{day}T18:00:00',self.AWAY),rev=first.isoformat())
    photos[shot['id']]='upload-'+shot['file']
   created,=self.finish(batch,{key:traveller for key in photos})['events']
   trip=created['id']
   self.assertEqual((self.event(trip)['kind'],created['photos']),('trip',3))

   # The family gives the evening of day two its own card.
   split='uploaded-event-lantern-walk'
   moved=self.store.move_photos(trip,split,[photos['day2']],title='Lantern walk')
   self.assertEqual((moved['moved'],moved['sourceLeft']),(1,2))
   before={e['id'] for e in self.store.events()}

   # Another library delivers a morning shot from the same day four months later.
   clock.now.return_value=delivery
   later=self.open('LIB-2')
   taken='2021-12-02T09:00:00'
   late=self.send(later,'morning',base.photo_at(31,taken,self.AWAY),rev=delivery.isoformat())
   late_id='upload-'+late['file']
   answer=self.finish(later,{'morning':traveller})

  self.assertEqual(self.store.batch(later)['created'],delivery.isoformat())
  self.assertEqual(answer['events'],[{'id':trip,'title':created['title'],'new':False,'photos':1}])
  self.assertEqual({e['id'] for e in self.store.events()},before)
  event=self.event(trip)
  self.assertEqual((event['kind'],event['start'],event['end']),('trip','2021-12-01','2021-12-03'))
  self.assertCountEqual([p['id'] for p in event['photos']],[photos['day1'],late_id,photos['day3']])
  self.assertEqual(next(p['date'] for p in event['photos'] if p['id']==late_id),taken)
  walk=self.event(split)
  self.assertEqual((walk['title'],[p['id'] for p in walk['photos']]),('Lantern walk',[photos['day2']]))
  years={y['year']:y for y in self.store.catalog()['years']}
  self.assertNotIn('2022',years)
  self.assertEqual((years['2021']['events'],years['2021']['photos']),(2,4))

 def test_what_needs_a_look_waits_and_the_counts_always_add_up(self):
  b=self.open();me=[self.ids[1]];a=base.photo_at(11,'2018-06-01T10:00:00',self.HOME)
  self.send(b,'good',a);self.send(b,'twice',a);self.send(b,'alike',frame(a))
  self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT;self.send(b,'paper',base.photo_at(23,'2018-06-02T10:00:00',self.HOME));self.store.ocr_function=NOT_A_DOCUMENT
  self.send(b,'broken',b'not a picture');self.send(b,'undated',base.photo(7,False))
  self.assertEqual({f['id']:f['status'] for f in self.store.sender_view(b)['files']},{'good':'ready','twice':'duplicate','alike':'similar','paper':'document','broken':'error','undated':'ready'})
  asked={k:me for k in ('good','twice','alike','paper','broken','undated','never-sent')};total=self.store.catalog()['totalPhotos']
  answer=self.finish(b,asked);self.assertEqual(self.counts(answer),(2,1,2,2));self.assertEqual(sum(self.counts(answer)),len(asked))
  state={f['id']:f for f in self.store.sender_view(b)['files']}
  # The two that wait are on the parents' list, with the people the app named. The undated one keeps its original.
  self.assertEqual(sorted(i['id'] for i in self.store.held({})),sorted([state['alike']['file'],state['paper']['file']]))
  self.assertEqual((state['alike']['members'],state['paper']['members'],state['undated']['status']),(me,me,'published'))
  self.assertIsNotNone(self.store.original(state['undated']['file']))
  self.assertTrue((self.store.root/'images'/(state['undated']['file']+'-full.jpg')).exists())
  self.assertEqual(self.store.catalog()['totalPhotos'],total+2)
  # Asking again changes nothing and answers the same.
  self.assertEqual(self.finish(b,asked),answer);self.assertEqual(self.store.catalog()['totalPhotos'],total+2)
  # The app may ask about some of them only: the counts are about what it asked.
  self.assertEqual(self.counts(self.finish(b,{'good':me,'never-sent':me})),(1,0,0,1))

 def test_what_the_library_says_about_a_photo_fills_gaps_only(self):
  b=self.open()
  bare=self.send(b,'bare',base.photo(7,False),taken='2020-02-04T10:00:00Z',location='10.0,10.0')
  self.assertEqual((bare['status'],bare['date'],bare['lat'],bare['lon'],bare['dateFrom'],bare['placeFrom']),('ready','2020-02-04T10:00:00',10.0,10.0,'sender','sender'))
  own=self.send(b,'own',base.photo_at(17,'2020-02-05T09:00:00',self.HOME),taken='1999-01-01T00:00:00+02:00',location='40.0,40.0')
  self.assertEqual((own['date'],own['lat'],own.get('dateFrom'),own.get('placeFrom')),('2020-02-05T09:00:00',10.0,None,None))
  # Time and place then live with the photo only: the note beside the file keeps the source id and edit time.
  with self.store.connect() as con:self.assertEqual({tuple(r) for r in con.execute('SELECT asset,taken,lat,lon FROM upload_hints')},{('bare/L0/001',None,None,None),('own/L0/001',None,None,None)})
  answer=self.finish(b,{'bare':[self.ids[1]],'own':[self.ids[1]]})
  self.assertEqual(answer['events'],[{'id':'uploaded-event-week-hometown-2020-02-03','title':'Hometown · 3–9 February 2020','new':True,'photos':2}])

 def test_details_sent_with_a_file_are_checked(self):
  self.assertEqual(clean_hints(None,None,None,None),{})
  self.assertEqual(clean_hints('AB-1/L0/001','2021-05-05T13:00:00.5+03:00','2021-05-04T23:30:00+03:00','-12.5,130.25'),{'asset':'AB-1/L0/001','rev':'2021-05-05T10:00:00.500000Z','taken':'2021-05-04T23:30:00','lat':-12.5,'lon':130.25})
  self.assertEqual(clean_hints('a','2021-05-05T10:00:00Z')['rev'],clean_hints('a','2021-05-05T10:00:00.000Z')['rev'])
  for bad in (('a',None),(None,'2021-05-05T10:00:00Z'),('a b','2021-05-05T10:00:00Z'),('a','5 May 2021'),('a','2021-05-05T10:00:00Z','noon'),('a','2021-05-05T10:00:00Z',None,'91,0'),('a','2021-05-05T10:00:00Z',None,'10'),('a','2021-05-05T10:00:00Z',None,'nan,nan'),('x'*201,'2021-05-05T10:00:00Z')):
   with self.assertRaises(ValueError,msg=bad):clean_hints(*bad)
  self.assertEqual((span(u.dt.date(2026,12,7),u.dt.date(2026,12,13)),span(u.dt.date(2026,6,29),u.dt.date(2026,7,5)),span(u.dt.date(2026,12,28),u.dt.date(2027,1,3)),span(u.dt.date(2026,3,1),u.dt.date(2026,3,1))),
   ('7–13 December 2026','29 June — 5 July 2026','28 December 2026 — 3 January 2027','1 March 2026'))

 def test_the_album_knows_what_a_library_sent_once_its_batch_is_finished(self):
  b=self.open();me=[self.ids[1]];sent='2021-05-05T10:00:00Z'
  self.send(b,'one',base.photo_at(11,'2018-06-01T10:00:00',self.HOME),asset='ONE/L0/001',rev=sent);self.send(b,'bad',b'not a picture',asset='BAD/L0/001',rev=sent)
  def ask(rev=sent,library='LIB-1',source='apple-photos'):return self.store.known({'source':source,'library':library,'photos':[{'id':i+'/L0/001','rev':rev} for i in ('ONE','BAD','NEVER')]})['known']
  self.assertEqual(ask(),[])      # received but not finished: the app sends it again
  self.finish(b,{'one':me,'bad':me})
  self.assertEqual(ask(),['ONE/L0/001']);self.assertEqual(ask('2021-05-05T10:00:00.000Z'),['ONE/L0/001']);self.assertEqual(ask('2021-05-05T13:00:00+03:00'),['ONE/L0/001'])
  self.assertEqual(ask('2020-01-01T00:00:00Z'),['ONE/L0/001'])     # the album has a newer edit than the one asked about
  self.assertEqual(ask('2021-05-05T10:00:01Z'),[])                 # edited since: not known, so it is sent again
  self.assertEqual(ask(library='LIB-2'),[]);self.assertEqual(ask(source='google-photos'),[])
  for bad in ({'source':'apple-photos','library':'LIB-1','photos':[{'id':'x','rev':'yesterday'}]},{'source':'apple-photos','library':'LIB-1','photos':[{'id':'x','rev':sent}]*2001},{'source':'apple-photos','photos':[]},{'source':'apple-photos','library':'LIB-1','photos':[{'id':'','rev':sent}]}):
   with self.assertRaises(ValueError):self.store.known(bad)

 def test_an_import_that_was_never_finished_does_not_swallow_its_photos(self):
  a=base.photo_at(11,'2018-06-01T10:00:00',self.HOME);first=self.open();self.send(first,'x',a)    # read by the album; then the app was removed
  b=self.open();self.assertEqual(self.send(b,'again',a)['status'],'duplicate')
  answer=self.finish(b,{'again':[self.ids[1]]});self.assertEqual(self.counts(answer),(1,0,0,0))
  self.assertEqual([(f['id'],f['status']) for f in self.store.sender_view(first)['files']],[('x','duplicate')])
  self.assertEqual([f['status'] for f in self.store.sender_view(b)['files']],['published'])
  self.assertEqual(self.counts(self.finish(first,{'x':[self.ids[1]]})),(0,1,0,0))
  self.assertEqual(self.store.known({'source':'apple-photos','library':'LIB-1','photos':[{'id':'x/L0/001','rev':'2021-05-05T10:00:00Z' } ]})['known'],['x/L0/001'])
  self.assertEqual(self.store.known({'source':'apple-photos','library':'LIB-1','photos':[{'id':'again/L0/001','rev':'2021-05-05T10:00:00Z'}]})['known'],['again/L0/001'])

 def test_an_extra_pet_holds_an_adopted_original_without_the_finish_marker(self):
  earlier=self.open('First');current=self.open('Next')
  data=base.photo_at(41,'2024-06-11T08:30:00')
  self.send(earlier,'old',data)
  self.store.receive(current,'new','extra.jpg',io.BytesIO(data),len(data),{'petFound':True})
  self.store.process_one();base.checked(self.store,current)
  for _ in range(2):
   result=self.finish(current,{'new':[self.ids[0]]})
   self.assertEqual((result['added'],result['waiting']),(0,1))
  card,=self.store.held({})
  self.assertTrue(card['petFound'])
  self.assertEqual((card['group'],card['batch']),('unsure',current))

 def test_a_pet_photo_needs_no_person_and_everything_else_is_checked(self):
  b=self.open();self.send(b,'cat',base.photo_at(11,'2018-06-01T10:00:00',self.HOME));who=self.ids[0]
  for bad in ([{'id':'cat','members':[],'pet':False}],[{'id':'cat','members':['nobody'],'pet':False}],[{'id':'cat','members':[who,who],'pet':False}],[{'id':'cat/','members':[who],'pet':False}],[{'id':'cat','members':[who],'pet':'yes'}],[{'id':'cat','members':[who],'pet':False}]*2,'cat'):
   with self.assertRaises(ValueError,msg=bad):self.store.import_finish(b,{'photos':bad})
  with self.assertRaises(LookupError):self.store.import_finish('0'*32,{'photos':[]})
  page=self.store.create({'title':'From the upload page'})['id']
  with self.assertRaises(LookupError):self.store.import_finish(page,{'photos':[]})      # that batch is published on the upload page
  self.assertEqual([x['id'] for x in self.store.list_batches()],[page])                 # and the upload page lists only its own
  waiting=self.open();content=base.photo_at(17,'2018-06-02T10:00:00',self.HOME);self.store.receive(waiting,'q','q.jpg',io.BytesIO(content),len(content))
  with self.assertRaises(ValueError):self.store.import_finish(waiting,{'photos':[{'id':'q','members':[who],'pet':False}]})      # not checked yet
  self.assertEqual(self.counts(self.store.import_finish(b,{'photos':[{'id':'cat','members':[],'pet':True}]})),(1,0,0,0))
  shown=[p for e in self.store.events() for p in e['photos'] if p.get('pet')];self.assertEqual([p['people'] for p in shown],[[]])

 def test_where_no_home_is_known_photos_go_by_day_and_place(self):
  u.save_homes(self.db,{'homes':[{**self.SETTINGS['homes'][0],'from':'2000-01-01','until':'2009-12-31'}],'grouping':{'awayKm':60}})
  b=self.open();me=[self.ids[0]]
  self.send(b,'near',base.photo_at(11,'2015-09-12T12:00:00',self.AWAY))                      # the archive trip has photos of that day right there
  self.send(b,'d1',base.photo_at(17,'2015-10-01T12:00:00',self.FAR));self.send(b,'d2',base.photo_at(23,'2015-10-02T12:00:00',self.FAR))
  self.send(b,'nowhere',base.photo_at(31,'2015-11-11T12:00:00'))
  answer=self.finish(b,{k:me for k in ('near','d1','d2','nowhere')});self.assertEqual(self.counts(answer),(4,0,0,0))
  self.assertEqual(sorted((e['title'],e['new'],e['photos']) for e in answer['events']),[('Family day · 11 November 2015',True,1),('Far city',False,1),('Farland · 1–2 October 2015',True,2)])

 def test_without_weekly_groups_a_day_at_home_is_its_own_event(self):
  u.save_homes(self.db,{**self.SETTINGS,'grouping':{'awayKm':60,'weeklyHomeGroups':False}});self.assertEqual(self.store.group_settings(),(300.0,False))
  b=self.open();me=[self.ids[1]];self.send(b,'a',base.photo_at(11,'2016-03-08T10:00:00',self.HOME));self.send(b,'b',base.photo_at(17,'2016-03-10T10:00:00',self.HOME))
  self.assertEqual(sorted((e['title'],e['photos']) for e in self.finish(b,{'a':me,'b':me})['events']),[('Hometown · 10 March 2016',1),('Hometown · 8 March 2016',1)])
  for bad in ({'bridgeKm':'far'},{'weeklyHomeGroups':'yes'}):
   with self.assertRaises(ValueError):u.save_homes(self.db,{**self.SETTINGS,'grouping':{'awayKm':60,**bad}})

class ProcessingProgressTests(unittest.TestCase):
 def test_admin_counts_only_open_photos_once_per_stage(self):
  import sqlite3
  from types import SimpleNamespace
  from hosting import import_queue as queue
  db=sqlite3.connect(':memory:');self.addCleanup(db.close)
  queue.initialize(db)
  db.executescript("""
   CREATE TABLE upload_files(id,batch,status);
   CREATE TABLE processing_item(job,position,photo);
   CREATE TABLE processing_job(id,module,state,cursor,total,resume_after,kind);
   INSERT INTO upload_files VALUES ('one','box','published'),('two','box','similar'),('three','box','document'),('four','box','error');
  """)
  store=SimpleNamespace(processing_rates=queue.Throughput())
  def state():return queue.processing_status(db,store)
  # Four completed passes must not be reported as four times as many photos.
  for job,mod in enumerate(('covers','covers','covers','covers','faces','nudity','documents','series')):
   db.execute("INSERT INTO processing_job VALUES (?,?,'done',2,2,0,'run')",(job,mod))
   db.executemany("INSERT INTO processing_item VALUES (?,?,?)",[(job,0,'a'),(job,1,'b')])
  db.execute("INSERT INTO processing_job VALUES (9,'faces','stale',1,2,0,'run')")
  s=state()
  self.assertEqual((s['state'],s['stages'],s['waitingReview'],s['fileErrors']),('complete',[],2,1))
  # The same two pictures appear in overlapping training and import passes.
  for job,mod in enumerate(('covers','nudity','faces','series','documents'),10):
   db.execute("INSERT INTO processing_job VALUES (?,?,'working',2,3,0,'index-new')",(job,mod))
   db.execute("INSERT INTO processing_job VALUES (?,?,'queued',1,2,0,'rescore-all')",(job+10,mod))
   db.executemany("INSERT INTO processing_item VALUES (?,?,?)",[(job,0,'a'),(job,1,'b'),(job,2,'c'),(job+10,0,'a'),(job+10,1,'b')])
   store.processing_rates.record(mod,1,2)
  s=state()
  self.assertEqual([(i['done'],i['total']) for i in s['stages']],[(1,3)]*5)
  self.assertEqual(s['secondsRemaining'],20)
  db.execute("UPDATE processing_job SET state='done',cursor=total WHERE id>=10")
  self.assertEqual(state()['stages'],[])
  self.assertEqual(state()['state'],'complete')

 def test_only_my_work_counts_and_no_guesses_on_restart_or_failure(self):
  import sqlite3
  from types import SimpleNamespace
  from hosting import import_queue as queue
  db=sqlite3.connect(':memory:');self.addCleanup(db.close)
  queue.initialize(db)
  db.executescript("""
   CREATE TABLE upload_files(id,batch,status);
   CREATE TABLE processing_item(job,position,photo);
   CREATE TABLE processing_job(id,module,state,cursor,total,resume_after,kind);
   INSERT INTO import_dispatch(batch,run,digest,amount,result) VALUES ('first','a','-',2,'{}'),('other','b','-',1,'{}');
   INSERT INTO upload_files VALUES ('one','first','ready'),('two','first','ready'),('three','other','ready');
   INSERT INTO processing_item VALUES (7,0,'upload-one'),(7,1,'upload-three'),(7,2,'upload-two'),(8,0,'upload-three');
   INSERT INTO processing_job VALUES (7,'faces','working',1,3,0,'index-new'),(8,'series','queued',0,1,0,'index-new');
  """)
  store=SimpleNamespace(processing_rates=queue.Throughput())
  def state(run=None):return queue.processing_status(db,store,run)
  self.assertEqual(state('a')['state'],'processing')
  self.assertIsNone(state('a')['secondsRemaining'])
  store.processing_rates.record('faces',2,14)
  self.assertEqual(state('a')['secondsRemaining'],7)
  self.assertIsNone(state()['secondsRemaining'])
  store.processing_rates.record('series',1,4)
  self.assertEqual(state()['secondsRemaining'],18)
  db.execute("UPDATE processing_job SET state='queued',resume_after=? WHERE id=7",(time.time()+30,))
  self.assertIsNone(state('a')['secondsRemaining'])
  db.execute("UPDATE processing_job SET state='done',cursor=total WHERE id=7")
  db.execute("UPDATE processing_job SET state='failed' WHERE id=8")
  self.assertEqual(state('a')['state'],'complete')
  self.assertEqual(state()['state'],'attention')
  self.assertEqual(state('b')['state'],'attention')
  db.execute("UPDATE processing_job SET state='stale' WHERE id=8")
  self.assertEqual(state()['state'],'complete')
  db.execute("INSERT INTO import_runs VALUES('c','lib','source',123,0)")
  self.assertTrue(state()['receiving'])
  self.assertEqual(state()['state'],'processing')

 def test_sanitized_processing_and_dispatch_failure_reasons_never_leak_private_details(self):
  import sqlite3,subprocess
  from contextlib import closing
  from hosting import import_queue as queue,processing as q,processing_backup
  from hosting.shared_edits import Store,SCHEMA_VERSION
  class NeverLeakCustomError(Exception):pass
  cases=[
   (TimeoutError('/Users/NEVER_LEAK/photo-1.jpg'),('timeout','TimeoutError')),
   (subprocess.TimeoutExpired(['worker','/Users/NEVER_LEAK'],9),('timeout','TimeoutExpired')),
   (sqlite3.OperationalError('database is locked: NEVER_LEAK'),('database_locked','OperationalError')),
   (sqlite3.OperationalError('database table is busy: NEVER_LEAK'),('database_locked','OperationalError')),
   (sqlite3.OperationalError('no such column: NEVER_LEAK'),('database_error','OperationalError')),
   (sqlite3.IntegrityError('UNIQUE constraint failed: NEVER_LEAK'),('database_error','IntegrityError')),
   (FileNotFoundError('/Users/NEVER_LEAK/missing.jpg'),('missing_file','FileNotFoundError')),
   (PermissionError('/Users/NEVER_LEAK/secret.jpg'),('permission_denied','PermissionError')),
   (OSError(28,'No space left on /Users/NEVER_LEAK'),('storage_io','OSError')),
   (RuntimeError('reader failed on photo NEVER_LEAK'),('worker_unavailable','RuntimeError')),
   (subprocess.CalledProcessError(1,['worker','NEVER_LEAK']),('worker_unavailable','CalledProcessError')),
   (MemoryError('NEVER_LEAK'),('memory_limit','MemoryError')),
   (ValueError('bad vector for NEVER_LEAK'),('invalid_data','ValueError')),
   (KeyError('NEVER_LEAK'),('invalid_data','KeyError')),
   (IndexError('NEVER_LEAK'),('invalid_data','IndexError')),
   (TypeError('NEVER_LEAK'),('invalid_data','TypeError')),
   (ZeroDivisionError('NEVER_LEAK'),('invalid_data','ZeroDivisionError')),
   (json.JSONDecodeError('NEVER_LEAK','NEVER_LEAK',0),('invalid_data','JSONDecodeError')),
   (NeverLeakCustomError('NEVER_LEAK'),('unexpected_error','Exception')),
  ]
  for exc,expected in cases:
   self.assertEqual(q.classify_exception(exc),expected)
   self.assertNotIn('NEVER_LEAK',str(expected))
  self.assertEqual(queue.classify_dispatch_exception(
   ValueError('The list of family members has changed. Connect to the album again')),('member_changed','ValueError'))
  self.assertEqual(queue.classify_dispatch_exception(u.TripDoubt({'NEVER_LEAK':'NEVER_LEAK'})),('trip_conflict','TripDoubt'))

  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
   root=Path(folder)
   store=Store(root,root/'edits.sqlite3')
   with closing(store.connect()) as db:
    self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
    baseline_proof=processing_backup.proof(db)
    # Simulate an existing Schema 17 database before processing_error existed, with a pre-upgrade failed row.
    with db:
     db.execute('DROP TABLE processing_error')
     db.execute('BEGIN IMMEDIATE')
     legacy=q.enqueue(db,'index-new','documents','legacy-fail','v1',['photo-1'])
     db.execute("UPDATE processing_job SET state='failed',attempts=3 WHERE id=?",(legacy,))
    pre_read=q.progress(db,{})
    self.assertEqual(pre_read['failures'],[{
     'module':'documents','kind':'index-new','code':'unknown','errorType':'Unknown',
     'at':0,'cursor':0,'total':1,'attempts':3}])
    self.assertFalse(q._has_error_table(db))

    # Recording failures recreates processing_error lazily, preserves proof(), and never stores raw messages.
    for idx,(module,exc,code,etype) in enumerate([
     ('nudity',TimeoutError('/Users/NEVER_LEAK/nudity.jpg'),'timeout','TimeoutError'),
     ('faces',FileNotFoundError('/Users/NEVER_LEAK/face.jpg'),'missing_file','FileNotFoundError'),
     ('documents',sqlite3.OperationalError('database is locked NEVER_LEAK'),'database_locked','OperationalError'),
     ('faces',ValueError('NEVER_LEAK embedding'),'invalid_data','ValueError'),
    ]):
     with db:
      db.execute('BEGIN IMMEDIATE')
      job=q.enqueue(db,'run',module,f'err-{idx}','v1',['photo-1'])
     def broken(part,err=exc):raise err
     self.assertFalse(q.work(db,{('run',module):broken},admission=False))
     # Durable even on the first failed attempt while queued for retry.
     self.assertEqual(db.execute('SELECT code,error_type FROM processing_error WHERE job=?',(job,)).fetchone(),(code,etype))
     for _ in range(2):self.assertFalse(q.work(db,{('run',module):broken},admission=False))

    # Lease expiry in take() and deadline expiry in expired() record lease_expired.
    with db:
     db.execute('BEGIN IMMEDIATE')
     exp_take=q.enqueue(db,'rescore-all','documents','lease-take','v1',['photo-1'])
     exp_dead=q.enqueue(db,'rescore-all','nudity','lease-deadline','v1',['photo-1'])
    for step in range(3):
     t=1000+step*500
     self.assertIsNotNone(q.take(db,{('rescore-all','documents')},clock=t,admission=False))
     self.assertIsNone(q.take(db,{('rescore-all','faces')},clock=t+q.LEASE+1,admission=False))
    for step in range(3):
     t=5000+step*1000
     part=q.take(db,{('rescore-all','nudity')},clock=t,admission=False)
     self.assertFalse(q.renew(db,part,clock=t+q.MAX_SECONDS+1))
    self.assertEqual(db.execute('SELECT code,error_type FROM processing_error WHERE job=?',(exp_take,)).fetchone(),
                     ('lease_expired','TimeoutError'))
    self.assertEqual(db.execute('SELECT code,error_type FROM processing_error WHERE job=?',(exp_dead,)).fetchone(),
                     ('lease_expired','TimeoutError'))

    # Concurrent event edits on series/covers record input_conflict after 3 conflicts.
    for mod in ('series','covers'):
     with db:
      db.execute('BEGIN IMMEDIATE')
      cjob=q.enqueue(db,'rescore-all',mod,f'conflict-{mod}','v1',['photo-1'])
     def conflicting(part):
      with db:db.execute("INSERT OR REPLACE INTO event_cover_vote(event,photo,delta,actor) VALUES('ev','photo-1','{}','admin')")
      return lambda conn:None
     for _ in range(3):self.assertFalse(q.work(db,{('rescore-all',mod):conflicting},admission=False))
     self.assertEqual(db.execute('SELECT code,error_type FROM processing_error WHERE job=?',(cjob,)).fetchone(),
                      ('input_conflict','ConcurrentEdit'))

    # Recovery after transient error clears processing_error.
    with db:
     db.execute('BEGIN IMMEDIATE')
     transient=q.enqueue(db,'index-new','covers','transient-ok','v1',['photo-1'])
    self.assertFalse(q.work(db,{'covers':lambda part:(_ for _ in ()).throw(RuntimeError('NEVER_LEAK'))},admission=False))
    self.assertIsNotNone(db.execute('SELECT 1 FROM processing_error WHERE job=?',(transient,)).fetchone())
    self.assertTrue(q.work(db,{'covers':lambda part:lambda conn:None},admission=False))
    self.assertIsNone(db.execute('SELECT 1 FROM processing_error WHERE job=?',(transient,)).fetchone())

    # Legacy failed row still reports unknown alongside classified rows, and zero NEVER_LEAK text exists anywhere.
    summary=q.progress(db,{})
    by_code={item['code']:item for item in summary['failures']}
    for expected in ('unknown','timeout','missing_file','database_locked','invalid_data','lease_expired','input_conflict'):
     self.assertIn(expected,by_code)
    dump='\n'.join(db.iterdump())
    self.assertNotIn('NEVER_LEAK',dump)
    self.assertNotIn('NEVER_LEAK',json.dumps(summary))
    self.assertNotIn('photo-1',json.dumps(summary))

    # Explicit retry clears processing_error rows; proof() ignores transient processing_error rows completely.
    with db:
     db.execute('DELETE FROM event_cover_vote')
     db.execute('DELETE FROM processing_error')
     db.execute('DELETE FROM processing_job WHERE id!=?',(legacy,))
     db.execute("UPDATE processing_job SET state='done',cursor=1,attempts=0 WHERE id=?",(legacy,))
     db.execute('DELETE FROM processing_item WHERE job!=?',(legacy,))
    with db:
     db.execute('BEGIN IMMEDIATE')
     rjob=q.enqueue(db,'index-new','nudity','retry-clean','v1',['photo-1'])
    for _ in range(3):
     self.assertFalse(q.work(db,{'nudity':lambda part:(_ for _ in ()).throw(PermissionError('/NEVER_LEAK'))},admission=False))
    before_clear=processing_backup.proof(db)
    rev=q.progress(db,{})['revision']
    with db:self.assertEqual(q.retry(db,'admin',{'revision':rev,'retry':'r-1'}),{'ok':True,'retried':1})
    self.assertEqual(db.execute('SELECT count(*) FROM processing_error').fetchone()[0],0)
    with db:db.execute('DELETE FROM training_receipt');db.execute("DELETE FROM settings WHERE key='processing.retry'")
    self.assertEqual(processing_backup.proof(db),before_clear)
    self.assertTrue(q.work(db,{'nudity':lambda part:lambda conn:None},admission=False))
    self.assertNotIn('failures',q.progress(db,{}))

    # Bare finish(..., None) records worker_failed; invalidate() removes stale error rows and carries survivor reason.
    with db:
     db.execute('BEGIN IMMEDIATE')
     bjob=q.enqueue(db,'index-new','documents','bare-fail','v1',['photo-1','photo-2'])
    for _ in range(3):
     self.assertFalse(q.finish(db,q.take(db,{'documents'},admission=False),None))
    self.assertEqual(db.execute('SELECT code,error_type FROM processing_error WHERE job=?',(bjob,)).fetchone(),
                     ('worker_failed','Exception'))
    with db:q.invalidate(db,['photo-2'])
    self.assertIsNone(db.execute('SELECT 1 FROM processing_error WHERE job=?',(bjob,)).fetchone())
    survivor,=q.failures(db)
    self.assertEqual((survivor['module'],survivor['code'],survivor['total']),('documents','worker_failed',1))
    with db:q.invalidate(db,['photo-1'])
    self.assertEqual(db.execute('SELECT count(*) FROM processing_error').fetchone()[0],0)

    # restored() clears processing_error for working jobs reset to queued.
    with db:
     db.execute('BEGIN IMMEDIATE')
     wjob=q.enqueue(db,'index-new','faces','working-restore','v1',['photo-1'])
    self.assertFalse(q.work(db,{'faces':lambda part:(_ for _ in ()).throw(MemoryError('NEVER_LEAK'))},admission=False))
    self.assertIsNotNone(q.take(db,{'faces'},admission=False))
    self.assertEqual(db.execute('SELECT count(*) FROM processing_error WHERE job=?',(wjob,)).fetchone()[0],1)
    with db:q.restored(db)
    self.assertEqual(db.execute('SELECT count(*) FROM processing_error WHERE job=?',(wjob,)).fetchone()[0],0)
    _ = baseline_proof


class ImportHTTPTests(unittest.TestCase):
 """The same album behind its web service, as an import app reaches it."""
 HOME=ImportTests.HOME;AWAY=ImportTests.AWAY;SETTINGS=ImportTests.SETTINGS
 def setUp(self):
  ImportTests.setUp(self);self.store.close()
  ImportHTTPTests.startServer(self)
 def startServer(self):
  self.server=serve(self.web,self.db,0,uploads=True);self.store=self.server.uploads;self.store.available=True;self.store.ocr_function=NOT_A_DOCUMENT
  self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
  for _ in range(200):
   if self.store.index_ready:break
   time.sleep(.05)
  self.assertTrue(self.store.index_ready)
 def tearDownServer(self):
  self.server.shutdown();self.server.server_close();self.store.close();self.thread.join()
 def tearDown(self):ImportHTTPTests.tearDownServer(self);self.tmp.cleanup()
 req=base.HTTPUploadTests.req
 def get(self,path,payload=None,**kw):
  status,body=self.req(path,payload,**kw);return status,json.loads(body)
 def checked(self,batch):
  """The batch as its sender sees it, once the album has checked every file."""
  for _ in range(300):
   files=self.get('/api/uploads/batches/'+batch)[1]['files']
   if not any(f['status'] in ('queued','processing') for f in files):return files
   time.sleep(.05)
  self.fail('files were not checked in time')
 def put(self,batch,upload,content,**headers):
  sent={'Content-Type':'application/octet-stream','X-Upload-Id':upload,'X-File-Name':upload.replace('-','%2D')+'%2Ejpg','X-Source-Id':upload+'/L0/001','X-Source-Rev':'2021-05-05T10:00:00Z',**headers}
  status,body=self.req(f'/api/uploads/batches/{batch}/files',body=content,headers=sent);self.checked(batch);return status,json.loads(body)

 def test_background_import_disconnect_restart_and_private_receipt(self):
  info=self.get('/api/import/info')[1];self.assertTrue(info['backgroundImport'])
  member=info['members'][0]['id'];path='/api/import/batches';token='a'*32
  spec={'source':'apple-photos','library':'TestBox'}
  # Simulate a busy reader. The sender must be able to hand off a second
  # batch and then disappear without either check having finished.
  self.store.process_one=lambda:False
  batches=[]
  for key,seed in [('first',18),('second',41)]:
   b=self.get(path,spec)[1]['id'];batches.append(b)
   headers={'X-Upload-Id':key,'X-File-Name':key+'.jpg','Content-Type':'application/octet-stream'}
   if seed==41:headers['X-Pet-Found']='1'
   self.assertEqual(self.req('/api/uploads/batches/'+b+'/files',body=base.photo_at(seed,'2024-06-11T08:30:00'),headers=headers)[0],202)
   route=path+'/'+b+'/queue'
   photos=[{'id':key,'members':[member]}]
   for invalid in [[],photos*2,[dict(photos[0],id='extra')],[dict(photos[0],members=['bogus'])]]:
    self.assertEqual(self.get(route,{'run':token,'photos':invalid})[0],400)
   for _ in range(2):
    self.assertEqual(self.get(route,{'run':token,'photos':photos}),(202,{'accepted':1}))
   self.assertEqual(self.get(route,{'run':'b'*32,'photos':photos})[0],400)
   self.assertEqual(self.get(route,{'run':token,'photos':[dict(photos[0],pet=True)]})[0],400)
   self.assertEqual(self.get(path+'/'+b+'/finish',{'photos':photos})[0],400)
   self.assertEqual(self.req('/api/uploads/batches/'+b+'/files',body=b'bad',headers=headers)[0],400)
  status='/api/import/runs/status'
  self.assertIn(self.req('/api/admin/imports/progress')[0],(401,403))
  self.assertEqual(self.get(status,{'run':'b'*32})[0],404)
  self.assertEqual(self.get(status,{'run':token,'seal':1})[0],400)
  self.assertEqual(self.get(status,{'run':token})[1]['state'],'receiving')
  for _ in range(2):
   reply=self.get(status,{'run':token,'seal':2})[1]
   self.assertEqual((reply['state'],reply['checked'],reply['total']),('processing',0,2))
  self.tearDownServer()
  self.startServer()
  # No calls from the app. Only the server worker completes the handoff.
  for _ in range(320):
   runs=self.server.admin.import_history()['background']
   if runs[0]['state']=='complete':break
   time.sleep(.05)
  self.assertEqual(runs[0]['state'],'complete',runs)
  self.assertNotIn(token,str(runs))
  self.assertTrue(all(b not in str(runs) for b in batches))
  result=self.get(status,{'run':token})[1]
  self.assertEqual((result['total'],result['checked'],result['added'],result['waiting']),(2,2,1,1))
  self.assertEqual(self.get(route,{'run':token,'photos':photos}),(202,{'accepted':1}))
  self.assertEqual(self.get(status,{'run':token})[1],result)
  self.assertTrue(info['processingProgress'])
  self.assertNotIn('processing',result)
  self.assertEqual(self.get(status,{'run':token,'includeProcessing':1})[0],400)
  extended=self.get(status,{'run':token,'includeProcessing':True})[1]
  progress=extended.pop('processing')
  self.assertEqual(extended,result)
  self.assertEqual(set(progress),{'state','stages','secondsRemaining'})
  self.assertEqual({s['module'] for s in progress['stages']},{'documents','nudity','faces','series','covers'})
  for stage in progress['stages']:
   self.assertEqual(set(stage),{'module','done','total','failed','active'})
  with self.store.connect() as db:
   self.assertEqual(db.execute('SELECT count(*) FROM import_dispatch WHERE manifest IS NULL').fetchone()[0],2)
  db.close()

 def test_admin_endpoints_and_blocked_dispatch_expose_only_sanitized_failure_reasons(self):
  from contextlib import closing
  from unittest.mock import patch
  from hosting import shared_edits
  info=self.get('/api/import/info')[1]
  member=info['members'][0]['id']
  token='d'*32
  b1=self.get('/api/import/batches',{'source':'apple-photos','library':'TestBox'})[1]['id']
  b2=self.get('/api/import/batches',{'source':'apple-photos','library':'TestBox'})[1]['id']
  b3=self.get('/api/import/batches',{'source':'apple-photos','library':'TestBox'})[1]['id']
  self.assertEqual(self.put(b1,'one',base.photo_at(18,'2024-06-11T08:30:00'))[0],202)
  self.assertEqual(self.put(b2,'two',base.photo_at(29,'2024-06-12T08:30:00'))[0],202)
  self.assertEqual(self.put(b3,'three',base.photo_at(37,'2024-06-13T08:30:00'))[0],202)
  # Queue all three batches while pausing the background loop until we step dispatch explicitly.
  with self.store.lock:
   self.store.available=False
  self.assertEqual(self.get(f'/api/import/batches/{b1}/queue',{'run':token,'photos':[{'id':'one','members':[member]}]})[0],202)
  self.assertEqual(self.get(f'/api/import/batches/{b2}/queue',{'run':token,'photos':[{'id':'two','members':[member]}]})[0],202)
  self.assertEqual(self.get(f'/api/import/batches/{b3}/queue',{'run':token,'photos':[{'id':'three','members':[member]}]})[0],202)
  self.assertEqual(self.get('/api/import/runs/status',{'run':token,'seal':3})[0],200)

  dispatch=self.store.dispatch
  calls={'n':0}
  def flaky(batch,manifest,dispatched=False):
   calls['n']+=1
   if batch==b1 and calls['n']==1:
    raise OSError('Temporary disk hiccup on /Users/NEVER_LEAK')
   if batch==b1:
    return self.store.import_finish(batch,manifest,dispatched=dispatched)
   if batch==b3:
    raise ValueError('The list of family members has changed. Connect to the album again (NEVER_LEAK)')
   raise u.TripDoubt({'NEVER_LEAK_PHOTO':'NEVER_LEAK_PERSON'})
  # First batch fails once (recording storage_io), then succeeds (clearing its import_dispatch_error row).
  with patch.object(dispatch.time,'time',return_value=2000):self.assertTrue(dispatch.step(self.store,flaky))
  with closing(self.store.connect()) as db:
   self.assertEqual(tuple(db.execute('SELECT code,error_type FROM import_dispatch_error WHERE batch=?',(b1,)).fetchone()),
                    ('storage_io','OSError'))
  # Force the published photo's documents stage to fail with a private path before the worker finishes it.
  self.store.processing_handlers['documents']=lambda part:(_ for _ in ()).throw(
   FileNotFoundError('/Users/NEVER_LEAK/originals/secret-id.jpg'))
  with patch.object(dispatch.time,'time',return_value=2010):self.assertTrue(dispatch.step(self.store,flaky))
  with closing(self.store.connect()) as db:
   self.assertIsNone(db.execute('SELECT 1 FROM import_dispatch_error WHERE batch=?',(b1,)).fetchone())
  # Second and third batches fail 5 times each -> blocked with sorted sanitized failureCodes.
  for step in range(10):
   with patch.object(dispatch.time,'time',return_value=2100+200*step):
    self.assertTrue(dispatch.step(self.store,flaky))
  run_reply=self.get('/api/import/runs/status',{'run':token})[1]
  self.assertEqual((run_reply['state'],run_reply['blocked'],run_reply['failureCodes']),
                   ('attention',2,['member_changed','trip_conflict']))
  self.assertNotIn('NEVER_LEAK',json.dumps(run_reply))

  # Re-enable background processing worker so it marks documents failed after 3 attempts.
  self.store.finish_in_background=None
  self.store.available=True
  self.store.wake.set()
  password='test admin passphrase'
  with closing(self.server.store.connect()) as db,db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',
              ('admin','Admin',shared_edits.hash_password(password,rounds=100000),'',''))
  cookie='album_admin='+self.server.admin.login(password,'Admin')
  admin_headers={'Cookie':cookie,'Origin':self.url}
  for _ in range(200):
   proc_reply=self.get('/api/admin/processing',headers=admin_headers)[1]
   if proc_reply.get('failed'):break
   time.sleep(.05)
  self.assertEqual(proc_reply.get('failed'),1,proc_reply)
  self.assertEqual(len(proc_reply['failures']),1)
  failure=proc_reply['failures'][0]
  self.assertEqual((failure['module'],failure['kind'],failure['code'],failure['errorType'],failure['attempts']),
                   ('documents','index-new','missing_file','FileNotFoundError',3))
  self.assertNotIn('NEVER_LEAK',json.dumps(proc_reply))

  imports_progress=self.get('/api/admin/imports/progress',headers=admin_headers)[1]
  self.assertEqual(imports_progress['background'][0]['failureCodes'],['member_changed','trip_conflict'])
  self.assertEqual(imports_progress['processing']['failures'],proc_reply['failures'])
  self.assertNotIn('NEVER_LEAK',json.dumps(imports_progress))
  for bid in (b1,b2,b3):self.assertNotIn(bid,json.dumps(imports_progress))

  # Sender-facing processing status never includes admin failure details.
  with closing(self.server.store.connect()) as db:
   sender_view=dispatch.processing_status(db,self.store,dispatch.key({'run':token}))
  self.assertEqual(set(sender_view),{'state','stages','secondsRemaining'})

 def test_optional_pet_detection_holds_even_before_finish_and_on_retry(self):
  info=self.get('/api/import/info')[1];self.assertIs(info['petScanReview'],True)
  member=info['members'][0]['id'];path='/api/import/batches'
  b=self.get(path,{'source':'apple-photos','library':'TestBox'})[1]['id']
  self.store.ocr_function=NOT_A_DOCUMENT
  for key,seed in [('found',41),('named',13)]:
   headers={'X-Pet-Found':'1'} if key=='found' else {}
   self.assertEqual(self.put(b,key,base.photo_at(seed,'2024-06-11T08:30:00'),**headers)[0],202)
  waiting=next(f for f in self.checked(b) if f['id']=='found')
  self.assertEqual(waiting['status'],'similar')
  self.assertNotIn('thumb',waiting)
  media='/api/upload-media/'+waiting['file']+'/thumb?batch='+b
  self.assertEqual(self.req(media)[0],404)
  finish=path+'/'+b+'/finish'
  items=[{'id':'found','members':[],'pet':True,'petFound':1},{'id':'named','members':[member],'pet':True}]
  self.assertEqual(self.get(finish,{'photos':items})[0],400)
  items[0]['petFound']=True
  for _ in range(2):
   status,result=self.get(finish,{'photos':items})
   self.assertEqual((status,result.get('added'),result.get('waiting')),(200,1,1),result)
   items[0].pop('petFound',None)
  self.assertEqual(self.req(media)[0],404)
  self.assertTrue(self.store.held({})[0]['petFound'])

 def test_scan_choices_override_scanner_dates_and_survive_review(self):
  from unittest.mock import Mock
  info=self.get('/api/import/info')[1];self.assertTrue(info['scans'])
  member=info['members'][0]['id'];path='/api/import/batches'
  spec={'source':'windows-folder','library':'TestBox'}
  for bad in (None,[],{}, {'year':True},{'year':800},{'year':'1987'},{'year':10000},
              {'year':1970,'folder':'../Box'}, {'year':1970,'folder':'C:\\Box'}, {'year':None,'folder':'a/b'}):
   self.assertEqual(self.get(path,dict(spec,scans=bad))[0],400)
  b=self.get(path,dict(spec,scans={'year':1975,'folder':'Rainy days'}))[1]['id']
  self.store.screening=Mock()
  self.store.screening.check.return_value='clear'
  for tag,seed in [('first',13),('second',20),('private',41),('paper',52)]:
   self.store.screening.check.return_value='hold' if tag=='private' else 'clear'
   self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT if tag=='paper' else NOT_A_DOCUMENT
   self.put(b,tag,base.photo_at(seed,'2024-06-11T08:30:00'),**{'X-Taken-At':'2025-01-02T00:00:00Z'})
  finish=path+'/'+b+'/finish'
  items=[{'id':i,'members':[member]} for i in ('first','second','private','paper')]
  items[1]['scans']={'year':'1970'}
  self.assertEqual(self.get(finish,{'photos':items})[0],400)
  items[1]['scans']={'year':None,'folder':'Loose prints'}
  for _ in range(2):
   status,result=self.get(finish,{'photos':items})
   self.assertEqual((status,result.get('added'),result.get('waiting')),(200,2,2),result)
  self.assertEqual([x['year'] for x in self.get('/api/library')[1]['years']],['2015','1975','unknown'])
  for year,title,day in [('1975','Rainy days','1975'),('unknown','Loose prints','')]:
   event=self.get('/api/library/year/'+year)[1]['events'][0]
   self.assertEqual((event['title'],event['photos'][0]['date']),(title,day))
  waiting=self.store.held({})
  self.assertEqual(sorted((r['status'],r['private']) for r in waiting),[('document',False),('similar',True)])
  self.assertEqual({r['date'] for r in waiting},{'1975'})
  paper=next(r for r in waiting if r['status']=='document')
  self.store.held_add(paper['id'],[member])
  self.assertEqual(len(self.get('/api/library/year/1975')[1]['events'][0]['photos']),2)
  self.assertNotIn('2024',[x['year'] for x in self.get('/api/library')[1]['years']])
 def test_partial_dates_survive_restart_and_do_not_mix_with_days(self):
  # A batch supplied by an earlier app can lack a capture day entirely.
  from unittest.mock import Mock
  self.store.screening=Mock()
  self.store.screening.check.return_value='clear'
  member=self.get('/api/import/info')[1]['members'][0]['id']
  def add(i,date=None,folder=None):
   batch=self.get('/api/import/batches',{'source':'windows-folder','library':'sample'})[1]['id']
   key=f'file-{i}'
   self.put(batch,key,base.photo(i,False) if date is None or len(date)==4 else base.photo_at(i,date))
   item={'id':key,'members':[member]}
   if folder:item['scans']={'year':int(date) if date else None,'folder':folder}
   answer=self.get('/api/import/batches/'+batch+'/finish',{'photos':[item]})
   self.assertEqual((answer[0],answer[1].get('added')),(200,1),answer)
   return answer[1]['events'][0]['id']
  unknown=add(12)
  year=add(23,'1980','Winter')
  self.assertEqual(add(32,'1980','Winter'),year)
  other=add(45,'1980','Autumn')
  self.assertNotEqual(other,year)
  day=add(54,'1980-03-20T14:00:00')
  self.assertEqual([x['year'] for x in self.get('/api/library')[1]['years']],['2015','1980','unknown'])
  self.assertEqual(self.get('/api/import/info')[1]['newest'],'2015-09-15')
  rows=self.get('/api/library/year/unknown')[1]['events']
  self.assertEqual([(e['id'],e['start'],e['end'],e['datePrecision']) for e in rows],[(unknown,'','','unknown')])
  photo=rows[0]['photos'][0]
  self.assertEqual((photo['date'],photo['datePrecision']),('','unknown'))
  self.assertIsNotNone(self.store.original(photo['id'][7:]))
  events=self.get('/api/library/year/1980')[1]['events']
  self.assertEqual(events[0]['id'],day)
  winter=next(e for e in events if e['id']==year)
  self.assertEqual(winter['title'],'Winter')
  self.assertEqual([(p['date'],p['datePrecision']) for p in winter['photos']],[('1980','year')]*2)
  self.assertEqual(self.server.store.site_settings()['site']['oldPhotosTitle']['uk'],'Старі фото')
  self.server.admin.save_settings({'design':'dark'})
  self.server.admin.save_settings({'oldPhotosTitle':{'en':'The archives'}})
  self.assertEqual(self.server.store.site_settings()['site']['design'],'dark')
  self.assertEqual(self.server.store.site_settings()['site']['oldPhotosTitle']['en'],'The archives')
  self.server.store.save(unknown,{'revision':0,'hiddenPhotos':[photo['id']]})
  self.assertEqual(self.get('/api/library/year/unknown')[1]['events'][0]['photos'],[])
  self.server.store.save(unknown,{'revision':1,'hiddenPhotos':[]},admin=True)
  reopened=UploadStore(self.web,self.db,NOT_A_DOCUMENT,False)
  try:
   self.assertEqual([e['id'] for e in reopened.events() if e['start'].startswith('1980')],[e['id'] for e in events])
   self.assertEqual(reopened.catalog()['totalPhotos'],12)
  finally:reopened.close()
 def test_import_summary_only_reports_visible_capture_days(self):
  def summary():
   status,info=self.get('/api/import/info')
   self.assertEqual((status,info['contract']),(200,2))
   return info['photos'],info.get('newest')
  self.assertEqual(summary(),(7,'2015-09-15'))
  edits=self.server.store
  edits.save('archive-trip',{'revision':0,'hiddenPhotos':['trip-5']})
  self.assertEqual(summary(),(6,'2015-09-14'))
  edits.save('archive-trip',{'revision':1,'deleted':True})
  edits.save('archive-week',{'revision':0,'deleted':True})
  self.assertEqual(summary(),(0,None))
  self.assertNotIn('newest',self.get('/api/import/info')[1])
  self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT
  batch=self.get('/api/import/batches',{'source':'apple-photos','library':'scan'})[1]['id']
  self.assertEqual(self.put(batch,'paper',base.photo_at(11,'2020-03-08T10:00:00',self.HOME))[0],202)
  member=self.get('/api/import/info')[1]['members'][0]['id']
  result=self.get(f'/api/import/batches/{batch}/finish',{'photos':[{'id':'paper','members':[member],'pet':False}]})[1]
  self.assertEqual(result['waiting'],1)
  self.assertEqual(summary(),(0,None))

 def test_optional_sender_is_a_private_live_label(self):
  _,info=self.get('/api/import/info')
  self.assertIs(info['recordsSenders'],True)
  self.assertEqual(info['contract'],2)
  store=self.server.store
  members=store.site_settings()['members']
  person=members[-1]['id']
  members.append({'id':'pup','name':{'en':'Scout'},'aliases':['Scout'],'kind':'pet'})
  store.set_setting('members',members)
  def create(**options):
   status,result=self.get('/api/import/batches',{'source':'album','library':'sample',**options})
   self.assertEqual(status,201,result)
   self.assertEqual(list(result),['id'])
   return result['id']
  def label(batch):
   return self.store.import_sender(self.store.batch(batch)['import'],store.site_settings()['members'])
  for opts in ({},{'sender':'missing'},{'sender':'pup'},{'sender':[]},{'sender':True},{'sender':None}):
   batch=create(**opts)
   self.assertNotIn('sender',self.store.batch(batch)['import'])
   self.assertIsNone(label(batch))
  batch=create(sender=person)
  self.assertEqual(self.store.batch(batch)['import']['sender'],person)
  self.assertNotIn('sender',self.get('/api/uploads/batches/'+batch)[1]['import'])
  self.assertEqual(self.put(batch,'sample',base.photo_at(15,'2016-03-08T10:00:00',self.HOME))[0],202)
  finish={'photos':[{'id':'sample','members':[members[0]['id']],'pet':False}]}
  status,result=self.get('/api/import/batches/'+batch+'/finish',finish)
  self.assertEqual((status,result['added']),(200,1))
  self.assertNotIn('sender',json.dumps(result))
  self.assertEqual(label(batch),{'id':person,'name':members[-2]['name']})
  members[-2]['name']={'en':'River','uk':'Рівер'}
  store.set_setting('members',members)
  self.assertEqual(label(batch)['name'],{'en':'River','uk':'Рівер'})
  store.set_setting('members',members[:-2])
  self.assertEqual(label(batch),{'removed':True})
  self.assertEqual(self.get('/api/import/batches/'+batch+'/finish',finish),(200,result))
  self.assertNotIn('sender',json.dumps(self.get('/api/library/year/2016')[1]))
 def test_the_exchange_an_import_app_has_with_the_album(self):
  status,info=self.get('/api/import/info');self.assertEqual((status,info['contract'],info['album']),(200,2,album_config.load().title['en']))
  self.assertEqual([sorted(m) for m in info['members']],[['aliases','group','id','kind','name']]*len(info['members']))
  self.assertEqual(({m['kind'] for m in info['members']},len({m['id'] for m in info['members']})),({'person'},len(info['members'])))
  limits=self.get('/api/uploads/status')[1];self.assertEqual((limits['enabled'],limits['indexReady'],limits['keepsOriginals'],limits['error'],type(limits['maxBatch']),type(limits['maxFileBytes'])),(True,True,True,'',int,int))
  ask={'source':'apple-photos','library':'8E1C6A0C-0000-4000-8000-000000000001','photos':[{'id':f'PHOTO-{n}/L0/001','rev':'2021-05-05T10:00:00Z'} for n in range(3)]}
  self.assertEqual(self.get('/api/import/known',ask),(200,{'known':[]}))
  status,made=self.get('/api/import/batches',{'source':ask['source'],'library':ask['library']});b=made['id'];self.assertEqual(status,201);self.assertRegex(b,'^[0-9a-f]{32}$')
  days=('2016-03-08','2016-03-09','2016-03-10');pictures=[base.photo_at(11,days[0]+'T10:00:00',self.HOME),base.photo_at(17,days[1]+'T10:00:00',self.HOME),base.photo(7,False)]
  for n in range(3):self.assertEqual(self.put(b,f'PHOTO-{n}',pictures[n],**{'X-Taken-At':days[n]+'T08:00:00Z','X-Location':'10.0,10.0'})[0],202)
  self.assertEqual(self.put(b,'PHOTO-0',pictures[0])[0],202)      # a lost answer: sending the same file again is safe
  files=self.checked(b);self.assertEqual({f['id']:f['status'] for f in files},{f'PHOTO-{n}':'ready' for n in range(3)})      # files go by the ids the app gave
  self.assertEqual((files[0]['date'],files[2]['date'],files[2]['lat'],files[2]['dateFrom']),('2016-03-08T10:00:00','2016-03-10T08:00:00',10.0,'sender'))
  finish={'photos':[{'id':f'PHOTO-{n}','members':[info['members'][0]['id']],'pet':False} for n in range(3)]}
  status,answer=self.get(f'/api/import/batches/{b}/finish',finish);self.assertEqual((status,tuple(answer[k] for k in COUNTS)),(200,(3,0,0,0)))
  current=self.get('/api/import/info')[1]
  self.assertEqual((current['photos'],current['newest']),(10,'2016-03-10'))
  self.assertEqual(answer['events'],[{'id':'uploaded-event-week-hometown-2016-03-07','title':'Hometown · 7–13 March 2016','new':True,'photos':3}])
  self.assertEqual(self.get(f'/api/import/batches/{b}/finish',finish),(200,answer))
  self.assertEqual(self.get('/api/import/known',ask),(200,{'known':[p['id'] for p in ask['photos']]}))
  self.assertEqual([len(e['photos']) for e in self.get('/api/library/year/2016')[1]['events']],[3])
  self.assertEqual(self.get('/api/uploads/batches')[0],401)  # history is private
  # Refusals are plain sentences with 400, 403 or 404.
  self.assertEqual(self.get('/api/import/batches/'+'0'*32+'/finish',finish)[0],404)
  status,answer=self.put(b,'LATE',base.photo_at(23,'2016-03-11T10:00:00',self.HOME));self.assertEqual((status,sorted(answer)),(400,['error']))      # the batch is finished
  other=self.get('/api/import/batches',{'source':'apple-photos','library':'LIB-2'})[1]['id']
  for bad in ({'X-Location':'somewhere'},{'X-Taken-At':'noon'},{'X-Source-Rev':''}):
   status,answer=self.put(other,'P',pictures[0],**bad);self.assertEqual((status,sorted(answer)),(400,['error']),bad)
  self.assertEqual(self.checked(other),[])
  for bad in ({'source':'Apple Photos','library':'x'},{'source':'apple-photos','library':''},{'source':'apple-photos','library':'x','title':'no'}):self.assertEqual(self.get('/api/import/batches',bad)[0],400,bad)
  self.assertEqual(self.get(f'/api/import/batches/{other}/finish',{'photos':[{'id':'P','members':[],'pet':False}]})[0],400)
  self.assertEqual(self.req('/api/import/info',headers={'Origin':'http://evil.example'})[0],403)
  self.assertEqual(self.req('/api/import/known',ask,headers={'Origin':'http://evil.example'})[0],403)

 def test_plain_repeats_settle_themselves_and_documents_never_do(self):
  shot=base.photo_at(11,'2018-06-01T10:00:00',self.HOME);b=self.get('/api/import/batches',{'source':'apple-photos','library':'LIB-1'})[1]['id'];week='uploaded-event-week-hometown-2018-05-28'
  self.put(b,'shot',shot);self.put(b,'frame',frame(shot));self.put(b,'copy',resaved(shot))
  self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT;self.put(b,'paper',frame(shot,30));self.store.ocr_function=NOT_A_DOCUMENT
  self.assertEqual({f['id']:f['status'] for f in self.checked(b)},{'shot':'ready','frame':'similar','copy':'similar','paper':'document'})
  finish={'photos':[{'id':'shot','members':[self.ids[1]],'pet':False},{'id':'frame','members':[self.ids[2]],'pet':False},{'id':'copy','members':[self.ids[1]],'pet':False},{'id':'paper','members':[self.ids[1]],'pet':False}]}
  status,answer=self.get(f'/api/import/batches/{b}/finish',finish)
  # The photo is in the album, its other frame sits behind it, the re-saved copy is not added twice, the paper waits.
  self.assertEqual((status,tuple(answer[k] for k in COUNTS)),(200,(2,1,1,0)));self.assertEqual(answer['events'],[{'id':week,'title':'Hometown · 28 May — 3 June 2018','new':True,'photos':2}])
  files={f['id']:f for f in self.checked(b)};self.assertEqual({k:f['status'] for k,f in files.items()},{'shot':'published','frame':'published','copy':'dismissed','paper':'document'})
  event=next(e for e in self.store.events() if e['id']==week);people={p['id']:p['people'] for p in event['photos']}
  self.assertEqual(people,{'upload-'+files['shot']['file']:[self.names[1]],'upload-'+files['frame']['file']:[self.names[2]]})      # the frame shows whom the app named
  with self.server.store.connect() as db:stacks=[(cover,json.loads(members)) for cover,members in db.execute('SELECT cover,members FROM photo_stacks')]
  self.assertEqual(stacks,[('upload-'+files['shot']['file'],['upload-'+files['shot']['file'],'upload-'+files['frame']['file']])])
  # Only the paper is left on the parents' list, though it too repeats the photo; and a parent can take the steps back.
  left=self.server.admin.held_sorted(fresh=True);self.assertEqual([(i['id'],i['status'],i['group']) for i in left],[(files['paper']['file'],'document','frame')])
  review=self.server.admin.held_list()
  self.assertEqual(review['totals'],{'match':0,'unmatched':0,'document':1})
  self.assertEqual(review['counts']['frame'],0)
  self.assertEqual(review['unsure'][0]['suggested'],[self.ids[1]])
  self.assertIn(review['unsure'][0]['twin']['photo'],{'upload-'+files[k]['file'] for k in ('shot','frame')})
  self.assertIsNotNone(review['last'])
  self.assertEqual(self.get(f'/api/import/batches/{b}/finish',finish),(200,answer))
  with self.server.store.connect() as db:self.assertEqual(db.execute("SELECT count(*) FROM admin_log WHERE action='import-finish'").fetchone()[0],2)

 def test_an_import_that_stopped_and_is_sent_again_ends_as_if_it_had_never_stopped(self):
  shot=base.photo_at(11,'2018-06-01T10:00:00',self.HOME);week='uploaded-event-week-hometown-2018-05-28';names=('shot','frame','copy','paper')
  def send(tag,only=names):
   """The same four photos of one library, under the ids this run of the app gives them."""
   b=self.get('/api/import/batches',{'source':'apple-photos','library':'LIB-1'})[1]['id'];content={'shot':shot,'frame':frame(shot),'copy':resaved(shot),'paper':frame(shot,30)}
   for name in only:
    self.store.ocr_function=LOOKS_LIKE_A_DOCUMENT if name=='paper' else NOT_A_DOCUMENT
    self.put(b,tag+name,content[name],**{'X-Source-Id':name+'/L0/001'})
   self.store.ocr_function=NOT_A_DOCUMENT;return b
  members={'shot':[self.ids[1]],'frame':[self.ids[2]],'copy':[self.ids[1]],'paper':[self.ids[1]]}
  finish=lambda b,tag,only=names:self.get(f'/api/import/batches/{b}/finish',{'photos':[{'id':tag+n,'members':members[n],'pet':False} for n in only]})
  # The album read all four and held three back. Then the app was closed, and it never finished the batch.
  first=send('a-');self.assertEqual({f['id']:f['status'] for f in self.checked(first)},{'a-shot':'ready','a-frame':'similar','a-copy':'similar','a-paper':'document'})
  # Sent again, every file repeats one the album has read. Finishing gives what an import that never stopped gives.
  second=send('b-');self.assertEqual({f['status'] for f in self.checked(second)},{'duplicate'})
  status,answer=finish(second,'b-');self.assertEqual((status,tuple(answer[k] for k in COUNTS)),(200,(2,1,1,0)))
  files={f['id']:f for f in self.checked(second)};self.assertEqual({k:f['status'] for k,f in files.items()},{'b-shot':'published','b-frame':'published','b-copy':'dismissed','b-paper':'document'})
  # No original or held media remains on the first batch. Keep only duplicate receipts.
  self.assertEqual({f['id']:f['status'] for f in self.checked(first)},{'a-'+n:'duplicate' for n in names})
  self.assertEqual(tuple(finish(first,'a-')[1][k] for k in COUNTS),(0,4,0,0))
  event=next(e for e in self.store.events() if e['id']==week)
  self.assertEqual({p['id']:p['people'] for p in event['photos']},{'upload-'+files['b-shot']['file']:[self.names[1]],'upload-'+files['b-frame']['file']:[self.names[2]]})
  with self.server.store.connect() as db:stacks=[json.loads(m) for m, in db.execute('SELECT members FROM photo_stacks')]
  self.assertEqual(stacks,[['upload-'+files['b-shot']['file'],'upload-'+files['b-frame']['file']]])
  # Only the paper waits for a parent, with the person the app named; and the album knows all four from now on.
  self.assertEqual([(i['id'],i['status']) for i in self.server.admin.held_sorted(fresh=True)],[(files['b-paper']['file'],'document')])
  with self.store.connect() as db:self.assertEqual(json.loads(db.execute("SELECT json_extract(payload,'$.members') FROM upload_files WHERE id=?",(files['b-paper']['file'],)).fetchone()[0]),[self.ids[1]])
  asked={'source':'apple-photos','library':'LIB-1','photos':[{'id':n+'/L0/001','rev':'2021-05-05T10:00:00Z'} for n in names]}
  self.assertEqual(sorted(self.get('/api/import/known',asked)[1]['known']),sorted(n+'/L0/001' for n in names))
  # A photo that waits for a parent after a finished import stays where it is when it comes once more.
  third=send('c-',('paper',));self.assertEqual([f['status'] for f in self.checked(third)],['duplicate'])
  self.assertEqual(tuple(finish(third,'c-',('paper',))[1][k] for k in COUNTS),(0,1,0,0))
  self.assertEqual([(i['id'],i['status']) for i in self.server.admin.held_sorted(fresh=True)],[(files['b-paper']['file'],'document')])
  self.assertEqual({f['id']:f['status'] for f in self.checked(second)}['b-paper'],'document')
 def test_member_groups_keep_order_and_survive_an_old_editor(self):
  store=self.server.store
  members=store.site_settings()['members']
  self.assertTrue(all(m['group']=='family' for m in members))
  members[0]['group']='friends'
  members[1]['group']='relatives'
  self.server.admin.save_members(members)
  legacy=[{k:m[k] for k in ('id','name','aliases')} for m in reversed(members)]
  self.server.admin.save_members(legacy)
  info=self.get('/api/import/info')[1]
  self.assertEqual(info['contract'],2)
  self.assertEqual([(m['id'],m['group']) for m in info['members']],[(m['id'],m['group']) for m in reversed(members)])
  for value in ('pets','other',None,[]):
   with self.assertRaises(ValueError):self.server.admin.save_members([dict(members[0],group=value),*members[1:]])
  with self.assertRaises(ValueError):self.server.admin.save_members([dict(members[0],kind='pet'),*members[1:]])
  self.assertEqual(store.site_settings()['members'][0]['id'],members[-1]['id'])
 def test_a_pet_can_be_a_member_and_the_app_is_told(self):
  live=self.server.store.site_settings();self.assertNotIn('kind',live['members'][0])
  self.server.store.set_setting('members',live['members']+[{'id':'rex','name':{'en':'Rex'},'aliases':['Rex'],'kind':'pet'}])
  members=self.get('/api/import/info')[1]['members'];self.assertEqual((members[-1],{m['kind'] for m in members[:-1]}),({'id':'rex','name':'Rex','aliases':['Rex'],'kind':'pet','group':'pets'},{'person'}))
  # Saving the members on the admin page, which does not know about pets yet, keeps the mark.
  self.server.admin.save_members([{k:m[k] for k in ('id','name','aliases')} for m in self.server.store.site_settings()['members']][::-1])
  self.assertEqual([m.get('kind') for m in self.server.store.site_settings()['members']][0],'pet')
  with self.assertRaises(ValueError):self.server.admin.save_members([{**m,'kind':'robot'} for m in self.server.store.site_settings()['members']])

class SettingsTests(unittest.TestCase):
 def test_member_group_defaults_and_compatible_kinds(self):
  data=json.loads(album_config.EXAMPLE.read_text(encoding='utf-8'))
  members=data['members']
  members[1]['group']='friends'
  members[2]['kind']='pet'
  cfg=album_config.Config(data)
  for output in (cfg.public(),cfg.service()):
   self.assertEqual([m['group'] for m in output['members'][:3]],['family','friends','pets'])
  for group in ('pets','other','',None,[]):
   members[0]['group']=group
   with self.assertRaises(album_config.ConfigError):album_config.Config(data)
  members[0].update(kind='pet',group='relatives')
  with self.assertRaises(album_config.ConfigError):album_config.Config(data)
 def test_a_member_of_the_family_settings_may_be_a_pet(self):
  data=json.loads(album_config.EXAMPLE.read_text(encoding='utf-8'));data['members'].append({'id':'rex','name':{'en':'Rex','uk':'Рекс'},'aliases':['Rex'],'kind':'pet'})
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
   path=Path(tmp)/'family.json';path.write_text(json.dumps(data),encoding='utf-8');family=album_config.load(path)
   self.assertEqual([m.get('kind') for m in family.public()['members']],[None]*(len(data['members'])-1)+['pet'])
   data['members'][-1]['kind']='robot';path.write_text(json.dumps(data),encoding='utf-8')
   with self.assertRaises(Exception):album_config.load(path)

class NameUpdateTests(unittest.TestCase):
 """A new computer on the same fictional album. Only setup uses the file route."""
 def setUp(self):
  import ssl,http.client,home_album,home_tls,hashlib
  from hosting import shared_edits
  ImportHTTPTests.setUp(self)
  self.addCleanup(ImportHTTPTests.tearDown,self)
  self.get=ImportHTTPTests.get.__get__(self)
  self.req=ImportHTTPTests.req.__get__(self)
  self.checked=ImportHTTPTests.checked.__get__(self)
  src={'source':'apple-photos','library':'sample'}
  ident=self.get('/api/import/batches',src)[1]['id']
  photo=base.photo_at(15,'2016-03-08T10:00:00',self.HOME)
  ImportHTTPTests.put(self,ident,'shot',photo)
  self.sha=hashlib.sha256(photo).hexdigest()
  self.target='upload-'+self.store.batch(ident)['files'][0]['id']
  self.info=self.get('/api/import/info')[1]
  first,self.person=[p['id'] for p in self.info['members'][:2]]
  self.assertEqual(self.get('/api/import/batches/'+ident+'/finish',{'photos':[{'id':'shot','members':[first],'pet':False}]})[1]['added'],1)
  self.path='/api/admin/import/update/'
  self.assertEqual(self.get(self.path+'preview',{},headers={'Content-Type':'application/json','X-Forwarded-Proto':'https'})[0],403)
  self.server.home_tls=home_tls.prepare(self.root,'127.0.0.1')[0]
  self.server.RequestHandlerClass=home_album.home_handler(self.server.RequestHandlerClass)
  self.context=ssl.create_default_context(cafile=str(self.root/'https/ca.crt'))
  self.cookie=''
  self.origin='https://127.0.0.1:'+str(self.server.server_port)
  self.assertEqual(self.call('preview',{})[0],401)
  self.password='first demo passphrase'
  with self.server.store.connect() as db:
   db.execute("INSERT INTO admins VALUES(?,?,?,?,?)",('demo','Demo',shared_edits.hash_password(self.password,rounds=100000),'',''))
  self.assertEqual(self.call('/api/admin/login',{'name':'Demo','password':self.password})[0],200)
  self.photo={'id':'shot/L0/001','rev':'2021-05-05T10:00:00Z','members':[self.person]}
  self.refresh()
 HOME=ImportTests.HOME;AWAY=ImportTests.AWAY;SETTINGS=ImportTests.SETTINGS
 def call(self,path,data=None,origin=None):
  import http.client
  con=http.client.HTTPSConnection('127.0.0.1',self.server.server_port,context=self.context,timeout=10)
  try:
   headers={'Cookie':self.cookie,'Origin':origin or self.origin,'Content-Type':'application/json'}
   con.request('GET' if data is None else 'POST',path if path.startswith('/') else self.path+path,
               None if data is None or origin else json.dumps(data).encode(),headers)
   res=con.getresponse()
   if res.getheader('Set-Cookie'):self.cookie=res.getheader('Set-Cookie').split(';')[0]
   return res.status,json.loads(res.read())
  finally:con.close()
 def refresh(self):
  self.info=self.call('/api/import/info')[1]
  self.scope={k:self.info[k] for k in ('albumId','generation')}
  self.page={**self.scope,'catalogRevision':self.info['catalogRevision'],'source':'apple-photos','library':'sample','photos':[self.photo]}
 def test_held_choices_follow_imported_names_and_renames(self):
  path='/api/admin/held'
  original=self.call(path)[1]['members']
  people=[dict(sourceKey=key*64,name=name,kind=kind,group=group) for key,name,kind,group in
          [('c','Juniper','person','friends'),('d','Dewdrop','pet','pets')]]
  status,added=self.call('/api/admin/import/members',dict(self.scope,members=people))
  self.assertEqual(status,200)
  response=self.call(path)[1];lang=response['sourceLanguage'];choices=response['members']
  self.assertEqual(choices[:len(original)],original)
  self.assertEqual([(m['id'],m['name'][lang]) for m in choices[-2:]],[(m['id'],m['name']) for m in added['members']])
  self.assertTrue(all(set(m)=={'id','name'} for m in choices))
  people=self.call('/api/admin/members')[1]['members']
  people[-2]['name'][lang]='Tansy'
  self.assertEqual(self.call('/api/admin/members',dict(members=people))[0],200)
  changed=self.call(path)[1]['members'][-2]
  self.assertEqual((changed['id'],changed['name'][lang]),(choices[-2]['id'],'Tansy'))

 def test_first_members_require_admin_and_are_atomic_and_repeatable(self):
  path='/api/admin/import/members'
  self.assertTrue(self.info['createMembers'])
  first=dict(sourceKey='a'*64,name='Juniper',kind='person',group='friends')
  pet=dict(sourceKey='b'*64,name='Dewdrop',kind='pet',group='pets')
  request=dict(self.scope,members=[first,pet])
  cookie=self.cookie
  self.cookie=''
  self.assertEqual(self.call(path,request)[0],401)
  self.cookie=cookie
  self.assertEqual(self.call(path,request,origin='https://elsewhere.invalid')[0],403)
  self.assertEqual(self.call(path,dict(request,generation=request['generation']+1))[0],409)
  for bad in [dict(pet,group='family'),dict(pet,name='<invalid>'),dict(pet,id='other'),
              dict(pet,sourceKey='invalid'),first,dict(pet,name=first['name']),
              dict(pet,name=self.info['members'][0]['name'])]:
   self.assertEqual(self.call(path,dict(request,members=[first,bad]))[0],400,bad)
  self.assertEqual(self.call('/api/import/info')[1]['members'],self.info['members'])
  code,answer=self.call(path,request)
  self.assertEqual(code,200,answer)
  self.assertEqual([x['group'] for x in answer['members']],['friends','pets'])
  self.assertNotIn('sourceKey',str(answer))
  with self.server.store.connect() as db:
   before=db.execute("SELECT COUNT(*) FROM admin_log WHERE action='members'").fetchone()[0]
  self.assertGreater(before,0)
  self.assertEqual(self.call(path,request),(200,answer))
  with self.server.store.connect() as db:
   self.assertEqual(db.execute("SELECT COUNT(*) FROM admin_log WHERE action='members'").fetchone()[0],before)
  self.assertEqual(self.call(path,dict(request,members=[dict(first,kind='pet',group='pets')]))[0],409)
  self.assertEqual(self.call(path,dict(request,members=[dict(first,name='Changed')]))[1]['members'],answer['members'][:1])
  after=self.call('/api/import/info')[1]['members']
  self.assertEqual(after,self.info['members']+answer['members'])
  family=self.call('/api/admin/members')[1]
  self.assertEqual([m['id'] for m in family['members']],[m['id'] for m in after])
  family['members'][-2]['name'][family['sourceLanguage']]='Tansy'
  family['members'][-2]['group']='relatives'
  self.assertEqual(self.call('/api/admin/members',dict(members=family['members']))[0],200)
  code,retry=self.call(path,request)
  self.assertEqual(code,200)
  self.assertEqual(retry['members'],self.call('/api/import/info')[1]['members'][-2:])
  self.assertEqual(retry['members'][0]['name'],'Tansy')
  self.assertEqual(retry['members'][0]['group'],'relatives')
  self.assertEqual(retry['members'][0]['id'],answer['members'][0]['id'])
  self.assertEqual(self.call('/api/admin/logout',{})[0],200)
  self.cookie=cookie
  self.assertEqual(self.call(path,request)[0],401)

 def test_check_new_and_known_without_writing(self):
  # Finish unrelated background writes before comparing complete snapshots.
  workers=self.server.uploads
  # The admission worker can start the processing worker on its last pass.
  # Wait for both before capturing every table, including their job cursors.
  workers.close()
  self.assertFalse(workers.thread.is_alive())
  self.assertFalse(workers.processing_thread and workers.processing_thread.is_alive())
  self.assertEqual(self.info['updateModes'],['names','exact'])
  with self.server.store.connect() as db:
   before=list(db.iterdump())
   self.assertEqual(self.call('preview',self.page,origin='https://example.invalid')[0],403)
   self.assertEqual(self.call('preview',{**self.page,'generation':123456})[0],409)
   def result(status,**kwargs):
    code,page=self.call('preview',{**self.page,**kwargs})
    self.assertEqual(code,200,page)
    self.assertEqual(page['lifetime'],1800)
    item,=page['results']
    self.assertEqual((item['index'],item['status']),(0,status))
    self.assertNotIn(self.target,json.dumps(page))
    return item
   self.assertFalse(result('add')['link'])
   self.assertEqual(result('unchanged',photos=[{**self.photo,'members':[self.info['members'][0]['id']]}]),{'index':0,'status':'unchanged'})
   self.assertEqual(result('review',photos=[{**self.photo,'rev':'2024-01-01T00:00:00Z'}]),{'index':0,'status':'review'})
   self.assertEqual(result('unverified',library='new'),{'index':0,'status':'unverified'})
   pet={'ref':'new-1','kind':'pet','name':'Scout'}
   photo={**self.photo,'sha':self.sha,'members':['new-1']}
   entry=result('add',library='new',photos=[photo],newMembers=[pet])
   self.assertEqual((entry['members'],entry['link']),(['new-1'],True))
   for invalid in ([pet,pet],[dict(pet,name=self.info['members'][0]['name'])],[dict(pet,kind='unknown')],[dict(pet,ref=self.person)]):
    self.assertEqual(self.call('preview',dict(self.page,newMembers=invalid))[0],400)
   for invalid in ([self.photo]*2001,[dict(self.photo,members=['absent'])],[dict(self.photo,sha='invalid')],[{}]):
    self.assertEqual(self.call('preview',dict(self.page,photos=invalid))[0],400)
   self.assertEqual(list(db.iterdump()),before)
 def test_veto_and_protected_return_no_action(self):
  with self.server.store.connect() as db:
   db.execute('INSERT INTO person_exclusion VALUES(1,?,?,1)',(self.target,self.person))
  self.refresh()
  self.assertEqual(self.call('preview',self.page)[1]['results'],[{'index':0,'status':'review'}])
  event=next(e['id'] for e in self.server.store.events() if any(p['id']==self.target for p in e['photos']))
  self.server.store.save(event,{'revision':0,'hiddenPhotos':[self.target]})
  self.refresh()
  for library in ('sample','replacement'):
   query={**self.page,'library':library,'photos':[dict(self.photo,sha=self.sha)]}
   self.assertEqual(self.call('preview',query)[1]['results'],[{'index':0,'status':'unverified'}])
 def approve(self,**kwargs):
  code,reply=self.call('preview',dict(self.page,**kwargs))
  self.assertEqual(code,200,reply)
  return dict(self.scope,token=reply['token'],refs=[r['ref'] for r in reply['results'] if 'ref' in r],operation='first')
 def test_apply_retry_exact_and_undo(self):
  self.assertEqual(self.info['update'],1)
  pet={'ref':'new-1','kind':'pet','name':'Scout'}
  row=dict(self.photo,sha=self.sha,members=[self.person,'new-1'])
  request=self.approve(library='second',photos=[row],newMembers=[pet,dict(pet,ref='unused',name='Rover')])
  known={'source':'apple-photos','library':'second','photos':[{'id':row['id'],'rev':row['rev']}]}
  before=self.call('/api/library/year/2016')
  self.assertEqual(self.call('/api/import/known',known)[1]['known'],[])
  self.assertEqual(self.call('apply',dict(request,refs=request['refs']*2))[0],400)
  code,receipt=self.call('apply',request)
  self.assertEqual(code,200,receipt)
  self.assertEqual((receipt['names'],receipt['links'],receipt['photos']),(2,1,1))
  created,=receipt['created']
  self.assertEqual(created,dict(pet,id=created['id']))
  self.assertEqual(self.call('/api/import/known',known)[1]['known'],[row['id']])
  self.assertIn('Scout',json.dumps(self.call('/api/library/year/2016')))
  self.server.name_checks.pages.clear()
  self.assertEqual(self.call('apply',request),(200,receipt))
  self.assertEqual(self.call('apply',dict(request,refs=['different']))[0],409)
  self.assertEqual(self.call('apply',dict(request,generation=77))[0],409)
  self.assertEqual(self.call('history',self.scope)[1]['operations'],[dict(receipt,undone=False)])
  self.refresh()
  self.assertNotIn('Rover',json.dumps(self.info))
  self.assertEqual(self.call('preview',dict(self.page,library='second',photos=[dict(self.photo,members=[self.person,created['id']])]))[1]['results'][0]['status'],'unchanged')
  undo=dict(self.scope,operation='first')
  self.assertEqual(self.call('undo',undo),(200,{'names':2,'links':1,'undone':True}))
  self.assertEqual(self.call('undo',undo),(200,{'names':0,'links':0,'undone':True}))
  self.assertTrue(self.call('apply',request)[1]['undone'])
  self.assertEqual(self.call('/api/library/year/2016'),before)
  self.assertIn('Scout',json.dumps(self.call('/api/import/info')))
  self.assertEqual(self.call('/api/import/known',known)[1]['known'],[])
  self.assertEqual(self.call('/api/import/known',dict(known,library='sample'))[1]['known'],[row['id']])
 def test_reviewer_corrections_override_the_same_pair_in_recognition(self):
  from hosting import people_input
  def labels():
   photos=people_input.snapshot(self.server.admin).data['photos']
   return next(p['names'] for p in photos if p['photo']==self.target)
  original=labels()
  self.assertNotIn(self.person,original)
  self.assertEqual(self.call('apply',self.approve())[0],200)
  updated=sorted([*original,self.person])
  self.assertEqual(labels(),updated)
  version=people_input.snapshot(self.server.admin).files[self.target][1]
  with self.server.store.connect() as db:
   db.execute("INSERT INTO person_face VALUES('seen',?,.45,.50,.40,300,200,?,'upright-center-long-v1','now')",(self.target,version))
   db.execute("INSERT INTO person_face_link VALUES(3,?,'seen',NULL)",(self.target,))
   db.execute("INSERT INTO person_exclusion VALUES(1,'different',?,1)",(self.person,))
  self.assertEqual(labels(),updated)
  with self.server.store.connect() as db:
   db.execute('INSERT INTO person_exclusion VALUES(3,?,?,2)',(self.target,self.person))
  self.assertEqual(labels(),original)
  with self.server.store.connect() as db:
   db.execute('DELETE FROM person_exclusion WHERE face=3')
   db.execute("INSERT INTO person_choice VALUES(3,?,'later',?,3,'admin','','')",(self.target,self.person))
  self.assertEqual(labels(),original)
  with self.server.store.connect() as db:
   self.assertIn((self.target,self.person),self.server.store.approved_names(db))
   db.execute('DELETE FROM person_choice WHERE face=3')
  self.assertEqual(labels(),updated)

 def test_later_exclusion_overrides_the_approved_pair_only(self):
  before=self.call('/api/library/year/2016')
  self.assertEqual(self.call('apply',self.approve())[0],200)
  after=self.call('/api/library/year/2016')
  self.assertNotEqual(before,after)
  with self.server.store.connect() as db:
   db.execute('INSERT INTO person_exclusion VALUES(1,?,?,1)',('another',self.person))
  self.assertEqual(self.call('/api/library/year/2016'),after)
  with self.server.store.connect() as db:
   db.execute('INSERT INTO person_exclusion VALUES(2,?,?,1)',(self.target,self.person))
  self.assertEqual(self.call('/api/library/year/2016'),before)
  with self.server.store.connect() as db:
   db.execute('DELETE FROM person_exclusion WHERE face=2')
  self.assertEqual(self.call('/api/library/year/2016'),after)
 def test_session_and_ownership(self):
  request=self.approve()
  cookie=self.cookie
  other=self.server.admin.login(self.password,'Demo')
  self.cookie=cookie.split('=')[0]+'='+other
  self.assertEqual(self.call('apply',request)[0],409)
  second=dict(self.approve(),operation='second')
  self.cookie=cookie
  self.assertEqual(self.call('apply',request)[0],200)
  self.cookie=cookie.split('=')[0]+'='+other
  self.assertEqual(self.call('apply',second)[0],409)
  with self.server.store.connect() as db:
   db.execute("INSERT INTO admins SELECT 'other','Other',hash,'','' FROM admins WHERE key='demo'")
  self.assertEqual(self.call('/api/admin/login',{'name':'Other','password':self.password})[0],200)
  self.assertEqual(self.call('apply',request)[0],409)
  with self.server.store.connect() as db:
   actor=db.execute('SELECT actor FROM import_operations').fetchone()
   db.execute("DELETE FROM admins WHERE key='demo'")
   db.execute("INSERT INTO person_choice VALUES(1,?,'confirm',?,1,'','','')",(self.target,self.person))
  rows=self.call('history',self.scope)[1]['operations']
  self.assertEqual([r['operation'] for r in rows],['first'])
  self.assertEqual(set(rows[0]),{'operation','photos','names','links','undone'})
  undo=dict(self.scope,operation=rows[0]['operation'])
  self.assertEqual(self.call('undo',undo),(200,{'names':1,'links':0,'undone':True}))
  self.assertEqual(self.call('undo',undo)[1]['names'],0)
  self.assertEqual(self.call('apply',request)[0],409)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute('SELECT actor FROM import_operations').fetchone(),actor)
  self.refresh()
  self.assertEqual(self.call('preview',self.page)[1]['results'][0]['status'],'unchanged')
 def test_conflict_rolls_back_whole_page(self):
  request=self.approve()
  with self.server.store.connect() as db:
   db.execute('INSERT INTO person_exclusion VALUES(1,?,?,1)',(self.target,self.person))
  self.assertEqual(self.call('apply',request)[0],409)
  self.assertEqual(self.call('history',self.scope)[1]['operations'],[])
  self.assertEqual(self.call('undo',dict(self.scope,operation='first'))[0],409)
  for route in ('history','undo','apply'):
   self.assertEqual(self.call(route,request,origin='http://example.invalid')[0],403)
 def test_old_schema_and_private_receipt_survive_restart(self):
  from hosting.shared_edits import Store,SCHEMA_VERSION
  with self.server.store.connect() as db:
   db.execute('DROP TABLE import_operations')
   original=db.execute('SELECT count(*) FROM upload_hints').fetchone()
  # A pre-extension database gains only a separate upload table.
  reopened=UploadStore(self.server.store.webroot,self.server.store.db,NOT_A_DOCUMENT,False)
  self.addCleanup(reopened.close)
  with reopened.connect() as db:
   self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
   self.assertEqual(tuple(db.execute('SELECT count(*) FROM upload_hints').fetchone()),original)
  receipt=self.call('apply',self.approve())
  self.assertEqual(receipt[0],200)
  prior=Store(self.server.store.webroot,self.server.store.db)
  with prior.connect() as db:
   self.assertEqual(db.execute('PRAGMA user_version').fetchone()[0],SCHEMA_VERSION)
   self.assertEqual(db.execute('SELECT count(*) FROM upload_hints').fetchone(),original)
   self.assertEqual(db.execute('SELECT count(*) FROM import_operations').fetchone(),(1,))
   self.assertEqual(db.execute('SELECT count(*) FROM person_choice').fetchone(),(0,))
 def test_expiry_duplicate_targets_stale_family_and_missing_media(self):
  from unittest.mock import patch
  request=self.approve()
  pages=self.server.name_checks.pages
  pages[request['token']]=(0,*pages[request['token']][1:])
  self.assertEqual(self.call('apply',request)[0],409)
  request=self.approve()
  with patch.object(self.server.uploads,'media',side_effect=LookupError):
   self.assertEqual(self.call('apply',request)[0],409)
  live=self.server.store.site_settings()['members']
  self.server.admin.save_members([*live,{'name':{'en':'Rover'},'id':'rover'}])
  self.assertEqual(self.call('apply',request)[0],409)
  self.refresh()
  rows=[dict(self.photo,id=key,sha=self.sha) for key in ('one','two')]
  code,receipt=self.call('apply',self.approve(photos=rows))
  self.assertEqual(code,200,receipt)
  self.assertEqual([receipt[k] for k in ('photos','names','links')],[1,1,2])

if __name__=='__main__':unittest.main()
