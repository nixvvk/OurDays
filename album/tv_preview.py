"""Try the TV view on this computer: serves dist/ and reads album data from the home server.
Read-only: only GET requests for album data and photos are passed on; nothing is changed.
Usage: python3 tv_preview.py   then open http://127.0.0.1:8769/tv.html and use the arrow keys.
The album pages can be previewed the same way: http://127.0.0.1:8769/index.html or /uk.html (browse only).
To open it from another device at home (a TV): HOST=0.0.0.0 python3 tv_preview.py, then http://<this computer's IP>:8769/tv.html.
Home network only; stop it when done."""
import os,re,urllib.request,urllib.error
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).parent
import album_config
SERVER=os.environ.get('ALBUM_SITE') or album_config.load().server_url
PASS=re.compile(r'^/(api/library(/year/[0-9]{4})?|api/settings(\.js)?|api/album-edits|api/health|api/upload-media/[A-Za-z0-9_-]+/(full|preview|thumb)|media/[a-f0-9-]+\.jpg)$')
PAGES={'/index.html','/uk.html'}
class Preview(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'dist'),**kwargs)
 def do_GET(self):
  path=self.path.split('?',1)[0]
  if path in PAGES:
   # The build marks album pages as browse-only; do the same here so they load data from the server.
   body=(ROOT/'dist'/path[1:]).read_text(encoding='utf-8').replace('<html lang=','<html data-read-only="true" lang=',1).encode()
   self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
  if not PASS.match(path):return super().do_GET()
  try:
   with urllib.request.urlopen(SERVER+path,timeout=20) as r:body=r.read();kind=r.headers.get('Content-Type','application/octet-stream')
  except urllib.error.HTTPError as e:return self.send_error(e.code)
  except OSError:return self.send_error(502,'Home server not reachable')
  self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
 def log_message(self,*args):pass
if __name__=='__main__':
 port=int(os.environ.get('PORT','8769'));host=os.environ.get('HOST','127.0.0.1')
 print(f'TV preview: http://{host}:{port}/tv.html (album data from {SERVER})')
 ThreadingHTTPServer((host,port),Preview).serve_forever()
