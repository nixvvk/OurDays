"""Check the staged TV launcher and hosted controls on two local origins."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import html
import json
import os
from pathlib import Path
import re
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
unanswered = []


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
function waitFor(test) {
  document.body.dataset.step = test;
  return new Promise(resolve => {
    const timer = setInterval(() => { if (test()) { clearInterval(timer); resolve(); } }, 60);
  });
}
async function check() {
  const count = () => document.querySelectorAll('.event').length;
  const titles = () => [...document.querySelectorAll('.event h2')].map(e=>e.textContent).join(',');
  await waitFor(() => document.querySelector('.event.focus') && count() === 2);
  document.querySelector('.language').click();
  if (document.documentElement.lang !== 'uk' || !document.querySelector('#status').textContent.includes('події')) return;
  key('Enter');
  if (document.documentElement.lang !== 'en') return;
  key('ArrowDown'); key('ArrowDown');
  if (!document.querySelector('.event.focus')) return;
  key('Enter');
  if (document.querySelector('#player').hidden) return;
  key('Enter');
  if (document.querySelector('#paused').hidden) return;
  key('XF86Back');
  key('XF86Back');
  if (!document.querySelector('#player').hidden || !document.querySelector('.year.focus')) return;
  key('ArrowUp');
  for (let step = 0; step < 4; step++) key('ArrowLeft');
  if (!document.querySelector('.filter.focus')?.textContent.includes('Trips')) return;
  key('Enter');
  await waitFor(() => titles() === 'Paper Coast,Old Bay');
  document.querySelector('.mode').click(); // any selected
  key('ArrowLeft'); key('Enter'); // clear the family group
  key('ArrowDown'); key('Enter'); // select first person
  await waitFor(() => titles() === 'Paper Coast');
  key('ArrowRight'); key('Enter'); // either person
  await waitFor(() => count() === 2);
  document.querySelector('.mode').click(); // exact pair
  await waitFor(() => titles() === 'Paper Coast');
  if (document.querySelector('.count').textContent !== '1') return;
  key('ArrowDown'); key('ArrowDown'); key('Enter');
  await waitFor(() => document.querySelector('.frame.show'));
  if (!document.querySelector('.frame.show').src.endsWith('/pair.png')) return;
  key('XF86Back'); key('XF86Back');
  key('ArrowLeft'); key('Enter'); // Surprise still obeys both filters
  if (document.querySelector('#player').hidden) return;
  key('XF86Back'); key('XF86Back');
  key('ArrowRight'); key('ArrowRight');
  await waitFor(() => document.querySelector('#status').textContent.includes('No matching trips'));
  if (count() !== 0) return;
  document.querySelector('.reset').click();
  await waitFor(() => titles() === 'Old Bay');
  document.querySelector('.view').click();
  await waitFor(() => titles() === 'At home,Paper Coast');
  key('ArrowLeft'); key('Enter'); // first tool is Refresh
  await waitFor(() => titles() === 'New day,Paper Coast');
  document.querySelector('.group').click();
  key('ArrowDown');
  if (document.querySelectorAll('.person').length !== 7) return;
  document.querySelectorAll('.person')[6].click();
  await waitFor(() => titles() === 'New day');
  document.dispatchEvent(new Event('visibilitychange'));
  await waitFor(() => titles() === 'Updated day' && document.querySelector('[data-show]'));
  const screenSaver = [];
  window.webapis = {appcommon:{
    AppCommonScreenSaverState:{SCREEN_SAVER_OFF:'off',SCREEN_SAVER_ON:'on'},
    setScreenSaver:state => screenSaver.push(state)
  }};
  key('ArrowUp');
  if (!document.querySelector('[data-show].focus')) return;
  key('Enter');
  await waitFor(() => document.querySelector('.highlight-player[open]'));
  key('Enter'); key('ArrowRight');
  if (!document.querySelector('.hl-frame:last-child img')?.src.endsWith('/pair.png')) return;
  key('MediaPause'); key('MediaPause');
  if (document.querySelector('[data-play="toggle"]').textContent !== 'Play') return;
  key('MediaPlay'); key('MediaPlay');
  if (document.querySelector('[data-play="toggle"]').textContent !== 'Pause') return;
  document.dispatchEvent(new KeyboardEvent('keydown', {keyCode:38, bubbles:true}));
  if (!document.querySelector('[data-play="loop"][aria-pressed="true"]')) return;
  key('ArrowDown');
  if (document.querySelector('.hl-frame:last-child img')) return;
  key('XF86Back');
  if (document.querySelector('.highlight-player') || !document.querySelector('[data-show].focus')) return;
  if (screenSaver.join() !== 'off,on') return;
  key('MediaPlayPause');
  await waitFor(() => document.querySelector('[data-play="loop"][aria-pressed="true"]'));
  key('XF86Back'); key('ArrowDown');
  if (!document.querySelector('.event.focus')) return;
  if (screenSaver.join() !== 'off,on,off,on') return;
  key('XF86Back'); key('ArrowUp'); key('ArrowDown');
  if (document.querySelectorAll('.person[aria-pressed=true]').length !== 1) return;
  document.body.dataset.test = 'tv-pass';
}
check();
</script></body>"""


class Album(BaseHTTPRequestHandler):
    revision = 0
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        if self.path == '/offline':
            # Drop the request to reproduce a failed network probe, not an HTTP error.
            self.close_connection = True
            return
        if self.path != '/tv.html':
            return self.send_error(404)
        results.append('probe')
        respond(self, '')

    def do_GET(self):
        if self.path == '/tv.html':
            results.append('page')
            page = (view / 'tv.html').read_text(encoding='utf-8')
            respond(self, page.replace('</body>', CONTROLS))
        elif self.path == '/api/settings':
            Album.revision += 1
            names = ['Anna', 'Ben', 'Mia', 'Leo', 'Zoe']
            if Album.revision > 1:
                names += ['Sam', 'Pip']
            send_json(self, dict(site=dict(sourceLanguage='en', title={'en': 'Test'}, caption={'en': 'Day'}),
                                 members=[dict(id=n.lower(), name={'en': n}, aliases=[n, n+' Jr']) for n in names]))
        elif self.path == '/api/library':
            send_json(self, {'years': [dict(year='2026', photos=3, events=2, url='/year'),
                                       dict(year='2025', photos=1, events=1, url='/older')]})
        elif self.path.startswith('/api/on-this-day?date='):
            send_json(self, {'near': False, 'events': []})
        elif self.path == '/api/album-edits':
            send_json(self, {'edits': {}})
        elif self.path in ['/year', '/older']:
            a, b, c = ['Anna', 'Ben', 'Mia']
            def picture(name, people):
                return dict(id=name, date='2026-09-05', people=people, src='/'+name+'.png')
            home = dict(id='home', kind='day', title='At home', start='2026-09-06', photos=[picture('art', [a])])
            if Album.revision > 1:
                home.update(title='New day' if Album.revision == 2 else 'Updated day',
                            photos=[picture('art', ['Pip Jr'])])
            trip = dict(id='paper', kind='trip', cover='art', title='Paper Coast', start='2026-09-05',
                        photos=[picture('art', [a, b, c]), picture('pair', [a, b])])
            old = dict(id='past', kind='trip', title='Old Bay', start='2025-05-10', photos=[picture('art', [b])])
            send_json(self, {'events': [home, trip] if self.path == '/year' else [old]})
        elif self.path == '/api/highlights?watch=1':
            shows = [dict(id='paper', title='Our show', titleUk='Наша добірка', coverThumb='/art.png',
                          seconds=13, itemCount=1, tracks=[])] if Album.revision >= 3 else []
            send_json(self, dict(highlights=shows))
        elif self.path == '/api/highlights/paper':
            send_json(self, dict(id='paper', title='Our show', tracks=[], yearCards=True, zoom=True,
                                 items=[dict(photo='one', year='2021', full='/pair.png')],
                                 timing=dict(title=3, year=2, end=3, photo=5, crossfade=0.8)))
        elif self.path in ['/highlight-film.js', '/highlight-player.js', '/highlight-player.css', '/tv.css', '/theme-tv.css', '/tv.js', '/site-settings.js', '/locale-data.js', '/family-filter.js', '/album-core.js', '/on-this-day.js', '/album-video.js', '/tv-video.js']:
            mime = 'text/css' if self.path.endswith('.css') else 'application/javascript'
            respond(self, (view / self.path[1:]).read_bytes(), mime)
        elif self.path == '/api/settings.js':
            respond(self, '', 'application/javascript')
        elif self.path in ['/favicon.ico', '/favicon.svg']:
            respond(self, (view / self.path[1:]).read_bytes(), 'image/svg+xml' if self.path.endswith('.svg') else 'image/x-icon')
        elif self.path in ['/art.png', '/pair.png']:
            respond(self, (widget_dir / 'icon.png').read_bytes(), 'image/png')
        else:
            if self.path != '/favicon.ico':
                unanswered.append(self.path)
            self.send_error(404)


class Widget(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/check-style.js':
            return respond(self, """
                const title = document.querySelector('#message');
                const style = getComputedStyle(title);
                if (title.offsetHeight && style.color === 'rgb(255, 250, 240)' &&
                    getComputedStyle(document.body).backgroundImage !== 'none') {
                    document.body.dataset.test = 'visible';
                }
            """, 'application/javascript')
        if self.path not in ['/launch.css', '/icon.png', '/launch.js', '/index.html', '/offline.html']:
            return self.send_error(404)
        file = widget_dir / ('index.html' if self.path == '/offline.html' else self.path[1:])
        data = file.read_bytes()
        if file.suffix == '.html':
            data = data.replace(b'https://paper.local', origin.encode())
        if self.path == '/offline.html':
            data = data.replace(b'/tv.html"', b'/offline"').replace(
                b'</body>', b'<script src="check-style.js"></script></body>')
        mime = {'.css': 'text/css', '.js': 'application/javascript', '.png': 'image/png', '.html': 'text/html'}
        respond(self, data, mime[file.suffix])


with tempfile.TemporaryDirectory() as work, listen(Album) as album, listen(Widget) as widget:
    widget_dir = stage(checkout / 'tv', 'https://paper.local', Path(work))
    origin = 'http://127.0.0.1:%d' % album.server_port
    try:
        def render(path):
            return subprocess.run(
                [chrome, '--headless', '--user-data-dir=' + str(Path(work) / 'profile'),
                 '--disable-background-networking', '--no-first-run', '--disable-sync',
                 '--no-default-browser-check', '--disable-extensions', '--virtual-time-budget=10000',
                 '--dump-dom', f'http://127.0.0.1:{widget.server_port}/{path}'],
                capture_output=True, timeout=25, check=True).stdout

        offline = render('offline.html')
        if b'data-test="visible"' not in offline or b'Press OK to retry' not in offline:
            raise RuntimeError('The offline screen must display a styled, readable retry message.')
        print('The launcher displays a visible retry message when the album cannot be reached.')
        page = render('index.html')
        if results != ['probe', 'page'] or b'data-test="tv-pass"' not in page:
            step = re.search(r'data-step="([^"]*)"', page.decode())
            raise RuntimeError('The TV page stopped at or after this step: %s. The made-up album has no answer for: %s' % (
                html.unescape(step[1]) if step else 'none, it did not start', ', '.join(unanswered) or 'nothing'))
        if unanswered:
            raise RuntimeError('The TV page asks for something that the made-up album does not have: ' + ', '.join(unanswered))
        print('TV navigation, Trips, people, exact matches, playback, highlights, looping, Surprise, reset, Refresh and resume passed.')
    finally:
        widget.shutdown()
        album.shutdown()
