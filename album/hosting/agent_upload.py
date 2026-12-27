#!/usr/bin/env python3
"""Upload a family export from this computer to the home album. Standard library only.
First stage: python3 agent_upload.py upload /path/to/exported/photos
After reviewing the generated plan: python3 agent_upload.py publish /path/to/plan.json
"""
import argparse,os,hashlib,json,time,urllib.request,urllib.error,urllib.parse,http.client,socket,ssl
from pathlib import Path
# Where the home album is, and every name it answers to. The copy published on the album site carries the family's own
# values (written by the site build from the family settings); in a checkout they are read from config/family.json,
# or from the example family when that file does not exist yet.
SERVER,HOSTS='http://album.local',{'album.local'}
UPLOAD_TEXT=None
_here=Path(__file__).resolve().parent
if UPLOAD_TEXT is None and _here.name=='hosting' and (_here.parent/'album_config.py').is_file():
 UPLOAD_TEXT=json.loads((_here.parent/'locales/upload-helper.json').read_text(encoding='utf-8'))
 try:
  _c=_here.parent/'config'
  _s=json.loads((_c/'family.json' if (_c/'family.json').is_file() else _c/'family.example.json').read_text(encoding='utf-8'))['server']
  SERVER=_s['url'];HOSTS={urllib.parse.urlsplit(SERVER).hostname,_s.get('host','').split(':')[0],*_s.get('otherHosts',[])}-{''}
 except (OSError,KeyError,ValueError):pass
FORMATS={'.jpg','.jpeg','.png','.heic','.heif','.webp'}

def signature(content):
 if content[:2]!=b'\xff\xd8':return hashlib.sha256(content).hexdigest()
 chunks=[content[:2]];i=2
 try:
  while i<len(content):
   if content[i]!=255:raise ValueError()
   begin=i
   while content[i]==255:i+=1
   marker=content[i];i+=1
   if marker in (0xDA,0xD9):chunks.append(content[begin:]);break
   if marker==1 or 0xD0<=marker<=0xD7:chunks.append(content[begin:i]);continue
   length=int.from_bytes(content[i:i+2],'big');end=i+length
   if length<2 or end>len(content):raise ValueError()
   if not (0xE0<=marker<=0xEF or marker==0xFE):chunks.append(content[begin:end])
   i=end
  return hashlib.sha256(b''.join(chunks)).hexdigest()
 except (IndexError,ValueError):return hashlib.sha256(content).hexdigest()

class HomeHTTPConnection(http.client.HTTPConnection):
 def connect(self):
  # The home nginx is on IPv4; some .local records also advertise unreachable IPv6.
  address=socket.gethostbyname(self.host)
  self.sock=socket.create_connection((address,self.port),self.timeout,self.source_address)

class HomeHTTPHandler(urllib.request.HTTPHandler):
 def http_open(self,request):return self.do_open(HomeHTTPConnection,request)

class HomeHTTPSConnection(http.client.HTTPSConnection):
 def __init__(self,*args,**kwargs):
  super().__init__(*args,**kwargs)
  # Resolve IPv4 for the TCP connection; HTTPSConnection retains hostname/SNI validation.
  self._create_connection=lambda address,timeout,source_address: socket.create_connection((socket.gethostbyname(address[0]),address[1]),timeout,source_address)

class HomeHTTPSHandler(urllib.request.HTTPSHandler):
 def https_open(self,request):return self.do_open(HomeHTTPSConnection,request,context=self._context)

def hint(english):
 language=next((os.environ[k] for k in ('LANGUAGE','LC_ALL','LC_MESSAGES','LANG') if os.environ.get(k)),'en')
 if UPLOAD_TEXT and language.lower().startswith('uk'):return UPLOAD_TEXT.get(english,english)
 return english

class UploadChoiceError(ValueError):
 pass

class Client:
 def __init__(self,url,ca_file=None):
  invalid=hint('Give the address of the home album. Check --server against the upload guide.')
  try:
   parsed=urllib.parse.urlsplit(url)
   port=parsed.port
  except ValueError:raise UploadChoiceError(invalid) from None
  if parsed.scheme not in {'http','https'} or parsed.hostname not in HOSTS|{'127.0.0.1','localhost'} or parsed.path not in ('','/') or parsed.username or parsed.query or parsed.fragment or port==0:raise UploadChoiceError(invalid)
  self.url=url.rstrip('/');self.ca_file=str(Path(ca_file).resolve()) if ca_file else None
  context=ssl.create_default_context(cafile=self.ca_file)
  self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),HomeHTTPHandler(),HomeHTTPSHandler(context=context))
 def request(self,path,payload=None,body=None,headers=None):
  headers=headers or {}
  if payload is not None:body=json.dumps(payload,ensure_ascii=False).encode();headers['Content-Type']='application/json'
  req=urllib.request.Request(self.url+path,data=body,headers=headers)
  try:
   with self.opener.open(req,timeout=90) as r:return json.load(r)
  except urllib.error.HTTPError as e:
   with e:
    raw=e.read()
    try:
     answer=json.loads(raw);message=answer.get('error',str(e))
     # The trip rule names the photos it refused: 'home' = taken at home, 'nobody' = shows nobody who travelled.
     if answer.get('tripDoubt'):message+='. Photos: '+', '.join(f'{k} ({v})' for k,v in answer['tripDoubt'].items())
    except ValueError:message=str(e)
   raise RuntimeError(message) from None
  except (OSError,http.client.HTTPException):
   if __name__!='__main__':raise  # callers can still inspect the original TLS or connection error
   raise SystemExit(hint('Cannot connect to {}. Check the address and port for upload --server.').format(self.url)) from None

def save(path,data):
 tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');tmp.replace(path)

def upload(client,root,state_path):
 root=root.resolve();state_path=state_path or root.parent/'family-upload-state.json'
 state=json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {'server':client.url,'root':str(root),'jobs':[]}
 if state['server']!=client.url or state['root']!=str(root):raise UploadChoiceError(hint('This log belongs to a different folder or album. Check --server and choose the matching --state file.'))
 state['caFile']=client.ca_file
 status=client.request('/api/uploads/status')
 if not status['enabled']:raise RuntimeError('Document checks are not enabled')
 owners={}
 for m in client.request('/api/settings')['members']:
  for alias in (m['id'],*m.get('aliases',[]),*(m.get('name',{}).values() if isinstance(m.get('name'),dict) else [m.get('name','')])):
   if alias:owners.setdefault(str(alias).casefold(),set()).add(m['id'])
 member_map={key:next(iter(ids)) for key,ids in owners.items() if len(ids)==1}
 files={};unlabelled=[]
 for path in sorted(root.rglob('*')):
  if path.is_symlink() or not path.is_file() or path.suffix.lower() not in FORMATS:continue
  member=next((member_map[x.casefold()] for x in path.relative_to(root).parts[:-1] if x.casefold() in member_map),None)
  if not member:unlabelled.append(str(path.relative_to(root)));continue
  if path.stat().st_size>status['maxFileBytes']:raise ValueError('File is larger than 40 MB: '+str(path))
  sig=signature(path.read_bytes());entry=files.setdefault(sig,{'file':str(path),'members':[],'signature':sig})
  if member not in entry['members']:entry['members'].append(member)
 known={f['signature']:f for j in state['jobs'] for f in j['files']}
 for sig,f in files.items():
  if sig in known:known[sig]['members']=sorted(set(known[sig]['members'])|set(f['members']))
 new=[f for sig,f in files.items() if sig not in known]
 for offset in range(0,len(new),status['maxBatch']):
  b=client.request('/api/uploads/batches',{'title':'Photo archive · batch '+str(len(state['jobs'])+1),'place':'','notes':'','kind':'day','target':''})
  state['jobs'].append({'batch':b['id'],'files':new[offset:offset+status['maxBatch']]});save(state_path,state)
 print(f'Unique export files: {len(files)}. Without a family folder: {len(unlabelled)}.',flush=True)
 state['unlabelled']=unlabelled;save(state_path,state)
 for job in state['jobs']:
  if job.get('published'):continue
  bpath='/api/uploads/batches/'+job['batch']
  if client.request(bpath)['published']:job['published']=True;save(state_path,state);continue
  for index,f in enumerate(job['files']):
   if f.get('id'):continue
   path=Path(f['file']);content=path.read_bytes()
   if signature(content)!=f['signature']:raise ValueError('File changed after preparation: '+str(path))
   answer=client.request(bpath+'/files',body=content,headers={'Content-Type':'application/octet-stream','X-Upload-Id':f['signature'],'X-File-Name':urllib.parse.quote(path.name)})
   f['id']=answer['id'];save(state_path,state);print(f'Sent {index+1}/{len(job["files"])} in batch {job["batch"][:8]}',flush=True)
  started=time.monotonic()
  while True:
   batch=client.request(bpath);pending=sum(p['status'] in ('queued','processing') for p in batch['files'])
   if not pending:break
   print(f'Being checked: {pending}. The archive is saved on the server.',flush=True)
   if time.monotonic()-started>3600:raise RuntimeError('Checks are still running. Run the same command later: files already sent are not sent again.')
   time.sleep(10)
  proposed=client.request(bpath+'/plan');lookup={f['id']:f for f in job['files']};ready=[]
  for p in batch['files']:
   if p['status']=='ready' and p.get('date'):
    ready.append({'id':p['id'],'date':p['date'],'members':lookup[p['id']]['members'],'notDocument':False,'differentPhoto':False,'onTrip':False})
  plan={'server':client.url,'caFile':client.ca_file,'batch':job['batch'],'approved':False,'photos':ready,'groups':proposed['groups'],
   'review':proposed['unresolved'],'notice':'Review the family tags, events and preview. approved=true means the plan has been reviewed. Documents and similar frames are not included.'}
  plan_path=state_path.parent/('family-upload-plan-'+job['batch']+'.json')
  if not plan_path.exists():save(plan_path,plan)
  print('Plan to review: '+str(plan_path),flush=True)
 print('Transfer finished. Publishing is a separate step after the plans are reviewed.',flush=True)

def publish(path):
 plan=json.loads(path.read_text(encoding='utf-8'))
 if plan.get('approved') is not True:raise ValueError('Review the plan first and set approved: true')
 client=Client(plan['server'],plan.get('caFile'));result=client.request('/api/uploads/batches/'+plan['batch']+'/publish',{'photos':plan['photos'],'groups':plan['groups']})
 save(path.with_suffix('.result.json'),result);print(json.dumps(result,ensure_ascii=False))

if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
 up=sub.add_parser('upload');up.add_argument('folder',type=Path);up.add_argument('--server',default=SERVER);up.add_argument('--state',type=Path);up.add_argument('--ca-file',type=Path,help='Trusted home CA certificate for HTTPS (verification stays enabled)')
 pub=sub.add_parser('publish');pub.add_argument('plan',type=Path)
 args=parser.parse_args()
 try:
  if args.command=='upload':upload(Client(args.server,args.ca_file),args.folder,args.state)
  else:publish(args.plan)
 except UploadChoiceError as error:raise SystemExit(str(error)) from None
