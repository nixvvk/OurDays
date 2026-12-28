"""The database of the album: edits with their versions, settings, holds, proposals for review, and the events of the
first archive. `Store` upgrades the schema at start."""
import contextlib,copy,datetime,json,re,sqlite3,threading
from pathlib import Path
if __package__:
 from . import home_rules,photo_shoots
 from .database import _readonly_db,_writable_db,now,opened
 from .edit_rules import PHOTO_ID,REVIEW_KINDS,SETTING_KEYS,apply_design,apply_title,family_file,person_key,public_edit
 from .versions import SCHEMA_VERSION,check_compatible,schema_number
else:
 import home_rules,photo_shoots
 from database import _readonly_db,_writable_db,now,opened
 from edit_rules import PHOTO_ID,REVIEW_KINDS,SETTING_KEYS,apply_design,apply_title,family_file,person_key,public_edit
 from versions import SCHEMA_VERSION,check_compatible,schema_number


member_group=home_rules.member_group

def store_suggestion(db,event,suggestion,revision):
 """Caller owns the write transaction and the visible event snapshot.

 Accept only a trusted, already-rendered service suggestion. Never offer this
 as a client endpoint. The same row and revision protect edits and names.
 """
 if not db.in_transaction:raise RuntimeError('A title write needs a transaction')
 try:from .trip_rules import title_source
 except ImportError:from trip_rules import title_source
 key=event['id']
 row=db.execute('SELECT payload,revision FROM edits WHERE id=?',(key,)).fetchone()
 old,current=(json.loads(row[0]),row[1]) if row else ({},0)
 if current!=revision:raise FileExistsError()
 if old.get('deleted') or event.get('deleted'):return False
 # A historic edit containing a title predates the marker and is human.
 if event.get('titleSource')=='person':return False
 if 'title' in old:
  if old.get('titleSource')!='auto':return False
 elif title_source(event)!='auto':return False
 recipe=suggestion['recipe']
 if (set(recipe)!={'pattern','wording','slots'} or not isinstance(recipe['pattern'],str)
     or type(recipe['wording']) is not int or recipe['wording']<0 or not isinstance(recipe['slots'],dict)):
  raise ValueError('Invalid suggestion')
 for label in (suggestion['title'],suggestion['titleUk']):
  if not isinstance(label,str) or not label.strip() or len(label)>40:raise ValueError('Invalid suggestion')
 change={'titleSource':'auto','titleRecipe':recipe,'title':suggestion['title'],'titleUk':suggestion['titleUk']}
 if all(old.get(k)==v for k,v in change.items()):return False
 db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',
            (key,json.dumps({**old,**change},ensure_ascii=False),current+1,now()))
 return True

class Store:
 apply_title=staticmethod(apply_title)
 INDEXES=(
  ('idx_admin_log_action_id','CREATE INDEX IF NOT EXISTS idx_admin_log_action_id ON admin_log(action, id)'),
  ('idx_photo_stacks_event','CREATE INDEX IF NOT EXISTS idx_photo_stacks_event ON photo_stacks(event)'),
  ('idx_photo_stacks_batch','CREATE INDEX IF NOT EXISTS idx_photo_stacks_batch ON photo_stacks(batch)'),
  ('idx_review_items_state_kind','CREATE INDEX IF NOT EXISTS idx_review_items_state_kind ON review_items(state, kind)'),
  ('idx_event_series_choices_event','CREATE INDEX IF NOT EXISTS idx_event_series_choices_event ON event_series_choices(event)'),
 )
 def __init__(self,webroot,db):
  self.webroot=Path(webroot);self.db=Path(db);self.lock=threading.Lock()
  check_compatible(self.db)
  self.db.parent.mkdir(parents=True,exist_ok=True)
  self.catalog_key=None;self.ids=set();self.photo_ids={};self.redirects={};self.base_events=[];self._covers_cache=None
  with opened(self.db,timeout=15) as db:
   schema_number(db)
   if _writable_db(self.db):
    if db.execute('PRAGMA journal_mode').fetchone()[0].lower()!='wal':db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=NORMAL')
    db.execute('PRAGMA busy_timeout=15000')
   self.create_tables(db,_writable_db(self.db))
 @classmethod
 def create_tables(cls,db,writable=True):
  """The tables, triggers and indexes of the album without its uploads, also from an older version of the database."""
  cls.upgrade(db)
  if writable:cls.ensure_revision_triggers(db)
  try:from . import people_generation
  except ImportError:import people_generation
  people_generation.observe(db)
 @classmethod
 def ensure_revision_triggers(cls,db):
  db.execute('CREATE TABLE IF NOT EXISTS person_grown_up(member TEXT PRIMARY KEY,since INTEGER NOT NULL)')
  tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if 'settings' not in tables:return
  triggers={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
  pairs=(
   ('edits','revision.edits'),
   ('archive_events','revision.edits'),
   ('photo_hold','revision.holds'),
   ('admin_purged','revision.purged'),
   ('photo_focus','revision.focus'),
   ('photo_stacks','revision.stacks'),
   ('event_series_choices','revision.stacks'),
   ('series','revision.stacks'),
   ('event_cover_vote','revision.covers'),
   ('automatic_cover','revision.covers'),
   ('person_choice','revision.people'),
   ('person_exclusion','revision.people'),
   ('person_birthday','revision.people'),
   ('person_grown_up','revision.people'),
   ('person_system','revision.people'),
   ('person_audit','revision.people'),
   ('upload_events','revision.uploads'),
   ('upload_folders','revision.uploads'),
   ('photo_dates','revision.grouping'),
   ('removed_photos','revision.removed'),
   ('import_operations','revision.people'),
  )
  seeded={'revision.edits','revision.holds','revision.purged','revision.grouping',
          'revision.turns','revision.focus','revision.stacks','revision.covers',
          'revision.people','revision.settings'}
  for table,rev_key in pairs:
   if table not in tables:continue
   seeded.add(rev_key)
   for op in ('INSERT','UPDATE','DELETE'):
    tname=f'rev_{table}_{op.lower()}'
    if tname not in triggers:
     db.execute(f"CREATE TRIGGER IF NOT EXISTS {tname} AFTER {op} ON {table} BEGIN INSERT INTO settings VALUES('{rev_key}','1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END")
  if 'admin_log' in tables:
   cond="action IN ('dates-apply','dates-undo','homes-apply','homes-undo')"
   for op,when in (('INSERT',f'NEW.{cond}'),('UPDATE',f'NEW.{cond} OR OLD.{cond}'),('DELETE',f'OLD.{cond}')):
    tname=f'rev_admin_log_{op.lower()}'
    if tname not in triggers:
     db.execute(f"CREATE TRIGGER IF NOT EXISTS {tname} AFTER {op} ON admin_log WHEN {when} BEGIN INSERT INTO settings VALUES('revision.grouping','1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END")
  for op,when,turn_cond in (
   ('INSERT',"NEW.key NOT LIKE 'revision.%'","NEW.key GLOB 'photo.turn.*'"),
   ('UPDATE',"NEW.key NOT LIKE 'revision.%' AND OLD.key NOT LIKE 'revision.%'","NEW.key GLOB 'photo.turn.*' OR OLD.key GLOB 'photo.turn.*'"),
   ('DELETE',"OLD.key NOT LIKE 'revision.%'","OLD.key GLOB 'photo.turn.*'"),
  ):
   tname=f'rev_settings_{op.lower()}'
   if tname not in triggers:
    db.execute(f"CREATE TRIGGER IF NOT EXISTS {tname} AFTER {op} ON settings WHEN {when} BEGIN INSERT INTO settings VALUES(CASE WHEN {turn_cond} THEN 'revision.turns' ELSE 'revision.settings' END,'1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END")
  db.executemany("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,'1','')",[(k,) for k in sorted(seeded)])
 @classmethod
 def ensure_indexes(cls,db):
  have={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='index'")}
  for name,sql in cls.INDEXES:
   if name not in have:db.execute(sql)
 @classmethod
 def upgrade(cls,db):
  # Refuse future formats before any writes. Recheck under lock after a concurrent first start.
  if schema_number(db)==SCHEMA_VERSION:
   cls.ensure_indexes(db)
   return
  db.execute('BEGIN IMMEDIATE')
  for version in range(schema_number(db)+1,SCHEMA_VERSION+1):
   getattr(cls,f'_schema_{version}')(db)
   db.execute(f'PRAGMA user_version={version}')
  cls.ensure_indexes(db)
 def connect(self,timeout=15):
  con=sqlite3.connect(self.db,timeout=timeout)
  if _writable_db(self.db):
   con.execute('PRAGMA synchronous=NORMAL')
   con.execute(f'PRAGMA busy_timeout={max(1,int(timeout*1000))}')
  return con
 @staticmethod
 def _schema_1(db):
  db.execute('CREATE TABLE IF NOT EXISTS edits(id TEXT PRIMARY KEY,payload TEXT NOT NULL,revision INTEGER NOT NULL,updated_at TEXT NOT NULL)')
  face_tables(db)
  # Decisions are backed up with edits. Vectors stay in the optional private sidecar.
  # Birthdays never enter the settings served to album viewers or importers.
  db.execute('CREATE TABLE IF NOT EXISTS person_birthday(member TEXT PRIMARY KEY, born TEXT NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS person_choice(face INTEGER PRIMARY KEY,photo TEXT NOT NULL,action TEXT NOT NULL,member TEXT NOT NULL,batch INTEGER NOT NULL,actor TEXT NOT NULL,at TEXT NOT NULL,prior TEXT NOT NULL)')
  db.execute("CREATE UNIQUE INDEX IF NOT EXISTS person_once ON person_choice(photo,member) WHERE action='confirm'")
  db.execute("CREATE UNIQUE INDEX IF NOT EXISTS pet_once ON person_choice(photo,member) WHERE action='pet'")
  # Rejecting one suggestion is independent of confirming a relative or dismissing a visitor.
  db.execute('CREATE TABLE IF NOT EXISTS person_exclusion(face INTEGER NOT NULL,photo TEXT NOT NULL,member TEXT NOT NULL,batch INTEGER NOT NULL,PRIMARY KEY(face,member))')
  # Only the offline planner may create a review draw. It cannot grant naming rights.
  db.execute('CREATE TABLE IF NOT EXISTS person_check_run(id INTEGER PRIMARY KEY CHECK(id=1),generation TEXT NOT NULL,token TEXT NOT NULL,round INTEGER NOT NULL)')
  db.execute("CREATE TABLE IF NOT EXISTS person_check(position INTEGER PRIMARY KEY,face INTEGER UNIQUE NOT NULL,photo TEXT NOT NULL,member TEXT NOT NULL,verify INTEGER NOT NULL,stamp TEXT NOT NULL,batch INTEGER,result TEXT)")
  # Shared onboarding budget. No face IDs or copies of the gallery.
  db.execute('CREATE TABLE IF NOT EXISTS person_round_step(batch INTEGER PRIMARY KEY,round INTEGER NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS event_cover_vote(id INTEGER PRIMARY KEY AUTOINCREMENT,event TEXT UNIQUE NOT NULL,photo TEXT NOT NULL,delta TEXT NOT NULL,actor TEXT NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS person_focus_step(batch INTEGER PRIMARY KEY,round INTEGER NOT NULL,action TEXT NOT NULL,target TEXT NOT NULL)')
  # Admin records hold IDs, actions and times only; never photo contents.
  db.execute('CREATE TABLE IF NOT EXISTS admin_log(id INTEGER PRIMARY KEY AUTOINCREMENT,at TEXT NOT NULL,action TEXT NOT NULL,photo TEXT NOT NULL,event TEXT NOT NULL,kind TEXT NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS admin_purged(photo TEXT PRIMARY KEY,event TEXT NOT NULL,kind TEXT NOT NULL,at TEXT NOT NULL)')
  # Photos the family marked with a heart. One list for the whole family; photo IDs and times only.
  db.execute('CREATE TABLE IF NOT EXISTS favourites(photo TEXT PRIMARY KEY,at TEXT NOT NULL)')
  # Where a crop of a photo should stay (the middle of its faces), as fractions of the picture. Numbers only.
  db.execute('CREATE TABLE IF NOT EXISTS photo_focus(photo TEXT PRIMARY KEY,x REAL NOT NULL,y REAL NOT NULL)')
  # The first archive once it is folded into the database (archive-fold): its events as the album files held them, in their order.
  db.execute('CREATE TABLE IF NOT EXISTS archive_events(id TEXT PRIMARY KEY,position INTEGER NOT NULL,payload TEXT NOT NULL)')
  # Settings changed on the admin page; they win over the family settings file the site was built from.
  db.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL)')
  # Administrators who sign in by name. Only password hashes are stored, never passwords.
  db.execute('CREATE TABLE IF NOT EXISTS admins(key TEXT PRIMARY KEY,name TEXT NOT NULL,hash TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL)')
  # Proposals for the administrator's review: photo IDs, the kind of concern and a score. Nothing here hides a photo by itself.
  db.execute("CREATE TABLE IF NOT EXISTS review_items(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT NOT NULL,photo TEXT NOT NULL,score REAL NOT NULL,source TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'open',created_at TEXT NOT NULL,decided_at TEXT NOT NULL DEFAULT '',admin TEXT NOT NULL DEFAULT '',UNIQUE(kind,photo))")
  # Series of near-identical frames found for review, the administrator's choice for each, and what was proposed (to tune the proposals later).
  db.execute("CREATE TABLE IF NOT EXISTS series(id TEXT PRIMARY KEY,event TEXT NOT NULL,photos TEXT NOT NULL,state TEXT NOT NULL DEFAULT 'open',created_at TEXT NOT NULL,decided_at TEXT NOT NULL DEFAULT '',admin TEXT NOT NULL DEFAULT '',proposed TEXT NOT NULL DEFAULT '',kept TEXT NOT NULL DEFAULT '')")
  db.execute("""CREATE TABLE IF NOT EXISTS event_series_choices (
   id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL, photos TEXT NOT NULL, kept TEXT NOT NULL,
   action TEXT NOT NULL, admin TEXT NOT NULL, revision INTEGER NOT NULL, at TEXT NOT NULL)""")
  db.execute('CREATE TABLE IF NOT EXISTS photo_quality(photo TEXT PRIMARY KEY,sharp REAL NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS photo_stacks(id TEXT PRIMARY KEY,event TEXT NOT NULL,cover TEXT NOT NULL,alternate TEXT NOT NULL,batch TEXT NOT NULL)')
  db.execute('CREATE TABLE IF NOT EXISTS scene_review(batch TEXT PRIMARY KEY,pending TEXT,report TEXT,choice INTEGER)')
  db.execute('CREATE TABLE IF NOT EXISTS scene_restore(batch TEXT PRIMARY KEY,at TEXT,prior TEXT,installed TEXT)')
 @staticmethod
 def _schema_2(db):
  if 'admin' not in {r[1] for r in db.execute('PRAGMA table_info(admin_log)')}:db.execute("ALTER TABLE admin_log ADD COLUMN admin TEXT NOT NULL DEFAULT ''")
  # A stack may hold more than two photos: members lists them all, the shown one first. score is the chance that more
  # than one frame is wanted (automatic stacks only); picked is the frame the automatic choice showed first.
  have={r[1] for r in db.execute('PRAGMA table_info(photo_stacks)')}
  for column,kind in (('members',"TEXT NOT NULL DEFAULT ''"),('score','REAL'),('at',"TEXT NOT NULL DEFAULT ''"),('picked',"TEXT NOT NULL DEFAULT ''")):
   if column not in have:db.execute(f'ALTER TABLE photo_stacks ADD COLUMN {column} {kind}')
  if 'source' not in {r[1] for r in db.execute('PRAGMA table_info(event_series_choices)')}:
   db.execute("ALTER TABLE event_series_choices ADD COLUMN source TEXT NOT NULL DEFAULT 'event'")
 @staticmethod
 def _schema_18(db):
  try:from . import videos
  except ImportError:import videos
  videos.create_table(db)
 @staticmethod
 def _schema_17(db):
  db.execute('ALTER TABLE processing_job ADD COLUMN revision_retries INTEGER NOT NULL DEFAULT 0')
  db.execute('ALTER TABLE processing_job ADD COLUMN resume_after REAL NOT NULL DEFAULT 0')
 @staticmethod
 def _schema_16(db):
  db.execute('ALTER TABLE training_audit ADD COLUMN enabled INTEGER NOT NULL DEFAULT 0 CHECK(enabled IN (0,1))')
 @staticmethod
 def _schema_15(db):
  try:from . import cover_rounds
  except ImportError:import cover_rounds
  cover_rounds.migrate(db)
 @staticmethod
 def _schema_14(db):
  try:from . import cover_evidence
  except ImportError:import cover_evidence
  cover_evidence.migrate(db)
 @staticmethod
 def _schema_13(db):
  try:from . import forget_history
  except ImportError:import forget_history
  forget_history.migrate(db)
 @staticmethod
 def _schema_12(db):
  try:from . import forget
  except ImportError:import forget
  forget.migrate(db)
 @staticmethod
 def _schema_11(db):
  try:from . import face_audit
  except ImportError:import face_audit
  face_audit.migrate(db)
  try:from . import people_generation
  except ImportError:import people_generation
  people_generation.observe(db)
 @staticmethod
 def _schema_10(db):
  try:from . import other_faces
  except ImportError:import other_faces
  other_faces.migrate(db)
 @staticmethod
 def _schema_9(db):
  try:from . import people_generation
  except ImportError:import people_generation
  people_generation.migrate(db)
 @staticmethod
 def _schema_8(db):
  try:from . import filter_audit
  except ImportError:import filter_audit
  filter_audit.migrate(db)
 @staticmethod
 def _schema_7(db):
  db.execute('CREATE TABLE processing_rebuild(id INTEGER PRIMARY KEY CHECK(id=1),epoch TEXT NOT NULL)')
 @staticmethod
 def _schema_6(db):
  try:from . import training_journal
  except ImportError:import training_journal
  training_journal.migrate(db)
 @staticmethod
 def _schema_5(db):
  try:from . import training
  except ImportError:import training
  training.migrate(db)
 @staticmethod
 def _schema_4(db):
  try:from . import processing
  except ImportError:import processing
  processing.migrate(db)
 @staticmethod
 def _schema_3(db):
  db.execute("""CREATE TABLE photo_hold(
    photo TEXT NOT NULL, reason TEXT NOT NULL CHECK(reason IN ('manual','documents','nudity','series','import')),
    source TEXT NOT NULL, at TEXT NOT NULL, released TEXT)""")
  db.execute("CREATE UNIQUE INDEX active_hold ON photo_hold(photo,reason) WHERE released IS NULL")
  tables={name for name, in db.execute('SELECT name FROM sqlite_master')}
  # A batch receipt is proof of provenance. Never infer a reason from an old proposal.
  receipts=set()
  if 'import_hidden' in tables:
   receipts={i for i, in db.execute('SELECT photo FROM import_hidden')}
  hidden=set()
  for table in ('edits','upload_timeline'):
   if table in tables:
    for payload, in db.execute('SELECT payload FROM '+table):
     hidden.update(json.loads(payload).get('hiddenPhotos',[]))
  # Only the last event decision is undoable. Earlier membership and open
  # suggestions are not evidence that a currently hidden frame is theirs.
  series=set()
  for photos,kept in db.execute("""SELECT photos,kept FROM event_series_choices
       WHERE id IN (SELECT max(id) FROM event_series_choices GROUP BY event)
       UNION ALL SELECT photos,kept FROM series WHERE state='done' AND kept!=''"""):
   series.update(set(json.loads(photos))-set(json.loads(kept)))
  Store.hold(db,hidden&series,'series','migration')
  Store.hold(db,hidden-receipts-series,'manual','migration')
  Store.hold(db,hidden&receipts,'import','migration')
 @staticmethod
 def active_holds(db):
  return {i for i, in db.execute('SELECT DISTINCT photo FROM photo_hold WHERE released IS NULL')}
 @staticmethod
 def hold(db,photos,reason,source):
  # All callers own the write transaction. Tombstones always win over late results.
  stamp=now()
  db.executemany("""INSERT OR IGNORE INTO photo_hold(photo,reason,source,at)
      SELECT ?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM admin_purged WHERE photo=?)""",
      ((i,reason,source,stamp,i) for i in photos))
 @staticmethod
 def release(db,photos,reason):
  """Return only ids actually released and free of all other reasons."""
  stamp=now()
  cleared={i for i in photos if db.execute("""UPDATE photo_hold SET released=?
      WHERE photo=? AND released IS NULL AND (reason=? OR ? IS NULL)""",(stamp,i,reason,reason)).rowcount}
  return cleared-Store.active_holds(db) if cleared else set()
 def apply_holds(self,events,db=None):
  # A move, a split or a second event may have a stale copy of hiddenPhotos.
  with opened(self.db) if db is None else contextlib.nullcontext(db) as con:hidden=self.active_holds(con)
  if hidden:
   for event in events:
    extra=hidden.intersection(p['id'] for p in event['photos']).difference(event.get('hiddenPhotos',[]))
    if extra:event['hiddenPhotos']=event.get('hiddenPhotos',[])+sorted(extra)
  return events
 def birthdays(self,db=None):
  with opened(self.db) if db is None else contextlib.nullcontext(db) as con:return dict(con.execute('SELECT member,born FROM person_birthday'))
 def grown_ups(self,db=None):
  with opened(self.db) if db is None else contextlib.nullcontext(db) as con:return dict(con.execute('SELECT member,since FROM person_grown_up'))
 def site_settings(self,db=None):
  """What pages need to know about this album: its name, caption, decoration and family members.
  The family settings file is the base; values changed on the admin page replace its values."""
  base=family_file(self.webroot);site=dict(base['site']);members=base['members']
  with contextlib.closing(self.connect()) if db is None else contextlib.nullcontext(db) as con:
   changed={k:json.loads(v) for k,v in con.execute("SELECT key,value FROM settings WHERE key!='pet.labels' AND key NOT LIKE 'revision.%'") if k in SETTING_KEYS}
  site.setdefault('uploadNote',{});site.setdefault('oldPhotosTitle',{})
  apply_design(site,changed)
  for key in ('title','caption','uploadNote','oldPhotosTitle'):
   if 'site.'+key in changed:site[key]=changed['site.'+key]
  members=changed.get('members',members)
  return {'site':{k:site[k] for k in ('title','caption','uploadNote','oldPhotosTitle','festive','design','languages','sourceLanguage')},'members':[{'id':m['id'],'group':member_group(m),'name':m['name'],'aliases':m['aliases'],**({'kind':'pet'} if m.get('kind')=='pet' else {}),**({'album':False} if m.get('album') is False and m.get('kind')!='pet' and member_group(m)!='family' else {})} for m in members]}
 @staticmethod
 def approved_names(db):
  if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='import_operations'").fetchone():return set()
  return {tuple(pair) for raw, in db.execute("SELECT names FROM import_operations WHERE undone=0") for pair in json.loads(raw)}
 def visible_approved_names(self,db):
  # Keep the operation itself intact for history, undo and member protection.
  approved=self.approved_names(db)
  if approved:
   approved.difference_update(db.execute("SELECT photo,member FROM person_exclusion"))
   approved.difference_update(db.execute("SELECT photo,member FROM person_choice WHERE action NOT IN ('confirm','pet')"))
  return approved
 @staticmethod
 def pet_labels(db):
  try:from . import pet_review
  except ImportError:import pet_review
  return pet_review.labels(db)
 def confirmed_names(self,events,db=None):
  # Overlay manual and system decisions at read time. Never modify import metadata.
  with contextlib.closing(self.connect()) if db is None else contextlib.nullcontext(db) as con:
   rows=con.execute("SELECT photo,member FROM person_choice WHERE action='confirm'").fetchall()
   pets=[]
   if getattr(self,'recognition_block',None):rows=[]
   else:
    pets=con.execute("SELECT photo,member FROM person_choice WHERE action='pet'").fetchall()
    try:from . import face_audit
    except ImportError:import face_audit
    rows.extend(face_audit.visible_assignments(con,events,rows))
   approved=self.visible_approved_names(con)
   pets.extend(self.pet_labels(con).items())
  if not rows and not pets and not approved:return events
  cfg=self.site_settings(db)
  source=cfg['site']['sourceLanguage']
  members={m['id']:m for m in cfg['members'] if m.get('kind')!='pet'}
  additions={}
  people={m['id']:m for m in cfg['members']}
  pet_tags={(k,m) for k,m in pets if m in people and m not in members}
  for k,m in sorted(approved | pet_tags | {(k,m) for k,m in rows if m in members}):
   if m in people:additions.setdefault(k,[]).append(people[m])
  for event in events:
   for photo in event.get('photos',[]):
    if photo['id'] not in additions:continue
    existing={person_key(a) for a in photo.get('people',[])+photo.get('selections',[])}
    for m in additions[photo['id']]:
     if not any(person_key(a) in existing for a in m['aliases']):
      photo['people']=photo.get('people',[])+[home_rules.primary_name(m['name'],source)]
  return events
 def set_setting(self,key,value):
  if key not in SETTING_KEYS:raise ValueError('Unknown setting')
  with self.lock,contextlib.closing(self.connect()) as db,db:db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',(key,json.dumps(value,ensure_ascii=False),now()))
 def clear_settings(self,keys):
  with self.lock,contextlib.closing(self.connect()) as db,db:db.executemany('DELETE FROM settings WHERE key=?',[(k,) for k in keys])
 def review_add(self,items,source):
  """Queue proposals for the administrator's review. A photo already proposed for the same kind, decided or not, is not proposed again."""
  if not isinstance(source,str) or not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,39}',source):raise ValueError('Invalid source name')
  if not isinstance(items,list) or not items or len(items)>20000:raise ValueError('Invalid review list')
  rows=[]
  for item in items:
   if not isinstance(item,dict) or set(item)-{'kind','photo','score'}:raise ValueError('Invalid review item')
   kind,photo,score=item.get('kind'),item.get('photo'),item.get('score')
   if kind not in REVIEW_KINDS or not isinstance(photo,str) or not PHOTO_ID.fullmatch(photo) or type(score) not in (int,float) or not 0<=score<=1:raise ValueError('Invalid review item')
   rows.append((kind,photo,float(score),source,now()))
  with contextlib.closing(self.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   purged=self.purged(db)
   before=db.execute('SELECT count(*) FROM review_items').fetchone()[0]
   db.executemany('INSERT OR IGNORE INTO review_items(kind,photo,score,source,created_at) VALUES(?,?,?,?,?)',(r for r in rows if r[1] not in purged))
   added=db.execute('SELECT count(*) FROM review_items').fetchone()[0]-before
  return {'added':added,'known':len(rows)-added}
 def catalog(self):
  with self.lock:
   with contextlib.closing(self.connect()) as con:
    key=archive_key(self.webroot,con)
    if key!=self.catalog_key:m,events=archive_load(self.webroot,con,key)
   if key!=self.catalog_key:
    ids={e['id'] for e in events};self.photo_ids={e['id']:{p['id'] for p in e.get('photos',[])} for e in events}
    self.ids=ids;self.redirects=m.get('eventRedirects',{});self.base_events=events;self.catalog_key=key
   return self.ids,self.redirects
 def focus_add(self,rows,apply=False):
  """Store where crops of photos should stay. rows: {"photo": id, "x": 0..1, "y": 0..1}, fractions of the picture from its
  left and top edge. A later row for the same photo replaces the earlier one. Without apply it only checks and counts."""
  clean={}
  for row in rows:
   photo=row.get('photo') if isinstance(row,dict) else None
   if not isinstance(photo,str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,200}',photo):raise ValueError('Invalid photo ID')
   point=[row.get('x'),row.get('y')]
   if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not 0<=v<=1 for v in point):raise ValueError('Focus: x and y are numbers from 0 to 1')
   clean[photo]=point
  with contextlib.closing(self.connect()) as db,db:
   have={r[0]:(r[1],r[2]) for r in db.execute('SELECT photo,x,y FROM photo_focus')}
   new=sum(1 for p in clean if p not in have);changed=sum(1 for p,v in clean.items() if p in have and tuple(v)!=have[p])
   if apply:
    db.executemany('INSERT OR REPLACE INTO photo_focus(photo,x,y) VALUES(?,?,?)',[(p,float(v[0]),float(v[1])) for p,v in clean.items()])
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'focus-add','','',str(len(clean)),''))
  return {'rows':len(clean),'new':new,'changed':changed,'applied':bool(apply)}
 def all(self,db=None):
  with opened(self.db,timeout=15) if db is None else contextlib.nullcontext(db) as con:
   return {i:{**public_edit(json.loads(p)),'revision':r,'updatedAt':t} for i,p,r,t in con.execute('SELECT id,payload,revision,updated_at FROM edits')}
 def purged(self,db=None):
  if db is None:
   with contextlib.closing(self.connect()) as db:return self.purged(db)
  return {r[0] for r in db.execute('SELECT photo FROM admin_purged')}
 def _chosen_covers(self):
  with _readonly_db(self.db) as db:
   row=db.execute("SELECT value FROM settings WHERE key='revision.covers'").fetchone()
   cached=self._covers_cache
   if row and cached is not None and cached[0]==row[0]:return cached[1]
   chosen=dict(db.execute('SELECT event,photo FROM automatic_cover UNION ALL SELECT event,photo FROM event_cover_vote'))
   if row:self._covers_cache=(row[0],chosen)
   return chosen
 def events(self,db=None):
  """All events with saved hiddenPhotos/deleted applied (album and uploaded)."""
  if getattr(self,'uploads',None):
   events=self.uploads.events(db)
   if db is None:chosen=self._chosen_covers()
   else:chosen=dict(db.execute('SELECT event,photo FROM automatic_cover UNION ALL SELECT event,photo FROM event_cover_vote'))
   for event in events:
    if event['id'] in chosen:event['cover']=chosen[event['id']]
   return events
  if db is None:
   self.catalog();base=self.base_events
  else:
   key=archive_key(self.webroot,db)
   base=self.base_events if key==self.catalog_key else archive_load(self.webroot,db,key)[1]
  events={e['id']:copy.deepcopy(e) for e in base}
  for ident,edit in self.all(db).items():
   if ident in events:
    apply_title(events[ident],edit)
    for key in ('hiddenPhotos','deleted'):
     if key in edit:events[ident][key]=edit[key]
    photo_shoots.apply_edit(events[ident],edit)
  return self.apply_holds(list(events.values()),db)
 def import_dates(self):
  """Count distinct visible photos. Include expandable frames. Keep capture days local."""
  events=self.events()
  hidden=self.purged()
  for event in events:hidden.update(event.get('hiddenPhotos',[]))
  seen=set();newest=''
  for event in events:
   if event.get('deleted'):continue
   for photo in event['photos']:
    key=photo['id']
    if key in hidden or key in seen:continue
    seen.add(key)
    date=photo.get('date')
    if not isinstance(date,str) or date[:10]<=newest:continue
    try:day=datetime.date.fromisoformat(date[:10]).isoformat()
    except ValueError:continue
    if day==date[:10]:newest=day
  return {'photos':len(seen),**({'newest':newest} if newest else {})}
 def row_hidden(self,event_id,db=None):
  return self.uploads.row_hidden(event_id,db) if getattr(self,'uploads',None) else []
 def save(self,event_id,payload,admin=False,*,allow_separate=False):
  ids,redirects=self.catalog();event_id=redirects.get(event_id,{}).get('id',event_id)
  upload_ids={e['id'] for e in self.uploads.events()} if getattr(self,'uploads',None) else set()
  if event_id not in ids and event_id not in upload_ids:raise LookupError('Event not found. Refresh the album.')
  if not isinstance(payload,dict) or set(payload)-{'title','place','notes','revision','hiddenPhotos','deleted','placeAt','separate'}:raise ValueError('Invalid fields')
  revision=payload.get('revision')
  if type(revision) is not int or revision<0:raise ValueError('Missing event version')
  updates={}
  for field,limit in [('title',160),('place',160),('notes',20000)]:
   if field in payload:
    value=payload[field]
    if not isinstance(value,str) or len(value)>limit:raise ValueError('A field is too long or invalid')
    value=value.strip()
    if field=='title' and not value:raise ValueError('The title cannot be empty')
    updates[field]=value
  if 'deleted' in payload:
   if type(payload['deleted']) is not bool:raise ValueError('Invalid event state')
   updates['deleted']=payload['deleted']
  photo_shoots.check_separate_edit(payload,updates,admin or allow_separate)
  if 'placeAt' in payload:
   # The point of a place chosen by name: photos of this event without their own location are shown there.
   # null takes it away again.
   at=payload['placeAt']
   if at is not None:
    if not isinstance(at,dict) or set(at)!={'lat','lon'} or any(type(at[k]) not in (int,float) or isinstance(at[k],bool) for k in at) \
       or not (-90<=at['lat']<=90 and -180<=at['lon']<=180) or any(v!=v for v in at.values()):raise ValueError('Invalid place')
   updates['placeAt']=None if at is None else {'lat':round(float(at['lat']),4),'lon':round(float(at['lon']),4)}
  allowed=set()
  if 'hiddenPhotos' in payload:
   hidden=payload['hiddenPhotos'];allowed=set(self.photo_ids.get(event_id,set()))
   if getattr(self,'uploads',None):
    for event in self.uploads.events():
     if event['id']==event_id:allowed.update(p['id'] for p in event['photos'])
   if not isinstance(hidden,list) or len(hidden)>20000 or any(not isinstance(i,str) for i in hidden) or len(hidden)!=len(set(hidden)):raise ValueError('Invalid event photo list')
   updates['hiddenPhotos']=hidden
  if not updates:raise ValueError('No changes')
  with contextlib.closing(self.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT payload,revision FROM edits WHERE id=?',(event_id,)).fetchone();old=json.loads(row[0]) if row else {};current=row[1] if row else 0
   if revision!=current:raise FileExistsError('Someone else changed this event. Copy your text, close the editor and open it again.')
   if 'hiddenPhotos' in updates:
    before=set(old['hiddenPhotos'] if 'hiddenPhotos' in old else self.row_hidden(event_id,db));purged=self.purged(db)
    stale=set(updates['hiddenPhotos'])-before-allowed
    # Photos deleted for good may still be listed by an open page; drop them quietly. Anything else unknown is an error.
    if stale-purged:raise ValueError('Invalid event photo list')
    updates['hiddenPhotos']=[i for i in updates['hiddenPhotos'] if i not in stale]
    # A photo deleted for good stays hidden wherever it still exists, whatever an open page sends.
    updates['hiddenPhotos']+=[i for i in before if i in purged and i in allowed and i not in updates['hiddenPhotos']]
    after=set(updates['hiddenPhotos'])
    self.hold(db,after-before-self.active_holds(db),'manual','editor')
    if admin:self.release(db,before-after,None)
    if admin and getattr(self,'uploads',None):
     db.executemany('DELETE FROM import_hidden WHERE photo=?',((i,) for i in before-set(updates['hiddenPhotos'])))
    if not admin and before-set(updates['hiddenPhotos'])-purged:raise PermissionError('Only an administrator can return hidden photos: use the admin page (/admin.html).')
   if not admin and old.get('deleted') and updates.get('deleted') is False:raise PermissionError('Only an administrator can restore a removed event: use the admin page (/admin.html).')
   if 'title' in updates:
    old.pop('titleRecipe',None);old.pop('titleUk',None)
    updates['titleSource']='person'
   old.update(updates)
   if old.get('placeAt',0) is None:old.pop('placeAt')
   stamp=now();current+=1
   db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(event_id,json.dumps(old,ensure_ascii=False),current,stamp))
  return {'ok':True,'id':event_id,**public_edit(old),'revision':current,'updatedAt':stamp}

def archive_key(webroot,con):
 """Which copy of the first archive is in force: 'db:<when>' once it was folded into the database (archive-fold),
 else the album file the published page names."""
 try:row=con.execute("SELECT value FROM settings WHERE key='archive.folded'").fetchone()
 except sqlite3.OperationalError:row=None   # a database the album service has not opened yet
 if row:return 'db:'+json.loads(row[0])['at']
 match=re.search(r'data-album-url="([^"]+)"',(Path(webroot)/'index.html').read_text(encoding='utf-8'))
 if not match:raise ValueError('Album manifest missing')
 return match[1]

def archive_load(webroot,con,key):
 """(manifest, events) of the first archive for a key from archive_key: from the database, or from the album files."""
 if key.startswith('db:'):
  return json.loads(con.execute("SELECT value FROM settings WHERE key='archive.manifest'").fetchone()[0]),[json.loads(r[0]) for r in con.execute('SELECT payload FROM archive_events ORDER BY position')]
 webroot=Path(webroot)
 def read(url):
  p=(webroot/url.lstrip('/')).resolve()
  if not p.is_relative_to(webroot.resolve()):raise ValueError('Invalid album path')
  return json.loads(p.read_text(encoding='utf-8'))
 m=read(key);return m,[e for y in m['years'] for e in read(y['url'])['events']]

def face_tables(db):
 # Keep durable geometry in the album. Images and vectors never enter these tables.
 db.execute("""CREATE TABLE IF NOT EXISTS person_face(
  id TEXT PRIMARY KEY,photo TEXT NOT NULL,x REAL NOT NULL,y REAL NOT NULL,size REAL NOT NULL,
  width INTEGER NOT NULL,height INTEGER NOT NULL,revision TEXT NOT NULL,convention TEXT NOT NULL,at TEXT NOT NULL)""")
 db.execute('CREATE INDEX IF NOT EXISTS person_face_photo ON person_face(photo)')
 db.execute("""CREATE TABLE IF NOT EXISTS person_face_link(
  face INTEGER PRIMARY KEY,photo TEXT NOT NULL,saved TEXT,reason TEXT,
  CHECK ((saved IS NULL) != (reason IS NULL)))""")
 db.execute('CREATE INDEX IF NOT EXISTS person_face_saved ON person_face_link(saved)')
