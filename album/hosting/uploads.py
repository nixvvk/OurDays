"""Private, persistent upload staging and album overlay; no cloud image services."""
import datetime as dt, hashlib, io, json, math, os, re, shutil, sqlite3
import subprocess, threading, time, unicodedata, uuid, warnings
from contextlib import closing, nullcontext, suppress
from pathlib import Path
from PIL import Image, ImageFilter, ImageOps, ImageStat, IptcImagePlugin
from pillow_heif import register_heif_opener

try:from .home_rules import MAX_AWAY_KM,primary_name
except ImportError:from home_rules import MAX_AWAY_KM,primary_name
if __package__:from . import error_log, guessed_dates, photo_shoots, stills, trip_evidence, trip_places
else:import error_log, guessed_dates, photo_shoots, stills, trip_evidence, trip_places
register_heif_opener()
Image.MAX_IMAGE_PIXELS = 60_000_000
MAX_FILE = 40 * 1024 * 1024
ORIGINAL_FORMATS = {'JPEG':'jpg','MPO':'jpg','PNG':'png','HEIF':'heic','WEBP':'webp'}
MAX_BATCH = 300
SAVE_TRIES = 5  # how often the checks of one photo run when their result cannot be saved
SAVE_WAIT = 5  # seconds before the second try; each further wait is twice as long
# Seconds before a reader is stopped. A slow computer must stay far below them, or a good picture would look broken. The
# numbers behind them are in docs/reference/speed.md.
OCR_SECONDS = 300
PRIVACY_START = 120  # the first picture: the program starts and loads its models from the disk
PRIVACY_SECONDS = 30
REMOVED_REASON = 'This photo was deleted from the album for good and cannot be added again'
REMOVED_SIMILARITY = 4  # similarity() score below which a new file is the same picture as a removed one (re-saved or resized copies score about 0-3.5; other frames usually 5+)
# Who is in the family comes from the family settings file, never from this code: see config/README.md.
MEMBERS = {}   # member id -> display name in the album's source language
ALIASES = {}   # normalised photo-library name -> member id
FAMILY_FILE = 'family-settings.json'
# Where home is, and how far from it a trip starts. Private to the service: from the family settings of a checkout
# (tests, previews) or from the service database on the server (`shared_edits.py homes-set`), never from the web
# root, so no browser can download it. See UploadStore.trip_settings().
HOMES = []     # [{'id','name','place','lat','lon','from','until'}], dates as YYYY-MM-DD
AWAY_KM = 60.0
# Placing new photos by itself (UploadStore.auto_groups): trip days with one empty day between them join when
# closer than BRIDGE_KM; WEEKLY puts photos taken at home into one event per week. See UploadStore.group_settings().
BRIDGE_KM = 300.0
WEEKLY = True
TRIP_EVIDENCE = 5  # photos taken away from home with people in them, before the trip rule judges photos without coordinates

def load_family(webroot=None):
 """Read the family settings: `<webroot>/family-settings.json`, written by the site build on the server,
 or `config/family.json` beside this code when running from a checkout (tests, previews)."""
 global MEMBERS,ALIASES,COAST_KM,HOMES,AWAY_KM,BRIDGE_KM,WEEKLY
 places=([Path(webroot)/FAMILY_FILE] if webroot else [])+[Path(__file__).resolve().parent.parent/'config'/'family.json',Path(__file__).resolve().parent.parent/'config'/'family.example.json']
 path=next((p for p in places if p.is_file()),None)
 if not path:raise RuntimeError('Family settings not found: expected '+' or '.join(map(str,places))+'. The site build writes this file; deploy the site first.')
 data=json.loads(path.read_text(encoding='utf-8'));source=data['site']['sourceLanguage']
 if not isinstance(data['members'],list):raise RuntimeError(f'{path}: no family members')
 set_members(data['members'],source);COAST_KM=float(data.get('grouping',{}).get('coastKm',25))
 HOMES=clean_homes(data.get('homes',[]));AWAY_KM=float(data.get('grouping',{}).get('awayKm',60))
 BRIDGE_KM=float(data.get('grouping',{}).get('bridgeKm',300));WEEKLY=data.get('grouping',{}).get('weeklyHomeGroups',True) is not False
 return path

# What the service writes when a photo has no location or an event has no place yet.
NO_LOCATION='No location';PLACE_UNSET='Location not yet set'

def person_key(name):return unicodedata.normalize('NFC',str(name)).strip().lower()
def set_members(members,source):
 """Use this list of family members from now on: at start from the family settings file, and again whenever
 the administrator changes the members on the admin page."""
 global MEMBERS,ALIASES
 MEMBERS={m['id']:primary_name(m['name'],source) for m in members}
 ALIASES={person_key(a):m['id'] for m in members for a in m['aliases']}

def family(photo):
 return sorted({ALIASES.get(unicodedata.normalize('NFC',str(s)).strip().lower()) for s in
  photo.get('people',[])+photo.get('selections',[])} - {None})

def screen_rgb(im,profile):
 """Map tagged RGB samples to sRGB before making untagged display JPEGs."""
 if not isinstance(profile,bytes) or not profile:return im
 try:
  from PIL import ImageCms
 except ImportError:
  return im  # Pillow can be built without LittleCMS.
 try:
  source=ImageCms.ImageCmsProfile(io.BytesIO(profile))
  return ImageCms.profileToProfile(im,source,ImageCms.createProfile('sRGB'),outputMode='RGB')
 except (ImageCms.PyCMSError,ImportError,ValueError,TypeError,OSError,OverflowError):
  # A malformed or incompatible profile must not reject a readable photo.
  return im

def fingerprint(im):
 rgb=im.resize((16,16)).convert('RGB');gray=im.resize((9,8)).convert('L')
 vals=list(gray.tobytes());bits=0
 for y in range(8):
  for x in range(8):bits=(bits<<1)|int(vals[y*9+x]>vals[y*9+x+1])
 return {'hash':f'{bits:016x}','rgb':list(rgb.tobytes()),'ratio':im.width/im.height,
  'pixels':hashlib.sha256(im.size.__repr__().encode()+im.tobytes()).hexdigest()}

def same_rendering(left,right):
 """Global RGB difference is insufficient. Veto a small changed region too."""
 from PIL import ImageChops
 if min(*left.size,*right.size)<200:return False
 if abs(math.log((left.width/left.height)/(right.width/right.height)))>.002:return False
 # Compare at the smaller resolution. A mild blur removes block noise from a
 # re-encode. A concentrated change (eyes, mouth or hand) should stay apart.
 size=min((left.size,right.size),key=lambda d:d[0]*d[1])
 scale=min(1.,900/max(size))
 size=tuple(round(n*scale) for n in size)
 def normal(im):
  return im.convert('RGB').resize(size,Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1))
 delta=ImageChops.difference(normal(left),normal(right))
 if sum(ImageStat.Stat(delta).mean)/(3*255)>.015:return False
 if max(b for _,b in delta.getextrema())>30:return False
 grid=delta.resize(tuple(max(1,n//8) for n in size),Image.Resampling.BOX)
 return max(b for _,b in grid.getextrema())<=12

MATCH_BITS=8
def _hash_bands(bits,width=64):
 if width>64:
  return ((0,bits&0xfffffff),(1,(bits>>28)&0xfffffff),(2,(bits>>56)&0xfffffff),(3,(bits>>84)&0xfffffff),
   (4,(bits>>112)&0xfffffff),(5,(bits>>140)&0xfffffff),(6,(bits>>168)&0xfffffff),(7,(bits>>196)&0xfffffff),(8,bits>>224))
 return ((0,bits&0x7f),(1,(bits>>7)&0x7f),(2,(bits>>14)&0x7f),(3,(bits>>21)&0x7f),
  (4,(bits>>28)&0x7f),(5,(bits>>35)&0x7f),(6,(bits>>42)&0x7f),(7,(bits>>49)&0x7f),(8,bits>>56))

class _BandHashDict(dict):
 """Photo hash map synchronized with a 9-band pigeonhole LSH bucket index (exact for Hamming distance <= 8)."""
 def __init__(self,width=64):
  super().__init__()
  self._lock=threading.RLock()
  self.width=256 if width>64 else 64
  self.buckets={}
  self.max_rowid=0
  self.pending_rowids=set()
 def _reband(self,width):
  with self._lock:
   self.width=width;self.buckets.clear()
   for key,bits in self.items():
    for band in _hash_bands(bits,self.width):
     self.buckets.setdefault(band,set()).add(key)
 def add_hex(self,key,hex_value):
  with self._lock:
   if len(hex_value)>16 and self.width==64:self._reband(256)
   self[key]=int(hex_value,16)
 def __setitem__(self,key,bits):
  with self._lock:
   if bits>=(1<<64) and self.width==64:self._reband(256)
   if key in self:
    old=super().__getitem__(key)
    if old==bits:return
    for band in _hash_bands(old,self.width):
     bucket=self.buckets.get(band)
     if bucket is not None:
      bucket.discard(key)
      if not bucket:self.buckets.pop(band,None)
   super().__setitem__(key,bits)
   for band in _hash_bands(bits,self.width):
    self.buckets.setdefault(band,set()).add(key)
 def pop(self,key,*default):
  with self._lock:
   if key in self:
    old=super().pop(key)
    for band in _hash_bands(old,self.width):
     bucket=self.buckets.get(band)
     if bucket is not None:
      bucket.discard(key)
      if not bucket:self.buckets.pop(band,None)
    return old
   if default:return default[0]
   raise KeyError(key)
 def __delitem__(self,key):
  self.pop(key)
 def clear(self):
  with self._lock:
   super().clear();self.buckets.clear();self.max_rowid=0;self.pending_rowids.clear()
 def candidates(self,bits,max_distance=MATCH_BITS):
  with self._lock:
   width=256 if bits>=(1<<64) or self.width>64 else 64
   if width!=self.width:self._reband(256);width=256
   seen=set();out=[];buckets=self.buckets
   for band in _hash_bands(bits,width):
    group=buckets.get(band)
    if not group:continue
    for key in group:
     if key not in seen:
      seen.add(key)
      if (super().__getitem__(key)^bits).bit_count()<=max_distance:out.append(key)
   return out

def _within_bbox(plat,plon,qlat,qlon,limit_km):
 max_dlat=limit_km/110.0
 if abs(qlat-plat)>max_dlat:return False
 max_lat=abs(plat)+max_dlat
 if max_lat<85.0:
  max_dlon=limit_km/(105.0*math.cos(math.radians(max_lat)))
  if max_dlon<=60.0:
   dlon=abs(qlon-plon)
   if dlon>180.0:dlon=360.0-dlon
   if dlon>max_dlon:return False
 return True

def _clone_events(evs):
 out=[]
 for e in evs:
  c=e.copy()
  c['photos']=[{**p,'people':p['people'].copy(),**({'selections':p['selections'].copy()} if 'selections' in p else {})}
               if 'people' in p else p.copy() for p in e['photos']]
  if 'hiddenPhotos' in c:c['hiddenPhotos']=list(c['hiddenPhotos'])
  if 'absorbed' in c:c['absorbed']=[a.copy() for a in c['absorbed']]
  out.append(c)
 return out

def ensure_upload_revision_triggers(con):
 tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
 if 'settings' not in tables:return
 triggers={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='trigger'")}
 pairs=(
  ('upload_events','revision.uploads'),
  ('upload_folders','revision.uploads'),
  ('photo_dates','revision.grouping'),
  ('removed_photos','revision.removed'),
  ('import_operations','revision.people'),
 )
 seeded=set()
 for table,rev_key in pairs:
  if table not in tables:continue
  seeded.add(rev_key)
  for op in ('INSERT','UPDATE','DELETE'):
   tname=f'rev_{table}_{op.lower()}'
   if tname not in triggers:
    con.execute(f"CREATE TRIGGER IF NOT EXISTS {tname} AFTER {op} ON {table} BEGIN INSERT INTO settings VALUES('{rev_key}','1','') ON CONFLICT(key) DO UPDATE SET value=value+1; END")
 if seeded:
  con.executemany("INSERT OR IGNORE INTO settings(key,value,updated_at) VALUES(?,'1','')",[(k,) for k in sorted(seeded)])

def similarity(a,b,*,max_hash_distance=MATCH_BITS,max_colour_rms=24):
 if abs(math.log(a['ratio']/b['ratio']))>.06:return None
 distance=(int(a['hash'],16)^int(b['hash'],16)).bit_count()
 if distance>max_hash_distance:return None
 rms=math.sqrt(sum((x-y)**2 for x,y in zip(a['rgb'],b['rgb']))/768)
 return distance+rms/8 if rms<max_colour_rms else None

MONTHS=('January','February','March','April','May','June','July','August','September','October','November','December')
COPY_SCORE=1.0     # similarity() below this: the same picture saved twice (another frame of the moment scores higher)
FRAME_SECONDS=60   # a held upload taken this close in time to an album photo shows the same moment
SERIES_SECONDS=60  # frames of one series are taken at most this far from the previous frame
SERIES_LOOK_BACK=3  # a frame joins a series when it is close to one of this many frames before it
def find_series(events,fingerprints,skip=frozenset()):
 """Runs of near-identical frames inside one event: the same tagged family members, each frame taken within a minute
 of the one before and close to one of the few frames before it. A long burst therefore stays one series even when
 its first and last frames have drifted apart (requiring every frame to be close to every other split bursts into
 several short series). Returns [{'event':id,'photos':[ids in time order]}]; it only reports, it changes nothing."""
 found={}
 def when(p):
  try:return dt.datetime.fromisoformat(str(p.get('date'))[:19])
  except ValueError:return None
 for e in events:
  if e.get('deleted'):continue
  frames=sorted(((when(p),p) for p in e['photos'] if p['id'] not in skip and p['id'] in fingerprints and when(p)),key=lambda x:(x[0],x[1]['id']));group=[]
  for moment,p in frames+[(None,None)]:
   if p and group and (moment-group[-1][0]).total_seconds()<=SERIES_SECONDS and family(p)==family(group[0][1]) and any(similarity(fingerprints[p['id']],fingerprints[q['id']]) is not None for _,q in group[-SERIES_LOOK_BACK:]):
    group.append((moment,p));continue
   if len(group)>1:
    ids=[q['id'] for _,q in group];found.setdefault(tuple(sorted(ids)),{'event':e['id'],'photos':ids})
   group=[(moment,p)] if p else []
 return list(found.values())
def event_series(photos, fingerprints, reviewed, *, wider=False):
 """Event-only candidates. Every member must match a common frame.
 reviewed maps photo IDs to IDs already considered together (in either review)."""
 frames = []
 for photo in photos:
  stamp = str(photo.get('date', ''))
  if photo['id'] not in fingerprints or len(stamp) < 19:
   continue
  try:
   moment = dt.datetime.fromisoformat(stamp[:19])
  except ValueError:
   continue
  frames.append((moment, photo['id'], family(photo)))
 frames.sort()
 window = 60 if wider else 10
 neighbours = {photo_id: set() for _, photo_id, _ in frames}
 for i, (start, first, tags) in enumerate(frames):
  for j in range(i + 1, len(frames)):
   end, other, other_tags = frames[j]
   seconds = (end - start).total_seconds()
   if seconds > window:
    break
   if tags != other_tags or other in reviewed.get(first, ()):
    continue
   hash_limit, colour_limit = 12, 32
   if wider:
    # Allow more movement in a quick burst. Require a closer visual match farther apart.
    hash_limit, colour_limit = (20, 48) if seconds <= 10 else (16, 40)
   if similarity(fingerprints[first], fingerprints[other], max_hash_distance=hash_limit, max_colour_rms=colour_limit) is not None:
    neighbours[first].add(other)
    neighbours[other].add(first)

 # Start with the best connected frame. Its neighbours may include interleaved shots,
 # but a chain cannot grow beyond what matches that representative directly.
 order = {photo_id: i for i, (_, photo_id, _) in enumerate(frames)}
 assigned = set()
 groups = []
 for anchor in sorted(neighbours, key=lambda p: (-len(neighbours[p]), order[p])):
  if anchor in assigned:
   continue
  group = {anchor}
  for other in sorted(neighbours[anchor] - assigned, key=order.get):
   if group.isdisjoint(reviewed.get(other, ())):
    group.add(other)
  if len(group) > 1:
   groups.append(sorted(group, key=order.get))
   assigned.update(group)
 return sorted(groups, key=lambda g: order[g[0]])

def group_features(photos,fingerprints):
 """How alike the frames of one group are, as plain numbers: frame count, largest and mean hash distance, largest and mean
 colour difference, seconds from the first frame to the last, and the longest pause. None when a frame has no fingerprint or capture time."""
 stamps=[]
 for photo in photos:
  try:stamps.append(dt.datetime.fromisoformat(str(photo.get('date',''))[:19]))
  except ValueError:return None
 prints=[fingerprints.get(photo['id']) for photo in photos]
 if len(photos)<2 or not all(prints):return None
 distance=[];colour=[]
 for i,a in enumerate(prints):
  for b in prints[i+1:]:
   distance.append((int(a['hash'],16)^int(b['hash'],16)).bit_count());colour.append(math.sqrt(sum((x-y)**2 for x,y in zip(a['rgb'],b['rgb']))/768))
 stamps.sort();pauses=[(b-a).total_seconds() for a,b in zip(stamps,stamps[1:])]
 return [len(photos),max(distance),sum(distance)/len(distance),max(colour),sum(colour)/len(colour),sum(pauses),max(pauses)]

# "Would this family keep more than one frame of the group?" A small logistic model over group_features.
# Keep the original feature scales used for learning from local votes.
# The refitted coefficients are expressed in those coordinates so learning
# rates and regularization are unchanged. Only local answers count as votes.
SEVERAL_DEFAULT={'mean':[2.6441,16.6948,14.7157,32.5715,29.6732,5.3765,4.1296],'scale':[1.0237,5.3042,3.6558,10.0807,8.1274,6.9363,5.2251],
 'weights':[.6248659,.2621502,.1021023,.1593236,-.0262678,.0437989,.0594948],'bias':-1.8416699,'decisions':0}
SEVERAL_MIN_EACH=8
SEVERAL_MIN_CHECK=8

def fit_several(rows,steps=80,rate=.18,penalty=.01):
 """Fit in the starter coordinates, then shrink toward the shipped parameters."""
 rows=[(f,bool(y)) for f,y in rows if f];positive=sum(y for _,y in rows)
 if min(positive,len(rows)-positive)<SEVERAL_MIN_EACH:return None
 base=SEVERAL_DEFAULT
 data=[([(v-m)/s for v,m,s in zip(f,base['mean'],base['scale'])],y) for f,y in rows]
 weights=base['weights'][:];bias=base['bias']
 for _ in range(steps):
  slope=[0.]*len(weights);lift=0.
  for x,y in data:
   error=1/(1+math.exp(-max(-30,min(30,bias+sum(w*v for w,v in zip(weights,x))))))-y;lift+=error
   for k,v in enumerate(x):slope[k]+=error*v
  weights=[w-rate*(g/len(data)+penalty*(w-initial)) for w,g,initial in zip(weights,slope,base['weights'])]
  bias-=rate*lift/len(data)
 starter=40/(40+len(rows))
 def mix(a,b):return starter*a+(1-starter)*b
 return {**base,'weights':list(map(mix,base['weights'],weights)),'bias':mix(base['bias'],bias),
         'decisions':len(rows),'starter':starter}

def several_probability(model,features):
 """Chance (0-1) that more than one frame of the group is worth keeping."""
 score=model['bias']+sum(w*(f-m)/s for w,f,m,s in zip(model['weights'],features,model['mean'],model['scale']))
 return 1/(1+math.exp(-max(-30,min(30,score))))

# Scene compaction is independent of identity recognition. A face box, when
# available, lets a change in a small face compete with a large background.
def scene_distance(a,b):
 """Return whole-picture hash distance, colour RMS and mean edge change."""
 if abs(math.log(a['ratio']/b['ratio']))>.09:return None
 distance=(int(a['hash'],16)^int(b['hash'],16)).bit_count()
 squares=[(x-y)**2 for x,y in zip(a['rgb'],b['rgb'])]
 rms=math.sqrt(sum(squares)/768)
 edge=math.sqrt(sum(squares[i] for i in SCENE_EDGE)/len(SCENE_EDGE))
 return distance,rms,edge
SCENE_EDGE=tuple(i for i in range(768) if min(i//48,15-i//48,i//3%16,15-i//3%16)<3)

def scene_candidates(photos,prints):
 """Bounded bursts with one common reference, not a chain of adjacent matches."""
 rows=[];palette={}
 def colours(key):
  if key not in palette:
   bins=[0]*48
   for i,v in enumerate(prints[key]['rgb']):bins[(i%3)*16+int(v)//16]+=1
   palette[key]=[math.sqrt(v/768) for v in bins]
  return palette[key]
 for p in photos:
  key=p['id']
  if key not in prints or len(str(p.get('date','')))<19:continue
  try:t=dt.datetime.fromisoformat(p['date'][:19])
  except ValueError:continue
  rows.append((t,key,tuple(family(p)),p))
 rows.sort(key=lambda r:r[:2]);near={k:set() for t,k,f,p in rows};order={k:i for i,(t,k,f,p) in enumerate(rows)}
 bridges={k:set() for k in near}
 for i,(first,a,tags,p) in enumerate(rows):
  for j in range(i+1,min(i+65,len(rows))):
   later,b,other,q=rows[j];elapsed=(later-first).total_seconds()
   if elapsed>150 or later.date()!=first.date():break
   if tags!=other:continue
   if not tags and elapsed>4:continue
   if all(k in r for r in (p,q) for k in ('lat','lon')) and distance(p,q)>.18:continue
   metrics=scene_distance(prints[a],prints[b])
   # Camera motion can change the spatial hash without changing the scene.
   # Only use this weaker test in a burst of at least four compatible covers.
   if tags and (metrics or elapsed<=15):
    affinity=sum(x*y for x,y in zip(colours(a),colours(b)))
    if affinity>=(.94 if elapsed<=25 else .945 if elapsed<=75 else .96):
     bridges[a].add(b);bridges[b].add(a)
   if not metrics:continue
   bits,rms,edge=metrics
   # Two independent signals. Movement near the centre is less important
   # than a changed setting. Beyond a minute require a stable background.
   close=(bits<=20 and rms<=48) if elapsed<=10 else (bits<=16 and rms<=40 and elapsed<=60)
   scene=tags and bits<=28 and rms<=57 and edge<=(43 if elapsed<=20 else 35 if elapsed<=60 else 26)
   if close or scene:
    near[a].add(b);near[b].add(a)
 direct={k:set(v) for k,v in near.items()}
 for anchor,others in bridges.items():
  if len(others)>=3:near[anchor].update(others)
 used=set()
 for anchor in sorted(near,key=lambda k:(-len(near[k]),order[k])):
  if anchor in used:continue
  group=sorted(({anchor}|near[anchor])-used,key=order.get)
  if len(group)<4:
   group=[k for k in group if k==anchor or k in direct[anchor]]
  if len(group)<2:continue
  used.update(group)
  yield group

def scene_detail(path,box):
 """Transient local contrast near the mouth and eyes, plus framing. No stored crops."""
 if not box:return None
 x,y,w,h=box
 if min(w,h)<.035 or min(x,y)<0 or x+w>1 or y+h>1:return None
 try:
  with Image.open(path) as raw:
   im=ImageOps.exif_transpose(raw)
   rect=(round(x*im.width),round(y*im.height),round((x+w)*im.width),round((y+h)*im.height))
   if rect[2]-rect[0]<14:return None
   patch=im.crop(rect).convert('L').resize((10,12),Image.Resampling.BILINEAR)
   values=list(patch.tobytes());avg=sum(values)/len(values)
   return (x+w/2,y+h/2,w,tuple(v-avg for v in values))
 except (OSError,ValueError):return None

def scene_change(a,b,prints,details):
 metrics=scene_distance(prints[a],prints[b])
 if not metrics:return 3.
 bits,rms,edge=metrics
 change=.46*bits/20+.54*rms/43
 fa,fb=details.get(a),details.get(b)
 if fa and fb:
  shift=math.hypot(fa[0]-fb[0],fa[1]-fb[1])+.35*abs(math.log(fa[2]/fb[2]))
  # A high-contrast change in eyes or mouth may merit a second cover.
  # This is visual diversity, not a classification of emotion.
  local=max(math.sqrt(sum((fa[3][i]-fb[3][i])**2 for i in band)/len(band)) for band in (range(30,60),range(70,100)))
  change=max(change,shift/.22,local/46)
 return change

def scene_partition(ids,prints,details,quality,protected,probability,preference=(0.,0.,0.)):
 """Choose distinct representatives and assign each remaining frame to its closest one."""
 chosen=[k for k in ids if k in protected]
 if len(chosen)>3:return None
 peak=max(1,max(quality.get(k,0) for k in ids))
 def merit(k):
  sharp=min(1.,quality.get(k,0)/peak);face=bool(details.get(k))
  return sharp+.12*face+sum(w*x for w,x in zip(preference,(sharp,face,ids.index(k)/max(1,len(ids)-1))))
 if not chosen:chosen=[max(ids,key=merit)]
 while len(chosen)<min(3,len(ids)-1):
  gap={k:min(scene_change(c,k,prints,details) for c in chosen) for k in ids}
  candidates=[k for k in ids if k not in chosen]
  if not candidates:break
  extra=max(candidates,key=lambda k:min(gap[k],2)+.18*merit(k))
  if gap[extra]<(.80 if probability>=.35 else 1.03):break
  chosen.append(extra)
 if len(chosen)==len(ids):return None
 bins={c:[c] for c in chosen}
 for k in ids:
  if k not in bins:
   c=min(chosen,key=lambda j:scene_change(j,k,prints,details))
   bins[c].append(k)
 return list(bins.values())

def scene_model(rows,validation=None):
 """Early votes move only the intercept. Keep a whole event together for evaluation."""
 usable=[r for r in rows if r[0]]
 if not usable:return SEVERAL_DEFAULT
 train=usable
 if validation is None:
  by_event={}
  for row in usable:
   if len(row)>2:by_event.setdefault(row[2],[]).append(row)
  events=sorted(by_event,key=lambda k:hashlib.sha256(k.encode()).digest())
  # One fifth is usually enough. For small rounds extend the fixed prefix
  # to at most one third of events, never selecting on prediction quality.
  reserved=set();checks=[]
  for event in events[:len(events)//3]:
   reserved.add(event);checks.extend(by_event[event])
   if (len(reserved)>=len(events)//5 and len(checks)>=SEVERAL_MIN_CHECK
       and len({bool(r[1]) for r in checks})==2):break
  # A moved or reused photo can be present in more than one event.
  shared={key for r in checks if len(r)>3 for key in r[3]}
  train=[r for r in usable if len(r)>2 and r[2] not in reserved and (len(r)<4 or shared.isdisjoint(r[3]))]
  validation=[r[:2] for r in checks]
 if len(validation)>=SEVERAL_MIN_CHECK and len({bool(y) for _,y in validation})==2:
  # Small sets need enough steps to fit the boundary before shrinkage.
  # Cap extra work so large histories retain the usual 80 passes.
  steps=max(80,min(600,18000//max(1,len(train))))
  model=fit_several([r[:2] for r in train],steps=steps)
  if model:
   def loss(m):return sum((several_probability(m,f)-float(y))**2 for f,y in validation)
   if loss(model)>=loss(SEVERAL_DEFAULT):return {**SEVERAL_DEFAULT,'fallback':True}
   return model
 # Insufficient support for a full model. Only the overall preference may move.
 residual=sum(float(r[1])-several_probability(SEVERAL_DEFAULT,r[0]) for r in usable)
 return {**SEVERAL_DEFAULT,'decisions':len(usable),
         'bias':SEVERAL_DEFAULT['bias']+max(-1.,min(1.,4*residual/(40+len(usable))))}

def sharpness(path):
 """How much fine detail a picture holds, measured on a copy reduced to 640 px so frames of different sizes compare. Higher is sharper."""
 with Image.open(path) as im:
  gray=ImageOps.exif_transpose(im).convert('L');gray.thumbnail((640,640))
  return round(ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0],2)
def ocr_terms(*expressions):
 """Alternatives within one document field count as a single piece of evidence."""
 return '|'.join(expressions)

def document_signals(text,*,dense=None,features=None):
 # Words in overlapping phrases (e.g. "tax invoice") count as one signal.
 text=unicodedata.normalize('NFKC',text).casefold()
 groups=(
  (ocr_terms('passport','паспорт','passaporte'),
   ocr_terms('surname','прізвище','фамилия','apelido'),
   ocr_terms('given names?','ім’я','имя'),
   ocr_terms('nationality','громадянство','nacionalidade'),
   ocr_terms('date of birth','дата рождения','дата народження','data de nascimento'),r'identidade|residencia|residência'),
  (ocr_terms('invoice','fatura','рахунок','счет на оплату','счёт на оплату'),r'iban',ocr_terms('account number','номер рахунку'),
   ocr_terms('recibo','receipt','квитанція'),
   ocr_terms('vat','nif','subtotal','податок')),
  (ocr_terms('boarding','embarque','посадочный','посадковий'),
   ocr_terms('flight','рейс','voo'),
   ocr_terms('e-ticket','passenger','пасажир'),r'gate|seat|assento'),
  (ocr_terms('patient','пациент','пацієнт','utente'),
   ocr_terms('diagnosis','діагноз','диагноз','diagnóstico'),r'prescription|receita médica',ocr_terms('laboratorio','laboratório','лабораторія')))
 words=' '.join(text.split())
 counts=[sum(bool(re.search(r'(?<!\w)(?:'+pattern+r')(?!\w)',words)) for pattern in group) for group in groups]
 hits=max(counts)
 # Keep the machine-readable identity line even at low OCR confidence.
 mrz=bool(re.search(r'[a-z0-9<]{8}<{2,}[a-z0-9<]{5}',text))
 bank=bool(re.search(r'\biban\b[\s:]*[a-z]{2}\d{2}(?:\s?[a-z0-9]){10,30}\b',words))
 if dense is None:
  lines=[re.findall(r'\w{2,}',line) for line in text.splitlines()]
  dense=sum(len(line)>=3 for line in lines)>=15 and len(set(words.split()))>=30
 if features is not None:
  features.update(mrz=int(mrz),bank=int(bank),fields=hits,dense=int(dense))
  features.update(zip(('identity','billing','travel','medical'),(int(n>=2) for n in counts)))
 suspected=mrz or bank or hits>=2 or dense
 return {'suspected':suspected,'reason':'Looks like a document or a photo of text' if suspected else ''}

def capture_marker(im,name):
 # Check before re-encoding strips EXIF. Never keep the comment, file tags or recognised text.
 exif=im.getexif()
 try:sub=exif.get_ifd(34665) if 34665 in exif else {}
 except (ValueError,TypeError,OSError):sub={}
 for field in (sub.get(37510),exif.get(37510),exif.get(270),im.info.get('Description')):
  if isinstance(field,bytes):field=field[:256].replace(b'\0',b'').decode('utf-8','ignore').removeprefix('ASCII')
  if isinstance(field,str) and field.strip().casefold() in ('screenshot','screen shot','screen capture'):return True
 if re.match(r'^(?:screen[ _-]?(?:shot|capture)|'+ocr_terms('знімок екран[ау]','скриншот')+r'|captura de (?:tela|ecrã))(?=$|[\W_\d])',name,re.I):return True
 if im.format!='PNG' or exif.get(272) or sub.get(33434):return False
 # Native PNG geometry is an extra clue only for known display sizes without camera data.
 return tuple(sorted(im.size)) in {(640,1136),(750,1334),(828,1792),(1080,1920),(1125,2436),
   (1170,2532),(1179,2556),(1206,2622),(1242,2208),(1242,2688),(1284,2778),(1290,2796),(1320,2868)}

def bottom_bar(path):
 # Look for the short, flat, high-contrast home indicator at the bottom centre.
 with Image.open(path) as im:
  w,h=im.size
  if w<300 or h<500:return False
  strip=im.crop((0,int(.974*h),w,h)).convert('L').resize((160,24))
 pixels=list(strip.tobytes());run=0
 for y in range(3,22):
  row=pixels[y*160:(y+1)*160]
  band=row[63:97]
  if max(band)-min(band)>18 or not (max(band)<50 or min(band)>205):run=0;continue
  tone=sum(band)/len(band)
  def border(step):
   return next((d for d in range(17,42) if abs(row[80+step*d]-tone)>45),99)
  left,right=border(-1),border(1)
  if abs(left-right)<=3 and 40<=left+right<=68:
   run+=1
   if run>=2:return True
  else:run=0
 return False

def read_document(tsv,path,*,features=None):
 # Tesseract sparse mode reports many low-confidence fragments in foliage, signs and crowds.
 # Require readable, spatially organised text for the generic page rule.
 lines={};width=height=0;top_clock=False;all_words=[];mid_tokens=[]
 for record in tsv.splitlines()[1:]:
  cells=record.split('\t',11)
  if len(cells)!=12:continue
  if cells[0]=='1':
   width,height=int(cells[8]),int(cells[9]);continue
  if cells[0]!='5':continue
  word=cells[11].strip()
  if not word:continue
  all_words.append(word)
  confidence=float(cells[10])
  if confidence>=45:mid_tokens.append(word)
  if confidence<55:continue
  x,y,w,h=map(int,cells[6:10])
  if re.fullmatch(r'(?:[01]?\d|2[0-3]):[0-5]\d',word) and y<.29*height and (h>.035*height or y<.065*height):
   top_clock=True
  if len(re.sub(r'\W','',word))<2:continue
  lines.setdefault(tuple(cells[1:5]),[]).append((word,x,y,w,h,confidence))
 if not width or not height:raise ValueError('Document check returned no page')
 text='\n'.join(' '.join(d[0] for d in line) for line in lines.values())
 ratio=max(height,width)/min(height,width)
 screenshot=False
 if 1.72<=ratio<=2.26:
  ui=bool(re.search(r'\b(?:notifications?|notification centre|swipe up|do not disturb|charging|unlock|'+ocr_terms('сповіщення','уведомления')+r'|notificações|desbloquear)\b',text,re.I))
  day=bool(re.search(r'\b(?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|'+ocr_terms('понеділок','вівторок','середа','четвер','п’ятниця','субота','неділя')+r')\b',text,re.I))
  if (top_clock and (ui or day or 2.13<=ratio<=2.20)) or (height>width and 2.13<=ratio<=2.20 and bottom_bar(path)):
   screenshot=True
   if features is None:return screenshot_hold()
 good=[line for line in lines.values() if len(line)>=3 and sum(w[5] for w in line)/len(line)>=72]
 words=[w for line in good for w in line]
 dense=(len(good)>=12 and len(words)>=60 and len({w[0].casefold() for w in words})>=25
        and max(w[2] for w in words)-min(w[2] for w in words)>.33*height)
 # High-risk document fields are independent of generic page density.
 if features is not None:
  try:from . import document_scores as _ds
  except ImportError:import document_scores as _ds
  features.update(lines=len(good),words=len(words),unique=len({w[0].casefold() for w in words}),
                  height=(max(w[2] for w in words)-min(w[2] for w in words))/height if words else 0.,
                  clock=int(top_clock),screenshot=int(screenshot),**_ds.mid_ocr_features(mid_tokens))
 result=document_signals(' '.join(all_words),dense=dense,features=features)
 return screenshot_hold() if screenshot else result

def screenshot_hold():
 return {'suspected':True,'reason':'Looks like a screenshot','screenshot':True}

def ocr(path,languages,*,features=None):
 args=[os.environ.get('OURDAYS_TESSERACT','tesseract'),str(Path(path).resolve()),'stdout','-l',languages,'--psm','11','tsv'];options={}
 if features is not None:
  try:from . import processing
  except ImportError:import processing
  args,options=processing.worker_command(args)
 result=subprocess.run(args,**options,capture_output=True,timeout=OCR_SECONDS,check=True,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
 return read_document(result.stdout.decode('utf-8',errors='replace'),path,features=features)

def capture_date(value):
 if not value:return ''
 value=str(value).strip()
 if re.match(r'^\d{4}:\d{2}:\d{2}',value):value=value[:10].replace(':','-')+value[10:]
 try:return dt.datetime.fromisoformat(value).replace(tzinfo=None).isoformat(timespec='seconds')
 except ValueError:return ''

def distance(a,b):
 if not all(k in p for p in (a,b) for k in ('lat','lon')):return None
 x,y=map(math.radians,(a['lat'],b['lat']));dl=math.radians(b['lon']-a['lon'])
 return 6371*2*math.asin(min(1,math.sqrt(math.sin((y-x)/2)**2+math.cos(x)*math.cos(y)*math.sin(dl/2)**2)))

def clean_homes(homes):
 """Check the homes of a family settings file and return them in the form the trip rule uses."""
 if not isinstance(homes,list) or len(homes)>50:raise ValueError('Homes: expected a list')
 out=[]
 for h in homes:
  if not isinstance(h,dict) or any(type(h.get(k)) not in (int,float) for k in ('lat','lon')) or not -90<=h['lat']<=90 or not -180<=h['lon']<=180:raise ValueError('Homes: each home needs lat and lon')
  days=[]
  for key,open_end in (('from','0001-01-01'),('until','9999-12-31')):
   day=h.get(key) or open_end
   try:dt.date.fromisoformat(day)
   except (TypeError,ValueError):raise ValueError('Homes: dates look like 2019-09-01, or null for no limit')
   days.append(day)
  out.append({'id':str(h.get('id',''))[:32],'name':str(h.get('name',''))[:200],'place':str(h.get('place',''))[:200],'lat':float(h['lat']),'lon':float(h['lon']),'from':days[0],'until':days[1]})
 return out

# --- The trip rule: a trip holds only photos taken on the trip; photos taken at home stay at home. -----------------
# With coordinates, the place decides: farther than `away_km` from the home of that day is "away". Without
# coordinates, a name alone never places the photo on a trip.
def located(photo):
 return (all(type(photo.get(k)) in (int,float) and abs(photo[k])<=limit for k,limit in (('lat',90),('lon',180)))
         and (photo['lat']!=0 or photo['lon']!=0))
def home_on(day,homes):
 return next((h for h in homes if h['from']<=str(day)[:10]<=h['until']),None)
def whereabouts(photo,homes,away_km):
 """'away' or 'home' for a photo with coordinates; '' when it has none or no home is known for its day."""
 home=home_on(photo.get('date',''),homes)
 if not home or not located(photo):return ''
 return 'away' if distance(photo,home)>away_km else 'home'
def travellers(photos,homes,away_km):
 """Only located frames establish travellers. A shared tag cannot extend a journey."""
 away=[set(family(p)) for p in photos if whereabouts(p,homes,away_km)=='away']
 return set().union(*away),sum(bool(w) for w in away)

def trip_doubts(event_photos,incoming,homes,away_km):
 """Require confirmation for home or unlocated frames in a GPS-backed trip."""
 everything=list(event_photos)+list(incoming)
 if not homes or not any(whereabouts(p,homes,away_km)=='away' for p in everything):return {}
 who,evidence=travellers(everything,homes,away_km);out={}
 for p in incoming:
  people=set(family(p))
  if whereabouts(p,homes,away_km)=='home':out[p['id']]='home'
  elif not located(p) and not p.get('onTrip'):
   out[p['id']]='nobody' if evidence>=TRIP_EVIDENCE and people and not people&who else 'unknown'
 return out
def _writable_db(path):
 s=str(path)
 return bool(s and s!=':memory:' and 'mode=memory' not in s and 'mode=ro' not in s)
def save_homes(db,settings,*,startup=False):
 """Store the homes and the trip distance of a family settings file in the service database. Returns how many homes."""
 if not isinstance(settings,dict) or not isinstance(settings.get('grouping',{}),dict):raise ValueError('Expected a family settings file')
 homes=clean_homes(settings.get('homes',[]));away_km=settings.get('grouping',{}).get('awayKm',60)
 if type(away_km) not in (int,float) or not 1<=away_km<=MAX_AWAY_KM:raise ValueError('grouping.awayKm: expected a number of kilometres')
 bridge_km=settings.get('grouping',{}).get('bridgeKm',300);weekly=settings.get('grouping',{}).get('weeklyHomeGroups',True)
 if type(bridge_km) not in (int,float) or not 0<=bridge_km<=20000:raise ValueError('grouping.bridgeKm: expected a number of kilometres')
 if type(weekly) is not bool:raise ValueError('grouping.weeklyHomeGroups: expected true or false')
 stamp=dt.datetime.now(dt.timezone.utc).isoformat()
 with closing(sqlite3.connect(db,timeout=30)) as con,con:
  if _writable_db(db):
   con.execute('PRAGMA synchronous=NORMAL')
   con.execute('PRAGMA busy_timeout=30000')
  con.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL)')
  if startup and con.execute("SELECT 1 FROM settings WHERE key='grouping.custom'").fetchone():
   return len(json.loads(con.execute("SELECT value FROM settings WHERE key='grouping.homes'").fetchone()[0]))
  con.execute("DELETE FROM settings WHERE key='grouping.custom'")
  if con.execute("SELECT 1 FROM sqlite_master WHERE name='home_undo'").fetchone():con.execute('DELETE FROM home_undo')
  con.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',('grouping.homes',json.dumps(homes,ensure_ascii=False),stamp))
  con.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',('grouping.awayKm',json.dumps(away_km),stamp))
  con.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',('grouping.bridgeKm',json.dumps(bridge_km),stamp))
  con.execute('INSERT OR REPLACE INTO settings VALUES(?,?,?)',('grouping.weeklyHomeGroups',json.dumps(weekly),stamp))
 return len(homes)
# --- What an import app may say about a file, next to its bytes. -----------------------------------------------------
def instant(value):
 """An ISO 8601 time such as 2026-07-04T18:30:00Z, with or without fractions of a second and an offset."""
 m=re.fullmatch(r'(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d{1,9}))?(Z|[+-]\d{2}:?\d{2})?',str(value).strip())
 if not m:raise ValueError('Expected a time such as 2026-07-04T18:30:00Z')
 zone=m[4] or '';zone='+00:00' if zone=='Z' else zone if ':' in zone or not zone else zone[:3]+':'+zone[3:]
 return dt.datetime.fromisoformat(m[1]+'T'+m[2]+'.'+(m[3] or '0')[:6].ljust(6,'0')+zone)
def clean_hints(source_id=None,rev=None,taken=None,location=None):
 """Check what a sender says about a file: its id and edit time in the sender's library (X-Source-Id, X-Source-Rev),
 and the capture time and place the library records (X-Taken-At, X-Location). Returns only the values given, as
 {'asset','rev','taken','lat','lon'}. `rev` is kept in one fixed UTC form, so two of them compare as text. `taken`
 keeps the clock time as the sender wrote it; a time sent in UTC therefore stays in UTC."""
 out={}
 try:
  if source_id:
   if not re.fullmatch(r'[\x21-\x7e]{1,200}',source_id):raise ValueError
   out['asset']=source_id
  if rev:
   t=instant(rev);out['rev']=(t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
  if taken:out['taken']=instant(taken).replace(tzinfo=None).isoformat(timespec='seconds')
  if location:
   lat,lon=(float(v) for v in location.split(','))
   if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat)<=90 and abs(lon)<=180):raise ValueError
   if lat or lon:out.update(lat=lat,lon=lon)
 except (ValueError,TypeError,OverflowError):raise ValueError('Check the details sent with the file: its source id, edit time, capture time or location')
 if ('asset' in out)!=('rev' in out):raise ValueError('A source id and its edit time are sent together')
 return out
def span(a,b):
 """A range of days in words, as event titles carry it: 7–13 December 2026."""
 if a==b:return f'{a.day} {MONTHS[a.month-1]} {a.year}'
 if a.year!=b.year:return f'{a.day} {MONTHS[a.month-1]} {a.year} — {b.day} {MONTHS[b.month-1]} {b.year}'
 if a.month==b.month:return f'{a.day}–{b.day} {MONTHS[a.month-1]} {a.year}'
 return f'{a.day} {MONTHS[a.month-1]} — {b.day} {MONTHS[b.month-1]} {b.year}'
def title_source(event):
 """Keep every explicit or ambiguous title. Compare legacy text byte for byte."""
 if 'titleSource' in event:
  return 'auto' if event['titleSource']=='auto' else 'person'
 try:
  start,end=(dt.date.fromisoformat(event[k]) for k in ('start','end'))
 except (TypeError,KeyError,ValueError):
  return 'person'
 if end<start:return 'person'
 place=event.get('place','')
 if place in ('',PLACE_UNSET,NO_LOCATION):place='Family day' if start==end else 'Family days'
 return 'auto' if event.get('title')==f'{place} · {span(start,end)}' else 'person'

def regroup_fields(event,title,place,kind):
 # Never use a regrouping request to rename a manual destination. An
 # explicit rename goes through the versioned event editor.
 origin=title_source(event)
 event['titleSource']=origin
 before=(event.get('title'),event.get('place',''),event.get('kind'))
 if origin=='auto':event['title']=title.strip()[:200]
 event['place']=(place or event.get('place',''))[:200]
 if kind in ('day','trip'):event['kind']=kind
 # The Ukrainian title and the place-list mark describe the old name, so they go with it.
 if (event.get('title'),event.get('place',''),event.get('kind'))!=before:
  event.pop('titleUk',None);event.pop('placeSource',None)
 return origin=='auto'

class TripDoubt(ValueError):
 """Photos were refused for a trip. `photos` is {photo id: 'home' | 'nobody'}; the caller may confirm them with onTrip."""
 message='Some photos do not look like part of this trip: they were taken at home or show nobody who travelled. Add them to another event, or confirm that they were taken on the trip'
 def __init__(self,photos):
  super().__init__(self.message);self.photos=photos
def stacks_follow(con,source,into,moved):
 """Keep stacks of similar photos with their photos when the photos `moved` leave the event `source` for `into`.
 A stack that moves whole goes along. A stack that is split stays with its shown photo and keeps the photos on
 that side; with fewer than two photos left there, the stack ends and its photos show separately. Runs inside the
 caller's transaction. Returns how many stacks it touched."""
 try:rows=con.execute('SELECT id,cover,alternate,members FROM photo_stacks WHERE event=?',(source,)).fetchall()
 except sqlite3.OperationalError:return 0  # a database the album service has not opened yet has no stacks table
 moved=set(moved);touched=0
 for ident,cover,alternate,members in rows:
  ids=json.loads(members) if members else [cover,alternate]
  if not moved.intersection(ids):continue
  touched+=1;others=[i for i in ids if i!=cover and (i in moved)==(cover in moved)]
  if not others:con.execute('DELETE FROM photo_stacks WHERE id=?',(ident,))
  else:con.execute('UPDATE photo_stacks SET event=?,alternate=?,members=? WHERE id=?',(into if cover in moved else source,others[0],json.dumps([cover,*others]),ident))
 return touched

COAST_KM=25  # km; load_family() replaces it with grouping.coastKm from the family settings
try:load_family()
except RuntimeError:pass  # no checkout beside this file (the server): UploadStore loads it from the web root
def point_inside(x,y,ring):
 result=False;j=len(ring)-1
 for i,(xi,yi,*_) in enumerate(ring):
  xj,yj=ring[j][:2]
  if (yi>y)!=(yj>y) and x<(xj-xi)*(y-yi)/(yj-yi)+xi:result=not result
  j=i
 return result

def _degrees(parts,ref,directions):
 if isinstance(ref,bytes):ref=ref.decode('ascii')
 ref=ref.strip().upper() if isinstance(ref,str) else ''
 if ref not in tuple(directions) or not 1<=len(parts)<=3:raise ValueError()
 degrees,*rest=map(float,parts)
 if not math.isfinite(degrees) or degrees<0 or any(not 0<=value<60 for value in rest):raise ValueError()
 return (degrees+sum(v/60**i for i,v in enumerate(rest,1)))*(-1 if ref==directions[1] else 1)

def _xmp_coordinate(text,directions):
 value=text.strip().upper()
 if value[-1:] in tuple(directions):
  return _degrees(value[:-1].split(','),value[-1],directions)
 return float(value)

def _embedded_location(im,exif):
 """Use a complete coordinate pair from one source. Never combine unrelated fields."""
 try:
  gps=exif.get_ifd(34853)
  pair=dict(lat=_degrees(gps[2],gps[1],'NS'),lon=_degrees(gps[4],gps[3],'EW'))
  if located(pair):return pair
 except (KeyError,TypeError,ValueError,ZeroDivisionError,OverflowError,OSError,IndexError):pass
 # Read only simple EXIF GPS fields from a bounded embedded XMP packet.
 # Avoid metadata from referenced resources or unrelated nested descriptions.
 from xml.etree import ElementTree as ET
 rdf='{http://www.w3.org/1999/02/22-rdf-syntax-ns#}'
 tag='{http://ns.adobe.com/exif/1.0/}GPS'
 for key in ('xmp','XML:com.adobe.xmp'):
  raw=im.info.get(key)
  if not isinstance(raw,(str,bytes)) or len(raw)>1024*1024:continue
  try:
   xml=raw.decode('utf-8-sig') if isinstance(raw,bytes) else raw
   if '<!DOCTYPE' in xml or '<!ENTITY' in xml or '\x00' in xml:continue
   root=ET.fromstring(xml)
  except (ET.ParseError,ValueError,LookupError):continue
  graph=root if root.tag==rdf+'RDF' else root.find(rdf+'RDF')
  if graph is None:continue
  for desc in graph.findall(rdf+'Description'):
   if desc.get(rdf+'about',''):continue
   def field(name):return desc.get(tag+name) or desc.findtext(tag+name) or ''
   try:
    pair=dict(lat=_xmp_coordinate(field('Latitude'),'NS'),lon=_xmp_coordinate(field('Longitude'),'EW'))
    if located(pair):return pair
   except (ValueError,TypeError,OverflowError):continue
 return {}

def metadata(im):
 exif=im.getexif();nested=exif.get_ifd(34665) if 34665 in exif else {}
 date=capture_date(nested.get(36867) or exif.get(36867) or nested.get(36868))
 data={'date':date,'people':[],'selections':[]}
 # Only known labels are accepted; missing face metadata is never inferred.
 iptc=IptcImagePlugin.getiptcinfo(im) or {};keywords=iptc.get((2,25),[])
 if not isinstance(keywords,list):keywords=[keywords]
 for word in keywords:
  name=word.decode('utf-8',errors='replace') if isinstance(word,bytes) else str(word)
  if unicodedata.normalize('NFC',name).lower() in ALIASES:data['people'].append(name)
 data.update(_embedded_location(im,exif))
 return data

def edited_event(event):
 """A trip that gains another photo or changes to a day is no longer a short trip."""
 if event.get('kind')!='trip' or len(event['photos'])!=1:event.pop('shortTrip',None)
 return json.dumps(event)

def archive_readers():
 """The two functions of the album service that say where the first archive is read from (its files, or the database
 once it was folded in), so that this module and the service always read the same one."""
 import sys
 main=sys.modules.get('__main__')
 if hasattr(main,'archive_key') and hasattr(main,'archive_load'):return main.archive_key,main.archive_load   # the service started as a script
 try:from .shared_edits import archive_key,archive_load
 except ImportError:from shared_edits import archive_key,archive_load
 return archive_key,archive_load
try:from . import screening as protocol
except ImportError:import screening as protocol

class PrivacyGate:
 """Local, persistent child. No DB handles, filenames or network API in the protocol."""
 failed=False;supports_id=True;id_head=None;scene_head=None
 def __init__(self,root):
  self.root=root;self.child=None;self.lock=threading.RLock()
 @property
 def python(self):
  win=self.root/'venv/Scripts/python.exe'
  return win if os.name=='nt' and win.is_file() else self.root/'venv/bin/python'
 def close(self):
  with self.lock:
   proc,self.child,self.id_head,self.scene_head=self.child,None,None,None
   if proc:
    if proc.poll() is None:proc.kill()
    proc.wait()
    for pipe in (proc.stdin,proc.stdout):
     try:pipe.close()
     except OSError:pass
 def check(self,path):
  result=self.exchange(path,include_pet=True,include_id=True)
  if not isinstance(result,tuple):return result
  values,pet,id_card=result
  verdict=protocol.admission(values,id_card=id_card)
  verdict.pet=pet
  return verdict
 def exchange(self,path,*,include_pet=False,include_id=False):
  result=self._exchange(path,include_pet=include_pet,include_id=include_id)
  self.failed=result=='unavailable'
  return result
 def _exchange(self,path,*,include_pet=False,include_id=False):
  if os.environ.get('OURDAYS_PRIVACY_STATE')=='failed':return 'unavailable'
  # Called outside the SQLite write transaction. A timeout also covers a stalled pipe.
  import secrets
  with self.lock:
   try:
    if isinstance(path,bytes):data=path  # An in-memory display rotation for an album check.
    else:
     with path.open('rb') as f:data=f.read(MAX_FILE+1)
    if not 0<len(data)<=MAX_FILE:return 'unavailable'
    limit=PRIVACY_SECONDS
    if self.child is None:
     limit=PRIVACY_START
     script=self.root/'privacy_worker.py'
     self.legacy=protocol.legacy(script)
     args=[str(self.python),'-I','-B',str(script),str(self.root/'clip')]
     if not self.legacy:args.append('--scores-v1')
     try:from . import processing
     except ImportError:import processing
     args,options=processing.worker_command(args)
     options['env']={**os.environ,'OURDAYS_PET_REVIEW':'1'}
     self.child=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
       close_fds=True,**options)
    proc=self.child
    request=b'' if self.legacy else secrets.token_bytes(16)
    expired=threading.Event()
    def expire():
     expired.set()
     proc.kill()
    timer=threading.Timer(limit,expire);timer.daemon=True;timer.start()
    try:
     proc.stdin.write(len(data).to_bytes(4,'big')+request);proc.stdin.write(data);proc.stdin.flush()
     reply=proc.stdout.readline(protocol.LIMIT+1)
    finally:timer.cancel()
    if expired.is_set() or proc.poll() is not None:
     self.close()
     return 'unavailable'
    if not self.legacy:
     return protocol.decode_for(self,reply,request,include_pet=include_pet,include_id=include_id)
    self.id_head=self.scene_head=False
    if reply in (b'clear\n',b'hold\n',b'document\n',b'screenshot\n'):return reply.strip().decode('ascii')
   except (OSError,ValueError,RecursionError,subprocess.SubprocessError):pass
   self.close()
   return 'unavailable'

class UploadStore:
 screening=None
 upload_room=MAX_FILE+512*1024**2
 @property
 def document_reader(self):
  return bool(self.available and self.document_check and self.ocr_function is None)
 @property
 def checking_documents(self):
  return self.document_reader and not self.document_failed and not self.reader_failed
 def __init__(self,webroot,db,ocr_function=None,start_worker=True):
  load_family(webroot)
  self.set_members=set_members
  try:from . import import_queue
  except ImportError:import import_queue
  self.dispatch=import_queue
  try:from . import videos
  except ImportError:import videos
  self.videos=videos.Videos(self)
  self.processing_rates=import_queue.Throughput()
  self.finish_in_background=None
  self.webroot=Path(webroot);self.db=Path(db);self.root=self.db.parent/'uploads'
  if self.db.is_file():
   try:from . import shared_edits as _se
   except ImportError:
    try:import shared_edits as _se
    except ImportError:_se=None
   if _se is not None:_se.check_compatible(self.db)
  for part in ('raw','images','originals'): (self.root/part).mkdir(parents=True,exist_ok=True)
  self.lock=threading.RLock();self.wake=threading.Event();self.stop=threading.Event()
  self._world_lock=threading.Lock()
  self.match_hashes=None;self._removed_cache=None;self._events_cache=None;self._events_cache_lock=threading.RLock()
  self.index_ready=False;self.index_error='';self.index_skipped=0;self.index_held=False;self.index_retry=0;self.base_key=None;self.base=[];self.manifest={};self._base_state=None
  self.reader_version='';self.reader_failed=False
  self.ocr_function=ocr_function;self.languages='eng';self.available=ocr_function is not None
  if not self.available:
   try:
    out=subprocess.check_output([os.environ.get('OURDAYS_TESSERACT','tesseract'),'--list-langs'],stderr=subprocess.STDOUT,timeout=30).decode()
    langs=[l for l in ['eng','rus','por'] if l in out.split()]
    version=subprocess.check_output([os.environ.get('OURDAYS_TESSERACT','tesseract'),'--version'],stderr=subprocess.STDOUT,timeout=30)
    self.reader_version=hashlib.sha256(version).hexdigest()[:16]
    self.available=bool(langs);self.languages='+'.join(langs)
   except (OSError,subprocess.SubprocessError):pass
  # The standalone launcher can allow uploads without OCR. Its no-op
  # fallback (or a demo callback) is not evidence that Tesseract runs.
  self.document_check=self.available and ocr_function is None
  self.document_failed=False;self.privacy_ok=None
  with closing(self.connect()) as con, con:
   if _writable_db(self.db):
    if con.execute('PRAGMA journal_mode').fetchone()[0].lower()!='wal':con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA synchronous=NORMAL')
    con.execute('PRAGMA busy_timeout=15000')
   con.executescript('''
    CREATE TABLE IF NOT EXISTS pet_visual(file TEXT PRIMARY KEY, candidate INTEGER NOT NULL, vector BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS privacy_gate(enabled INTEGER PRIMARY KEY CHECK(enabled=1));
    CREATE TABLE IF NOT EXISTS upload_batches(id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS upload_files(id TEXT PRIMARY KEY,batch TEXT NOT NULL,client TEXT NOT NULL,name TEXT NOT NULL,sha TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,UNIQUE(batch,client));
    CREATE TRIGGER IF NOT EXISTS delete_pet_visual AFTER DELETE ON upload_files
      BEGIN DELETE FROM pet_visual WHERE file=OLD.id; END;
    CREATE TRIGGER IF NOT EXISTS clear_pet_visual AFTER UPDATE OF status ON upload_files
      WHEN NEW.status IN ('removed','deleted','dismissed','error','duplicate','queued')
      BEGIN DELETE FROM pet_visual WHERE file=NEW.id; END;
    CREATE TABLE IF NOT EXISTS upload_events(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS upload_folders(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
    CREATE VIEW IF NOT EXISTS upload_timeline AS SELECT * FROM upload_events UNION ALL SELECT * FROM upload_folders;
    CREATE TRIGGER IF NOT EXISTS timeline_edit INSTEAD OF UPDATE OF payload ON upload_timeline BEGIN
     UPDATE upload_events SET payload=NEW.payload WHERE id=OLD.id;
     UPDATE upload_folders SET payload=NEW.payload WHERE id=OLD.id;
    END;
    CREATE TRIGGER IF NOT EXISTS timeline_remove INSTEAD OF DELETE ON upload_timeline BEGIN
     DELETE FROM upload_events WHERE id=OLD.id;
     DELETE FROM upload_folders WHERE id=OLD.id;
    END;
    CREATE TABLE IF NOT EXISTS photo_fingerprints(id TEXT PRIMARY KEY,source TEXT NOT NULL,payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS removed_photos(id TEXT PRIMARY KEY,sha TEXT,fingerprint TEXT,at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS upload_hints(file TEXT PRIMARY KEY,asset TEXT,rev TEXT,taken TEXT,lat REAL,lon REAL);
    CREATE TABLE IF NOT EXISTS photo_dates(source TEXT NOT NULL,photo TEXT NOT NULL,target TEXT NOT NULL,day TEXT NOT NULL,PRIMARY KEY(source,photo));
    CREATE TABLE IF NOT EXISTS date_undo(token TEXT PRIMARY KEY,payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS trip_questions(photo TEXT PRIMARY KEY,payload TEXT NOT NULL,
        later INTEGER NOT NULL DEFAULT 0,visible INTEGER NOT NULL DEFAULT 0,current INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS trip_question_state(id INTEGER PRIMARY KEY CHECK(id=1),source TEXT NOT NULL,
        version TEXT NOT NULL,deferred TEXT);
    CREATE TABLE IF NOT EXISTS home_undo(token TEXT PRIMARY KEY,payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS trip_name_undo(token TEXT PRIMARY KEY,payload TEXT NOT NULL,at REAL NOT NULL);
    CREATE TABLE IF NOT EXISTS import_hidden(batch TEXT NOT NULL,photo TEXT PRIMARY KEY,token TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS import_operations(
      generation INTEGER,operation TEXT,actor TEXT,digest TEXT,receipt TEXT,source TEXT,library TEXT,
      names TEXT,links TEXT,undone INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(generation,operation));
    CREATE INDEX IF NOT EXISTS upload_hints_asset ON upload_hints(asset);
    CREATE INDEX IF NOT EXISTS idx_upload_files_status ON upload_files(status);
    CREATE INDEX IF NOT EXISTS idx_upload_files_sha ON upload_files(sha);
    CREATE INDEX IF NOT EXISTS idx_removed_photos_sha ON removed_photos(sha);
   ''')
   try:from . import processing
   except ImportError:import processing
   self.dispatch.initialize(con)
   videos.create_table(con)
   processing.observe(con)
   try:from . import people_generation
   except ImportError:import people_generation
   people_generation.observe(con)
   if _writable_db(self.db):ensure_upload_revision_triggers(con)
   # Remember activation across restarts. Losing the models must never switch protection off.
   root=Path(os.environ.get('OURDAYS_PRIVACY_DIR',self.db.parent/'privacy'))
   state=os.environ.get('OURDAYS_PRIVACY_STATE')
   if state:self.privacy_ok=state=='ready'
   if state or root.is_dir():con.execute('INSERT OR IGNORE INTO privacy_gate VALUES(1)')
   if con.execute('SELECT 1 FROM privacy_gate').fetchone():self.screening=PrivacyGate(root)
   if start_worker:
    con.execute("UPDATE upload_files SET status='queued' WHERE status='processing'")
    # Retry blocked placement after a service repair, preserving all holds.
    con.execute("UPDATE import_dispatch SET attempts=0,retry=0 WHERE result IS NULL")
  self.thread=None
  self.processing_handlers={}
  self.processing_commit=threading.RLock()
  self.model_slot=threading.Lock()
  self.processing_error=False;self.processing_thread=None
  self.unsaved={}  # Photos this service claimed but could not finish: id -> [tries, when to try again, or None while it runs]
  self.sweep_deleted_files()
  if start_worker:
   self.clear_old_transfers();self.videos.open()
   self.thread=threading.Thread(target=self.worker,daemon=True);self.thread.start()
 def unlink_deleted_files(self,idents):
  for ident in idents:
   if not isinstance(ident,str) or not re.fullmatch('[a-f0-9]{32}',ident):continue
   for size in ('full','preview','thumb'):
    with suppress(OSError):(self.root/'images'/f'{ident}-{size}.jpg').unlink(missing_ok=True)
   with suppress(OSError):
    for kept in (self.root/'originals').glob(ident+'.*'):kept.unlink(missing_ok=True)
   with suppress(OSError):(self.root/'video'/f'{ident}.mp4').unlink(missing_ok=True)
 def sweep_deleted_files(self):
  with suppress(OSError,sqlite3.Error):
   if self.root.is_symlink():return
   with closing(self.connect()) as con:
    gone={r[0] for r in con.execute("SELECT id FROM upload_files WHERE status='deleted'")}
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='admin_purged'").fetchone():
     gone.update(r[0][7:] for r in con.execute("SELECT photo FROM admin_purged WHERE photo LIKE 'upload-%'") if re.fullmatch('upload-[a-f0-9]{32}',r[0]))
   if gone:self.unlink_deleted_files(gone)
 def clear_old_transfers(self):
  # Only the temporary name used while receiving a file. Accepted files and
  # retryable originals have no suffix and must survive a restart.
  raw=self.root/'raw'
  before=time.time()-24*60*60
  with suppress(OSError):
   if self.root.is_symlink() or raw.is_symlink() or raw.resolve().parent!=self.root.resolve():return
   for path in raw.glob('*.part'):
    if not re.fullmatch(r'[0-9a-f]{32}\.part',path.name):continue
    with suppress(OSError):
     if not path.is_symlink() and path.is_file() and path.stat().st_mtime<before:path.unlink()
 def connect(self,timeout=30):
  con=sqlite3.connect(self.db,timeout=timeout);con.row_factory=sqlite3.Row
  if _writable_db(self.db):
   con.execute('PRAGMA synchronous=NORMAL')
   con.execute(f'PRAGMA busy_timeout={max(1,int(timeout*1000))}')
  return con
 def close(self):
  self.stop.set();self.wake.set()
  if self.thread:self.thread.join(timeout=70)
  self.videos.close()
  if self.processing_thread:self.processing_thread.join(timeout=70)
  if self.screening:self.screening.close()
  self.match_hashes=None;self._removed_cache=None;self._events_cache=None
 def read(self,url):
  p=(self.webroot/url.lstrip('/')).resolve()
  if not p.is_relative_to(self.webroot.resolve()):raise ValueError('Invalid album path')
  return json.loads(p.read_text(encoding='utf-8'))
 def load_base(self,con=None):
  return _clone_events(self._base_events(con))
 def _base_events(self,con=None):
  # The worker only reads this snapshot. External callers of load_base still get a copy.
  archive_key,archive_load=archive_readers()
  if con is not None:
   key=archive_key(self.webroot,con)
   state=self._base_state
   if state and state[0]==key and self.base_key==key:return state[2]
   m,base=archive_load(self.webroot,con,key)
   self.manifest=m;self.base=base;self.base_key=key;self._base_state=(key,m,base);self.index_ready=False;self.wake.set()
   return base
  with closing(self.connect()) as c:
   key=archive_key(self.webroot,c)
   state=self._base_state
   if state and state[0]==key and self.base_key==key:return state[2]
   m,base=archive_load(self.webroot,c,key)
  with self.lock:
   state=self._base_state
   if state and state[0]==key and self.base_key==key:return state[2]
   with closing(self.connect()) as c:
    current=archive_key(self.webroot,c)
    if current!=key:
     if state and state[0]==current and self.base_key==current:return state[2]
     m,base=archive_load(self.webroot,c,current);key=current
   self.manifest=m;self.base=base;self.base_key=key;self._base_state=(key,m,base);self.index_ready=False;self.wake.set()
   return base
 def status(self):
  self.load_base()
  return {'enabled':self.available,'indexReady':self.index_ready,'error':self.index_error,
   'documentCheck':self.checking_documents,
   'maxFileBytes':MAX_FILE,'maxBatch':MAX_BATCH,'formats':['JPEG','PNG','HEIC','HEIF','WebP'],'tripRule':bool(self.trip_settings()[0]),'keepsOriginals':True,'privacyGate':bool(self.screening)}
 def trip_settings(self,con=None):
  """(homes, away km) for the trip rule. What `shared_edits.py homes-set` stored in the service database wins over
  the family settings file; on the server that file has no homes, so the database is the only source there."""
  with closing(self.connect()) if con is None else nullcontext(con) as db:
   if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='settings'").fetchone():return HOMES,AWAY_KM
   rows={r[0]:json.loads(r[1]) for r in db.execute("SELECT key,value FROM settings WHERE key IN ('grouping.homes','grouping.awayKm')")}
  return rows.get('grouping.homes',HOMES),float(rows.get('grouping.awayKm',AWAY_KM))
 def rebuild_index(self):
  base=self.load_base();key=self.base_key
  with closing(self.connect()) as con:
   known={r['id']:r['source'] for r in con.execute('SELECT id,source FROM photo_fingerprints')}
   removed={r[0] for r in con.execute('SELECT id FROM removed_photos')}
  pending=[];limit=1
  # One damaged picture is left out of the comparison and counted. Many of them mean that the folder itself
  # is not there: then uploads wait, because no copy of an archive photo could be recognised.
  skipped=0;allowed=max(5,sum(len(event['photos']) for event in base)//20)
  def flush():
   nonlocal limit
   if not pending:return
   with self.processing_commit,closing(self.connect()) as con,con:
    con.executemany('INSERT OR REPLACE INTO photo_fingerprints VALUES(?,?,?)',pending)
   pending.clear();limit=250
  for event in base:
   for p in event['photos']:
    if self.stop.is_set():
     flush()
     return
    source=p.get('preview',p['src'])
    if known.get(p['id'])==source:continue
    try:
     path=(self.webroot/source.lstrip('/')).resolve()
     if not path.is_relative_to(self.webroot.resolve()):raise ValueError('Invalid photo path')
     with Image.open(path) as im:fp=fingerprint(ImageOps.exif_transpose(im).convert('RGB'))
    except MemoryError:raise
    except Exception as e:
     if p['id'] in removed:continue
     skipped+=1
     error_log.report(e)
     continue
    fp.update(id=p['id'],src=p.get('thumb',p['src']),eventId=event['id'],date=p['date'])
    # Startup indexing must not exhaust the reviewer's bounded snapshot
    # retries. Batch writes after scoring images outside the commit guard.
    pending.append((p['id'],source,json.dumps(fp)))
    if len(pending)>=limit:flush()
  flush()
  with self.lock:
   if key==self.base_key:
    self.index_skipped=skipped;self.index_held=skipped>allowed
    if self.index_held:
     self.index_retry=time.monotonic()+60
     self.index_error='Many archive pictures cannot be read. New photos wait until the picture folder is back.'
     return
    self.match_hashes=None
    if self.thread:
     with closing(self.connect()) as con:self.prepare_matches(con)
    self.index_ready=True;self.index_error=''
 def background(self):
  # A long handler must never occupy the worker that admits new uploads.
  try:from . import processing
  except ImportError:import processing
  while not self.stop.is_set():
   try:
    # Editing service snapshots use tuples for optimistic version comparisons.
    connect=getattr(getattr(self,'edits_store',None),'connect',self.connect)
    with closing(connect()) as db:
     poll=getattr(self.processing_handlers.get('faces'),'poll',None)
     if self.index_ready and poll:poll(db)
     more=self.index_ready and processing.work(db,self.processing_handlers,self.processing_commit,admission=self.available,model_slot=self.model_slot,rates=self.processing_rates,screening=self.screening)
     self.processing_error=False
     if more:continue
    faces=self.processing_handlers.get('faces');reader=getattr(faces,'reader',None)
    if reader:
     try:from . import video_people
     except ImportError:import video_people
     if video_people.read_next(self,reader,getattr(faces,'admin',None)):continue
   except Exception as e:
    # A queue contention or retry is independent of the upload index.
    error_log.report(e)
    self.processing_error=True
   self.stop.wait(1)

 def worker(self):
  next_finish=0
  while not self.stop.is_set():
   try:
    self._base_events()
    if not self.index_ready and time.monotonic()>=self.index_retry:self.rebuild_index()
    if self.available and self.index_ready and self.finish_in_background and time.monotonic()>=next_finish:
     next_finish=time.monotonic()+1
     if self.dispatch.step(self,self.finish_in_background):self.index_error='';continue
    if self.available and self.index_ready:
     more=self.process_one();self.index_error=''
     if more:continue
    if self.processing_handlers and self.index_ready and self.processing_thread is None:
     self.processing_thread=threading.Thread(target=self.background,daemon=True)
     self.processing_thread.start()
   except Exception as e:
    error_log.report(e)
    self.index_error='Could not prepare the checks. The service needs attention.'
   self.wake.wait(3);self.wake.clear()
 def create(self,payload):
  if not self.available:raise ValueError('Document recognition is not enabled yet')
  if not isinstance(payload,dict):raise ValueError('Invalid batch')
  payload=photo_shoots.prepare_batch(payload,self.events)
  ident=uuid.uuid4().hex
  with closing(self.connect()) as con,con:con.execute('INSERT INTO upload_batches(id,created,payload) VALUES(?,?,?)',(ident,dt.datetime.now(dt.timezone.utc).isoformat(),json.dumps(payload)))
  return self.batch(ident)
 def list_batches(self,unfinished=False):
  with closing(self.connect()) as con:
   # Batches that an import app opened are its own: the upload page has nothing to do in them.
   return [{'id':r['id'],'created':r['created'],'published':bool(r['published']),**json.loads(r['payload'])} for r in con.execute("SELECT * FROM upload_batches WHERE json_extract(payload,'$.import') IS NULL AND (?=0 OR published=0) ORDER BY created DESC LIMIT 100",(int(unfinished),))]
 def sender_batch(self,ident):
  # Older browser drafts predate private continuation. They are for admin
  # review only. The import clients already keep their own batch handles.
  state=self.batch(ident)
  if not (state.get('privateDraft') or 'import' in state):raise LookupError('Batch not found')
  return state
 def discard(self,ident,admin=False):
  # Close an unfinished browser upload. Keep its pictures private and
  # recoverable. This is not a permanent deletion or a published receipt.
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   row=con.execute('SELECT payload FROM upload_batches WHERE id=? AND published=0',(ident,)).fetchone()
   if not row or 'import' in json.loads(row[0]) or not (admin or json.loads(row[0]).get('privateDraft')):
    raise LookupError('Batch not found')
   if con.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",(ident,)).fetchone():
    raise ValueError('Wait until all files have been checked')
   # Failed original writes may share one staging copy. Preserve the bytes
   # under another waiting sender's key before removing this batch's retry.
   raw=self.root/'raw'
   waiting="status='error' AND json_extract(payload,'$.retryStorage')=1"
   retries=con.execute("SELECT id,sha FROM upload_files WHERE batch=? AND "+waiting,(ident,)).fetchall()
   for key,digest in retries:
    path=raw/key
    if path.is_file():
     other=con.execute("SELECT id FROM upload_files WHERE batch!=? AND sha=? AND "+waiting+" ORDER BY rowid DESC LIMIT 1",(ident,digest)).fetchone()
     if other and not (raw/other[0]).exists():path.replace(raw/other[0])
     else:path.unlink()
    con.execute("DELETE FROM upload_hints WHERE file=?",(key,))
    con.execute("UPDATE upload_files SET payload=json_remove(payload,'$.retryStorage') WHERE id=?",(key,))
   con.execute("UPDATE upload_files SET status='dismissed' WHERE batch=? AND status IN ('document','similar','ready')",(ident,))
   con.execute("UPDATE upload_batches SET published=1,payload=json_set(payload,'$.discarded',1) WHERE id=?",(ident,))
  return {'ok':True}
 def batch(self,ident):
  with closing(self.connect()) as con:
   b=con.execute('SELECT * FROM upload_batches WHERE id=?',(ident,)).fetchone()
   if not b or json.loads(b['payload']).get('discarded'):raise LookupError('Batch not found')
   files=[{'id':r['id'],'upload':r['client'],'name':r['name'],'status':r['status'],**json.loads(r['payload'])} for r in con.execute('SELECT * FROM upload_files WHERE batch=? ORDER BY rowid',(ident,))]
  for f in files:
   f.pop('cameraKey',None)
   f.pop('gpsErrorM',None)
   f.pop('fingerprint',None)
   f.pop('documentRule',None)
   f.pop('documentReview',None)
   f.pop('privacyReview',None)
  return {'id':ident,'created':b['created'],'published':bool(b['published']),**json.loads(b['payload']),'files':files}
 def receive_slot(self,con,batch,client):
  item=con.execute('SELECT published,payload FROM upload_batches WHERE id=?',(batch,)).fetchone()
  meta=json.loads(item[1]) if item else {}
  if meta.get('discarded') or not (meta.get('privateDraft') or 'import' in meta):raise LookupError('Batch not found')
  self.videos.photo_only(meta)
  if item[0] or con.execute('SELECT 1 FROM import_dispatch WHERE batch=?',(batch,)).fetchone():
   raise ValueError('This batch has already been published. Create a new one.')
  prior=con.execute('SELECT id,status,payload,sha FROM upload_files WHERE batch=? AND client=?',(batch,client)).fetchone()
  if not prior and con.execute('SELECT count(*) FROM upload_files WHERE batch=?',(batch,)).fetchone()[0]>=MAX_BATCH:
   raise ValueError('A batch can contain up to 300 photos')
  return prior
 def receive(self,batch,client,name,reader,size,hints=None):
  if not self.available:raise ValueError('Document checks unavailable')
  if not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',client):raise ValueError('Invalid file ID')
  if not 0<size<=MAX_FILE:raise ValueError('Files must not exceed 40 MB')
  if shutil.disk_usage(self.root).free < size+512*1024*1024:raise ValueError('The server is running low on free space')
  with closing(self.connect()) as con:
   prior=self.receive_slot(con,batch,client)
   if prior and prior['status']!='error':return {'id':prior['id'],'alreadyReceived':True}
  # Neither the queue nor a database connection waits for a phone. Each
  # sender owns its partial file, including simultaneous retries of one key.
  ident=uuid.uuid4().hex;digest=hashlib.sha256()
  incoming=self.root/'raw'/(ident+'.part')
  installed=None
  try:
   with incoming.open('xb') as dst:
    remaining=size
    while remaining:
     chunk=reader.read(min(1024*1024,remaining))
     if not chunk:raise ValueError('Upload interrupted. Please send the file again.')
     dst.write(chunk);digest.update(chunk);remaining-=len(chunk)
   with self.lock,closing(self.connect()) as con,con:
    con.execute('BEGIN IMMEDIATE')
    prior=self.receive_slot(con,batch,client)
    if prior:
     ident=prior['id']
     retry=prior['status']=='error' and json.loads(prior['payload']).get('retryStorage')
     if not retry:return {'id':ident,'alreadyReceived':True}
    path=self.root/'raw'/ident
    reuse=bool(prior and path.is_file())
    if not reuse:
     if prior and digest.hexdigest()!=prior['sha']:raise ValueError('Upload interrupted. Please send the file again.')
     incoming.replace(path)
     if not prior:installed=path
    # Persist the hold before the worker takes the file. An interrupted send
    # must stay private even if the importer never reaches finish.
    initial=json.dumps(guessed_dates.initial_payload(hints,json.loads(prior['payload']) if prior else None))
    if prior:con.execute("UPDATE upload_files SET status='queued',payload=? WHERE id=?",(initial,ident))
    else:
     con.execute('INSERT INTO upload_files VALUES(?,?,?,?,?,?,?)',(ident,batch,client,Path(name).name[:200],digest.hexdigest(),'queued',initial))
     if hints:con.execute('INSERT OR REPLACE INTO upload_hints VALUES(?,?,?,?,?,?)',(ident,*(hints.get(k) for k in ('asset','rev','taken','lat','lon'))))
  except Exception:
   if installed:installed.unlink(missing_ok=True)
   raise
  finally:incoming.unlink(missing_ok=True)
  self.wake.set()
  return {'id':ident,'alreadyReceived':True} if reuse else {'id':ident}
 def matching_renditions(self,ident,candidates,base):
  """Outside the write transaction, verify at most four likely source images."""
  matches=[];seen=set()
  for score,item in sorted(candidates,key=lambda x:x[0]):
   if score>5 or len(seen)>=4:break
   if 'batch' in item and not item['canCompare']:continue
   key='upload-'+item['id'] if 'batch' in item else item['id']
   if key in seen:continue
   seen.add(key)
   try:
    if 'batch' in item:
     path=self.media(item['id'],'full')
    else:
     src=base.get(key,{}).get('src','')
     if not src or not src.startswith('/'):continue
     path=(self.webroot/src.lstrip('/')).resolve()
     if not path.is_relative_to(self.webroot.resolve()):continue
    with Image.open(self.media(ident,'full')) as recent,Image.open(path) as previous:
     if same_rendering(recent,ImageOps.exif_transpose(previous)):matches.append(key)
   except (ValueError,OSError,LookupError,Image.DecompressionBombError):continue
  return matches

 def stack_renditions(self,con,event,selected,copies):
  """Keep every asset. Only previously untouched photos in the same event can form a new stack."""
  if not any(p['id'] in copies for p in selected):return
  if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='photo_stacks'").fetchone():return
  eid=event['id'];hidden=set(event.get('hiddenPhotos',[]))
  available={p['id']:p for p in event['photos']+selected if p['id'] not in hidden}
  if event.get('deleted'):return
  locked=set()
  for row in con.execute('SELECT photos FROM event_series_choices WHERE event=?',(eid,)):locked.update(json.loads(row[0]))
  for row in con.execute("SELECT photos FROM series WHERE event=? AND state IN ('done','skipped')",(eid,)):locked.update(json.loads(row[0]))
  for c,a,m in con.execute('SELECT cover,alternate,members FROM photo_stacks WHERE event=?',(eid,)):
   locked.update(json.loads(m) if m else (c,a))
  grouped={};alternates=set()
  for p in selected:
   photo=p['id']
   if photo in locked or photo in grouped or photo not in available:continue
   for twin in copies.get(photo,()):
    if twin not in available or twin==photo or twin in locked or twin in alternates:continue
    prior=available[twin]
    if not family(p) or family(p)!=family(prior) or bool(p.get('pet'))!=bool(prior.get('pet')):continue
    stamp=capture_date(prior.get('date'))
    if not stamp or stamp!=p.get('date') or stamp.endswith('T00:00:00'):continue
    grouped.setdefault(twin,[twin]).append(photo);alternates.add(photo);break
  for cover,ids in grouped.items():
   stack=hashlib.sha256('|'.join(sorted(ids)).encode()).hexdigest()[:24]
   con.execute('INSERT OR IGNORE INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',
    (stack,eid,cover,ids[1],'rendition-'+stack,json.dumps(ids),0.,dt.datetime.now(dt.timezone.utc).isoformat(),cover))

 def store_original(self,path,kind,sha):
  # Keep the received bytes until the database commits. A restart can safely
  # replay a claimed row even after the rename has already happened.
  target=self.root/'originals'/f'{path.name}.{kind}'
  pending=path.with_suffix('.part')
  try:
   with path.open('rb') as src,pending.open('wb') as dst:
    shutil.copyfileobj(src,dst)
    dst.flush();os.fsync(dst.fileno())
   pending.replace(target)
   with target.open('rb') as stored:
    if hashlib.file_digest(stored,'sha256').hexdigest()!=sha:raise OSError()
  except OSError:
   for file in (pending,target):
    with suppress(OSError):file.unlink(missing_ok=True)
   raise

 def build_match_hashes(self,con):
  # The same assets may be moved, dismissed, restored or published at any
  # time. Index every non-deleted row (including held-removed and dismissed
  # items that undo can restore) so LSH never misses a returned photo.
  def hashes(sql):
   d=_BandHashDict();top=0
   for rowid,key,pending,value in con.execute(sql):
    if rowid>top:top=rowid
    if value:d.add_hex(key,value)
    elif pending:d.pending_rowids.add(rowid)
   d.max_rowid=top
   return d
  archive=hashes("SELECT rowid,id,0,json_extract(payload,'$.hash') FROM photo_fingerprints WHERE id NOT IN (SELECT id FROM removed_photos)")
  uploads=hashes("SELECT rowid,id,status IN ('queued','processing'),json_extract(payload,'$.fingerprint.hash') FROM upload_files WHERE status NOT IN ('deleted','duplicate','error')")
  return archive,uploads

 def prepare_matches(self,con):
  if self.match_hashes is None:
   try:self.match_hashes=self.build_match_hashes(con)
   except (sqlite3.Error,ValueError,TypeError,MemoryError):return None
  return self.match_hashes

 def match_candidates(self,fp,row,active,*,indexed=True):
  """Use the exact same hash cutoff as similarity(). Keep archive-first tie order."""
  def select(db,upload,hashes):
   if upload:
    query=" FROM upload_files WHERE id!=? AND status IN ('ready','document','similar','published')"
    args=(row['id'],)
   else:
    query=" FROM photo_fingerprints WHERE id NOT IN (SELECT id FROM removed_photos)"
    args=()
   fields='id,batch,status,payload' if upload else 'id,payload'
   if hashes is not None:
    # Sync any records inserted or finished after warmup, then shortlist in sub-linear
    # time via the 9-band pigeonhole LSH index without scanning all table IDs.
    known=hashes[upload];bits=int(fp['hash'],16)
    if isinstance(known,_BandHashDict):
     table='upload_files' if upload else 'photo_fingerprints'
     if upload and known.pending_rowids:
      pending=sorted(known.pending_rowids)
      for r_id,key,st,val in db.execute(
       "SELECT rowid,id,status,json_extract(payload,'$.fingerprint.hash') FROM upload_files WHERE rowid IN (SELECT value FROM json_each(?))",
       (json.dumps(pending),)):
       if val:
        if st not in ('deleted','duplicate','error'):known.add_hex(key,val)
        known.pending_rowids.discard(r_id)
       elif st not in ('queued','processing'):
        known.pending_rowids.discard(r_id)
     top=db.execute('SELECT coalesce(max(rowid),0) FROM '+table).fetchone()[0]
     if top>known.max_rowid:
      if upload:
       for r_id,key,st,val in db.execute(
        "SELECT rowid,id,status,json_extract(payload,'$.fingerprint.hash') FROM upload_files WHERE rowid>? AND status NOT IN ('deleted','duplicate','error')",
        (known.max_rowid,)):
        if val:known.add_hex(key,val)
        elif st in ('queued','processing'):known.pending_rowids.add(r_id)
      else:
       for r_id,key,val in db.execute(
        "SELECT rowid,id,json_extract(payload,'$.hash') FROM photo_fingerprints WHERE rowid>? AND id NOT IN (SELECT id FROM removed_photos)",
        (known.max_rowid,)):
        if val:known.add_hex(key,val)
      known.max_rowid=top
     ids=known.candidates(bits,MATCH_BITS)
     if upload and row['id'] in ids:ids.remove(row['id'])
    else:
     ids=[key for key, in db.execute('SELECT id'+query,args)
          if key not in known or (known[key]^bits).bit_count()<=MATCH_BITS]
    if not ids:return []
    query+=' AND id IN (SELECT value FROM json_each(?))'
    args+=(json.dumps(ids),)
   return db.execute('SELECT '+fields+query+' ORDER BY rowid',args)
  with closing(self.connect()) as con:
   with self.lock:
    con.execute('BEGIN')
    hashes=self.prepare_matches(con) if indexed else None
    try:rows=[select(con,i,hashes) for i in (0,1)]
    except (MemoryError,sqlite3.Error):
     self.match_hashes=hashes=None
     rows=[select(con,i,None) for i in (0,1)]
   # Iterate the full fallback without retaining the whole album's payloads.
   candidates=[]
   for upload,items in enumerate(rows):
    for r in items:
     if not upload and r['id'] not in active:continue
     data=json.loads(r['payload'])
     candidate=data.get('fingerprint') if upload else data
     if not candidate:continue
     score=similarity(fp,candidate)
     if score is None:continue
     if upload:
      candidate={**candidate,'id':r['id'],'src':data['thumb'],'batch':r['batch'],'date':data.get('date',''),
       'canCompare':r['status']=='published' or (r['status']=='ready' and r['batch']==row['batch'] and data.get('privacy')=='clear')}
     candidates.append((score,candidate))
  return candidates

 def release_unsaved(self):
  # Put a photo whose result could not be saved back into the queue. While the
  # database refuses writes this raises and no try is counted. After the last
  # try the photo fails with its received file kept, so its import can finish.
  now=time.monotonic()
  for ident,(tries,due) in list(self.unsaved.items()):
   if due is None or due>now:continue
   final=tries>=SAVE_TRIES
   waiting=" WHERE id=? AND status='processing'"
   with closing(self.connect()) as con,con:
    if final:
     reason={'reason':'Could not save the result of the checks. Check the free space on the album computer and send the photo again.','retryStorage':True}
     changed=con.execute("UPDATE upload_files SET status='error',payload=json_patch(payload,?)"+waiting,(json.dumps(reason),ident)).rowcount
    else:changed=con.execute("UPDATE upload_files SET status='queued'"+waiting,(ident,)).rowcount
   if changed and not final:self.unsaved[ident][1]=None
   else:del self.unsaved[ident]
   if changed and final and (self.root/'raw'/ident).is_file():self.unlink_deleted_files([ident])
 def process_one(self):
  if self.unsaved:self.release_unsaved()
  with closing(self.connect()) as con,con:
   row=con.execute("SELECT * FROM upload_files WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
   if not row:return False
   # Two threads can see the same waiting file. Only the one whose claim changes the row checks it; the other looks again.
   if con.execute("UPDATE upload_files SET status='processing' WHERE id=? AND status='queued'",(row['id'],)).rowcount!=1:return True
  try:
   # Wait only after claiming and releasing the database. A queued upload
   # prevents the background thread from taking another portion.
   if not self.model_slot.acquire(timeout=1):
    # Stay visibly queued and private. Never bypass a check to free the worker.
    with closing(self.connect()) as con,con:
     con.execute("UPDATE upload_files SET status='queued' WHERE id=? AND status='processing'",(row['id'],))
    return False
   try:done=self._inspect_claim(row)
   finally:self.model_slot.release()
  except Exception:
   tries=self.unsaved.get(row['id'],[0])[0]+1
   self.unsaved[row['id']]=[tries,time.monotonic()+SAVE_WAIT*2**(tries-1)]
   raise
  self.unsaved.pop(row['id'],None)
  return done
 def _inspect_claim(self,row):
  ident=row['id'];path=self.root/'raw'/ident;status='error';data={};kind=None;tone=None;pet_visual=None
  try:
   with closing(self.connect()) as con:
    removed=con.execute('SELECT id FROM removed_photos WHERE sha=? LIMIT 1',(row['sha'],)).fetchone()
    match=con.execute("SELECT id,batch,payload FROM upload_files WHERE sha=? AND id!=? AND status IN ('ready','document','similar','published','dismissed') ORDER BY rowid LIMIT 1",(row['sha'],ident)).fetchone()
    waiting=bool(match and match['batch']!=row['batch'] and con.execute("SELECT 1 FROM upload_batches WHERE id=? AND published=0 AND json_extract(payload,'$.import') IS NULL",(match['batch'],)).fetchone())
   if removed:
    data={'reason':REMOVED_REASON,'removedAs':removed['id']};status='removed'
   elif match:
    data={'reason':'Already waiting in an unfinished upload — open it under Continue an upload' if waiting else 'This file has already been uploaded','duplicateOf':match['id'],'duplicateBatch':match['batch'],**({'waitingBatch':match['batch']} if waiting else {})};status='duplicate'
   else:
    with warnings.catch_warnings():
     warnings.simplefilter('error',Image.DecompressionBombWarning)
     with Image.open(path) as original:
      if original.format not in ORIGINAL_FORMATS:raise ValueError('Only JPEG, PNG, HEIC and WebP are supported')
      if getattr(original,'n_frames',1)>1 and original.format not in ('HEIF','MPO'):raise ValueError('Animated images are not supported')
      if original.format=='MPO':original.seek(0)  # iPhone HDR JPEG: primary image + gain map
      kind=ORIGINAL_FORMATS[original.format]
      screen=capture_marker(original,row['name'])
      profile=original.info.get('icc_profile')
      data=metadata(original);data.update(trip_evidence.capture(original));im=ImageOps.exif_transpose(original).convert('RGB');im.load()
    # What the sender's library says about the photo fills gaps only: a time or a place inside the file wins.
    with closing(self.connect()) as con:hint=con.execute('SELECT taken,lat,lon FROM upload_hints WHERE file=?',(ident,)).fetchone()
    if hint and hint['taken'] and not data['date']:data.update(date=hint['taken'],dateFrom='sender')
    guessed_dates.apply_file_time(data,row['payload'])
    if hint and located(dict(hint)) and not located(data):data.update(lat=hint['lat'],lon=hint['lon'],placeFrom='sender')
    fp=fingerprint(im);data.update(width=im.width,height=im.height,fingerprint=fp)
    # Keep duplicate and removal matches compatible with previous albums.
    # Only the display copies use the colour conversion.
    im=screen_rgb(im,profile)
    # Fresh RGB images, no inherited EXIF/XMP/IPTC/profile/comment.
    for label,limit in [('full',2000),('preview',800),('thumb',400)]:
     resized=im.copy();resized.thumbnail((limit,limit),Image.Resampling.LANCZOS)
     clean=Image.new('RGB',resized.size);clean.paste(resized)
     clean.save(self.root/'images'/f'{ident}-{label}.jpg','JPEG',quality=84,optimize=True,exif=b'',icc_profile=None)
    data.update(src=f'/api/upload-media/{ident}/full',preview=f'/api/upload-media/{ident}/preview',thumb=f'/api/upload-media/{ident}/thumb')
    if 'covers' in self.processing_handlers:
     gray=clean.convert('L')
     pixels=ImageStat.Stat(gray)
     tone=(round(1-abs(pixels.mean[0]-128)/128,4),round(min(1.,pixels.stddev[0]/64),4),
           round(ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0],2))
    # From here to the last `status=`, video_frames.reasons has the same rules for a picture of a video: change both.
    module=self.processing_handlers.get('documents')
    full=self.root/'images'/f'{ident}-full.jpg'
    features={'marker':int(screen),'ocr':int(self.ocr_function is None and not screen)}
    if module:
     observed=module.observation(full)
     ratio=max(im.width,im.height)/min(im.width,im.height)
     features.update(ratio=ratio,bar=int(im.height>im.width and 2.13<=ratio<=2.20 and bottom_bar(full)))
    visual_scores=private=None
    if screen:doc=screenshot_hold()
    else:
     try:doc=self.ocr_function(full) if self.ocr_function else ocr(full,self.languages,features=features)
     except Exception:
      self.document_failed=True
      raise
     self.document_failed=False
    data['document']=doc
    active={p['id']:p for e in self._base_events() for p in e['photos']}
    candidates=self.match_candidates(fp,row,active)
    data['similar']=[{k:c[k] for k in ('id','src','eventId','date','batch') if k in c} for _,c in sorted(candidates,key=lambda x:x[0])[:3]]
    exact=next((c for _,c in candidates if c['pixels']==fp['pixels']),None)
    removed=self.removed_match(fp)
    if removed:
     status='removed';data={'reason':REMOVED_REASON,'removedAs':removed}
     for size in ('full','preview','thumb'):(self.root/'images'/f'{ident}-{size}.jpg').unlink(missing_ok=True)
    elif exact:
     with closing(self.connect()) as con:waiting=bool(exact.get('batch') and exact['batch']!=row['batch'] and con.execute("SELECT 1 FROM upload_batches WHERE id=? AND published=0 AND json_extract(payload,'$.import') IS NULL",(exact['batch'],)).fetchone())
     status='duplicate';data['duplicateOf']=exact['id'];data['reason']='Already waiting in an unfinished upload — open it under Continue an upload' if waiting else 'This image is already in the album or uploads'
     if waiting:data['waitingBatch']=exact['batch']
    elif doc['suspected']:status='document'
    elif candidates:status='similar'
    elif data.get('guess') and not data.get('date'):status='similar'
    else:status='ready'
    if self.screening and status in ('document','similar','ready'):
     private=self.processing_handlers.get('nudity')
     if private:private_observed=private.observation(full)
     try:verdict=self.screening.check(full)
     except Exception:verdict='unavailable'
     visual='clear'
     if isinstance(verdict,protocol.Admission):
      pet_visual,id_visual=getattr(verdict,'pet',None),verdict.id_card
      visual_scores,visual=verdict.scores,verdict[1]
      if private:verdict=private.admit(visual_scores)
      features.update({k:visual_scores[k] for k in ('paper','screen')})
      if id_visual is not None:features['id_card']=id_visual
     if isinstance(verdict,tuple):verdict,visual=verdict
     elif verdict in ('document','screenshot'):visual,verdict=verdict,'clear'
     self.privacy_ok=verdict in ('clear','hold')
     if visual in ('document','screenshot'):
      if visual=='screenshot' and not doc['suspected']:data['document']=screenshot_hold()
      elif not doc['suspected']:data['document']={'suspected':True,'reason':'Looks like a document or a photo of text'}
      status='document'
     data['privacy']=verdict if verdict in ('clear','hold') else 'unavailable'
     data['seriesHint']=bool(candidates);data['similar']=[]
     if status!='document':
      status='ready' if data['privacy']=='clear' and capture_date(data.get('date')) else 'similar'
      if status=='ready' and candidates:
       data['renditions']=self.matching_renditions(ident,candidates,active)
    if module and status in ('document','similar','ready'):
     # A stand-in or an older worker can supply a hard verdict without raw evidence.
     data['documentRule']=1
     complete=(not screen and (not self.screening or visual_scores is not None)
               and observed==module.observation(full))
     if complete and not (self.ocr_function and doc['suspected']):
      data['documentRule'],decision=module.admit(features)
      if decision in ('document','screenshot'):
       data['document']=screenshot_hold() if decision=='screenshot' else {'suspected':True,'reason':'Looks like a document or a photo of text'}
       status='document'
      elif decision=='clear' and status=='document' and data['documentRule']>1:
       data['document']={'suspected':False,'reason':''}
       if self.screening:status='ready' if data.get('privacy')=='clear' and capture_date(data.get('date')) else 'similar'
       else:status='similar' if candidates else 'ready'
  except (subprocess.SubprocessError,OSError) as e:
   status='error';data={'reason':'Could not read the photo or check it for documents. Please upload it again.'}
  except Exception as e:
   if not isinstance(e,ValueError):error_log.report(e)
   status='error';data={'reason':str(e)[:200] if isinstance(e,ValueError) else 'Could not process the file. Try exporting it as JPEG.'}
  retry=False
  if kind and status in ('ready','document','similar'):
   try:
    self.store_original(path,kind,row['sha'])
    data['original']=kind
    if module and complete:
     # Cache availability never grants admission or loses a saved original.
     with suppress(sqlite3.Error,OSError,ValueError):module.remember(ident,features,observed)
    if visual_scores is not None and private:
     with suppress(sqlite3.Error,OSError,ValueError):private.remember(ident,visual_scores,private_observed)
   except OSError:
    retry=True;status='error'
    data={'reason':'Could not store the original. Check storage and try again.','retryStorage':True}
  if status in ('duplicate','error'):
   # Nothing shows these files: a copy is never placed, and a second send makes the pictures again.
   for size in ('full','preview','thumb'):
    with suppress(OSError):(self.root/'images'/f'{ident}-{size}.jpg').unlink(missing_ok=True)
   for address in ('src','preview','thumb'):data.pop(address,None)
  if json.loads(row['payload']).get('petFound'):
   data['petFound']=True
   if status=='ready':status='similar'
  # Before replacing any waiting bytes, verify the newer staging file too.
  # A failed disk write can leave a readable but damaged image behind.
  verified=False
  if retry:
   try:
    with path.open('rb') as staged:verified=hashlib.file_digest(staged,'sha256').hexdigest()==row['sha']
   except OSError:verified=None  # The only received copy may be temporarily unreadable.
  # Serialize removal with receive() so it cannot requeue a vanishing file.
  # Hashing and all file operations stay outside the write transaction.
  with self.lock:
   prior=[]
   with closing(self.connect()) as con,con:
    con.execute('UPDATE upload_files SET status=?,payload=? WHERE id=?',(status,json.dumps(data),ident))
    # Keep visual evidence out of all upload payloads. It never changes admission or tags.
    if pet_visual and status in ('ready','similar') and data.get('privacy')=='clear' and not data.get('document',{}).get('suspected',True):
     con.execute('INSERT OR REPLACE INTO pet_visual VALUES(?,?,?)',(ident,*pet_visual))
    if tone and status not in ('removed','duplicate','error'):
     con.execute('INSERT OR REPLACE INTO cover_tone VALUES(?,?,?)',('upload-'+ident,*tone[:2]))
     con.execute('INSERT OR REPLACE INTO photo_quality VALUES(?,?)',('upload-'+ident,tone[2]))
    if not retry:con.execute('UPDATE upload_hints SET taken=NULL,lat=NULL,lon=NULL WHERE file=?',(ident,))
    # A capture marker is decisive without OCR. Do not retry it as an uncertain document.
    if (status=='document' and not screen and 'documents' in self.processing_handlers and
        data.get('privacy','unavailable' if self.screening else 'clear')=='clear'):
     try:from . import processing
     except ImportError:import processing
     processing.enqueue(con,'index-new','documents','document-held:'+ident,'1',['upload-'+ident])
    if data.get('privacy') in ('hold','unavailable') and 'nudity' in self.processing_handlers:
     try:from . import processing
     except ImportError:import processing
     processing.enqueue(con,'index-new','nudity','held:'+ident,'1',['upload-'+ident])
    if verified or data.get('original') or status=='removed':
     prior=[r[0] for r in con.execute("SELECT id FROM upload_files WHERE sha=? AND id!=? AND status='error' AND json_extract(payload,'$.retryStorage')=1",(row['sha'],ident))]
     if not retry:
      for old in prior:
       con.execute("UPDATE upload_files SET payload=json_remove(payload,'$.retryStorage') WHERE id=?",(old,))
       con.execute('UPDATE upload_hints SET taken=NULL,lat=NULL,lon=NULL WHERE file=?',(old,))
   if self.match_hashes is not None and status not in ('deleted','duplicate','error') and data.get('fingerprint',{}).get('hash'):
    try:
     target=self.match_hashes[1]
     if isinstance(target,_BandHashDict):target.add_hex(ident,data['fingerprint']['hash'])
     elif status in ('ready','document','similar','published'):target[ident]=int(data['fingerprint']['hash'],16)
    except MemoryError:self.match_hashes=None
   if verified is False:prior.append(ident)
   for old in prior:
    with suppress(OSError):(self.root/'raw'/old).unlink(missing_ok=True)
  return True
 @staticmethod
 def _await_people(con,ident,ids):
  # Commit a mixed batch and its private holds together. A restart
  # between publication and the receipt must not lose the holds.
  if ids:
   con.executemany("""UPDATE upload_files SET payload=json_set(payload,'$.awaitPeople',json('true')),
      status=CASE WHEN status='ready' THEN 'similar' ELSE status END
      WHERE batch=? AND id=? AND status IN ('ready','similar','document')""",
      [(ident,key) for key in ids])
 def publish(self,ident,payload,*,browser=False,awaiting=(),inferred=()):
  if not self.index_ready:raise ValueError('The existing album index is still being prepared')
  if not isinstance(payload,dict) or not isinstance(payload.get('photos'),list):raise ValueError('No photos selected')
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   if browser:
    batch=con.execute('SELECT published,payload FROM upload_batches WHERE id=?',(ident,)).fetchone()
    if not batch or not json.loads(batch[1]).get('privateDraft') or json.loads(batch[1]).get('discarded'):
     raise LookupError('Batch not found')
    if batch[0]:return {'ok':True,'alreadyPublished':True,**json.loads(batch[1]).get('publication',{})}
   events={e['id']:e for e in self.events(con)}
   result=self._publish(con,ident,payload,inferred=inferred,snapshot=events)
   self._await_people(con,ident,awaiting)
   return result
 def _publish(self,con,ident,payload,events=None,*,reviewed_private=None,recognized=None,old_print=None,inferred=(),snapshot=None):
  # All callers hold the upload lock and an IMMEDIATE transaction.
  b=con.execute('SELECT * FROM upload_batches WHERE id=?',(ident,)).fetchone()
  if not b or json.loads(b['payload']).get('discarded'):raise LookupError('Batch not found')
  round_no=0
  if b['published']:
   wanted=[i.get('id') for i in payload['photos'] if isinstance(i,dict)]
   open_ids={r['id'] for r in con.execute("SELECT id FROM upload_files WHERE batch=? AND status IN ('ready','document','similar')",(ident,))}
   if not wanted or not set(wanted)<=open_ids:return {'ok':True,'alreadyPublished':True,**json.loads(b['payload']).get('publication',{})}
   round_no=len(json.loads(b['payload']).get('publications',[]))+1
  if con.execute("SELECT 1 FROM upload_files WHERE batch=? AND status IN ('queued','processing')",(ident,)).fetchone():raise ValueError('Wait until all files have been checked')
  # A previous placement in this batch may already hold SQLite's exclusive
  # lock. A second connection would wait on the very transaction running here.
  spec=json.loads(b['payload']);photos=[];copies={};seen=set();on_trip=set()
  cur_events=events if events is not None else (snapshot if snapshot is not None else {e['id']:e for e in self.events(con)})
  shoot_day=photo_shoots.apply_publish(spec,payload,cur_events)
  for item in payload['photos']:
   if not isinstance(item,dict) or item.get('id') in seen:raise ValueError('Invalid photo list')
   r=con.execute('SELECT * FROM upload_files WHERE id=? AND batch=?',(item.get('id'),ident)).fetchone()
   if r and r['status']=='removed':raise ValueError(REMOVED_REASON)
   if not r or r['status'] not in ('ready','document','similar'):raise ValueError('This photo is unchecked or an exact duplicate')
   d=json.loads(r['payload']);seen.add(r['id'])
   # Only the authenticated, single-item admin route can set this internal argument.
   if (d.get('petFound') or ((self.screening or 'privacy' in d) and d.get('privacy')!='clear')) and reviewed_private!=r['id']:
    raise ValueError('This photo needs a private review by an administrator')
   # A copy checked before an admin deleted the same picture for good must not slip through.
   if con.execute('SELECT 1 FROM removed_photos WHERE sha=?',(r['sha'],)).fetchone() or (d.get('fingerprint') and self.removed_match(d['fingerprint'],con)):raise ValueError(REMOVED_REASON)
   if d['document']['suspected'] and item.get('notDocument') is not True:raise ValueError('Confirm that the selected photo is not a document')
   if d['similar'] and item.get('differentPhoto') is not True:raise ValueError('Review similar photos: duplicates should not be added')
   if item.get('onTrip') is True:on_trip.add('upload-'+r['id'])
   people=item.get('members',[])
   # A photo of the family's dog or cat may show no person: the sender says so with pet. A photo shoot also has details without people.
   if not isinstance(people,list) or (not people and not spec.get('separate') and item.get('pet') is not True and recognized!=r['id'] and old_print!=r['id']) or any(type(p) is not str or p not in MEMBERS for p in people):raise ValueError('Tag the people actually present in each photo')
   # Only the revalidated administrator print path can discard a camera
   # date for album display. Preserve the source metadata for undo.
   supplied=item.get('date') or d.get('date')
   if old_print==r['id'] and r['status']=='document' and item.get('date')=='':supplied=''
   if supplied and supplied==d.get('date','')[:10]:supplied=d['date']
   date=capture_date(supplied)
   partial=item.get('datePrecision') if 'import' in spec else None
   if shoot_day and not partial:date=photo_shoots.shoot_photo_date(shoot_day,d.get('date'))
   if old_print is not None and (old_print!=r['id'] or supplied or partial!='unknown'):
    raise ValueError('Refresh the undated photos before adding them.')
   if partial:
    date=item['date']
    if not ((partial=='unknown' and date=='') or (partial=='year' and re.fullmatch('[1-9][0-9]{3}',date))):raise ValueError('Invalid photo list')
   elif not date:raise ValueError('Enter the capture date for undated photos')
   p={k:d[k] for k in ('src','preview','thumb','width','height','lat','lon') if k in d}
   p.update(id='upload-'+r['id'],date=date,people=[MEMBERS[k] for k in sorted(set(people))],selections=[],country=spec['place'] or NO_LOCATION,place=spec['place'])
   if partial:p['datePrecision']=partial
   if d.get('seriesHint'):p['seriesHint']=True
   if d.get('renditions') and r['status']=='ready' and d.get('privacy')=='clear' and date==capture_date(d.get('date')):copies[p['id']]=d['renditions']
   if item.get('pet') is True:p['pet']=True
   photos.append(p)
  if not photos:raise ValueError('Select at least one reviewed photo')
  groups=payload.get('groups',[{**spec,'photoIds':[p['id'].removeprefix('upload-') for p in photos]}])
  result=self._into_events(con,spec,photos,groups,cur_events,
   keep=events is not None,on_trip=on_trip,inferred=inferred,copies=copies)
  for photo_id in seen:con.execute("UPDATE upload_files SET status='published' WHERE id=?",(photo_id,))
  if seen:
   try:from . import processing
   except ImportError:import processing
   processing.published(con,seen)
  info={'eventId':result[0]['id'],'year':result[0]['year'],'events':result,'photos':len(photos)}
  spec.setdefault('publication',info);spec['publications']=spec.get('publications',[])+[info]
  con.execute('UPDATE upload_batches SET published=1,payload=? WHERE id=?',(json.dumps(spec),ident))
  return {'ok':True,'eventId':result[0]['id'],'year':result[0]['year'],'events':result,'photos':len(photos)}
 def _into_events(self,con,spec,photos,groups,existing_events,*,keep=False,on_trip=(),inferred=(),copies={}):
  """Write photos or videos, as an event lists them, into the events `groups` names. The caller holds the upload lock
  and an IMMEDIATE transaction. `existing_events`: every event by its id. With `keep` it also learns what was placed."""
  if not isinstance(groups,list) or not groups:raise ValueError('Assign events to the selected photos')
  assigned=[];result=[];seen={p['id'].removeprefix('upload-') for p in photos};homes,away_km=self.trip_settings(con)
  dated=self.date_events(con)
  for n,group in enumerate(groups):
   if not isinstance(group,dict) or not isinstance(group.get('photoIds'),list):raise ValueError('Invalid groups')
   for k,limit in [('title',160),('place',160),('notes',20000),('target',160)]:
    if not isinstance(group.get(k,''),str) or len(group.get(k,''))>limit:raise ValueError('Check the event descriptions')
   target=group.get('target','');title=group.get('title','').strip();place=group.get('place','').strip()
   if target and (target not in existing_events or target in dated):raise ValueError('The original event has changed. Refresh the plan.')
   if not target and not title:raise ValueError('A new event needs a title')
   # A new week or trip group is known by an id of its own, so later photos of that week or trip find it.
   own=group.get('id','')
   allowed='(week|trip|folder)' if 'import' in spec else '(week|trip)'
   if own and (target or type(own) is not str or not re.fullmatch('uploaded-event-'+allowed+'-[a-z0-9-]{1,100}',own) or own in existing_events):raise ValueError('The original event has changed. Refresh the plan.')
   if any(type(i) is not str for i in group['photoIds']):raise ValueError('Invalid event photo list')
   assigned.extend(group['photoIds']);selected=[p for p in photos if p['id'].removeprefix('upload-') in group['photoIds']]
   if not selected:raise ValueError('Empty event')
   event_id=target or own or 'uploaded-event-'+uuid.uuid4().hex
   folder=event_id.startswith('uploaded-event-folder-')
   if any(bool(p.get('datePrecision'))!=folder for p in selected):raise ValueError('Invalid photo list')
   for p in selected:
    p['place']=place or existing_events.get(target,{}).get('place','');p['country']=self.country(p) or self.country_from_place(p['place']) or p['place'] or NO_LOCATION
   existing=con.execute('SELECT payload FROM upload_timeline WHERE id=?',(event_id,)).fetchone()
   e=json.loads(existing[0]) if existing else {'id':event_id,'title':title or existing_events.get(target,{}).get('title',''),'place':place,'notes':group.get('notes',''),'kind':group.get('kind','day') if group.get('kind') in ('day','trip') else 'day','photos':[],'hiddenPhotos':[]}
   if not existing and not target:
    # Browser-supplied names are protected even if they look generated.
    if group.get('separate'):e['separate']=True
    e['titleSource']='person' if group.get('separate') else ('auto' if 'import' in spec or keep else 'person')
    if e['titleSource']=='auto' and isinstance(group.get('titleUk'),str) and group['titleUk'].strip():
     e.update(titleUk=group['titleUk'].strip()[:160],placeSource=trip_places.GAZETTEER)
   # Only internal placement can supply camera evidence.
   for p in selected:
    if p['id'] in inferred:p['locationInferred']=True
   whole=existing_events.get(event_id,e)
   if whole.get('kind')=='trip':
    doubts=trip_doubts(whole['photos'],selected,homes,away_km)
    refused={k.removeprefix('upload-'):v for k,v in doubts.items() if k not in on_trip and k not in inferred}
    if refused:raise TripDoubt(refused)
    for p in selected:
     if p['id'] in doubts and p['id'] not in inferred:p['onTrip']=True
   if folder:
    e.update(datePrecision=selected[0]['datePrecision'],titleSource='person')
   else:self.stack_renditions(con,whole,selected,copies)
   e['photos']+=selected
   if whole.get('separate'):photo_shoots.sort_photos(con,e['photos'])
   else:e['photos'].sort(key=lambda p:p['date'])
   e['start']=e['photos'][0]['date'][:10];e['end']=e['photos'][-1]['date'][:10];e.setdefault('cover',(e['photos'] if whole.get('separate') else selected)[0]['id'])
   if e.get('titleSource')=='auto' and e.get('kind')=='trip' and not target and len(e['photos'])==1:
    e['shortTrip']=True
   elif len(e['photos'])>1:e.pop('shortTrip',None)
   table='upload_folders' if folder else 'upload_events'
   con.execute('INSERT OR REPLACE INTO '+table+' VALUES(?,?)',(event_id,json.dumps(e)))
   result.append({'id':event_id,'year':min(e['start'],existing_events.get(target,{}).get('start',e['start']))[:4] or 'unknown','photos':len(selected)})
   if keep:
    # Later selections in this same transaction must see prior placements.
    if event_id in existing_events:
     event=existing_events[event_id];event['photos'].extend(selected)
     event['start']=min(event['start'],e['start']);event['end']=max(event['end'],e['end'])
    else:existing_events[event_id]=e
  if len(assigned)!=len(seen) or set(assigned)!=seen:raise ValueError('Each selected photo must belong to exactly one event')
  return result
 def add_people(self,items):
  """Add family members to already published uploaded photos. Existing tags are never removed."""
  if not isinstance(items,list) or not items or len(items)>2000:raise ValueError('Invalid photo list')
  wanted={}
  for it in items:
   if not isinstance(it,dict) or not isinstance(it.get('id'),str) or not re.fullmatch('[a-f0-9]{32}',it['id']):raise ValueError('Invalid photo ID')
   m=it.get('members')
   if not isinstance(m,list) or not m or any(type(x) is not str or x not in MEMBERS for x in m):raise ValueError('Invalid tags')
   wanted['upload-'+it['id']]=set(MEMBERS[x] for x in m)
  changed=0;found=0
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   for ident,payload in con.execute('SELECT id,payload FROM upload_timeline').fetchall():
    e=json.loads(payload);dirty=False
    for p in e['photos']:
     add=wanted.get(p['id'])
     if add is None:continue
     found+=1;new=sorted(set(p.get('people',[]))|add)
     if new!=sorted(p.get('people',[])):p['people']=new;dirty=True;changed+=1
    if dirty:con.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(e),ident))
  return {'ok':True,'found':found,'changed':changed}
 def hidden_in(self,event_id):
  """Photos hidden in an event as the site sees it: the saved edit's list and the list on the upload row."""
  return set(next((e.get('hiddenPhotos',[]) for e in self.events() if e['id']==event_id),[]))
 def merge_event(self,source,into,on_trip=False):
  """Move photos of an uploaded event into another event on the same dates; the source row is removed.
  Merging into a trip follows the trip rule (see trip_doubts); `on_trip` confirms the photos for the trip."""
  if not isinstance(source,str) or not source.startswith('uploaded-event-') or not isinstance(into,str) or source==into:raise ValueError('Invalid events to merge')
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   existing={e['id']:e for e in self.events(con)}
   if {source,into}&self.date_events(con):raise ValueError('The original event has changed. Refresh the plan.')
   row=con.execute('SELECT payload FROM upload_events WHERE id=?',(source,)).fetchone()
   if not row:raise LookupError('Event not found')
   if into not in existing:raise LookupError('Event not found')
   src=json.loads(row[0]);dst_row=con.execute('SELECT payload FROM upload_events WHERE id=?',(into,)).fetchone();t=existing[into]
   hidden=set(existing.get(source,{}).get('hiddenPhotos',[]))&{p['id'] for p in src['photos']}
   dst=json.loads(dst_row[0]) if dst_row else {'id':into,'title':t['title'],'place':t.get('place',''),'notes':'','kind':t.get('kind','day'),'photos':[],'hiddenPhotos':[]}
   doubts=trip_doubts(t['photos'],src['photos'],*self.trip_settings(con)) if t.get('kind')=='trip' else {}
   if doubts and on_trip is not True:raise TripDoubt(doubts)
   for p in src['photos']:
    p['place']=dst.get('place') or t.get('place','');p['country']=self.country(p) or self.country_from_place(p['place']) or p.get('country') or NO_LOCATION
    if p['id'] in doubts:p['onTrip']=True
    else:p.pop('onTrip',None)
   dst['photos']+=src['photos'];dst['photos'].sort(key=lambda p:p['date']);dst['start']=dst['photos'][0]['date'][:10];dst['end']=dst['photos'][-1]['date'][:10];dst.setdefault('cover',dst['photos'][0]['id'])
   dst['hiddenPhotos']=list(dict.fromkeys(dst.get('hiddenPhotos',[])+sorted(hidden)))
   con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(into,edited_event(dst)));con.execute('DELETE FROM upload_events WHERE id=?',(source,))
   stacks_follow(con,source,into,[p['id'] for p in src['photos']])
  return {'ok':True,'id':into,'moved':len(src['photos'])}
 def move_photos(self,source,into,ids,title='',place='',kind='day',on_trip=False):
  """Move some uploaded photos of an event into another event; a new uploaded-event-week/trip row is created when given a title. An emptied source row is removed.
  The source may be an event of the original archive that uploads were added to: its uploaded photos can leave, the archive's own photos cannot.
  Moving into a trip follows the trip rule (see trip_doubts); `on_trip` confirms the photos for the trip."""
  ok=lambda s:isinstance(s,str) and s.startswith('uploaded-event-')
  if not isinstance(source,str) or not isinstance(into,str) or source==into or not isinstance(ids,list) or not ids or any(type(i) is not str for i in ids):raise ValueError('Invalid events to move')
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   existing={e['id']:e for e in self.events(con)}
   base_ids={e['id'] for e in self.load_base(con)}
   if {source,into}&self.date_events(con):raise ValueError('The original event has changed. Refresh the plan.')
   row=con.execute('SELECT payload FROM upload_events WHERE id=?',(source,)).fetchone()
   if not row:
    if source in existing:raise ValueError('Only uploaded photos can be moved; photos of the original archive stay in their event')
    raise LookupError('Event not found')
   src=json.loads(row[0]);want=set(ids);moving=[p for p in src['photos'] if p['id'] in want]
   if len(moving)!=len(want):
    if want-{p['id'] for p in moving}<={p['id'] for p in existing.get(source,{}).get('photos',[])}:raise ValueError('Only uploaded photos can be moved; photos of the original archive stay in their event')
    raise LookupError('Photo not found in the event')
   dst_row=con.execute('SELECT payload FROM upload_events WHERE id=?',(into,)).fetchone()
   if dst_row:
    dst=json.loads(dst_row[0])
    if re.fullmatch('uploaded-event-(week|trip)-[a-z0-9-]+',into) and isinstance(title,str) and title.strip():regroup_fields(dst,title,place,kind)
   else:
    if into in existing:t=existing[into];dst={'id':into,'title':t['title'],'place':t.get('place',''),'notes':'','kind':t.get('kind','day'),'photos':[],'hiddenPhotos':[]}
    elif ok(into) and isinstance(title,str) and title.strip():dst={'id':into,'title':title.strip()[:200],'place':(place or '')[:200],'notes':'','kind':kind if kind in ('day','trip') else 'day','photos':[],'hiddenPhotos':[]}
    else:raise LookupError('Event not found')
   # An event of the original archive keeps its own kind, whatever the row that holds its uploads says.
   whole=existing[into] if into in base_ids else {**dst,'photos':existing.get(into,dst)['photos']}
   if whole.get('kind')=='trip':
    doubts=trip_doubts(whole['photos'],moving,*self.trip_settings(con))
    if doubts and on_trip is not True:raise TripDoubt(doubts)
   else:doubts={}
   for p in moving:
    # A photo with coordinates keeps its own place when the event has none; one without coordinates only ever
    # had the place of its event, so it takes the new event's place, even an empty one.
    p['place']=dst.get('place') or (p.get('place','') if located(p) else '')
    p['country']=self.country(p) or self.country_from_place(p['place']) or (p.get('country') if located(p) else '') or NO_LOCATION
    if p['id'] in doubts:p['onTrip']=True
    else:p.pop('onTrip',None)
   src['manualGroup']=dst['manualGroup']=True
   hidden=(set(src.get('hiddenPhotos',[]))|set(existing.get(source,{}).get('hiddenPhotos',[])))&want
   src['photos']=[p for p in src['photos'] if p['id'] not in want];src['hiddenPhotos']=[h for h in src.get('hiddenPhotos',[]) if h not in want]
   dst['photos']+=moving;dst['photos'].sort(key=lambda p:p['date']);dst['hiddenPhotos']=list(dict.fromkeys(dst.get('hiddenPhotos',[])+sorted(hidden)))
   dst['start']=dst['photos'][0]['date'][:10];dst['end']=dst['photos'][-1]['date'][:10]
   if dst.get('cover') not in {p['id'] for p in dst['photos']}:dst['cover']=dst['photos'][0]['id']
   con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(into,edited_event(dst)))
   if src['photos']:
    src['start']=src['photos'][0]['date'][:10];src['end']=src['photos'][-1]['date'][:10]
    if src.get('cover') not in {p['id'] for p in src['photos']}:src['cover']=src['photos'][0]['id']
    con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(source,json.dumps(src)))
   else:con.execute('DELETE FROM upload_events WHERE id=?',(source,))
   stacks_follow(con,source,into,want)
  return {'ok':True,'id':into,'moved':len(moving),'sourceLeft':len(src['photos'])}
 def absorb_event(self,source,into,title='',place='',kind='day',*,revision=None):
  """Move a whole event (album or uploaded) into an uploaded-event-week/trip group. Album events are only marked deleted (reversible); the source is recorded in the target's 'absorbed' list."""
  if not isinstance(into,str) or not re.fullmatch('uploaded-event-(week|trip)-[a-z0-9-]{1,100}',into) or not isinstance(source,str):raise ValueError('Invalid events to move')
  if source==into:
   if not (isinstance(title,str) and title.strip()):raise ValueError('No changes')
   with self.lock,closing(self.connect()) as con,con:
    con.execute('BEGIN IMMEDIATE');row=con.execute('SELECT payload FROM upload_events WHERE id=?',(into,)).fetchone()
    if not row:raise LookupError('Event not found')
    dst=json.loads(row[0]);changed=regroup_fields(dst,title,place,kind)
    con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(into,edited_event(dst)))
   return {'ok':True,'id':into,'moved':0,'retitled':changed}
  store=getattr(self,'edits_store',None)
  existing={e['id']:e for e in self.events()}
  if source not in existing or existing[source].get('deleted'):raise LookupError('Event not found')
  src=existing[source];is_base=any(e['id']==source for e in self.load_base())
  if is_base and not store:raise ValueError('The edits store is unavailable')
  expected_rev=revision if revision is not None else (store.all().get(source,{}).get('revision',0) if is_base else None)
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   if {source,into}&self.date_events(con):raise ValueError('The original event has changed. Refresh the plan.')
   if is_base:
    erow=con.execute('SELECT payload,revision FROM edits WHERE id=?',(source,)).fetchone()
    old_edit=json.loads(erow[0]) if erow else {};cur_rev=erow[1] if erow else 0
    if cur_rev!=expected_rev or old_edit.get('deleted'):
     raise FileExistsError('Someone else changed this event. Copy your text, close the editor and open it again.')
   dst_row=con.execute('SELECT payload FROM upload_events WHERE id=?',(into,)).fetchone()
   if dst_row:
    dst=json.loads(dst_row[0])
    if isinstance(title,str) and title.strip():regroup_fields(dst,title,place,kind)
   elif isinstance(title,str) and title.strip():dst={'id':into,'title':title.strip()[:200],'place':(place or '')[:200],'notes':'','kind':kind if kind in ('day','trip') else 'day','photos':[],'hiddenPhotos':[]}
   else:raise LookupError('Event not found')
   srow=con.execute('SELECT payload FROM upload_events WHERE id=?',(source,)).fetchone()
   if srow:
    seen={p['id'] for p in src['photos']};src['photos']+=[p for p in json.loads(srow[0])['photos'] if p['id'] not in seen]
   have={p['id'] for p in dst['photos']};moving=[p for p in src['photos'] if p['id'] not in have]
   for p in moving:
    p['place']=dst.get('place') or p.get('place','');p['country']=self.country(p) or self.country_from_place(p['place']) or p.get('country') or NO_LOCATION
   dst['photos']+=moving;dst['photos'].sort(key=lambda p:p['date'])
   dst['hiddenPhotos']=list(dict.fromkeys(dst.get('hiddenPhotos',[])+list(src.get('hiddenPhotos',[]))))
   if (src.get('notes') or '').strip():dst['notes']=((dst.get('notes') or '')+'\n\n'+src['title']+'\n'+src['notes'].strip()).strip()
   dst['start']=dst['photos'][0]['date'][:10];dst['end']=dst['photos'][-1]['date'][:10]
   if dst.get('cover') not in {p['id'] for p in dst['photos']}:dst['cover']=src.get('cover') if src.get('cover') in {p['id'] for p in moving} else dst['photos'][0]['id']
   dst.setdefault('absorbed',[]).append({'id':source,'title':src['title'],'base':is_base,'photos':[p['id'] for p in moving]})
   con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(into,edited_event(dst)))
   con.execute('DELETE FROM upload_events WHERE id=?',(source,))
   stacks_follow(con,source,into,[p['id'] for p in src['photos']])
   if is_base:
    old_edit['deleted']=True
    con.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(source,json.dumps(old_edit,ensure_ascii=False),cur_rev+1,dt.datetime.now(dt.timezone.utc).isoformat()))
  return {'ok':True,'id':into,'moved':len(moving),'base':is_base}
 # --- merging two events by hand (album editor, administrators only) ---------------------------------------
 MERGE_TABLES=(('upload_events','id'),('upload_folders','id'),('edits','id'),('photo_stacks','event'))
 def _merge_rows(self,con,ids):
  """Every row the merge of these events may change, to put back on Undo."""
  rows={}
  for table,key in self.MERGE_TABLES:
   try:
    cols=[r[1] for r in con.execute(f'PRAGMA table_info({table})')]
    rows[table]=[cols,[list(r) for r in con.execute(f'SELECT * FROM {table} WHERE {key} IN ({",".join("?"*len(ids))})',ids)]] if cols else None
   except sqlite3.OperationalError:rows[table]=None
  return rows
 def nearby_events(self,ident,limit=8):
  """The events closest in date to `ident`, nearest first: the ones a trip that fell apart is most likely split into."""
  events=[e for e in self.events() if not e.get('deleted')]
  me=next((e for e in events if e['id']==ident),None)
  if me is None:raise LookupError('Event not found')
  day=lambda s:dt.date.fromisoformat(s[:10]).toordinal() if s and re.fullmatch(r'\d{4}-\d{2}-\d{2}',s[:10]) else None
  s0,e0=day(me['start']),day(me['end'])
  out=[]
  for e in events:
   if e['id']==ident or not e.get('photos'):continue
   s1,e1=day(e['start']),day(e['end'])
   if None in (s0,e0,s1,e1):continue
   gap=max(0,s1-e0,s0-e1)
   out.append((gap,abs(s1-s0),e))
  out.sort(key=lambda x:(x[0],x[1]))
  shown=lambda e:[p for p in e['photos'] if p['id'] not in e.get('hiddenPhotos',[])]
  return [{'id':e['id'],'title':e.get('title',''),'titleSource':e.get('titleSource',''),**({'titleUk':e['titleUk']} if e.get('titleUk') else {}),
           'start':e['start'],'end':e['end'],'kind':e.get('kind','day'),'photos':len(shown(e)),'videos':sum(not stills.is_still(p) for p in shown(e)),'days':gap}
          for gap,_,e in out[:limit]]
 def merge_events(self,keep,other):
  """Join `other` into `keep`: one event with keep's title, place and description, the photos of both and their
  notes. Album events are only marked removed; everything touched is kept for Undo (separate_events)."""
  if not isinstance(keep,str) or not isinstance(other,str) or keep==other:raise ValueError('Choose another event to merge with')
  existing={e['id']:e for e in self.events()}
  for x in (keep,other):
   if x not in existing or existing[x].get('deleted'):raise LookupError('Event not found. Refresh the album.')
  a,b=existing[keep],existing[other]
  kind='trip' if 'trip' in (a.get('kind'),b.get('kind')) else 'day'
  group=lambda i:re.fullmatch('uploaded-event-(week|trip)-[a-z0-9-]{1,100}',i)
  if group(keep):into,sources=keep,[other]
  elif group(other):into,sources=other,[keep]
  else:into,sources='uploaded-event-'+('trip' if kind=='trip' else 'week')+'-merged-'+uuid.uuid4().hex[:10],[keep,other]
  ids=sorted({keep,other,into})
  with self.lock,closing(self.connect()) as con:before=self._merge_rows(con,ids)
  try:
   for s in sources:
    self.absorb_event(s,into,a.get('title') or b.get('title') or 'Event',a.get('place','') or b.get('place',''),kind)
    with self.lock,closing(self.connect()) as con,con:con.execute('DELETE FROM upload_folders WHERE id=?',(s,))
   if into==other:self.absorb_event(into,into,a.get('title') or 'Event',a.get('place',''),kind)
  except BaseException:
   self._merge_restore(before,ids);raise
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   row=con.execute('SELECT payload FROM upload_events WHERE id=?',(into,)).fetchone()
   dst=json.loads(row[0])
   # One title, place and description, the kept event's: the other's description follows under its title.
   notes=[(a.get('notes') or '').strip()]+([b.get('title','')+'\n'+b['notes'].strip()] if (b.get('notes') or '').strip() else [])
   dst['notes']='\n\n'.join(n for n in notes if n)
   dst['title']=a.get('title') or dst.get('title');dst['place']=a.get('place') or dst.get('place','')
   dst['titleSource']='person' if a.get('titleSource')=='person' else dst.get('titleSource','auto')
   dst.pop('titleUk',None)
   if a.get('titleUk') and dst['titleSource']!='person':dst['titleUk']=a['titleUk']
   photo_shoots.merge_flag(con,dst,a)
   con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(into,edited_event(dst)))
   # A saved edit of the merged event would cover these at read time: it keeps only what is not about the text,
   # and a place picked by name for the kept event comes along.
   try:
    erows={r[0]:(json.loads(r[1]),r[2]) for r in con.execute('SELECT id,payload,revision FROM edits WHERE id IN (?,?)',(keep,into))}
   except sqlite3.OperationalError:erows={}
   if into in erows or (keep!=into and 'placeAt' in erows.get(keep,({},0))[0]):
    edit,rev=erows.get(into,({},0))
    for k in ('title','titleSource','titleUk','titleRecipe','place','notes','separate'):edit.pop(k,None)
    if keep!=into and 'placeAt' in erows.get(keep,({},0))[0]:edit['placeAt']=erows[keep][0]['placeAt']
    con.execute('INSERT OR REPLACE INTO edits VALUES(?,?,?,?)',(into,json.dumps(edit,ensure_ascii=False),rev+1,dt.datetime.now(dt.timezone.utc).isoformat()))
   after=self._merge_state(con,into)
   con.execute('CREATE TABLE IF NOT EXISTS event_merge_undo(event TEXT PRIMARY KEY,payload TEXT NOT NULL,at TEXT NOT NULL)')
   con.execute('INSERT OR REPLACE INTO event_merge_undo VALUES(?,?,?)',(into,json.dumps({'ids':ids,'rows':before,'after':after}),dt.datetime.now(dt.timezone.utc).isoformat()))
  return {'ok':True,'id':into,'start':dst['start'],'end':dst['end'],'photos':len(dst['photos'])}
 def _merge_state(self,con,ident):
  """A fingerprint of the merged event: its row and its saved edit. Any later change blocks an automatic Undo."""
  row=con.execute('SELECT payload FROM upload_events WHERE id=?',(ident,)).fetchone()
  try:edit=con.execute('SELECT payload,revision FROM edits WHERE id=?',(ident,)).fetchone()
  except sqlite3.OperationalError:edit=None
  return hashlib.sha256(json.dumps([row and row[0],edit and list(edit)]).encode()).hexdigest() if row else ''
 def can_separate(self,ident):
  with closing(self.connect()) as con:
   try:return con.execute('SELECT 1 FROM event_merge_undo WHERE event=?',(ident,)).fetchone() is not None
   except sqlite3.OperationalError:return False
 def _merge_restore(self,rows,ids):
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   for table,key in self.MERGE_TABLES:
    saved=rows.get(table)
    if not saved:continue
    cols,values=saved
    con.execute(f'DELETE FROM {table} WHERE {key} IN ({",".join("?"*len(ids))})',ids)
    for v in values:con.execute(f'INSERT OR REPLACE INTO {table}({",".join(cols)}) VALUES({",".join("?"*len(cols))})',v)
 def separate_events(self,ident):
  """Undo the latest merge into `ident`, as long as the merged event was not changed since."""
  with closing(self.connect()) as con:
   try:row=con.execute('SELECT payload FROM event_merge_undo WHERE event=?',(ident,)).fetchone()
   except sqlite3.OperationalError:row=None
   now=self._merge_state(con,ident)
  if not row:raise LookupError('Nothing to separate: this event was not merged here.')
  undo=json.loads(row[0])
  if not now or now!=undo['after']:
   raise FileExistsError('The merged event has changed since, so it cannot be separated automatically.')
  self._merge_restore(undo['rows'],undo['ids'])
  with self.lock,closing(self.connect()) as con,con:con.execute('DELETE FROM event_merge_undo WHERE event=?',(ident,))
  back=(undo['rows'].get('upload_events') or [[],[]])[1]+(undo['rows'].get('upload_folders') or [[],[]])[1]
  return {'ok':True,'ids':sorted({r[0] for r in back}|{i for i in undo['ids'] if i!=ident})}
 def trip_review(self):
  """Photos that sit in a trip but do not look taken on it. 'home': taken at home (`showsTraveller` tells the
  departure or return day apart). 'nobody': no coordinates and nobody in it who travelled. Hidden photos and photos
  confirmed for the trip are left out. Read-only: IDs, dates and member ids; nothing about what a photo shows and
  nothing about where home is."""
  homes,away_km=self.trip_settings();trips=[]
  if not homes:return {'ruleOn':False,'trips':[]}
  with closing(self.connect()) as con:uploaded={r[0] for r in con.execute('SELECT id FROM upload_events')}
  for e in self.events():
   if e.get('deleted') or e.get('kind')!='trip' or not any(whereabouts(p,homes,away_km)=='away' for p in e['photos']):continue
   who,evidence=travellers(e['photos'],homes,away_km);hidden=set(e.get('hiddenPhotos',[]));found=[]
   for p in e['photos']:
    if p['id'] in hidden or p.get('onTrip'):continue
    people=set(family(p));at=whereabouts(p,homes,away_km)
    if at=='home':why='home'
    elif not located(p) and not p.get('locationInferred') and evidence>=TRIP_EVIDENCE and people and not people&who:why='nobody'
    else:continue
    found.append({'id':p['id'],'date':p['date'],'why':why,'people':sorted(people),'showsTraveller':bool(people&who),
     'movable':p['id'].startswith('upload-') and e['id'] in uploaded})
   if found:trips.append({'id':e['id'],'title':e.get('title',''),'start':e['start'],'end':e['end'],'travellers':sorted(who),'photos':found})
  return {'ruleOn':True,'trips':trips}
 def row_hidden(self,event_id,con=None):
  """hiddenPhotos stored on an uploaded-event row (used when no shared edit overrides it)."""
  with closing(self.connect()) if con is None else nullcontext(con) as db:
   row=db.execute('SELECT payload FROM upload_timeline WHERE id=?',(event_id,)).fetchone()
  return json.loads(row[0]).get('hiddenPhotos',[]) if row else []
 def forget_hidden(self,photo_id):
  """Admin restore: drop a photo from hiddenPhotos stored on uploaded-event rows."""
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   for ident,payload in con.execute('SELECT id,payload FROM upload_timeline').fetchall():
    e=json.loads(payload)
    if photo_id in e.get('hiddenPhotos',[]):e['hiddenPhotos']=[h for h in e['hiddenPhotos'] if h!=photo_id];con.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(e),ident))
 def remove_photos_db(self,con,photo_ids):
  """Update upload_timeline, removed_photos and upload_files for permanent deletion inside `con`'s transaction."""
  wanted=set(photo_ids)
  touched=[];unlink_ids=[];hash_drops=[]
  if not wanted:return touched,unlink_ids,hash_drops
  for ident,payload in con.execute('SELECT id,payload FROM upload_timeline').fetchall():
   e=json.loads(payload)
   has_photo=any(p['id'] in wanted for p in e['photos'])
   has_hidden=any(h in wanted for h in e.get('hiddenPhotos',[]))
   if not has_photo and not has_hidden:continue
   if has_photo:touched.append(ident)
   e['photos']=[p for p in e['photos'] if p['id'] not in wanted];e['hiddenPhotos']=[h for h in e.get('hiddenPhotos',[]) if h not in wanted]
   if not e['photos']:con.execute('DELETE FROM upload_timeline WHERE id=?',(ident,));continue
   if has_photo:
    e['start']=e['photos'][0]['date'][:10];e['end']=e['photos'][-1]['date'][:10]
    if e.get('cover') not in {p['id'] for p in e['photos']}:e['cover']=e['photos'][0]['id']
   con.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(e),ident))
  for photo_id in photo_ids:
   ident=photo_id.removeprefix('upload-') if photo_id.startswith('upload-') else None
   if ident and re.fullmatch('[a-f0-9]{32}',ident):
    row=con.execute('SELECT sha,payload FROM upload_files WHERE id=?',(ident,)).fetchone()
    fp=json.loads(row[1]).get('fingerprint') if row else None
    self.remember_removed(con,photo_id,row[0] if row else self.videos.forget(con,ident),fp)
    # The fingerprint stays on the row so the record keeps matching even if removed_photos is ever rebuilt.
    con.execute("UPDATE upload_files SET status='deleted',payload=? WHERE id=?",(json.dumps({'reason':'Deleted for good by an administrator','fingerprint':fp}),ident))
    unlink_ids.append(ident);hash_drops.append((1,ident))
   else:
    row=con.execute('SELECT payload FROM photo_fingerprints WHERE id=?',(photo_id,)).fetchone()
    self.remember_removed(con,photo_id,None,json.loads(row[0]) if row else None)
    hash_drops.append((0,photo_id))
  return touched,unlink_ids,hash_drops
 def remove_photo(self,photo_id):
  """Admin "delete for good": take the photo out of every uploaded-event row. For an uploaded photo also
  delete its three JPEG files and mark its upload record deleted. Album (static) files are never touched here."""
  with self.lock:
   with closing(self.connect()) as con,con:
    con.execute('BEGIN IMMEDIATE')
    touched,unlink_ids,hash_drops=self.remove_photos_db(con,[photo_id])
   if self.match_hashes is not None:
    for slot,key in hash_drops:self.match_hashes[slot].pop(key,None)
  if unlink_ids:self.unlink_deleted_files(unlink_ids)
  return touched
 @staticmethod
 def remember_removed(con,photo_id,sha,fp):
  """Permanent record of a photo deleted for good: its file hash and pixel fingerprint (no image data)."""
  fp={k:fp[k] for k in ('hash','rgb','ratio','pixels') if k in fp} if fp else None
  con.execute('INSERT OR REPLACE INTO removed_photos VALUES(?,?,?,?)',(photo_id,sha,json.dumps(fp) if fp else None,dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')))
 def removed_match(self,fp,con=None):
  """ID of a removed photo with the same pixels, or one that looks the same (re-saved or re-exported copy)."""
  in_tx=con is not None and con.in_transaction
  with closing(self.connect()) if con is None else nullcontext(con) as db:
   rev=None
   if not in_tx:
    with suppress(sqlite3.OperationalError):
     r=db.execute("SELECT value FROM settings WHERE key='revision.removed'").fetchone()
     if r:rev=r[0]
   stamp=('rev',rev) if rev is not None else ('cnt',db.execute('SELECT count(*),coalesce(max(rowid),0) FROM removed_photos').fetchone())
   cached=self._removed_cache
   if not in_tx and cached is not None and cached[0]==stamp:
    by_pixels,hashes,entries=cached[1],cached[2],cached[3]
   else:
    rows=db.execute('SELECT id,fingerprint FROM removed_photos WHERE fingerprint IS NOT NULL').fetchall()
    by_pixels={};hashes=_BandHashDict();entries={}
    for idx,r in enumerate(rows):
     ident=r['id']
     other=json.loads(r['fingerprint'])
     px=other.get('pixels')
     if px is not None:by_pixels.setdefault(px,ident)
     if 'rgb' in other and 'hash' in other and 'ratio' in other:
      hashes.add_hex(ident,other['hash'])
      entries[ident]=(idx,ident,other)
    if not in_tx:
     self._removed_cache=(stamp,by_pixels,hashes,entries)
  px=fp.get('pixels')
  if px is not None and px in by_pixels:return by_pixels[px]
  if 'hash' not in fp or 'rgb' not in fp or 'ratio' not in fp:return None
  hits=hashes.candidates(int(fp['hash'],16),MATCH_BITS)
  if not hits:return None
  for _,ident,other in sorted((entries[k] for k in hits),key=lambda item:item[0]):
   score=similarity(fp,other)
   if score is not None and score<REMOVED_SIMILARITY:return ident
  return None
 def load_world(self):
  """The map of countries from the site folder; read again when a deploy replaces the file.
  Builds everything first and publishes the stamp last, so a thread that sees the new stamp also sees its shapes."""
  path=self.webroot/'world.json';stamp=path.stat().st_mtime_ns if path.exists() else 0
  if getattr(self,'world_stamp',None)==stamp:return self.world
  with self._world_lock:
   if getattr(self,'world_stamp',None)==stamp:return self.world
   world=json.loads(path.read_text(encoding='utf-8')).get('features',[]) if stamp else []
   shapes=[]
   for feature in world:
    name=feature['properties']['name']
    g=feature['geometry'];parts=[g['coordinates']] if g['type']=='Polygon' else g['coordinates']
    for rings in parts:
     if not rings or not rings[0]:continue
     outer=rings[0]
     ox=[pt[0] for pt in outer];oy=[pt[1] for pt in outer]
     holes=[]
     for h in rings[1:]:
      if not h:continue
      hx=[pt[0] for pt in h];hy=[pt[1] for pt in h]
      holes.append(((min(hx),min(hy),max(hx),max(hy)),h))
     shapes.append((name,(min(ox),min(oy),max(ox),max(oy)),outer,holes))
   self.world_shapes=shapes;self.world_names={f['properties']['name'] for f in world};self.world=world
   self.world_stamp=stamp
  return world
 def country(self,photo):
  if 'lat' not in photo:return ''
  self.load_world()
  x,y=photo['lon'],photo['lat']
  for name,(x0,y0,x1,y1),outer,holes in self.world_shapes:
   if not (x0<=x<=x1 and y0<=y<=y1):continue
   if point_inside(x,y,outer) and not any(hx0<=x<=hx1 and hy0<=y<=hy1 and point_inside(x,y,h) for (hx0,hy0,hx1,hy1),h in holes):return name
  # The outlines are coarse and cut off points on the coast (much of a seaside city): take the nearest outline within COAST_KM.
  best=(COAST_KM,'');kx=111.32*math.cos(math.radians(y));reach=COAST_KM/111.32+.01
  for name,(x0,y0,x1,y1),ring,_ in self.world_shapes:
   if y0-reach>y or y1+reach<y:continue
   if not (x0<=x<=x1) and abs(x0-x)>5 and abs(x1-x)>5:continue
   for i in range(len(ring)-1):
    (ax,ay),(bx,by)=ring[i][:2],ring[i+1][:2]
    if min(ay,by)-reach>y or max(ay,by)+reach<y or abs(min(ax,bx)-x)>5 and abs(max(ax,bx)-x)>5 and not min(ax,bx)<x<max(ax,bx):continue
    px,py=(ax-x)*kx,(ay-y)*111.32;qx,qy=(bx-x)*kx,(by-y)*111.32;dx,dy=qx-px,qy-py
    s=max(0,min(1,-(px*dx+py*dy)/(dx*dx+dy*dy))) if dx or dy else 0
    d=math.hypot(px+s*dx,py+s*dy)
    if d<best[0]:best=(d,name)
  return best[1]
 def country_names(self):
  self.load_world();return self.world_names
 def country_from_place(self,place,names=None):
  last=(place or '').rsplit(',',1)[-1].strip()
  return last if last in (self.country_names() if names is None else names) else ''
 @staticmethod
 def near_events(p,events):
  """Events that already hold photos of this photo's day within 35 km of it, and the event with the closest located photo."""
  if 'lat' not in p or 'lon' not in p:return [],None
  plat,plon=p['lat'],p['lon']
  day=p['date'][:10];candidates=[];nearest=None;best_km=float('inf')
  for e in events:
   if e.get('datePrecision'):continue
   same_day=e['start']<=day<=e['end']
   limit_km=max(35.0,best_km) if same_day else best_km
   closest=None;cur_limit=limit_km
   for q in e['photos']:
    if 'lat' not in q or 'lon' not in q:continue
    if cur_limit!=float('inf') and not _within_bbox(plat,plon,q['lat'],q['lon'],cur_limit):continue
    d=distance(p,q)
    if d is not None and (closest is None or d<closest):
     closest=d
     if d<cur_limit:cur_limit=max(35.0,d) if same_day else d
   if closest is not None and (nearest is None or closest<nearest[0]):
    nearest=(closest,e);best_km=closest
   if same_day and closest is not None and closest<35:candidates.append(e)
  return candidates,nearest
 # --- uploads held back at upload time: the administrator's inbox ---------------------------------------------
 def held(self,album):
  """Uploads that were held back when they were checked and that nobody has decided since, sorted by what the album
  already holds. `album`: {photo id: (event, photo, hidden)} for the photos of events that are in the album.
  'copy': the same picture is in the album, shown or hidden. 'frame': another frame of a moment the album shows, taken
  within a minute of that photo. 'unsure': everything else. Only the look-alikes found when the file was checked are
  compared, so this is quick. Returns [{'id','batch','status','date','group','twin','score'}], oldest first."""
  if self.screening:
   with closing(self.connect()) as con:
    rows=con.execute("""SELECT id,batch,status,json_extract(payload,'$.date'),json_extract(payload,'$.privacy'),json_extract(payload,'$.petFound'),
     CASE WHEN json_type(payload,'$.awaitPeople')='true' THEN (SELECT json_extract(b.payload,'$.import.minimumMembers') FROM upload_batches b WHERE b.id=batch) END,
     json_extract(payload,'$.guess')
     FROM upload_files WHERE status IN ('similar','document') ORDER BY rowid""")
    return [dict(id=i,batch=b,status=status,date=date or '',group='unsure',twin='',score=None,
                 private=verdict!='clear',unavailable=verdict not in ('hold','clear'),petFound=bool(pet),needPeople=need or 0,
                 **({'guess':guess} if guess and not date else {})) for i,b,status,date,verdict,pet,need,guess in rows]
  def moment(value):
   try:return dt.datetime.fromisoformat(str(value)[:19])
   except ValueError:return None
  out=[];prints={}
  with closing(self.connect()) as con:
   def print_of(key):
    if key not in prints:
     r=con.execute("SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=? AND status='published'",(key[7:],)).fetchone() if key.startswith('upload-') else con.execute('SELECT payload FROM photo_fingerprints WHERE id=?',(key,)).fetchone()
     prints[key]=json.loads(r[0]) if r and r[0] else None
    return prints[key]
   rows=con.execute("SELECT id,batch,status,json_extract(payload,'$.fingerprint'),json_extract(payload,'$.similar'),json_extract(payload,'$.date'),json_extract(payload,'$.petFound'),json_extract(payload,'$.awaitPeople'),json_extract(payload,'$.guess') FROM upload_files WHERE status IN ('similar','document') ORDER BY rowid").fetchall()
   for ident,batch,status,fp,similar,date,pet,awaiting,guess in rows:
    if pet or awaiting or (guess and not date):
     out.append(dict(id=ident,batch=batch,status=status,date=date or '',group='unsure',twin='',score=None,petFound=bool(pet),**({'guess':guess} if guess and not date else {})))
     continue
    fp=json.loads(fp) if fp else None;taken=moment(date);near=[]
    for c in json.loads(similar) if fp and similar else []:
     key='upload-'+c['id'] if 'batch' in c else c['id']
     if key not in album or not print_of(key):continue
     score=similarity(fp,prints[key])
     if score is None:continue
     other=moment(album[key][1].get('date'));near.append((score,abs((taken-other).total_seconds()) if taken and other else None,key,album[key][2]))
    near.sort(key=lambda n:n[0])
    copy=next((n for n in near if n[0]<COPY_SCORE),None)
    frame=next((n for n in near if not n[3] and n[1] is not None and n[1]<=FRAME_SECONDS),None)
    twin=copy or frame or next((n for n in near if not n[3]),None)
    out.append({'id':ident,'batch':batch,'status':status,'date':date or '','group':'copy' if copy else 'frame' if frame else 'unsure','twin':twin[2] if twin else '','score':round(twin[0],2) if twin else None})
  return out
 def held_dismiss(self,ids,batch,strict=False):
  """Set held uploads aside: not wanted in the album. Their files stay, and held_return(batch) puts them back on the list."""
  mark=json.dumps({'batch':batch});done=0
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   for ident in ids:
    done+=con.execute("UPDATE upload_files SET payload=json_set(payload,'$.held',json_set(json(?),'$.as',status)),status='dismissed' WHERE id=? AND status IN ('similar','document')",(mark,ident)).rowcount
   if strict and done!=len(ids):raise LookupError('These photos are no longer waiting. Refresh the page.')
  return done
 def held_add_behind(self,pairs,batch,active):
  """Add held frames to the album behind the photo they repeat. Each frame goes into that photo's event with its people
  and place, and into a stack that shows that photo: the album looks the same and the frame is one tap away.
  `pairs`: [(held upload id, album photo id)]. `active`: ids of the stacks that stand now; a frame whose photo sits in a
  stack that an administrator ended is left on the list. A frame of a picture that was deleted for good is never added:
  it is marked as such and leaves the list. held_return(batch) undoes the step."""
  home={}
  for e in self.events():
   if e.get('deleted'):continue
   for p in e['photos']:home.setdefault(p['id'],(e,p))
  stamp=dt.datetime.now(dt.timezone.utc).isoformat();added=0;skipped=0;refused=0;rows={};stacks={};fresh={};grown={}
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   gone=[json.loads(r[0]) for r in con.execute('SELECT fingerprint FROM removed_photos WHERE fingerprint IS NOT NULL')]
   def deleted_for_good(sha,fp):
    if con.execute('SELECT 1 FROM removed_photos WHERE sha=?',(sha,)).fetchone():return True
    for other in gone if fp else []:
     score=similarity(fp,other) if 'rgb' in other else None
     if other.get('pixels')==fp['pixels'] or (score is not None and score<REMOVED_SIMILARITY):return True
    return False
   try:con.execute('SELECT 1 FROM photo_stacks LIMIT 1');stacking=True
   except sqlite3.OperationalError:stacking=False  # a database the album service has not opened yet has no stacks table
   published_ids=[]
   for ident,twin in pairs:
    r=con.execute("SELECT sha,status,payload FROM upload_files WHERE id=? AND status IN ('similar','document')",(ident,)).fetchone()
    if not r or twin not in home:skipped+=1;continue
    if self.screening or json.loads(r['payload']).get('petFound') or json.loads(r['payload']).get('awaitPeople'):raise ValueError('Review this upload individually')
    d=json.loads(r['payload']);e,t=home[twin];date=capture_date(d.get('date'))
    if not date:skipped+=1;continue
    if deleted_for_good(r['sha'],d.get('fingerprint')):
     con.execute("UPDATE upload_files SET payload=json_set(payload,'$.reason',?,'$.held',json_set(json(?),'$.as',status)),status='removed' WHERE id=?",(REMOVED_REASON,json.dumps({'batch':batch}),ident));refused+=1;continue
    photo='upload-'+ident;stack=None
    if stacking:
     if e['id'] not in stacks:stacks[e['id']]=[[i,json.loads(m) if m else [c,a]] for i,c,a,m in con.execute('SELECT id,cover,alternate,members FROM photo_stacks WHERE event=?',(e['id'],)).fetchall()]
     stack=next((s for s in stacks[e['id']] if twin in s[1]),None)
     if stack and stack[0] not in active and stack[0] not in fresh:skipped+=1;continue
     if not stack:
      stack=[hashlib.sha256(('held|'+twin).encode()).hexdigest()[:24],[twin]];stacks[e['id']].append(stack);fresh[stack[0]]=(e['id'],twin,stack[1])
     elif stack[0] not in fresh:grown[stack[0]]=stack[1]
     stack[1].append(photo)
    p={k:d[k] for k in ('src','preview','thumb','width','height','lat','lon') if k in d}
    # An import app named the people in the frame; otherwise the frame shows whom the photo it repeats shows.
    named=[MEMBERS[m] for m in d['members'] if m in MEMBERS] if isinstance(d.get('members'),list) else list(t.get('people',[]))
    p.update(id=photo,date=date,people=named,selections=[],country=t.get('country') or NO_LOCATION,place=t.get('place',''))
    if d.get('pet') is True:p['pet']=True
    if t.get('onTrip'):p['onTrip']=True
    if e['id'] not in rows:
     existing=con.execute('SELECT payload FROM upload_events WHERE id=?',(e['id'],)).fetchone()
     rows[e['id']]=json.loads(existing[0]) if existing else {'id':e['id'],'title':e.get('title',''),'place':e.get('place',''),'notes':'','kind':e.get('kind') if e.get('kind') in ('day','trip') else 'day','photos':[],'hiddenPhotos':[]}
    rows[e['id']]['photos'].append(p);added+=1;published_ids.append(ident)
    con.execute("UPDATE upload_files SET payload=json_set(payload,'$.held',json(?)),status='published' WHERE id=?",(json.dumps({'as':r['status'],'batch':batch,'behind':twin}),ident))
   for ident,e in rows.items():
    e['photos'].sort(key=lambda p:p['date']);e['start']=e['photos'][0]['date'][:10];e['end']=e['photos'][-1]['date'][:10];e.setdefault('cover',e['photos'][0]['id'])
    con.execute('INSERT OR REPLACE INTO upload_events VALUES(?,?)',(ident,edited_event(e)))
   if published_ids:
    try:from . import processing
    except ImportError:import processing
    processing.published(con,published_ids)
   for ident,(event,twin,members) in fresh.items():
    con.execute('INSERT OR REPLACE INTO photo_stacks(id,event,cover,alternate,batch,members,score,at,picked) VALUES(?,?,?,?,?,?,?,?,?)',(ident,event,twin,members[1],batch,json.dumps(members),0.0,stamp,twin))
   for ident,members in grown.items():con.execute('UPDATE photo_stacks SET members=? WHERE id=?',(json.dumps(members),ident))
  return {'added':added,'events':len(rows),'stacks':len(fresh)+len(grown),'skipped':skipped,'refused':refused}
 def held_return(self,batch,keep=frozenset()):
  """Undo one step on the held list. Uploads set aside in it are held again. Frames it added behind a photo leave the
  album and their stacks and are held again, except those in `keep` (photos an administrator has hidden since)."""
  with self.lock:
   with closing(self.connect()) as con,con:
    con.execute('BEGIN IMMEDIATE')
    result,hashes=self.held_return_in(con,batch,keep)
   self.rehash(hashes)
  return result
 def held_return_in(self,con,batch,keep=frozenset()):
  """The same inside a transaction of the caller, who holds the lock and passes the second value to `rehash` after it."""
  try:from . import private_answers,video_review
  except ImportError:import private_answers,video_review
  restored_hashes=[]
  films,placed=video_review.give_back(con,batch,keep)
  reopened=[r[0] for r in con.execute(
   "SELECT DISTINCT batch FROM upload_files WHERE status IN ('dismissed','removed') AND json_extract(payload,'$.held.batch')=? AND coalesce(json_extract(payload,'$.held.discardedBatch'),0)=1",
   (batch,))]
  for b_id in reopened:
   con.execute("UPDATE upload_batches SET payload=json_remove(payload,'$.discarded') WHERE id=?",(b_id,))
  restored_hashes.extend(con.execute("SELECT id,json_extract(payload,'$.fingerprint.hash') FROM upload_files WHERE status IN ('dismissed','removed') AND json_extract(payload,'$.held.batch')=?",(batch,)).fetchall())
  back=con.execute("UPDATE upload_files SET status=json_extract(payload,'$.held.as'),payload=json_remove(payload,'$.held','$.reason') WHERE status IN ('dismissed','removed') AND json_extract(payload,'$.held.batch')=?",(batch,)).rowcount
  ids={'upload-'+r[0] for r in con.execute("SELECT id FROM upload_files WHERE status='published' AND json_extract(payload,'$.held.batch')=?",(batch,))}-set(keep)|placed
  if ids:
   private_answers.withdraw(con,ids,'held')
   if con.execute("SELECT 1 FROM sqlite_master WHERE name='processing_job'").fetchone():
    try:from . import processing
    except ImportError:import processing
    processing.invalidate(con,ids)
   for ident,payload in con.execute('SELECT id,payload FROM upload_timeline').fetchall():
    e=json.loads(payload)
    if not any(p['id'] in ids for p in e['photos']):continue
    e['photos']=[p for p in e['photos'] if p['id'] not in ids];e['hiddenPhotos']=[h for h in e.get('hiddenPhotos',[]) if h not in ids]
    if not e['photos']:con.execute('DELETE FROM upload_timeline WHERE id=?',(ident,));continue
    e['start']=e['photos'][0]['date'][:10];e['end']=e['photos'][-1]['date'][:10]
    if e.get('cover') not in {p['id'] for p in e['photos']}:e['cover']=e['photos'][0]['id']
    con.execute('UPDATE upload_timeline SET payload=? WHERE id=?',(json.dumps(e),ident))
   try:found=con.execute('SELECT id,cover,alternate,members FROM photo_stacks').fetchall()
   except sqlite3.OperationalError:found=[]
   for ident,cover,alternate,members in found:
    members=json.loads(members) if members else [cover,alternate];left=[i for i in members if i not in ids]
    if len(left)==len(members):continue
    if len(left)<2:con.execute('DELETE FROM photo_stacks WHERE id=?',(ident,));continue
    shown=cover if cover in left else left[0];others=[i for i in left if i!=shown]
    con.execute('UPDATE photo_stacks SET cover=?,alternate=?,members=? WHERE id=?',(shown,others[0],json.dumps([shown,*others]),ident))
   for photo in ids:
    uid=photo[7:]
    hrow=con.execute("SELECT json_extract(payload,'$.fingerprint.hash') FROM upload_files WHERE id=?",(uid,)).fetchone()
    if hrow and hrow[0]:restored_hashes.append((uid,hrow[0]))
    con.execute("""UPDATE upload_files SET status=json_extract(payload,'$.held.as'),
     payload=json_remove(CASE WHEN json_extract(payload,'$.held.recheck') THEN
       json_set(payload,'$.privacy','hold') ELSE payload END,'$.held','$.suggestedNames') WHERE id=?""",(uid,))
  return {'returned':back+films,'taken':len(ids)},restored_hashes
 def rehash(self,restored_hashes):
  """Photos that wait again are compared with new uploads again."""
  if self.match_hashes is not None and restored_hashes:
   try:
    target=self.match_hashes[1]
    for ident,hval in restored_hashes:
     if hval:
      if isinstance(target,_BandHashDict):target.add_hex(ident,hval)
      else:target[ident]=int(hval,16)
   except MemoryError:self.match_hashes=None
 def held_add(self,ident,members,prefer='',*,privacy_checked=False,date='',suggested=(),admin=None):
  """An administrator adds one held photo to the album, naming the people in it. It goes into the event that already
  holds photos of its day nearby. Without coordinates it goes into the only event of that day, or into `prefer` (the
  event of the photo it resembles) when several cover the day. Otherwise it starts a day of its own."""
  return self.held_add_many([(ident,members,prefer,date,suggested)],'',privacy_checked=privacy_checked,date=date,admin=admin)[0]
 def held_add_many(self,rows,batch,*,privacy_checked=False,date='',reviewed=frozenset(),check_prints=None,admin=None):
  """Leave stale suggestions waiting. Publish the rest in one transaction."""
  try:from . import held_names,private_answers
  except ImportError:import held_names,private_answers
  if not self.index_ready:raise ValueError('The existing album index is still being prepared')
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   current={e['id']:e for e in self.events(con)}
   stale=held_names.stale(admin,con,rows)
   if stale and not batch:raise FileExistsError('Refresh the suggested names before adding this photo.')
   if check_prints is not None:check_prints(con)
   results=[]
   # After the event: the date an administrator gave this undated photo, and the names the album had suggested.
   for ident,members,prefer,*day in rows:
    if ident in stale:continue
    existing=con.execute("SELECT status,json_extract(payload,'$.privacy') AS privacy FROM upload_files WHERE id=? AND status IN ('similar','document')",(ident,)).fetchone()
    if not existing:raise LookupError('This photo is no longer waiting. Refresh the page.')
    if (privacy_checked or date) and (len(rows)!=1 or batch):raise ValueError('Review this upload individually')
    result=self._place_held(con,current,ident,members,prefer,privacy_checked is True or ident in reviewed,day[0] if day else date,old_print=ident if check_prints is not None else None)
    if day[1:] and day[1]:held_names.mark(con,ident,day[1])
    if existing['privacy']=='hold':private_answers.added(self,con,ident)
    if batch:
     mark=json.dumps({'batch':batch,'as':existing['status'],'manual':True})
     con.execute("UPDATE upload_files SET payload=json_set(payload,'$.held',json(?)) WHERE id=?",(mark,ident))
    results.append(result)
  return results
 def _place_held(self,con,current,ident,members,prefer,privacy_checked,entered,*,recognized=None,old_print=None,pet=False):
  r=con.execute("SELECT batch,status,payload FROM upload_files WHERE id=? AND status IN ('similar','document')",(ident,)).fetchone()
  if not r:raise LookupError('This photo is no longer waiting. Refresh the page.')
  d=json.loads(r['payload'])
  if old_print==ident and r['status']=='document':d['date']=''
  date=capture_date(d.get('date')) or guessed_dates.confirm_date(d,entered)
  if (self.screening or 'privacy' in d) and d.get('privacy')!='clear' and privacy_checked is not True:
   raise ValueError('This photo needs a private review by an administrator')
  if recognized is not None and (con.execute('SELECT 1 FROM import_hidden WHERE batch=?',(r['batch'],)).fetchone() or
       recognized!=ident or not self.screening or not d.get('awaitPeople') or
       r['status']!='similar' or d.get('privacy')!='clear' or d.get('privacyReview') is not None or
       d.get('document',{}).get('suspected',True) or d.get('petFound')):
   raise ValueError('Review this upload individually')
  reviewed=ident if privacy_checked is True or d.get('petFound') else None
  spec=json.loads(con.execute('SELECT payload FROM upload_batches WHERE id=?',(r['batch'],)).fetchone()[0])
  if photo_shoots.is_shoot_batch(spec,current):
   return photo_shoots.place_held_shoot(self,con,current,r['batch'],spec,ident,d,members,reviewed,recognized,entered,pet=pet)
  if not date and not entered:
   if 'import' in spec and (old_print==ident or not d.get('guess')):
    item={'id':ident,'members':members,'notDocument':True,'differentPhoto':True}
    if pet is True:item['pet']=True
    groups={}
    self.folder_group(spec['import'],dict(d,id=ident),item,groups,current,self.date_events(con))
    return self._publish(con,r['batch'],{'photos':[item],'groups':list(groups.values())},current,reviewed_private=reviewed,recognized=recognized,old_print=old_print)
  if not date:raise ValueError('This photo has no capture date. Add it on the upload page, where the date can be entered')
  dated=self.date_events(con)
  day=date[:10];events=[e for e in current.values() if not e.get('deleted') and not e.get('separate') and e['id'] not in dated];candidates,nearest=self.near_events({**d,'date':date},events)
  options=candidates or ([] if 'lat' in d else [e for e in events if e['start']<=day<=e['end']])
  target=options[0] if len(options)==1 else next((e for e in options if e['id']==prefer),None)
  place=(nearest[1]['place'] if nearest and nearest[0]<20 else self.country(d)) or PLACE_UNSET
  own={'target':'','title':(place if place!=PLACE_UNSET else 'Family day')+' · '+f"{int(day[8:])} {MONTHS[int(day[5:7])-1]} {day[:4]}",'place':place,'kind':'day','notes':'','photoIds':[ident]}
  item={'id':ident,'members':members,'date':date,'notDocument':True,'differentPhoto':True}
  if pet is True:item['pet']=True
  if target:
   try:return self._publish(con,r['batch'],{'photos':[item],'groups':[{'target':target['id'],'title':'','place':target.get('place',''),'kind':target.get('kind','day'),'notes':'','photoIds':[ident]}]},current,reviewed_private=reviewed,recognized=recognized)
   except TripDoubt:pass  # not a photo of that trip: it gets a day of its own
  return self._publish(con,r['batch'],{'photos':[item],'groups':[own]},current,reviewed_private=reviewed,recognized=recognized)
 # --- An import app (contract 2 in IMPORT.md): batches it opens, what it already sent, and finishing a batch. --------
 @staticmethod
 def import_sender(spec,members):
  # Resolve names for administrators at read time. Never use a label to
  # authenticate a caller, join libraries or decide who appears in a picture.
  sender=spec.get('sender')
  if not sender:return None
  for member in members:
   if member['id']==sender and member.get('kind','person')=='person':
    return {'id':sender,'name':member['name']}
  return {'removed':True}
 @staticmethod
 def scans(value):
  # Explicit null means an unknown year. Absence of the entire option keeps legacy behaviour.
  if not isinstance(value,dict) or 'year' not in value or set(value)-{'year','folder'}:raise ValueError('Invalid photo list')
  year=value['year'];label=value.get('folder','Old photos')
  if year is not None and (type(year) is not int or not 1000<=year<=9999):raise ValueError('Invalid photo list')
  if (not isinstance(label,str) or not 1<=len(label.strip())<=160 or label.strip() in ('.','..')
      or not label.isprintable() or any(c in label for c in ('/',chr(92),':'))):raise ValueError('Invalid photo list')
  return {'year':year,'folder':label.strip()}
 def scan_dates(self,batch,asked,files):
  changes=[]
  for key,f in files.items():
   options=asked[key].get('scans',batch.get('scans'))
   if not options or f['status'] not in ('ready','similar','document') or 'members' in f:continue
   f.update(date=str(options['year'] or ''),folder=options['folder'])
   changes.append((f['date'],f['folder'],f['id']))
  if changes:
   # Record the decision before placement. Held pictures and an interrupted
   # finish must still use the chosen year when an administrator returns.
   with closing(self.connect()) as con,con:
    con.executemany("""UPDATE upload_files SET payload=json_set(payload,'$.date',?,'$.folder',?,'$.dateFrom','scan')
       WHERE id=? AND status IN ('ready','similar','document')""",changes)
 def create_import(self,payload,sending=None):
  """Open a batch for an import app. It names where the photos come from: the kind of library and an id the app made
  for that library. Nobody types a title: finishing the batch places the photos into events.
  `sending`: the connection whose key came with the request. It says who sends, whatever `sender` claims."""
  if not self.available:raise ValueError('Document recognition is not enabled yet')
  if not isinstance(payload,dict) or set(payload)-{'source','library','sender','scans','minimumMembers','media','keepOut','keepOutOthers'}:raise ValueError('Invalid batch')
  if 'minimumMembers' in payload and (type(payload['minimumMembers']) is not int or payload['minimumMembers']!=2):raise ValueError('Invalid batch')
  source,library=payload.get('source'),payload.get('library')
  if not isinstance(source,str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,30}',source) or not isinstance(library,str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,100}',library):raise ValueError('Check the name of the photo library')
  ident=uuid.uuid4().hex;spec={'title':'','place':'','notes':'','target':'','kind':'day','import':{'source':source,'library':library}}
  store=getattr(self,'edits_store',None)
  if 'scans' in payload:spec['import']['scans']=self.scans(payload['scans'])
  if 'minimumMembers' in payload:spec['import']['minimumMembers']=2
  if self.videos.batch_kind(payload)=='video':spec['import']['media']='video'
  spec['import'].update(self.videos.kept_out(payload))
  if sending:spec['import'].update(sender=sending['member'],connection=sending['id'])
  elif store and isinstance(payload.get('sender'),str):
   label=self.import_sender(payload,store.site_settings()['members'])
   if label and 'id' in label:spec['import']['sender']=label['id']
  with closing(self.connect()) as con,con:con.execute('INSERT INTO upload_batches(id,created,payload) VALUES(?,?,?)',(ident,dt.datetime.now(dt.timezone.utc).isoformat(),json.dumps(spec)))
  return {'id':ident}
 def sender_view(self,ident):
  """A batch as its sender sees it. In a batch that an import app opened, a file is known by the id the app gave it
  (X-Upload-Id); the album's own id of the file is `file`. Other batches are returned as they are."""
  state=self.sender_batch(ident)
  if 'import' in state:
   for field in ('sender','connection','keepOut','keepOutOthers','keepOutAnswer'):state['import'].pop(field,None)
  for f in state['files']:
   for field in ('renditions','duplicateBatch','held','suggestedNames','ownStep','sentBack','duplicateOf','removedAs'):f.pop(field,None)
   if 'similar' in f:f['similar']=[]
   if state['published'] or f.get('petFound') or f['status'] in ('dismissed','removed','deleted','duplicate'):
    for field in list(f):
     if field not in ('id','upload','status','reason') and not (field=='members' and 'import' in state):f.pop(field)
   else:
    for size in ('src','preview','thumb'):
     if f.get(size):f[size]+='?batch='+ident
  if state['published']:
   for field in ('notes','place','title','publication','publications'):state.pop(field,None)
  state.pop('privateDraft',None)
  if self.screening:
   for f in state['files']:
    verdict=f.pop('privacy',None);f.pop('seriesHint',None)
    if f['status']=='similar' and verdict=='clear' and 'import' not in state:f['status']='undated'
    if f['status']!='published' and verdict!='clear':
     if f['status'] in ('ready','similar','document') and 'import' not in state:f['status']='private'
     for key in ('preview','thumb','src','similar','document','members','date','guess','lat','lon','original'):f.pop(key,None)
  if 'import' in state:
   for f in state['files']:f['file']=f['id'];f['id']=f.pop('upload')
   state['files']+=self.videos.listed(ident,state['published'])
  return state
 def known(self,payload):
  """Which of these items of a library the album has received before. See known.py."""
  try:from . import known
  except ImportError:import known
  return known.answer(self,payload)
 def group_settings(self):
  """(bridge km, weekly home groups) for placing new photos: what `homes-set` stored in the service database, else
  the family settings of a checkout, else the defaults."""
  try:
   with closing(self.connect()) as con:rows={r[0]:json.loads(r[1]) for r in con.execute("SELECT key,value FROM settings WHERE key IN ('grouping.bridgeKm','grouping.weeklyHomeGroups')")}
  except sqlite3.OperationalError:rows={}
  return float(rows.get('grouping.bridgeKm',BRIDGE_KM)),bool(rows.get('grouping.weeklyHomeGroups',WEEKLY))
 def auto_groups(self,photos,tag,off_trip=frozenset(),*,rules=None,data=None,review=None,choices=None,inferred=None,reserved=()):
  """Where new photos go when nobody is asked. `photos`: [{'id','date','people', and 'lat','lon' when known}].
  Use the dated home for each located photo and separate simultaneous stops.
  A single away photo qualifies. A date or face never assigns an unlocated photo to a trip.
  `off_trip`: photos the trip rule refused; they are placed as if no trip existed. `tag` makes the ids of new trips
  unique. Returns groups for publish()."""
  D=dt.date.fromisoformat
  if rules is None:
   homes,away_km=self.trip_settings();bridge_km,weekly=self.group_settings();everything=self.events()
  else:
   homes,away_km,bridge_km,weekly=rules;everything=[]
  taken={e['id'] for e in everything};pool=[];by_id={};weeks={};cells={}
  if data is None:
   data={}
   if rules is None and homes:
    with closing(self.connect()) as db:data=trip_evidence.metadata(db)
  if inferred is None:inferred=set()
  dated=self.date_events() if rules is None else set()
  for e in everything:
   if e['id'] in dated or e.get('deleted') or e.get('datePrecision') or e.get('separate') or not e['photos']:continue
   visible_photos=[q for q in e['photos'] if q['id'] not in e.get('hiddenPhotos',())]
   lats=[q['lat'] for q in visible_photos if located(q)]
   g={'target':e['id'],'place':PLACE_UNSET if e.get('placeFrom') else e.get('place',''),'kind':e.get('kind') if e.get('kind') in ('day','trip') else 'day','photoIds':[],'start':D(e['start']),'end':D(e['end']),'photos':visible_photos,'manualGroup':bool(e.get('manualGroup')),'_min_lat':min(lats) if lats else None,'_max_lat':max(lats) if lats else None}
   pool.append(g);by_id[e['id']]=g
   # A place name the album already uses within about 20 km names a new event better than the country does.
   # Names the album took from the place list are not the family's: the list names each trip again.
   if g['place'] and g['place'] not in (PLACE_UNSET,NO_LOCATION) and e.get('placeSource')!=trip_places.GAZETTEER:
    for q in g['photos']:
     if located(q):cells.setdefault((round(q['lat'],1),round(q['lon'],1)),(q,g['place']))
  def place_of(p):
   best=None
   for a in (-.2,-.1,0,.1,.2):
    for b in (-.2,-.1,0,.1,.2):
     hit=cells.get((round(p['lat']+a,1),round(p['lon']+b,1)))
     if hit:
      d=distance(p,hit[0])
      if d<20 and (best is None or d<best[0]):best=(d,hit[1])
   return best[1] if best else (self.country(p) or '')
  def reach(g,p,limit_km=float('inf')):
   if g.get('_min_lat') is None:return None
   plat,plon=p['lat'],p['lon']
   if limit_km!=float('inf'):
    pad=limit_km/110.0
    if plat<g['_min_lat']-pad or plat>g['_max_lat']+pad:return None
   best=None;cur=limit_km
   for q in g['photos']:
    if not located(q):continue
    if cur!=float('inf') and not _within_bbox(plat,plon,q['lat'],q['lon'],cur):continue
    d=distance(p,q)
    if d is not None and (best is None or d<best):
     best=d
     if d<cur:cur=d
   return best
  def within(g,p,km):
   r=reach(g,p,km);return r is not None and r<km
  def closest(groups,p):
   if not groups:return None
   best_g=groups[0];best_d=None;cur=float('inf')
   for g in groups:
    r=reach(g,p,cur)
    if r is not None and (best_d is None or r<best_d):
     best_d=r;best_g=g;cur=r
   return best_g
  def put(g,p):
   d=D(p['date'][:10]);g['photoIds'].append(p['id'].removeprefix('upload-'));g['photos'].append(p)
   g['start']=min(g['start'],d) if g['start'] else d;g['end']=max(g['end'],d) if g['end'] else d
   if located(p):
    lat=p['lat']
    g['_min_lat']=lat if g.get('_min_lat') is None else min(g['_min_lat'],lat)
    g['_max_lat']=lat if g.get('_max_lat') is None else max(g['_max_lat'],lat)
  def fresh(**kw):
   g={'target':'','id':'','title':'','name':'','place':'','kind':'day','photoIds':[],'start':None,'end':None,'photos':[],'_min_lat':None,'_max_lat':None,**kw};pool.append(g);return g
  def week(home,d):
   mon=d-dt.timedelta(days=d.weekday());a=max(mon,dt.date(d.year,1,1),D(home['from']));b=min(mon+dt.timedelta(days=6),dt.date(d.year,12,31),D(home['until']))
   ident='uploaded-event-week-%s-%s'%(re.sub('[^a-z0-9-]','',home['id'].lower()) or 'home',a.isoformat())
   # The event of this week can be taken: joined with a trip, a photo shoot, or deleted. Photos from home then get a week
   # beside it. In the trip they would be refused at every try, and the import could never finish.
   base=ident;n=1
   while ident in taken and (ident not in by_id or by_id[ident]['kind']=='trip'):n+=1;ident=f'{base}-{n}'
   if ident in by_id:return by_id[ident]
   if ident not in weeks:weeks[ident]=fresh(title=(home['name'] or 'Family days')+' · '+span(a,b),place=home['place'],id=ident)
   return weeks[ident]
  def plain(p,name,place,run=3):
   """A new everyday event of one place: the photos of a day, and of the next days (at most `run` days apart) when
   they were taken close by."""
   d=D(p['date'][:10])
   for g in reversed(pool):
    if g.get('review') or g.get('separate') or g['target'] or g['id'] or g['title'] or g.get('away') or g['name']!=name or g['place']!=place or not g['start']:continue
    step=distance(p,g['photos'][-1])
    if g['start']<=d<=g['end'] or (0<(d-g['end']).days<=run and (d-g['start']).days<=14 and step is not None and step<120):return g
   return fresh(name=name,place=place)
  two=dt.timedelta(days=2)
  def around(d):return [g for g in pool if g['start'] and g['start']-two<=d<=g['end']+two]
  def is_trip(g):return g['kind']=='trip' or bool(g.get('away'))
  def gap(g,d):return (g['start']-d).days if d<g['start'] else (d-g['end']).days if d>g['end'] else 0
  def nearby_trip(g,p,d):
   if not is_trip(g):return False
   # Compare with this stop, never a distant stop from an earlier day.
   points=[q for q in g['photos'] if located(q)]
   if not points:return False
   same_day=[q for q in points if q['date'][:10]==p['date'][:10]]
   if same_day:
    first=sorted(same_day,key=order)[:3]
    centre=min(first,key=lambda q:sum(distance(q,r) for r in first))
    return distance(centre,p)<=35
   edge=min(points,key=lambda q:(abs((D(q['date'][:10])-d).days),distance(p,q),order(q)))
   limit=bridge_km if gap(g,d)==2 else max(35,bridge_km)
   return distance(edge,p)<=limit
  order=lambda p:(p['date'],p['id'])
  for p in sorted((p for p in photos if located(p)),key=order):
   d=D(p['date'][:10]);home=home_on(p['date'],homes);where=whereabouts(p,homes,away_km);near=around(d)
   if where=='home':
    matches=[g for g in near if not is_trip(g) and gap(g,d)==0 and within(g,p,35)
             and all(whereabouts(q,homes,away_km)!='away' for q in g['photos'])]
    g=closest(matches,p) or (week(home,d) if weekly else plain(p,home['name'],home['place'],0))
   elif where=='away' and p['id'] not in off_trip:
    # Preserve the administrator's split on a later import. Never put an away
    # frame in a home week or change a mixed event simply because its date fits.
    split=[g for g in near if g.get('manualGroup') and gap(g,d)==0
           and any(q['date'][:10]==p['date'][:10] and located(q) and distance(p,q)<35 for q in g['photos'])
           and all(whereabouts(q,homes,away_km)=='away' for q in g['photos'])]
    if len(split)==1:
     put(split[0],p)
     continue
    candidates=[g for g in near if nearby_trip(g,p,d)]
    g=closest([g for g in candidates if gap(g,d)==0],p) or closest(candidates,p) or fresh(away=True,place=place_of(p))
   else:
    g=closest([g for g in near if (not is_trip(g) or (not home and p['id'] not in off_trip)) and gap(g,d)==0 and within(g,p,35)],p) or plain(p,'',place_of(p))
   put(g,p)
  # A single inaccurate fix cannot recruit a second photo to promote itself.
  for g in pool:
   if g.get('away') and len(g['photos'])==1:
    error=data.get(g['photos'][0]['id'],(None,None))[1]
    if error and error>1000:g['away']=False
  evidence=trip_evidence.Evidence(pool,data,lambda p:whereabouts(p,homes,away_km))
  uncertain={}
  for p in sorted((p for p in photos if not located(p)),key=order):
   d=D(p['date'][:10]);home=home_on(p['date'],homes);near=around(d)
   previous=p.get('groupChoice')
   if previous=='separate' or (previous=='home' and not home):
    put(fresh(separate=True),p)
    continue
   if previous=='home':
    put(week(home,d) if weekly else plain(p,home['name'],home['place'],0),p)
    continue
   target=evidence.target(p,distance) if home and p['id'] not in off_trip and p['date'][:10] not in reserved else None
   if target is not None:
    inferred.add(p['id'])
    put(target,p)
    continue
   if home and (p['date'][:10] in reserved or any(is_trip(g) and gap(g,d)==0 for g in near)):
    if d not in uncertain:uncertain[d]=fresh(review=True)
    g=uncertain[d]
   else:
    everyday=[g for g in near if not is_trip(g) and not g.get('review') and not g.get('separate') and gap(g,d)==0]
    g=everyday[0] if len(everyday)==1 else week(home,d) if home and weekly else plain(p,home['name'],home['place'],0) if home else plain(p,'','')
   put(g,p)
  if review is not None:
   def at_home(p):
    home=home_on(p['date'],homes)
    return week(home,D(p['date'][:10])) if weekly else plain(p,home['name'],home['place'],0)
   pending,used=trip_evidence.choose(pool,choices or {},at_home,put,lambda:fresh(separate=True))
   review.update(pending=pending,used=used,short=[])
  out=[];n=0
  for g in pool:
   if not g['photoIds']:continue
   if g['target']:out.append({'target':g['target'],'title':'','place':g['place'],'kind':g['kind'],'notes':'','photoIds':g['photoIds']});continue
   place=g['place'] if g['place'] not in (PLACE_UNSET,NO_LOCATION) else '';days=span(g['start'],g['end']);ident=g['id'];kind='day'
   title=g['title'] or (g['name'] or place or ('Family day' if g['start']==g['end'] else 'Family days'))+' · '+days
   if g.get('away') and len(g['photos'])==1 and review is not None:
    p=g['photos'][0]
    review['short'].append(dict(photo=p['id'],date=p['date'],place=place))
    if (choices or {}).get(p['id'])=='confirm':
     p['onTrip']=True
     review['used'].add(p['id'])
   named={}
   if g.get('away'):
    kind='trip';ident='uploaded-event-trip-%s-%s'%(g['start'].isoformat(),tag[:8])
    while ident in taken:n+=1;ident='uploaded-event-trip-%s-%s-%d'%(g['start'].isoformat(),tag[:8],n)
    taken.add(ident)
    # A city, island or region from the offline place list names the trip better than its country.
    # A place name the family already uses nearby still wins.
    if not g['title'] and (not place or place in self.country_names()):
     found=trip_places.trip_title([q for q in g['photos'] if located(q)],days)
     if found:
      place,title,title_uk=found
      named={'titleUk':title_uk[:160],'placeSource':trip_places.GAZETTEER}
   out.append({'target':'','id':ident,'title':title[:160],'place':place or PLACE_UNSET,'kind':kind,'notes':'','photoIds':g['photoIds'],**named})
  return out
 def adopt(self,ident,files):
  """A file that is, byte for byte, one the album read earlier in an import that never placed it would be lost: the
  album calls it a duplicate, of a photo that is in no event. The earlier file takes its place in this batch: a file
  that passed the checks, and a file that was held back in a batch its app never finished. The held one keeps what the
  checks found, so this finish settles it or leaves it to a parent, as it does for any held file of its own batch.
  A file that waits for a parent after a finished import stays where it is."""
  if not files:return
  with self.lock,closing(self.connect()) as con,con:
   con.execute('BEGIN IMMEDIATE')
   for f in files:
    first=con.execute("SELECT f.id,f.batch,f.client,f.name FROM upload_files f JOIN upload_batches b ON b.id=f.batch WHERE f.id=? AND (f.status='ready' OR (f.status IN ('similar','document') AND b.published=0)) AND b.id!=? AND json_extract(b.payload,'$.import') IS NOT NULL",(str(f.get('duplicateOf','')),ident)).fetchone()
    if not first:continue
    # Transfer the verified original, but keep a duplicate receipt under the
    # other sender's original client key. They can still be finishing in parallel.
    # Empty keys are never valid IDs. They exist only inside this transaction.
    con.execute("UPDATE upload_files SET client='' WHERE id=?",(f['id'],))
    con.execute('UPDATE upload_files SET batch=?,client=?,name=? WHERE id=?',(ident,f['upload'],f['name'],first['id']))
    receipt=json.dumps({'duplicateOf':first['id'],'reason':'This file has already been uploaded'})
    con.execute('UPDATE upload_files SET batch=?,client=?,name=?,payload=? WHERE id=?',
                (first['batch'],first['client'],first['name'],receipt,f['id']))
    con.execute("UPDATE upload_hints SET file='' WHERE file=?",(first['id'],))
    con.execute('UPDATE upload_hints SET file=? WHERE file=?',(first['id'],f['id']))
    con.execute("UPDATE upload_hints SET file=? WHERE file=''",(f['id'],))
 @staticmethod
 def folder_group(spec,file,item,groups,existing,dated=frozenset()):
  # Keep a folder together across batches without merging different libraries
  # or placing a year-only picture in somebody's dated trip.
  date=file.get('date') or ''
  if date and not re.fullmatch('[1-9][0-9]{3}',date):raise ValueError('Invalid photo list')
  title=file.get('folder') or 'Old photos'
  key=json.dumps([spec['source'],spec['library'],title,date]).encode()
  eid='uploaded-event-folder-'+hashlib.sha256(key).hexdigest()[:32]
  while eid in dated:eid='uploaded-event-folder-'+hashlib.sha256(eid.encode()).hexdigest()[:32]
  item.update(date=date,datePrecision='year' if date else 'unknown')
  group=groups.setdefault(eid,{'title':title,'photoIds':[],**({'target':eid} if eid in existing else {'id':eid})})
  group['photoIds'].append(item['id'])
 def import_choices(self,payload):
  if not isinstance(payload,dict) or not isinstance(payload.get('photos'),list) or len(payload['photos'])>MAX_BATCH:raise ValueError('Invalid photo list')
  asked={}
  for item in payload['photos']:
   if not isinstance(item,dict) or not isinstance(item.get('id'),str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}',item['id']) or item['id'] in asked:raise ValueError('Invalid photo list')
   members=item.get('members',[]);pet=item.get('pet',False)
   if type(item.get('petFound',False)) is not bool or type(pet) is not bool or not isinstance(members,list) or any(type(m) is not str for m in members) or len(set(members))!=len(members):raise ValueError('Invalid photo list')
   if any(m not in MEMBERS for m in members):raise ValueError('The list of family members has changed. Connect to the album again')
   recognize=item.get('recognize',False)
   if type(recognize) is not bool or recognize and (members or pet or item.get('petFound')):raise ValueError('Invalid photo list')
   if not members and not pet and not recognize:raise ValueError('Each photo needs a family member, or a pet')
   asked[item['id']]={'members':sorted(members),'pet':pet,'petFound':item.get('petFound',False),'recognize':recognize}
   if 'scans' in item:asked[item['id']]['scans']=self.scans(item['scans'])
  return asked
 def import_finish(self,ident,payload,settle=None,*,dispatched=False):
  """An import app is done with a batch. `payload`: {'photos':[{'id': the X-Upload-Id, 'members': member ids, 'pet'}]}.
  Every photo that passed the checks goes into an event the album chooses (auto_groups). A photo held back because it
  looks like another, or like a document, waits on the parents' list with the people the app named; `settle`, given
  the ids of such photos, may settle the plain repeats at once. A photo without a day joins a folder event. Asking
  again changes nothing: each photo is placed once. Returns the counts for the photos asked about, and the events
  that received them."""
  if not self.index_ready:raise ValueError('The existing album index is still being prepared')
  asked=self.import_choices(payload)
  if not dispatched:
   with closing(self.connect()) as db:
    if db.execute('SELECT 1 FROM import_dispatch WHERE batch=?',(ident,)).fetchone():raise ValueError('Invalid request')
  initial=self.batch(ident)
  if 'import' not in initial:raise LookupError('Batch not found')
  if initial['import'].get('media')=='video':return self.videos.finish(ident,asked)
  if any(f['status'] in ('queued','processing') for f in initial['files']):raise ValueError('Wait until all files have been checked')
  with self.lock:
   if not dispatched:
    with closing(self.connect()) as db:
     if db.execute('SELECT 1 FROM import_dispatch WHERE batch=?',(ident,)).fetchone():raise ValueError('Invalid request')
   state=self.batch(ident)
   if 'import' not in state:raise LookupError('Batch not found')
   if any(f['status'] in ('queued','processing') for f in state['files']):raise ValueError('Wait until all files have been checked')
   # An interrupted import may have the original. Carry the incoming
   # receipt's hold across adoption even when finish omits its marker.
   duplicates=[f for f in state['files'] if f['upload'] in asked and f['status']=='duplicate']
   for f in duplicates:
    if f.get('petFound'):asked[f['upload']]['petFound']=True
   if duplicates:
    self.adopt(ident,duplicates)
    state=self.batch(ident)
   files={f['upload']:f for f in state['files'] if f['upload'] in asked};before={e['id'] for e in self.events()}
   # Finish also covers a resumed batch or a file adopted from another
   # unfinished batch. Never clear a hold if a retry omits the marker.
   pet_updates=[]
   for u,f in files.items():
    if asked[u]['petFound'] and not f.get('petFound') and f['status'] in ('ready','similar','document'):
     f['petFound']=True
     if f['status']=='ready':f['status']='similar'
     pet_updates.append((f['status'],f['id']))
   if pet_updates:
    with closing(self.connect()) as con,con:
     con.executemany("UPDATE upload_files SET payload=json_set(payload,'$.petFound',json('true')),status=? WHERE id=?",pet_updates)
   self.scan_dates(state['import'],asked,files)
   if self.screening:
    # Batches begun before activation cannot publish unchecked items, including adopted files.
    hold_ids=[]
    for f in files.values():
     # A plain folder can contain scans with optional library tags.
     # Keep undated pictures for sorting even when names were supplied.
     if f['status']=='ready' and (f.get('privacy')!='clear' or
         (state['import']['source']=='photo-folder' and not f.get('date'))):
      hold_ids.append((f['id'],))
      f['status']='similar'
    if hold_ids:
     with closing(self.connect()) as con,con:
      con.executemany("UPDATE upload_files SET status='similar' WHERE id=? AND status='ready'",hold_ids)
   # An explicit request for server recognition carries no publication
   # authority. Keep it private across retries, even for an undated file.
   pending={u for u,f in files.items() if asked[u]['recognize'] or f.get('awaitPeople')}
   awaiting=[files[u]['id'] for u in pending] if not state['published'] else []
   ready=[(u,f) for u,f in files.items() if u not in pending and not f.get('petFound') and not f.get('guess') and (f['status']=='ready' or
          (self.screening and f['status']=='similar' and f.get('privacy')=='clear' and
           (state['import']['source']!='photo-folder' or f.get('date')) and
           not capture_date(f.get('date')) and not f['document']['suspected'] and not f.get('similar')))]
   if ready:
    photos=[];items=[];folders={};off=set();dated=self.date_events()
    for u,f in ready:
     item={'id':f['id'],'members':asked[u]['members'],'pet':asked[u]['pet']}
     items.append(item)
     if not capture_date(f.get('date')):
      self.folder_group(state['import'],f,item,folders,before,dated)
     else:
      photos.append({'id':'upload-'+f['id'],'date':capture_date(f['date']),'people':[MEMBERS[m] for m in asked[u]['members']],**{k:f[k] for k in ('lat','lon') if k in f}})
    for attempt in range(6):
     inferred=set()
     groups=(self.auto_groups(photos,ident,off,inferred=inferred) if photos else [])+list(folders.values())
     try:self.publish(ident,{'photos':items,'groups':groups},awaiting=awaiting,inferred=inferred);break
     except TripDoubt as e:
      if attempt==5:raise
      off|={'upload-'+i for i in e.photos}
   admitted={f['id'] for _,f in ready}
   held=[f for f in files.values() if f['id'] not in admitted and f['status'] in ('similar','document') and 'members' not in f]
   with closing(self.connect()) as con,con:
    con.execute('BEGIN IMMEDIATE')
    if not ready:self._await_people(con,ident,awaiting)
    for u,f in files.items():
     if u not in pending and f in held:con.execute("UPDATE upload_files SET payload=json_set(payload,'$.members',json(?),'$.pet',json(?)) WHERE id=?",(json.dumps(asked[u]['members']),json.dumps(asked[u]['pet']),f['id']))
    con.execute('UPDATE upload_batches SET published=1 WHERE id=?',(ident,))
   ordinary=[f['id'] for f in held if f['upload'] not in pending]
   if settle and ordinary and not self.screening:settle(ordinary)
   new={e['id'] for e in self.events()}-before
   if new:
    with closing(self.connect()) as con,con:
     con.execute('BEGIN IMMEDIATE');spec=json.loads(con.execute('SELECT payload FROM upload_batches WHERE id=?',(ident,)).fetchone()[0])
     spec['import']['newEvents']=sorted(set(spec['import'].get('newEvents',[]))|new);con.execute('UPDATE upload_batches SET payload=? WHERE id=?',(json.dumps(spec),ident))
  return self.import_summary(ident,list(asked))
 def import_summary(self,ident,asked):
  """What became of the photos of an import batch, by the ids their sender gave them. `added`: in the album, also
  behind a photo it repeats. `alreadyInAlbum`: the album has this picture, or was told for good to keep it out.
  `waiting`: on the parents' list. `failed`: unreadable, original storage failed, or never received."""
  state=self.batch(ident);files={f['upload']:f for f in state['files']}|self.videos.received(ident);counts={'added':0,'alreadyInAlbum':0,'waiting':0,'failed':0};placed=set()
  for u in asked:
   status=files.get(u,{}).get('status')
   counts['added' if status=='published' else 'alreadyInAlbum' if status in ('duplicate','dismissed','removed','deleted') else 'waiting' if status in ('similar','document') else 'failed']+=1
   if status=='published':placed.add('upload-'+files[u]['id'])
  new=set(state['import'].get('newEvents',[]));titles=self.edits_store.all() if getattr(self,'edits_store',None) else {};events=[]
  for e in self.events():
   n=0 if e.get('deleted') else sum(1 for p in e['photos'] if p['id'] in placed)
   if n:events.append({'id':e['id'],'title':titles.get(e['id'],{}).get('title') or e.get('title',''),'new':e['id'] in new,'photos':n})
  return {**counts,'events':sorted(events,key=lambda e:e['id'])}
 def plan(self,ident):
  """Conservative proposals: existing event with GPS overlap, otherwise nearby days."""
  batch=self.sender_batch(ident)
  if batch['published']:raise LookupError('Batch not found')
  events=[e for e in self.events() if not e.get('deleted') and not e.get('separate')];groups=[];unresolved=[]
  for p in sorted(batch['files'],key=lambda p:p.get('date','')):
   if self.screening and p['status'] in ('ready','similar','document') and p.get('privacy')!='clear':
    unresolved.append({'id':p['id'],'status':'private','reason':'This photo needs a private review by an administrator'});continue
   if p['status']!='ready' or not p.get('date'):unresolved.append({'id':p['id'],'status':p['status'],'reason':p.get('reason') or ('Capture date needed' if not p.get('date') else 'Review needed')});continue
   day=p['date'][:10];candidates,nearest=self.near_events(p,events)
   target=candidates[0] if len(candidates)==1 else None
   place=(nearest[1]['place'] if nearest and nearest[0]<20 else self.country(p)) or PLACE_UNSET
   group=next((g for g in groups if target and g['target']==target['id']),None)
   if not target:
    group=next((g for g in reversed(groups) if not g['target'] and g['place']==place and
     (day==g['end'] or (distance(p,g['_last']) is not None and distance(p,g['_last'])<120 and
      (dt.date.fromisoformat(day)-dt.date.fromisoformat(g['end'])).days<=3 and
      (dt.date.fromisoformat(day)-dt.date.fromisoformat(g['start'])).days<=14))),None)
   if group is None:
    group={'target':target['id'] if target else '', 'title':target['title'] if target else '',
     'place':target['place'] if target else place,'kind':target.get('kind','day') if target else 'day',
     'notes':'','photoIds':[],'start':day,'end':day,'_last':p};groups.append(group)
   group['photoIds'].append(p['id']);group['end']=day;group['_last']=p
  for group in groups:
   group.pop('_last')
   if not group['target']:
    group['title']=(group['place'] if group['place']!=PLACE_UNSET else 'Family day')+' · '+group['start']+(' — '+group['end'] if group['start']!=group['end'] else '')
  return {'groups':groups,'unresolved':unresolved,'notice':'Suggestions based on dates and GPS. Review event grouping and family tags before publishing.'}
 def event_fingerprints(self, photos):
  """Fetch just this event's fingerprints, using the existing primary key indexes."""
  result = {}
  with closing(self.connect()) as db:
   for photo in photos:
    ident = photo['id']
    if ident.startswith('upload-'):
     row = db.execute("SELECT json_extract(payload,'$.fingerprint') FROM upload_files WHERE id=? AND status='published'", (ident[7:],)).fetchone()
    else:
     row = db.execute('SELECT payload FROM photo_fingerprints WHERE id=?', (ident,)).fetchone()
    if row and row[0]:
     result[ident] = json.loads(row[0])
  return result

 def fingerprints(self):
  """{photo id: fingerprint} for every album photo: the original archive and the published uploads."""
  out={}
  with closing(self.connect()) as con:
   for r in con.execute('SELECT id,payload FROM photo_fingerprints'):out[r['id']]=json.loads(r['payload'])
   for r in con.execute("SELECT id,payload FROM upload_files WHERE status='published'"):
    fp=json.loads(r['payload']).get('fingerprint')
    if fp:out['upload-'+r['id']]=fp
  return out
 def date_events(self,con=None):
  with closing(self.connect()) if con is None else nullcontext(con) as db:
   return {i for i, in db.execute('SELECT source FROM photo_dates UNION SELECT target FROM photo_dates')}
 def _events_cache_key(self,con):
  archive_key_fn,_=archive_readers()
  try:
   revs=dict(con.execute("SELECT key,value FROM settings WHERE (key>='revision.' AND key<'revision/') OR key IN ('archive.folded','generation')"))
  except sqlite3.OperationalError:
   revs=None
  if revs is not None and 'archive.folded' in revs:
   bkey='db:'+json.loads(revs['archive.folded'])['at']
  else:
   bkey=archive_key_fn(self.webroot,con)
  if bkey!=self.base_key or self._base_state is None or self._base_state[0]!=bkey:
   self._base_events()
   bkey=self.base_key
  self.load_world()
  if revs is None or 'revision.uploads' not in revs or 'revision.grouping' not in revs:
   return None
  store=getattr(self,'edits_store',None)
  if store is not None and ('revision.edits' not in revs or 'revision.holds' not in revs):
   return None
  return (bkey,self.world_stamp,revs.get('generation'),revs['revision.uploads'],revs['revision.grouping'],
          revs.get('revision.edits') if store is not None else None,
          revs.get('revision.holds') if store is not None else None)
 def _build_events_on(self,db):
  events={e['id']:e for e in self.load_base(db)}
  names=self.country_names()
  for row in db.execute('SELECT payload FROM upload_timeline ORDER BY id'):
   e=json.loads(row[0])
   for p in e['photos']:
    if p.get('country') not in names and p.get('country')!=NO_LOCATION:p['country']=self.country_from_place(p.get('place'),names) or p.get('country')
   if e['id'] in events:
    target=events[e['id']];target['photos']+=e['photos'];target['photos'].sort(key=lambda p:p['date'])
    target['hiddenPhotos']=list(dict.fromkeys(list(target.get('hiddenPhotos',[]))+e.get('hiddenPhotos',[])))
    target['start']=min(target['start'],e['start']);target['end']=max(target['end'],e['end'])
   else:events[e['id']]=e
  try:from . import date_edits
  except ImportError:import date_edits
  date_edits.project(db,events)
  if getattr(self,'edits_store',None):
   for ident,edit in self.edits_store.all(db).items():
    if ident in events:
     self.edits_store.apply_title(events[ident],edit)
     if 'deleted' in edit:events[ident]['deleted']=edit['deleted']
     photo_shoots.apply_edit(events[ident],edit)
     if isinstance(edit.get('placeAt'),dict):
      # A place chosen by name: photos without their own location are shown there and counted in its country.
      for p in events[ident]['photos']:
       if 'lat' not in p or 'lon' not in p:
        p['lat'],p['lon']=edit['placeAt']['lat'],edit['placeAt']['lon'];p['locatedBy']='event'
        p['country']=self.country(p) or p.get('country') or NO_LOCATION
     # A hidden list carried on the upload row (by a move, merge or absorb) stays in force next to the saved edit:
     # only the admin page takes a photo out of both.
     if 'hiddenPhotos' in edit:
      have={p['id'] for p in events[ident]['photos']}
      events[ident]['hiddenPhotos']=list(dict.fromkeys(list(edit['hiddenPhotos'])+[h for h in events[ident].get('hiddenPhotos',[]) if h in have]))
   self.edits_store.apply_holds(events.values(),db)
  trip_places.from_photos(events.values(),self.trip_settings(db)[0])
  return sorted(events.values(),key=lambda e:(e['start'],e['end']),reverse=True)
 def _events_readonly(self):
  with closing(self.connect()) as con:
   cache_key=self._events_cache_key(con)
   if cache_key is not None:
    cached=self._events_cache
    if cached is not None and cached[0]==cache_key:return cached[1]
  with self._events_cache_lock:
   with closing(self.connect()) as con:
    cache_key=self._events_cache_key(con)
    if cache_key is not None and self._events_cache is not None and self._events_cache[0]==cache_key:
     return self._events_cache[1]
    result=self._build_events_on(con)
    if cache_key is not None and self._events_cache_key(con)==cache_key:
     self._events_cache=(cache_key,result)
    return result
 def events(self,con=None):
  if con is not None:return self._build_events_on(con)
  return _clone_events(self._events_readonly())
 def name_use(self):
  """How many photos carry each person name (as the photo library or an upload wrote it), hidden photos included."""
  use={}
  for e in self.events():
   for p in e['photos']:
    for key in {person_key(s) for s in p.get('people',[])+p.get('selections',[])}:use[key]=use.get(key,0)+1
  return use
 def catalog(self,hidden=frozenset()):
  """Year list for the home page, with per-year and total trip counts."""
  try:from . import library_years
  except ImportError:import library_years
  return library_years.library_catalog(self,hidden,family,stills,NO_LOCATION)
 def scoring_original(self,ident):
  # Scanning the whole folder per image makes a complete pass quadratic.
  # Only consider extensions the upload writer creates, including on a miss.
  if not re.fullmatch('[a-f0-9]{32}',ident):return None
  for ext in dict.fromkeys(ORIGINAL_FORMATS.values()):
   path=self.root/'originals'/f'{ident}.{ext}'
   if path.is_file() and not path.is_symlink():return path
  return None
 def original(self,ident):
  """The file of an uploaded photo as it was received, or None. Only downloads for printing read it; it is never served as it is."""
  if not re.fullmatch('[a-f0-9]{32}',ident):return None
  return next(iter(sorted((self.root/'originals').glob(ident+'.*'))),None)
 def upload_media(self,ident,size,*,admin=False,batch=None,visible=False,held=False):
  # One policy for every size and for printable copies. A batch key can
  # only authorize its own unfinished files. It cannot undo a private hold.
  with closing(self.connect()) as con:
   row=con.execute('''SELECT f.status,json_extract(f.payload,'$.privacy'),json_extract(f.payload,'$.petFound'),b.id,b.published,
     json_extract(b.payload,'$.privateDraft'),json_extract(b.payload,'$.import')
     FROM upload_files f JOIN upload_batches b ON b.id=f.batch WHERE f.id=?''',(ident,)).fetchone()
  if not row:return self.videos.media(ident,size,admin=admin,visible=visible,held=held)
  state,privacy,pet,owner,finished,private,app=row
  waiting=state in ('document','similar','ready')
  allowed=state=='published' and visible
  if admin:allowed=waiting or (not held and state in ('published','dismissed'))
  elif waiting and not pet and not finished and (private or app) and batch==owner:
   allowed=(not self.screening and privacy is None) or privacy=='clear'
  if not allowed:raise LookupError('Photo not found')
  if size=='print':return self.original(ident) or self.media(ident,'full')
  return self.media(ident,size)
 def media(self,ident,size):
  if not re.fullmatch('[a-f0-9]{32}',ident) or size not in ('full','preview','thumb'):raise LookupError('Photo not found')
  p=self.root/'images'/f'{ident}-{size}.jpg'
  if not p.is_file():raise LookupError('Photo not found')
  return p
