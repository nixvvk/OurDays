"""Trial only. Two HTTPS ports on one address, each with its own certificate. Prints the pins as JSON to a file."""
import json,ssl,sys,threading,time,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import cert
host,out=sys.argv[1],Path(sys.argv[2]);out.mkdir(exist_ok=True)
class H(BaseHTTPRequestHandler):
 protocol_version='HTTP/1.1'
 def go(self,n=0):
  if self.path=='/away':self.send_response(302);self.send_header('Location','/x')
  else:self.send_response(200)
  b=json.dumps({'got':n,'tls':self.connection.version(),'key':self.headers.get('Authorization','')=='Bearer trial'}).encode()
  self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):self.go()
 def do_POST(self):
  n=left=int(self.headers['Content-Length'])
  while left:left-=len(self.rfile.read(min(left,1<<20)))
  self.go(n)
 def log_message(self,*a):pass
class S(ThreadingHTTPServer):
 daemon_threads=True
 def handle_error(self,r,a):print('server saw',type(sys.exception()).__name__ if hasattr(sys,'exception') else '',str(sys.exc_info()[1])[:90],flush=True)
 def finish_request(self,r,a):
  c=self.ctx.wrap_socket(r,server_side=True);self.RequestHandlerClass(c,a,self);c.close()
info={}
for i,name in enumerate(('album','other')):
 t=time.time();c,k,pin=cert.make();ms=round((time.time()-t)*1000,1)
 f=out/(name+'.pem');f.touch(0o600);f.write_text(k+c)
 ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.load_cert_chain(f)
 s=S((host,0),H);s.ctx=ctx;threading.Thread(target=s.serve_forever,daemon=True).start()
 info[name]={'port':s.server_port,'pin':pin,'ms':ms}
(out/'info.json').write_text(json.dumps(info));print('certificate made in',info['album']['ms'],'ms',ssl.OPENSSL_VERSION,flush=True)
time.sleep(int(sys.argv[3]) if len(sys.argv)>3 else 600)
