'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const DIST = path.join(__dirname, 'dist');

// CSS named colours that should never be hardcoded outside :root / template overrides.
// Excludes CSS keywords that are valid anywhere: transparent, currentColor, inherit, initial, unset, revert, none.
const NAMED_COLORS = new Set([
  'white', 'black', 'red', 'green', 'blue', 'yellow', 'orange', 'purple',
  'pink', 'brown', 'gray', 'grey', 'silver', 'gold', 'maroon', 'navy',
  'olive', 'teal', 'aqua', 'cyan', 'magenta', 'lime', 'fuchsia', 'indigo',
  'violet', 'coral', 'crimson', 'ivory', 'beige', 'linen', 'tan', 'wheat',
  'khaki', 'plum', 'orchid', 'salmon', 'sienna', 'tomato', 'turquoise',
  'azure', 'bisque', 'chocolate', 'darkblue', 'darkgray', 'darkgreen',
  'darkgrey', 'darkred', 'dimgray', 'dimgrey', 'firebrick', 'forestgreen',
  'gainsboro', 'ghostwhite', 'goldenrod', 'honeydew', 'lightblue',
  'lightgray', 'lightgreen', 'lightgrey', 'lightyellow', 'mintcream',
  'mistyrose', 'moccasin', 'oldlace', 'papayawhip', 'peachpuff', 'peru',
  'powderblue', 'rosybrown', 'royalblue', 'saddlebrown', 'sandybrown',
  'seagreen', 'seashell', 'skyblue', 'slateblue', 'slategray', 'slategrey',
  'snow', 'springgreen', 'steelblue', 'thistle', 'whitesmoke', 'yellowgreen',
]);

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, '');
}

/**
 * Extract top-level blocks and media-nested rules into { selector, body } pairs.
 */
function parseRules(css) {
  const clean = stripComments(css);
  const rules = [];
  let i = 0;

  function readBlock(endLimit) {
    while (i < endLimit) {
      while (i < endLimit && /\s/.test(clean[i])) i++;
      if (i >= endLimit) break;
      const start = i;
      let brace = clean.indexOf('{', i);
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
        const saved = i;
        i = brace + 1;
        readBlock(j - 1);
        i = j;
        void saved;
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
    // Check each declaration in body
    const decls = rule.body.split(';');
    for (const rawDecl of decls) {
      const colon = rawDecl.indexOf(':');
      if (colon === -1) continue;
      const prop = rawDecl.slice(0, colon).trim().toLowerCase();
      const val = rawDecl.slice(colon + 1).trim();
      if (!val || prop.startsWith('--')) continue;

      // Ignore non-color properties whose values might contain words or URLs unrelated to color
      // Check data URI SVGs for embedded hex strokes/fills (%23...)
      if (/%23[0-9a-fA-F]{3,8}\b/.test(val)) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (embedded SVG hex)`);
        continue;
      }

      // Remove var(...) calls before scanning for raw literals so fallback-free vars pass
      // Also flag hardcoded fallback colors inside var(--x, #ddd)!
      const hexMatches = val.match(/#[0-9a-fA-F]{3,8}\b/g);
      if (hexMatches) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (hex: ${hexMatches.join(', ')})`);
        continue;
      }

      const fnMatches = val.match(/\b(?:rgba?|hsla?|oklch|oklab|lab|lch)\s*\(/gi);
      if (fnMatches) {
        violations.push(`${rule.selector} { ${prop}: ${val} } (color function)`);
        continue;
      }

      // Check named colors on color-bearing properties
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

function findUndefinedVars(css, definedVars) {
  const missing = [];
  const clean = stripComments(css);
  const re = /var\(\s*(--[a-zA-Z0-9_-]+)/g;
  let m;
  while ((m = re.exec(clean)) !== null) {
    if (!definedVars.has(m[1])) {
      missing.push(m[1]);
    }
  }
  return [...new Set(missing)];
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
  throw new Error(`Unsupported color for contrast check: ${hex}`);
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
  const lighter = Math.max(l1, l2);
  const darker = Math.min(l1, l2);
  return (lighter + 0.05) / (darker + 0.05);
}

test('style.css has no hardcoded colours outside :root', () => {
  const css = fs.readFileSync(path.join(DIST, 'style.css'), 'utf8');
  const violations = findHardcodedColors(css);
  assert.deepEqual(violations, [], `Hardcoded colours found in style.css:\n${violations.join('\n')}`);
});

test('tv.css has no hardcoded colours outside :root', () => {
  const css = fs.readFileSync(path.join(DIST, 'tv.css'), 'utf8');
  const violations = findHardcodedColors(css);
  assert.deepEqual(violations, [], `Hardcoded colours found in tv.css:\n${violations.join('\n')}`);
});

test('every CSS variable used in style.css and tv.css is defined in :root', () => {
  for (const file of ['style.css', 'tv.css']) {
    const css = fs.readFileSync(path.join(DIST, file), 'utf8');
    const defined = extractCustomProperties(css, (sel) => sel === ':root');
    const missing = findUndefinedVars(css, defined);
    assert.deepEqual(missing, [], `Undefined CSS variables in ${file}: ${missing.join(', ')}`);
  }
});

test('style.css default Light palette meets WCAG AA (>= 4.5:1) for normal text', () => {
  const css = fs.readFileSync(path.join(DIST, 'style.css'), 'utf8');
  const vars = extractCustomProperties(css, (sel) => sel === ':root');
  const pairs = [
    ['--ink', '--paper'],
    ['--ink', '--surface'],
    ['--ink-strong', '--surface'],
    ['--muted', '--paper'],
    ['--muted', '--surface'],
    ['--muted-soft', '--paper'],
    ['--muted-soft', '--surface'],
    ['--ink-on-dark', '--ink'],
    ['--danger-text', '--paper'],
    ['--danger-strong', '--surface'],
    ['--danger-action', '--paper'],
    ['--warn-text', '--surface'],
    ['--ink-on-dark', '--badge-alert'],
    ['--ink-on-dark', '--badge-ok'],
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

test('tv.css default Dark palette meets WCAG AA (>= 4.5:1) for normal text', () => {
  const css = fs.readFileSync(path.join(DIST, 'tv.css'), 'utf8');
  const vars = extractCustomProperties(css, (sel) => sel === ':root');
  const pairs = [
    ['--text', '--bg'],
    ['--text', '--panel'],
    ['--muted', '--bg'],
    ['--muted', '--panel'],
    ['--bg', '--accent'],
    ['--filter-active-text', '--filter-active-bg'],
    ['--text', '--year-focus-bg'],
    ['--text', '--card-focus-bg'],
    ['--card-focus-muted', '--card-focus-bg'],
    ['--player-title-text', '--player-bg'],
    ['--player-subtitle-text', '--player-bg'],
    ['--player-caption-text', '--player-bg'],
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

test('mobile header gives album name full room, footer updates with site name, mobile event bar uses short labels, and pages ship favicon', () => {
  const css = fs.readFileSync(path.join(DIST, 'style.css'), 'utf8');
  assert.match(css, /\.topbar \.brand\{grid-column:1 \/ 3;grid-row:1;/);
  assert.match(css, /\.topbar \.upload-link\{grid-column:2;grid-row:2;/);
  assert.match(css, /\.dialog-nav \.nav-short\{display:none\}/);
  assert.match(css, /\.dialog-nav \.nav-full\{display:none\}\.dialog-nav \.nav-short\{display:inline\}/);
  for (const page of ['index.html', 'uk.html']) {
    const html = fs.readFileSync(path.join(DIST, page), 'utf8');
    assert.match(html, /<span class="brand-small" data-site="name">/);
  }
  const ukHtml = fs.readFileSync(path.join(DIST, 'uk.html'), 'utf8');
  assert.ok(ukHtml.includes('<span class="nav-short">Закрити</span>'));
  assert.ok(ukHtml.includes('<span class="nav-short">Схожі фото</span>'));
  for (const page of ['index.html', 'uk.html', 'upload.html', 'upload-uk.html', 'admin.html', 'admin-uk.html', 'tv.html']) {
    const html = fs.readFileSync(path.join(DIST, page), 'utf8');
    assert.ok(html.includes('href="/favicon.ico"'), `${page} missing favicon.ico`);
    assert.ok(html.includes('href="/favicon.svg"'), `${page} missing favicon.svg`);
  }
});
