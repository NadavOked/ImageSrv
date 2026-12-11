// #4618: ברשימת המוניטור בטלפון, משכפל כבוי נושא "כבוי מאז HH:MM" (מוקאפ 01/12), לפי `last_seen` שהשרת מחזיר.
// מריצים את remote.js ב-vm מול document ו-fetch מזויפים, נכנסים ללשונית המוניטור וקוראים את ה-HTML שצויר.
// חותמת חסרה או שאינה נקראת = "כבוי" בלבד, בלי שעה מומצאת (עיקרון 5).
process.env.TZ = 'UTC';   // השעה המצוירת היא של המכשיר; כאן קבועה כדי שהציפייה תהיה מספר ולא חישוב
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const src = fs.readFileSync(path.resolve(__dirname, '../server/static/remote.js'), 'utf8');

const pad = (n) => String(n).padStart(2, '0');
const tick = async () => { for (let i = 0; i < 12; i++) await new Promise((r) => setImmediate(r)); };

async function monitorList(machines) {
  const app = {innerHTML: '', handlers: {}, addEventListener(type, fn) { this.handlers[type] = fn; }};
  const answer = (url) => url.endsWith('/me') ? {username: 'labtech', role: 'deploy'} : {machines, round: null};
  const document = {
    getElementById: (id) => id === 'app' ? app : null,
    querySelector: () => ({content: '1'}),
    addEventListener() {}, activeElement: null, visibilityState: 'visible',
  };
  const fetch = async (url) => ({status: 200, ok: true, text: async () => JSON.stringify(answer(url))});
  const ctx = vm.createContext({console, document, fetch, location: {protocol: 'https:', host: 'srv'}, window: {},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, Date, Math, JSON, Number, String, Array, Object, Promise, Error, isNaN});
  vm.runInContext(src, ctx);
  await tick();                                                  // /me, then the room
  const tab = {dataset: {go: 'mon'}};
  app.handlers.click({target: {closest: () => tab}, stopPropagation() {}});
  await tick();
  return app.innerHTML;
}

const off = (extra) => Object.assign({mac: 'aa:01', name: 'משכפל 3', awake: false, drawer_list: []}, extra);

test('an off machine says since when, from the server last_seen', async () => {
  const today = new Date(Date.now() - 60 * 1000);                // a minute ago: the same day in any zone the test runs in
  const html = await monitorList([off({last_seen: today.toISOString()})]);
  assert.match(html, new RegExp('כבוי מאז <span class="num">' + pad(today.getHours()) + ':' + pad(today.getMinutes()) + '</span>'));
});

test('an off machine of another day shows the day before the time', async () => {
  const html = await monitorList([off({last_seen: '2026-12-01T08:10:00+00:00'})]);
  assert.match(html, /כבוי מאז <span class="num">01\/12 08:10<\/span>/);
});

test('no stamp, or one that does not read, is "כבוי" and no time at all', async () => {
  for (const last_seen of [null, undefined, 'not-a-time']) {
    const html = await monitorList([off({last_seen})]);
    assert.match(html, /<div class="sub">כבוי<\/div>/, String(last_seen));
    assert.doesNotMatch(html, /כבוי מאז/, String(last_seen));
  }
});

test('a machine that is on does not get "off since", even with an old stamp', async () => {
  const html = await monitorList([off({awake: true, last_seen: '2026-12-01T08:10:00+00:00'})]);
  assert.match(html, /<div class="sub">מחובר<\/div>/);
  assert.doesNotMatch(html, /כבוי/);
});
