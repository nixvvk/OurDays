const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const TvCore = require('./dist/tv.js');

function loadLocale(lang) {
  const ctx = {
    window: null,
    document: { documentElement: { lang }, querySelector: () => null },
    location: { pathname: lang === 'uk' ? '/uk.html' : '/', search: '', hash: '', assign() {} },
    Intl,
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  for (const name of ['locale-data.js', 'locale.js']) {
    vm.runInContext(fs.readFileSync('dist/' + name, 'utf8'), ctx);
  }
  return ctx.window.Locale;
}

test('search matches both English and Ukrainian town names on both pages', () => {
  const en = loadLocale('en');
  const uk = loadLocale('uk');
  const events = [
    {
      id: 'lisbon', title: 'Lisbon and surroundings · 1–7 May 2026', titleUk: 'Лісабон та околиці · 1–7 травня 2026',
      titleSource: 'auto', place: 'Lisbon and surroundings, Portugal', placeUk: 'Лісабон та околиці, Португалія',
      notes: '', photos: [{ id: 'p1', place: 'Cascais, Portugal', placeUk: 'Кашкайш, Португалія', country: 'Portugal' }],
    },
    {
      id: 'lagos-pt', title: 'Lagos · 1–3 May 2026', titleUk: 'Лагуш · 1–3 травня 2026',
      titleSource: 'auto', place: 'Lagos, Portugal', placeUk: 'Лагуш, Португалія',
      notes: '', photos: [{ id: 'p2', place: 'Lagos', placeUk: 'Лагуш', country: 'Portugal' }],
    },
    {
      id: 'lagos-ng', title: 'Lagos · 4–6 May 2026', titleUk: 'Лагос · 4–6 травня 2026',
      titleSource: 'auto', place: 'Lagos, Nigeria', placeUk: 'Лагос, Нігерія',
      notes: '', photos: [{ id: 'p3', place: 'Lagos', placeUk: 'Лагос', country: 'Nigeria' }],
    },
    {
      id: 'paris-fr', title: 'Paris · 10–12 May 2026', titleUk: 'Париж · 10–12 травня 2026',
      titleSource: 'auto', place: 'Paris, France', placeUk: 'Париж, Франція',
      notes: '', photos: [{ id: 'p4', place: 'Paris', placeUk: 'Париж', country: 'France' }],
    },
    {
      id: 'paris-us', title: 'Paris · 14–16 May 2026', titleUk: 'Перис · 14–16 травня 2026',
      titleSource: 'auto', place: 'Paris, USA', placeUk: 'Перис, США',
      notes: '', photos: [{ id: 'p5', place: 'Paris', placeUk: 'Перис', country: 'USA' }],
    },
    {
      id: 'kamianske', title: 'Kamianske · 20–21 May 2026', titleUk: 'Кам’янське · 20–21 травня 2026',
      titleSource: 'auto', place: 'Kamianske, Ukraine', placeUk: 'Кам’янське, Україна',
      notes: '', photos: [{ id: 'p6', place: 'Kamianske', country: 'Ukraine' }],
    },
  ];
  const find = (L, q) => events.filter(e => L.matchesSearch(e, q)).map(e => e.id);
  for (const L of [en, uk]) {
    assert.deepEqual(find(L, 'Lisbon'), ['lisbon']);
    assert.deepEqual(find(L, 'Лісабон'), ['lisbon']);
    assert.deepEqual(find(L, 'Кашкайш'), ['lisbon']);
    assert.deepEqual(find(L, 'Cascais'), ['lisbon']);
    assert.deepEqual(find(L, 'Лагуш'), ['lagos-pt']);
    assert.deepEqual(find(L, 'Лагос'), ['lagos-ng']);
    assert.deepEqual(find(L, 'Lagos'), ['lagos-pt', 'lagos-ng']);
    assert.deepEqual(find(L, 'Париж'), ['paris-fr']);
    assert.deepEqual(find(L, 'Перис'), ['paris-us']);
    assert.deepEqual(find(L, 'Paris'), ['paris-fr', 'paris-us']);
    // Apostrophe-insensitive search matches straight ', curly ’, and modifier ʼ
    assert.deepEqual(find(L, "Кам'янське"), ['kamianske']);
    assert.deepEqual(find(L, 'Кам’янське'), ['kamianske']);
    assert.deepEqual(find(L, 'Камʼянське'), ['kamianske']);
    assert.deepEqual(find(L, 'Kamianske'), ['kamianske']);
  }
});

test('typed names win over gazetteer translations for titles, places, and map labels', () => {
  const en = loadLocale('en');
  const uk = loadLocale('uk');
  const typed = {
    id: 'typed', title: 'Our Lisbon story', titleSource: 'person', titleUk: 'Лісабон',
    place: 'Porto', placeSource: 'person', placeUk: 'Порту',
    photos: [{ id: 'p1', place: 'Porto', country: 'Portugal' }],
  };
  assert.equal(uk.eventTitle(typed), 'Our Lisbon story');
  assert.equal(en.eventTitle(typed), 'Our Lisbon story');
  assert.equal(uk.eventTitle({ title: 'Lisbon · May be the best day', titleSource: 'person' }), 'Lisbon · May be the best day');
  assert.equal(uk.eventTitle({ title: 'Lisbon · with Grandma', titleSource: 'person' }), 'Lisbon · with Grandma');
  assert.equal(uk.eventPlace(typed), 'Porto');
  assert.equal(uk.photoPlace({ id: 'p2' }, typed), 'Porto');
  // Auto event with distinct photo place on map
  const auto = {
    id: 'auto', title: 'Lisbon · 1–7 May 2026', titleUk: 'Лісабон · 1–7 травня 2026',
    place: 'Lisbon and surroundings, Portugal', placeUk: 'Лісабон та околиці, Португалія',
    route: ['Lisbon', 'Cascais'], routeUk: ['Лісабон', 'Кашкайш'],
    photos: [
      { id: 'p1', place: 'Lisbon and surroundings, Portugal', country: 'Portugal' },
      { id: 'p2', place: 'Cascais, Portugal', placeUk: 'Кашкайш, Португалія', country: 'Portugal' },
    ],
  };
  assert.equal(uk.eventTitle(auto), 'Лісабон · 1–7 травня 2026');
  assert.equal(en.eventTitle(auto), 'Lisbon · 1–7 May 2026');
  assert.equal(uk.eventPlace(auto), 'Лісабон та околиці, Португалія');
  assert.equal(uk.photoPlace(auto.photos[0], auto), 'Лісабон та околиці, Португалія');
  assert.equal(uk.photoPlace(auto.photos[1], auto), 'Кашкайш, Португалія');
  assert.equal(uk.photoPlace({ id: 'p3', place: 'Lagos' }, { place: 'Lagos, Portugal', placeUk: 'Лагуш, Португалія' }), 'Лагуш');
  assert.equal(uk.photoPlace({ id: 'p4', place: 'Lagos' }, { place: 'Lagos, Nigeria', placeUk: 'Лагос, Нігерія' }), 'Лагос');
  assert.deepEqual(uk.eventRoute(auto), ['Лісабон', 'Кашкайш']);
  assert.deepEqual(en.eventRoute(auto), ['Lisbon', 'Cascais']);
});

test('TV uses Ukrainian town names for automatic events and keeps pre-update typed edits literal', () => {
  const terms = { Portugal: 'Португалія', Porto: 'Порту' };
  const source = [
    {
      id: 'old-auto', start: '2026-05-01', end: '2026-05-07', kind: 'day',
      title: 'Lisbon and surroundings · 1–7 May 2026', titleUk: 'Лісабон та околиці · 1–7 травня 2026',
      place: 'Lisbon and surroundings, Portugal', placeUk: 'Лісабон та околиці, Португалія',
      photos: [{ id: 'p1', date: '2026-05-01T10:00:00', people: ['Anna'] }],
    },
    {
      id: 'edited-before-update', start: '2026-06-01', end: '2026-06-02', kind: 'trip',
      title: 'Lisbon · 1–2 June 2026', titleUk: 'Лісабон · 1–2 червня 2026',
      place: 'Lisbon, Portugal', placeUk: 'Лісабон, Португалія',
      photos: [{ id: 'p2', date: '2026-06-01T10:00:00', people: ['Anna'] }],
    },
    {
      id: 'lagos-pt', start: '2026-07-01', end: '2026-07-02', kind: 'trip',
      title: 'Lagos · 1–2 July 2026', titleUk: 'Лагуш · 1–2 липня 2026',
      place: 'Lagos, Portugal', placeUk: 'Лагуш, Португалія',
      photos: [{ id: 'p3', date: '2026-07-01T10:00:00', people: ['Anna'] }],
    },
  ];
  // Legacy edit row with no titleSource/placeSource markers
  const legacyEdits = {
    'edited-before-update': { title: 'Our Lisbon trip', place: 'Porto' },
  };
  const visible = TvCore.visibleEvents(source, legacyEdits, {});
  const byId = Object.fromEntries(visible.map(e => [e.id, e]));
  // Automatic old event (no titleSource) shows Ukrainian on uk=true, English on uk=false
  assert.equal(TvCore.eventName(byId['old-auto'], true), 'Лісабон та околиці · 1–7 травня 2026');
  assert.equal(TvCore.eventName(byId['old-auto'], false), 'Lisbon and surroundings · 1–7 May 2026');
  assert.equal(TvCore.eventPlace(byId['old-auto'], true, terms), 'Лісабон та околиці, Португалія');
  assert.equal(TvCore.eventPlace(byId['old-auto'], false, terms), 'Lisbon and surroundings, Portugal');
  // Pre-update typed title and place stay literal even if place matches album.tsv ("Porto")
  assert.equal(TvCore.eventName(byId['edited-before-update'], true), 'Our Lisbon trip');
  assert.equal(TvCore.eventPlace(byId['edited-before-update'], true, terms), 'Porto');
  // Same-name town shows exact Ukrainian name
  assert.equal(TvCore.eventName(byId['lagos-pt'], true), 'Лагуш · 1–2 липня 2026');
  assert.equal(TvCore.eventPlace(byId['lagos-pt'], true, terms), 'Лагуш, Португалія');
});
