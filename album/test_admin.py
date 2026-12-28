"""Core admin tests: sign-in, album edits, rotation, archive fold, and trip places."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,TRIP_PLACES,album_jpeg,checked,new_event

class AdminAlbumTests(AdminBase):
 def test_named_administrators_replace_the_shared_password(self):
  self.login();self.assertEqual(self.request('/api/admin/accounts')[1],{'me':'','shared':True,'accounts':[]})
  # the first account needs the shared password again, and a decent new password
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':'wrong'})[0],403)
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'short','current':PASSWORD})[0],400)
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'<b>','password':'long enough 1','current':PASSWORD})[0],400)
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':PASSWORD,'password':'long enough 2'})[0],400)
  status,r=self.request('/api/admin/accounts/add',{'name':' Мама ','password':'long enough 1','current':PASSWORD});self.assertEqual(status,200,r);self.assertTrue(r['signedOut'])
  # everyone is signed out, and the shared password no longer opens the page
  self.assertEqual(self.request('/api/admin/hidden')[0],401);self.assertEqual(self.request('/api/admin/session')[1]['accounts'],True)
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 1'})[0],403)
  self.assertEqual(self.request('/api/admin/login',{'name':'мама','password':'long enough 1'})[0],200);self.assertEqual(self.request('/api/admin/session')[1]['name'],'Мама')
  # a second administrator, added by the first
  self.server.admin.accounts.failures.clear()  # this test makes more wrong tries than the lockout allows
  self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 3','current':'long enough 1'})[0],400)
  status,r=self.request('/api/admin/accounts/add',{'name':'Тато','password':'long enough 3','current':'long enough 1'});self.assertEqual(status,200,r);self.assertFalse(r['signedOut']);self.assertEqual([a['name'] for a in r['accounts']],['Мама','Тато'])
  mama=self.cookie;self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],200);papa=self.cookie
  # changing a password signs that administrator's other devices out, not this one and not the other administrator
  self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],200);other=self.cookie;self.cookie=papa
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':'wrong','password':'long enough 4'})[0],403)
  self.assertEqual(self.request('/api/admin/accounts/password',{'current':'long enough 3','password':'long enough 4'})[0],200)
  self.assertEqual(self.request('/api/admin/hidden')[0],200);self.cookie=other;self.assertEqual(self.request('/api/admin/hidden')[0],401);self.cookie=mama;self.assertEqual(self.request('/api/admin/hidden')[0],200)
  self.server.admin.accounts.failures.clear()
  self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 3'})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Тато','password':'long enough 4'})[0],200)
  # the log says who acted and holds no password
  self.server.admin.accounts.failures.clear()  # this test makes more wrong tries than the lockout allows
  log=self.request('/api/admin/hidden')[1]['log'];self.assertEqual((log[0]['action'],log[0]['admin']),('login','Тато'));self.assertIn(('password-changed','Тато','Тато'),[(l['action'],l['photo'],l['admin']) for l in log]);self.assertNotIn('long enough',json.dumps(log,ensure_ascii=False))
  with self.server.store.connect() as db:self.assertTrue(all(h.startswith('pbkdf2_sha256$') and 'long enough' not in h for (h,) in db.execute('SELECT hash FROM admins')))
  # removing: needs the password, signs the removed administrator out, and the last one stays
  self.server.admin.accounts.failures.clear()  # this test makes more wrong tries than the lockout allows
  self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Мама','current':'wrong'})[0],403);self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Ніхто','current':'long enough 4'})[0],404)
  status,r=self.request('/api/admin/accounts/remove',{'name':'Мама','current':'long enough 4'});self.assertEqual(status,200,r);self.assertFalse(r['signedOut'])
  papa=self.cookie;self.cookie=mama;self.assertEqual(self.request('/api/admin/hidden')[0],401);self.cookie=papa
  self.assertEqual(self.request('/api/admin/accounts/remove',{'name':'Тато','current':'long enough 4'})[0],400);self.assertEqual(self.request('/api/admin/hidden')[0],200)
 def test_wrong_current_password_counts_towards_the_lockout(self):
  self.login()
  with patch('hosting.shared_edits.time.sleep'):
   for _ in range(5):self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':'wrong'})[0],403)
   self.assertEqual(self.request('/api/admin/accounts/add',{'name':'Мама','password':'long enough 1','current':PASSWORD})[0],429)
  self.assertEqual(self.request('/api/admin/accounts')[1]['accounts'],[])
 def test_admin_terminal_uses_two_hidden_prompts(self):
  from hosting.shared_edits import administrator_passwords
  with patch('sys.stdin') as stream,patch('getpass.getpass',side_effect=['first','second']) as prompt:
   stream.isatty.return_value=True
   self.assertEqual(administrator_passwords(),('first','second'))
   self.assertEqual(prompt.call_count,2)
   stream.readline.assert_not_called()
 def test_setup_commands_create_and_remove_administrators(self):
  import subprocess,sys
  import os
  def run(*args,text='',language='en'):
   cmd=[sys.executable,'-B','-X','utf8','hosting/shared_edits.py',*args,'--db',str(self.root/'edits.sqlite3')]
   return subprocess.run(cmd,input=text,capture_output=True,encoding='utf-8',cwd=Path(__file__).parent,
                         env=dict(os.environ,LANGUAGE=language),timeout=20)
  missing=run('add-admin','Test',text='incomplete example\n')
  self.assertNotEqual(missing.returncode,0)
  self.assertIn('Reading the password from standard input',missing.stderr)
  self.assertNotIn('incomplete example',missing.stdout+missing.stderr)
  self.assertNotIn('GetPassWarning',missing.stderr)
  self.assertIn('Зчитуємо пароль',run('add-admin','Test',language='uk').stderr)
  self.assertNotEqual(run('add-admin','Бабуся',text='short\nshort\n').returncode,0);self.assertNotEqual(run('add-admin','Бабуся',text='long enough 1\nlong enough 2\n').returncode,0)
  done=run('add-admin','Бабуся',text='long enough 1\nlong enough 1\n');self.assertEqual(done.returncode,0,done.stderr);self.assertNotIn('long enough',done.stdout+done.stderr)
  self.assertEqual(done.stderr.strip(),'Reading the password from standard input. Supply it twice, one line at a time.')
  self.assertEqual(run('list-admins').stdout.strip(),'Бабуся')
  # the running service sees the new administrator at once; the same command sets a new password
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],403);self.assertEqual(self.request('/api/admin/login',{'name':'Бабуся','password':'long enough 1'})[0],200)
  self.assertEqual(run('add-admin','бабуся',text='long enough 9\nlong enough 9\n').returncode,0);self.cookie='';self.assertEqual(self.request('/api/admin/login',{'name':'Бабуся','password':'long enough 9'})[0],200)
  # with no administrators left, the shared setup password works again
  self.assertEqual(run('remove-admin','Бабуся').returncode,0);self.assertNotEqual(run('remove-admin','Бабуся').returncode,0);self.cookie='';self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],200)
 def test_birthday_private_optional_and_compatible_with_old_editors(self):
  self.login()
  route='/api/admin/members'
  members=self.request(route)[1]['members']
  first=members[0]
  first['birthday']='2008-02-29'
  self.assertEqual(self.request(route,{'members':members})[0],200)
  for path in ('/api/settings','/api/settings.js','/api/admin/settings','/api/admin/hidden'):
   code,content=self.request(path,raw=True)
   self.assertEqual(code,200)
   self.assertNotIn(b'2008-02-29',content)
   self.assertNotIn(b'birthday',content)
  del first['birthday']
  self.assertEqual(self.request(route,{'members':members})[1]['members'][0]['birthday'],'2008-02-29')
  for invalid in ('2007-02-29','9999','20','2008-02','2008-2-9','invalid',[],False,2008,None):
   first['birthday']=invalid
   self.assertEqual(self.request(route,{'members':members})[0],400)
  self.assertEqual(self.request(route)[1]['members'][0]['birthday'],'2008-02-29')
  first['birthday']=''
  self.assertEqual(self.request(route,{'members':members})[1]['members'][0]['birthday'],'')
  self.assertEqual(self.server.store.birthdays(),{})

 def test_members_can_be_added_and_renamed_but_names_on_photos_stay(self):
  self.assertEqual(self.request('/api/admin/members')[0],401);self.assertEqual(self.request('/api/admin/members',{'members':[]})[0],401)
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']];first=members[0];old_name=first['name'][source]
  self.assertEqual(self.request('/api/admin/members',{'members':members})[1]['changed'],[])
  renamed={**first,'name':{**first['name'],source:'Тато'}};added={'id':'nora','name':{source:'Нора'},'aliases':['Anna S.']}
  status,r=self.request('/api/admin/members',{'members':[renamed,*members[1:],added]});self.assertEqual(status,200,r);self.assertEqual(r['changed'],['added: nora','changed: '+first['id']])
  saved={m['id']:m for m in r['members']};self.assertIn('Тато',saved[first['id']]['aliases']);self.assertIn(old_name,saved[first['id']]['aliases']);self.assertEqual(saved['nora']['aliases'],['Anna S.','Нора'])
  with urllib.request.urlopen(self.url+'/api/settings') as page:live=json.load(page)
  self.assertEqual([m['id'] for m in live['members']][-1],'nora');self.assertEqual(Store(self.root,self.root/'edits.sqlite3').site_settings()['members'][0]['name'][source],'Тато')
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo']),('members','added: nora; changed: '+first['id']));self.assertNotIn('Нора',json.dumps(log,ensure_ascii=False))
  # a member nobody is tagged as can be removed again
  status,r=self.request('/api/admin/members',{'members':[renamed,*members[1:]]});self.assertEqual(status,200,r);self.assertEqual(r['changed'],['removed: nora'])
 def test_ukrainian_only_member_name_saves_and_stays_non_empty_everywhere(self):
  self.login();d=self.request('/api/admin/members')[1]
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'maya','name':{'uk':'Майя'},'aliases':[],'group':'family'}]})
  self.assertEqual(status,200,r)
  saved={m['id']:m for m in r['members']}
  self.assertEqual(saved['maya']['name'],{'en':'Майя','uk':'Майя'});self.assertIn('Майя',saved['maya']['aliases'])
  # Empty name in every language is still rejected.
  self.assertEqual(self.request('/api/admin/members',{'members':[*members,{'id':'empty','name':{'en':'','uk':' '},'aliases':[]}]})[0],400)
  # Bilingual members stay unchanged.
  self.assertEqual(saved[members[0]['id']]['name'],members[0]['name'])

 def test_unreadable_files_list_and_done_across_photos_videos_and_admins(self):
  for path,body in (('/api/admin/unreadable',None),('/api/admin/unreadable/done',{'all':True}),('/api/admin/backup/other-copy',{'accepted':True})):
   self.assertEqual(self.request(path,body)[0],401,path)
  self.login()
  from types import SimpleNamespace
  from hosting import import_queue, videos
  with self.server.store.connect() as db:
   db.executescript('''
    CREATE TABLE IF NOT EXISTS upload_batches(id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS upload_files(id TEXT PRIMARY KEY,batch TEXT NOT NULL,client TEXT NOT NULL,name TEXT NOT NULL,sha TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,UNIQUE(batch,client));
   ''')
   videos.create_table(db);import_queue.initialize(db)
   db.execute("INSERT INTO upload_batches VALUES('b1','2026-07-14T10:00:00Z','{}',1)")
   db.execute("INSERT INTO upload_files VALUES('p1','b1','c1','IMG_4821.HEIC','sha-bad-1','error',?)",(json.dumps({'reason':'Could not read this file'}),))
   db.execute("INSERT INTO upload_files VALUES('p2','b1','c2','IMG_4822.GIF','sha-bad-2','error',?)",(json.dumps({'reason':'Animated images are not supported'}),))
   # A file whose sha is already published in the album must not be counted or listed.
   db.execute("INSERT INTO upload_files VALUES('p3','b1','c3','DUP.JPG','sha-good','error',?)",(json.dumps({'reason':'Could not read this file'}),))
   db.execute("INSERT INTO upload_files VALUES('p4','b1','c4','DUP.JPG','sha-good','published','{}')")
   db.execute("INSERT INTO video_files VALUES('v1','b1','v1','CLIP_0912.MOV','vsha-bad',100,0,'error',?,'2026-05-12T08:00:00Z',0)",(json.dumps({'code':'unsupported'}),))
  proc_store=SimpleNamespace(processing_rates=import_queue.Throughput(),videos=SimpleNamespace(progress=lambda db,run:None))
  def proc_errors():
   with self.server.store.connect() as db:return import_queue.processing_status(db,proc_store)['fileErrors']
  status,data=self.request('/api/admin/unreadable');self.assertEqual(status,200,data)
  self.assertEqual(data['total'],3)
  self.assertEqual({(i['kind'],i['name']) for i in data['items']},{('photo','IMG_4821.HEIC'),('photo','IMG_4822.GIF'),('video','CLIP_0912.MOV')})
  for item in data['items']:self.assertTrue(item['advice'] and item['reason'] and item['day'])
  # Training summary and imports processing fileErrors both match the active unreadable list.
  self.assertEqual(self.request('/api/admin/training')[1]['jobs']['fileErrors'],3)
  self.assertEqual(proc_errors(),3)
  # Mark one file Done: deletes nothing, persists for all admins.
  status,after=self.request('/api/admin/unreadable/done',{'kind':'photo','id':'p1'});self.assertEqual(status,200,after)
  self.assertEqual(after['total'],2)
  self.assertEqual(self.request('/api/admin/training')[1]['jobs']['fileErrors'],2)
  self.assertEqual(proc_errors(),2)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute("SELECT count(*) FROM upload_files WHERE id='p1'").fetchone()[0],1)
  # Mark all Done clears both the list and the fileErrors count without deleting rows.
  status,empty=self.request('/api/admin/unreadable/done',{'all':True});self.assertEqual(status,200,empty)
  self.assertEqual((empty['total'],empty['items']),(0,[]))
  self.assertEqual(self.request('/api/admin/training')[1]['jobs']['fileErrors'],0)
  self.assertEqual(proc_errors(),0)
  with self.server.store.connect() as db:
   self.assertEqual(db.execute("SELECT count(*) FROM upload_files WHERE status='error'").fetchone()[0],3)
   self.assertEqual(db.execute("SELECT count(*) FROM video_files WHERE status='error'").fetchone()[0],1)
  # Same-disk other-copy acknowledgment persists and can be taken back.
  self.assertEqual(self.request('/api/admin/backup/other-copy',{'accepted':'yes'})[0],400)
  status,bk=self.request('/api/admin/backup/other-copy',{'accepted':True});self.assertEqual(status,200,bk);self.assertTrue(bk.get('otherCopy'))
  self.assertTrue(self.request('/api/admin/backup')[1].get('otherCopy'))
  status,bk2=self.request('/api/admin/backup/other-copy',{'accepted':False});self.assertEqual(status,200,bk2);self.assertNotIn('otherCopy',bk2)
 def test_relatives_and_friends_can_be_kept_out_of_the_album_but_family_cannot(self):
  # Highlights need many recognised people; the album and the TV only need the close family.
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  friend={'id':'kim','name':{source:'Kim'},'aliases':[],'group':'friends','album':False}
  close={'id':'ola','name':{source:'Ola'},'aliases':[],'group':'family','album':False}
  status,r=self.request('/api/admin/members',{'members':[*members,friend,close]});self.assertEqual(status,200,r)
  saved={m['id']:m for m in r['members']}
  self.assertIs(saved['kim']['album'],False);self.assertNotIn('album',saved['ola'])
  with urllib.request.urlopen(self.url+'/api/settings.js') as page:script=page.read().decode()
  live={m['id']:m for m in json.loads(script.split('=',1)[1].rstrip().rstrip(';'))['members']}
  self.assertIs(live['kim']['album'],False);self.assertNotIn('album',live['ola'])
  # The add-relative flow and older editors send no choice: the stored one stays.
  status,r=self.request('/api/admin/members',{'members':[*members,{k:v for k,v in friend.items() if k!='album'},close]});self.assertEqual(status,200,r)
  self.assertIs({m['id']:m for m in r['members']}['kim']['album'],False)
  # Moved into the family, the person is always shown; back on, the mark is gone.
  status,r=self.request('/api/admin/members',{'members':[*members,dict(friend,group='family'),close]});self.assertEqual(status,200,r)
  self.assertNotIn('album',{m['id']:m for m in r['members']}['kim'])
  status,r=self.request('/api/admin/members',{'members':[*members,dict(friend,album=True),close]});self.assertEqual(status,200,r)
  self.assertNotIn('album',{m['id']:m for m in r['members']}['kim'])
  self.assertEqual(self.request('/api/admin/members',{'members':[*members,dict(friend,album='no')]})[0],400)
 def test_family_counts_confirmed_faces_and_found_photos_not_only_library_names(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  d=self.request('/api/admin/members')[1];counts={m['id']:m['counts'] for m in d['members']}
  self.assertEqual(counts['nora'],{'tagged':0,'confirmed':0,'found':0,'waiting':0})
  import contextlib;admin=self.server.admin;uploads=getattr(admin.store,'uploads',None)
  if uploads:events=uploads.events()
  else:admin.store.catalog();events=admin.store.base_events
  photos=[p['id'] for e in events if not e.get('deleted') for p in e['photos']]
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(91,?,'confirm','nora',1,'user','time','')",(photos[0],))
   db.execute("INSERT INTO person_system VALUES(93,?,'nora','test',1,0)",(photos[1],))
  again=self.request('/api/admin/members')[1];nora=next(m for m in again['members'] if m['id']=='nora')
  # A photo the album found waits for the accuracy check before it is named, and Grandma has no library names at all.
  self.assertEqual(nora['counts'],{'tagged':0,'confirmed':1,'found':0,'waiting':1})
  self.assertEqual(again['revision'],d['revision'])
  # Once her accuracy check passes, the album names that photo: it moves from waiting to found.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("INSERT INTO person_audit VALUES('nora','test',0,20,20,'passed',1)")
  nora=next(m for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora')
  self.assertEqual(nora['counts'],{'tagged':0,'confirmed':1,'found':1,'waiting':0})
  # Grandma is on photos now, so the family page keeps her: the server refuses to drop her.
  status,r=self.request('/api/admin/members',{'members':members,'revision':again['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
 def test_a_person_only_the_album_found_stays_in_the_family(self):
  # No library name and no confirmed face: only names the album found, active, paused or not yet checked.
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  for state,enabled in (('running',1),('passed',0),('passed',1)):
   with self.subTest(state=state,enabled=enabled):
    import contextlib;admin=self.server.admin
    status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
    photo=next(p['id'] for e in (admin.store.uploads.events() if getattr(admin.store,'uploads',None) else (admin.store.catalog(),admin.store.base_events)[1]) if not e.get('deleted') for p in e['photos'])
    with contextlib.closing(admin.store.connect()) as db,db:
     db.execute("INSERT INTO person_system VALUES(97,?,'nora','test',1,0)",(photo,))
     db.execute("INSERT INTO person_audit VALUES('nora','test',0,20,20,?,?)",(state,enabled))
    snap=self.request('/api/admin/members')[1]
    self.assertTrue(next(m for m in snap['members'] if m['id']=='nora')['linked'])
    status,r=self.request('/api/admin/members',{'members':members,'revision':snap['revision']})
    self.assertEqual(status,400,r);self.assertIn('found this person',r['error'])
    status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet'}],'revision':snap['revision']})
    self.assertEqual(status,400,r)
    self.assertIn('nora',[m['id'] for m in self.request('/api/admin/members')[1]['members']])
    with contextlib.closing(admin.store.connect()) as db,db:
     db.execute("DELETE FROM person_system WHERE member='nora'");db.execute("DELETE FROM person_audit WHERE member='nora'")
  # A decision saved after the page loaded still counts: the write lock checks again.
  snap=self.request('/api/admin/members')[1]
  with patch.object(self.server.admin,'validate_members',wraps=self.server.admin.validate_members) as checked:
   def late(*args,**kwargs):
    result=checked._mock_wraps(*args,**kwargs)
    with contextlib.closing(admin.store.connect()) as db,db:db.execute("INSERT INTO person_system VALUES(98,?,'nora','test',1,0)",(photo,))
    return result
   checked.side_effect=late
   status,r=self.request('/api/admin/members',{'members':members,'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('found this person',r['error'])
  self.assertIn('nora',[m['id'] for m in self.request('/api/admin/members')[1]['members']])
 def test_rows_left_for_a_removed_member_do_not_block_other_family_edits(self):
  import contextlib
  self.login();admin=self.server.admin;d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  photo=next(p['id'] for e in (admin.store.uploads.events() if getattr(admin.store,'uploads',None) else (admin.store.catalog(),admin.store.base_events)[1]) if not e.get('deleted') for p in e['photos'])
  # An earlier version removed "ghost" but left found names, an audit and a confirmed face behind.
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_system VALUES(95,?,'ghost','test',1,0)",(photo,))
   db.execute("INSERT INTO person_audit VALUES('ghost','test',0,20,20,'passed',1)")
   db.execute("INSERT INTO person_choice VALUES(96,?,'confirm','ghost',1,'user','time','')",(photo,))
  edited=[dict(m,aliases=[*m['aliases'],'Nickname '+str(i)]) if i==0 else m for i,m in enumerate(members)]
  status,r=self.request('/api/admin/members',{'members':edited,'revision':d['revision']});self.assertEqual(status,200,r)
  status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  # Turning a person with a confirmed face into a pet is still refused, and so is removing her.
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(94,?,'confirm','nora',1,'user','time','')",(photo,))
  snap=self.request('/api/admin/members')[1]
  status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet'}],'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
  status,r=self.request('/api/admin/members',{'members':edited,'revision':snap['revision']})
  self.assertEqual(status,400,r);self.assertIn('confirmed faces',r['error'])
  self.assertNotIn('pet',[m.get('kind') for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora'])
  # Approved name updates block removing that member and converting them, not other edits.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("DELETE FROM person_choice WHERE face=94")
  with patch.object(type(admin.store),'approved_names',staticmethod(lambda db:{(photo,'nora')})):
   snap=self.request('/api/admin/members')[1]
   status,r=self.request('/api/admin/members',{'members':[*edited,{'id':'nora','name':{source:'Grandma'},'aliases':[],'kind':'pet','group':'pets'}],'revision':snap['revision']})
   self.assertEqual(status,400,r);self.assertIn('approved name',r['error'])
   status,r=self.request('/api/admin/members',{'members':edited,'revision':snap['revision']})
   self.assertEqual(status,400,r);self.assertIn('approved name',r['error'])
   status,r=self.request('/api/admin/members',{'members':[*[dict(m,aliases=m['aliases'][:1]) if i==0 else m for i,m in enumerate(edited)],{'id':'nora','name':{source:'Grandma'},'aliases':[]}],'revision':snap['revision']})
   self.assertEqual(status,200,r)
 def test_people_results_stop_while_a_restore_waits_for_its_forgets(self):
  """The backup still has the names of people whom the family has forgotten since."""
  import contextlib
  self.login();store=self.server.admin.store;api='/api/admin/recognition/results'
  def names():
   with contextlib.closing(store.connect()) as db:return db.execute('SELECT face,photo,action FROM person_choice UNION SELECT face,photo,member FROM person_system ORDER BY 1').fetchall()
  with contextlib.closing(store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(91,'photo-a','confirm','ben',1,'user','time','')")
   db.execute("INSERT INTO person_system VALUES(93,'photo-b','ben','test',1,0)")
   db.execute("INSERT INTO person_audit VALUES('ben','test',0,120,100,'passed',1)")
  revision=self.request(api)[1]['revision'];wrong=dict(view='confirmed',photo='photo-a',face='91',revision=revision)
  done=self.request(api+'/ben/not',dict(view='found',photo='photo-b',face='93',revision=revision))[1]
  store.recognition_block=dict(count=1);before=names()
  revision=self.request(api)[1]['revision']
  for path,body in (('/ben?view=confirmed',None),('/ben?view=found',None),('/ben?view=waiting',None),
                    ('/ben/not',dict(wrong,revision=revision)),('/undo',dict(batch=done['batch']))):
   with self.subTest(path):
    status,answer=self.request(api+path,body);self.assertEqual((status,'photos' in answer),(409,False),answer)
  self.assertEqual(names(),before)
  # The list of the family and the names from the photo library are no result of the recognition.
  self.assertEqual((self.request(api)[0],self.request(api+'/ben?view=tagged')[0]),(200,200))
  store.recognition_block=None
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],200)
  self.assertEqual(self.request(api+'/ben?view=confirmed')[1]['total'],1)
 def test_recognition_results_list_people_and_undo_a_not_this_person(self):
  import contextlib
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage']
  members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  status,r=self.request('/api/admin/members',{'members':[*members,{'id':'nora','name':{source:'Grandma'},'aliases':[]}]});self.assertEqual(status,200,r)
  admin=self.server.admin;uploads=getattr(admin.store,'uploads',None)
  if uploads:events=uploads.events()
  else:admin.store.catalog();events=admin.store.base_events
  photos=[p['id'] for e in events if not e.get('deleted') for p in e['photos']]
  with contextlib.closing(admin.store.connect()) as db,db:
   db.execute("INSERT INTO person_choice VALUES(91,?,'confirm','nora',1,'user','time','')",(photos[0],))
   db.execute("INSERT INTO person_system VALUES(93,?,'nora','test',1,0)",(photos[1],))
   db.execute("INSERT INTO person_audit VALUES('nora','test',0,120,100,'passed',1)")
  api='/api/admin/recognition/results'
  self.assertEqual(self.request(api+'?kind=cats')[0],400)
  code,res=self.request(api+'?kind=people');self.assertEqual(code,200,res)
  self.assertEqual(set(res),{'revision','scan','members','folds'})
  self.assertEqual(set(res['scan']),{'state','done','total','finished','job'})
  self.assertEqual(set(res['folds']),{'notFamily','later'})
  nora=next(m for m in res['members'] if m['id']=='nora')
  self.assertEqual((nora['name'],nora['confirmed'],nora['found'],nora['waiting']),('Grandma',1,1,0))
  self.assertEqual(self.request(api+'?kind=pets')[1]['folds'].keys(),{'notOurs','later'})
  # Without a finished face pass for the index in use, nothing claims "all photos checked".
  self.assertFalse(res['scan']['finished'] and res['scan']['job']=='')
  # The photo list: newest first, each with its face, date and place, and full-size links for administrators.
  code,page=self.request(api+'/nora?view=confirmed');self.assertEqual(code,200,page)
  self.assertEqual((page['total'],page['photos'][0]['photo'],page['photos'][0]['face']),(1,photos[0],'91'))
  self.assertTrue({'date','place','event','full','crop','datePrecision'}<=set(page['photos'][0]))
  self.assertEqual((page['photos'][0]['canRemove'],page['photos'][0]['fixIn']),(True,None))
  # A hidden photo stays out of Results, before paging, while Family still counts it for its removal guard.
  with patch.object(type(admin),'review_index',lambda self,_o=type(admin).review_index:{k:(e,p,True if k==photos[0] else h) for k,(e,p,h) in _o(self).items()}):
   self.assertEqual(self.request(api+'/nora?view=confirmed')[1]['total'],0)
   self.assertEqual(next(m for m in self.request(api)[1]['members'] if m['id']=='nora')['confirmed'],0)
   self.assertEqual(next(m for m in self.request('/api/admin/members')[1]['members'] if m['id']=='nora')['counts']['confirmed'],1)
  pets=self.request(api+'?kind=pets')[1]
  self.assertEqual(set(pets['scan']),{'state','done','total','finished','job'})
  self.assertEqual(pets['folds']['later'],{'photos':0})
  from hosting import pet_review
  admin.pet_scan=pet_review.Backfill(admin)
  with patch.object(pet_review.Backfill,'reader',lambda self:object()),patch.object(pet_review.Backfill,'candidates',lambda self,db:{'a':1,'b':2}):
   for progress,want in (('idle','paused'),('stopped','paused'),('failed','failed'),('updateReader','failed'),('running','running')):
    admin.pet_scan.progress=dict(admin.pet_scan.progress,state=progress)
    self.assertEqual(self.request(api+'?kind=pets')[1]['scan']['state'],want,progress)
  with patch.object(pet_review.Backfill,'reader',lambda self:object()),patch.object(pet_review.Backfill,'candidates',lambda self,db:{}):
   admin.pet_scan.progress=dict(admin.pet_scan.progress,state='done')
   self.assertTrue(self.request(api+'?kind=pets')[1]['scan']['finished'])
  self.assertEqual(self.request(api+'/nora?view=everything')[0],400)
  self.assertEqual(self.request(api+'/nora?view=found&limit=7')[0],400)
  self.assertEqual(self.request(api+'/nobody')[0],404)
  # A library name is fixed in the library, not here.
  self.assertEqual(self.request(api+'/nora/not',dict(view='tagged',photo=photos[0],face='91',revision=res['revision']))[0],400)
  # "Not Grandma" on a confirmed face: stale revision refused, then removed, learned and exactly undone.
  with contextlib.closing(admin.store.connect()) as db:before=db.execute('SELECT * FROM person_choice WHERE face=91').fetchall()
  self.assertEqual(self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision='old'))[0],409)
  code,done=self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision=res['revision']));self.assertEqual(code,200,done)
  self.assertEqual(done['removed'],1)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT action,prior FROM person_choice WHERE face=91').fetchone(),('later','confirm'))
   self.assertTrue(db.execute("SELECT 1 FROM person_exclusion WHERE face=91 AND member='nora'").fetchone())
  self.assertEqual(next(m for m in self.request(api)[1]['members'] if m['id']=='nora')['confirmed'],0)
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],200)
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT * FROM person_choice WHERE face=91').fetchall(),before)
   self.assertFalse(db.execute("SELECT 1 FROM person_exclusion WHERE face=91").fetchone())
  # "Not Grandma" on a name the album found pauses her automatic names; undo restores the check as it was.
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='found',photo=photos[1],face='93',revision=res['revision']));self.assertEqual(code,200,done)
  self.assertTrue(done['paused'])
  with contextlib.closing(admin.store.connect()) as db:
   self.assertFalse(db.execute('SELECT 1 FROM person_system WHERE face=93').fetchone())
   self.assertEqual(db.execute("SELECT state,enabled FROM person_audit WHERE member='nora'").fetchone(),('paused',0))
  # Undo restores, it never merges: a later change to the same decisions refuses it.
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("UPDATE person_audit SET state='running' WHERE member='nora'")
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  with contextlib.closing(admin.store.connect()) as db,db:db.execute("UPDATE person_audit SET state='paused' WHERE member='nora'")
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],200)
  with contextlib.closing(admin.store.connect()) as db:
   self.assertEqual(db.execute('SELECT face,photo,member,rule,control FROM person_system WHERE face=93').fetchone(),(93,photos[1],'nora','test',0))
   self.assertEqual(db.execute("SELECT state,enabled FROM person_audit WHERE member='nora'").fetchone(),('passed',1))
   self.assertFalse(db.execute('SELECT 1 FROM person_rejected WHERE face=93').fetchone())
  # Undo keeps only what the correction changed, and is dropped when the name could come back another way.
  from hosting import forget,recognition_results as rr
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='found',photo=photos[1],face='93',revision=res['revision']));self.assertEqual(code,200,done)
  with contextlib.closing(admin.store.connect()) as db:
   saved=json.loads(db.execute('SELECT after FROM recognition_undo WHERE batch=?',(done['batch'],)).fetchone()[0])
   self.assertEqual(saved['system'],[]);self.assertIsNone(saved['systemRow'])
  with contextlib.closing(admin.store.connect()) as db,db:admin.people.erase_many(db,[photos[1]])
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  res=self.request(api)[1]
  code,done=self.request(api+'/nora/not',dict(view='confirmed',photo=photos[0],face='91',revision=res['revision']));self.assertEqual(code,200,done)
  with contextlib.closing(admin.store.connect()) as db,db:rr.forget_undo(db,member='nora')
  with contextlib.closing(admin.store.connect()) as db:self.assertFalse(db.execute('SELECT 1 FROM recognition_undo').fetchone())
  self.assertEqual(self.request(api+'/undo',dict(batch=done['batch']))[0],409)
  self.assertIn('recognition_results.forget_undo(db,member=member)',Path(forget.__file__).read_text(encoding='utf-8'))
 def test_family_correction_keeps_tags_and_can_be_reversed_only_at_reviewed_revision(self):
  self.login()
  route='/api/admin/members'
  def save(snapshot,members):
   return self.request(route,{'revision':snapshot['revision'],'members':members})
  with patch.object(self.server.admin,'name_use',return_value={}) as counts:
   initial=self.request(route)[1]
   a,b,*others=initial['members']
   counts.return_value={a['aliases'][0].lower():2,b['aliases'][0].lower():4}
   before=self.request(route)[1]
   combined=[{**b,'aliases':b['aliases']+a['aliases']},*others]
   self.assertEqual(save(initial,combined)[0],409)
   status,after=save(before,combined)
   self.assertEqual(status,200,after)
   self.assertEqual(sum(after['members'][0]['use'].values()),6)
   self.assertEqual(save(before,before['members'])[0],409)
   status,restored=save(after,before['members'])
   self.assertEqual(status,200,restored)
   self.assertEqual(restored['members'],before['members'])
 def test_name_that_photos_carry_cannot_be_dropped(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']]
  n,who=next((n,m) for n,m in enumerate(members) if any(a!=m['name'][source] for a in m['aliases']));alias=next(a for a in who['aliases'] if a!=who['name'][source]);rest=members[:n]+members[n+1:]
  with patch.object(self.server.admin,'name_use',return_value={alias.lower():3}):
   self.assertEqual(self.request('/api/admin/members')[1]['members'][n]['use'][alias],3)
   without_alias={**who,'aliases':[a for a in who['aliases'] if a!=alias]}
   for attempt in (rest,[without_alias,*rest]):
    status,r=self.request('/api/admin/members',{'members':attempt});self.assertEqual(status,400,r);self.assertIn('3 photos',r['error'])
   # giving the name to another member keeps those photos matched, so that is allowed
   other={**rest[0],'aliases':rest[0]['aliases']+[alias]};status,r=self.request('/api/admin/members',{'members':[without_alias,other,*rest[1:]]});self.assertEqual(status,200,r)
 def test_members_refuse_bad_values(self):
  self.login();d=self.request('/api/admin/members')[1];source=d['sourceLanguage'];members=[{k:m[k] for k in ('id','name','aliases')} for m in d['members']];a,b=members[0],members[1]
  for bad in ([],'x',[{**a,'id':'Nora'},*members[1:]],[a,a],[{**a,'name':{source:''}},*members[1:]],[{**a,'name':{'xx':'A',source:'A'}},*members[1:]],[{**a,'aliases':a['aliases']+[b['aliases'][0].upper()]},*members[1:]],[{**a,'aliases':['<b>']},*members[1:]],[{**a,'name':{source:'A,B'}},*members[1:]]):
   status,r=self.request('/api/admin/members',{'members':bad});self.assertEqual(status,400,(bad,r))
  self.assertEqual([m['id'] for m in self.request('/api/admin/members')[1]['members']],[m['id'] for m in members])
 def test_settings_need_sign_in_and_changes_reach_pages(self):
  self.assertEqual(self.request('/api/admin/settings')[0],401);self.assertEqual(self.request('/api/admin/settings',{'festive':False})[0],401)
  self.login();status,d=self.request('/api/admin/settings');self.assertEqual(status,200);source=d['site']['sourceLanguage'];self.assertEqual(d['site'],{**d['site'],**d['base']})
  title={**d['site']['title'],source:'  Дім   біля моря '};status,r=self.request('/api/admin/settings',{'title':title,'festive':not d['site']['festive'],'caption':d['site']['caption']})
  self.assertEqual(status,200,r);self.assertEqual(r['changed'],['title','festive']);self.assertEqual(r['site']['title'][source],'Дім біля моря')
  # Every page picks the change up from the settings script, and it survives a restart of the service.
  with urllib.request.urlopen(self.url+'/api/settings.js') as page:live=json.loads(page.read().decode()[len('window.AlbumSettings='):-2])
  self.assertEqual(live['site']['title'][source],'Дім біля моря');self.assertEqual(live['site']['festive'],not d['site']['festive'])
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').site_settings()['site']['title'][source],'Дім біля моря')
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo']),('settings','title, festive'));self.assertNotIn('Дім',json.dumps(log,ensure_ascii=False))
  self.assertEqual(self.request('/api/admin/settings',{'title':title})[1]['changed'],[])
  status,r=self.request('/api/admin/settings/reset',{});self.assertEqual(status,200);self.assertEqual(r['site'],{**r['site'],**d['base']})
 def test_design_choice_and_legacy_settings(self):
  self.assertEqual(self.request('/api/admin/settings',{'design':'dark'})[0],401)
  self.login()
  route='/api/admin/settings'
  base=self.request(route)[1]['base']
  self.assertEqual(base['design'],'christmas' if base['festive'] else 'light')
  store=Store(self.root,self.root/'edits.sqlite3')
  for festive in (True,False):
   store.set_setting('site.festive',festive)
   self.assertEqual(self.request(route)[1]['site']['design'],'christmas' if festive else 'light')
  for name in ('dark','christmas','light','dark'):
   status,res=self.request(route,{'design':name})
   self.assertEqual(status,200,res)
   self.assertEqual(res['changed'],['design'])
   self.assertEqual(self.request('/api/settings')[1]['site']['design'],name)
   self.assertEqual(store.site_settings()['site']['festive'],name=='christmas')
   with sqlite3.connect(store.db) as db:
    self.assertEqual(json.loads(db.execute("SELECT value FROM settings WHERE key='site.festive'").fetchone()[0]),name=='christmas')
  # A page with just the old checkbox can still change a saved design.
  self.assertEqual(self.request(route,{'festive':True})[1]['site']['design'],'christmas')
  self.assertEqual(self.request(route,{'festive':False})[1]['site']['design'],'light')
  self.assertEqual(self.request(route,{'design':'dark','festive':True})[1]['site']['design'],'dark')
  store.set_setting('site.festive',True)  # a later edit on the previous service version
  self.assertEqual(store.site_settings()['site']['design'],'christmas')
  for unknown in ('other',None,[]):
   self.assertEqual(self.request(route,{'design':unknown})[1]['site']['design'],'light')
  store.set_setting('site.design','other')
  self.assertEqual(store.site_settings()['site']['design'],'light')
  self.assertEqual(self.request(route+'/reset',{})[1]['site']['design'],base['design'])
 def test_settings_refuse_bad_values(self):
  self.login();d=self.request('/api/admin/settings')[1]['site'];source=d['sourceLanguage']
  for bad in ({'title':{source:''}},{'title':{source:'x'*61}},{'caption':{source:'<b>album</b>'}},{'title':{'xx':'Name',source:'Name'}},{'title':'Name'},{'uploadNote':{source:'a\u0000b'}},{'festive':'yes'}):
   status,r=self.request('/api/admin/settings',bad);self.assertEqual(status,400,(bad,r))
  self.assertEqual(self.request('/api/admin/settings')[1]['site'],d)
  # The note may be cleared; name and caption may drop a translation but not the main language.
  status,r=self.request('/api/admin/settings',{'uploadNote':{},'caption':{source:d['caption'][source]}});self.assertEqual(status,200,r);self.assertEqual(r['site']['uploadNote'],{});self.assertEqual(list(r['site']['caption']),[source])
 def test_restore_and_delete_several_photos_at_once(self):
  self.hide(['photo-a','photo-b','photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a']})[0],401)
  self.login()
  for bad in (None,[],['photo-a','photo-a'],['../x'],[1]):self.assertEqual(self.request('/api/admin/restore-many',{'photos':bad})[0],400,bad)
  status,d=self.request('/api/admin/restore-many',{'photos':['photo-a','photo-b','photo-z']});self.assertEqual((status,d['restored'],d['skipped']),(200,2,1))
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a','photo-b']})[0],404)
  self.hide(['photo-c','photo-a','photo-b'],2)
  # Deleting needs the count as confirmation.
  self.assertEqual(self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b']})[0],400)
  self.assertEqual(self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b'],'confirm':3})[0],400)
  status,d=self.request('/api/admin/delete-many',{'photos':['photo-a','photo-b'],'confirm':2});self.assertEqual((status,d['deleted']),(200,2),d)
  listed=[p['id'] for y in self.request('/api/admin/hidden')[1]['years'] for e in y['events'] for p in e['photos']];self.assertEqual(listed,['photo-c'])
  self.assertEqual(self.request('/api/admin/restore-many',{'photos':['photo-a']})[0],404)
  log=self.request('/api/admin/hidden')[1]['log'];self.assertEqual([l['action'] for l in log[:4]],['delete','delete','restore','restore'])
 def test_removed_event_is_restored_only_by_admin(self):
  self.hide(['photo-a'])
  status,d=self.request('/api/admin/events/event',{'deleted':True,'revision':1});self.assertEqual(status,200,d)
  # The public page can remove an event but cannot bring it back.
  status,d=self.request('/api/admin/events/event',{'deleted':False,'revision':2});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],401)
  self.login();listed=self.request('/api/admin/hidden')[1]['removedEvents']
  self.assertEqual([(e['id'],e['title'],e['photos']) for e in listed],[('event','Summer',3)])
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event'})[0],400)
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'other','confirm':'other'})[0],404)
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],200)
  saved=Store(self.root,self.root/'edits.sqlite3').all()['event'];self.assertFalse(saved['deleted']);self.assertEqual(saved['hiddenPhotos'],['photo-a'])
  d=self.request('/api/admin/hidden')[1];self.assertEqual(d['removedEvents'],[]);self.assertEqual((d['log'][0]['action'],d['log'][0]['event']),('restore-removed-event','event'))
  self.assertEqual(self.request('/api/admin/restore-removed-event',{'event':'event','confirm':'event'})[0],404)
 def test_password_hash_roundtrip(self):
  h=hash_password('secret-pass',rounds=100000);self.assertTrue(check_password('secret-pass',h));self.assertFalse(check_password('other',h));self.assertNotIn('secret-pass',h);self.assertFalse(check_password('x','garbage'))
 def test_not_configured(self):
  self.password_file.unlink()
  self.assertEqual(self.request('/api/admin/session'),(200,{'configured':False,'authenticated':False,'accounts':False,'name':''}))
  self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],503)
 def test_requires_login_and_rejects_wrong_password_with_lockout(self):
  self.hide(['photo-a'])
  self.assertEqual(self.request('/api/admin/hidden')[0],401);self.assertEqual(self.request('/api/admin/media/photo-a/thumb')[0],401)
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],401)
  with patch('hosting.shared_edits.time.sleep'):
   for _ in range(5):self.assertEqual(self.request('/api/admin/login',{'password':'wrong'})[0],403)
   self.assertEqual(self.request('/api/admin/login',{'password':PASSWORD})[0],429)
  self.assertEqual(self.cookie,'')
 def test_forged_cookie_and_foreign_client_rejected(self):
  self.cookie='album_admin=forged';self.assertEqual(self.request('/api/admin/hidden')[0],401)
  self.cookie='';self.login()
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Real-IP':'8.8.8.8'})[0],403)
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Forwarded-For':'192.168.0.20, 8.8.4.4'})[0],403)
  self.assertEqual(self.request('/api/admin/hidden',headers={'X-Real-IP':'192.168.0.20'})[0],200)
  self.assertEqual(self.request('/api/admin/hidden',headers={'Origin':'http://evil.example'})[0],403)
 def test_listing_grouped_and_logout(self):
  self.hide(['photo-a','photo-c']);self.login()
  status,d=self.request('/api/admin/hidden');self.assertEqual(status,200);self.assertEqual(d['total'],2)
  self.assertEqual(d['years'][0]['year'],'2020');ev=d['years'][0]['events'][0];self.assertEqual((ev['id'],ev['title']),('event','Summer'))
  self.assertEqual([p['id'] for p in ev['photos']],['photo-a','photo-c']);self.assertEqual(ev['photos'][0]['kind'],'album')
  # Each hidden photo says why, from its active holds; one hidden without a hold (before holds existed) says nothing rather than guess.
  self.assertEqual([p['reasons'] for p in ev['photos']],[['manual'],['manual']])
  with sqlite3.connect(self.root/'edits.sqlite3') as db:
   Store.hold(db,{'photo-a'},'documents','filter-documents')
   db.execute("DELETE FROM photo_hold WHERE photo='photo-c'")
  ev=self.request('/api/admin/hidden')[1]['years'][0]['events'][0]
  self.assertEqual([p['reasons'] for p in ev['photos']],[['documents','manual'],[]])
  self.assertEqual(ev['photos'][1]['holds'],[])
  self.assertIn(('documents','filter-documents'),[(h['reason'],h['source']) for h in ev['photos'][0]['holds']])
  self.assertTrue(all(h['at'] for h in ev['photos'][0]['holds']))
  status,body=self.request('/api/admin/media/photo-a/thumb',raw=True);self.assertEqual((status,body),(200,(self.root/'media/a.jpg').read_bytes()))
  # Review pages (Pets, training rounds) open visible photos full size too, so the admin route serves them as well.
  status,body=self.request('/api/admin/media/photo-b/full',raw=True);self.assertEqual(status,200);self.assertEqual(body,(self.root/'media/b.jpg').read_bytes())
  self.assertEqual(self.request('/api/admin/media/photo-x/full')[0],404)
  self.assertEqual(self.request('/api/admin/media/..%2Fedits/thumb')[0],404)
  self.assertEqual([e['action'] for e in d['log']],['login'])
  self.request('/api/admin/logout',{});self.assertEqual(self.request('/api/admin/hidden')[0],401)
 def test_public_cannot_unhide_admin_restores_one_photo(self):
  self.hide(['photo-a','photo-c'])
  status,d=self.request('/api/admin/events/event',{'hiddenPhotos':['photo-c'],'revision':1});self.assertEqual(status,403);self.assertIn('/admin.html',d['error'])
  self.hide(['photo-a','photo-c','photo-b'],1)
  self.login();self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],200)
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c','photo-b'])
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],404)
  log=self.request('/api/admin/hidden')[1]['log'][0];self.assertEqual((log['action'],log['photo'],log['event'],log['kind']),('restore','photo-a','event','album'))
 def test_restore_all_photos_of_an_event(self):
  self.hide(['photo-a','photo-b','photo-c']);self.login()
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-c','confirm':'photo-c'})[0],200)
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'event'})[0],400)
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'other','confirm':'other'})[0],404)
  status,d=self.request('/api/admin/restore-event',{'event':'event','confirm':'event'});self.assertEqual((status,d['restored']),(200,2))
  # The photo hidden for good stays hidden; the other two are public again.
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-c'])
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],0)
  self.assertEqual(sorted(l['photo'] for l in listing['log'] if l['action']=='restore'),['photo-a','photo-b'])
  self.assertEqual(self.request('/api/admin/restore-event',{'event':'event','confirm':'event'})[0],404)
 def test_restore_event_requires_login(self):
  self.hide(['photo-a']);self.assertEqual(self.request('/api/admin/restore-event',{'event':'event','confirm':'event'})[0],401)
 def test_delete_album_photo_needs_confirmation_and_only_keeps_it_hidden(self):
  self.hide(['photo-a','photo-b']);self.login()
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a'})[0],400)
  self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-b'})[0],400)
  status,d=self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'});self.assertEqual(status,200);self.assertTrue(d['filesKept'])
  self.assertTrue((self.root/'media/a.jpg').exists())
  self.assertEqual(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos'],['photo-a','photo-b'])
  listing=self.request('/api/admin/hidden')[1];self.assertEqual(listing['total'],1);self.assertEqual(listing['albumDeletionsPending'],1)
  self.assertEqual(self.request('/api/admin/album-deletions')[1],{'photos':['photo-a']})
  self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],404)
  self.assertEqual(self.request('/api/admin/media/photo-a/thumb')[0],404)
  # A public editor may still drop the purged id from its list; the photo stays hidden anyway.
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-b'],'revision':1})[0],200)
  self.assertEqual(sorted(Store(self.root,self.root/'edits.sqlite3').all()['event']['hiddenPhotos']),['photo-a','photo-b'])
 def test_saves_survive_rebuild_that_excluded_a_hidden_photo(self):
  self.hide(['photo-a','photo-b'])
  year=json.loads((self.root/'assets/year.json').read_text(encoding='utf-8'));year['events'][0]['photos']=year['events'][0]['photos'][1:]
  (self.root/'assets/year2.json').write_text(json.dumps(year),encoding='utf-8');(self.root/'assets/index2.json').write_text(json.dumps({'years':[{'year':'2020','url':'/assets/year2.json'}]}),encoding='utf-8');(self.root/'index.html').write_text('<html data-album-url="/assets/index2.json">',encoding='utf-8')
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-a','photo-b','photo-c'],'revision':1})[0],200)
  self.assertEqual(self.request('/api/admin/events/event',{'hiddenPhotos':['photo-a','photo-b','photo-c','unknown'],'revision':2})[0],400)

class RotationPagesTests(AdminBase):
 route='/api/admin/turns'
 def extra_events(self,photos):
  photos.extend(dict(photos[0],id=f'sample-{n}') for n in range(117))
  return []
 def seed(self):
  admin=self.server.admin
  admin.turns.hints={i:dict(id=i,suggested=1,thumb=p['thumb'],preview=p['preview'],date=p['date'])
                     for i,(_,p,h) in admin.album_index().items() if not h}
  admin.turns.status='done'
 def test_all_pages_and_one_atomic_save(self):
  self.seed()
  self.assertEqual(self.request(self.route+'?offset=24')[0],401)
  self.assertEqual(self.request(self.route,dict(action='save-many',changes=[]))[0],401)
  self.login()
  for opt in ('-1','abc','1&offset=0',''):
   self.assertEqual(self.request(self.route+'?offset='+opt)[0],400)
  keys=[]
  for offset in range(0,120,24):
   page=self.request(self.route+'?offset='+str(offset))[1]
   self.assertEqual((page['offset'],page['remaining'],len(page['suggestions'])),(offset,120,24))
   keys.extend(p['id'] for p in page['suggestions'])
  self.assertEqual(len(set(keys)),120)
  changes=[dict(photo=i,before=0,turn=3) for i in keys]
  self.assertEqual(self.request(self.route,dict(action='save-many',changes=changes)),(200,dict(ok=True,saved=120)))
  again=self.request(self.route+'?offset=96')[1]
  self.assertEqual((again['remaining'],again['changed'],again['offset'],again['suggestions']),(0,120,0,[]))
  with opened(self.server.store.db) as db:
   from hosting.photo_turns import choices
   self.assertEqual(choices(db),dict.fromkeys(keys,3))
 def test_changed_or_hidden_item_rejects_whole_selection_and_last_page_clamps(self):
  self.seed()
  self.login()
  item=dict(photo='photo-a',before=0,turn=2)
  def save(*items):
   return self.request(self.route,dict(action='save-many',changes=items))[0]
  self.assertEqual(save(),400)
  self.assertEqual(save(item,item),400)
  self.assertEqual(save(item,dict(item,photo='photo-b',turn=False)),400)
  self.assertEqual(save(item,dict(item,photo='photo-b',before=1)),409)
  self.hide(['photo-c'])
  self.assertEqual(save(item,dict(item,photo='photo-c')),404)
  self.assertEqual(self.request(self.route)[1]['changed'],0)
  first=self.request(self.route)[1]['suggestions']
  self.assertEqual(save(*(dict(item,photo=p['id']) for p in first)),200)
  last=self.request(self.route+'?offset=96')[1]
  self.assertEqual((last['offset'],last['remaining'],len(last['suggestions'])),(72,95,23))
  self.assertNotIn('photo-c',{p['id'] for p in last['suggestions']})

class ArchiveFoldTests(AdminBase):
 """The first archive moves from the album files into the database: every ID kept, nothing the album serves changes."""
 uploads=HAVE_IMAGES
 def extra_events(self,photos):
  return [{'id':'trip','title':'Trip','place':'Hills','kind':'trip','start':'2020-06-01','end':'2020-06-02','cover':'photo-t','photos':[{'id':'photo-t','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2020-06-01T09:00:00'}]}]
 def manifest(self):
  # Install the final manifest before the background upload worker can cache it.
  return {**super().manifest(),'schema':2,'title':'Album','eventRedirects':{'old-trip':{'id':'trip','year':'2020'}}}
 def setUp(self):
  super().setUp();self.db=self.root/'edits.sqlite3'
 def served(self):
  out={'edits':self.request('/api/album-edits')[1]['edits']}
  if self.uploads:out.update(library=self.request('/api/library')[1],year=self.request('/api/library/year/2020')[1])
  return out
 def settings(self):
  with sqlite3.connect(self.db) as con:return {k for k,_ in con.execute("SELECT key,value FROM settings WHERE key LIKE 'archive.%'")},con.execute('SELECT count(*) FROM archive_events').fetchone()[0]
 def test_a_dry_run_checks_and_changes_nothing(self):
  d=archive_fold(self.root,self.db);self.assertEqual((d['folded'],d['applied'],d['identical'],d['events'],d['photos'],d['redirects']),(False,False,True,2,4,1))
  self.assertEqual(self.settings(),(set(),0));self.assertFalse((self.root/'edits-before-archive-fold.sqlite3').exists())
 def test_folding_keeps_what_the_album_serves_and_the_files_are_no_longer_needed(self):
  self.hide(['photo-b']);before=self.served()
  d=archive_fold(self.root,self.db,apply=True);self.assertEqual((d['applied'],d['folded'],d['identical']),(True,True,True));self.assertTrue(Path(d['databaseCopy']).is_file())
  self.assertEqual(self.settings(),({'archive.folded','archive.manifest'},2));self.assertEqual(self.served(),before)
  # The album files can go: the running service and a fresh one read the database.
  for name in ('index.json','year.json'):(self.root/'assets'/name).unlink()
  (self.root/'index.html').write_text('<html>',encoding='utf-8');self.assertEqual(self.served(),before)
  fresh=Store(self.root,self.db);ids,redirects=fresh.catalog();self.assertEqual((ids,redirects),({'event','trip'},{'old-trip':{'id':'trip','year':'2020'}}))
  # Edits of an archive event work as before, and an old address of an event still leads to it.
  status,d=self.request('/api/admin/events/old-trip',{'title':'Renamed','revision':0});self.assertEqual(status,200,d)
  self.assertEqual(self.request('/api/album-edits')[1]['edits']['trip']['title'],'Renamed')
  again=archive_fold(self.root,self.db,apply=True);self.assertEqual((again['applied'],again['folded'],again['albumFiles']),(False,True,False));self.assertIn('already folded',again['note'])
  with self.assertRaisesRegex(ValueError,'are not there'):archive_fold(self.root,self.db,apply=True,undo=True)   # no way back without the files
  self.assertEqual(self.served()['edits']['trip']['title'],'Renamed')
  with sqlite3.connect(self.db) as con:self.assertEqual([r[0] for r in con.execute("SELECT action FROM admin_log WHERE action LIKE 'archive-%'")],['archive-fold'])
 def test_undo_goes_back_to_the_album_files(self):
  before=self.served();archive_fold(self.root,self.db,apply=True)
  self.assertEqual(archive_fold(self.root,self.db,undo=True)['identical'],True);self.assertEqual(self.settings()[1],2)   # a dry run of the undo
  d=archive_fold(self.root,self.db,apply=True,undo=True);self.assertEqual((d['applied'],d['folded']),(True,False));self.assertEqual(self.settings(),(set(),0));self.assertEqual(self.served(),before)
  self.assertIn('nothing to undo',archive_fold(self.root,self.db,apply=True,undo=True)['note'])
 def test_a_fold_that_would_change_the_album_is_refused(self):
  real=archive_load
  def lossy(webroot,con,key):
   m,events=real(webroot,con,key);return (m,events[:-1]) if key.startswith('db:') else (m,events)
  before=self.served()
  with patch('hosting.store.archive_load',lossy):
   with self.assertRaisesRegex(ValueError,'nothing was changed'):archive_fold(self.root,self.db,apply=True)
  self.assertEqual(self.settings(),(set(),0));self.assertEqual(self.served(),before)
 def test_album_files_with_a_repeated_id_are_refused(self):
  year=json.loads((self.root/'assets/year.json').read_text(encoding='utf-8'));year['events'].append(year['events'][0]);(self.root/'assets/year.json').write_text(json.dumps(year),encoding='utf-8')
  with self.assertRaisesRegex(ValueError,'twice'):archive_fold(self.root,self.db,apply=True)
  self.assertEqual(self.settings(),(set(),0))

class TripPlaceTests(unittest.TestCase):
 def test_city_then_island_then_region_else_country(self):
  from hosting import trip_places
  g=trip_places.Gazetteer(TRIP_PLACES)
  self.assertEqual(g.name([(10.0,-30.0),(10.02,-30.01),(10.05,-29.98)]),('Seaside','Морське','city'))
  # A suburb counts for the larger city next to it.
  self.assertEqual(g.name([(10.12,-30.0),(10.1,-30.02),(10.0,-30.0)])[0],'Seaside')
  # Spread over the island, far from its town: the island beats its region.
  self.assertEqual(g.name([(13.6,-34.4),(14.4,-33.6),(13.7,-33.7)]),('Fern Isle','Острів Папороті','island'))
  # Spread over one region, away from any city.
  self.assertEqual(g.name([(12.4,-32.0),(11.6,-32.0),(12.0,-32.4)]),('Hill Country','Пагорби','region'))
  # Half in one city and half in another region: keep the country.
  self.assertIsNone(g.name([(10.0,-30.0),(12.0,-32.0)]))
  self.assertIsNone(g.name([]))
  title=trip_places.trip_title([{'lat':10.0,'lon':-30.0},{'id':'unlocated'}],'1–3 June 2020',g)
  self.assertEqual(title,('Seaside','Seaside · 1–3 June 2020','Морське · 1–3 червня 2020'))
  self.assertEqual(trip_places.ukrainian('Fernport','','30 June — 2 July 2020'),'Fernport · 30 червня — 2 липня 2020')
  with patch.object(trip_places,'gazetteer',lambda path=None:None):
   self.assertIsNone(trip_places.trip_title([{'lat':10.0,'lon':-30.0}],'1 June 2020'))
  self.assertIsNone(trip_places.gazetteer(Path(tempfile.gettempdir())/'no-such-places.json.gz'))
 def test_search_finds_places_by_their_first_letters_in_either_language(self):
  from hosting import trip_places
  g=trip_places.Gazetteer(TRIP_PLACES);where=lambda lat,lon:'Oceania' if lat<13 else 'Fernland'
  first=lambda q:[(p['name'],p['kind']) for p in trip_places.search(q,where,gaz=g)]
  found=trip_places.search('sea',where,gaz=g)[0]
  self.assertEqual(found,{'kind':'city','name':'Seaside','nameUk':'Морське','region':'Coastland','regionUk':'Узбережжя','country':'Oceania','lat':10.0,'lon':-30.0})
  self.assertEqual(first('Морс')[0],('Seaside','city'))
  # Another Cyrillic spelling of the same name meets it by its consonants.
  self.assertEqual(first('Морское')[0],('Seaside','city'))
  self.assertEqual(first('hill')[:2],[('Hillview','city'),('Hill Country','region')])
  self.assertEqual(first('Пагорби')[0],('Hill Country','region'))
  self.assertIn(('Fern Isle','island'),first('fern'))
  isle=[p for p in trip_places.search('fern isle',where,gaz=g) if p['kind']=='island'][0]
  self.assertEqual((isle['lat'],isle['lon'],isle['country']),(14.0,-34.0,'Fernland'))
  self.assertEqual(first('s'),[]);self.assertEqual(first(''),[]);self.assertEqual(first('zzz'),[])
  self.assertEqual(len(trip_places.search('e',where,gaz=g)),0)
  self.assertLessEqual(len(trip_places.search('ea',where,limit=1,gaz=g)),1)
  with patch.object(trip_places,'gazetteer',lambda path=None:None):self.assertEqual(trip_places.search('sea'),[])
 def test_borders_distant_photos_and_the_date_line(self):
  from hosting import trip_places
  # A large city across a border does not absorb a town on this side.
  border=trip_places.Gazetteer({'cities':[['Hillview','',0,0,'XA','01',30000],['Vale','',0,.17,'XB','01',900000]]})
  self.assertEqual(border.name([(0,0)])[0],'Hillview')
  # One photo near a town and one far from any city: no region.
  partial=trip_places.Gazetteer({'cities':[['Hillview','',0,0,'XA','01',30000]],'regions':{'XA.01':['Hill Country','']}})
  self.assertIsNone(partial.name([(.5,.5),(20,20)]))
  self.assertEqual(partial.name([(.5,.5),(-.5,-.5)])[0],'Hill Country')
  # A town just across the date line is found.
  line=trip_places.Gazetteer({'cities':[['Fernport','',0,179.96,'XA','01',30000]]})
  self.assertEqual(line.name([(0,-179.96)])[0],'Fernport')
  self.assertLess(trip_places.km((0,-179.96),(0,179.96)),10)

if __name__=='__main__':unittest.main()
