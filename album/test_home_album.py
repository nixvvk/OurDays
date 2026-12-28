"""The album for a family of its own (home_album.py): the first start from nothing, who it answers, and that it keeps
what it has when it is started again."""
import http.client,io,json,os,re,stat,tempfile,threading,unittest
from pathlib import Path
import test_kept_files  # refuses writes into kept originals from here on
import hosting.uploads as u
import home_album,local_album
import test_pages_once  # the pages are built once in each process


def admin_cookie(server):
    """A signed-in administrator's cookie for tests that are not about signing in: event edits need one."""
    import hashlib, secrets, time
    token = secrets.token_urlsafe(16)
    with server.admin.lock:
        server.admin.sessions[hashlib.sha256(token.encode()).hexdigest()] = (time.monotonic() + 3600, '')
    return 'album_admin=' + token

FAMILY=home_album.ROOT/'fixtures/lantern-bay-family.json'

def drill(root,scratch):
 # The pre-versioned fixture has an explicit, independently known selector.
 import restore_check
 marker=json.loads((root/'ALBUM-BACKUP.json').read_text(encoding='utf-8'))
 return restore_check.rehearse(root,scratch,None if 'version' in marker else '/assets/manifest.json')

class HomeAlbumTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.tmp.name)/'album';self.servers=[]
  members,aliases=u.MEMBERS,u.ALIASES;self.addCleanup(lambda:(setattr(u,'MEMBERS',members),setattr(u,'ALIASES',aliases)))
 def tearDown(self):
  for server,thread in self.servers:self.stop(server,thread)
  self.tmp.cleanup()
 def start(self,family=FAMILY,**options):
  options={'this_computer_only':True,'document_check':lambda path:{'suspected':False,'reason':''},**options}
  server,facts=home_album.build(self.folder,family,port=0,**options);thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.servers.append((server,thread));return server,facts
 def stop(self,server,thread):
  server.shutdown();server.server_close();server.uploads.close();thread.join()
 def get(self,server,path,host=None):
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.request('GET',path,headers={'Host':host} if host else {});r=con.getresponse();return r.status,r.read()
  finally:con.close()

 def test_a_placeholder_home_stops_a_new_album_but_not_one_that_is_there(self):
  raw=json.loads(FAMILY.read_text(encoding='utf-8'));raw['homes'][0].update(lat=0,lon=0)
  placeholder=Path(self.folder).parent/'placeholder.json';placeholder.write_text(json.dumps(raw),encoding='utf-8')
  with self.assertRaisesRegex(SystemExit,'0,0'):self.start(placeholder)
  self.start();self.stop(*self.servers.pop())
  self.start(placeholder)

 def test_home_addresses_are_this_computer_and_private_networks(self):
  for address in ('127.0.0.1','10.0.0.7','172.16.4.4','172.31.255.1','192.168.0.20','169.254.10.1','::1','fe80::1%en0','fd12:3456::1','::ffff:192.168.0.20'):self.assertTrue(home_album.home_address(address),address)
  for address in ('8.8.8.8','172.32.0.1','192.169.1.1','100.64.0.1','203.0.113.5','2001:db8::1','::ffff:8.8.8.8','','album.local'):self.assertFalse(home_album.home_address(address),address)

 def test_largest_trip_distance_starts(self):
  family=self.folder.parent/'fixture.json'
  raw=json.loads(FAMILY.read_text(encoding='utf-8'));raw['grouping']['awayKm']=2000
  family.write_text(json.dumps(raw),encoding='utf-8')
  service,_=self.start(family)
  self.assertEqual(service.uploads.trip_settings()[1],2000)
  import album_config
  raw['grouping']['awayKm']=2001
  with self.assertRaisesRegex(album_config.ConfigError,'2000'):album_config.Config(raw)

 def test_first_start_makes_an_empty_album_for_the_family_and_a_restart_keeps_it(self):
  sources={n:(home_album.ROOT/'dist'/n).read_bytes() for n in ('family-filter.js','locale.js','locale-data.js')}
  server,facts=self.start()
  self.assertEqual((facts['album'],facts['members'],facts['photos'],facts['events'],facts['admins'],facts['homeNetwork']),('Lantern Bay · a made-up family for import checks',['Ivy','Kit','Pip'],0,0,[],False))
  self.assertRegex(facts['address'],r'^http://127\.0\.0\.1:\d+$')
  # The family's settings are kept with the album, for its owner only, with this computer's address in place of the file's.
  kept=self.folder/'family.json';self.assertEqual(json.loads(kept.read_text(encoding='utf-8'))['server']['url'],facts['address'])
  if os.name=='posix':self.assertEqual((stat.S_IMODE(kept.stat().st_mode),stat.S_IMODE(self.folder.stat().st_mode)),(0o600,0o700))
  self.assertEqual(json.loads(FAMILY.read_text(encoding='utf-8'))['server']['url'],'http://album.local')
  self.assertEqual({n:(home_album.ROOT/'dist'/n).read_bytes() for n in sources},sources)
  # The pages are this family's; an empty album says so; the settings file and the database are not downloadable.
  status,page=self.get(server,'/');self.assertEqual(status,200);self.assertIn(b'Lantern Bay',page)
  scripts=[self.get(server,name.decode())[1] for name in re.findall(rb'src="(/assets/[^"]+\.js)"',page)];self.assertTrue(any(b'The album is empty' in script for script in scripts))
  for path in ('/upload.html','/admin.html','/tv.html','/uk.html','/favicon.ico','/favicon.svg','/api/health','/api/import/info'):self.assertEqual(self.get(server,path)[0],200,path)
  self.assertTrue(self.get(server,'/favicon.ico')[1].startswith(b'\x00\x00\x01\x00'))
  self.assertIn(b'o.',self.get(server,'/favicon.svg')[1])
  self.assertIn(b'Our Days',self.get(server,'/known-limits.txt')[1])
  guide=self.get(server,'/https-guide.txt')[1]
  self.assertNotRegex(guide,rb'http://[^\s]+/api/tls/ca')
  for path in ('/family.json','/../family.json','/album.sqlite3','/../album.sqlite3','/uploads/'):self.assertEqual(self.get(server,path)[0],404,path)
  self.assertEqual(json.loads(self.get(server,'/api/library')[1])['totalPhotos'],0)
  self.assertFalse(json.loads(self.get(server,'/api/admin/session')[1])['configured'])
  # It answers to its address, to the names in the family file and to this computer's own names; to no other site's.
  for host in ('album.local',next(iter(home_album.own_names())),'localhost'):self.assertEqual(self.get(server,'/',host)[0],200,host)
  self.assertEqual(self.get(server,'/','album.example')[0],403)
  # A photo an app sends goes into an event; an administrator is made; a restart keeps both.
  batch=server.uploads.create_import({'source':'test','library':'made-up'})['id'];content=local_album.picture(7,'2026-05-03T10:00:00',(38.1,-29.8))
  server.uploads.receive(batch,'one','one.jpg',io.BytesIO(content),len(content),u.clean_hints('one/made-up','2026-05-04T00:00:00Z'))
  local_album.wait(lambda:not any(f['status'] in ('queued','processing') for f in server.uploads.batch(batch)['files']),'the photo')
  server.admin.import_finish(batch,{'photos':[{'id':'one','members':['ivy'],'pet':False}]})
  from hosting import shared_edits
  with server.store.connect() as db:db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('ivy','Ivy',shared_edits.hash_password('made-up password 1'),shared_edits.now(),shared_edits.now()))
  # What the admin page changed is what the album goes by, also in what it prints at the start.
  with server.store.connect() as db:db.execute('INSERT INTO settings VALUES(?,?,?)',('site.title',json.dumps({'en':'Renamed Bay'}),shared_edits.now()))
  # A second album on the same port is refused before it touches the first one's folder.
  kept=(self.folder/'family.json').read_bytes(),(self.folder/'web/index.html').stat().st_mtime_ns
  with self.assertRaises(OSError):home_album.build(self.folder,FAMILY,port=server.server_address[1],this_computer_only=True)
  self.assertEqual(((self.folder/'family.json').read_bytes(),(self.folder/'web/index.html').stat().st_mtime_ns),kept)
  self.stop(*self.servers.pop());server,facts=self.start()
  self.assertEqual((facts['photos'],facts['events'],facts['admins'],facts['album']),(1,1,['Ivy'],'Renamed Bay · a made-up family for import checks'))
  self.assertTrue(json.loads(self.get(server,'/api/admin/session')[1])['configured'])
  import restore_check
  drive=Path(self.tmp.name)/'disk';drive.mkdir()
  server.backup.set_folder(str(drive));self.assertTrue(server.backup.run()['ok'])
  before=restore_check.totals(self.folder/'album.sqlite3',server.server_port)
  self.stop(*self.servers.pop())
  self.assertEqual(drill(drive/'album-backup',drive.parent),before)
  next((drive/'album-backup'/'uploads'/'images').iterdir()).unlink()
  with self.assertRaises(ValueError):drill(drive/'album-backup',drive.parent)

 def test_automatic_backup_and_private_rehearsal(self):
  import restore_check
  server,_=self.start()
  with server.store.connect() as db:
   db.execute("INSERT INTO person_birthday VALUES('ivy','2000')")
   db.execute("INSERT INTO admins VALUES('test','test','placeholder','now','now')")
   db.execute("INSERT INTO person_choice VALUES(1,'photo','later','',1,'','now','')")
   db.execute("INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES('s','e','a','b','b')")
  drive=Path(self.tmp.name)/'drive';drive.mkdir()
  keeper=server.backup;keeper.set_folder(str(drive));self.assertTrue(keeper.run()['ok'])
  root=drive/'album-backup';config=root/'private/family.json'
  self.assertEqual(config.read_bytes(),(self.folder/'family.json').read_bytes())
  self.assertEqual(self.get(server,'/private/family.json')[0],404)
  before=restore_check.totals(self.folder/'album.sqlite3',server.server_port)
  self.assertEqual([before[k] for k in ('stacks','answers','administrators','birthdays')],[1,1,1,1])
  self.stop(*self.servers.pop())
  scratch=drive.parent/'scratch';scratch.mkdir()
  self.assertEqual(drill(root,scratch),before)
  # Also run as a script under isolated Python, without an ambient import path.
  import subprocess,sys
  cmd=[sys.executable,'-I','-B',str(home_album.ROOT/'restore_check.py'),'--backup',str(root),'--scratch',str(scratch)]
  if 'version' not in json.loads((root/'ALBUM-BACKUP.json').read_text(encoding='utf-8')):
   cmd+=['--catalog','/assets/manifest.json']
  run=subprocess.run(cmd,cwd=scratch,capture_output=True,timeout=90)
  self.assertEqual(run.returncode,3 if "--catalog" in cmd else 0,run.stderr)
  self.assertEqual(json.loads(run.stdout),before)
  self.assertEqual(list(scratch.iterdir()),[])
  with self.assertRaises(ValueError):drill(root,root)
  config.write_bytes(b'{}')
  with self.assertRaises(ValueError):drill(root,scratch)
  keeper.family_path=drive/'missing.json'
  self.assertFalse(keeper.run()['ok'])

 def test_record_comparison_names_only_failed_checks(self):
  import restore_check as rc
  counts={key:1 for key in rc.COUNTS}
  response={**counts,'visibleSHA256':'a'*64,'hiddenSHA256':'b'*64}
  record={'counts':counts,'visibleSHA256':'a'*64,'hiddenSHA256':'b'*64}
  rc.compare(record,response)
  for key in rc.COUNTS:
   with self.assertRaisesRegex(rc.DrillFailure,key):rc.compare(record,{**response,key:2})
  with self.assertRaisesRegex(rc.DrillFailure,'visible photos, hidden photos') as caught:
   rc.compare(record,{**response,'visibleSHA256':'b'*64,'hiddenSHA256':'a'*64})
  self.assertNotIn('a'*64,str(caught.exception))
  with self.assertRaisesRegex(rc.DrillFailure,'stacks'):rc.compare({**record,'counts':{**counts,'stacks':True}},response)
  with self.assertRaises(rc.DrillFailure):rc.archive_choice({'version':3},None)
  with self.assertRaises(rc.DrillFailure):rc.archive_choice({'version':2,'archive':{'mode':'database'}},'/assets/other.json')
  with self.assertRaises(rc.DrillFailure):rc.archive_choice({'counts':{}},'/assets/other.json')

 def test_resume_first_start_at_each_boundary(self):
  from unittest.mock import patch
  def after(action):
   def stop(*args,**kwargs):
    action(*args,**kwargs)
    raise RuntimeError('interrupted')
   return stop
  for step,owner,method,done in (
    ('before settings',home_album,'family_for_home',False),
    ('settings saved',home_album,'family_for_home',True),
    ('before catalog',home_album,'select_catalog',False),
    ('catalog saved',home_album,'select_catalog',True),
    ('building pages',local_album,'build_pages',False),
    ('pages saved',local_album,'build_pages',True)):
   with self.subTest(step=step):
    self.folder=Path(self.tmp.name)/step
    stop=after(getattr(owner,method)) if done else RuntimeError('interrupted')
    with patch.object(owner,method,side_effect=stop):
     with self.assertRaisesRegex(RuntimeError,'interrupted'):self.start()
    _,facts=self.start()
    self.assertEqual((facts['photos'],facts['events']),(0,0))
    self.assertFalse((self.folder/'.creating-album').exists())
    self.stop(*self.servers.pop())

 def test_resume_while_writing_first_settings(self):
  self.folder.mkdir();(self.folder/'.creating-album').write_bytes(home_album.SETUP_TOKEN)
  (self.folder/'family.json.new').write_bytes(b'{')
  self.start()
  self.assertFalse((self.folder/'family.json.new').exists())

 def test_restart_after_database_creation_clears_only_the_setup_marker(self):
  self.start();self.stop(*self.servers.pop())
  marker=self.folder/'.creating-album'
  marker.write_bytes(home_album.SETUP_TOKEN)
  self.start();self.stop(*self.servers.pop())
  self.assertFalse(marker.exists())
  marker.write_bytes(b'other')
  self.start()
  self.assertEqual(marker.read_bytes(),b'other')

 def test_missing_first_catalog_cannot_admit_existing_media_or_another_catalog(self):
  self.folder.mkdir();(self.folder/'.creating-album').write_bytes(home_album.SETUP_TOKEN)
  for relative in ('web/media/one.jpg','web/assets/years.json','web/other','unrelated'):
   item=self.folder/relative;item.parent.mkdir(parents=True,exist_ok=True);item.write_bytes(b'keep')
   with self.assertRaisesRegex(SystemExit,'already holds'):self.start()
   self.assertEqual(item.read_bytes(),b'keep');item.unlink()

 def test_retry_after_interrupted_first_page_build(self):
  from unittest.mock import patch
  with patch.object(local_album,'build_pages',side_effect=RuntimeError('interrupted')):
   with self.assertRaisesRegex(RuntimeError,'interrupted'):self.start()
  self.assertFalse((self.folder/'album.sqlite3').exists())
  path=self.folder/'web/assets/manifest.json'
  original=path.read_bytes()
  # A nonempty archive or unrelated user file must never be overwritten.
  path.write_bytes(b'{"schema": 2, "years": [{}]}')
  with self.assertRaisesRegex(SystemExit,'already holds'):self.start()
  self.assertIn(b'[{}]',path.read_bytes())
  path.write_bytes(original)
  other=self.folder/'personal.txt';other.write_bytes(b'keep')
  with self.assertRaisesRegex(SystemExit,'already holds'):self.start()
  self.assertEqual(other.read_bytes(),b'keep');other.unlink()
  _,facts=self.start()
  self.assertEqual((facts['photos'],facts['events']),(0,0))
  self.assertFalse((self.folder/'.creating-album').exists())
  self.assertEqual(path.read_bytes(),original)

 def test_page_rebuild_retains_the_verified_choice_on_restart(self):
  server,_=self.start();self.stop(*self.servers.pop())
  web=self.folder/'web'
  path=web/'assets/shelf.json'
  (web/'assets/manifest.json').rename(path)
  server,_=self.start(catalog='/assets/shelf.json')
  self.stop(*self.servers.pop())
  self.start()
  for name in ('index.html','uk.html'):
   self.assertIn('data-album-url="/assets/shelf.json"',(web/name).read_text(encoding='utf-8'))
  self.assertFalse((web/'assets/manifest.json').exists())
  self.stop(*self.servers.pop())
  path.unlink()
  with self.assertRaises(SystemExit):self.start()
  self.assertFalse((web/'assets/manifest.json').exists())

 def test_catalog_must_be_inside_assets_and_all_years_must_match(self):
  import restore_check as rc
  web=self.folder/'web';(web/'assets').mkdir(parents=True)
  master=web/'assets/book.json';year=web/'assets/spring.json'
  master.write_text('{"years":[{"url":"/assets/spring.json"}]}',encoding='utf-8')
  year.write_text('{"events":[]}',encoding='utf-8')
  archive={'mode':'files','path':'/assets/book.json','sha256':rc.digest(master),'years':{'/assets/spring.json':rc.digest(year)}}
  self.assertEqual(rc.check_catalog(web,archive,False,False),archive['path'])
  for link in ('/assets/../book.json','/assets/a"b.json','/assets/a:b.json','/assets/absent.json','/outside.json'):
   with self.assertRaises(rc.DrillFailure):rc.check_catalog(web,{**archive,'path':link},False,True)
  with self.assertRaisesRegex(rc.DrillFailure,'mode'):rc.check_catalog(web,archive,True,False)
  with self.assertRaisesRegex(rc.DrillFailure,'Year'):rc.check_catalog(web,{**archive,'years':{}},False,False)
  year.write_text('{"events":{}}',encoding='utf-8')
  with self.assertRaisesRegex(rc.DrillFailure,'Year'):rc.check_catalog(web,archive,False,False)
  master.write_text('{"years":[]}',encoding='utf-8')
  with self.assertRaisesRegex(rc.DrillFailure,'Catalog'):rc.check_catalog(web,archive,False,False)

 def test_tv_launcher_head_matches_get_without_a_body(self):
  import socket
  # Read the wire bytes. HTTPResponse.read() masks any stray body on HEAD.
  def probe(server,path='/tv.html',headers=None):
   with socket.create_connection(('127.0.0.1',server.server_port),timeout=10) as conn:
    request=f'HEAD {path} HTTP/1.1\r\n{headers or "Host: localhost"}\r\nConnection: close\r\n\r\n'
    conn.sendall(request.encode('ascii'))
    with conn.makefile('rb') as stream:raw=stream.read()
   head,separator,body=raw.partition(b'\r\n\r\n')
   self.assertTrue(separator)
   self.assertEqual(body,b'')
   status,*fields=head.decode('iso-8859-1').split('\r\n')
   return int(status.split()[1]),dict(line.split(': ',1) for line in fields)
  server,_=self.start()
  status,page=self.get(server,'/tv.html')
  self.assertEqual(status,200)
  status,fields=probe(server)
  self.assertEqual(status,200)
  self.assertEqual(fields['Content-Type'],'text/html; charset=utf-8')
  self.assertEqual(fields['Content-Length'],str(len(page)))
  self.assertEqual(fields['Cache-Control'],'no-store')
  self.assertEqual(probe(server,headers='Host: other.invalid')[0],403)
  for path in ('/api/library','/api/admin/session','/media/example.jpg','/admin.html'):
   self.assertEqual(probe(server,path)[0],501)
  (self.folder/'web/tv.html').unlink()
  self.assertEqual(probe(server)[0],404)
  self.stop(*self.servers.pop())
  proxy,_=self.start(proxy_url='https://pictures.example.org',this_computer_only=False)
  forwarded='Host: pictures.example.org\r\nX-Forwarded-Proto: https\r\nX-Forwarded-For: '
  self.assertEqual(probe(proxy,headers=forwarded+'192.168.10.8')[0],200)
  self.assertEqual(probe(proxy,headers=forwarded+'203.0.113.1')[0],403)
  self.assertEqual(probe(proxy,headers='Host: pictures.example.org')[0],403)

 def test_proxy_address_applies_to_pages_import_admin_and_tv(self):
  from hosting import shared_edits
  name='pictures.example.org'
  url='https://'+name
  family=json.loads(FAMILY.read_text(encoding='utf-8'))
  family['server']['otherHosts']=['second.example.org']
  source=self.folder.parent/'input.json'
  source.write_text(json.dumps(family),encoding='utf-8')
  server,facts=self.start(source,proxy_url=url+':443',this_computer_only=False)
  self.assertEqual(server.server_address[0],'127.0.0.1')
  self.assertEqual([facts[k] for k in ('address','numbers','here')],[url]*3)
  settings=json.loads((self.folder/'family.json').read_text(encoding='utf-8'))
  self.assertEqual(settings['server'],{'url':url,'host':name,'otherHosts':['second.example.org']})
  self.assertIn(url+'/tv.html',(self.folder/'web/https-guide.txt').read_text(encoding='utf-8'))
  forwarded={'Host':name,'X-Forwarded-Proto':'https','X-Forwarded-For':'192.168.10.8'}
  def call(path,headers=forwarded,payload=None):
   conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=10)
   try:
    conn.request('POST' if payload else 'GET',path,payload,headers)
    response=conn.getresponse()
    return response.status,response.read(),response.getheader('Set-Cookie','')
   finally:conn.close()
  for path in ('/','/admin.html','/upload.html','/tv.html','/api/health','/api/import/info'):
   self.assertEqual(call(path)[0],200,path)
   for invalid in ({},{'Host':name},forwarded|{'Host':'album.local'},forwarded|{'Host':name+':8765'},
                   forwarded|{'Origin':'http://'+name},forwarded|{'Origin':'https://elsewhere.invalid'},
                   forwarded|{'X-Forwarded-For':'203.0.113.1'},forwarded|{'X-Forwarded-For':'127.0.0.1, 10.1.1.1'},
                   forwarded|{'X-Forwarded-Proto':'http'},forwarded|{'X-Real-IP':'192.168.10.7'},
                   forwarded|{'X-Forwarded-Host':'other.example.org'},forwarded|{'x-forwarded-for':'10.0.0.1'}):
    self.assertEqual(call(path,invalid)[0],403,(path,invalid))
  self.assertEqual(call('/',forwarded|{'Host':'second.example.org'})[0],200)
  self.assertEqual(call('/api/tls/ca')[0],404)
  self.assertIn('update',json.loads(call('/api/import/info')[1]))
  with server.store.connect() as db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('tester','Tester',shared_edits.hash_password('made-up password 1'),shared_edits.now(),shared_edits.now()))
  headers=forwarded|{'Origin':url,'Content-Type':'application/json'}
  status,_,cookie=call('/api/admin/login',headers,json.dumps({'name':'Tester','password':'made-up password 1'}))
  self.assertEqual(status,200)
  self.assertIn('; Secure',cookie)
  self.assertEqual(call('/api/admin/import/update/preview',headers,'{}')[0],401)
  self.assertFalse(home_album.proxy_request('192.168.10.9',None,url,[]))
  with self.assertRaisesRegex(SystemExit,'HTTPS'):
   home_album.build(self.folder,source,port=0,this_computer_only=True)

 def test_standalone_privileged_port_explains_the_alternatives(self):
  import sys
  from unittest.mock import patch
  with patch.object(sys,'argv',['home_album.py','--https','--address','https://pictures.local']), \
       patch('readers.activate'),patch.object(home_album,'build',side_effect=PermissionError(13,'Denied')):
   with self.assertRaisesRegex(SystemExit,'--proxy-url.*:8770'):home_album.main()
 def test_new_album_can_start_without_named_people(self):
  family=json.loads(FAMILY.read_text(encoding='utf-8'))
  family['members']=[]
  src=self.folder.parent/'empty.json'
  src.write_text(json.dumps(family),encoding='utf-8')
  server,facts=self.start(src)
  self.assertEqual(facts['members'],[])
  self.assertEqual(server.admin.members()['members'],[])
  for page in ('/','/admin.html','/tv.html','/api/settings.js'):
   self.assertEqual(self.get(server,page)[0],200,page)
  self.assertEqual(server.admin.people.state('start'),{'available':False})
  from hosting import training
  with server.store.connect() as db:
   status,rounds=training.request(server.admin,db,'',False,{})
   self.assertEqual(status,200)
   self.assertTrue(rounds['modules'])
  drive=self.folder.parent/'backup';drive.mkdir()
  server.backup.set_folder(str(drive))
  self.assertTrue(server.backup.run()['ok'])
  import restore_check
  before=restore_check.totals(self.folder/'album.sqlite3',server.server_port)
  self.stop(*self.servers.pop())
  self.assertEqual(drill(drive/'album-backup',drive.parent),before)
  server,_=self.start(src)
  info=server.name_checks.info()
  self.assertNotIn('createMembers',server.name_checks.info(secure=False))
  payload={k:info[k] for k in ('albumId','generation')}
  payload['members']=[dict(name='Demo Sky',kind='person',group='family',sourceKey='c'*64)]
  reply=server.name_checks.add_members(payload)
  self.assertEqual(server.admin.members()['members'][0]['id'],reply['members'][0]['id'])
  self.stop(*self.servers.pop())
  restarted,facts=self.start(src)
  self.assertEqual(facts['members'],['Demo Sky'])
  self.assertEqual(restarted.name_checks.add_members(payload),reply)

 def test_proxy_is_explicit_and_https_port_is_unambiguous(self):
  self.assertEqual(home_album.listener_port(None,'https://album.local',True),443)
  self.assertEqual(home_album.listener_port(None,'https://pictures.example.org:8772',True),8772)
  with self.assertRaises(ValueError):home_album.listener_port(8888,'https://album.local',True)
  for url in ('http://album.local','https://127.0.0.1','https://203.0.113.1','https://album.local:0',
              'https://x@example.org','https://a.example.org/path','https://a..org','https://example.org:90000'):
   with self.assertRaises(ValueError,msg=url):home_album.proxy_origin(url)
  for extra in ({'https':True},{'address':'http://album.local'},{'key_file':'unused'}):
   with self.assertRaises(SystemExit):self.start(proxy_url='https://pictures.example.org',**extra)
  server,_=self.start()
  con=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=6)
  try:
   con.request('GET','/api/import/info',headers={'X-Forwarded-Proto':'https','X-Forwarded-For':'10.0.0.1'})
   with con.getresponse() as response:self.assertEqual(response.status,403)
  finally:con.close()

 def test_callers_from_outside_the_home_network_get_nothing(self):
  server,_=self.start(client_check=lambda address:False)
  for path in ('/','/api/library','/api/import/info','/tv.html'):
   status,body=self.get(server,path);self.assertEqual(status,403,path);self.assertIn(b'home network only',body)

 def test_a_new_album_starts_without_a_settings_file_and_keeps_its_own(self):
  from unittest.mock import patch
  from hosting import uploads
  with patch.object(home_album,'SETTINGS',Path(self.tmp.name)/'config/family.json'):
   server,facts=self.start(None)
   self.assertEqual((facts['members'],facts['album']),([],'Our Days · Family album'))
   kept=json.loads((self.folder/'family.json').read_text(encoding='utf-8'))
   self.assertEqual((kept['members'],kept['homes'],kept['site']['title']['uk']),([],[],'Наші дні'))
   if os.name!='nt':self.assertEqual((self.folder/'family.json').stat().st_mode&0o077,0)
   for page in ('/','/admin.html','/upload.html','/tv.html'):self.assertEqual(self.get(server,page)[0],200,page)
   # What the administrator adds on the admin page stays after the next start, which finds the album's own file.
   server.admin.save_settings({'title':{'en':'Seaside days','uk':'Дні біля моря'}});server.admin.add_relative({'name':'Lia','group':'family'})
   self.stop(*self.servers.pop())
   self.assertEqual(home_album.settings_source(self.folder),self.folder/'family.json')
   _,facts=self.start(None)
   self.assertEqual((facts['members'],facts['album']),(['Lia'],'Seaside days · Family album'))

 def test_which_settings_a_start_uses(self):
  from unittest.mock import patch
  named=Path(self.tmp.name)/'named.json';config=Path(self.tmp.name)/'config.json';own=self.folder/'family.json'
  source=home_album.settings_source
  with patch.object(home_album,'SETTINGS',config):
   self.assertIsNone(source(self.folder))
   self.folder.mkdir();own.write_text('{}',encoding='utf-8');self.assertEqual(source(self.folder),own)
   config.write_text('{}',encoding='utf-8');self.assertEqual(source(self.folder),config)
   self.assertEqual(source(self.folder,named),named)  # named and missing: the start stops and says so
   # An album that lost its settings never starts with an empty family.
   config.unlink();own.unlink();(self.folder/'album.sqlite3').write_bytes(b'')
   with self.assertRaisesRegex(SystemExit,'--family FILE'):source(self.folder)
   (self.folder/'album.sqlite3').unlink()
   if os.name!='nt':
    config.symlink_to(Path(self.tmp.name)/'unplugged/family.json')
    with self.assertRaisesRegex(SystemExit,'not found'):home_album.build(self.folder/'new',None,port=0,this_computer_only=True)
    self.assertEqual(list((self.folder/'new').iterdir()),[])

 def test_a_missing_or_wrong_family_file_says_what_to_do(self):
  with self.assertRaises(SystemExit) as stop:home_album.build(self.folder,self.folder/'nobody.json',port=0,this_computer_only=True)
  self.assertIn('family.example.json',str(stop.exception))
  wrong=Path(self.tmp.name)/'wrong.json';wrong.write_text('{"site": {"title": {"en": "X"}}, "members": []}',encoding='utf-8')
  with self.assertRaises(SystemExit) as stop:home_album.build(self.folder,wrong,port=0,this_computer_only=True)
  self.assertIn(str(wrong),str(stop.exception));self.assertNotIn('album/family.json',str(stop.exception))
  # a file as some Windows editors save it, with an invisible mark at the start, is read like any other
  marked=Path(self.tmp.name)/'marked.json';marked.write_text(FAMILY.read_text(encoding='utf-8'),encoding='utf-8-sig')
  home=Path(self.tmp.name)/'marked-album';home.mkdir();home_album.family_for_home(marked,home,'http://127.0.0.1:1');self.assertTrue((home/'family.json').is_file())
  # a file saved in another encoding says how to save it
  other=Path(self.tmp.name)/'utf16.json';other.write_text('{}',encoding='utf-16')
  with self.assertRaises(SystemExit) as stop:home_album.family_for_home(other,home,'http://127.0.0.1:1')
  self.assertIn('UTF-8',str(stop.exception))
  self.assertEqual(list(self.folder.iterdir()),[],'a refused family file leaves nothing in the album folder')
  # A folder that holds something else is not turned into an album.
  other=Path(self.tmp.name)/'documents';other.mkdir();(other/'letter.txt').write_text('x',encoding='utf-8');mode=other.stat().st_mode
  with self.assertRaises(SystemExit) as stop:home_album.build(other,FAMILY,port=0,this_computer_only=True)
  self.assertIn('already holds other files',str(stop.exception));self.assertEqual(([p.name for p in other.iterdir()],other.stat().st_mode),(['letter.txt'],mode))

 def test_home_https_on_one_port_and_certificate_renewal(self):
  import ssl,hashlib,subprocess,sys
  from hosting import shared_edits
  server,facts=self.start(https=True)
  port=server.server_port;certs=self.folder/'https'
  self.assertEqual(facts['here'],f'https://127.0.0.1:{port}')
  self.assertEqual({p.name for p in certs.iterdir()},{'ca.crt','server.crt','server.key'})
  guide=(self.folder/'web/https-guide.txt').read_text(encoding='utf-8')
  self.assertIn(facts['here']+'/api/tls/ca',guide)
  self.assertIn(facts['here']+'/tv.html',guide)
  if os.name=='posix':self.assertEqual((certs/'server.key').stat().st_mode & 0o077,0)
  with server.store.connect() as db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('tester','Tester',shared_edits.hash_password('made-up password 1'),shared_edits.now(),shared_edits.now()))
  context=ssl.create_default_context(cafile=str(certs/'ca.crt'))
  def request(path,payload=None,**headers):
   c=http.client.HTTPSConnection('127.0.0.1',port,context=context,timeout=10)
   try:
    c.request('POST' if payload else 'GET',path,payload,headers)
    response=c.getresponse()
    return response.status,response.read(),response.getheader('Set-Cookie','')
   finally:c.close()
  status,public,_=request('/api/tls/ca')
  self.assertEqual((status,hashlib.sha256(public).hexdigest().upper()),(200,facts['tls']['fingerprint']))
  self.assertEqual(request('/api/health')[0],200)
  self.assertEqual(request('/api/health',Origin=f'http://127.0.0.1:{port}')[0],403)
  self.assertEqual(request('/https/server.key')[0],404)
  self.assertEqual(request('/api/tls/ca.key')[0],404)
  self.assertEqual(request('/api/health',Host='elsewhere.invalid')[0],403)
  status,_,cookie=request('/api/admin/login',json.dumps({'name':'Tester','password':'made-up password 1'}),**{'Content-Type':'application/json'})
  self.assertEqual(status,200);self.assertIn('; Secure',cookie)
  self.assertFalse(json.loads(request('/api/uploads/status')[1])['documentCheck'])
  status,body,_=request('/api/admin/ready',Cookie=cookie.split(';')[0])
  self.assertEqual(status,200)
  self.assertEqual(json.loads(body)['points'][1],{'id':'secure','state':'done'})
  import time
  self.assertGreater(server.admin.certificate_ends,time.time()+31*86400)
  for days,state in ((31,'done'),(29,'needs')):
   server.admin.certificate_ends=time.time()+days*86400
   point=json.loads(request('/api/admin/ready',Cookie=cookie.split(';')[0])[1])['points'][1]
   self.assertEqual((point['state'],'expires' in point),(state,state=='needs'))
  with self.assertRaises((OSError,http.client.HTTPException)):self.get(server,'/api/health')
  checker=[sys.executable,str(home_album.ROOT.parent/'scripts/check-install.py'),facts['here']]
  self.assertEqual(subprocess.run(checker+['--ca-file',str(certs/'ca.crt')],capture_output=True,timeout=60).returncode,0)
  self.assertNotEqual(subprocess.run(checker,capture_output=True,timeout=60).returncode,0)
  self.stop(*self.servers.pop())
  with self.assertRaisesRegex(SystemExit,'--https'):self.start()
  again,next_facts=self.start(https=True)
  self.assertEqual(next_facts['tls'],facts['tls'])
  self.stop(*self.servers.pop())
  _,renewed=self.start(https=True,renew_https=True)
  self.assertNotEqual(renewed['tls']['fingerprint'],facts['tls']['fingerprint'])
  self.assertEqual(renewed['admins'],['Tester'])

 def test_home_https_refuses_wrong_address_or_missing_tool(self):
  from unittest.mock import patch
  import home_tls
  for candidate in ('https://public.example:8770','https://127.0.0.1:99','https://8.8.8.8:8770','http://localhost:8770','https://bad\\name.local:8770'):
   with self.assertRaises(ValueError):home_tls.host_for(candidate,8770,home_album.home_address)
  self.assertEqual(home_tls.host_for('https://album.local:8770',8770,home_album.home_address),'album.local')
  with patch('home_tls.shutil.which',return_value=None):
   with self.assertRaisesRegex(SystemExit,'OpenSSL'):self.start(https=True)
  self.assertEqual(list(self.folder.iterdir()),[])

 def test_first_archive_media_and_year_json_visibility_gating(self):
  from hosting import shared_edits
  server,_=self.start()
  self.stop(*self.servers.pop())

  web=self.folder/'web'
  (web/'media/keep.jpg').write_bytes(local_album.picture(11,'2025-06-01T10:00:00'))
  (web/'media/secret.jpg').write_bytes(local_album.picture(12,'2025-06-01T10:05:00'))
  (web/'media/gone.jpg').write_bytes(local_album.picture(13,'2025-06-02T14:00:00'))
  year_payload={'events':[
   {'id':'arch-ev-1','title':'Lantern Quay','place':'Acorn Quay','kind':'day','start':'2025-06-01','end':'2025-06-01','cover':'arch-keep',
    'photos':[
     {'id':'arch-keep','src':'/media/keep.jpg','preview':'/media/keep.jpg','thumb':'/media/keep.jpg',
      'date':'2025-06-01T10:00:00','country':'Farland','place':'Acorn Quay','people':['Kit']},
     {'id':'arch-secret','src':'/media/secret.jpg','preview':'/media/secret.jpg','thumb':'/media/secret.jpg',
      'date':'2025-06-01T10:05:00','country':'Farland','place':'Secret Cove','lat':51.5123,'lon':-0.1234,'people':['Ivy']}
    ]},
   {'id':'arch-ev-2','title':'Old Draft Walk','place':'North Pier','kind':'day','start':'2025-06-02','end':'2025-06-02','cover':'arch-gone',
    'photos':[
     {'id':'arch-gone','src':'/media/gone.jpg','preview':'/media/gone.jpg','thumb':'/media/gone.jpg',
      'date':'2025-06-02T14:00:00','country':'Farland','place':'North Pier','people':['Pip']}
    ]}
  ]}
  (web/'assets/year-2025.json').write_text(json.dumps(year_payload),encoding='utf-8')
  manifest={'schema':2,'totalPhotos':3,'totalEvents':2,
            'years':[{'year':'2025','url':'/assets/year-2025.json','photos':3,'events':2,'places':{'Farland':3},'facets':{'Farland':{'kit':1,'ivy':1,'pip':1}}}]}
  (web/'assets/manifest.json').write_text(json.dumps(manifest),encoding='utf-8')

  server,_=self.start(catalog='/assets/manifest.json')
  port=server.server_port
  with server.store.connect() as db:
   db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',('ivy','Ivy',shared_edits.hash_password('made-up password 9'),shared_edits.now(),shared_edits.now()))

  def request(method,path,payload=None,headers=None):
   con=http.client.HTTPConnection('127.0.0.1',port,timeout=20)
   try:
    hdrs=dict(headers or {})
    if path.startswith('/api/admin/events/'):hdrs.setdefault('Cookie',admin_cookie(server))
    body=None
    if payload is not None:
     body=json.dumps(payload).encode('utf-8')
     hdrs['Content-Type']='application/json'
    con.request(method,path,body=body,headers=hdrs)
    r=con.getresponse()
    return r.status,dict(r.getheaders()),r.read()
   finally:
    con.close()

  # 1. While visible, first-archive media serves 200 with no-store + ETag and 304 (without Content-Length) on If-None-Match.
  st,hdrs,img=request('GET','/media/secret.jpg')
  self.assertEqual((st,hdrs.get('Cache-Control')),(200,'no-store'));self.assertGreater(len(img),100)
  secret_etag=hdrs.get('ETag');self.assertTrue(secret_etag)
  st304,hdrs304,empty=request('GET','/media/secret.jpg',headers={'If-None-Match':secret_etag})
  self.assertEqual((st304,empty,hdrs304.get('Content-Length')),(304,b'',None))
  self.assertEqual(len(json.loads(request('GET','/assets/year-2025.json')[2])['events']),2)

  # 2. Sign in as administrator, hide arch-secret, and delete arch-ev-2.
  st,login_hdrs,_=request('POST','/api/admin/login',{'name':'Ivy','password':'made-up password 9'})
  self.assertEqual(st,200)
  cookie=login_hdrs['Set-Cookie'].split(';',1)[0]
  self.assertEqual(request('POST','/api/admin/events/arch-ev-1',{'revision':0,'hiddenPhotos':['arch-secret']})[0],200)
  self.assertEqual(request('POST','/api/admin/events/arch-ev-2',{'revision':0,'deleted':True})[0],200)

  # Unauthenticated viewers immediately get 404 on hidden & deleted-event media (even with If-None-Match or altered letter case!),
  # while visible /media/keep.jpg stays 200 (no-store) and raw /assets/*.json strips hidden metadata, GPS, tags, and counts.
  self.assertEqual(request('GET','/media/secret.jpg',headers={'If-None-Match':secret_etag})[0],404)
  self.assertEqual(request('GET','/media/gone.jpg')[0],404)
  for case_path in ('/Media/secret.jpg','/media/SECRET.JPG','/Media/gone.jpg','/Media/keep.jpg','/Assets/year-2025.json','/assets/YEAR-2025.JSON','/Assets/manifest.json'):
   self.assertEqual(request('GET',case_path)[0],404,case_path)
  st_keep,keep_hdrs,_=request('GET','/media/keep.jpg')
  self.assertEqual((st_keep,keep_hdrs.get('Cache-Control')),(200,'no-store'))

  # Updating assets/year-2025.json on disk to reference a new file inside already-deleted arch-ev-2
  # (without changing any database fingerprint!) must immediately block that new media path too.
  (web/'media/newly-listed.jpg').write_bytes(local_album.picture(14,'2025-06-02T15:00:00'))
  updated_year=copy.deepcopy(year_payload) if 'copy' in globals() else json.loads(json.dumps(year_payload))
  updated_year['events'][1]['photos'].append({
   'id':'arch-newly-listed','src':'/media/newly-listed.jpg','preview':'/media/newly-listed.jpg','thumb':'/media/newly-listed.jpg',
   'date':'2025-06-02T15:00:00','country':'Farland','place':'North Pier','people':['Pip']
  })
  (web/'assets/year-2025.json').write_text(json.dumps(updated_year),encoding='utf-8')
  self.assertEqual(request('GET','/media/newly-listed.jpg')[0],404)
  (web/'assets/year-2025.json').write_text(json.dumps(year_payload),encoding='utf-8')

  st,_,year_raw=request('GET','/assets/year-2025.json')
  self.assertEqual(st,200)
  for forbidden in (b'arch-secret',b'Secret Cove',b'51.5123',b'arch-ev-2',b'arch-gone',b'hiddenPhotos'):
   self.assertNotIn(forbidden,year_raw)
  year_data=json.loads(year_raw)
  self.assertEqual([[p['id'] for p in e['photos']] for e in year_data['events']],[['arch-keep']])

  st,_,man_raw=request('GET','/assets/manifest.json')
  self.assertEqual(st,200)
  man_data=json.loads(man_raw)
  self.assertEqual((man_data['totalPhotos'],man_data['totalEvents'],man_data['years'][0]['photos'],man_data['years'][0]['events']),(1,1,1,1))
  self.assertNotIn('ivy',json.dumps(man_data['years'][0]['facets']))

  # Authenticated administrator can still review hidden first-archive photos via /api/admin/media/* and /media/*.
  st,adm_hdrs,adm_bytes=request('GET','/api/admin/media/arch-secret/full',headers={'Cookie':cookie})
  self.assertEqual((st,adm_hdrs.get('Cache-Control'),len(adm_bytes)>100),(200,'private, no-store',True))
  st,raw_hdrs,raw_bytes=request('GET','/media/secret.jpg',headers={'Cookie':cookie})
  self.assertEqual((st,raw_hdrs.get('Cache-Control'),len(raw_bytes)>100),(200,'private, no-store',True))

  # 3. Restoring arch-secret makes /media/secret.jpg and /assets/year-2025.json public again immediately.
  self.assertEqual(request('POST','/api/admin/restore',{'photo':'arch-secret'},headers={'Cookie':cookie})[0],200)
  self.assertEqual(request('GET','/media/secret.jpg')[0],200)
  self.assertIn(b'arch-secret',request('GET','/assets/year-2025.json')[2])

  # 4. Permanently deleting arch-secret keeps first-archive files on disk for backup safety, yet blocks public HTTP access.
  self.assertEqual(request('POST','/api/admin/events/arch-ev-1',{'revision':2,'hiddenPhotos':['arch-secret']})[0],200)
  st,_,del_raw=request('POST','/api/admin/delete',{'photo':'arch-secret','confirm':'arch-secret'},headers={'Cookie':cookie})
  self.assertEqual((st,json.loads(del_raw)['filesKept']),(200,True))
  self.assertTrue((web/'media/secret.jpg').is_file())
  self.assertEqual(request('GET','/media/secret.jpg')[0],404)
  self.assertNotIn(b'arch-secret',request('GET','/assets/year-2025.json')[2])

class HomeDesignTests(unittest.TestCase):
    def test_design_defaults(self):
        import album_config
        for name,expected in [(None,'christmas'),('dark','dark'),('unknown','light'),('light','light'),('christmas','christmas')]:
            data = json.loads(FAMILY.read_text(encoding='utf-8'))
            data['site']['festive'] = True
            if name is not None: data['site']['design'] = name
            site = album_config.Config(data).public()['site']
            self.assertEqual((site['design'], site['festive']), (expected, expected == 'christmas'))

    def test_themes_get_content_addresses(self):
        import hashlib, shutil, unittest.mock, refresh_static_frontend as r
        ROOT = home_album.ROOT
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'source'
            out = Path(tmp) / 'web'
            (out / 'assets').mkdir(parents=True)
            shutil.copytree(ROOT / 'dist', src / 'dist')
            (src / 'hosting').mkdir()
            shutil.copyfile(ROOT / 'hosting/agent_upload.py', src / 'hosting/agent_upload.py')
            pages = ['index.html', 'uk.html', 'upload.html', 'upload-uk.html', 'admin.html', 'admin-uk.html', 'tv.html']
            for name in pages:
                with (src / 'dist' / name).open('a', encoding='utf-8') as stream:
                    stream.write('<link rel="stylesheet" href="/theme-sample.css">')
            previous = None
            with unittest.mock.patch.multiple(r, ROOT=src, OUT=out), unittest.mock.patch('build_locales.build'):
                for content in [b'body{color:navy}', b'body{color:green}']:
                    (src / 'dist/theme-sample.css').write_bytes(content)
                    r.frontend('/assets/book.json')
                    url = '/assets/' + hashlib.sha256(content).hexdigest()[:24] + '.css'
                    for name in pages:
                        self.assertIn(url, (out / name).read_text(encoding='utf-8'))
                    self.assertEqual((out / url[1:]).read_bytes(), content)
                    if previous: self.assertFalse(previous.exists())
                    previous = out / url[1:]


class PythonVersionTests(unittest.TestCase):
 def test_launchers_reject_an_older_python_before_setup(self):
  import contextlib,runpy,sys
  from unittest.mock import patch
  root=home_album.ROOT
  with patch.object(sys,'version_info',(3,11,0)):
   with self.assertRaisesRegex(SystemExit,'This is Python 3[.]11[.] Our Days needs 3[.]12'):
    runpy.run_path(str(root/'home_album.py'))
   demo=root.parent/'scripts/try-demo.py'
   errors=io.StringIO()
   with patch.object(sys,'argv',[str(demo),'--port','0']),contextlib.redirect_stderr(errors):
    with self.assertRaises(SystemExit):
     runpy.run_path(str(demo),run_name='__main__')
   self.assertIn('Our Days needs 3.12, 3.13 or 3.14',errors.getvalue())

if __name__=='__main__':unittest.main()
