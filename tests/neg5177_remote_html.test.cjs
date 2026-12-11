// #5177: remote.html -- the page of "remote mode". It has no logic of its own, but three things in it are contracts that other
// code stands on and that a typo would break without any error: the inline theme script (runs before the first paint, so a wrong
// value flashes the wrong theme), the order of the scripts (the RFB core must exist before the monitor client, and both before
// the page), and the placeholders and element id that the server and remote.js look for by name.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');
const html = fs.readFileSync(path.join(root, 'remote.html'), 'utf8');

function runThemeScript({stored, throws = false} = {}) {
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  assert.ok(m, 'the inline script');
  const attrs = {};
  const read = [];
  const ctx = vm.createContext({document: {documentElement: {setAttribute: (k, v) => { attrs[k] = v; }}},
    localStorage: {getItem: (k) => { read.push(k); if (throws) throw new Error('blocked'); return stored; }}});
  vm.runInContext(m[1], ctx);
  return {attrs, read};
}

test('the theme before the first paint: dark only when "dark" is stored under the console key; anything else, nothing or a blocked storage is light', () => {
  assert.deepEqual(runThemeScript({stored: 'dark'}).attrs, {'data-theme': 'dark'});
  assert.deepEqual(runThemeScript({stored: 'light'}).attrs, {'data-theme': 'light'});
  assert.deepEqual(runThemeScript({stored: null}).attrs, {'data-theme': 'light'});
  assert.deepEqual(runThemeScript({stored: 'Dark'}).attrs, {'data-theme': 'light'});
  assert.deepEqual(runThemeScript({stored: 'auto'}).attrs, {'data-theme': 'light'});
  assert.deepEqual(runThemeScript({throws: true}).attrs, {'data-theme': 'light'});
  assert.deepEqual(runThemeScript({stored: 'dark'}).read, ['imagesrv-theme'], 'the same key as the console');
});

test('the scripts load in dependency order: RFB core, then the monitor client, then the page, each with the version tag', () => {
  const srcs = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map((m) => m[1]);
  assert.deepEqual(srcs, ['rfb-core.js?v=__IMAGESRV_V__', 'remote-monitor.js?v=__IMAGESRV_V__', 'remote.js?v=__IMAGESRV_V__']);
  for (const f of ['rfb-core.js', 'remote-monitor.js', 'remote.js']) assert.ok(fs.existsSync(path.join(root, f)), f);
});

test('every stylesheet and the icon carry the version tag, so a new release is never served from an old cache', () => {
  const links = [...html.matchAll(/<link [^>]*href="([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(links, ['favicon.svg?v=__IMAGESRV_V__', 'design-tokens.css?v=__IMAGESRV_V__', 'remote.css?v=__IMAGESRV_V__']);
  for (const l of links) assert.ok(fs.existsSync(path.join(root, l.split('?')[0])), l);
  assert.match(html, /<link rel="icon" type="image\/svg\+xml" href="favicon\.svg/);
  assert.match(html, /<link rel="stylesheet" href="design-tokens\.css/);
  assert.match(html, /<link rel="stylesheet" href="remote\.css/);
});

test('the server fills the remote-mode placeholder, and remote.js reads the same meta name and the element with the id it renders into', () => {
  assert.match(html, /<meta name="remote-mode" content="__REMOTE_ON__">/);
  const page = fs.readFileSync(path.join(root, 'remote.js'), 'utf8');
  assert.match(page, /meta\[name="remote-mode"\]/);
  assert.match(page, /getElementById\("app"\)/);
  assert.match(html, /<div id="app"><\/div>/);
  const server = fs.readFileSync(path.resolve(__dirname, '../server/console/static_pages.py'), 'utf8');
  assert.ok(server.includes('b"__REMOTE_ON__"'), 'the server replaces this exact token');
});

test('the page is a Hebrew right-to-left phone page: language, direction, viewport and a no-JavaScript fallback to the full console', () => {
  assert.match(html, /^<!doctype html>\s*<html lang="he" dir="rtl">/);
  assert.match(html, /<meta charset="utf-8">/);
  assert.match(html, /<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">/);
  assert.match(html, /<title>מצב שלט — ImageSrv<\/title>/);
  assert.match(html, /<noscript><p style="padding:16px">מצב שלט דורש JavaScript\. <a href="\/console\/\?ui=full">לתצוגה המלאה<\/a><\/p><\/noscript>/);
});
