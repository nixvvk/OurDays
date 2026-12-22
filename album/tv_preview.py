"""Try the TV view on this computer: serves dist/ and reads album data from the home server.
Read-only: only GET requests for album data, photos and approved highlights are passed on; nothing is changed.
Usage: python3 tv_preview.py   then open http://127.0.0.1:8769/tv.html and use the arrow keys.
The album pages can be previewed the same way: http://127.0.0.1:8769/index.html or /uk.html (browse only).
To open it from another device at home (a TV): HOST=0.0.0.0 python3 tv_preview.py, then http://<this computer's IP>:8769/tv.html.
Home network only; stop it when done."""
import os,re,shutil,urllib.request,urllib.error
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).parent
import album_config
PASS=re.compile(
 r'/(?:api/library(?:/year/(?:[0-9]{4}|unknown)|/trips)?|api/settings(?:\.js)?|api/album-edits|api/health'
 r'|api/on-this-day|api/highlights(?:/[a-f0-9]{16}(?:/audio/[a-f0-9]{32}|/video)?)?'
 r'|api/upload-media/[A-Za-z0-9_-]+/(?:full|preview|thumb|play)|media/[a-f0-9-]+\.jpg)')
PAGES={'/index.html','/uk.html'}
class Preview(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'dist'),**kwargs)
 def do_GET(self):
  path=self.path.split('?',1)[0]
  if path in PAGES:
   # The build marks album pages as browse-only; do the same here so they load data from the server.
   body=(ROOT/'dist'/path[1:]).read_text(encoding='utf-8').replace('<html lang=','<html data-read-only="true" lang=',1).encode()
   self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body);return
  if not PASS.fullmatch(path):return super().do_GET()
  if path=='/api/highlights' and re.fullmatch(r'/api/highlights[?](?:watch=1|after=[a-f0-9]{24})',self.path):
   path=self.path
  if re.fullmatch(r'/api/on-this-day[?]date=[0-9-]{10}',self.path):path=self.path
  request=urllib.request.Request(self.server.album_url+path)
  # Forward only a media range. The album decides what the family can still see on every read.
  if ('/audio/' in path or path.endswith('/play')) and self.headers.get('Range'):
   request.add_header('Range',self.headers['Range'])
  try:response=urllib.request.urlopen(request,timeout=20)
  except urllib.error.HTTPError as error:
   if error.code!=416:
    error.close()
    return self.send_error(error.code)
   response=error
  except OSError:return self.send_error(502,'Home server not reachable')
  with response:
   self.send_response(response.status)
   for header in ('Content-Type','Content-Length','Content-Range','Accept-Ranges','Content-Disposition'):
    if header in response.headers:self.send_header(header,response.headers[header])
   self.send_header('Cache-Control','private, no-store')
   self.end_headers()
   try:shutil.copyfileobj(response,self.wfile)
   except (ConnectionError,TimeoutError):self.close_connection=True
 def log_message(self,*args):pass
if __name__=='__main__':
 port=int(os.environ.get('PORT','8769'));host=os.environ.get('HOST','127.0.0.1')
 album_url=(os.environ.get('ALBUM_SITE') or album_config.load().server_url).rstrip('/')
 print(f'TV preview: http://{host}:{port}/tv.html (album data from {album_url})')
 with ThreadingHTTPServer((host,port),Preview) as server:
  server.album_url=album_url
  server.serve_forever()
