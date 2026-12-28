"""Pure geographic, trip-doubt, and event title/span/clone rules.
No database, no server; depends only on `photo_place`."""
import datetime as dt, json, math
if __package__:
    from .photo_place import located
else:
    from photo_place import located


TRIP_EVIDENCE = 5  # photos taken away from home with people in them, before the trip rule judges photos without coordinates

# What the service writes when a photo has no location or an event has no place yet.
NO_LOCATION='No location';PLACE_UNSET='Location not yet set'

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

MONTHS=('January','February','March','April','May','June','July','August','September','October','November','December')

def distance(a,b):
 if not all(k in p for p in (a,b) for k in ('lat','lon')):return None
 x,y=map(math.radians,(a['lat'],b['lat']));dl=math.radians(b['lon']-a['lon'])
 return 6371*2*math.asin(min(1,math.sqrt(math.sin((y-x)/2)**2+math.cos(x)*math.cos(y)*math.sin(dl/2)**2)))

# --- The trip rule: a trip holds only photos taken on the trip; photos taken at home stay at home. -----------------
# With coordinates, the place decides: farther than `away_km` from the home of that day is "away". Without
# coordinates, a name alone never places the photo on a trip.
def home_on(day,homes):
 return next((h for h in homes if h['from']<=str(day)[:10]<=h['until']),None)

def whereabouts(photo,homes,away_km):
 """'away' or 'home' for a photo with coordinates; '' when it has none or no home is known for its day."""
 home=home_on(photo.get('date',''),homes)
 if not home or not located(photo):return ''
 return 'away' if distance(photo,home)>away_km else 'home'

def travellers(photos,homes,away_km,family):
 """Only located frames establish travellers. A shared tag cannot extend a journey."""
 away=[set(family(p)) for p in photos if whereabouts(p,homes,away_km)=='away']
 return set().union(*away),sum(bool(w) for w in away)

def trip_doubts(event_photos,incoming,homes,away_km,family):
 """Require confirmation for home or unlocated frames in a GPS-backed trip."""
 everything=list(event_photos)+list(incoming)
 if not homes or not any(whereabouts(p,homes,away_km)=='away' for p in everything):return {}
 who,evidence=travellers(everything,homes,away_km,family);out={}
 for p in incoming:
  people=set(family(p))
  if whereabouts(p,homes,away_km)=='home':out[p['id']]='home'
  elif not located(p) and not p.get('onTrip'):
   out[p['id']]='nobody' if evidence>=TRIP_EVIDENCE and people and not people&who else 'unknown'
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

def point_inside(x,y,ring):
 result=False;j=len(ring)-1
 for i,(xi,yi,*_) in enumerate(ring):
  xj,yj=ring[j][:2]
  if (yi>y)!=(yj>y) and x<(xj-xi)*(y-yi)/(yj-yi)+xi:result=not result
  j=i
 return result

def edited_event(event):
 """A trip that gains another photo or changes to a day is no longer a short trip."""
 if event.get('kind')!='trip' or len(event['photos'])!=1:event.pop('shortTrip',None)
 return json.dumps(event)
