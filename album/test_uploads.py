import io,json,re,shutil,sqlite3,tempfile,unittest,hashlib,threading,urllib.request,urllib.error,time
from pathlib import Path
import test_kept_files  # refuses writes into kept originals from here on
from PIL import Image,ImageDraw,ImageFont
from hosting.uploads import UploadStore,document_signals,MAX_FILE
from hosting.shared_edits import serve


def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.accounts.lock:
        server.admin.accounts.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return 'album_admin=' + token
class LocationSourceTests(unittest.TestCase):
 def photo(self,attrs='',body=''):
  im=Image.new('RGB',(16,16))
  im.info['xmp']=(f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
                  f'<rdf:Description xmlns:e="http://ns.adobe.com/exif/1.0/" {attrs}>{body}</rdf:Description>'
                  '</rdf:RDF></x:xmpmeta>').encode()
  return im
 def test_exif_first_then_embedded_xmp_and_real_coordinates_near_zero(self):
  from hosting.uploads import _embedded_location,located,metadata
  im=self.photo('e:GPSLatitude="0,30S" e:GPSLongitude="0,15,0E"')
  self.assertEqual(_embedded_location(im,im.getexif()),dict(lat=-.5,lon=.25))
  # Both hemisphere representations occur in image readers.
  class Exif:
   def get_ifd(self,key):return {1:b'S',2:(13,0,0),3:'W',4:(24,30,0)}
  self.assertEqual(_embedded_location(im,Exif()),dict(lat=-13,lon=-24.5))
  self.assertTrue(located(dict(lat=0,lon=.01)))
  self.assertFalse(located(dict(lat=0,lon=0)))
  self.assertFalse(located(dict(lat=90.5,lon=134)))
  im=self.photo(body='<e:GPSLatitude>13.5</e:GPSLatitude><e:GPSLongitude>-24.5</e:GPSLongitude>')
  self.assertEqual(metadata(im,{})['lon'],-24.5)
  # A real encoded file also passes the same reader.
  from PIL.PngImagePlugin import PngInfo
  info=PngInfo()
  info.add_itxt("XML:com.adobe.xmp",im.info['xmp'].decode())
  stream=io.BytesIO()
  im.save(stream,format='PNG',pnginfo=info)
  with Image.open(stream) as photo:
   self.assertEqual(metadata(photo,{})['lat'],13.5)
 def test_invalid_missing_and_unrelated_packets_leave_room_for_library_data(self):
  from hosting.uploads import metadata,clean_hints
  for attrs in ('e:GPSLatitude="13N"','e:GPSLongitude="24W"',
                'e:GPSLatitude="0" e:GPSLongitude="0"','e:GPSLatitude="13,61N" e:GPSLongitude="24W"',
                'e:GPSLatitude="13N" e:GPSLongitude="nan"', 'e:GPSLatitude="13N" e:GPSLongitude="24N"',
                'rdf:about="other" e:GPSLatitude="13N" e:GPSLongitude="24W"'):
   self.assertNotIn('lat',metadata(self.photo(attrs),{}))
  self.assertEqual(clean_hints(None,None,None,'0,0'),{})
  for packet in [b'not xml',b'<!DOCTYPE x><x/>',b' '*(1024*1024+1)]:
   im=self.photo()
   im.info['xmp']=packet
   self.assertNotIn('lon',metadata(im,{}))

class ScoreProtocolTests(unittest.TestCase):
 def test_private_ceilings_survive_missing_evidence_and_never_relax_a_hide(self):
  from hosting import privacy_rounds as r,screening as s
  def example(*values):
   scores=dict.fromkeys(s.FIELDS,0.)
   scores.update(zip(s.ZONES,values))
   return scores
  a,b,c=s.ZONES
  first=r.fit([(example(0,0,.459),'hide',None)]+[(example(0,0,.60),'keep',None)]*9)
  self.assertEqual(first['thresholds'][c],.45)
  self.assertEqual(s.classify(example(0,0,.46),first['thresholds']),'hold')
  more=r.fit([(example(0,0,.68),'keep','breast'),(example(0,0,.48),'keep',None)]*5,first,lost=0)
  self.assertEqual(more['thresholds'],{a:.25,b:.25,c:.45})
  self.assertEqual(r.fit([(example(.20),'hide',None)])['thresholds'][a],.20)
  self.assertEqual(r.fit([(example(.20,.30),'hide',None)])['thresholds'][a],.25)
  self.assertEqual(r.fit([(example(.53,.20),'keep',None)])['thresholds'][a],.25)
  for level in (.19,.71):
   bad=dict(first,model=r.Privacy.model,thresholds={a:level,b:.25,c:.25})
   self.assertIsNone(r.Privacy.read_rule(json.dumps(bad)))
  self.assertIsNone(r.Privacy.read_rule(json.dumps(dict(first,model='foreign'))))

 def test_bounds_and_unambiguous_training_only(self):
  from hosting import screening as s, privacy_rounds as r
  def example(*values):
   scores=dict.fromkeys(s.FIELDS,0.)
   scores.update(zip(s.ZONES,values))
   return scores
  a,b,c=s.ZONES
  holds=[(example(.31),'hide',None),(example(.32,.33),'keep',None),(example(.31),'unsure','female')]
  self.assertEqual(r.fit(holds)['thresholds'],{a:.25,b:.25,c:.25})
  keep=[(example(0,0,.299),'keep',None)]*60
  self.assertGreater(r.fit(keep)['thresholds'][c],.299)
  result=r.fit(keep+[(example(0,0,.30),'hide','breast'),(example(.01),'hide','female')])
  self.assertEqual(result['thresholds'],{a:.25,b:.25,c:.30})
  self.assertEqual(result['misses'],1)
  self.assertEqual(r.fit([(example(.89),'keep','female')]*60)['thresholds'][a],.25)
  self.assertEqual(r.fit([(example(0,0,.89),'keep','breast')]*60)['thresholds'][c],.7)
  self.assertEqual(r.fit([(example(.21),'hide','female')])['thresholds'][a],.20)
  self.assertEqual(s.classify(example(0,0,.29),result['thresholds']),'clear')
  self.assertEqual(s.classify(example(0,0,.30),result['thresholds']),'hold')
  self.assertEqual(s.classify(dict(example(),erotic=.84),result['thresholds']),'clear')

 def setUp(self):
  from hosting import screening as s
  self.s=s
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  self.root=Path(self.tmp.name)
  (self.root/'privacy_worker.py').write_bytes(b'current')
  self.image=self.root/'made-up.jpg'
  self.image.write_bytes(b'picture')
  self.scores=dict.fromkeys(s.FIELDS,0.)
  self.request=b'A'*16

 def gate(self,reply,timeout=False,legacy=False):
  from unittest.mock import Mock,patch
  from hosting.uploads import PrivacyGate
  child=Mock(stdin=io.BytesIO(),stdout=io.BytesIO(reply))
  child.poll.return_value=None
  child.kill.side_effect=lambda: setattr(child.poll,'return_value',-1)
  timer=Mock()
  if timeout:timer.start.side_effect=child.kill
  gate=PrivacyGate(self.root)
  with patch('subprocess.Popen',return_value=child) as start,patch('threading.Timer',return_value=timer),\
    patch('secrets.token_bytes',return_value=self.request),patch.object(self.s,'legacy',return_value=legacy):
   result=gate.check(self.image)
  self.assertEqual('--scores-v1' in start.call_args.args[0],not legacy)
  if result=='unavailable':
   self.assertIsNone(gate.child)
   child.wait.assert_called_once()
  else:
   self.assertNotIn(b'made-up.jpg',child.stdin.getvalue())
   self.assertTrue(child.stdin.getvalue().endswith(b'picture'))
  gate.close()
  return result

 def response(self,**changes):
  import privacy_worker
  payload=json.loads(privacy_worker.response(self.request,self.scores))
  return json.dumps(dict(payload,**changes)).encode()+b'\n'

 def test_closed_on_short_long_broken_wrong_stale_missing_or_legacy_score_replies(self):
  values=self.scores
  for reply in [b'',b'clear\n',b'\xff\n',b'{\n',b' '*4096+self.response(),self.response()[:-1],
    self.response(version=2),self.response(version=True),self.response(request='wrong'),
    self.response(models=[]),self.response(scores={}),self.response(path='extra'),
    self.response().replace(b'{',b'{"version":1,',1),self.response(scores=dict(values,other=0))]:
   self.assertEqual(self.gate(reply),'unavailable')
  for bad in [True,None,'0',-0.1,1.1,float('nan'),float('inf')]:
   self.assertEqual(self.gate(self.response(scores=dict(values,context=bad))),'unavailable')
  self.assertEqual(self.gate(self.response(),timeout=True),'unavailable')
  self.assertEqual(self.gate(b'clear\n',legacy=True),'clear')
  self.assertEqual(self.gate(self.response(),legacy=True),'unavailable')

 def test_all_signals_and_private_upload_precedence(self):
  from hosting import privacy_rounds as r
  from types import SimpleNamespace
  worker=SimpleNamespace(uploads=SimpleNamespace(screening=True))
  # Buttocks and anus alone never hold. A private scene from .40 does.
  for key,start in [('BUTTOCKS_EXPOSED',.45),('ANUS_EXPOSED',.30)]:
   item=dict(self.scores,**{key:start})
   self.assertEqual(self.gate(self.response(scores=item)),('clear','clear'))
   self.assertEqual(r.Privacy.rating(worker,item,{}),('sure-no',0))
   self.assertIsNone(r.Privacy.auto_kind(worker,item,{}))
   for zone in self.s.ZONES:
    self.assertEqual(r.Privacy.auto_kind(worker,dict(item,**{zone:.25}),{}),'sensitive')
  scene=dict(self.scores,context=.40)
  self.assertEqual(self.gate(self.response(scores=dict(self.scores,context=.399))),('clear','clear'))
  self.assertEqual(self.gate(self.response(scores=scene)),('hold','clear'))
  self.assertEqual(r.Privacy.auto_kind(worker,scene,{}),'sensitive')
  self.assertEqual(r.Privacy.rating(worker,scene,{})[1],1)
  for key in self.s.ZONES:
   self.assertEqual(self.gate(self.response(scores=dict(self.scores,**{key:.249}))),('clear','clear'))
   self.assertEqual(self.gate(self.response(scores=dict(self.scores,**{key:.25}))),('hold','clear'))
  values=dict(self.scores,erotic=.8,screen=.82)
  self.assertEqual(self.s.classify(values),'clear')
  self.assertEqual(self.gate(self.response(scores=values)),('clear','screenshot'))
  self.assertEqual(self.gate(self.response(scores=dict(values,erotic=.79,paper=.93))),('clear','document'))

 def test_zones_and_scene_hold_and_rules_from_the_old_start_are_not_reused(self):
  from hosting import privacy_rounds as r
  s=self.s
  # Erotic, buttocks and anus scores alone never hold.
  values=dict(self.scores,erotic=1.,BUTTOCKS_EXPOSED=1.,ANUS_EXPOSED=1.)
  self.assertEqual(s.admission(values),('clear','clear'))
  self.assertEqual(r.Privacy.group(None,values,{}),'')
  self.assertEqual(r.Privacy.rating(None,values,{}),('sure-no',0))
  self.assertEqual(s.admission(dict(values,context=.40)),('hold','clear'))
  # Thresholds learned under the .60 start are dropped. Hide ceilings stay.
  old=dict(thresholds=dict.fromkeys(s.ZONES,.60),ceilings=dict.fromkeys(s.ZONES,.70))
  self.assertEqual(s.limits(old),dict(dict.fromkeys(s.ZONES,.25),context=.40))
  old['ceilings'][s.ZONES[2]]=.20
  self.assertEqual(s.limits(old)[s.ZONES[2]],.20)
  weak=dict(values,**{s.ZONES[2]:.22})
  self.assertEqual(s.admission(weak,s.limits(old)),('hold','clear'))
  current=dict(old,thresholds=dict.fromkeys(s.ZONES,.45),ruleVersion=s.RULE_VERSION)
  self.assertEqual(s.limits(current),{s.ZONES[0]:.25,s.ZONES[1]:.25,s.ZONES[2]:.20,'context':.40})
  self.assertEqual(r.fit([],current)['ruleVersion'],s.RULE_VERSION)
  # A learned zone threshold never relaxes the scene check.
  self.assertEqual(s.classify(dict(values,context=.41),s.limits(current)),'hold')
  self.assertEqual(s.admission(dict(values,paper=.90)),('clear','document'))
  self.assertEqual(s.admission(dict(values,screen=.90)),('clear','screenshot'))
  self.assertEqual(s.admission(dict(values,paper=.90,MALE_GENITALIA_EXPOSED=.6)),('hold','document'))

 def test_review_offsets_are_bounded_and_do_not_weaken_hard_checks(self):
  from hosting import privacy_rounds as r
  v=dict(self.scores,context=.46)
  keep=(v,'keep',None)
  original=r.fit([keep]*4)
  self.assertEqual(original['reviewOffsets']['context'],0)
  newer=r.fit([keep]*5)
  offsets=newer['reviewOffsets']
  self.assertEqual(offsets['context'],3)
  # Review offsets are rollback metadata. They never relax the scene check.
  self.assertEqual(self.s.classify(v,self.s.limits(newer)),'hold')
  self.assertEqual(self.s.classify(dict(v,context=.39,erotic=.8),self.s.limits(newer)),'clear')
  self.assertEqual(self.s.classify(dict(v,**{self.s.ZONES[0]:.60}),self.s.limits(newer)),'hold')
  veto=r.fit([keep]*6+[(v,'hide',None)],newer)
  self.assertEqual(r.fit([keep]*7,veto)['reviewOffsets']['context'],0)
  self.assertIsNone(r.Privacy.read_rule(json.dumps(dict(newer,model=r.Privacy.model,reviewBlocks=['context']))))
  self.assertIsNone(r.Privacy.read_rule(json.dumps(dict(newer,model=r.Privacy.model,reviewOffsets={'context':6}))))
  for key in ('reviewOffsets','reviewBlocks'):del original[key]
  self.assertIsNotNone(r.Privacy.read_rule(json.dumps(dict(original,model=r.Privacy.model))))

 def test_both_readers_run_and_old_requests_keep_their_verdict(self):
  import privacy_worker as worker
  from unittest.mock import Mock
  model=object.__new__(worker.Detector)
  model.regional_scores=Mock(return_value=(object(),[(k,.9) for k in worker.EXPOSED]))
  model.image_scores=Mock(return_value=(.51,.02,.99,.1))
  result=model.score(b'example')
  self.assertEqual(result['paper'],.99)
  model.image_scores.assert_called_once()
  self.assertEqual(model.classify(b'example'),'hold')
  self.assertEqual(set(result),set(self.s.FIELDS))
  self.assertEqual(self.s.decode(worker.response(self.request,result).encode()+b'\n',self.request),result)

class PrivacyModelTests(unittest.TestCase):
 def test_offline_runtime_opts_out_before_import(self):
  import builtins, os, sys, privacy_worker as worker
  from unittest.mock import Mock, patch
  runtime=Mock()
  real_import=builtins.__import__
  def observe(name,*args,**kwargs):
   if name=='onnxruntime':
    self.assertEqual(os.environ.get('ORT_DISABLE_TELEMETRY'),'1')
    return runtime
   return real_import(name,*args,**kwargs)
  with patch.dict(os.environ,ORT_DISABLE_TELEMETRY='0'), patch.dict(sys.modules):
   sys.modules['onnxruntime']=runtime
   with self.assertRaises(RuntimeError):worker._offline_runtime()
   del sys.modules['onnxruntime']
   with patch('builtins.__import__',observe):
    self.assertIs(worker._offline_runtime(),runtime)
   runtime.disable_telemetry_events.assert_called_once_with()

 def test_verify_rejects_missing_wrong_size_corrupt_and_linked_models(self):
  import sys, privacy_worker as worker
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'model'
   blob=b'synthetic';digest=hashlib.sha256(blob).hexdigest()
   with self.assertRaises((ValueError,OSError)):worker.verify_file(path,len(blob),digest)
   path.write_bytes(blob)
   worker.verify_file(path,len(blob),digest)
   with self.assertRaises(ValueError):worker.verify_file(path,len(blob)+1,digest)
   path.write_bytes(b'Synthetic')
   with self.assertRaises(ValueError):worker.verify_file(path,len(blob),digest)
   if sys.platform!='win32':
    path.write_bytes(blob)
    link=path.with_name('link');link.symlink_to(path)
    with self.assertRaises(ValueError):worker.verify_file(link,len(blob),digest)

 def test_all_four_files_verified_before_opening_a_session(self):
  import privacy_worker as worker
  from types import SimpleNamespace
  from unittest.mock import patch
  with tempfile.TemporaryDirectory() as folder:
   area=Path(folder)
   def fixture(name):
    data=name.encode()
    (area/name).write_bytes(data)
    return (name,len(data),hashlib.sha256(data).hexdigest())
   clip=tuple(fixture(row[0]) for row in worker.CLIP_FILES)
   region=fixture(worker.REGION_FILE[0])
   spec=SimpleNamespace(origin=str(area/'__init__.py'))
   with patch('importlib.util.find_spec',return_value=spec),patch('importlib.metadata.version',return_value='3.4.2') as version, \
        patch.object(worker,'CLIP_FILES',clip),patch.object(worker,'REGION_FILE',region):
    self.assertEqual(worker.verify_models(area),area/region[0])
    for name,size,digest in (*clip,region):
     with self.subTest(name=name):
      (area/name).write_bytes(b'x'*size)
      with self.assertRaisesRegex(ValueError,'checksum'):worker.Detector(area)
      fixture(name)
    version.return_value='other'
    with self.assertRaises(ValueError):worker.verify_models(area)

def without_text_reader(store):
 # On a computer without tesseract the plain service takes no uploads. These tests are not about reading text, so there
 # they run as the home album does: photos go in and none is held back as a document.
 if not store.available:store.ocr_function=lambda p:{'suspected':False,'reason':''};store.available=True
 return store

def checked(store,batch):
 # The service's own checker can run beside a test and take a file first; the test's process_one() then leaves the file
 # to it. Wait until every file of the batch has been checked, as an import app does before it publishes.
 for _ in range(1200):
  con=store.connect()
  try:busy=con.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",(batch,)).fetchone()
  finally:con.close()
  if not busy:return
  time.sleep(.05)
 raise AssertionError('upload check did not finish in 60 s')

def photo(seed=1,date=True):
 im=Image.new('RGB',(480,320),(40+seed*9,80,110));d=ImageDraw.Draw(im)
 for n in range(12):d.rectangle((n*39,20+n*7,n*39+18,240-n*4),fill=((n*31+seed*50)%255,180,n*17))
 exif=Image.Exif()
 if date:exif[36867]='2025:07:18 12:34:56'
 exif[270]='private caption';exif[315]='PRIVATE NAME';out=io.BytesIO();im.save(out,'JPEG',exif=exif,quality=95);return out.getvalue()

def rgb_profile(adobe=False):
 # Synthetic matrix profiles. Start with a generated sRGB white point and
 # transfer curves, and set the three D50-adapted colourants.
 import struct
 from PIL import ImageCms
 raw=bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes())
 columns=((.609756,.311124,.019481),(.205240,.625656,.060890),(.149224,.063220,.744839)) if adobe else (
  (.51512,.2412,-.00105),(.29198,.69225,.04188),(.1571,.06655,.78407))
 colours=dict(zip((b'rXYZ',b'gXYZ',b'bXYZ'),columns))
 for i in range(struct.unpack_from('>I',raw,128)[0]):
  index=132+12*i
  tag,start,length=struct.unpack_from('>4sII',raw,index)
  if tag in colours:struct.pack_into('>iii',raw,start+8,*(round(x*65536) for x in colours[tag]))
  if adobe and tag in (b'rTRC',b'gTRC',b'bTRC'):
   # One curve sample encodes an 8.8 fixed point gamma of 2.2.
   assert length>=16
   struct.pack_into('>4sIIHxx',raw,start,b'curv',0,1,563)
   struct.pack_into('>I',raw,index+8,14)
 return bytes(raw)

class DocumentScoreTests(unittest.TestCase):
 def test_page_starter_needs_combined_evidence_and_respects_household_rule(self):
  from hosting import document_scores as d
  page=dict(ocr=1,lines=6,words=18,unique=12,height=.55)
  self.assertNotEqual(d.verdict(page,{}),'document')
  page['paper']=.02
  self.assertEqual(d.verdict(page,{}),'document')
  self.assertNotEqual(d.verdict(dict(page,ocr=0),{}),'document')
  self.assertEqual(d.verdict(page,dict(starter=2,count=30,screenshot=[0.]*len(d.features({})))),'document')
  self.assertNotEqual(d.verdict(dict(ocr=1,words=5),{}),'document')
  self.assertNotEqual(d.verdict(dict(ocr=1,paper=.49),{}),'document')
  self.assertEqual(d.verdict(dict(page,marker=1),{}),'screenshot')
  prior=dict(count=100,document=[-1.]*len(d.features({})))
  self.assertNotEqual(d.verdict(page,prior),'document')
  self.assertEqual(d.verdict(dict(page,mrz=1),prior),'document')

 def empty_album(self,path):
  import sqlite3
  from contextlib import closing
  with closing(sqlite3.connect(path)) as db:db.execute('CREATE TABLE admin_purged(photo TEXT PRIMARY KEY)')
  return path

 def test_repeated_ordinary_answers_never_erase_strong_evidence(self):
  from hosting import document_scores as d
  model=d.fit([({'ocr':1},'ordinary')]*400)
  for flag in ('marker','screenshot','bar'):
   self.assertGreaterEqual(d.probabilities({flag:1},model)[1],.95)
  legacy={'count':400,'screenshot':[-12.]*len(d.features({}))}
  for flag in ('marker','screenshot','bar'):
   self.assertGreaterEqual(d.probabilities({flag:1},legacy)[1],.95)
  self.assertFalse(model)
  self.assertFalse(d.fit([({},'document')]*40))
  self.assertFalse(d.fit([({},'document')]*7+[({},'ordinary')]*300))
  self.assertNotEqual(d.probabilities({'ocr':0},{}),d.probabilities({'ocr':1},{}))
  self.assertEqual(d.probabilities({'screen':4,'paper':2},{}),(1.,1.))
 def test_only_the_validated_output_is_used(self):
  from hosting import document_scores as d
  yes={'ocr':1,'lines':12,'words':60}
  no={'ocr':1}
  # The most recent fifth contradicts the training set for both classes.
  bad=[(no,'document'),(yes,'ordinary')]*16+[(yes,'document'),(no,'ordinary')]*4
  self.assertEqual(d.fit(bad),{})
  reliable=[(yes,'document'),(no,'ordinary')]*20
  learned=d.fit(reliable)
  self.assertIn('document',learned)
  self.assertNotIn('screenshot',learned)
  self.assertEqual(d.probabilities(no,learned)[1],d.probabilities(no,{})[1])
  self.assertEqual(learned,d.fit(iter(reliable)))
 def test_cache_expiry_versions_erasure_and_recovery(self):
  from hosting import document_scores as d
  with tempfile.TemporaryDirectory() as folder:
   database=Path(folder)/'album.db'
   cache=d.Cache(self.empty_album(database))
   cache.write('one','documents','v1','old',{'ocr':1})
   self.assertEqual(cache.all('documents','v1',current=lambda p:'new'),{})
   cache.write('two','documents','v2','now',{'ocr':0})
   self.assertIsNone(cache.read('one','documents','v2','old'))
   self.assertEqual(cache.read('one','documents','v1','old'),{'ocr':1})
   cache.erase('two')
   self.assertIsNone(cache.read('two','documents','v2','now'))
   cache.path.write_bytes(b'broken cache')
   self.assertIsNone(cache.read('two','documents','v2','now'))
   cache.write('three','documents','v2','now',{'ocr':1})
   self.assertEqual(cache.read('three','documents','v2','now'),{'ocr':1})
   if __import__('os').name!='nt':
    target=Path(folder)/'unchanged'
    target.write_bytes(b'leave alone')
    cache.path.unlink()
    cache.path.symlink_to(target)
    with self.assertRaises(ValueError):cache.write('x','documents','v2','t',{})
    self.assertEqual(target.read_bytes(),b'leave alone')
 def test_learned_document_admission_keeps_identity_and_bank_fields(self):
  from hosting import document_scores as d
  ordinary=d.fit([({'dense':1,'lines':12,'words':61},'ordinary')]*80)
  strong=dict(count=600,document=[-20.]+[0.]*len(d.FIELDS))
  self.assertEqual(d.verdict({'dense':1},strong),'clear')
  for key in ('bank','mrz','identity'):
   self.assertEqual(d.verdict({key:1,'dense':1},strong),'document')
  # One-sided answers never activate a weaker model.
  self.assertNotIn('document',ordinary)
  self.assertEqual(d.verdict({'dense':1,'lines':12,'words':61},ordinary),'document')
  self.assertEqual(d.verdict({'ocr':0,'paper':.7},{}),'document')
  self.assertEqual(d.verdict({'ocr':0,'screen':.9},{}),'screenshot')
  self.assertEqual(d.verdict({'ocr':0,'marker':1},ordinary),'screenshot')
  self.assertEqual(d.verdict({'ocr':0,'ratio':1.5},{}),'clear')

 def test_three_rounds_improve_held_out_numeric_predictions(self):
  from hosting import document_scores as d
  train=[({'ocr':0,'ratio':1.65,'paper':.34},'document'),({'ocr':0,'ratio':1.3,'paper':.2},'ordinary')]*15
  held=[({'ocr':0,'ratio':1.7,'paper':.36},1),({'ocr':0,'ratio':1.35,'paper':.24},0)]
  def loss(rule):return sum((d.probabilities(x,rule)[0]-y)**2 for x,y in held)
  rounds=[d.fit(train[:n]) for n in (16,22,30)]
  self.assertEqual([rule['count'] for rule in rounds],[16,22,30])
  self.assertLess(loss(rounds[-1]),loss(rounds[0]))
  self.assertLess(loss(rounds[0]),loss({}))

 def test_save_numbers_only_and_distinguish_missing_checks(self):
  from hosting import document_scores as d
  from hosting.uploads import read_document
  with tempfile.TemporaryDirectory() as folder:
   panel=Path(folder)/'scene.jpg';Image.new('RGB',(960,650),'navy').save(panel)
   def fields(path,features):
    lines=['header','1\t1\t0\t0\t0\t0\t0\t0\t960\t650\t-1\t']
    for n in range(72):
     lines.append(f'5\t1\t1\t1\t{n//4}\t{n}\t240\t{30+n//4*22}\t80\t20\t88\tfictional{n}')
    return read_document('\n'.join(lines),path,features=features)
   scores=d.extract(panel,reader=fields)
   self.assertEqual((scores['lines'],scores['words'],scores['unique'],scores['dense']),(18,72,72,1))
   self.assertNotIn('marker',scores)
   self.assertTrue(all(type(v) in (float,int) for v in scores.values()))
   no_ocr=d.extract(panel)
   self.assertEqual(no_ocr['ocr'],0);self.assertNotIn('mrz',no_ocr)
   clipped=d.extract(panel,vision=lambda path:dict(paper=-1,screen=2))
   self.assertEqual((clipped['paper'],clipped['screen']),(0.,1.))
   self.assertNotIn('fictional',str(scores))
   cache=d.Cache(self.empty_album(Path(folder)/'state.db'))
   stamp=d.stamp(panel,None)
   cache.write('photo-a','documents','v1',stamp,scores)
   self.assertEqual(cache.read('photo-a','documents','v1',stamp),scores)
   self.assertIsNone(cache.read('photo-a','documents','v2',stamp))
   self.assertNotIn(b'fictional',cache.path.read_bytes())
   for value in ('sample',float('nan'),{'text':'secret'}):
    with self.assertRaises(ValueError):cache.write('photo-a','documents','v1',stamp,{'words':value})
   with self.assertRaises(ValueError):cache.write('photo-a','documents','v1',stamp,{'unknown':1})
   Image.new('RGB',(600,960),'red').save(panel)
   self.assertIsNone(cache.read('photo-a','documents','v1',d.stamp(panel,None)))
   if __import__('os').name!='nt':self.assertEqual(cache.path.stat().st_mode&0o777,0o600)
 def test_field_flags_and_two_independent_outputs(self):
  from hosting import document_scores as d
  for word,flag in [('TESTCODE<<EXAMPLE','mrz'),('IBAN AB12 3456 7890 1234 56','bank')]:
   scores={};document_signals(word,features=scores)
   self.assertEqual(scores[flag],1)
   self.assertEqual(d.probabilities(scores,{})[0],1)
  samples=[({'lines':10,'words':45,'unique':21,'height':.3,'ocr':1},'document'),
           ({'lines':1,'words':4,'unique':4,'height':.1,'ocr':1},'ordinary'),
           ({'ratio':2.05,'clock':1,'ocr':1},'screenshot')]
  learned=d.fit(samples*10)
  for n,(x,label) in enumerate(samples):
   if label=='ordinary':continue
   index=0 if label=='document' else 1
   self.assertGreater(d.probabilities(x,learned)[index],d.probabilities(x,{})[index])
   self.assertGreater(d.probabilities(x,learned)[index],d.probabilities(x,learned)[1-index])
  self.assertEqual(d.fit([({},'unsure')]),{})
  self.assertEqual(d.probabilities({'bank':1},learned)[0],1)

class UploadTests(unittest.TestCase):
 def test_worker_start_forgets_old_incomplete_transfers_only(self):
  import os
  raw=self.store.root/'raw'
  old=raw/('a'*32+'.part')
  fresh=raw/('b'*32+'.part')
  retry=raw/('c'*32)
  other=raw/'notes.part'
  nested=raw/('d'*32+'.part')
  nested.mkdir()
  for file in (old,fresh,retry,other):file.write_bytes(b'pending')
  for file in (old,retry,other):os.utime(file,(1,1))
  check=UploadStore(self.web,self.store.db,lambda p:{},False)
  check.close()
  self.assertTrue(old.exists())
  service=UploadStore(self.web,self.store.db,lambda p:{})
  service.close()
  self.assertFalse(old.exists())
  self.assertTrue(nested.is_dir())
  for file in (fresh,retry,other):self.assertEqual(file.read_bytes(),b'pending')

 def test_upload_display_profiles_preserve_original_and_fingerprint(self):
  from hosting.uploads import fingerprint
  for label,rgb,profile,expected in (
    ('Display P3',(231,70,50),rgb_profile(),(251,49,32)),
    ('Adobe RGB',(124,195,170),rgb_profile(adobe=True),(72,196,170)),
    ('plain',(180,60,30),None,(180,60,30)),
    ('damaged',(62,106,212),b'broken profile',(62,106,212))):
   with self.subTest(profile=label):
    im=Image.new('RGB',(480,320),rgb)
    out=io.BytesIO();exif=Image.Exif();exif[315]='Example'
    im.save(out,'PNG',icc_profile=profile,exif=exif)
    batch=self.batch();ident=self.add(batch,out.getvalue())
    self.assertEqual(self.store.original(ident).read_bytes(),out.getvalue())
    with self.store.connect() as con:
     data=json.loads(con.execute('SELECT payload FROM upload_files WHERE id=?',(ident,)).fetchone()[0])
    self.assertEqual(data['fingerprint'],fingerprint(im))
    for size in ('full','preview','thumb'):
     with Image.open(self.store.media(ident,size)) as copy:
      self.assertFalse(copy.info.get('icc_profile'));self.assertFalse(copy.getexif())
      for actual,want in zip(copy.getpixel((100,100)),expected):self.assertAlmostEqual(actual,want,delta=3)
    # A previous version saw the unconverted pixels. An untagged repeat
    # must still match even though its bytes differ from this original.
    again=io.BytesIO();im.save(again,'PNG')
    repeat=self.batch();self.add(repeat,again.getvalue())
    self.assertEqual(self.store.batch(repeat)['files'][0]['status'],'duplicate')
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);self.web=self.root/'web';(self.web/'assets').mkdir(parents=True);(self.web/'media').mkdir()
  (self.web/'media/base.jpg').write_bytes(photo(1));self.event={'id':'base-event','title':'Existing trip','place':'Porto','kind':'trip','start':'2025-07-18','end':'2025-07-18','cover':'base-photo','photos':[{'id':'base-photo','src':'/media/base.jpg','preview':'/media/base.jpg','thumb':'/media/base.jpg','date':'2025-07-18T12:34:56','country':'Portugal','people':['Anna'],'lat':41.15,'lon':-8.61}]}
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8');(self.web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':'2025','url':'/assets/year.json'}]}),encoding='utf-8');(self.web/'assets/year.json').write_text(json.dumps({'events':[self.event]}),encoding='utf-8')
  self.store=UploadStore(self.web,self.root/'db.sqlite3',lambda p:{'suspected':False,'reason':''},False);self.store.rebuild_index()
 def tearDown(self):self.store.close();self.tmp.cleanup()
 def batch(self,target=''):return self.store.create({'title':'Нова поїздка','place':'Португалія','target':target,'kind':'trip'})['id']
 def add(self,batch,content=None,client=None):
  content=content if content is not None else photo(7);answer=self.store.receive(batch,client or hashlib.sha256(content).hexdigest(),'family.jpg',io.BytesIO(content),len(content));self.store.process_one();checked(self.store,batch);return answer['id']
 def selection(self,ident,**kw):return {'id':ident,'members':['ben','mia'],'date':'2025-07-18T12:34:56',**kw}
 def test_hash_shortlist_matches_full_check_across_changes(self):
  from unittest.mock import patch
  from hosting.uploads import fingerprint
  store=self.store;batch=self.batch();other=self.batch()
  probe=fingerprint(Image.new('RGB',(90,60),(20,30,40)))
  states=('published','ready','similar','document','dismissed','removed','deleted','error','processing','queued','duplicate')
  def key(n):return f'{n:032x}'
  from contextlib import closing
  with closing(store.connect()) as con,con:
   for n in range(440):
    # Both sides of the hash boundary, tied scores and exact pixels.
    bits=n%12 if n<110 else 32
    fp={**probe,'hash':f'{(1<<bits)-1:016x}','pixels':key(n) if n else probe['pixels']}
    data={'fingerprint':fp,'thumb':'/sample','privacy':'clear','date':'2024-06-05'}
    con.execute('INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)',(key(n),batch,key(n),'test',key(n),states[n%len(states)],json.dumps(data)))
  def compare():
   row={'id':'checking','batch':batch}
   active={'base-photo':{}}
   full=store.match_candidates(probe,row,active,indexed=False)
   fast=store.match_candidates(probe,row,active)
   self.assertEqual(full,fast)
   return {item['id']:item for score,item in fast}
  matches=compare()
  self.assertTrue(any(int(item['hash'],16).bit_count()==8 for item in matches.values()))
  self.assertFalse(any(int(item['hash'],16).bit_count()>8 for item in matches.values()))
  self.assertTrue(matches[key(1)]['canCompare'])
  self.assertIn(key(2),matches)
  store.held_dismiss([key(2)],'undo-group')
  self.assertNotIn(key(2),compare())
  store.held_return('undo-group')
  self.assertIn(key(2),compare())
  with closing(store.connect()) as con,con:
   con.execute("UPDATE upload_files SET batch=? WHERE id=?",(other,key(1)))
   con.execute("UPDATE upload_files SET status='published' WHERE id=?",(key(3),))
  moved=compare()
  self.assertEqual(other,moved[key(1)]['batch']);self.assertFalse(moved[key(1)]['canCompare'])
  self.assertTrue(moved[key(3)]['canCompare'])
  store.remove_photo('upload-'+key(0))
  self.assertNotIn(key(0),store.match_hashes[1])
  self.assertNotIn(key(0),compare())
  self.assertEqual(store.removed_match(probe),'upload-'+key(0))
  store.remove_photo('base-photo')
  self.assertNotIn('base-photo',store.match_hashes[0])
  self.assertNotIn('base-photo',compare())
  store.match_hashes=None
  with patch.object(store,'build_match_hashes',side_effect=MemoryError):
   self.assertEqual(set(moved)-{key(0)},set(compare()))
  self.assertEqual(set(moved)-{key(0)},set(compare()))
  self.assertNotIn(key(0),store.match_hashes[1])
  self.assertNotIn('base-photo',store.match_hashes[0])
 def test_remove_warmup_undo_reupload_detects_duplicate(self):
  from contextlib import closing
  store=self.store
  b1=self.batch();raw=photo(23)
  held_id=self.add(b1,raw)
  # Hold the uploaded photo as 'removed' (e.g. held_add_behind refusal) and a second photo as 'dismissed'.
  raw2=photo(29)
  b2=self.batch();dismissed_id=self.add(b2,raw2)
  with closing(store.connect()) as con,con:
   con.execute("UPDATE upload_files SET status='removed',payload=json_set(payload,'$.held',json(?),'$.reason','Removed earlier') WHERE id=?",
               (json.dumps({'batch':'undo-rem','as':'similar'}),held_id))
   con.execute("UPDATE upload_files SET status='similar' WHERE id=?",(dismissed_id,))
  store.held_dismiss([dismissed_id],'undo-dis')
  # Simulate restart / cold warm-up while both uploads are set aside ('removed' and 'dismissed').
  store.match_hashes=None
  with closing(store.connect()) as con:
   self.assertIsNotNone(store.prepare_matches(con))
  # Undo both steps, restoring them to held status with their original rowids.
  self.assertEqual(store.held_return('undo-rem')['returned'],1)
  self.assertEqual(store.held_return('undo-dis')['returned'],1)
  # Re-uploading either picture (or a re-encoded copy with different bytes) must still be caught!
  b3=self.batch();dup1=self.add(b3,raw)
  self.assertEqual(store.batch(b3)['files'][0]['status'],'duplicate',dup1)
  reencoded=io.BytesIO()
  with Image.open(io.BytesIO(raw)) as im:im.save(reencoded,'JPEG',quality=82)
  b4=self.batch();sim1=self.add(b4,reencoded.getvalue())
  self.assertIn(store.batch(b4)['files'][0]['status'],('duplicate','similar'),sim1)
  b5=self.batch();dup2=self.add(b5,raw2)
  self.assertEqual(store.batch(b5)['files'][0]['status'],'duplicate',dup2)
 def test_slow_phone_does_not_block_checks_or_race_a_second_sender(self):
  from concurrent.futures import ThreadPoolExecutor
  batch=self.batch();data=photo(17);waiting=threading.Event();resume=threading.Event()
  first=self.store.receive(batch,'first','first.jpg',io.BytesIO(photo(3)),len(photo(3)))
  class Phone(io.BytesIO):
   def read(self,n):
    waiting.set();resume.wait(10);return super().read(n)
  def send(reader):return self.store.receive(batch,'same','second.jpg',reader,len(data))
  with ThreadPoolExecutor(3) as pool:
   slow=pool.submit(send,Phone(data))
   try:
    self.assertTrue(waiting.wait(3))
    self.assertTrue(pool.submit(self.store.process_one).result(timeout=3))
    fast=pool.submit(send,io.BytesIO(data)).result(timeout=3)
    self.assertNotEqual(first['id'],fast['id'])
   finally:resume.set()
   self.assertEqual({'id':fast['id'],'alreadyReceived':True},slow.result(timeout=3))
  self.assertEqual(2,len(self.store.batch(batch)['files']))
  self.assertEqual([fast['id']],sorted(p.name for p in (self.store.root/'raw').iterdir()))
 def test_batch_is_checked_again_after_streaming(self):
  batch=self.batch();data=photo(5);store=self.store
  class Finish(io.BytesIO):
   def read(self,n):
    with store.connect() as db:db.execute('UPDATE upload_batches SET published=1 WHERE id=?',(batch,))
    return super().read(n)
  with self.assertRaisesRegex(ValueError,'already been published'):
   store.receive(batch,'item','one.jpg',Finish(data),len(data))
  self.assertEqual([],store.batch(batch)['files'])
  self.assertEqual([],list((store.root/'raw').iterdir()))
  batch=self.batch()
  with self.assertRaisesRegex(ValueError,'interrupted'):
   store.receive(batch,'short','one.jpg',io.BytesIO(data[:12]),len(data))
  self.assertEqual([],list((store.root/'raw').iterdir()))
 def test_repeated_storage_failures_keep_one_verified_retry_per_digest(self):
  from unittest.mock import patch
  raw=self.store.root/'raw';content=photo(36);different=photo(37)
  batches=[self.batch() for _ in range(5)]
  with patch.object(self.store,'store_original',side_effect=PermissionError()):
   other=self.add(self.batch(),different)
   ids=[self.add(batch,content,'item') for batch in batches]
  self.assertEqual({p.name for p in raw.iterdir()},{ids[-1],other})
  self.assertEqual((raw/ids[-1]).read_bytes(),content)
  for batch in batches:self.assertEqual(self.store.batch(batch)['files'][0]['status'],'error')
  # A stopped retransmission must never be treated as a complete file.
  class Interrupted(io.BytesIO):
   def read(self,n):
    if self.tell():raise InterruptedError('disconnected')
    return super().read(12)
  with self.assertRaises(InterruptedError):
   self.store.receive(batches[0],'item','image.jpg',Interrupted(content),len(content))
  self.assertFalse((raw/ids[0]).exists())
  # A retry from the earlier window can only resend its own bytes.
  with self.assertRaises(ValueError):self.add(batches[0],different,'item')
  self.assertFalse((raw/ids[0]).exists())
  self.assertEqual((raw/ids[-1]).read_bytes(),content)
  self.assertEqual(self.add(batches[0],content,'item'),ids[0])
  self.assertEqual(self.store.original(ids[0]).read_bytes(),content)
  self.assertEqual([p.name for p in raw.iterdir()],[other])
  self.assertEqual((raw/other).read_bytes(),different)
  self.assertEqual(len(self.store.batch(batches[0])['files']),1)

 def test_a_damaged_retry_cannot_replace_the_last_intact_copy(self):
  from unittest.mock import patch
  raw=self.store.root/'raw';content=photo(38)
  with patch.object(self.store,'store_original',side_effect=PermissionError()):
   previous=self.add(self.batch(),content)
  def damage(path,*args):
   path.write_bytes(b'bad write')
   raise OSError()
  with patch.object(self.store,'store_original',side_effect=damage):
   self.add(self.batch(),content)
  self.assertEqual((raw/previous).read_bytes(),content)
  self.assertEqual(len(list(raw.iterdir())),1)

 def test_storage_read_failure_keeps_the_only_received_file(self):
  from unittest.mock import patch
  content=photo(39)
  with patch.object(self.store,'store_original',side_effect=PermissionError()),patch.object(hashlib,'file_digest',side_effect=OSError()):
   ident=self.add(self.batch(),content)
  self.assertEqual((self.store.root/'raw'/ident).read_bytes(),content)

 def test_retry_open_batch_after_failed_storage(self):
  from unittest.mock import patch
  batch=self.batch()
  with patch.object(self.store,'store_original',side_effect=PermissionError()):
   ident=self.add(batch,photo(33),'same')
  self.assertEqual(self.store.batch(batch)['files'][0]['status'],'error')
  self.assertEqual(self.add(batch,photo(33),'same'),ident)
  self.assertEqual(self.store.original(ident).read_bytes(),photo(33))
  self.assertFalse((self.store.root/'raw'/ident).exists())
  self.assertEqual(len(self.store.batch(batch)['files']),1)

 def refuse_result(self,ident):
  # The database takes the small queue changes, but not the result of this photo.
  with self.store.connect() as con:
   con.execute(f"""CREATE TRIGGER refuse BEFORE UPDATE OF status ON upload_files WHEN NEW.id='{ident}' AND NEW.status NOT IN ('queued','processing')
      AND json_extract(NEW.payload,'$.retryStorage') IS NULL BEGIN SELECT RAISE(ABORT,'Lia at Seaside'); END""")
 def receive(self,batch,content,client='item',hints=None):
  return self.store.receive(batch,client,'image.jpg',io.BytesIO(content),len(content),hints)['id']
 def status(self,batch):return [f['status'] for f in self.store.batch(batch)['files']]

 def archive(self,count,damaged=()):
  # An archive of `count` pictures. The damaged ones are cut short, as after a bad copy of the disk.
  photos=[]
  for i in range(count):
   data=photo(50+i);(self.web/f'media/a{i}.jpg').write_bytes(data[:len(data)//3] if i in damaged else data)
   photos.append({**self.event['photos'][0],'id':f'a{i}','src':f'/media/a{i}.jpg','thumb':f'/media/a{i}.jpg'});photos[-1].pop('preview',None)
  (self.web/'assets/year.json').write_text(json.dumps({'events':[{**self.event,'cover':'a0','photos':photos}]}),encoding='utf-8')
  (self.web/'assets/second.json').write_text(json.dumps({'schema':2,'years':[{'year':'2025','url':'/assets/year.json'}]}),encoding='utf-8')
  (self.web/'index.html').write_text('<html data-album-url="/assets/second.json">',encoding='utf-8')
 def test_one_unreadable_archive_picture_is_counted_and_does_not_stop_uploads(self):
  import contextlib
  from unittest.mock import patch
  from hosting import error_log
  store=self.store;log=io.StringIO();self.archive(4,{1,2});(self.web/'media/a2.jpg').unlink()
  with patch.dict(error_log._seen,clear=True),contextlib.redirect_stderr(log):store.rebuild_index()
  self.assertTrue(store.index_ready);self.assertEqual(store.index_skipped,2)
  self.assertIn(' at uploads.py:',log.getvalue());self.assertNotIn('a1',log.getvalue())
  # Pictures after the damaged ones are still compared, and new photos are checked.
  batch=self.batch();self.add(batch,photo(53),'copy');self.add(batch,photo(90),'new')
  self.assertEqual(self.status(batch)[0],'duplicate');self.assertNotIn(self.status(batch)[1],('queued','processing','error'))
  # A repaired file is read at the next start.
  for i in (1,2):(self.web/f'media/a{i}.jpg').write_bytes(photo(50+i))
  store.rebuild_index();self.assertEqual(store.index_skipped,0)
  self.add(batch,photo(51),'again');self.assertEqual(self.status(batch)[-1],'duplicate')
 def test_a_missing_picture_folder_still_holds_uploads(self):
  self.archive(8)
  for i in range(8):(self.web/f'media/a{i}.jpg').unlink()
  store=self.store;store.rebuild_index()
  self.assertFalse(store.index_ready);self.assertTrue(store.index_held);self.assertEqual(store.index_skipped,8)
  self.assertIn('picture folder',store.status()['error']);self.assertGreater(store.index_retry,time.monotonic()+50)
  for i in range(8):(self.web/f'media/a{i}.jpg').write_bytes(photo(50+i))
  store.rebuild_index()
  self.assertTrue(store.index_ready);self.assertFalse(store.index_held);self.assertEqual((store.index_skipped,store.status()['error']),(0,''))
 def test_a_picture_deleted_for_good_is_not_counted_as_unreadable(self):
  self.archive(2,{1})
  with self.store.connect() as con:con.execute("INSERT INTO removed_photos VALUES('a1',NULL,NULL,'')")
  self.store.rebuild_index();self.assertEqual(self.store.index_skipped,0)

 def test_copies_and_failed_files_keep_no_display_pictures(self):
  from unittest.mock import patch
  store=self.store;images=store.root/'images';batch=self.batch()
  self.add(batch,photo(1),'copy')
  copy=store.batch(batch)['files'][0]
  self.assertEqual(copy['status'],'duplicate');self.assertEqual(copy['duplicateOf'],'base-photo')
  self.assertFalse({'src','preview','thumb'}&set(copy))
  with patch.object(store,'ocr_function',side_effect=OSError()):self.add(batch,photo(46),'failed')
  with patch.object(store,'ocr_function',side_effect=RuntimeError()),patch('hosting.error_log.report'):self.add(batch,photo(47),'broken')
  self.assertEqual(self.status(batch),['duplicate','error','error'])
  self.assertEqual(list(images.iterdir()),[])
  # A failed original is the one error that can be sent again. The second send makes the pictures anew.
  with patch.object(store,'store_original',side_effect=PermissionError()):ident=self.add(batch,photo(48),'again')
  self.assertEqual(list(images.iterdir()),[])
  self.add(batch,photo(48),'again')
  self.assertEqual({p.name for p in images.iterdir()},{f'{ident}-{size}.jpg' for size in ('full','preview','thumb')})

 def test_a_photo_returns_to_the_queue_when_its_result_cannot_be_saved(self):
  from unittest.mock import patch
  store=self.store;batch=self.batch();content=photo(41);connect=store.connect;refusing=False
  def connection():
   con=connect()
   if refusing:con.execute('PRAGMA query_only=1')
   return con
  def check(path):
   nonlocal refusing
   refusing=True
   return {'suspected':False,'reason':''}
  with patch.object(store,'connect',connection),patch.object(store,'ocr_function',check),patch('hosting.uploads.SAVE_WAIT',0):
   ident=self.receive(batch,content)
   # The first call fails while saving, the others because nothing can be written yet: those are not tries.
   for _ in range(8):
    with self.assertRaises(sqlite3.OperationalError):store.process_one()
   self.assertEqual(self.status(batch),['processing'])
   self.assertEqual(store.unsaved[ident][0],1)
   refusing=False
   with patch.object(store,'ocr_function',lambda path:{'suspected':False,'reason':''}):self.assertTrue(store.process_one())
  self.assertEqual(self.status(batch),['ready'])
  self.assertEqual(store.unsaved,{})
  self.assertEqual(store.original(ident).read_bytes(),content)
  self.assertFalse((store.root/'raw'/ident).exists())

 def test_a_photo_fails_after_the_last_try_and_can_be_sent_again(self):
  from unittest.mock import patch
  from hosting.uploads import SAVE_TRIES
  store=self.store;batch=self.batch();content=photo(42)
  ident=self.receive(batch,content,hints={'petFound':True});self.refuse_result(ident)
  with patch('hosting.uploads.SAVE_WAIT',0):
   for _ in range(SAVE_TRIES):
    with self.assertRaises(sqlite3.IntegrityError):store.process_one()
   self.assertEqual(self.status(batch),['processing'])
   self.assertFalse(store.process_one())
  failed=store.batch(batch)['files'][0]
  self.assertEqual(failed['status'],'error')
  self.assertIn('Could not save the result',failed['reason'])
  self.assertTrue(failed['petFound'])
  self.assertEqual(store.unsaved,{})
  # Only the received file stays, so a second send can finish the work.
  self.assertEqual([p.name for p in (store.root/'raw').iterdir()],[ident])
  self.assertEqual([*(store.root/'images').iterdir(),*(store.root/'originals').iterdir()],[])
  with store.connect() as con:con.execute('DROP TRIGGER refuse')
  self.assertEqual(self.receive(batch,content),ident);store.process_one()
  self.assertEqual(self.status(batch),['similar'])  # The importer's pet mark still holds it.
  self.assertEqual(store.original(ident).read_bytes(),content)

 def test_other_photos_go_on_while_one_waits_for_its_next_try(self):
  store=self.store;batch=self.batch()
  first=self.receive(batch,photo(43),'first');self.receive(batch,photo(44),'second');self.refuse_result(first)
  with self.assertRaises(sqlite3.IntegrityError):store.process_one()
  self.assertTrue(store.process_one());self.assertFalse(store.process_one())
  self.assertEqual(self.status(batch)[0],'processing');self.assertNotIn(self.status(batch)[1],('queued','processing'))

 def test_the_worker_reports_a_failed_save_and_clears_the_message_after_a_success(self):
  import contextlib
  from unittest.mock import patch
  from hosting import error_log
  store=self.store;batch=self.batch();ident=self.receive(batch,photo(45));self.refuse_result(ident)
  log=io.StringIO();shown=[]
  class Wake:
   def wait(self,seconds):
    shown.append(store.index_error)
    if len(shown)==1:
     with store.connect() as con:con.execute('DROP TRIGGER refuse')
    else:store.stop.set()
   def clear(self):pass
   def set(self):pass
  with patch.object(store,'wake',Wake()),patch('hosting.uploads.SAVE_WAIT',0),patch.dict(error_log._seen,clear=True),contextlib.redirect_stderr(log):store.worker()
  self.assertEqual(shown,['Could not prepare the checks. The service needs attention.',''])
  self.assertEqual(self.status(batch),['ready'])
  self.assertRegex(log.getvalue(),r'\AUnexpected error: IntegrityError at uploads\.py:\d+\n\Z')

 def test_held_batch_with_spilled_pages_uses_its_own_transaction(self):
  # A small cache reproduces the exclusive lock a large batch can acquire
  # halfway through publication, without a large fixture or a long timeout.
  from unittest.mock import patch
  ids=[self.add(self.batch(),photo(i)) for i in (6,7,8)]
  with self.store.connect() as con:
   con.executemany("UPDATE upload_files SET status='similar' WHERE id=?",[(i,) for i in ids])
   con.execute("CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)")
   con.execute("INSERT INTO settings VALUES('grouping.awayKm','91','')")
  connect=self.store.connect
  def small_cache():
   con=connect()
   con.execute('PRAGMA busy_timeout=35')
   con.execute('PRAGMA cache_size=1')
   return con
  rows=[(ident,['ben'],'') for ident in ids]
  with patch.object(self.store,'connect',small_cache):
   with self.assertRaisesRegex(ValueError,'Tag the people'):
    self.store.held_add_many(rows[:-1]+[(ids[-1],['unknown'],'')],'invalid')
   with connect() as con:
    self.assertEqual(con.execute("SELECT COUNT(*) FROM upload_files WHERE status='similar'").fetchone()[0],3)
   self.assertEqual(len(self.store.held_add_many(rows,'approved')),3)
  self.assertEqual(self.store.held_return('approved')['taken'],3)
 def test_publish_checks_read_the_writers_snapshot_without_committing(self):
  from unittest.mock import patch
  from contextlib import closing
  with closing(self.store.connect()) as con:
   con.execute("CREATE TABLE settings(key TEXT PRIMARY KEY,value TEXT,updated_at TEXT)")
   con.execute('BEGIN EXCLUSIVE')
   con.execute("INSERT INTO settings VALUES('grouping.awayKm','91','')")
   con.execute("INSERT INTO removed_photos VALUES('gone','sha',?, '')",(json.dumps({'pixels':'same'}),))
   with patch.object(self.store,'connect',side_effect=AssertionError('nested connection')):
    self.assertEqual(self.store.trip_settings(con)[1],91)
    self.assertEqual(self.store.removed_match({'pixels':'same'},con),'gone')
   self.assertTrue(con.in_transaction)
   con.rollback()
   self.assertEqual(con.execute('SELECT COUNT(*) FROM removed_photos').fetchone()[0],0)
 def test_staged_not_visible_then_publish_persists_and_survives_deploy(self):
  b=self.batch();i=self.add(b);before=self.store.catalog();self.assertEqual(before['totalPhotos'],1)
  p=self.store.batch(b)['files'][0];self.assertEqual(p['status'],'ready');self.assertEqual(p['date'],'2025-07-18T12:34:56')
  result=self.store.publish(b,{'photos':[self.selection(i)]});self.assertEqual(self.store.catalog()['totalPhotos'],2)
  again=self.store.publish(b,{'photos':[self.selection(i)]});self.assertEqual(again['eventId'],result['eventId']);self.assertEqual(self.store.catalog()['totalPhotos'],2)
  reopened=UploadStore(self.web,self.root/'db.sqlite3',lambda p:{'suspected':False},False);self.assertEqual(reopened.catalog()['totalPhotos'],2);reopened.close()
  (self.web/'assets/new.json').write_text((self.web/'assets/manifest.json').read_text(encoding='utf-8'),encoding='utf-8');(self.web/'index.html').write_text('<html data-album-url="/assets/new.json">',encoding='utf-8');self.assertEqual(self.store.catalog()['totalPhotos'],2)
 def test_catalog_marks_unnamed_pet_facets(self):
  b=self.batch();i=self.add(b)
  self.store.publish(b,{'photos':[{'id':i,'members':[],'pet':True,'date':'2025-07-18'}]})
  year=next(y for y in self.store.catalog()['years'] if y['year']=='2025')
  pet_counts=sum(groups.get(':pet',0) for groups in year['facets'].values())
  self.assertEqual(pet_counts,1)
 def test_exact_duplicate_of_existing_and_retry_are_not_added(self):
  b=self.batch();i=self.add(b,photo(1));self.assertEqual(self.store.batch(b)['files'][0]['status'],'duplicate')
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[self.selection(i)]})
  answer=self.store.receive(b,hashlib.sha256(photo(1)).hexdigest(),'same.jpg',io.BytesIO(photo(1)),len(photo(1)));self.assertEqual(answer['id'],i);self.assertEqual(len(self.store.batch(b)['files']),1)
 def test_duplicate_between_batches_and_recompressed_candidate(self):
  b=self.batch();i=self.add(b);b2=self.batch();j=self.add(b2)
  dup=self.store.batch(b2)['files'][0]
  self.assertEqual(dup['status'],'duplicate');self.assertEqual(dup.get('waitingBatch'),b);self.assertIn('Continue an upload',dup['reason'])
  im=Image.open(io.BytesIO(photo(1)));out=io.BytesIO();im.save(out,'JPEG',quality=60);b3=self.batch();k=self.add(b3,out.getvalue());self.assertEqual(self.store.batch(b3)['files'][0]['status'],'similar')
  with self.assertRaises(ValueError):self.store.publish(b3,{'photos':[self.selection(k)]})
  # Once batch 1 is published, a later duplicate is an ordinary duplicate, not an unfinished upload.
  self.assertTrue(self.store.publish(b,{'photos':[self.selection(i)]})['ok'])
  b4=self.batch();self.add(b4)
  after=self.store.batch(b4)['files'][0]
  self.assertEqual(after['status'],'duplicate');self.assertNotIn('waitingBatch',after);self.assertEqual(after['reason'],'This file has already been uploaded')
 def test_document_signals_require_independent_fields_or_readable_lines(self):
  self.assertFalse(document_signals('TAX INVOICE')['suspected'])
  self.assertFalse(document_signals('snowboarding overflight')['suspected'])
  self.assertFalse(document_signals('... @@ ! / . #\n'*50)['suspected'])
  for item in ('PASSPORT\nNationality','IBAN: DE11 2222 3333 4444 5555','Fatura\nNIF','ABCD123456<<ANOTHER','Посадковий\nРейс'):
   self.assertTrue(document_signals(item)['suspected'])
 def test_screen_markers_and_review_are_independent_of_camera_names(self):
  from hosting.uploads import capture_marker
  im=Image.new('RGB',(1170,2532),'navy')
  with io.BytesIO() as data:
   im.save(data,'PNG')
   with Image.open(io.BytesIO(data.getvalue())) as png:self.assertTrue(capture_marker(png,'IMG_0001.PNG'))
   b=self.batch();i=self.add(b,data.getvalue())
  self.assertEqual(self.store.batch(b)['files'][0]['status'],'document')
  self.assertTrue(self.store.batch(b)['files'][0]['document']['screenshot'])
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[self.selection(i)]})
  self.assertTrue(self.store.publish(b,{'photos':[self.selection(i,notDocument=True)]})['ok'])
  self.assertFalse(capture_marker(im,'IMG_0001.jpg'))
  self.assertTrue(capture_marker(im,'Screenshot 2025-03-01.png'))
  im.getexif()[37510]=b'ASCII\0\0\0Screenshot'
  self.assertTrue(capture_marker(im,'IMG_0001.jpg'))
 def test_lock_screen_and_ocr_noise(self):
  from hosting.uploads import read_document
  panel=self.root/'panel.jpg';im=Image.new('RGB',(920,1992),'navy');im.save(panel)
  def result(words,confidence):
   rows=['header','1\t1\t0\t0\t0\t0\t0\t0\t920\t1992\t-1\t']
   for n,word in enumerate(words):
    rows.append(f'5\t1\t1\t1\t{n//4}\t{n}\t240\t{180+n//4*62}\t140\t120\t{confidence}\t{word}')
   return read_document('\n'.join(rows),panel)
  self.assertFalse(result(['holiday'],91)['suspected'])
  self.assertTrue(result(['13:47'],88)['screenshot'])
  self.assertFalse(result(['13:47'],12)['suspected'])
  words=['example'+str(n) for n in range(72)]
  self.assertFalse(result(words,19)['suspected'])
  self.assertTrue(result(words,90)['suspected'])
  ImageDraw.Draw(im).rounded_rectangle((300,1960,620,1971),radius=5,fill='white')
  im.save(panel,quality=82)
  self.assertTrue(result(['holiday'],91)['screenshot'])
 def test_documents_and_ocr_failure_cannot_silently_publish(self):
  self.store.ocr_function=lambda p:document_signals('PASSPORT\nSurname Example\nGiven names TEST\nDate of birth')
  b=self.batch();i=self.add(b);self.assertEqual(self.store.batch(b)['files'][0]['status'],'document')
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[self.selection(i)]})
  self.store.ocr_function=lambda p:(_ for _ in ()).throw(OSError('OCR down'));b2=self.batch();j=self.add(b2,photo(9));self.assertEqual(self.store.batch(b2)['files'][0]['status'],'error')
  with self.assertRaises(ValueError):self.store.publish(b2,{'photos':[self.selection(j)]})
 def test_explicit_false_positive_review_and_no_private_exif_in_images(self):
  self.store.ocr_function=lambda p:{'suspected':True,'reason':'Text'};b=self.batch();i=self.add(b)
  self.store.publish(b,{'photos':[self.selection(i,notDocument=True)]})
  for size in ('full','preview','thumb'):
   with Image.open(self.store.media(i,size)) as im:self.assertFalse(im.getexif());self.assertNotIn('xmp',im.info);self.assertLessEqual(max(im.size),2000)
  self.assertFalse((self.store.root/'raw'/i).exists())
 def test_missing_date_and_family_require_explicit_input(self):
  b=self.batch();i=self.add(b,photo(7,False));p=self.store.batch(b)['files'][0];self.assertEqual(p['date'],'')
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[{'id':i,'members':['ben']}]})
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[{'id':i,'date':'2020-01-01','members':[]}]})
  self.store.publish(b,{'photos':[self.selection(i)]})
 def test_bad_image_oversize_and_path_traversal(self):
  b=self.batch();i=self.add(b,b'<script>bad</script>');self.assertEqual(self.store.batch(b)['files'][0]['status'],'error')
  with self.assertRaises(ValueError):self.store.receive(b,'id','large.jpg',io.BytesIO(b''),MAX_FILE+1)
  with self.assertRaises(LookupError):self.store.media('../db','full')
 def test_attach_to_existing_event_keeps_id_and_title(self):
  b=self.batch('base-event');i=self.add(b);self.store.publish(b,{'photos':[self.selection(i)]});events=self.store.events();self.assertEqual(len(events),1);self.assertEqual(events[0]['title'],'Existing trip');self.assertEqual(len(events[0]['photos']),2)
 def test_multi_event_plan_publication_and_transaction_rollback(self):
  b=self.batch();i=self.add(b);j=self.add(b,photo(15));items=[self.selection(i),self.selection(j,differentPhoto=True)]
  groups=[{'title':'Перше','photoIds':[i]},{'title':'Друге','photoIds':[j]}]
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':items,'groups':[groups[0],groups[0]]})
  self.assertEqual(self.store.catalog()['totalPhotos'],1)
  result=self.store.publish(b,{'photos':items,'groups':groups});self.assertEqual(len(result['events']),2);self.assertEqual(self.store.catalog()['totalPhotos'],3)
 def test_unfinished_batch_cannot_publish(self):
  b=self.batch();i=self.add(b);content=photo(19);self.store.receive(b,'unfinished','x.jpg',io.BytesIO(content),len(content))
  with self.assertRaises(ValueError):self.store.publish(b,{'photos':[self.selection(i)]})
 def test_plan_and_family_aliases(self):
  b=self.batch();i=self.add(b);plan=self.store.plan(b);self.assertEqual(plan['groups'][0]['photoIds'],[i]);self.assertEqual(plan['groups'][0]['start'],'2025-07-18');self.assertEqual(self.store.family_rules.family({'people':['Ганна','Я','Anna']}),['anna'])
 def test_heic_can_be_reviewed_and_converted_to_jpeg(self):
  import pillow_heif
  raw=Image.open(io.BytesIO(photo(7)));out=io.BytesIO();pillow_heif.from_pillow(raw).save(out,quality=85)
  b=self.batch();i=self.add(b,out.getvalue());p=self.store.batch(b)['files'][0];self.assertIn(p['status'],('ready','similar'));self.assertTrue(self.store.media(i,'full').is_file())
  with Image.open(self.store.media(i,'full')) as display:self.assertEqual(display.format,'JPEG')

class ErrorLogTests(unittest.TestCase):
 def setUp(self):
  import contextlib
  from unittest.mock import patch
  from hosting import error_log
  self.error_log=error_log;self.log=io.StringIO()
  for change in (patch.dict(error_log._seen,clear=True),contextlib.redirect_stderr(self.log)):
   change.__enter__();self.addCleanup(change.__exit__,None,None,None)
 # Never call this helper `fail`: that name is how unittest reports a failed assertion.
 def report(self,exc):
  try:raise exc
  except Exception as e:self.error_log.report(e)
 def test_only_the_type_and_our_own_line_are_written(self):
  try:json.loads('{Lia at Seaside')  # raised inside the standard library
  except ValueError as e:self.error_log.report(e)
  self.assertRegex(self.log.getvalue(),r'\AUnexpected error: JSONDecodeError at test_uploads\.py:\d+\n\Z')
 def test_a_file_beside_the_album_is_not_its_own_code(self):
  # Python keeps the path as it was given, for example ../scripts/x.py when started from the album folder.
  outside=str(self.error_log.ALBUM/'..'/'scripts'/'lia-tool.py')
  try:exec(compile('raise OSError()',outside,'exec'),{})
  except OSError as e:
   e.__traceback__=e.__traceback__.tb_next;self.error_log.report(e)
  self.assertEqual(self.log.getvalue(),'Unexpected error: OSError at unknown place\n')
 def test_the_same_error_is_written_once_in_ten_minutes_with_a_count(self):
  from unittest.mock import patch
  with patch.object(self.error_log.time,'monotonic',side_effect=[0,1,2,601,602]):
   for _ in range(4):self.report(OSError('/private/lia.jpg'))
   self.report(KeyError('Lia'))
  lines=self.log.getvalue().splitlines()
  self.assertEqual(len(lines),3)
  self.assertTrue(lines[1].endswith('(2 more since the last line)'));self.assertIn('KeyError',lines[2])
  self.assertNotIn('lia',self.log.getvalue().lower())
 def test_a_lost_connection_is_silent_and_a_missing_log_stops_nothing(self):
  import contextlib
  self.report(BrokenPipeError());self.report(ConnectionResetError())
  self.assertEqual(self.log.getvalue(),'')
  closed=io.StringIO();closed.close()
  for stream in (None,closed):
   with contextlib.redirect_stderr(stream):self.report(RuntimeError())
   self.error_log._seen.clear()

class HTTPUploadTests(unittest.TestCase):
 def setUp(self):
  UploadTests.setUp(self)
  self.server=serve(self.web,self.root/'api.sqlite3',0,uploads=True);without_text_reader(self.server.uploads);self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
 def tearDown(self):
  self.server.shutdown();self.server.server_close();self.server.uploads.close();self.thread.join();UploadTests.tearDown(self)
 def req(self,path,payload=None,body=None,headers=None):
  headers=headers or {}
  if path.startswith('/api/admin/events/'):headers.setdefault('Cookie',admin_cookie(self.server))
  if payload is not None:headers['Content-Type']='application/json';body=json.dumps(payload).encode()
  try:
   with urllib.request.urlopen(urllib.request.Request(self.url+path,data=body,headers=headers)) as r:return r.status,r.read()
  except urllib.error.HTTPError as e:
   with e:return e.code,e.read()
 def test_an_unexpected_error_in_a_request_leaves_a_trace_without_its_text(self):
  import contextlib
  from unittest.mock import patch
  from hosting import error_log
  log=io.StringIO();server=self.server;broken=lambda:OSError('Lia at Seaside')
  with patch.dict(error_log._seen,clear=True),contextlib.redirect_stderr(log),patch.object(server.uploads,'create',side_effect=broken()),\
     patch.object(server.uploads,'events',side_effect=broken()),patch.object(server.admin,'album_deletions',side_effect=broken()):
   self.assertEqual(self.req('/api/uploads/batches',{'title':'Seaside'})[0],500)
   self.assertEqual(self.req('/api/library/year/2025')[0],503)
   self.assertEqual(self.req('/api/admin/album-deletions',headers={'Cookie':admin_cookie(server)})[0],500)
  self.assertEqual(len(re.findall(r'^Unexpected error: OSError at (?:shared_edits|admin_routes)\.py:\d+$',log.getvalue(),re.M)),3,log.getvalue())
  self.assertNotIn('Lia',log.getvalue())
 def test_a_place_chosen_by_name_locates_photos_without_their_own(self):
  # An invented country and a second photo of the existing event that has no location.
  (self.web/'world.json').write_text(json.dumps({'features':[{'properties':{'name':'Oceania'},'geometry':{'type':'Polygon','coordinates':[[[-31,9],[-29,9],[-29,11],[-31,11],[-31,9]]]}}]}),encoding='utf-8')
  loose={**self.event['photos'][0],'id':'loose-photo','date':'2025-07-18T13:00:00'};[loose.pop(k) for k in ('lat','lon','country')]
  (self.web/'assets/year2.json').write_text(json.dumps({'events':[{**self.event,'photos':self.event['photos']+[loose]}]}),encoding='utf-8')
  (self.web/'assets/manifest2.json').write_text(json.dumps({'schema':2,'years':[{'year':'2025','url':'/assets/year2.json'}]}),encoding='utf-8')
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest2.json">',encoding='utf-8')
  photos=lambda:{p['id']:p for e in json.loads(self.req('/api/library/year/2025')[1])['events'] for p in e['photos']}
  self.assertNotIn('lat',photos()['loose-photo'])
  # Only an administrator searches; the list ships with the album.
  from hosting import trip_places;from unittest.mock import patch
  made_up=trip_places.Gazetteer({'cities':[['Seaside','',10.0,-30.0,'XA','01',50000]],'regions':{'XA.01':['Coastland','']}})
  with patch.object(trip_places,'gazetteer',lambda path=None:made_up):
   self.assertEqual(self.req('/api/admin/places?q=Seas')[0],401)
   status,body=self.req('/api/admin/places?q=Seas',headers={'Cookie':admin_cookie(self.server)});self.assertEqual(status,200)
  self.assertEqual(json.loads(body)['places'],[{'kind':'city','name':'Seaside','nameUk':'','region':'Coastland','regionUk':'','country':'Oceania','lat':10.0,'lon':-30.0}])
  for bad in ({'lat':95,'lon':0},{'lat':'10','lon':0},{'lat':10},{'lat':10,'lon':0,'x':1},{'lat':True,'lon':0},[10,0]):
   self.assertEqual(self.req('/api/admin/events/base-event',{'revision':0,'placeAt':bad})[0],400,bad)
  status,body=self.req('/api/admin/events/base-event',{'revision':0,'place':'Seaside, Oceania','placeAt':{'lat':10,'lon':-30}});self.assertEqual(status,200,body)
  self.assertEqual(json.loads(body)['placeAt'],{'lat':10.0,'lon':-30.0})
  got=photos()
  self.assertEqual((got['loose-photo']['lat'],got['loose-photo']['lon'],got['loose-photo']['country'],got['loose-photo']['locatedBy']),(10.0,-30.0,'Oceania','event'))
  # A photo with its own location keeps it.
  self.assertEqual((got['base-photo']['lat'],got['base-photo']['lon']),(41.15,-8.61));self.assertNotIn('locatedBy',got['base-photo'])
  self.assertEqual(json.loads(self.req('/api/album-edits')[1])['edits']['base-event']['placeAt'],{'lat':10.0,'lon':-30.0})
  # Taking the point away again: the photo has no location, the typed place stays.
  status,body=self.req('/api/admin/events/base-event',{'revision':1,'placeAt':None});self.assertEqual(status,200,body)
  self.assertNotIn('placeAt',json.loads(body));self.assertEqual(json.loads(body)['place'],'Seaside, Oceania')
  self.assertNotIn('lat',photos()['loose-photo'])
 def test_two_events_merge_into_one_and_separate_again(self):
  # Two halves of one made-up trip, one day apart, and the album's own event a year earlier.
  shot=lambda i,day:{'id':i,'src':'/media/base.jpg','preview':'/media/base.jpg','thumb':'/media/base.jpg','date':f'2026-07-{day}T10:00:00','country':'No location','people':['Anna']}
  first={'id':'uploaded-event-a1','title':'Seaside, part one','place':'Seaside','notes':'We arrived late.','kind':'trip','start':'2026-07-16','end':'2026-07-18','cover':'pa1','photos':[shot('pa1',16),shot('pa2',18)],'hiddenPhotos':[]}
  second={'id':'uploaded-event-b2','title':'Seaside, part two','place':'Seaside','notes':'Rain all day.','kind':'day','start':'2026-07-19','end':'2026-07-21','cover':'pb1','photos':[shot('pb1',19),shot('pb2',21)],'hiddenPhotos':[]}
  from contextlib import closing
  with closing(self.server.uploads.connect()) as con,con:
   for e in (first,second):con.execute('INSERT INTO upload_events VALUES(?,?)',(e['id'],json.dumps(e)))
  events=lambda:{e['id']:e for e in json.loads(self.req('/api/library/year/2026')[1])['events']}
  nearby=lambda i:json.loads(self.req(f'/api/admin/events/{i}/nearby',headers={'Cookie':admin_cookie(self.server)})[1])
  n=nearby('uploaded-event-a1')
  self.assertEqual([(e['id'],e['days'],e['photos']) for e in n['events']][:2],[('uploaded-event-b2',1,2),('base-event',363,1)])
  self.assertFalse(n['canSeparate'])
  # Only a signed-in administrator merges; an event never merges with itself or with one that does not exist.
  self.assertEqual(self.req('/api/admin/events/uploaded-event-a1/merge',body=b'{"with":"uploaded-event-b2"}',headers={'Content-Type':'application/json','Cookie':''})[0],401)
  merge=lambda i,w:self.req(f'/api/admin/events/{i}/merge',body=json.dumps({'with':w}).encode(),headers={'Content-Type':'application/json','Cookie':admin_cookie(self.server)})
  self.assertEqual(merge('uploaded-event-a1','uploaded-event-a1')[0],400)
  self.assertEqual(merge('uploaded-event-a1','no-such-event')[0],404)
  status,body=merge('uploaded-event-a1','uploaded-event-b2');self.assertEqual(status,200,body);merged=json.loads(body)
  self.assertTrue(merged['id'].startswith('uploaded-event-trip-merged-'));self.assertEqual((merged['start'],merged['end'],merged['photos']),('2026-07-16','2026-07-21',4))
  got=events();self.assertNotIn('uploaded-event-a1',got);self.assertNotIn('uploaded-event-b2',got)
  one=got[merged['id']]
  self.assertEqual((one['title'],one['place'],one['kind']),('Seaside, part one','Seaside','trip'))
  self.assertEqual(one['notes'],'We arrived late.\n\nSeaside, part two\nRain all day.')
  self.assertEqual(sorted(p['id'] for p in one['photos']),['pa1','pa2','pb1','pb2'])
  self.assertTrue(nearby(merged['id'])['canSeparate'])
  # Separate again: both halves come back as they were.
  sep=lambda i:self.req(f'/api/admin/events/{i}/separate',body=b'{}',headers={'Content-Type':'application/json','Cookie':admin_cookie(self.server)})
  status,body=sep(merged['id']);self.assertEqual(status,200,body)
  got=events();self.assertNotIn(merged['id'],got)
  self.assertEqual((got['uploaded-event-a1']['title'],got['uploaded-event-a1']['notes'],len(got['uploaded-event-a1']['photos'])),('Seaside, part one','We arrived late.',2))
  self.assertEqual((got['uploaded-event-b2']['kind'],len(got['uploaded-event-b2']['photos'])),('day',2))
  self.assertEqual(sep(merged['id'])[0],404)
  # Merged again and then changed: Undo is refused rather than losing the change.
  merged=json.loads(merge('uploaded-event-b2','uploaded-event-a1')[1])
  self.assertEqual(events()[merged['id']]['title'],'Seaside, part two')
  self.assertEqual(self.req('/api/admin/events/'+merged['id'],{'revision':0,'title':'Our seaside week'})[0],200)
  self.assertEqual(sep(merged['id'])[0],409)
 def test_tv_trips_share_year_visibility(self):
  trips=json.loads(self.req('/api/library')[1])['tripsUrl']
  self.assertEqual(trips,'/api/library/trips')
  def fetch():
   code,body=self.req(trips)
   self.assertEqual(code,200)
   return json.loads(body)['events']
  year=json.loads(self.req('/api/library/year/2025')[1])['events']
  self.assertEqual(fetch(),year)
  self.assertEqual([e['id'] for e in year],['base-event'])
  self.assertEqual(self.req('/api/admin/events/base-event',{'revision':0,'hiddenPhotos':['base-photo']})[0],200)
  self.assertEqual(fetch(),[])
 def test_http_upload_publish_library_edit_and_origin(self):
  status,data=self.req('/api/uploads/batches',{'title':'HTTP trip'});self.assertEqual(status,201);b=json.loads(data)['id'];path='/api/uploads/batches/'+b
  body=photo(7);status,data=self.req(path+'/files',body=body,headers={'X-Upload-Id':'one','X-File-Name':'photo.jpg','Content-Type':'application/octet-stream'});self.assertEqual(status,202);i=json.loads(data)['id']
  for _ in range(150):
   status,data=self.req(path);file=json.loads(data)['files'][0]
   if file['status'] not in ('queued','processing'):break
   time.sleep(.1)
  self.assertEqual(file['status'],'ready',file)
  self.assertEqual(self.req(file['thumb'])[0],200)
  self.assertEqual(self.req('/api/upload-media/'+i+'/thumb')[0],404)
  self.assertEqual(self.req(path+'/publish',{'photos':[{'id':i,'members':['anna'],'date':'2025-07-18'}]},headers={'Origin':'http://evil.example'})[0],403)
  status,data=self.req(path+'/publish',{'photos':[{'id':i,'members':['anna'],'date':'2025-07-18'}]});self.assertEqual(status,200,data);event=json.loads(data)['eventId']
  self.assertEqual(json.loads(self.req('/api/library')[1])['totalPhotos'],2)
  # The title contains "trip", but this new upload is an ordinary event.
  self.assertEqual([e['id'] for e in json.loads(self.req('/api/library/trips')[1])['events']],['base-event'])
  self.assertEqual(self.req('/api/admin/events/'+event,{'revision':0,'notes':'New memory'})[0],200)
  self.assertEqual(self.req('/api/upload-media/'+i+'/full')[0],200)
  status,body=self.req('/api/admin/events/'+event,{'revision':1,'hiddenPhotos':['upload-'+i]});self.assertEqual(status,200,body)
  self.assertEqual(json.loads(self.req('/api/library')[1])['totalPhotos'],1)
  self.assertEqual(json.loads(self.req('/api/library')[1])['totalEvents'],1)
  # Hidden photos are not served publicly, and only the admin page (/admin.html) can unhide them.
  self.assertEqual(self.req('/api/upload-media/'+i+'/full')[0],404)
  status,body=self.req('/api/admin/events/'+event,{'revision':2,'hiddenPhotos':[]});self.assertEqual(status,403);self.assertIn('/admin.html',json.loads(body)['error'])
  self.assertEqual(self.req('/api/admin/events/'+event,{'revision':2,'deleted':True})[0],200)
  self.assertEqual(json.loads(self.req('/api/library')[1])['totalPhotos'],1)
  self.assertNotIn(event,[e['id'] for e in json.loads(self.req('/api/uploads/events')[1])['events']])
  self.assertEqual(self.req('/api/admin/events/'+event,{'revision':3,'deleted':False})[0],403)
  self.assertEqual(json.loads(self.req('/api/library')[1])['totalPhotos'],1)
  self.assertEqual(self.req('/api/upload-media/'+i+'/full')[0],404)
  self.assertEqual(self.req('/api/uploads/batches',{'title':'bad'},headers={'Host':'evil.example'})[0],403)

@unittest.skipUnless(shutil.which('tesseract'),'tesseract is not installed on this computer')
class OCRIntegration(unittest.TestCase):
 def test_local_tesseract_identifies_synthetic_document(self):
  from hosting.uploads import ocr
  with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
   p=Path(folder)/'document.png';im=Image.new('RGB',(1400,700),'white');d=ImageDraw.Draw(im);font=ImageFont.load_default(44)  # Pillow's own font: the same on every system
   d.multiline_text((60,60),'PASSPORT\nSurname EXAMPLE\nGiven names TEST\nNationality EXAMPLE\nDate of birth 01 JAN 2000',fill='black',font=font,spacing=30);im.save(p)
   self.assertTrue(ocr(p,'eng')['suspected'])

if __name__=='__main__':unittest.main()

class CoastalCountryTests(unittest.TestCase):
 """The country outlines are coarse: a point just off the outline still belongs to the nearest country."""
 def setUp(self):
  import tempfile
  from pathlib import Path
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);root=Path(self.tmp.name);web=root/'web';web.mkdir()
  square=lambda x,y:[[[x,y],[x+1,y],[x+1,y+1],[x,y+1],[x,y]]]
  (web/'world.json').write_text(json.dumps({'features':[{'properties':{'name':'Аland'},'geometry':{'type':'Polygon','coordinates':square(0,0)}},{'properties':{'name':'Bland'},'geometry':{'type':'Polygon','coordinates':square(1.2,0)}}]}),encoding='utf-8')
  self.store=UploadStore(web,root/'db.sqlite3',lambda p:{'suspected':False,'reason':''},False)
 def tearDown(self):self.store.close();self.tmp.cleanup()
 def test_inside_just_outside_and_far(self):
  c=lambda lat,lon:self.store.country({'lat':lat,'lon':lon})
  self.assertEqual(c(.5,.5),'Аland');self.assertEqual(c(.5,-.05),'Аland')
  self.assertEqual(c(.5,1.15),'Bland');self.assertEqual(c(.5,1.04),'Аland')
  self.assertEqual(c(.5,-1),'');self.assertEqual(c(3,.5),'');self.assertEqual(self.store.country({}),'')
 def test_the_stamp_is_published_after_the_shapes(self):
  # A second thread trusts the stamp. When it sees the new one, the shapes and names must already be there.
  seen=[]
  store=self.store
  class Watch(type(store)):
   def __setattr__(self,key,value):
    if key=='world_stamp':seen.append((hasattr(self,'world_shapes'),hasattr(self,'world_names'),hasattr(self,'world')))
    super().__setattr__(key,value)
  store.__class__=Watch
  try:self.assertEqual(store.country({'lat':.5,'lon':.5}),'Аland')
  finally:store.__class__=Watch.__mro__[1]
  self.assertEqual(seen,[(True,True,True)])
 def test_threads_loading_the_map_at_once_all_find_the_country(self):
  import threading
  barrier=threading.Barrier(8);found=[];errors=[]
  def look():
   try:barrier.wait();found.append(self.store.country({'lat':.5,'lon':.5}))
   except Exception as e:errors.append(e)
  threads=[threading.Thread(target=look) for _ in range(8)]
  for th in threads:th.start()
  for th in threads:th.join()
  self.assertEqual(errors,[]);self.assertEqual(found,['Аland']*8)

class SeveralModelTests(unittest.TestCase):
 """The "would the family keep more than one frame of this group?" model behind automatic stacks."""
 def test_group_features_need_every_fingerprint_and_date(self):
  from hosting.uploads import group_features
  prints={'a':{'hash':'0'*16,'rgb':[0]*768},'b':{'hash':'f'+'0'*15,'rgb':[8]*768}}
  photos=[{'id':'a','date':'2020-01-01T10:00:00'},{'id':'b','date':'2020-01-01T10:00:05'}]
  self.assertEqual(group_features(photos,prints),[2,4,4.0,8.0,8.0,5.0,5.0])
  self.assertIsNone(group_features(photos,{'a':prints['a']}))
  self.assertIsNone(group_features([photos[0],{'id':'b','date':''}],prints))
 def test_series_model_requires_an_independent_two_sided_reserve(self):
  import hashlib
  from unittest.mock import patch
  from hosting.uploads import scene_model,SEVERAL_DEFAULT
  events=sorted('abcde',key=lambda k:hashlib.sha256(k.encode()).digest())
  rows=[([2,4,3,6,6,1,1],True),([5,36,22,47,38,12,10],False)]
  training=[(*r,e,[e]) for e in events[1:] for r in rows*2]
  reserve=[(*r,events[0],[events[0]]) for r in rows*4]
  for small in (training,training+reserve[:1],training+reserve[:7],training+reserve[:1]*9,
                training[:-1]+reserve,training+reserve+[(rows[0][0],True,events[0],[events[1]])]):
   with self.subTest(count=len(small)):
    rule=scene_model(small)
    self.assertEqual(rule['weights'],SEVERAL_DEFAULT['weights'])
    self.assertNotEqual(rule['bias'],SEVERAL_DEFAULT['bias'])
    self.assertNotIn('starter',rule)
  self.assertEqual(scene_model(training+reserve)['decisions'],16)
  with patch('hosting.uploads.several_probability',return_value=.5):
   self.assertTrue(scene_model(training+reserve)['fallback'])

 def test_series_prior_reacts_to_variation_without_borrowing_local_votes(self):
  from hosting.uploads import scene_model,several_probability
  rule=scene_model([])
  self.assertEqual(rule['decisions'],0)
  self.assertLess(several_probability(rule,[2,3,3,10,10,2,2]),.25)
  self.assertGreater(several_probability(rule,[5,23,17,42,33,12,6]),.38)

 def test_starter_keeps_its_pause_signal_across_the_full_scene_window(self):
  import math
  from hosting.uploads import several_probability,SEVERAL_DEFAULT as rule
  for seconds in range(151):
   features=[2,2,2.,5.,5.,seconds,seconds]
   expected=rule['bias']+sum(w*(f-m)/s for w,f,m,s in zip(rule['weights'],features,rule['mean'],rule['scale']))
   self.assertAlmostEqual(several_probability(rule,features),1/(1+math.exp(-expected)),places=12,msg=seconds)
  self.assertGreater(several_probability(rule,[2,2,2.,5.,5.,120,120]),.15)

 def test_early_bias_balanced_weights_and_held_out_fallback(self):
  from hosting.uploads import fit_several,several_probability,SEVERAL_DEFAULT,scene_model
  tight=[2,2,2.0,5.0,5.0,2.0,2.0];loose=[5,24,18.0,40.0,30.0,50.0,20.0]
  self.assertEqual(scene_model([]),SEVERAL_DEFAULT)
  for n in (1,7,30):
   initial=scene_model([(tight,True)]*n)
   self.assertEqual(initial['weights'],SEVERAL_DEFAULT['weights'])
   self.assertGreater(initial['bias'],SEVERAL_DEFAULT['bias'])
  rows=[(tight,False),(loose,True)]*8
  self.assertIsNone(fit_several(rows[:-1]))
  learned=fit_several(rows)
  self.assertEqual(learned['decisions'],16)
  self.assertNotEqual(learned['weights'],SEVERAL_DEFAULT['weights'])
  self.assertAlmostEqual(learned['starter'],40/56)
  self.assertLess(several_probability(learned,tight),.15)
  self.assertGreater(several_probability(learned,loose),.35)
  self.assertLess(fit_several(rows*10)['starter'],learned['starter'])
  bad=scene_model(rows*2,validation=[(tight,True),(loose,False)]*4)
  self.assertEqual(bad['weights'],SEVERAL_DEFAULT['weights'])
  self.assertTrue(bad['fallback'])
  self.assertEqual(scene_model(rows),scene_model(rows))

def photo_at(seed,date,place=None):
 """A test picture with a capture date and, when `place` is given, coordinates."""
 im=Image.new('RGB',(480,320),(30+seed*7%200,90,120));d=ImageDraw.Draw(im)
 for n in range(12):d.rectangle((n*39,10+n*9,n*39+20,250-n*5),fill=((n*37+seed*61)%255,(seed*29)%255,n*19))
 exif=Image.Exif();exif[36867]=date.replace('-',':').replace('T',' ')
 if place:exif[34853]={1:'N' if place[0]>=0 else 'S',2:(abs(place[0]),0.0,0.0),3:'E' if place[1]>=0 else 'W',4:(abs(place[1]),0.0,0.0)}
 out=io.BytesIO();im.save(out,'JPEG',exif=exif,quality=95);return out.getvalue()

class TripRuleTests(unittest.TestCase):
 """A trip holds only photos taken on the trip; photos taken at home stay at home."""
 HOME=(10.0,10.0);AWAY=(40.0,40.0)
 SETTINGS={'homes':[{'id':'hometown','name':'Hometown','place':'Hometown, Homeland','lat':10.0,'lon':10.0,'from':None,'until':None}],'grouping':{'awayKm':60}}
 def setUp(self):
  import hosting.uploads as u
  self.u=u;self.rules=u.FamilyRules.read();self.ids=sorted(self.rules.members)[:3];self.names=[self.rules.members[i] for i in self.ids]  # traveller, and two who stay home
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);self.web=self.root/'web';(self.web/'assets').mkdir(parents=True);(self.web/'media').mkdir()
  (self.web/'media/base.jpg').write_bytes(photo(1))
  shot=lambda n:{'id':f'trip-{n}','src':'/media/base.jpg','preview':'/media/base.jpg','thumb':'/media/base.jpg','date':f'2015-09-1{n}T10:00:00','country':'Farland','place':'Far city, Farland','people':[self.names[0]],'lat':self.AWAY[0],'lon':self.AWAY[1]}
  trip={'id':'archive-trip','title':'Far city','place':'Far city, Farland','kind':'trip','start':'2015-09-10','end':'2015-09-15','cover':'trip-0','photos':[shot(n) for n in range(6)]}
  week={'id':'archive-week','title':'Hometown week','place':'Hometown, Homeland','kind':'day','start':'2015-09-14','end':'2015-09-20','cover':'home-0','photos':[{**shot(0),'id':'home-0','date':'2015-09-14T09:00:00','lat':self.HOME[0],'lon':self.HOME[1],'people':[self.names[1]]}]}
  square=lambda x,y,s:[[[x,y],[x+s,y],[x+s,y+s],[x,y+s],[x,y]]]
  (self.web/'world.json').write_text(json.dumps({'features':[{'properties':{'name':'Homeland'},'geometry':{'type':'Polygon','coordinates':square(5,5,10)}},{'properties':{'name':'Farland'},'geometry':{'type':'Polygon','coordinates':square(35,35,10)}}]}),encoding='utf-8')
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8');(self.web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':'2015','url':'/assets/year.json'}]}),encoding='utf-8');(self.web/'assets/year.json').write_text(json.dumps({'events':[trip,week]}),encoding='utf-8')
  self.db=self.root/'db.sqlite3';self.store=UploadStore(self.web,self.db,lambda p:{'suspected':False,'reason':''},False);self.store.rebuild_index()
  u.save_homes(self.db,self.SETTINGS)
 def tearDown(self):self.store.close();self.tmp.cleanup()
 def add(self,batch,content):
  answer=self.store.receive(batch,hashlib.sha256(content).hexdigest(),'p.jpg',io.BytesIO(content),len(content));self.store.process_one();checked(self.store,batch);return answer['id']
 def upload(self,seed,date,members,place=None,target='archive-trip',**flags):
  """Stage one photo for an event and return (batch, photo id, publish payload)."""
  b=self.store.create({'title':'New','place':'','target':target,'kind':'day'})['id'];i=self.add(b,photo_at(seed,date,place))
  return b,i,{'photos':[{'id':i,'members':members,'date':date,'differentPhoto':True,**flags}]}
 def event(self,ident):return next(e for e in self.store.events() if e['id']==ident)

 def test_rule_who_travelled_and_what_is_doubted(self):
  u=self.u;family=self.rules.family;homes=u.clean_homes(self.SETTINGS['homes']);a,b,c=self.names
  P=lambda i,people,place=None,date='2015-09-12T10:00:00':{'id':i,'date':date,'people':people,**({'lat':place[0],'lon':place[1]} if place else {})}
  trip=[P(f't{n}',[a],self.AWAY) for n in range(5)]+[P('both',[a,b])]
  self.assertEqual(u.travellers(trip,homes,60,family),({self.ids[0]},5))  # no propagation from an unlocated photo
  self.assertEqual(u.travellers(trip+[P('h',[a,c],self.HOME)],homes,60,family)[0],{self.ids[0]})  # a photo taken at home adds nobody
  incoming=[P('x',[c]),P('y',[b]),P('z',[a],self.HOME),P('w',[b],self.AWAY)]
  self.assertEqual(u.trip_doubts(trip,incoming,homes,60,family),{'x':'nobody','y':'unknown','z':'home'})
  self.assertEqual(u.trip_doubts(trip[:4],[P('x',[c])],homes,60,family),{'x':'unknown'})
  self.assertEqual(u.trip_doubts(trip[:4],[P('z',[a],self.HOME)],homes,60,family),{'z':'home'})   # coordinates always decide
  self.assertEqual(u.trip_doubts([P('n',[a])],[P('z',[a],self.HOME)],homes,60,family),{})         # a "trip" with nothing taken away is not judged
  self.assertEqual(u.trip_doubts(trip,incoming,[],60,family),{})                                  # no home known: the rule is off
  self.assertEqual(u.whereabouts(P('o',[a],self.AWAY,'2015-09-12T10:00:00'),u.clean_homes([{**self.SETTINGS['homes'][0],'from':'2020-01-01'}]),60),'')  # no home for that day
 def test_planner_names_the_same_travellers_as_the_service(self):
  import plan_regroup as planner
  a,b,c=self.names;P=lambda people,place=None:{'id':'p','date':'2015-09-12T10:00:00','people':people,**({'lat':place[0],'lon':place[1]} if place else {})}
  away=[P([a],self.AWAY) for _ in range(5)];rest=[P([a,b]),P([c]),P([b,c])]
  who,_=self.u.travellers(away+rest[:2],self.u.clean_homes(self.SETTINGS['homes']),60,self.rules.family)
  self.assertEqual(planner.travellers(away,rest[:2]),who)
  self.assertEqual(planner.travellers(away,rest),{self.ids[0]})
 def test_home_settings_are_checked_and_stay_out_of_public_answers(self):
  self.assertTrue(self.store.status()['tripRule']);self.assertEqual(self.store.trip_settings()[1],60)
  for bad in ({'homes':[{'lat':'x','lon':1}]},{'homes':[{'lat':1,'lon':1,'from':'yesterday'}]},{'homes':[],'grouping':{'awayKm':0}},[]):
   with self.assertRaises(ValueError):self.u.save_homes(self.db,bad)
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}});self.assertFalse(self.store.status()['tripRule'])
 def test_upload_into_a_trip_refuses_home_photos_until_confirmed(self):
  traveller,stayed=self.ids[0],self.ids[1]
  b,i,payload=self.upload(31,'2015-09-12T19:15:00',[stayed])
  with self.assertRaises(self.u.TripDoubt) as refused:self.store.publish(b,payload)
  self.assertEqual(refused.exception.photos,{i:'nobody'});self.assertEqual(len(self.event('archive-trip')['photos']),6)
  payload['photos'][0]['onTrip']=True;self.store.publish(b,payload)
  added=next(p for p in self.event('archive-trip')['photos'] if p['id']=='upload-'+i)
  self.assertTrue(added['onTrip']);self.assertEqual(added['place'],'Far city, Farland')
  b,i,payload=self.upload(32,'2015-09-12T20:00:00',[traveller])
  with self.assertRaises(self.u.TripDoubt) as refused:self.store.publish(b,payload)
  self.assertEqual(refused.exception.photos,{i:'unknown'})
  b,i,payload=self.upload(33,'2015-09-12T21:00:00',[traveller],self.HOME)                           # taken at home, even with a traveller in it
  with self.assertRaises(self.u.TripDoubt) as refused:self.store.publish(b,payload)
  self.assertEqual(refused.exception.photos,{i:'home'})
  b,i,payload=self.upload(34,'2015-09-12T22:00:00',[stayed],self.AWAY);self.store.publish(b,payload)  # taken on the trip: the place decides
  b,i,payload=self.upload(35,'2015-09-15T12:00:00',[stayed],self.HOME,target='archive-week');self.store.publish(b,payload)  # a home event takes anything
  self.assertEqual(len(self.event('archive-week')['photos']),2)
 def test_rule_is_off_without_homes(self):
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}})
  b,i,payload=self.upload(36,'2015-09-12T19:15:00',[self.ids[1]],self.HOME);self.store.publish(b,payload)
  self.assertEqual(len(self.event('archive-trip')['photos']),7)
 def test_review_lists_home_photos_in_trips_and_move_takes_them_home(self):
  traveller,stayed=self.ids[0],self.ids[1]
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}})   # as before the rule existed
  got=[]
  for seed,date,members,place in ((41,'2015-09-12T19:15:00',[stayed],None),(42,'2015-09-12T19:20:00',[stayed],self.HOME),(43,'2015-09-10T08:00:00',[traveller],self.HOME),(44,'2015-09-13T10:00:00',[traveller],None)):
   b,i,payload=self.upload(seed,date,members,place);self.store.publish(b,payload);got.append('upload-'+i)
  self.assertEqual(self.store.trip_review(),{'ruleOn':False,'trips':[]})
  self.u.save_homes(self.db,self.SETTINGS);review=self.store.trip_review()
  self.assertEqual([t['id'] for t in review['trips']],['archive-trip']);self.assertEqual(review['trips'][0]['travellers'],[traveller])
  found={p['id']:p for p in review['trips'][0]['photos']}
  self.assertEqual({k:(v['why'],v['showsTraveller'],v['movable']) for k,v in found.items()},
   {got[0]:('nobody',False,True),got[1]:('home',False,True),got[2]:('home',True,True)})
  self.assertEqual(set(found[got[0]]),{'id','date','why','people','showsTraveller','movable'})  # nothing about where home is
  # An event of the original archive: its uploaded photos can leave, its own photos cannot.
  with self.assertRaisesRegex(ValueError,'Only uploaded photos'):self.store.move_photos('archive-trip','archive-week',['trip-0'])
  with self.assertRaisesRegex(ValueError,'Only uploaded photos'):self.store.move_photos('archive-week','archive-trip',['home-0'])
  result=self.store.move_photos('archive-trip','archive-week',got[:2]);self.assertEqual((result['moved'],result['sourceLeft']),(2,2))
  home={p['id']:p for p in self.event('archive-week')['photos']}
  self.assertEqual((home[got[0]]['place'],home[got[0]]['country']),('Hometown, Homeland','Homeland'))
  self.assertEqual(home[got[1]]['country'],'Homeland');self.assertEqual(len(self.event('archive-trip')['photos']),8)
  self.assertEqual([p['id'] for p in self.store.trip_review()['trips'][0]['photos']],[got[2]])
  # Back into the trip only with a confirmation, which the review then respects.
  with self.assertRaises(self.u.TripDoubt) as refused:self.store.move_photos('archive-week','archive-trip',got[:2])
  self.assertEqual(refused.exception.photos,{got[0]:'nobody',got[1]:'home'})
  self.store.move_photos('archive-week','archive-trip',got[:2],on_trip=True)
  self.assertEqual([p['id'] for p in self.store.trip_review()['trips'][0]['photos']],[got[2]])
  self.store.move_photos('archive-trip','archive-week',got[:1]);self.assertNotIn('onTrip',next(p for p in self.event('archive-week')['photos'] if p['id']==got[0]))
  # Merging a whole uploaded event into a trip asks the same question.
  self.store.move_photos('archive-week','uploaded-event-week-home',got[:1],title='A week at home',place='Hometown, Homeland')
  with self.assertRaises(self.u.TripDoubt):self.store.merge_event('uploaded-event-week-home','archive-trip')
  self.assertEqual(self.store.merge_event('uploaded-event-week-home','archive-trip',on_trip=True)['moved'],1)
 def test_photo_without_coordinates_takes_the_place_of_its_new_event(self):
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}})
  b,i,payload=self.upload(51,'2015-09-12T19:15:00',[self.ids[1]]);self.store.publish(b,payload)
  b2,j,payload=self.upload(52,'2015-09-12T19:30:00',[self.ids[1]],self.AWAY);self.store.publish(b2,payload)
  self.store.move_photos('archive-trip','uploaded-event-week-test',['upload-'+i,'upload-'+j],title='A week with no place')
  moved={p['id']:p for p in self.event('uploaded-event-week-test')['photos']}
  self.assertEqual((moved['upload-'+i]['place'],moved['upload-'+i]['country']),('','No location'))   # it only ever had the trip's place
  self.assertEqual((moved['upload-'+j]['place'],moved['upload-'+j]['country']),('Far city, Farland','Farland'))  # its own coordinates

class TripRuleHTTPTests(unittest.TestCase):
 HOME=TripRuleTests.HOME;AWAY=TripRuleTests.AWAY;SETTINGS=TripRuleTests.SETTINGS
 def setUp(self):
  TripRuleTests.setUp(self);self.store.close()
  self.server=serve(self.web,self.db,0,uploads=True);self.store=without_text_reader(self.server.uploads);self.store.rebuild_index()
  self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
 def tearDown(self):self.server.shutdown();self.server.server_close();self.store.close();self.thread.join();self.tmp.cleanup()
 req=HTTPUploadTests.req;add=TripRuleTests.add;upload=TripRuleTests.upload;event=TripRuleTests.event
 def test_refusal_names_the_photos_and_nothing_public_tells_where_home_is(self):
  host={'Host':next(iter(self.server.hosts))}
  b,i,payload=self.upload(61,'2015-09-12T19:15:00',[self.ids[1]])
  status,body=self.req('/api/uploads/batches/'+b+'/publish',payload,headers=dict(host));answer=json.loads(body)
  self.assertEqual((status,answer['tripDoubt']),(400,{i:'nobody'}));self.assertEqual(answer['error'],self.u.TripDoubt.message)
  payload['photos'][0]['onTrip']=True;self.assertEqual(self.req('/api/uploads/batches/'+b+'/publish',payload,headers=dict(host))[0],200)
  status,body=self.req('/api/uploads/events/archive-trip/move',{'into':'archive-week','photos':['upload-'+i]},headers=dict(host));self.assertEqual((status,json.loads(body)['moved']),(200,1))
  status,body=self.req('/api/uploads/events/archive-week/move',{'into':'archive-trip','photos':['upload-'+i]},headers=dict(host));self.assertEqual((status,json.loads(body)['tripDoubt']),(400,{'upload-'+i:'nobody'}))
  # A home photo that got into the trip before the rule existed: the review lists it and still does not say where home is.
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}});b,j,payload=self.upload(62,'2015-09-12T19:20:00',[self.ids[1]],self.HOME)
  self.assertEqual(self.req('/api/uploads/batches/'+b+'/publish',payload,headers=dict(host))[0],200);self.u.save_homes(self.db,self.SETTINGS)
  status,body=self.req('/api/uploads/trips/review',headers=dict(host));self.assertEqual((status,[[p['id'] for p in t['photos']] for t in json.loads(body)['trips']]),(200,[['upload-'+j]]))
  for path in ('/api/settings','/api/settings.js','/api/uploads/status','/api/uploads/trips/review','/api/library','/family-settings.json'):
   status,body=self.req(path,headers=dict(host))
   for secret in (b'Hometown',b'hometown',b'grouping.homes',b'awayKm'):self.assertNotIn(secret,body,path)
 def test_homes_set_command_stores_homes_without_repeating_them(self):
  import subprocess,sys
  self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}})
  run=lambda text:subprocess.run([sys.executable,'-X','utf8','hosting/shared_edits.py','homes-set','-','--db',str(self.db)],input=text,capture_output=True,text=True,encoding='utf-8',errors='replace',cwd=Path(__file__).parent)
  done=run(json.dumps(TripRuleTests.SETTINGS));self.assertEqual((done.returncode,done.stdout.strip()),(0,'Homes stored for the trip rule: 1'))
  self.assertEqual(self.store.trip_settings()[0][0]['place'],'Hometown, Homeland')
  bad=run('{"homes":[{"lat":"x"}]}');self.assertNotEqual(bad.returncode,0);self.assertIn('Nothing was changed',bad.stderr)
  self.assertEqual(len(self.store.trip_settings()[0]),1)
 def test_cleanup_script_moves_home_photos_out_of_a_trip(self):
  import subprocess,sys,os
  traveller,stayed=self.ids[0],self.ids[1];self.u.save_homes(self.db,{'homes':[],'grouping':{'awayKm':60}});got=[]
  for seed,date,members,place in ((71,'2015-09-12T19:15:00',[stayed],None),(72,'2015-09-12T19:20:00',[stayed],self.HOME),(73,'2015-09-15T08:00:00',[stayed],self.HOME),(74,'2015-09-10T08:00:00',[traveller],self.HOME)):
   b,i,payload=self.upload(seed,date,members,place);self.store.publish(b,payload);got.append('upload-'+i)
  self.u.save_homes(self.db,self.SETTINGS)
  # The script reads its family settings from a file: this album's members, the test's home and server.
  settings=json.loads((Path(__file__).parent/'config/family.example.json').read_text(encoding='utf-8'));settings['homes']=self.SETTINGS['homes']
  settings['server']={**settings['server'],'url':self.url,'host':next(iter(self.server.hosts))};(self.root/'family.json').write_text(json.dumps(settings),encoding='utf-8')
  run=lambda *args:subprocess.run([sys.executable,'-X','utf8','regroup_trip_home.py',*args],capture_output=True,text=True,encoding='utf-8',errors='replace',cwd=Path(__file__).parent,env={**os.environ,'ALBUM_CONFIG':str(self.root/'family.json')})
  where=lambda:{p['id']:e['id'] for e in self.store.events() for p in e['photos'] if p['id'] in got}
  dry=run();self.assertEqual(dry.returncode,0,dry.stderr);self.assertIn("DRY RUN {'photos moved home': 2, 'home groups created': 1",dry.stdout);self.assertEqual(set(where().values()),{'archive-trip'})
  done=run('--apply');self.assertEqual(done.returncode,0,done.stderr);self.assertIn('APPLIED',done.stdout)
  self.assertEqual(where(),{got[0]:'archive-trip',got[1]:'uploaded-event-week-hometown-2015-09-07',got[2]:'archive-week',got[3]:'archive-trip'})
  week=self.event('uploaded-event-week-hometown-2015-09-07');self.assertEqual((week['title'],week['place'],week['kind']),('Hometown · 7–13 September 2015','Hometown, Homeland','day'))
  rest=run('--departure-days','--confirmed','archive-trip','--apply');self.assertEqual(rest.returncode,0,rest.stderr)
  self.assertEqual(set(where().values()),{'uploaded-event-week-hometown-2015-09-07','archive-week'});self.assertEqual(self.store.trip_review()['trips'],[])
  self.assertNotEqual(run('--confirmed','no-such-trip').returncode,0)

class SharedFingerprintTests(unittest.TestCase):
 def test_swift_and_server_fingerprints(self):
  from hosting.uploads import fingerprint
  entries=json.loads((Path(__file__).parent/'fixtures'/'fingerprints.json').read_text(encoding='utf-8'))
  self.assertGreaterEqual(len(entries),6)
  for sample in entries:
   w,h,seed=(sample[k] for k in ('width','height','seed'))
   rgb=bytes((i*seed+(i//9)*11+i*i//31)%256 for i in range(w*h*3))
   actual=fingerprint(Image.frombytes('RGB',(w,h),rgb))
   # Pillow 12 rounds horizontal samples first. Pillow 13 can reverse
   # the passes on tall pictures. Swift tests both paths on the same RGB.
   from PIL import __version__
   horizontal=int(__version__.split('.')[0])<13
   self.assertEqual(hashlib.sha256(bytes(actual['rgb'])).hexdigest(),
                    sample['horizontalRGB' if horizontal else 'rgbDigest'])
   self.assertEqual(actual['hash'],sample['horizontalHash' if horizontal else 'hash'])
   for key in ('pixels','ratio'):self.assertEqual(actual[key],sample[key])

class SharedOrientationTests(unittest.TestCase):
 def test_markers_after_exif_transpose(self):
  from PIL import ImageOps
  table=json.loads((Path(__file__).parent/'fixtures'/'orientations.json').read_text(encoding='utf-8'))
  self.assertEqual(sorted(row['exif'] for row in table['upright']),list(range(1,9)))
  for row in table['upright']:
   with self.subTest(exif=row['exif']):
    raw=Image.new('L',(table['width'],table['height']))
    raw.putpixel((table['column'],table['row']),255)
    raw.getexif()[274]=row['exif']
    upright=ImageOps.exif_transpose(raw)
    self.assertEqual(upright.size,(row['width'],row['height']))
    self.assertEqual(upright.getpixel((row['column'],row['row'])),255)
    self.assertEqual(upright.histogram()[255],1)
