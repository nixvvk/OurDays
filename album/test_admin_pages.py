"""Album pages, favourites, downloads, originals, and focus tests."""
import io,json,os,shutil,sqlite3,subprocess,tempfile,threading,time,unittest,urllib.parse,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
from hosting.shared_edits import Store,hash_password,check_password,archive_fold,archive_load,opened,before_birth
from test_admin_base import AdminBase,HAVE_IMAGES,PASSWORD,album_jpeg,checked,new_event

class FavouritesTests(AdminBase):
 """A heart on a photo: one list for the whole family, set without signing in, never showing a hidden photo."""
 def marked(self):return self.request('/api/favourites')[1]['photos']
 def rows(self):
  with self.server.store.connect() as db:return [r[0] for r in db.execute('SELECT photo FROM favourites ORDER BY photo')]
 def test_a_heart_is_set_listed_with_its_year_and_taken_off(self):
  self.assertEqual(self.request('/api/favourites'),(200,{'photos':{}}))
  status,d=self.request('/api/favourites',{'photo':'photo-a','on':True});self.assertEqual((status,d),(200,{'photo':'photo-a','on':True,'photos':{'photo-a':'2020'}}))
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-c','on':True})   # a second heart on the same photo changes nothing
  self.assertEqual(self.marked(),{'photo-a':'2020','photo-c':'2020'});self.assertEqual(self.rows(),['photo-a','photo-c'])
  status,d=self.request('/api/favourites',{'photo':'photo-a','on':False});self.assertEqual((status,d['photos']),(200,{'photo-c':'2020'}))
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':False})[0],200)   # taking off a heart that is not there is fine
 def test_only_photos_the_album_shows_and_only_well_formed_requests(self):
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-nowhere','on':True}),(404,{'error':'Photo not found'}))
  for payload in ({'photo':'photo-a'},{'photo':'photo-a','on':'yes'},{'photo':5,'on':True},{'photo':'','on':True},{'photo':'x'*201,'on':True},['photo-a']):
   self.assertEqual(self.request('/api/favourites',payload)[0],400,payload)
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True,'note':'x'*2000})[0],400)   # too large
  req=urllib.request.Request(self.url+'/api/favourites',data=b'{"photo":"photo-a","on":true}',headers={'Content-Type':'text/plain'})
  with self.assertRaises(urllib.error.HTTPError) as e:urllib.request.urlopen(req)
  self.assertEqual(e.exception.code,415)
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True},headers={'Origin':'http://elsewhere.example'})[0],403)   # another site cannot set hearts
  self.assertEqual(self.rows(),[])
 def test_a_hidden_photo_is_not_listed_and_its_heart_returns_with_it(self):
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-b','on':True})
  self.hide(['photo-a']);self.assertEqual(self.marked(),{'photo-b':'2020'})
  self.assertEqual(self.request('/api/favourites',{'photo':'photo-a','on':True})[0],404)   # no heart for a hidden photo
  self.login();self.assertEqual(self.request('/api/admin/restore',{'photo':'photo-a'})[0],200)
  self.assertEqual(self.marked(),{'photo-a':'2020','photo-b':'2020'})
 def test_a_photo_deleted_for_good_loses_its_heart(self):
  self.request('/api/favourites',{'photo':'photo-a','on':True});self.request('/api/favourites',{'photo':'photo-b','on':True})
  self.hide(['photo-a']);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-a','confirm':'photo-a'})[0],200)
  self.assertEqual(self.rows(),['photo-b']);self.assertEqual(self.marked(),{'photo-b':'2020'})

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow')
class DownloadTests(AdminBase):
 """Photos as files, for printing: only what the album shows, named by capture time, with nothing descriptive inside."""
 def extra_events(self,photos):
  return [{'id':'twins','title':'Twins','place':'Sea','start':'2020-07-01','end':'2020-07-01','cover':'photo-x','photos':[{'id':f'photo-{n}','src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':'2020-07-01T09:30:00'} for n in 'xy']}]
 def setUp(self):
  super().setUp();global Image,ImageOps,PngInfo;from PIL import Image,ImageOps;from PIL.PngImagePlugin import PngInfo
 def stored(self,name):return Image.open(io.BytesIO((self.root/f'media/{name}.jpg').read_bytes()))
 def fetch(self,path):
  try:
   with urllib.request.urlopen(self.url+path) as r:return r.status,dict(r.headers),r.read()
  except urllib.error.HTTPError as e:return e.code,dict(e.headers),e.read()
 def archive(self,photos,title='Summer'):
  status,d=self.request('/api/download',{'photos':photos,'title':title});self.assertEqual(status,200,d);return d
 def names(self,url):
  status,headers,body=self.fetch(url);self.assertEqual(status,200);z=zipfile.ZipFile(io.BytesIO(body));self.assertIsNone(z.testzip());return [i.filename for i in z.infolist()]
 def test_one_photo_is_saved_under_its_capture_time(self):
  status,headers,body=self.fetch('/api/download/photo/photo-a');self.assertEqual(status,200)
  self.assertEqual(headers['Content-Type'],'image/jpeg');self.assertIn('attachment; filename="2020-05-01_10-00-00.jpg"',headers['Content-Disposition']);self.assertEqual(headers['Cache-Control'],'no-store')
  self.assertEqual(Image.open(io.BytesIO(body)).size,self.stored('a').size)
  self.assertEqual(self.fetch('/api/download/photo/photo-nowhere')[0],404);self.assertEqual(self.fetch('/api/download/photo/..%2Fedits.sqlite3')[0],404)
  self.assertTrue(self.request('/api/album-edits')[1]['downloads'])
 def test_a_downloaded_file_carries_no_location_camera_or_comment(self):
  picture=Image.new('RGB',(64,48),(90,120,150));exif=Image.Exif();exif[0x010F]='Camera';exif[0x8825]={1:'N',2:(38.0,43.0,0.0),3:'W',4:(9.0,8.0,0.0)}
  picture.save(self.root/'media/a.jpg','JPEG',exif=exif,comment=b'made at home');stored=self.stored('a')
  self.assertTrue(stored.getexif().get_ifd(0x8825));self.assertIn(b'made at home',(self.root/'media/a.jpg').read_bytes())
  for body in (self.fetch('/api/download/photo/photo-a')[2],zipfile.ZipFile(io.BytesIO(self.fetch(self.archive(['photo-a'])['url'])[2])).read('2020-05-01_10-00-00.jpg')):
   saved=Image.open(io.BytesIO(body));self.assertEqual(len(saved.getexif()),0);self.assertFalse(saved.getexif().get_ifd(0x8825))
   self.assertEqual([k for k,_ in saved.applist],['APP0']);self.assertNotIn(b'made at home',body);self.assertNotIn(b'Camera',body)
   self.assertEqual(saved.tobytes(),stored.tobytes())   # the picture itself is untouched
 def test_a_picture_stored_turned_keeps_only_the_mark_that_turns_it(self):
  exif=Image.Exif();exif[0x0112]=6;exif[0x010F]='Camera';exif[0x8825]={1:'N'};Image.new('RGB',(64,48),(10,20,30)).save(self.root/'media/b.jpg','JPEG',exif=exif)
  body=self.fetch('/api/download/photo/photo-b')[2];saved=Image.open(io.BytesIO(body))
  self.assertEqual(dict(saved.getexif()),{0x0112:6});self.assertFalse(saved.getexif().get_ifd(0x8825));self.assertNotIn(b'Camera',body)
  self.assertEqual(saved.tobytes(),self.stored('b').tobytes());self.assertEqual(ImageOps.exif_transpose(saved).size,(48,64))
 def test_a_file_with_more_than_one_picture_inside_is_redrawn(self):
  def jpeg(colour,**more):
   out=io.BytesIO();Image.new('RGB',(64,48),colour).save(out,'JPEG',**more);return out.getvalue()
  exif=Image.Exif();exif[0x8825]={1:'N'}
  for name,content in (('a',jpeg((200,10,10))+jpeg((10,200,10),exif=exif,comment=b'SECOND PICTURE')),('b',jpeg((10,10,200))+b'MOVING-PHOTO-DATA'*20),('c',None)):
   if content is None:   # another format behind a .jpg name
    out=io.BytesIO();info=PngInfo();info.add_text('Location','SECRET PLACE');Image.new('RGB',(64,48),(9,9,9)).save(out,'PNG',pnginfo=info);content=out.getvalue()
   (self.root/f'media/{name}.jpg').write_bytes(content);body=self.fetch(f'/api/download/photo/photo-{name}')[2];saved=Image.open(io.BytesIO(body))
   self.assertEqual((saved.format,saved.size,len(saved.getexif())),('JPEG',(64,48),0));self.assertEqual(body.count(b'\xff\xd8\xff'),1)
   for secret in (b'SECOND PICTURE',b'MOVING-PHOTO-DATA',b'SECRET PLACE'):self.assertNotIn(secret,body)
  # a phone's HDR photo: the picture and a second one (a gain map) in one file
  out=io.BytesIO();Image.new('RGB',(64,48),(200,200,10)).save(out,'MPO',save_all=True,append_images=[Image.new('RGB',(32,24),(1,2,3))]);(self.root/'media/a.jpg').write_bytes(out.getvalue())
  self.assertEqual(Image.open(io.BytesIO(out.getvalue())).format,'MPO');body=self.fetch('/api/download/photo/photo-a')[2];saved=Image.open(io.BytesIO(body))
  self.assertEqual((saved.format,saved.size,body.count(b'\xff\xd8\xff')),('JPEG',(64,48),1))
 def test_a_set_of_photos_comes_as_one_archive_named_by_capture_time(self):
  d=self.archive(['photo-c','photo-a','photo-a','photo-nowhere','photo-x','photo-y'],'Porto · 1–3 May 2020 / ..\\x');self.assertEqual(d['photos'],4);self.assertRegex(d['url'],'^/api/download/[A-Za-z0-9_-]{20,40}$')
  self.assertEqual(d['bytes'],sum((self.root/f'media/{n}.jpg').stat().st_size for n in 'caaa'))
  status,headers,body=self.fetch(d['url']);self.assertEqual(status,200);self.assertEqual(headers['Content-Type'],'application/zip')
  self.assertIn('attachment; filename="photos.zip"',headers['Content-Disposition']);self.assertIn("filename*=UTF-8''"+urllib.parse.quote('Porto · 1–3 May 2020 .. x.zip'),headers['Content-Disposition'])
  z=zipfile.ZipFile(io.BytesIO(body));self.assertIsNone(z.testzip())
  self.assertEqual([i.filename for i in z.infolist()],['2020-05-03_10-00-00.jpg','2020-05-01_10-00-00.jpg','2020-07-01_09-30-00.jpg','2020-07-01_09-30-00_2.jpg'])   # the order asked for; the same second twice gets a number
  self.assertEqual(z.infolist()[0].date_time,(2020,5,3,10,0,0));self.assertEqual(Image.open(io.BytesIO(z.read('2020-05-03_10-00-00.jpg'))).size,self.stored('c').size)
  self.assertEqual(self.names(d['url']),[i.filename for i in z.infolist()])   # the address works again within its minutes
 def test_hidden_photos_never_leave_the_album(self):
  d=self.archive(['photo-a','photo-b','photo-c']);self.hide(['photo-b'])
  self.assertEqual(self.names(d['url']),['2020-05-01_10-00-00.jpg','2020-05-03_10-00-00.jpg'])   # hidden after the archive was prepared
  self.assertEqual(self.fetch('/api/download/photo/photo-b')[0],404)
  self.assertEqual(self.request('/api/download',{'photos':['photo-b'],'title':''}),(404,{'error':'Photo not found'}))
  self.assertEqual(self.archive(['photo-a','photo-b'])['photos'],1)
 def test_only_well_formed_requests_and_addresses_that_are_still_valid(self):
  for payload in ({'photos':[]},{'photos':'photo-a'},{'photos':['photo-a',5]},{'photos':['']},{'photos':['photo-a'],'title':5},{'photos':['photo-a'],'title':'x'*301},{'title':'x'},['photo-a']):
   self.assertEqual(self.request('/api/download',payload),(400,{'error':'Invalid request'}),payload)
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']})[0],200)   # a title is optional
  self.assertEqual(self.request('/api/download',{'photos':[f'photo-{n}' for n in range(2001)]}),(400,{'error':'Too many photos for one download'}))
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']},{'Origin':'http://elsewhere.example'})[0],403)
  self.assertEqual(self.request('/api/download',{'photos':['photo-a']},{'Content-Type':'text/plain'})[0],415)
  self.assertEqual(self.fetch('/api/download/'+'a'*24)[0],404);self.assertEqual(self.fetch('/api/download/short')[0],404)
  d=self.archive(['photo-a']);token=d['url'].rsplit('/',1)[1];kept=self.server.admin.downloads;kept.prepared[token]=(time.time()-1,*kept.prepared[token][1:])
  status,headers,body=self.fetch(d['url']);self.assertEqual((status,json.loads(body)),(404,{'error':'This download is no longer available. Start it again'}))
  for n in range(60):self.archive(['photo-a'])
  self.assertLessEqual(len(kept.prepared),50)   # prepared archives are not remembered without end

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class OriginalsTests(AdminBase):
 """The file as it was uploaded stays as the original: prints are made from it, and it is never served as it is."""
 uploads=True
 fetch=DownloadTests.fetch
 def setUp(self):
  super().setUp();global Image,ImageDraw,ImageOps,PngInfo;from PIL import Image,ImageDraw,ImageOps;from PIL.PngImagePlugin import PngInfo
  self.store=self.server.uploads;self.store.ocr_function=lambda p:{'suspected':False,'reason':''};self.store.available=True
 def picture(self,seed=1,size=(3000,2000),kind='JPEG',turn=6):
  """A large made-up photo with a place, a camera name and a comment inside."""
  im=Image.new('RGB',size,(40+seed*20,90,130));d=ImageDraw.Draw(im)
  for n in range(14):d.rectangle((n*size[0]//14,60+n*40*seed%900,n*size[0]//14+90,size[1]-80-n*30),fill=((n*37+seed*61)%255,(seed*83)%255,n*17))
  exif=Image.Exif();exif[0x010F]='SECRET CAMERA';exif[36867]='2020:05:02 12:00:00';exif[0x8825]={1:'N',2:(38.0,43.0,0.0),3:'W',4:(9.0,8.0,0.0)}
  if turn:exif[0x0112]=turn
  out=io.BytesIO()
  if kind=='JPEG':im.save(out,'JPEG',quality=92,exif=exif,comment=b'SECRET COMMENT')
  elif kind=='PNG':info=PngInfo();info.add_text('Location','SECRET PLACE');im.save(out,'PNG',pnginfo=info)
  else:im.save(out,kind,exif=exif.tobytes())
  return out.getvalue()
 def receive(self,content,name='f.jpg'):
  b=self.store.create({'title':'','place':'','target':'event','kind':'day'})['id'];i=self.store.receive(b,name.replace('.','-'),name,io.BytesIO(content),len(content))['id'];self.store.process_one();checked(self.store,b)
  return b,i,next(f for f in self.store.batch(b)['files'] if f['id']==i)
 def publish(self,content,name='f.jpg'):
  b,i,f=self.receive(content,name);self.store.rebuild_index();checked(self.store,b)
  self.store.publish(b,{'photos':[{'id':i,'members':['ben'],'date':'2020-05-02T12:00:00','differentPhoto':True}]});return i
 def originals(self):return sorted(p.name for p in (self.store.root/'originals').iterdir())
 def test_the_uploaded_file_is_kept_as_it_was_and_is_never_served(self):
  content=self.picture();i=self.publish(content)
  self.assertEqual(self.originals(),[i+'.jpg']);self.assertEqual((self.store.root/'originals'/(i+'.jpg')).read_bytes(),content);self.assertEqual(list((self.store.root/'raw').iterdir()),[])
  self.assertTrue(self.request('/api/uploads/status')[1]['keepsOriginals'])
  # what the album shows is still its own small copy, without any descriptive data
  status,headers,shown=self.fetch(f'/api/upload-media/{i}/full');self.assertEqual(status,200);self.assertEqual(max(Image.open(io.BytesIO(shown)).size),2000)
  for secret in (b'SECRET CAMERA',b'SECRET COMMENT',b'GPS'):self.assertNotIn(secret,shown)
  # ... and no address hands out the original itself
  for path in (f'/api/upload-media/{i}/original',f'/api/upload-media/{i}/raw',f'/uploads/originals/{i}.jpg',f'/api/uploads/originals/{i}.jpg',f'/api/admin/media/upload-{i}/original'):self.assertIn(self.fetch(path)[0],(401,404),path)
 def test_a_download_is_made_from_the_original_at_full_size(self):
  content=self.picture();i=self.publish(content);source=Image.open(io.BytesIO(content))
  status,headers,body=self.fetch(f'/api/download/photo/upload-{i}');self.assertEqual(status,200);saved=Image.open(io.BytesIO(body))
  self.assertEqual(saved.size,(3000,2000));self.assertEqual(saved.tobytes(),source.tobytes())   # the picture of the original, not recompressed
  self.assertEqual(dict(saved.getexif()),{0x0112:6});self.assertEqual(ImageOps.exif_transpose(saved).size,(2000,3000))   # only the mark that turns it
  for secret in (b'SECRET CAMERA',b'SECRET COMMENT',b'GPS',b'2020:05:02'):self.assertNotIn(secret,body)
  status,d=self.request('/api/download',{'photos':['upload-'+i,'photo-a'],'title':'Mixed'});self.assertEqual((status,d['photos']),(200,2))
  z=zipfile.ZipFile(io.BytesIO(self.fetch(d['url'])[2]));self.assertEqual(z.read('2020-05-02_12-00-00.jpg'),body);self.assertEqual(len(z.infolist()),2)
 def test_other_formats_are_handed_out_as_jpeg_at_full_size(self):
  for kind,name,secrets in (('PNG','p.png',(b'SECRET PLACE',)),('HEIF','h.heic',(b'SECRET CAMERA',b'GPS'))):
   content=self.picture(3 if kind=='PNG' else 5,(2400,1600),kind,turn=0);i=self.publish(content,name)
   self.assertIn(i+('.png' if kind=='PNG' else '.heic'),self.originals())
   body=self.fetch(f'/api/download/photo/upload-{i}')[2];saved=Image.open(io.BytesIO(body))
   self.assertEqual((saved.format,saved.size,len(saved.getexif())),('JPEG',(2400,1600),0))
   for secret in secrets:self.assertNotIn(secret,body)
 def test_duplicates_and_unreadable_files_leave_nothing_behind(self):
  content=self.picture();i=self.publish(content)
  b,again,f=self.receive(content,'again.jpg');self.assertEqual(f['status'],'duplicate')
  b,bad,f=self.receive(b'this is not a picture','bad.jpg');self.assertEqual(f['status'],'error')
  self.assertEqual(self.originals(),[i+'.jpg']);self.assertEqual(list((self.store.root/'raw').iterdir()),[])
 def test_deleting_a_photo_for_good_erases_its_original(self):
  i=self.publish(self.picture());pid='upload-'+i;self.hide([pid]);self.assertEqual(self.originals(),[i+'.jpg'])   # hidden: still kept, it can come back
  self.assertEqual(self.fetch('/api/download/photo/'+pid)[0],404)
  self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':pid,'confirm':pid})[0],200);self.assertEqual(self.originals(),[])
 def test_a_photo_uploaded_before_originals_were_kept_downloads_as_the_albums_copy(self):
  i=self.publish(self.picture());(self.store.root/'originals'/(i+'.jpg')).unlink()
  saved=Image.open(io.BytesIO(self.fetch(f'/api/download/photo/upload-{i}')[2]));self.assertEqual(max(saved.size),2000);self.assertEqual(len(saved.getexif()),0)

class FocusTests(AdminBase):
 """Where crops of photos should stay: stored as numbers, served with the photo, gone with the photo."""
 uploads=HAVE_IMAGES
 def year(self):return {p['id']:p for e in self.request('/api/library/year/2020')[1]['events'] for p in e['photos']}
 def test_focus_points_are_checked_stored_and_served(self):
  store=self.server.store
  for bad in ([{'photo':'photo-a','x':1.2,'y':.5}],[{'photo':'photo-a','x':'left','y':.5}],[{'photo':'../a','x':.5,'y':.5}],[{'photo':'photo-a','x':True,'y':.5}],['photo-a'],[{'x':.5,'y':.5}]):
   with self.assertRaises(ValueError):store.focus_add(bad,apply=True)
  rows=[{'photo':'photo-a','x':.5,'y':.2},{'photo':'photo-b','x':.25,'y':.75},{'photo':'not-in-the-album','x':.5,'y':.5}]
  self.assertEqual(store.focus_add(rows),{'rows':3,'new':3,'changed':0,'applied':False})   # a dry run stores nothing
  if self.uploads:self.assertNotIn('focus',self.year()['photo-a'])
  self.assertEqual(store.focus_add(rows,apply=True)['applied'],True)
  self.assertEqual(store.focus_add([{'photo':'photo-a','x':.5,'y':.3}],apply=True),{'rows':1,'new':0,'changed':1,'applied':True})
  with sqlite3.connect(self.root/'edits.sqlite3') as con:
   self.assertEqual(dict((p,(x,y)) for p,x,y in con.execute('SELECT photo,x,y FROM photo_focus'))['photo-a'],(.5,.3))
   self.assertEqual([r[0] for r in con.execute("SELECT kind FROM admin_log WHERE action='focus-add'")],['3','1'])
  if not self.uploads:return
  shown=self.year();self.assertEqual((shown['photo-a']['focus'],shown['photo-b']['focus']),([.5,.3],[.25,.75]));self.assertNotIn('focus',shown['photo-c'])
  # A photo deleted for good takes its focus point with it.
  self.hide(['photo-b']);self.login();self.assertEqual(self.request('/api/admin/delete',{'photo':'photo-b','confirm':'photo-b'})[0],200)
  with sqlite3.connect(self.root/'edits.sqlite3') as con:self.assertEqual(sorted(r[0] for r in con.execute('SELECT photo FROM photo_focus')),['not-in-the-album','photo-a'])
 def test_cover_fits_groups_and_prefers_larger_faces_when_space_is_tight(self):
  from hosting.cover_evidence import face_focus
  self.assertIsNone(face_focus([(.1,.2,0,.2),(1,.1,.4,.4),(float('nan'),0,1,1)],1))
  boxes=[(.04,.1,.08,.2),(.13,.1,.08,.2),(.43,.1,.09,.2)]
  self.assertEqual(face_focus(boxes,2),[.28,.2])
  # A wide frame cannot show both ends of this portrait.
  self.assertEqual(face_focus([(.35,.03,.3,.28),(.44,.8,.12,.1)],.75),[.5,.17])
  self.assertEqual(face_focus([(-.05,.2,.3,.3)],1),[.125,.35])
  side_by_side=[(.05,.4,.24,.2),(.85,.45,.10,.10)]
  self.assertEqual(face_focus(side_by_side,1),[.5,.5])
  self.assertEqual(face_focus(side_by_side,1,1),[.17,.5])
  # Three small background detections on the far edge must not win on count.
  portrait=[(.1,.2,.3,.4),(.77,.74,.03,.04),(.83,.71,.04,.06),(.9,.69,.03,.05)]
  for turn in (0,1):
   self.assertEqual(face_focus(portrait,2,turn),[.25,.4])

 @unittest.skipUnless(HAVE_IMAGES,'requires image support')
 def test_live_crop_point_tracks_the_pass_but_keeps_manual_focus_and_cover(self):
  admin=self.server.admin
  people=admin.people
  chosen=self.request('/api/library/year/2020')[1]['events'][0]['cover']
  self.assertNotIn('focus',self.year()['photo-a'])
  people.path=self.root/'crop-index.sqlite3'
  with opened(people.path) as index:
   index.executescript("""
    CREATE TABLE meta(generation);
    INSERT INTO meta VALUES('ready');
    CREATE TABLE face(photo,x,y,w,h,vector);
    INSERT INTO face VALUES('photo-a',.1,.2,.2,.2,'test-only');
    INSERT INTO face VALUES('photo-b',.4,.1,.1,.2,'test-only');
   """)
  def active(token):
   with opened(admin.store.db) as db:
    db.execute('UPDATE people_generation SET active=?,ready=revision',(token,))
  active('previous')
  self.assertNotIn('focus',self.year()['photo-a'])
  active('ready')
  self.assertEqual(self.year()['photo-a']['focus'],[.2,.3])
  admin.store.focus_add([dict(photo='photo-b',x=.8,y=.1)],apply=True)
  self.assertEqual(self.year()['photo-b']['focus'],[.8,.1])
  with opened(admin.store.db) as db:
   db.execute("INSERT INTO settings VALUES('photo.turn.photo-a','1','now')")
   db.execute('UPDATE people_generation SET ready=revision')
  self.assertEqual(self.year()['photo-a']['focus'],[.7,.2])
  events=self.request('/api/library/year/2020')[1]['events']
  self.assertEqual(events[0]['cover'],chosen)
  self.assertNotIn('test-only',json.dumps(events))
  with opened(admin.store.db) as db:db.execute('UPDATE people_generation SET revision=revision+1')
  self.assertNotIn('focus',self.year()['photo-a'])
  self.assertEqual(self.year()['photo-b']['focus'],[.8,.1])
  self.hide(['photo-a'])
  active('ready')
  self.assertNotIn('photo-a',self.year())

 def test_missing_main_language_name_repaired_once_at_startup_with_activity_log(self):
  import json
  from hosting import home_rules, shared_edits
  db_path=self.root/'edits.sqlite3'
  members=self.server.store.site_settings()['members']
  # Simulate an album saved by an earlier Preview 6 build with a Ukrainian-only member name.
  legacy=[*members,{'id':'oksana','name':{'uk':'Оксана'},'aliases':['Оксана'],'group':'family'}]
  with opened(db_path) as db:
   db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",(json.dumps(legacy,ensure_ascii=False),'2026-12-25T00:00:00Z'))
  # First startup completes the missing main-language name and records one activity-log entry (codes only, never names).
  repaired=shared_edits.serve(self.root,db_path,0)
  try:
   live={m['id']:m for m in repaired.store.site_settings()['members']}
   self.assertEqual(live['oksana']['name'],{'en':'Оксана','uk':'Оксана'})
   with opened(db_path) as db:
    rows=db.execute("SELECT action,photo FROM admin_log WHERE action='members-main-name'").fetchall()
   self.assertEqual(rows,[('members-main-name','changed: oksana')])
   self.assertNotIn('Оксана',rows[0][1])
  finally:
   repaired.server_close()
  # Second startup is a no-op and adds no duplicate activity-log entry.
  again=shared_edits.serve(self.root,db_path,0)
  try:
   with opened(db_path) as db:
    rows=db.execute("SELECT action,photo FROM admin_log WHERE action='members-main-name'").fetchall()
   self.assertEqual(len(rows),1)
  finally:
   again.server_close()
  # Direct helper check: validate_members fills the main language for any write path (welcome, pet_review, other_faces, import_update).
  validated=self.server.admin.validate_members([*members,{'id':'taras','name':{'uk':'Тарас'},'aliases':[],'group':'family'}])[-1]
  self.assertEqual({m['id']:m['name'] for m in validated}['taras'],{'en':'Тарас','uk':'Тарас'})

 def test_ready_point_secure_skips_originals_and_space(self):
  from unittest.mock import patch
  from hosting import backup as backup_mod
  self.login()
  with patch.object(backup_mod,'missing_originals',side_effect=AssertionError('should not scan originals')), \
       patch.object(self.server.admin.space,'point',side_effect=AssertionError('should not compute disk space')):
   status,body=self.request('/api/admin/ready?point=secure')
  self.assertEqual(status,200,body)
  self.assertEqual([p['id'] for p in body['points']],['secure'])
  self.assertIn(body['points'][0]['state'],('done','needs'))
  self.assertEqual(self.request('/api/admin/ready?point=other')[0],400)
  full_status,full_body=self.request('/api/admin/ready')
  self.assertEqual(full_status,200)
  self.assertGreater(len(full_body['points']),1)

 def test_conflict_error_returns_own_message_and_hides_filesystem_paths(self):
  import errno
  from unittest.mock import patch
  from hosting import shared_edits
  self.login()
  # Event conflict returns our own message instead of the generic fallback.
  st,first=self.request('/api/admin/events/event',{'title':'First edit','revision':0})
  self.assertEqual(st,200,first)
  st,conflict=self.request('/api/admin/events/event',{'title':'Stale edit','revision':0})
  self.assertEqual((st,conflict['error']),(409,'Someone else changed this event. Copy your text, close the editor and open it again.'))
  # Family conflict returns the family conflict message.
  _,fam=self.request('/api/admin/members')
  members=[{k:v for k,v in m.items() if k not in ('use','counts','linked')} for m in fam['members']]
  st,_=self.request('/api/admin/members',{'members':[*members,{'id':'marta','name':{'en':'Marta'},'aliases':[],'group':'family'}],'revision':fam['revision']})
  self.assertEqual(st,200)
  st,fam_conflict=self.request('/api/admin/members',{'members':members,'revision':fam['revision']})
  self.assertEqual((st,fam_conflict['error']),(409,'Family or photo tags changed. Reload and check again.'))
  # A FileExistsError raised by the OS never leaks raw errno text or a file path.
  os_err=FileExistsError(errno.EEXIST,'File exists','/private/album/secret.jpg')
  self.assertEqual(shared_edits.conflict_message(os_err),'The event has just been changed. Refresh the page and try again.')
  with patch.object(self.server.admin,'save_settings',side_effect=os_err):
   st,leaked=self.request('/api/admin/settings',{'design':'dark'})
  self.assertEqual(st,409)
  self.assertEqual(leaked['error'],'The event has just been changed. Refresh the page and try again.')
  self.assertNotIn('/private',leaked['error'])

 def test_overview_library_trips_and_indexed_last_three_imports(self):
  import json
  from hosting import uploads as uploads_mod
  db_path=self.root/'edits.sqlite3'
  up=uploads_mod.UploadStore(self.root,db_path,ocr_function=lambda _p:{'suspected':False})
  try:
   self.server.store.uploads=up
   self.server.uploads=up
   with opened(db_path) as db:
    for i in range(4):
     bid=f'{i+1:032x}'
     sender='anna' if i%2==0 else None
     db.execute('INSERT INTO upload_batches VALUES (?,?,?,1)',(bid,f'2026-08-0{i+1}T10:00:00Z',json.dumps({'import':{'source':'mac','library':'lib','sender':sender}})))
     db.execute('INSERT INTO upload_files VALUES (?,?,?,?,?,?,?)',(f'{i+1:032x}',bid,f'c{i}',f'p{i}.jpg',f'sha{i}','published',json.dumps({'date':f'2026-08-0{i+1}T10:00:00'})))
    db.execute('INSERT INTO upload_events VALUES (?,?)',('ev-trip',json.dumps({'id':'ev-trip','title':'Trip','place':'Lisbon','start':'2026-08-01','end':'2026-08-02','kind':'trip','photos':[{'id':'upload-'+f'{1:032x}','date':'2026-08-01T10:00:00','people':['Anna']}]})))
    db.execute('INSERT INTO upload_events VALUES (?,?)',('ev-day',json.dumps({'id':'ev-day','title':'Day','place':'Home','start':'2025-05-01','end':'2025-05-01','kind':'day','photos':[{'id':'upload-'+f'{2:032x}','date':'2025-05-01T10:00:00','people':['Anna']}]})))
    plan=' '.join(str(r) for r in db.execute("EXPLAIN QUERY PLAN SELECT batch,count(*) FROM upload_files WHERE batch IN (?,?,?) AND +status='published' GROUP BY batch",(f'{1:032x}',f'{2:032x}',f'{3:032x}')))
    self.assertNotIn('idx_upload_files_status',plan)
   self.login()
   st,lib=self.request('/api/library')
   self.assertEqual(st,200,lib)
   self.assertEqual((lib['totalEvents'],lib['totalTrips']),(3,1))
   st,imps=self.request('/api/admin/imports?limit=3')
   self.assertEqual(st,200,imps)
   self.assertEqual(len(imps['imports']),3)
   self.assertEqual(imps['total'],4)
   self.assertTrue(imps['hasMore'])
  finally:
   up.close()

if __name__=='__main__':unittest.main()
