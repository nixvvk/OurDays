"""Admin all-years series and hidden cover tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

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
  def pair(photos,prints,family):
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
  self.assertEqual(list(scene_candidates(photos,fp,self.server.uploads.family_rules.family)),[ids[:4]])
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

if __name__=='__main__':unittest.main()
