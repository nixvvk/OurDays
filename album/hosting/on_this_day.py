"""What happened on this day in earlier years, for the first page of the album and for the TV.

The device sends its own full date, because the server can be in another time zone. Only photos with an exact day count,
and only what a visitor can see: no hidden, held or removed photos, and no event that waits for a decision."""
import calendar,datetime,json

NEAR=3   # days before and after, when the day itself has nothing
MOST=24  # events in one answer
KEY='on-this-day'

def parse(text):
 """The date a device sent as YYYY-MM-DD. ValueError for anything else."""
 day=datetime.date.fromisoformat(text)
 if text!=day.isoformat() or not 1900<=day.year<=2200:raise ValueError('Send the date as YYYY-MM-DD')
 return day

def anniversaries(day,distance):
 """{'MM-DD': years to add} for the days at most `distance` away. The number is 1 where the days around an
 anniversary begin in the calendar year before it, and -1 where they end in the year after it."""
 out={}
 for step in range(-distance,distance+1):
  other=day+datetime.timedelta(step);out[other.isoformat()[5:]]=day.year-other.year
 # 29 February of an earlier year belongs to 28 February when this year has none.
 if '02-28' in out and not calendar.isleap(day.year):out.setdefault('02-29',0)
 return out

def exact(item,event):
 precision=item.get('datePrecision') or event.get('datePrecision')
 return precision not in ('year','unknown') and len(str(item.get('date') or ''))>=10

def find(events,hidden,day,distance):
 """[(years ago, event with only that day's photos)], newest first."""
 wanted=anniversaries(day,distance);out=[]
 for event in events:
  if event.get('deleted') or event.get('shortTrip'):continue
  years={}
  for photo in event['photos']:
   date=str(photo.get('date') or '');shift=wanted.get(date[5:10])
   if shift is None or photo['id'] in hidden or not exact(photo,event):continue
   ago=day.year-int(date[:4])-shift
   if ago>0:years.setdefault(ago,[]).append(photo)
  out.extend((ago,{**event,'photos':photos}) for ago,photos in years.items())
 out.sort(key=lambda row:(row[0],str(row[1]['photos'][0]['date']),row[1]['id']))
 return out[:MOST]

def answer(admin,uploads,day):
 events=uploads._events_readonly();hidden=admin.hidden_ids()
 found=find(events,hidden,day,0);near=not found
 if near:found=find(events,hidden,day,NEAR)
 # The names and crops are added to a copy: the list of events is shared by all requests.
 try:from .trip_rules import _clone_events
 except ImportError:from trip_rules import _clone_events
 shown=admin.public_year(_clone_events([event for _,event in found]))
 return {'date':day.isoformat(),'near':near and bool(shown),
         'events':[{**{k:v for k,v in event.items() if k!='hiddenPhotos'},'yearsAgo':ago} for (ago,_),event in zip(found,shown) if event['photos']]}

def reply(admin,uploads,day,today=None):
 """The answer as bytes. It is kept until the album changes, but only for the days that are today somewhere on Earth."""
 today=today or datetime.date.today()
 build=lambda:answer(admin,uploads,day)
 if abs((day-today).days)>1:
  return json.dumps(build(),ensure_ascii=False).encode('utf-8')
 with admin._projection_lock:
  for key in [k for k in admin._projection_bytes if k[0]==KEY and abs((datetime.date.fromisoformat(k[1])-today).days)>1]:
   del admin._projection_bytes[key]
 return admin.cached_projection_bytes((KEY,day.isoformat()),build)
