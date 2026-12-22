"""This day in earlier years (hosting/on_this_day.py): the right days, only visible photos, and an answer that stays fresh."""
import datetime,http.client,json,tempfile,threading,unittest
from pathlib import Path
from hosting import on_this_day,shared_edits
import hosting.uploads as u
import local_album


def photo(ident,date,**more):
 return {'id':ident,'src':'/media/a.jpg','preview':'/media/a.jpg','thumb':'/media/a.jpg','date':date,'people':['Anna'],**more}
def event(ident,photos,**more):
 return {'id':ident,'title':ident,'place':'Lantern Bay','kind':'day','start':photos[0]['date'][:10],'end':photos[-1]['date'][:10],'cover':photos[0]['id'],'photos':photos,**more}
def found(events,day,distance=0,hidden=()):
 return [(ago,[p['id'] for p in e['photos']]) for ago,e in on_this_day.find(events,set(hidden),datetime.date.fromisoformat(day),distance)]


class DayTests(unittest.TestCase):
 def test_only_the_same_day_of_earlier_years_newest_first(self):
  events=[event('old',[photo('a','2019-06-12T09:00:00'),photo('b','2019-06-13T09:00:00')]),
          event('new',[photo('c','2024-06-12T23:59:00')]),
          event('today',[photo('d','2026-06-12T08:00:00')]),event('later',[photo('e','2027-06-12T08:00:00')])]
  self.assertEqual(found(events,'2026-06-12'),[(2,['c']),(7,['a'])])
 def test_days_around_new_year_count_the_right_years(self):
  events=[event('before',[photo('a','2020-12-30')]),event('after',[photo('b','2021-01-02')]),event('last week',[photo('c','2026-12-30')])]
  self.assertEqual(found(events,'2027-01-01',3),[(6,['b']),(6,['a'])][::-1])
  self.assertEqual(found(events,'2026-12-31',3),[(6,['a']),(6,['b'])])
 def test_29_february_is_remembered_every_year_and_once_in_a_leap_year(self):
  events=[event('leap',[photo('a','2024-02-29')])]
  self.assertEqual(found(events,'2026-02-28'),[(2,['a'])])
  self.assertEqual(found(events,'2028-02-28'),[])
  self.assertEqual(found(events,'2028-02-29'),[(4,['a'])])
 def test_photos_without_an_exact_day_and_waiting_events_stay_out(self):
  events=[event('scan',[photo('a','2001-06-12',datePrecision='year')]),event('scans',[photo('b','2001-06-12')],datePrecision='unknown'),
          event('waits',[photo('c','2020-06-12')],shortTrip=True),event('gone',[photo('d','2020-06-12')],deleted=True),
          event('year',[photo('e','2001')]),event('none',[photo('f','')])]
  self.assertEqual(found(events,'2026-06-12',3),[])
 def test_hidden_photos_stay_out(self):
  self.assertEqual(found([event('x',[photo('a','2020-06-12'),photo('b','2020-06-12')])],'2026-06-12',hidden=['a']),[(6,['b'])])
 def test_only_a_full_date_is_accepted(self):
  for text in ('','06-12','20260612','2026-13-01','2026-02-29','0001-01-01','2026-06-12T10:00','2026-W24-5'):
   with self.assertRaises(ValueError,msg=text):on_this_day.parse(text)


class ServerTests(unittest.TestCase):
 def setUp(self):
  tmp=tempfile.TemporaryDirectory(ignore_cleanup_errors=True);self.addCleanup(tmp.cleanup);web=Path(tmp.name)/'web'
  (web/'assets').mkdir(parents=True);(web/'media').mkdir();(web/'media/a.jpg').write_bytes(local_album.picture(1,'2020-06-12T10:00:00'))
  events=[event('trip',[photo('a','2020-06-11T10:00:00'),photo('b','2020-06-12T10:00:00'),photo('c','2020-06-12T11:00:00')],kind='trip'),
          event('near',[photo('n','2021-06-14T10:00:00')])]
  (web/'index.html').write_text('<html data-album-url="/assets/manifest.json">',encoding='utf-8')
  (web/'assets/manifest.json').write_text(json.dumps({'schema':2,'years':[{'year':y,'url':f'/assets/{y}.json'} for y in ('2020','2021')]}),encoding='utf-8')
  for y,e in zip(('2020','2021'),events):(web/f'assets/{y}.json').write_text(json.dumps({'events':[e]}),encoding='utf-8')
  members,aliases=u.MEMBERS,u.ALIASES;self.addCleanup(lambda:(setattr(u,'MEMBERS',members),setattr(u,'ALIASES',aliases)))
  self.server=shared_edits.serve(web,Path(tmp.name)/'a.sqlite3',0,hosts={'127.0.0.1'},uploads=True)
  thread=threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True);thread.start()
  self.addCleanup(lambda:(self.server.shutdown(),self.server.server_close(),self.server.uploads.close(),thread.join()))
  local_album.wait(lambda:self.server.uploads.index_ready,'index ready')
 def get(self,date):
  con=http.client.HTTPConnection('127.0.0.1',self.server.server_address[1],timeout=20)
  try:con.request('GET','/api/on-this-day?date='+date);r=con.getresponse();return r.status,json.loads(r.read())
  finally:con.close()
 def ids(self,date):
  answer=self.get(date)[1];return answer['near'],{e['id']:[p['id'] for p in e['photos']] for e in answer['events']}
 def hide(self,event,*photos):
  self.server.store.save(event,{'revision':self.server.store.all().get(event,{}).get('revision',0),'hiddenPhotos':list(photos)})
 def test_a_trip_shows_only_that_day_and_its_cover_is_from_that_day(self):
  status,answer=self.get('2026-06-12');self.assertEqual(status,200)
  self.assertEqual((answer['date'],answer['near']),('2026-06-12',False))
  self.assertEqual([(e['id'],e['yearsAgo'],e['cover'],[p['id'] for p in e['photos']]) for e in answer['events']],[('trip',6,'b',['b','c'])])
  self.assertNotIn('hiddenPhotos',answer['events'][0])
 def test_a_hidden_photo_disappears_at_once_and_the_days_around_take_over(self):
  self.assertEqual(self.ids('2026-06-12'),(False,{'trip':['b','c']}))
  self.hide('trip','b');self.assertEqual(self.ids('2026-06-12'),(False,{'trip':['c']}))
  self.hide('trip','b','c');self.assertEqual(self.ids('2026-06-12'),(True,{'near':['n'],'trip':['a']}))
  self.assertEqual(self.ids('2026-09-01'),(False,{}))
 def test_a_wrong_date_is_refused(self):
  for text in ('','06-12','2026-02-30'):self.assertEqual(self.get(text)[0],400)
 def test_only_today_is_kept_in_memory(self):
  admin,uploads=self.server.admin,self.server.uploads;today=datetime.date(2026,6,12)
  kept=lambda:sorted(k[1] for k in admin._projection_bytes if k[0]==on_this_day.KEY)
  for text in ('2026-06-11','2026-06-12','2026-06-13','2026-06-20','2020-01-01'):on_this_day.reply(admin,uploads,datetime.date.fromisoformat(text),today)
  self.assertEqual(kept(),['2026-06-11','2026-06-12','2026-06-13'])
  on_this_day.reply(admin,uploads,*[datetime.date(2026,6,14)]*2);self.assertEqual(kept(),['2026-06-13','2026-06-14'])


if __name__=='__main__':unittest.main()
