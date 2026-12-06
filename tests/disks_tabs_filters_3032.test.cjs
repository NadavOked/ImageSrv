// #3032 (console polish): the disks page, run through the real console.js (UI.objHeader) and disks.js.
//  (1) a tab's count is drawn the one way the rest of the console draws it -- `<small>` after the name -- not as "(n)" text pasted into the label.
//  (2) the red / orange tabs do not repeat the "כל המצבים" select (the state is the tab); the all-disks tab keeps it.
//      A state picked in the all-disks tab must not silently empty the red tab, where no select shows it.
// Negative control: disks.js back to main -- tabs read "אדומים (1)" and the red tab carries the select.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

function setup() {
  const nodes = new Map();
  const node = (key) => {
    if (!nodes.has(key)) nodes.set(key, {key, value: '', innerHTML: '', textContent: '', className: '', hidden: false, dataset: {}, style: {removeProperty() {}},
      classList: {add() {}, remove() {}, toggle() {}, contains: () => false}, addEventListener() {}, removeEventListener() {}, remove() {},
      querySelector: () => null, querySelectorAll: () => [], setAttribute() {}, removeAttribute() {}, hasAttribute: () => false, focus() {}});
    return nodes.get(key);
  };
  const ctx = vm.createContext({console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, String, Array, encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelector: node, querySelectorAll: () => [], getElementById: (id) => node('#' + id),
      createElement: () => node('new'), documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false})}, localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})})});
  for (const f of ['progress.js', ...consoleFiles(), 'disks.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx, {filename: f});
  const run = (s) => vm.runInContext(s, ctx);
  run('ME={timezone:"UTC",username:"admin",role:"admin",capabilities:{classrooms:true}}; current="disks"; renderCurrent=()=>{};');
  return {ctx, run};
}

const D = (o) => ({serial: 'S', model: 'M', size_bytes: null, set_id: null, set_name: null, label: null, suffix: null, state: 'ok', reason: null,
  last_good_write: null, last_fail: null, in_machine: false, mac: null, machine: null, port: null, last_seen: null, ...o});
const DISKS = [D({serial: 'R1', state: 'red'}), D({serial: 'O1', state: 'orange'}), D({serial: 'O2', state: 'orange'}), D({serial: 'G1', state: 'ok'}),
  D({serial: 'G2', state: 'ok'}), D({serial: 'G3', state: 'ok'})];

function page(tab, filter = {}) {
  const {run} = setup();
  run(`Object.assign(DK, {disks: ${JSON.stringify(DISKS)}, sets: [{id: 1}], rounds: [], tab: ${tab}}); Object.assign(DK.filter, ${JSON.stringify(filter)});`);
  return {html: run('disksPage()'), run};
}
const tabButtons = (html) => [...html.matchAll(/<button type="button" class="tab[^"]*"[^>]*>(.*?)<\/button>/g)].map((m) => m[1]);
const hasStateSelect = (html) => html.includes('aria-label="כל המצבים"');

test('each tab shows its count as <small> after the name, never as "(n)" text', () => {
  const tabs = tabButtons(page(0).html);
  assert.deepEqual(tabs.slice(0, 4), ['כל הדיסקים<small>6</small>', 'אדומים<small>1</small>', 'כתומים<small>2</small>', 'סטים<small>1</small>']);
  assert.equal(tabs.length, 5);
  assert.ok(tabs.every((t) => !/\(\d+\)/.test(t)), tabs.join('|'));
});

test('the count follows the data: a read list of write copies gets its count, an unread one stays a plain name', () => {
  const {run} = page(0);
  assert.equal(tabButtons(run('disksPage()'))[4], 'עותקי בדיקת כתיבה');
  run('DK.copies = {copies: [{}, {}, {}], unreadable: []}');
  assert.equal(tabButtons(run('disksPage()'))[4], 'עותקי בדיקת כתיבה<small>3</small>');
});

test('red and orange tabs do not repeat the state select; the all-disks tab keeps it; the other filters stay everywhere', () => {
  for (const tab of [1, 2]) {
    const {html} = page(tab);
    assert.equal(hasStateSelect(html), false, `tab ${tab}`);
    for (const label of ['כל המכונות', 'כל הסבבים', 'כל המגירות', 'כל האימג׳ים', 'כל הדגמים']) assert.ok(html.includes(`aria-label="${label}"`), `${label} in tab ${tab}`);
    assert.ok(html.includes('aria-label="חיפוש דיסק"') && html.includes('בלי סט'));
  }
  assert.equal(hasStateSelect(page(0).html), true);
});

test('a state picked in the all-disks tab does not empty the red tab, where no select shows it', () => {
  const {run} = page(1, {state: 'ok'});
  assert.deepEqual(JSON.parse(run('JSON.stringify(dkFiltered("red").map((d) => d.serial))')), ['R1']);
  assert.deepEqual(JSON.parse(run('JSON.stringify(dkFiltered("").map((d) => d.serial))')), ['G1', 'G2', 'G3']);   // the all-disks tab still honours it
});
