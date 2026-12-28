'use strict';
// Single source of truth for the admin page's scripts, read from dist/admin.html (or dist/admin-uk.html).
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const DIST = path.join(__dirname, 'dist');
const SHARED = new Set([
 'site-settings.js', 'locale-data.js', 'locale.js',
 'highlight-film.js', 'highlight-player.js', 'album-video.js',
 'admin-space.js', 'admin-counts.js', 'highlight-editor.js', 'highlight-editor.uk.js',
]);
const MODULES = new Set([
 'admin-setup', 'admin-welcome', 'admin-overview', 'admin-family',
 'admin-videos', 'admin-video-people', 'admin-held-names', 'admin-own-adds',
 'admin-tell-us', 'admin-short-home', 'admin-held-dates', 'admin-import-people',
]);

function allAdminHtmlScripts(lang = 'en') {
 const html = fs.readFileSync(path.join(DIST, lang === 'uk' ? 'admin-uk.html' : 'admin.html'), 'utf8');
 return Array.from(html.matchAll(/<script[^>]+src="\/([^"]+\.js)"/g), m => m[1])
  .filter(name => !name.startsWith('api/'));
}

function stemOf(filename) {
 return filename.replace(/(\.uk)?\.js$/, '');
}

/** Core admin.js + all split parts (admin-base, admin-training, admin-face-names, admin-filtered, admin-covers, admin). */
function coreAdminScripts(lang = 'en') {
 return allAdminHtmlScripts(lang).filter(name => {
  if (SHARED.has(name)) return false;
  return !MODULES.has(stemOf(name));
 });
}

/** Concatenated source of admin.js and all its split parts, in admin.html load order. */
function readAdminSource(lang = 'en') {
 return coreAdminScripts(lang).map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n');
}

/** Run every core admin script (and any optional extra scripts) in exact admin.html order inside ctx. */
function runCoreAdmin(ctx, lang = 'en') {
 for (const name of coreAdminScripts(lang)) {
  vm.runInContext(fs.readFileSync(path.join(DIST, name), 'utf8'), ctx, { filename: name });
 }
}

/** Concatenated source of named modules plus all core admin scripts in admin.html load order. */
function bundleAdmin(lang = 'en', mods = []) {
 const ext = lang === 'uk' ? '.uk.js' : '.js';
 const files = [...mods.map(m => m + ext), ...coreAdminScripts(lang)];
 return files.map(name => fs.readFileSync(path.join(DIST, name), 'utf8')).join('\n');
}

module.exports = { allAdminHtmlScripts, coreAdminScripts, readAdminSource, runCoreAdmin, bundleAdmin };
