'use strict';
const UploadShoot = (() => {
 const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
 const SKIP = new Set(['duplicate', 'error', 'removed', 'deleted', 'dismissed']);

 function isShoot(b) {
  return !!(b && b.separate);
 }

 function todayIso() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
 }

 function validDay(v) {
  return typeof v === 'string' && DAY_RE.test(v);
 }

 function majorityDate(files) {
  const counts = new Map();
  for (const f of files || []) {
   if (SKIP.has(f.status)) continue;
   const day = typeof f.date === 'string' ? f.date.slice(0, 10) : '';
   if (!validDay(day)) continue;
   counts.set(day, (counts.get(day) || 0) + 1);
  }
  if (!counts.size) return todayIso();
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0][0];
 }

 function formatDay(day) {
  if (!validDay(day)) return '';
  const dt = new Date(day + 'T12:00:00Z');
  const loc = typeof Locale !== 'undefined' && Locale.locale ? Locale.locale : 'en-GB';
  return new Intl.DateTimeFormat(loc, {day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC'}).format(dt).replace(/\s*р\.$/, '');
 }

 function defaultTitle(day) {
  const label = formatDay(day);
  return label ? `Photo shoot · ${label}` : 'Photo shoot';
 }

 function offDateCount(files, shootDay) {
  if (!validDay(shootDay)) return 0;
  let n = 0;
  for (const f of files || []) {
   if (SKIP.has(f.status)) continue;
   const day = typeof f.date === 'string' ? f.date.slice(0, 10) : '';
   if (!validDay(day) || day !== shootDay) n++;
  }
  return n;
 }

 function offDateMessage(count, shootDay) {
  if (!count || !validDay(shootDay)) return '';
  const loc = typeof Locale !== 'undefined' ? Locale : {count: (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`};
  return `${loc.count(count, 'photo')} with a different or missing date will be placed on ${formatDay(shootDay)}.`;
 }

 function syncForm(form) {
  if (!form || !form.elements) return;
  const isNew = !form.elements.target?.value;
  const shoot = isNew && form.elements.kind?.value === 'shoot';
  const wrap = form.querySelector('#shoot-date-wrap');
  const hint = form.querySelector('#shoot-hint');
  if (wrap) wrap.hidden = !shoot;
  if (hint) hint.hidden = !shoot;
 }

 function formPayload(form) {
  const data = Object.fromEntries(new FormData(form));
  if (data.target || data.kind !== 'shoot') delete data.shootDate;
  return data;
 }

 function renderReview(batch, state, query) {
  const q = query || (s => document.querySelector(s));
  const box = q('#shoot-review');
  const dateBar = q('.upload-date');
  const shoot = isShoot(batch);
  if (dateBar) dateBar.hidden = shoot;
  if (!box) return;
  box.hidden = !shoot;
  if (!shoot) return;

  const files = batch.files || [];
  const waitingCheck = files.some(f => f.status === 'queued' || f.status === 'processing');
  if (!state.shootDateCustom && (!state.shootDate || (!waitingCheck && !state.shootDateFinal))) {
   state.shootDate = validDay(batch.shootDate) ? batch.shootDate : majorityDate(files);
   if (!waitingCheck) state.shootDateFinal = true;
  }
  if (!batch.target && !state.shootTitleCustom) {
   state.shootTitle = (batch.title || '').trim() || defaultTitle(state.shootDate);
  }

  const fields = q('#shoot-review-fields');
  const targetNote = q('#shoot-review-target-note');
  const dateInput = q('#shoot-review-date');
  const titleInput = q('#shoot-review-title');
  const note = q('#shoot-date-note');

  if (fields) fields.hidden = !!batch.target;
  if (targetNote) {
   targetNote.hidden = !batch.target || !validDay(state.shootDate);
   targetNote.textContent = batch.target && validDay(state.shootDate) ? `Adding to this photo shoot on ${formatDay(state.shootDate)}.` : '';
  }
  if (dateInput) {
   if (dateInput.value !== (state.shootDate || '')) dateInput.value = state.shootDate || '';
   dateInput.disabled = !!batch.published;
  }
  if (titleInput && !batch.target) {
   if (titleInput.value !== (state.shootTitle || '')) titleInput.value = state.shootTitle || '';
   titleInput.disabled = !!batch.published;
  }
  if (note) {
   const count = offDateCount(files, state.shootDate);
   const msg = offDateMessage(count, state.shootDate);
   note.hidden = !msg;
   note.textContent = msg;
  }
 }

 function bindReview(getBatch, getState, query) {
  const q = query || (s => document.querySelector(s));
  const dateInput = q('#shoot-review-date');
  const titleInput = q('#shoot-review-title');
  if (dateInput) {
   dateInput.oninput = () => {
    const b = getBatch();
    if (!isShoot(b)) return;
    const s = getState(b.id);
    s.shootDate = dateInput.value || '';
    s.shootDateCustom = true;
    if (!b.target && !s.shootTitleCustom && validDay(s.shootDate)) {
     s.shootTitle = defaultTitle(s.shootDate);
     if (titleInput) titleInput.value = s.shootTitle;
    }
    renderReview(b, s, q);
   };
  }
  if (titleInput) {
   titleInput.oninput = () => {
    const b = getBatch();
    if (!isShoot(b)) return;
    const s = getState(b.id);
    s.shootTitle = titleInput.value;
    s.shootTitleCustom = true;
   };
  }
 }

 function publishFields(batch, state, query) {
  if (!isShoot(batch)) return {};
  const q = query || (s => document.querySelector(s));
  const dateInput = q('#shoot-review-date');
  const titleInput = q('#shoot-review-title');
  const shootDate = (!batch.target && dateInput ? dateInput.value : '') || state.shootDate || batch.shootDate || '';
  const out = {};
  if (shootDate) out.shootDate = shootDate;
  if (!batch.target) {
   const title = (titleInput ? titleInput.value : state.shootTitle || batch.title || '').trim();
   out.title = title || defaultTitle(shootDate);
  }
  return out;
 }

 return {
  isShoot, todayIso, validDay, majorityDate, formatDay, defaultTitle,
  offDateCount, offDateMessage, syncForm, formPayload, renderReview, bindReview, publishFields,
 };
})();
if (typeof module !== 'undefined') module.exports = UploadShoot;
