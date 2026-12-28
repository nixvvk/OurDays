"""Series detection, the "keep several frames" logistic model, and scene compaction.
No database, no server; depends only on `photo_prints` and `trip_rules`."""
import datetime as dt, hashlib, math
from PIL import Image, ImageOps
if __package__:
    from .photo_prints import similarity
    from .trip_rules import distance
else:
    from photo_prints import similarity
    from trip_rules import distance


COPY_SCORE=1.0     # similarity() below this: the same picture saved twice (another frame of the moment scores higher)

FRAME_SECONDS=60   # a held upload taken this close in time to an album photo shows the same moment

SERIES_SECONDS=60  # frames of one series are taken at most this far from the previous frame

SERIES_LOOK_BACK=3  # a frame joins a series when it is close to one of this many frames before it

def find_series(events,fingerprints,family,skip=frozenset()):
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

def event_series(photos, fingerprints, reviewed, family, *, wider=False):
 """Event-only candidates. Every member must match a common frame. `family`: FamilyRules.family of the album.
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

def scene_candidates(photos,prints,family):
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
