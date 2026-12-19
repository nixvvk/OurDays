'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const SiteSettings = require('./dist/site-settings.js');

const DIST = path.join(__dirname, 'dist');

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

function extractVars(block) {
  const vars = new Map();
  for (const m of block.matchAll(/(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+)/g)) {
    vars.set(m[1], m[2].trim());
  }
  return vars;
}

function getBlock(css, selector) {
  const idx = css.indexOf(selector);
  assert.ok(idx !== -1, `Missing selector ${selector}`);
  const open = css.indexOf('{', idx);
  let depth = 1;
  let i = open + 1;
  while (i < css.length && depth > 0) {
    if (css[i] === '{') depth++;
    else if (css[i] === '}') depth--;
    i++;
  }
  return css.slice(open + 1, i - 1);
}

function parseHexToRgb(hex) {
  const h = hex.trim().replace(/^#/, '');
  if (h.length === 3) return [parseInt(h[0] + h[0], 16), parseInt(h[1] + h[1], 16), parseInt(h[2] + h[2], 16)];
  return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
}

function relativeLuminance(hex) {
  const [r, g, b] = parseHexToRgb(hex).map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrastRatio(fgHex, bgHex) {
  const l1 = relativeLuminance(fgHex);
  const l2 = relativeLuminance(bgHex);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

test('theme-tv.css has zero running animations, zero remote assets, never alters slideshow player, and never tints photos', () => {
  const css = stripComments(fs.readFileSync(path.join(DIST, 'theme-tv.css'), 'utf8'));
  assert.doesNotMatch(css, /@keyframes\b/i, 'TV themes must have zero running animations');
  assert.doesNotMatch(css, /\banimation(?:-name|-duration)?\s*:/i, 'TV themes must not run animations');
  assert.doesNotMatch(css, /url\s*\(/i, 'no remote or external URLs in theme-tv.css');
  assert.doesNotMatch(css, /#player|\.player|--player-/i, 'slideshows must always stay black without decoration');
  assert.doesNotMatch(css, /\bfilter\s*:|\bimg\b/i, 'photos must never be darkened or tinted');
  assert.match(css, /\.bar::after[\s\S]*pointer-events\s*:\s*none/, 'still TV lights must not capture focus or clicks');
});

test('tv.html links /theme-tv.css with leading slash and uses Safari-safe SVG style vars', () => {
  const html = fs.readFileSync(path.join(DIST, 'tv.html'), 'utf8');
  assert.match(html, /href="\/theme-tv\.css"/);
  assert.match(html, /class="tv-sprig"/);
  const withoutMeta = html.replace(/<meta\s+name="theme-color"[^>]*>/gi, '');
  assert.deepEqual(withoutMeta.match(/#[0-9a-fA-F]{3,8}\b/g) || [], [], 'no hardcoded hex colours in tv.html');
  assert.doesNotMatch(html, /\b(?:fill|stroke|stop-color)="var\(/i, 'SVG var() must use style="..." for Safari');
  // Decoration sits inside #browse, never inside #player (slideshow).
  const playerSection = html.split('<section id="player"')[1];
  assert.doesNotMatch(playerSection, /tv-sprig|seasonal/);
});

test('TV Light and Christmas palettes meet WCAG AA (>= 4.5:1) for sofa readability', () => {
  const css = stripComments(fs.readFileSync(path.join(DIST, 'theme-tv.css'), 'utf8'));
  const light = extractVars(getBlock(css, 'html[data-design="light"]{'));
  const lightPairs = [
    ['--text', '--bg'],
    ['--muted', '--bg'],
    ['--text', '--panel'],
    ['--muted', '--panel'],
    ['--accent', '--bg'],
    ['--bg', '--accent'],
    ['--text', '--year-focus-bg'],
    ['--filter-active-text', '--filter-active-bg'],
    ['--text', '--card-focus-bg'],
    ['--card-focus-muted', '--card-focus-bg'],
  ];
  for (const [fg, bg] of lightPairs) {
    const ratio = contrastRatio(light.get(fg), light.get(bg));
    assert.ok(ratio >= 4.5, `TV Light ${fg} (${light.get(fg)}) on ${bg} (${light.get(bg)}) contrast ${ratio.toFixed(2)} < 4.5`);
  }
  const xmas = extractVars(getBlock(css, 'html[data-design="christmas"],html[data-festive="christmas"]{'));
  assert.ok(contrastRatio(xmas.get('--tv-xmas-gold'), '#101614') >= 4.5, 'TV Christmas gold accent readable on dark bar');
});

test('TV design updates via SiteSettings.apply on open, wake, and Refresh', () => {
  const doc = {
    documentElement: { lang: 'en', dataset: {} },
    querySelectorAll: () => [],
    querySelector: () => null,
  };
  const base = { title: { en: 'Our Days' }, caption: { en: 'Family album' }, sourceLanguage: 'en' };
  SiteSettings.apply(doc, { site: { ...base, design: 'light' } });
  assert.equal(doc.documentElement.dataset.design, 'light');
  SiteSettings.apply(doc, { site: { ...base, design: 'christmas' } });
  assert.equal(doc.documentElement.dataset.design, 'christmas');
  assert.equal(doc.documentElement.dataset.festive, 'christmas');
  SiteSettings.apply(doc, { site: { ...base, design: 'dark' } });
  assert.equal(doc.documentElement.dataset.design, 'dark');
  assert.equal(doc.documentElement.dataset.festive, undefined);
});

test('Pressed mode uses the active text color even when accent equals the active fill',()=>{
 const css=stripComments(fs.readFileSync(path.join(DIST, 'tv.css'),'utf8'));
 assert.match(css,/\.filter\[aria-pressed=true\][^{]*\{[^}]*color:var\(--filter-active-text\)/);
 assert.doesNotMatch(css,/\.filter\.mode\{[^}]*color:var\(--accent\)/);
 assert.match(css,/\.filter\.mode\[aria-pressed=false\]\{color:var\(--accent\)/);
});
