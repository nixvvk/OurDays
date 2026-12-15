'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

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

test('theme-dark.css prints as Light, loads nothing remote, and never darkens or tints photos', () => {
  const css = stripComments(fs.readFileSync(path.join(DIST, 'theme-dark.css'), 'utf8'));
  assert.match(css, /^\s*@media\s+not\s+print\s*\{/, 'entire Dark stylesheet must sit inside @media not print');
  assert.doesNotMatch(css, /url\(\s*['"]?https?:\/\//i, 'no remote URLs in theme-dark.css');
  assert.doesNotMatch(css, /@import\b/i, 'no external @import in theme-dark.css');
  assert.doesNotMatch(css, /\bfilter\s*:/i, 'photos must never be darkened or tinted with CSS filter');
  assert.doesNotMatch(css, /\bmix-blend-mode\s*:/i, 'photos must never be tinted with blend modes');
  assert.doesNotMatch(css, /\bimg\b/i, 'Dark template must not style <img> elements');
});

test('theme-dark.css overrides every non-swatch token in admin.css', () => {
  const adminCss = stripComments(fs.readFileSync(path.join(DIST, 'admin.css'), 'utf8'));
  const darkCss = stripComments(fs.readFileSync(path.join(DIST, 'theme-dark.css'), 'utf8'));
  const lightAdmin = extractVars(getBlock(adminCss, '.admin-page{'));
  const darkAdmin = extractVars(getBlock(darkCss, 'html[data-design="dark"] .admin-page{'));
  const missing = [...lightAdmin.keys()].filter((k) => !k.startsWith('--swatch-') && !darkAdmin.has(k));
  assert.deepEqual(missing, [], `Admin tokens missing Dark overrides: ${missing.join(', ')}`);
});

test('Dark album, upload, map, forms, warnings, sign-in, and admin text pairs meet WCAG AA (>= 4.5:1)', () => {
  const darkCss = stripComments(fs.readFileSync(path.join(DIST, 'theme-dark.css'), 'utf8'));
  const rootVars = extractVars(getBlock(darkCss, 'html[data-design="dark"]{'));
  const adminVars = extractVars(getBlock(darkCss, 'html[data-design="dark"] .admin-page{'));

  const albumPairs = [
    ['--ink', '--paper'],
    ['--ink-strong', '--paper'],
    ['--muted', '--paper'],
    ['--muted-faint', '--paper'],
    ['--ink', '--surface'],
    ['--muted', '--surface'],
    ['--ink', '--surface-soft'],
    ['--ink', '--surface-subtle'],
    ['--ink-on-dark', '--ink'],
    ['--ink-on-dark', '--ink-strong'],
    ['--accent', '--paper'],
    ['--accent', '--surface'],
    ['--warn-text', '--paper'],
    ['--warn-text', '--surface'],
    ['--danger-text', '--paper'],
    ['--danger-strong', '--paper'],
    ['--danger-action', '--surface'],
    ['--map-credit-ink', '--map-credit-bg'],
    ['--ink', '--map-label-halo'],
  ];
  for (const [fg, bg] of albumPairs) {
    const ratio = contrastRatio(rootVars.get(fg), rootVars.get(bg));
    assert.ok(ratio >= 4.5, `Dark album ${fg} (${rootVars.get(fg)}) on ${bg} (${rootVars.get(bg)}) contrast ${ratio.toFixed(2)} < 4.5`);
  }

  const adminPairs = [
    ['--ink', '--paper'],
    ['--muted', '--paper'],
    ['--ink', '--surface'],
    ['--ink', '--surface-warm'],
    ['--muted', '--surface'],
    ['--ink-nav', '--paper'],
    ['--ink-facts', '--surface'],
    ['--ink-explain', '--surface'],
    ['--ink-caption', '--surface'],
    ['--ink-confirm', '--surface'],
    ['--green', '--surface'],
    ['--green-tab-ink', '--tint'],
    ['--green-nav-active', '--tint'],
    ['--green-eyebrow', '--paper'],
    ['--ink-on-dark', '--green'],
    ['--ink-on-dark', '--green-hover'],
    ['--ink-on-dark', '--green-dark'],
    ['--ink-on-dark', '--green-ok'],
    ['--ink-on-dark', '--danger-confirm-btn'],
    ['--ink-on-dark', '--danger-confirm-btn-hover'],
    ['--rust', '--paper'],
    ['--rust-kicker', '--surface-feature'],
    ['--warn-ink', '--warn-bg'],
    ['--warn-insecure-ink', '--warn-insecure-bg'],
    ['--warn-attention-ink', '--warn-attention-bg'],
    ['--warn-paper-ink', '--warn-paper-bg'],
    ['--danger-ink', '--danger-bg'],
    ['--danger-login', '--surface-warm'],
    ['--danger-form', '--surface'],
    ['--danger-backup', '--surface'],
    ['--danger-hide-ink', '--danger-hide-bg'],
    ['--danger-confirm-head', '--surface'],
    ['--danger-confirm-sym', '--danger-confirm-sym-bg'],
    ['--tool-series-ink', '--tool-series-bg'],
    ['--tool-held-ink', '--tool-held-bg'],
    ['--tool-discover-ink', '--tool-discover-bg'],
    ['--tool-backup-ink', '--tool-backup-bg'],
  ];
  for (const [fg, bg] of adminPairs) {
    const ratio = contrastRatio(adminVars.get(fg), adminVars.get(bg));
    assert.ok(ratio >= 4.5, `Dark admin ${fg} (${adminVars.get(fg)}) on ${bg} (${adminVars.get(bg)}) contrast ${ratio.toFixed(2)} < 4.5`);
  }
});

test('all album, upload, and admin pages link /theme-dark.css with leading slash', () => {
  for (const file of ['index.html', 'uk.html', 'upload.html', 'upload-uk.html', 'admin.html', 'admin-uk.html']) {
    const html = fs.readFileSync(path.join(DIST, file), 'utf8');
    assert.match(html, /href="\/theme-dark\.css"/, `${file} must link /theme-dark.css`);
  }
});
