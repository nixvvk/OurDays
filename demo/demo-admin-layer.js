/* In-tab Admin demo shim for the static Our Days demo folder (/demo/admin.html, /demo/admin-uk.html).
   Changes in Sort imports, Family, and Recognition live in the open tab only (plain JS memory) and vanish on reload.
   Server-only controls (passwords, invitations/computer codes, backup actions) are hidden or marked
   "Works in your own album" ONLY when pressed — never automatically on page or tab open.
   Zero external requests, zero cookies, zero counters. */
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
 const nativeFetch = root.__demoNativeFetch || prevFetch;
 const cache = {};
 let heldState = null;
 let membersState = null;
 let inboxState = null;
 let peopleBase = null;
 let recPeopleState = null;
 let recPetsState = null;
 let recData = null;
 let autoNameState = null;
 let ownAddsState = null;
 let petsState = null;
 let trainingState = null;
 let totalPhotosCache = 6;
 let heldUndoStack = {};
 let peopleUndoStack = [];
 let resultUndoMap = {};
 let seq = 0;

 async function loadStatic(name, fallback) {
  if (Object.prototype.hasOwnProperty.call(cache, name)) return structuredClone(cache[name]);
  try {
   const r = await nativeFetch(rel('api/admin/' + name + '.json'));
   if (r.ok) {
    const data = await r.json();
    cache[name] = data;
    return structuredClone(data);
   }
  } catch {}
  cache[name] = fallback;
  return structuredClone(fallback);
 }

 // Rewrite /api/admin/people/<face>/crop|picture, /api/admin/music/<id>/audio, and media URLs BEFORE fetch/parse.
 function rewriteAdminAsset(urlStr) {
  if (typeof urlStr !== 'string' || !urlStr.includes('/api/admin/')) return urlStr;
  const fm = urlStr.match(/\/api\/admin\/people\/([^/?#"']+)\/(crop|picture)/);
  if (fm) {
   const fid = decodeURIComponent(fm[1]);
   const kind = fm[2];
   const info = recData && recData.faceMedia && recData.faceMedia[fid];
   const target = info ? (kind === 'picture' ? info.picture : info.crop) : (kind === 'picture' ? './media/p001-full.jpg' : './media/p001-thumb.jpg');
   return rel(target.replace(/^\.\//, ''));
  }
  const mm = urlStr.match(/\/api\/admin\/music\/([^/?#"']+)\/audio/);
  if (mm) {
   const tid = decodeURIComponent(mm[1]);
   const map = root.__demoAudioMap || {};
   const ext = map[tid] || '.m4a';
   return rel('api/highlights/demo-show-1/audio/' + encodeURIComponent(tid) + ext);
  }
  const tm = urlStr.match(/\/api\/admin\/training\/photo\/([^/?#"']+)\/preview/);
  if (tm) {
   const slug = decodeURIComponent(tm[1]).replace(/^upload-/, '');
   return rel('media/' + slug + '-preview.jpg');
  }
  const gm = urlStr.match(/\/api\/admin\/media\/([^/?#"']+)\/full/);
  if (gm) {
   const slug = decodeURIComponent(gm[1]).replace(/^upload-/, '');
   return rel('media/' + slug + '-full.jpg');
  }
  return urlStr;
 }

 function rewriteHtmlUrls(html) {
  if (typeof html !== 'string' || !html.includes('/api/admin/')) return html;
  return html.replace(/\/api\/admin\/(?:people\/[^"'<>\s]+\/(?:crop|picture)|music\/[^"'<>\s]+\/audio|training\/photo\/[^"'<>\s]+\/preview|media\/[^"'<>\s]+\/full)/g, m => rewriteAdminAsset(m));
 }

 try {
  const imgDesc = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
  if (imgDesc && imgDesc.set) {
   Object.defineProperty(HTMLImageElement.prototype, 'src', {
    configurable: true, enumerable: imgDesc.enumerable, get: imgDesc.get,
    set(value) { imgDesc.set.call(this, rewriteAdminAsset(value)); }
   });
  }
  const htmlDesc = Object.getOwnPropertyDescriptor(Element.prototype, 'innerHTML');
  if (htmlDesc && htmlDesc.set) {
   Object.defineProperty(Element.prototype, 'innerHTML', {
    configurable: true, enumerable: htmlDesc.enumerable, get: htmlDesc.get,
    set(value) { htmlDesc.set.call(this, rewriteHtmlUrls(value)); }
   });
  }
  const origAdj = Element.prototype.insertAdjacentHTML;
  if (typeof origAdj === 'function') {
   Element.prototype.insertAdjacentHTML = function (pos, text) {
    return origAdj.call(this, pos, rewriteHtmlUrls(text));
   };
  }
 } catch {}

 async function ensureHeld() {
  if (!heldState) {
   heldState = await loadStatic('held', {
    available: true, members: [], sourceLanguage: 'en', exact: 0,
    counts: { copy: 0, frame: 0, unsure: 0 }, total: 0, offset: 0, page: 24,
    category: 'all', totals: { match: 0, document: 0, unmatched: 0 },
    compared: 0, filtered: 0, ticket: 'demo-ticket-1', unsure: []
   });
   recomputeHeldCounts();
  }
  return heldState;
 }

 async function ensureInbox() {
  if (!inboxState) inboxState = await loadStatic('inbox', { review: 0, people: 0, held: { copy: 0, frame: 0, unsure: 0 }, total: 0 });
  return inboxState;
 }

 async function ensureMembers() {
  if (!membersState) membersState = await loadStatic('members', {
   languages: ['en', 'uk'], sourceLanguage: 'en', revision: 'demo-rev-1', members: []
  });
  return membersState;
 }

 async function ensureRecognition() {
  if (!recData) {
   const [p, rp, rpet, rd, an, oa, pets, tr, counts] = await Promise.all([
    loadStatic('people', { available: true, view: 'guided', examples: {}, pets: {}, counts: { guided: 0, people: 0, done: 0, later: 0 }, groups: [], card: null }),
    loadStatic('recognition-people', { revision: 'demo-rec-1', scan: { state: 'done', job: 'demo-scan-1', done: 6, total: 6, finished: true }, members: [], folds: {} }),
    loadStatic('recognition-pets', { revision: 'demo-pet-rec-1', scan: { state: 'done', job: 'demo-pet-scan-1', done: 6, total: 6, finished: true }, members: [], folds: {} }),
    loadStatic('recognition-data', { faceMedia: {}, pages: {}, waitingQueue: [], doneQueue: [], laterQueue: [], trainingRuns: {} }),
    loadStatic('auto-name', { revision: 1, recovery: null, people: [] }),
    loadStatic('own-adds', { photos: [], total: 0, offset: 0, limit: 24, news: [], started: true }),
    loadStatic('pets', { revision: 'demo-pets-1', photos: {}, pets: [], unavailable: {}, imports: [], groups: [], skipped: [], strangers: [], assigned: [] }),
    loadStatic('training', { jobs: {}, modules: [] }),
    loadStatic('photo-counts', { totalPhotos: 6 })
   ]);
   peopleBase = p;
   recPeopleState = rp;
   recPetsState = rpet;
   recData = rd;
   autoNameState = an;
   ownAddsState = oa;
   petsState = pets;
   trainingState = tr;
   totalPhotosCache = Number(counts.totalPhotos || counts.total) || 6;
  }
 }

 function memberLabel(id) {
  const list = (membersState && membersState.members) || (root.AlbumSettings && root.AlbumSettings.members) || [];
  const found = list.find(m => m && m.id === id);
  if (!found || !found.name) return id;
  return (uk() ? (found.name.uk || found.name.en) : (found.name.en || found.name.uk)) || id;
 }

 function syncRecognitionCounts() {
  if (!recPeopleState || !recData) return;
  for (const m of recPeopleState.members || []) {
   const pg = (recData.pages && recData.pages[m.id]) || {};
   m.confirmed = (pg.confirmed || []).length;
   m.found = (pg.found || []).length;
   m.waiting = (pg.waiting || []).length;
   m.tagged = (pg.tagged || []).length;
  }
  for (const m of (recPetsState && recPetsState.members) || []) {
   const pg = (recData.pages && recData.pages[m.id]) || {};
   m.confirmed = (pg.confirmed || []).length;
   m.found = (pg.found || []).length;
   m.waiting = (pg.waiting || []).length;
   m.tagged = (pg.tagged || []).length;
  }
  const wCount = (recData.waitingQueue || []).length;
  const lCount = (recData.laterQueue || []).length;
  if (recPeopleState.folds) {
   recPeopleState.folds.open = { groups: wCount, faces: wCount };
   recPeopleState.folds.later = { groups: lCount, faces: lCount };
  }
  if (inboxState) inboxState.people = wCount;
 }

 function buildPeopleView(reqView, reqPerson, reqOffset) {
  let view = reqView || 'guided';
  if (view === 'start') view = 'guided';
  const person = reqPerson || '';
  const wait = recData.waitingQueue || [];
  const done = recData.doneQueue || [];
  const later = recData.laterQueue || [];

  let pool;
  if (view === 'done') pool = done;
  else if (person === '@later' || view === 'later') pool = later;
  else if (person === '@unknown') pool = wait.filter(c => !c.member);
  else if (person === '@named') pool = wait.filter(c => !!c.member);
  else if (person && !person.startsWith('@')) pool = wait.filter(c => c.member === person);
  else pool = wait;

  const offset = Math.max(0, Math.min(Number(reqOffset) || 0, Math.max(0, pool.length - 1)));
  const card = pool.length ? structuredClone(pool[offset]) : null;
  const byMember = { '': 0 };
  for (const k of Object.keys(peopleBase.examples || {})) byMember[k] = 0;
  for (const c of wait) {
   const k = c.member || '';
   byMember[k] = (byMember[k] || 0) + 1;
  }
  const groups = pool.map((c, i) => ({
   offset: i,
   face: c.faces && c.faces[0] ? c.faces[0].id : 'demo-f01',
   member: c.member || '',
   count: c.faces ? c.faces.length : 1,
   events: 1
  }));
  const guided = {
   ...(peopleBase.guided || { number: 1, prior: 0, normal: 3, max: 5, used: 0, size: 3, more: false, why: 'missing', newNames: 0, events: 0 }),
   ready: wait.length === 0
  };
  const lastUndo = peopleUndoStack.length ? peopleUndoStack[peopleUndoStack.length - 1].token : null;
  return {
   available: true,
   revision: 'demo-people-' + (seq + 1),
   view,
   person,
   offset,
   total: pool.length,
   refreshing: false,
   waitingIndex: 0,
   canVerify: false,
   undo: lastUndo,
   examples: { ...(peopleBase.examples || {}) },
   pets: structuredClone(peopleBase.pets || {}),
   counts: { guided: wait.length, people: wait.length, done: done.length, later: later.length },
   byMember,
   directory: {
    '@named': wait.filter(c => !!c.member).length,
    '@unknown': wait.filter(c => !c.member).length,
    '@later': later.length
   },
   guided,
   groups,
   card
  };
 }

 function applyPeopleDecision(body) {
  const action = body.action || '';
  if (action === 'undo') {
   const snap = peopleUndoStack.pop();
   if (snap) {
    recData.waitingQueue = snap.waitingQueue;
    recData.doneQueue = snap.doneQueue;
    recData.laterQueue = snap.laterQueue;
    recData.pages = snap.pages;
    peopleBase.examples = snap.examples;
    peopleBase.guided = snap.guided;
    syncRecognitionCounts();
   }
   return buildPeopleView(body.view, body.person, body.offset);
  }

  const faceSet = new Set(Array.isArray(body.faces) ? body.faces.map(String) : []);
  if (!faceSet.size) return buildPeopleView(body.view, body.person, body.offset);

  const token = 'demo-pu-' + (++seq);
  peopleUndoStack.push({
   token,
   waitingQueue: structuredClone(recData.waitingQueue),
   doneQueue: structuredClone(recData.doneQueue),
   laterQueue: structuredClone(recData.laterQueue),
   pages: structuredClone(recData.pages),
   examples: structuredClone(peopleBase.examples),
   guided: structuredClone(peopleBase.guided)
  });

  function pullCard(queue) {
   const idx = queue.findIndex(c => (c.faces || []).some(f => faceSet.has(String(f.id))));
   return idx >= 0 ? queue.splice(idx, 1)[0] : null;
  }

  const fromDone = body.view === 'done';
  const fromLater = body.person === '@later' || body.view === 'later';
  let card = fromDone ? pullCard(recData.doneQueue) : fromLater ? pullCard(recData.laterQueue) : pullCard(recData.waitingQueue);
  if (!card) card = pullCard(recData.waitingQueue) || pullCard(recData.laterQueue) || pullCard(recData.doneQueue);

  if (card) {
   const chosenMember = body.member || card.member || '';
   const face = card.faces[0];
   const media = (face && recData.faceMedia && recData.faceMedia[face.id]) || {};
   // Remove from previous waiting page if present.
   if (card.member && recData.pages[card.member]) {
    recData.pages[card.member].waiting = (recData.pages[card.member].waiting || []).filter(p => !faceSet.has(String(p.face)));
   }
   if (action === 'confirm' && chosenMember) {
    const moved = structuredClone(card);
    moved.member = chosenMember;
    moved.faces.forEach(f => { f.assigned = [chosenMember]; });
    recData.doneQueue.unshift(moved);
    peopleBase.examples[chosenMember] = (peopleBase.examples[chosenMember] || 0) + moved.faces.length;
    if (recData.pages[chosenMember]) {
     recData.pages[chosenMember].confirmed.unshift({
      photo: face.photo, face: face.id, date: face.date, datePrecision: face.datePrecision || 'day',
      place: face.place || '', eventTitle: face.event || '',
      thumb: media.crop || './media/p001-thumb.jpg', crop: media.crop || './media/p001-thumb.jpg',
      full: media.picture || './media/p001-full.jpg', canRemove: true, own: false
     });
    }
    if (peopleBase.guided) {
     peopleBase.guided.used = (peopleBase.guided.used || 0) + 1;
     peopleBase.guided.newNames = (peopleBase.guided.newNames || 0) + 1;
     peopleBase.guided.events = (peopleBase.guided.events || 0) + 1;
    }
   } else if (action === 'reject' || action === 'later') {
    const moved = structuredClone(card);
    if (action === 'reject') moved.member = '';
    recData.laterQueue.unshift(moved);
    if (peopleBase.guided && !fromLater && !fromDone) peopleBase.guided.used = (peopleBase.guided.used || 0) + 1;
   } else if (action === 'dismiss') {
    const moved = structuredClone(card);
    moved.member = '';
    recData.doneQueue.unshift(moved);
    if (peopleBase.guided && !fromDone) peopleBase.guided.used = (peopleBase.guided.used || 0) + 1;
   } else if (action === 'reopen') {
    recData.waitingQueue.unshift(card);
    if (card.member && recData.pages[card.member]) {
     recData.pages[card.member].confirmed = (recData.pages[card.member].confirmed || []).filter(p => !faceSet.has(String(p.face)));
     recData.pages[card.member].waiting.unshift({
      photo: face.photo, face: face.id, date: face.date, datePrecision: face.datePrecision || 'day',
      place: face.place || '', eventTitle: face.event || '',
      thumb: media.crop || './media/p001-thumb.jpg', crop: media.crop || './media/p001-thumb.jpg',
      full: media.picture || './media/p001-full.jpg', canRemove: true, own: false
     });
    }
   }
   syncRecognitionCounts();
  }
  return buildPeopleView(body.view, body.person, body.offset);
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
  const prevLast = heldState.last ? { ...heldState.last } : null;
  heldState.unsure = items.filter(x => !wanted.has(x.id));
  recomputeHeldCounts();
  const token = 'demo-undo-' + (++seq);
  const isAdd = actionName === 'add';
  heldState.last = {
   batch: token,
   at: new Date().toISOString(),
   manual: isAdd,
   added: isAdd ? removed.length : 0,
   photos: removed.length,
  };
  heldUndoStack[token] = { items: removed, action: actionName, prevLast };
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
   return jsonResponse({ configured: true, authenticated: true, accounts: false, name: 'Demo', waiting: inbox.total || 0 });
  }
  if (p === '/api/admin/optional-tools') {
   await ensureRecognition();
   return jsonResponse({ people: 'indexed', screening: 'configured', available: true });
  }
  if (p === '/api/admin/inbox') return jsonResponse(await ensureInbox());
  if (p === '/api/admin/tell-us') return jsonResponse({ ask: false, done: true, failed: false });
  if (p === '/api/admin/uploads/batches') return jsonResponse({ batches: [] });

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
   let ids = extractHeldIds(body);
   if (!ids.length && body.ticket) ids = (heldState.unsure || []).map(x => x.id);
   const { removed, token } = removeHeldIds(ids, body.action || 'dismiss');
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
   const token = body.token || body.batch;
   const saved = token && heldUndoStack[token];
   if (saved) {
    delete heldUndoStack[token];
    const have = new Set(heldState.unsure.map(x => x.id));
    for (const item of saved.items) if (!have.has(item.id)) heldState.unsure.unshift(item);
    heldState.last = saved.prevLast || null;
    recomputeHeldCounts();
    return jsonResponse({ ok: true, restored: saved.items.length, returned: saved.items.length, taken: 0, total: heldState.total });
   }
   return jsonResponse({ ok: true, restored: 0, returned: 0, taken: 0, total: heldState.total });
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

  // Recognition: People Teach queue (Yes / No / Later / Undo live in-tab).
  if (p === '/api/admin/people/videos') {
   return jsonResponse({ waiting: false, offset: 0, total: 0, faces: [], videos: [], members: [], counts: { todo: 0, named: 0, aside: 0, ready: 0 }, checks: [] });
  }
  if (p === '/api/admin/people') {
   await ensureRecognition(); await ensureMembers();
   return jsonResponse(buildPeopleView(u.searchParams.get('view') || 'guided', u.searchParams.get('person') || '', Number(u.searchParams.get('offset')) || 0));
  }
  if (p === '/api/admin/people/decide' && method === 'POST') {
   await ensureRecognition(); await ensureMembers(); await ensureInbox();
   return jsonResponse(applyPeopleDecision(parseBody(init)));
  }

  // Recognition: Results overview, per-member lists, "This isn't <Name>", and Undo.
  if (p === '/api/admin/recognition/results') {
   await ensureRecognition();
   const kind = u.searchParams.get('kind') === 'pets' ? 'pets' : 'people';
   return jsonResponse(structuredClone(kind === 'pets' ? recPetsState : recPeopleState));
  }
  if (p === '/api/admin/recognition/results/undo' && method === 'POST') {
   await ensureRecognition();
   const body = parseBody(init);
   const saved = body.batch && resultUndoMap[body.batch];
   if (saved) {
    delete resultUndoMap[body.batch];
    const list = recData.pages[saved.member] && recData.pages[saved.member][saved.view];
    if (list) list.splice(Math.min(saved.idx, list.length), 0, saved.item);
    const mObj = (recPeopleState.members || []).find(m => m.id === saved.member);
    if (mObj && mObj.audit && saved.wasPaused !== undefined) {
     mObj.audit.paused = saved.wasPaused;
     mObj.paused = !!saved.wasPaused;
    }
    syncRecognitionCounts();
   }
   return jsonResponse({ ok: true });
  }
  const notMatch = p.match(/^\/api\/admin\/recognition\/results\/([^/]+)\/not$/);
  if (notMatch && method === 'POST') {
   await ensureRecognition();
   const memberId = decodeURIComponent(notMatch[1]);
   const body = parseBody(init);
   const view = body.view || 'found';
   const list = (recData.pages[memberId] && recData.pages[memberId][view]) || [];
   const idx = list.findIndex(it => (body.face != null && String(it.face) === String(body.face)) || it.photo === body.photo);
   let removed = null;
   if (idx >= 0) removed = list.splice(idx, 1)[0];
   const batch = 'demo-not-' + (++seq);
   const mObj = (recPeopleState.members || []).find(m => m.id === memberId);
   const wasPaused = mObj && mObj.audit ? mObj.audit.paused : undefined;
   if (removed) {
    resultUndoMap[batch] = { member: memberId, view, item: removed, idx, wasPaused };
    if (view === 'found' && mObj && mObj.audit) {
     mObj.audit.paused = 'correction';
     mObj.paused = true;
    }
    syncRecognitionCounts();
   }
   return jsonResponse({ ok: true, batch, paused: view === 'found', sentBack: !!(removed && removed.own), stayed: false, others: 0 });
  }
  const resMemberMatch = p.match(/^\/api\/admin\/recognition\/results\/([^/]+)$/);
  if (resMemberMatch) {
   await ensureRecognition();
   const memberId = decodeURIComponent(resMemberMatch[1]);
   const view = u.searchParams.get('view') || 'confirmed';
   const offset = Math.max(0, Number(u.searchParams.get('offset')) || 0);
   const limit = Math.max(1, Number(u.searchParams.get('limit')) || 24);
   const list = (recData.pages[memberId] && recData.pages[memberId][view]) || [];
   return jsonResponse({
    member: memberId, view, offset, total: list.length,
    revision: 'demo-rec-' + (seq + 1),
    photos: structuredClone(list.slice(offset, offset + limit))
   });
  }

  // Recognition: Automatic naming & OwnAdds ("Set by the system", "Remove name", "Back to Sort imports").
  if (p === '/api/admin/people/auto-name') {
   await ensureRecognition(); await ensureMembers();
   const who = u.searchParams.get('member') || '';
   const people = (autoNameState.people || [])
    .filter(x => !who || x.member === who)
    .map(x => ({ ...structuredClone(x), name: memberLabel(x.member) }));
   return jsonResponse({ revision: autoNameState.revision || 1, recovery: null, people });
  }
  if (p === '/api/admin/people/auto-name/remove' && method === 'POST') {
   await ensureRecognition();
   const body = parseBody(init);
   const person = (autoNameState.people || []).find(x => x.member === body.member);
   if (person) {
    person.recent = (person.recent || []).filter(r => String(r.face) !== String(body.face));
    person.total = person.recent.length;
    person.paused = true;
    person.enabled = false;
   }
   if (recData.pages[body.member] && recData.pages[body.member].found) {
    recData.pages[body.member].found = recData.pages[body.member].found.filter(r => String(r.face) !== String(body.face));
   }
   syncRecognitionCounts();
   return jsonResponse({ ok: true, paused: true, sentBack: true, stayed: false });
  }
  if (p === '/api/admin/people/auto-name/toggle' && method === 'POST') {
   await ensureRecognition();
   const body = parseBody(init);
   const person = (autoNameState.people || []).find(x => x.member === body.member);
   if (person) person.enabled = !!body.enabled;
   return jsonResponse({ ok: true, enabled: !!(person && person.enabled) });
  }
  if (p === '/api/admin/people/auto-name/added') {
   await ensureRecognition();
   const who = u.searchParams.get('member') || '';
   const offset = Math.max(0, Number(u.searchParams.get('offset')) || 0);
   const limit = 24;
   const all = (ownAddsState.photos || []).filter(it => !who || (it.names || []).includes(who));
   return jsonResponse({
    photos: structuredClone(all.slice(offset, offset + limit)),
    total: all.length, offset, limit, news: [], started: true
   });
  }
  if (p === '/api/admin/people/auto-name/back' && method === 'POST') {
   await ensureRecognition();
   const body = parseBody(init);
   ownAddsState.photos = (ownAddsState.photos || []).filter(it => it.photo !== body.photo);
   ownAddsState.total = ownAddsState.photos.length;
   return jsonResponse({ ok: true, sentBack: true, stayed: false });
  }
  if (p === '/api/admin/people/auto-name/news') return jsonResponse({ items: [], people: [] });
  if (p === '/api/admin/people/other-faces') return jsonResponse({ items: [], total: 0, offset: 0, revision: 1 });

  // Pets & Training.
  if (p === '/api/admin/pets') {
   await ensureRecognition();
   return jsonResponse(structuredClone(petsState));
  }
  if (p === '/api/admin/pets/scan') {
   await ensureRecognition();
   if (method === 'POST') return jsonResponse({ error: SERVER_ONLY() }, 400);
   return jsonResponse({ available: true, state: 'done', checked: totalPhotosCache, total: totalPhotosCache, saved: 0, candidates: 0, errors: 0 });
  }
  if (p === '/api/admin/training') {
   await ensureRecognition();
   return jsonResponse(structuredClone(trainingState));
  }
  if (p === '/api/admin/training/hidden') return jsonResponse({ items: [], total: 0, offset: 0, limit: 48, revision: 1 });
  const runsMatch = p.match(/^\/api\/admin\/training\/([^/]+)\/runs$/);
  if (runsMatch) {
   await ensureRecognition();
   const mod = decodeURIComponent(runsMatch[1]);
   const data = (recData.trainingRuns && recData.trainingRuns[mod]) || { runs: [], versions: [1], revision: 1 };
   return jsonResponse(structuredClone(data));
  }
  const roundMatch = p.match(/^\/api\/admin\/training\/([^/]+)\/round$/);
  if (roundMatch) return jsonResponse({ module: decodeURIComponent(roundMatch[1]), question: null, answered: 0, total: 0, revision: 1 });

  // Privacy check, Documents, Scans & Photo tools (clean GET states — zero errors or toasts on open).
  if (p === '/api/admin/review') return jsonResponse(await loadStatic('review', { kinds: { document: { total: 0, items: [] }, sensitive: { total: 0, items: [] } }, page: 120 }));
  if (p === '/api/admin/privacy-scan') {
   await ensureRecognition();
   if (method === 'POST') return jsonResponse({ error: SERVER_ONLY() }, 400);
   return jsonResponse({ available: true, state: 'done', checked: totalPhotosCache, total: totalPhotosCache, hidden: 0, skipped: 0, errors: 0, threshold: 0.70 });
  }
  if (p === '/api/admin/document-scan') {
   await ensureRecognition();
   if (method === 'POST') return jsonResponse({ error: SERVER_ONLY() }, 400);
   return jsonResponse({ available: true, state: 'done', checked: totalPhotosCache, total: totalPhotosCache, found: 0, unsure: 0, skipped: 0, errors: 0 });
  }
  if (p === '/api/admin/turns') {
   await ensureRecognition();
   if (method === 'POST') return jsonResponse({ error: SERVER_ONLY() }, 400);
   return jsonResponse({ available: true, state: 'done', checked: totalPhotosCache, total: totalPhotosCache, changed: 0, errors: 0, remaining: 0, offset: 0, suggestions: [] });
  }
  if (p === '/api/admin/dates') return jsonResponse({ available: true, missing: [], total: 0, undo: null });
  if (p === '/api/admin/series/wider') return jsonResponse({ available: true, open: 0, series: [], collapse: true, undo: null });
  if (p === '/api/admin/stacks') return jsonResponse({ available: true, total: 0, tucked: 0, offset: 0, stacks: [], last: null });
  if (p === '/api/admin/stacks/compact') return jsonResponse({ available: true, open: 0 });
  if (p === '/api/admin/event-covers') return jsonResponse({ available: true, offset: 0, total: 0, card: null, revision: 'demo-1', undo: null });

  // Overview, Activity log, Highlights, Music, Homes, Settings, Backup.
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
   const data = await loadStatic('settings', { site: (root.AlbumSettings && root.AlbumSettings.site) || {}, base: {} });
   const design = typeof root.__demoEffectiveDesign === 'function' ? root.__demoEffectiveDesign() : null;
   if (design && data && data.site) {
    data.site.design = design;
    data.site.festive = design === 'christmas';
   }
   return jsonResponse(data);
  }
  if (p === '/api/admin/homes') return jsonResponse(await loadStatic('homes', { homes: [], grouping: {} }));
  if (p === '/api/admin/homes/questions') return jsonResponse({ total: 0, questions: [] });
  if (p === '/api/admin/hidden') return jsonResponse(await loadStatic('activity', { years: [], removedEvents: [], log: [] }));
  if (p === '/api/admin/removed') return jsonResponse({ events: [] });
  if (p === '/api/admin/log') return jsonResponse({ entries: [] });
  if (p === '/api/admin/own-adds') return jsonResponse({ people: [], total: 0 });
  if (p === '/api/admin/photo-counts') return jsonResponse(await loadStatic('photo-counts', { total: totalPhotosCache, breakdown: [] }));
  if (p === '/api/admin/music') return jsonResponse(await loadStatic('music', { tracks: [] }));
  if (p === '/api/admin/highlights') return jsonResponse(await loadStatic('highlights', { highlights: [] }));
  if (p === '/api/admin/accounts') return jsonResponse({ accounts: [] });
  if (p === '/api/admin/import/people') return jsonResponse({ offered: false, people: [] });
  if (p === '/api/admin/imports/clients' || p === '/api/admin/import/clients') return jsonResponse({ available: false, clients: [] });
  if (p === '/api/admin/imports/progress' || p === '/api/admin/processing') return jsonResponse({ active: false, running: false, stages: [], batches: [] });
  if (p === '/api/admin/space') return jsonResponse({ available: false });
  if (p === '/api/admin/videos/held') return jsonResponse({ videos: [], total: 0, page: 24, offset: 0, few: 0, groups: {} });

  if (method !== 'GET' && method !== 'HEAD') return jsonResponse({ error: SERVER_ONLY() }, 400);
  return jsonResponse({ ok: true, demo: true });
 };

 function addNote(section, text) {
  if (!section || section.querySelector('.demo-server-note')) return;
  const note = document.createElement('p');
  note.className = 'muted demo-server-note';
  note.textContent = text;
  const h = section.querySelector('h2, h3');
  if (h) h.after(note);
  else section.prepend(note);
 }

 function installAdminDemoUi() {
  const isUk = uk();
  const langSelect = document.getElementById('language');
  if (langSelect) {
   langSelect.value = isUk ? 'uk' : 'en';
   langSelect.onchange = () => {
    const target = langSelect.value === 'uk' ? 'admin-uk.html' : 'admin.html';
    location.assign(rel(target) + location.search + location.hash);
   };
  }

  const albumTarget = rel(isUk ? 'uk.html' : './');
  document.querySelectorAll('a.brand, a.ov-open, header a[href="./"], header a[href="./uk.html"], a[href="/"], a[href="/uk.html"]').forEach(a => {
   a.href = albumTarget;
  });

  // Hide server-only controls: sign out, passwords/accounts, computer codes, upload button, backup actions, preview limits.
  const hideSelectors = [
   '#admin-logout', '#logout', '[data-logout]', '.care-add',
   'a[data-tool="accounts"]', '#admin-accounts',
   '[data-import-slot]', '#import-people-section',
   '#backup-save', '#backup-run', '#backup-clear', '#backup-drill-run', '#backup-folder',
   '#backup-form button', '#backup-form input',
   '#admin-settings button[type="submit"]', '#settings-reset',
   '#tell-us', '#tell-us-report',
   'a[href*="upload.html"]', 'a[href*="upload-uk.html"]',
   'a[href*="known-limits.txt"]'
  ];
  const style = document.createElement('style');
  style.textContent = hideSelectors.join(',') + '{display:none!important}' +
   '#care-view>section.empty-panel>.demo-server-note{display:block!important;margin-top:10px}' +
   '.demo-admin-banner{margin:0 0 14px;padding:10px 14px;border-radius:10px;border:1px solid var(--line,#d9d4c7);background:var(--surface-warm,#f7f4ec);font-size:13.5px;color:var(--muted,#5a6660)}';
  document.head.append(style);

  const ov = document.getElementById('admin-overview');
  if (ov && !ov.querySelector('.demo-admin-banner')) {
   const banner = document.createElement('p');
   banner.className = 'demo-admin-banner';
   banner.textContent = isUk
    ? 'Демо адміністратора: зміни в «Розібрати імпорт», «Родині» та «Розпізнаванні» діють лише в цій вкладці й зникають після оновлення сторінки.'
    : 'Admin demo: changes in Sort imports, Family, and Recognition live in this tab only and reset when you reload.';
   ov.prepend(banner);
  }

  // One-sentence explanations for tools that are empty in the demo, plus server-only notes.
  const exampleNumbersNote = isUk
   ? 'Числа тут — приклад для демо. Ваш власний альбом вимірює свої.'
   : 'Example numbers for this demo. Your own album measures its own.';
  const toolNotes = {
   'people-report': exampleNumbersNote,
   'admin-training': exampleNumbersNote,
   'admin-review': isUk
    ? 'У вашому власному альбомі цей інструмент знаходить особисті фото й дає змогу приховати їх до показу родині.'
    : 'In your own album, this checks for private or intimate photos and lets you hide them before the family sees them.',
   'admin-documents': isUk
    ? 'У вашому власному альбомі цей інструмент знаходить чеки, квитки й знімки екрана, щоб вони не потрапляли до стрічки.'
    : 'In your own album, this finds receipts, tickets, and screenshots so they stay out of the family timeline.',
   'admin-covers': isUk
    ? 'У вашому власному альбомі тут можна вибрати найкращу обкладинку для кожної події та навчити альбом вашим уподобанням.'
    : 'In your own album, this lets you pick the best cover photo for each event and teaches the album your preferences.',
   'admin-removed': isUk
    ? 'У вашому власному альбомі видалені зі стрічки події зберігаються тут, і їх можна відновити в будь-який момент.'
    : 'In your own album, events removed from the timeline stay here so you can restore them anytime.',
   'admin-series': isUk
    ? 'У вашому власному альбомі цей інструмент об’єднує серії схожих кадрів у стоси, зберігаючи всі оригінали.'
    : 'In your own album, this groups burst shots and near-duplicates into stacks while keeping every original.',
   'admin-stacks': isUk
    ? 'У вашому власному альбомі тут можна змінювати головний кадр стосів або розгортати їх назад на окремі фото.'
    : 'In your own album, this lets you pick the shown frame of any photo stack or separate stacked shots again.',
   'admin-turns': isUk
    ? 'У вашому власному альбомі цей інструмент знаходить перевернуті фото й зберігає правильний поворот.'
    : 'In your own album, this finds sideways or upside-down photos and saves corrected rotations.',
   'admin-dates': isUk
    ? 'У вашому власному альбомі тут можна виправляти відсутні чи хибні дати зйомки на старих знімках та імпортах.'
    : 'In your own album, this fixes missing or wrong capture dates on scanned prints and old imports.',
   'admin-hidden': isUk
    ? 'У вашому власному альбомі приховані від родини фото та відео зберігаються тут, щоб ви могли їх повернути або видалити.'
    : 'In your own album, photos and videos hidden from the family view stay here so you can restore or delete them.',
   'admin-backup': isUk
    ? 'У вашому власному альбомі тут налаштовуються регулярні резервні копії на інший диск. Збереження працює у вашому альбомі.'
    : 'In your own album, this backs up your photos and settings to a second drive. Saving changes works in your own album.',
   'admin-settings': SERVER_ONLY()
  };
  for (const [id, text] of Object.entries(toolNotes)) {
   addNote(document.getElementById(id), text);
  }
 }

 if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', installAdminDemoUi);
 else installAdminDemoUi();
})(window);
