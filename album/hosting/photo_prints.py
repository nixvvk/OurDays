"""Image fingerprints, perceptual similarity, rendering checks, sharpness and the 9-band hash index.
No database, no server, no other module of the album, so every module may use them."""
import hashlib, io, math, threading
from PIL import Image, ImageFilter, ImageOps, ImageStat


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

def similarity(a,b,*,max_hash_distance=MATCH_BITS,max_colour_rms=24):
 if abs(math.log(a['ratio']/b['ratio']))>.06:return None
 distance=(int(a['hash'],16)^int(b['hash'],16)).bit_count()
 if distance>max_hash_distance:return None
 rms=math.sqrt(sum((x-y)**2 for x,y in zip(a['rgb'],b['rgb']))/768)
 return distance+rms/8 if rms<max_colour_rms else None

def sharpness(path):
 """How much fine detail a picture holds, measured on a copy reduced to 640 px so frames of different sizes compare. Higher is sharper."""
 with Image.open(path) as im:
  gray=ImageOps.exif_transpose(im).convert('L');gray.thumbnail((640,640))
  return round(ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).var[0],2)
