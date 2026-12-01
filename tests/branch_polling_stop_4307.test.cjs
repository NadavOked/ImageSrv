// #4307 -- leaving a server context stops the branches page's live polling.
// console.js:2015 called `stopBranchPolling`, a name that exists nowhere; the `typeof`
// guard hid it, so the call was swallowed. The function is `stopBranchLivePolling`
// (branches.js). The test arms the real timer variable and asks the real
// `setServerContext` -> `resetServerCaches` path to clear it.
// Negative control: the PR body.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const stubNode = () => ({value: '', innerHTML: '', textContent: '', className: '', attrs: {}, dataset: {}, style: {removeProperty() {}},
  classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }}, addEventListener() {}, removeEventListener() {},
  querySelector() { return null; }, querySelectorAll() { return []; }, setAttribute() {}, getAttribute() { return null; },
  closest() { return null; }, removeAttribute() {}, hasAttribute() { return false; }, focus() {}, click() {}});

function setup() {
  const cleared = [];
  const ctx = vm.createContext({
    console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, Object, Array, String, RegExp, Error,
    encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelectorAll: () => [], querySelector: stubNode, getElementById: stubNode,
      createElement: stubNode, documentElement: {setAttribute() {}}, body: stubNode(),
      addEventListener() {}, removeEventListener() {}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}},
    localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval: (id) => cleared.push(id), setTimeout: () => 1, clearTimeout() {},
    fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})}),
  });
  for (const f of ['progress.js', ...consoleFiles(), 'reorder.js', 'net.js', 'netcfg.js', 'storage_nodes.js', 'drivers.js', 'storage.js', 'disks.js', 'branches.js']) {
    vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx, {filename: f});
  }
  return {run: (s) => vm.runInContext(s, ctx), cleared};
}

test('moving to another server context stops the branches live timer', () => {
  const t = setup();
  t.run('ME = {username: "noc", role: "admin"}; PRIMARY_ME = ME; BRANCH_LIVE_TIMER = 4307;');
  t.run('setServerContext("n0de", "חיפה")');
  assert.deepEqual(t.cleared.filter((id) => id === 4307), [4307], 'clearInterval(BRANCH_LIVE_TIMER) did not run');
  assert.equal(t.run('BRANCH_LIVE_TIMER'), null);
});

test('console.js calls only functions that exist (no typeof guard over a missing name)', () => {
  const t = setup();
  assert.equal(t.run('typeof stopBranchLivePolling'), 'function');
  assert.equal(t.run('typeof stopBranchPolling'), 'undefined');
  assert.ok(!/stopBranchPolling\b/.test(fs.readFileSync(path.join(root, 'console.js'), 'utf8')));
});
