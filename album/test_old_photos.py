"""Old photos in Sort imports: prints without a date, papers that are pictures, and what an administrator ticks as old."""
import io,json,struct,unittest
from hosting.shared_edits import opened
from test_admin_base import AdminBase,HAVE_IMAGES,checked

@unittest.skipUnless(HAVE_IMAGES,'needs Pillow and pillow-heif (.venv-upload)')
class OldPhotosTests(AdminBase):
 uploads=True
 def setUp(self):
  super().setUp();store=self.server.uploads;store.available=True
  def upright(path):
   from PIL import Image
   with Image.open(path) as im:return {'suspected':im.height>im.width,'reason':''}
  store.ocr_function=upright
 def state(self,ident):
  with self.server.uploads.connect() as con:r=con.execute('SELECT status,payload FROM upload_files WHERE id=?',(ident,)).fetchone()
  return r['status'],json.loads(r['payload'])
 def archive_prints(self):
  import struct
  from PIL import Image,ImageDraw
  from hosting import screening,people_input,people_live,people_generation as gen
  from hosting.people_worker import Reader,VERSION
  admin=self.server.admin
  store=self.server.uploads
  class Screen:
   def check(self,path):return screening.admission(dict.fromkeys(screening.FIELDS,0.))
   def close(self):pass
  store.screening=Screen()
  batch=store.create_import({'source':'photo-folder','library':'TestBox'})['id']
  ids=[]
  for n in range(4):
   im=Image.new('RGB',(480,320),[(205,205,205),(210,190,170),(20,95,205),(225,225,225)][n])
   pen=ImageDraw.Draw(im)
   for i in range(5):pen.rectangle((65*i+12,26+n*15,65*i+40,271),fill=(43,42,39))
   data=io.BytesIO();im.save(data,'JPEG');size=data.tell();data.seek(0)
   ids.append(store.receive(batch,str(n),'sample.jpg',data,size)['id'])
   checked(store,batch)
  result=store.import_finish(batch,dict(photos=[dict(id=str(n),members=[],recognize=True) for n in range(4)]))
  self.assertEqual(result['waiting'],4)
  store.close()
  reader=Reader(admin.store.db,self.root/'python',self.root/'models')
  live=people_live.Live(admin,reader)
  source=people_input.snapshot(admin,include_pending=True)
  detected=['upload-'+i for i in ids[:3]]
  face=dict(x=.5,y=.5,width=.28,height=.32,size=45,usable=True,strong=True,vector=struct.pack('<128f',1,*([0]*127)).hex())
  reader.save([(p,stamp,VERSION,json.dumps([face] if p in detected else []),480,320) for p,(_,stamp) in source.files.items()])
  out=dict(names=[],placements=[],people={},cards=[],unknown=[],faces=[dict(photo=p,index=0,usable=True,saved=None) for p in detected])
  with opened(admin.store.db) as db:
   draft=gen.prepare(admin.store.db,reader.path,source,out,gen.revision(db))
   draft(db)
  gen.activate(admin.people)
  return ids,live,draft

 def test_fix_dates_starts_from_undated_prints_and_preserves_known_dates(self):
  ids,_,_=self.archive_prints()
  self.login()
  route='/api/admin/held'
  cards=self.request(route+'?category=prints')[1]['unsure']
  chosen=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards]
  self.assertEqual(self.request(route+'/add-many',dict(photos=chosen,oldPhotos=True))[0],200)
  event=self.request('/api/library/year/unknown')[1]['events'][0]
  dates='/api/admin/dates'
  payload=dict(event=event['id'],photos=['upload-'+ids[0]],date='1960',onlyUndated=True)
  code,plan=self.request(dates+'/preview',payload)
  self.assertEqual((code,plan['count']),(200,1))
  self.assertEqual(self.request(dates+'/preview',dict(event=event['id'],date='1960',onlyUndated=True))[0],409)
  self.assertEqual(self.request(dates+'/preview',dict(payload,date=''))[0],409)
  code,added=self.request(dates+'/apply',dict(payload,ticket=plan['ticket']))
  self.assertEqual(code,200,added)
  self.assertEqual(self.request('/api/library/year/unknown')[1]['events'][0]['photos'][0]['id'],'upload-'+ids[1])
  known=dict(payload,event=added['event'],date='1970')
  self.assertEqual(self.request(dates+'/preview',known)[0],409)
  self.assertEqual(self.request(dates+'/preview',dict(known,onlyUndated=False))[0],200)
  self.assertEqual(self.request(dates+'/undo',dict(undo=added['undo']))[0],200)
  self.assertEqual(len(self.request('/api/library/year/unknown')[1]['events'][0]['photos']),2)

 def test_old_prints_keep_the_other_suggestions_after_an_approval(self):
  ids,_,_=self.archive_prints()
  self.login()
  path='/api/admin/held'
  first,second=self.request(path+'?category=prints')[1]['unsure']
  chosen=dict(photo=first['id'],members=[],differentPhoto=True,printProof=first['printProof'])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[chosen],oldPhotos=True))[0],200)
  state=self.request(path+'?category=prints')[1]
  self.assertEqual(state['totals']['prints'],1)
  self.assertEqual([p['id'] for p in state['unsure']],[second['id']])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[chosen],oldPhotos=True))[0],404)
  self.assertNotIn('upload-'+second['id'],self.server.admin.album_index())

 def test_old_prints_respect_manual_holds_and_changed_previews(self):
  ids,_,_=self.archive_prints()
  self.login()
  path='/api/admin/held'
  cards=self.request(path+'?category=prints')[1]['unsure']
  payload=dict(photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards],oldPhotos=True)
  store=self.server.uploads
  with opened(store.db) as db:
   db.execute("INSERT INTO photo_hold VALUES(?,'manual','test','now',NULL)",('upload-'+ids[0],))
  self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  self.assertEqual([p['id'] for p in self.request(path+'?category=prints')[1]['unsure']],[ids[1]])
  with opened(store.db) as db:db.execute("UPDATE photo_hold SET released='now' WHERE reason='manual'")
  with store.media(ids[1],'thumb').open('ab') as thumb:thumb.write(b'changed')
  self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))

 def document_prints(self):
  ids,_,_=self.archive_prints()
  with opened(self.server.admin.store.db) as db,db:
   for n,i in enumerate(ids):
    db.execute("""UPDATE upload_files SET status='document',payload=json_set(payload,
          '$.document.suspected',json('true'),'$.document.screenshot',json(?),'$.date',?) WHERE id=?""",
          ('true' if n==1 else 'false','2020-06-02' if n==1 else '',i))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','hold') WHERE id=?",(ids[2],))
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacyReview','hidden') WHERE id=?",(ids[3],))
  return ids

 def test_review_document_prints_together_with_optional_names_and_preserved_source_date(self):
  ids=self.document_prints()
  path='/api/admin/held'
  self.assertEqual(self.request(path+'?category=document')[0],401)
  self.login()
  all_cards=self.request(path+'?category=all')[1]['unsure']
  self.assertEqual({p['id'] for p in all_cards if p.get('documentPrintProof')},set(ids[:2]))
  for kind in ('prints','undated','sensitive'):
   self.assertFalse(any('documentPrintProof' in p for p in self.request(path+'?category='+kind)[1]['unsure']))
  def cards():return {p['id']:p for p in self.request(path+'?category=document')[1]['unsure']}
  page=cards()
  self.assertEqual({i for i in page if page[i].get('documentPrintProof')},set(ids[:2]))
  rows=[dict(photo=i,members=[],printProof=page[i]['documentPrintProof'],notDocument=True,differentPhoto=True) for i in ids[:2]]
  rows[1]['members']=['ben']
  def submit(**options):return self.request(path+'/add-many',dict(photos=rows,**options))
  self.assertEqual(submit(oldPhotos=True,documentPrints=True)[0],409)  # acknowledge the recorded date
  rows[1]['ignoreCaptureDate']=True
  self.assertEqual(submit(oldPhotos=True)[0],409)
  self.assertEqual(submit(documentPrints=True)[0],400)
  rows[0]['notDocument']=False
  self.assertEqual(submit(oldPhotos=True,documentPrints=True)[0],400)
  rows[0]['notDocument']=True
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))
  code,result=submit(oldPhotos=True,documentPrints=True)
  self.assertEqual(code,200,result)
  self.assertEqual(result['added'],2)
  photos={p['id']:p for e in self.request('/api/library/year/unknown')[1]['events'] for p in e['photos']}
  for n,i in enumerate(ids[:2]):
   p=photos['upload-'+i]
   self.assertEqual((p['date'],p['datePrecision'],len(p['people'])),('','unknown',n))
  self.assertEqual(self.request(path+'/undo',dict(batch=result['batch']))[0],200)
  restored=cards()
  self.assertEqual(restored[ids[1]]['date'],'2020-06-02')
  self.assertTrue(restored[ids[0]]['document'])
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))

 def test_all_waiting_prints_validate_together_and_undo_to_each_category(self):
  ids=self.document_prints()
  self.login()
  path='/api/admin/held'
  with opened(self.server.admin.store.db) as db:
   db.execute("""UPDATE upload_files SET status='similar',payload=json_set(payload,
       '$.document.suspected',json('false')) WHERE id=?""",(ids[0],))
  def cards():return {p['id']:p for p in self.request(path+'?category=all')[1]['unsure']}
  page=cards()
  rows=[dict(photo=ids[0],members=[],printProof=page[ids[0]]['archiveProof'],differentPhoto=True),
        dict(photo=ids[1],members=[],printProof=page[ids[1]]['documentPrintProof'],ignoreCaptureDate=True,notDocument=True,differentPhoto=True)]
  def add():return self.request(path+'/add-many',dict(photos=rows,oldPhotos=True,documentPrints=True))
  rows[0]['printProof']='stale'
  self.assertEqual(add()[0],409)
  self.assertTrue(set(ids[:2])<=set(cards()))
  rows[0]['printProof']=page[ids[0]]['archiveProof']
  code,data=add()
  self.assertEqual(code,200,data)
  self.assertEqual(data['added'],2)
  self.assertEqual(self.request(path+'/undo',dict(batch=data['batch']))[0],200)
  restored=cards()
  self.assertFalse(restored[ids[0]]['document'])
  self.assertTrue(restored[ids[1]]['document'])
  self.assertEqual(restored[ids[1]]['date'],'2020-06-02')

 def test_any_cleared_picture_can_be_called_an_old_photo(self):
  """School photos, photographed again with a phone: a guessed day, a recorded one, and two that look alike."""
  ids,_,_=self.archive_prints()
  path='/api/admin/held'
  with opened(self.server.admin.store.db) as db,db:
   for i,more in zip(ids,({'guess':'2025-08-26T10:00:00'},{'date':'2019-12-21T10:00:00'},{'similar':['x']},{'privacy':'hold'})):
    db.execute("UPDATE upload_files SET payload=json_patch(payload,?) WHERE id=?",(json.dumps(more),i))
  self.login()
  def cards():return {p['id']:p for p in self.request(path+'?category=all')[1]['unsure']}
  page=cards()
  self.assertEqual({i for i in page if page[i].get('archiveProof')}&set(ids[:4]),set(ids[:3]),'a private one is checked first')
  rows=[dict(photo=i,members=['ben'],printProof=page[i]['archiveProof'],differentPhoto=True) for i in ids[:3]]
  def add():return self.request(path+'/add-many',dict(photos=rows,oldPhotos=True))
  self.assertEqual(add()[0],409,'the recorded date must be given up knowingly')
  rows[1]['ignoreCaptureDate']=True
  code,data=add()
  self.assertEqual((code,data.get('added')),(200,3),data)
  photos={p['id']:p for e in self.request('/api/library/year/unknown')[1]['events'] for p in e['photos']}
  for i in ids[:3]:self.assertEqual((photos['upload-'+i]['date'],photos['upload-'+i]['datePrecision'],len(photos['upload-'+i]['people'])),('','unknown',1))
  self.assertEqual(self.request(path+'/undo',dict(batch=data['batch']))[0],200)
  self.assertEqual((cards()[ids[1]]['date'][:10],cards()[ids[0]]['guess'][:10]),('2019-12-21','2025-08-26'))

 def test_a_group_goes_in_although_the_album_wrote_a_note_about_one_of_the_photos(self):
  ids,_,_=self.archive_prints()
  self.login()
  path='/api/admin/held'
  page={p['id']:p for p in self.request(path+'?category=all')[1]['unsure']}
  rows=[dict(photo=i,members=[],printProof=page[i]['archiveProof'],differentPhoto=True) for i in ids[:3]]
  with opened(self.server.admin.store.db) as db,db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.note','later') WHERE id=?",(ids[1],))
  code,data=self.request(path+'/add-many',dict(photos=rows,oldPhotos=True))
  self.assertEqual((code,data.get('added')),(200,3),data)

 def test_photos_of_a_running_import_are_not_in_the_list_yet(self):
  ids,_,_=self.archive_prints()
  store=self.server.uploads
  self.login()
  def page():return self.request('/api/admin/held?category=all')[1]
  def waiting():return {p['id'] for p in page()['unsure']}
  def change(sql,*values):
   with store.connect() as con:con.execute(sql,values)
  self.assertEqual((waiting(),page().get('arriving')),(set(ids),None))
  batch=self.state_batch(ids[0])
  # The app has not finished this import: nobody has decided yet which photos need a person.
  change('UPDATE upload_batches SET published=0 WHERE id=?',batch)
  self.assertEqual((waiting(),page().get('arriving')),(set(),True))
  # An app that never came back: after a day its photos wait for an administrator.
  change("UPDATE upload_batches SET created='2020-01-01T00:00:00+00:00' WHERE id=?",batch)
  self.assertEqual((waiting(),page().get('arriving')),(set(ids),None))
  # A file that is still being checked holds the others of its batch, and only those.
  change("UPDATE upload_files SET status='processing' WHERE id=?",ids[3])
  self.assertEqual(waiting(),set())
  change("UPDATE upload_files SET status='similar' WHERE id=?",ids[3])
  self.assertEqual(waiting(),set(ids))
 def state_batch(self,ident):
  with self.server.uploads.connect() as con:return con.execute('SELECT batch FROM upload_files WHERE id=?',(ident,)).fetchone()[0]

 def test_document_prints_recheck_a_changed_document_and_keep_independent_holds(self):
  ids=self.document_prints()
  self.login()
  path='/api/admin/held'
  page=self.request(path+'?category=document')[1]
  rows=[dict(photo=p['id'],members=[],printProof=p['documentPrintProof'],notDocument=True,
             differentPhoto=True,ignoreCaptureDate=True) for p in page['unsure'] if p.get('documentPrintProof')]
  self.assertEqual(len(rows),2)
  with opened(self.server.admin.store.db) as db,db:
   db.execute("UPDATE upload_files SET payload=json_set(payload,'$.documentReview','document') WHERE id=?",(rows[-1]['photo'],))
  for items in (rows,[dict(rows[0],photo=ids[2])],[dict(rows[0],photo=ids[3])]):
   self.assertEqual(self.request(path+'/add-many',dict(photos=items,oldPhotos=True,documentPrints=True))[0],409)
  self.assertFalse(any('upload-'+i in self.server.admin.album_index() for i in ids))
  self.assertEqual(self.request(path+'/add-many',dict(photos=rows[:1],oldPhotos=True,documentPrints=True))[0],200)

 def test_old_prints_require_approval_but_no_date_or_name(self):
  ids,live,draft=self.archive_prints()
  admin=self.server.admin
  with opened(admin.store.db) as db:self.assertFalse(live.place_imports(db,draft.revision,draft.token))
  path='/api/admin/held'
  self.assertEqual(self.request(path+'?category=prints')[0],401)
  self.assertEqual(self.request(path+'/name-old',{})[0],401)
  self.login()
  response=self.request(path+'?category=prints')
  self.assertEqual(response[0],200,response)
  state=response[1];cards=state['unsure']
  self.assertEqual({p['id']:p['printKind'] for p in cards},{ids[0]:'mono',ids[1]:'sepia'})
  self.assertEqual(state['totals']['prints'],2)
  self.assertEqual({p['id'] for p in self.request(path+'?category=undated')[1]['unsure']},set(ids[2:]))
  for i in ids:
   self.assertNotIn('upload-'+i,admin.album_index())
   self.assertEqual(self.request('/api/upload-media/'+i+'/thumb',raw=True)[0],404)
  payload=dict(photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards])
  self.assertEqual(self.request(path+'/add-many',payload)[0],400)
  code,added=self.request(path+'/add-many',dict(payload,oldPhotos=True))
  self.assertEqual(code,200,added)
  self.assertEqual(added['added'],2)
  published=self.request('/api/library/year/unknown')[1]['events']
  self.assertEqual(len(published),1)
  self.assertEqual({p['id'] for p in published[0]['photos']},{'upload-'+i for i in ids[:2]})
  for p in published[0]['photos']:
   self.assertEqual((p['datePrecision'],p['date'],p['people']),('unknown','',[]))
  self.assertEqual(self.request(path+'/undo',dict(batch=added['batch']))[0],200)
  self.assertFalse(any('upload-'+i in admin.album_index() for i in ids))
  # A name-plan update must not make unrelated, unchanged scans vanish.
  self.assertEqual(len(self.request(path+'?category=prints')[1]['unsure']),2)
  # If no face index exists yet, manual review remains available.
  with opened(admin.store.db) as db:db.execute('UPDATE people_generation SET active=NULL')
  self.assertEqual(self.request(path+'?category=prints')[1]['unsure'],[])
  again=self.request(path+'?category=undated')[1]['unsure']
  self.assertEqual({p['id'] for p in again},set(ids))
  photo=again[0]
  data=dict(photo=photo['id'],members=['ben'],differentPhoto=True,printProof=photo['printProof'])
  self.assertEqual(self.request(path+'/add-many',dict(photos=[data],oldPhotos=True))[0],200)
  key='upload-'+photo['id']
  code,r=self.request(path+'/name-old',dict(photos=[key],member='anna'))
  self.assertEqual((code,r.get('changed')),(200,1),r)
  self.assertEqual(len(admin.album_index()[key][1]['people']),2)
  self.assertNotIn('upload-'+again[1]['id'],admin.album_index())
  self.assertEqual(self.request(path+'/name-old',dict(photos=['upload-'+ids[3]],member='ben'))[0],409)

 def test_old_prints_revalidate_before_any_selected_photo_is_published(self):
  ids,live,draft=self.archive_prints()
  self.login()
  path='/api/admin/held'
  cards=self.request(path+'?category=prints')[1]['unsure']
  self.assertEqual(len(cards),2)
  photos=[dict(photo=p['id'],members=[],differentPhoto=True,printProof=p['printProof']) for p in cards]
  payload=dict(photos=photos,oldPhotos=True)
  self.assertEqual(self.request(path+'/add-many',dict(payload,photos=[dict(photos[0],printProof='wrong')]))[0],409)
  store=self.server.uploads
  with opened(store.db) as db:
   for key,value in [('privacy','hold'),('privacy','unknown'),('date','1970'),('date','2009-01-03T11:00:00')]:
    db.execute("UPDATE upload_files SET payload=json_set(payload,?,?) WHERE id=?",('$.'+key,value,photos[-1]['photo']))
    db.commit()
    self.assertEqual(self.request(path+'/add-many',payload)[0],409)
    self.assertTrue(all(self.state(i)[0]!='published' for i in ids))
    db.execute("UPDATE upload_files SET payload=json_set(payload,?,?) WHERE id=?",('$.'+key,'clear' if key=='privacy' else '',photos[-1]['photo']))
   db.execute("""UPDATE upload_files SET payload=json_set(payload,'$.document.suspected',json('true')) WHERE id=?""",(photos[-1]['photo'],))
   db.commit()
   self.assertEqual(self.request(path+'/add-many',payload)[0],409)
  # An outdated face detection does not qualify as a suggestion.
  with store.media(photos[0]['photo'],'full').open('ab') as image:image.write(b'changed')
  self.assertFalse(self.request(path+'?category=prints')[1]['unsure'])

if __name__=='__main__':unittest.main()
