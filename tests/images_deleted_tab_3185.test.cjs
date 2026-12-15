// #3185 (section 7 + mockup approved by Nadav 10/12): the "deleted" tab of the image library. console.js runs in a vm against a
// minimal DOM and a fake fetch, and the output is checked as text. Principle 5: "not read" is not "nothing was deleted", and a
// value that was not measured (a BitLocker volume has no compression ratio) is "unknown", never 0.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

function setup(fixtures) {
  const nodes = {}, requests = [];
  const node = (id) => nodes[id] || (nodes[id] = {id, value: '', innerHTML: '', textContent: '', dataset: {}, style: {removeProperty() {}},
    classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}, removeEventListener() {}, files: [], disabled: false,
    querySelector() { return null; }, querySelectorAll() { return []; }, setAttribute() {}, removeAttribute() {}, focus() {}});
  const ctx = vm.createContext({
    console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, Array, Object, Error, String,
    encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelectorAll: () => [], querySelector: () => node('q'), getElementById: (id) => node('#' + id),
      createElement: () => { let text = ''; return {set textContent(v) { text = String(v); },
        get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}},
    localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async (url) => {
      const key = url.replace('/api/console', '').split('?')[0];
      requests.push(key);
      const f = fixtures[key];
      if (f instanceof Error) return {status: 500, ok: false, headers: {get: () => null}, json: async () => ({detail: f.message})};
      return {status: 200, ok: true, headers: {get: () => null}, json: async () => (f === undefined ? {} : f)};
    }});
  for (const f of ['progress.js', ...consoleFiles()]) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  const run = (s) => vm.runInContext(s, ctx);
  run('ME={username:"u",role:"admin",idle_seconds:300,capabilities:{},view:"advanced"}; current="images"; renderCurrent=()=>{}; IMAGES=[]; FOLDERS=[]; OVERVIEW=null;');
  return {run, requests, node};
}

const D_OFFICE = {id: 'img_off1', name: 'Office 2023 <b>x</b>', os: 'windows', deleted_at: '2026-12-02T10:00:00+00:00', deleted_by: 'admin', unreadable: false,
  size_bytes: 41e9, compression_ratio: 2.1, min_target_bytes: 132e9};
const D_BITLOCKER = {id: 'img_bl01', name: 'Win10 BitLocker', os: 'windows', deleted_at: '2026-09-21T10:00:00+00:00', deleted_by: 'nadav', unreadable: false,
  size_bytes: 36.5e9, compression_ratio: null, min_target_bytes: null};
const D_BROKEN = {id: 'img_bad1', deleted_at: '2026-01-01T00:00:00+00:00', unreadable: true};

test('the tab sits between captures and storage, with its count, and the other tabs moved one place', async () => {
  const {run} = setup({'/images/deleted': [D_OFFICE, D_BITLOCKER]});
  await run('loadDeletedImages()');
  assert.equal(JSON.stringify(run('imagesTabs()')), JSON.stringify(['קבצים', 'קליטות', 'נמחקו', 'אחסון']));
  assert.match(run('images(0)'), /נמחקו<small>2<\/small>/);
  assert.match(run('images(3)'), /אימות הספרייה|פנוי בדיסק/, 'storage is the fourth tab now');
});

test('a deleted image shows name, size, ratio, the smallest disk, when and by whom; the name is escaped; no red, no row action', async () => {
  const {run} = setup({'/images/deleted': [D_OFFICE]});
  await run('loadDeletedImages()');
  const html = run('images(2)');
  assert.match(html, /אימג&#39;ים שנמחקו/);
  assert.match(html, /Office 2023 &lt;b&gt;x&lt;\/b&gt;/);
  assert.doesNotMatch(html, /Office 2023 <b>x/);
  assert.match(html, /38\.2 GB/);
  assert.match(html, /2\.1 : 1/);
  assert.match(html, /<b><bdi dir="ltr">256 GB<\/bdi><\/b> ומעלה/);
  assert.match(html, /נדרש לפחות <bdi dir="ltr">132 GB/);
  assert.match(html, /<span class="sub muted">admin<\/span>/);
  assert.match(html, /הקבצים של האימג'ים האלה נמחקו מהדיסק/);
  const table = html.split('id="del-table"')[1];
  assert.ok(table && table.includes('<table'), 'the table is there');
  assert.doesNotMatch(table, /danger|<button|kebab|onclick=/, 'nothing to do on a row: no button and no red');
});

test('a ratio and a disk size that were not measured say unknown, never 0; a summary that could not be read says so', async () => {
  const {run} = setup({'/images/deleted': [D_BITLOCKER, D_BROKEN]});
  await run('loadDeletedImages()');
  const html = run('images(2)');
  assert.equal((html.match(/>לא ידוע</g) || []).length, 2, 'the ratio and the disk of the BitLocker image');
  assert.doesNotMatch(html, /0\.0 : 1|0 : 1/);
  assert.match(html, /הסיכום לא נקרא/);
  assert.match(html, /img_bad1/);
});

test('a list that was not read is not "no image was deleted"; an empty list says nothing was deleted yet', async () => {
  const bad = setup({'/images/deleted': new Error('boom')});
  await bad.run('loadDeletedImages()');
  assert.equal(bad.run('DELETED_IMAGES'), null);
  assert.match(bad.run('images(2)'), /רשימת האימג'ים שנמחקו לא נקראה/);
  assert.doesNotMatch(bad.run('images(2)'), /עוד לא נמחק אימג/);
  assert.doesNotMatch(bad.run('images(0)'), /נמחקו<small>/, 'no count on the tab when the list was not read');
  const none = setup({'/images/deleted': []});
  await none.run('loadDeletedImages()');
  assert.match(none.run('images(2)'), /עוד לא נמחק אימג/);
});

test('the search filters by name, and loadImages reads the deleted list even when it fails (the library still loads)', async () => {
  const {run, requests, node} = setup({'/images/deleted': [D_OFFICE, D_BITLOCKER], '/images': [], '/folders': []});
  await run('loadImages()');
  assert.ok(requests.includes('/images/deleted'));
  run('imagesDeletedFilter("bitlocker")');
  const table = node('#del-table').innerHTML;
  assert.match(table, /Win10 BitLocker/);
  assert.doesNotMatch(table, /Office 2023/);
  run('imagesDeletedFilter("nothing like it")');
  assert.match(node('#del-table').innerHTML, /אין אימג&#39;ים שנמחקו שתואמים לחיפוש/);
  const failing = setup({'/images/deleted': new Error('boom'), '/images': [{id: 'a', name: 'A'}], '/folders': []});
  await failing.run('loadImages()');
  assert.equal(failing.run('IMAGES.length'), 1, 'the library loaded although the deleted list did not');
});

test('the delete windows say that a summary is kept', async () => {
  const {run} = setup({});
  run('sheets=[]; sheet=(o)=>sheets.push(o); IMAGES=[{id:"a",name:"A",total_compressed_bytes:1e9},{id:"b",name:"B"}]; IMG.sel=new Set(["a","b"]);');
  run('deleteImage(encodeId("a"))');
  run('bulkDelete()');
  const [one, many] = run('sheets.map(s=>s.note)');
  assert.match(one, /יישמר סיכום בלשונית &#39;נמחקו&#39;|יישמר סיכום בלשונית 'נמחקו'/);
  assert.match(many, /יישמר סיכום של כל אחד/);
});
