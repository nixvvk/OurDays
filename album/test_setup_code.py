"""The one-time setup code of a new album (hosting/setup_code.py): who can become the first administrator, and when
the code stops working for good."""
import concurrent.futures,http.client,io,json,tempfile,threading,unittest
from pathlib import Path
import hosting.uploads as u
import home_album
import test_pages_once  # the pages are built once in each process

FAMILY=home_album.ROOT/'fixtures/lantern-bay-family.json'


class SetupCodeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.folder=Path(self.tmp.name)/'album';self.servers=[]
  members,aliases=u.MEMBERS,u.ALIASES;self.addCleanup(lambda:(setattr(u,'MEMBERS',members),setattr(u,'ALIASES',aliases)))
 def tearDown(self):
  for server,thread in self.servers:self.stop(server,thread)
  self.tmp.cleanup()
 def start(self,family=FAMILY):
  server,facts=home_album.build(self.folder,family,port=0,this_computer_only=True,document_check=lambda path:{'suspected':False,'reason':''})
  thread=threading.Thread(target=server.serve_forever,args=(.02,),daemon=True);thread.start();self.servers.append((server,thread));return server,facts
 def stop(self,server,thread):
  server.shutdown();server.server_close();server.uploads.close();thread.join()
 def get(self,server,path):
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.request('GET',path);r=con.getresponse();return r.status,r.read()
  finally:con.close()
 def post(self,server,path,payload,**headers):
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  headers={'Content-Type':'application/json','Origin':f'http://127.0.0.1:{server.server_address[1]}',**headers}
  try:
   con.request('POST',path,json.dumps(payload),headers);r=con.getresponse();return r.status,json.loads(r.read()),r.getheader('Set-Cookie','')
  finally:con.close()
 def session(self,server):return json.loads(self.get(server,'/api/admin/session')[1])
 def terminal(self,*args,typed=''):
  import subprocess,sys
  return subprocess.run([sys.executable,'-B','hosting/shared_edits.py',*args,'--db',str(self.folder/'album.sqlite3')],input=typed,capture_output=True,text=True,encoding='utf-8',cwd=home_album.ROOT)

 def test_a_setup_code_makes_the_first_administrator_once(self):
  from unittest.mock import patch
  server,_=self.start();first={'name':'Mum','password':'made-up password 1'}
  # Only a start that somebody can read makes a code: build() alone, as the automatic start uses it, does not.
  self.assertFalse(self.session(server).get('setup',False));self.assertEqual(self.post(server,'/api/admin/setup',{'code':'',**first})[0],404)
  old=server.admin.setup.make();code=server.admin.setup.make()
  self.assertRegex(code,r'^\d{4} \d{4}$')
  self.assertEqual({k:self.session(server)[k] for k in ('setup','configured','authenticated')},{'setup':True,'configured':False,'authenticated':False})
  self.assertNotIn(code.replace(' ',''),json.dumps(self.session(server)))
  with patch('time.sleep'):
   if old!=code:self.assertEqual(self.post(server,'/api/admin/setup',{'code':old,**first})[0],403,'the code of an earlier start')
   for wrong in ('',None,12345678,'not a code'):self.assertEqual(self.post(server,'/api/admin/setup',{'code':wrong,**first})[0],403,wrong)
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,**first},Origin='http://elsewhere.invalid')[0],403)
  # A name or password that does not fit leaves the code usable and makes nobody.
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,'name':'Mum','password':'short'})[0],400)
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,'name':'<b>','password':'made-up password 1'})[0],400)
  self.assertEqual(server.admin.accounts(),[])
  status,body,cookie=self.post(server,'/api/admin/setup',{'code':code.replace(' ',''),**first})
  self.assertEqual((status,body),(200,{'ok':True}));self.assertIn('HttpOnly',cookie);self.assertIn('SameSite=Strict',cookie)
  con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
  try:
   con.request('GET','/api/admin/session',headers={'Cookie':cookie.split(';')[0]});seen=json.loads(con.getresponse().read())
  finally:con.close()
  self.assertEqual((seen['authenticated'],seen['name'],'setup' in seen,seen['configured']),(True,'Mum',False,True))
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,'name':'Dad','password':'made-up password 2'})[0],404,'a used code')
  self.assertEqual([a['name'] for a in server.admin.accounts()],['Mum'])
  self.assertEqual(self.post(server,'/api/admin/login',first)[0],200)
  self.assertIsNone(server.admin.setup.make())
  # With every administrator removed in the terminal the code still does not come back, also after a restart.
  self.assertEqual(self.terminal('remove-admin','Mum').returncode,0);self.assertEqual(server.admin.accounts(),[])
  self.assertIsNone(server.admin.setup.make());self.assertFalse(self.session(server).get('setup',False))
  self.stop(*self.servers.pop());server,_=self.start();self.assertIsNone(server.admin.setup.make())

 def test_ten_wrong_tries_cancel_the_setup_code_and_a_restart_makes_a_new_one(self):
  from unittest.mock import patch
  server,_=self.start();code=server.admin.setup.make();digits=code.replace(' ','');wrong=('1' if digits[0]!='1' else '2')+digits[1:]
  who={'name':'Mum','password':'made-up password 1'}
  with patch('time.sleep'):
   with concurrent.futures.ThreadPoolExecutor(5) as pool:replies=list(pool.map(lambda _:self.post(server,'/api/admin/setup',{'code':wrong,**who}),range(10)))
  self.assertEqual([r[0] for r in replies],[403]*10);self.assertEqual(sum('cancelled' in r[1]['error'] for r in replies),1)
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,**who})[0],404);self.assertFalse(self.session(server).get('setup',False))
  self.assertEqual(server.admin.accounts(),[])
  self.stop(*self.servers.pop());server,_=self.start();code=server.admin.setup.make()
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,**who})[0],200)

 def test_two_people_with_the_code_make_one_administrator(self):
  server,_=self.start();code=server.admin.setup.make()
  with concurrent.futures.ThreadPoolExecutor(4) as pool:
   replies=list(pool.map(lambda name:self.post(server,'/api/admin/setup',{'code':code,'name':name,'password':'made-up password 1'})[0],('Mum','Dad','Grandma','Grandpa')))
  self.assertEqual(sorted(replies),[200,404,404,404]);self.assertEqual(len(server.admin.accounts()),1)

 def test_an_administrator_added_in_the_terminal_cancels_the_setup_code(self):
  server,_=self.start();code=server.admin.setup.make()
  done=self.terminal('add-admin','Dad',typed='made-up password 3\nmade-up password 3\n');self.assertEqual(done.returncode,0,done.stderr)
  self.assertFalse(self.session(server).get('setup',False))
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,'name':'Mum','password':'made-up password 1'})[0],404)
  self.assertEqual(self.terminal('remove-admin','Dad').returncode,0)
  self.assertEqual(self.post(server,'/api/admin/setup',{'code':code,'name':'Mum','password':'made-up password 1'})[0],404)

 def test_an_older_album_whose_administrators_were_removed_gets_no_code(self):
  server,_=self.start();server.admin.log('login');self.assertIsNone(server.admin.setup.make())

 def test_the_start_prints_a_new_setup_code_until_there_is_an_administrator(self):
  import socket,sys
  from unittest.mock import patch
  with socket.socket() as probe:probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
  arguments=['home_album.py','--folder',str(self.folder),'--family',str(FAMILY),'--this-computer-only','--port',str(port)];seen=[]
  def serve(server,*_):seen.append(server.admin.setup.open());raise KeyboardInterrupt
  def start():
   # Standard input is no terminal, as in a container: nothing is asked and the code is in the output.
   with patch.object(sys,'argv',arguments),patch('sys.stdout',io.StringIO()) as out,patch('sys.stdin',io.StringIO('')),patch('signal.signal'),patch('readers.activate'),patch('socketserver.BaseServer.serve_forever',serve):home_album.main()
   return out.getvalue()
  for _ in range(2):self.assertRegex(start(),r'Setup code: +\d{4} \d{4}\n')
  self.assertEqual(self.terminal('add-admin','Dad',typed='made-up password 3\nmade-up password 3\n').returncode,0)
  text=start();self.assertNotIn('Setup code',text);self.assertIn('administrators: Dad',text);self.assertEqual(seen,[True,True,False])

 def test_what_the_welcome_page_sends_sets_up_a_new_album(self):
  # The same requests as dist/admin-welcome.js, on an album started without a settings file; a restart keeps the answers.
  from unittest.mock import patch
  with patch.object(home_album,'SETTINGS',Path(self.tmp.name)/'config/family.json'):
   server,_=self.start(None);code=server.admin.setup.make()
   cookie=self.post(server,'/api/admin/setup',{'code':code,'name':'Mum','password':'made-up password 1'})[2].split(';')[0]
   def read(path):
    con=http.client.HTTPConnection('127.0.0.1',server.server_address[1],timeout=20)
    try:con.request('GET',path,headers={'Cookie':cookie});r=con.getresponse();self.assertEqual(r.status,200,path);return json.loads(r.read())
    finally:con.close()
   def send(path,payload):
    status,body,_=self.post(server,path,payload,Cookie=cookie);self.assertEqual(status,200,body);return body
   start=read('/api/admin/settings');self.assertEqual(start['site']['title'],start['base']['title']);self.assertEqual(start['site']['languages'],['en','uk'])
   empty_status,empty_body,_=self.post(server,'/api/admin/settings',{'title':{'en':'','uk':''}},Cookie=cookie)
   self.assertEqual((empty_status,empty_body.get('error')),(400,'Enter the album name and caption in at least one language'))
   uk_only=send('/api/admin/settings',{'title':{'en':'','uk':'Дні біля моря'}})
   self.assertEqual(uk_only['site']['title'],{'en':'Дні біля моря','uk':'Дні біля моря'})
   send('/api/admin/settings',{'title':{'en':'Seaside days','uk':'Дні біля моря'}})
   family=read('/api/admin/members');self.assertEqual(family['members'],[])
   send('/api/admin/members',{'members':[{'id':'lia','name':{'en':'Lia','uk':'Лія'},'aliases':[],'group':'family'},{'id':'rex','name':{'en':'Rex'},'aliases':[],'kind':'pet','group':'pets'}],'revision':family['revision']})
   self.assertTrue(read('/api/admin/places?q=par')['places'])
   now=read('/api/admin/homes');self.assertEqual(now['homes'],[])
   home={'homes':[{'id':'home-1','name':'Home','place':'Seaside','lat':10.0,'lon':20.0,'from':None,'until':None}],'grouping':{k:now['grouping'][k] for k in ('awayKm','bridgeKm','weeklyHomeGroups')}}
   nowhere={**home,'homes':[{**home['homes'][0],'lat':0,'lon':0.0}]}
   status,body,_=self.post(server,'/api/admin/homes/preview',nowhere,Cookie=cookie);self.assertEqual((status,'0,0' in str(body)),(400,True))
   plan=send('/api/admin/homes/preview',home);self.assertEqual(plan['moved'],0);send('/api/admin/homes/apply',{**home,'ticket':plan['ticket']})
   self.stop(*self.servers.pop());server,facts=self.start(None)
   self.assertEqual((facts['members'],facts['album']),(['Lia','Rex'],'Seaside days · Family album'))
   self.assertEqual([(h['lat'],h['lon']) for h in server.uploads.trip_settings()[0]],[(10.0,20.0)])


if __name__=='__main__':unittest.main()
