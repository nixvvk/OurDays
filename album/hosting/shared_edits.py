#!/usr/bin/env python3
"""LAN family-album editing API. Bind to loopback and expose only through private nginx."""
import argparse,base64,contextlib,copy,datetime,getpass,hashlib,hmac,io,ipaddress,json,os,re,secrets,shutil,socket,sqlite3,struct,sys,tempfile,threading,time,unicodedata,zlib
from http.cookies import SimpleCookie
import ssl
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs,quote,urlsplit,unquote
if __package__:
 from . import document_scan,error_log,photo_turns,privacy_scan
else:
 import document_scan,error_log,photo_turns,privacy_scan
PUBLIC_CA=Path('/etc/family-album-public/ca.crt')
# Admin password hashes, one per line (created by the administrator with `shared_edits.py hash-password`).
ADMIN_PASSWORD_FILE=Path(os.environ.get('FAMILY_ALBUM_ADMIN_PASSWORD_FILE','/etc/family-album/admin-password'))
ADMIN_COOKIE='album_admin';ADMIN_SESSION_SECONDS=12*3600;ADMIN_MAX_FAILURES=5;ADMIN_FAILURE_WINDOW=900;PBKDF2_ROUNDS=600000
PHOTO_ID=re.compile(r'[A-Za-z0-9_-]{1,160}')
# What a checker may propose for an administrator's review: photos that look like documents, and intimate photos.
REVIEW_KINDS=('document','sensitive')
# Largest request body the admin routes accept; routes that carry a list of photo IDs need more than the default 4 KB.
ADMIN_REQUEST_LIMITS={'/api/admin/homes/preview':524288,'/api/admin/homes/place':65536,'/api/admin/homes/apply':524288,'/api/admin/turns':524288,'/api/admin/import/members':32768,'/api/admin/import/update/apply':2*1024*1024,'/api/admin/import/update/preview':2*1024*1024,'/api/admin/held/add-many':196608,'/api/admin/members':32768,'/api/admin/restore-many':131072,'/api/admin/delete-many':131072,'/api/admin/review/decide':131072,'/api/admin/held/decide':32768}
REVIEW_PAGE=120
ADMIN_REQUEST_LIMITS['/api/admin/pets']=32768  # Up to 200 photo IDs in one review.
DOWNLOAD_LIMIT=2000        # photos in one downloaded archive
DOWNLOAD_BYTES=3*1024**3   # ... and its size as estimated beforehand
DOWNLOAD_ROOM=4*1024**3-64*1024**2   # what a plain zip archive can hold; a photo that would not fit is left out and the archive says so
DOWNLOAD_MINUTES=10        # how long a prepared archive can be fetched
DOWNLOAD_PENDING=50        # prepared archives remembered at a time
STACK_CHANCE=.15  # a group is stacked automatically when the chance that the family keeps more than one of its frames is at most this
STACK_PAGE=24    # automatic stacks sent to the admin page at a time
HELD_PAGE=24     # held uploads of the unsure kind sent to the admin page at a time
SERIES_PAGE=6   # series sent to the admin page at a time  # proposals of one kind sent to the admin page at a time
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def _writable_db(path):
 s=str(path)
 return bool(s and s!=':memory:' and 'mode=memory' not in s and 'mode=ro' not in s)
@contextlib.contextmanager
def _readonly_db(path,timeout=15):
 con=sqlite3.connect(path,timeout=timeout)
 try:yield con
 finally:con.close()
@contextlib.contextmanager
def opened(path,**options):
 """A database file that is committed and then closed at the end of the block. A plain `with sqlite3.connect(...)`
 commits but leaves the file open, and Windows will not move, replace or remove a file that is open."""
 options.setdefault('timeout',15)
 con=sqlite3.connect(path,**options)
 try:
  if _writable_db(path):
   con.execute('PRAGMA synchronous=NORMAL')
   con.execute(f"PRAGMA busy_timeout={max(1,int(options['timeout']*1000))}")
  with con:yield con
 finally:con.close()
def hash_password(password,salt=None,rounds=PBKDF2_ROUNDS):
 salt=salt or os.urandom(16);digest=hashlib.pbkdf2_hmac('sha256',password.encode(),salt,rounds)
 return f'pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}'
def check_password(password,stored):
 try:
  algo,rounds,salt,digest=stored.strip().split('$')
  if algo!='pbkdf2_sha256' or not 100000<=int(rounds)<=10000000:return False
  return hmac.compare_digest(hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),int(rounds)).hex(),digest)
 except (ValueError,TypeError):return False
SITE_TEXTS=('title','caption','uploadNote','oldPhotosTitle')
def person_key(name):return unicodedata.normalize('NFC',str(name)).strip().lower()
def birth_date(value):
 """Keep the supplied precision. An empty field removes the constraint."""
 if isinstance(value,str):
  value=value.strip()
  if not value:return ''
  if re.fullmatch(r'[0-9]{4}(?:-[0-9]{2}-[0-9]{2})?',value):
   try:
    if datetime.date.fromisoformat(value+'-01-01' if len(value)==4 else value)<=datetime.date.today():return value
   except ValueError:pass
 raise ValueError('Enter a valid birth year or date in YYYY-MM-DD format, no later than today.')

def before_birth(photo,birthdays):
 """Exclude only on the capture date, at the precision both dates share."""
 if not birthdays or photo.get('dateFrom') in ('event','estimated','unknown'):return ()
 stamp=photo.get('date')
 if not isinstance(stamp,str):return ()
 try:
  if re.fullmatch(r'[0-9]{4}(?:-[0-9]{2})?',stamp):
   datetime.date.fromisoformat(stamp+('-01-01' if len(stamp)==4 else '-01'))
  elif re.match(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:$|[T ])',stamp):
   # Use the local day recorded by the camera, including around midnight.
   datetime.datetime.fromisoformat(stamp.removesuffix('Z'))
   stamp=stamp[:10]
  else:return ()
 except ValueError:return ()
 return tuple(m for m,born in birthdays.items() if stamp[:len(born)]<born[:len(stamp)])

SETTING_KEYS=('site.title','site.caption','site.uploadNote','site.oldPhotosTitle','site.festive','site.design','members')
DESIGNS=('light','dark','christmas')
def legacy_design(festive):
 return 'christmas' if festive else 'light'
def apply_design(site,changed):
 # A previous service version can change the checkbox without knowing about designs.
 design=site.get('design',legacy_design(site.get('festive')))
 if 'site.design' in changed:design=changed['site.design']
 if 'site.festive' in changed and ('site.design' not in changed or (design in DESIGNS and (design=='christmas')!=changed['site.festive'])):
  design=legacy_design(changed['site.festive'])
 site['design']=design if design in DESIGNS else 'light'
 site['festive']=site['design']=='christmas'
def member_group(member,previous=None):
 try:from . import home_rules
 except ImportError:import home_rules
 return home_rules.member_group(member,previous)

def family_file(webroot):
 """The family settings the site was built from: `<webroot>/family-settings.json` on the server (written by the site
 build) or `config/family.json` in a checkout."""
 places=[Path(webroot)/'family-settings.json',Path(__file__).resolve().parent.parent/'config'/'family.json',Path(__file__).resolve().parent.parent/'config'/'family.example.json']
 path=next((p for p in places if p.is_file()),None)
 if not path:raise RuntimeError('Family settings not found: expected '+' or '.join(map(str,places)))
 return json.loads(path.read_text(encoding='utf-8'))

def public_edit(payload):
 """A stored recipe is internal. Clients need only the two display strings."""
 return {k:v for k,v in payload.items() if k!='titleRecipe'}

def apply_title(event,edit):
 if 'title' in edit:
  event['title']=edit['title']
  event['titleSource']=edit.get('titleSource','person')
  event.pop('titleUk',None)
  if event['titleSource']=='auto' and 'titleUk' in edit:event['titleUk']=edit['titleUk']

def store_suggestion(db,event,suggestion,revision):
 """Caller owns the write transaction and the visible event snapshot.

 Accept only a trusted, already-rendered service suggestion. Never offer this
 as a client endpoint. The same row and revision protect edits and names.
 """
 if not db.in_transaction:raise RuntimeError('A title write needs a transaction')
 try:from .uploads import title_source
 except ImportError:from uploads import title_source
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

ALBUM_VERSION='0.1.0-preview.4.3.1'
SCHEMA_VERSION=17

def schema_number(db):
 version=db.execute('PRAGMA user_version').fetchone()[0]
 if version>SCHEMA_VERSION or version<0:
  raise RuntimeError(f'Unsupported album database version {version}. This album supports up to {SCHEMA_VERSION}. Use a compatible release or restore a matching backup in a new folder.')
 return version

LAN_NETWORKS=(
 ipaddress.IPv4Network((0xc0a80000,16)),
 *(ipaddress.ip_network(n) for n in ('127.0.0.0/8','10.0.0.0/8','172.16.0.0/12','169.254.0.0/16','::1/128','fc00::/7','fe80::/10')),
)

def lan_ip(text):
 try:addr=ipaddress.ip_address(str(text).strip().split('%')[0])
 except ValueError:return False
 if addr.version==6 and addr.ipv4_mapped:addr=addr.ipv4_mapped
 return any(addr in net for net in LAN_NETWORKS if net.version==addr.version)

def _loopback_ip(text):
 try:addr=ipaddress.ip_address(str(text).strip().split('%')[0])
 except ValueError:return False
 if addr.version==6 and addr.ipv4_mapped:addr=addr.ipv4_mapped
 return addr.is_loopback

def check_compatible(path):
 path=Path(path).resolve()
 if not path.is_file():return
 with path.open('rb') as f:header=f.read(100)
 if len(header)>=64 and header[:16]==b'SQLite format 3\x00':
  version=int.from_bytes(header[60:64],'big',signed=True)
  if version<0 or version>SCHEMA_VERSION:
   raise RuntimeError(f'Unsupported album database version {version}. This album supports up to {SCHEMA_VERSION}. Use a compatible release or restore a matching backup in a new folder.')
  return
 with opened(path.as_uri()+'?mode=ro&immutable=1',uri=True) as db:schema_number(db)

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
   self.upgrade(db)
   if _writable_db(self.db):self.ensure_revision_triggers(db)
   try:from . import people_generation
   except ImportError:import people_generation
   people_generation.observe(db)
 @classmethod
 def ensure_revision_triggers(cls,db):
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
      photo['people']=photo.get('people',[])+[m['name'][source]]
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
 def save(self,event_id,payload,admin=False):
  ids,redirects=self.catalog();event_id=redirects.get(event_id,{}).get('id',event_id)
  upload_ids={e['id'] for e in self.uploads.events()} if getattr(self,'uploads',None) else set()
  if event_id not in ids and event_id not in upload_ids:raise LookupError('Event not found. Refresh the album.')
  if not isinstance(payload,dict) or set(payload)-{'title','place','notes','revision','hiddenPhotos','deleted','placeAt'}:raise ValueError('Invalid fields')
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
# --- downloads: photos handed out as files, for printing -----------------------------------------------------
def orientation(segment):
 """How an Exif block says the picture is stored turned: 1 (upright) to 8."""
 try:
  t=segment[6:];order='little' if t[:2]==b'II' else 'big';u=lambda b:int.from_bytes(b,order);at=u(t[4:8])
  for k in range(u(t[at:at+2])):
   entry=t[at+2+12*k:at+14+12*k]
   if u(entry[:2])==0x0112:
    way=u(entry[8:10]);return way if 1<=way<=8 else 1
 except Exception:pass
 return 1
def turn_block(way):
 """The smallest Exif block there is: it says how to turn the picture and nothing else."""
 body=b'Exif\x00\x00MM\x00\x2a\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01'+bytes([0,way,0,0])+b'\x00\x00\x00\x00'
 return b'\xff\xe1'+(len(body)+2).to_bytes(2,'big')+body
def print_copy(path):
 """A photo file as it is handed out for download, made from the album's copy or from the original as it was uploaded.
 A plain JPEG keeps its picture as it is, not recompressed; every descriptive block is removed (place, camera, date,
 comments, previews). Only what is needed to draw the picture stays: JFIF, the colour profile, the Adobe colour marker,
 and how to turn the picture when it is stored turned. Anything else is redrawn upright as a JPEG without any such
 block: another format (HEIC, PNG, WebP), a file with a second picture or other data inside (a gain map, a moving
 photo), or a file this cannot read."""
 data=Path(path).read_bytes();kept=[];turn=1;i=2;plain=data[:2]==b'\xff\xd8' and data.rstrip(b'\x00')[-2:]==b'\xff\xd9'
 while plain:
  if i+4>len(data) or data[i]!=0xFF:plain=False;break
  marker=data[i+1]
  if marker==0xFF:i+=1;continue                      # fill byte
  if marker==0xDA:                                   # the picture itself follows
   if data.find(b'\xff\xd8',i)!=-1:plain=False      # ... and a second picture after it
   break
  size=int.from_bytes(data[i+2:i+4],'big');block=data[i+4:i+2+size]
  if size<2 or i+2+size>len(data) or (marker==0xE2 and block[:4]==b'MPF\x00'):plain=False;break
  if marker==0xE1 and block[:4]==b'Exif':turn=orientation(block)
  if not (0xE0<=marker<=0xEF or marker==0xFE) or marker==0xE0 or marker==0xEE or (marker==0xE2 and block[:11]==b'ICC_PROFILE'):kept.append(data[i:i+2+size])
  i+=2+size
 if plain:
  first=1 if kept and kept[0][1]==0xE0 else 0   # JFIF stays first
  return b'\xff\xd8'+b''.join(kept[:first])+(turn_block(turn) if turn!=1 else b'')+b''.join(kept[first:])+data[i:]
 from PIL import Image,ImageOps
 try:
  import pillow_heif;pillow_heif.register_heif_opener()
 except ImportError:pass
 try:
  with Image.open(path) as image:
   profile=image.info.get('icc_profile');image=ImageOps.exif_transpose(image).convert('RGB');target=io.BytesIO()
   image.save(target,'JPEG',quality=95,exif=b'',**({'icc_profile':profile} if profile else {}));return target.getvalue()
 except Exception:raise LookupError('Photo not found')
def zip_stream(write,files):
 """Writes a plain zip archive (stored, not compressed: JPEGs do not shrink) to write(), one file at a time.
 files yields (name, bytes, (year, month, day, hour, minute, second)). Every header is complete, so it opens everywhere."""
 entries=[];offset=0
 for name,data,(y,mo,d,h,mi,s) in files:
  raw=name.encode();crc=zlib.crc32(data);clock=h<<11|mi<<5|s//2;day=(min(max(y,1980),2107)-1980)<<9|mo<<5|d
  head=struct.pack('<4sHHHHHIIIHH',b'PK\x03\x04',20,0x0800,0,clock,day,crc,len(data),len(data),len(raw),0)+raw
  write(head);write(data);entries.append((raw,crc,len(data),clock,day,offset));offset+=len(head)+len(data)
 start=offset
 for raw,crc,size,clock,day,at in entries:
  record=struct.pack('<4sHHHHHHIIIHHHHHII',b'PK\x01\x02',20,20,0x0800,0,clock,day,crc,size,size,len(raw),0,0,0,0,0,at)+raw;write(record);offset+=len(record)
 write(struct.pack('<4sHHHHIIH',b'PK\x05\x06',0,0,len(entries),len(entries),offset-start,start,0))
def archive_title(text):
 """A safe file name for a downloaded archive, from the title the page shows."""
 text=''.join(c if c.isalnum() or c in '-_.,()·–' else ' ' for c in unicodedata.normalize('NFC',str(text)));return ' '.join(text.split())[:80].strip(' .') or 'photos'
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
def album_snapshot(webroot,db):
 """Everything the album serves from its events, as one text: used to prove that a change of storage changed nothing."""
 store=Store(webroot,db);ids,redirects=store.catalog();shown={'ids':sorted(ids),'redirects':redirects}
 try:
  try:from .uploads import UploadStore
  except ImportError:from uploads import UploadStore
 except ImportError:shown['events']=store.events()   # no image libraries here: the album without its uploads
 else:
  store.uploads=UploadStore(webroot,db,start_worker=False);store.uploads.edits_store=store
  shown['events']=store.uploads.events();shown['catalog']=store.uploads.catalog()
 return json.dumps(shown,sort_keys=True,ensure_ascii=False)
def archive_fold(webroot,db,apply=False,undo=False):
 """Fold the first archive (the album files a computer built once) into the album database, every ID kept, or take that
 back with undo. Nothing but the place the events are read from changes: before anything is written the album is
 computed both ways on a private copy of the database and must come out identical, and again after writing; a
 difference undoes the step. The album files and the photos stay where they are."""
 db=Path(db);store=Store(webroot,db)
 with contextlib.closing(store.connect()) as con:
  key=archive_key(webroot,con);folded=key.startswith('db:')
  match=re.search(r'data-album-url="([^"]+)"',(Path(webroot)/'index.html').read_text(encoding='utf-8'))
  try:manifest,events=archive_load(webroot,con,match[1]) if match else (None,None)
  except (OSError,ValueError,KeyError):manifest,events=None,None
 report={'folded':folded,'applied':False,'albumFiles':events is not None}
 if events is not None:
  photos=[p['id'] for e in events for p in e.get('photos',[])]
  report.update(events=len(events),photos=len(photos),redirects=len(manifest.get('eventRedirects',{})))
  if len({e['id'] for e in events})!=len(events) or len(set(photos))!=len(photos):raise ValueError('The album files hold the same event or photo twice')
 if undo and not folded:return {**report,'note':'The first archive is not folded into the database: nothing to undo'}
 if not undo and folded:
  with contextlib.closing(store.connect()) as con:same=events is None or archive_load(webroot,con,key)[1]==events
  return {**report,'sameAsFiles':same,'note':'The first archive is already folded into the database'}
 if events is None:raise ValueError('The album files of the first archive are not there' if undo else 'Album manifest missing')
 def write(con):
  if undo:con.execute('DELETE FROM archive_events');con.execute("DELETE FROM settings WHERE key IN ('archive.folded','archive.manifest')");return
  con.execute('DELETE FROM archive_events')
  con.executemany('INSERT INTO archive_events(id,position,payload) VALUES(?,?,?)',[(e['id'],n,json.dumps(e,ensure_ascii=False)) for n,e in enumerate(events)])
  for name,value in (('archive.manifest',{**manifest,'years':[]}),('archive.folded',{'at':now(),'from':key,'events':len(events),'photos':len(photos)})):
   con.execute('INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)',(name,json.dumps(value,ensure_ascii=False),now()))
 before=album_snapshot(webroot,db)
 with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:   # the trial: a private copy of the database
  trial=Path(folder)/'trial.sqlite3'
  with opened(db) as source,opened(trial) as target:source.backup(target)
  with opened(trial) as con:write(con)
  report['identical']=album_snapshot(webroot,trial)==before
 if not report['identical']:raise ValueError('The album would not come out the same: nothing was changed')
 if not apply:return report
 copy_to=db.with_name('edits-before-archive-fold.sqlite3')
 with opened(db) as source,opened(copy_to) as target:source.backup(target);target.execute('PRAGMA journal_mode=DELETE')
 with contextlib.closing(store.connect()) as con,con:
  write(con);con.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'archive-unfold' if undo else 'archive-fold','','','',''))
 if album_snapshot(webroot,db)!=before:   # must not happen after the trial; take it back rather than leave a doubt
  with opened(copy_to) as source,opened(db) as target:
   rows=list(source.execute('SELECT id,position,payload FROM archive_events'));kept=list(source.execute("SELECT key,value,updated_at FROM settings WHERE key IN ('archive.folded','archive.manifest')"))
   target.execute('DELETE FROM archive_events');target.execute("DELETE FROM settings WHERE key IN ('archive.folded','archive.manifest')")
   target.executemany('INSERT INTO archive_events VALUES(?,?,?)',rows);target.executemany('INSERT INTO settings VALUES(?,?,?)',kept)
  raise ValueError('The album did not come out the same after the change: it was taken back')
 return {**report,'applied':True,'folded':not undo,'databaseCopy':str(copy_to)}
BACKUP_VERSION=2
BAD_CATALOG='The album catalog or a year file is missing or unreadable. Check the album files and try again'
OUTSIDE_ASSETS='The catalog and its year files must be regular JSON files inside the album assets folder'
CHANGED_CATALOG='The album catalog or a year file changed during backup. Pause updates and try again'

def catalog_file(web,url):
 # Only local URLs suitable for a generated data-album-url attribute on every platform.
 if not isinstance(url,str) or not re.fullmatch(r'/assets/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json',url):
  raise ValueError(OUTSIDE_ASSETS)
 path=Path(web).resolve()/url[1:]
 if path.resolve()!=path:raise ValueError(OUTSIDE_ASSETS)
 if not path.is_file():raise ValueError(BAD_CATALOG)
 return path

def selected_catalog(web):
 try:
  matches=set(re.findall(r'data-album-url="([^"]+)"',(Path(web)/'index.html').read_text(encoding='utf-8')))
 except (OSError,UnicodeError):raise ValueError(BAD_CATALOG) from None
 if len(matches)!=1:raise ValueError(BAD_CATALOG)
 return matches.pop()

def backup_archive(web,db):
 """Read the exact bytes that supply the snapshot's events. Never infer a selector from a listing."""
 if db.execute("SELECT 1 FROM settings WHERE key='archive.folded'").fetchone():
  try:
   meta=json.loads(db.execute("SELECT value FROM settings WHERE key='archive.folded'").fetchone()[0])
   manifest,events=archive_load(web,db,'db:'+meta['at'])
   if not isinstance(manifest,dict) or meta['events']!=len(events) or meta['photos']!=sum(len(e['photos']) for e in events):
    raise ValueError
  except (TypeError,KeyError,ValueError):raise ValueError(BAD_CATALOG) from None
  return {'mode':'database'},events
 def read(url):
  path=catalog_file(web,url)
  try:
   data=path.read_bytes()
   return json.loads(data.decode('utf-8')),hashlib.sha256(data).hexdigest()
  except (OSError,ValueError):raise ValueError(BAD_CATALOG) from None
 url=selected_catalog(web);manifest,digest=read(url)
 if not isinstance(manifest,dict) or not isinstance(manifest.get('years'),list):raise ValueError(BAD_CATALOG)
 years={};events=[]
 for year in manifest['years']:
  if not isinstance(year,dict):raise ValueError(BAD_CATALOG)
  link=year.get('url');part,sha=read(link)
  if link in years or link==url or not isinstance(part,dict) or not isinstance(part.get('events'),list):
   raise ValueError(BAD_CATALOG)
  years[link]=sha;events.extend(part['events'])
 return {'mode':'files','path':url,'sha256':digest,'years':years},events

def archive_digests(archive):
 if archive['mode']=='database':return {}
 return {archive['path']:archive['sha256'],**archive['years']}

def check_archive_copy(web,root,archive,staged=None):
 if archive['mode']=='database':return
 if selected_catalog(web)!=archive['path']:raise ValueError(CHANGED_CATALOG)
 for url,expected in archive_digests(archive).items():
  backup=root/'site'/url[1:]
  saved=staged[backup] if staged and backup in staged else catalog_file(root/'site',url)
  if file_sha256(catalog_file(web,url))!=expected or file_sha256(saved)!=expected:raise ValueError(CHANGED_CATALOG)

def id_digest(ids):
 return hashlib.sha256(json.dumps(sorted(ids),separators=(',',':')).encode('ascii')).hexdigest()

def recovery_record(web,db,uploads,media=None):
 """Project only membership from the local snapshot. No server, worker or network SQLite connection."""
 archive,events=backup_archive(web,db)
 if media is not None:
  for event in events:
   for photo in event.get('photos',[]):
    for field in ('src','preview','thumb'):
     url=photo.get(field,'')
     if url.startswith('/media/'):media.add(unquote(url[7:]))
 counts={label:db.execute('SELECT count(*) FROM '+table).fetchone()[0] for label,table in (
  ('stacks','photo_stacks'),('answers','person_choice'),('administrators','admins'),('birthdays','person_birthday'))}
 # Mirror UploadStore.events and Admin.hidden_ids. A merged event retains the
 # hidden lists from both sources. A saved edit can also hide a photo globally.
 if uploads:
  merged={e['id']:e for e in events}
  for raw, in db.execute('SELECT payload FROM upload_timeline'):
   e=json.loads(raw);base=merged.get(e['id'])
   if base is None:merged[e['id']]=e
   else:
    base['photos'].extend(e['photos'])
    base.setdefault('hiddenPhotos',[]).extend(e.get('hiddenPhotos',[]))
  try:from . import date_edits
  except ImportError:import date_edits
  date_edits.project(db,merged)
  events=list(merged.values())
 photos={};hidden_by={};deleted={};hidden={row[0] for row in db.execute('SELECT photo FROM admin_purged')}
 for e in events:
  key=e['id']
  photos.setdefault(key,[]).extend(p['id'] for p in e['photos'])
  hidden_by.setdefault(key,set()).update(e.get('hiddenPhotos',[]))
  deleted.setdefault(key,e.get('deleted',False))
 for key,data in db.execute('SELECT id,payload FROM edits'):
  if key not in photos:continue
  edit=json.loads(data)
  if 'hiddenPhotos' in edit:
   prior=hidden_by[key].intersection(photos[key]) if uploads else set()
   hidden_by[key]=prior.union(edit['hiddenPhotos'])
  deleted[key]=edit.get('deleted',deleted[key])
 if db.execute("SELECT 1 FROM sqlite_master WHERE name='photo_hold'").fetchone():hidden.update(Store.active_holds(db))
 for ids in hidden_by.values():hidden.update(ids)
 visible=set();removed=set();counts.update(totalPhotos=0,totalEvents=0)
 for key,ids in photos.items():
  if deleted[key]:removed.update(ids);continue
  shown=[i for i in ids if i not in hidden]
  visible.update(shown);counts['totalPhotos']+=len(shown);counts['totalEvents']+=bool(shown)
 # A photo moved out of a deleted event can still be visible elsewhere.
 return {'version':BACKUP_VERSION,'archive':archive,'counts':counts,
         'visibleSHA256':id_digest(visible),'hiddenSHA256':id_digest(hidden|(removed-visible))}

BACKUP_FOLDER='album-backup'   # the album writes only inside this folder of the place the family chose
BACKUP_MARK='ALBUM-BACKUP.json'
BACKUP_DATABASES=7             # dated copies of the database kept
BACKUP_EVERY=24*3600           # a backup is due this long after the last good one
BACKUP_SILENCE=15*60          # warn after 15 minutes without measurable progress
BACKUP_RETRY=3600              # ... and this long after a failed one (a network folder may be offline for a while)
BACKUP_README="""This folder is a backup of a family photo album, written by the album itself.

private/         private family settings when configured. Keep these out of the web folder.
database/        dated copies of the album database (events, edits, uploads, settings, administrators)
uploads/images/  every uploaded photo, in the sizes the album shows
uploads/music/      music for highlights, without the original tags or artwork
uploads/originals/  uploaded photos as they were received; prints are made from them (they may hold location data)
site/media/      the photos of the first archive
site/assets/     the album files of the first archive

To restore on the computer that runs the album:
1. Stop the album service.
2. Keep the backup read-only and use separate private scratch storage. Follow hosting/README.md.
   From album/ run python restore_check.py --backup "/path/to/album-backup" --scratch "/path/to/scratch"
   Use the archive choice in ALBUM-BACKUP.json. In files mode, rebuild both pages with archive.path. In database mode, keep the archive in the database and ignore stale catalog files. For an older record, supply the independently verified original path to the drill with --catalog /assets/book.json (example only). Never guess from a file name, size or date. If the path is unknown, stop. A completed legacy check prints counts and exits with code 3 (unverified).
   Optional: use --report-dir with a private folder outside this backup. See hosting/README.md.
   If the record contains mediaSHA256, add --verify-media to check every photo file.
3. Stop on any mismatch. The drill checks six counts and visible and hidden photo IDs by digest.
   Older records need an independent comparison of counts and visibility before recovery.
4. Restore the marked database into a new private folder as edits.sqlite3 (quick start uses album.sqlite3).
   Restore private/family.json outside the web folder. Disconnect the backup before startup.
   Copy uploads/images/, uploads/originals/ and uploads/music/ (if present) into the data folder under the same names.
   Copy site/media/ and site/assets/ into the site folder.
5. Rebuild with the verified path in files mode. Quick start accepts --catalog PATH on the first launch.
   Check the isolated album, access controls and media before reopening it. Verify the backup destination.

Do not edit or delete files here by hand: the next backup would copy them again or report a problem.
"""
MISSING_SOURCE='An album source folder is unavailable. Reconnect the photo drive and try again'
PENDING_UPLOADS="status IN ('queued','processing') OR (status='error' AND json_extract(payload,'$.retryStorage')=1)"

def missing_originals(db):
 # Older versions could publish a picture without ever recording an original.
 # A recorded file that has since disappeared is a separate, blocking error.
 return db.execute("SELECT COUNT(*) FROM upload_files WHERE status='published' AND NOT coalesce(length(json_extract(payload,'$.original')),0)").fetchone()[0]

def tree(folder,keep=None,advance=None):
 """{relative path: (size, whole seconds of the modification time)} for the files under a folder."""
 found={};folder=Path(folder)
 if not folder.is_dir():return found
 # An inaccessible subtree is never evidence that its files were deleted.
 def stop(error):raise error
 for base,_,names in os.walk(folder,onerror=stop):
  for name in names:
   if name.endswith('.part') or (keep and not keep(name)):continue
   path=Path(base)/name
   try:info=path.stat()
   except FileNotFoundError:continue # a file can be replaced during an upload
   found[path.relative_to(folder).as_posix()]=(info.st_size,int(info.st_mtime))
   if advance:advance()
 return found
def file_sha256(path,advance=None):
 value=hashlib.sha256()
 with path.open('rb') as f:
  for part in iter(lambda:f.read(1024*1024),b''):
   value.update(part)
   if advance:advance()
 return value.hexdigest()
def media_entry(relative,sha256):
 # Bind bytes to the exact backup-relative POSIX path, without storing names or photo IDs.
 return hashlib.sha256(relative.encode('utf-8','surrogatepass')+b'\0'+bytes.fromhex(sha256)).digest()
def media_list(entries):
 # Preserve multiplicity, independent of filesystem traversal order. The completion
 # marker publishes the entire list atomically and the drill proof covers it too.
 return base64.b64encode(b''.join(sorted(entries))).decode('ascii')
def same_file(name,here,there):
 """Is the copy `there` (size, time) the file `here`? A photo file never changes once written, so its size settles
 it; an album file can change, so its time must match too, within the two seconds some disks round to."""
 return bool(there) and here[0]==there[0] and (not name.endswith('.json') or abs(here[1]-there[1])<=2)
def backup_directory(path):
 # Ask for owner-only access at creation, without changing the service's
 # process-wide umask or chmod'ing a family's chosen parent folder.
 path.mkdir(mode=0o700,exist_ok=True)
 if path.is_symlink() or path.is_junction():raise ValueError('Use a private backup folder without symbolic links')

def backup_opener(path,flags):
 return os.open(path,flags,0o600)

def backup_write(path,data):
 # Replace the previous file with a privately created one, even on a repeat.
 out=tempfile.NamedTemporaryFile(dir=path.parent,suffix='.part',delete=False)
 try:
  with out:out.write(data)
  os.replace(out.name,path)
 except BaseException:
  Path(out.name).unlink(missing_ok=True)
  raise

class Backup:
 """A second copy of the album in a folder the family chose: every uploaded photo, the photos and album files of
 the first archive, and dated copies of the database. It is a plain copy that any file manager can read. The folder
 is on this computer or on a network share this computer has connected; nothing is sent anywhere else.
 Settings and the result of the last run are kept in the album database and are shown to administrators only."""
 def __init__(self,store):
  self.store=store;self.lock=threading.Lock();self.stop=threading.Event();self.progress=None;self.thread=None;self.activity=None
  self.defer_lock=threading.Lock();self.copying_files=False;self.deferred_unlinks=set();self.deferred_music=set()
 def unlink_music(self,path):
  with self.defer_lock:
   if self.copying_files:
    self.deferred_music.add(path)
    return
   with contextlib.suppress(OSError):path.unlink(missing_ok=True)
 def unlink_or_defer(self,uploads,idents):
  if not uploads or not idents or not hasattr(uploads,'unlink_deleted_files'):return
  with self.defer_lock:
   if self.copying_files:
    self.deferred_unlinks.update(idents)
    return
   uploads.unlink_deleted_files(idents)
 # --- settings -----------------------------------------------------------------------------------------------
 def read(self,key,default=None):
  with contextlib.closing(self.store.connect()) as db:row=db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
  return json.loads(row[0]) if row else default
 def write(self,key,value):
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   if value is None:db.execute('DELETE FROM settings WHERE key=?',(key,))
   else:db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',(key,json.dumps(value,ensure_ascii=False),now()))
 def folder(self):return self.read('backup.folder','')
 def private_config(self):
  """The build's browser copy omits homes. Only use the explicitly selected private file."""
  source=getattr(self,'family_path',None) or os.environ.get('OURDAYS_BACKUP_FAMILY')
  if not source:return None
  path=Path(source)
  if not path.is_absolute():raise ValueError('The private settings path must be absolute')
  try:
   data=path.read_bytes();raw=json.loads(data.decode('utf-8-sig'))
   if not isinstance(raw,dict) or not isinstance(raw.get('members'),list) or not raw.get('site') or not raw.get('server'):raise ValueError
  except (OSError,ValueError):raise ValueError('Cannot back up the private family settings. Check the configured file')
  return data
 def sources(self):
  """What is copied: (name in the backup, folder, which file names). The pages themselves come from the project and are not copied."""
  uploads=getattr(self.store,'uploads',None);web=Path(self.store.webroot);parts=[]
  if uploads:parts.append(('uploads/images',uploads.root/'images',None));parts.append(('uploads/originals',uploads.root/'originals',None))
  if uploads:parts.append(('uploads/music',uploads.root/'music',None))
  parts.append(('site/media',web/'media',None));parts.append(('site/assets',web/'assets',lambda name:name.endswith('.json')))
  return parts
 def check(self,folder):
  """The folder a family typed, checked: it exists on this computer, is not inside the album's own data, and the album can write to it."""
  if not isinstance(folder,str) or not 0<len(folder)<=500 or re.search(r'[\x00-\x1f\x7f]',folder):raise ValueError('Invalid backup folder')
  if not os.path.isabs(os.path.expanduser(folder)):raise ValueError('Give the full path of the backup folder, starting from the disk or the root folder')
  path=Path(os.path.expanduser(folder))
  if path.is_symlink() or (hasattr(path,'is_junction') and path.is_junction()):
   raise ValueError('Use a private backup folder without symbolic links')
  if not path.is_dir():raise ValueError('This folder does not exist on the computer that runs the album. Connect the disk or the network folder first')
  path=path.resolve()
  own=[Path(self.store.db).resolve().parent,Path(self.store.webroot).resolve()]+[p.resolve() for _,p,_ in self.sources()]
  if any(path==p or p in path.parents for p in own):raise ValueError('The backup folder cannot be inside the album’s own folders')
  root=path/BACKUP_FOLDER
  if root.exists() and any(root.iterdir()) and not (root/BACKUP_MARK).is_file():raise ValueError('This folder already holds an “album-backup” folder that this album did not make. Choose another folder')
  try:
   backup_directory(root)
   with tempfile.NamedTemporaryFile(dir=root) as probe:probe.write(b'ok')
  except OSError:raise ValueError('The album cannot write to this folder. Check that the disk is connected and that the album service is allowed to use it')
  return path
 def disk_check(self,path):
  # Compare the selected destination with every data volume, including
  # separately mounted media. Only the settings or copy worker probes disks.
  try:
   device=os.stat(path).st_dev
   if device==os.stat(self.store.db).st_dev:return True,True
   for _,source,_ in self.sources():
    try:
     if device==os.stat(source).st_dev:return False,True
    except FileNotFoundError:continue # no uploads yet
   return False,False
  except OSError:raise ValueError('The backup disk could not be checked. Reconnect it and try again.') from None
 def set_folder(self,folder):
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  try:
   previous=self.folder()
   saved=self._set_folder(folder)
   if previous!=saved:self.write('backup.last',None)
   return saved
  finally:self.lock.release()
 def album_id(self):
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   db.execute("INSERT OR IGNORE INTO settings VALUES('albumId',?,?)",(json.dumps(secrets.token_hex(16)),now()))
   return json.loads(db.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()[0])
 def initialize_generation(self):
  with self.store.lock,opened(self.store.db,timeout=10) as db:
   db.execute('BEGIN IMMEDIATE')
   row=db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
   db.execute("""INSERT OR REPLACE INTO settings SELECT 'recognition.restore',value,updated_at
               FROM settings WHERE key='restore.pending'""")
   pending=db.execute("DELETE FROM settings WHERE key='restore.pending'").rowcount
   prior=json.loads(row[0]) if row else 0
   if type(prior) is not int or not 0<=prior<2**53-1:raise ValueError('Invalid request')
   if pending:
    try:from . import processing
    except ImportError:import processing
    # A backup carries the review evidence, never authority to resume hiding.
    db.execute("""UPDATE training_module SET revision=revision+1 WHERE module IN
                  (SELECT module FROM training_audit WHERE state='passed')""")
    db.execute("UPDATE training_audit SET enabled=0 WHERE enabled=1")
    processing.restored(db)
    db.execute('INSERT OR REPLACE INTO processing_rebuild VALUES(1,?)',(processing.epoch(db),))
   if not row or pending:
    # A sequence from the snapshot alone would repeat on a second restore.
    # UTC microseconds fit exactly in a JSON number on all current clients.
    value=max(prior+1,time.time_ns()//1000)
    db.execute("INSERT OR REPLACE INTO settings VALUES('generation',?,?)",(str(value),now()))
 def check_owner(self,mark):
  try:
   record=json.loads(mark.read_text(encoding='utf-8'))
   owner=self.read('albumId')
   if owner and isinstance(record,dict) and record.get('albumId')==owner and not mark.is_symlink():return
  except (ValueError,OSError):pass
  raise ValueError('This backup cannot be linked to this album. Keep it and choose a new empty folder')
 def _set_folder(self,folder):
  if folder in ('',None):
   self.write('backup.folder',None);self.write('backup.home',None);self.write('backup.shared',None);return ''
  path=self.check(folder);root=path/BACKUP_FOLDER;mark=root/BACKUP_MARK
  home,shared=self.disk_check(root)
  # The mark says "a backup of this album lives here". Every run looks for it (`connected`), so a disk or network
  # folder that is not connected is never taken for an empty backup folder and filled again on the album's own disk.
  if mark.is_file():self.check_owner(mark)
  else:
   with open(mark,'x',encoding='utf-8',opener=backup_opener) as out:
    json.dump({'album':'family photo album backup','albumId':self.album_id(),'at':now(),'files':0,'bytes':0},out)
  # Keep the original database-disk guard separate from the wider warning.
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   for key,value in [('backup.folder',str(path)),('backup.home',home),('backup.shared',shared)]:
    db.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',(key,json.dumps(value),now()))
  return str(path)
 def shared_disk(self):
  home=self.read('backup.home')
  if home is not False:return True if home is True else None
  # Older versions only checked the database. Repeat the test on the next run.
  return self.read('backup.shared')
 def connected(self):
  """The backup's own folder, when the backup that was started there can be reached. Saving the folder made its mark;
  a run never makes one. A folder that was on another disk when it was saved and is on the album's disk now is the
  empty place a disconnected disk or network folder leaves behind."""
  folder=self.folder()
  if not folder:raise ValueError('No backup folder is set')
  base=Path(folder)
  if base.is_symlink() or (hasattr(base,'is_junction') and base.is_junction()):
   raise ValueError('Use a private backup folder without symbolic links')
  root=base/BACKUP_FOLDER
  disconnected='The backup folder is not connected. Connect the disk or the network folder. To start a new backup in this folder, save the folder again on the admin page'
  if root.is_symlink() or root.is_junction():raise ValueError('Use a private backup folder without symbolic links')
  if not (root/BACKUP_MARK).is_file():raise ValueError(disconnected)
  home,shared=self.disk_check(root)
  if home and self.read('backup.home') is not True:raise ValueError(disconnected)
  if shared!=self.read('backup.shared'):self.write('backup.shared',shared)
  self.check_owner(root/BACKUP_MARK)
  return root
 def advance(self):
  if self.activity:self.activity=(self.activity[0],time.monotonic())
 def stalled(self):
  current=self.activity
  return bool(current and time.monotonic()-current[1]>=BACKUP_SILENCE)
 def media_digests(self,root,plan,preserved_map=None):
  # Use only the selected snapshot. New files can arrive while these are read.
  entries=[]
  for source,dest,_,_,have,_ in plan:
   prefix=dest.relative_to(root).as_posix()
   if prefix=='site/assets':continue
   source=source.resolve()
   for f in have:
    if self.stop.is_set():raise ValueError('The backup was stopped')
    original=source/f;copy=dest/f
    if any(not p.is_file() or p.resolve()!=p for p in (original,copy)):
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    expected=file_sha256(original,self.advance)
    if file_sha256(copy,self.advance)!=expected:
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    entries.append(media_entry(prefix+'/'+f,expected))
   for f in (preserved_map or {}).get(dest,()):
    if self.stop.is_set():raise ValueError('The backup was stopped')
    copy=dest/f
    if not copy.is_file() or copy.resolve()!=copy:
     raise ValueError('Photo files in the backup differ from the album. Check both drives and try again')
    entries.append(media_entry(prefix+'/'+f,file_sha256(copy,self.advance)))
  return media_list(entries)
 def drill_status(self,proof):
  # Read only a small local file beside the database, never on a backup share.
  # For managed layouts with a web-accessible database choose a private folder.
  try:
   directory=Path(os.environ.get('OURDAYS_DRILL_DIR') or Path(self.store.db).parent)
   if not directory.is_absolute() or directory.resolve().is_relative_to(Path(self.store.webroot).resolve()):return None
   report=directory/'.ourdays-drill.json'
   if report.is_symlink() or not report.is_file():return None
   with report.open('rb') as source:data=source.read(2049)
   if len(data)>2048:return None
   row=json.loads(data)
   allowed={'totalPhotos','totalEvents','stacks','answers','administrators','birthdays','visible photos','hidden photos'}
   if isinstance(row,dict) and row.get('mediaRequested') is True:row.pop('mediaRequested')
   if not isinstance(row,dict) or set(row)!={'at','proof','state','checks'}:return None
   if row['state'] not in ('passed','failed','unverified','incomplete'):return None
   checks=row['checks']
   if not isinstance(checks,list) or len(checks)>len(allowed) or any(c not in allowed for c in checks):return None
   if checks and (row['state']!='failed' or len(set(checks))!=len(checks)):return None
   at=datetime.datetime.fromisoformat(row['at'])
   if not at.tzinfo or not re.fullmatch('[a-f0-9]{64}',row['proof']):return None
   current=row['proof']==proof
   return {'at':at.isoformat(),'state':row['state'],'checks':checks,'current':current}
  except (OSError,ValueError,TypeError,KeyError,RuntimeError):return None
 def status(self):
  # Never stat the destination from a status request. A stalled network
  # mount can block that call just as long as it blocks the copy.
  folder=self.folder();current=self.activity;last=self.read('backup.last')
  proof=last.pop('drillProof',None) if last else None
  note=getattr(self.store,'recognition_block',None) or getattr(self.store,'recognition_note',None)
  return {**({'recovery':note} if note else {}),'folder':folder,'drill':self.drill_status(proof if last and last.get('ok') else None) if folder else None,
          'running':self.lock.locked(),'startedAt':current[0] if current else None,'stalled':self.stalled(),
          'progress':self.progress,'last':last,'sameDisk':self.shared_disk() if folder else False,'everyHours':BACKUP_EVERY//3600}
 # --- one run ------------------------------------------------------------------------------------------------
 def check_sources(self,root):
  # A disconnected mount can leave an empty directory or no directory at all.
  # Allow an unused folder on a new album. Never infer a purge from a lost drive.
  sources=self.sources()
  for name in ('uploads/images','uploads/originals','uploads/music','site/media','site/assets'):
   source=next((path for key,path,_ in sources if key==name),None)
   if (root/name).is_dir() and (source is None or not source.is_dir()):
    if any(tree(root/name,advance=self.advance)):raise ValueError(MISSING_SOURCE)
  return sources
 def copy_database(self,target):
  # SQLite locks belong on the same local disk as the active database. A network drive gets bytes only.
  parent=Path(self.store.db).resolve().parent
  if shutil.disk_usage(parent).free<Path(self.store.db).stat().st_size+50*1024*1024:
   raise ValueError('Free space on the album computer is too low to make a local database copy')
  with tempfile.TemporaryDirectory(dir=parent,prefix='.backup-') as local:
   snapshot=Path(local)/'snapshot.sqlite3';snapshot.touch(mode=0o600,exist_ok=False)
   def copied(status,remaining,total):
    if status in (sqlite3.SQLITE_OK,sqlite3.SQLITE_DONE):self.advance()
   with opened(self.store.db,timeout=30) as src,opened(snapshot) as dst:src.backup(dst,pages=512,progress=copied)
   required={'uploads/music':set(),'uploads/images':set(),'uploads/originals':set(),'site/media':set()};deleted=set();pending=0
   self._retained_tombstones={'uploads/images':set(),'uploads/originals':set()}
   with opened(snapshot) as copy:
    copy.execute('PRAGMA journal_mode=DELETE')
    owner=json.loads(copy.execute("SELECT value FROM settings WHERE key='albumId'").fetchone()[0])
    if not owner or owner!=self.read('albumId'):raise ValueError('This backup cannot be linked to this album. Keep it and choose a new empty folder')
    # Only the copy is marked. Its first startup after recovery consumes
    # the marker atomically, even when restoring the same old backup again.
    copy.execute("INSERT OR REPLACE INTO settings VALUES('restore.pending','true',?)",(now(),))
    self._music_removed=set()
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_track'").fetchone():
     required['uploads/music']={ident+'.'+ext for ident,ext in copy.execute('SELECT id,format FROM music_track')}
     if required['uploads/music'] and not getattr(self.store,'uploads',None):raise ValueError(MISSING_SOURCE)
    if copy.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='music_removed'").fetchone():
     self._music_removed={row[0] for row in copy.execute('SELECT file FROM music_removed')}
    legacy=0
    if hasattr(self.store,'uploads'):
     legacy=missing_originals(copy)
     # Raw staging never travels. Remove these receipts from the local snapshot
     # only, so the very same sender key can be received after recovery.
     unfinished=PENDING_UPLOADS
     copy.execute('DELETE FROM upload_hints WHERE file IN (SELECT id FROM upload_files WHERE '+unfinished+')')
     pending=copy.execute('DELETE FROM upload_files WHERE '+unfinished).rowcount
     uploads_obj=getattr(self.store,'uploads',None)
     img_root=(uploads_obj.root/'images') if uploads_obj else None
     orig_root=(uploads_obj.root/'originals') if uploads_obj else None
     for ident,state,ext,held in copy.execute("SELECT id,status,json_extract(payload,'$.original'),json_extract(payload,'$.held') FROM upload_files"):
      if state=='deleted':deleted.add(ident)
      elif state=='removed':
       imgs=[ident+'-'+size+'.jpg' for size in ('full','preview','thumb')]
       has_imgs=[bool(img_root and (img_root/f).is_file()) for f in imgs]
       has_orig=bool(ext and orig_root and (orig_root/f'{ident}.{ext}').is_file())
       if held is not None or not uploads_obj or any(has_imgs) or has_orig:
        if ext:required['uploads/originals'].add(ident+'.'+ext)
        required['uploads/images'].update(imgs)
       else:
        if ext:self._retained_tombstones['uploads/originals'].add(ident+'.'+ext)
        self._retained_tombstones['uploads/images'].update(imgs)
      elif state in ('published','ready','similar','document','dismissed') or (ext and state not in ('duplicate','error')):
       if ext:required['uploads/originals'].add(ident+'.'+ext)
       required['uploads/images'].update(ident+'-'+size+'.jpg' for size in ('full','preview','thumb'))
    if copy.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
     raise ValueError('The copy of the database did not pass its check; the backup was stopped')
    try:
     recovery=recovery_record(self.store.webroot,copy,hasattr(self.store,'uploads'),required['site/media'])
    except (KeyError,TypeError,json.JSONDecodeError):raise ValueError(BAD_CATALOG) from None
    try:from . import processing_backup
    except ImportError:import processing_backup
    recovery['processing']=processing_backup.proof(copy)
   digest=file_sha256(snapshot,self.advance)
   part=target.with_name(target.name+'.part')
   recovery.update(albumId=owner,pendingUploads=pending,missingOriginals=legacy)
   try:
    with snapshot.open('rb') as source,open(part,'xb',opener=backup_opener) as out:
     for block in iter(lambda:source.read(1024*1024),b''):
      out.write(block);self.advance()
     out.flush();os.fsync(out.fileno())
    if file_sha256(part,self.advance)!=digest:raise ValueError('The saved database differs from its local copy. Check the backup drive and try again')
   except Exception:
    part.unlink(missing_ok=True)
    raise
   return digest,recovery,required,deleted
 def run(self,removals=False):
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  return self._run(removals)
 def _run(self,removals):
  self.activity=(now(),time.monotonic())
  try:return self._locked_run(removals)
  finally:self.activity=None;self.progress=None;self.lock.release()
 def _locked_run(self,removals):
  """Stage the snapshot before replacing files. Approval covers pending removals only.
  Missing sources and required files always block the run."""
  last=self.read('backup.last') or {}
  previous=last.get('at') if last.get('ok') else last.get('lastSuccess')
  started=time.time();result={'at':self.activity[0],'ok':False,'files':0,'bytes':0,'copied':0,'removed':0,'heldRemovals':0,'databases':0,'error':''}
  staged=[];part=None;preserved_map={}
  self._retained_tombstones={'uploads/images':set(),'uploads/originals':set()}
  with self.defer_lock:self.copying_files=True
  try:
   root=self.connected();config=self.private_config()
   sources=self.check_sources(root)
   if config is None:raise ValueError('Cannot back up the private family settings. Check the configured file')
   # First take a local snapshot, without locking the live album during the media copy.
   # The photos are listed after it, so every photo the copied database knows is in the listing.
   self.advance();self.progress={'step':'database','done':0,'of':1};backup_directory(root/'database')
   if shutil.disk_usage(root).free<Path(self.store.db).stat().st_size+50*1024*1024:raise ValueError('Not enough free space in the backup folder for the album database')
   target=root/'database'/('edits-'+datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
   digest,recovery,required,deleted=self.copy_database(target)
   part=target.with_name(target.name+'.part')
   result['pendingUploads']=recovery['pendingUploads']
   result['missingOriginals']=recovery['missingOriginals']
   copies=sorted([*(root/'database').glob('edits-*.sqlite3'),target])
   result['databases']=min(len(copies),BACKUP_DATABASES)
   self.advance();self.progress={'step':'compare','done':0,'of':0}
   missing_count=0
   plan=[]  # (source folder, backup folder, files to copy, files to remove, source listing, files in the backup before)
   for name,source,keep in sources:
    try:have=tree(source,keep,self.advance)
    except OSError:raise ValueError(MISSING_SOURCE) from None
    there=tree(root/name,advance=self.advance)
    if there and not source.is_dir():raise ValueError(MISSING_SOURCE)
    if name in required:
     missing_count+=len(required[name]-have.keys())
     if missing_count:continue
     # Only copy the snapshot's files. Later arrivals and half-built previews
     # belong to a future snapshot, never this one.
     if name.startswith('uploads/'):have={f:have[f] for f in required[name]}
    todo=[f for f,info in have.items() if not same_file(f,info,there.get(f))]
    if name=='site/assets':
     # Repair equal-size stale files even when filesystem timestamps are coarse.
     for url,expected in archive_digests(recovery['archive']).items():
      rel=url.removeprefix('/assets/')
      if rel not in have:raise ValueError(BAD_CATALOG)
      if rel in there and rel not in todo and file_sha256(catalog_file(root/'site',url))!=expected:todo.append(rel)
    preserved={f:there[f] for f in getattr(self,'_retained_tombstones',{}).get(name,()) if f in there}
    if preserved:preserved_map[root/name]=preserved
    extra=[f for f in there if f not in have and f not in preserved]
    unexplained=[f for f in extra if not name.startswith('uploads/') or f[:32] not in deleted]
    if name=='uploads/music':unexplained=[f for f in extra if f not in self._music_removed]
    if unexplained and not have:raise ValueError(MISSING_SOURCE)
    if unexplained and not removals:
     result['heldRemovals']+=len(unexplained)
     raise ValueError('An album file is missing. Check the source before backing up again')
    if extra and len(extra)>max(20,len(there)//20) and not removals:
     result['heldRemovals']+=len(extra)
     raise ValueError('Check pending removals before completing the backup')
    plan.append((source,root/name,todo,extra,have,len(there)))
   if missing_count:
    raise ValueError(f'Missing source files · {missing_count}. Restore them from a backup or delete the affected photos on the admin page')
   need=sum(have[f][0] for _,_,todo,_,have,_ in plan for f in todo);free=shutil.disk_usage(root).free
   if free<need+50*1024*1024:raise ValueError(f'Not enough free space in the backup folder: {need/1e9:.1f} GB needed, {free/1e9:.1f} GB free')
   total=sum(len(todo) for _,_,todo,_,_,_ in plan);done=0
   prepared=set()
   for source,dest,todo,extra,have,there in plan:
    for f in todo:
     if self.stop.is_set():raise ValueError('The backup was stopped')
     out=dest/f
     if out.parent not in prepared:
      # mkdir(parents=True) gives intermediate folders the default permissions.
      folder=root
      for piece in out.parent.relative_to(root).parts:
       folder=folder/piece
       if folder not in prepared:backup_directory(folder);prepared.add(folder)
     try:
      # Keep the source time for incremental comparison, never its access mode.
      info=(source/f).stat()
      with (source/f).open('rb') as src,tempfile.NamedTemporaryFile(dir=out.parent,suffix='.part',delete=False) as dst:
       tmp=Path(dst.name);staged.append((tmp,out))
       shutil.copyfileobj(src,dst,1024*1024)
      os.utime(tmp,ns=(info.st_atime_ns,info.st_mtime_ns))
     except FileNotFoundError:raise ValueError(MISSING_SOURCE) from None
     done+=1;result['copied']+=1;self.advance();self.progress={'step':'photos','done':done,'of':total}
   # Validate every source before installing any new file or removing any old one.
   # Ignore arrivals after the snapshot. A disappeared source aborts even a confirmed prune.
   for (name,source,keep),(_,dest,todo,extra,have,there) in zip(sources,plan):
    try:current=tree(source,keep,self.advance)
    except OSError:raise ValueError(MISSING_SOURCE) from None
    if (there and not source.is_dir()) or any(current.get(f)!=info for f,info in have.items()):
     raise ValueError(MISSING_SOURCE)
   if self.stop.is_set():raise ValueError('The backup was stopped')
   self.check_owner(root/BACKUP_MARK)
   check_archive_copy(self.store.webroot,root,recovery['archive'],{out:tmp for tmp,out in staged if out.suffix=='.json'})
   for tmp,out in staged:os.replace(tmp,out)
   staged.clear()
   for source,dest,todo,extra,have,there in plan:
    for f in extra:(dest/f).unlink(missing_ok=True);self.advance()
    result['removed']+=len(extra)
   self.advance();self.progress={'step':'check','done':0,'of':0}
   for _,dest,_,_,have,_ in plan:
    expected_dest={**have,**preserved_map.get(dest,{})}
    now_there=tree(dest,advance=self.advance)
    missing=[f for f in expected_dest if not same_file(f,expected_dest[f],now_there.get(f))]
    if now_there.keys()-expected_dest.keys():raise ValueError('Check pending removals before completing the backup')
    if missing:raise ValueError(f'After copying, {len(missing)} files in the backup differ from the album; the backup is not complete')
    result['files']+=len(expected_dest);result['bytes']+=sum(size for size,_ in expected_dest.values())
   if os.environ.get('OURDAYS_BACKUP_MEDIA_DIGESTS')=='1':
    if result['heldRemovals']:raise ValueError('Review pending removals before checking every photo')
    recovery['mediaSHA256']=self.media_digests(root,plan,preserved_map)
   backup_write(root/'README.txt',BACKUP_README.encode('utf-8'))
   record={'album':'family photo album backup','at':result['at'],'files':result['files'],'bytes':result['bytes'],'database':target.name,'databaseSHA256':digest}
   if config is not None:
    private=root/'private';backup_directory(private)
    backup_write(private/'family.json',config)
    record['familySHA256']=hashlib.sha256(config).hexdigest()
   self.check_owner(root/BACKUP_MARK)
   os.replace(part,target);part=None
   record.update(recovery)
   evidence=json.dumps(record).encode('utf-8')
   backup_write(root/BACKUP_MARK,evidence)
   for old in copies[:-BACKUP_DATABASES]:
    if old!=target:old.unlink()
   result['ok']=True
  except ValueError as e:result['error']=str(e)
  except sqlite3.Error:result['error']='The local database copy failed. Check free space and retry when the album is idle'
  except OSError:result['error']='The backup folder could not be read or written. Check that the disk or the network folder is connected'
  except Exception:result['error']='Backup stopped unexpectedly. Check the album computer and try again'
  finally:
   uploads=getattr(self.store,'uploads',None)
   with self.defer_lock:
    self.copying_files=False
    deferred=list(self.deferred_unlinks);self.deferred_unlinks.clear()
    music=list(self.deferred_music);self.deferred_music.clear()
   for path in music:
    with contextlib.suppress(OSError):path.unlink(missing_ok=True)
   if deferred and uploads and hasattr(uploads,'unlink_deleted_files'):
    uploads.unlink_deleted_files(deferred)
   if part is not None:
    with contextlib.suppress(OSError):part.unlink(missing_ok=True)
   for tmp,_ in staged:
    with contextlib.suppress(OSError):tmp.unlink(missing_ok=True)
  result['seconds']=round(time.time()-started)
  result['lastSuccess']=result['at'] if result['ok'] else previous
  # Persist the proof with its result in one write. Never include it in a response.
  stored={**result,'drillProof':hashlib.sha256(evidence).hexdigest()} if result['ok'] else result
  self.write('backup.last',stored);return result
 # --- in the background ----------------------------------------------------------------------------------------
 def begin(self,removals=False):
  """Start a run and return at once; the admin page follows it through status()."""
  if not self.folder():raise ValueError('No backup folder is set')
  if not self.lock.acquire(blocking=False):raise ValueError('A backup is already running')
  try:threading.Thread(target=self._run,args=(removals,),daemon=True).start()
  except Exception:self.lock.release();raise
 def due(self,at=None):
  if not self.folder():return False
  last=self.read('backup.last')
  if not last:return True
  age=(at or time.time())-datetime.datetime.fromisoformat(last['at']).timestamp()
  return age>=(BACKUP_EVERY if last.get('ok') else BACKUP_RETRY)
 def watch(self):
  """Run in the album service: a backup a day, without anyone asking."""
  def loop():
   while not self.stop.wait(300):
    try:
     if self.due():self.run()
    except Exception:pass
  self.thread=threading.Thread(target=loop,daemon=True);self.thread.start()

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

def upright_size(path,revision):
 """Read the same upright geometry as the old detector without decoding pixels."""
 from PIL import Image
 def current():
  st=path.stat()
  return f'{st.st_size}-{st.st_mtime_ns}'==revision
 if not current():return None
 with Image.open(path) as image:
  w,h=image.size
  orientation=image.getexif().get(274,1)
  if orientation not in range(1,9):return None
 if not current():return None
 return (h,w) if orientation>=5 else (w,h)

def old_position(index,face,photo,resolve):
 row=index.execute("""SELECT f.photo,x,y,w,h,stamp FROM face f
  JOIN image USING(photo) WHERE f.id=?""",(face,)).fetchone() if index is not None else None
 if not row:return None,'no_detection'
 detected,x,y,w,h,revision=row
 if detected!=photo:return None,'photo_mismatch'
 if (not all(type(n) in (float,int) for n in (x,y,w,h)) or not 0<w<=1 or not 0<h<=1
     or not 0<=x+w/2<1 or not 0<=y+h/2<1):return None,'no_detection'
 try:shape=upright_size(resolve(photo),revision)
 except (FileNotFoundError,LookupError,PermissionError):return None,'file_missing'
 except (OSError,ValueError,TypeError,SyntaxError):return None,'file_changed'
 if shape is None:return None,'file_changed'
 width,height=shape
 size=max(w*width,h*height)/max(width,height)
 return (x+w/2,y+h/2,size,width,height,revision),None

def save_position(db,index,face,photo,position,reason):
 if reason:
  db.execute('INSERT INTO person_face_link VALUES(?,?,NULL,?)',(face,photo,reason))
  return
 x,y,size,width,height,revision=position
 convention='upright-center-long-v1'
 candidates=[]
 for ident,a,b,s in db.execute("""SELECT id,x,y,size FROM person_face
   WHERE photo=? AND revision=? AND convention=? AND width=? AND height=?""",
   (photo,revision,convention,width,height)):
  # A second detection still in this index can never reuse the first one's link.
  if not .67<=size/s<=1.5 or ((x-a)*width)**2+((y-b)*height)**2>(.25*s*max(width,height))**2:continue
  linked=db.execute('SELECT face FROM person_face_link WHERE saved=?',(ident,)).fetchall()
  if not any(index.execute('SELECT 1 FROM face WHERE id=? AND photo=?',(old,photo)).fetchone() for old, in linked):
   candidates.append(ident)
 ident=candidates[0] if len(candidates)==1 else None
 if ident is not None:
  # Require uniqueness in the reverse direction too, including unanswered faces.
  a,b,s=db.execute('SELECT x,y,size FROM person_face WHERE id=?',(ident,)).fetchone()
  for ox,oy,ow,oh in index.execute('SELECT x,y,w,h FROM face WHERE photo=? AND id!=?',(photo,face)):
   if None in (ox,oy,ow,oh):continue
   other=max(ow*width,oh*height)/max(width,height)
   if .67<=other/s<=1.5 and ((ox+ow/2-a)*width)**2+((oy+oh/2-b)*height)**2<=(.25*s*max(width,height))**2:
    ident=None;break
 if ident is None:
  ident='f'+secrets.token_hex(8)
  db.execute('INSERT INTO person_face VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,photo,*position,convention,now()))
 db.execute('INSERT INTO person_face_link VALUES(?,?,?,NULL) ON CONFLICT(face) DO UPDATE SET saved=excluded.saved,reason=NULL',
            (face,photo,ident))

def migrate_faces(database,webroot,apply=False):
 """Only this command backfills existing answers. Opening a dry run never initializes the service."""
 database=Path(database).resolve()
 webroot=Path(webroot).resolve()
 sidecar=Path(str(database)+'.people.sqlite3')
 if not database.is_file() or sidecar.is_symlink():raise ValueError
 counts=dict(placed=0,no_detection=0,photo_mismatch=0,file_changed=0,file_missing=0,already=0)
 mode='rw' if apply else 'ro'
 with opened(database.as_uri()+'?mode='+mode,uri=True,timeout=10) as db,contextlib.ExitStack() as stack:
  if not apply:db.execute('PRAGMA query_only=ON')
  db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
  if apply:face_tables(db)
  def has(table):
   return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())
  linked={i for i, in db.execute('SELECT face FROM person_face_link')} if has('person_face_link') else set()
  answers=db.execute("""SELECT face,min(photo),max(photo) FROM
   (SELECT face,photo FROM person_choice UNION SELECT face,photo FROM person_exclusion)
   GROUP BY face ORDER BY face""").fetchall()
  index=None
  if sidecar.is_file():
   index=stack.enter_context(opened(sidecar.as_uri()+'?mode=ro',uri=True))
   index.execute('BEGIN')
  sources={}
  if index is not None and any(i not in linked for i,_,_ in answers):
   try:_,events=archive_load(webroot,db,archive_key(webroot,db))
   except FileNotFoundError:events=[]
   if has('upload_folders'):events.extend(json.loads(row) for row, in db.execute('SELECT payload FROM upload_folders'))
   if has('upload_events'):events.extend(json.loads(row) for row, in db.execute('SELECT payload FROM upload_events'))
   sources={p['id']:p['src'] for event in events for p in event['photos']}
  def resolve(photo):
   url=sources[photo]
   match=re.fullmatch('/api/upload-media/([a-f0-9]{32})/full',url)
   if match:
    root=database.parent/'uploads'/'images'
    path=(root/(match[1]+'-full.jpg')).resolve()
   else:
    root=webroot
    path=(webroot/url.lstrip('/')).resolve()
   if not path.is_relative_to(root):raise LookupError
   return path
  for face,photo,last in answers:
   if face in linked:
    counts['already']+=1
    continue
   position,reason=old_position(index,face,photo,resolve) if photo==last else (None,'photo_mismatch')
   counts[reason or 'placed']+=1
   if apply:save_position(db,index,face,photo,position,reason)
 return counts

class UnavailableFace(FileExistsError):
 # Keep a bad detection distinct from a stale revision. Neither can be saved.
 pass

class PeopleReview:
 """Use local similarity links for suggestions. Only an administrator can add a name."""
 def __init__(self,admin):
  self.admin=admin
  self.store=admin.store
  self.original=self.path=Path(str(self.store.db)+'.people.sqlite3')
  self.lock=threading.RLock()
  self.base_key=self.queue_key=None

 def available(self):
  return self.path.is_file() and not self.path.is_symlink()

 def attach(self,db):
  db.execute('PRAGMA foreign_keys=ON')
  db.execute('ATTACH DATABASE ? AS people',(str(self.path),))
  db.execute('PRAGMA people.secure_delete=ON')
  if not db.in_transaction:db.execute('PRAGMA people.synchronous=FULL')

 def erase_many(self,db,photos):
  photos=list(photos)
  if not photos:return
  try:from . import people_live
  except ImportError:import people_live
  if len(photos)>1:
   kept=set(db.execute('SELECT active,previous FROM people_generation').fetchone())
   for path,token in people_live.files(self.store.db):
    if path!=self.path and token not in kept:
     with contextlib.closing(sqlite3.connect(path.absolute().as_uri()+'?mode=rw',uri=True)) as old,old:
      old.execute('PRAGMA trusted_schema=OFF');old.execute('PRAGMA foreign_keys=ON');old.execute('PRAGMA secure_delete=ON')
      if old.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='image'").fetchone():
       old.executemany('DELETE FROM image WHERE photo=?',[(p,) for p in photos[1:]])
  active=self.available()
  if active:self.attach(db)
  people_live.erase(self,db,photos[0])
  if not db.in_transaction:db.execute('BEGIN IMMEDIATE')
  if len(photos)>1:
   rest=[(p,) for p in photos[1:]]
   for _,schema,_ in db.execute('PRAGMA database_list').fetchall():
    if not schema.startswith('prior'):continue
    for table in ('image','readings'):
     if db.execute(f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
      db.executemany(f'DELETE FROM {schema}.{table} WHERE photo=?',rest)
  rows=[(p,) for p in photos]
  if active:db.executemany('DELETE FROM people.image WHERE photo=?',rows)
  try:from . import face_audit
  except ImportError:import face_audit
  for photo in photos:face_audit.purge(db,photo)
  db.executemany('DELETE FROM person_forgotten WHERE photo=?',rows)
  db.executemany('DELETE FROM person_other WHERE photo=?',rows)
  db.executemany('DELETE FROM person_face_link WHERE photo=?',rows)
  db.executemany('DELETE FROM person_face WHERE photo=?',rows)
  db.executemany('DELETE FROM person_check WHERE photo=?',rows)
  db.executemany('DELETE FROM person_choice WHERE photo=?',rows)
  db.executemany('DELETE FROM person_exclusion WHERE photo=?',rows)
  try:from . import recognition_results
  except ImportError:import recognition_results
  recognition_results.forget_undo(db,photos=photos)
  self.base_key=self.queue_key=None

 def erase(self,db,photo):
  self.erase_many(db,[photo])

 def db_stamp(self,db):
  tables=[tuple(db.execute("SELECT member,born FROM person_birthday ORDER BY member")),
          db.execute("SELECT max(id) FROM admin_log WHERE action LIKE 'person-%'").fetchone(),
          db.execute("SELECT token,round FROM person_check_run WHERE id=1").fetchone(),
          db.execute("SELECT count(*),sum(revision),max(updated_at) FROM edits").fetchone(),
          db.execute("SELECT count(*),max(at) FROM admin_purged").fetchone(),
          db.execute("SELECT updated_at FROM settings WHERE key='members'").fetchone()]
  if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_events'").fetchone():
   up_rev=db.execute("SELECT value FROM settings WHERE key='revision.uploads'").fetchone()
   if up_rev:tables.append(up_rev)
   else:
    tables.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_events').fetchone())
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_folders'").fetchone():
     tables.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_folders').fetchone())
  tables.append(db.execute("SELECT max(id) FROM admin_log WHERE action IN ('dates-apply','dates-undo')").fetchone())
  tables.append(db.execute('SELECT revision,ready,active FROM people_generation').fetchone())
  return tuple(tables)

 def version(self):
  with contextlib.closing(self.store.connect()) as db:
   revision=self.db_stamp(db)
   pending=revision[-1] if self.path!=self.original else None
  st=self.path.stat()
  return (self.admin.fingerprint(),st.st_ino,st.st_size,st.st_mtime_ns,pending,
          json.dumps(self.store.site_settings()['members'],sort_keys=True),revision[0]),revision

 def refresh(self,key):
  if self.base_key==key:return
  settings=self.store.site_settings()
  self.members={m['id']:m for m in settings['members'] if m.get('kind')!='pet'}
  self.pets={m['id']:m for m in settings['members'] if m.get('kind')=='pet'}
  source=settings['site']['sourceLanguage']
  aliases={person_key(a):m['id'] for m in self.members.values() for a in m['aliases']+[m['name'][source]]}
  visible={k:(e,p) for k,(e,p,hidden) in self.admin.album_index().items() if not hidden}
  # Only the authenticated People view may see these private imports.
  if self.path!=self.original:
   try:from . import people_input
   except ImportError:import people_input
   visible.update(people_input.awaiting(self.admin))
  self.visible=visible
  birthdays=dict(key[-1])
  self.ineligible={k:before_birth(p,birthdays) for k,(_,p) in visible.items()}
  self.tagged={}
  sole={}
  for k,(e,p) in visible.items():
   tags={person_key(a) for a in p.get('people',[])+p.get('selections',[]) if a}
   owners={aliases.get(a) for a in tags}
   if len(owners)==1 and None not in owners and owners.isdisjoint(self.ineligible[k]):sole[k]=next(iter(owners))
   self.tagged[k]=owners-{None}
  with opened(self.path) as db:
   self.second=self.path!=self.original
   reader='review-interface-2' if self.second else 'sface-2021dec-yunet-2023mar-v1'
   row=db.execute('SELECT generation FROM meta WHERE version=?',(reader,)).fetchone()
   if not row or not row[0]:raise ValueError('Invalid request')
   self.generation=row[0]
   # A zero-face image was scanned too. Count missing visible imports only.
   indexed={p for p, in db.execute('SELECT photo FROM image')}
   self.waiting_index=sum(p.startswith('upload-') and p not in indexed for p in visible)
   self.frames={i:(p,c) for i,p,c in db.execute('SELECT id,photo,cluster FROM face') if p in visible}
   self.anchors={i:sole[p] for i,p in db.execute('SELECT id,photo FROM face JOIN image USING(photo) WHERE strong=1 AND detections=1') if p in sole}
   self.named_boxes={i for i,p in db.execute('SELECT id,photo FROM face JOIN image USING(photo) WHERE detections=1') if p in sole}
   if self.second:
    self.named_boxes.update(i for i, in db.execute('SELECT id FROM face WHERE example IS NOT NULL'))
   self.hints={}
   for query,refs,score,gap in db.execute('SELECT query,group_concat(ref),score,gap FROM hint GROUP BY query HAVING count(*)=3'):
    if query in self.frames:
     refs=tuple(map(int,refs.split(',')))
     if all(k in self.anchors for k in refs):
      self.hints[query]=(refs,score,gap)
  self.context={}
  for i,(pid,_) in self.frames.items():
   event,photo=visible[pid]
   year=str(photo.get('date') or event.get('start') or '')[:4]
   self.context[i]=(event['id'],int(year)//5 if year.isascii() and year.isdigit() else 0)
  self.base_key=key
  self.queue_key=None

 # The full inbox is an archive of possibilities. Guided review gets its
 # own bounded budget. No model prediction becomes a training label.
 ROUND_SIZE=10
 NORMAL_ROUNDS=3
 MAX_ROUNDS=5

 def guide(self,steps,quality,touched,focus=''):
  from collections import Counter,defaultdict
  current=steps[-1][1] if steps else 1
  answers=[row for row in steps if row[2]!='advance']
  this=[row for row in answers if row[1]==current]
  asked=Counter(row[3] for row in answers)
  in_round=Counter(row[3] for row in this)
  # Count useful outcomes from decisions still in force. Undo, re-opening
  # and hiding a photo must also remove that example from the gallery.
  by_member=Counter()
  events=defaultdict(set)
  eras=defaultdict(set)
  round_batches={row[0] for row in this}
  new_names=0
  fresh=set()
  for i,(act,m,batch,*_) in self.choices.items():
   if act!='confirm' or m in self.ineligible[self.frames[i][0]]:continue
   by_member[m]+=1
   event,era=self.context[i]
   eras[m].add(era)
   if batch in round_batches:
    new_names+=int(m not in self.tagged[self.frames[i][0]])
    fresh.add((m,event))
   else:events[m].add(event)
  new_events=sum(e not in events[m] for m,e in fresh)
  for m,e in fresh:events[m].add(e)
  # Prefer a reliable first example. Then look for missing tags and
  # distinct years. Rotate across people even if the last answer was No.
  seeded={m for m in self.members if by_member[m]>=24 and len(events[m])>=6}
  targets=set(self.members)-seeded
  # Limit short setup across both entry points. Switching to one person
  # must not start another five rounds after five family rounds for them.
  if self.second:
   targets.update(m for _,m,ids,_ in self.cards['next'] if m in self.members and any(quality.get(i,0)<.70 for i in ids))
  prior=self.family_rounds.get(focus,0) if focus else 0
  limit=max(0,self.MAX_ROUNDS-prior)
  if focus:targets={focus} if current<=limit else set()
  else:
   targets={m for m in targets if in_round[m] or
            self.family_rounds.get(m,0)+self.focus_rounds.get(m,0)<self.MAX_ROUNDS}
  targets-=self.verifying
  best={}
  unknown=None
  candidates=set()
  for row in self.cards['next']:
   _,m,ids,learned=row
   cluster=self.frames[ids[0]][1]
   if cluster in touched or self.refreshing:
    # Other faces explicitly leaves unselected boxes for this person's
    # follow-up. Those links come from the decision, not a stale prediction.
    if not focus or m!=focus:continue
    ids=tuple(i for i in ids if self.follow.get(i)==focus)
    if not ids:continue
   if not m:
    # A recurring unnamed face is useful when a library lacks a person.
    occasions={self.context[i][0] for i in ids}
    if len(ids)>=2 and (unknown is None or len(occasions)>unknown[0]):unknown=(len(occasions),row)
    continue
   if m not in targets:continue
   # Stop asking about routine matches once the gallery is diverse.
   # The audit is independent. A confident suggestion is never a label.
   eligible=[i for i in ids if quality.get(i,0)>=.40 and
             (m not in seeded and m not in self.automatic or quality[i]<.70)]
   if not eligible:continue
   seed=len(events[m])<3
   missing=[i for i in eligible if m not in self.tagged[self.frames[i][0]]]
   novel=[i for i in eligible if self.context[i][0] not in events[m]]
   # Once seeded, repeated photo tags only merit a question in a
   # previously uncovered era. No automatic names, even on a strong match.
   if seed:
    chosen=novel or eligible
    why='seed'
   elif missing:
    chosen=missing
    why='missing'
   else:
    chosen=[i for i in novel if self.context[i][1] not in eras[m]]
    why='era'
   if not chosen:continue
   candidates.add(cluster)
   distinct=len({self.context[i][0] for i in chosen}-events[m])
   years=len({self.context[i][1] for i in chosen}-eras[m])
   tagged=sum(m in self.tagged[self.frames[i][0]] for i in chosen)
   confidence=sum(quality[i] for i in chosen)/len(chosen)
   score=(int(bool(distinct)),int(bool(years)),int(tagged>0 if seed else bool(missing)),
          int(len(chosen)>1),confidence+.025*min(distinct,4)+.01*min(len(chosen),6),-cluster)
   if m not in best or score>best[m][0]:
    best[m]=(score,(row[0],m,tuple(chosen),learned),why)
  picked=None
  why=''
  if best:
   m=min(best,key=lambda m:(in_round[m],asked[m],len(events[m]),by_member[m],m))
   _,picked,why=best[m]
  elif not focus and targets and unknown and in_round['']<2:
   picked,why=unknown[1],'unknown'
   candidates.add(self.frames[picked[2][0]][1])
  used=len(this)
  full=used>=self.ROUND_SIZE
  # A round without any new photo labels or event coverage has stalled.
  # Always pause at the normal stopping point and require an explicit
  # request for each extra round. The full queue remains available.
  useful=bool(new_names or new_events)
  more=bool(full and picked and current<limit and
            (current==1 or useful) and
            (current+prior<self.NORMAL_ROUNDS or new_names or new_events>=3))
  remaining=min(self.ROUND_SIZE-used,len(candidates)) if picked and not full else 0
  ready=not remaining and (not more or current+prior>=self.NORMAL_ROUNDS)
  if self.refreshing and not remaining:
   ready=more=False
  info={'number':current,'prior':prior,'normal':self.NORMAL_ROUNDS,'max':self.MAX_ROUNDS,
               'size':self.ROUND_SIZE,'used':used,'remaining':remaining,
               'ready':ready,'more':more,'newNames':new_names,'events':new_events,
               'why':why if remaining else ''}
  return info,[picked] if remaining else []


 def queue(self):
  base,revision=self.version()
  self.refresh(base)
  if self.queue_key==(base,revision):return
  # The index has no names. Re-evaluate the evidence against current labels,
  # excluding hidden, removed, rejected and superseded examples.
  with contextlib.closing(self.store.connect()) as db:
   self.attach(db)
   choices={i:(action,m,batch,actor,prior) for i,action,m,batch,actor,prior in db.execute(
    'SELECT face,action,member,batch,actor,prior FROM person_choice ORDER BY rowid') if i in self.frames}
   excluded={(i,m) for i,p,m in db.execute('SELECT face,photo,member FROM person_exclusion')
             if i in self.frames and self.frames[i][0]==p and (m in self.members or m in self.pets)}
   steps=db.execute('SELECT batch,round,action,target FROM person_round_step ORDER BY batch').fetchall()
   self.family_rounds=dict(db.execute("SELECT target,count(distinct round) FROM person_round_step WHERE action!='advance' AND target!='' GROUP BY target"))
   self.focus_rounds=dict(db.execute("SELECT target,count(distinct round) FROM person_focus_step WHERE action!='advance' GROUP BY target"))
   # Manual names apply immediately. Do not use answers to random checks
   # as training examples while the verification draw is still open.
   held={i for i, in db.execute("""SELECT face FROM person_check
    WHERE verify=1 AND batch IS NOT NULL AND EXISTS(SELECT 1 FROM person_check WHERE batch IS NULL)
    AND EXISTS(SELECT 1 FROM person_check_run WHERE generation=?)""",(self.generation,))}
   held_groups={i:(a,m) for i,a,m in db.execute('SELECT face,action,member FROM person_other')}
   reserved={i for i, in db.execute('SELECT face FROM person_system UNION SELECT face FROM person_rejected UNION SELECT face FROM person_forgotten')}
   proposals={}
   current=self.second and db.execute('SELECT ready=revision AND active=? FROM people_generation',(self.generation,)).fetchone()==(1,)
   self.refreshing=self.second and not current
   self.automatic=set()
   self.verifying=set()
   if current:
    proposals={i:(m,s) for i,m,s in db.execute('SELECT face,member,strength FROM people.proposal')}
    rules={m:summary.get('auditKey') for m,summary in json.loads(db.execute('SELECT data FROM people.summary').fetchone()[0]).items()}
    for m,rule,status,on in db.execute("SELECT member,rule,state,enabled FROM person_audit WHERE state IN ('passed','running')"):
     if rules.get(m)!=rule:continue
     if status=='running':self.verifying.add(m)
     elif on==1:self.automatic.add(m)
    # Keep blind verification candidates out of the training queues.
    reserved.update(i for i,m,r in db.execute('''SELECT face,member,rule FROM person_sample
      JOIN person_audit USING(member,rule) WHERE state='running' ''') if rules.get(m)==r)
   votes={}
   pet_votes={}
   for ref,(action,m,_,_,_) in choices.items():
    if action=='pet' and m in self.pets and (not self.second or current):
     # Only an explicit, still-visible pet decision may supply a pet hint.
     # The original reader has anonymous links. New ones are computed
     # separately for pets when the local review index is refreshed.
     for target,score in db.execute('SELECT query,score FROM people.edge WHERE ref=? AND score>=.55',(ref,)):
      if target in self.frames and self.frames[ref][0]!=self.frames[target][0]:
       scores=pet_votes.setdefault(target,{})
       scores[m]=max(scores.get(m,0),score)
     continue
    if self.second or ref in held or action not in ('confirm','dismiss') or m in self.ineligible[self.frames[ref][0]]:continue
    for target,score in db.execute('SELECT query,score FROM people.edge WHERE ref=? AND score>=.5',(ref,)):
     if target not in self.frames:continue
     # Re-score the local links from explicit examples on every decision.
     # A burst counts as one occasion, irrespective of how many frames it has.
     event=self.context[ref][0]
     support=votes.setdefault(target,{}).setdefault(m,{})
     support[event]=max(support.get(event,0),score)
  confirmed={}
  for face,(act,m,*_) in choices.items():
   if act in ('confirm','pet'):confirmed.setdefault(self.frames[face][0],set()).add(m)
  touched={self.frames[i][1] for i in choices}
  groups={}
  counts={'next':0,'later':0,'done':0}
  quality={}
  for i,(photo,cluster) in self.frames.items():
   selected=choices.get(i)
   if selected and selected[0] in ('confirm','pet','dismiss'):
    key=('done',selected[1],selected[2])
    groups.setdefault(key,[]).append((i,'saved'))
    continue
   if i in reserved:continue
   deferred,follow=held_groups.get(i,('',''))
   if deferred in ('later','not_relative'):continue
   if deferred=='follow' and follow in self.members:proposals[i]=(follow,'ask')
   suggestion='';reason='unknown';sure=False
   if i in proposals:
    suggestion,strength=proposals[i]
    sure=strength=='sure';reason='library'
    quality[i]=.75 if sure else .55
   if i in self.hints:
    refs,score,gap=self.hints[i]
    # A rejected name cannot serve as library evidence for another face.
    # An explicit confirmation still takes precedence over a library tag.
    names={'' if k in held else choices[k][1] if k in choices and choices[k][0] in ('confirm','pet','dismiss')
           else '' if (k,self.anchors[k]) in excluded else self.anchors[k] for k in refs}
    if len(names)==1 and names=={self.anchors[refs[0]]} and all(self.anchors[k] in names for k in refs):
     suggestion=self.anchors[refs[0]]
     reason='library'
     quality[i]=score if gap>=.05 else 0
     sure=score>=.70 and gap>=.12
   if i in votes:
    ranked=[]
    for candidate,support in votes[i].items():
     top=sorted(support.values(),reverse=True)[:3]
     weights=(.5,.3,.2)[:len(top)]
     ranked.append((candidate,sum(w*s for w,s in zip(weights,top))/sum(weights)))
    ranked.sort(key=lambda x:-x[1])
    winner,best=ranked[0]
    # A nearby confirmed example can supply a missing name immediately.
    # A close conflict or a negative example leaves the choice to the parent.
    previous=suggestion
    suggestion=winner if len(ranked)==1 or best-ranked[1][1]>=.06 else ''
    reason='confirmed' if suggestion else 'unknown'
    quality[i]=best
    sure=sure and previous==suggestion
   # Veto only the rejected name, after ranking. Never promote a runner-up.
   if (i,suggestion) in excluded or suggestion not in self.members or suggestion in confirmed.get(photo,()) or suggestion in self.ineligible[photo]:
    suggestion='';reason='unknown'
   if not selected and sure and suggestion and suggestion in self.tagged[photo]:continue
   if not suggestion and i in pet_votes and i not in votes and i not in proposals and i not in self.hints and i not in self.anchors:
    ranked=sorted(pet_votes[i].items(),key=lambda x:-x[1])
    pet,score=ranked[0]
    if (score>=.65 and (len(ranked)==1 or score-ranked[1][1]>=.10)
        and (i,pet) not in excluded and pet not in confirmed.get(photo,())):
     suggestion=pet;reason='confirmed'
   view='later' if selected and selected[0]=='later' else 'next'
   # Manual follow-ups from Other faces remain valid while the reader
   # rebuilds its index. Keep only those in the active queue, after the
   # normal eligibility checks, and leave Later and Reviewed untouched.
   if self.refreshing and view=='next' and (deferred!='follow' or not suggestion or suggestion!=follow):continue
   groups.setdefault((view,suggestion,cluster),[]).append((i,reason))
  cards={v:[] for v in counts}
  recurring=[]
  directory=[]
  limit=self.ROUND_SIZE if self.second else 12
  for (view,member,cluster),items in groups.items():
   # The directory has one entry per actionable group, before short rounds
   # slice it into cards. Never mix postponed faces with pending ones.
   if view in ('next','later'):
    distinct={}
    for i,reason in items:
     if view=='next' and not member and i in self.named_boxes and cluster not in touched:continue
     distinct.setdefault(self.frames[i][0],(i,reason))
    if distinct:
     sample=tuple(i for i,_ in distinct.values())[:limit]
     events=len({self.context[i][0] for i,_ in distinct.values()})
     priority=(len(distinct),events,-sample[0],view=='later')
     directory.append((priority,member,sample,any(r=='confirmed' for _,r in distinct.values())))
   # Discovery counts distinct pictures BEFORE review cards are split or
   # singletons are dropped from the quick-review queue. Keep one box per
   # picture and never offer already reviewed clusters as a new relative.
   if view=='next' and not member and not self.refreshing and cluster not in touched:
    pictures={}
    for i,_ in items:
     if i not in self.named_boxes:
      pictures.setdefault(self.frames[i][0],i)
    if pictures:
     examples=tuple(pictures.values())[:limit]
     events=len({self.context[i][0] for i in pictures.values()})
     recurring.append(((len(pictures),events,-examples[0]),'',examples,False))
   # No stream of isolated strangers. Multi-image groups and postponed
   # questions remain reviewable even when there is no proposed name.
   if view=='next' and not member and len(items)<2 and cluster not in touched:continue
   ids=tuple(i for i,_ in items)
   learned=any(r=='confirmed' for _,r in items)
   priority=(cluster,) if view=='done' else (int(bool(member)),int(len(ids)>1),int(learned),len(ids),cluster)
   for start in range(0,len(ids),limit):
    cards[view].append((priority,member,ids[start:start+limit],learned))
    counts[view]+=1
  for rows in cards.values():rows.sort(reverse=True)
  self.cards=cards
  self.by_member={}
  for _,member,_,_ in cards['next']:
   self.by_member[member]=self.by_member.get(member,0)+1
  self.counts=counts
  self.excluded=excluded
  self.choices=choices
  self.confirmed=confirmed
  self.quality=quality
  self.touched=touched
  self.follow={i:m for i,(act,m) in held_groups.items() if act=='follow' and i not in choices}
  self.guided,self.cards['guided']=self.guide(steps,quality,touched)
  self.cards['discover']=sorted(recurring,reverse=True)
  self.directory=sorted(directory,reverse=True)
  self.directory_counts={'@named':0,'@unknown':0,'@later':0}
  for priority,member,_,_ in directory:
   self.directory_counts['@later' if priority[3] else '@named' if member else '@unknown']+=1
  # Both queues refresh on plan changes. A background link migration does
  # not change the legacy card already on screen, which has no plan proposals.
  visible_revision=revision if self.second else revision[:-1]
  self.token=hashlib.sha256(repr((base,visible_revision,self.generation)).encode()).hexdigest()[:32]
  self.queue_key=(base,revision)

 def check_state(self):
  """A fixed, blinded sample. Changes elsewhere never earn verification credit."""
  with contextlib.closing(self.store.connect()) as db:
   run=db.execute('SELECT generation,round FROM person_check_run WHERE id=1').fetchone()
   if not run or run[0]!=self.generation:return None,[]
   rows=db.execute('SELECT position,face,photo,member,verify,batch,result,stamp FROM person_check ORDER BY position').fetchall()
  current=run[1]
  stats={m:dict(right=0,wrong=0,unsure=0) for m in self.members}
  remaining=[];answered=0;skipped=0;future=0;done=0
  with opened(self.path) as index:
   for slot,i,p,m,verify,batch,result,stamp in rows:
    number=slot//self.ROUND_SIZE+1
    if i not in self.frames or self.frames[i][0]!=p or m not in self.members:
     skipped+=1
     continue
    decision=self.choices.get(i)
    if batch:
     # A later edit cannot remove a failed check or credit a reopened match.
     if result=='right' and (not decision or decision[2]!=batch):
      result='wrong' if decision and decision[0]=='confirm' and decision[1]!=m else 'unsure'
     if verify:stats[m][result]+=1
     done+=1
     if number==current:answered+=1
     continue
    if (number<current or decision or (i,m) in self.excluded or m in self.tagged.get(p,()) or m in self.confirmed.get(p,())
        or m in self.ineligible[p]
        or index.execute('SELECT stamp FROM image WHERE photo=?',(p,)).fetchone()!=(stamp,)):
     skipped+=1
     continue
    try:stat=self.admin.file_of(self.visible[p][1],'full').stat()
    except (OSError,LookupError):stat=None
    if not stat or stamp!=f'{stat.st_size}-{stat.st_mtime_ns}':
     skipped+=1
     continue
    if number==current:remaining.append(((slot,),m,(i,),False))
    elif number>current:future+=1
  info={'number':current,'used':answered,'size':answered+len(remaining),'remaining':len(remaining),
        'more':bool(future and not remaining),'ready':not remaining and not future,'total':done+len(remaining)+future,
        'done':done,'skipped':skipped,'rounds':max(current,max((r[0]//self.ROUND_SIZE+1 for r in rows),default=1)),
        'automatic':False,'targetPercent':1,'verification':stats if not remaining else {}}
  return info,remaining[:1]

 def refresh_status(self,db):
  # Polling a review must not start a job or report activity just because
  # the previous index is out of date. The worker can be waiting or stopped.
  try:from . import processing
  except ImportError:import processing
  uploads=getattr(self.store,'uploads',None)
  if getattr(self.store,'recognition_block',None) or not processing.epoch(db):return 'paused'
  handlers=getattr(uploads,'processing_handlers',{})
  if getattr(handlers.get('faces'),'reader',None) is None:return 'off'
  if getattr(uploads,'processing_error',False):return 'retrying'
  jobs=dict(db.execute("SELECT state,count(*) FROM processing_job WHERE module='faces' AND state IN ('working','queued','failed') GROUP BY state"))
  if jobs.get('working'):return 'working'
  if jobs.get('queued'):
   if 'faces' in processing.progress(db,handlers).get('blockedModules',[]):return 'blocked'
   return 'queued'
  if jobs.get('failed'):return 'failed'
  return 'waiting'

 def state(self,view='next',person='',offset=0):
  if not self.available():return {'available':False}
  with self.lock:
   self.queue()
   if type(offset) is not int or offset<0:raise ValueError('Invalid request')
   guided=self.guided
   checks,pending=self.check_state()
   if view=='start':view='checks' if checks and not checks['ready'] else 'guided'
   if view=='checks':
    if person or offset:raise ValueError('Invalid request')
    if not checks:raise FileExistsError()
    rows=pending
   elif view=='people':
    if person and person not in self.directory_counts and person not in self.members and person not in self.pets:
     raise ValueError('Invalid request')
    def include(row):
     if row[0][3]:return person=='@later'
     if person=='@named':return bool(row[1])
     if person=='@unknown':return not row[1]
     return not person or row[1]==person
    rows=[row for row in self.directory if include(row)]
   elif view=='focus':
    if person not in self.members or offset:raise ValueError('Invalid request')
    with contextlib.closing(self.store.connect()) as db:
     steps=db.execute('SELECT batch,round,action,target FROM person_focus_step WHERE target=? ORDER BY batch',(person,)).fetchall()
    guided,rows=self.guide(steps,self.quality,self.touched,person)
   else:
    if view not in self.cards:raise ValueError('Invalid request')
    if (view=='guided' and (person or offset)) or (view=='discover' and person):raise ValueError('Invalid request')
    rows=self.cards[view]
    if person:rows=[row for row in rows if row[1]==person]
   # An old generation lacks current proposals. Showing it as an empty
   # name filter or as thousands of anonymous groups changes the question.
   waiting=self.refreshing and view in ('next','discover','people') and person!='@later' and offset>=len(rows)
   if waiting:rows=[]
   else:offset=min(offset,max(0,len(rows)-1))
   actor=getattr(self.admin.actor,'name','')
   # Undo refers to this administrator's last operation, never an older
   # batch merely because the newer one was reopened or is no longer visible.
   with contextlib.closing(self.store.connect()) as db:
    last=db.execute("SELECT id,action FROM admin_log WHERE action LIKE 'person-%' AND admin=? ORDER BY id DESC LIMIT 1",(actor,)).fetchone()
   batch=last[0] if last and last[1] in ('person-confirm','person-dismiss','person-later','person-reject') and any(c[2]==last[0] for c in self.choices.values()) else 0
   if batch:
    with contextlib.closing(self.store.connect()) as db:
     step=db.execute('SELECT round FROM person_round_step WHERE batch=?',(batch,)).fetchone()
     target=db.execute('SELECT round,target,action FROM person_focus_step WHERE batch=?',(batch,)).fetchone()
     mixed=db.execute('SELECT position FROM person_check WHERE batch=?',(batch,)).fetchone()
    if (view=='checks')!=bool(mixed):batch=0
    if mixed and (not checks or mixed[0]//self.ROUND_SIZE+1!=checks['number']):batch=0
    if step and step[0]!=self.guided['number']:batch=0
    if target and not (view=='discover' and target[2]=='discover') and (view!='focus' or target[:2]!=(guided['number'],person)):batch=0
   stats={m:0 for m in self.members}
   for action,m,*_ in self.choices.values():
    if action=='confirm' and m in stats:stats[m]+=1
   result={'available':True,'revision':self.token,'view':view,'person':person,'offset':offset,'total':len(rows),
           'counts':self.counts,'checks':checks,'waitingIndex':self.waiting_index,'examples':stats,'undo':batch,'card':None,'guided':guided}
   if self.refreshing:result['counts']=dict(self.counts,next=None)
   elif view=='next':result['byMember']=self.by_member
   result['refreshing']=waiting or (self.refreshing and (view=='guided' or (view=='focus' and not rows)))
   if result['refreshing']:
    with contextlib.closing(self.store.connect()) as db:result['update']=self.refresh_status(db)
   result['canVerify']=self.second and not self.refreshing and view=='focus'
   if self.pets:
    result['pets']={k:dict(name=m['name'],examples=0) for k,m in self.pets.items()}
    for action,m,*_ in self.choices.values():
     if action=='pet' and m in self.pets:result['pets'][m]['examples']+=1
   if view=='people':
    result['directory']=self.directory_counts
    result['byMember']={}
    for priority,key,_,_ in self.directory:
     if not priority[3] and key:result['byMember'][key]=result['byMember'].get(key,0)+1
   if view in ('discover','people'):
    start=offset//12*12
    result['groups']=[{'offset':k,'face':str(row[2][0]),'count':row[0][0],'events':row[0][1],
                       **({'member':row[1]} if view=='people' else {})}
                      for k,row in enumerate(rows[start:start+12],start)]
   if rows:
    _,suggestion,ids,learned=rows[offset]
    tiles=[]
    positions={}
    for i in ids:
     pid=self.frames[i][0]
     # Only expose an ordinal within this card, never the source photo ID.
     first=positions.setdefault(pid,len(tiles)+1)
     event,photo=self.visible[pid]
     tiles.append({'id':str(i),'date':photo.get('date',''),'place':photo.get('place') or event.get('place',''),'event':event.get('title',''),
                   **({'datePrecision':photo['datePrecision']} if photo.get('datePrecision') else {}),
                   'assigned':sorted(self.confirmed.get(pid,())),**({'awaitPeople':True} if photo.get('awaitPeople') else {}),**({'needPeople':photo['needPeople']} if photo.get('needPeople') else {})})
     if first<len(tiles):tiles[-1]['samePhotoAs']=first
    result['card']={'member':suggestion,'learned':learned,'faces':tiles}
   return result

 def change(self,req):
  with self.lock:
   if not self.available():raise LookupError('Photo not found')
   view,person,offset=req.get('view','next'),req.get('person',''),req.get('offset',0)
   if not isinstance(view,str) or not isinstance(person,str):raise ValueError('Invalid request')
   state=self.state(view,person,offset)
   if req.get('revision')!=state['revision']:raise FileExistsError()
   if view=='start':raise ValueError('Invalid request')
   action=req.get('action')
   member=req.get('member','')
   actor=getattr(self.admin.actor,'name','')
   if action=='advance':
    if view=='checks':
     if not state['checks']['more']:raise FileExistsError()
    elif view not in ('guided','focus') or not state['guided']['more']:raise FileExistsError()
    ids=[]
   elif action=='undo':
    if not state['undo'] or req.get('batch')!=state['undo']:raise FileExistsError()
    ids=[i for i,c in self.choices.items() if c[2]==state['undo'] and c[3]==actor]
   else:
    selected=req.get('faces')
    if not isinstance(selected,list) or not selected or len(selected)>12 or not all(isinstance(s,str) for s in selected):raise ValueError('Invalid request')
    if len(selected)!=len(set(selected)):raise ValueError('Invalid request')
    if not state['card'] or not set(selected)<={f['id'] for f in state['card']['faces']}:raise FileExistsError()
    ids=list(map(int,selected))
    if view=='focus' and action=='confirm' and member!=person:raise ValueError('Invalid name')
    if action not in {'people':('confirm','dismiss','reopen','reject') if person=='@later' else ('confirm','dismiss','later','reject'),'checks':('confirm','later','dismiss','reject'),'focus':('confirm','dismiss','later','reject'),'discover':('confirm','dismiss','later'),'guided':('confirm','dismiss','later','reject'),'next':('confirm','dismiss','later','reject'),'later':('confirm','dismiss','reopen','reject'),'done':('reopen',)}[view]:raise ValueError('Invalid request')
    if action=='reject':
     # A whole-card action is never inferred from an empty or partial selection.
     if not state['card']['member'] or member!=state['card']['member']:raise FileExistsError()
     if len(ids)!=len(state['card']['faces']):raise FileExistsError()
   pet=action=='confirm' and isinstance(member,str) and member in self.pets and view in ('next','later','guided','discover','people')
   if action=='confirm':
    if not pet and (not isinstance(member,str) or member not in self.members):raise ValueError('Invalid name')
    photos={self.frames[i][0] for i in ids}
    if len(photos)!=len(ids) or any(member in self.confirmed.get(k,()) for k in photos):raise ValueError('Invalid name')
   elif action!='reject':member=''
   # Stale browser tabs cannot overwrite another administrator's answers.
   expected=self.queue_key
   with contextlib.closing(self.store.connect()) as db,db:
    db.execute('BEGIN IMMEDIATE')
    if expected[1]!=self.db_stamp(db):raise FileExistsError()
    if action in ('confirm','dismiss','later','reject'):
     with opened(self.path.resolve().as_uri()+'?mode=ro',uri=True) as index:
      index.execute('BEGIN')
      if index.execute('SELECT generation FROM meta').fetchone()!=(self.generation,):raise FileExistsError()
      for i in ids:
       photo=self.frames[i][0]
       position,reason=old_position(index,i,photo,lambda k:self.admin.file_of(self.visible[k][1],'full'))
       previous=db.execute('SELECT photo,saved FROM person_face_link WHERE face=?',(i,)).fetchone()
       if previous and previous[0]!=photo:raise FileExistsError()
       if reason:
        # Only set aside the same indexed face. Never guess a position or
        # attach a name or exclusion to an unverifiable detection.
        if not index.execute('SELECT 1 FROM face WHERE id=? AND photo=?',(i,photo)).fetchone():raise FileExistsError()
        if action not in ('later','dismiss'):raise UnavailableFace(str(i))
        if not previous:save_position(db,index,i,photo,None,reason)
       elif not previous or not previous[1]:save_position(db,index,i,photo,position,None)
    if view=='checks':
     stat=self.path.stat()
     if (stat.st_ino,stat.st_size,stat.st_mtime_ns)!=expected[0][1:4]:raise FileExistsError()
    stamp=now()
    batch=db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'','',?,?)",
                     (stamp,'person-'+action,str(len(ids)),actor)).lastrowid
    if action=='undo':
     db.execute('UPDATE person_check SET batch=NULL,result=NULL WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_other WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_round_step WHERE batch=?',(state['undo'],))
     db.execute('DELETE FROM person_focus_step WHERE batch=?',(state['undo'],))
    elif view=='checks':
     if action=='advance':
      db.execute('UPDATE person_check_run SET round=round+1 WHERE id=1')
     else:
      matches=action=='confirm' and member==state['card']['member']
      outcome='unsure' if action=='later' else 'right' if matches else 'wrong'
      count=db.execute('UPDATE person_check SET batch=?,result=? WHERE face=? AND member=? AND batch IS NULL',
                       (batch,outcome,ids[0],state['card']['member'])).rowcount
      if count!=1:raise FileExistsError()
    elif view=='focus':
     db.execute('INSERT INTO person_focus_step VALUES(?,?,?,?)',
                (batch,state['guided']['number']+int(action=='advance'),action,person))
    elif view=='discover' and action=='confirm' and not pet:
     # One named group is one answer, regardless of how many boxes were
     # selected. Resume the same personal budget after navigation or restart.
     number,used=db.execute('''SELECT round,sum(action!='advance') FROM person_focus_step
       WHERE target=? GROUP BY round ORDER BY round DESC LIMIT 1''',(member,)).fetchone() or (1,0)
     number+=int(used>=self.ROUND_SIZE)
     if number+self.family_rounds.get(member,0)<=self.MAX_ROUNDS:
      db.execute("INSERT INTO person_focus_step VALUES(?,?,'discover',?)",(batch,number,member))
    elif view=='guided' and not pet:
     advance=action=='advance'
     target='' if advance else member if action=='confirm' else state['card']['member']
     db.execute('INSERT INTO person_round_step VALUES(?,?,?,?)',
                (batch,self.guided['number']+int(advance),action,target))
    for i in ids:
     prior=self.choices.get(i)
     db.execute('DELETE FROM person_choice WHERE face=?',(i,))
     new='pet' if pet else action
     if action=='reopen':new='next'
     if action=='reject':
      db.execute('INSERT INTO person_exclusion VALUES(?,?,?,?)',(i,self.frames[i][0],member,batch))
      new='later'
     if action=='undo':
      db.execute('DELETE FROM person_exclusion WHERE face=? AND batch=?',(i,state['undo']))
      if not prior[4]:continue
      new=prior[4]
     db.execute('INSERT INTO person_choice VALUES(?,?,?,?,?,?,?,?)',
      (i,self.frames[i][0],new,member if new in ('confirm','pet') else '',batch,actor,stamp,prior[0] if prior and action not in ('undo','reopen') else ''))
   self.queue_key=None
   return self.state(view,person,offset)

 def picture(self,ident,context=False):
  from PIL import Image,ImageOps,ImageDraw
  with self.lock:
   if not self.available():raise LookupError('Photo not found')
   self.refresh(self.version()[0])
   if ident not in self.frames:raise LookupError('Photo not found')
   photo=self.frames[ident][0]
   with opened(self.path) as db:
    row=db.execute('SELECT x,y,w,h,stamp FROM face JOIN image USING(photo) WHERE id=? AND photo=?',(ident,photo)).fetchone()
   if not row:raise LookupError('Photo not found')
   path=self.admin.file_of(self.visible[photo][1],'full')
   stat=path.stat()
   if row[4]!=f'{stat.st_size}-{stat.st_mtime_ns}':raise LookupError('Photo not found')
  with Image.open(path) as source:
   image=ImageOps.exif_transpose(source).convert('RGB')
  w,h=image.size
  x,y,bw,bh=row[0]*w,row[1]*h,row[2]*w,row[3]*h
  if context:
   draw=ImageDraw.Draw(image)
   draw.rectangle((x,y,x+bw,y+bh),outline='#ffcc52',width=max(3,w//240))
   image.thumbnail((1280,1024))
  else:
   size=min(w,h,max(bw,bh)*1.65)
   left=max(0,min(w-size,x+bw/2-size/2))
   top=max(0,min(h-size,y+bh/2-size/2))
   image=image.crop((left,top,left+size,top+size))
   image.thumbnail((360,360))
  out=io.BytesIO()
  image.save(out,'JPEG',quality=88)
  return out.getvalue()


class HighlightChanges:
 """Wake visible album and TV pages on a publication change. Never hold a database connection while waiting."""
 def __init__(self):
  self.condition=threading.Condition()
  self.token=secrets.token_hex(12)
  self.slots=threading.BoundedSemaphore(32)
 def publish(self):
  with self.condition:
   self.token=secrets.token_hex(12)
   self.condition.notify_all()
 def wait(self,after):
  if not self.slots.acquire(False):return None
  try:
   with self.condition:
    self.condition.wait_for(lambda:self.token!=after,timeout=15)
    return self.token
  finally:self.slots.release()


class Admin:
 """Password-protected review of hidden photos: restore, or delete for good. Records IDs and actions only."""
 def __init__(self,store,password_file=None):
  self.highlight_changes=HighlightChanges()
  self.store=store;self.password_file=Path(password_file) if password_file else None;self.sessions={};self.failures=[];self.lock=threading.Lock();self._hidden_lock=threading.RLock();self.cache_key=None;self.cache=frozenset();self.live_photos=frozenset();self.actor=threading.local()
  self._projection_lock=threading.RLock();self._projection_stamp=None;self._projection_bytes={}
  try:from . import setup_code,sign_ins
  except ImportError:import setup_code,sign_ins
  self.setup=setup_code.SetupCode(self,now);self.sign_ins=sign_ins.SignIns(store,ADMIN_SESSION_SECONDS)
  self.people=PeopleReview(self)
  self.turns=photo_turns.Review(self)
  self.privacy_scan=privacy_scan.Scan(self)
  self.document_scan=document_scan.Scan(self)
  try:from . import scene_journal
  except ImportError:import scene_journal
  vars(self).setdefault('training_restore',{})['series']=scene_journal.restore
  vars(self).setdefault('training_after_undo',{})['series']=scene_journal.after_undo
  # A review decision and batch Undo must see one another's complete change.
  # Leave unrelated reads, background scoring and the login lock alone.
  self.trip_question_lock=threading.Lock()
  self.import_review_lock=getattr(getattr(self.store,'uploads',None),'processing_commit',threading.RLock())
  self.scene_lock=threading.Lock();self.scene_progress={'busy':False}
  self.wider_cache = {}
  self.held_checks={};self.held_check_lock=threading.RLock();self.recheck_key=secrets.token_bytes(32)
  self.held_cache=None;self.favourite_cache=None;self.downloads={};self.download_lock=threading.Lock()
  try:from . import people_live
  except ImportError:import people_live
  people_live.reconcile_erased_faces(self.people)
 def hashes(self):
  path=self.password_file or ADMIN_PASSWORD_FILE
  try:return [l.strip() for l in path.read_text(encoding='utf-8').splitlines() if l.strip() and not l.lstrip().startswith('#')]
  except OSError:return []
 def accounts(self):
  with contextlib.closing(self.store.connect()) as db:return [dict(zip(('key','name','hash','created','updated'),r)) for r in db.execute('SELECT key,name,hash,created_at,updated_at FROM admins ORDER BY created_at,key')]
 def configured(self):return bool(self.accounts() or self.hashes())
 def guard(self):
  with self.lock:
   moment=time.monotonic();self.failures=[t for t in self.failures if moment-t<ADMIN_FAILURE_WINDOW]
   if len(self.failures)>=ADMIN_MAX_FAILURES:raise TimeoutError('Too many wrong attempts. Wait 15 minutes.')
 def verify(self,name,password,message='Wrong name or password'):
  """Check a password; returns the administrator's name ('' for the shared setup password). Wrong tries count
  against the same limit whether they come from the sign-in form or from a form that asks for the current password."""
  self.guard();accounts=self.accounts();found=None
  if isinstance(password,str) and 0<len(password)<=1000:
   if accounts:
    account=next((a for a in accounts if isinstance(name,str) and a['key']==person_key(name)),None)
    # Hash against something even for an unknown name, so the reply takes as long either way.
    if check_password(password,account['hash'] if account else accounts[0]['hash']) and account:found=account['name']
   elif any(check_password(password,h) for h in self.hashes()):found=''
  if found is None:
   with self.lock:self.failures.append(time.monotonic())
   self.log('login-failed');time.sleep(1);raise PermissionError(message)
  return found
 @staticmethod
 def new_password(password):
  if not isinstance(password,str) or not 10<=len(password)<=1000:raise ValueError('The new password must be at least 10 characters')
  return hash_password(password)
 @staticmethod
 def account_name(name):
  name=' '.join(name.split()) if isinstance(name,str) else ''
  if not re.fullmatch(r"[^\W_][\w .'-]{0,29}",name):raise ValueError('Administrator name: up to 30 characters; letters, digits, space, full stop, hyphen')
  return name
 def insert_account(self,db,name,stored,moment):
  db.execute('INSERT INTO admins VALUES(?,?,?,?,?)',(person_key(name),name,stored,moment,moment));self.setup.finish(db)
 def account_list(self):
  accounts=self.accounts()
  return {'me':getattr(self.actor,'name',''),'shared':not accounts,'accounts':[{k:a[k] for k in ('name','created','updated')} for a in accounts]}
 def drop_sessions(self,name=None,keep=''):
  kept=hashlib.sha256(keep.encode()).hexdigest() if keep else None
  with self.lock:self.sessions={k:v for k,v in self.sessions.items() if k==kept or (name is not None and v[1]!=name)}
  self.sign_ins.end_all(None if name is None else person_key(name),keep)
 def add_account(self,name,password,current):
  """Add an administrator. Asks for the acting administrator's own password again. The first account replaces the
  shared setup password: from then on everyone signs in by name."""
  me=getattr(self.actor,'name','');self.verify(me,current,'Wrong current password')
  name=self.account_name(name)
  stored=self.new_password(password);first=not self.accounts()
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
   if db.execute('SELECT 1 FROM admins WHERE key=?',(person_key(name),)).fetchone():raise ValueError('An administrator with this name already exists')
   self.insert_account(db,name,stored,now())
  self.log('admin-added',name)
  if first:self.drop_sessions()
  return {'ok':True,'signedOut':first,**self.account_list()}
 def change_password(self,current,new,token):
  me=getattr(self.actor,'name','')
  if not me:raise ValueError('Create your own administrator account first')
  self.verify(me,current,'Wrong current password');stored=self.new_password(new)
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:db.execute('UPDATE admins SET hash=?,updated_at=? WHERE key=?',(stored,now(),person_key(me)))
  # Other devices signed in as this administrator must sign in again with the new password.
  self.drop_sessions(me,keep=token);self.log('password-changed',me);return {'ok':True,**self.account_list()}
 def remove_account(self,name,current):
  me=getattr(self.actor,'name','');self.verify(me,current,'Wrong current password');accounts=self.accounts()
  account=next((a for a in accounts if isinstance(name,str) and a['key']==person_key(name)),None)
  if not account:raise LookupError('Administrator not found')
  if len(accounts)==1:raise ValueError('The only administrator cannot be removed')
  with self.store.lock,contextlib.closing(self.store.connect()) as db,db:db.execute('DELETE FROM admins WHERE key=?',(account['key'],))
  self.drop_sessions(account['name']);self.log('admin-removed',account['name'])
  return {'ok':True,'signedOut':account['name']==me,**self.account_list()}
 def settings(self):
  """The album's texts and decoration as shown now, and as the family settings file has them."""
  base=family_file(self.store.webroot)['site'];base.setdefault('uploadNote',{});base.setdefault('oldPhotosTitle',{})
  apply_design(base,{})
  return {'site':self.store.site_settings()['site'],'base':{k:base[k] for k in SITE_TEXTS+('festive','design')}}
 def save_settings(self,payload):
  site=self.store.site_settings()['site'];languages=site['languages'];source=site['sourceLanguage'];changed=[]
  for key,limit in zip(SITE_TEXTS,(60,80,300,80)):
   if key not in payload:continue
   value=payload[key]
   if not isinstance(value,dict) or set(value)-set(languages) or not all(isinstance(t,str) for t in value.values()):raise ValueError('Invalid setting text')
   value={l:' '.join(t.split()) for l,t in value.items() if t.strip()}
   if any(len(t)>limit or re.search(r'[\x00-\x1f\x7f<>]',t) for t in value.values()):raise ValueError(f'The text is too long (up to {limit} characters) or contains < >')
   if key!='uploadNote' and not value.get(source):raise ValueError('The name and caption cannot be empty in the album’s main language')
   if value!=site[key]:self.store.set_setting('site.'+key,value);changed.append(key)
  design=site['design']
  if 'design' in payload:
   design=payload['design'] if payload['design'] in DESIGNS else 'light'
  elif 'festive' in payload:
   if type(payload['festive']) is not bool:raise ValueError('Invalid decoration value')
   if payload['festive']!=site['festive']:design=legacy_design(payload['festive'])
  if design!=site['design']:
   # Save the old switch in the same transaction so rollback needs no conversion.
   at=now()
   with self.store.lock,contextlib.closing(self.store.connect()) as db,db:
    db.executemany('INSERT OR REPLACE INTO settings VALUES(?,?,?)',[
     ('site.design',json.dumps(design),at),('site.festive',json.dumps(design=='christmas'),at)])
   changed.append('design' if 'design' in payload else 'festive')
  # The log records which settings changed, never the texts themselves.
  if changed:self.log('settings',', '.join(changed))
  return {'ok':True,'changed':changed,**self.settings()}
 def backup(self):
  keeper=getattr(self.store,'backup',None)
  if not keeper:raise ValueError('Backups are not available in this installation')
  return keeper
 def readiness(self,secure):
  try:from . import training
  except ImportError:import training
  # Read only local state. Never probe a backup destination or launch
  # recognition just to draw the overview.
  rows=[]
  def add(key,state,**facts):rows.append({'id':key,'state':state,**facts})
  add('signIn','done' if self.configured() else 'needs')
  ends=getattr(self,'certificate_ends',None)      # only of a certificate that the album itself serves
  if secure=='done' and ends is not None and ends-time.time()<=30*86400:add('secure','needs',expires=datetime.datetime.fromtimestamp(ends,datetime.timezone.utc).isoformat())
  else:add('secure',secure)
  uploads=getattr(self.store,'uploads',None)
  paths=[Path(self.store.db).parent]
  if uploads:paths.append(uploads.root)
  needed=uploads.upload_room if uploads else 512*1024**2
  try:room=all(shutil.disk_usage(p).free>=needed for p in paths)
  except OSError:add('space','unknown')
  else:add('space','done' if room else 'needs')
  backup=self.backup_status() if getattr(self.store,'backup',None) else {}
  if not backup.get('folder'):
   add('backupDisk','off');add('restoreCheck','off')
  else:
   same=backup.get('sameDisk')
   last=backup.get('last') or {}
   bad=backup.get('stalled') or last.get('ok') is False
   add('backupDisk','needs' if bad or same else 'unknown' if same is None else 'done')
   report=backup.get('drill') or {}
   passed=last.get('ok') and report.get('current') and report.get('state')=='passed'
   add('restoreCheck','done' if passed else 'needs',**({'at':report['at']} if report else {}))
  if not uploads:
   for key in ('waiting','originals','documents','privacy','faces'):add(key,'off')
   return {'points':rows}
  with contextlib.closing(self.store.connect()) as db:
   waiting=db.execute('SELECT count(*) FROM upload_files WHERE '+PENDING_UPLOADS).fetchone()[0]
   gaps=missing_originals(db)
  for key,count in (('waiting',waiting),('originals',gaps)):
   add(key,'needs' if count else 'done',count=count)
  if uploads.index_skipped:add('archive','needs',count=uploads.index_skipped,**({'waiting':True} if uploads.index_held else {}))
  for key in ('documents','privacy','faces'):
   add(key,training.reader_state(uploads,key))
  return {'points':rows}
 def backup_status(self):return self.backup().status()
 def backup_set(self,payload):
  """Choose, change or clear the backup folder. The log records that it changed, never the folder itself."""
  keeper=self.backup();before=keeper.folder();after=keeper.set_folder(payload.get('folder'))
  if after!=before:self.log('backup-folder')
  return {'ok':True,**keeper.status()}
 def backup_run(self,payload):
  keeper=self.backup();keeper.begin(payload.get('removals') is True);self.log('backup-run')
  return {'ok':True,**keeper.status()}
 def reset_settings(self):
  self.store.clear_settings(['site.'+k for k in SITE_TEXTS+('festive','design')]);self.log('settings-reset');return {'ok':True,**self.settings()}
 def name_use(self):
  uploads=getattr(self.store,'uploads',None)
  if uploads:return uploads.name_use()
  self.store.catalog();use={}
  for e in self.store.base_events:
   for p in e.get('photos',[]):
    for key in {person_key(s) for s in p.get('people',[])+p.get('selections',[])}:use[key]=use.get(key,0)+1
  return use
 def member_counts(self,live=None):
  """{member id: {route: number of photos}}, from member_photos."""
  return {m:{k:len(v) for k,v in routes.items()} for m,routes in self.member_photos(live).items()}
 def member_photos(self,live=None):
  """{member id: {tagged, confirmed, found, waiting}} as sets of photo ids: distinct photos in events that were not removed, hidden photos
  included, so a person who is on any photo is never offered for removal. tagged: names from photo libraries or uploads.
  confirmed: confirmed by an administrator (pets: named pets). found: named by the album (accuracy check passed, or an
  approved name update), without photos already tagged or confirmed. waiting: found by the album but not named yet,
  because that person's accuracy check has not passed."""
  uploads=getattr(self.store,'uploads',None)
  if uploads:events=uploads.events()
  else:self.store.catalog();events=self.store.base_events
  live=live or self.store.site_settings()
  tags={}
  for e in events:
   if e.get('deleted'):continue
   for p in e.get('photos',[]):tags[p['id']]={person_key(s) for s in p.get('people',[])+p.get('selections',[])}
  try:from . import face_audit
  except ImportError:import face_audit
  with contextlib.closing(self.store.connect()) as db:
   confirm=db.execute("SELECT photo,member FROM person_choice WHERE action='confirm'").fetchall()
   named=confirm+db.execute("SELECT photo,member FROM person_choice WHERE action='pet'").fetchall()+list(self.store.pet_labels(db).items())
   found=list(face_audit.visible_assignments(db,events,confirm))+list(self.store.visible_approved_names(db))
   waiting=db.execute("""SELECT s.photo,s.member FROM person_system s WHERE NOT EXISTS(
    SELECT 1 FROM person_audit a WHERE a.member=s.member AND a.rule=s.rule AND a.state='passed' AND a.enabled=1)
    AND NOT EXISTS(SELECT 1 FROM person_choice c WHERE c.face=s.face OR (c.photo=s.photo AND c.member=s.member))
    AND NOT EXISTS(SELECT 1 FROM person_exclusion e WHERE e.photo=s.photo AND e.member=s.member)""").fetchall()
  def by_member(rows):
   out={}
   for photo,member in rows:
    if photo in tags:out.setdefault(member,set()).add(photo)
   return out
  named,found,waiting=by_member(named),by_member(found),by_member(waiting)
  counts={}
  for m in live['members']:
   keys={person_key(a) for a in m['aliases']}
   tagged={p for p,k in tags.items() if k&keys}
   mine=named.get(m['id'],set())-tagged
   seen=tagged|mine
   more=found.get(m['id'],set())-seen
   counts[m['id']]={'tagged':tagged,'confirmed':mine,'found':more,'waiting':waiting.get(m['id'],set())-seen-more}
  return counts
 def members(self):
  """Family members as the album uses them now, with how many photos carry each of their names, and how many photos
  each person is on by any route (see member_counts)."""
  live=self.store.site_settings();use=self.name_use();birthdays=self.store.birthdays();counts=self.member_counts(live)
  zero={'tagged':0,'confirmed':0,'found':0,'waiting':0}
  with contextlib.closing(self.store.connect()) as db:linked=self.linked_members(db)
  # `linked` says only that saved decisions keep this member, which may be on hidden photos or in a paused check.
  result={'languages':live['site']['languages'],'sourceLanguage':live['site']['sourceLanguage'],
   'members':[{**m,'birthday':birthdays.get(m['id'],''),'use':{a:use.get(person_key(a),0) for a in m['aliases']},
   'counts':counts.get(m['id'],zero),'linked':m['id'] in linked} for m in live['members']]}
  # Counts change while recognition runs. Leave them out of the revision so they never make a family edit conflict.
  stable={**result,'members':[{k:v for k,v in m.items() if k not in ('counts','linked')} for m in result['members']]}
  result['revision']=hashlib.sha256(json.dumps(stable,sort_keys=True).encode()).hexdigest()
  return result
 def add_relative(self,req):
  # Append to the current list on the server. Never overwrite another
  # administrator's family edit with a list taken from an older browser.
  with self.people.lock:
   live=self.store.site_settings()
   name=req.get('name')
   if not isinstance(name,str) or not name.strip():raise ValueError('Invalid name')
   member='person-'+os.urandom(6).hex()
   new={'id':member,'name':{live['site']['sourceLanguage']:name},'aliases':[],'group':req.get('group','relatives')}
   self.save_members([*live['members'],new])
   return {'id':member,'name':name.strip()}
 def save_members(self,wanted,revision=None):
  with self.people.lock:return self._save_members(wanted,revision)
 before_birth=staticmethod(before_birth)
 def validate_members(self,wanted,db=None):
  live=self.store.site_settings(db);languages=live['site']['languages'];source=live['site']['sourceLanguage'];old={m['id']:m for m in live['members']}
  if not isinstance(wanted,list) or not 1<=len(wanted)<=40:raise ValueError('At least one family member is needed')
  clean=lambda t,limit:(' '.join(t.split()) if isinstance(t,str) and len(t)<=limit and not re.search(r'[\x00-\x1f\x7f<>,]',t) else None)
  members=[];owner={}
  prior=self.store.birthdays(db);birthdays={}
  for m in wanted:
   if not isinstance(m,dict) or not isinstance(m.get('id'),str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,30}',m['id']):raise ValueError('Family member code: lowercase Latin letters, digits and hyphen, for example anna')
   if any(x['id']==m['id'] for x in members):raise ValueError(f'The code “{m["id"]}” is listed twice')
   name=m.get('name')
   if not isinstance(name,dict) or set(name)-set(languages):raise ValueError('Invalid name')
   name={l:clean(t,40) for l,t in name.items() if not isinstance(t,str) or t.strip()}
   if None in name.values() or not name.get(source):raise ValueError('A name in the album’s main language is required (up to 40 characters, no commas or < >)')
   aliases=m.get('aliases',[])
   if not isinstance(aliases,list) or len(aliases)>30:raise ValueError('Invalid list of photo-library names')
   aliases=[clean(a,60) for a in aliases if not isinstance(a,str) or a.strip()]
   if None in aliases:raise ValueError('Photo-library name: up to 60 characters, no commas or < >')
   # Photos keep the name they were tagged with, so the display name, and the one it replaces, stay known names.
   for extra in (name[source],old.get(m['id'],{}).get('name',{}).get(source)):
    if extra and person_key(extra) not in {person_key(a) for a in aliases}:aliases.append(extra)
   aliases=list({person_key(a):a for a in aliases}.values())
   for a in aliases:
    if owner.setdefault(person_key(a),m['id'])!=m['id']:raise ValueError(f'The name “{a}” is given to two family members')
   # A member is a person unless marked as a pet. The admin page does not edit this yet, so the stored mark stays.
   kind=m.get('kind',old.get(m['id'],{}).get('kind','person'))
   if kind not in ('person','pet'):raise ValueError('A family member is a person or a pet')
   if kind=='person':
    # Older editors and the add-relative flow omit the field. Only a
    # deliberately blank value should clear a date.
    born=birth_date(m.get('birthday',prior.get(m['id'],'')))
    if born:birthdays[m['id']]=born
   group=member_group(dict(m,kind=kind),old.get(m['id']))
   # Relatives and friends can stay out of the album's filters and the TV and still be recognised. Flows that
   # omit the field keep the stored choice; family and pets are always shown.
   album=m.get('album',old.get(m['id'],{}).get('album',True))
   if not isinstance(album,bool):raise ValueError('Invalid album choice')
   hidden=album is False and kind=='person' and group!='family'
   members.append({'id':m['id'],'name':name,'group':group,'aliases':aliases,**({'kind':'pet'} if kind=='pet' else {}),**({'album':False} if hidden else {})})
  # A name that photos carry cannot be dropped: those photos would silently lose the person.
  use=self.name_use()
  for m in old.values():
   for a in m['aliases']:
    n=use.get(person_key(a),0)
    if n and person_key(a) not in owner:raise ValueError(f'The name “{a}” is on {n} photos: it and this family member cannot be removed while such photos exist')
  with contextlib.closing(self.store.connect()) as db:self.check_links(db,members,list(old.values()))
  return live,old,prior,birthdays,members
 def linked_members(self,db):
  """Members that saved decisions refer to: confirmed or named faces, pet labels, names found by the album and
  approved name updates."""
  found={m for m, in db.execute("SELECT DISTINCT member FROM person_choice WHERE action IN ('confirm','pet')")}
  found.update(self.store.pet_labels(db).values());found.update(m for _,m in self.store.approved_names(db))
  tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  for table in ('person_system','person_audit'):
   if table in tables:found|={m for m, in db.execute(f'SELECT DISTINCT member FROM {table}')}
  return found
 def check_links(self,db,members,before):
  """Refuse a family list that would orphan decisions: a removed member, or a person turned into a pet or back,
  who still has confirmed faces, names found by the album (active or paused, visible or not) or approved names.
  Only members this change removes or converts are checked: rows left behind by an earlier version for someone
  already gone never block an unrelated edit. _save_members repeats this under its write lock, so a decision saved
  after the page loaded still counts."""
  kind={m['id']:m.get('kind','person') for m in members}
  touched={m['id'] for m in before if kind.get(m['id'])!=m.get('kind','person')}
  people={m['id'] for m in members if m.get('kind')!='pet'}|({m['id'] for m in before}-touched)
  pets_kept={m['id'] for m in members if m.get('kind')=='pet'}|({m['id'] for m in before}-touched)
  linked={m for m, in db.execute("SELECT DISTINCT member FROM person_choice WHERE action='confirm'")}
  tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  found=set()
  for table in ('person_system','person_audit'):
   if table in tables:found|={m for m, in db.execute(f'SELECT DISTINCT member FROM {table}')}
  pets={m for m, in db.execute("SELECT DISTINCT member FROM person_choice WHERE action='pet'")}
  pets.update(self.store.pet_labels(db).values())
  linked&=touched;found&=touched;pets&=touched
  if pets-pets_kept:raise ValueError('Reopen the confirmed pet faces first.')
  if {m for _,m in self.store.approved_names(db)}&touched:raise ValueError('Undo the approved name updates for this member first.')
  if linked-people:raise ValueError('This person has confirmed faces. Reopen their decisions first.')
  if found-people:raise ValueError('The album found this person in photos. Turn off and undo those names first.')
 def _save_members(self,wanted,revision=None):
  live,old,prior,birthdays,members=self.validate_members(wanted)
  # A correction or its inverse must still describe the family and tags reviewed.
  if revision is not None and revision!=self.members()['revision']:raise FileExistsError()
  source=live['site']['sourceLanguage']
  if members==live['members'] and prior==birthdays:return {'ok':True,'changed':[],**self.members()}
  new={m['id']:m for m in members};changed=[('added: '+i) for i in new if i not in old]+[('removed: '+i) for i in old if i not in new]+[('changed: '+i) for i in new if i in old and (new[i]!=old[i] or prior.get(i)!=birthdays.get(i))]
  if [m['id'] for m in members]!=[m['id'] for m in live['members']] and not changed:changed=['order']
  with self.store.lock,opened(self.store.db,timeout=10) as db:
   db.execute('BEGIN IMMEDIATE')
   if prior!=dict(db.execute('SELECT member,born FROM person_birthday')) or self.store.site_settings()['members']!=live['members']:raise FileExistsError()
   self.check_links(db,members,live['members'])
   if members!=live['members']:
    db.execute("INSERT OR REPLACE INTO settings VALUES('members',?,?)",(json.dumps(members,ensure_ascii=False),now()))
   for i in prior.keys()-birthdays.keys():db.execute('DELETE FROM person_birthday WHERE member=?',(i,))
   db.executemany('INSERT OR REPLACE INTO person_birthday VALUES(?,?)',[(i,b) for i,b in birthdays.items() if prior.get(i)!=b])
  if members!=live['members'] and getattr(self.store,'uploads',None):self.store.uploads.set_members(members,source)
  # The log records member codes only, never names.
  self.log('members','; '.join(changed));return {'ok':True,'changed':changed,**self.members()}
 def log(self,action,photo='',event='',kind=''):
  with contextlib.closing(self.store.connect()) as db,db:db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),action,photo,event,kind,getattr(self.actor,'name','') or ''))
 def login(self,password,name=None):
  if not self.configured():raise RuntimeError('Administrator sign-in is not set up yet. Ask the person who installed the album to create an administrator.')
  account=self.sign_ins.account(person_key(name)) if isinstance(name,str) else None
  return self.open_session(self.verify(name,password),account)
 def open_session(self,who,account=None):
  """Named sign-ins are kept through a restart (sign_ins.py). One with the shared setup password is not."""
  token=secrets.token_urlsafe(32)
  if who:self.sign_ins.add(token,person_key(who),account or self.sign_ins.account(person_key(who)))
  else:
   with self.lock:
    moment=time.monotonic();self.sessions={k:v for k,v in self.sessions.items() if v[0]>moment};self.sessions[hashlib.sha256(token.encode()).hexdigest()]=(moment+ADMIN_SESSION_SECONDS,who)
  self.actor.name=who;self.log('login');return token
 def who(self,token):
  """The signed-in administrator's name ('' for the shared setup password), or None when not signed in."""
  if not token:return None
  with self.lock:expires,name=self.sessions.get(hashlib.sha256(token.encode()).hexdigest(),(0,''))
  return name if expires>time.monotonic() else self.sign_ins.who(token)
 def valid(self,token):return self.who(token) is not None
 def logout(self,token):
  with self.lock:self.sessions.pop(hashlib.sha256((token or '').encode()).hexdigest(),None)
  self.sign_ins.end(token)
  self.log('logout')
 def fingerprint(self,current=None,scope=None):
  # Capture the catalogue key before the transaction. Writers compare the
  # in-memory key and folded-archive marker without opening any album files.
  outside=current is None or not current.in_transaction
  if outside and self.store.catalog_key is None:self.store.catalog()
  refresh_catalog=False
  with _readonly_db(self.store.db) if current is None else contextlib.nullcontext(current) as db:
   try:
    revs=dict(db.execute("SELECT key,value FROM settings WHERE (key>='revision.' AND key<'revision/') OR key='archive.folded'"))
   except sqlite3.OperationalError:
    revs={}
   if 'archive.folded' in revs:
    catalog='db:'+json.loads(revs['archive.folded'])['at']
   elif outside:
    catalog=archive_key(self.store.webroot,db)
   else:
    catalog=self.store.catalog_key
   if outside and catalog!=self.store.catalog_key:
    refresh_catalog=True
   # For an event job the queue already compares visibility for the
   # affected events inside this transaction. Do not reintroduce a global
   # title/notes revision here. Manual tools keep the full cache key.
   edits=None if scope is not None else (revs['revision.edits'] if 'revision.edits' in revs else db.execute('SELECT count(*),max(updated_at),sum(revision) FROM edits').fetchone())
   holds=revs['revision.holds'] if 'revision.holds' in revs else db.execute('SELECT count(*),max(rowid) FROM photo_hold WHERE released IS NULL').fetchone()
   grouping=revs['revision.grouping'] if 'revision.grouping' in revs else db.execute("SELECT max(id) FROM admin_log WHERE action IN ('dates-apply','dates-undo','homes-apply','homes-undo')").fetchone()
   purged=revs['revision.purged'] if 'revision.purged' in revs else db.execute('SELECT count(*),max(at) FROM admin_purged').fetchone()
   key=[holds,grouping,catalog,edits,purged]
   if 'revision.uploads' in revs:
    key.append(revs['revision.uploads'])
   else:
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='upload_folders'").fetchone():key.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_folders').fetchone())
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='upload_events'").fetchone():key.append(db.execute('SELECT count(*),sum(length(payload)) FROM upload_events').fetchone())
  if refresh_catalog:self.store.catalog()
  return json.dumps(key)
 @staticmethod
 def count_placements(events,published,purged):
  # A published upload retains that state even when its event is removed.
  # As in hidden_ids and catalog, hiding anywhere applies everywhere.
  hidden=set()
  removed=set()
  live=[]
  for event in events:
   hidden.update(event.get('hiddenPhotos',()))
   ids=(p['id'] for p in event['photos'])
   if event.get('deleted'):removed.update(ids)
   else:live.extend(ids)
  excluded=purged|hidden
  visible=set(live)-excluded
  placements=sum(key not in excluded for key in live)
  return dict(published=len(published),purged=len(published&purged),
              hidden=len((published-purged)&hidden),
              removed=len((published-excluded-visible)&removed),
              unlinked=len(published-excluded-visible-removed),
              other=len(visible-published),repeated=placements-len(visible),
              distinct=len(visible),totalPhotos=placements)
 def photo_counts(self):
  with opened(self.store.db,timeout=10) as db:
   events=self.locked_events(db)
   purged=self.store.purged(db)
   published=set()
   if getattr(self.store,'uploads',None):
    published={'upload-'+row[0] for row in db.execute("SELECT id FROM upload_files WHERE status='published'")}
  return self.count_placements(events,published,purged)
 def hidden_ids(self):
  """Every photo that is hidden in any event or deleted for good. Used to keep them out of public responses."""
  key=self.fingerprint()
  if key==self.cache_key:return self.cache
  with self._hidden_lock:
   key=self.fingerprint()
   if key!=self.cache_key:
    ids=set(self.store.purged())
    live=set()
    uploads=getattr(self.store,'uploads',None)
    source=uploads._events_readonly() if uploads and hasattr(uploads,'_events_readonly') else self.store.events()
    for e in source:
     ids.update(e.get('hiddenPhotos',[]))
     if not e.get('deleted'):live.update(p['id'] for p in e['photos'])
    self.live_photos=frozenset(live-ids)
    self.cache=frozenset(ids)
    self.cache_key=key
   return self.cache
 def cover_stamp(self,db,scope=None):
  # A scoped job already checks visibility in the affected events. A title
  # edit can invalidate a pending face plan, but no boxes were read from it.
  # Keep the generation that actually supplied boxes and the independent
  # name and date inputs, even on an installation without a face reader.
  if scope is None:
   people=db.execute("SELECT revision,ready,active FROM people_generation").fetchone()
  else:
   people=(db.execute("SELECT active FROM people_generation WHERE active IS NOT NULL AND ready=revision").fetchone(),
           tuple(db.execute("SELECT member,born FROM person_birthday ORDER BY member")),
           db.execute("SELECT sum(rev) FROM processing_input").fetchone(),
           db.execute("SELECT count(*),max(created) FROM person_system").fetchone())
  return (self.fingerprint(db,scope),db.execute('SELECT count(*),max(id) FROM event_cover_vote').fetchone(),
          db.execute('SELECT count(*),max(at) FROM photo_stacks').fetchone(),
          db.execute('SELECT count(*),max(id) FROM event_series_choices').fetchone(),
          db.execute("SELECT max(id) FROM admin_log WHERE action IN ('members','person-confirm','person-undo','person-reopen','person-automatic','event-cover','event-cover-undo')").fetchone(),
          db.execute("SELECT max(id) FROM training_action WHERE module='covers'").fetchone(),
          people,
          db.execute("SELECT max(id) FROM training_answer WHERE module='series' AND signal IS NOT NULL AND undone IS NULL").fetchone(),
          tuple(db.execute('SELECT photo FROM favourites ORDER BY photo')))

 def cover_review(self,request=None,offset=0):
  """Offer close calls, with the current cover first. Only the chosen event changes."""
  with contextlib.closing(self.store.connect()) as db:
   stamp=self.cover_stamp(db)
   votes=db.execute('SELECT id,event,photo,delta,actor FROM event_cover_vote ORDER BY id').fetchall()
   fav={p for p, in stamp[-1]}
   stacks=self.active_stacks(db)
  events=self.store.events()
  self.store.confirmed_names(events)
  hidden=self.hidden_ids();edits=self.store.all()
  try:from . import cover_evidence
  except ImportError:import cover_evidence
  with opened(self.store.db) as db:
   values,weights=cover_evidence.collect(self,db,events,hidden,votes,fav)
  done={e:i for _,e,i,_,_ in votes}
  def score(p):return sum(w*x for w,x in zip(weights,values[p['id']]))
  pending=[]
  for e in events:
   eid=e['id']
   if e.get('deleted'):continue
   visible={p['id']:p for p in e['photos'] if p['id'] not in hidden}
   if len(visible)<2 or done.get(eid) in visible:continue
   current=e.get('cover') if e.get('cover') in visible else next(iter(visible))
   omit=set()
   for top,others in stacks.get(eid,{}).values():
    if top in visible:
     omit.update({top,*others}-{current if current in others else top})
   options=[p for k,p in visible.items() if k!=current and k not in omit]
   if not options:continue
   options.sort(key=score,reverse=True)
   margin=score(visible[current])-score(options[0])
   if margin>.12:continue
   pending.append((margin,eid,e,[visible[current],*options[:2]]))
  pending.sort(key=lambda t:(t[0],t[1]))
  current=None;off=offset%max(1,len(pending))
  if pending:
   margin,eid,e,picks=pending[off]
   current={'event':eid,'title':edits.get(eid,{}).get('title') or e.get('title',''),'date':e['start'],
            'photos':[{'id':p['id'],'url':p.get('preview') or p.get('thumb') or p['src']} for p in picks]}
  actor=getattr(self.actor,'name','')
  undo=votes[-1][0] if votes and votes[-1][4]==actor else 0
  revision=hashlib.sha256(repr((stamp,current)).encode()).hexdigest()
  if request is None:
   return {'card':current,'answered':len(votes),'offset':off,'more':len(pending)>1,'undo':undo,'revision':revision}
  if request.get('revision')!=revision:raise FileExistsError()
  with contextlib.closing(self.store.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   if self.cover_stamp(db)!=stamp:raise FileExistsError()
   if request.get('action')=='undo':
    if not undo or request.get('undo')!=undo:raise FileExistsError()
    db.execute('DELETE FROM event_cover_vote WHERE id=?',(undo,))
    event=votes[-1][1];action='event-cover-undo'
   else:
    if request.get('action')!='pick' or not current or request.get('event')!=eid:raise FileExistsError()
    photo=request.get('photo')
    if photo not in [p['id'] for p in picks]:raise ValueError('Invalid request')
    cover_evidence.vote(db,eid,photo,picks,values,actor)
    event=eid;action='event-cover'
   db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'',?,'',?)",(now(),action,event,actor))
  return self.cover_review()

 def projection_stamp(self):
  """Fast O(1) stamp covering every input to public library, year and trip views."""
  uploads=getattr(self.store,'uploads',None)
  with _readonly_db(self.store.db) as db:
   try:
    revs=dict(db.execute("SELECT key,value FROM settings WHERE (key>='revision.' AND key<'revision/') OR key IN ('archive.folded','generation')"))
    focus_index=db.execute('SELECT active FROM people_generation WHERE ready=revision').fetchone()
    have_settings=True
   except sqlite3.OperationalError:
    focus_index=None
    revs={};have_settings=False
   if 'archive.folded' in revs:
    catalog='db:'+json.loads(revs['archive.folded'])['at']
   elif have_settings:
    with (Path(self.store.webroot)/'index.html').open('rb') as f:head=f.read(4096)
    m=re.search(rb'data-album-url="([^"]+)"',head)
    catalog=m[1].decode('utf-8') if m else archive_key(self.store.webroot,db)
   else:
    catalog=archive_key(self.store.webroot,db)
  if catalog!=self.store.catalog_key:self.store.catalog()
  required=('revision.edits','revision.holds','revision.purged','revision.grouping','revision.turns',
            'revision.focus','revision.stacks','revision.covers','revision.people','revision.settings')
  if uploads is not None:required+=('revision.uploads',)
  if not all(k in revs for k in required):return None
  fam_path=Path(self.store.webroot)/'family-settings.json'
  try:fam_st=fam_path.stat();fam_mark=(fam_st.st_mtime_ns,fam_st.st_size)
  except OSError:fam_mark=None
  world_path=Path(self.store.webroot)/'world.json'
  try:w_st=world_path.stat();world_mark=(w_st.st_mtime_ns,w_st.st_size)
  except OSError:world_mark=None
  members_mark=None
  if uploads is not None:
   try:from . import uploads as umod
   except ImportError:import uploads as umod
   members_mark=(id(umod.MEMBERS),id(umod.ALIASES))
  return (catalog,revs.get('generation'),focus_index,self.people.path,*(revs[k] for k in required),
          bool(getattr(self.store,'recognition_block',None)),fam_mark,world_mark,members_mark)
 def cached_projection_bytes(self,cache_id,builder):
  stamp=self.projection_stamp()
  if stamp is None:return json.dumps(builder(),ensure_ascii=False).encode('utf-8')
  with self._projection_lock:
   if self._projection_stamp!=stamp:
    self._projection_bytes.clear()
    self._projection_stamp=stamp
   hit=self._projection_bytes.get(cache_id)
  if hit is not None:return hit
  body=json.dumps(builder(),ensure_ascii=False).encode('utf-8')
  with self._projection_lock:
   if self._projection_stamp==stamp:
    self._projection_bytes[cache_id]=body
  return body
 def public_year(self,events):
  hidden=self.hidden_ids();out=[]
  self.store.confirmed_names(events)
  with contextlib.closing(self.store.connect()) as db:
   try:from . import cover_evidence
   except ImportError:import cover_evidence
   stacks=self.active_stacks(db);focus=self.focus_points(db)
   unpinned={p['id']:p for e in events if not e.get('deleted') for p in e['photos']
             if p['id'] not in hidden and p['id'] not in focus and not p.get('focus')}
   turns=photo_turns.choices(db)
   focus={**cover_evidence.crop_points(self.people,db,unpinned,turns),**focus}
   selected=dict(db.execute('SELECT event,photo FROM automatic_cover UNION ALL SELECT event,photo FROM event_cover_vote'))
  for e in events:
   if e.get('deleted'):
    out.append({'id':e['id'],'deleted':True,'photos':[]})
    continue
   # `focus`: where a crop of the photo should stay, so that cards and tiles keep the faces.
   e=dict(e);e['photos']=[({**p,'focus':focus[p['id']]} if p['id'] in focus else p) for p in e['photos'] if p['id'] not in hidden]
   if turns:e['photos']=[photo_turns.display(p,turns.get(p['id'])) for p in e['photos']]
   e.pop('stacks',None)
   e.pop('titleRecipe',None)
   if not e['photos']:
    # An empty event has no editable frames. Keep the saved choice for release.
    e['cover']=None
    e.pop('hiddenPhotos',None)
    out.append(e)
    continue
   visible={p['id'] for p in e['photos']}
   if e['id'] in stacks:
    e['stacks']=[]
    for ident,(shown,others) in stacks[e['id']].items():
     frames=[i for i in (shown,*others) if i in visible]
     if len(frames)>1:e['stacks'].append({'id':ident,'cover':frames[0],'alternate':frames[1],'photos':frames})
   if e['id'] in selected:e['cover']=selected[e['id']]
   if e.get('cover') not in visible:e['cover']=e['photos'][0]['id']
   out.append(e)
  return out
 def entries(self):
  """Hidden photos not yet deleted for good: {photo id: (event, photo)}; a photo hidden in several events is listed once, preferring a live event."""
  purged=self.store.purged();found={}
  for e in sorted(self.store.events(),key=lambda e:bool(e.get('deleted'))):
   hidden=set(e.get('hiddenPhotos',[]))
   for p in e['photos']:
    if p['id'] in hidden and p['id'] not in purged and p['id'] not in found:found[p['id']]=(e,p)
  return found
 def listing(self):
  edits=self.store.all();years={}
  for photo_id,(e,p) in self.entries().items():
   edit=edits.get(e['id'],{});year=years.setdefault((e.get('start') or p.get('date',''))[:4] or 'unknown',{})
   ev=year.setdefault(e['id'],{'id':e['id'],'title':edit.get('title') or e.get('title',''),'place':edit.get('place') or e.get('place',''),'start':e.get('start',''),'end':e.get('end',''),'deleted':bool(e.get('deleted')),'photos':[]})
   ev['photos'].append({'id':photo_id,'kind':'upload' if photo_id.startswith('upload-') else 'album','date':p.get('date',''),'thumb':f'/api/admin/media/{photo_id}/thumb','preview':f'/api/admin/media/{photo_id}/preview'})
  # Why each photo is hidden: its active holds, read only. Photos hidden before holds existed get [].
  with contextlib.closing(self.store.connect()) as db:
   try:active=db.execute('SELECT photo,reason,source,at FROM photo_hold WHERE released IS NULL ORDER BY at').fetchall()
   except sqlite3.OperationalError:active=[]
  holds={}
  for photo,reason,source,at in active:holds.setdefault(photo,[]).append({'reason':reason,'source':source,'at':at})
  for year in years.values():
   for ev in year.values():
    ev['photos'].sort(key=lambda p:p['date'])
    for p in ev['photos']:p['holds']=holds.get(p['id'],[]);p['reasons']=sorted({h['reason'] for h in p['holds']})
  with contextlib.closing(self.store.connect()) as db:
   log=[dict(zip(('at','action','photo','event','kind','admin'),r)) for r in db.execute('SELECT at,action,photo,event,kind,admin FROM admin_log ORDER BY id DESC LIMIT 200')]
   pending=db.execute("SELECT count(*) FROM admin_purged WHERE kind='album'").fetchone()[0]
  titles={e['id']:edits.get(e['id'],{}).get('title') or e.get('title','') for e in self.store.events()}
  for entry in log:entry['eventTitle']=titles.get(entry['event'],'')
  return {'years':[{'year':y,'photos':sum(len(e['photos']) for e in years[y].values()),'events':sorted(years[y].values(),key=lambda e:e['start'],reverse=True)} for y in sorted(years,reverse=True)],'total':sum(len(e['photos']) for y in years.values() for e in y.values()),'albumDeletionsPending':pending,'removedEvents':self.removed_events(),'log':log}
 def removed_events(self):
  """Events removed whole whose photos are in no live event. Events folded into a week or trip group are not listed: their photos live on there."""
  events=self.store.events();edits=self.store.all();purged=self.store.purged()
  live={p['id'] for e in events if not e.get('deleted') for p in e['photos']};out=[]
  for e in events:
   if not e.get('deleted'):continue
   left=[p for p in e['photos'] if p['id'] not in live and p['id'] not in purged]
   if left:
    edit=edits.get(e['id'],{});out.append({'id':e['id'],'title':edit.get('title') or e.get('title',''),'place':edit.get('place') or e.get('place',''),'start':e.get('start',''),'end':e.get('end',''),'photos':len(left)})
  return sorted(out,key=lambda e:e['start'],reverse=True)
 def restore_removed_event(self,event_id,confirm):
  """Put a removed event back in the album. Photos hidden inside it stay hidden."""
  if not isinstance(event_id,str) or not any(e['id']==event_id for e in self.removed_events()):raise LookupError('This event is no longer removed. Refresh the page.')
  if confirm!=event_id:raise ValueError('Confirm restoring the event')
  self.store.save(event_id,{'deleted':False,'revision':self.store.all().get(event_id,{}).get('revision',0)},admin=True)
  self.log('restore-removed-event','',event_id,'event')
  return {'ok':True,'event':event_id}
 def find(self,photo):
  if not isinstance(photo,str) or not PHOTO_ID.fullmatch(photo):raise LookupError('Photo not found')
  found=self.entries().get(photo)
  if not found:raise LookupError('This photo is no longer hidden, or was deleted. Refresh the page.')
  return found
 def set_hidden(self,photo,hide_where):
  """Remove `photo` from hiddenPhotos everywhere, except events listed in hide_where where it is kept/added."""
  if not hide_where:return self.unhide({photo},cleanup=True)
  edits=self.store.all()
  for e in self.store.events():
   hidden=list(e.get('hiddenPhotos',[]));want=e['id'] in hide_where
   if want and photo not in hidden:hidden.append(photo)
   elif not want and photo in hidden:hidden.remove(photo)
   else:continue
   self.store.save(e['id'],{'hiddenPhotos':hidden,'revision':edits.get(e['id'],{}).get('revision',0)},admin=True)
 def locked_events(self,db):
  # Quality scores may land while reading a large album. Discard that
  # snapshot and retry outside the write transaction, with a firm bound.
  for _ in range(4):
   version=db.execute('PRAGMA data_version').fetchone()
   events=self.store.events()
   db.execute('BEGIN IMMEDIATE')
   if db.execute('PRAGMA data_version').fetchone()==version:return events
   db.rollback()
  raise FileExistsError
 def unhide(self,photos,*,cleanup=False):
  """Explicit admin restore clears every reason and projection together."""
  with self.import_review_lock,opened(self.store.db,timeout=10) as db:
   events=self.locked_events(db)
   # Deleted uploads leave stale ids in event edits. Only the purge path may tidy them.
   if not cleanup and photos&self.store.purged(db):raise FileExistsError
   if getattr(self.store,'uploads',None):
    db.executemany('DELETE FROM import_hidden WHERE photo=?',((i,) for i in photos))
   actor=getattr(self.actor,'name','') or ''
   if not cleanup:
    try:from . import filter_holds
    except ImportError:import filter_holds
    for module,photo in filter_holds.active(db):
     if photo in photos:filter_holds.mark_return(db,module,[photo],actor)
    db.executemany("UPDATE review_items SET state='kept',admin=?,decided_at=? WHERE source=? AND photo=? AND state='open'",
                   ((actor,now(),privacy_scan.SOURCE,i) for i in photos))
   self.decide_holds(db,events,None,set(),photos,actor)
 def restore(self,photo):
  e,p=self.find(photo);self.unhide({photo});self.log('restore',photo,e['id'],'upload' if photo.startswith('upload-') else 'album')
  return {'ok':True,'photo':photo,'event':e['id']}
 def restore_event(self,event_id,confirm):
  """Return every photo the admin page lists under one event."""
  if not isinstance(event_id,str) or not event_id:raise LookupError('Event not found')
  if confirm!=event_id:raise ValueError('Confirm returning all photos of the event')
  photos={pid for pid,(e,p) in self.entries().items() if e['id']==event_id}
  if not photos:raise LookupError('This event has no hidden photos any more. Refresh the page.')
  self.unhide(photos)
  for photo in sorted(photos):self.log('restore',photo,event_id,'upload' if photo.startswith('upload-') else 'album')
  return {'ok':True,'event':event_id,'restored':len(photos)}
 def _delete_photos(self,requested,*,single=False):
  uploads=getattr(self.store,'uploads',None)
  if any(i.startswith('upload-') for i in requested) and not uploads:raise ValueError('Uploaded photos are unavailable')
  upload_guard=uploads.lock if uploads and hasattr(uploads,'lock') else contextlib.nullcontext()
  unlink_ids=[]
  with self.import_review_lock,self.people.lock,upload_guard:
   events=self.store.events();purged=self.store.purged();found={}
   for e in sorted(events,key=lambda e:bool(e.get('deleted'))):
    hidden=set(e.get('hiddenPhotos',[]))
    for p in e['photos']:
     if p['id'] in hidden and p['id'] not in purged and p['id'] not in found:found[p['id']]=(e,p)
   chosen=[(i,found[i]) for i in requested if i in found]
   if not chosen:
    raise LookupError('This photo is no longer hidden, or was deleted. Refresh the page.' if single else 'These photos are no longer hidden, or were deleted. Refresh the page.')
   ids=[i for i,_ in chosen];wanted=set(ids);hash_drops=[]
   with contextlib.closing(self.store.connect()) as db:
    if _writable_db(self.store.db):db.execute('PRAGMA synchronous=FULL')
    with db:
     self.people.erase_many(db,ids)
     self.store.release(db,wanted,None)
     try:from . import processing
     except ImportError:import processing
     processing.invalidate(db,wanted)
     rows=[(i,) for i in ids]
     db.executemany("UPDATE review_items SET state='gone' WHERE photo=? AND state='open'",rows)
     db.executemany('DELETE FROM event_cover_vote WHERE photo=?',rows)
     db.executemany('DELETE FROM automatic_cover WHERE photo=?',rows)
     db.executemany('DELETE FROM cover_tone WHERE photo=?',rows)
     db.executemany('DELETE FROM cover_examples WHERE EXISTS (SELECT 1 FROM json_each(choices) WHERE key=?)',rows)
     stamp=now();actor=getattr(self.actor,'name','') or ''
     db.executemany('INSERT OR REPLACE INTO admin_purged VALUES(?,?,?,?)',
                    [(i,e['id'],'upload' if i.startswith('upload-') else 'album',stamp) for i,(e,_) in chosen])
     db.executemany('DELETE FROM favourites WHERE photo=?',rows)
     db.executemany('DELETE FROM photo_focus WHERE photo=?',rows)
     db.executemany('DELETE FROM settings WHERE key=?',[(photo_turns.PREFIX+i,) for i in ids])
     # Uploaded photos: records and timeline copies go in this same transaction; files unlink after commit.
     # Album (archive) photos: copies inside uploaded events go now; the photo stays hidden in its archive event.
     if uploads and hasattr(uploads,'remove_photos_db'):
      _,unlink_ids,hash_drops=uploads.remove_photos_db(db,ids)
      db.executemany('DELETE FROM import_hidden WHERE photo=?',rows)
     elif uploads and hasattr(uploads,'remove_photo'):
      for i in ids:uploads.remove_photo(i)
     still_holds=self.store.active_holds(db)
     timeline_photos={};timeline_hidden={}
     if uploads and hasattr(uploads,'load_base'):
      base_map={e['id']:dict(e,photos=list(e['photos']),hiddenPhotos=list(e.get('hiddenPhotos',[]))) for e in uploads.load_base(db)}
      for tid,raw in db.execute('SELECT id,payload FROM upload_timeline'):
       te=json.loads(raw);timeline_photos[tid]={p['id'] for p in te['photos']};timeline_hidden[tid]=list(te.get('hiddenPhotos',[]))
       if tid in base_map:
        base_map[tid]['photos']=base_map[tid]['photos']+te['photos']
        base_map[tid]['hiddenPhotos']=list(dict.fromkeys(base_map[tid]['hiddenPhotos']+timeline_hidden[tid]))
       else:base_map[tid]=te
      try:from . import date_edits
      except ImportError:import date_edits
      date_edits.project(db,base_map)
      after_photos={eid:{p['id'] for p in ev['photos']} for eid,ev in base_map.items()}
      row_hidden_map={eid:list(ev.get('hiddenPhotos',[])) for eid,ev in base_map.items()}
     else:
      after_photos={ev['id']:{p['id'] for p in ev['photos']} for ev in events}
      row_hidden_map={ev['id']:list(ev.get('hiddenPhotos',[])) for ev in self.store.base_events}
     saved_edits={eid:(json.loads(raw),rev) for eid,raw,rev in db.execute('SELECT id,payload,revision FROM edits')}
     for eid,rem_photos in after_photos.items():
      edit,rev=saved_edits.get(eid,({},0))
      still_here=rem_photos&wanted
      base_tl=row_hidden_map.get(eid,[])
      if 'hiddenPhotos' in edit:
       cur_h=list(dict.fromkeys(list(edit['hiddenPhotos'])+([h for h in base_tl if h in rem_photos] if uploads else [])))
      else:cur_h=list(base_tl)
      extra_holds=(still_holds&rem_photos)-set(cur_h)
      if extra_holds:cur_h=cur_h+sorted(extra_holds)
      new_h=[h for h in cur_h if h not in (wanted-still_here)]
      for p in sorted(still_here):
       if p not in new_h:new_h.append(p)
      if new_h!=cur_h:
       edit['hiddenPhotos']=new_h
       db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(eid,json.dumps(edit,ensure_ascii=False),rev+1,stamp))
     db.executemany('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                    [(stamp,'delete',i,e['id'],'upload' if i.startswith('upload-') else 'album',actor) for i,(e,_) in chosen])
    if uploads and getattr(uploads,'match_hashes',None) is not None:
     with upload_guard:
      if uploads.match_hashes is not None:
       for slot,key in hash_drops:uploads.match_hashes[slot].pop(key,None)
   self.cache_key=None
  if unlink_ids and uploads:
   keeper=getattr(self.store,'backup',None)
   if keeper and hasattr(keeper,'unlink_or_defer'):keeper.unlink_or_defer(uploads,unlink_ids)
   elif hasattr(uploads,'unlink_deleted_files'):uploads.unlink_deleted_files(unlink_ids)
  # The deletion is durable. A disposable cache must not turn it into a failed request.
  with contextlib.suppress(sqlite3.Error,OSError,ValueError,ImportError):
   if Path(str(self.store.db)+'.screening.sqlite3').exists():
    try:from . import document_scores
    except ImportError:import document_scores
    cache=document_scores.Cache(self.store.db)
    for i in ids:cache.erase(i)
  return chosen
 def delete(self,photo,confirm):
  self.find(photo)
  if confirm!=photo:raise ValueError('Confirm deleting this photo')
  kind='upload' if photo.startswith('upload-') else 'album'
  (i,(e,_)),=self._delete_photos([photo],single=True)
  return {'ok':True,'photo':i,'event':e['id'],'kind':kind,'filesKept':kind=='album'}
 def pick(self,photos):
  """The listed photos that are still hidden and not deleted for good; a bad list is an error, stale ids are skipped."""
  if not isinstance(photos,list) or not photos or len(photos)>2000 or len(set(map(str,photos)))!=len(photos) or any(not isinstance(i,str) or not PHOTO_ID.fullmatch(i) for i in photos):raise ValueError('Invalid photo list')
  found=self.entries();return [(i,found[i]) for i in photos if i in found]
 def restore_many(self,photos):
  """Return several hidden photos to the album at once."""
  chosen=self.pick(photos)
  if not chosen:raise LookupError('These photos are no longer hidden, or were deleted. Refresh the page.')
  self.unhide({i for i,_ in chosen})
  for i,(e,p) in chosen:self.log('restore',i,e['id'],'upload' if i.startswith('upload-') else 'album')
  return {'ok':True,'restored':len(chosen),'skipped':len(photos)-len(chosen)}
 def delete_many(self,photos,confirm):
  """Delete several hidden photos for good; `confirm` must be the number of photos sent."""
  if not isinstance(photos,list) or not photos or len(photos)>2000 or len(set(map(str,photos)))!=len(photos) or any(not isinstance(i,str) or not PHOTO_ID.fullmatch(i) for i in photos):raise ValueError('Invalid photo list')
  if type(confirm) is not int or confirm!=len(photos):raise ValueError('Confirm deleting the selected photos')
  done=self._delete_photos(photos,single=False)
  return {'ok':True,'deleted':len(done),'filesKept':sum(not i.startswith('upload-') for i,_ in done),'skipped':len(photos)-len(done)}
 def hide(self,photos):
  """Hide every photo in `photos` in each event that holds it, with one save per event."""
  edits=self.store.all()
  for e in self.store.events():
   hidden=list(e.get('hiddenPhotos',[]));add=sorted((photos&{p['id'] for p in e['photos']})-set(hidden))
   if add:self.store.save(e['id'],{'hiddenPhotos':hidden+add,'revision':edits.get(e['id'],{}).get('revision',0)},admin=True)
 def decide_holds(self,db,events,reason,hide,keep,who):
  """Write the reasons and the existing event projection in the same transaction."""
  before=self.store.active_holds(db)
  for event in events:before.update(event.get('hiddenPhotos',[]))
  if hide:self.store.hold(db,hide,reason,who)
  released=self.store.release(db,keep,reason)
  # Explicit restore also clears old hides carried by the archive or an event move.
  back=(keep if reason is None else released)&before
  added=hide-before
  if added or back:
   for event in events:
    old=set(event.get('hiddenPhotos',[]))
    new=(old-back)|added.intersection(p['id'] for p in event['photos'])
    if new==old:continue
    key=event['id']
    row=db.execute('SELECT payload,revision FROM edits WHERE id=?',(key,)).fetchone()
    edit,rev=(json.loads(row[0]),row[1]) if row else ({},0)
    edit['hiddenPhotos']=[i for i in event.get('hiddenPhotos',[]) if i in new]+sorted(new-old)
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(key,json.dumps(edit),rev+1,now()))
   if back and getattr(self.store,'uploads',None):
    for key,payload in db.execute('SELECT id,payload FROM upload_timeline').fetchall():
     event=json.loads(payload)
     if back.intersection(event.get('hiddenPhotos',[])):
      event['hiddenPhotos']=sorted(set(event['hiddenPhotos'])-back)
      db.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(event),key))
  return added,back,len((keep&before)-back)
 def review_index(self,events=None):
  """{photo id: (event, photo, hidden now)} for every photo not deleted for good, preferring an event that is still in the album."""
  purged=self.store.purged();found={}
  for e in sorted(self.store.events() if events is None else events,key=lambda e:bool(e.get('deleted'))):
   hidden=set(e.get('hiddenPhotos',[]))
   for p in e['photos']:
    if p['id'] not in purged and p['id'] not in found:found[p['id']]=(e,p,p['id'] in hidden)
  return found
 def review(self):
  with self.import_review_lock:return self._review()
 def _review(self):
  """Open proposals, by kind, strongest first. A proposal whose photo no longer exists is closed quietly."""
  index=self.review_index();edits=self.store.all();kinds={k:{'total':0,'items':[]} for k in REVIEW_KINDS};gone=[]
  with contextlib.closing(self.store.connect()) as db:rows=db.execute("SELECT id,kind,photo,score,source FROM review_items WHERE state='open' ORDER BY (source=?) DESC,score DESC,id",(privacy_scan.SOURCE,)).fetchall()
  for ident,kind,photo,score,source in rows:
   if photo not in index or kind not in kinds:gone.append((now(),ident));continue
   e,p,hidden=index[photo];kinds[kind]['total']+=1
   if len(kinds[kind]['items'])<REVIEW_PAGE:
    shown=lambda size:f'/api/admin/media/{photo}/{size}' if hidden else p.get(size) or p['src']
    kinds[kind]['items'].append({'photo':photo,'score':None if source in ('local-privacy-v1',privacy_scan.SOURCE) else round(score,3),**({'scan':ident} if source==privacy_scan.SOURCE else {}),'hidden':hidden,'date':p.get('date',''),'event':e['id'],'eventTitle':edits.get(e['id'],{}).get('title') or e.get('title',''),'thumb':shown('thumb'),'preview':shown('preview')})
  if gone:
   with contextlib.closing(self.store.connect()) as db,db:db.executemany("UPDATE review_items SET state='gone',decided_at=? WHERE id=?",gone)
  return {'kinds':kinds,'page':REVIEW_PAGE}
 def review_decide(self,kind,photos,action,scans=None):
  with self.import_review_lock:return self._review_decide(kind,photos,action,scans)
 def _review_decide(self,kind,photos,action,scans):
  """Keep clears only this check. Explicit restore is a separate action."""
  if kind not in REVIEW_KINDS or action not in ('hide','keep'):raise ValueError('Invalid review decision')
  if not isinstance(photos,list) or not photos or len(photos)>2000 or len(set(map(str,photos)))!=len(photos) or any(not isinstance(i,str) or not PHOTO_ID.fullmatch(i) for i in photos):raise ValueError('Invalid photo list')
  with opened(self.store.db,timeout=10) as db:
   events=self.locked_events(db)
   index=self.review_index(events)
   pending={i for i, in db.execute("SELECT photo FROM review_items WHERE kind=? AND state='open'",(kind,))}
   chosen=set(photos)&pending&index.keys()
   if kind=='sensitive':
    # A decision from a tab opened before a fresh scan cannot clear its holds.
    required={i:n for i,n in db.execute("SELECT photo,id FROM review_items WHERE kind='sensitive' AND state='open' AND source=?",(privacy_scan.SOURCE,)) if i in chosen}
    if required!=(scans if scans is not None else {}):raise FileExistsError
   if not chosen:raise LookupError('These photos are no longer waiting for review. Refresh the page.')
   who=getattr(self.actor,'name','') or ''
   reason={'document':'documents','sensitive':'nudity'}[kind]
   hide=chosen if action=='hide' else set()
   added,back,still=self.decide_holds(db,events,reason,hide,chosen-hide,who)
   if hide and getattr(self.store,'uploads',None):
    # A specific hide replaces the batch receipt for just this photo.
    db.executemany('DELETE FROM import_hidden WHERE photo=?',((i,) for i in hide))
    self.store.release(db,hide,'import')
   stamp=now()
   db.executemany("UPDATE review_items SET state=?,decided_at=?,admin=? WHERE kind=? AND photo=? AND state='open'",
                  [('hidden' if hide else 'kept',stamp,who,kind,i) for i in chosen])
   db.executemany('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                  [(stamp,'review-'+action,i,index[i][0]['id'],kind,who) for i in photos if i in chosen])
  return {'ok':True,'decided':len(chosen),'changed':len(added|back),'stillHidden':still,'skipped':len(photos)-len(chosen)}
 # --- the inbox: what waits for an administrator ----------------------------------------------------------------
 def album_index(self):
  """{photo id: (event, photo, hidden)} for the photos of events that are in the album."""
  hidden=self.hidden_ids();index={}
  for e in self.store.events():
   if e.get('deleted'):continue
   for p in e['photos']:index.setdefault(p['id'],(e,p,p['id'] in hidden))
  return index
 # --- favourites: a heart on a photo, one list for the whole family ------------------------------------------
 def focus_points(self,db):
  """{photo id: [x, y]}: where crops should stay, read again only when the table changed."""
  key=db.execute('SELECT count(*),coalesce(max(rowid),0),coalesce(sum(x+y),0) FROM photo_focus').fetchone()
  if getattr(self,'focus_cache',(None,))[0]!=key:self.focus_cache=(key,{p:[round(x,3),round(y,3)] for p,x,y in db.execute('SELECT photo,x,y FROM photo_focus')})
  return self.focus_cache[1]
 def favourites(self):
  """{photo id: year of its event} for the hearts on photos the album shows. A heart on a photo that was hidden or
  whose event was removed is kept but not listed, so it is back when the photo is."""
  with contextlib.closing(self.store.connect()) as db:marked=[r[0] for r in db.execute('SELECT photo FROM favourites ORDER BY at')]
  key=json.dumps([marked,self.fingerprint()])
  if not self.favourite_cache or self.favourite_cache[0]!=key:
   index=self.album_index() if marked else {}
   self.favourite_cache=(key,{i:index[i][0]['start'][:4] or 'unknown' for i in marked if i in index and not index[i][2]})
  return self.favourite_cache[1]
 def favourite(self,payload):
  """Put a heart on a photo the album shows, or take it off."""
  photo,on=payload.get('photo'),payload.get('on')
  if not isinstance(photo,str) or not 0<len(photo)<=200 or not isinstance(on,bool):raise ValueError('Invalid photo ID')
  if on:
   found=self.album_index().get(photo)
   if not found or found[2]:raise LookupError('Photo not found')
   with contextlib.closing(self.store.connect()) as db,db:db.execute('INSERT OR IGNORE INTO favourites VALUES(?,?)',(photo,now()))
  else:
   with contextlib.closing(self.store.connect()) as db,db:db.execute('DELETE FROM favourites WHERE photo=?',(photo,))
  return {'photo':photo,'on':on,'photos':self.favourites()}
 # --- downloads: photos as files, for printing; only what the album shows ----------------------------------------
 @staticmethod
 def download_stamp(p):
  """(file name without extension, time) from the capture time: 2024-06-01_10-00-00."""
  d=re.sub('[^0-9]','',str(p.get('date','')))
  try:stamp=datetime.datetime(int(d[:4]),int(d[4:6]),int(d[6:8]),*(int(d[k:k+2]) for k in (8,10,12) if len(d)>=14))
  except ValueError:return 'photo',(1980,1,1,0,0,0)
  return stamp.strftime('%Y-%m-%d_%H-%M-%S' if len(d)>=14 else '%Y-%m-%d'),stamp.timetuple()[:6]
 def download_photo(self,photo):
  found=self.album_index().get(photo)
  if not found or found[2]:raise LookupError('Photo not found')
  return self.download_stamp(found[1])[0]+'.jpg',print_copy(self.print_file(found[1]))
 def print_file(self,p):
  """The best file a photo can be printed from: the original as it was uploaded when the album kept it, else the album's largest copy."""
  match=re.fullmatch('/api/upload-media/([a-f0-9]{32})/full',p['src']);uploads=getattr(self.store,'uploads',None)
  return (match and uploads and uploads.original(match[1])) or self.file_of(p,'full')
 def download_prepare(self,payload):
  """Remembers a list of photos for a few minutes and answers with the address their archive is fetched from."""
  photos,title=payload.get('photos'),payload.get('title','')
  if not isinstance(photos,list) or not photos or not isinstance(title,str) or len(title)>300 or not all(isinstance(i,str) and 0<len(i)<=200 for i in photos):raise ValueError('Invalid request')
  if len(photos)>DOWNLOAD_LIMIT:raise ValueError('Too many photos for one download')
  index=self.album_index();ids=[i for i in dict.fromkeys(photos) if i in index and not index[i][2]];size=0
  for i in list(ids):
   try:
    file=self.print_file(index[i][1]);size+=file.stat().st_size*(1 if file.suffix=='.jpg' else 3)   # another format grows when it is redrawn as a JPEG
   except (LookupError,OSError):ids.remove(i)
  if not ids:raise LookupError('Photo not found')
  if size>DOWNLOAD_BYTES:raise ValueError('Too many photos for one download')
  token=secrets.token_urlsafe(18);clock=time.time()
  with self.download_lock:
   self.downloads={k:v for k,v in self.downloads.items() if v[0]>clock}
   while len(self.downloads)>=DOWNLOAD_PENDING:self.downloads.pop(next(iter(self.downloads)))
   self.downloads[token]=(clock+DOWNLOAD_MINUTES*60,ids,archive_title(title))
  return {'url':'/api/download/'+token,'photos':len(ids),'bytes':size}
 def download_files(self,token):
  """(archive name, the files of a prepared download). A photo hidden since it was prepared is left out."""
  with self.download_lock:entry=self.downloads.get(token)
  if not entry or entry[0]<time.time():raise LookupError('This download is no longer available. Start it again')
  def files():
   index=self.album_index();used={};room=DOWNLOAD_ROOM;left=0
   for i in entry[1]:
    found=index.get(i)
    if not found or found[2]:continue
    try:data=print_copy(self.print_file(found[1]))
    except (LookupError,OSError):continue
    if len(data)+1024>room:left+=1;continue
    room-=len(data)+1024
    name,stamp=self.download_stamp(found[1]);used[name]=used.get(name,0)+1
    yield (name if used[name]==1 else f'{name}_{used[name]}')+'.jpg',data,stamp
   if left:yield 'NOT-ALL-PHOTOS.txt',f'{left} photos did not fit into this archive. Download them as a second, smaller set.\n'.encode(),time.gmtime()[:6]
  return entry[2],files()
 def held_key(self):
  """Changes whenever something that the sorting of held uploads depends on changes."""
  with contextlib.closing(self.store.uploads.connect()) as con:state=[tuple(r) for r in con.execute('SELECT status,count(*) FROM upload_files GROUP BY status ORDER BY status')]
  with contextlib.closing(self.store.connect()) as db:state+=[tuple(db.execute('SELECT count(*),max(at) FROM photo_stacks').fetchone()),tuple(db.execute('SELECT count(*) FROM event_series_choices').fetchone())]
  return json.dumps([state,self.fingerprint()])
 def held_sorted(self,fresh=False):
  """Uploads held back at upload time, sorted into copies, frames of a moment the album shows, and unsure ones
  (UploadStore.held). A frame whose album photo sits in a stack that an administrator ended is unsure: adding it would
  put a new tile into a group the family has already decided. Remembered until uploads, hidden photos, stacks or
  series decisions change; None without uploads."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:return None
  if uploads.screening:return uploads.held({})
  key=self.held_key()
  if fresh or not self.held_cache or self.held_cache[0]!=key:
   items=uploads.held(self.album_index())
   with contextlib.closing(self.store.connect()) as db:
    live={i for stacks in self.active_stacks(db).values() for i in stacks}
    ended={p for i,c,a,m in db.execute('SELECT id,cover,alternate,members FROM photo_stacks').fetchall() if i not in live for p in (json.loads(m) if m else (c,a))}
   for item in items:
    if item['group']=='frame' and item['twin'] in ended:item['group']='unsure'
   self.held_cache=(key,items)
  return self.held_cache[1]
 def held_for_review(self,fresh=False):
  # Keep the original similarity result for the comparison, but never let
  # an upload flagged as a document go through a bulk frame/copy action.
  rows=self.held_sorted(fresh)
  if rows is None:return None
  return [{**i,'group':'unsure'} if i['status']=='document' else i for i in rows]
 def optional_tools(self):
  """Configuration only. Do not start a helper, read images, or report a quality estimate."""
  people='off'
  if self.people.available():
   try:
    with opened(self.people.path.resolve().as_uri()+'?mode=ro',uri=True) as db:
     people='indexed' if db.execute('SELECT 1 FROM face LIMIT 1').fetchone() else 'empty'
   except (sqlite3.Error,OSError):people='unavailable'
  gate=getattr(getattr(self.store,'uploads',None),'screening',None)
  screening='off'
  if gate:
   base=all((gate.root/item).is_file() for item in (gate.python,'privacy_worker.py','clip/vision_model.onnx'))
   prompts=(gate.root/'clip/prompts.f32').is_file() or ((gate.root/'clip/text_model.onnx').is_file() and (gate.root/'clip/tokenizer.json').is_file())
   screening='configured' if base and prompts else 'incomplete'
  return {'people':people,'screening':screening}
 def inbox(self,*,session=False):
  """How much waits for an administrator: open proposals of the checks, and held uploads by kind. For the strip at the
  top of the admin page and the mark on its link in the album."""
  with contextlib.closing(self.store.connect()) as db:review=db.execute("SELECT count(*) FROM review_items WHERE state='open'").fetchone()[0]
  held={'copy':0,'frame':0,'unsure':0}
  for item in self.held_for_review() or []:held[item['group']]+=1
  result={'review':review,'held':held,'total':review+sum(held.values())}
  with opened(self.store.db,timeout=10) as db:
   waiting=db.execute('''SELECT count(*) FROM training_question q JOIN training_round r ON q.round=r.id
    WHERE r.closed IS NULL AND NOT EXISTS(SELECT 1 FROM training_answer a WHERE a.question=q.id AND a.undone IS NULL)''').fetchone()[0]
  if waiting:result['training']=waiting;result['total']+=waiting
  if getattr(self.store,'uploads',None):
   try:from . import trip_questions
   except ImportError:import trip_questions
   try:
    with opened(self.store.db,timeout=10) as db:
     trips=trip_questions.cached_count(db) if session else trip_questions.questions(self,db,count=True)['total']
    if trips:result['tripQuestions']=trips;result['total']+=trips
   except (FileExistsError,ValueError,sqlite3.OperationalError):
    # A busy or changing album must not prevent signing in.
    result['tripQuestionsUnavailable']=True
  keeper=getattr(self.store,'backup',None)
  if keeper and keeper.folder():
   last=keeper.read('backup.last')
   if keeper.stalled() or (last and not last.get('ok')):
    result['backupFailed']=True;result['total']+=1
  if self.people.available():
   try:
    state=self.people.state('start')
    guided=state['checks'] if state['view']=='checks' else state['guided']
    if state['view']=='checks':result['peopleChecks']=guided['total']-guided['done']
    result['people']=guided['remaining']
    result['peopleReady']=guided['ready']
    result['total']+=result['people']
   except (sqlite3.Error,OSError,ValueError):pass
  return result
 @staticmethod
 def held_ticket(unsure):
  return hashlib.sha256(json.dumps([(i['id'],i['status']) for i in unsure]).encode()).hexdigest()
 def current_matches(self,rows,index):
  """The import retained only three neighbours, which can disappear.
  Recheck unresolved look-alikes against visible, fingerprinted photos.
  The result is a comparison only. Never promote it to a bulk action."""
  missing=[i['id'] for i in rows if i['status']=='similar' and (i['twin'] not in index or index[i['twin']][2])]
  if not missing:return {},0
  key=(self.held_key(),tuple(missing))
  cache=getattr(self,'match_cache',None)
  if cache and cache[0]==key:return cache[1]
  try:from .uploads import similarity
  except ImportError:from uploads import similarity
  # The import allows eight differing hash bits. With nine disjoint
  # pieces at least one must match exactly. Only compare those pairs.
  def bands(bits):
   for j in range(9):yield (j,(bits>>(7*j))&(255 if j==8 else 127))
  seen=set();matches={};queries={};buckets={}
  with contextlib.closing(self.store.uploads.connect()) as db:
   for ident in missing:
    row=db.execute("SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=? AND status='similar'",(ident,)).fetchone()
    if not row or not row[0]:continue
    fp=json.loads(row[0]);bits=int(fp['hash'],16)
    queries[ident]=(bits,fp)
    for part in bands(bits):buckets.setdefault(part,[]).append(ident)
   rows=db.execute("""SELECT id,json_extract(payload,'$.hash'),payload FROM photo_fingerprints
    UNION ALL SELECT 'upload-'||id,json_extract(payload,'$.fingerprint.hash'),json_extract(payload,'$.fingerprint')
    FROM upload_files WHERE status='published'""")
   for other,h,body in rows:
    if not h or other not in index or index[other][2]:continue
    seen.add(other)
    bits=int(h,16);candidate=None
    for ident in {i for part in bands(bits) for i in buckets.get(part,())}:
     code,q=queries[ident]
     if (bits^code).bit_count()>8:continue
     if candidate is None:candidate=json.loads(body)
     score=similarity(q,candidate)
     if score is not None and (ident not in matches or score<matches[ident][0]):matches[ident]=(score,other)
  result=({k:p for k,(_,p) in matches.items()},len(seen))
  self.match_cache=key,result
  return result

 def import_history(self,limit=None,offset=0):
  uploads=getattr(self.store,'uploads',None)
  if not uploads:
   return {'imports':[]} if limit is None else {'imports':[],'total':0,'hasMore':False,'nextOffset':0}
  members=self.store.site_settings()['members']
  where="published=1 AND json_type(payload,'$.import')='object' AND NOT coalesce(json_extract(payload,'$.discarded'),0)"
  with opened(self.store.db,timeout=10) as db:
   runs=uploads.dispatch.recent(db)
   if limit is None:
    undo=dict(db.execute("SELECT DISTINCT batch,token FROM import_hidden"))
    counts=dict(db.execute("SELECT batch,count(*) FROM upload_files WHERE status='published' GROUP BY batch"))
    rows=db.execute("SELECT id,created,json_extract(payload,'$.import') FROM upload_batches WHERE "+where+" ORDER BY created DESC,id").fetchall()
    return {**({'background':runs} if runs else {}),'imports':[{'batch':b,'created':at,'sender':uploads.import_sender(json.loads(spec),members),
                        'photos':counts.get(b,0),'undo':undo.get(b)} for b,at,spec in rows]}
   total=db.execute("SELECT count(*) FROM upload_batches WHERE "+where).fetchone()[0]
   rows=db.execute("SELECT id,created,json_extract(payload,'$.import') FROM upload_batches WHERE "+where+" ORDER BY created DESC,id LIMIT ? OFFSET ?",(limit,offset)).fetchall()
   batch_ids=[b for b,_,_ in rows]
   if batch_ids:
    encoded=json.dumps(batch_ids)
    undo=dict(db.execute("SELECT DISTINCT batch,token FROM import_hidden WHERE batch IN (SELECT value FROM json_each(?))",(encoded,)))
    counts=dict(db.execute("SELECT batch,count(*) FROM upload_files WHERE status='published' AND batch IN (SELECT value FROM json_each(?)) GROUP BY batch",(encoded,)))
   else:
    undo={};counts={}
   page=[{'batch':b,'created':at,'sender':uploads.import_sender(json.loads(spec),members),
          'photos':counts.get(b,0),'undo':undo.get(b)} for b,at,spec in rows]
   end=offset+len(page)
   return {**({'background':runs} if runs else {}),'imports':page,'total':total,'hasMore':end<total,'nextOffset':end}
 def change_import(self,action,body):
  if action=='preview':return self._change_import(action,body)
  with self.import_review_lock:return self._change_import(action,body)
 def _change_import(self,action,body,*,retry=3):
  batch=body.get('batch');uploads=getattr(self.store,'uploads',None)
  if not uploads or not isinstance(batch,str) or not re.fullmatch('[a-f0-9]{32}',batch):raise ValueError('Invalid request')
  with opened(self.store.db,timeout=10) as db:
   version=db.execute('PRAGMA data_version').fetchone()
   if not db.execute("""SELECT 1 FROM upload_batches WHERE id=? AND published=1 AND json_type(payload,'$.import')='object'
      AND NOT coalesce(json_extract(payload,'$.discarded'),0)""",(batch,)).fetchone():raise LookupError('Batch not found')
   # Build the plan outside the write transaction. A second sender or another edit
   # racing this read invalidates it, even when the number of pictures is unchanged.
   existing=dict(db.execute('SELECT photo,token FROM import_hidden WHERE batch=?',(batch,)))
   undo=action=='undo'
   if undo and (not existing or body.get('undo')!=next(iter(existing.values()))):raise FileExistsError
   if not undo and existing:raise FileExistsError
   own={('upload-'+f):sha for f,sha in db.execute("SELECT id,sha FROM upload_files WHERE batch=? AND status='published'",(batch,))}
   shared=set()
   if not undo:
    hashes={}
    for p,sha in own.items():
     if sha:hashes.setdefault(sha,set()).add(p)
    for sha,other in db.execute("""SELECT f.sha,json_extract(f.payload,'$.duplicateOf')
      FROM upload_files f JOIN upload_batches b ON f.batch=b.id
      WHERE f.batch<>? AND b.published=1 AND f.status IN ('published','duplicate')
      AND NOT coalesce(json_extract(b.payload,'$.discarded'),0)""",(batch,)):
     if sha in hashes:shared.update(hashes[sha])
     if other:shared.add('upload-'+other.removeprefix('upload-'))
    for raw, in db.execute('SELECT links FROM import_operations WHERE undone=0'):
     shared.update(link[2] for link in json.loads(raw))
   events=self.store.events();purged=self.store.purged(db);hidden=purged.copy();live=set()
   for e in events:
    if not e.get('deleted'):live.update(p['id'] for p in e['photos'])
    hidden.update(e.get('hiddenPhotos',[]))
   visible=own.keys() & (live-hidden)
   selected=(own.keys() & existing.keys() & hidden)-purged if undo else visible-shared
   edits={k:(json.loads(raw),r) for k,raw,r in db.execute('SELECT id,payload,revision FROM edits')}
   plan={};changed=set()
   for e in events:
    key=e['id'];before=set(e.get('hiddenPhotos',[]))
    group=selected & (before if undo else {p['id'] for p in e['photos']})
    if not group or (e.get('deleted') and not undo):continue
    edit,rev=edits.get(key,({},0))
    # Do not release independent holds carried on the uploaded event itself.
    if undo:group.intersection_update(edit.get('hiddenPhotos',[]))
    if not group:continue
    plan[key]=(rev,sorted(group));changed.update(group)
   summary={'count':len(changed),'shared':len(shared & visible)}
   generation=db.execute("SELECT value FROM settings WHERE key='generation'").fetchone()
   digest=hashlib.sha256(json.dumps([generation,batch,summary,plan],sort_keys=True).encode()).hexdigest()
   # A score arriving mid-preview need not block a read. Hide recomputes
   # the plan and verifies the ticket before committing any change.
   if action=='preview':return {**summary,'ticket':digest}
   db.execute('BEGIN IMMEDIATE')
   if db.execute('PRAGMA data_version').fetchone()!=version:
    # Match locked_events' bounded retries. Still require the original ticket.
    db.rollback()
    if retry:
     return self._change_import(action,body,retry=retry-1)
    raise FileExistsError
   if not undo and (not changed or body.get('ticket')!=digest):raise FileExistsError
   token=secrets.token_urlsafe(24);stamp=now()
   if undo:
    self.store.release(db,existing,'import')
    db.execute('DELETE FROM import_hidden WHERE batch=?',(batch,))
   else:
    self.store.hold(db,changed,'import',batch)
    db.executemany('INSERT INTO import_hidden VALUES(?,?,?)',((batch,p,token) for p in changed))
   for key,(rev,photos) in plan.items():
    edit=edits.get(key,({},0))[0];before=set(edit.get('hiddenPhotos',[]))
    edit['hiddenPhotos']=sorted(before.difference(photos) if undo else before.union(photos))
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(key,json.dumps(edit),rev+1,stamp))
   db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
              (stamp,'undo-import' if undo else 'hide-import','',batch,str(len(changed)),getattr(self.actor,'name','') or ''))
   return {'count':len(changed),**({} if undo else {'undo':token})}
 @staticmethod
 def recheck_inputs(db,ids):
  # A separate administrative hold always wins. A draft belongs to its sender
  # until finished, even when it happens to have current screening results.
  return {i:(batch,status,raw,bool(finished and imported)) for i,batch,status,raw,finished,imported in db.execute("""
    SELECT f.id,f.batch,f.status,f.payload,b.published,json_type(b.payload,'$.import')='object'
    FROM upload_files f JOIN upload_batches b ON b.id=f.batch
    WHERE f.id IN (SELECT value FROM json_each(?)) AND f.status IN ('document','similar')
    AND json_extract(f.payload,'$.privacy')='hold' AND json_extract(f.payload,'$.privacyReview') IS NULL
    AND NOT coalesce(json_extract(b.payload,'$.discarded'),0)
    AND NOT EXISTS(SELECT 1 FROM photo_hold WHERE photo='upload-'||f.id AND released IS NULL)
    AND NOT EXISTS(SELECT 1 FROM admin_purged WHERE photo='upload-'||f.id)
    AND NOT EXISTS(SELECT 1 FROM import_hidden WHERE batch=f.batch)
    AND NOT EXISTS(SELECT 1 FROM review_items WHERE photo='upload-'||f.id AND state='open')
    ORDER BY f.id""",(json.dumps(sorted(ids)),))}
 def held_recheck(self,ids,parts=None,batch=None):
  """Admin comparison only. No changes to the screener, training, or publication."""
  try:from . import document_scores,screening,training_journal
  except ImportError:import document_scores,screening,training_journal
  uploads=self.store.uploads
  reader=uploads.processing_handlers.get('nudity')
  if not reader or not ids:return {}
  with opened(self.store.db) as db:
   saved=training_journal.rule(db,'nudity')
   inputs=self.recheck_inputs(db,ids)
   pending={'upload-'+i for i in inputs}
  rule=reader.read_rule(saved[1]) if saved else None
  if not pending or rule is None:return {}
  limits=screening.limits(rule)
  stamps={}
  def current(photo):
   # Check file stamps in one pass without reading image contents.
   try:
    stamps[photo[7:]]=document_scores.stamp(uploads.media(photo[7:],'full'),uploads.scoring_original(photo[7:]))
    return stamps[photo[7:]]
   except (OSError,LookupError):return None
  def verdict(photo,raw):
   if (type(raw) is not dict or set(raw)!=set(screening.FIELDS)
       or not all(type(v) in (float,int) and 0<=v<=1 for v in raw.values())):return None
   flag=screening.classify(raw,limits)
   return 'flagged' if flag=='hold' else 'recheck'
  rows=reader.cache.all('nudity',reader.model,sorted(pending),current=current,classify=verdict)
  results={photo[7:]:value for photo,value in rows.items()}
  if parts is not None:
   # Bind each short write to the exact preview. A retry or a new import
   # cannot add another picture to the administrator's original selection.
   clear=[i for i,value in inputs.items() if value[3] and results.get(i)=='recheck']
   for start in range(0,len(clear),24):
    chunk=clear[start:start+24]
    data=[batch,reader.model,tuple(saved),[(i,inputs[i],stamps[i]) for i in chunk]]
    ticket=hmac.new(self.recheck_key,json.dumps(data).encode(),hashlib.sha256).hexdigest()
    parts.append(dict(photos=chunk,ticket=ticket,batch=batch))
  return results
 def resume_cleared(self,request):
  try:from . import training_journal,uploads as module
  except ImportError:import training_journal,uploads as module
  ids=request.get('photos')
  batch=request.get('batch')
  if (request.get('confirmed') is not True or not isinstance(ids,list) or not 1<=len(ids)<=24
      or not all(isinstance(i,str) and re.fullmatch('[a-f0-9]{32}',i) for i in ids)
      or not isinstance(batch,str) or not re.fullmatch('held-[0-9]{8}T[0-9]{12}',batch)):
   raise ValueError('Invalid photo list')
  uploads=getattr(self.store,'uploads',None)
  if not uploads or not uploads.screening or not uploads.index_ready:raise FileExistsError()
  with self.import_review_lock,uploads.lock:
   with opened(self.store.db) as db:
    prior=self.recheck_inputs(db,ids)
    rule=training_journal.rule(db,'nudity')
   parts=[]
   self.held_recheck(set(ids),parts,batch)
   if len(parts)!=1 or parts[0]['photos']!=ids or request.get('ticket')!=parts[0]['ticket']:raise FileExistsError()
   members={m['id'] for m in self.store.site_settings()['members']}
   current={e['id']:e for e in uploads.events()}
   added=0
   with contextlib.closing(uploads.connect()) as db,db:
    db.execute('BEGIN IMMEDIATE')
    if self.recheck_inputs(db,ids)!=prior or tuple(training_journal.rule(db,'nudity') or ())!=rule:raise FileExistsError()
    for i in ids:
     _,status,raw,_=prior[i]
     d=json.loads(raw)
     # Clear only the old machine hold. This is not a training answer.
     db.execute("UPDATE upload_files SET payload=json_set(payload,'$.privacy','clear') WHERE id=?",(i,))
     tags=d.get('members');pet=d.get('pet') is True
     if (status!='similar' or d.get('document',{}).get('suspected') is not False
         or d.get('documentReview') or d.get('petFound') or d.get('awaitPeople') or d.get('similar')
         or not module.capture_date(d.get('date')) or not isinstance(tags,list) or (not tags and not pet)
         or not all(isinstance(m,str) and m in members and m in module.MEMBERS for m in tags)):continue
     uploads._place_held(db,current,i,tags,'',False,'',pet=pet)
     mark=json.dumps(dict(batch=batch,manual=True,recheck=True,**{'as':status}))
     db.execute("UPDATE upload_files SET payload=json_set(payload,'$.held',json(?)) WHERE id=?",(mark,i))
     added+=1
    db.execute("INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,'','',?,?)",
               (now(),'resume-cleared',str(len(ids)),getattr(self.actor,'name','')))
  self.held_forget(set(ids))
  self.held_cache=None
  return dict(resumed=len(ids),added=added)
 def held_list(self,offset=0,limit=HELD_PAGE,category='all'):
  """Held uploads as the admin page shows them: how many of each kind, a page of the unsure ones, each with the album
  photo it resembles, and the last step that can be undone."""
  items=self.held_for_review()
  if items is None:return {'available':False}
  gated=bool(self.store.uploads.screening)
  index={} if gated else self.album_index();edits={} if gated else self.store.all();counts={'copy':0,'frame':0,'unsure':0};cards=[]
  for i in items:counts[i['group']]+=1
  def kind(i):
   if i.get('private'):return 'sensitive'
   if i['status']=='document':return 'document'
   return 'match' if i['twin'] in index and not index[i['twin']][2] else 'unmatched'
  waiting=[i for i in items if i['group']=='unsure']
  found,compared=({},0) if gated else self.current_matches(waiting,index)
  waiting=[{**i,'twin':found[i['id']]} if i['id'] in found else i for i in waiting]
  categories=('sensitive','document','unmatched') if gated else ('match','document','unmatched')
  totals={k:sum(kind(i)==k for i in waiting) for k in categories}
  ordinary=set()
  docs=self.store.uploads.processing_handlers.get('documents')
  if docs and any(i['status']=='document' for i in waiting):
   with contextlib.closing(self.store.connect()) as db:ordinary=docs.ordinary(db)
  ordinary.intersection_update(i['id'] for i in waiting if kind(i)=='document')
  if ordinary:totals['ordinary']=len(ordinary)
  # Suggestions only. Use the existing colour samples and face index.
  prints={}
  if gated:
   undated={i['id'] for i in waiting if not i['date'] and kind(i)=='unmatched'}
   if undated:
    try:from . import old_prints
    except ImportError:import old_prints
    with opened(self.store.db) as db:prints=old_prints.suggest(self,db,undated)
   if prints or category in ('prints','undated'):
    totals['prints']=sum(bool(result[0]) for result in prints.values())
    totals['undated']=len(prints)-totals['prints']
  checks=None
  parts=[]
  if gated and category in ('sensitive','recheck','flagged','unverified'):
   private={i['id'] for i in waiting if i.get('private')}
   batch='held-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f')
   try:results=self.held_recheck(private,parts if category in ('sensitive','recheck') else None,batch)
   except (sqlite3.Error,OSError,ValueError,RecursionError):results={};parts=[]
   checks={k:0 for k in ('recheck','flagged','unverified')}
   unsure=[]
   for item in waiting:
    if item['id'] not in private:continue
    verdict=results.get(item['id'],'unverified')
    checks[verdict]+=1
    if category=='sensitive' or verdict==category:unsure.append(item)
  elif gated and category in ('prints','undated'):
   unsure=[i for i in waiting if i['id'] in prints and bool(prints[i['id']][0])==(category=='prints')]
  else:
   if category not in ('all','ordinary',*totals):raise ValueError('Invalid request')
   unsure=[i for i in waiting if category=='all' or kind(i)==category or
           (category=='ordinary' and i['id'] in ordinary and kind(i)=='document')]
  offset=max(0,min(int(offset),max(len(unsure)-1,0)))
  limit=limit if limit in (24,48,96) else HELD_PAGE
  offset=offset//limit*limit
  page=unsure[offset:offset+limit]
  document_prints={}
  if gated and category in ('all','document','ordinary'):
   try:from . import old_prints
   except ImportError:import old_prints
   with opened(self.store.db) as db:
    document_prints=old_prints.available(self,db,[i['id'] for i in page if kind(i)=='document'],documents=True)
  settings=self.store.site_settings();members=settings['members'];names={m['id'] for m in members}
  with contextlib.closing(self.store.uploads.connect()) as con:
   labels={b:self.store.uploads.import_sender(json.loads(raw).get('import',{}),members) for b in {i['batch'] for i in page} for raw, in con.execute('SELECT payload FROM upload_batches WHERE id=?',(b,))}
   exact=con.execute("SELECT COUNT(*) FROM upload_files WHERE status='duplicate'").fetchone()[0]
   pet_labels=self.store.pet_labels(con)
   source={i['id']:con.execute("SELECT json_extract(payload,'$.members'),json_extract(payload,'$.document.screenshot'),json_extract(payload,'$.awaitPeople') FROM upload_files WHERE id=?",(i['id'],)).fetchone() for i in page}
  for i in page:
   card={'id':i['id'],'batch':i['batch'],'sender':labels.get(i['batch']),'date':i['date'],'document':i['status']=='document'}
   if i.get('petFound'):card['petFound']=True
   if i.get('needPeople'):card['needPeople']=i['needPeople']
   if gated:card.update(private=i['private'],unavailable=i['unavailable'])
   if checks is not None:card['privacyResult']=results.get(i['id'],'unverified')
   for size in ('thumb','preview','full'):card[size]=f"/api/admin/held-media/{i['id']}/{size}"
   card['category']=kind(i)
   if i['id'] in document_prints:card['documentPrintProof']=document_prints[i['id']][2]
   if i['id'] in prints:
    reason,proof=prints[i['id']]
    card['printKind']=reason or 'undated'
    if category in ('prints','undated'):card['printProof']=proof
    elif category in ('all','unmatched'):card['archiveProof']=proof
   raw=source[i['id']]
   if raw and raw[2]:card['awaitPeople']=True
   if raw and raw[1] and not card.get('private'):card['screenshot']=True
   imported=json.loads(raw[0]) if raw and raw[0] else []
   card['suggested']=[m for m in imported if m in names]
   if i.get('petFound') and pet_labels.get('upload-'+i['id']) in names:card['petLabel']=pet_labels['upload-'+i['id']]
   card['unmapped']=len(imported)-len(card['suggested'])
   if i['twin'] in index and not index[i['twin']][2]:
    e,p,_=index[i['twin']];card['twin']={'photo':p['id'],'thumb':p.get('thumb') or p['src'],'full':p.get('preview') or p['src'],'date':p.get('date',''),'event':e['id'],'eventTitle':edits.get(e['id'],{}).get('title') or e.get('title','')}
   cards.append(card)
  with contextlib.closing(self.store.uploads.connect()) as con:
   row=con.execute("SELECT json_extract(payload,'$.held.batch') AS step,count(*),sum(status='published'),max(json_extract(payload,'$.held.manual')) FROM upload_files WHERE status IN ('dismissed','removed','published') AND json_extract(payload,'$.held.batch') IS NOT NULL GROUP BY step ORDER BY step DESC LIMIT 1").fetchone()
  last=None
  if row:
   b=row[0];last={'batch':b,'at':f'{b[5:9]}-{b[9:11]}-{b[11:13]}T{b[14:16]}:{b[16:18]}:{b[18:20]}+00:00','photos':row[1],'added':row[2]}
   if row[3]:last['manual']=True
  # The importer may add people while an administrator has the page open.
  # Use the same snapshot as the suggestions without sending private profile fields.
  choices=[{'id':m['id'],'name':m['name']} for m in members]
  return {'available':True,'members':choices,'sourceLanguage':settings['site']['sourceLanguage'],'exact':exact,'counts':counts,'total':len(items),'offset':offset,'page':limit,'category':category,'totals':totals,**({'recheck':checks,'resumeParts':parts} if checks is not None else {}),'compared':compared,'filtered':len(unsure),'ticket':self.held_ticket(waiting),'unsure':cards,'last':last}
 def held_decide(self,action,photos=None,ticket=None):
  """One step on the held list. 'dismiss-copies': set aside every held upload whose picture is already in the album.
  'add-frames': add every held frame of a moment the album shows behind the photo it repeats, as a stack.
  'dismiss': set aside the given held uploads. Nothing is erased, and held_undo takes the step back."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  if action not in ('dismiss-copies','add-frames','dismiss','dismiss-unsure'):raise ValueError('Invalid choice')
  items=self.held_for_review(fresh=True);batch='held-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f');result={'ok':True,'batch':batch}  # to the microsecond: each step is its own
  if action=='add-frames':
   with contextlib.closing(self.store.connect()) as db:active={i for stacks in self.active_stacks(db).values() for i in stacks}
   result.update(uploads.held_add_behind([(i['id'],i['twin']) for i in items if i['group']=='frame'],batch,active));self.log('held-stack',str(result['added']),'','frame')
  else:
   if action=='dismiss':
    if not isinstance(photos,list) or not photos or len(photos)>500 or any(not isinstance(i,str) or not re.fullmatch('[a-f0-9]{32}',i) for i in photos):raise ValueError('Invalid photo list')
    wanted=set(photos)
    ids=[i['id'] for i in items if i['group']=='unsure' and i['id'] in wanted]
    if len(ids)!=len(photos):raise LookupError('These photos are no longer waiting. Refresh the page.')
   elif action=='dismiss-unsure':
    unsure=[i for i in items if i['group']=='unsure']
    if not unsure or ticket!=self.held_ticket(unsure):raise FileExistsError()
    ids=[i['id'] for i in unsure]
   else:ids=[i['id'] for i in items if i['group']=='copy']
   result['dismissed']=uploads.held_dismiss(ids,batch,strict=True);self.log('held-dismiss',str(result['dismissed']),'','copy' if action=='dismiss-copies' else 'unsure')
   self.held_forget(set(ids))
   # Uploads set aside were never in the album, so the others stay sorted as they are.
   self.held_cache=None;return result
  self.held_cache=None;return result
 def held_viewed(self,session,photo):
  # Only an authenticated request for a held image establishes a preview.
  # Keep neither the session cookie nor a durable list of private decisions.
  with self.held_check_lock:
   key=(hashlib.sha256(session.encode()).digest(),photo)
   now=time.monotonic()
   if len(self.held_checks)>=2048:
    self.held_checks={k:v for k,v in self.held_checks.items() if v[0]>now}
    if len(self.held_checks)>=2048:self.held_checks.pop(next(iter(self.held_checks)))
   if self.held_checks.get(key,(0,))[0]<=now:self.held_checks[key]=(now+3600,None)
 def held_confirm(self,session,payload):
  photo=payload.get('photo')
  if not isinstance(photo,str) or payload.get('privacyChecked') is not True:raise ValueError('Invalid request')
  with self.held_check_lock:
   key=(hashlib.sha256(session.encode()).digest(),photo)
   expires,proof=self.held_checks.get(key,(0,None))
   if expires<=time.monotonic():raise ValueError('Open this photo again and confirm it is safe to share')
   proof=proof or secrets.token_hex(24)
   self.held_checks[key]=(expires,proof)
   return {'confirmation':proof}
 def held_forget(self,photos):
  with self.held_check_lock:
   self.held_checks={k:v for k,v in self.held_checks.items() if k[1] not in photos}
 def held_add_many(self,payload,session=''):
  with self.held_check_lock:
   return self._held_add_many(payload,hashlib.sha256(session.encode()).digest())
 def _held_add_many(self,payload,session_key):
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  selected=payload.get('photos')
  if not isinstance(selected,list) or not 1<=len(selected)<=96:raise ValueError('Invalid photo list')
  items={i['id']:i for i in self.held_for_review(fresh=True) if i['group']=='unsure'}
  index=self.album_index();rows=[];seen=set();reviewed=set()
  documents=payload.get('documentPrints') is True
  if documents and payload.get('oldPhotos') is not True:raise ValueError('Invalid photo list')
  for entry in selected:
   photo=entry.get('photo') if isinstance(entry,dict) else None
   if not isinstance(photo,str) or not re.fullmatch('[a-f0-9]{32}',photo) or photo in seen:raise ValueError('Invalid photo list')
   seen.add(photo)
   if photo not in items:raise LookupError('These photos are no longer waiting. Refresh the page.')
   item=items[photo]
   if documents and item['status']=='document':
    if item.get('private') or (item['date'] and entry.get('ignoreCaptureDate') is not True):
     raise FileExistsError('Check the selected prints and their dates again.')
   elif payload.get('oldPhotos') is True and (item.get('private') or item['status']!='similar' or item['date']):
    raise FileExistsError('Refresh the undated photos before adding them.')
   if item.get('private'):
    expires,proof=self.held_checks.get((session_key,photo),(0,None))
    if not proof or expires<=time.monotonic() or entry.get('confirmation')!=proof:
     raise ValueError('Open this photo again and confirm it is safe to share')
    reviewed.add(photo)
   if item['status']=='document' and entry.get('notDocument') is not True:raise ValueError('Confirm that the selected photo is not a document')
   if entry.get('differentPhoto') is not True:raise ValueError('Review similar photos: duplicates should not be added')
   twin=index.get(item['twin']);prefer=''
   if twin and not twin[2] and str(twin[1].get('date',''))[:10]==item['date'][:10]:prefer=twin[0]['id']
   rows.append((photo,entry.get('members'),prefer))
  batch='held-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f')
  check_prints=None
  if payload.get('oldPhotos') is True:
   if not uploads.screening or reviewed:
    raise ValueError('Refresh the undated photos before adding them.')
   try:from . import old_prints
   except ImportError:import old_prints
   proofs={entry['photo']:entry.get('printProof') for entry in selected}
   # All waiting can contain both kinds. Validate each proof in its
   # original category, under the same lock, before publishing any row.
   paper={i:v for i,v in proofs.items() if items[i]['status']=='document'}
   undated={i:v for i,v in proofs.items() if i not in paper}
   if bool(paper)!=documents:raise FileExistsError('Check the selected prints and their dates again.')
   def check_prints(db):
    if paper and not old_prints.unchanged(self,db,paper,documents=True):
     raise FileExistsError('Check the selected prints and their dates again.')
    if undated and not old_prints.unchanged(self,db,undated):
     raise FileExistsError('Refresh the undated photos before adding them.')
  results=uploads.held_add_many(rows,batch,reviewed=reviewed,check_prints=check_prints)
  self.held_forget(seen)
  self.held_cache=None;self.log('held-many',str(len(results)),'','unsure')
  return {'ok':True,'batch':batch,'added':len(results),'events':len({r['eventId'] for r in results})}
 def name_old_photos(self,payload):
  ids=payload.get('photos')
  member=payload.get('member')
  uploads=getattr(self.store,'uploads',None)
  if (not uploads or not isinstance(ids,list) or not 1<=len(ids)<=96 or
      any(not isinstance(i,str) or not re.fullmatch('upload-[a-f0-9]{32}',i) for i in ids) or
      len(ids)!=len(set(ids)) or not isinstance(member,str) or member not in {m['id'] for m in self.store.site_settings()['members']}):
   raise ValueError('Choose photos and a name')
  with self.import_review_lock,uploads.lock:
   index=self.album_index()
   if any(i not in index or index[i][2] or index[i][1].get('date') for i in ids):raise FileExistsError()
   result=uploads.add_people([dict(id=i[7:],members=[member]) for i in ids])
   self.log('old-photo-name',str(result['changed']),'','')
   return result
 def held_add(self,photo,members,privacy_checked=False,date=''):
  """Add one held upload to the album with the people the administrator named (UploadStore.held_add chooses the event)."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  if not isinstance(photo,str) or not re.fullmatch('[a-f0-9]{32}',photo):raise ValueError('Invalid photo list')
  item=next((i for i in self.held_for_review() if i['id']==photo),None);prefer=''
  if item and item['twin']:
   twin=self.album_index().get(item['twin'])
   if twin and str(twin[1].get('date',''))[:10]==item['date'][:10]:prefer=twin[0]['id']
  done=uploads.held_add(photo,members,prefer,privacy_checked=privacy_checked is True,date=date);self.held_cache=None
  event=next((e for e in self.store.events() if e['id']==done['eventId']),{})
  self.held_forget({photo})
  self.log('held-add','upload-'+photo,done['eventId'],'unsure')
  return {'ok':True,'event':done['eventId'],'year':done['year'],'eventTitle':self.store.all().get(done['eventId'],{}).get('title') or event.get('title','')}
 def held_undo(self,batch):
  """Take back one step on the held list. Frames that an administrator has hidden since stay where they are."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  if not isinstance(batch,str) or not re.fullmatch(r'held-[0-9]{8}T[0-9]{12}',batch):raise ValueError('Invalid batch')
  done=uploads.held_return(batch,self.hidden_ids())
  if not done['returned'] and not done['taken']:raise LookupError('This step can no longer be undone. Refresh the page.')
  self.held_cache=None;self.log('held-undo',str(done['returned']+done['taken']),'','');return {'ok':True,**done}
 def import_settle(self,ids):
  """Right after an import, settle the uploads that were held back only because they repeat a picture, the way an
  administrator does with the two group buttons of the held list: a copy of a picture the album has is set aside, and
  another frame of a moment the album shows goes behind that photo. Anything that looks like a document, and anything
  unsure, waits for a parent. Each step shows as the last step on the admin page and can be taken back there."""
  uploads=self.store.uploads;ids=set(ids);done={'copies':0,'frames':0}
  for _ in range(4):   # a frame may repeat a frame that was itself just added
   items=[i for i in (self.held_sorted(fresh=True) or []) if i['id'] in ids and i['status']=='similar']
   copies=[i['id'] for i in items if i['group']=='copy'];frames=[(i['id'],i['twin']) for i in items if i['group']=='frame'];moved=0
   step=lambda:'held-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%f')
   if copies:n=uploads.held_dismiss(copies,step());moved+=n;done['copies']+=n
   if frames:
    with contextlib.closing(self.store.connect()) as db:active={i for stacks in self.active_stacks(db).values() for i in stacks}
    result=uploads.held_add_behind(frames,step(),active);moved+=result['added']+result['refused'];done['frames']+=result['added']
   self.held_cache=None
   if not moved:break
  if done['copies']:self.log('held-dismiss',str(done['copies']),'','import')
  if done['frames']:self.log('held-stack',str(done['frames']),'','import')
  return done
 def import_finish(self,batch,payload,*,dispatched=False):
  """An import app finishes a batch: the album places the photos (UploadStore.import_finish) and settles plain repeats."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  self.actor.name=''   # an import is nobody's act as an administrator: its log lines carry no name
  result=uploads.import_finish(batch,payload,self.import_settle,dispatched=dispatched);self.held_cache=None
  # The log records counts only.
  self.log('import-finish',str(result['added']),'',str(result['waiting']));return result
 def series_history(self, db, wider):
  # Legacy main-queue decisions remain in their own table. The new pass starts
  # from visible photos, carrying over the independently recorded event pilot.
  query = "SELECT photos,kept FROM event_series_choices" if wider else """
   SELECT photos,kept FROM event_series_choices UNION ALL
   SELECT photos,kept FROM series WHERE state IN ('open','done','skipped')"""
  reviewed, keepers = {}, set()
  for encoded, kept in db.execute(query):
   members = json.loads(encoded)
   if kept:
    keepers.update(json.loads(kept))
   for ident in members:
    reviewed.setdefault(ident, set()).update(members)
  return reviewed, keepers

 def active_stacks(self, db, reviewed=None, event=None):
  """Stacks that stand now, by event: {stack: (shown photo, [the others])}. A stack ends when an administrator decides about its photos together."""
  query='SELECT id,event,cover,alternate,members,batch FROM photo_stacks'
  rows=db.execute(query+' WHERE event=?',(event,)).fetchall() if event else db.execute(query).fetchall()
  if rows and reviewed is None:reviewed,_=self.series_history(db,True)
  stacks={}
  manual={}
  if any(row[5].startswith('choice-') for row in rows):
   for number,encoded in db.execute('SELECT id,photos FROM event_series_choices ORDER BY id'):
    for photo in json.loads(encoded):manual[photo]='choice-'+str(number)
  for ident,event_id,cover,alternate,members,batch in rows:
   others=[i for i in json.loads(members) if i!=cover] if members else [alternate]
   if (batch.startswith('choice-') and manual.get(cover)==batch and
       all(manual.get(i,batch)==batch for i in others)) or not any(i in reviewed.get(cover,()) for i in others):
    stacks.setdefault(event_id,{})[ident]=(cover,others)
  return stacks

 def several_model(self, db, events):
  """The "would this family keep more than one frame?" model: learned from the family's own decisions once there are enough, the built-in one until then."""
  try:from .uploads import group_features,scene_model
  except ImportError:from uploads import group_features,scene_model
  key=db.execute('SELECT max(id),count(*) FROM event_series_choices').fetchone()
  if getattr(self,'several_cache',None) and self.several_cache[0]==key:return self.several_cache[1]
  index={p['id']:p for e in events for p in e['photos']};data=[]
  for encoded,kept,event in db.execute("SELECT photos,kept,event FROM event_series_choices WHERE action!='series-different' ORDER BY id").fetchall():
   members=json.loads(encoded);kept=json.loads(kept) if kept else []
   if kept and all(i in index for i in members):
    photos=[index[i] for i in members];data.append((group_features(photos,self.store.uploads.event_fingerprints(photos)),len(kept)>1,event,members))
  model=scene_model(data);self.several_cache=(key,model)
  return model

 def stack_run(self, batch='', seconds=15, apply=True):
  """Stack groups of near-identical photos automatically. The album then shows one photo of the group and keeps the others
  one tap away: nothing is hidden. Only groups where the family would most likely keep a single frame are stacked; the shown
  frame is the sharpest, unless the group holds the event cover, a favourite, a captioned photo or one kept in an earlier decision.
  Works for at most `seconds`; 'more' asks the caller to call again with the same batch."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  if batch and not re.fullmatch(r'auto-[0-9]{8}T[0-9]{6}',str(batch)):raise ValueError('Invalid batch')
  try:from .uploads import group_features,several_probability
  except ImportError:from uploads import group_features,several_probability
  with contextlib.closing(self.store.connect()) as db:version=self.scene_version(db)
  events=self.store.events();hidden=self.hidden_ids();stamp=now();deadline=time.monotonic()+seconds;found=[];waiting=loose=0
  batch=batch or 'auto-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S')
  with contextlib.closing(self.store.connect()) as db:
   reviewed,keepers=self.series_history(db,True);stacks=self.active_stacks(db,reviewed);model=self.several_model(db,events)
   for (kept,) in db.execute("SELECT kept FROM series WHERE state='done' AND kept!=''"):keepers.update(json.loads(kept))
   used={p for (c,a,m) in db.execute('SELECT cover,alternate,members FROM photo_stacks') for p in (json.loads(m) if m else (c,a))}
  # Two passes: whole groups as the wider review finds them, then, inside the groups left open, the tighter runs of
  # near-identical frames. A long, varied burst so ends up as a few stacks, not one.
  open_groups=[]
  for wider in (True,False):
   for event in events:
    if event.get('deleted'):continue
    groups=self.group_event(event,hidden,reviewed,wider,cached=wider)
    if not groups:continue
    visible={p['id']:p for p in event['photos'] if p['id'] not in hidden}
    event_cover=event.get('cover') if event.get('cover') in visible else next(iter(visible),None)
    for ident,members in groups.items():
     if ident in stacks.get(event['id'],{}) or any(i in used for i in members):continue
     if time.monotonic()>deadline:waiting+=1;continue
     photos=[visible[i] for i in members];features=group_features(photos,uploads.event_fingerprints(photos))
     chance=several_probability(model,features) if features else 1
     protected=[i for i in members if i==event_cover or i in keepers or any(visible[i].get(k) for k in ('favorite','favourite','caption','notes'))]
     if chance>STACK_CHANCE or len(protected)>1:
      if wider:open_groups.append(members)
      continue
     shown=protected[0] if protected else max(members,key=lambda i:(self.sharp(i,visible[i],remember=apply),visible[i].get('date',''),i))
     others=[i for i in members if i!=shown];used.update(members)
     found.append((ident,event['id'],shown,others[0],batch,json.dumps([shown,*others]),round(chance,4),stamp,shown))
  loose=sum(1 for members in open_groups if not used.intersection(members))
  if apply:
   with self.import_review_lock,contextlib.closing(self.store.connect()) as db,db:
    db.execute('BEGIN IMMEDIATE')
    if version!=self.scene_version(db):raise FileExistsError()
    self.save_stack_status(db,model)
    taken={p for (c,a,m) in db.execute('SELECT cover,alternate,members FROM photo_stacks') for p in (json.loads(m) if m else (c,a))}
    found=[row for row in found if not taken.intersection(json.loads(row[5]))]
    db.executemany('INSERT OR IGNORE INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',found)
    if found:db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(stamp,'stack-auto',str(len(found)),'','series',getattr(getattr(self,'actor',None),'name','') or ''))
  sizes={}
  for row in found:n=len(json.loads(row[5]));sizes[n]=sizes.get(n,0)+1
  return {'ok':True,'batch':batch,'stacked':len(found),'photos':sum(n*k for n,k in sizes.items()),'sizes':dict(sorted(sizes.items())),'left':loose,'more':waiting>0,'ownModel':bool(model.get('decisions')),'fallback':bool(model.get('fallback'))}

 def save_stack_status(self,db,model):
  db.execute("INSERT OR REPLACE INTO settings VALUES('series.fallback',?,?)",('1' if model.get('fallback') else '0',now()))

 def scene_version(self,db,scope=None):
  # Recheck before writing. Reads, sign-ins and ordinary page views are harmless.
  return (self.fingerprint(db,scope),db.execute('SELECT count(*),max(id) FROM event_series_choices').fetchone(),
          db.execute("SELECT max(id) FROM admin_log WHERE action IN ('members','person-confirm','person-undo','person-reopen','person-automatic')").fetchone(),
          tuple(db.execute('SELECT * FROM photo_stacks ORDER BY id')),
          tuple(db.execute('SELECT photo FROM favourites ORDER BY photo')),
          db.execute("SELECT batch FROM scene_review").fetchone(),
          tuple(db.execute('SELECT event,photo FROM event_cover_vote ORDER BY event')),
          db.execute("SELECT max(id) FROM training_action WHERE module='series'").fetchone(),
          tuple(p for p, in db.execute("""SELECT DISTINCT p.value FROM training_round r
                JOIN training_question q ON r.id=q.round JOIN json_each(q.subject,'$.photos') p
                WHERE r.module='series' AND r.closed IS NULL ORDER BY p.value""")),
          tuple(db.execute("SELECT object_id,max(version_after) FROM training_action WHERE module='series' AND object_type='partition' GROUP BY object_id ORDER BY object_id")))

 def scene_start(self):
  with self.scene_lock:
   if not self.scene_progress.get('busy'):
    self.scene_progress={'busy':True,'events':0}
    threading.Thread(target=self.scene_worker,args=(getattr(self.actor,'name',''),),daemon=True).start()
   return self.scene_progress

 def scene_worker(self,actor):
  self.actor.name=actor
  try:self.scene_progress={'busy':False,**self.scene_run()}
  except FileExistsError:self.scene_progress={'busy':False,'stale':True}
  except Exception:self.scene_progress={'busy':False,'failed':True}

 def scene_run(self,apply=True,progress=None,prepare=None,affected=None,scope=None):
  """Plan outside the write transaction, then atomically replace only untouched automatic stacks."""
  try:from . import uploads as engine
  except ImportError:import uploads as engine
  self.store.uploads.load_base()
  with contextlib.closing(self.store.connect()) as db:
   version=self.scene_version(db,scope)
   reviewed,keepers=self.series_history(db,True)
   previous=db.execute('SELECT pending,report,choice FROM scene_review').fetchone()
   completed=json.loads(previous[1]).get('rounds',0) if previous else 0
   if previous and db.execute("SELECT count(*) FROM event_series_choices WHERE id>? AND source='album'",(previous[2],)).fetchone()[0]>=10:
    completed+=1
   retained=set(json.loads(previous[0])['retained']) if previous else set()
   keepers.update(retained)
   active=self.active_stacks(db,reviewed)
   for (kept,) in db.execute("SELECT kept FROM series WHERE state='done' AND kept!=''"):keepers.update(json.loads(kept))
   keepers.update(r[0] for r in version[4])
   rows={r[0]:r for r in version[3]}
   # Replaying an older width rule can use only its surviving choices.
   # All more recent human decisions still protect their groups from changes.
   cutoff=db.execute("""SELECT coalesce(json_extract(r.rule,'$.choice'),0)
       FROM training_module m JOIN training_rule r ON m.module=r.module AND m.version=r.version
       WHERE m.module='series' AND r.source='restore'""").fetchone()
   choices_key=(cutoff,db.execute('SELECT max(id),count(*) FROM event_series_choices').fetchone())
   choices=db.execute("""SELECT photos,kept,event FROM event_series_choices WHERE kept!=''
       AND action!='series-different' AND (? IS NULL OR id<=?) ORDER BY id""",cutoff*2 if cutoff else (None,None)).fetchall()
   changed_by_hand={r[0] for r in db.execute("SELECT photo FROM admin_log WHERE action='stack-cover'")}
   try:from . import series_rounds
   except ImportError:import series_rounds
   examples=series_rounds.cover_examples(db)
   events=self.review_events();hidden=self.hidden_ids()
   if scope is not None:
    scoped_ids={p['id'] for e in events if not e.get('deleted') and e['id'] in scope[0] for p in e['photos'] if p['id'] not in hidden}
    if len(examples)>=16:
     scoped_ids.update(k for r in examples for k in r.get('photos',()) if k not in hidden)
    encoded_ids=json.dumps(sorted(scoped_ids))
    quality=dict(db.execute('SELECT photo,sharp FROM photo_quality WHERE photo IN (SELECT value FROM json_each(?))',(encoded_ids,))) if scoped_ids else {}
   else:
    scoped_ids=None
    quality=dict(db.execute('SELECT photo,sharp FROM photo_quality'))
  index={p['id']:p for e in events for p in e['photos']}
  cached_model=getattr(self,'_scene_model_cache',None)
  model_stamp=(choices_key,self.store.uploads.base_key,len(index))
  if cached_model and cached_model[0]==model_stamp:
   model=cached_model[1]
  else:
   data=[]
   for group,answer,event_id in choices:
    keys=json.loads(group);kept=json.loads(answer)
    if kept and all(i in index for i in keys):
     photos=[index[i] for i in keys]
     features=engine.group_features(photos,self.store.uploads.event_fingerprints(photos))
     if features:data.append((features,len(kept)>1,event_id,keys))
   model=engine.scene_model(data)
   self._scene_model_cache=(model_stamp,model)
  answers=model['decisions']
  # Use only framing from an existing, opted-in index. Never read vectors or write crops.
  boxes={}
  if self.people.available():
   with opened(self.people.path) as faces:
    if scoped_ids is not None:
     if scoped_ids:
      for key,x,y,w,h in faces.execute('SELECT photo,x,y,w,h FROM face WHERE photo IN (SELECT value FROM json_each(?)) ORDER BY w*h DESC',(json.dumps(sorted(scoped_ids)),)):
       if key in index and key not in hidden:boxes.setdefault(key,(x,y,w,h))
    else:
     for key,x,y,w,h in faces.execute('SELECT photo,x,y,w,h FROM face ORDER BY w*h DESC'):
      if key in index and key not in hidden:boxes.setdefault(key,(x,y,w,h))
  examples=[r for r in examples if all(k in index and k not in hidden for k in r['photos'])]
  for example in examples:example['photos'].sort(key=lambda k:(index[k].get('date',''),k))
  preference=series_rounds.preference(examples,quality,boxes)
  batch='scene-'+secrets.token_hex(12);stamp=now()
  frozen=set(reviewed);replaceable={}
  # The current round is applied when it closes, including earlier answers.
  # Do not let a subsequent arrival take those frames out of the round.
  if prepare=='incoming':frozen.update(version[-2])
  for ident,row in rows.items():
   event,shown,other,members,origin=row[1],row[2],row[3],row[5],row[4]
   keys=json.loads(members) if members else [shown,other]
   if (ident not in active.get(event,{}) or shown in changed_by_hand
       or (row[8] and row[8]!=shown) or set(keys)&(hidden|frozen) or not all(i in index for i in keys)):
    frozen.update(keys)
   else:replaceable.setdefault(event,{})[shown]=(ident,keys)
  before=[];after=[];pending=[];gain=0;settled=0;separate=0;measured={}
  questions=[]
  if affected is not None and previous:
   pending=[(event,group) for event,group in json.loads(previous[0])['pending'] if affected.isdisjoint(group)]
  elif scope is not None and previous:
   pending=[(event,group) for event,group in json.loads(previous[0])['pending'] if event not in scope[0]]
  for pos,event in enumerate(events,1):
   if scope is not None and event['id'] not in scope[0]:continue
   if progress:progress(pos,len(events))
   elif self.scene_progress.get('busy'):self.scene_progress={'busy':True,'events':pos,'total':len(events)}
   if event.get('deleted'):continue
   eid=event['id'];existing=replaceable.get(eid,{})
   tucked={k for shown,(_,keys) in existing.items() for k in keys if k!=shown}
   visible={p['id']:p for p in event['photos'] if p['id'] not in hidden}
   candidates=[p for k,p in visible.items() if k not in frozen and k not in tucked]
   if len(candidates)<2:continue
   fp=self.store.uploads.event_fingerprints(candidates)
   event_cover=event.get('cover') if event.get('cover') in visible else next(iter(visible),None)
   for group in engine.scene_candidates(candidates,fp):
    if affected is not None and affected.isdisjoint(group):continue
    photos=[visible[k] for k in group]
    features=engine.group_features(photos,fp)
    if not features:continue
    chance=engine.several_probability(model,features)
    protected={k for k in group if k==event_cover or k in keepers or any(visible[k].get(t) for t in ('favorite','favourite','caption','notes'))}
    # A previous cover stands for its entire stack. Never consume a protected alternate.
    if any(k in existing and any(i in keepers or i==event_cover or i not in visible or any(visible[i].get(t) for t in ('favorite','favourite','caption','notes')) for i in existing[k][1] if i!=k) for k in group):continue
    details={}
    for k in group:
     if k not in quality:
      quality[k]=self.sharp(k,visible[k],remember=False);measured[k]=quality[k]
     if k in boxes:
      try:details[k]=engine.scene_detail(self.file_of(visible[k],'preview'),boxes[k])
      except (OSError,LookupError):pass
    bins=engine.scene_partition(group,fp,details,quality,protected,chance,preference)
    spread=max(engine.scene_change(group[0],k,fp,details) for k in group[1:])
    # Two strongly different frames can both stand. An intermediate pair is a
    # question, not an instruction to hide anything. Multi-cover bursts can
    # still be compacted when keeping several frames is likely.
    doubt=False
    if len(group)==2:
     if spread>=1.32 or chance>=.75 or len(protected)>1:separate+=1;continue
     doubt=spread>1.0 or chance>.25
    elif bins and len(bins)==1 and chance>.38:doubt=True
    if not bins:separate+=1;continue
    if doubt:
     if affected is not None and not existing.keys() & set(group) and len(protected)<=1:
      # Already linked covers need the full stack editor. Keep protected
      # frames first in a short round just as in an automatic stack.
      first=max(group,key=lambda k:(k in protected,quality[k]))
      questions.append((eid,(first,*(k for k in group if k!=first)),spread))
     pending.append((eid,group));continue
    retained.update(part[0] for part in bins)
    for part in bins:
     if len(part)<2:continue
     members=[]
     for k in part:
      if k in existing:
       ident,old=existing[k];before.append(rows[ident]);members.extend(old)
      else:members.append(k)
     cover=part[0];members=[cover]+[k for k in members if k!=cover]
     ident=hashlib.sha256('|'.join(sorted(members)).encode()).hexdigest()[:24]
     after.append((ident,eid,cover,members[1],batch,json.dumps(members),round(chance,4),stamp,cover))
     gain+=len(part)-1
    settled+=1
  report={'ok':True,'rounds':completed,'stacked':len(after),'replaced':len(before),'tucked':gain,'pending':len(pending),'separate':separate,'settled':settled,'answers':answers,'fallback':bool(model.get('fallback'))}
  report.update(collapsed=len(after),separated=separate,unchanged=max(0,len(rows)-len(before)))
  if not apply:return report
  def commit(db):
   if version!=self.scene_version(db,scope):raise FileExistsError()
   self.save_stack_status(db,model)
   db.executemany('INSERT OR IGNORE INTO photo_quality(photo,sharp) VALUES(?,?)',measured.items())
   db.executemany('DELETE FROM photo_stacks WHERE id=?',[(r[0],) for r in before])
   db.executemany('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',after)
   if after or (prepare and prepare!='incoming'):
    try:from . import scene_journal
    except ImportError:import scene_journal
    scene_journal.record(db,batch,before,after,report,None if prepare=='incoming' else prepare,expected=dict(version[-1]))
   if after:
    db.execute('DELETE FROM scene_restore')
    db.execute('INSERT INTO scene_restore VALUES(?,?,?,?)',(batch,stamp,json.dumps(before),json.dumps(after)))
   db.execute('DELETE FROM scene_review')
   db.execute('INSERT INTO scene_review VALUES(?,?,?,?)',(batch,json.dumps({'pending':pending,'retained':sorted(retained-hidden)}),json.dumps(report),version[1][1] or 0))
   db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(stamp,'scene-auto',str(gain),'','series',getattr(self.actor,'name','')))
  if prepare:
   commit.questions=questions
   return commit
  with self.import_review_lock,contextlib.closing(self.store.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   commit(db)
  return report

 def scene_undo(self,batch):
  with self.import_review_lock,contextlib.closing(self.store.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   saved=db.execute('SELECT prior,installed FROM scene_restore WHERE batch=?',(batch,)).fetchone()
   if not saved:raise FileExistsError()
   try:from . import scene_journal
   except ImportError:import scene_journal
   outcome=scene_journal.undo(self,db,batch)
   if outcome is not None:return outcome
   prior,installed=map(json.loads,saved)
   live={r[0]:list(r) for r in db.execute('SELECT * FROM photo_stacks WHERE batch=?',(batch,))}
   expected={r[0]:r for r in installed}
   # Later changes always win. Do not overwrite another person's cover, re-link
   # a moved stack, or bring a deleted image back through the undo path.
   if live!=expected:raise FileExistsError()
   reviewed,_=self.series_history(db,True)
   if any(k in reviewed for row in installed for k in json.loads(row[5])):raise FileExistsError()
   db.execute('DELETE FROM photo_stacks WHERE batch=?',(batch,))
   db.executemany('INSERT INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',prior)
   db.execute('DELETE FROM scene_restore');db.execute('DELETE FROM scene_review')
   db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'scene-undo',str(len(installed)),'','series',getattr(self.actor,'name','')))
  return {'ok':True,'removed':len(installed),'restored':len(prior)}

 def rendition_view(self,db,hidden,reviewed,stacks):
  """Compare a changed pose once against a verified copy stack. Carry answers across cover swaps."""
  extra=set()
  pairs={}
  for ident,eid in db.execute("SELECT id,event FROM photo_stacks WHERE batch LIKE 'rendition-%'"):
   entry=stacks.get(eid,{}).get(ident)
   if not entry:continue
   cover,other=entry
   if cover in hidden:continue
   extra.update(other)
   for pid in (cover,*other):pairs[pid]=cover
  if not extra:return hidden,reviewed,set()
  projected=dict(reviewed)
  for pid,cover in pairs.items():
   for previous in reviewed.get(pid,()):
    peer=pairs.get(previous,previous)
    if peer!=cover:
     projected[cover]=projected.get(cover,set())|{peer}
     projected[peer]=projected.get(peer,set())|{cover}
  return hidden|extra,projected,set(pairs)

 def scene_pending(self,db,events,hidden,reviewed):
  row=db.execute('SELECT pending,report,choice FROM scene_review').fetchone()
  if not row:return None,None
  lookup={e['id']:e for e in events if not e.get('deleted')};available={};queue={}
  for eid,group in json.loads(row[0])['pending']:
   if eid not in lookup:continue
   if eid not in available:available[eid]={p['id'] for p in lookup[eid]['photos']}-hidden
   if not set(group)<=available[eid] or any(k in reviewed for k in group):continue
   ident=hashlib.sha256('|'.join(sorted(group)).encode()).hexdigest()[:24]
   queue[ident]=(lookup[eid],group)
  # A saved compact pass predates new imports. Re-evaluate only affected events,
  # preserving the existing queue, stacks and explicit answers. The decision
  # route uses this same function to validate a submitted group.
  fresh={e['id']:{p['id'] for p in e['photos'] if p.get('seriesHint') and p['id'] not in hidden} for e in lookup.values()}
  if any(fresh.values()):
   stacks=self.active_stacks(db,reviewed)
   hidden,reviewed,twins=self.rendition_view(db,hidden,reviewed,stacks)
   reserved={p for _,group in queue.values() for p in group}
   for eid,additions in fresh.items():
    if not additions:continue
    for cover,others in stacks.get(eid,{}).values():
     if cover not in twins:reserved.update([cover,*others])
    additions=additions-twins
    if not additions-reserved:continue
    e=lookup[eid]
    for ident,group in self.group_event(e,hidden,reviewed,True,cached=True).items():
     if additions.intersection(group) and reserved.isdisjoint(group):
      queue[ident]=(e,group);reserved.update(group)
  report=json.loads(row[1])
  report['newAnswers']=db.execute("SELECT count(*) FROM event_series_choices WHERE id>? AND source='album'",(row[2],)).fetchone()[0]
  return queue,report

 def stack_list(self, offset=0, focus=''):
  """Stacks that stand now, for a quick look: the least certain automatic choices first. Any frame can be made the shown one."""
  events={e['id']:e for e in self.store.events() if not e.get('deleted')};hidden=self.hidden_ids();edits=self.store.all()
  with contextlib.closing(self.store.connect()) as db:
   active=self.active_stacks(db)
   rows=db.execute('SELECT id,event,score,picked FROM photo_stacks ORDER BY score DESC,id').fetchall()
   last=db.execute("SELECT batch,max(at),count(*) FROM photo_stacks WHERE batch LIKE 'auto-%' GROUP BY batch ORDER BY max(at) DESC LIMIT 1").fetchone()
   recent=db.execute('SELECT batch,at,json_array_length(installed) FROM scene_restore').fetchone()
   if recent and (not last or recent[1]>=last[1]):last=recent
  live=[]
  for ident,event_id,score,picked in rows:
   stack=active.get(event_id,{}).get(ident);event=events.get(event_id)
   if not stack or not event:continue
   index={p['id']:p for p in event['photos'] if p['id'] not in hidden};members=[i for i in (stack[0],*stack[1]) if i in index]
   if stack[0] in index and len(members)>1:live.append((ident,event,score,bool(picked) and picked!=stack[0],stack[0],sorted((index[i] for i in members),key=lambda p:(p.get('date',''),p['id']))))
  live.sort(key=lambda x:x[0]!=focus)  # a stack opened from the album comes first
  offset=max(0,min(int(offset),max(len(live)-1,0)))
  cards=[{'id':ident,'event':event['id'],'eventTitle':edits.get(event['id'],{}).get('title') or event.get('title',''),'date':photos[0].get('date',''),
   'chance':score,'changed':changed,'photos':[{'id':p['id'],'shown':p['id']==shown,'preview':p.get('preview') or p['src'],'full':p['src']} for p in photos]}
   for ident,event,score,changed,shown,photos in live[offset:offset+STACK_PAGE]]
  return {'available':bool(getattr(self.store,'uploads',None)),'total':len(live),'tucked':sum(len(x[5])-1 for x in live),'offset':offset,'page':STACK_PAGE,'stacks':cards,
          'last':{'batch':last[0],'at':last[1],'stacks':last[2]} if last else None}

 def stack_update(self,db,ident):
  # Both stack operations must see an active group and its current visible
  # members. Read the catalogue before taking the writer, including signal ten.
  provider=getattr(self,'training_snapshots',{}).get('series')
  for _ in range(4):
   before=db.execute('PRAGMA data_version').fetchone()
   view=provider.snapshot(db) if provider else None
   index=view.index if view else self.review_index()
   if not view:self.hidden_ids()
   visible=view.visible if view else self.live_photos
   db.execute('BEGIN IMMEDIATE')
   if db.execute('PRAGMA data_version').fetchone()!=before:
    db.rollback()
    continue
   row=db.execute('SELECT event,cover,alternate,members FROM photo_stacks WHERE id=?',(ident,)).fetchone()
   if not row or ident not in self.active_stacks(db,event=row[0]).get(row[0],{}):break
   members=json.loads(row[3]) if row[3] else [row[1],row[2]]
   current=[p for p in members if p in visible and p in index and index[p][0]['id']==row[0]]
   if row[1] not in current or len(current)<2:break
   return row,members,current,view
  raise LookupError('This stack has changed. Refresh the page.')

 def stack_cover(self, ident, photo):
  """Show another photo of the stack in the album. Nothing is hidden or returned."""
  if not isinstance(ident,str) or not isinstance(photo,str) or not PHOTO_ID.fullmatch(photo):raise ValueError('Invalid stack choice')
  with self.import_review_lock,contextlib.closing(self.store.connect()) as db,db:
   row,members,current,view=self.stack_update(db,ident)
   if photo not in current:raise LookupError('This stack has changed. Refresh the page.')
   if row[1]==photo:return {'ok':True}
   others=[i for i in members if i!=photo]
   db.execute('UPDATE photo_stacks SET cover=?,alternate=?,members=? WHERE id=?',(photo,others[0],json.dumps([photo,*others]),ident))
   db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'stack-cover',photo,row[0],'series',getattr(self.actor,'name','') or ''))
   try:from . import series_rounds
   except ImportError:import series_rounds
   series_rounds.signal(self,db,ident,row[0],current,'cover',photo,view=view)
  return {'ok':True}

 def stack_decide(self, ident, action):
  """End a stack by the administrator's decision. 'separate': its photos show on their own from now on. 'hide': the shown photo
  stays and the others are hidden (they can be returned from the hidden list). Either way the group is not stacked again, and the
  decision teaches the "keep more than one?" model."""
  if action not in ('separate','hide') or not isinstance(ident,str):raise ValueError('Invalid stack choice')
  with self.import_review_lock,contextlib.closing(self.store.connect()) as db,db:
   row,_,members,view=self.stack_update(db,ident)
   saved=db.execute('SELECT payload,revision FROM edits WHERE id=?',(row[0],)).fetchone()
   edit,revision=(json.loads(saved[0]),saved[1]) if saved else ({},0)
   hidden=set(edit.get('hiddenPhotos',[]))
   changed=set(members)-{row[1]} if action=='hide' else set();stamp=now();name=getattr(self.actor,'name','') or ''
   kind='series-hide' if changed else 'series-different'
   choice=db.execute('INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,?,?,?,?,?,?,?)',
              (row[0],json.dumps(members),json.dumps([row[1]] if changed else members),kind,name,revision+bool(changed),stamp,'stack')).lastrowid
   if changed:
    self.store.hold(db,changed,'series',name)
    edit['hiddenPhotos']=sorted(hidden|changed)
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(row[0],json.dumps(edit,ensure_ascii=False),revision+1,stamp))
   db.executemany('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',[(stamp,kind,i,row[0],'series',name) for i in sorted(changed) or ['']])
   try:from . import series_rounds
   except ImportError:import series_rounds
   if view:view.visible=view.visible-changed
   series_rounds.signal(self,db,ident,row[0],members,'compact' if changed else 'different',view=view,choice=choice)
  return {'ok':True,'hidden':len(changed)}

 def stack_relink(self, apply=False):
  """Put stacks back with their photos. Stacks follow photos that move; this repairs stacks left behind by moves
  made before they did. A stack whose photos sit together in another event goes there. A split stack stays with its
  shown photo and keeps the photos beside it; a shown photo left alone ends the stack. Counts only unless `apply`."""
  where={p['id']:e['id'] for e in self.store.events() if not e.get('deleted') for p in e['photos']}
  moved=trimmed=ended=0
  with contextlib.closing(self.store.connect()) as db,db:
   if apply:db.execute('BEGIN IMMEDIATE')
   rows=db.execute('SELECT id,event,cover,alternate,members FROM photo_stacks').fetchall()
   for ident,event,cover,alternate,members in rows:
    ids=json.loads(members) if members else [cover,alternate];home=where.get(cover)
    if not home:continue  # the shown photo is in a removed event or gone: there is no place to follow it to
    # A photo that is in no live event (deleted for good, say) is not a reason to change the stack.
    side=[i for i in ids if where.get(i,home)==home]
    if home==event and len(side)==len(ids):continue
    if not any(i!=cover and where.get(i)==home for i in side):
     ended+=1
     if apply:db.execute('DELETE FROM photo_stacks WHERE id=?',(ident,))
     continue
    moved+=home!=event;trimmed+=len(side)!=len(ids);others=[i for i in side if i!=cover]
    if apply:db.execute('UPDATE photo_stacks SET event=?,alternate=?,members=? WHERE id=?',(home,others[0],json.dumps([cover,*others]),ident))
   if apply and moved+trimmed+ended:
    db.execute('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',(now(),'stack-relink',str(moved+ended+trimmed),'','series',getattr(getattr(self,'actor',None),'name','') or ''))
  return {'ok':True,'stacks':len(rows),'moved':moved,'trimmed':trimmed,'ended':ended,'applied':bool(apply)}

 def stack_undo(self, batch):
  """Take back one automatic run: its stacks open up again and every photo shows separately, as before the run."""
  if isinstance(batch,str) and re.fullmatch('scene-[a-f0-9]{24}',batch):return self.scene_undo(batch)
  if not isinstance(batch,str) or not re.fullmatch(r'auto-[0-9]{8}T[0-9]{6}',batch):raise ValueError('Invalid batch')
  with contextlib.closing(self.store.connect()) as db,db:removed=db.execute('DELETE FROM photo_stacks WHERE batch=?',(batch,)).rowcount
  self.log('stack-undo',str(removed),'','series')
  return {'ok':True,'removed':removed}

 def import_stacks(self, plan, batch, before_year, *, apply=False):
  """Install only exact pairs that still qualify for the wider review. Write stack metadata only."""
  if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',batch) or not isinstance(plan,list) or len(plan)>20000:
   raise ValueError('Invalid review list')
  requested={}
  for row in plan:
   if not isinstance(row,dict) or any(not isinstance(row.get(k),str) or not PHOTO_ID.fullmatch(row[k]) for k in ('event','cover','alternate')):
    raise ValueError('Invalid review list')
   a,b=row['cover'],row['alternate']
   ident=hashlib.sha256('|'.join(sorted((a,b))).encode()).hexdigest()[:24]
   if a==b or ident!=row.get('id') or ident in requested:raise ValueError('Invalid review list')
   requested[ident]=row
  wanted={r['event'] for r in plan}
  added=[];known=0
  uploads=getattr(self.store,'uploads',None)
  upload_guard=uploads.lock if apply and uploads and hasattr(uploads,'lock') else contextlib.nullcontext()
  with upload_guard,contextlib.closing(self.store.connect()) as db,db:
   if apply:db.execute('BEGIN IMMEDIATE')
   all_events=self.store.events(db)
   hidden=set(self.store.purged(db))
   for ev in all_events:hidden.update(ev.get('hiddenPhotos',[]))
   events=[e for e in all_events if e['id'] in wanted and not e.get('deleted')]
   reviewed,keepers=self.series_history(db,True)
   grouped=[(e,self.group_event(e,hidden,reviewed,True)) for e in events]
   loaded={r[0] for r in db.execute('SELECT id FROM photo_stacks')}
   used={p for (a,b,m) in db.execute('SELECT cover,alternate,members FROM photo_stacks') for p in (json.loads(m) if m else (a,b))}
   for (kept,) in db.execute("SELECT kept FROM series WHERE state='done' AND kept!=''"):keepers.update(json.loads(kept))
   for event,groups in grouped:
    visible={p['id']:p for p in event['photos'] if p['id'] not in hidden}
    effective_cover=event.get('cover') if event.get('cover') in visible else next(iter(visible),None)
    for ident,members in groups.items():
     row=requested.get(ident)
     if not row or row['event']!=event['id'] or len(members)!=2:continue
     if ident in loaded:known+=1;continue
     a,b=row['cover'],row['alternate']
     if {a,b}!=set(members) or a in used or b in used:continue
     t1,t2=(datetime.datetime.fromisoformat(visible[p]['date'][:19]) for p in (a,b))
     if t1.date()!=t2.date() or t1.year>=before_year or abs((t2-t1).total_seconds())>10:continue
     protected={p for p in members if p==effective_cover or p in keepers or
                any(visible[p].get(k) for k in ('favorite','favourite','caption','notes'))}
     if len(protected)>1:continue
     if b in protected:a,b=b,a
     added.append((ident,event['id'],a,b,batch));used.update((a,b))
   if apply:db.executemany('INSERT INTO photo_stacks(id,event,cover,alternate,batch) VALUES(?,?,?,?,?)',added)
  return {'added' if apply else 'eligible':len(added),'existing':known,'skipped':len(plan)-known-len(added)}

 def group_event(self, event, hidden, reviewed, wider, *, cached=False):
  try:
   from .uploads import event_series, family
  except ImportError:
   from uploads import event_series, family
  uploads = self.store.uploads
  visible = [p for p in event['photos'] if p['id'] not in hidden]
  if len(visible) < 2:
   return {}
  if cached:
   # One album visit reads metadata for every event. Re-read fingerprints only
   # for events whose visible members, capture data, tags or decisions changed.
   key = (uploads.base_key, tuple((p['id'],p.get('date'),tuple(family(p)),
          frozenset(reviewed.get(p['id'],()))) for p in visible))
   previous = self.wider_cache.get(event['id'])
   if previous and previous[0] == key:
    return previous[1]
  groups = event_series(visible, uploads.event_fingerprints(visible), reviewed, wider=wider)
  candidates = {hashlib.sha256('|'.join(sorted(group)).encode()).hexdigest()[:24]:group for group in groups}
  if cached:
   self.wider_cache[event['id']] = (key,candidates)
  return candidates

 def review_events(self):
  uploads = getattr(self.store, 'uploads', None)
  if not uploads:
   raise ValueError('Uploaded photos are unavailable')
  events = self.store.events()
  if not uploads.index_ready:
   raise RuntimeError('Photo index is being prepared. Try again shortly.')
  return events

 @staticmethod
 def standing_covers(stacks):
  # A group can bring along a whole standing stack, never a lone alternate.
  return {p:cover for cover,others in stacks.values() for p in others}

 def event_candidates(self, db, event_id, *, wider=False):
  event = next((e for e in self.review_events() if e['id'] == event_id and not e.get('deleted')), None)
  if event is None:
   raise LookupError('Event not found. Refresh the album.')
  reviewed, keepers = self.series_history(db, wider)
  hidden=all_hidden=self.hidden_ids()
  active=self.active_stacks(db,reviewed if wider else None,event_id)
  if wider:hidden,reviewed,_=self.rendition_view(db,hidden,reviewed,active)
  owners=self.standing_covers(active.get(event_id,{}))
  groups=self.group_event(event, hidden, reviewed, wider)
  return event,{k:g for k,g in groups.items() if all(owners.get(p,p) in g for p in g)},keepers,active.get(event_id,{}),all_hidden

 def album_series_list(self, focus='', *, refresh=False):
  """A resumable all-years review over live events. Only explicit choices are persisted."""
  if not getattr(self.store, 'uploads', None):
   return {'collapse':True,'available':False,'open':0,'series':[],'next':None,'undo':None}
  events = self.review_events()
  hidden = self.hidden_ids()
  with contextlib.closing(self.store.connect()) as db:
   reviewed, _ = self.series_history(db, True)
   stacks = self.active_stacks(db,reviewed)
   last = db.execute("""SELECT id,event,revision,action,photos FROM event_series_choices c
    WHERE id=(SELECT max(id) FROM event_series_choices WHERE source='album' AND admin=?)
    AND NOT EXISTS (SELECT 1 FROM event_series_choices newer WHERE newer.event=c.event AND newer.id>c.id)""",
    (self.actor.name,)).fetchone()
   if last and last[3]=='series-collapse':
    try:from . import series_choices
    except ImportError:import series_choices
    if not series_choices.can_undo(db,last[1],last[4],last[0],stacks.get(last[1],{})):last=None
  if refresh:
   self.wider_cache.clear()
  with contextlib.closing(self.store.connect()) as db:
   queue,report=self.scene_pending(db,events,hidden,reviewed)
   if queue is None:hidden,reviewed,_=self.rendition_view(db,hidden,reviewed,stacks)
  legacy=queue is None
  if legacy:queue={}
  for event in (events if legacy else []):
   if not event.get('deleted'):
    for ident, group in self.group_event(event, hidden, reviewed, True, cached=True).items():
     if ident not in stacks.get(event['id'],{}):queue.setdefault(ident, (event,group))
  owners={eid:self.standing_covers(group) for eid,group in stacks.items()}
  queue={k:(e,g) for k,(e,g) in queue.items() if all(owners.get(e['id'],{}).get(p,p) in g for p in g)}
  edits = self.store.all()
  undo = {'event':last[1],'choice':last[0]} if last and last[2] == edits.get(last[1],{}).get('revision',0) else None
  ids = list(queue)
  chosen = focus if focus in queue else next(iter(queue),None)
  cards = []
  if chosen:
   event, group = queue[chosen]
   title = edits.get(event['id'],{}).get('title') or event.get('title','')
   cards.append(self.event_series_card(event,chosen,group,title,True,set()))
  following = ids[(ids.index(chosen)+1) % len(ids)] if len(ids)>1 else None
  return {'collapse':True,'available':True,'compact':report,'progress':self.scene_progress,'series':cards,'open':len(ids),'next':following,'undo':undo}

 def event_series_list(self, event_id, focus, *, wider=False):
  with contextlib.closing(self.store.connect()) as db:
   event, groups, keepers, stacks, _ = self.event_candidates(db, event_id, wider=wider)
   groups={i:g for i,g in groups.items() if i not in stacks or i==focus}
   last = db.execute('SELECT id,admin,revision,action,photos FROM event_series_choices WHERE event=? ORDER BY id DESC LIMIT 1', (event_id,)).fetchone()
   if last and last[3]=='series-collapse':
    try:from . import series_choices
    except ImportError:import series_choices
    if not series_choices.can_undo(db,event_id,last[4],last[0],stacks):last=None
  edit = self.store.all().get(event_id, {})
  chosen = focus if focus in groups else next(iter(groups), None)
  cards = []
  title = edit.get('title') or event.get('title', '')
  if chosen:
   cards.append(self.event_series_card(event, chosen, groups[chosen], title, wider, keepers))
  undo = last[0] if last and last[1] == self.actor.name and last[2] == edit.get('revision',0) else None
  return {'collapse':True,'available':True,'series':cards,'groups':list(groups),'open':len(groups),'title':title,
          'year':event['start'][:4] or 'unknown','undo':undo}

 def event_series_card(self, event, chosen, group, title, wider, keepers):
  index = {p['id']: (event, p, False) for p in event['photos']}
  frames = self.series_members((chosen, event['id'], json.dumps(group)), index)
  if wider or keepers.intersection(group):
   for frame in frames:
    frame['keep'] = wider or frame['cover'] or frame['id'] in keepers
  photos = [{**{k:f[k] for k in ('id','date','hidden','cover','sharp','keep')},
             'preview':f['p'].get('preview') or f['p']['src'], 'full':f['p']['src']} for f in frames]
  return {'id':chosen,'event':event['id'],'eventTitle':title,'date':photos[0]['date'],'photos':photos}

 def event_series_change(self, event_id, payload, undo=False, *, wider=False, album=False):
  # Validate membership, record the choice and update visibility in one transaction.
  try:from . import series_choices
  except ImportError:import series_choices
  # A second admin or a stale tab cannot apply the same suggestion twice.
  with self.import_review_lock,opened(self.store.db,timeout=10) as db:
   # Read the catalogue and fingerprints before taking a write lock. The
   # choice itself ends older stacks, so keep their pre-choice membership.
   for _ in range(4):
    version=db.execute('PRAGMA data_version').fetchone()
    event, groups, _, active, all_hidden = self.event_candidates(db, event_id, wider=wider)
    if album and not undo:
     reviewed,_=self.series_history(db,True)
     queue,_=self.scene_pending(db,[event],all_hidden,reviewed)
     if queue is not None:groups={i:g for i,(_,g) in queue.items()}
    db.execute('BEGIN IMMEDIATE')
    if db.execute('PRAGMA data_version').fetchone()==version:break
    db.rollback()
   else:raise FileExistsError
   row = db.execute('SELECT payload,revision FROM edits WHERE id=?', (event_id,)).fetchone()
   edit, revision = (json.loads(row[0]), row[1]) if row else ({},0)
   hidden = set(event.get('hiddenPhotos', []))
   stamp = now()
   if undo:
    last = db.execute('SELECT id,admin,revision,photos,kept,action FROM event_series_choices WHERE event=? ORDER BY id DESC LIMIT 1', (event_id,)).fetchone()
    if not last or type(payload.get('choice')) is not int or last[:3] != (payload['choice'],self.actor.name,revision):
     raise FileExistsError()
    if album and db.execute("SELECT max(id) FROM event_series_choices WHERE source='album' AND admin=?",
                            (self.actor.name,)).fetchone()[0] != last[0]:
     raise FileExistsError()
    photos, kept = set(json.loads(last[3])), set(json.loads(last[4]))
    if last[5]=='series-collapse':
     if photos & all_hidden:raise FileExistsError()
     series_choices.undo(db,event_id,photos,last[0],self.actor.name,active)
     changed=set()
    else:changed = photos - kept
    if not photos <= {p['id'] for p in event['photos']} or not changed <= hidden or photos & self.store.purged(db):
     raise FileExistsError()
    # Do not consume the undo record if its own holds are missing. Other
    # active reasons may legitimately leave some of the frames hidden.
    if any(not db.execute("SELECT 1 FROM photo_hold WHERE photo=? AND reason='series' AND released IS NULL",
                          (photo,)).fetchone() for photo in changed):
     raise FileExistsError()
    freed = self.store.release(db,changed,'series')
    if changed - freed - self.store.active_holds(db):
     raise FileExistsError()
    changed = freed
    hidden -= changed
    action = 'series-undo'
    db.execute('DELETE FROM event_series_choices WHERE id=?', (last[0],))
    if db.execute("""UPDATE training_answer SET undone=? WHERE module='series'
                  AND signal IS NOT NULL AND undone IS NULL AND json_valid(signal)
                  AND json_extract(signal,'$.choice')=?""",(time.time(),last[0])).rowcount:
     db.execute("UPDATE training_module SET revision=revision+1 WHERE module='series'")
   else:
    group = groups.get(payload.get('series')) if isinstance(payload.get('series'),str) else None
    owners=self.standing_covers(active)
    if not group or any(owners.get(p,p) not in group for p in group):
     raise FileExistsError()
    keep = payload.get('keep')
    if not isinstance(keep,list) or any(not isinstance(i,str) or i not in group for i in keep) or len(set(keep)) != len(keep):
     raise ValueError('Invalid series choice')
    if any(type(payload.get(k,False)) is not bool for k in ('different','collapse','hide')):
     raise ValueError('Invalid series choice')
    different=payload.get('different',False);hide=payload.get('hide',False)
    extras=set(group)-set(keep)
    if (different and extras) or (hide and payload.get('collapse')) or (not hide and not keep):
     raise ValueError('Invalid series choice')
    changed=extras if hide else set()
    self.store.hold(db,changed,'series',self.actor.name)
    hidden.update(changed)
    action = 'series-different' if different else ('series-hide' if changed else 'series-keep')
    if extras and not hide:action='series-collapse'
    source = 'album' if album else 'event'
    choice=db.execute('INSERT INTO event_series_choices(event,photos,kept,action,admin,revision,at,source) VALUES(?,?,?,?,?,?,?,?)',
               (event_id,json.dumps(group),json.dumps(keep),action,self.actor.name,revision+bool(changed),stamp,source)).lastrowid
    if action=='series-collapse':
     series_choices.collapse(db,event_id,group,keep,self.actor.name,choice,stamp,active)
   if changed:
    edit['hiddenPhotos'] = sorted(hidden)
    db.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)', (event_id,json.dumps(edit,ensure_ascii=False),revision+1,stamp))
   db.executemany('INSERT INTO admin_log(at,action,photo,event,kind,admin) VALUES(?,?,?,?,?,?)',
                  [(stamp,action,i,event_id,'series',self.actor.name) for i in sorted(changed) or ['']])
  return {'ok':True,'hidden':0 if undo else len(changed),'returned':len(changed) if undo else 0}

 def series_scan(self):
  """Look for series of near-identical frames in the whole album and queue the new ones for review. Hides nothing."""
  uploads=getattr(self.store,'uploads',None)
  if not uploads:raise ValueError('Uploaded photos are unavailable')
  try:from .uploads import find_series
  except ImportError:from uploads import find_series
  events=self.store.events();found=find_series(events,uploads.fingerprints(),self.store.purged());stamp=now()
  # Only series that still have something to compact: at least two frames in the album now.
  hidden={i for e in events if not e.get('deleted') for i in e.get('hiddenPhotos',[])};found=[s for s in found if sum(i not in hidden for i in s['photos'])>=2]
  rows=[(hashlib.sha256('|'.join(sorted(s['photos'])).encode()).hexdigest()[:24],s['event'],json.dumps(s['photos']),stamp) for s in found]
  with contextlib.closing(self.store.connect()) as db,db:
   db.execute('BEGIN IMMEDIATE')
   before=db.execute('SELECT count(*) FROM series').fetchone()[0]
   db.executemany('INSERT OR IGNORE INTO series(id,event,photos,created_at) VALUES(?,?,?,?)',rows)
   added=db.execute('SELECT count(*) FROM series').fetchone()[0]-before
   waiting=db.execute("SELECT count(*) FROM series WHERE state='open'").fetchone()[0]
  self.log('series-scan',str(added),'','series')
  return {'ok':True,'found':len(found),'added':added,'open':waiting}
 def sharp(self,photo_id,p,remember=True):
  """Sharpness of one photo, measured once from its preview file and remembered (a trial run measures without remembering)."""
  with contextlib.closing(self.store.connect()) as db:row=db.execute('SELECT sharp FROM photo_quality WHERE photo=?',(photo_id,)).fetchone()
  if row:return row[0]
  try:from .uploads import sharpness
  except ImportError:from uploads import sharpness
  try:value=sharpness(self.file_of(p,'preview'))
  except (OSError,LookupError,ValueError):return 0
  if not remember:return value
  with contextlib.closing(self.store.connect()) as db,db:db.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,?)',(photo_id,value))
  return value
 def series_members(self,row,index):
  """A queued series as it stands now: its frames that still exist, with the proposal of which to keep."""
  ident,event_id,photos=row;frames=[]
  for photo in json.loads(photos):
   if photo in index:e,p,hidden=index[photo];frames.append({'id':photo,'hidden':hidden,'date':p.get('date',''),'cover':e.get('cover')==photo,'sharp':self.sharp(photo,p),'p':p,'e':e})
  if len(frames)<2:return None
  # Proposal: the event cover always stays; otherwise the sharpest frame, or the two sharpest of five or more.
  # Frames an administrator has already hidden are not proposed again: the choice is among those still in the album.
  pool=[f for f in frames if not f['hidden']] or frames
  best=sorted(pool,key=lambda f:(-f['sharp'],f['date'],f['id']))[:2 if len(pool)>=5 else 1]
  for f in frames:f['keep']=f['cover'] or f in best
  return frames
 def series_list(self):
  """Series waiting for a decision, newest first, a few at a time. A series with fewer than two frames left is closed quietly."""
  index=self.review_index();edits=self.store.all();gone=[];ready=[]
  with contextlib.closing(self.store.connect()) as db:rows=db.execute("SELECT id,event,photos FROM series WHERE state='open'").fetchall()
  dated=[]
  for row in rows:
   present=[index[i][1].get('date','') for i in json.loads(row[2]) if i in index]
   if len(present)<2:gone.append((now(),row[0]))
   else:dated.append((min(present),row))
  for _,row in sorted(dated,key=lambda x:x[0],reverse=True)[:SERIES_PAGE]:
   frames=self.series_members(row,index);e=frames[0]['e']
   shown=lambda f,size:f"/api/admin/media/{f['id']}/{size}" if f['hidden'] else f['p'].get(size) or f['p']['src']
   ready.append({'id':row[0],'event':e['id'],'eventTitle':edits.get(e['id'],{}).get('title') or e.get('title',''),'date':frames[0]['date'],
    'photos':[{'id':f['id'],'hidden':f['hidden'],'cover':f['cover'],'keep':f['keep'],'date':f['date'],'sharp':f['sharp'],'preview':shown(f,'preview'),'full':shown(f,'full')} for f in frames]})
  if gone:
   with contextlib.closing(self.store.connect()) as db,db:db.executemany("UPDATE series SET state='gone',decided_at=? WHERE id=?",gone)
  with contextlib.closing(self.store.connect()) as db:decided=db.execute("SELECT count(*) FROM series WHERE state IN ('done','skipped')").fetchone()[0]
  return {'open':len(dated),'decided':decided,'series':ready,'available':bool(getattr(self.store,'uploads',None))}
 def series_decide(self,ident,keep,skip=False):
  """The administrator's choice for one series: the frames to keep (possibly none) stay in (or return to) the album and the others are hidden;
  or the series is skipped untouched. Either way it is not offered again. What was proposed is stored next to what was chosen."""
  if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{24}',ident):raise LookupError('Series not found')
  with contextlib.closing(self.store.connect()) as db:row=db.execute("SELECT id,event,photos FROM series WHERE id=? AND state='open'",(ident,)).fetchone()
  index=self.review_index();frames=self.series_members(row,index) if row else None
  if not frames:raise LookupError('This series is no longer waiting for review. Refresh the page.')
  members=[f['id'] for f in frames];proposed=[f['id'] for f in frames if f['keep']];who=getattr(self.actor,'name','') or ''
  if skip is True:
   with contextlib.closing(self.store.connect()) as db,db:db.execute("UPDATE series SET state='skipped',decided_at=?,admin=?,proposed=? WHERE id=?",(now(),who,json.dumps(proposed),ident))
   self.log('series-skip','',row[1],'series');return {'ok':True,'series':ident,'hidden':0,'returned':0}
  # An empty list is a valid choice: none of the frames stays.
  if not isinstance(keep,list) or len(set(map(str,keep)))!=len(keep) or any(i not in members for i in keep):raise ValueError('Invalid series choice')
  with self.import_review_lock,opened(self.store.db,timeout=10) as db:
   current=self.locked_events(db)
   if set(members)&self.store.purged(db):raise FileExistsError
   if not db.execute("UPDATE series SET state='done',decided_at=?,admin=?,proposed=?,kept=? WHERE id=? AND state='open'",(now(),who,json.dumps(proposed),json.dumps([i for i in members if i in keep]),ident)).rowcount:raise FileExistsError
   hide,back,_=self.decide_holds(db,current,'series',set(members)-set(keep),set(keep),who)
  events={f['id']:f['e']['id'] for f in frames}
  for i in sorted(hide):self.log('series-hide',i,events[i],'series')
  for i in sorted(back):self.log('series-return',i,events[i],'series')
  if not hide and not back:self.log('series-keep','',row[1],'series')
  return {'ok':True,'series':ident,'hidden':len(hide),'returned':len(back)}
 def album_deletions(self):
  with contextlib.closing(self.store.connect()) as db:return {'photos':[r[0] for r in db.execute("SELECT photo FROM admin_purged WHERE kind='album' ORDER BY at")]}
 def media(self,photo,size):
  """An administrator's view of any photo the album still has: a hidden photo, or one in an event that is in the album.
  Review pages open visible photos full size too (Pets, training rounds), so this is not limited to hidden photos."""
  try:e,p=self.find(photo)
  except LookupError:
   item=self.review_index().get(photo) if isinstance(photo,str) and PHOTO_ID.fullmatch(photo) else None
   if not item or item[0].get('deleted'):raise
   p=item[1]
  return self.file_of(p,size)
 def file_of(self,p,size):
  """The image file of a photo record in the given size (full, preview or thumb)."""
  url=p['src'] if size=='full' else p.get(size) or p['src']
  match=re.fullmatch('/api/upload-media/([a-f0-9]{32})/(full|preview|thumb)',url)
  if match:
   uploads=getattr(self.store,'uploads',None)
   if not uploads:raise LookupError('Photo not found')
   return uploads.media(*match.groups())
  path=(self.store.webroot/url.lstrip('/')).resolve()
  if not path.is_relative_to(self.store.webroot.resolve()) or not path.is_file():raise LookupError('Photo not found')
  return path
CSP_POLICY="default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; object-src 'none'; frame-ancestors 'none'"

def etag_matches(header,etag):
 if not header:return False
 raw=header.strip()
 if raw=='*':return True
 target=etag[2:] if etag.startswith('W/') else etag
 for part in raw.split(','):
  token=part.strip()
  if token.startswith('W/'):token=token[2:].strip()
  if token==target:return True
 return False

class _CountedReader:
 def __init__(self,handler):self.h=handler
 def read(self,n=-1):
  chunk=self.h.rfile.read(n)
  if self.h._body_left>0:self.h._body_left=max(0,self.h._body_left-len(chunk))
  return chunk

class _HeaderDeadlineState:
 def __init__(self,header_timeout):
  self.deadline=None
  self.idle_wait=None
  self.header_timeout=header_timeout

class Handler(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 header_timeout=15.0
 keepalive_idle_timeout=5.0
 def log_message(self,*args):pass
 def setup(self):
  super().setup()
  state=_HeaderDeadlineState(self.header_timeout)
  self._raw_io=state
  raw=getattr(getattr(self,'rfile',None),'raw',None)
  if raw is not None and hasattr(raw,'readinto'):
   idle=getattr(self.server,'_idle_conns',None)
   lock=getattr(self.server,'_conn_lock',None)
   orig_readinto=raw.readinto
   sock=self.connection
   def readinto(b):
    if state.idle_wait is not None:
     with contextlib.suppress(OSError):sock.settimeout(state.idle_wait)
     n=orig_readinto(b)
     state.idle_wait=None
     if idle is not None and lock is not None:
      with lock:idle.discard(sock)
     if n:state.deadline=time.monotonic()+state.header_timeout
     return n
    if state.deadline is not None:
     rem=state.deadline-time.monotonic()
     if rem<=0:raise TimeoutError
     with contextlib.suppress(OSError):sock.settimeout(rem)
    return orig_readinto(b)
   raw.readinto=readinto
 def handle(self):
  if getattr(self.connection,'gettimeout',lambda:None)() is None:
   with contextlib.suppress(OSError):self.connection.settimeout(30)
  self._io_timeout=getattr(self.connection,'gettimeout',lambda:30)() or 30
  self.close_connection=True
  self._body_left=0
  self._headers_flushed=False
  self._raw_io.idle_wait=None
  self._raw_io.deadline=time.monotonic()+self.header_timeout
  try:self.handle_one_request()
  except (ConnectionResetError,BrokenPipeError,OSError):
   self.close_connection=True
   return
  idle=getattr(self.server,'_idle_conns',None)
  lock=getattr(self.server,'_conn_lock',None)
  while not self.close_connection and not getattr(self.server,'_closing',False):
   if idle is not None and lock is not None:
    with lock:
     if getattr(self.server,'_closing',False):break
     idle.add(self.connection)
   self._headers_flushed=False
   self._raw_io.header_timeout=self.header_timeout
   self._raw_io.deadline=None
   self._raw_io.idle_wait=min(self.keepalive_idle_timeout,self._io_timeout)
   try:self.handle_one_request()
   except (ConnectionResetError,BrokenPipeError,OSError):
    self.close_connection=True
   finally:
    self._raw_io.idle_wait=None
    self._raw_io.deadline=None
    if idle is not None and lock is not None:
     with lock:idle.discard(self.connection)
 def parse_request(self):
  idle=getattr(self.server,'_idle_conns',None)
  lock=getattr(self.server,'_conn_lock',None)
  if idle is not None and lock is not None:
   with lock:idle.discard(self.connection)
  if getattr(self,'_raw_io',None) is not None and self._raw_io.deadline is None:
   self._raw_io.idle_wait=None
   self._raw_io.deadline=time.monotonic()+self.header_timeout
  self._body_left=0
  self._sent_headers=set()
  self._headers_flushed=False
  self._response_code=200
  ok=super().parse_request()
  if getattr(self,'_raw_io',None) is not None:
   self._raw_io.deadline=None
   self._raw_io.idle_wait=None
  with contextlib.suppress(OSError):self.connection.settimeout(getattr(self,'_io_timeout',30))
  if not ok:return False
  if 'Transfer-Encoding' in self.headers:self._body_left=-1
  elif 'Content-Length' in self.headers:
   try:self._body_left=max(0,int(self.headers.get('Content-Length','0')))
   except ValueError:self._body_left=-1
  return True
 def _read_body(self,size):
  data=self.rfile.read(size)
  if self._body_left>0:self._body_left=max(0,self._body_left-len(data))
  return data
 def _write_body(self,body):
  if self.command=='HEAD' or not body:return
  try:self.wfile.write(body)
  except (BrokenPipeError,ConnectionResetError):self.close_connection=True
 def send_response_only(self,code,message=None):
  self._sent_headers=set()
  self._response_code=code
  super().send_response_only(code,message)
 def send_header(self,keyword,value):
  if not hasattr(self,'_sent_headers'):self._sent_headers=set()
  self._sent_headers.add(keyword.lower())
  super().send_header(keyword,value)
 def end_headers(self):
  sent=getattr(self,'_sent_headers',set())
  if 'x-content-type-options' not in sent:self.send_header('X-Content-Type-Options','nosniff')
  if 'cross-origin-resource-policy' not in sent:
   corp='cross-origin' if getattr(self,'command','')=='HEAD' and urlsplit(getattr(self,'path','')).path=='/tv.html' else 'same-origin'
   self.send_header('Cross-Origin-Resource-Policy',corp)
  if 'content-security-policy' not in sent:self.send_header('Content-Security-Policy',CSP_POLICY)
  if (getattr(self,'_body_left',0)!=0 or getattr(self,'close_connection',False)) and 'connection' not in sent:
   self.send_header('Connection','close')
   self.close_connection=True
  if 'content-length' not in sent and 'transfer-encoding' not in sent:
   code=getattr(self,'_response_code',200)
   if code==304 or (100<=code<200):
    pass
   elif code==204 or getattr(self,'command','')=='HEAD':
    self.send_header('Content-Length','0')
   elif 'connection' not in sent:
    self.send_header('Connection','close')
    self.close_connection=True
  self._headers_flushed=True
  super().end_headers()
 def reply_bytes(self,status,body,headers=()):
  empty=status in (204,304)
  self.send_response(status)
  if not empty:self.send_header('Content-Type','application/json; charset=utf-8')
  if status!=304:self.send_header('Content-Length','0' if empty else str(len(body)))
  self.send_header('Cache-Control','no-store')
  self.send_header('X-Content-Type-Options','nosniff')
  for k,v in headers:self.send_header(k,v)
  self.end_headers()
  # A denied or missing TV page also needs a bodyless HEAD response.
  if not empty:self._write_body(body)
 def reply(self,status,data,headers=()):
  body=b'' if status in (204,304) else json.dumps(data,ensure_ascii=False).encode('utf-8')
  self.reply_bytes(status,body,headers)
 def send_download(self,kind,name,fallback,body=None):
  """Headers of a file the browser saves; the body follows here, or is streamed by the caller."""
  self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Disposition',f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}")
  if body is not None:self.send_header('Content-Length',str(len(body)))
  else:self.send_header('Connection','close');self.close_connection=True
  self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
  if body is not None:self._write_body(body)
 def stream_file(self,path,content_type,cache,*,use_etag=False,headers=()):
  if use_etag:
   st=path.stat()
   tag=f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
   if etag_matches(self.headers.get('If-None-Match'),tag):
    self.send_response(304)
    self.send_header('Cache-Control',cache)
    self.send_header('ETag',tag)
    for k,v in headers:self.send_header(k,v)
    self.end_headers()
    return
  with path.open('rb') as f:
   st=os.fstat(f.fileno())
   tag=f'"{st.st_mtime_ns:x}-{st.st_size:x}"' if use_etag else None
   if tag and etag_matches(self.headers.get('If-None-Match'),tag):
    self.send_response(304)
    self.send_header('Cache-Control',cache)
    self.send_header('ETag',tag)
    for k,v in headers:self.send_header(k,v)
    self.end_headers()
    return
   self.send_response(200)
   self.send_header('Content-Type',content_type)
   self.send_header('Content-Length',str(st.st_size))
   self.send_header('Cache-Control',cache)
   if tag:self.send_header('ETag',tag)
   self.send_header('X-Content-Type-Options','nosniff')
   for k,v in headers:self.send_header(k,v)
   self.end_headers()
   if self.command=='HEAD':return
   remaining=st.st_size
   try:
    while remaining>0:
     chunk=f.read(min(65536,remaining))
     if not chunk:break
     remaining-=len(chunk)
     self.wfile.write(chunk)
    if remaining>0:self.close_connection=True
   except (BrokenPipeError,ConnectionResetError):
    self.close_connection=True
 def send_jpeg(self,path,cache,*,use_etag=False,headers=()):
  self.stream_file(path,'image/jpeg',cache,use_etag=use_etag,headers=headers)
 def secure_request(self):
  # home_handler verifies the peer and forwarded client before any route can reach this.
  if isinstance(self.connection,ssl.SSLSocket) or bool(getattr(self.server,'proxy_url',None)):
   return True
  if 'proxy_url' in getattr(self.server,'__dict__',{}):
   return False
  peer=self.client_address[0] if getattr(self,'client_address',None) else ''
  if not _loopback_ip(peer) or self.headers.get_all('X-Forwarded-Proto')!=['https']:
   return False
  return ('X-Real-IP' in self.headers or 'X-Forwarded-For' in self.headers) and self.from_lan()
 def allowed(self):
  if len(self.headers.get_all('Host',[]))!=1 or len(self.headers.get_all('Origin',[]))>1:
   self.reply(403,{'error':'Invalid site address'});return False
  raw_host=self.headers.get('Host','')
  if not re.fullmatch(r'[A-Za-z0-9.-]+(?::[0-9]{1,5})?',raw_host):
   self.reply(403,{'error':'Invalid site address'});return False
  host=raw_host.split(':')[0].lower()
  if host not in self.server.hosts:self.reply(403,{'error':'Invalid site address'});return False
  origin=self.headers.get('Origin')
  if origin is not None and self.secure_request() and origin!='https://'+self.headers.get('Host'):self.reply(403,{'error':'Invalid request origin'});return False
  if origin and (urlsplit(origin).scheme not in ('http','https') or urlsplit(origin).netloc!=self.headers.get('Host')):self.reply(403,{'error':'Invalid request origin'});return False
  return True
 def do_GET(self):
  if not self.allowed():return
  path=urlsplit(self.path).path
  if path.startswith('/api/admin/'):return self.admin_request('GET',path)
  turn=re.fullmatch('/api/rotated/([A-Za-z0-9_-]{1,160})/([123])/(thumb|preview|full)',path)
  if turn:
   try:body=photo_turns.jpeg(self.server.admin,turn[1],int(turn[2]),turn[3])
   except (OSError,ValueError,LookupError):return self.reply(404,{'error':'Photo not found'})
   self.send_response(200);self.send_header('Content-Type','image/jpeg');self.send_header('Content-Length',str(len(body)))
   self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff')
   self.end_headers();self._write_body(body);return
  if path=='/api/tls/ca':
   if getattr(self.server,'proxy_url',None) or getattr(self.server,'own_certificate',False):
    return self.reply(404,{'error':'Home HTTPS has not been configured yet'})
   body=getattr(self.server,'public_ca',None)
   if body is None:
    if not PUBLIC_CA.is_file():return self.reply(404,{'error':'Home HTTPS has not been configured yet'})
    body=PUBLIC_CA.read_bytes()
   self.send_response(200);self.send_header('Content-Type','application/x-x509-ca-cert');self.send_header('Content-Disposition','attachment; filename="family-album-ca.crt"');self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self._write_body(body);return
  if path=='/api/settings.js':
   # Loaded by every page as a script, before it draws: the album's current name, caption, decoration and members.
   body=('window.AlbumSettings='+json.dumps(self.server.store.site_settings())+';\n').encode()
   self.send_response(200);self.send_header('Content-Type','text/javascript; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-cache');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self._write_body(body);return
  if path=='/api/settings':return self.reply(200,self.server.store.site_settings())
  if path=='/api/health':
   # Reachability is independent of terminal background failures. Never send job details here.
   with opened(self.server.store.db) as db:
    failed=db.execute("SELECT 1 FROM processing_job WHERE state='failed' LIMIT 1").fetchone() is not None
   return self.reply(200,{'ok':True,'processingFailed':failed,'version':ALBUM_VERSION,'schema':SCHEMA_VERSION,'service':'family-album-edits','photoRemoval':True,'eventRemoval':True,'uploads':bool(getattr(self.server,'uploads',None)),'adminPage':True})
  if path=='/api/album-edits':
   edits=self.server.store.all()
   for ident,edit in edits.items():
    if edit.get('deleted'):edits[ident]={'deleted':True,'revision':edit['revision']}
   return self.reply(200,{'edits':edits,'photoRemoval':True,'eventRemoval':True,'downloads':True})
  if path=='/api/favourites':return self.reply(200,{'photos':self.server.admin.favourites()})
  if path.startswith('/api/download/'):
   # Photos as files, for printing: only what the album shows, and without any descriptive data inside the files.
   try:
    match=re.fullmatch('/api/download/photo/([A-Za-z0-9_-]{1,160})',path)
    if match:name,body=self.server.admin.download_photo(match[1]);return self.send_download('image/jpeg',name,name,body)
    match=re.fullmatch('/api/download/([A-Za-z0-9_-]{20,40})',path)
    if not match:return self.reply(404,{'error':'Not found'})
    title,files=self.server.admin.download_files(match[1])
   except LookupError as e:return self.reply(404,{'error':str(e)})
   self.send_download('application/zip',title+'.zip','photos.zip')
   try:zip_stream(self.wfile.write,files)
   except (BrokenPipeError,ConnectionResetError):pass   # the download was cancelled
   return
  if path=='/api/highlights' or path.startswith('/api/highlights/'):
   # Approved highlights only, filtered again now: a photo hidden after approval is gone from the show.
   try:from . import highlights
   except ImportError:import highlights
   rest=path[len('/api/highlights'):].strip('/')
   try:
    audio=re.fullmatch('([a-f0-9]{16})/audio/([a-f0-9]{32})',rest)
    if audio:
     try:from . import music
     except ImportError:import music
     return music.stream(self,audio[2],audio[1])
    if not rest:
     admin=self.server.admin
     query=parse_qs(urlsplit(self.path).query)
     if 'after' in query:
      token=admin.highlight_changes.wait(query['after'][0])
      return self.reply(200,{'watch':token})
     # Read the generation first. A concurrent change will wake the next request immediately.
     token=admin.highlight_changes.token
     result=highlights.family_list(admin)
     if 'watch' in query:result['watch']=token
     return self.reply(200,result)
    if re.fullmatch('[a-f0-9]{16}',rest):return self.reply(200,highlights.family_one(self.server.admin,rest))
    if re.fullmatch('[a-f0-9]{16}/video',rest):
     # Only the video of the approved version, and only while it matches the photos family members see now.
     file,name=highlights._video().video_file(self.server.admin,rest[:16],True)
     return self.stream_file(file,'video/mp4','private, no-store',headers=[('Content-Disposition',f"attachment; filename=\"highlight.mp4\"; filename*=UTF-8''{quote(name)}")])
   except LookupError as e:return self.reply(404,{'error':str(e)})
   return self.reply(404,{'error':'Not found'})
  uploads=getattr(self.server,'uploads',None)
  if uploads:
   try:
    if path=='/api/uploads/status':return self.reply(200,uploads.status())
    if path=='/api/import/info':
     # For an import app (IMPORT.md): the album's name and its members, so the app can match its people to them.
     live=self.server.store.site_settings();source=live['site']['sourceLanguage']
     extra=self.server.name_checks.info(secure=self.secure_request())
     return self.reply(200,{**extra,**self.server.store.import_dates(),'contract':2,'recordsSenders':True,'backgroundImport':bool(uploads.finish_in_background),'processingProgress':bool(uploads.finish_in_background),'scans':True,'petScanReview':True,'unlabelledImport':True,'minimumMembers':True,'faceReader':bool(getattr(uploads.processing_handlers.get('faces'),'reader',None) and uploads.screening and not getattr(self.server.store,'recognition_block',None)),'album':live['site']['title'][source],'members':[{'id':m['id'],'name':m['name'][source],'aliases':m['aliases'],'kind':m.get('kind','person'),'group':m['group']} for m in live['members']]})
    if path=='/api/uploads/batches':return self.admin_request('GET','/api/admin/uploads/batches')
    match=re.fullmatch('/api/uploads/batches/([a-f0-9]{32})/plan',path)
    if match:return self.reply(200,uploads.plan(match[1]))
    if path=='/api/uploads/trips/review':return self.reply(200,uploads.trip_review())
    if path=='/api/uploads/events':
     edits=self.server.store.all()
     return self.reply(200,{'events':[{**{k:e.get(k,'') for k in ('id','title','place','start','end','kind')},**{k:v for k,v in edits.get(e['id'],{}).items() if k in ('title','place')}} for e in uploads.events() if not e.get('deleted')]})
    if re.fullmatch('/api/uploads/batches/[a-f0-9]{32}',path):return self.reply(200,uploads.sender_view(path.rsplit('/',1)[1]))
    if path=='/api/library':
     admin=self.server.admin
     return self.reply_bytes(200,admin.cached_projection_bytes(('library',),lambda:{**uploads.catalog(admin.hidden_ids()),'tripsUrl':'/api/library/trips'}))
    if path=='/api/library/trips':
     # Use the same projection as a year, once for the whole trip selection.
     admin=self.server.admin
     def build_trips():
      trips=[e for e in uploads.events() if e.get('kind')=='trip' and not e.get('deleted')]
      return {'events':[e for e in admin.public_year(trips) if e['photos']]}
     return self.reply_bytes(200,admin.cached_projection_bytes(('trips',),build_trips))
    if path=='/api/on-this-day':
     try:from . import on_this_day
     except ImportError:import on_this_day
     try:day=on_this_day.parse(parse_qs(urlsplit(self.path).query).get('date',[''])[0])
     except ValueError:return self.reply(400,{'error':'Send the date as YYYY-MM-DD'})
     return self.reply_bytes(200,on_this_day.reply(self.server.admin,uploads,day))
    # Hidden photos are left out of public responses; only their IDs stay in hiddenPhotos for the editor.
    if re.fullmatch('/api/library/year/([0-9]{4}|unknown)',path):
     year=path.rsplit('/',1)[1];admin=self.server.admin
     return self.reply_bytes(200,admin.cached_projection_bytes(('year',year),lambda:{'events':admin.public_year([e for e in uploads.events() if (e['start'][:4] or 'unknown')==year])}))
    match=re.fullmatch('/api/upload-media/([a-f0-9]{32})/(full|preview|thumb|print)',path)
    if match:return self.send_upload(*match.groups())
   except LookupError as e:
    if getattr(self,'_headers_flushed',False):self.close_connection=True;return
    return self.reply(404,{'error':str(e)})
   except Exception as e:
    error_log.report(e)
    self.close_connection=True
    if getattr(self,'_headers_flushed',False):return
    return self.reply(503,{'error':'The album is temporarily unavailable. Please try again.'})
  self.reply(404,{'error':'Not found'})
 def do_POST(self):
  if not self.allowed():return
  path=urlsplit(self.path).path
  if path.startswith('/api/admin/'):return self.admin_request('POST',path)
  if not self.from_lan():return self.reply(403,{'error':'This page is available only from the home network'})
  if path.startswith('/api/uploads/') or path.startswith('/api/import/'):
   return self.upload_request(path)
  # Event edits moved to /api/admin/events/<id>: visitors look, only a signed-in administrator edits.
  if path.startswith('/api/events/'):return self.reply(401,{'error':'Sign in on the admin page to edit events.'})
  if path not in ('/api/favourites','/api/download'):return self.reply(404,{'error':'Not found'})
  if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply(415,{'error':'JSON required'})
  if path in ('/api/favourites','/api/download'):
   try:
    size=int(self.headers.get('Content-Length','0'))
    if not 0<size<=(1024 if path=='/api/favourites' else 131072):raise ValueError('Request too large')
    payload=json.loads(self._read_body(size))
    if not isinstance(payload,dict):raise ValueError('Invalid request')
    return self.reply(200,self.server.admin.favourite(payload) if path=='/api/favourites' else self.server.admin.download_prepare(payload))
   except LookupError as e:return self.reply(404,{'error':str(e)})
   except (json.JSONDecodeError,UnicodeDecodeError):return self.reply(400,{'error':'Invalid request'})
   except ValueError as e:return self.reply(400,{'error':str(e)})
 def from_lan(self):
  """nginx already admits only the home networks; verify both the peer and any local proxy client headers."""
  peer=self.client_address[0] if getattr(self,'client_address',None) else ''
  if peer and not lan_ip(peer):return False
  has_fwd=any(k in self.headers for k in ('X-Real-IP','X-Forwarded-For','X-Forwarded-Proto'))
  if has_fwd and peer and not _loopback_ip(peer):return False
  raw=[*self.headers.get_all('X-Real-IP',[])]
  for header in self.headers.get_all('X-Forwarded-For',[]):
   raw.extend(header.split(','))
  values=[v.strip() for v in raw if v.strip()]
  if ('X-Real-IP' in self.headers or 'X-Forwarded-For' in self.headers) and not values:
   return False
  return all(lan_ip(v) for v in values)
 def send_upload(self,ident,size,admin=False,held=False):
  viewer=self.server.admin
  viewer.hidden_ids()
  batch=parse_qs(urlsplit(self.path).query).get('batch',[None])[0]
  image=self.server.uploads.upload_media(ident,size,admin=admin,held=held,batch=batch,visible='upload-'+ident in viewer.live_photos)
  if size=='print':return self.send_download('image/jpeg','photo.jpg','photo.jpg',print_copy(image))
  if admin:return self.send_jpeg(image,'private, no-store',headers=[('X-Robots-Tag','noindex, nofollow')])
  return self.send_jpeg(image,'private, no-store',use_etag=True)
 def admin_token(self):
  cookie=SimpleCookie()
  try:cookie.load(self.headers.get('Cookie',''))
  except Exception:return ''
  return cookie[ADMIN_COOKIE].value if ADMIN_COOKIE in cookie else ''
 def admin_request(self,method,path):
  admin=self.server.admin;robots=[('X-Robots-Tag','noindex, nofollow')]
  if not self.from_lan():return self.reply(403,{'error':'This page is available only from the home network'},robots)
  token=self.admin_token();name=admin.who(token);signed_in=name is not None;admin.actor.name=name or ''
  try:
   name_route=path in ('/api/admin/import/update/preview','/api/admin/import/update/apply',
                       '/api/admin/import/update/undo','/api/admin/import/update/history')
   member_route=path=='/api/admin/import/members'
   if name_route or member_route:
    if not self.secure_request() or self.headers.get_all('Origin')!=['https://'+self.headers.get('Host','')]:
     return self.reply(403,{'error':'Invalid request origin'},robots)
   if method=='GET' and path=='/api/admin/session':return self.reply(200,{'configured':admin.configured(),'authenticated':signed_in,'accounts':bool(admin.accounts()),'name':name or '',**({'setup':True} if admin.setup.open() else {}),**({'waiting':admin.inbox(session=True)['total']} if signed_in else {})},robots)
   if method=='POST' and path=='/api/admin/music':
    if not signed_in:return self.reply(401,{'error':'Sign-in needed: enter the administrator password'},robots)
    expected=('https://' if self.secure_request() else 'http://')+self.headers.get('Host','')
    if self.headers.get_all('Origin')!=[expected]:return self.reply(403,{'error':'Invalid request origin'},robots)
    try:from . import music
    except ImportError:import music
    return self.reply(200,music.upload(admin.store,self),robots)
   payload={}
   if method=='POST':
    if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply(415,{'error':'JSON required'})
    size=int(self.headers.get('Content-Length','0'))
    limit=ADMIN_REQUEST_LIMITS.get(path,65536 if path.startswith('/api/admin/highlights') else 131072 if path.startswith('/api/admin/events/') else 4096)
    if not 0<size<=limit:raise ValueError('Invalid request size')
    payload=json.loads(self._read_body(size))
    if not isinstance(payload,dict):raise ValueError('Invalid request')
   if method=='POST' and path in ('/api/admin/login','/api/admin/setup'):
    token=admin.setup.sign_up(self,payload) if path=='/api/admin/setup' else admin.login(payload.get('password'),payload.get('name'));secure='; Secure' if self.secure_request() else ''
    return self.reply(200,{'ok':True},robots+[('Set-Cookie',f'{ADMIN_COOKIE}={token}; Path=/api/admin/; HttpOnly; SameSite=Strict; Max-Age={ADMIN_SESSION_SECONDS}{secure}')])
   if method=='POST' and path=='/api/admin/logout':
    if signed_in:admin.logout(token)
    return self.reply(200,{'ok':True},robots+[('Set-Cookie',f'{ADMIN_COOKIE}=; Path=/api/admin/; HttpOnly; SameSite=Strict; Max-Age=0')])
   if not signed_in:return self.reply(401,{'error':'Sign-in needed: enter the administrator password'},robots)
   if method=='GET' and path=='/api/admin/places':
    # Type a place instead of coordinates: names come from the gazetteer that ships with the album.
    try:from . import trip_places
    except ImportError:import trip_places
    q=parse_qs(urlsplit(self.path).query).get('q',[''])[0][:80]
    up=getattr(self.server,'uploads',None)
    country=(lambda lat,lon:up.country({'lat':lat,'lon':lon})) if up else (lambda lat,lon:'')
    return self.reply(200,{'places':trip_places.search(q,country)},robots)
   merge_route=re.fullmatch(r'/api/admin/events/([^/]{1,200})/(nearby|merge|separate)',path)
   if merge_route:
    # Join two events into one (a trip that fell apart), from the album's event editor; Undo puts both back.
    up=getattr(self.server,'uploads',None)
    if not up:return self.reply(404,{'error':'Merging needs the home album service'},robots)
    ident,what=unquote(merge_route[1]),merge_route[2]
    if what=='nearby' and method=='GET':return self.reply(200,{'events':up.nearby_events(ident),'canSeparate':up.can_separate(ident)},robots)
    if what=='merge' and method=='POST':return self.reply(200,up.merge_events(ident,payload.get('with')),robots)
    if what=='separate' and method=='POST':return self.reply(200,up.separate_events(ident),robots)
    return self.reply(405,{'error':'Method not allowed'},robots)
   if method=='POST' and path.startswith('/api/admin/events/'):
    # Only a signed-in administrator edits events from the album page: title, place, notes, removed photos.
    answer=self.server.store.save(unquote(path[len('/api/admin/events/'):]),payload)
    if answer.get('deleted'):answer={k:answer[k] for k in ('ok','id','deleted','revision','updatedAt')}
    return self.reply(200,answer,robots)
   if path=='/api/admin/pets/scan' and method in ('GET','POST'):
    try:from . import pet_review
    except ImportError:import pet_review
    with admin.lock:
     if not hasattr(admin,'pet_scan'):admin.pet_scan=pet_review.Backfill(admin)
    return self.reply(200,admin.pet_scan.request(payload if method=='POST' else None),robots)
   if path=='/api/admin/privacy-scan':
    if method=='POST':admin.privacy_scan.change(payload)
    return self.reply(200,admin.privacy_scan.state(),robots)
   if path=='/api/admin/document-scan':
    if method=='POST':admin.document_scan.change(payload)
    return self.reply(200,admin.document_scan.state(),robots)
   if method=='GET' and path=='/api/admin/photo-counts':
    return self.reply(200,admin.photo_counts(),robots)
   if path=='/api/admin/turns':
    if method=='GET':
     offsets=parse_qs(urlsplit(self.path).query,keep_blank_values=True).get('offset',['0'])
     if len(offsets)!=1 or not re.fullmatch('[0-9]{1,9}',offsets[0]):raise ValueError('Invalid request')
     return self.reply(200,admin.turns.state(int(offsets[0])),robots)
    action=payload.get('action')
    if action=='start':admin.turns.start()
    elif action=='stop':admin.turns.stop()
    elif action=='save':return self.reply(200,admin.turns.save(payload),robots)
    elif action=='save-many':return self.reply(200,admin.turns.save_many(payload.get('changes')),robots)
    else:raise ValueError('Invalid request')
    return self.reply(200,admin.turns.state(),robots)
   if method=='POST' and member_route and hasattr(self.server,'name_checks'):
    try:return self.reply(200,self.server.name_checks.add_members(payload),robots)
    except FileExistsError:return self.reply(409,{'refresh':True},robots)
   if method=='POST' and name_route and hasattr(self.server,'name_checks'):
    verb=path.rsplit('/',1)[1]
    try:
     checks=self.server.name_checks
     answer=checks.preview(token,payload) if verb=='preview' else checks.change(token,verb,payload)
    except PermissionError:return self.reply(401,{'error':'Sign-in needed: enter the administrator password'},robots)
    except (ValueError,TypeError):return self.reply(400,{'error':'Invalid request'},robots)
    return self.reply(200,answer,robots)
   if method=='GET' and path=='/api/admin/uploads/batches' and getattr(self.server,'uploads',None):
    return self.reply(200,{'batches':self.server.uploads.list_batches(unfinished=True)},robots)
   discard=re.fullmatch('/api/admin/uploads/batches/([a-f0-9]{32})/discard',path)
   if method=='POST' and discard and getattr(self.server,'uploads',None):
    return self.reply(200,self.server.uploads.discard(discard[1],admin=True),robots)
   held_media=re.fullmatch('/api/admin/held-media/([a-f0-9]{32})/(full|preview|thumb|print)',path)
   if method=='GET' and held_media and getattr(self.server,'uploads',None):
    self.send_upload(*held_media.groups(),admin=True,held=True)
    admin.held_viewed(token,held_media[1])
    return
   upload=re.fullmatch('/api/admin/upload-media/([a-f0-9]{32})/(full|preview|thumb|print)',path)
   if method=='GET' and upload and getattr(self.server,'uploads',None):
    return self.send_upload(*upload.groups(),admin=True)
   if method in ('GET','POST') and path=='/api/admin/event-covers':
    off=payload.get('offset',0) if method=='POST' else parse_qs(urlsplit(self.path).query).get('offset',['0'])[0]
    if not re.fullmatch('[0-9]{1,7}',str(off)):raise ValueError('Invalid request')
    return self.reply(200,admin.cover_review(payload if method=='POST' else None,int(off)),robots)
   automatic=re.fullmatch(r'/api/admin/people/auto-name(?:/(audit|toggle|check|remove|forget|recover))?',path)
   if path.startswith('/api/admin/people') and getattr(admin.store,'recognition_block',None) and not automatic:
    raise FileExistsError
   if automatic:
    try:from . import auto_name
    except ImportError:import auto_name
    action=automatic[1] or ''
    if method=='GET' and action in ('','check','forget'):
     query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
     member=query.get('member',[''])[0]
     offsets=query.get('offset',['0'])
     if (len(offsets)!=1 or not re.fullmatch('[0-9]{1,9}',offsets[0]) or len(query.get('member',[]))>1
         or ('offset' in query and (action or not member))):
      raise ValueError('Invalid request')
     return self.reply(200,auto_name.request(admin,action,member,offset=int(offsets[0])),robots)
    if method=='POST' and action:
     return self.reply(200,auto_name.request(admin,action,payload.get('member'),payload),robots)
   if method=='POST' and path=='/api/admin/people/relative':return self.reply(200,admin.add_relative(payload),robots)
   if path in ('/api/admin/people/other-faces','/api/admin/people/other-faces/decide'):
    try:from . import other_faces
    except ImportError:import other_faces
    if method=='GET' and path.endswith('other-faces'):
     return self.reply(200,other_faces.page(admin,parse_qs(urlsplit(self.path).query)),robots)
    if method=='POST' and path.endswith('/decide'):
     return self.reply(200,other_faces.decide(admin,payload),robots)
   if method=='GET' and path=='/api/admin/people':
    query=parse_qs(urlsplit(self.path).query)
    offset=query.get('offset',['0'])[0]
    if not offset.isascii() or not offset.isdigit() or len(offset)>8:raise ValueError('Invalid request')
    return self.reply(200,admin.people.state(query.get('view',['next'])[0],query.get('person',[''])[0],int(offset)),robots)
   if method=='POST' and path=='/api/admin/people/decide':
    try:return self.reply(200,admin.people.change(payload),robots)
    except UnavailableFace as e:return self.reply(409,{'unavailableFace':str(e)},robots)
   face=re.fullmatch(r'/api/admin/people/([0-9]{1,19})/(crop|picture)',path)
   if method=='GET' and face:
    body=admin.people.picture(int(face[1]),face[2]=='picture')
    self.send_response(200);self.send_header('Content-Type','image/jpeg');self.send_header('Content-Length',str(len(body)))
    self.send_header('Cache-Control','private, no-store');self.send_header('X-Robots-Tag','noindex, nofollow')
    self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self._write_body(body);return
   if method=='GET' and path=='/api/admin/settings':return self.reply(200,admin.settings(),robots)
   if method=='POST' and path=='/api/admin/settings':return self.reply(200,admin.save_settings(payload),robots)
   if method=='POST' and path=='/api/admin/settings/reset':return self.reply(200,admin.reset_settings(),robots)
   if method=='GET' and path=='/api/admin/ready':
    secure='done' if self.secure_request() else 'needs'
    return self.reply(200,admin.readiness(secure),robots)
   if method=='POST' and path=='/api/admin/processing/retry':
    try:from . import processing
    except ImportError:import processing
    with contextlib.closing(admin.store.connect()) as db,db:
     try:result=processing.retry(db,admin.actor.name,payload)
     except FileExistsError:return self.reply(409,{'refresh':True},robots)
    return self.reply(200,result,robots)
   if method=='GET' and path=='/api/admin/processing':
    try:from . import processing
    except ImportError:import processing
    handlers=getattr(getattr(admin.store,'uploads',None),'processing_handlers',{})
    with contextlib.closing(admin.store.connect()) as db,db:
     db.execute('BEGIN')
     result=processing.progress(db,handlers)
    if getattr(getattr(admin.store,'uploads',None),'processing_error',False):result['retrying']=True
    return self.reply(200,result,robots)
   if method=='GET' and path=='/api/admin/backup':return self.reply(200,admin.backup_status(),robots)
   if method=='POST' and path=='/api/admin/backup':return self.reply(200,admin.backup_set(payload),robots)
   if method=='POST' and path=='/api/admin/backup/run':return self.reply(200,admin.backup_run(payload),robots)
   if method=='GET' and path=='/api/admin/accounts':return self.reply(200,admin.account_list(),robots)
   if method=='POST' and path=='/api/admin/accounts/add':return self.reply(200,admin.add_account(payload.get('name'),payload.get('password'),payload.get('current')),robots)
   if method=='POST' and path=='/api/admin/accounts/password':return self.reply(200,admin.change_password(payload.get('current'),payload.get('password'),token),robots)
   if method=='POST' and path=='/api/admin/accounts/remove':return self.reply(200,admin.remove_account(payload.get('name'),payload.get('current')),robots)
   if method=='GET' and path=='/api/admin/members':return self.reply(200,admin.members(),robots)
   if method=='POST' and path=='/api/admin/members':return self.reply(200,admin.save_members(payload.get('members'),payload.get('revision')),robots)
   if method=='GET' and path=='/api/admin/hidden':return self.reply(200,admin.listing(),robots)
   if method=='GET' and path=='/api/admin/review':return self.reply(200,admin.review(),robots)
   if method=='GET' and path=='/api/admin/optional-tools':return self.reply(200,admin.optional_tools(),robots)
   if path=='/api/admin/training' or path.startswith('/api/admin/training/'):
    try:from . import training
    except ImportError:import training
    route=path[len('/api/admin/training/'):]
    # A rebuild can commit twice per photo. Reserve the interval from the
    # catalogue snapshot through commit, in the same order as review_decide.
    # Previews and sampling new cards do not need this priority.
    decision=method=='POST' and route.endswith(('/answer','/restore','/undo','/return','/audit','/toggle'))
    guard=admin.import_review_lock if decision else contextlib.nullcontext()
    with guard,opened(admin.store.db,timeout=10) as db:
     match=re.fullmatch(r'photo/([A-Za-z0-9_-]{1,160})/preview',route)
     if method=='GET' and match:return self.send_jpeg(training.preview(admin,db,match[1]),'private, no-store')
     if route=='hidden' and method=='GET':
      return self.reply(200,training.filter_holds.page(admin,db,parse_qs(urlsplit(self.path).query)),robots)
     status,result=training.request(admin,db,route,method=='POST',payload)
    return self.reply(status,result,robots)
   if method=='GET' and path=='/api/admin/inbox':return self.reply(200,admin.inbox(),robots)
   if (method=='GET' and path=='/api/admin/dates') or (method=='POST' and path in ('/api/admin/dates/preview','/api/admin/dates/apply','/api/admin/dates/undo')):
    try:from . import date_edits
    except ImportError:import date_edits
    with opened(admin.store.db,timeout=10) as db:
     result=date_edits.change(admin,db,'get' if method=='GET' else path.rsplit('/',1)[1],payload,now())
    return self.reply(200,result,robots)
   if path=='/api/admin/pets' and method in ('GET','POST'):
    try:from . import pet_review
    except ImportError:import pet_review
    with contextlib.ExitStack() as stack:
     if method=='POST':
      for guard in (admin.import_review_lock,admin.people.lock):stack.enter_context(guard)
     with opened(admin.store.db,timeout=10) as db:
      result=pet_review.review(admin,db,payload if method=='POST' else None,now())
    return self.reply(200,result,robots)
   track=re.fullmatch('/api/admin/music(?:/([a-f0-9]{32})(?:/(audio|delete))?)?',path)
   if track:
    try:from . import music
    except ImportError:import music
    if track[2]=='audio':
     if method!='GET':raise LookupError('Track not found')
     return music.stream(self,track[1])
    result=music.request(admin.store,method,track[1],track[2]=='delete',payload)
    return self.reply(409 if 'usedBy' in result else 200,result,robots)
   if path=='/api/admin/highlights' or path.startswith('/api/admin/highlights/'):
    try:from . import highlights
    except ImportError:import highlights
    rest=[p for p in path[len('/api/admin/highlights'):].split('/') if p]
    if method=='GET' and len(rest)==2 and rest[1]=='video' and re.fullmatch('[a-f0-9]{16}',rest[0]):
     file,name=highlights._video().video_file(admin,rest[0],False)
     return self.stream_file(file,'video/mp4','private, no-store',headers=robots+[('Content-Disposition',f"attachment; filename=\"highlight.mp4\"; filename*=UTF-8''{quote(name)}")])
    try:result=highlights.request(admin,method,rest,payload,parse_qs(urlsplit(self.path).query,keep_blank_values=True))
    except highlights.Stale as e:return self.reply(409,{'error':str(e),'highlight':e.current},robots)
    except highlights._video().Busy as e:return self.reply(409,{'error':str(e),'busy':e.ident},robots)
    return self.reply(200,result,robots)
   if path.startswith('/api/admin/recognition/results'):
    try:from . import recognition_results as results
    except ImportError:import recognition_results as results
    rest=path[len('/api/admin/recognition/results'):].strip('/').split('/') if path!='/api/admin/recognition/results' else []
    query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
    if method=='GET' and not rest:
     return self.reply(200,results.results(admin,(query.get('kind') or ['people'])[0]),robots)
    if method=='GET' and len(rest)==1 and re.fullmatch('[a-z][a-z0-9-]{0,30}',rest[0]):
     offset,limit=(query.get('offset') or ['0'])[0],(query.get('limit') or ['48'])[0]
     if not re.fullmatch('[0-9]{1,9}',offset) or not re.fullmatch('[0-9]{1,3}',limit):raise ValueError('Invalid page')
     return self.reply(200,results.detail(admin,rest[0],(query.get('view') or ['confirmed'])[0],int(offset),int(limit)),robots)
    if method=='POST' and rest in (['undo'],) or method=='POST' and len(rest)==2 and rest[1]=='not' and re.fullmatch('[a-z][a-z0-9-]{0,30}',rest[0]):
     # The same guards as People and Pets decisions: no checkpoint or index swap in between.
     with admin.import_review_lock,admin.people.lock:
      result=results.undo(admin,payload,now()) if rest==['undo'] else results.not_this(admin,rest[0],payload,now())
     return self.reply(200,result,robots)
    return self.reply(404,{'error':'Not found'},robots)
   if (method=='GET' and path=='/api/admin/homes/questions') or (method=='POST' and path in (
       '/api/admin/homes/questions/apply','/api/admin/homes/questions/undo')):
    try:from . import trip_questions
    except ImportError:import trip_questions
    guard=admin.import_review_lock if method=='POST' else contextlib.nullcontext()
    with guard,opened(admin.store.db,timeout=10) as db:
     if method=='GET':
      query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
      offset=query.get('offset',['0'])
      if len(offset)!=1 or not re.fullmatch('[0-9]{1,9}',offset[0]):raise ValueError('Invalid request')
      result=trip_questions.questions(admin,db,int(offset[0]),query.get('count')==['1'])
     else:
      try:result=trip_questions.decide(admin,db,path.rsplit('/',1)[1],payload,now())
      except (FileExistsError,ValueError) as e:
       # The service journal shows why an answer was refused. Reasons only: never names, photos or places.
       print(f'Trip answer refused ({type(e).__name__}): {e}'[:240],file=sys.stderr,flush=True);raise
    return self.reply(200,result,robots)
   if method=='POST' and path in ('/api/admin/homes/names/preview','/api/admin/homes/names/apply','/api/admin/homes/names/undo'):
    try:from . import trip_places
    except ImportError:import trip_places
    guard=admin.import_review_lock if not path.endswith('/preview') else contextlib.nullcontext()
    with guard,opened(admin.store.db,timeout=10) as db:
     result=trip_places.rename(admin,db,path.rsplit('/',1)[1],payload,now())
    return self.reply(200,result,robots)
   if (method=='GET' and path=='/api/admin/homes') or (method=='POST' and path in ('/api/admin/homes/preview','/api/admin/homes/apply','/api/admin/homes/undo','/api/admin/homes/place')):
    try:from . import trip_questions
    except ImportError:import trip_questions
    # Keep background checkpoints out of the preview-to-write validation window.
    # Do not block read-only requests, image processing or an unrelated edit.
    guard=admin.import_review_lock if path.endswith(('/apply','/place','/undo')) else contextlib.nullcontext()
    with guard,opened(admin.store.db,timeout=10) as db:
     result=trip_questions.regroup(admin,db,'get' if method=='GET' else path.rsplit('/',1)[1],payload,now())
    return self.reply(200,result,robots)
   if method=='GET' and path=='/api/admin/imports/progress':
    uploads=getattr(self.server,'uploads',None)
    with opened(admin.store.db,timeout=10) as db:
     db.execute('BEGIN')
     result={'background':uploads.dispatch.recent(db) if uploads else []}
     if uploads:result['processing']=uploads.dispatch.processing_status(db,uploads)
    return self.reply(200,result,robots)
   if method=='GET' and path=='/api/admin/imports':
    query=parse_qs(urlsplit(self.path).query,keep_blank_values=True)
    if 'limit' not in query and 'offset' not in query:
     return self.reply(200,admin.import_history(),robots)
    raw_limit=query.get('limit',[''])
    raw_offset=query.get('offset',['0'])
    if (len(raw_limit)!=1 or len(raw_offset)!=1 or not raw_limit[0].isascii() or not raw_limit[0].isdigit()
        or not raw_offset[0].isascii() or not raw_offset[0].isdigit()):
     raise ValueError('Invalid request')
    lim,off=int(raw_limit[0]),int(raw_offset[0])
    if not (1<=lim<=200 and off>=0):raise ValueError('Invalid request')
    return self.reply(200,admin.import_history(lim,off),robots)
   if method=='POST' and path in ('/api/admin/imports/preview','/api/admin/imports/hide','/api/admin/imports/undo'):
    return self.reply(200,admin.change_import(path.rsplit('/',1)[1],payload),robots)
   if method=='POST' and path=='/api/admin/imports/dispatch':
    uploads=getattr(self.server,'uploads',None)
    if not uploads:raise ValueError('Uploaded photos are unavailable')
    try:return self.reply(200,uploads.dispatch.resolve_blocked(admin,uploads,payload),robots)
    except FileExistsError:return self.reply(409,{'error':'The blocked imports changed. Refresh the page and try again.'},robots)
   if method=='GET' and path=='/api/admin/held':
    offset=parse_qs(urlsplit(self.path).query).get('offset',['0'])[0]
    limit=parse_qs(urlsplit(self.path).query).get('limit',[''])[0]
    return self.reply(200,admin.held_list(int(offset) if offset.isdigit() and len(offset)<7 else 0,int(limit) if limit in ('24','48','96') else HELD_PAGE,parse_qs(urlsplit(self.path).query).get('category',['all'])[0]),robots)
   if method=='POST' and path=='/api/admin/held/confirm':return self.reply(200,admin.held_confirm(token,payload),robots)
   if method=='POST' and path=='/api/admin/held/resume-cleared':return self.reply(200,admin.resume_cleared(payload),robots)
   if method=='POST' and path=='/api/admin/held/name-old':return self.reply(200,admin.name_old_photos(payload),robots)
   if method=='POST' and path=='/api/admin/held/add-many':return self.reply(200,admin.held_add_many(payload,token),robots)
   if method=='POST' and path=='/api/admin/held/decide':return self.reply(200,admin.held_decide(payload.get('action'),payload.get('photos'),payload.get('ticket')),robots)
   if method=='POST' and path=='/api/admin/held/add':return self.reply(200,admin.held_add(payload.get('photo'),payload.get('members'),payload.get('privacyChecked'),payload.get('date')),robots)
   if method=='POST' and path=='/api/admin/held/undo':return self.reply(200,admin.held_undo(payload.get('batch')),robots)
   if method=='POST' and path=='/api/admin/review/decide':return self.reply(200,admin.review_decide(payload.get('kind'),payload.get('photos'),payload.get('action'),payload.get('scans')),robots)
   event_review = re.fullmatch(r'/api/admin/event-series/([A-Za-z0-9_-]{1,160})(?:/(decide|undo))?', path)
   if event_review:
    event_id, action = event_review.groups()
    query = parse_qs(urlsplit(self.path).query)
    wider = query.get('match') == ['wider']
    if method == 'GET' and action is None:
     focus = query.get('focus', [''])[0]
     return self.reply(200,admin.event_series_list(event_id,focus,wider=wider),robots)
    if method == 'POST' and action in ('decide','undo'):
     return self.reply(200,admin.event_series_change(event_id,payload,undo=action=='undo',wider=wider),robots)
   if method=='GET' and path=='/api/admin/series/wider':
    query = parse_qs(urlsplit(self.path).query)
    return self.reply(200,admin.album_series_list(query.get('focus',[''])[0],refresh=query.get('refresh')==['1']),robots)
   if method=='POST' and path in ('/api/admin/series/wider/decide','/api/admin/series/wider/undo'):
    return self.reply(200,admin.event_series_change(payload.get('event'),payload,undo=path.endswith('/undo'),wider=True,album=True),robots)
   if method=='POST' and path=='/api/admin/stacks/compact':return self.reply(200,admin.scene_start(),robots)
   if method=='GET' and path=='/api/admin/stacks/compact':return self.reply(200,admin.scene_progress,robots)
   if method=='GET' and path=='/api/admin/stacks':
    query=parse_qs(urlsplit(self.path).query);offset=query.get('offset',['0'])[0]
    return self.reply(200,admin.stack_list(int(offset) if offset.isdigit() and len(offset)<7 else 0,query.get('focus',[''])[0]),robots)
   if method=='POST' and path=='/api/admin/stacks/decide':return self.reply(200,admin.stack_decide(payload.get('stack'),payload.get('action')),robots)
   if method=='POST' and path=='/api/admin/stacks/run':return self.reply(200,admin.stack_run(payload.get('batch') or ''),robots)
   if method=='POST' and path=='/api/admin/stacks/cover':return self.reply(200,admin.stack_cover(payload.get('stack'),payload.get('photo')),robots)
   if method=='POST' and path=='/api/admin/stacks/undo':return self.reply(200,admin.stack_undo(payload.get('batch')),robots)
   if method=='GET' and path=='/api/admin/series':return self.reply(200,admin.series_list(),robots)
   if method=='POST' and path=='/api/admin/series/scan':return self.reply(200,admin.series_scan(),robots)
   if method=='POST' and path=='/api/admin/series/decide':return self.reply(200,admin.series_decide(payload.get('series'),payload.get('keep'),payload.get('skip')),robots)
   if method=='GET' and path=='/api/admin/album-deletions':return self.reply(200,admin.album_deletions(),robots+[('Content-Disposition','attachment; filename="album-deletions.json"')])
   match=re.fullmatch('/api/admin/media/([A-Za-z0-9_-]{1,160})/(full|preview|thumb)',path)
   if method=='GET' and match:return self.send_jpeg(admin.media(*match.groups()),'private, no-store')
   if method=='POST' and path=='/api/admin/restore':return self.reply(200,admin.restore(payload.get('photo')),robots)
   if method=='POST' and path=='/api/admin/restore-event':return self.reply(200,admin.restore_event(payload.get('event'),payload.get('confirm')),robots)
   if method=='POST' and path=='/api/admin/restore-removed-event':return self.reply(200,admin.restore_removed_event(payload.get('event'),payload.get('confirm')),robots)
   if method=='POST' and path=='/api/admin/restore-many':return self.reply(200,admin.restore_many(payload.get('photos')),robots)
   if method=='POST' and path=='/api/admin/delete-many':return self.reply(200,admin.delete_many(payload.get('photos'),payload.get('confirm')),robots)
   if method=='POST' and path=='/api/admin/delete':return self.reply(200,admin.delete(payload.get('photo'),payload.get('confirm')),robots)
   return self.reply(404,{'error':'Not found'},robots)
  except RuntimeError as e:self.reply(503,{'error':str(e)},robots)
  except TimeoutError as e:self.reply(429,{'error':str(e)},robots)
  except PermissionError as e:self.reply(403,{'error':str(e)},robots)
  except FileExistsError:self.reply(409,{'error':'The event has just been changed. Refresh the page and try again.'},robots)
  except LookupError as e:self.reply(404,{'error':str(e)},robots)
  except (ValueError,TypeError) as e:self.reply(400,{'error':str(e)},robots)
  except Exception as e:
   error_log.report(e)
   self.close_connection=True
   if not getattr(self,'_headers_flushed',False):
    self.reply(500,{'error':'Could not complete the action. Please try again later.'},robots)
 def upload_request(self,path):
  uploads=getattr(self.server,'uploads',None)
  if not uploads:return self.reply(404,{'error':'Uploads are not enabled yet'})
  try:
   size=int(self.headers.get('Content-Length','0'));match=re.fullmatch('/api/uploads/batches/([a-f0-9]{32})/files',path)
   if match:
    if not self.headers.get('X-Upload-Id'):raise ValueError('Missing upload ID')
    self.connection.settimeout(45)
    # An import app may say what its library records about the photo; it fills gaps in what the file itself says.
    try:
     from .uploads import clean_hints
    except ImportError:
     from uploads import clean_hints
    hints=clean_hints(*(self.headers.get(k) for k in ('X-Source-Id','X-Source-Rev','X-Taken-At','X-Location')))
    if self.headers.get('X-Pet-Found')=='1':hints={**(hints or {}),'petFound':True}
    return self.reply(202,uploads.receive(match[1],self.headers['X-Upload-Id'],unquote(self.headers.get('X-File-Name','photo')),_CountedReader(self),size,hints))
   if self.headers.get('Content-Type','').split(';')[0]!='application/json':return self.reply(415,{'error':'JSON required'})
   if not 0<size<=(1048576 if path=='/api/import/known' else 262144):raise ValueError('Invalid request size')
   payload=json.loads(self._read_body(size))
   if path=='/api/import/known':return self.reply(200,uploads.known(payload))
   if path=='/api/import/batches':return self.reply(201,uploads.create_import(payload))
   if uploads.finish_in_background:
    if path=='/api/import/runs/status':return self.reply(200,uploads.dispatch.status(uploads,payload))
    match=re.fullmatch('/api/import/batches/([a-f0-9]{32})/queue',path)
    if match:return self.reply(202,uploads.dispatch.enqueue(uploads,match[1],payload))
   match=re.fullmatch('/api/import/batches/([a-f0-9]{32})/finish',path)
   if match:return self.reply(200,self.server.admin.import_finish(match[1],payload))
   if path=='/api/uploads/batches':return self.reply(201,uploads.create(payload))
   match=re.fullmatch('/api/uploads/batches/([a-f0-9]{32})/discard',path)
   if match:return self.reply(200,uploads.discard(match[1]))
   if path=='/api/uploads/people':return self.reply(200,uploads.add_people(payload.get('photos')))
   match=re.fullmatch('/api/uploads/events/(uploaded-event-[a-z0-9-]{1,120})/merge',path)
   if match:return self.reply(200,uploads.merge_event(match[1],payload.get('into',''),payload.get('onTrip') is True))
   match=re.fullmatch('/api/uploads/events/([a-z0-9-]{1,160})/absorb',path)
   if match:return self.reply(200,uploads.absorb_event(match[1],payload.get('into',''),payload.get('title',''),payload.get('place',''),payload.get('kind','day')))
   match=re.fullmatch('/api/uploads/events/([a-z0-9-]{1,160})/move',path)
   if match:return self.reply(200,uploads.move_photos(match[1],payload.get('into',''),payload.get('photos'),payload.get('title',''),payload.get('place',''),payload.get('kind','day'),payload.get('onTrip') is True))
   match=re.fullmatch('/api/uploads/batches/([a-f0-9]{32})/publish',path)
   if match:return self.reply(200,uploads.publish(match[1],payload,browser=True))
   return self.reply(404,{'error':'Not found'})
  except FileExistsError as e:self.reply(409,{'error':str(e) or 'The event has just been changed. Refresh the page and try again.'})
  except LookupError as e:self.reply(404,{'error':str(e)})
  # A refusal by the trip rule names the photos, so the upload page can ask about each of them.
  except (ValueError,TypeError) as e:self.reply(400,{'error':str(e),**({'tripDoubt':e.photos} if hasattr(e,'photos') else {})})
  except Exception as e:error_log.report(e);self.reply(500,{'error':'Could not receive the file. Please try again.'})
def family_hosts(webroot):
 """The names this album answers to, from the family settings. Requests for any other Host are refused."""
 data=family_file(webroot);server=data.get('server',{})
 hosts=data.get('hosts') or [server.get('url','').split('//')[-1].split(':')[0],server.get('host','').split(':')[0],*server.get('otherHosts',[])]
 hosts={h for h in hosts if isinstance(h,str) and re.fullmatch(r'[A-Za-z0-9.-]+',h)}
 if not hosts:raise RuntimeError('Family settings: no server names (server.url, server.host)')
 return hosts|{'localhost','127.0.0.1'}

class AlbumHTTPServer(ThreadingHTTPServer):
 request_queue_size=128
 daemon_threads=True
 block_on_close=False
 def __init__(self,server_address,RequestHandlerClass,bind_and_activate=True):
  self._conn_lock=threading.Lock()
  self._idle_conns=set()
  self._closing=False
  super().__init__(server_address,RequestHandlerClass,bind_and_activate=bind_and_activate)
 def process_request(self,request,client_address):
  with self._conn_lock:
   if self._closing:
    self.shutdown_request(request)
    return
  super().process_request(request,client_address)
 def server_close(self):
  with self._conn_lock:
   self._closing=True
   idle=list(self._idle_conns)
   self._idle_conns.clear()
  for conn in idle:
   with contextlib.suppress(OSError):conn.shutdown(socket.SHUT_RDWR)
  super().server_close()

def serve(webroot,db,port=8767,hosts=None,uploads=False,admin_password_file=None,bind='127.0.0.1',rehearsal=False):
 # `bind`: 127.0.0.1 when a web server in front hands requests over; home_album.py passes the home network's side.
 check_compatible(db)
 server=AlbumHTTPServer((bind,port),Handler)
 try:server.store=Store(webroot,db)
 except Exception:server.server_close();raise
 server.store.catalog();server.hosts=set(hosts or family_hosts(webroot))
 if uploads:
  try:from .uploads import UploadStore
  except ImportError:from uploads import UploadStore
  server.uploads=UploadStore(webroot,db,start_worker=not rehearsal);server.store.uploads=server.uploads;server.uploads.edits_store=server.store
  if _writable_db(db):
   with contextlib.closing(server.store.connect()) as con,con:server.store.ensure_revision_triggers(con)
  # Members changed on the admin page win over the family settings file the upload checks started with.
  live=server.store.site_settings();server.uploads.set_members(live['members'],live['site']['sourceLanguage'])
 server.admin=Admin(server.store,admin_password_file);server.backup=Backup(server.store);server.store.backup=server.backup
 if uploads:
  try:from .import_update import Checks
  except ImportError:from import_update import Checks
  server.backup.album_id()
  if not rehearsal:
   try:from . import processing_backup
   except ImportError:import processing_backup
   server.backup.initialize_generation()
   try:from . import forget_history
   except ImportError:import forget_history
   forget_history.inspect(server.admin)
   processing_backup.rebuild(server.admin)
   try:from . import document_rounds, privacy_rounds
   except ImportError:import document_rounds, privacy_rounds
   server.uploads.processing_handlers['documents']=document_rounds.Documents(server.admin)
   server.uploads.processing_handlers['nudity']=privacy_rounds.Privacy(server.admin)
   try:from . import series_rounds
   except ImportError:import series_rounds
   try:from . import people_live
   except ImportError:import people_live
   server.uploads.processing_handlers['faces']=people_live.configured(server.admin)
   server.uploads.processing_handlers['series']=series_rounds.Series(server.admin)
   try:from . import cover_rounds
   except ImportError:import cover_rounds
   server.uploads.processing_handlers['covers']=cover_rounds.Covers(server.admin)
   server.uploads.finish_in_background=server.admin.import_finish
   server.uploads.wake.set()
  server.name_checks=Checks(server.admin)
 return server
def administrator_passwords():
 if sys.stdin is None:raise EOFError
 if sys.stdin.isatty():
  return getpass.getpass('New administrator password: '),getpass.getpass('Repeat the password: ')
 notice='Reading the password from standard input. Supply it twice, one line at a time.'
 language=next((os.environ[k] for k in ('LANGUAGE','LC_ALL','LC_MESSAGES','LANG') if os.environ.get(k)),'en')
 if language.lower().startswith('uk'):
  # Older standalone service installations may lack the locale file.
  with contextlib.suppress(OSError,ValueError,KeyError):
   notice=json.loads((Path(__file__).resolve().parents[1]/'locales/admin-command.json').read_text(encoding='utf-8'))['uk']
 print(notice,file=sys.stderr,flush=True)
 return input(),input()

if __name__=='__main__':
 for stream in (sys.stdout,sys.stderr):  # a letter the console cannot show is printed as \\uXXXX instead of stopping the command
  if hasattr(stream,'reconfigure'):stream.reconfigure(errors='backslashreplace')
 if sys.argv[1:2]==['people-faces']:
  p=argparse.ArgumentParser(description='Count saved face links. Only --apply writes them.')
  p.add_argument('command');p.add_argument('--db',type=Path,default=Path('/var/lib/family-album/edits.sqlite3'))
  p.add_argument('--webroot',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args()
  root=a.webroot or (a.db.parent/'web' if (a.db.parent/'web').is_dir() else Path('/srv/family-photos/current'))
  try:print(json.dumps(migrate_faces(a.db,root,a.apply),sort_keys=True))
  except (ValueError,OSError,LookupError,sqlite3.Error):sys.exit('Could not verify the album or face index. No links saved.')
  sys.exit(0)
 if sys.argv[1:2] in (['stacks-auto'],['scenes-auto']):
  p=argparse.ArgumentParser(description='Stack groups of near-identical photos automatically. Without --apply it only counts and changes nothing.')
  p.add_argument('command');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');p.add_argument('--webroot',default='/srv/family-photos/current')
  p.add_argument('--apply',action='store_true');a=p.parse_args()
  if not Path(a.db).is_file():p.error('Invalid database')
  from uploads import UploadStore
  store=Store(a.webroot,a.db);store.uploads=UploadStore(a.webroot,a.db,start_worker=False);store.uploads.edits_store=store
  live=store.site_settings();store.uploads.set_members(live['members'],live['site']['sourceLanguage'])
  if a.command=='scenes-auto':
   store.uploads.load_base();store.uploads.index_ready=True
   print(json.dumps(Admin(store).scene_run(apply=a.apply)));sys.exit(0)
  print(json.dumps(Admin(store).stack_run(seconds=3600,apply=a.apply)));sys.exit(0)
 if sys.argv[1:2]==['archive-fold']:
  p=argparse.ArgumentParser(description='Fold the first archive (the album files) into the album database, every ID kept. Without --apply it only checks that the album would come out identical and changes nothing. --undo takes it back while the album files are still there.')
  p.add_argument('command');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');p.add_argument('--webroot',default='/srv/family-photos/current')
  p.add_argument('--apply',action='store_true');p.add_argument('--undo',action='store_true');a=p.parse_args()
  if not Path(a.db).is_file():p.error('Invalid database')
  try:print(json.dumps(archive_fold(a.webroot,a.db,apply=a.apply,undo=a.undo)));sys.exit(0)
  except ValueError as e:print(str(e),file=sys.stderr);sys.exit(1)
 if sys.argv[1:2]==['stacks-relink']:
  p=argparse.ArgumentParser(description='Put stacks of similar photos back with their photos after photos moved to another event. Without --apply it only counts and changes nothing.')
  p.add_argument('command');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');p.add_argument('--webroot',default='/srv/family-photos/current')
  p.add_argument('--apply',action='store_true');a=p.parse_args()
  if not Path(a.db).is_file():p.error('Invalid database')
  from uploads import UploadStore
  store=Store(a.webroot,a.db);store.uploads=UploadStore(a.webroot,a.db,start_worker=False);store.uploads.edits_store=store
  print(json.dumps(Admin(store).stack_relink(apply=a.apply)));sys.exit(0)
 if sys.argv[1:2]==['stacks']:
  p=argparse.ArgumentParser(description='Preview, apply or withdraw a batch of expandable photo stacks.')
  p.add_argument('command');p.add_argument('batch');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3')
  p.add_argument('--webroot',default='/srv/family-photos/current')
  mode=p.add_mutually_exclusive_group();mode.add_argument('--apply',action='store_true');mode.add_argument('--withdraw',action='store_true')
  p.add_argument('--before-year',type=int);a=p.parse_args()
  if not Path(a.db).is_file() or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',a.batch):p.error('Invalid database or batch')
  store=Store(a.webroot,a.db)
  if a.withdraw:
   with contextlib.closing(store.connect()) as db,db:removed=db.execute('DELETE FROM photo_stacks WHERE batch=?',(a.batch,)).rowcount
   print(json.dumps({'withdrawn':removed}));sys.exit(0)
  if not a.before_year:p.error('Choose the first year to exclude with --before-year')
  from uploads import UploadStore
  store.uploads=UploadStore(a.webroot,a.db,start_worker=False);store.uploads.edits_store=store
  live=store.site_settings();store.uploads.set_members(live['members'],live['site']['sourceLanguage'])
  print(json.dumps(Admin(store).import_stacks(json.load(sys.stdin),a.batch,a.before_year,apply=a.apply)));sys.exit(0)
 if sys.argv[1:2] in (['add-admin'],['remove-admin'],['list-admins']):
  # Administrators are managed on the admin page; these commands are for setting the album up and for a forgotten password.
  #   shared_edits.py add-admin NAME [--db FILE]     create an administrator, or set a new password for an existing one
  #   shared_edits.py remove-admin NAME [--db FILE]  remove one (with none left, the shared setup password works again)
  #   shared_edits.py list-admins [--db FILE]
  p=argparse.ArgumentParser();p.add_argument('command');p.add_argument('name',nargs='?');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');a=p.parse_args()
  if not Path(a.db).is_file():sys.exit(f'{a.db}: no such album database')
  store=Store(Path(a.db).parent,a.db);admin=Admin(store);key=person_key(a.name or '')
  if a.command=='list-admins':print('\n'.join(x['name'] for x in admin.accounts()) or 'No administrators: the shared set-up password applies, if one is set.');sys.exit(0)
  if not a.name:sys.exit('Give the administrator name')
  if a.command=='remove-admin':
   with contextlib.closing(store.connect()) as db,db:removed=db.execute('DELETE FROM admins WHERE key=?',(key,)).rowcount;admin.setup.finish(db,removed)
   sys.exit(0 if removed else 'Administrator not found')
  name=' '.join(a.name.split())
  if not re.fullmatch(r"[^\W_][\w .'-]{0,29}",name):sys.exit('Administrator name: up to 30 characters; letters, digits, space, full stop, hyphen')
  try:first,second=administrator_passwords()
  except EOFError:sys.exit('No password was given. Run this in a terminal, or give the password twice on standard input, one per line')
  if first!=second or len(first)<10:sys.exit('The passwords differ or are shorter than 10 characters')
  moment=now()
  with contextlib.closing(store.connect()) as db,db:
   if db.execute('UPDATE admins SET hash=?,updated_at=? WHERE key=?',(hash_password(first),now(),key)).rowcount==0:admin.insert_account(db,name,hash_password(first),moment)
  print('Done: administrator',name);sys.exit(0)
 if sys.argv[1:2]==['homes-set']:
  # Tell the album service where home is, for the trip rule (photos taken at home stay out of trips).
  #   shared_edits.py homes-set FILE [--db FILE]      FILE is a family settings file (config/family.json); - reads it from standard input
  # Only `homes` and the `grouping` distances and weekly switch are read. They are kept in the service database, never in the web root.
  p=argparse.ArgumentParser();p.add_argument('command');p.add_argument('file');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');a=p.parse_args()
  if not Path(a.db).is_file():sys.exit(f'{a.db}: no such album database')
  from uploads import save_homes
  try:count=save_homes(a.db,json.loads(sys.stdin.read() if a.file=='-' else Path(a.file).read_text(encoding='utf-8')))
  except (OSError,ValueError) as e:sys.exit(f'Nothing was changed: {e}')
  # The answer never repeats where home is.
  print(f'Homes stored for the trip rule: {count}' if count else 'No homes stored: the trip rule is off');sys.exit(0)
 if sys.argv[1:2]==['focus-add']:
  # Store where crops of photos should stay (the middle of the faces), so that cards and tiles keep the faces.
  #   shared_edits.py focus-add FILE [--apply] [--db FILE]
  # FILE holds one JSON object per line: {"photo":"<photo id>","x":0..1,"y":0..1}. Without --apply it only checks and counts.
  p=argparse.ArgumentParser();p.add_argument('command');p.add_argument('file');p.add_argument('--apply',action='store_true');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');a=p.parse_args()
  if not Path(a.db).is_file():sys.exit(f'{a.db}: no such album database')
  try:
   rows=[json.loads(line) for line in Path(a.file).read_text(encoding='utf-8').splitlines() if line.strip()];print(json.dumps(Store(Path(a.db).parent,a.db).focus_add(rows,apply=a.apply)))
  except (OSError,ValueError) as e:sys.exit(f'Nothing was stored: {e}')
  sys.exit(0)
 if sys.argv[1:2]==['review-add']:
  # Queue photos for the administrator's review ("Needs review" on the admin page). It hides nothing.
  #   shared_edits.py review-add FILE --source NAME [--db FILE]
  # FILE holds one JSON object per line: {"kind":"document" or "sensitive","photo":"<photo id>","score":0..1}
  p=argparse.ArgumentParser();p.add_argument('command');p.add_argument('file');p.add_argument('--source',required=True);p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');a=p.parse_args()
  if not Path(a.db).is_file():sys.exit(f'{a.db}: no such album database')
  try:
   items=[json.loads(line) for line in Path(a.file).read_text(encoding='utf-8').splitlines() if line.strip()];result=Store(Path(a.db).parent,a.db).review_add(items,a.source)
  except (OSError,ValueError) as e:sys.exit(f'Nothing was added: {e}')
  print(f"Added for review: {result['added']}; already known: {result['known']}");sys.exit(0)
 if sys.argv[1:2]==['hash-password']:
  # Prints a line for the admin password file. The password itself is never stored or printed.
  try:first=getpass.getpass('New administrator password: ');second=getpass.getpass('Repeat the password: ')
  except EOFError:sys.exit('No password was given. Run this in a terminal, or give the password twice on standard input, one per line')
  if first!=second or len(first)<10:sys.exit('The passwords differ or are shorter than 10 characters')
  print(hash_password(first));sys.exit(0)
 p=argparse.ArgumentParser();p.add_argument('--webroot',default='/srv/family-photos/current');p.add_argument('--db',default='/var/lib/family-album/edits.sqlite3');p.add_argument('--port',type=int,default=8767);p.add_argument('--uploads',action='store_true');a=p.parse_args();server=serve(a.webroot,a.db,a.port,uploads=a.uploads);server.backup.watch();server.serve_forever()
