"""What the tests of the admin pages and of the backup share: a small made-up album with a running server, a signed-in
administrator, and a backup folder. No tests of its own."""
import io,json,tempfile,threading,time,unittest,urllib.request,urllib.error
from pathlib import Path
from hosting.shared_edits import serve,hash_password
import test_kept_files  # refuses writes into kept originals from here on

def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.accounts.lock:
        server.admin.accounts.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return f"{getattr(server, 'admin_cookie', 'album_admin')}={token}"

try:
 import PIL,pillow_heif
 HAVE_IMAGES=True
except ImportError:HAVE_IMAGES=False
PASSWORD='correct horse battery'

def album_jpeg(name):
 """A real small JPEG when Pillow is available (the upload index opens archive files), plain bytes otherwise."""
 if not HAVE_IMAGES:return b'JPEG-'+name.encode()
 from PIL import Image,ImageDraw
 seed=ord(name);im=Image.new('RGB',(300,200),(seed*3%255,60,140));d=ImageDraw.Draw(im)
 for n in range(8):d.ellipse((n*35,(n*seed)%120,n*35+30,(n*seed)%120+60),fill=((n*53+seed*7)%255,(seed*11)%255,n*29))
 out=io.BytesIO();im.save(out,'JPEG',quality=90);return out.getvalue()

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
def checked(store,batch):
 """The service's own worker runs beside the test and may take a file before the test's process_one():
 wait until the album is indexed and every file of the batch has been checked, so publish() cannot race it."""
 import time
 for _ in range(400):
  with store.connect() as con:busy=con.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",(batch,)).fetchone()
  if store.index_ready and not busy:return
  time.sleep(.05)
 raise AssertionError('upload check did not finish in 20 s')

def new_event(self,seed,title='Day',*,hour=12):
 from test_uploads import photo
 store=self.server.uploads;store.ocr_function=lambda p:{'suspected':False,'reason':''};store.available=True
 b=store.create({'title':title,'place':'','target':'','kind':'day'})['id'];content=photo(seed);i=store.receive(b,'x'+str(seed),'f.jpg',io.BytesIO(content),len(content))['id'];store.process_one();checked(store,b)
 checked(store,b)
 event=store.publish(b,{'photos':[{'id':i,'members':['ben'],'date':f'2020-05-02T{hour:02d}:00:00','differentPhoto':True}]})['eventId'];return event,'upload-'+i

class AdminBase(unittest.TestCase):
 uploads=False
 rehearsal=False
 def extra_events(self,photos):return []
 def manifest(self):return {'years':[{'year':'2020','url':'/assets/year.json'}]}
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);(self.root/'assets').mkdir();(self.root/'media').mkdir()
  for name in ('a','b','c'):(self.root/f'media/{name}.jpg').write_bytes(album_jpeg(name))
  photos=[{'id':f'photo-{n}','src':f'/media/{n}.jpg','preview':f'/media/{n}.jpg','thumb':f'/media/{n}.jpg','date':f'2020-05-0{i+1}T10:00:00'} for i,n in enumerate('abc')]
  (self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8');(self.root/'assets/index.json').write_text(json.dumps(self.manifest()),encoding='utf-8')
  events=[{'id':'event','title':'Summer','place':'Sea','start':'2020-05-01','end':'2020-05-03','cover':'photo-a','photos':photos}]+self.extra_events(photos)
  (self.root/'assets/year.json').write_text(json.dumps({'events':events}),encoding='utf-8')
  self.password_file=self.root/'admin-password';self.password_file.write_text('# admin\n'+hash_password(PASSWORD,rounds=100000)+'\n',encoding='utf-8')
  self.server=serve(self.root,self.root/'edits.sqlite3',0,uploads=self.uploads,admin_password_file=self.password_file,rehearsal=self.rehearsal);self.thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1]);self.cookie=''
 def tearDown(self):
  if getattr(self.server,'uploads',None):self.server.uploads.close()
  self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,payload=None,headers=None,raw=False):
  h={'Content-Type':'application/json'} if payload is not None else {}
  if self.cookie:h['Cookie']=self.cookie
  elif path.startswith('/api/admin/events/'):h['Cookie']=admin_cookie(self.server)
  h.update(headers or {})
  req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=h)
  try:
   with urllib.request.urlopen(req) as r:
    if r.headers.get('Set-Cookie'):self.cookie=r.headers['Set-Cookie'].split(';')[0]
    return (r.status,r.read()) if raw else (r.status,json.load(r))
  except urllib.error.HTTPError as e:return e.code,(e.read() if raw else json.load(e))
 def login(self):
  status,_=self.request('/api/admin/login',{'password':PASSWORD});self.assertEqual(status,200);self.assertTrue(self.cookie.startswith(self.server.admin_cookie+'='))
 def hide(self,ids,revision=0):
  status,d=self.request('/api/admin/events/event',{'hiddenPhotos':ids,'revision':revision});self.assertEqual(status,200,d);return d

class BackupBase(AdminBase):
 # A second copy of the album in a folder the family chose: complete, checked, restorable, and private to administrators.
 uploads=True
 new_event=new_event
 def setUp(self):
  super().setUp();self.place=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.place.name).resolve();self.keeper=self.server.backup
  self.keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
 def tearDown(self):
  super().tearDown();self.place.cleanup()
 def copy(self):return self.folder/'album-backup'
 def files(self,part):return sorted(p.name for p in (self.copy()/part).iterdir())

# An invented gazetteer for trip names: two regions on a coast and an island, far out in the ocean.
TRIP_PLACES={'cities':[['Seaside','Морське',10.0,-30.0,'XA','01',50000],['Harbourview','',10.1,-30.0,'XA','01',5000],
 ['Hillview','Пагорбове',12.0,-32.0,'XA','02',20000],['Fernport','',14.0,-34.0,'XA','03',16000]],
 'regions':{'XA.01':['Coastland','Узбережжя'],'XA.02':['Hill Country','Пагорби'],'XA.03':['Isles','Острови']},
 'islands':[{'country':'XA','name':'Fern Isle','uk':'Острів Папороті','box':[13.5,-34.5,14.5,-33.5]}]}
