// #4618 (נדב 03/12): ברשימת המוניטור בטלפון, למכונה דלוקה יש תמונה ממוזערת של המסך מהשרת, שמתחלפת כל 5 ש'.
// מריצים את remote.js ב-vm מול document ו-fetch מזויפים, נכנסים ללשונית המוניטור וקוראים את ה-HTML שצויר.
// מכונה כבויה: בלי תמונה (ובלי בקשה למכונה שלא תענה).
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const src = fs.readFileSync(path.resolve(__dirname, '../server/static/remote.js'), 'utf8');

const tick = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };

async function monitorList(machines, now) {
  const app = {innerHTML: '', handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; }};
  const answer = (url) => url.endsWith('/me') ? {username: 'labtech', role: 'deploy'} : {machines, round: null};
  const document = {
    getElementById: (id) => id === 'app' ? app : null,
    querySelector: () => ({content: '1'}),
    addEventListener() {}, activeElement: null, visibilityState: 'visible',
  };
  const fetch = async (url) => ({status: 200, ok: true, text: async () => JSON.stringify(answer(url))});
  class FixedDate extends Date { static now() { return now; } }
  const ctx = vm.createContext({console, document, fetch, location: {protocol: 'https:', host: 'srv'}, window: {},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, Date: FixedDate, Math, JSON, Number, String, Array, Object, Promise, Error, isNaN});
  vm.runInContext(src, ctx);
  await tick();
  const tab = {dataset: {go: 'mon'}};
  app.handlers.click({target: {closest: () => tab}, stopPropagation() {}});
  await tick();
  return app.innerHTML;
}

const m = (extra) => Object.assign({mac: 'aa:bb:cc:dd:ee:01', name: 'משכפל 1', awake: true, drawer_list: []}, extra);

test('a machine that is on gets the server thumbnail, in a 5 second window', async () => {
  const html = await monitorList([m()], 1700000004999);
  assert.match(html, /<img src="\/api\/console\/remote\/monitor\/aa%3Abb%3Acc%3Add%3Aee%3A01\/thumb\?t=340000000" alt="">/);
  const later = await monitorList([m()], 1700000005000);
  assert.match(later, /\/thumb\?t=340000001"/);
});

test('a machine that is off gets no thumbnail', async () => {
  const html = await monitorList([m({awake: false})], 1700000000000);
  assert.doesNotMatch(html, /\/thumb/);
  assert.match(html, /<span class="thumb off" aria-hidden="true"><\/span>/);
});
