"""Capture times, EXIF/IPTC photo metadata, and import-header hints.
No database, no server; depends only on `photo_place`."""
import datetime as dt, math, re, unicodedata
from PIL import IptcImagePlugin
if __package__:
    from .photo_place import _embedded_location
else:
    from photo_place import _embedded_location


def capture_date(value):
 if not value:return ''
 value=str(value).strip()
 if re.match(r'^\d{4}:\d{2}:\d{2}',value):value=value[:10].replace(':','-')+value[10:]
 try:return dt.datetime.fromisoformat(value).replace(tzinfo=None).isoformat(timespec='seconds')
 except ValueError:return ''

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

def metadata(im,known):
 """Date, place and names inside a photo. `known`: FamilyRules.aliases of the album."""
 exif=im.getexif();nested=exif.get_ifd(34665) if 34665 in exif else {}
 date=capture_date(nested.get(36867) or exif.get(36867) or nested.get(36868))
 data={'date':date,'people':[],'selections':[]}
 # Only known labels are accepted; missing face metadata is never inferred.
 iptc=IptcImagePlugin.getiptcinfo(im) or {};keywords=iptc.get((2,25),[])
 if not isinstance(keywords,list):keywords=[keywords]
 for word in keywords:
  name=word.decode('utf-8',errors='replace') if isinstance(word,bytes) else str(word)
  if unicodedata.normalize('NFC',name).lower() in known:data['people'].append(name)
 data.update(_embedded_location(im,exif))
 return data
