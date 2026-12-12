"""Check the staged TV launcher and hosted controls on two local origins."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
checkout = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT
view = checkout / 'album' / 'dist'
stage = runpy.run_path(str(ROOT / 'scripts/stage-tv.py'))['stage']
chrome = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
results = []


def respond(request, data, mime='text/html'):
    body = data.encode() if isinstance(data, str) else data
    request.send_response(200)
    request.send_header('Content-Type', mime)
    request.send_header('Content-Length', str(len(body)))
    request.end_headers()
    if request.command == 'GET':
        request.wfile.write(body)


def send_json(request, item):
    respond(request, json.dumps(item), 'application/json')


def listen(handler):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


CONTROLS = """<script>
function key(k) { document.dispatchEvent(new KeyboardEvent('keydown', {key:k, bubbles:true})); }
const timer = setInterval(() => {
  if (!document.querySelector('.year.focus') || !document.querySelector('.event')) return;
  clearInterval(timer);
  key('ArrowDown');
  if (!document.querySelector('.event.focus')) return;
  key('Enter');
  if (document.querySelector('#player').hidden) return;
  key('Enter');
  if (document.querySelector('#paused').hidden) return;
  key('XF86Back');
  key('XF86Back');
  if (document.querySelector('#player').hidden && document.querySelector('.year.focus')) {
    document.body.dataset.test = 'tv-pass';
  }
}, 80);
</script></body>"""


class Album(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        if self.path != '/tv.html':
            return self.send_error(404)
        results.append('probe')
        respond(self, '')

    def do_GET(self):
        if self.path == '/tv.html':
            results.append('page')
            page = (view / 'tv.html').read_text()
            respond(self, page.replace('</body>', CONTROLS))
        elif self.path == '/api/library':
            send_json(self, {'years': [dict(year='2026', photos=1, events=1, url='/year')]})
        elif self.path == '/api/album-edits':
            send_json(self, {'edits': {}})
        elif self.path == '/year':
            picture = dict(id='art', date='2026-09-05', src='/art.png')
            event = dict(id='paper', cover='art', title='Paper Coast', start='2026-09-05',
                         end='2026-09-05', photos=[picture])
            send_json(self, {'events': [event]})
        elif self.path in ['/tv.css', '/tv.js', '/site-settings.js', '/locale-data.js']:
            mime = 'text/css' if self.path.endswith('.css') else 'application/javascript'
            respond(self, (view / self.path[1:]).read_bytes(), mime)
        elif self.path == '/api/settings.js':
            respond(self, '', 'application/javascript')
        elif self.path == '/art.png':
            respond(self, (widget_dir / 'icon.png').read_bytes(), 'image/png')
        else:
            self.send_error(404)


class Widget(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path not in ['/destination.js', '/launch.js', '/index.html']:
            return self.send_error(404)
        data = (widget_dir / self.path[1:]).read_bytes().replace(b'https://paper.local', origin.encode())
        respond(self, data, 'application/javascript' if self.path.endswith('js') else 'text/html')


with tempfile.TemporaryDirectory() as work, listen(Album) as album, listen(Widget) as widget:
    widget_dir = stage(checkout / 'tv', 'https://paper.local', Path(work))
    origin = 'http://127.0.0.1:%d' % album.server_port
    try:
        proc = subprocess.run([chrome, '--headless', '--user-data-dir=' + str(Path(work) / 'profile'),
                               '--disable-background-networking', '--no-first-run', '--disable-sync',
                               '--no-default-browser-check', '--disable-extensions', '--virtual-time-budget=5000',
                               '--dump-dom', 'http://127.0.0.1:%d/index.html' % widget.server_port],
                              capture_output=True, timeout=25, check=True)
        if results != ['probe', 'page'] or b'data-test="tv-pass"' not in proc.stdout:
            raise RuntimeError('TV launch or remote test failed after %d requests' % len(results))
        print('TV launch, arrow navigation, OK, pause and Back passed with a fictional event.')
    finally:
        widget.shutdown()
        album.shutdown()
