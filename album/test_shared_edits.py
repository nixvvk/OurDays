import json,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import serve,Store
class SharedEditsTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.root=Path(self.tmp.name);(self.root/'assets').mkdir();(self.root/'index.html').write_text('<html data-album-url="/assets/index.json">',encoding='utf-8');(self.root/'assets/index.json').write_text(json.dumps({'years':[{'url':'/assets/year.json'}],'eventRedirects':{'old':{'id':'event','year':'2020'}}}),encoding='utf-8');(self.root/'assets/year.json').write_text(json.dumps({'events':[{'id':'event','photos':[{'id':'photo-1'},{'id':'photo-2'}]}]}),encoding='utf-8');self.server=serve(self.root,self.root/'edits.sqlite3',0);self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start();self.url='http://127.0.0.1:'+str(self.server.server_address[1])
 def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path,payload=None,headers=None):
  req=urllib.request.Request(self.url+path,data=None if payload is None else json.dumps(payload).encode(),headers=headers or ({'Content-Type':'application/json'} if payload is not None else {}))
  try:
   with urllib.request.urlopen(req) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:return e.code,json.load(e)
 def test_public_ca_download_and_no_private_key_route(self):
  public=self.root/'public.crt';public.write_bytes(b'PUBLIC TEST CERTIFICATE')
  with patch('hosting.shared_edits.PUBLIC_CA',public):
   with urllib.request.urlopen(self.url+'/api/tls/ca') as response:
    self.assertEqual(response.read(),b'PUBLIC TEST CERTIFICATE');self.assertIn('family-album-ca.crt',response.headers['Content-Disposition'])
   self.assertEqual(self.request('/api/tls/ca.key')[0],404)
   self.assertEqual(self.request('/api/tls/ca',headers={'Host':'evil.example'})[0],403)
  with patch('hosting.shared_edits.PUBLIC_CA',self.root/'missing.crt'):self.assertEqual(self.request('/api/tls/ca')[0],404)
 def test_shared_fields_persist_across_connections(self):
  self.assertEqual(self.request('/api/events/event',{'title':'Поїздка','place':'Рим','notes':'Наш день','revision':0})[0],200);data=self.request('/api/album-edits')[1]['edits']['event'];self.assertEqual(data['notes'],'Наш день');self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['title'],'Поїздка')
 def test_assistant_client_connects_to_home_api(self):
  from hosting.agent_upload import Client
  self.assertTrue(Client(self.url).request('/api/health')['ok'])
 def test_conflict_does_not_overwrite(self):
  self.request('/api/events/event',{'notes':'A','revision':0});self.assertEqual(self.request('/api/events/event',{'notes':'B','revision':0})[0],409);self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['notes'],'A')
 def test_foreign_origin_and_host_rejected(self):
  self.assertEqual(self.request('/api/events/event',{'notes':'bad','revision':0},{'Content-Type':'application/json','Origin':'http://evil.example'})[0],403);self.assertEqual(self.request('/api/album-edits',headers={'Host':'evil.example'})[0],403)
 def test_validation_and_unknown_event(self):
  self.assertEqual(self.request('/api/events/unknown',{'title':'X','revision':0})[0],404);self.assertEqual(self.request('/api/events/event',{'title':'','revision':0})[0],400);self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['foreign-photo'],'revision':0})[0],400)
 def test_photo_removal_restore_conflict_and_reopen(self):
  status,d=self.request('/api/events/event',{'hiddenPhotos':['photo-1'],'revision':0});self.assertEqual(status,200)
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':[],'revision':0})[0],409)
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['photo-2','photo-2'],'revision':1})[0],400)
  # Restoring hidden photos moved to the password-protected admin page (test_admin.py).
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':[],'revision':1})[0],403)
  self.assertEqual(self.request('/api/events/event',{'hiddenPhotos':['photo-1','photo-2'],'revision':1})[0],200)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['event']['hiddenPhotos'],['photo-1','photo-2'])
 def test_delete_whole_event_preserves_photos_and_edits(self):
  self.assertEqual(self.request('/api/events/event',{'title':'Our trip','notes':'Keep me','hiddenPhotos':['photo-1'],'revision':0})[0],200)
  self.assertEqual(self.request('/api/events/event',{'deleted':'true','revision':1})[0],400)
  self.assertEqual(self.request('/api/events/event',{'deleted':True,'revision':1})[0],200)
  restored=Store(self.root,self.root/'edits.sqlite3').all()['event'];self.assertTrue(restored['deleted']);self.assertEqual(restored['notes'],'Keep me');self.assertEqual(restored['hiddenPhotos'],['photo-1'])
  self.assertEqual(self.request('/api/events/event',{'deleted':False,'revision':1})[0],409)
  # Bringing a removed event back is the administrator's job (admin page), not the public page's.
  status,d=self.request('/api/events/event',{'deleted':False,'revision':2});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.assertTrue(Store(self.root,self.root/'edits.sqlite3').all()['event']['deleted'])
 def test_old_id_redirect_and_redeploy_preserve_edits(self):
  self.assertEqual(self.request('/api/events/old',{'title':'Old link','revision':0})[0],200);self.assertIn('event',self.request('/api/album-edits')[1]['edits']);(self.root/'assets/index2.json').write_text((self.root/'assets/index.json').read_text(encoding='utf-8'),encoding='utf-8');(self.root/'index.html').write_text('<html data-album-url="/assets/index2.json">',encoding='utf-8');self.assertEqual(self.request('/api/events/event',{'notes':'After deploy','revision':1})[0],200)
if __name__=='__main__':unittest.main()
