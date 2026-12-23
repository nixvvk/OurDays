"""Admin music, highlights, and highlight video tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

class MusicTests(AdminBase):
 uploads=True
 api='/api/admin/music'
 def extra_events(self,photos):
  photos[0]['people']=['Mia']
  return []
 def send_track(self,file=b'sound',origin=True):
  boundary='----sample'
  data=(b'------sample\r\nContent-Disposition: form-data; name="title"\r\n\r\nSong\r\n'
        b'------sample\r\nContent-Disposition: form-data; name="file"; filename="private.mp3"\r\n'
        b'Content-Type: audio/mpeg\r\n\r\n'+file+b'\r\n------sample--\r\n')
  headers={'Content-Type':'multipart/form-data; boundary='+boundary,'Cookie':self.cookie}
  if origin:headers['Origin']=self.url
  req=urllib.request.Request(self.url+self.api,data=data,headers=headers)
  try:
   with urllib.request.urlopen(req) as r:return r.status,json.load(r)
  except urllib.error.HTTPError as e:
   with e:return e.code,json.load(e)
 def add(self):
  def prepare(folder,data):
   self.assertEqual(bytes(data),b'sound')
   path=folder/'checked.mp3';path.write_bytes(b'0123456789')
   return path,'mp3',35.5
  with patch('hosting.music.prepare',prepare):code,added=self.send_track()
  self.assertEqual(code,200,added)
  self.assertNotIn('private.mp3',str(added))
  return added['track']['id']
 def test_upload_and_edit(self):
  from hosting import music
  self.assertEqual(self.send_track()[0],401)
  self.assertEqual(self.request(self.api)[0],401)
  self.login()
  self.assertEqual(self.send_track(origin=False)[0],403)
  with patch.object(music,'MAX_BYTES',4):
   self.assertEqual(self.send_track()[0],400)
  with patch('hosting.music.subprocess.run',side_effect=FileNotFoundError):
   self.assertEqual(self.send_track()[0],503)
  with patch('hosting.music._run',return_value=b'{}'):
   self.assertEqual(self.send_track()[0],400)
  self.assertEqual(self.request(self.api),(200,{'tracks':[]}))
  ident=self.add();url=self.api+'/'+ident
  self.assertEqual(self.request(url,{'title':'  '})[0],400)
  self.assertEqual(self.request(url,{'artist':'x'*121})[0],400)
  self.assertEqual(self.request(url,{'format':'wav'})[0],400)
  code,data=self.request(url,{'title':'A tune','artist':'Singer'})
  self.assertEqual(code,200)
  self.assertEqual(self.request(self.api)[1]['tracks'],[data['track']])
  self.assertEqual(data['track']['artist'],'Singer')
  self.assertEqual(self.request(url+'/audio',raw=True),(200,b'0123456789'))
  self.cookie=''
  self.assertEqual(self.request(url+'/audio')[0],401)
 def test_approved_audio_and_ranges(self):
  self.login();a=self.add();b=self.add()
  code,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[a]})
  self.assertEqual(code,200,h)
  admin='/api/admin/highlights/'+h['id'];family='/api/highlights/'+h['id']+'/audio/'
  self.assertEqual(self.request(family+a)[0],404)
  code,h=self.request(admin+'/approve',{'revision':h['revision']})
  self.assertEqual(code,200,h)
  code,h=self.request(admin,{'revision':h['revision'],'tracks':[b]})
  self.assertEqual(code,200,h)
  self.assertEqual(self.request(family+b,headers={'Range':'bytes=0-1'})[0],404)
  self.assertEqual(self.request(family+a,raw=True),(200,b'0123456789'))
  for header,expected,position in [('1-2',b'12','1-2'),('8-',b'89','8-9'),('-3',b'789','7-9'),('7-19',b'789','7-9')]:
   with urllib.request.urlopen(urllib.request.Request(self.url+family+a,headers={'Range':'bytes='+header})) as r:
    self.assertEqual((r.status,r.read()),(206,expected))
    self.assertEqual(r.headers['Content-Range'],'bytes '+position+'/10')
    self.assertIn('no-store',r.headers['Cache-Control'])
  for header in ['10-','1-0','-0','0-2,5-8','-','xxx']:
   self.assertEqual(self.request(family+a,headers={'Range':'bytes='+header},raw=True),(416,b''))
  code,d=self.request(self.api+'/'+a+'/delete',{})
  self.assertEqual((code,d['usedBy']),(409,[h['id']]))
  self.assertEqual(self.request(admin+'/delete',{'revision':h['revision']})[0],200)
  self.assertEqual(self.request(family+a,headers={'Range':'bytes=0-'})[0],404)
 def test_read_only_tv_preview_of_highlights(self):
  import tv_preview
  self.login();track=self.add()
  status,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[track]})
  self.assertEqual(status,200,h)
  admin='/api/admin/highlights/'+h['id'];family='/api/highlights/'+h['id']
  with tv_preview.ThreadingHTTPServer(('127.0.0.1',0),tv_preview.Preview) as preview:
   preview.album_url=self.url
   base='http://127.0.0.1:'+str(preview.server_port)
   thread=threading.Thread(target=preview.serve_forever,args=(.02,),daemon=True);thread.start()
   def get(path,**headers):
    try:r=urllib.request.urlopen(urllib.request.Request(base+path,headers=headers),timeout=10)
    except urllib.error.HTTPError as error:r=error
    with r:return r.status,r.read(),r.headers
   try:
    for path in ('/api/library/trips','/api/library/year/unknown'):
     self.assertEqual(get(path)[:2],self.request(path,raw=True))
    audio=family+'/audio/'+track
    self.assertEqual(get(family)[0],404)
    self.assertEqual(get(audio)[0],404)
    code,h=self.request(admin+'/approve',{'revision':h['revision']})
    self.assertEqual(code,200,h)
    self.assertEqual(json.loads(get('/api/highlights')[1])['highlights'][0]['id'],h['id'])
    self.assertEqual(json.loads(get(family)[1])['id'],h['id'])
    code,data,headers=get(audio,Range='bytes=1-2')
    self.assertEqual((code,data,headers['Content-Range']),(206,b'12','bytes 1-2/10'))
    self.assertIn('no-store',headers['Cache-Control'])
    code,data,headers=get(audio,Range='bytes=10-')
    self.assertEqual((code,data,headers['Content-Range']),(416,b'','bytes */10'))
    for path in (admin,self.api+'/'+track+'/audio',family+'/other'):
     self.assertEqual(get(path)[0],404)
    watch=json.loads(get('/api/highlights?watch=1')[1])['watch']
    code,h=self.request(admin+'/unpublish',{'revision':h['revision']});self.assertEqual(code,200,h)
    self.assertNotEqual(json.loads(get('/api/highlights?after='+watch)[1])['watch'],watch)
    self.assertEqual(json.loads(get('/api/highlights')[1]),{'highlights':[]})
    self.assertEqual(get(family)[0],404)
    self.assertEqual(get(audio)[0],404)
    self.assertEqual(self.request(admin+'/delete',{'revision':h['revision']})[0],200)
    self.assertEqual(get(audio)[0],404)
   finally:preview.shutdown();thread.join()
 def test_backup_music_without_videos_and_remove_last_track(self):
  import os,restore_check
  self.login();ident=self.add()
  code,h=self.request('/api/admin/highlights',{'people':['mia'],'tracks':[ident],'fitMusic':True})
  self.assertEqual(code,200,h)
  keeper=self.server.backup
  keeper.family_path=Path(__file__).resolve().parent/'fixtures/lantern-bay-family.json'
  video=self.server.uploads.root/'highlights'/'video.mp4'
  video.parent.mkdir(exist_ok=True);video.write_bytes(b'video')
  with tempfile.TemporaryDirectory() as drive:
   keeper.set_folder(str(Path(drive).resolve()));dest=Path(drive)/'album-backup'
   with patch.dict(os.environ,OURDAYS_BACKUP_MEDIA_DIGESTS='1'):
    result=keeper.run();self.assertTrue(result['ok'],result)
   file=dest/'uploads/music'/(ident+'.mp3')
   self.assertEqual(file.read_bytes(),b'0123456789')
   self.assertFalse((dest/'uploads/highlights').exists())
   scratch=Path(drive)/'scratch';scratch.mkdir()
   restore_check.rehearse(dest,scratch,verify_media=True)
   source=self.server.uploads.root/'music'/file.name
   source.unlink()
   self.assertFalse(keeper.run()['ok'])
   self.assertTrue(file.exists())
   source.write_bytes(b'0123456789')
   self.assertEqual(self.request(self.api+'/'+ident+'/delete',{})[0],200)
   current=self.request('/api/admin/highlights/'+h['id'])[1]
   self.assertEqual(current['tracks'],[])
   self.assertFalse(current['fitMusic'])
   self.assertGreater(current['revision'],h['revision'])
   self.assertFalse(source.exists())
   self.assertTrue(keeper.run()['ok'])
   self.assertFalse(file.exists())
 def test_music_finds_the_recorded_tools_off_path(self):
  import os
  from hosting import ffmpeg_tools,music
  suffix='.exe' if os.name=='nt' else ''
  encoder=self.root/('ffmpeg'+suffix)
  probe=self.root/('ffprobe'+suffix)
  encoder.touch(mode=0o700)
  with patch.dict(os.environ,{'OURDAYS_FFMPEG':str(encoder),'PATH':''}),patch.object(ffmpeg_tools,'USUAL',()):
   self.assertEqual(music._binary('ffmpeg'),str(encoder))
   self.assertEqual(music._binary('ffprobe'),'ffprobe')
   probe.touch(mode=0o700)
   self.assertEqual(music._binary('ffprobe'),str(probe))
 def test_real_audio_when_available(self):
  import shutil,wave
  if not all(shutil.which(x) for x in ('ffmpeg','ffprobe')):self.skipTest('Optional local audio tools')
  self.login()
  data=io.BytesIO()
  with wave.open(data,'wb') as f:
   f.setparams((1,2,16000,0,'NONE',''));f.writeframes(bytes(32000))
  code,result=self.send_track(data.getvalue())
  self.assertEqual(code,200,result)
  self.assertEqual(result['track']['format'],'m4a')
  self.assertAlmostEqual(result['track']['seconds'],1,delta=.2)
  self.assertEqual(self.send_track(b'invalid audio')[0],400)

class HighlightsTests(AdminBase):
 """4.3 Highlights: selection by people, period and occasion, the published version family members see, and edits."""
 def extra_events(self,photos):
  def ph(ident,date,people):return {'id':ident,'src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':date,'people':people}
  out=[]
  for y in range(2015,2021):
   # Four photos on the evening of 31 December, one that morning, one on 1 January morning and one that afternoon.
   ps=[ph(f'ny{y}-{n}',f'{y}-12-31T2{n}:00:00',['Mia']) for n in range(4)]
   ps+=[ph(f'ny{y}-am',f'{y}-12-31T10:00:00',['Mia']),ph(f'ny{y}-jan',f'{y+1}-01-01T09:00:00',['Mia']),ph(f'ny{y}-pm',f'{y+1}-01-01T15:00:00',['Mia'])]
   out.append({'id':f'ny{y}','title':'Night','place':'Hillview','start':f'{y}-12-31','end':f'{y+1}-01-01','photos':ps})
  out.append({'id':'xmas','title':'Winter','place':'Hillview','start':'2019-12-24','end':'2019-12-26',
              'photos':[ph('xm-1','2019-12-24T18:00:00',['Mia']),ph('xm-2','2019-12-25T10:00:00',['Mia']),ph('xm-3','2019-12-26T10:00:00',['Mia'])]})
  out.append({'id':'trip','title':'Fern Isle','place':'Fern Isle','kind':'trip','start':'2018-07-01','end':'2018-07-03',
              'photos':[ph(f'tr-{n}',f'2018-07-0{n+1}T12:00:00',['Leo']) for n in range(3)]})
  out.append({'id':'home','title':'Garden','place':'Seaside','start':'2018-07-10','end':'2018-07-10','photos':[ph('home-1','2018-07-10T12:00:00',['Leo'])]})
  out.append({'id':'bday','title':'Party','place':'Seaside','start':'2018-03-11','end':'2018-03-20',
              'photos':[ph('bd-in','2018-03-11T12:00:00',['Mia']),ph('bd-out','2018-03-20T12:00:00',['Mia'])]})
  # Ten events of Zoe in one year, six photos each, for the per-event cap.
  for e in range(10):
   out.append({'id':f'zoe{e}','title':'Day','place':'Seaside','start':f'2021-0{e%9+1}-1{e%9}','end':f'2021-0{e%9+1}-1{e%9}',
               'photos':[ph(f'z{e}-{n}',f'2021-0{e%9+1}-1{e%9}T1{n}:00:00',['Zoe']) for n in range(6)]})
  # Events that name an occasion, far from its dates.
  out.append({'id':'named-ny','title':'New Year party','place':'Seaside','start':'2019-06-01','end':'2019-06-01','photos':[ph('nm-ny','2019-06-01T12:00:00',['Leo'])]})
  out.append({'id':'named-xm','title':'Lunch','titleUk':'Різдво в саду','place':'Seaside','start':'2019-07-01','end':'2019-07-01','photos':[ph('nm-xm','2019-07-01T12:00:00',['Leo'])]})
  out.append({'id':'named-bd','title':'Garden','titleUk':'День народження','place':'Seaside','start':'2019-08-01','end':'2019-08-01','photos':[ph('nm-bd','2019-08-01T12:00:00',['Leo'])]})
  out.append({'id':'pair','title':'Walk','place':'Seaside','start':'2017-05-01','end':'2017-05-01',
              'photos':[ph('pr-both','2017-05-01T10:00:00',['Anna','Ben']),ph('pr-anna','2017-05-01T11:00:00',['Anna'])]})
  return out
 api='/api/admin/highlights'
 def make(self,**body):
  code,h=self.request(self.api,{'people':['mia'],**body});self.assertEqual(code,200,h);return h
 def photos(self,h):return {i['photo'] for i in h['items']}
 def test_auth_validation_and_options(self):
  self.assertEqual(self.request(self.api)[0],401)
  self.assertEqual(self.request(self.api,{'people':['mia']})[0],401)
  self.assertEqual(self.request('/api/highlights'),(200,{'highlights':[]}))
  self.login()
  for body in ({},{'people':[]},{'people':['nobody']},{'people':['mia'],'minutes':0.1},{'people':['mia'],'secondsPerPhoto':1},
               {'people':['mia'],'secondsPerPhoto':2.5},{'people':['mia'],'occasion':'easter'},{'people':['mia'],'occasion':'birthday'},
               {'people':['mia'],'title':'x'*121},{'people':['mia'],'colour':'red'},{'people':['mia'],'events':['e']*201},
               {'people':['mia'],'tracks':['nope']},{'people':['mia'],'from':'2020-01-02','to':'2020-01-01'},
               {'people':['mia'],'from':'2020-02-30'},{'people':['mia'],'occasion':'events'},{'people':['mia'],'fitMusic':True},
               {'people':['mia'],'musicEnd':'fit'},{'people':['mia'],'together':1}):
   self.assertEqual(self.request(self.api,body)[0],400,body)
  code,o=self.request(self.api+'/options');self.assertEqual(code,200,o)
  self.assertIn('mia',{p['id'] for p in o['people']});self.assertIn('trip',{e['id'] for e in o['events']})
  self.assertEqual({e['id'] for e in self.request(self.api+'/options?from=2021-01-01')[1]['events']},{f'zoe{e}' for e in range(10)}|{'ny2020'})
  self.assertEqual(self.request(self.api+'/0123456789abcdef')[0],404)
 def test_occasions_people_and_verdicts(self):
  self.login()
  h=self.make(occasion='newyear',minutes=60,secondsPerPhoto=2)
  evening={f'ny{y}-{n}' for y in range(2015,2021) for n in range(4)}|{f'ny{y}-jan' for y in range(2015,2021)}
  self.assertEqual(self.photos(h),evening)
  self.assertEqual((h['summary']['verdict'],h['summary']['found'],h['summary']['used']),('few',30,30))
  self.assertEqual(h['title'],'New Year: Mia')
  self.assertEqual([i['photo'] for i in h['items']],sorted(evening,key=lambda p:next(i['date'] for i in h['items'] if i['photo']==p)))
  self.assertEqual(self.photos(self.make(occasion='christmas')),{'xm-1','xm-2'})
  self.assertEqual(self.photos(self.make(occasion='holidays',minutes=60,secondsPerPhoto=2)),evening|{'xm-1','xm-2'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='trips')),{'tr-0','tr-1','tr-2'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='newyear')),{'nm-ny'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='christmas')),{'nm-xm'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='holidays')),{'nm-ny','nm-xm'})
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='events',events=['home'])),{'home-1'})
  self.assertEqual(self.photos(self.make(people=['anna','ben'],together=True)),{'pr-both'})
  self.assertEqual(self.photos(self.make(people=['anna','ben'])),{'pr-both','pr-anna'})
  self.assertEqual(self.photos(self.make(occasion='newyear',**{'from':'2020-01-01','to':'2020-12-31'})),{f'ny2020-{n}' for n in range(4)}|{'ny2019-jan'})
  # A birthday: two days around it, from the Family page.
  members=self.request('/api/admin/members')[1]['members']
  next(m for m in members if m['id']=='mia')['birthday']='2016-03-10'
  self.assertEqual(self.request('/api/admin/members',{'members':members})[0],200)
  b=self.make(occasion='birthday')
  self.assertEqual(self.photos(b),{'bd-in'});self.assertEqual(b['items'][0]['caption'],{'person':'mia','years':2})
  # Sixty photos of Zoe in ten events, one year: the cap keeps any event to 15% of the show.
  z=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  self.assertEqual((z['summary']['needed'],z['summary']['used'],z['summary']['found'],z['summary']['verdict']),(20,20,60,'many'))
  per={};[per.__setitem__(i['event'],per.get(i['event'],0)+1) for i in z['items']]
  self.assertLessEqual(max(per.values()),3);self.assertEqual(len(per),10)
  ok=self.make(people=['zoe'],minutes=1.5,secondsPerPhoto=2)
  self.assertEqual((ok['summary']['needed'],ok['summary']['used'],ok['summary']['verdict']),(41,41,'ok'))
  self.assertEqual(ok['summary']['seconds'],3+3+2+41*2)
  # Fewer than seven events: no cap.
  few=self.make(people=['leo'],minutes=0.5,secondsPerPhoto=2)
  self.assertEqual(few['summary']['verdict'],'few')
 def test_edits_preview_ticket_and_revision(self):
  self.login()
  h=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  url=f"{self.api}/{h['id']}"
  code,stale=self.request(url,{'revision':h['revision']-1,'minutes':1})
  self.assertEqual(code,409);self.assertEqual(stale['highlight']['revision'],h['revision'])
  # Settings change: nothing is rebuilt until asked.
  code,h2=self.request(url,{'revision':h['revision'],'minutes':1.5});self.assertEqual(code,200,h2)
  self.assertTrue(h2['rebuild']);self.assertEqual(self.photos(h2),self.photos(h))
  code,p=self.request(url+'/build',{'revision':h2['revision'],'preview':True});self.assertEqual(code,200,p)
  self.assertEqual(len(p['proposal']['items']),41);self.assertEqual(len(p['diff']['added'])-len(p['diff']['removed']),21)
  self.assertEqual(self.photos(self.request(url)[1]),self.photos(h))
  # A ticket from before another change is refused, not merged.
  first=h2['items'][0]['photo']
  code,pinned=self.request(url+'/items',{'revision':h2['revision'],'action':'pin','photo':first});self.assertEqual(code,200,pinned)
  self.assertEqual(self.request(url+'/build',{'revision':pinned['revision'],'ticket':p['ticket']})[0],409)
  code,p=self.request(url+'/build',{'revision':pinned['revision'],'preview':True})
  code,built=self.request(url+'/build',{'revision':pinned['revision'],'ticket':p['ticket']});self.assertEqual(code,200,built)
  self.assertEqual(len(built['items']),41);self.assertFalse(built['rebuild']);self.assertIn(first,self.photos(built))
  self.assertEqual(self.request(url+'/build',{'revision':built['revision'],'ticket':p['ticket']})[0],409)
  # Remove: the photo stays out of every rebuild until restored; the next best fills its place.
  gone=next(i['photo'] for i in built['items'] if i['photo']!=first)
  code,r=self.request(url+'/items',{'revision':built['revision'],'action':'remove','photo':gone});self.assertEqual(code,200,r)
  self.assertNotIn(gone,self.photos(r));self.assertEqual(len(r['items']),41);self.assertEqual(r['excluded'],[gone])
  code,r=self.request(url+'/build',{'revision':r['revision']});self.assertEqual(code,200,r)
  self.assertNotIn(gone,self.photos(r))
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'restore','photo':gone});self.assertEqual(r['excluded'],[])
  # Alternatives, replace, move, cover.
  target=r['items'][1]['photo']
  code,alt=self.request(f"{url}/alternatives?photo={target}&limit=3");self.assertEqual(code,200,alt)
  self.assertEqual(len(alt['alternatives']),3);self.assertTrue(set(a['photo'] for a in alt['alternatives']).isdisjoint(self.photos(r)))
  new=alt['alternatives'][0]['photo']
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'replace','photo':target,'with':new});self.assertEqual(code,200,r)
  self.assertIn(new,self.photos(r));self.assertIn(target,r['excluded'])
  self.assertEqual(self.request(url+'/items',{'revision':r['revision'],'action':'replace','photo':new,'with':'nope'})[0],400)
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'move','photo':new,'to':0});self.assertEqual(r['items'][0]['photo'],new)
  self.assertEqual(self.request(url+'/items',{'revision':r['revision'],'action':'move','photo':new,'to':99})[0],400)
  code,r=self.request(url+'/items',{'revision':r['revision'],'action':'cover','photo':new});self.assertEqual(r['cover'],new)
  # A draft has no video: approve it first (H5).
  self.assertEqual(self.request(url+'/render',{'revision':r['revision'],'quality':'1080p'})[0],400)
  self.assertEqual(self.request(url+'/video')[0],404)
  self.assertEqual(self.request(url+'/delete',{'revision':r['revision']-1})[0],409)
  self.assertEqual(self.request(url+'/delete',{'revision':r['revision']}),(200,{'ok':True}))
  self.assertEqual(self.request(url)[0],404)
 def test_family_sees_only_the_approved_version_without_hidden_photos(self):
  self.login()
  self.hide([],0)
  code,_=self.request('/api/admin/events/ny2016',{'hiddenPhotos':['ny2016-0'],'revision':0});self.assertEqual(code,200,_)
  h=self.make(occasion='newyear',minutes=60,secondsPerPhoto=2)
  self.assertNotIn('ny2016-0',self.photos(h))
  url=f"{self.api}/{h['id']}"
  self.assertEqual(self.request(f"/api/highlights/{h['id']}")[0],404)
  code,a=self.request(url+'/approve',{'revision':h['revision']});self.assertEqual(code,200,a)
  self.assertEqual(a['state'],'approved');self.assertFalse(a['pending'])
  code,fam=self.request('/api/highlights');self.assertEqual(code,200)
  self.assertEqual([(x['id'],x['title'],x['itemCount']) for x in fam['highlights']],[(h['id'],'New Year: Mia',29)])
  self.assertEqual(fam['highlights'][0]['timing'],{'title':3,'year':2,'end':3,'crossfade':0.8,'photo':2})
  # Pending edits stay with the administrator until approved again.
  code,e=self.request(url,{'revision':a['revision'],'title':'Our New Years'});self.assertTrue(e['pending'])
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['title'],'New Year: Mia')
  code,d=self.request(url+'/discard',{'revision':e['revision']});self.assertEqual((d['title'],d['pending']),('New Year: Mia',False))
  code,e=self.request(url,{'revision':d['revision'],'title':'Our New Years'})
  code,a=self.request(url+'/approve',{'revision':e['revision']})
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['title'],'Our New Years')
  # A photo hidden after approval leaves the family's show at once.
  code,one=self.request(f"/api/highlights/{h['id']}");self.assertEqual(code,200,one)
  self.assertIn('ny2017-1',{i['photo'] for i in one['items']})
  self.assertEqual(set(one['items'][0]),{'photo','full','thumb','date','year'})
  code,_=self.request('/api/admin/events/ny2017',{'hiddenPhotos':['ny2017-1'],'revision':0});self.assertEqual(code,200,_)
  one=self.request(f"/api/highlights/{h['id']}")[1]
  self.assertNotIn('ny2017-1',{i['photo'] for i in one['items']});self.assertEqual(one['itemCount'],28)
 def test_review_fixes(self):
  from hosting import highlights as H
  self.login()
  def write(h,route,**body):
   code,a=self.request(f"{self.api}/{h['id']}{route}",dict(body,revision=h['revision']));return code,a
  # Discard brings back the approved version whole, its left-out list too, so a rebuild loses nothing.
  h=self.make(people=['leo'],occasion='trips');code,h=write(h,'/approve');self.assertEqual(code,200,h)
  before=self.photos(h)
  code,e=write(h,'/items',action='remove',photo=h['items'][0]['photo']);self.assertEqual(len(e['excluded']),1)
  code,back=write(e,'/discard');self.assertEqual((self.photos(back),back['excluded']),(before,[]))
  code,p=write(back,'/build',preview=True);self.assertEqual(p['diff'],{'added':[],'removed':[]})
  # Changing who or when is on the photos needs a rebuild before approval; a title does not.
  code,s=write(back,'',people=['zoe'],occasion='');self.assertTrue(s['rebuild'])
  code,a=write(s,'/approve');self.assertEqual(code,400,a);self.assertIn('Choose the photos again',a['error'])
  code,s=write(s,'/build');self.assertFalse(s['rebuild'])
  code,s=write(s,'/approve');self.assertEqual(code,200,s)
  code,s=write(s,'',title='Zoe days');self.assertFalse(s['rebuild'])
  code,s=write(s,'/approve');self.assertEqual(code,200,s)
  code,s=write(s,'',secondsPerPhoto=20);self.assertTrue(s['rebuild'])
  # No approval when no photo of the highlight is visible.
  h=self.make(people=['leo'],occasion='events',events=['home'])
  self.assertEqual(self.request('/api/admin/events/home',{'hiddenPhotos':['home-1'],'revision':0})[0],200)
  self.assertEqual(write(h,'/approve')[0],400)
  # Remove keeps the order the administrator set; the next best photo takes the free place.
  z=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  first,last=z['items'][0]['photo'],z['items'][-1]['photo']
  code,z=write(z,'/items',action='move',photo=last,to=0)
  order=[i['photo'] for i in z['items']]
  code,z=write(z,'/items',action='remove',photo=first)
  after=[i['photo'] for i in z['items']]
  self.assertEqual(after[0],last);self.assertEqual(after[:1]+after[2:],order[:1]+order[2:]);self.assertNotIn(after[1],order)
  # The show never runs past its length because of year cards.
  y=self.make(minutes=0.5,secondsPerPhoto=5)
  self.assertLessEqual(y['summary']['seconds'],30);self.assertGreater(y['summary']['used'],0)
  exact=self.make(people=['zoe'],minutes=0.5,secondsPerPhoto=2)
  self.assertEqual((exact['summary']['used'],exact['summary']['seconds'],exact['summary']['verdict']),(11,30,'many'))
  # Birthdays two real days either side, across the turn of the year and on 29 February.
  for day,born,near in [('2020-12-29','2000-01-01',False),('2020-12-30','2000-01-01',True),('2021-01-02','2000-12-31',True),
                        ('2021-01-03','2000-12-31',False),('2020-03-02','2000-02-29',True),('2020-02-26','2000-02-29',False),
                        ('2021-03-02','2000-02-29',True),('2021-03-03','2000-02-29',False),('2021-02-26','2000-02-29',True),
                        ('1999-01-01','2000-01-01',False)]:
   self.assertEqual(H._near_birthday(day,born),near,(day,born))
  members=self.request('/api/admin/members')[1]['members']
  next(m for m in members if m['id']=='leo')['birthday']='2015-02-01'
  self.assertEqual(self.request('/api/admin/members',{'members':members})[0],200)
  self.assertEqual(self.photos(self.make(people=['leo'],occasion='birthday')),{'nm-bd'})
  # A track deleted by the music page while the request was being read is refused inside the write.
  real=H.context
  def stale():
   ctx=real(self.server.admin);ctx['tracks']['gone']=30.0;return ctx
  with patch.object(H,'context',lambda admin:stale()):
   self.assertEqual(self.request(self.api,{'people':['mia'],'tracks':['gone']})[0],400)
   self.assertEqual(write(z,'',tracks=['gone'])[0],400)
  self.assertFalse([x['id'] for x in self.request(self.api)[1]['highlights'] if x['tracks']])
 def test_unpublish_pending_and_undo_preserve_two_distinct_versions(self):
  self.login()
  h=self.make(title='Early')
  url=f"{self.api}/{h['id']}";family='/api/highlights'
  def write(h,path,**args):
   code,out=self.request(url+path,dict(revision=h['revision'],**args))
   self.assertEqual(code,200,out)
   return out
  self.assertFalse(h['undo'])
  self.assertEqual(self.request(url+'/unpublish',{'revision':h['revision']})[0],400)
  approved=write(h,'/approve')
  before=self.request(family+'?watch=1')[1]
  self.assertNotIn('undo',before['highlights'][0])
  self.assertEqual(before['highlights'][0]['title'],'Early')
  pending=write(approved,'',title='Later')
  self.assertTrue(pending['pending'])
  self.assertEqual(self.request(family+'?watch=1')[1],before)
  self.assertEqual(self.request(url+'/unpublish',{'revision':approved['revision']})[0],409)
  private=write(pending,'/unpublish')
  self.assertEqual((private['state'],private['pending'],private['title'],private['approved']),('draft',False,'Later',None))
  self.assertEqual(private['undo'],'unpublish')
  self.assertEqual(self.request(family)[1],{'highlights':[]})
  self.assertEqual(self.request(family+'/'+h['id'])[0],404)
  self.assertNotEqual(self.request(family+'?after='+before['watch'])[1]['watch'],before['watch'])
  with opened(self.server.store.db) as db:
   self.assertEqual(db.execute('SELECT published FROM highlight WHERE id=?',(h['id'],)).fetchone()[0],None)
   self.assertEqual(db.execute("SELECT kind FROM admin_log WHERE action='highlight-unpublish'").fetchone()[0],h['id'])
  back=write(private,'/undo')
  self.assertTrue(back['pending']);self.assertEqual(back['title'],'Later')
  self.assertEqual(self.request(family)[1]['highlights'],before['highlights'])
  self.assertEqual(self.request(url+'/undo',{'revision':private['revision']})[0],409)
  code,error=self.request(url+'/undo',{'revision':back['revision']})
  self.assertEqual(code,400);self.assertIn('no change left',error['error'])
  after=write(back,'/approve')
  self.assertEqual(after['undo'],'reapprove')
  self.assertEqual(self.request(family)[1]['highlights'][0]['title'],'Later')
  back=write(after,'/undo')
  self.assertEqual(self.request(family)[1]['highlights'],before['highlights'])
  original=write(back,'/discard')
  self.assertEqual(original['title'],'Early')
  self.assertEqual(write(original,'/undo')['title'],'Later')
 def test_undo_approval_to_draft_and_no_snapshot_after_delete(self):
  self.login()
  h=self.make();url=f"{self.api}/{h['id']}"
  code,a=self.request(url+'/approve',{'revision':h['revision']});self.assertEqual(code,200,a)
  self.assertEqual(a['undo'],'approve')
  code,u=self.request(url+'/undo',{'revision':a['revision']});self.assertEqual(code,200,u)
  self.assertEqual((u['state'],u['pending'],u['items'],u['undo']),('draft',False,h['items'],''))
  self.assertFalse(self.request('/api/highlights')[1]['highlights'])
  code,a=self.request(url+'/approve',{'revision':u['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request(url+'/delete',{'revision':a['revision']})[0],200)
  with opened(self.server.store.db) as db:
   self.assertFalse(db.execute('SELECT 1 FROM highlight_undo WHERE highlight=?',(h['id'],)).fetchall())
 def test_one_step_undo_restores_exact_selection_and_never_rewinds_revision(self):
  self.login()
  h=self.make(people=['zoe'],minutes=0.8,secondsPerPhoto=2)
  url=f"{self.api}/{h['id']}"
  def write(h,path,**args):
   code,out=self.request(url+path,dict(revision=h['revision'],**args))
   self.assertEqual(code,200,out);return out
  def stable(row):return {k:v for k,v in row.items() if k not in ('revision','updated','undo','diff')}
  photo=h['items'][1]['photo']
  spare=self.request(url+'/alternatives?photo='+photo)[1]['alternatives'][0]['photo']
  for action,data in [('remove',{}),('cover',{}),('move',{'to':4}),('replace',{'with':spare}),('pin',{})]:
   with self.subTest(action=action):
    edit=write(h,'/items',photo=photo,action=action,**data)
    self.assertEqual(edit['undo'],action)
    self.assertIn(self.request(url+'/items',{'action':'move','photo':photo,'to':-1,'revision':edit['revision']})[0],(400,404))
    self.assertEqual(self.request(url)[1]['undo'],action)
    restored=write(edit,'/undo')
    self.assertGreater(restored['revision'],edit['revision'])
    self.assertEqual(stable(restored),stable(h));h=restored
  settings=write(h,'',minutes=1.5)
  ticket=write(settings,'/build',preview=True)['ticket']
  self.assertEqual(self.request(url)[1]['undo'],'settings')
  built=write(settings,'/build',ticket=ticket)
  self.assertEqual(built['undo'],'build')
  self.assertEqual(stable(write(built,'/undo')),stable(settings))
 def test_a_removed_track_cannot_return_through_undo(self):
  from hosting import highlights
  self.login()
  with opened(self.server.store.db) as db:
   highlights.migrate(db)
   db.execute('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',('t1','Tune','Band',60.,1000,'mp3',0))
  h=self.make(tracks=['t1']);url=f"{self.api}/{h['id']}"
  code,e=self.request(url,{'revision':h['revision'],'tracks':[]});self.assertEqual(code,200,e)
  with opened(self.server.store.db) as db:
   self.assertEqual(highlights.detach_music(db,'t1'),[])
   db.execute("DELETE FROM music_track WHERE id='t1'")
  self.assertFalse(self.request(url)[1]['undo'])
  self.assertEqual(self.request(url+'/undo',{'revision':e['revision']})[0],400)
 def test_music_detach_and_published_tracks(self):
  from hosting import highlights
  self.login()
  with opened(self.server.store.db) as db:
   highlights.migrate(db)
   db.executemany('INSERT INTO music_track VALUES(?,?,?,?,?,?,?)',[('t1','Song','Band',60.0,1000,'mp3',0),('t2','Tune','Band',90.0,2000,'m4a',0)])
  draft=self.make(tracks=['t1'],fitMusic=True,minutes=1)
  self.assertEqual(draft['summary']['musicSeconds'],60)
  shown=self.make(tracks=['t2'])
  code,a=self.request(f"{self.api}/{shown['id']}/approve",{'revision':shown['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request('/api/highlights')[1]['highlights'][0]['tracks'],[{'id':'t2','seconds':90.0}])
  with opened(self.server.store.db) as db:
   self.assertEqual(highlights.published_tracks(db,shown['id']),['t2'])
   self.assertIsNone(highlights.published_tracks(db,draft['id']))
   self.assertEqual(highlights.detach_music(db,'t2'),[shown['id']])
   self.assertEqual(highlights.detach_music(db,'t1'),[])
  d=self.request(f"{self.api}/{draft['id']}")[1]
  self.assertEqual((d['tracks'],d['fitMusic'],d['revision']),([],False,draft['revision']+1))
  self.assertEqual(self.request(f"{self.api}/{shown['id']}")[1]['tracks'],['t2'])

class HighlightVideoTests(AdminBase):
 """4.3 H5: an approved highlight exported as an MP4. ffmpeg is swapped for a fake that records each command and
 writes the output file; the real render test runs only where ffmpeg is installed."""
 api='/api/admin/highlights'
 def setUp(self):
  super().setUp()
  if HAVE_IMAGES:
   # A photo that carries a date, a camera and a GPS position in its EXIF: none of it may reach a frame or the video.
   from PIL import Image
   im=Image.new('RGB',(400,300),(30,120,200));exif=Image.Exif()
   exif[0x010F]='CameraMaker';exif[0x0132]='2019:12:31 22:00:00'
   exif[0x8825]={1:'N',2:(38.0,42.0,0.0),3:'W',4:(9.0,8.0,0.0)}
   im.save(self.root/'media/gps.jpg','JPEG',exif=exif.tobytes())
 def extra_events(self,photos):
  def ph(ident,date):return {'id':ident,'src':'/media/gps.jpg','preview':'/media/gps.jpg','thumb':'/media/gps.jpg','date':date,'people':['Mia']}
  return [{'id':'v1','title':'Night','place':'Hillview','start':'2018-12-31','end':'2018-12-31','photos':[ph(f'v1-{n}',f'2018-12-31T2{n}:00:00') for n in range(2)]},
          {'id':'v2','title':'Night','place':'Hillview','start':'2019-12-31','end':'2019-12-31','photos':[ph('v2-0','2019-12-31T21:00:00')]}]
 def fake(self,hold=None):
  """A stand-in for ffmpeg: records the command, checks that its input frames carry no metadata, writes the output."""
  from hosting import highlight_video
  self.commands=[];self.frames_clean=[]
  def run(cmd,seconds,job,tick):
   self.commands.append(cmd)
   if HAVE_IMAGES:
    from PIL import Image
    for i,a in enumerate(cmd):
     if a=='-i' and cmd[i+1].endswith('.jpg'):
      with Image.open(cmd[i+1]) as im:self.frames_clean.append((not im.getexif(),'exif' not in im.info,im.size))
   tick(0.5)
   if hold:
    hold['started'].set()
    while not hold['go'].wait(0.02):
     if job['stop'].is_set():raise highlight_video.Stopped
   if job['stop'].is_set():raise highlight_video.Stopped
   Path(cmd[-1]).write_bytes(b'MP4-'+cmd[-1].encode()[-20:])
   tick(1.0)
  r=highlight_video.Renderer(self.server.admin,run=run,ffmpeg='/fake/ffmpeg')
  self.server.admin.highlight_video=r
  return r
 def approved(self,**body):
  code,h=self.request(self.api,{'people':['mia'],'minutes':0.5,'secondsPerPhoto':2,**body});self.assertEqual(code,200,h)
  code,a=self.request(f"{self.api}/{h['id']}/approve",{'revision':h['revision']});self.assertEqual(code,200,a);return a
 def render(self,h,quality='1080p'):
  return self.request(f"{self.api}/{h['id']}/render",{'revision':h['revision'],'quality':quality})
 def wait(self,r):
  if r.thread:r.thread.join(20)
 def get(self,h):return self.request(f"{self.api}/{h['id']}")[1]
 def test_auth_validation_render_and_download(self):
  self.assertEqual(self.request(f'{self.api}/0123456789abcdef/render',{'revision':1,'quality':'1080p'})[0],401)
  self.assertEqual(self.request(f'{self.api}/0123456789abcdef/video')[0],401)
  self.login();r=self.fake()
  code,draft=self.request(self.api,{'people':['mia'],'minutes':0.5,'secondsPerPhoto':2});self.assertEqual(code,200,draft)
  self.assertEqual(self.render(draft)[0],400)  # not approved yet
  h=self.approved()
  for body in ({'revision':h['revision']},{'revision':h['revision'],'quality':'8k'},{'revision':h['revision'],'quality':'1080p','extra':1},
               {'revision':str(h['revision']),'quality':'1080p'}):
   self.assertEqual(self.request(f"{self.api}/{h['id']}/render",body)[0],400,body)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/render",{'revision':h['revision']-1,'quality':'1080p'})[0],409)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
  code,started=self.render(h);self.assertEqual(code,200,started)
  self.assertIn(started['render']['state'],('running','done'));self.assertNotIn('digest',started['render'])
  self.wait(r)
  done=self.get(h)['render']
  self.assertEqual((done['state'],done['quality'],done['progress']),('done','1080p',1),done)
  # The page names the stage: every one of the 7 frames was prepared before ffmpeg ran.
  self.assertEqual((done['stage'],done['step'],done['steps']),('finish',7,7),done)
  self.assertEqual(done['download'],f"/api/admin/highlights/{h['id']}/video");self.assertGreater(done['bytes'],0)
  code,body=self.request(f"{self.api}/{h['id']}/video",raw=True);self.assertEqual(code,200);self.assertTrue(body.startswith(b'MP4-'))
  # The family reads the same file while the approved version is shown.
  fam=self.request('/api/highlights')[1]['highlights'][0];self.assertEqual(fam['video'],f"/api/highlights/{h['id']}/video")
  self.assertEqual(self.request(fam['video'],raw=True)[0],200)
  files=list((self.root/'uploads/highlights').glob('*.mp4'))
  self.assertEqual([f.name for f in files],[f"{h['id']}-{h['revision']}-1080p.mp4"])
  self.assertEqual(list((self.root/'uploads/highlights').glob('.work-*')),[])
  if HAVE_IMAGES:
   self.assertTrue(self.frames_clean);self.assertTrue(all(a and b and s==(1920,1080) for a,b,s in self.frames_clean),self.frames_clean)
  # Three photos over two years: title, year, two photos, year, one photo, end.
  chunk=self.commands[0];self.assertEqual(chunk.count('-i'),7)
  self.assertIn('-map_metadata',self.commands[-1]);self.assertIn('+faststart',self.commands[-1]);self.assertIn('anullsrc=r=48000:cl=stereo',self.commands[-1])
  # A 4K video replaces the 1080p one.
  code,_=self.render(h,'4k');self.assertEqual(code,200,_);self.wait(r)
  self.assertEqual(self.get(h)['render']['quality'],'4k')
  self.assertEqual([f.name for f in (self.root/'uploads/highlights').glob('*.mp4')],[f"{h['id']}-{h['revision']}-4k.mp4"])
  if HAVE_IMAGES:self.assertEqual(self.frames_clean[-1][2],(3840,2160))
  # render/delete removes the file and the download.
  code,gone=self.request(f"{self.api}/{h['id']}/render/delete",{'revision':h['revision']});self.assertEqual(code,200,gone)
  self.assertEqual(gone['render']['state'],'none');self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
 def test_a_photo_that_cannot_be_read_is_left_out_not_the_whole_video(self):
  from hosting import highlight_video
  self.login();r=self.fake();h=self.approved()
  real=highlight_video.photo_frame;first=[]
  def broken(path,source,size,caption):
   if not first:first.append(source);raise OSError('cannot identify image file')
   return real(path,source,size,caption) if HAVE_IMAGES else Path(path).write_bytes(b'jpg')
  logs=io.StringIO()
  with patch.object(highlight_video,'photo_frame',broken),patch('sys.stderr',logs):
   self.assertEqual(self.render(h)[0],200);self.wait(r)
  done=self.get(h)['render'];self.assertEqual((done['state'],done['skipped']),('done',1),done)
  self.assertIn('left out',logs.getvalue())
  # Three photos become two: 7 inputs minus one in the first part.
  self.assertEqual(self.commands[0].count('-i'),6)
  # No photo readable: the video fails with a message the page can show, and no file is kept.
  with patch.object(highlight_video,'photo_frame',lambda *a:(_ for _ in ()).throw(OSError('bad'))),patch('sys.stderr',io.StringIO()):
   self.assertEqual(self.render(self.get(h),'4k')[0],200);self.wait(r)
  failed=self.get(h)['render'];self.assertEqual((failed['state'],failed['error']),('failed','None of the photos in this highlight could be read.'),failed)
 def test_one_render_at_a_time_and_stop_leaves_no_file(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  a=self.approved();b=self.approved(title='Second')
  self.assertEqual(self.render(a)[0],200);self.assertTrue(hold['started'].wait(10))
  # While ffmpeg runs the page sees that stage, with the photos' share of the bar already filled.
  running=self.get(a)['render'];self.assertEqual((running['state'],running['stage']),('running','video'),running)
  self.assertGreaterEqual(running['progress'],0.25);self.assertEqual(running['step'],running['steps'])
  code,busy=self.render(b);self.assertEqual((code,busy.get('busy')),(409,a['id']),busy)
  self.assertEqual(self.request(f"{self.api}/{a['id']}/render/stop",{'revision':a['revision']-1})[0],409)
  code,stopped=self.request(f"{self.api}/{a['id']}/render/stop",{'revision':a['revision']});self.assertEqual(code,200,stopped)
  self.assertEqual(self.get(a)['render']['state'],'none')
  self.assertEqual(list((self.root/'uploads/highlights').iterdir()),[])
  # The album is free again.
  hold['go'].set();self.assertEqual(self.render(b)[0],200);self.wait(r)
  self.assertEqual(self.get(b)['render']['state'],'done')
 def test_a_change_during_the_render_makes_it_stale(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.assertTrue(hold['started'].wait(10))
  code,e=self.request(f"{self.api}/{h['id']}",{'revision':h['revision'],'title':'Renamed'});self.assertEqual(code,200,e)
  hold['go'].set();self.wait(r)
  self.assertEqual(self.get(h)['render']['state'],'stale')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_a_photo_hidden_during_the_render_makes_it_stale(self):
  self.login();hold=dict(started=threading.Event(),go=threading.Event());r=self.fake(hold)
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.assertTrue(hold['started'].wait(10))
  code,_=self.request('/api/admin/events/v2',{'hiddenPhotos':['v2-0'],'revision':0});self.assertEqual(code,200,_)
  hold['go'].set();self.wait(r)
  after=self.get(h);self.assertEqual(after['revision'],h['revision'])
  self.assertEqual(after['render']['state'],'stale');self.assertNotIn('download',after['render'])
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_private_export_survives_unpublish_and_restart_but_never_a_photo_hide(self):
  from hosting import highlight_video
  self.login();r=self.fake();h=self.approved()
  url=f"{self.api}/{h['id']}";family=f"/api/highlights/{h['id']}/video"
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  code,d=self.request(url+'/unpublish',{'revision':h['revision']});self.assertEqual(code,200,d)
  self.assertEqual(d['render']['download'],url+'/video')
  self.assertEqual(self.request(family,raw=True)[0],404)
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  self.assertEqual(self.request(url+'/video',raw=True)[0],200)
  code,a=self.request(url+'/undo',{'revision':d['revision']});self.assertEqual(code,200,a)
  self.assertEqual(self.request(family,raw=True)[0],200)
  code,d=self.request(url+'/unpublish',{'revision':a['revision']});self.assertEqual(code,200,d)
  self.assertEqual(self.request('/api/admin/events/v1',{'hiddenPhotos':['v1-1'],'revision':0})[0],200)
  self.assertEqual(self.request(url+'/video',raw=True)[0],404)
  code,a=self.request(url+'/undo',{'revision':d['revision']});self.assertEqual(code,200,a)
  self.assertNotIn('download',a['render'])
  self.assertEqual(self.request(family,raw=True)[0],404)
 def test_download_refused_after_a_hide_and_delete_removes_the_video(self):
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],200)
  code,_=self.request('/api/admin/events/v1',{'hiddenPhotos':['v1-1'],'revision':0});self.assertEqual(code,200,_)
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],404)
  self.assertEqual(self.request(f"/api/highlights/{h['id']}/video",raw=True)[0],404)
  self.assertEqual(self.get(h)['render']['state'],'stale');self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  # Deleting the highlight removes the file.
  self.assertTrue(list((self.root/'uploads/highlights').glob('*.mp4')))
  self.assertEqual(self.request(f"{self.api}/{h['id']}/delete",{'revision':h['revision']}),(200,{'ok':True}))
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_an_edit_after_the_video_withdraws_it_and_a_restart_removes_the_file(self):
  from hosting import highlight_video
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  code,e=self.request(f"{self.api}/{h['id']}",{'revision':h['revision'],'title':'Renamed'});self.assertEqual(code,200,e)
  self.assertEqual(e['render']['state'],'stale');self.assertNotIn('download',e['render'])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video",raw=True)[0],404)
  # The family still sees the approved version, but its video no longer matches the highlight.
  self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  self.assertEqual(len(list((self.root/'uploads/highlights').glob('*.mp4'))),1)
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_the_video_belongs_to_the_photos_in_its_plan(self):
  # A photo hidden right after the plan is made: the video is labelled with the plan's photos, so it ends stale.
  from hosting import highlight_video,highlights
  self.login();r=self.fake()
  h=self.approved()
  made=[];real_plan=highlight_video.plan;real_index=highlights.visible_index
  def plan(*a):
   out=real_plan(*a);made.append(1);return out
  def index(admin,db):
   out=real_index(admin,db)
   return {k:v for k,v in out.items() if k!='v2-0'} if made else out
  with patch.object(highlight_video,'plan',plan),patch.object(highlights,'visible_index',index):
   self.assertEqual(self.render(h)[0],200);self.wait(r)
   self.assertEqual(self.get(h)['render']['state'],'stale')
  self.assertEqual(list((self.root/'uploads/highlights').glob('*.mp4')),[])
 def test_one_year_card_per_distinct_year_even_after_a_move(self):
  from hosting import highlight_video
  self.assertEqual(highlight_video.year_cards(['2018','2019','2018','unknown','2019','unknown']),[0,1,3])
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual([i['year'] for i in h['items']],['2018','2018','2019'])
  url=f"{self.api}/{h['id']}"
  code,m=self.request(url+'/items',{'revision':h['revision'],'action':'move','photo':'v2-0','to':1});self.assertEqual(code,200,m)
  code,a=self.request(url+'/approve',{'revision':m['revision']});self.assertEqual(code,200,a)
  self.assertEqual([i['year'] for i in a['items']],['2018','2019','2018'])
  self.assertEqual(self.render(a)[0],200);self.wait(r)
  # Title, 2018, photo, 2019, photo, photo, end: no second 2018 card. 3+2+2+2+2+2+3 seconds, crossfades inside.
  chunk=self.commands[0];self.assertEqual(chunk.count('-i'),7)
  lengths=[float(c) for i,c in enumerate(chunk) if chunk[i-1]=='-t']
  self.assertAlmostEqual(sum(lengths)-0.8*6,16,places=3)
 def test_a_missing_file_offers_no_download(self):
  self.login();r=self.fake()
  h=self.approved()
  self.assertEqual(self.render(h)[0],200);self.wait(r)
  for f in (self.root/'uploads/highlights').glob('*.mp4'):f.unlink()
  after=self.get(h)['render'];self.assertEqual(after['state'],'none');self.assertNotIn('download',after)
  self.assertNotIn('video',self.request('/api/highlights')[1]['highlights'][0])
  self.assertEqual(self.request(f"{self.api}/{h['id']}/video")[0],404)
 @unittest.skipUnless(HAVE_IMAGES,'needs Pillow')
 def test_long_titles_stay_inside_the_frame(self):
  from PIL import Image,ImageDraw
  from hosting import highlight_video
  title=' '.join(['Grandmother']*10)[:120]
  for quality in ('1080p','4k'):
   size=highlight_video.SIZES[quality];path=str(self.root/f'card-{quality}.jpg')
   highlight_video.card(path,size,[(title,0.07),('2015 – 2020',0.035)])
   with Image.open(path) as im:
    g=im.convert('L');w,h=size;edge=int(w*0.04)
    self.assertLess(g.crop((0,0,edge,h)).getextrema()[1],60,quality);self.assertLess(g.crop((w-edge,0,w,h)).getextrema()[1],60,quality)
    self.assertGreater(g.getextrema()[1],200)
  d=ImageDraw.Draw(Image.new('RGB',(10,10)))
  for text in ('x'*120,title):
   f,lines=highlight_video.wrap(d,text,75,1689);self.assertLessEqual(len(lines),3)
   self.assertTrue(all(d.textlength(l,font=f)<=1689 for l in lines))
 def test_run_ffmpeg_closes_its_pipe_and_reports_progress(self):
  import gc,sys,warnings
  from hosting import highlight_video
  work=self.root/'w';work.mkdir()
  ticks=[];job=dict(work=str(work),stop=threading.Event(),proc=None)
  cmd=[sys.executable,'-c','print("out_time_us=500000");print("progress=end")','out.mp4']
  gc.collect()  # leftovers of earlier tests are collected before warnings are recorded
  with warnings.catch_warnings(record=True) as caught:
   warnings.simplefilter('always',ResourceWarning)
   highlight_video.run_ffmpeg(cmd,1,job,ticks.append)
   with self.assertRaises(RuntimeError):highlight_video.run_ffmpeg([sys.executable,'-c','import sys;sys.exit(3)','out.mp4'],1,job,ticks.append)
   gc.collect()
  self.assertEqual(ticks,[0.5]);self.assertIsNone(job['proc'])
  # Only this test's pipes and files count: a database another test left to the collector is not about ffmpeg.
  self.assertEqual([str(w.message) for w in caught if issubclass(w.category,ResourceWarning) and 'database' not in str(w.message)],[])
 def test_restart_marks_a_running_render_failed(self):
  from hosting import highlight_video
  self.login();r=self.fake()
  h=self.approved()
  root=self.root/'uploads/highlights';(root/f".work-{h['id']}").mkdir(parents=True);(root/f"{h['id']}-9-1080p.part.mp4").write_bytes(b'x')
  (root/'0000000000000000-1-1080p.mp4').write_bytes(b'orphan')
  with opened(self.server.store.db) as db:
   db.execute('UPDATE highlight SET render=? WHERE id=?',(json.dumps({'state':'running','quality':'1080p','progress':0.4,'bytes':0,'revision':h['revision']}),h['id']))
  # Seen before the renderer starts again: nothing is making it, so it has failed.
  self.assertEqual(self.get(h)['render']['state'],'failed')
  highlight_video.Renderer(self.server.admin,ffmpeg='/fake/ffmpeg')
  with opened(self.server.store.db) as db:
   stored=json.loads(db.execute('SELECT render FROM highlight WHERE id=?',(h['id'],)).fetchone()[0])
  self.assertEqual(stored['state'],'failed');self.assertEqual(list(root.iterdir()),[])
 def test_missing_ffmpeg_is_explained(self):
  from hosting import highlight_video
  self.login()
  self.server.admin.highlight_video=highlight_video.Renderer(self.server.admin)
  h=self.approved()
  with patch.object(highlight_video,'ffmpeg_path',return_value=None):
   code,e=self.render(h)
  self.assertEqual(code,503);self.assertIn('ffmpeg',e['error'])
 def test_commands_for_sizes_and_music_ends(self):
  from hosting import highlight_video as v
  frames=[{'path':'/w/a.jpg','zoom':True},{'path':'/w/b.jpg','zoom':False}]
  for quality,size in (('1080p','1920x1080'),('4k','3840x2160')):
   cmd=v.chunk_command('ffmpeg',frames,[3,2],[3.8,2],v.SIZES[quality],'/w/p.mp4')
   graph=cmd[cmd.index('-filter_complex')+1]
   self.assertIn(f's={size}',graph);self.assertIn(f"scale=w={size.replace('x',':h=')}:in_range=full:out_range=tv",graph)
   self.assertEqual(cmd[cmd.index('-color_range')+1],'tv');self.assertEqual(cmd[cmd.index('-colorspace')+1],'bt709')
   self.assertIn('xfade=transition=fade:duration=0.8:offset=3.000',graph)
   self.assertEqual(cmd[cmd.index('-t')+1],'3.800')
  p=dict(seconds=20,musicSeconds=12,musicEnd='loop')
  loop=v.final_command('ffmpeg','/w/parts.txt','/w/m.m4a',p,'/w/out.mp4')
  self.assertIn('-stream_loop',loop);graph=loop[loop.index('-filter_complex')+1]
  self.assertIn('atrim=0:20.000',graph);self.assertIn('afade=t=out:st=18.000:d=2',graph)
  once=v.final_command('ffmpeg','/w/parts.txt','/w/m.m4a',dict(p,musicEnd='once'),'/w/out.mp4')
  self.assertNotIn('-stream_loop',once);self.assertIn('afade=t=out:st=10.000:d=2',once[once.index('-filter_complex')+1])
  for cmd in (loop,once):
   for flag in ('-map_metadata','-map_chapters','+faststart','libx264','yuv420p','aac','-color_range','bt709'):self.assertIn(flag,cmd)
   self.assertEqual(cmd[cmd.index('-map_metadata')+1],'-1')
  self.assertEqual(loop[loop.index('concat')+1:loop.index('concat')+3],['-i','/w/parts.txt'])
  self.assertEqual(v.age_text(1,'uk',{'{n} year old':'{n} рік'}),'1 рік');self.assertEqual(v.age_text(3,'en',{}),'3 years old')
 def test_real_render_of_a_long_show_joins_its_parts(self):
  # Past CHUNK slides the video is made in parts that follow each other without losing a picture. Real ffmpeg, made-up cards, with music.
  from hosting import highlight_video as v
  if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and HAVE_IMAGES):
   if os.environ.get('OURDAYS_REQUIRE_FFMPEG')=='1':self.fail('OURDAYS_REQUIRE_FFMPEG is set but ffmpeg, ffprobe or Pillow is missing')
   self.skipTest('needs ffmpeg, ffprobe and Pillow')
  r=v.Renderer(self.server.admin);r._current=lambda job:(job['revision'],job['digest'])
  count=2*v.CHUNK['1080p']+5;segments=[dict(kind='card',seconds=1,lines=[(f'Slide {n}',0.1)]) for n in range(count)]
  music=self.root/'tone.m4a'
  subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','sine=frequency=440:duration=20','-c:a','aac',str(music)],check=True)
  p=dict(size=(640,360),quality='1080p',segments=segments,photos=[],seconds=count,tracks=[str(music)],musicSeconds=20,musicEnd='loop')
  ident='0123456789abcdef';work=v.video_root(self.server.admin)/f'.work-{ident}';work.mkdir(parents=True)
  job=dict(id=ident,revision=1,quality='1080p',digest='x',stop=threading.Event(),proc=None,work=str(work),progress=0.0,saved=0.0,
           render=dict(state='running',quality='1080p',progress=0,stage='photos',step=0,steps=count))
  stages=[];job['tick']=lambda share,stage=None,step=None:stages.append(stage) if stage and (not stages or stages[-1]!=stage) else None
  logs=io.StringIO()
  with patch('sys.stderr',logs):r._work(job,p,shutil.which('ffmpeg'))
  self.assertEqual(stages,['photos','video','music','finish'],logs.getvalue())
  path=v.video_path(self.server.admin,ident,1,'1080p');self.assertTrue(path.is_file(),logs.getvalue()[-3000:])
  info=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,check=True).stdout)
  self.assertAlmostEqual(float(info['format']['duration']),count,delta=0.4)
  self.assertEqual([int(s['nb_frames']) for s in info['streams'] if s['codec_type']=='video'],[count*v.FPS])
  self.assertEqual(sorted(s['codec_type'] for s in info['streams']),['audio','video'])
 def test_real_render_has_the_size_codecs_and_no_metadata(self):
  from hosting import highlight_video
  if not (shutil.which('ffmpeg') and shutil.which('ffprobe') and HAVE_IMAGES):
   # CI installs ffmpeg on one job and sets this flag there, so a missing ffmpeg cannot hide a regression.
   if os.environ.get('OURDAYS_REQUIRE_FFMPEG')=='1':self.fail('OURDAYS_REQUIRE_FFMPEG is set but ffmpeg, ffprobe or Pillow is missing')
   self.skipTest('needs ffmpeg, ffprobe and Pillow')
  self.login()
  r=self.server.admin.highlight_video=highlight_video.Renderer(self.server.admin)
  h=self.approved(yearCards=False,zoom=False)
  code,_=self.render(h);self.assertEqual(code,200,_);r.thread.join(300)
  out=self.get(h)['render'];self.assertEqual(out['state'],'done',out)
  path=next((self.root/'uploads/highlights').glob('*.mp4'))
  info=json.loads(subprocess.run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(path)],capture_output=True,check=True).stdout)
  video=next(s for s in info['streams'] if s['codec_type']=='video');audio=next(s for s in info['streams'] if s['codec_type']=='audio')
  self.assertEqual((video['codec_name'],video['width'],video['height'],video['pix_fmt']),('h264',1920,1080,'yuv420p'))
  self.assertEqual((video.get('color_range'),video.get('color_space')),('tv','bt709'))
  self.assertEqual(audio['codec_name'],'aac')
  # Title 3 s, three photos of 2 s, end 3 s.
  self.assertAlmostEqual(float(info['format']['duration']),12,delta=0.3)
  tags={k.lower() for s in [info['format'],video,audio] for k in s.get('tags',{})}
  self.assertFalse(tags & {'location','location-eng','com.apple.quicktime.location.iso6709','creation_time','date','make','model'},tags)
  self.assertNotIn(b'+38.',path.read_bytes());self.assertNotIn(b'CameraMaker',path.read_bytes())

if __name__=='__main__':unittest.main()
