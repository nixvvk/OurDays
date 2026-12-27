"""scripts/measure-names.py on an invented album: made-up vectors, no picture and no face."""
import contextlib,importlib.util,io,json,shutil,sqlite3,sys,tempfile,unittest
from datetime import date,timedelta
from pathlib import Path
from unittest.mock import patch
try:import numpy as np
except ModuleNotFoundError:raise unittest.SkipTest('optional recognition dependencies')
from hosting.shared_edits import Store
from hosting.uploads import UploadStore
from .read import VERSION

HERE=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('measure_names',HERE.parent/'scripts'/'measure-names.py')
tool=importlib.util.module_from_spec(spec);spec.loader.exec_module(tool)
UNIT=np.eye(128,dtype=np.float32)
ADULTS={m:'1980-01-01' for m in ('anna','ben','leo','mia')}
PEOPLE=('anna','ben','leo','mia')
NAMES=dict(anna='Anna',ben='Ben',leo='Leo',mia='Mia')

def near(person,draw,cosine=.93):
 """A face of this person: people are at right angles, and two faces of one person have a cosine of about .86."""
 other=draw.normal(size=128);other[:len(PEOPLE)+1]=0
 return (cosine*UNIT[person]+(1-cosine**2)**.5*other/np.linalg.norm(other)).astype(np.float32)

def make(folder,photos,born=None,soft=()):
 """photos: dicts with id, day, names, faces (vectors or None for a face too small to compare) and event."""
 web=folder/'web';(web/'assets').mkdir(parents=True)
 shutil.copy(HERE/'config/family.example.json',web/'family-settings.json')
 (web/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8')
 (web/'assets/index.json').write_text('{"years":[]}',encoding='utf-8')
 path=folder/'album.sqlite3';Store(web,path);UploadStore(web,path,ocr_function=lambda p:{},start_worker=False).close()
 events={}
 for p in photos:events.setdefault(p['event'],[]).append(p)
 with contextlib.closing(sqlite3.connect(path)) as db,db:
  for name,items in events.items():
   listed=[dict(id=p['id'],src='/api/upload-media/'+p['id'][7:]+'/full',date=p['day']+'T10:00:00',people=p['names'],**({'dateFrom':p['dateFrom']} if 'dateFrom' in p else {})) for p in items]
   db.execute('INSERT INTO upload_events VALUES(?,?)',('upload-'+name,json.dumps(dict(id='upload-'+name,title='Day',place='',start=items[0]['day'],
    end=items[-1]['day'],cover=listed[0]['id'],photos=listed))))
  db.executemany('INSERT INTO person_birthday VALUES(?,?)',(born or {}).items())
 with contextlib.closing(sqlite3.connect(str(path)+'.readings-v2.sqlite3')) as db,db:
  db.execute('CREATE TABLE readings(photo TEXT PRIMARY KEY,stamp TEXT,model TEXT,faces TEXT,width INTEGER,height INTEGER)')
  for n,p in enumerate(photos):
   if p['faces'] is None:continue
   faces=[dict(x=(i+1)/(len(p['faces'])+1),y=.4,size=.12,width=.1,height=.12,usable=v is not None,strong=v is not None and p['id'] not in soft,
    vector=(UNIT[127] if v is None else v).astype('<f4').tobytes().hex()) for i,v in enumerate(p['faces'])]
   db.execute('INSERT INTO readings VALUES(?,?,?,?,?,?)',(p['id'],f'{1000+n}-1577880000000000000',VERSION,json.dumps(faces),2000,1500))

def library(days,each=1,people=PEOPLE,seed=7):
 """One photo of each person on every day: `days` occasions for each of them."""
 draw=np.random.default_rng(seed);photos=[]
 for n in range(days):
  day=(date(2018,1,1)+timedelta(days=3*n)).isoformat()
  for person,name in enumerate(people):
   for copy in range(each):
    photos.append(dict(id=f'upload-{len(photos):032x}',day=day,event=f'{n:030x}{person:02x}',names=[NAMES[name]],faces=[near(person,draw)]))
 return photos

class MeasureNamesTests(unittest.TestCase):
 def setUp(self):
  temp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.addCleanup(temp.cleanup);self.folder=Path(temp.name)
  self.draw=np.random.default_rng(11);self.photos=library(40);self.sql=[]
 def add(self,person,names,*others,day='2018-05-01',event='x',faces=None):
  """One more photo: the face of a person, the names of the library, and the faces of other people."""
  ident=f'upload-{1000+len(self.photos):032x}'
  self.photos.append(dict(id=ident,day=day,event=event,names=names,faces=faces if faces is not None else [near(p,self.draw) for p in (person,*others)]))
  return ident
 def measure(self,quick=True,right_time=False,**k):
  make(self.folder,self.photos,**k)
  with contextlib.closing(sqlite3.connect(self.folder/'album.sqlite3')) as db,db:
   for sql,values in self.sql:db.execute(sql,values)
  out=io.StringIO()
  with contextlib.redirect_stdout(out):steps=tool.measure(self.folder,self.folder/'web',quick,right_time)
  self.text=out.getvalue();self.timed=steps.get('right time');return next(iter(steps.values()))

 def test_only_counts_are_printed_and_the_copy_stays_as_it_was(self):
  c=self.measure(quick=False)
  self.assertEqual((dict(c.one),c.photos),({'right':160},160))
  for private in ('Anna','anna','Ben','Leo','Mia','upload','2018','2019',str(self.folder)):self.assertNotIn(private,self.text)
  self.assertIn('Person 5, today: no clear face with this name alone',self.text)
  self.assertEqual([l.split()[0] for l in self.text.splitlines() if ' / ' in l and l.strip()[0]=='0'],['0.68','0.66','0.70','0.68','0.68'])
  self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith('.')],[])
  with contextlib.closing(sqlite3.connect(self.folder/'album.sqlite3')) as db:
   self.assertEqual(db.execute("SELECT (SELECT count(*) FROM person_audit),(SELECT count(*) FROM settings WHERE key='people.announced')").fetchone(),(0,0))

 def test_each_answer_is_counted_apart(self):
  self.add(0,['Ben'])                                          # the library says Ben, the face is Anna's
  half=((UNIT[0]+UNIT[1])/2**.5).astype(np.float32)
  self.add(None,['Anna'],faces=[half],day='2018-05-05',event='y')   # between two people
  self.add(None,['Anna'],faces=[UNIT[90]],day='2018-05-09',event='z')   # like nobody
  self.add(None,['Leo'],faces=[None],day='2018-05-13',event='u')     # too small
  self.add(None,['Leo'],faces=[],day='2018-05-17',event='v');self.photos.append(dict(self.photos[0],id='upload-'+'f'*32,faces=None))
  self.add(0,['Anna','Somebody'],1,day='2018-05-21',event='w')
  c=self.measure()
  self.assertEqual((c.one['right'],c.one['wrong'],c.one['asked']+c.one['askedOther'],c.one['none']),(160,1,1,2))
  self.assertEqual((c.unclear,c.faceless),(1,1))
  self.assertIn('Not asked: 1 with a name that is nobody of the family or from before the birth, 1 without a stored face reading, 1 on',self.text)
  self.assertEqual((c.added[tool.EVERYBODY]['photos'],c.added[tool.EVERYBODY]['one'],c.added[tool.EVERYBODY]['wrongOne']),(161,161,1))
  self.assertEqual(c.added[tool.TODAY]['photos'],0)   # nobody has passed the exam with 40 occasions

 def test_a_group_is_compared_with_all_its_names(self):
  self.add(0,['Anna','Ben'],1);self.add(0,['Anna'],2,day='2018-05-05',event='y');self.add(0,['Anna','Mia'],day='2018-05-09',event='z')
  c=self.measure()
  self.assertEqual({k:c.group[k] for k in ('names','right','asked','none','other')},dict(names=5,right=4,asked=0,none=1,other=1))
  a=c.added[tool.EVERYBODY];self.assertEqual((a['photos']-a['one'],a['otherGroup'],a['wrongOne']),(3,1,0))

 def test_what_belongs_together_is_hidden_together(self):
  # A look that Anna had on one day only, in three events: with one of them known, the others would be named.
  look=dict(day='2018-05-01')
  day=[self.add(None,['Anna'],faces=[near(4,self.draw,.99)],event=e,**look) for e in 'xyz']
  c=self.measure();self.assertEqual((c.one['right'],c.one['none']+c.one['asked']),(160,3))
 def test_the_same_look_on_other_days_is_named(self):
  for n,e in enumerate('xyzw'):self.add(None,['Anna'],faces=[near(4,self.draw,.99)],event=e,day=f'2018-05-0{1+2*n}')
  c=self.measure();self.assertEqual(c.one['right'],164)
 def test_copies_and_series_across_days_are_hidden_together(self):
  days=[self.add(None,['Anna'],faces=[near(4,self.draw,.99)],event=e,day=f'2018-05-0{1+2*n}') for n,e in enumerate('xyzw')]
  self.sql.append(('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members) VALUES(?,?,?,?,?,?)',('s','upload-x',days[0],days[1],'b',json.dumps(days))))
  c=self.measure();self.assertEqual((c.one['right'],c.one['none']+c.one['asked']),(160,4))

 def answer(self,photo,face,member,action='confirm'):
  n=next(i for i,p in enumerate(self.photos) if p['id']==photo)
  self.sql+=[('INSERT INTO person_face VALUES(?,?,?,?,?,?,?,?,?,?)',(f's{face}',photo,.5,.4,.12,2000,1500,f'{1000+n}-1577880000000000000','upright-center-long-v1','')),
   ('INSERT INTO person_face_link VALUES(?,?,?,NULL)',(face,photo,f's{face}')),
   ('INSERT INTO person_choice VALUES(?,?,?,?,1,?,?,?)',(face,photo,action,member,'','','[]'))]
 def test_answers_of_an_administrator_are_hidden_with_the_photo(self):
  for n,e in enumerate('xyz'):self.answer(self.add(None,['Anna'] if n else [],faces=[near(4,self.draw,.99)],event=e),n+1,'anna')
  c=self.measure();self.assertEqual((c.photos,c.one['right'],c.one['none']+c.one['asked']),(162,160,2))
 def test_an_answer_does_not_stop_a_photo_that_is_new_again(self):
  self.answer(self.photos[0]['id'],1,'anna');self.answer(self.photos[1]['id'],2,'','dismiss')
  c=self.measure();self.assertEqual((c.photos,c.added[tool.EVERYBODY]['photos']),(160,160))

 def test_age_and_distance_in_time(self):
  self.photos=[p for p in self.photos if p['names'] in (['Anna'],['Ben'])]
  self.add(0,['Anna'],day='2018-07-20',event='y');self.add(0,['Anna'],day='2021-01-10',event='z')
  c=self.measure(born=dict(anna='1980-01-01',ben='2013-04-10'))
  self.assertEqual({k:sum(v.values()) for k,v in c.age.items() if v},{'16 and older':42,'3 to 5 years':40})
  self.assertEqual({k:sum(v.values()) for k,v in c.gap.items() if k in ('up to 3 years','up to half a year')},{'up to 3 years':1,'up to half a year':1})

 def test_the_exam_says_what_is_missing(self):
  self.assertEqual((tool.needed(0,tool.WRONG),tool.needed(1,tool.WRONG),tool.needed(0,tool.OTHERS)),(149,236,598))
  self.measure()
  self.assertIn('occasions with a sure name: 40 with 0 wrong, needs 149; occasions of other people: 120 with 0 wrong, needs 598',self.text)
 def test_only_people_who_passed_the_exam_go_in(self):
  self.photos=library(200);self.photos[0]['faces']=[near(1,self.draw)]
  c=self.measure(born=ADULTS);a=c.added[tool.TODAY]
  # One face of Anna's photos is Ben's. With 200 occasions one wrong name is too many for him, so none of his photos goes in.
  self.assertEqual((a['photos'],a['wrongOne'],c.added[tool.EVERYBODY]['wrongOne']),(599,0,1));self.assertEqual(self.text.count('today: passed'),3)
  self.assertIn('not passed. occasions with a sure name: 201 with 1 wrong, needs 236; ',self.text)

 def held(self,c,name=None):return {k:v for k,v in c.held[name or tool.EVERYBODY].items() if v}
 def test_why_a_sure_photo_does_not_go_in(self):
  mix=lambda c,other:(c*UNIT[0]+(1-c*c)**.5*UNIT[other]).astype(np.float32)
  self.add(None,['Anna'],faces=[mix(.62,80)],event='y')                 # enough for a suggestion only
  self.add(None,['Anna'],faces=[near(0,self.draw,.86)],day='2019-08-01',event='z')                       # more than a year after all examples
  blurred=self.add(0,['Anna'],day='2018-05-05',event='u')
  self.answer(self.photos[0]['id'],1,'anna')
  c=self.measure(soft={blurred})
  self.assertEqual(self.held(c),{tool.SCORE:1,tool.YEAR:1,tool.FACE:1})
  self.assertEqual((c.one['right'],c.added[tool.EVERYBODY]['photos']),(163,160))
  # With today's exam nobody has passed, so the others wait for that.
  self.assertEqual(self.held(c,tool.TODAY),{tool.SCORE:1,tool.YEAR:1,tool.FACE:1,tool.EXAM:160})
  self.assertRegex(self.text,r'the person has not passed the exam +160 +\d+ +0\n')
 def test_a_child_waits_for_an_example_of_that_age(self):
  self.add(0,['Anna'],day='2018-11-20',event='y')
  c=self.measure(born=dict(ADULTS,anna='2017-01-01'));self.assertEqual(self.held(c),{tool.GROWN:1})
 def test_a_year_without_a_photo_of_this_person_alone(self):
  # In January 2019 the examples of November are near enough. The other rule wants a photo of Anna alone from 2019.
  self.photos=[p for p in library(40) if p['names']!=['Anna']]
  for n in range(20):self.add(0,['Anna'],day=(date(2018,10,1)+timedelta(days=3*n)).isoformat(),event=f'{n:032x}')
  self.add(0,['Anna'],day='2019-01-10',event='y')
  self.assertEqual(self.held(self.measure()),{tool.ALONE_YEAR:1})
 def test_a_guessed_date(self):
  for born in ({},ADULTS):
   self.setUp();self.photos[0].update(dateFrom='estimated',faces=[near(0,self.draw,.86)])
   self.assertEqual(self.held(self.measure(born=born)),{tool.DATE:1})
 def test_one_undated_example_among_the_best_three_holds_a_photo_back(self):
  face=near(0,self.draw);self.photos[0].update(dateFrom='estimated',faces=[face]);self.photos[40]['faces']=[face]
  self.assertEqual({k for k in self.held(self.measure())},{tool.DATE,tool.YEAR})
  self.setUp();self.photos[0].update(dateFrom='estimated',faces=[face]);self.photos[40]['faces']=[face]
  self.assertEqual(self.held(self.measure(born=ADULTS)),{tool.DATE:1})
 def test_the_right_time_beside_the_rule_of_today(self):
  face=near(0,self.draw);self.photos[0].update(dateFrom='estimated',faces=[face]);self.photos[40]['faces']=[face]
  c=self.measure(right_time=True)
  self.assertEqual((self.held(c),self.held(self.timed)),({tool.DATE:1,tool.YEAR:1},{tool.DATE:1}))
  self.assertEqual((dict(c.sure[tool.BORN]),dict(self.timed.sure[tool.BORN])),({'faces':160,'right':158,'wrong':0,'children':0},{'faces':160,'right':159,'wrong':0,'children':0}))
  self.assertEqual((c.inside[tool.EVERYBODY,tool.ALL]['photos'],self.timed.inside[tool.EVERYBODY,tool.ALL]['photos']),(158,159))
  best=tool.shared_exam.VARIANTS[2].name
  self.assertEqual((c.exams.shared[best]['checked'],self.timed.exams.shared[best]['checked']),(157,159))
  self.assertEqual(c.one,self.timed.one)     # which names come into question stays as it is
  self.assertRegex(self.text,r'everybody +today +160 +158 .*\n +everybody +right time +160 +159 ')
  self.assertIn('Person 4 with exam C: passed. With the right time: passed',self.text)
  for private in ('Anna','anna','Ben','Leo','Mia','upload',str(self.folder)):self.assertNotIn(private,self.text)
 def test_it_is_off_by_default(self):
  self.measure();self.assertIsNone(self.timed);self.assertNotIn('right time, beside',self.text)
 def test_children_are_counted_apart(self):
  self.photos[2]['faces']=[near(3,self.draw)]     # the library says Leo, the face is Mia's
  self.photos[6]['faces']=[near(0,self.draw)]     # and Anna's
  c=self.measure(right_time=True,born=dict(ADULTS,leo='2010-01-01',mia='2012-01-01'))
  for x in (c,self.timed):
   self.assertEqual((x.sure[tool.ALL]['faces'],x.sure[tool.ALL]['wrong'],x.sure[tool.CHILD]['faces'],x.sure[tool.CHILD]['wrong'],x.sure[tool.CHILD]['children']),(160,2,80,2,1))
   self.assertEqual((x.inside[tool.EVERYBODY,tool.CHILD]['photos'],x.inside[tool.EVERYBODY,tool.CHILD]['wrongOne'],x.sure[tool.BORN]['faces']),(80,2,0))
 def test_too_few_examples_from_the_right_time(self):
  self.add(0,['Anna'],day='2021-01-10',event='y')
  self.measure(right_time=True);self.assertEqual(self.held(self.timed),{tool.FEW:1})
 def test_the_library_has_more_examples_than_the_album_compares_with(self):
  # 64 photos of Anna from one time are taken first. Her eight of 2021 are not among them.
  self.photos=library(100)
  for n in range(1,9):self.add(0,['Anna'],day=f'2021-0{n}-10',event=f'late{n}')
  self.measure(right_time=True);self.assertEqual(self.held(self.timed),{tool.KEPT:8})
 def test_not_sure_enough_with_the_right_time(self):
  weak=lambda n:(.66*UNIT[0]+(1-.66**2)**.5*UNIT[80+n]).astype(np.float32)
  for n in range(3):self.add(None,['Anna'],faces=[weak(n)],day=f'2021-0{1+n}-10',event=f'late{n}')
  self.add(0,['Anna'],faces=[UNIT[0]],day='2021-04-10',event='z')
  self.measure(right_time=True);self.assertEqual(self.held(self.timed)[tool.LOW],1)

 def test_an_open_question_about_a_photo(self):
  p=self.photos[0]['id'];self.sql.append(("INSERT INTO review_items(kind,photo,score,source,state,created_at) VALUES('sensitive',?,.5,'','open','')",(p,)))
  c=self.measure();self.assertEqual((self.held(c),c.added[tool.EVERYBODY]['photos']),({tool.DECIDED:1},159))

 def test_an_error_names_the_place_and_nothing_private(self):
  make(self.folder,self.photos)
  with contextlib.closing(sqlite3.connect(self.folder/'album.sqlite3.readings-v2.sqlite3')) as db,db:db.execute("UPDATE readings SET faces='[{\"Anna\":1}]'")
  with patch.object(sys,'argv',['measure-names.py',str(self.folder)]):said=tool.main()
  self.assertRegex(said,r'^Stopped by KeyError at measure-names\.py:\d+ > ');self.assertNotIn('Anna',said);self.assertNotIn(str(self.folder),said)
  self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith('.')],[])
 def test_a_folder_that_is_no_album(self):
  with patch.object(sys,'argv',['measure-names.py',str(self.folder)]):self.assertEqual(tool.main(),'The folder has no album.sqlite3')
