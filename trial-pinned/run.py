import json,os,socket,subprocess,sys,time
from pathlib import Path
here=Path(__file__).parent;out=here/'s'
q=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);q.connect(('192.0.2.1',9));ip=q.getsockname()[0];q.close()
p=subprocess.Popen([sys.executable,str(here/'server.py'),'0.0.0.0',str(out),'300'])
for _ in range(100):
 if (out/'info.json').exists() and (out/'info.json').stat().st_size:break
 time.sleep(.2)
for name,host in (('home address',ip),('computer name',socket.gethostname())):
 print('==',name,flush=True);subprocess.run([*sys.argv[1:],host,str(out/'info.json')],timeout=200)
p.terminate()
