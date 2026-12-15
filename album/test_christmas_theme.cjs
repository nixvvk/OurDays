'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const SiteSettings = require('./dist/site-settings.js');

const DIST = path.join(__dirname, 'dist');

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

test('theme-christmas.css is self-contained, print-safe, respects reduced motion, pauses when hidden, and keeps snow off admin lists', () => {
  const css = fs.readFileSync(path.join(DIST, 'theme-christmas.css'), 'utf8');
  assert.doesNotMatch(css, /url\s*\(/i, 'no external or data URLs in theme-christmas.css');
  assert.doesNotMatch(css, /https?:\/\//i, 'no remote assets in theme-christmas.css');
  assert.match(css, /@media\s+not\s+print/, 'printing must stay Light');
  assert.match(css, /@media\s*\(prefers-reduced-motion\s*:\s*reduce\)/, 'must disable motion when reduced motion is preferred');
  assert.match(css, /html\[data-page-hidden="true"\][\s\S]*animation-play-state\s*:\s*paused/, 'must pause animations when page is hidden');
  assert.doesNotMatch(css, /\.admin-(?:page|main|workspace|log|grid)[^\{]*::(?:before|after)[^\{]*\{[^}]*xmas-snow/, 'no snow over admin work lists');
  assert.match(css, /\.topbar::after[\s\S]*pointer-events\s*:\s*none/, 'warm lights row never intercepts clicks');
  assert.match(css, /\.intro::before[\s\S]*pointer-events\s*:\s*none/, 'header snowflakes never intercept clicks');
});

test('theme-christmas.css normal text pairs meet WCAG AA (>= 4.5:1)', () => {
  const css = fs.readFileSync(path.join(DIST, 'theme-christmas.css'), 'utf8');
  const tokens = new Map();
  for (const m of css.matchAll(/(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+)/g)) {
    tokens.set(m[1], m[2].trim());
  }
  const pairs = [
    ['--ink', '--paper'],
    ['--muted', '--paper'],
    ['--xmas-gold', '--paper'],
  ];
  for (const [fg, bg] of pairs) {
    const ratio = contrastRatio(tokens.get(fg), tokens.get(bg));
    assert.ok(ratio >= 4.5, `${fg} (${tokens.get(fg)}) on ${bg} (${tokens.get(bg)}) contrast ${ratio.toFixed(2)} < 4.5`);
  }
});

test('all album, upload, and admin pages link /theme-christmas.css with leading slash and use Safari-safe SVG style vars', () => {
  for (const file of ['index.html', 'uk.html', 'upload.html', 'upload-uk.html', 'admin.html', 'admin-uk.html']) {
    const html = fs.readFileSync(path.join(DIST, file), 'utf8');
    assert.match(html, /href="\/theme-christmas\.css"/, `${file} must link /theme-christmas.css`);
    assert.match(html, /class="seasonal-sprig"/, `${file} must carry the fir branch decoration`);
    assert.doesNotMatch(html, /\b(?:fill|stroke|stop-color)="var\(/i, `${file} must use style="..." for SVG var()`);
  }
});

test('SiteSettings pauses animations when hidden and removes Christmas cleanly on template switch', () => {
  const doc = { hidden: true, documentElement: { dataset: {} } };
  SiteSettings.applyDesign(doc, 'christmas');
  assert.equal(doc.documentElement.dataset.design, 'christmas');
  assert.equal(doc.documentElement.dataset.festive, 'christmas');
  SiteSettings.syncVisibility(doc);
  assert.equal(doc.documentElement.dataset.pageHidden, 'true');
  doc.hidden = false;
  SiteSettings.syncVisibility(doc);
  assert.equal(doc.documentElement.dataset.pageHidden, undefined);
  SiteSettings.applyDesign(doc, 'light');
  assert.equal(doc.documentElement.dataset.design, 'light');
  assert.equal(doc.documentElement.dataset.festive, undefined);
});
