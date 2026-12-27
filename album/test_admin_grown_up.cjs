'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const DIST = path.join(__dirname, 'dist');

function makeDom(initial) {
 const nodes = new Map();
 class El {
  constructor(id, attrs = {}) {
   this.id = id || '';
   this.className = '';
   this.hidden = true;
   this.disabled = false;
   this.checked = false;
   this.value = '';
   this.textContent = '';
   this.dataset = {};
   this._html = '';
   this.children = [];
   this.attrs = { ...attrs };
   if (id) nodes.set('#' + id, this);
  }
  set innerHTML(html) {
   this._html = String(html);
   this._parse(this._html);
  }
  get innerHTML() { return this._html; }
  replaceChildren() { this._html = ''; this.children = []; }
  after(other) { if (other.id) nodes.set('#' + other.id, other); }
  focus() { this.focused = true; }
  _parse(html) {
   this._rows = [];
   this._err = new El('', {});
   this._buttons = {};
   const rowRe = /<li class="gu-row" data-gu-id="([^"]+)">([\s\S]*?)<\/li>/g;
   let m;
   while ((m = rowRe.exec(html))) {
    const [, id, body] = m;
    const row = new El('', {});
    row.dataset.guId = id;
    const tick = new El('', {});
    tick.checked = /data-gu-tick[^>]*checked/.test(body);
    tick._sel = '[data-gu-tick]';
    tick._row = row;
    const yrWrap = new El('', {});
    yrWrap.hidden = /class="gu-year"[^>]*hidden/.test(body);
    const yrInput = new El('', {});
    const valM = body.match(/data-gu-year[^>]*value="([^"]*)"/);
    yrInput.value = valM ? valM[1] : '';
    yrInput.disabled = /data-gu-year[^>]*disabled/.test(body);
    row.querySelector = sel => sel === '[data-gu-tick]' ? tick : sel === '.gu-year' ? yrWrap : sel === '[data-gu-year]' ? yrInput : null;
    tick.closest = sel => sel === '[data-gu-tick]' ? tick : sel === '[data-gu-id]' ? row : null;
    this._rows.push({ row, tick, yrWrap, yrInput });
   }
   for (const key of ['all', 'save', 'later']) {
    if (html.includes(`data-gu-${key}`)) {
     const b = new El('', {});
     b.closest = sel => sel === `[data-gu-${key}]` ? b : null;
     this._buttons[key] = b;
    }
   }
  }
  querySelectorAll(sel) { return sel === '[data-gu-id]' ? (this._rows || []).map(r => r.row) : []; }
  querySelector(sel) { return sel === '.gu-error' ? this._err : null; }
 }
 for (const id of initial) new El(id);
 const document = {
  createElement() { return new El(''); },
  querySelector(sel) { return nodes.get(sel) || null; },
 };
 return { nodes, document, $: sel => nodes.get(sel) || null };
}

function loadGrownUp(lang, apiImpl) {
 const dom = makeDom(['album-processing', 'members-form']);
 const toasts = [];
 const src = fs.readFileSync(path.join(DIST, lang === 'uk' ? 'admin-family.uk.js' : 'admin-family.js'), 'utf8');
 const ctx = {
  document: dom.document,
  window: {},
  $: dom.$,
  esc: s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  api: apiImpl,
  tabSignal: () => undefined,
  toast: msg => toasts.push(msg),
  Locale: { lang, locale: lang === 'uk' ? 'uk-UA' : 'en-GB', member: id => ({ leo: 'Leo', mia: 'Mia <3', zoe: 'Zoe' })[id] },
  navigation: 1,
  activeTool: 'overview',
  family: { languages: ['en', 'uk'], sourceLanguage: 'en' },
  loadMembers: () => { ctx.membersReloaded = (ctx.membersReloaded || 0) + 1; },
 };
 vm.createContext(ctx);
 for (const code of [fs.readFileSync(path.join(DIST, lang === 'uk' ? 'admin-own-adds.uk.js' : 'admin-own-adds.js'), 'utf8'), src]) vm.runInContext(code, ctx);
 return { dom, ctx, toasts, GU: ctx.window.AdminGrownUp };
}

for (const lang of ['en', 'uk']) {
 test(`${lang}: grown-up card renders faces, unticked default, All are grown-up, birth year toggle, Save and Later`, async () => {
  const calls = [];
  let serverState = {
   askOverview: true,
   dismissed: false,
   revision: 'rev1',
   people: [
    { id: 'anna', name: 'Anna', names: { en: 'Anna', uk: 'Анна' }, face: '/api/admin/people/7/crop', firstYear: 2009, grownUp: false, birthday: '', hasFullBirthday: false },
    { id: 'leo', name: 'Leo', names: { en: 'Leo', uk: 'Лео' }, face: '', firstYear: 2016, grownUp: false, birthday: '', hasFullBirthday: false },
   ],
  };
  const { dom, ctx, toasts, GU } = loadGrownUp(lang, async (url, body) => {
   calls.push({ url, body });
   if (body?.action === 'later') {
    serverState = { ...serverState, askOverview: false, dismissed: true };
   } else if (body?.action === 'save') {
    const byId = Object.fromEntries(body.people.map(p => [p.id, p]));
    serverState = {
     ...serverState,
     askOverview: false,
     people: serverState.people.map(p => ({
      ...p,
      grownUp: byId[p.id].grownUp,
      birthday: byId[p.id].grownUp ? '' : byId[p.id].birthYear,
     })),
    };
   }
   return serverState;
  });

  await GU.load(1);
  const ov = dom.$('#grown-up-overview');
  const fam = dom.$('#grown-up-family');
  assert.ok(ov && !ov.hidden);
  assert.ok(fam && !fam.hidden);
  assert.ok(ov.innerHTML.includes(lang === 'uk' ? 'Хто вже дорослий?' : 'Who is grown-up?'));
  assert.ok(ov.innerHTML.includes(lang === 'uk' ? 'На всіх цих фото – вже доросла людина' : 'Grown-up on all these photos'));
  assert.ok(ov.innerHTML.includes(lang === 'uk' ? 'Усі дорослі' : 'All are grown-up'));
  assert.ok(ov.innerHTML.includes(lang === 'uk' ? 'фото з 2009' : 'photos since 2009'));
  assert.ok(ov.innerHTML.includes(lang === 'uk' ? 'Анна' : 'Anna'));
  assert.ok(ov.innerHTML.includes('/api/admin/people/7/crop'));
  assert.ok(ov.innerHTML.includes('gu-face-fallback'));
  assert.ok(ov._buttons.later, 'Overview has Later button');
  assert.equal(fam._buttons.later, undefined, 'Family has no Later button');

  // Nobody is ticked by default, and both Year of birth fields are visible.
  assert.equal(ov._rows[0].tick.checked, false);
  assert.equal(ov._rows[0].yrWrap.hidden, false);
  assert.equal(ov._rows[1].tick.checked, false);
  assert.equal(ov._rows[1].yrWrap.hidden, false);

  // Ticking a person hides their Year of birth field; unticking shows it again.
  ov._rows[0].tick.checked = true;
  ov.onchange({ target: ov._rows[0].tick });
  assert.equal(ov._rows[0].yrWrap.hidden, true);
  ov._rows[0].tick.checked = false;
  ov.onchange({ target: ov._rows[0].tick });
  assert.equal(ov._rows[0].yrWrap.hidden, false);

  // "All are grown-up" ticks everyone and hides all Year of birth fields.
  await ov.onclick({ target: ov._buttons.all });
  assert.equal(ov._rows[0].tick.checked, true);
  assert.equal(ov._rows[1].tick.checked, true);
  assert.equal(ov._rows[0].yrWrap.hidden, true);
  assert.equal(ov._rows[1].yrWrap.hidden, true);

  // Untick Leo, enter invalid year -> shows localized error and does NOT post.
  ov._rows[1].tick.checked = false;
  ov.onchange({ target: ov._rows[1].tick });
  ov._rows[1].yrInput.value = '1899';
  const beforeCalls = calls.length;
  await ov.onclick({ target: ov._buttons.save });
  assert.equal(calls.length, beforeCalls);
  assert.equal(ov._err.hidden, false);
  assert.ok(ov._err.textContent.includes(lang === 'uk' ? '4-значний рік народження' : '4-digit year of birth'));

  // Enter valid birth year for Leo and Save -> posts grownUp + birthYear, hides Overview, shows toast.
  ov._rows[1].yrInput.value = '2016';
  await ov.onclick({ target: ov._buttons.save });
  const saved = calls.at(-1);
  assert.equal(saved.url, '/api/admin/grown-up');
  assert.deepEqual(JSON.parse(JSON.stringify(saved.body.people)), [
   { id: 'anna', grownUp: true, birthYear: '' },
   { id: 'leo', grownUp: false, birthYear: '2016' },
  ]);
  assert.equal(ov.hidden, true);
  assert.equal(fam.hidden, false);
  assert.equal(fam._rows[0].tick.checked, true);
  assert.equal(fam._rows[1].yrInput.value, '2016');
  assert.ok(toasts.at(-1).includes(lang === 'uk' ? 'Альбом знову порівняє обличчя' : 'compare faces again'));

  // Saving from Family reloads the members list ONLY when the Family form has no unsaved edits.
  ctx.activeTool = 'members';
  ctx.editingFamily = true;
  await fam.onclick({ target: fam._buttons.save });
  assert.equal(ctx.membersReloaded || 0, 0, 'must not wipe unsaved Family form edits');
  ctx.editingFamily = false;
  await fam.onclick({ target: fam._buttons.save });
  assert.equal(ctx.membersReloaded, 1);

  // Later hides Overview while keeping Family card visible.
  serverState = { ...serverState, askOverview: true, people: [{ id: 'leo', name: 'Leo', face: '', firstYear: 2016, grownUp: false, birthday: '', hasFullBirthday: false }] };
  await GU.load(1);
  assert.equal(ov.hidden, false);
  await ov.onclick({ target: ov._buttons.later });
  assert.equal(ov.hidden, true);
  assert.equal(fam.hidden, false);
 });
}

for (const lang of ['en', 'uk']) {
 test(`${lang}: Family says because of whom the album still asks about a child`, async () => {
  const person = (id, more = {}) => ({ id, name: id, names: {}, grownUp: false, needsAsk: true, birthday: '', unknown: [], unknownAge: [], ...more });
  const { dom, GU } = loadGrownUp(lang, async () => ({ askOverview: true, revision: 'r', people: [person('leo', { unknown: ['mia', 'zoe'], unknownAge: ['zoe'] }), person('mia'), person('zoe')] }));
  await GU.load();
  const text = id => dom.$(id).innerHTML.replace(/<[^>]*>/g, '');
  const [family, overview] = [text('#grown-up-family'), text('#grown-up-overview')];
  for (const words of lang === 'uk'
   ? ['чи на фото справді Leo, бо поки що погано знає, як виглядає Mia &lt;3. Йому', 'як виглядає Zoe. ', 'Якщо ця друга людина доросла']
   : ['The album still asks about Leo, because it does not know Mia &lt;3 well enough yet. It needs', 'does not know Zoe well enough yet. ', 'If this other person is grown-up'])
   assert.equal(family.split(words).length, 2, words);
  assert.ok(!overview.includes('Mia &lt;3 well enough') && !overview.includes('як виглядає'));
 });
}
