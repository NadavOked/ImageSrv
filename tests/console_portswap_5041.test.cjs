// #5041: החלפת פורט הקונסולה -- המסך שנבנה לפי המוקאפ המאושר (console-full.html, W.changePort).
// הקובץ האמיתי (console-portswap.js) רץ ב-vm מול DOM מזערי ו-fetch מזויף. עיקרון 5: "לא הצלחנו לבדוק" אינו אישור.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');
const html = fs.readFileSync(path.join(root, 'console-portswap.js'), 'utf8');
const services = fs.readFileSync(path.join(root, 'console-services.js'), 'utf8');

function setup({state = {port: 443, window_s: 60, round_active: false}, check = () => ({ok: true, reason: 'פורט 18443 פנוי.'}), swap = () => ({ok: true})} = {}) {
  const nodes = {}, requests = [], toasts = [];
  const node = (k) => nodes[k] || (nodes[k] = {value: '', innerHTML: '', textContent: '', className: '', disabled: false, hidden: false, listeners: {},
    addEventListener(e, f) { this.listeners[e] = f; }, classList: {toggle() {}}, style: {}});
  let sheetArgs = null;
  const ctx = vm.createContext({console, Number, Math, JSON, Promise, String, Array, Object, Date, setInterval: () => 1, clearInterval() {},
    setTimeout: (f) => { Promise.resolve().then(f); return 1; }, clearTimeout() {},
    location: {hostname: '10.10.10.8', hash: '', port: ''}, window: {addEventListener() {}},
    esc: (x) => String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'),
    $: (sel) => node(sel), uiIcon: () => '<i/>', WIN_ICONS: {ok: '<ok/>'}, winIcon: () => '<info/>',
    guarded: (n, f) => f, toast: (m) => toasts.push(m),
    sheet: (a) => { sheetArgs = a; },
    api: async (p) => { requests.push({p, m: 'GET'}); return state; },
    post: async (p, body) => {
      requests.push({p, m: 'POST', body});
      const r = p.endsWith('/check') ? check(body) : swap(body);
      if (r instanceof Error) throw r;
      return r;
    }});
  vm.runInContext(html, ctx);
  return {ctx, nodes, requests, toasts, node, sheet: () => sheetArgs};
}
const settle = () => new Promise((r) => setImmediate(r));
async function type(h, v) { h.node('#cp-in').value = v; h.node('#cp-in').listeners.input(); await settle(); await settle(); }
async function open(h) { h.node('#sf-hint').textContent = 'x'; await h.ctx.cpOpen(); }

test('#5041 פורט פנוי: הכפתור נדלק עם הפורט, והסיבה היא של השרת כלשונה', async () => {
  const h = setup(); await open(h); await type(h, '18443');
  assert.equal(h.node('#sf-submit').disabled, false);
  assert.equal(h.node('#sf-submit').textContent, 'החלף לפורט 18443');
  assert.match(h.node('#cp-res').innerHTML, /פורט 18443 פנוי\./);
  assert.equal(JSON.stringify(h.requests.filter((r) => r.m === 'POST').map((r) => r.body)), '[{"port":18443}]');
});

test('#5041 סירוב של השרת: הכפתור מנוטרל והסיבה מוצגת בעברית כמו שהשרת אמר', async () => {
  const h = setup({check: () => ({ok: false, reason: 'פורט 7712 שמור לשירות של ImageSrv.'})}); await open(h); await type(h, '7712');
  assert.equal(h.node('#sf-submit').disabled, true);
  assert.match(h.node('#cp-res').innerHTML, /שמור לשירות של ImageSrv/);
  assert.match(h.node('#cp-res').className, /bad/);
});

test('#5041 לא הצלחנו לבדוק (השרת נכשל) אינו אישור: הכפתור נשאר מנוטרל', async () => {
  const h = setup({check: () => Object.assign(new Error('x'), {status: 500})}); await open(h); await type(h, '18443');
  assert.equal(h.node('#sf-submit').disabled, true);
  assert.match(h.node('#cp-res').innerHTML, /לא הצלחנו לבדוק/);
});

test('#5041 סבב פעיל: גם פורט פנוי לא מדליק את הכפתור, והחלון מסביר למה', async () => {
  const h = setup({state: {port: 443, window_s: 60, round_active: true}}); await open(h);
  assert.match(h.sheet().fields[0].html, /יש סבב פעיל/);
  await type(h, '18443');
  assert.equal(h.node('#sf-submit').disabled, true);
  assert.match(h.node('#cp-res').innerHTML, /לא יחליף בזמן סבב/);
});

test('#5041 קלט לא תקין לא נשלח לשרת', async () => {
  const h = setup(); await open(h); await type(h, '80000');
  assert.equal(h.requests.filter((r) => r.m === 'POST').length, 0);
  assert.equal(h.node('#sf-submit').disabled, true);
});

test('#5041 ההחלפה עצמה חסרה בשרת (404): הודעה כנה, לא הצלחה', async () => {
  const h = setup({swap: () => Object.assign(new Error('Not Found'), {status: 404})}); await open(h); await type(h, '18443');
  await h.sheet().onSubmit();
  assert.match(h.toasts.at(-1), /עדיין לא קיימת בשרת/);
});

test('#5041 כפתור "שנה" בשורת הקונסולה, למנהל בלבד', () => {
  const c = vm.createContext({esc: (x) => String(x), isAdmin: () => true});
  vm.runInContext(services.slice(services.indexOf('function svcPortCell'), services.indexOf('function svcSwitchCell')), c);
  const row = {port: '443', proto: 'tcp'};
  assert.match(c.svcPortCell({id: 'http_console'}, row), /onclick="cpOpen\(\)"/);
  assert.doesNotMatch(c.svcPortCell({id: 'tftp'}, row), /cpOpen/);
  c.isAdmin = () => false;
  assert.doesNotMatch(c.svcPortCell({id: 'http_console'}, row), /cpOpen/);
});
