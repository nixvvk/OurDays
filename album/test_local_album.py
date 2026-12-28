"""The local album (local_album.py): it starts with made-up events that the album placed by itself, hands out its
pages, keeps to its own folder, and takes another made-up family."""
import http.client,json,re,tempfile,threading,unittest
from pathlib import Path
import test_kept_files  # refuses writes into kept originals from here on
from PIL import Image
import hosting.uploads as u
import local_album


def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.lock:
        server.admin.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return 'album_admin=' + token

def looks_like_paper(path):
 """A stand-in for text recognition: a mostly white picture is a paper."""
 with Image.open(path) as im:paper=im.convert('L').resize((1,1)).getpixel((0,0))>230
 return {'suspected':paper,'reason':'Looks like a document or a photo of text' if paper else ''}

class LocalAlbumTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.tmp.name);self.servers=[]
 def tearDown(self):
  for server,thread in self.servers:self.stop(server,thread)
  self.tmp.cleanup()
 def start(self,**options):
  server,facts=local_album.build(self.folder,port=0,**options);thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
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

 def test_the_demo_a_person_starts_has_years_to_look_at_and_holds_back_only_the_invoice(self):
  server,facts=self.start(document_check=looks_like_paper,full=True)
  events=server.uploads.events();trips=[e for e in events if e['kind']=='trip']
  # Pictures drawn too much alike would wait as repeats, and a visitor would start with a pile to review.
  self.assertEqual([i['status'] for i in server.admin.held_sorted(fresh=True)],['document'])
  self.assertEqual((len(trips),facts['photos']),(14,118))
  self.assertEqual({e['start'][:4] for e in events},{str(y) for y in range(2018,2027)})

 def test_it_starts_with_events_the_album_placed_and_hands_out_its_pages(self):
  server,facts=self.start(document_check=looks_like_paper)
  self.assertEqual((facts['photos'],facts['events'],facts['waiting'],len(facts['members'])),(15,4,1,5))
  self.assertRegex(facts['address'],r'^http://127\.0\.0\.1:\d+$');self.assertGreaterEqual(len(facts['password']),10)
  events=sorted(server.uploads.events(),key=lambda e:e['start'])
  # The demo's trips are named by the shipped place list: a city where most photos were taken, not the country.
  self.assertEqual([(e['title'] if e['kind']=='day' else e['title'].split(' · ')[1],e['kind'],len(e['photos'])) for e in events],
                   [('Porto · 1–7 June 2026','day',5),('10–12 July 2026','trip',5),('Porto · 6–12 July 2026','day',1),('15–16 August 2026','trip',4)])
  self.assertEqual([e['place'] in ('Spain','France') for e in events if e['kind']=='trip'],[False,False])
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

 def test_http11_keep_alive_etag_304_visibility_and_head_on_single_socket(self):
  server,_=self.start(document_check=looks_like_paper)
  events=server.uploads.events()
  target_ev=next(e for e in events if e['photos'])
  photo_id=target_ev['photos'][0]['id']
  ident=photo_id.removeprefix('upload-')
  index_html=(self.folder/'web/index.html').read_text(encoding='utf-8')
  hashed_asset=re.search(r'/assets/[a-f0-9]{24}\.js',index_html).group(0)
  tv_len=(self.folder/'web/tv.html').stat().st_size

  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.connect();sock=con.sock;self.assertIsNotNone(sock)

   # 1. GET /api/library over HTTP/1.1 Keep-Alive with security headers.
   con.request('GET','/api/library')
   r=con.getresponse();body=r.read()
   self.assertEqual(r.status,200)
   self.assertEqual(r.version,11)
   self.assertEqual(int(r.getheader('Content-Length')),len(body))
   self.assertEqual(r.getheader('X-Content-Type-Options'),'nosniff')
   self.assertEqual(r.getheader('Cross-Origin-Resource-Policy'),'same-origin')
   self.assertIn("script-src 'self'",r.getheader('Content-Security-Policy') or '')
   self.assertIs(con.sock,sock)

   # 2. GET /api/upload-media/<id>/thumb -> 200 with ETag & private, no-store (never stored on browser disk).
   media_url=f'/api/upload-media/{ident}/thumb'
   con.request('GET',media_url)
   r=con.getresponse();img=r.read()
   self.assertEqual(r.status,200)
   self.assertGreater(len(img),100)
   self.assertEqual(int(r.getheader('Content-Length')),len(img))
   self.assertEqual(r.getheader('Cache-Control'),'private, no-store')
   etag=r.getheader('ETag')
   self.assertTrue(etag and etag.startswith('"') and etag.endswith('"'),etag)
   self.assertIs(con.sock,sock)

   # 3. Repeat with matching If-None-Match -> 304 Not Modified omitting Content-Length.
   con.request('GET',media_url,headers={'If-None-Match':etag})
   r=con.getresponse();empty=r.read()
   self.assertEqual((r.status,empty,r.getheader('Content-Length'),r.getheader('ETag')),(304,b'',None,etag))
   self.assertIs(con.sock,sock)

   # 4. Comma-separated weak/strong If-None-Match -> 304 Not Modified on same socket.
   con.request('GET',media_url,headers={'If-None-Match':f'"unrelated-1", W/{etag}, "unrelated-2"'})
   r=con.getresponse();empty=r.read()
   self.assertEqual((r.status,empty,r.getheader('Content-Length')),(304,b'',None))
   self.assertIs(con.sock,sock)

   # 5. Hide the photo on the same socket, then re-request with If-None-Match -> immediate 404!
   hide_body=json.dumps({'revision':0,'hiddenPhotos':[photo_id]}).encode('utf-8')
   con.request('POST',f'/api/admin/events/{target_ev["id"]}',body=hide_body,
               headers={'Content-Type':'application/json','Content-Length':str(len(hide_body)),'Cookie':admin_cookie(server)})
   r=con.getresponse();r.read()
   self.assertEqual(r.status,200)
   self.assertIs(con.sock,sock)

   con.request('GET',media_url,headers={'If-None-Match':etag})
   r=con.getresponse();r.read()
   self.assertEqual(r.status,404)
   self.assertIs(con.sock,sock)

   # 6. Hashed /assets/<hash>.js gets immutable caching + ETag + 304, while manifest.json stays no-store.
   con.request('GET',hashed_asset)
   r=con.getresponse();js_bytes=r.read()
   self.assertEqual(r.status,200)
   self.assertEqual(r.getheader('Cache-Control'),'public, max-age=31536000, immutable')
   asset_etag=r.getheader('ETag');self.assertTrue(asset_etag)
   self.assertEqual(int(r.getheader('Content-Length')),len(js_bytes))
   self.assertIs(con.sock,sock)

   con.request('GET',hashed_asset,headers={'If-None-Match':asset_etag})
   r=con.getresponse();self.assertEqual((r.status,r.read(),r.getheader('Content-Length')),(304,b'',None))
   self.assertIs(con.sock,sock)

   con.request('GET','/assets/manifest.json')
   r=con.getresponse();r.read()
   self.assertEqual((r.status,r.getheader('Cache-Control')),(200,'no-store'))
   self.assertIs(con.sock,sock)

   # 7. HEAD /tv.html on the exact same persistent socket returns exact Content-Length and 0 body bytes.
   con.request('HEAD','/tv.html')
   r=con.getresponse();head_body=r.read()
   self.assertEqual((r.status,head_body,int(r.getheader('Content-Length'))),(200,b'',tv_len))
   self.assertEqual(r.getheader('Cross-Origin-Resource-Policy'),'cross-origin')
   self.assertIs(con.sock,sock)
  finally:
   con.close()

 def test_public_text_assets_gzip_cached_etag_vary_range_and_scope(self):
  import gzip,os,unittest.mock
  server,_=self.start(empty=True,document_check=looks_like_paper)
  web=self.folder/'web'
  admin_html=(web/'admin.html').read_text(encoding='utf-8')
  js_url=re.search(r'/assets/[a-f0-9]{24}\.js',admin_html).group(0)
  css_url=re.search(r'/assets/[a-f0-9]{24}\.css',admin_html).group(0)
  js_raw=(web/js_url.lstrip('/')).read_bytes()
  css_raw=(web/css_url.lstrip('/')).read_bytes()
  # Add a hashed public SVG (text) and a hashed public PNG (binary) under /assets/.
  svg_raw=b'<svg xmlns="http://www.w3.org/2000/svg">'+(b'<rect width="10" height="10"/>'*40)+b'</svg>'
  svg_url='/assets/111111112222222233333333.svg'
  (web/svg_url.lstrip('/')).write_bytes(svg_raw)
  png_raw=b'\x89PNG\r\n\x1a\n'+(b'\x00'*256)
  png_url='/assets/444444445555555566666666.png'
  (web/png_url.lstrip('/')).write_bytes(png_raw)

  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.connect();sock=con.sock;self.assertIsNotNone(sock)

   # 1. Public JS/CSS/SVG under /assets/ compress once, cache in memory, set Vary + own ETag.
   with unittest.mock.patch('local_album.gzip.compress',wraps=gzip.compress) as spy:
    for url,raw in ((js_url,js_raw),(css_url,css_raw),(svg_url,svg_raw)):
     con.request('GET',url,headers={'Accept-Encoding':'br, gzip;q=0.8'})
     r=con.getresponse();body=r.read()
     self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('Vary')),(200,'gzip','Accept-Encoding'))
     self.assertEqual(r.getheader('Cache-Control'),'public, max-age=31536000, immutable')
     self.assertEqual(int(r.getheader('Content-Length')),len(body))
     self.assertLess(len(body),len(raw))
     self.assertEqual(gzip.decompress(body),raw)
     self.assertIs(con.sock,sock)
    self.assertEqual(spy.call_count,3)

    # Repeat fetches reuse cached gzip bytes without calling gzip.compress again.
    con.request('GET',js_url,headers={'Accept-Encoding':'gzip'})
    r=con.getresponse();body2=r.read()
    self.assertEqual((r.status,r.getheader('Content-Encoding'),gzip.decompress(body2)),(200,'gzip',js_raw))
    gz_etag=r.getheader('ETag')
    self.assertTrue(gz_etag and gz_etag.endswith('-gzip"'),gz_etag)
    self.assertEqual(spy.call_count,3)

   # 2. Uncompressed fetch has its own distinct ETag and still sends Vary: Accept-Encoding.
   con.request('GET',js_url)
   r=con.getresponse();plain_body=r.read()
   plain_etag=r.getheader('ETag')
   self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('Vary'),plain_body),(200,None,'Accept-Encoding',js_raw))
   self.assertNotEqual(gz_etag,plain_etag)

   # Explicit gzip;q=0 must not compress.
   con.request('GET',js_url,headers={'Accept-Encoding':'gzip;q=0'})
   r=con.getresponse();q0_body=r.read()
   self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('Vary'),q0_body),(200,None,'Accept-Encoding',js_raw))

   # 3. ETag 304 matches only its own representation (never crosses gzip/plain).
   con.request('GET',js_url,headers={'Accept-Encoding':'gzip','If-None-Match':gz_etag})
   r=con.getresponse();self.assertEqual((r.status,r.read(),r.getheader('ETag'),r.getheader('Vary')),(304,b'',gz_etag,'Accept-Encoding'))
   self.assertIs(con.sock,sock)

   con.request('GET',js_url,headers={'Accept-Encoding':'gzip','If-None-Match':plain_etag})
   r=con.getresponse();body=r.read()
   self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('ETag'),gzip.decompress(body)),(200,'gzip',gz_etag,js_raw))

   con.request('GET',js_url,headers={'If-None-Match':gz_etag})
   r=con.getresponse();body=r.read()
   self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('ETag'),body),(200,None,plain_etag,js_raw))

   # 4. Range requests are never compressed.
   con.request('GET',js_url,headers={'Accept-Encoding':'gzip','Range':'bytes=0-99'})
   r=con.getresponse();body=r.read()
   self.assertEqual((r.status,r.getheader('Content-Encoding'),r.getheader('Vary'),body),(200,None,'Accept-Encoding',js_raw))
   self.assertEqual(r.getheader('ETag'),plain_etag)

   # 5. Never compress API answers, HTML pages, private /assets/*.json, or binary /assets/*.
   for never_url in ('/api/settings.js','/api/health','/api/library','/admin.html','/index.html','/assets/manifest.json',png_url):
    con.request('GET',never_url,headers={'Accept-Encoding':'gzip'})
    r=con.getresponse();r.read()
    self.assertEqual(r.status,200,never_url)
    self.assertIsNone(r.getheader('Content-Encoding'),never_url)
  finally:
   con.close()

  # 6. Cache memory is strictly bounded by max_bytes (LRU eviction + skipping oversized single files).
  tiny=local_album._GzipAssetCache(max_bytes=200)
  f1=web/'assets/a1.js';f2=web/'assets/a2.js';f3=web/'assets/a3.js'
  f1.write_bytes(os.urandom(110));f2.write_bytes(os.urandom(110));f3.write_bytes(os.urandom(300))
  g1=tiny.get(f1,f1.stat());self.assertIsNotNone(g1);self.assertEqual(len(tiny._entries),1);self.assertLessEqual(tiny._bytes,200)
  g2=tiny.get(f2,f2.stat());self.assertIsNotNone(g2);self.assertEqual(len(tiny._entries),1);self.assertLessEqual(tiny._bytes,200)
  g3=tiny.get(f3,f3.stat());self.assertIsNone(g3);self.assertEqual(len(tiny._entries),1);self.assertLessEqual(tiny._bytes,200)

 def test_admin_member_quote_rejection_and_paginated_import_history(self):
  import io,time
  server,facts=self.start(empty=True,document_check=looks_like_paper)
  port=server.server_address[1]
  def api(method,path,payload=None,cookie=''):
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=20)
   try:
    headers={}
    if cookie:headers['Cookie']=cookie
    body=None
    if payload is not None:
     body=json.dumps(payload).encode('utf-8')
     headers['Content-Type']='application/json'
    con.request(method,path,body=body,headers=headers)
    r=con.getresponse()
    return r.status,json.loads(r.read()),r.getheader('Set-Cookie') or ''
   finally:
    con.close()

  status,_,set_cookie=api('POST','/api/admin/login',{'name':facts['admin'],'password':facts['password']})
  self.assertEqual(status,200)
  cookie=set_cookie.split(';',1)[0]

  current=api('GET','/api/admin/members',cookie=cookie)[1]['members']
  for bad_name in ('Ivy <script>','Kit\x07Bell','Pip\n Dog'):
   mutated=[dict(current[0],name={'en':bad_name,'uk':'Іві'}),*current[1:]]
   code,err,_=api('POST','/api/admin/members',{'members':mutated},cookie=cookie)
   self.assertEqual(code,400,bad_name)
  bad_alias=[dict(current[0],aliases=['good','bad<tag>']),*current[1:]]
  self.assertEqual(api('POST','/api/admin/members',{'members':bad_alias},cookie=cookie)[0],400)
  self.assertEqual(api('GET','/api/admin/members',cookie=cookie)[1]['members'],current)

  # Publish 3 distinct import batches, retrying if a background checkpoint commits concurrently.
  for n in (1,2,3):
   b=server.uploads.create_import({'source':'test-suite','library':f'lib-{n}'})['id']
   pic=local_album.picture(40+n,f'2026-09-1{n}T11:00:00',(41.15,-8.61))
   server.uploads.receive(b,f'imp-{n}',f'imp-{n}.jpg',io.BytesIO(pic),len(pic),
                          u.clean_hints(f'imp-{n}/lib','2026-09-20T00:00:00Z'))
   local_album.wait(lambda:not any(f['status'] in ('queued','processing') for f in server.uploads.batch(b)['files']),'import photo')
   for attempt in range(8):
    try:
     server.admin.import_finish(b,{'photos':[{'id':f'imp-{n}','members':['anna'],'pet':False}]})
     break
    except FileExistsError:
     if attempt==7:raise
     time.sleep(.05)

  code,unpaged,_=api('GET','/api/admin/imports',cookie=cookie)
  self.assertEqual(code,200)
  self.assertEqual(len(unpaged['imports']),3)
  self.assertNotIn('total',unpaged)
  self.assertNotIn('hasMore',unpaged)

  code,page1,_=api('GET','/api/admin/imports?limit=2&offset=0',cookie=cookie)
  self.assertEqual((code,len(page1['imports']),page1['total'],page1['hasMore'],page1['nextOffset']),(200,2,3,True,2))
  code,page2,_=api('GET','/api/admin/imports?limit=2&offset=2',cookie=cookie)
  self.assertEqual((code,len(page2['imports']),page2['total'],page2['hasMore'],page2['nextOffset']),(200,1,3,False,3))
  self.assertEqual([x['batch'] for x in page1['imports']+page2['imports']],[x['batch'] for x in unpaged['imports']])

  for bad_q in ('limit=0','limit=201','offset=-1','limit=abc'):
   self.assertEqual(api('GET','/api/admin/imports?'+bad_q,cookie=cookie)[0],400,bad_q)


class LSHAndCatalogProjectionTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);self.web=self.root/'web'
  (self.web/'assets').mkdir(parents=True);(self.web/'media').mkdir()
  (self.web/'media/a.jpg').write_bytes(local_album.picture(1,'2025-07-10T10:00:00'))
  (self.web/'media/b.jpg').write_bytes(local_album.picture(2,'2025-07-10T10:00:04'))
  outer=[[0.0,0.0],[10.0,0.0],[10.0,10.0],[0.0,10.0],[0.0,0.0]]
  hole=[[3.0,3.0],[7.0,3.0],[7.0,7.0],[3.0,7.0],[3.0,3.0]]
  (self.web/'world.json').write_text(json.dumps({'features':[
   {'properties':{'name':'Ringland'},'geometry':{'type':'Polygon','coordinates':[outer,hole]}},
   {'properties':{'name':'Isleland'},'geometry':{'type':'MultiPolygon','coordinates':[[[[20.0,20.0],[22.0,20.0],[22.0,22.0],[20.0,22.0],[20.0,20.0]]]]}}
  ]}),encoding='utf-8')
  ev1={'id':'trip-one','title':'Harbour Trip','place':'Lantern Bay','kind':'trip','start':'2025-07-10','end':'2025-07-12','cover':'p-one',
       'photos':[{'id':'p-one','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2025-07-10T10:00:00','country':'Ringland','people':['Anna']},
                 {'id':'p-two','src':'/media/b.jpg','preview':'/media/b.jpg','thumb':'/media/b.jpg','date':'2025-07-10T10:00:04','country':'Ringland','people':['Anna']}]}
  ev2={'id':'day-two','title':'Garden Afternoon','place':'Hometown','kind':'day','start':'2025-08-03','end':'2025-08-03','cover':'p-three',
       'photos':[{'id':'p-three','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2025-08-03T15:00:00','country':'Isleland','people':['Ben']}]}
  (self.web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8')
  (self.web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':'2025','url':'/assets/year-2025.json'}]}),encoding='utf-8')
  (self.web/'assets/year-2025.json').write_text(json.dumps({'events':[ev1,ev2]}),encoding='utf-8')
 def tearDown(self):
  self.tmp.cleanup()

 @staticmethod
 def _flip_bits(base_int,positions,hex_len):
  val=base_int
  for bit in positions:val^=(1<<bit)
  return f'{val:0{hex_len}x}'

 def test_nine_band_lsh_and_spatial_bboxes_match_exact_scan(self):
  store=u.UploadStore(self.web,self.root/'lsh.sqlite3',lambda p:{'suspected':False,'reason':''},False)
  self.addCleanup(store.close)
  store.rebuild_index()

  base64=0x0123456789abcdef
  base256=int('0123456789abcdef'*4,16)
  rgb=[100]*768
  cases64={'d0':[],'d5':[0,7,14,21,28],'d8':[0,7,14,21,28,35,42,49],'d9':[0,7,14,21,28,35,42,49,56],'d16':list(range(0,64,4))}
  cases256={'w0':[],'w5':[0,28,56,84,112],'w8':[0,28,56,84,112,140,168,196],
            'w9':[0,28,56,84,112,140,168,196,224],'w16':[0,1,28,29,56,57,84,85,112,113,140,141,168,169,196,197]}
  with store.connect() as con:
   for name,bits in cases64.items():
    fp={'id':'arch-'+name,'hash':self._flip_bits(base64,bits,16),'rgb':rgb,'ratio':1.5,'pixels':'p-'+name}
    con.execute('INSERT INTO photo_fingerprints VALUES(?,?,?)',('arch-'+name,'sha-'+name,json.dumps(fp)))
    con.execute('INSERT INTO removed_photos VALUES(?,?,?,?)',('rem-'+name,'sha-'+name,json.dumps(fp),'2026-01-01'))
   for name,bits in cases256.items():
    fp={'id':'arch-'+name,'hash':self._flip_bits(base256,bits,64),'rgb':rgb,'ratio':1.5,'pixels':'p-'+name}
    con.execute('INSERT INTO photo_fingerprints VALUES(?,?,?)',('arch-'+name,'sha-'+name,json.dumps(fp)))
    con.execute('INSERT INTO removed_photos VALUES(?,?,?,?)',('rem-'+name,'sha-'+name,json.dumps(fp),'2026-01-01'))
  store.match_hashes=None
  active={f'arch-{k}' for k in (*cases64,*cases256)}
  row={'id':'probe-id','batch':'probe-batch'}

  q64={'hash':f'{base64:016x}','rgb':rgb,'ratio':1.5,'pixels':'query-64'}
  self.assertEqual(store.match_candidates(q64,row,active,indexed=True),store.match_candidates(q64,row,active,indexed=False))
  self.assertEqual({m['id'] for _,m in store.match_candidates(q64,row,active,indexed=True)},{'arch-d0','arch-d5','arch-d8'})

  q256={'hash':f'{base256:064x}','rgb':rgb,'ratio':1.5,'pixels':'query-256'}
  self.assertEqual(store.match_candidates(q256,row,active,indexed=True),store.match_candidates(q256,row,active,indexed=False))
  self.assertEqual({m['id'] for _,m in store.match_candidates(q256,row,active,indexed=True)},{'arch-w0','arch-w5','arch-w8'})

  late_fp={'hash':self._flip_bits(base64,[1,8,15,22,29,36,43,57],16),'rgb':rgb,'ratio':1.5,'pixels':'p-late'}
  with store.connect() as con:
   con.execute("INSERT INTO upload_files VALUES('late01','b1','u1','a.jpg','sha','published',?)",
               (json.dumps({'fingerprint':late_fp,'thumb':'/api/upload-media/late01/thumb'}),))
  self.assertEqual(store.match_candidates(q64,row,active,indexed=True),store.match_candidates(q64,row,active,indexed=False))
  self.assertIn('late01',{m['id'] for _,m in store.match_candidates(q64,row,active,indexed=True)})
  store.match_hashes[1].pop('late01',None)
  self.assertNotIn('late01',{m['id'] for _,m in store.match_candidates(q64,row,active,indexed=True)})

  for bits,expect in (([],True),([0,7,14,21,28],True),([0,7,14,21,28,35,42,49],True),([0,1,2,3,4,5,6,8,9],False)):
   probe={'hash':self._flip_bits(base64,bits,16),'rgb':rgb,'ratio':1.5,'pixels':'miss'}
   self.assertEqual(store.removed_match(probe) is not None,expect,bits)
  for bits,expect in (([],True),([0,28,56,84,112,140,168,196],True),([0,1,2,3,4,5,6,7,28],False)):
   probe={'hash':self._flip_bits(base256,bits,64),'rgb':rgb,'ratio':1.5,'pixels':'miss-256'}
   self.assertEqual(store.removed_match(probe) is not None,expect,bits)

  # Country polygon + hole bbox pre-filtering and near_events / auto_groups spatial bbox filtering.
  self.assertEqual(store.country({'lat':1.5,'lon':1.5}),'Ringland')
  self.assertEqual(store.country({'lat':5.0,'lon':5.0}),'')
  self.assertEqual(store.country({'lat':-0.08,'lon':1.5}),'Ringland')
  self.assertEqual(store.country({'lat':21.0,'lon':21.0}),'Isleland')
  self.assertEqual(store.country({'lat':-15.0,'lon':-15.0}),'')

  with store.connect() as con:
   for eid,lat,lon in (('near-a',41.15,-8.61),('far-b',48.85,2.35)):
    ev={'id':eid,'title':eid,'place':'','kind':'day','start':'2025-07-18','end':'2025-07-18',
        'photos':[{'id':'p-'+eid,'date':'2025-07-18T10:00:00','lat':lat,'lon':lon}]}
    con.execute('INSERT INTO upload_events VALUES(?,?)',(eid,json.dumps(ev)))
  candidates,nearest=store.near_events({'date':'2025-07-18T12:00:00','lat':41.18,'lon':-8.60},store.events())
  self.assertEqual(([h['id'] for h in candidates],nearest[1]['id']),(['near-a'],'near-a'))
  files=[
   {'id':'f1','date':'2025-08-01T10:00:00','lat':1.50,'lon':1.50,'people':['Anna']},
   {'id':'f2','date':'2025-08-01T10:20:00','lat':1.58,'lon':1.55,'people':['Anna']},
   {'id':'f3','date':'2025-08-01T10:25:00','lat':21.0,'lon':21.0,'people':['Anna']},
  ]
  self.assertEqual([g['photoIds'] for g in store.auto_groups(files,'batchtag1',rules=([],60,120,False))],[['f1','f2'],['f3']])

 def test_o1_fingerprint_scoped_rounds_and_projection_cache_invalidation(self):
  import io,time
  from contextlib import closing
  from unittest.mock import patch
  from hosting import cover_rounds,processing,series_rounds,shared_edits

  db_path=self.root/'cache.sqlite3'
  server=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost'},uploads=True)
  server.uploads.ocr_function=lambda p:{'suspected':False,'reason':''};server.uploads.available=True
  thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.addCleanup(lambda:(server.shutdown(),server.server_close(),server.uploads.close(),thread.join()))
  port=server.server_address[1]
  admin=server.admin;store=server.store;uploads=server.uploads
  local_album.wait(lambda:uploads.index_ready,'index ready')

  def call(path,payload=None):
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=20)
   try:
    headers={'Content-Type':'application/json'} if payload is not None else {}
    if path.startswith('/api/admin/events/'):headers['Cookie']=admin_cookie(server)
    body=json.dumps(payload).encode('utf-8') if payload is not None else None
    con.request('POST' if payload is not None else 'GET',path,body=body,headers=headers)
    r=con.getresponse();return r.status,json.loads(r.read())
   finally:con.close()

  self.assertFalse(any(k.startswith('revision.') for k in store.site_settings()))
  queries=[]
  with closing(store.connect()) as con:
   rev_before=int(con.execute("SELECT value FROM settings WHERE key='revision.uploads'").fetchone()[0])
   con.set_trace_callback(queries.append)
   fp0=admin.fingerprint(con)
   scope=(frozenset({'trip-one'}),frozenset({'p-one','p-two'}))
   scoped_before=admin.cover_stamp(con,scope)
  self.assertFalse(any('sum(length(' in q.lower() for q in queries),queries)

  b=uploads.create({'title':'Extra Walk'})['id']
  raw=local_album.picture(17,'2025-09-01T12:00:00')
  ans=uploads.receive(b,'u17','u17.jpg',io.BytesIO(raw),len(raw))
  local_album.wait(lambda:not any(f['status'] in ('queued','processing') for f in uploads.batch(b)['files']),'upload')
  pub=uploads.publish(b,{'photos':[{'id':ans['id'],'members':['anna'],'date':'2025-09-01'}]})
  with closing(store.connect()) as con:
   rev_after=int(con.execute("SELECT value FROM settings WHERE key='revision.uploads'").fetchone()[0])
  self.assertGreater(rev_after,rev_before)
  self.assertNotEqual(admin.fingerprint(),fp0)

  # Title edit invalidates year & trips projections immediately, while scoped cover_stamp stays invariant.
  with closing(store.connect()) as con:
   scoped_before=admin.cover_stamp(con,scope)
  self.assertEqual(next(e for e in call('/api/library/year/2025')[1]['events'] if e['id']=='trip-one')['title'],'Harbour Trip')
  self.assertEqual(call('/api/admin/events/trip-one',{'revision':0,'title':'Harbour Sail'})[0],200)
  with closing(store.connect()) as con:
   self.assertEqual(admin.cover_stamp(con,scope),scoped_before)
  self.assertEqual(next(e for e in call('/api/library/year/2025')[1]['events'] if e['id']=='trip-one')['title'],'Harbour Sail')
  self.assertEqual(call('/api/library/trips')[1]['events'][0]['title'],'Harbour Sail')

  # Hide, restore, rotation, cover vote, stack, face naming, and permanent delete each invalidate immediately.
  lib_count=call('/api/library')[1]['totalPhotos']
  self.assertEqual(call('/api/admin/events/trip-one',{'revision':1,'hiddenPhotos':['p-two']})[0],200)
  with closing(store.connect()) as con:
   self.assertNotEqual(admin.cover_stamp(con,scope),scoped_before)
  self.assertEqual(call('/api/library')[1]['totalPhotos'],lib_count-1)
  self.assertEqual([p['id'] for p in call('/api/library/trips')[1]['events'][0]['photos']],['p-one'])
  admin.restore('p-two')
  self.assertEqual(call('/api/library')[1]['totalPhotos'],lib_count)
  self.assertEqual(len(call('/api/library/trips')[1]['events'][0]['photos']),2)

  admin.turns.save({'photo':'p-one','turn':1,'before':0})
  self.assertIn('/api/rotated/p-one/1/',json.dumps(call('/api/library/year/2025')[1]))
  with closing(store.connect()) as con,con:
   con.execute("INSERT INTO event_cover_vote(event,photo,delta,actor) VALUES('trip-one','p-two','[]','tester')")
  self.assertEqual(next(e for e in call('/api/library/trips')[1]['events'] if e['id']=='trip-one')['cover'],'p-two')
  with closing(store.connect()) as con,con:
   con.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch,members) VALUES('st-1','trip-one','p-one','p-two','manual','[\"p-one\",\"p-two\"]')")
  self.assertEqual(call('/api/library/trips')[1]['events'][0]['stacks'][0]['id'],'st-1')
  with closing(store.connect()) as con,con:
   con.execute("INSERT INTO person_choice VALUES(1,'p-three','confirm','anna',1,'tester','2026-01-01','')")
  self.assertIn('Anna',next(e for e in call('/api/library/year/2025')[1]['events'] if e['id']=='day-two')['photos'][0]['people'])
  self.assertEqual(call('/api/admin/events/'+pub['eventId'],{'revision':0,'hiddenPhotos':['upload-'+ans['id']]})[0],200)
  admin.delete('upload-'+ans['id'],'upload-'+ans['id'])
  self.assertEqual(call('/api/library')[1]['totalPhotos'],lib_count-1)

  # Scoped Covers and Series index-new restrict evaluation to scoped events.
  with closing(store.connect()) as con,con:
   con.execute('BEGIN')
   ep=processing.epoch(con)
   job_id=processing.enqueue(con,'index-new','covers','test-scoped-covers','v1',['p-one','p-two'])
  part=processing.Portion(job_id,'covers','v1',0,time.monotonic()+60,('p-one','p-two'),ep,'tok',(),'index-new','test-scoped-covers',True,scope)
  seen_events=[]
  orig_collect=cover_rounds.evidence.collect
  def spy_collect(a,db,evs,*rest,**kw):
   seen_events.extend(e['id'] for e in evs)
   return orig_collect(a,db,evs,*rest,**kw)
  with patch.object(cover_rounds.evidence,'collect',side_effect=spy_collect):
   cover_rounds.Covers(admin)(part)
  self.assertEqual(seen_events,['trip-one'])

  seen_fp_groups=[]
  orig_efp=uploads.event_fingerprints
  def spy_efp(items):
   seen_fp_groups.append(tuple(p['id'] for p in items))
   return orig_efp(items)
  series_part=processing.Portion(job_id,'series','v1',0,time.monotonic()+60,('p-one','p-two'),ep,'tok',(),'index-new','test-scoped-series',True,scope)
  with patch.object(uploads,'event_fingerprints',side_effect=spy_efp):
   series_rounds.Series(admin)(series_part)
  self.assertTrue(all(set(group)<={'p-one','p-two'} for group in seen_fp_groups),seen_fp_groups)

  # Warm cached projection bytes skip rebuilding entirely (0 builder calls) and serve fast in O(1).
  builds=[]
  def build():
   builds.append(1)
   return {'events':admin.public_year([e for e in uploads.events() if e['start'][:4]=='2025'])}
  first_bytes=admin.cached_projection_bytes(('year','2025'),build)
  self.assertEqual(len(builds),1)
  t0=time.perf_counter()
  for _ in range(50):
   self.assertEqual(admin.cached_projection_bytes(('year','2025'),build),first_bytes)
  self.assertEqual(len(builds),1)
  self.assertLess((time.perf_counter()-t0)*1000/50,15.0)

 def test_slow_sockets_and_header_deadline_never_stall_concurrent_requests_or_lsh_deletes(self):
  import socket,time
  from hosting import shared_edits
  db_path=self.root/'slow.sqlite3'
  orig_hdr=shared_edits.Handler.header_timeout
  shared_edits.Handler.header_timeout=0.3
  self.addCleanup(lambda:setattr(shared_edits.Handler,'header_timeout',orig_hdr))
  server=shared_edits.serve(self.web,db_path,0,hosts={'127.0.0.1','localhost'},uploads=True)
  thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.addCleanup(lambda:(server.shutdown(),server.server_close(),server.uploads.close(),thread.join()))
  port=server.server_address[1]

  # 1. Open 72 stalled connections (>64!) simultaneously and verify normal requests still answer promptly.
  slow=[]
  try:
   for _ in range(72):
    s=socket.create_connection(('127.0.0.1',port),timeout=5)
    s.sendall(b'G')
    slow.append(s)
   t0=time.perf_counter()
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=5)
   try:
    con.request('GET','/api/health')
    r=con.getresponse();body=json.loads(r.read())
    self.assertEqual((r.status,body['ok']),(200,True))
   finally:con.close()
   self.assertLess(time.perf_counter()-t0,2.0)

   # 2. A slowloris trickle (1 byte every 0.11s, faster than 0.3s per-byte idle but >0.3s total) is cut off.
   trickle=socket.create_connection(('127.0.0.1',port),timeout=3)
   try:
    for b in (b'G',b'E',b'T',b' ',b'/'):
     try:trickle.sendall(b)
     except OSError:break
     time.sleep(0.11)
    trickle.settimeout(1.0)
    try:rest=trickle.recv(64)
    except OSError:rest=b''
    self.assertEqual(rest,b'')
   finally:trickle.close()
  finally:
   for s in slow:
    try:s.close()
    except OSError:pass

  # 3. Concurrent _BandHashDict mutations + candidates() never raise RuntimeError during iteration.
  d=u._BandHashDict()
  for i in range(64):d.add_hex(f'k{i}',f'{i:016x}')
  errors=[]
  def reader():
   try:
    for i in range(400):d.candidates(i,u.MATCH_BITS)
   except BaseException as exc:errors.append(exc)
  def writer():
   try:
    for i in range(400):
     d.add_hex(f'w{i%16}',f'{(i*7):016x}')
     d.pop(f'w{(i+3)%16}',None)
   except BaseException as exc:errors.append(exc)
  threads=[threading.Thread(target=fn) for fn in (reader,reader,writer,writer)]
  for t in threads:t.start()
  for t in threads:t.join(timeout=10)
  self.assertEqual(errors,[])

if __name__=='__main__':unittest.main()
