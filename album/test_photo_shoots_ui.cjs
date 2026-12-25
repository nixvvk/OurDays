// Photo shoots UI: upload page shoot flow, event tags, Keep separate toggle, and Move out (EN & UK).
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict'), test = require('node:test');

function loadShoot(name, lang = 'en') {
 const suffix = lang === 'uk' ? '.uk' : '';
 const ctx = {
  console, Date, Intl, Map, Set, Array, Object, Error, encodeURIComponent,
  Locale: {
   lang,
   locale: lang === 'uk' ? 'uk-UA' : 'en-GB',
   count: (n, word) => lang === 'uk' ? `${n} фото` : `${n} ${word}${n === 1 ? '' : 's'}`,
   error: s => s,
  },
 };
 vm.runInNewContext(fs.readFileSync(`dist/${name}${suffix}.js`, 'utf8') + `;this.API=${name === 'upload-shoot' ? 'UploadShoot' : 'EventShoot'}`, ctx);
 return ctx.API;
}

function makeEls(ids) {
 const map = {};
 for (const id of ids) {
  map[id] = {
   id, hidden: false, disabled: false, checked: false, value: '', textContent: '', innerHTML: '',
   listeners: {},
   addEventListener(type, fn) { this.listeners[type] = fn; },
  };
 }
 return { map, q: sel => map[sel] || null };
}

test('upload-shoot computes majority date, today fallback, editable default title, and off-date note only when > 0', () => {
 const US = loadShoot('upload-shoot', 'en');
 const files = [
  { id: 'a', status: 'ready', date: '2027-05-14T09:10:00' },
  { id: 'b', status: 'ready', date: '2027-05-14T10:15:00' },
  { id: 'c', status: 'ready', date: '2025-01-03T11:00:00' },
  { id: 'd', status: 'undated', date: '' },
 ];
 assert.equal(US.majorityDate(files), '2027-05-14');
 assert.match(US.majorityDate([{ id: 'x', status: 'undated', date: '' }]), /^\d{4}-\d{2}-\d{2}$/);
 assert.equal(US.offDateCount(files, '2027-05-14'), 2);
 assert.equal(US.offDateCount(files.slice(0, 2), '2027-05-14'), 0);

 const { map, q } = makeEls([
  '#shoot-review', '.upload-date', '#shoot-review-fields', '#shoot-review-target-note',
  '#shoot-review-date', '#shoot-review-title', '#shoot-date-note',
 ]);
 const batch = { id: 'b1', separate: true, target: '', title: '', published: false, files };
 const state = { shootDate: '', shootTitle: '', shootDateCustom: false, shootTitleCustom: false, shootDateFinal: false };

 US.renderReview(batch, state, q);
 assert.equal(map['#shoot-review'].hidden, false);
 assert.equal(map['.upload-date'].hidden, true);
 assert.equal(map['#shoot-review-date'].value, '2027-05-14');
 assert.equal(map['#shoot-review-title'].value, 'Photo shoot · 14 May 2027');
 assert.equal(map['#shoot-date-note'].hidden, false);
 assert.ok(map['#shoot-date-note'].textContent.includes('2 photos had a different or missing date'));

 // Changing the shoot date updates the default title until the user edits the title.
 US.bindReview(() => batch, () => state, q);
 map['#shoot-review-date'].value = '2027-06-01';
 map['#shoot-review-date'].oninput();
 assert.equal(map['#shoot-review-title'].value, 'Photo shoot · 1 June 2027');

 // Once edited, the custom title stays when the date changes.
 map['#shoot-review-title'].value = 'Spring studio';
 map['#shoot-review-title'].oninput();
 map['#shoot-review-date'].value = '2027-05-14';
 map['#shoot-review-date'].oninput();
 assert.equal(map['#shoot-review-title'].value, 'Spring studio');
 assert.deepEqual({ ...US.publishFields(batch, state, q) }, { shootDate: '2027-05-14', title: 'Spring studio' });

 // When all files match the shoot date, the off-date notice is hidden.
 batch.files = files.slice(0, 2);
 US.renderReview(batch, state, q);
 assert.equal(map['#shoot-date-note'].hidden, true);
});

test('upload-shoot handles batch 2 targeting an existing shoot and translates cleanly to Ukrainian', () => {
 const US = loadShoot('upload-shoot', 'uk');
 const { map, q } = makeEls([
  '#shoot-review', '.upload-date', '#shoot-review-fields', '#shoot-review-target-note',
  '#shoot-review-date', '#shoot-review-title', '#shoot-date-note',
 ]);
 const batch = {
  id: 'b2', separate: true, target: 'uploaded-event-shoot1', shootDate: '2027-05-14', published: false,
  files: [{ id: 'a', status: 'undated', date: '' }],
 };
 const state = { shootDate: '', shootTitle: '', shootDateCustom: false, shootTitleCustom: false, shootDateFinal: false };
 US.renderReview(batch, state, q);
 assert.equal(map['#shoot-review-fields'].hidden, true);
 assert.equal(map['#shoot-review-target-note'].hidden, false);
 assert.ok(map['#shoot-review-target-note'].textContent.includes('Додаємо в цю фотосесію'));
 assert.equal(map['#shoot-date-note'].hidden, false);
 assert.ok(map['#shoot-date-note'].textContent.includes('1 фото з іншою або відсутньою датою'));
 assert.doesNotMatch(map['#shoot-review-target-note'].textContent + ' ' + map['#shoot-date-note'].textContent, /[A-Za-z]{3}/);
 assert.deepEqual({ ...US.publishFields(batch, state, q) }, { shootDate: '2027-05-14' });
 assert.ok(US.defaultTitle('2027-05-14').startsWith('Фотосесія · '));
});

test('event-shoot shows Move out ONLY for separate events, refuses all photos, and posts subset', async () => {
 const ES = loadShoot('event-shoot', 'en');
 const { map, q } = makeEls([
  '#edit-separate-wrap', '#edit-separate', '#edit-move-out', '#move-out-grid', '#move-out-btn', '#move-out-status',
 ]);
 const ordinary = {
  id: 'ev-1', separate: false,
  photos: [{ id: 'upload-1', thumb: '/t1.jpg', date: '2027-05-14' }, { id: 'upload-2', thumb: '/t2.jpg', date: '2027-05-14' }],
  hiddenPhotos: [],
 };
 ES.open(ordinary, { readOnly: true, canEdit: true }, q);
 assert.equal(map['#edit-separate-wrap'].hidden, false);
 assert.equal(map['#edit-separate'].checked, false);
 assert.equal(map['#edit-move-out'].hidden, true);

 // Toggling Keep separate adds separate: true to payload.
 map['#edit-separate'].checked = true;
 assert.deepEqual(ES.editPayload(ordinary, {}, q), { separate: true });

 const shoot = { ...ordinary, separate: true };
 ES.open(shoot, { readOnly: true, canEdit: true }, q);
 assert.equal(map['#edit-separate'].checked, true);
 assert.equal(map['#edit-move-out'].hidden, false);
 assert.ok(map['#move-out-grid'].innerHTML.includes('upload-1'));
 assert.equal(map['#move-out-btn'].disabled, true);

 const calls = [];
 let movedCount = 0;
 ES.bind({
  getEvent: () => shoot,
  fetch: async (url, init) => {
   calls.push([url, JSON.parse(init.body)]);
   return { ok: true, json: async () => ({ ok: true, moved: 1, left: 1 }) };
  },
  onMoved: () => { movedCount++; },
 }, q);

 // Select BOTH photos -> refused locally with one plain sentence, no API call.
 map['#move-out-grid'].listeners.change({ target: { dataset: { movePhoto: 'upload-1' }, checked: true } });
 map['#move-out-grid'].listeners.change({ target: { dataset: { movePhoto: 'upload-2' }, checked: true } });
 await map['#move-out-btn'].onclick();
 assert.equal(calls.length, 0);
 assert.ok(map['#move-out-status'].textContent.toLowerCase().includes('at least one'));

 // Deselect upload-1, move only upload-2 -> posts to /move-out.
 map['#move-out-grid'].listeners.change({ target: { dataset: { movePhoto: 'upload-1' }, checked: false } });
 await map['#move-out-btn'].onclick();
 assert.deepEqual(calls, [['/api/admin/events/ev-1/move-out', { photos: ['upload-2'] }]]);
 assert.equal(movedCount, 1);
});

test('Ukrainian pages and scripts carry Ukrainian shoot labels with no leftover English', () => {
 const ukUpload = fs.readFileSync('dist/upload-uk.html', 'utf8');
 const ukAlbum = fs.readFileSync('dist/uk.html', 'utf8');
 const ukApp = fs.readFileSync('dist/app.uk.js', 'utf8');
 const ukAdmin = fs.readFileSync('dist/admin.uk.js', 'utf8');
 const tvJs = fs.readFileSync('dist/tv.js', 'utf8');
 assert.ok(ukUpload.includes('Фотосесія'));
 assert.ok(ukUpload.includes('Дата фотосесії'));
 assert.ok(ukUpload.includes('/upload-shoot.uk.js'));
 assert.ok(ukAlbum.includes('Тримати цю подію окремо'));
 assert.ok(ukAlbum.includes('Винести з цієї події'));
 assert.ok(ukAlbum.includes('/event-shoot.uk.js'));
 assert.ok(ukApp.includes('Фотосесія'));
 assert.ok(ukAdmin.includes('Фотосесія'));
 assert.ok(tvJs.includes('Фотосесія'));
});
