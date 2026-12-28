"""Admin series review, series rounds, and large stack tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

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
  family=self.server.uploads.family_rules.family
  # six frames two seconds apart; each differs from the one before by 6 of 64 hash bits, so the first and last are far apart
  fp=lambda bits:{'hash':f'{(1<<bits)-1:016x}','rgb':[100]*768,'ratio':1.5}
  frames=[{'id':f'f{n}','date':f'2021-03-01T09:00:{n*2:02d}','people':[]} for n in range(6)]
  prints={f['id']:fp(n*6) for n,f in enumerate(frames)};prints['far']=fp(60);prints['late']=fp(30)
  event={'id':'e','photos':frames+[{'id':'far','date':'2021-03-01T09:00:12','people':[]},{'id':'late','date':'2021-03-01T09:05:00','people':[]}]}
  found=find_series([event],prints,family);self.assertEqual([s['photos'] for s in found],[['f0','f1','f2','f3','f4','f5']])
  # a frame deleted for good is left out, and a removed event is not looked at
  self.assertEqual([s['photos'] for s in find_series([event],prints,family,skip={'f0'})],[['f1','f2','f3','f4','f5']]);self.assertEqual(find_series([{**event,'deleted':True}],prints,family),[])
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
  family=self.server.uploads.family_rules.family
  def fp(bits,colour=100):
   return {'ratio':1.5,'hash':format((1<<bits)-1,'016x'),'rgb':[colour]*768}
  def frame(ident,sec,tags=()):
   return {'id':ident,'date':f'2026-08-12T10:00:{sec:02}','people':list(tags)}
  photos=[frame('a',0),frame('other',1),frame('b',2),frame('c',4),frame('d',6),
          frame('late',20),frame('tags',3,['Ben']),{'id':'date-only','date':'2026-08-12'}]
  fps={p['id']:fp(0) for p in photos}
  fps.update(other=fp(60), b=fp(12), c=fp(24), d=fp(36),late=fp(36))
  self.assertIsNone(similarity(fps['a'],fps['b']))
  self.assertEqual(event_series(photos,fps,{},family),[['a','b','c']])
  prior={'a':{'c'},'c':{'a'}}
  self.assertFalse(any('a' in group and 'c' in group for group in event_series(photos,fps,prior,family)))
  pair=[frame('a',0),frame('b',10)]
  self.assertEqual(event_series(pair,{'a':fp(0),'b':fp(12,131)},{},family),[['a','b']])
  for bad in [fp(13),fp(12,132),dict(fp(12),ratio=2)]:
   self.assertEqual(event_series(pair,{'a':fp(0),'b':bad},{},family),[])
  self.assertEqual(event_series([frame('a',0),frame('b',11)],fps,{},family),[])

 def test_wider_event_matches_movement_and_requires_closer_matches_after_ten_seconds(self):
  from hosting.uploads import event_series
  family=self.server.uploads.family_rules.family
  def matches(seconds, bits, colour, **kwargs):
   photos = [{'id':'a','date':'2026-08-12T10:00:00'},
             {'id':'b','date':f'2026-08-12T10:{seconds//60:02}:{seconds%60:02}'}]
   fps = {'a':{'hash':'0','ratio':1.5,'rgb':[100]*768},
          'b':{'hash':format((1<<bits)-1,'x'),'ratio':1.5,'rgb':[100+colour]*768}}
   return bool(event_series(photos,fps,{},family,**kwargs))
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

if __name__=='__main__':unittest.main()
