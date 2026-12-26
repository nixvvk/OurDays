/* Thin browser layer for the static Our Days demo folder (/demo/).
   Answers /api/... requests from exported plain files in the same folder without changing any album page JS.
   Zero external requests, zero cookies, zero counters. */
(function (root) {
 'use strict';
 const scriptEl = document.currentScript;
 const BASE = scriptEl && scriptEl.src ? new URL('./', scriptEl.src).href : new URL('./', location.href).href;
 const rel = p => new URL(String(p).replace(/^\/+/, ''), BASE).href;
 const AUDIO_EXT = '.m4a';
 const THEME_KEY = 'ourdays_demo_design';
 const FAV_KEY = 'ourdays_demo_favourites';

 function safeStorage() {
  try { return root.sessionStorage; } catch { return null; }
 }
 const store = safeStorage();

 function readJson(key) {
  try {
   const raw = store && store.getItem(key);
   return raw ? JSON.parse(raw) : null;
  } catch { return null; }
 }
 function writeJson(key, val) {
  try { if (store) store.setItem(key, JSON.stringify(val)); } catch {}
 }

 function jsonResponse(data, status) {
  return new Response(JSON.stringify(data), {
   status: status || 200,
   headers: { 'Content-Type': 'application/json; charset=utf-8' }
  });
 }

 const nativeFetch = root.fetch.bind(root);
 let favSeedPromise = null;

 async function loadFavourites() {
  const saved = readJson(FAV_KEY);
  if (saved && typeof saved === 'object') return saved;
  if (!favSeedPromise) {
   favSeedPromise = nativeFetch(rel('api/favourites.json'))
    .then(r => r.ok ? r.json() : { photos: {} })
    .catch(() => ({ photos: {} }));
  }
  const seeded = await favSeedPromise;
  const photos = seeded && seeded.photos && typeof seeded.photos === 'object' ? { ...seeded.photos } : {};
  writeJson(FAV_KEY, photos);
  return photos;
 }

 function rewriteMediaPath(urlStr) {
  if (typeof urlStr !== 'string') return urlStr;
  let u;
  try { u = new URL(urlStr, location.href); } catch { return urlStr; }
  if (u.origin !== location.origin) return urlStr;
  const p = u.pathname;
  const audioMatch = p.match(/^\/api\/highlights\/([^/]+)\/audio\/([^/]+)$/);
  if (audioMatch) {
   const showId = decodeURIComponent(audioMatch[1]);
   const trackId = decodeURIComponent(audioMatch[2]);
   const map = root.__demoAudioMap || {};
   const ext = map[trackId] || AUDIO_EXT;
   return rel('api/highlights/' + encodeURIComponent(showId) + '/audio/' + encodeURIComponent(trackId) + ext);
  }
  if (p.startsWith('/media/')) return rel(p.slice(1));
  return urlStr;
 }

 // Rewrite media src assignments (e.g. highlight-player.js setting audio.src = '/api/highlights/.../audio/...').
 try {
  const desc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'src');
  if (desc && desc.set) {
   Object.defineProperty(HTMLMediaElement.prototype, 'src', {
    configurable: true,
    enumerable: desc.enumerable,
    get: desc.get,
    set(value) { desc.set.call(this, rewriteMediaPath(value)); }
   });
  }
 } catch {}

 root.fetch = async function demoFetch(input, init) {
  const rawUrl = typeof input === 'string' ? input : (input && input.url) || '';
  const method = ((init && init.method) || (typeof input !== 'string' && input && input.method) || 'GET').toUpperCase();
  let u;
  try { u = new URL(rawUrl, location.href); } catch { return nativeFetch(input, init); }
  if (u.origin !== location.origin) return nativeFetch(input, init);
  const p = u.pathname;

  if (p === '/world.json') return nativeFetch(rel('world.json'));
  if (p === '/api/library') return nativeFetch(rel('api/library.json'));
  if (p === '/api/library/trips') return nativeFetch(rel('api/trips.json'));
  const yearMatch = p.match(/^\/api\/library\/year\/([^/]+)$/);
  if (yearMatch) return nativeFetch(rel('api/years/' + encodeURIComponent(decodeURIComponent(yearMatch[1])) + '.json'));

  if (p === '/api/settings') {
   const r = await nativeFetch(rel('api/settings.json'));
   if (!r.ok) return r;
   const data = await r.json();
   const savedDesign = store && store.getItem(THEME_KEY);
   if (savedDesign && data.site) {
    data.site.design = savedDesign;
    data.site.festive = savedDesign === 'christmas';
   }
   return jsonResponse(data);
  }
  if (p === '/api/album-edits') return nativeFetch(rel('api/album-edits.json'));
  if (p === '/api/admin/session') return jsonResponse({ authenticated: false, configured: true });
  if (p === '/api/health') return jsonResponse({ ok: true, demo: true });

  if (p === '/api/favourites') {
   const photos = await loadFavourites();
   if (method === 'POST') {
    let body = {};
    try { body = JSON.parse((init && init.body) || '{}'); } catch {}
    if (body && typeof body.photo === 'string') {
     if (body.on) photos[body.photo] = '2026';
     else delete photos[body.photo];
     writeJson(FAV_KEY, photos);
    }
   }
   return jsonResponse({ photos });
  }

  if (p === '/api/on-this-day') {
   const r = await nativeFetch(rel('api/on-this-day.json'));
   if (!r.ok) return jsonResponse({ date: u.searchParams.get('date') || '', near: false, events: [] });
   const data = await r.json();
   const reqDate = u.searchParams.get('date');
   if (reqDate && /^\d{4}-\d{2}-\d{2}$/.test(reqDate)) {
    const reqYear = Number(reqDate.slice(0, 4));
    data.date = reqDate;
    if (Array.isArray(data.events)) {
     data.events = data.events.map(ev => {
      const evYear = Number(String(ev.start || (ev.photos && ev.photos[0] && ev.photos[0].date) || '').slice(0, 4));
      return Number.isFinite(evYear) && reqYear > evYear ? { ...ev, yearsAgo: reqYear - evYear } : ev;
     });
    }
   }
   return jsonResponse(data);
  }

  if (p === '/api/highlights') {
   if (u.searchParams.has('after')) {
    // Long-poll wait in highlight-player.js: keep quiet until aborted instead of hammering a static host.
    return new Promise((_, reject) => {
     const sig = init && init.signal;
     if (sig && sig.aborted) { reject(new DOMException('Aborted', 'AbortError')); return; }
     if (sig) sig.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
    });
   }
   return nativeFetch(rel('api/highlights.json'));
  }
  const hlMatch = p.match(/^\/api\/highlights\/([^/]+)$/);
  if (hlMatch) return nativeFetch(rel('api/highlights/' + encodeURIComponent(decodeURIComponent(hlMatch[1])) + '.json'));
  if (p.startsWith('/api/highlights/') && p.includes('/audio/')) return nativeFetch(rewriteMediaPath(rawUrl));
  if (p.startsWith('/media/')) return nativeFetch(rel(p.slice(1)));

  if (p.startsWith('/api/')) return jsonResponse({ error: 'Works in your own album' }, 404);
  return nativeFetch(input, init);
 };

 function applyTheme(design) {
  if (!['light', 'dark', 'christmas'].includes(design)) return;
  try { if (store) store.setItem(THEME_KEY, design); } catch {}
  if (root.AlbumSettings && root.AlbumSettings.site) {
   root.AlbumSettings.site.design = design;
   root.AlbumSettings.site.festive = design === 'christmas';
  }
  if (root.SiteSettings && typeof root.SiteSettings.apply === 'function') {
   root.SiteSettings.apply(document, root.AlbumSettings);
  }
  document.querySelectorAll('[data-demo-theme]').forEach(btn => {
   btn.setAttribute('aria-pressed', String(btn.dataset.demoTheme === design));
  });
 }

 function installDemoUi() {
  const isTv = !!document.getElementById('browse') && !!document.getElementById('player');
  const langParam = new URLSearchParams(location.search).get('lang');
  const uk = document.documentElement.lang === 'uk' || (isTv && langParam === 'uk');

  // Restore theme chosen in this tab before first paint settles.
  const savedTheme = store && store.getItem(THEME_KEY);
  if (savedTheme && ['light', 'dark', 'christmas'].includes(savedTheme)) applyTheme(savedTheme);

  // Fix language switcher to stay inside /demo/ without editing locale.js.
  const langSelect = document.getElementById('language');
  if (langSelect) {
   langSelect.value = uk ? 'uk' : 'en';
   langSelect.onchange = () => {
    const target = langSelect.value === 'uk' ? 'uk.html' : './';
    location.assign(rel(target) + location.search + location.hash);
   };
  }

  // Hide server-only header links in Steps 1-3 (before Admin demo step) and offer a direct TV link.
  const header = document.querySelector('header.topbar');
  if (header) {
   const upload = header.querySelector('a.upload-link');
   const priv = header.querySelector('a.private');
   if (upload) upload.hidden = true;
   if (priv) priv.hidden = true;
   const tvLink = document.createElement('a');
   tvLink.className = 'upload-link';
   tvLink.href = rel(uk ? 'tv.html?lang=uk' : 'tv.html');
   tvLink.textContent = uk ? 'На ТБ' : 'TV view';
   header.insertBefore(tvLink, header.querySelector('.language-picker') || null);
  }

  // Quiet bottom line (card #143 step 5) + theme switcher so all three designs can be tried in one click.
  const style = document.createElement('style');
  style.textContent = [
   '.demo-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 18px;padding:12px 18px;margin-top:16px;border-top:1px solid var(--line,rgba(128,128,128,.25));font-size:13.5px;color:var(--muted,#5a6660);line-height:1.45}',
   '.demo-bar a{color:inherit;text-decoration:underline;text-underline-offset:3px}',
   '.demo-bar-links,.demo-bar-themes{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}',
   '.demo-bar-themes button{border:1px solid var(--line,rgba(128,128,128,.35));background:transparent;color:inherit;border-radius:999px;padding:3px 10px;font:inherit;font-size:12.5px;cursor:pointer}',
   '.demo-bar-themes button[aria-pressed="true"]{background:var(--accent,#1f513f);border-color:var(--accent,#1f513f);color:#fff}',
   '.demo-bar-tv{margin:8px 0 0;padding:8px 0 0;font-size:12px;opacity:.82}'
  ].join('');
  document.head.append(style);

  const currentDesign = (root.AlbumSettings && root.AlbumSettings.site && root.AlbumSettings.site.design) || 'light';
  const setupHref = uk ? 'https://ourdays.dev/uk.html#downloads' : 'https://ourdays.dev/#downloads';
  const bar = document.createElement('aside');
  bar.className = isTv ? 'demo-bar demo-bar-tv' : 'demo-bar';
  bar.setAttribute('aria-label', uk ? 'Демоверсія' : 'Demo notice');

  const themesHtml = isTv ? '' : (
   '<div class="demo-bar-themes" role="group" aria-label="' + (uk ? 'Оформлення' : 'Theme') + '">' +
   [['light', uk ? 'Світла' : 'Light'], ['dark', uk ? 'Темна' : 'Dark'], ['christmas', uk ? 'Різдвяна' : 'Christmas']]
    .map(([id, label]) => '<button type="button" data-demo-theme="' + id + '" aria-pressed="' + String(currentDesign === id) + '">' + label + '</button>')
    .join('') +
   '</div>'
  );
  const backHtml = isTv ? '<a href="' + rel(uk ? 'uk.html' : './') + '">' + (uk ? '← До альбому' : '← Back to album') + '</a>' : '';

  bar.innerHTML =
   '<div class="demo-bar-links">' +
    '<span>' + (uk ? 'Демо. Вигадана родина, згенеровані ШІ фото.' : 'Demo. An invented family, AI-generated photos.') + '</span>' +
    backHtml +
    '<a href="' + setupHref + '">' + (uk ? 'Налаштувати вдома' : 'Set it up at home') + '</a>' +
    '<a href="https://github.com/nixvvk/OurDays/discussions" target="_blank" rel="noopener noreferrer">' + (uk ? 'Запитати або розповісти' : 'Ask or tell us') + '</a>' +
   '</div>' + themesHtml;

  bar.addEventListener('click', ev => {
   const btn = ev.target.closest('[data-demo-theme]');
   if (btn) applyTheme(btn.dataset.demoTheme);
  });

  if (isTv) {
   const browse = document.getElementById('browse') || document.body;
   browse.append(bar);
  } else {
   const main = document.getElementById('main') || document.body;
   main.append(bar);
  }
 }

 if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installDemoUi);
 else installDemoUi();
})(window);
