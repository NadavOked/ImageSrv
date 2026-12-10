// #3032 (the console polish wave, decisions 10/12): (1) the library of images keeps ONE primary button -- the empty state's, the
// header's turns plain while the empty state offers the same action (the ISO tab did it already, iso_tab_404.test.cjs);
// (2) the three adjacent counters of the overview (the health pill, "needs attention", the bell) are not meant to agree --
// each says what it counts, and the numbers are not touched. Runs the shipped console.js in a vm, no browser.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const stubNode = () => ({value: '', innerHTML: '', textContent: '', dataset: {}, style: {removeProperty() {}}, disabled: false, title: '',
  classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}, removeEventListener() {},
  querySelector() { return null; }, querySelectorAll() { return []; }, setAttribute() {}, removeAttribute() {}, focus() {}});

function setup(role = 'admin') {
  const nodes = {};
  const node = (id) => nodes[id] || (nodes[id] = {...stubNode(), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }});
  const ctx = vm.createContext({
    console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, String,
    encodeURIComponent, decodeURIComponent,
    document: {
      hidden: false, querySelectorAll: () => [], querySelector: stubNode, getElementById: node,
      createElement: () => { let text = ''; return {set textContent(v) { text = String(v); },
        get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {},
    },
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}},
    localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: x => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})}),
  });
  vm.runInContext(fs.readFileSync(path.join(root, 'progress.js'), 'utf8'), ctx);
  for (const f of consoleFiles()) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  const run = s => vm.runInContext(s, ctx);
  run(`ME={timezone:"UTC",username:"u",role:"${role}",idle_seconds:300,capabilities:{}}; toast=()=>{};`);
  return {run, node};
}

const IMG = {id: 'img_a10001', name: 'office365', os: 'windows', total_compressed_bytes: 38.2e9, created: '2026-03-03T12:00:00Z',
  updated: '2026-11-10T12:00:00Z', updated_origin: 'capture'};
const primaries = (html) => html.match(/class="btn primary"/g) || [];
const CAPTURE = /<button class="btn primary" onclick="openCapture\(\)/;

test('an empty library: one primary button, the empty state\'s; the header\'s capture button is plain', () => {
  const {run} = setup();
  run('IMAGES=[]; IMAGES_FOLDER=null; FOLDERS=[]; CAPTURE_TASKS=[];');
  const header = run('images(0)').split('<div class="body">')[0];
  const body = run('imagesTableHtml()');
  assert.match(body, CAPTURE, 'the empty state keeps the primary');
  assert.match(header, /<button class="btn" onclick="openCapture\(\)/, 'the header\'s is plain');
  assert.equal(primaries(run('images(0)')).length, 1, 'exactly one primary button on the page');
});

test('a library with images: the header\'s capture button is the primary', () => {
  const {run} = setup();
  run(`IMAGES=[${JSON.stringify(IMG)}]; IMAGES_FOLDER=null; FOLDERS=[]; CAPTURE_TASKS=[];`);
  assert.match(run('images(0)').split('<div class="body">')[0], CAPTURE);
  assert.equal(primaries(run('images(0)')).length, 1);
});

test('a library not read yet: no empty state is shown, so the header keeps the primary (a "not read" is not an "empty")', () => {
  const {run} = setup();
  run('IMAGES=null; IMAGES_FOLDER=null; FOLDERS=[]; CAPTURE_TASKS=[];');
  assert.match(run('images(0)').split('<div class="body">')[0], CAPTURE);
});

test('an empty library with a capture in flight: the table shows the capture, not the empty state, so the header keeps the primary', () => {
  const {run} = setup();
  run('IMAGES=[]; IMAGES_FOLDER=null; FOLDERS=[]; CAPTURE_TASKS=[{id:"t1",type:"capture",name:"Kali",machine:"b1",disk:"sda",state:"running"}];');
  assert.doesNotMatch(run('imagesTableHtml()'), /אין אימג'ים בספרייה/);
  assert.match(run('images(0)').split('<div class="body">')[0], CAPTURE);
});

test('another tab of the library (captures): the header keeps its primary even when the library is empty', () => {
  const {run} = setup();
  run('IMAGES=[]; IMAGES_FOLDER=null; FOLDERS=[]; CAPTURE_TASKS=[];');
  assert.match(run('images(1)').split('<div class="body">')[0], CAPTURE);
});

const HEALTH = [{id: 'a', label: 'מולטיקאסט', state: 'warn', detail: 'chunkcast לא נמצא'}, {id: 'b', label: 'דיסק', state: 'ok', detail: ''}];

test('the health pill says it counts the server\'s health checks, and the number is the failing checks', () => {
  const {run} = setup();
  run(`HEALTH=${JSON.stringify(HEALTH)}; OVERVIEW={images:0,machines:0,storage:null,session:null,room:null,pulls:[],now:"2026-12-10T09:00:00Z"};`);
  const html = run('home(0)');
  assert.match(html, /<span title="[^"]*בדיקות הבריאות של השרת[^"]*"><span class="pill warn">1 אזהרה<\/span><\/span>/);
});

test('"needs attention" says what its number counts, and the number stays the list length', () => {
  const {run} = setup();
  run(`HEALTH=${JSON.stringify(HEALTH)}; OVERVIEW={images:0,machines:0,storage:null,session:null,room:null,pulls:[],now:"2026-12-10T09:00:00Z"};`);
  const html = run('home(0)');
  assert.match(html, /<span title="[^"]*הפריטים ברשימה שמתחת[^"]*">דורש טיפול<\/span><span class="cnt">1<\/span>/);
});

test('the bell says what it counts, in its title, next to the number (the aria-label keeps the plain count)', () => {
  const {run, node} = setup();
  run(`MACHINES=[]; HEALTH=${JSON.stringify(HEALTH)}; SECONDARY_STATUS={haifa: {connected: false}}; updateAlertBadge()`);
  const btn = node('alertBtn').attrs;
  assert.equal(btn['aria-label'], 'התראות: 2');
  assert.match(btn.title, /^התראות: 2\. .*מחשבים כושלים.*בדיקות בריאות.*שרתי משנה.*שאלות/);
  run('HEALTH=[]; SECONDARY_STATUS={}; updateAlertBadge()');
  assert.equal(node('alertBtn').attrs.title, 'התראות', 'no alerts: the plain name');
});

test('the three labels are three different sentences (they count three different things)', () => {
  const {run} = setup();
  const w = JSON.parse(run('JSON.stringify(COUNTER_WHAT)'));
  assert.equal(new Set(Object.values(w)).size, 3);
  for (const s of Object.values(w)) assert.ok(s.length > 20, s);
});
