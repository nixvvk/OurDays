'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const DIST = path.join(__dirname, 'dist');

const NAMED_COLORS = new Set([
  'white', 'black', 'red', 'green', 'blue', 'yellow', 'orange', 'purple',
  'pink', 'brown', 'gray', 'grey', 'silver', 'gold', 'maroon', 'navy',
  'olive', 'teal', 'aqua', 'cyan', 'magenta', 'lime', 'fuchsia', 'indigo',
  'violet', 'coral', 'crimson', 'ivory', 'beige', 'linen', 'tan', 'wheat',
  'khaki', 'plum', 'orchid', 'salmon', 'sienna', 'tomato', 'turquoise',
]);

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

function parseRules(css) {
  const clean = stripComments(css);
  const rules = [];
  let i = 0;

  function readBlock(endLimit) {
    while (i < endLimit) {
      while (i < endLimit && /\s/.test(clean[i])) i++;
      if (i >= endLimit) break;
      const start = i;
      const brace = clean.indexOf('{', i);
      if (brace === -1 || brace >= endLimit) break;
      const selector = clean.slice(start, brace).trim();
      let depth = 1;
      let j = brace + 1;
      while (j < endLimit && depth > 0) {
        if (clean[j] === '{') depth++;
        else if (clean[j] === '}') depth--;
        j++;
      }
      const body = clean.slice(brace + 1, j - 1);
      if (selector.startsWith('@media') || selector.startsWith('@supports')) {
        i = brace + 1;
        readBlock(j - 1);
        i = j;
      } else if (selector.startsWith('@keyframes')) {
        i = j;
      } else {
        rules.push({ selector, body });
        i = j;
      }
    }
  }

  readBlock(clean.length);
  return rules;
}

function isTokenDefinitionSelector(selector) {
  return selector
    .split(',')
    .map((s) => s.trim())
    .every(
      (s) =>
        s === ':root' ||
        s === '.admin-page' ||
        /^html\[data-(design|festive)=/.test(s)
    );
}

function extractCustomProperties(css, selectorMatcher) {
  const vars = new Map();
  for (const rule of parseRules(css)) {
    if (!selectorMatcher(rule.selector)) continue;
    const re = /(--[a-zA-Z0-9_-]+)\s*:\s*([^;]+)/g;
    let m;
    while ((m = re.exec(rule.body)) !== null) {
      vars.set(m[1], m[2].trim());
    }
  }
  return vars;
}

function findHardcodedColors(css) {
  const violations = [];
  for (const rule of parseRules(css)) {
    if (isTokenDefinitionSelector(rule.selector)) continue;
    for (const rawDecl of rule.body.split(';')) {
      const colon = rawDecl.indexOf(':');
      if (colon === -1) continue;
      const prop = rawDecl.slice(0, colon).trim().toLowerCase();
      const val = rawDecl.slice(colon + 1).trim();
      if (!val || prop.startsWith('--')) continue;

      if (/%23[0-9a-fA-F]{3,8}\b/.test(val)) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (embedded SVG hex)`);
        continue;
      }
      const hexMatches = val.match(/#[0-9a-fA-F]{3,8}\b/g);
      if (hexMatches) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (hex: ${hexMatches.join(', ')})`);
        continue;
      }
      if (/\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\s*\(/i.test(val)) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (color function)`);
        continue;
      }
      const colorProp =
        prop === 'color' ||
        prop === 'background' ||
        prop === 'background-color' ||
        prop === 'fill' ||
        prop === 'stroke' ||
        prop === 'accent-color' ||
        prop === 'caret-color' ||
        prop === 'outline' ||
        prop === 'outline-color' ||
        prop === 'box-shadow' ||
        prop === 'text-shadow' ||
        prop.startsWith('border');
      if (colorProp) {
        const cleaned = val.replace(/var\([^)]*\)/g, ' ');
        const tokens = cleaned.toLowerCase().match(/\b[a-z]+\b/g) || [];
        const bad = tokens.filter((t) => NAMED_COLORS.has(t));
        if (bad.length > 0) {
          violations.push(`${rule.selector} { ${prop}: ${val} } (named: ${bad.join(', ')})`);
        }
      }
    }
  }
  return violations;
}

function parseHexToRgb(hex) {
  const h = hex.trim().replace(/^#/, '');
  if (h.length === 3) {
    return [
      parseInt(h[0] + h[0], 16),
      parseInt(h[1] + h[1], 16),
      parseInt(h[2] + h[2], 16),
    ];
  }
  if (h.length === 6 || h.length === 8) {
    return [
      parseInt(h.slice(0, 2), 16),
      parseInt(h.slice(2, 4), 16),
      parseInt(h.slice(4, 6), 16),
    ];
  }
  throw new Error(`Unsupported color: ${hex}`);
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

test('admin.css has no hardcoded colours outside .admin-page / :root token block', () => {
  const css = ['admin.css', 'admin-overview.css', 'admin-family.css', 'admin-videos.css'].map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n');
  const violations = findHardcodedColors(css);
  assert.deepEqual(violations, [], `Hardcoded colours in admin.css:\n${violations.join('\n')}`);
});

test('admin.html has no hardcoded SVG or inline style colours (excluding meta theme-color)', () => {
  const html = fs.readFileSync(path.join(DIST, 'admin.html'), 'utf8');
  const withoutMeta = html.replace(/<meta\s+name="theme-color"[^>]*>/gi, '');
  const matches = withoutMeta.match(/#[0-9a-fA-F]{3,8}\b/g) || [];
  assert.deepEqual(matches, [], `Hardcoded hex colours in admin.html: ${matches.join(', ')}`);
});

test('admin.html and admin-uk.html only use var(...) inside style attributes, never presentation attributes', () => {
  for (const file of ['admin.html', 'admin-uk.html']) {
    const html = fs.readFileSync(path.join(DIST, file), 'utf8');
    const bad = [];
    const re = /\b([a-zA-Z][a-zA-Z0-9:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
    let m;
    while ((m = re.exec(html)) !== null) {
      const attr = m[1].toLowerCase();
      const val = m[2] ?? m[3] ?? '';
      if (attr !== 'style' && /\bvar\s*\(/i.test(val)) {
        bad.push(`${file}: ${attr}="${val}"`);
      }
    }
    assert.deepEqual(bad, [], `CSS var() used in non-style SVG/HTML attributes:\n${bad.join('\n')}`);
  }
});

test('every CSS variable used in admin.css and admin.html is defined in admin.css or style.css', () => {
  const styleCss = fs.readFileSync(path.join(DIST, 'style.css'), 'utf8');
  const adminCss = ['admin.css', 'admin-overview.css', 'admin-family.css', 'admin-videos.css'].map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n');
  const christmasCss = fs.readFileSync(path.join(DIST, 'theme-christmas.css'), 'utf8');
  const adminHtml = fs.readFileSync(path.join(DIST, 'admin.html'), 'utf8');
  const defined = new Map([
    ...extractCustomProperties(styleCss, (s) => s === ':root'),
    ...extractCustomProperties(adminCss, (s) => s === ':root' || s === '.admin-page'),
    ...extractCustomProperties(christmasCss, isTokenDefinitionSelector),
  ]);
  // Layout-only local custom properties (e.g. --space on #admin-confirm, --sans fallback)
  defined.set('--space', '0');
  defined.set('--sans', 'system-ui');

  const missing = new Set();
  for (const text of [stripComments(adminCss), adminHtml]) {
    const re = /var\(\s*(--[a-zA-Z0-9_-]+)/g;
    let m;
    while ((m = re.exec(text)) !== null) {
      if (!defined.has(m[1])) missing.add(m[1]);
    }
  }
  assert.deepEqual([...missing], [], `Undefined CSS variables in admin: ${[...missing].join(', ')}`);
});

test('admin.css default Light palette meets WCAG AA (>= 4.5:1) for normal text', () => {
  const adminCss = ['admin.css', 'admin-overview.css', 'admin-family.css', 'admin-videos.css'].map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n');
  const vars = extractCustomProperties(adminCss, (s) => s === ':root' || s === '.admin-page');
  const pairs = [
    ['--ink', '--paper'],
    ['--ink', '--surface'],
    ['--ink', '--surface-warm'],
    ['--muted', '--paper'],
    ['--muted', '--surface'],
    ['--ink-on-dark', '--green'],
    ['--ink-on-dark', '--green-hover'],
    ['--ink-on-dark', '--danger-ink'],
    ['--danger-ink', '--danger-bg'],
    ['--danger-form', '--paper'],
    ['--danger-backup', '--paper'],
    ['--warn-ink', '--warn-bg'],
    ['--warn-insecure-ink', '--warn-insecure-bg'],
    ['--warn-attention-ink', '--warn-attention-bg'],
    ['--warn-paper-ink', '--warn-paper-bg'],
    ['--ink-nav', '--paper'],
    ['--green-nav-active', '--tint'],
    ['--green-done', '--surface-warm'],
    ['--ink-confirm', '--surface-warm'],
    ['--rust', '--surface'],
    ['--rust', '--paper'],
  ];
  for (const [fg, bg] of pairs) {
    assert.ok(vars.has(fg), `Missing token ${fg}`);
    assert.ok(vars.has(bg), `Missing token ${bg}`);
    const ratio = contrastRatio(vars.get(fg), vars.get(bg));
    assert.ok(
      ratio >= 4.5,
      `Contrast ${fg} (${vars.get(fg)}) on ${bg} (${vars.get(bg)}) is ${ratio.toFixed(2)}:1, expected >= 4.5:1`
    );
  }
});

test('#import-progress spans full grid width across #admin-workspace', () => {
  const adminCss = stripComments(['admin.css', 'admin-videos.css'].map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n'));
  assert.match(
    adminCss,
    /#import-progress\s*\{[^}]*grid-column\s*:\s*1\s*\/\s*-1/,
    '#import-progress must span grid-column: 1 / -1 inside #admin-workspace so it never displaces #care-rail and #care-content'
  );
});
