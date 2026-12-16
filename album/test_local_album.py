"""The local album (local_album.py): it starts with made-up events that the album placed by itself, hands out its
pages, keeps to its own folder, and takes another made-up family."""
import http.client,json,re,tempfile,threading,unittest
from pathlib import Path
from PIL import Image
import hosting.uploads as u
import local_album

def looks_like_paper(path):
 """A stand-in for text recognition: a mostly white picture is a paper."""
 with Image.open(path) as im:paper=im.convert('L').resize((1,1)).getpixel((0,0))>230
 return {'suspected':paper,'reason':'Looks like a document or a photo of text' if paper else ''}

class LocalAlbumTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.tmp.name);self.servers=[]
  members,aliases=u.MEMBERS,u.ALIASES;self.addCleanup(lambda:(setattr(u,'MEMBERS',members),setattr(u,'ALIASES',aliases)))
 def tearDown(self):
  for server,thread in self.servers:self.stop(server,thread)
  self.tmp.cleanup()
 def start(self,**options):
  server,facts=local_album.build(self.folder,port=0,**options);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
  self.servers.append((server,thread));return server,facts
 def stop(self,server,thread):
  server.shutdown();server.server_close();server.uploads.close();thread.join()
 def get(self,server,path):
  """One request with the path exactly as written; urllib would tidy `..` away."""
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.request('GET',path);r=con.getresponse();return r.status,r.getheader('Content-Type') or '',r.read()
  finally:con.close()

 def test_invoice_never_becomes_a_demo_cover_without_text_detection(self):
  server,facts=self.start(document_check=lambda _:dict(suspected=False,reason=''))
  self.assertEqual((facts['photos'],facts['events']),(15,4))
  self.assertEqual(json.loads(self.get(server,'/api/library')[2])['totalPhotos'],15)

 def test_it_starts_with_events_the_album_placed_and_hands_out_its_pages(self):
  server,facts=self.start(document_check=looks_like_paper)
  self.assertEqual((facts['photos'],facts['events'],facts['waiting'],len(facts['members'])),(15,4,1,5))
  self.assertRegex(facts['address'],r'^http://127\.0\.0\.1:\d+$');self.assertGreaterEqual(len(facts['password']),10)
  events=sorted(server.uploads.events(),key=lambda e:e['start'])
  self.assertEqual([(e['title'],e['kind'],len(e['photos'])) for e in events],[('Porto · 1–7 June 2026','day',5),('Spain · 10–12 July 2026','trip',5),('Porto · 6–12 July 2026','day',1),('France · 15–16 August 2026','trip',4)])
  # The three frames of one moment are one stack; the paper waits for a parent; nobody in the trip was photographed at home.
  with server.store.connect() as db:self.assertEqual([len(json.loads(m)) for (m,) in db.execute('SELECT members FROM photo_stacks')],[3])
  self.assertEqual([i['status'] for i in server.admin.held_sorted(fresh=True)],['document'])
  self.assertEqual({u.whereabouts(p,*server.uploads.trip_settings()) for p in events[1]['photos']},{'away'})
  # Pages come from the album's own folder, and from nowhere else.
  for path,kind,mark in (('/','text/html',b'data-album-url="/assets/manifest.json"'),('/uk.html','text/html',b'lang="uk"'),('/upload.html','text/html',b'<html'),('/admin.html','text/html',b'<html'),('/tv.html','text/html',b'<html'),('/world.json','application/json',b'features')):
   status,sent,body=self.get(server,path);self.assertEqual((status,sent.split(';')[0]),(200,kind),path);self.assertIn(mark,body,path)
  self.assertTrue((self.folder/'album.sqlite3').is_file())
  for path in ('/../album.sqlite3','/%2e%2e/album.sqlite3','/assets/../../album.sqlite3','/web/index.html','/nothing.html','/assets'):self.assertEqual(self.get(server,path)[0],404,path)
  # The service answers as on a home server: the album, the app's first question, and no other site's pages.
  status,_,body=self.get(server,'/api/library');library=json.loads(body);self.assertEqual((status,library['totalPhotos'],library['totalEvents']),(200,15,4))
  status,_,body=self.get(server,'/api/import/info');self.assertEqual((status,[m['id'] for m in json.loads(body)['members']]),(200,['anna','ben','mia','leo','zoe']))
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20);con.request('GET','/',headers={'Host':'album.example'});self.assertEqual(con.getresponse().status,403);con.close()
  # Started again in the same folder, it keeps what it has and adds nothing twice.
  self.stop(*self.servers.pop());server,facts=self.start(document_check=looks_like_paper)
  self.assertEqual((facts['photos'],facts['events'],facts['waiting']),(15,4,1))

 def test_it_takes_another_family_and_can_start_empty(self):
  family=local_album.ROOT/'fixtures/lantern-bay-family.json';sources={n:(local_album.ROOT/'dist'/n).read_bytes() for n in ('family-filter.js','locale.js','locale-data.js')}
  server,facts=self.start(family=family,empty=True,document_check=looks_like_paper)
  self.assertEqual((facts['album'],facts['members'],facts['photos'],facts['events']),('Lantern Bay',['Ivy','Kit','Pip'],0,0))
  # Building pages for another family leaves the page sources of this checkout as they were.
  self.assertEqual({n:(local_album.ROOT/'dist'/n).read_bytes() for n in sources},sources)
  status,_,body=self.get(server,'/api/import/info');info=json.loads(body)
  self.assertEqual([(m['id'],m['name'],m['kind']) for m in info['members']],[('ivy','Ivy','person'),('kit','Kit','person'),('pip','Pip','pet')])
  self.assertEqual((server.uploads.trip_settings()[0][0]['lat'],server.uploads.group_settings()),(38.1,(300.0,False)))
  self.assertIn(b'Lantern Bay',self.get(server,'/')[2])
  # This family is the one of the drawn weekend in ../demo: the same ids, names and kinds, the same home.
  demo=local_album.ROOT.parent/'demo/weekend.mjs'
  if demo.is_file():
   text=demo.read_text(encoding='utf-8')
   self.assertEqual(re.findall(r"id: '(\w+)', name: '(\w+)', kind: '(\w+)'",text),[(m['id'],m['name'],m['kind']) for m in info['members']])
   self.assertRegex(text,r"const home = \{ place: 'Acorn Quay', latitude: 38\.1, longitude: -29\.8 \}")

 def test_startup_lines_name_tv_and_clarify_optional_admin_login_and_ocr(self):
  import os
  from unittest.mock import patch
  with patch.dict(os.environ,{'OURDAYS_TESSERACT':str(self.folder/'missing-tesseract')}):
   server,facts=self.start()
  self.assertIn('demo works without it',facts['documentCheck'])
  self.assertIn('documents are not held back in the demo',facts['documentCheck'])
  self.assertNotIn('tesseract is not installed',facts['documentCheck'])
  lines='\n'.join(local_album.startup_lines(facts,self.folder))
  self.assertIn(f"{facts['address']}/   (opens directly, no sign-in needed)",lines)
  self.assertIn(f"TV view: {facts['address']}/tv.html",lines)
  self.assertIn(f"admin page (optional, only for /admin.html): {facts['address']}/admin.html",lines)
  self.assertIn('Stop with Ctrl+C.',lines)

if __name__=='__main__':unittest.main()
