"""Admin cover journey, year cover, and event cover tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event
import types, test_admin_training
TrainingTests = types.SimpleNamespace(root_url=test_admin_training.TrainingTests.root_url)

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

if __name__=='__main__':unittest.main()
