"""Trial only: one self-signed P-256 certificate with nothing but the standard library."""
import base64,hashlib,secrets,datetime,sys
P=2**256-2**224+2**192+2**96-1;N=0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G=(0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
def add(a,b):
 if a is None:return b
 if b is None:return a
 if a[0]==b[0] and (a[1]+b[1])%P==0:return None
 s=(3*a[0]*a[0]-3)*pow(2*a[1],-1,P)%P if a==b else (b[1]-a[1])*pow(b[0]-a[0],-1,P)%P
 x=(s*s-a[0]-b[0])%P
 return x,(s*(a[0]-x)-a[1])%P
def mul(k,p=G):
 r=None
 while k:
  if k&1:r=add(r,p)
  p=add(p,p);k>>=1
 return r
def tlv(t,b):
 n=len(b);l=bytes([n]) if n<128 else (lambda x:bytes([128+len(x)])+x)(n.to_bytes((n.bit_length()+7)//8,'big'))
 return bytes([t])+l+b
def seq(*a):return tlv(48,b''.join(a))
def num(n):return tlv(2,n.to_bytes(n.bit_length()//8+1,'big'))
def oid(s):
 a=[int(x) for x in s.split('.')];o=bytes([a[0]*40+a[1]])
 for v in a[2:]:
  c=[v&127]
  while v>127:v>>=7;c.append(v&127|128)
  o+=bytes(c[::-1])
 return tlv(6,o)
def make(years=20,name='Our Days album'):
 d=1+secrets.randbelow(N-1);q=mul(d);raw=b'\4'+q[0].to_bytes(32,'big')+q[1].to_bytes(32,'big')
 alg=seq(oid('1.2.840.10045.4.3.2'));who=seq(tlv(49,seq(oid('2.5.4.3'),tlv(12,name.encode()))))
 now=datetime.datetime.now(datetime.timezone.utc);t=lambda x:tlv(23,x.strftime('%y%m%d%H%M%SZ').encode())
 ext=lambda o,crit,v:seq(oid(o),*([tlv(1,b'\xff')] if crit else []),tlv(4,v))
 exts=tlv(0xa3,seq(ext('2.5.29.19',True,seq()),ext('2.5.29.15',True,tlv(3,b'\7\x80')),ext('2.5.29.37',False,seq(oid('1.3.6.1.5.5.7.3.1'))),ext('2.5.29.17',False,seq(tlv(0x82,b'album.invalid')))))
 spki=seq(seq(oid('1.2.840.10045.2.1'),oid('1.2.840.10045.3.1.7')),tlv(3,b'\0'+raw))
 tbs=seq(tlv(0xa0,num(2)),num(secrets.randbits(120)|1),alg,who,seq(t(now-datetime.timedelta(days=1)),t(now+datetime.timedelta(days=365*years))),who,spki,exts)
 z=int.from_bytes(hashlib.sha256(tbs).digest(),'big')
 while True:
  k=1+secrets.randbelow(N-1);r=mul(k)[0]%N;s=pow(k,-1,N)*(z+r*d)%N
  if r and s:break
 der=seq(tbs,alg,tlv(3,b'\0'+seq(num(r),num(s))))
 key=seq(num(1),tlv(4,d.to_bytes(32,'big')),tlv(0xa0,oid('1.2.840.10045.3.1.7')),tlv(0xa1,tlv(3,b'\0'+raw)))
 pem=lambda n,b:f'-----BEGIN {n}-----\n'+base64.encodebytes(b).decode()+f'-----END {n}-----\n'
 return pem('CERTIFICATE',der),pem('EC PRIVATE KEY',key),hashlib.sha256(der).hexdigest()
