/* In-tab Admin demo shim for the static Our Days demo folder (/demo/admin.html, /demo/admin-uk.html).
   Changes live in the open tab only (plain JS memory) and vanish on reload.
   Server-only controls (passwords, invitations/computer codes, backup buttons) are hidden or marked
   "Works in your own album". Zero external requests, zero cookies, zero counters. */
(function (root) {
 'use strict';
 const scriptEl = document.currentScript;
 const BASE = scriptEl && scriptEl.src ? new URL('./', scriptEl.src).href : new URL('./', location.href).href;
 const rel = p => new URL(String(p).replace(/^\/+/, ''), BASE).href;
 const uk = () => document.documentElement.lang === 'uk';
 const SERVER_ONLY = () => uk() ? 'Працює у вашому власному альбомі.' : 'Works in your own album.';

 function jsonResponse(data, status) {
  return new Response(JSON.stringify(data), {
   status: status || 200,
   headers: { 'Content-Type': 'application/json; charset=utf-8' }
  });
 }

 const prevFetch = root.fetch.bind(root);
 const cache = {};
 let heldState = null;
 let membersState = null;
 let inboxState = null;
 let undoStack = {};
 let undoSeq = 0;

 async function loadStatic(name, fallback) {
  if (Object.prototype.hasOwnProperty.call(cache, name)) return structuredClone(cache[name]);
  try {
   const r = await prevFetch(rel('api/admin/' + name + '.json'));
   if (r.ok) {
    const data = await r.json();
    cache[name] = data;
    return structuredClone(data);
   }
  } catch {}
  cache[name] = fallback;
  return structuredClone(fallback);
 }

 async function ensureHeld() {
  if (!heldState) heldState = await loadStatic('held', {
   available: true, members: [], sourceLanguage: 'en', exact: 0,
   counts: { copy: 0, frame: 0, unsure: 0 }, total: 0, offset: 0, page: 24,
   category: 'all', totals: { match: 0, document: 0, unmatched: 0 },
   compared: 0, filtered: 0, ticket: 'demo-ticket-1', unsure: []
  });
  return heldState;
 }

 async function ensureInbox() {
  if (!inboxState) inboxState = await loadStatic('inbox', { review: 0, held: { copy: 0, frame: 0, unsure: 0 }, total: 0 });
  return inboxState;
 }

 async function ensureMembers() {
  if (!membersState) membersState = await loadStatic('members', {
   languages: ['en', 'uk'], sourceLanguage: 'en', revision: 'demo-rev-1', members: []
  });
  return membersState;
 }

 function recomputeHeldCounts() {
  if (!heldState) return;
  const items = Array.isArray(heldState.unsure) ? heldState.unsure : [];
  const docCount = items.filter(x => x.document || x.category === 'document').length;
  const unmCount = items.filter(x => x.category === 'unmatched').length;
  const matchCount = items.filter(x => x.category === 'match').length;
  heldState.counts = { copy: 0, frame: 0, unsure: items.length };
  heldState.totals = { match: matchCount, document: docCount, unmatched: unmCount };
  heldState.total = items.length;
  heldState.filtered = items.length;
  if (inboxState) {
   inboxState.held = { copy: 0, frame: 0, unsure: items.length };
   inboxState.total = (inboxState.review || 0) + items.length;
  }
 }

 function removeHeldIds(ids, actionName) {
  const wanted = new Set(ids.filter(Boolean));
  const items = Array.isArray(heldState.unsure) ? heldState.unsure : [];
  const removed = items.filter(x => wanted.has(x.id));
  if (!removed.length) return { removed: [], token: null };
  heldState.unsure = items.filter(x => !wanted.has(x.id));
  recomputeHeldCounts();
  const token = 'demo-undo-' + (++undoSeq);
  undoStack[token] = { items: removed, action: actionName };
  return { removed, token };
 }

 function parseBody(init) {
  try { return JSON.parse((init && init.body) || '{}'); } catch { return {}; }
 }

 root.fetch = async function demoAdminFetch(input, init) {
  const rawUrl = typeof input === 'string' ? input : (input && input.url) || '';
  const method = ((init && init.method) || (typeof input !== 'string' && input && input.method) || 'GET').toUpperCase();
  let u;
  try { u = new URL(rawUrl, location.href); } catch { return prevFetch(input, init); }
  if (u.origin !== location.origin) return prevFetch(input, init);
  const p = u.pathname;
  if (!p.startsWith('/api/admin/')) return prevFetch(input, init);

  // Auto-authenticated demo session (no password prompt).
  if (p === '/api/admin/session') {
   const inbox = await ensureInbox();
   return jsonResponse({
    configured: true, authenticated: true, accounts: false,
    name: 'Demo', waiting: inbox.total || 0
   });
  }
  if (p === '/api/admin/inbox') return jsonResponse(await ensureInbox());
  if (p === '/api/admin/tell-us') return jsonResponse({ ask: false, done: true, failed: false });

  // Sort imports (held) — live in-tab mutations.
  if (p === '/api/admin/held') {
   const st = await ensureHeld();
   const cat = u.searchParams.get('category') || 'all';
   const all = Array.isArray(st.unsure) ? st.unsure : [];
   const filtered = cat === 'all' ? all : all.filter(x => (x.category || '') === cat || (cat === 'document' && x.document));
   return jsonResponse({ ...st, category: cat, filtered: filtered.length, unsure: filtered });
  }
  function extractHeldIds(body) {
   const out = [];
   if (body.id) out.push(body.id);
   if (body.photo) out.push(body.photo);
   if (body.upload) out.push(body.upload);
   for (const key of ['ids', 'photos', 'items']) {
    if (Array.isArray(body[key])) {
     for (const x of body[key]) {
      const v = typeof x === 'string' ? x : (x && (x.id || x.photo));
      if (v) out.push(v);
     }
    }
   }
   return out;
  }

  if (p === '/api/admin/held/decide' && method === 'POST') {
   await ensureHeld(); await ensureInbox();
   const body = parseBody(init);
   const { removed, token } = removeHeldIds(extractHeldIds(body), body.action || 'dismiss');
   return jsonResponse({ ok: true, count: removed.length, decided: removed.length, dismissed: removed.length, undo: token, total: heldState.total });
  }
  if ((p === '/api/admin/held/add' || p === '/api/admin/held/add-many' || p === '/api/admin/held/confirm') && method === 'POST') {
   await ensureHeld(); await ensureInbox();
   const body = parseBody(init);
   const { removed, token } = removeHeldIds(extractHeldIds(body), 'add');
   return jsonResponse({ ok: true, added: removed.length, skipped: 0, eventTitle: uk() ? 'Вересень 2026' : 'September 2026', undo: token, total: heldState.total });
  }
  if (p === '/api/admin/held/undo' && method === 'POST') {
   await ensureHeld(); await ensureInbox();
   const body = parseBody(init);
   const saved = body.token && undoStack[body.token];
   if (saved) {
    delete undoStack[body.token];
    const have = new Set(heldState.unsure.map(x => x.id));
    for (const item of saved.items) {
     if (!have.has(item.id)) heldState.unsure.unshift(item);
    }
    recomputeHeldCounts();
    return jsonResponse({ ok: true, restored: saved.items.length, total: heldState.total });
   }
   return jsonResponse({ ok: true, restored: 0, total: heldState.total });
  }

  // Family members — live in-tab editing.
  if (p === '/api/admin/members') {
   const st = await ensureMembers();
   if (method === 'POST') {
    const body = parseBody(init);
    if (Array.isArray(body.members)) {
     st.members = body.members.map(m => ({ ...m }));
     st.revision = 'demo-rev-' + Date.now();
     if (root.AlbumSettings) root.AlbumSettings.members = st.members.map(({ use, birthday, ...rest }) => rest);
     return jsonResponse({ ok: true, changed: ['members'], ...st });
    }
    return jsonResponse({ ok: true, changed: [], ...st });
   }
   return jsonResponse(st);
  }

  // Recognition (People, Pets, Training, Privacy check).
  if (p === '/api/admin/people') return jsonResponse(await loadStatic('people', { available: false }));
  if (p === '/api/admin/pets') return jsonResponse(await loadStatic('pets', { revision: 'demo-1', photos: {}, pets: [], unavailable: {}, imports: [], groups: [] }));
  if (p === '/api/admin/recognition/results') {
   const kind = u.searchParams.get('kind') === 'pets' ? 'recognition-pets' : 'recognition-people';
   return jsonResponse(await loadStatic(kind, { revision: 'demo-1', scan: { state: 'done', done: 0, total: 0, finished: true, job: '' }, members: [], folds: {} }));
  }
  if (p === '/api/admin/training') return jsonResponse(await loadStatic('training', { jobs: [], modules: [] }));
  if (p === '/api/admin/review') return jsonResponse(await loadStatic('review', { kinds: { document: { total: 0, items: [] }, sensitive: { total: 0, items: [] } }, page: 120 }));
  if (p === '/api/admin/people/auto-name') return jsonResponse({ enabled: false, members: [], eligible: [] });
  if (p === '/api/admin/people/auto-name/added') return jsonResponse({ photos: [], total: 0, offset: 0, limit: 24 });
  if (p === '/api/admin/people/auto-name/news') return jsonResponse({ items: [], people: [] });

  // Overview & read-only admin sections.
  if (p === '/api/admin/imports') {
   const data = await loadStatic('imports', { imports: [], total: 0, hasMore: false, nextOffset: 0 });
   const limit = Number(u.searchParams.get('limit'));
   if (limit > 0 && Array.isArray(data.imports)) {
    const slice = data.imports.slice(0, limit);
    return jsonResponse({ ...data, imports: slice, hasMore: data.imports.length > slice.length, nextOffset: slice.length });
   }
   return jsonResponse(data);
  }
  if (p === '/api/admin/unreadable') return jsonResponse(await loadStatic('unreadable', { items: [] }));
  if (p === '/api/admin/backup') return jsonResponse(await loadStatic('backup', { folder: '', otherCopy: true, running: false, stalled: false, sameDisk: false, everyHours: 24, last: { ok: true, at: '2026-12-26T12:00:00Z' } }));
  if (p === '/api/admin/ready') return jsonResponse(await loadStatic('ready', { points: [] }));
  if (p === '/api/admin/settings') {
   if (method === 'POST') return jsonResponse({ error: SERVER_ONLY() }, 400);
   return jsonResponse(await loadStatic('settings', { site: (root.AlbumSettings && root.AlbumSettings.site) || {}, base: {} }));
  }
  if (p === '/api/admin/homes') return jsonResponse(await loadStatic('homes', { homes: [], grouping: {} }));
  if (p === '/api/admin/homes/questions') return jsonResponse({ total: 0, questions: [] });
  if (p === '/api/admin/removed') return jsonResponse({ events: [] });
  if (p === '/api/admin/hidden') return jsonResponse({ items: [], total: 0 });
  if (p === '/api/admin/log') return jsonResponse({ entries: [] });
  if (p === '/api/admin/own-adds') return jsonResponse({ people: [], total: 0 });
  if (p === '/api/admin/photo-counts') return jsonResponse(await loadStatic('photo-counts', { total: 0, breakdown: [] }));
  if (p === '/api/admin/event-covers') return jsonResponse({ available: false, items: [] });
  if (p === '/api/admin/stacks/compact') return jsonResponse({ available: false, open: 0 });
  if (p === '/api/admin/stacks') return jsonResponse({ stacks: [], total: 0, offset: 0 });
  if (p === '/api/admin/event-series/') return jsonResponse({ available: false, open: 0, groups: [] });
  if (p === '/api/admin/dates') return jsonResponse({ items: [], total: 0 });
  if (p === '/api/admin/turns') return jsonResponse({ items: [], total: 0 });
  if (p === '/api/admin/music') return jsonResponse({ tracks: [] });
  if (p === '/api/admin/highlights') return jsonResponse({ highlights: [], tracks: [] });
  if (p === '/api/admin/accounts') return jsonResponse({ accounts: [], note: SERVER_ONLY() });
  if (p === '/api/admin/import/people') return jsonResponse({ offered: false, people: [] });
  if (p === '/api/admin/imports/clients' || p === '/api/admin/import/clients') return jsonResponse({ available: false, clients: [], reason: SERVER_ONLY() });
  if (p === '/api/admin/imports/progress' || p === '/api/admin/processing') return jsonResponse({ active: false, running: false, stages: [], batches: [] });
  if (p === '/api/admin/optional-tools') return jsonResponse({ available: false, tools: {} });
  if (p === '/api/admin/space') return jsonResponse({ available: false });
  if (p === '/api/admin/videos/held') return jsonResponse({ videos: [], total: 0, page: 24, offset: 0, few: 0, groups: {} });

  if (method !== 'GET' && method !== 'HEAD') return jsonResponse({ error: SERVER_ONLY() }, 400);
  return jsonResponse({ ok: true, demo: true, note: SERVER_ONLY() });
 };

 function addServerNote(section) {
  if (!section || section.querySelector('.demo-server-note')) return;
  const note = document.createElement('p');
  note.className = 'muted demo-server-note';
  note.textContent = SERVER_ONLY();
  const h = section.querySelector('h2, h3');
  if (h) h.after(note);
  else section.prepend(note);
 }

 function installAdminDemoUi() {
  const isUk = uk();
  // Fix language switcher to stay inside /demo/admin.html <-> /demo/admin-uk.html.
  const langSelect = document.getElementById('language');
  if (langSelect) {
   langSelect.value = isUk ? 'uk' : 'en';
   langSelect.onchange = () => {
    const target = langSelect.value === 'uk' ? 'admin-uk.html' : 'admin.html';
    location.assign(rel(target) + location.search + location.hash);
   };
  }

  // Point "Back to album" / "Open album" / brand links back to /demo/ (or /demo/uk.html).
  const albumTarget = rel(isUk ? 'uk.html' : './');
  document.querySelectorAll('a.brand, a.ov-open, header a[href="./"], header a[href="./uk.html"], a[href="/"], a[href="/uk.html"]').forEach(a => {
   a.href = albumTarget;
  });

  // Hide server-only controls: sign out, passwords/accounts, computer codes, upload button, backup actions.
  const hideSelectors = [
   '#admin-logout', '#logout', '[data-logout]', '.care-add',
   'a[data-tool="accounts"]', '#admin-accounts',
   '[data-import-slot]', '#import-people-section',
   '#backup-save', '#backup-run', '#backup-clear', '#backup-drill-run', '#backup-folder',
   '#backup-form button', '#backup-form input',
   '#admin-settings button[type="submit"]', '#settings-reset',
   '#tell-us', '#tell-us-report',
   'a[href*="upload.html"]', 'a[href*="upload-uk.html"]'
  ];
  const style = document.createElement('style');
  style.textContent = hideSelectors.join(',') + '{display:none!important}' +
   '.demo-admin-banner{margin:0 0 14px;padding:10px 14px;border-radius:10px;border:1px solid var(--line,#d9d4c7);background:var(--surface-warm,#f7f4ec);font-size:13.5px;color:var(--muted,#5a6660)}';
  document.head.append(style);

  const ov = document.getElementById('admin-overview');
  if (ov && !ov.querySelector('.demo-admin-banner')) {
   const banner = document.createElement('p');
   banner.className = 'demo-admin-banner';
   banner.textContent = isUk
    ? 'Демо адміністратора: зміни в «Розібрати імпорт» і «Родині» діють лише в цій вкладці й зникають після оновлення сторінки.'
    : 'Admin demo: changes in Sort imports and Family live in this tab only and reset when you reload.';
   ov.prepend(banner);
  }
  addServerNote(document.getElementById('admin-backup'));
  addServerNote(document.getElementById('admin-settings'));
 }

 if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installAdminDemoUi);
 else installAdminDemoUi();
})(window);
