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
 root.__demoNativeFetch = nativeFetch;
 let favSeedPromise = null;
 let otdEventsPromise = null;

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

 // Exact "On this day" rule matching album/hosting/on_this_day.py:
 // show exact MM-DD matches in earlier years, else +/- 3 days ("Around this day"), else empty (hidden).
 function isLeapYear(y) { return (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0; }
 function anniversaries(year, month, day, distance) {
  const out = {};
  const base = new Date(Date.UTC(year, month - 1, day));
  for (let step = -distance; step <= distance; step++) {
   const d = new Date(base.getTime() + step * 86400000);
   const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
   const dd = String(d.getUTCDate()).padStart(2, '0');
   out[mm + '-' + dd] = year - d.getUTCFullYear();
  }
  if (Object.prototype.hasOwnProperty.call(out, '02-28') && !isLeapYear(year)) {
   if (!Object.prototype.hasOwnProperty.call(out, '02-29')) out['02-29'] = 0;
  }
  return out;
 }
 function findOnThisDay(events, year, month, day, distance) {
  const wanted = anniversaries(year, month, day, distance);
  const out = [];
  for (const ev of Array.isArray(events) ? events : []) {
   if (!ev || ev.deleted || ev.shortTrip) continue;
   const byAgo = {};
   for (const p of Array.isArray(ev.photos) ? ev.photos : []) {
    const prec = p.datePrecision || ev.datePrecision;
    const ds = String(p.date || '');
    if (prec === 'year' || prec === 'unknown' || ds.length < 10) continue;
    const mmdd = ds.slice(5, 10);
    if (!Object.prototype.hasOwnProperty.call(wanted, mmdd)) continue;
    const ago = year - Number(ds.slice(0, 4)) - wanted[mmdd];
    if (ago > 0) (byAgo[ago] || (byAgo[ago] = [])).push(p);
   }
   for (const [agoStr, photos] of Object.entries(byAgo)) {
    out.push({ ...ev, photos, yearsAgo: Number(agoStr) });
   }
  }
  out.sort((a, b) => (a.yearsAgo - b.yearsAgo) || String(a.photos[0]?.date || '').localeCompare(String(b.photos[0]?.date || '')) || String(a.id || '').localeCompare(String(b.id || '')));
  return out.slice(0, 24);
 }
 async function computeOnThisDay(reqDate) {
  if (!reqDate || !/^\d{4}-\d{2}-\d{2}$/.test(reqDate)) return { date: reqDate || '', near: false, events: [] };
  if (!otdEventsPromise) {
   otdEventsPromise = nativeFetch(rel('api/on-this-day-events.json'))
    .then(r => r.ok ? r.json() : [])
    .catch(() => []);
  }
  const allEvents = await otdEventsPromise;
  const [y, m, d] = reqDate.split('-').map(Number);
  let found = findOnThisDay(allEvents, y, m, d, 0);
  let near = false;
  if (!found.length) {
   found = findOnThisDay(allEvents, y, m, d, 3);
   near = found.length > 0;
  }
  return { date: reqDate, near, events: found };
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
  const adminAudio = p.match(/^\/api\/admin\/music\/([^/]+)\/audio$/);
  if (adminAudio) {
   const trackId = decodeURIComponent(adminAudio[1]);
   const map = root.__demoAudioMap || {};
   const ext = map[trackId] || AUDIO_EXT;
   return rel('api/highlights/demo-show-1/audio/' + encodeURIComponent(trackId) + ext);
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
   const design = effectiveDesign();
   if (data.site) {
    data.site.design = design;
    data.site.festive = design === 'christmas';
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
   return jsonResponse(await computeOnThisDay(u.searchParams.get('date') || ''));
  }

  if (p === '/api/highlights') {
   if (u.searchParams.has('after')) {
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

  if (p.startsWith('/api/') && p.endsWith('.json')) return nativeFetch(rel(p.slice(1)));
  if (p.startsWith('/api/')) return jsonResponse({ error: 'Works in your own album' }, 404);
  return nativeFetch(input, init);
 };

 function seasonalDesign(now) {
  const d = now instanceof Date ? now : new Date();
  const m = d.getMonth() + 1;
  const day = d.getDate();
  return (m === 12 && day >= 15) || (m === 1 && day <= 10) ? 'christmas' : 'light';
 }

 function effectiveDesign(now) {
  const saved = store && store.getItem(THEME_KEY);
  if (saved && ['light', 'dark', 'christmas'].includes(saved)) return saved;
  return seasonalDesign(now);
 }

 root.__demoSeasonalDesign = seasonalDesign;
 root.__demoEffectiveDesign = effectiveDesign;

 function setDocumentDesign(design) {
  const html = document.documentElement;
  if (!html || !html.dataset) return;
  html.dataset.design = design;
  if (design === 'christmas') html.dataset.festive = 'christmas';
  else delete html.dataset.festive;
 }

 // Apply visitor-date seasonal theme (or saved visitor choice) before first paint.
 setDocumentDesign(effectiveDesign());

 function applyTheme(design, persist = true) {
  if (!['light', 'dark', 'christmas'].includes(design)) return;
  if (persist) {
   try { if (store) store.setItem(THEME_KEY, design); } catch {}
  }
  setDocumentDesign(design);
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
  const isAdmin = !!document.getElementById('admin-overview') || !!document.getElementById('care-rail');
  const langParam = new URLSearchParams(location.search).get('lang');
  const uk = document.documentElement.lang === 'uk' || (isTv && langParam === 'uk');

  applyTheme(effectiveDesign(), false);

  const langSelect = document.getElementById('language');
  if (langSelect && !isAdmin) {
   langSelect.value = uk ? 'uk' : 'en';
   langSelect.onchange = () => {
    const target = langSelect.value === 'uk' ? 'uk.html' : './';
    location.assign(rel(target) + location.search + location.hash);
   };
  }

  const header = document.querySelector('header.topbar');
  if (header && !isAdmin) {
   const upload = header.querySelector('a.upload-link');
   const priv = header.querySelector('a.private');
   if (upload) upload.hidden = true;
   if (priv) {
    priv.hidden = false;
    priv.href = rel(uk ? 'admin-uk.html' : 'admin.html');
   }
   const tvLink = document.createElement('a');
   tvLink.className = 'upload-link';
   tvLink.href = rel(uk ? 'tv.html?lang=uk' : 'tv.html');
   tvLink.textContent = uk ? 'На ТБ' : 'TV view';
   header.insertBefore(tvLink, priv || header.querySelector('.language-picker') || null);
  }

  const style = document.createElement('style');
  style.textContent = [
   '.demo-top-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:4px 10px;padding:6px 16px;background:var(--surface-warm,rgba(33,59,50,.07));border-bottom:1px solid var(--line,rgba(128,128,128,.22));font-size:13px;color:var(--muted,#4b5952);line-height:1.4;text-align:center}',
   '.demo-top-bar a{color:var(--ink,inherit);text-decoration:underline;text-underline-offset:3px;font-weight:500}',
   '.demo-top-bar-tv{margin:0 0 8px;border-radius:10px;border:1px solid var(--line,rgba(128,128,128,.22));padding:5px 12px;font-size:12.5px}',
   '.demo-bar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 18px;padding:12px 18px;margin-top:16px;border-top:1px solid var(--line,rgba(128,128,128,.25));font-size:13.5px;color:var(--muted,#5a6660);line-height:1.45}',
   '.demo-bar a{color:inherit;text-decoration:underline;text-underline-offset:3px}',
   '.demo-bar-links,.demo-bar-themes{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}',
   '.demo-bar-themes button{border:1px solid var(--line,rgba(128,128,128,.35));background:transparent;color:inherit;border-radius:999px;padding:3px 10px;font:inherit;font-size:12.5px;cursor:pointer}',
   '.demo-bar-themes button[aria-pressed="true"]{background:var(--accent,#1f513f);border-color:var(--accent,#1f513f);color:#fff}'
  ].join('');
  document.head.append(style);

  const setupHref = uk ? 'https://ourdays.dev/uk.html#new-album' : 'https://ourdays.dev/#new-album';
  const discussHref = 'https://github.com/nixvvk/OurDays/discussions';
  const adminHref = rel(uk ? 'admin-uk.html' : 'admin.html');
  const albumHref = rel(uk ? 'uk.html' : './');

  // Thin line right at the top: links to Admin from album/TV, and back to the album from Admin.
  const topBar = document.createElement('div');
  topBar.className = isTv ? 'demo-top-bar demo-top-bar-tv' : 'demo-top-bar';
  topBar.setAttribute('role', 'note');
  const sep = '<span aria-hidden="true">·</span>';
  const switchLinks = isAdmin
   ? '<a href="' + albumHref + '">' + (uk ? 'Повернутися до альбому' : 'Back to the album') + '</a>'
   : isTv
    ? '<a href="' + albumHref + '">' + (uk ? 'Повернутися до альбому' : 'Back to the album') + '</a>' + sep +
      '<a href="' + adminHref + '">' + (uk ? 'Відкрити сторінку адміністратора' : 'See the admin page') + '</a>'
    : '<a href="' + adminHref + '">' + (uk ? 'Відкрити сторінку адміністратора' : 'See the admin page') + '</a>';

  topBar.innerHTML =
   '<span>' + (uk ? 'Демо з вигаданою родиною.' : 'Demo with an invented family.') + '</span>' +
   switchLinks + sep +
   '<a href="' + setupHref + '">' + (uk ? 'Налаштувати вдома' : 'Set it up at home') + '</a>' + sep +
   '<a href="' + discussHref + '" target="_blank" rel="noopener noreferrer">' + (uk ? 'Запитати або розповісти' : 'Ask or tell us') + '</a>';
  if (isTv) {
   const browse = document.getElementById('browse') || document.body;
   browse.prepend(topBar);
   return; // On TV, keep only the top demo line.
  }
  document.body.prepend(topBar);

  // Quiet bottom line + theme switcher on album pages (and quiet footer on Admin).
  const currentDesign = (root.AlbumSettings && root.AlbumSettings.site && root.AlbumSettings.site.design) || 'light';
  const bar = document.createElement('aside');
  bar.className = 'demo-bar';
  bar.setAttribute('aria-label', uk ? 'Демоверсія' : 'Demo notice');

  const themesHtml = isAdmin ? '' : (
   '<div class="demo-bar-themes" role="group" aria-label="' + (uk ? 'Оформлення' : 'Theme') + '">' +
   [['light', uk ? 'Світла' : 'Light'], ['dark', uk ? 'Темна' : 'Dark'], ['christmas', uk ? 'Різдвяна' : 'Christmas']]
    .map(([id, label]) => '<button type="button" data-demo-theme="' + id + '" aria-pressed="' + String(currentDesign === id) + '">' + label + '</button>')
    .join('') +
   '</div>'
  );

  bar.innerHTML =
   '<div class="demo-bar-links">' +
    '<span>' + (uk ? 'Демо. Вигадана родина, згенеровані ШІ фото.' : 'Demo. An invented family, AI-generated photos.') + '</span>' +
    '<a href="' + setupHref + '">' + (uk ? 'Налаштувати вдома' : 'Set it up at home') + '</a>' +
    '<a href="' + discussHref + '" target="_blank" rel="noopener noreferrer">' + (uk ? 'Запитати або розповісти' : 'Ask or tell us') + '</a>' +
   '</div>' + themesHtml;

  bar.addEventListener('click', ev => {
   const btn = ev.target.closest('[data-demo-theme]');
   if (btn) applyTheme(btn.dataset.demoTheme);
  });

  const main = document.getElementById('main') || document.querySelector('main') || document.body;
  main.append(bar);
 }

 if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installDemoUi);
 else installDemoUi();
})(window);
