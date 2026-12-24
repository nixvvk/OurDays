// Short home events: Overview one-time offer and Homes & trips preview details (EN and UK).
const fs = require('fs'), vm = require('vm'), assert = require('assert/strict'), test = require('node:test');

function el(tag = 'div') {
 return {
  tag, hidden: true, className: '', textContent: '', innerHTML: '', children: [], parentNode: null,
  append(...items) { for (const x of items) { x.parentNode = this; this.children.push(x); } },
  querySelector(sel) { return this.children.find(c => c.tag === sel) || null; },
  replaceChildren() { this.children = []; this.innerHTML = ''; this.textContent = ''; },
 };
}

// Every text inside, also in the list that opens on demand.
const lines = e => (e.children.length ? e.children.flatMap(lines) : [e.textContent]);

function page({ answers = [], lang = 'en' } = {}) {
 const box = el('div');
 const calls = [], said = [];
 const ctx = {
  box, calls, said,
  $: id => (id === '#short-home-offer' ? box : null),
  esc: v => String(v).replace(/</g, '&lt;'),
  Locale: { locale: lang === 'uk' ? 'uk-UA' : 'en-GB' },
  toast: t => said.push(t),
  document: { createElement: tag => el(tag) },
  api: async (path, body) => {
   calls.push([path, JSON.parse(JSON.stringify(body))]);
   const a = answers.shift();
   if (a instanceof Error) throw a;
   return a;
  },
 };
 vm.runInNewContext(fs.readFileSync(`dist/admin-short-home${lang === 'uk' ? '.uk' : ''}.js`, 'utf8') + ';this.SH=ShortHome', ctx);
 return ctx;
}

test('overview offer shows when shortHomeEvents > 0, links to Homes and trips, and dismisses cleanly', async () => {
 const ctx = page({ answers: [{ ok: true }] });
 ctx.SH.offer({ shortHomeEvents: 0 });
 assert.equal(ctx.box.hidden, true);
 ctx.SH.offer({ shortHomeEvents: 4 });
 assert.equal(ctx.box.hidden, false);
 assert.ok(ctx.box.innerHTML.includes('Home days can be put together by week · 4'));
 assert.ok(ctx.box.innerHTML.includes('href="#admin-homes"'));
 assert.ok(ctx.box.innerHTML.includes('Nothing moves until you apply it'));
 const btn = { disabled: false };
 await ctx.box.onclick({ target: { closest: s => (s === '[data-dismiss-short-home]' ? btn : null) } });
 assert.deepEqual(ctx.calls, [['/api/admin/homes/dismiss-short', {}]]);
 assert.equal(ctx.box.hidden, true);
});

test('preview renders joined count, rested covers explanation and all three kept reasons', () => {
 const ctx = page();
 const container = el('div');
 ctx.SH.preview({
  shortHomeJoined: 3,
  restedCovers: 1,
  shortHomeKept: [
   { id: 'e1', title: 'Sunday walk', reason: 'splitStack' },
   { id: 'e2', title: 'Rainy morning', reason: 'noLocation' },
   { id: 'e3', title: 'Garden tea', reason: 'edited' },
  ],
 }, container);
 const texts = lines(container);
 assert.ok(texts.some(t => t.includes('Short home events joining their week · 3')));
 assert.ok(texts.some(t => t.includes('Chosen covers set aside · 1')));
 assert.ok(texts.some(t => t.includes('newest stays and the others return on Undo')));
 assert.ok(texts.some(t => t.includes('stay as they are · 3')));
 assert.ok(container.children.some(c => c.tag === 'details'));
 assert.ok(texts.some(t => t.includes('Sunday walk') && t.includes('spans two weeks')));
 assert.ok(texts.some(t => t.includes('Rainy morning') && t.includes('no location data')));
 assert.ok(texts.some(t => t.includes('Garden tea') && t.includes('edited by hand')));
});

test('the Ukrainian short-home script has no English left', () => {
 const ctx = page({ lang: 'uk' });
 ctx.SH.offer({ shortHomeEvents: 5 });
 const container = el('div');
 ctx.SH.preview({
  shortHomeJoined: 2,
  restedCovers: 1,
  shortHomeKept: [
   { id: 'e1', title: 'Подія 1', reason: 'splitStack' },
   { id: 'e2', title: 'Подія 2', reason: 'noLocation' },
   { id: 'e3', title: 'Подія 3', reason: 'edited' },
  ],
 }, container);
 const offerText = ctx.box.innerHTML.replace(/<[^>]*>/g, ' ');
 const previewText = lines(container).join(' ');
 assert.doesNotMatch(offerText, /[A-Za-z]{3}/);
 assert.doesNotMatch(previewText, /[A-Za-z]{3}/);
});
