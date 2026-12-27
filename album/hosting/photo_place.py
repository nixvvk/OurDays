"""Where a picture says it was taken: a complete pair of coordinates from its own EXIF or XMP data."""
import math

def located(photo):
 return (all(type(photo.get(k)) in (int,float) and abs(photo[k])<=limit for k,limit in (('lat',90),('lon',180)))
         and (photo['lat']!=0 or photo['lon']!=0))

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
