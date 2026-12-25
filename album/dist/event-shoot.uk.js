'use strict';
const EventShoot = (() => {
 let selected = new Set();
 let bound = false;

 const safe = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');

 function movablePhotos(ev) {
  if (!ev || !Array.isArray(ev.photos)) return [];
  const hidden = new Set(ev.hiddenPhotos || []);
  return ev.photos.filter(p => typeof p.id === 'string' && p.id.startsWith('upload-') && !hidden.has(p.id));
 }

 function open(ev, opts = {}, query) {
  const q = query || (s => document.querySelector(s));
  const canToggle = !!(opts.readOnly && opts.canEdit && ev);
  const wrap = q('#edit-separate-wrap');
  const box = q('#edit-separate');
  if (wrap) wrap.hidden = !canToggle;
  if (box) box.checked = !!(ev && ev.separate);

  selected = new Set();
  const moveSection = q('#edit-move-out');
  const grid = q('#move-out-grid');
  const status = q('#move-out-status');
  const btn = q('#move-out-btn');
  if (status) status.textContent = '';

  const showMoveOut = !!(canToggle && ev.separate === true);
  if (!moveSection) return;
  const photos = showMoveOut ? movablePhotos(ev) : [];
  moveSection.hidden = !showMoveOut || !photos.length;
  if (moveSection.hidden) {
   if (grid) grid.innerHTML = '';
   return;
  }
  if (grid) {
   grid.innerHTML = photos.map((p, i) => {
    const img = safe(p.thumb || p.preview || p.src || '');
    const day = safe((p.date || '').slice(0, 10));
    return `<label class="move-out-item" data-move-item="${safe(p.id)}"><img src="${img}" loading="lazy" decoding="async" alt="Фото ${i + 1}${day ? ', ' + day : ''}"><span class="move-out-check"><input type="checkbox" data-move-photo="${safe(p.id)}">Винести</span></label>`;
   }).join('');
  }
  if (btn) btn.disabled = true;
 }

 function editPayload(ev, payload, query) {
  const q = query || (s => document.querySelector(s));
  const box = q('#edit-separate');
  const wrap = q('#edit-separate-wrap');
  if (!box || !wrap || wrap.hidden || !ev) return payload;
  const next = !!box.checked;
  if (next !== (ev.separate === true)) payload.separate = next;
  return payload;
 }

 function bind(hooks, query) {
  if (bound && !query) return;
  if (!query) bound = true;
  const q = query || (s => document.querySelector(s));
  const grid = q('#move-out-grid');
  const btn = q('#move-out-btn');
  const status = q('#move-out-status');

  const syncButton = () => {
   if (btn) btn.disabled = selected.size === 0;
  };

  if (grid && grid.addEventListener) {
   grid.addEventListener('change', e => {
    const input = e.target?.closest ? e.target.closest('[data-move-photo]') : (e.target?.dataset?.movePhoto ? e.target : null);
    if (!input) return;
    const id = input.dataset.movePhoto;
    if (input.checked) selected.add(id);
    else selected.delete(id);
    input.closest?.('.move-out-item')?.classList?.toggle('is-chosen', !!input.checked);
    if (status) status.textContent = '';
    syncButton();
   });
  }

  if (btn) {
   btn.onclick = async () => {
    const ev = hooks.getEvent?.();
    if (!ev || !ev.separate) return;
    const ids = [...selected];
    if (!ids.length) {
     if (status) status.textContent = 'Виберіть фото, які потрібно винести.';
     return;
    }
    const visibleCount = (ev.photos || []).filter(p => !(ev.hiddenPhotos || []).includes(p.id)).length;
    if (ids.length >= visibleCount) {
     if (status) status.textContent = 'Залиште в цій події щонайменше одне фото або вимкніть «Тримати цю подію окремо».';
     return;
    }
    btn.disabled = true;
    if (status) status.textContent = 'Зачекайте…';
    try {
     const res = await (hooks.fetch || fetch)('/api/admin/events/' + encodeURIComponent(ev.id) + '/move-out', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({photos: ids}),
     });
     const data = await res.json();
     if (!res.ok) {
      const errMsg = typeof Locale !== 'undefined' && Locale.error ? Locale.error(data.error) : data.error;
      throw Error(errMsg || 'Не вдалося зберегти');
     }
     selected = new Set();
     if (status) status.textContent = '';
     hooks.onMoved?.(data);
    } catch (err) {
     if (status) status.textContent = err.message;
     syncButton();
    }
   };
  }
 }

 return {movablePhotos, open, editPayload, bind};
})();
if (typeof module !== 'undefined') module.exports = EventShoot;
