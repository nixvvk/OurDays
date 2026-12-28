#!/usr/bin/env python3
"""Check the admin, album, event, and upload pages in a real headless Chrome against local_album.py.

Fails on any uncaught JavaScript error or unhandled promise rejection, any empty screen,
any horizontal overflow at 1280px or 375px, or any English sentence left on Ukrainian pages.
Exercises every menu entry, every data-tool, every tool's confirmation dialog, Family
edit/cancel/save/unsaved-leave flows, and Overview Done + backup-reminder toggle.
"""
import base64
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlparse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ALBUM = ROOT / 'album'

# Proper nouns, technical tokens, file formats, and invented family/place names allowed on UK pages.
UK_ALLOW = re.compile(
    r'\b('
    r'Our Days|Smith|English|Anna|Hanna|Ben|Mia|Mimi|Leo|Zoe|Rex|BrowserCheck|'
    r'Bristol|Porto|United Kingdom|Portugal|GeoNames|CC BY|'
    r'Apple Photos|Google Photos|Google|Windows|Mac|HTTPS|TV|'
    r'HEIC|MOV|MP4|JPEG|JPG|PNG|MP3|M4A|AAC|OGG|WAV|FLAC|FFmpeg|EXIF|'
    r'YYYY|MM|DD|OK|ID|MB|GB|KB|setup_readers|py|preview|IMG_\d+|CLIP_\d+'
    r')\b',
    re.I,
)

ERROR_HOOK = """
window.__pageErrors = [];
window.addEventListener('error', ev => {
  const loc = ev.filename ? ' @ ' + ev.filename + ':' + ev.lineno : '';
  window.__pageErrors.push('error: ' + (ev.message || ev.error?.message || 'unknown') + loc);
});
window.addEventListener('unhandledrejection', ev => {
  const r = ev.reason;
  window.__pageErrors.push('rejection: ' + (r?.stack || r?.message || String(r)));
});
"""


def find_chrome():
    env = os.environ.get('CHROME')
    if env:
        return env
    for name in ('google-chrome', 'chromium', 'chromium-browser'):
        found = shutil.which(name)
        if found:
            return found
    mac = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
    if Path(mac).exists():
        return mac
    raise RuntimeError('Chrome not found. Set CHROME to the browser executable.')


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class Browser:
    """Minimal stdlib Chrome DevTools Protocol client capturing Runtime exceptions."""

    def __init__(self, chrome_bin, profile_dir):
        self.cdp_port = free_port()
        self.exceptions = []
        # A home of its own: Chrome also writes beside its profile, and on a Mac without a screen that can wait for ever.
        home = Path(profile_dir) / 'home'
        home.mkdir(parents=True, exist_ok=True)
        self.proc = subprocess.Popen(
            [
                chrome_bin, '--headless=new', f'--remote-debugging-port={self.cdp_port}',
                f'--user-data-dir={profile_dir}', '--no-first-run', '--no-default-browser-check',
                '--disable-background-networking', '--disable-sync', '--disable-extensions',
                '--use-mock-keychain', '--password-store=basic', '--no-sandbox', 'about:blank',
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={**os.environ, 'HOME': str(home), 'CFFIXED_USER_HOME': str(home)},
        )
        ws_url = self._wait_ws()
        u = urlparse(ws_url)
        self.sock = socket.create_connection((u.hostname, u.port), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f'GET {u.path} HTTP/1.1\r\nHost: {u.hostname}:{u.port}\r\nUpgrade: websocket\r\n'
            f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'
        )
        self.sock.sendall(req.encode())
        resp = b''
        while b'\r\n\r\n' not in resp:
            resp += self.sock.recv(4096)
        self._buf = resp.split(b'\r\n\r\n', 1)[1]
        self._cid = 0
        self.call('Page.enable')
        self.call('Runtime.enable')
        self.call('Page.addScriptToEvaluateOnNewDocument', {'source': ERROR_HOOK})

    def _wait_ws(self):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{self.cdp_port}/json/list', timeout=1) as r:
                    tabs = json.load(r)
                    page = next((t for t in tabs if t.get('type') == 'page'), None)
                    if page:
                        return page['webSocketDebuggerUrl']
            except Exception:
                time.sleep(0.15)
        raise RuntimeError('Chrome DevTools endpoint did not start in time.')

    def _send_frame(self, text):
        payload = text.encode('utf-8')
        mask = os.urandom(4)
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.extend([0x80 | 126, n >> 8, n & 0xFF])
        else:
            header.extend([0x80 | 127, *n.to_bytes(8, 'big')])
        header.extend(mask)
        self.sock.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _need(self, k):
        while len(self._buf) < k:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise RuntimeError('Chrome WebSocket closed unexpectedly.')
            self._buf += chunk
        out, self._buf = self._buf[:k], self._buf[k:]
        return out

    def _recv_frame(self):
        while True:
            b1, b2 = self._need(2)
            op, n = b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = int.from_bytes(self._need(2), 'big')
            elif n == 127:
                n = int.from_bytes(self._need(8), 'big')
            if b2 & 0x80:
                mask = self._need(4)
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(self._need(n)))
            else:
                payload = self._need(n)
            if op == 1:
                return payload.decode('utf-8', 'replace')
            if op == 9:
                self.sock.sendall(bytes([0x8A, 0x80, 0, 0, 0, 0]))

    def call(self, method, params=None):
        self._cid += 1
        mid = self._cid
        self._send_frame(json.dumps({'id': mid, 'method': method, 'params': params or {}}))
        while True:
            msg = json.loads(self._recv_frame())
            if msg.get('method') == 'Runtime.exceptionThrown':
                det = msg.get('params', {}).get('exceptionDetails', {})
                desc = det.get('exception', {}).get('description') or det.get('text') or str(det)
                self.exceptions.append(f'Runtime.exceptionThrown: {desc}')
            if msg.get('id') == mid:
                if 'error' in msg:
                    raise RuntimeError(f'CDP {method} failed: {msg["error"]}')
                return msg.get('result', {})

    def viewport(self, width, height):
        self.call('Emulation.setDeviceMetricsOverride', {
            'width': width, 'height': height, 'deviceScaleFactor': 1, 'mobile': width < 600,
        })

    def goto(self, url, width=1280, height=900):
        self.viewport(width, height)
        self.call('Page.navigate', {'url': url})
        self.wait_until("document.readyState === 'complete'", f'load {url}', timeout=15)

    def js(self, expr):
        res = self.call('Runtime.evaluate', {'expression': expr, 'awaitPromise': True, 'returnByValue': True})
        if 'exceptionDetails' in res:
            det = res['exceptionDetails']
            desc = det.get('exception', {}).get('description') or det.get('text') or str(det)
            raise RuntimeError(f'JS evaluation error: {desc}')
        return res.get('result', {}).get('value')

    def wait_until(self, expr, what, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.js(f'Boolean({expr})'):
                return
            time.sleep(0.05)
        raise RuntimeError(f'Timed out waiting for: {what}')

    def assert_clean(self, context):
        page_errs = self.js('window.__pageErrors ? window.__pageErrors.splice(0) : []') or []
        cdp_errs, self.exceptions = self.exceptions[:], []
        all_errs = page_errs + cdp_errs
        if all_errs:
            raise RuntimeError(f'JavaScript error(s) in {context}: ' + ' | '.join(all_errs))

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def english_sentences(text):
    cleaned = UK_ALLOW.sub(' ', text or '')
    cleaned = re.sub(r'https?://\S+|/\S+|\S+\.\S+', ' ', cleaned)
    return [m.group(0) for m in re.finditer(r'\b[A-Za-z]{3,}(?:\s+[A-Za-z]{2,}){2,}\b', cleaned)]


def check_public_pages(br, origin):
    """Album page, one event (open and closed), and Upload page in EN and UK."""
    for lang, album_path, upload_path in [('en', '/', '/upload.html'), ('uk', '/uk.html', '/upload-uk.html')]:
        br.goto(origin + album_path, 1280, 900)
        br.wait_until("document.querySelectorAll('[data-event]').length > 0", f'album events ({lang})')
        info = br.js('''(() => ({
          events: document.querySelectorAll('[data-event]').length,
          overflow: document.documentElement.scrollWidth - window.innerWidth,
          text: (document.body.innerText || '').trim(),
        }))()''')
        br.assert_clean(f'album page ({lang})')
        assert info['events'] > 0 and len(info['text']) > 20, f'Empty album page ({lang})'
        assert info['overflow'] <= 2, f'Album page overflow ({lang}): {info["overflow"]}px'
        if lang == 'uk':
            en = english_sentences(info['text'])
            assert not en, f'English sentence(s) on Ukrainian album page: {en}'

        # Open first event, verify content, then close it.
        br.js("document.querySelector('[data-event]').click()")
        br.wait_until("document.querySelector('#event-dialog')?.open && document.querySelector('#event-title')?.textContent.trim().length > 0", f'open event ({lang})')
        ev_info = br.js('''(() => ({
          open: document.querySelector('#event-dialog').open,
          photos: document.querySelectorAll('#event-content img').length,
          text: (document.querySelector('#event-content')?.innerText || '').trim(),
        }))()''')
        br.assert_clean(f'open event ({lang})')
        assert ev_info['open'] and ev_info['photos'] > 0, f'Event dialog missing photos ({lang})'
        if lang == 'uk':
            en = english_sentences(ev_info['text'])
            assert not en, f'English sentence(s) in Ukrainian event dialog: {en}'

        br.js("document.querySelector('#close-event').click()")
        br.wait_until("!document.querySelector('#event-dialog')?.open", f'close event ({lang})')
        br.assert_clean(f'closed event ({lang})')

        # Upload page at desktop and phone widths.
        for w, h in ((1280, 900), (375, 812)):
            br.goto(origin + upload_path, w, h)
            br.wait_until("(document.querySelector('main')?.innerText || '').trim().length > 20", f'upload page ({lang} {w}px)')
            up = br.js('''(() => ({
              overflow: document.documentElement.scrollWidth - window.innerWidth,
              text: (document.querySelector('main')?.innerText || '').trim(),
            }))()''')
            br.assert_clean(f'upload page ({lang} {w}px)')
            assert up['overflow'] <= 2, f'Upload page overflow ({lang} {w}px): {up["overflow"]}px'
            if lang == 'uk':
                en = english_sentences(up['text'])
                assert not en, f'English sentence(s) on Ukrainian upload page ({w}px): {en}'


def sign_in_admin(br, origin, admin, password):
    br.goto(origin + '/admin.html', 1280, 900)
    br.wait_until("!document.querySelector('#admin-login')?.hidden", 'admin login form')
    br.js(f'''(() => {{
      const f = document.querySelector('#admin-login');
      if (f.elements.name) f.elements.name.value = {json.dumps(admin)};
      f.elements.password.value = {json.dumps(password)};
      f.requestSubmit();
    }})()''')
    br.wait_until("!document.querySelector('#admin-workspace')?.hidden && !document.querySelector('#care-view')?.hidden", 'admin workspace after sign-in', timeout=15)
    br.assert_clean('admin sign-in')


def wait_tool_settled(br, label):
    br.wait_until(
        "!document.querySelector('#care-view')?.hidden && document.querySelector('#care-state')?.hidden !== false",
        f'settle {label}',
        timeout=10,
    )
    # Give microtasks/async fetches a brief beat to settle and surface any rejections.
    time.sleep(0.12)
    br.assert_clean(label)


def check_current_admin_view(br, lang, width, label):
    info = br.js('''(() => {
      const rail = document.querySelector('#care-rail');
      const cur = document.querySelector('#care-view > section.current');
      const emptyBox = document.querySelector('#care-empty');
      const h2 = cur?.querySelector('h2')?.innerText?.trim() || '';
      const text = (cur?.innerText || '').trim();
      const emptyText = (!emptyBox?.hidden ? (emptyBox?.innerText || '').trim() : '');
      return {
        viewHidden: !!document.querySelector('#care-view')?.hidden,
        expanded: !!rail?.classList.contains('expanded'),
        hasCur: !!cur,
        h2,
        textLen: text.length + emptyText.length,
        overflow: document.documentElement.scrollWidth - window.innerWidth,
        fullText: text + ' ' + emptyText,
      };
    })()''')
    if info['viewHidden'] or not info['hasCur'] or not info['h2'] or info['textLen'] <= 10:
        raise RuntimeError(f'Empty admin screen at {label}: {info}')
    if info['overflow'] > 2:
        raise RuntimeError(f'Horizontal overflow ({info["overflow"]}px) at {label}')
    if info['expanded']:
        raise RuntimeError(f'Mobile menu stayed expanded at {label}')
    if lang == 'uk':
        en = english_sentences(info['fullText'])
        if en:
            raise RuntimeError(f'English sentence(s) on Ukrainian admin screen at {label}: {en}')


def walk_all_admin_views(br, origin):
    """Open every menu entry and every data-tool in EN & UK at 1280px and 390px."""
    checked_areas = 0
    checked_tools = 0
    for lang, base_path in [('en', '/admin.html'), ('uk', '/admin-uk.html')]:
        for w, h in ((1280, 900), (390, 844)):
            br.goto(origin + base_path + '#admin-overview', w, h)
            wait_tool_settled(br, f'{lang} {w}px initial overview')
            areas = br.js("[...document.querySelectorAll('#care-tools a[data-area]')].map(a => a.dataset.area)")
            tool_links = br.js(
                "[...document.querySelectorAll('#care-content [data-tool]')].map(a => [a.dataset.tool, a.getAttribute('href')])"
            )
            assert areas == ['overview', 'family', 'recognition', 'events', 'photos', 'shows', 'settings'], f'Unexpected 7-entry menu areas: {areas}'
            ov_check = br.js('''(() => ({
              openCount: document.querySelectorAll('#admin-overview .ov-open').length,
              numbersVisible: !document.querySelector('#care-numbers')?.hidden,
              statLinks: document.querySelectorAll('#ov-stats a.ov-stat').length,
              peoplePills: document.querySelectorAll('#ov-people a.ov-pill').length,
            }))()''')
            assert ov_check['openCount'] == 1, f'Expected single Open album on Overview ({lang} {w}px): {ov_check}'
            assert ov_check['numbersVisible'] and ov_check['statLinks'] >= 4 and ov_check['peoplePills'] >= 1, f'Overview numbers missing ({lang} {w}px): {ov_check}'

            for area in areas:
                if w < 600:
                    br.js("(() => { const b = document.querySelector('#care-menu'); if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); })()")
                br.js(f"document.querySelector('#care-tools a[data-area={json.dumps(area)}]').click()")
                wait_tool_settled(br, f'{lang} {w}px area:{area}')
                check_current_admin_view(br, lang, w, f'{lang} {w}px area:{area}')
                checked_areas += 1

            for tool, href in tool_links:
                # Navigate via history/openTool (or click if visible) so hidden links like people/discover are also tested.
                br.js(f'''(() => {{
                  const link = document.querySelector('#care-content [data-tool={json.dumps(tool)}]');
                  const url = new URL({json.dumps(href)}, location.href);
                  if (link && !link.hidden && link.offsetParent !== null) {{
                    link.click();
                  }} else {{
                    history.pushState(null, '', url.pathname + url.search + url.hash);
                    window.dispatchEvent(new PopStateEvent('popstate'));
                  }}
                }})()''')
                wait_tool_settled(br, f'{lang} {w}px tool:{tool}')
                check_current_admin_view(br, lang, w, f'{lang} {w}px tool:{tool}')
                if tool == 'held':
                    held_nav = br.js("({area: document.querySelector('#care-tools a[aria-current=\"page\"]')?.dataset.area, backLink: !!document.querySelector('#admin-held a[href=\"#admin-overview\"]')})")
                    assert held_nav == {'area': 'overview', 'backLink': True}, f'#admin-held menu/back check failed ({lang} {w}px): {held_nav}'
                elif tool in ('review', 'documents'):
                    rec_area = br.js("document.querySelector('#care-tools a[aria-current=\"page\"]')?.dataset.area")
                    assert rec_area == 'recognition', f'#{tool} should mark recognition ({lang} {w}px), got {rec_area}'
                checked_tools += 1
    return checked_areas, checked_tools


def check_every_tool_question(br, origin):
    """Open askAdmin() once for every tool (including tools without their own icon) and cancel it."""
    br.goto(origin + '/admin.html#admin-overview', 1280, 900)
    wait_tool_settled(br, 'questions setup')
    tool_keys = br.js("[...document.querySelectorAll('#care-content [data-tool]')].map(a => a.dataset.tool)")
    # Include stacks explicitly (askAdmin maps stacks -> series).
    if 'stacks' not in tool_keys:
        tool_keys.append('stacks')
    for tool in tool_keys:
        res = br.js(f'''(async () => {{
          const p = askAdmin({json.dumps(tool)}, 'Check question', 'Confirm', 'Check confirmation dialog.');
          const dialog = document.querySelector('#admin-confirm');
          const opened = !!dialog?.open;
          const hasIcon = !!dialog?.querySelector('.care-symbol svg');
          const section = dialog?.querySelector('#confirm-section')?.textContent?.trim() || '';
          document.querySelector('#confirm-cancel').click();
          const answer = await p;
          return {{opened, hasIcon, section, answer, closedAfter: !dialog?.open}};
        }})()''')
        br.assert_clean(f'askAdmin({tool})')
        assert res['opened'], f'askAdmin({tool}) did not open #admin-confirm'
        assert res['hasIcon'], f'askAdmin({tool}) had no icon in .care-symbol'
        assert res['section'], f'askAdmin({tool}) had empty #confirm-section'
        assert res['answer'] is False and res['closedAfter'], f'askAdmin({tool}) cancel failed: {res}'
    return len(tool_keys)


def check_family_flows(br, origin):
    """On Family: edit -> cancel, edit -> save, edit -> leave with unsaved changes (stay then discard)."""
    br.goto(origin + '/admin.html#admin-members', 375, 812)
    wait_tool_settled(br, 'family flows open')

    # 1. Edit & Cancel
    orig = br.js('''(() => {
      const card = document.querySelector('#members-list .member');
      card.querySelector('[data-member-edit]').click();
      const inp = card.querySelector('input[name="aliases"]');
      const before = inp.value;
      inp.value = before ? before + ', TempAlias' : 'TempAlias';
      inp.dispatchEvent(new Event('input', {bubbles: true}));
      return {before, barShown: !document.querySelector('#members-save-bar').hidden};
    })()''')
    br.assert_clean('family edit before cancel')
    assert orig['barShown'], 'Save/Cancel bar did not appear on Family edit'

    after_cancel = br.js('''(() => {
      document.querySelector('#members-cancel').click();
      const card = document.querySelector('#members-list .member');
      return {
        value: card.querySelector('input[name="aliases"]').value,
        barHidden: document.querySelector('#members-save-bar').hidden,
      };
    })()''')
    br.assert_clean('family cancel')
    assert after_cancel['value'] == orig['before'], f'Family Cancel did not restore value: {after_cancel}'
    assert after_cancel['barHidden'], 'Save/Cancel bar stayed visible after Cancel'

    # 2. Edit & Save
    saved_val = (orig['before'] + ', BrowserCheck') if orig['before'] else 'BrowserCheck'
    br.js(f'''(() => {{
      const card = document.querySelector('#members-list .member');
      card.querySelector('[data-member-edit]').click();
      const inp = card.querySelector('input[name="aliases"]');
      inp.value = {json.dumps(saved_val)};
      inp.dispatchEvent(new Event('input', {{bubbles: true}}));
      document.querySelector('#members-save').click();
    }})()''')
    br.wait_until("document.querySelector('#members-save-bar')?.hidden === true", 'family save complete', timeout=10)
    br.assert_clean('family save')
    err_text = br.js("document.querySelector('#members-error')?.textContent?.trim() || ''")
    assert not err_text, f'Family save error: {err_text}'

    # Reload Family and confirm the saved alias persisted.
    br.goto(origin + '/admin.html#admin-members', 375, 812)
    wait_tool_settled(br, 'family reload after save')
    persisted = br.js("document.querySelector('#members-list .member input[name=\"aliases\"]').value")
    assert 'BrowserCheck' in persisted, f'Saved Family alias did not persist: {persisted!r}'

    # 3. Leave with unsaved changes -> confirm dialog opens -> Cancel stays -> click again -> Discard leaves.
    br.js('''(() => {
      const card = document.querySelector('#members-list .member');
      card.querySelector('[data-member-edit]').click();
      const inp = card.querySelector('input[name="aliases"]');
      inp.value = inp.value + ', Unsaved';
      inp.dispatchEvent(new Event('input', {bubbles: true}));
      const menu = document.querySelector('#care-menu');
      if (menu && menu.getAttribute('aria-expanded') !== 'true') menu.click();
      document.querySelector('#care-tools a[data-area="overview"]').click();
    })()''')
    br.wait_until("document.querySelector('#admin-confirm')?.open === true", 'unsaved Family confirm dialog')
    br.assert_clean('family leave dialog open')

    # Cancel stays on Family with draft intact and URL restored to #admin-members.
    br.js("document.querySelector('#confirm-cancel').click()")
    br.wait_until("!document.querySelector('#admin-confirm')?.open && !document.querySelector('#admin-confirm')?.onclose && location.hash === '#admin-members'", 'family leave dialog cancel')
    stayed = br.js("document.querySelector('#admin-members').classList.contains('current') && !document.querySelector('#members-save-bar').hidden")
    br.assert_clean('family leave cancel')
    assert stayed, 'Cancelling discard dialog did not keep user on Family'

    # Try leaving again and confirm Discard -> navigates to Overview cleanly.
    br.js('''(() => {
      const menu = document.querySelector('#care-menu');
      if (menu && menu.getAttribute('aria-expanded') !== 'true') menu.click();
      document.querySelector('#care-tools a[data-area="overview"]').click();
    })()''')
    br.wait_until("document.querySelector('#admin-confirm')?.open === true", 'unsaved Family confirm dialog second open')
    br.js("document.querySelector('#confirm-ok').click()")
    br.wait_until("document.querySelector('#admin-overview').classList.contains('current')", 'discard Family to Overview', timeout=10)
    wait_tool_settled(br, 'overview after family discard')
    assert br.js("document.querySelector('#members-save-bar').hidden"), 'Save bar stayed visible after discarding Family changes'


def check_overview_and_backup_flows(br, origin):
    """On Overview: Done on an unreadable file, I keep another copy, and turning reminder back on in Backup."""
    br.goto(origin + '/admin.html#admin-overview', 1280, 900)
    wait_tool_settled(br, 'overview flows open')
    br.wait_until("!document.querySelector('#care-unreadable')?.hidden && !!document.querySelector('[data-backup-other-copy]')", 'overview unreadable and backup notice')
    br.assert_clean('overview initial')

    # Click Done on unreadable file.
    br.js("document.querySelector('[data-unreadable-done]').click()")
    br.wait_until("document.querySelector('#care-unreadable')?.hidden === true", 'unreadable file Done')
    br.assert_clean('overview unreadable Done')

    # Click "I keep another copy".
    br.js("document.querySelector('[data-backup-other-copy]').click()")
    br.wait_until("!document.querySelector('[data-notice=\"none\"]')", 'backup notice dismissed')
    br.assert_clean('overview I keep another copy')

    # Go to Settings -> Backup and turn backup reminder back on.
    br.js("document.querySelector('#care-tools a[data-area=\"settings\"]').click()")
    wait_tool_settled(br, 'settings area open')
    br.js("document.querySelector('#care-content [data-tool=\"backup\"]').click()")
    wait_tool_settled(br, 'backup tool open')
    br.wait_until("!document.querySelector('#backup-other-copy')?.hidden", 'backup reminder off banner')
    br.js("document.querySelector('#backup-other-copy-undo').click()")
    br.wait_until("document.querySelector('#backup-other-copy')?.hidden === true", 'backup reminder turned back on')
    br.assert_clean('backup reminder undo')

    # Return to Overview and verify the backup notice is back.
    br.js("document.querySelector('#care-tools a[data-area=\"overview\"]').click()")
    wait_tool_settled(br, 'overview after reminder restored')
    br.wait_until("!!document.querySelector('[data-notice=\"none\"]')", 'backup notice restored on overview')
    br.assert_clean('overview reminder restored')


def check_keyboard_focus_flows(br, origin, server):
    """Verify keyboard focus for 4A (Family make-code), 4B (Event Download), and 4C (Sort imports viewer + Set aside)."""
    import io
    from hosting import uploads as uploads_mod

    def press(key):
        km = {'Escape': (27, 'Escape', None), 'Enter': (13, 'Enter', '\r')}
        vk, code, txt = km[key]
        down = {'type': 'keyDown', 'key': key, 'code': code, 'windowsVirtualKeyCode': vk, 'nativeVirtualKeyCode': vk}
        if txt is not None:
            down['text'] = txt
        br.call('Input.dispatchKeyEvent', down)
        br.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': key, 'code': code, 'windowsVirtualKeyCode': vk, 'nativeVirtualKeyCode': vk})
        time.sleep(0.25)

    # 4A: Family "Make a code for a computer" keeps focus on the new code box's Cancel button.
    br.goto(origin + '/admin.html#admin-members', 1280, 900)
    wait_tool_settled(br, '4A family open')
    br.wait_until("!!document.querySelector('[data-import-slot] [data-code-new]')", '4A make-code button')
    br.js("document.querySelector('[data-import-slot] [data-code-new]').focus()")
    press('Enter')
    br.wait_until("!!document.querySelector('[data-import-slot] [data-code-end]')", '4A code box shown')
    focus_4a = br.js("document.activeElement?.hasAttribute('data-code-end') === true")
    assert focus_4a, f"4A focus dropped after Make a code: {br.js('document.activeElement?.outerHTML?.slice(0,120)')}"
    br.js("document.querySelector('[data-import-slot] [data-code-end]').click()")
    br.wait_until("!!document.querySelector('[data-import-slot] [data-code-new]')", '4A code cancelled')
    br.assert_clean('4A family make-code focus')

    # 4B: Event Download button keeps focus after downloading photos.
    br.goto(origin + '/', 1280, 900)
    br.wait_until("document.querySelectorAll('.event-card').length > 0", '4B album loaded')
    br.js("document.querySelector('.event-card').click()")
    br.wait_until("document.querySelector('#event-dialog')?.open === true && !document.querySelector('#download-event')?.hidden", '4B event dialog')
    br.js("document.querySelector('#download-event').focus()")
    press('Enter')
    br.wait_until("document.querySelector('#download-event')?.disabled === false", '4B download finished')
    focus_4b = br.js("document.activeElement?.id === 'download-event'")
    assert focus_4b, f"4B focus dropped after Download: {br.js('document.activeElement?.tagName + \"#\" + document.activeElement?.id')}"
    br.assert_clean('4B event download focus')

    # 4C: Seed two held photos (guessed date) so Sort imports has two cards to test viewer + Set aside (next card, then heading).
    from PIL import Image, ImageDraw
    store = server.uploads
    bid = store.create_import({'source': 'local-album', 'library': 'focus-4c'})['id']
    for idx, (col, box_col, ft) in enumerate([
        ((70, 120, 180), (220, 190, 60), '2026-09-03T10:00:00'),
        ((180, 110, 70), (60, 210, 140), '2026-09-04T10:00:00'),
    ]):
        im = Image.new('RGB', (320, 240), col)
        ImageDraw.Draw(im).rectangle([40 + idx * 90, 30, 140 + idx * 90, 180], fill=box_col)
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90); raw = buf.getvalue()
        hints = {**uploads_mod.clean_hints(f'focus4c-{idx}', '2026-09-05T00:00:00Z'), 'fileTime': ft}
        store.receive(bid, f'focus4c-{idx}', f'focus4c-{idx}.jpg', io.BytesIO(raw), len(raw), hints)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and any(f['status'] in ('queued', 'processing') for f in store.batch(bid)['files']):
        time.sleep(0.1)
    server.admin.import_finish(bid, {'photos': [{'id': 'focus4c-0', 'members': ['anna'], 'pet': False}, {'id': 'focus4c-1', 'members': ['anna'], 'pet': False}]})

    br.goto(origin + '/admin.html#admin-held', 1280, 900)
    wait_tool_settled(br, '4C held open')
    br.wait_until("document.querySelectorAll('#held-unsure .held-card').length >= 2", '4C two held cards')
    dup_tab = br.js("!!document.querySelector('#held-unsure .held-card a img[tabindex]')")
    assert not dup_tab, '4C held thumbnail img still has a duplicate tabindex'
    # Cmd-click on the link must not be hijacked into #photo-viewer.
    cmd_opened = br.js("""(() => {
        const a = document.querySelector('#held-unsure .held-card a');
        const ev = new MouseEvent('click', {bubbles: true, cancelable: true, metaKey: true});
        const allowed = a.dispatchEvent(ev);
        return {allowed, viewerOpen: !!document.querySelector('#photo-viewer')?.open};
    })()""")
    assert cmd_opened['allowed'] and not cmd_opened['viewerOpen'], f'4C Cmd-click blocked: {cmd_opened}'
    # Enter on <a> opens #photo-viewer, Escape returns focus to that <a>.
    br.js("const a = document.querySelector('#held-unsure .held-card a'); a.id = 'check-4c-link'; a.focus();")
    press('Enter')
    br.wait_until("document.querySelector('#photo-viewer')?.open === true", '4C photo viewer open')
    press('Escape')
    br.wait_until("!document.querySelector('#photo-viewer')?.open", '4C photo viewer closed')
    focus_4c_back = br.js("document.activeElement?.id === 'check-4c-link'")
    assert focus_4c_back, f"4C focus did not return to link after Esc: {br.js('document.activeElement?.tagName + \"#\" + document.activeElement?.id')}"
    # Set aside on card 1 moves focus to card 2 (the next card).
    next_id = br.js("document.querySelectorAll('#held-unsure .held-card')[1].dataset.held")
    br.js("document.querySelectorAll('#held-unsure .held-card')[0].querySelector('[data-held-dismiss]').focus()")
    press('Enter')
    br.wait_until("document.querySelectorAll('#held-unsure .held-card').length === 1 && !document.querySelector('#admin-held')?.inert", '4C first card dismissed')
    focus_4c_next = br.js(f"document.activeElement?.closest('.held-card')?.dataset.held === {json.dumps(next_id)}")
    assert focus_4c_next, f"4C focus did not move to next card {next_id}: {br.js('document.activeElement?.outerHTML?.slice(0,120)')}"
    # Set aside on the last held card moves focus to #admin-held h2 (not body).
    br.js("document.querySelector('#held-unsure .held-card [data-held-dismiss]').focus()")
    press('Enter')
    br.wait_until("document.querySelectorAll('#held-unsure .held-card').length === 0 && !document.querySelector('#admin-held')?.inert", '4C last card dismissed')
    focus_4c_last = br.js("document.activeElement === document.querySelector('#admin-held h2')")
    assert focus_4c_last, f"4C focus did not move to #admin-held h2 after last Set aside: {br.js('document.activeElement?.tagName + \"#\" + document.activeElement?.id')}"
    br.assert_clean('4C held focus flows')


def check_private_selection(br, origin, server):
    """Sort imports: photos marked private can be ticked and set aside together, and never be added without a confirmation."""
    import io
    from hosting import uploads as uploads_mod
    from hosting.uploads import PrivacyGate
    from PIL import Image, ImageDraw
    store = server.uploads
    bid = store.create_import({'source': 'local-album', 'library': 'private-pick'})['id']
    for n in range(3):
        im = Image.new('RGB', (320, 240), (200 - 60 * n, 90 + 40 * n, 120))
        ImageDraw.Draw(im).ellipse([30 + 70 * n, 40, 130 + 70 * n, 200], fill=(40, 60 + 80 * n, 210))
        buf = io.BytesIO(); im.save(buf, 'JPEG', quality=90); raw = buf.getvalue()
        hints = {**uploads_mod.clean_hints(f'pick-{n}', '2026-09-05T00:00:00Z'), 'fileTime': f'2026-08-0{n + 1}T10:00:00'}
        store.receive(bid, f'pick-{n}', f'pick-{n}.jpg', io.BytesIO(raw), len(raw), hints)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and any(f['status'] in ('queued', 'processing') for f in store.batch(bid)['files']):
        time.sleep(0.1)
    server.admin.import_finish(bid, {'photos': [{'id': f'pick-{n}', 'members': ['anna'], 'pet': False} for n in range(3)]})
    with closing(store.connect()) as db, db:    # as the privacy check would mark them
        ids = [row[0] for row in db.execute("SELECT id FROM upload_files WHERE batch=? AND status='similar' ORDER BY id", (bid,))]
        assert len(ids) == 3, ids
        db.executemany("UPDATE upload_files SET payload=json_set(payload,'$.privacy',?) WHERE id=?",
                       zip(('hold', 'hold', 'clear'), ids))
    br.call('Page.bringToFront')    # the link of the check before opened a tab of its own; a hidden page delays the question
    server.admin.held_cache = None
    store.screening = store.screening or PrivacyGate(store.db.parent / 'no-reader')    # the page as with the privacy check
    for width, height in ((390, 844), (1280, 900)):
        br.goto(origin + '/admin.html?private=' + str(width) + '#admin-held', width, height)
        wait_tool_settled(br, 'private selection open')
        br.wait_until("document.querySelectorAll('#held-unsure .held-card').length === 3", 'three waiting photos')
        br.js("document.querySelector('[data-held-private]').click()")
        state = br.js("""({ticked: document.querySelectorAll('#held-unsure [data-held-pick]:checked').length,
            add: document.querySelector('[data-held-many]').disabled, aside: document.querySelector('[data-held-aside]').disabled,
            said: document.querySelector('#held-missing').textContent, wide: document.documentElement.scrollWidth > innerWidth})""")
        assert state['ticked'] == 2 and state['add'] and not state['aside'] and state['said'] and not state['wide'], state
    br.js("document.querySelector('[data-held-aside]').click()")
    br.wait_until("document.querySelector('#admin-confirm')?.open === true", 'the question before setting aside')
    br.js("[...document.querySelectorAll('#admin-confirm button')].find(b => b.textContent.trim() === 'Set aside').click()")
    br.wait_until("document.querySelectorAll('#held-unsure .held-card').length === 1", 'the private photos are set aside')
    assert br.js("document.querySelector('#held-unsure .held-card [data-held-pick]').checked") is False
    br.assert_clean('private selection')


def check_set_aside(br, origin, server):
    """Hidden photos and videos: what was set aside is listed with its size, and only the ticked one loses its files."""
    from hosting import video_review
    store = server.uploads
    with closing(store.connect()) as db, db:        # the check before set two photos aside; one stands in for a video
        photos = [row[0] for row in db.execute("SELECT id FROM upload_files WHERE status='dismissed' ORDER BY id")]
        batch = db.execute('SELECT batch FROM upload_files WHERE id=?', (photos[0],)).fetchone()[0]
        video = 'f' * 32
        details = {'made': 1, 'seconds': 75, 'date': '2026-08-01T10:00:00', 'privacy': 'clear', 'playBytes': 2_400_000_000,
                   'held': video_review.receipt(video_review.new_step(), 'similar')}
        db.execute("INSERT INTO video_files(id,batch,client,name,sha256,size,offset,status,details,created,touched) VALUES(?,?,'v','v.mp4','x',0,0,'dismissed',?,'',0)",
                   (video, batch, json.dumps(details)))
    images = store.root / 'images'
    for size in ('full', 'preview', 'thumb'):
        shutil.copyfile(images / f'{photos[0]}-{size}.jpg', images / f'{video}-{size}.jpg')
    shots = os.environ.get('OURDAYS_SHOTS')
    for page, width, height in (('admin-uk.html', 390, 844), ('admin.html', 1280, 900)):
        br.goto(f'{origin}/{page}?aside={width}#admin-hidden', width, height)
        wait_tool_settled(br, 'set aside open')
        br.wait_until("document.querySelector('[data-aside-open]')", 'the line about what was set aside')
        assert not br.js("document.querySelector('#admin-aside img')"), 'no picture before somebody asks for it'
        br.js("document.querySelector('[data-aside-open]').click()")
        br.wait_until("document.querySelectorAll('#admin-aside [data-aside]').length === 1", 'the video')
        br.wait_until("document.querySelector('#admin-aside img').naturalWidth > 0", 'its picture')
        if shots:
            picture = br.call('Page.captureScreenshot', {'format': 'png'})['data']
            Path(shots, f'aside-{width}.png').write_bytes(base64.b64decode(picture))
        assert not br.js('document.documentElement.scrollWidth > innerWidth'), f'the list is wider than the page at {width}px'
        if page == 'admin-uk.html':
            en = english_sentences(br.js("document.querySelector('#admin-aside').innerText"))
            assert not en, f'English sentence(s) in the set-aside list: {en}'
    br.js("document.querySelector('[data-aside-kind=photo]').click()")
    br.wait_until(f"document.querySelectorAll('#admin-aside [data-aside]').length === {len(photos)}", 'the photos')
    br.js(f"document.querySelector('[data-aside=\"{photos[0]}\"] [data-aside-tick]').click()")
    br.js("document.querySelector('[data-aside-delete]').click()")
    br.wait_until("document.querySelector('#admin-confirm')?.open === true", 'the question before deleting')
    assert list(images.glob(photos[0] + '*')), 'nothing goes before the answer'
    br.js("document.querySelector('#confirm-ok').click()")
    br.wait_until(f"document.querySelectorAll('#admin-aside [data-aside]').length === {len(photos) - 1}", 'the photo is gone')
    assert not list(images.glob(photos[0] + '*')) and len(list(images.glob(photos[1] + '*'))) == 3
    br.assert_clean('set aside')


def main():
    t0 = time.monotonic()
    chrome_bin = find_chrome()
    sys.path.insert(0, str(ALBUM))
    import local_album

    with tempfile.TemporaryDirectory(prefix='ourdays-admin-browser-', ignore_cleanup_errors=True) as work_str:
        work = Path(work_str)
        album_dir = work / 'album'
        profile_dir = work / 'chrome'

        def fake_ocr(path):
            return {'suspected': Path(path).stem.endswith('paper') or 'paper' in Path(path).name.lower(), 'reason': 'document'}

        server, facts = local_album.build(album_dir, port=0, document_check=fake_ocr)
        from hosting import apps_port
        server.apps = apps_port.AppsPort(server, '127.0.0.1', needed=False)
        # Seed one unreadable file so Overview always tests the "Done" flow.
        with sqlite3.connect(album_dir / 'album.sqlite3') as con:
            con.execute(
                "INSERT OR REPLACE INTO upload_batches VALUES ('b-unreadable','2026-09-02T10:00:00Z',?,1)",
                (json.dumps({'sender': 'Anna', 'total': 1}),),
            )
            con.execute(
                "INSERT OR REPLACE INTO upload_files VALUES ('u-err1','b-unreadable','c-err1','IMG_4821.HEIC','sha-err1','error',?)",
                (json.dumps({'reason': 'Could not read this file'}),),
            )
            con.commit()

        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        br = None
        try:
            origin = facts['address']
            br = Browser(chrome_bin, profile_dir)
            check_public_pages(br, origin)
            sign_in_admin(br, origin, facts['admin'], facts['password'])
            areas_n, tools_n = walk_all_admin_views(br, origin)
            q_n = check_every_tool_question(br, origin)
            check_family_flows(br, origin)
            check_overview_and_backup_flows(br, origin)
            check_keyboard_focus_flows(br, origin, server)
            check_private_selection(br, origin, server)
            check_set_aside(br, origin, server)
            elapsed = time.monotonic() - t0
            print(
                f'Browser check passed in {elapsed:.1f}s: album + open/close event + upload (EN/UK), '
                f'{areas_n} menu checks, {tools_n} tool checks (1280px & 390px), {q_n} askAdmin dialogs, '
                f'Family edit/cancel/save/leave, Overview Done/backup-reminder, keyboard focus (4A-4C), private photos set aside together, and what was set aside deleted for good.'
            )
        finally:
            if br:
                br.close()
            server.shutdown()
            server.server_close()
            server.uploads.close()


if __name__ == '__main__':
    main()
