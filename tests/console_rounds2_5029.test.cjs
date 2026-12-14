// #5029: סבב הפצה עם שני סבבים פעילים -- הקובץ האמיתי (console-rounds2.js) ב-vm, מול החוזה ROOM.rounds[].
// עיקרון 5: קצב שלא נמדד הוא "—" ואין פס חלוקה; עצירה היא של סבב אחד, והשני לא נעצר.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const src = fs.readFileSync(path.resolve(__dirname, '../server/static/console-rounds2.js'), 'utf8');

const mach = (name, ip, state, disks, extra = {}) => ({mac: 'aa:' + name, name, ip, state, disks, ...extra});
const R12 = {id: 'room_a', number: 12, image_name: 'Office 2024', os_he: 'Windows', progress_pct: 71, throughput_bps: 54e6, eta_seconds: 1080, started_at: '2026-12-10T08:05:00', resent_blocks: 9,
  machines: [mach('CLONE-01', '10.44.0.121', 'ok', [{n: 1, pct: 78, state: 'writing'}, {n: 2, pct: 100, state: 'done'}]), mach('CLONE-02', '10.44.0.122', 'ok', [{n: 1, pct: 74, state: 'writing'}])]};
const R13 = {id: 'room_b', number: 13, image_name: 'Linux Edu', os_he: 'לינוקס', progress_pct: 38, throughput_bps: 52e6, eta_seconds: 1860, started_at: '2026-12-10T08:22:00', resent_blocks: 5,
  machines: [mach('CLONE-04', '10.44.0.124', 'err', [{n: 1, pct: 41, state: 'writing'}, {n: 2, pct: null, state: 'failed'}])]};

function setup(rounds, {operator = true} = {}) {
  const posts = [], sheets = [], toasts = [];
  const esc = (x) => String(x).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  const ctx = vm.createContext({console, Math, Date, clockNow: (t) => new Date(t).toISOString().slice(11, 16), Array, Object, String, Number, isNaN, JSON, Promise, esc,
    UI: {card: ({title, small, acts, body}) => `<card>${esc(title)}|${esc(small)}|${acts}|${body}</card>`,
         kpi: ({label, value, unit, sub}) => `<kpi>${esc(label)}=${esc(value)}${unit ? " " + esc(unit) : ""}${sub || ''}</kpi>`, pill: (c, t) => `<pill ${c}>${esc(t)}</pill>`, note: (c, t) => `<note ${c}>${t}</note>`},
    roomOperator: () => operator, toast: (m) => toasts.push(m), sheet: (a) => sheets.push(a), impactList: (items) => items.map((i) => i[1]).join(' / '),
    post: async (p, b) => { posts.push({p, b}); return {}; }, loadDeploy: async () => {}, ROOM: {machines: [1, 2, 3], rounds}});
  vm.runInContext(src, ctx);
  return {ctx, posts, sheets, toasts};
}

test('#5029 רק שני סבבים ומעלה מפעילים את התצוגה', () => {
  const f = vm.runInContext('r2Rounds', setup([]).ctx);   // const: not a property of the context
  assert.equal(f({rounds: [R12]}), null);
  assert.equal(f({}), null);
  assert.equal(f({rounds: [R12, R13]}).length, 2);
});

test('#5029 מוני העל, חלוקת הרשת וכרטיס לכל סבב', () => {
  const h = setup([R12, R13]).ctx.rounds2Html([R12, R13], 3);
  assert.match(h, /סבבים פעילים=2/);
  assert.match(h, /משכפלים בסבבים=3 \/ 3/);
  assert.match(h, /קצב כולל=106 MB\/s/);
  assert.match(h, /style="flex:54;[^"]*"><\/i><i style="flex:52;/);          // הפס המפוצל לפי הקצבים
  assert.match(h, /סבב 12 · Office 2024/); assert.match(h, /סבב 13 · Linux Edu/);
  assert.match(h, /~18 דק'/); assert.match(h, /~31 דק'/);
  assert.equal((h.match(/data-testid="r2-stop-/g) || []).length, 2);   // "עצור סבב N…" לכל סבב
});

test('#5029 משכפל עם דיסק אדום: "נכשל" ושאר הדיסקים ממשיכים', () => {
  const h = setup([R12, R13]).ctx.rounds2Html([R12, R13], 3);
  assert.match(h, /mach err/); assert.match(h, /דיסק אדום/); assert.match(h, /דיסק 2 אדום — נכשל בכתיבה; השאר ממשיכים/);
  assert.match(h, /<b>נכשל<\/b>/);
});

test('#5029 קצב שלא נמדד הוא "—", לא 0, ואין פס חלוקה', () => {
  const h = setup([R12, R13]).ctx.rounds2Html([R12, {...R13, throughput_bps: null}], 3);
  assert.doesNotMatch(h, /class="split"/);
  assert.match(h, /קצב כולל=—/);
  assert.match(h, /עוד לא נמדד/);
});

test('#5029 צופה (לא מפעיל) לא רואה כפתורי עצירה', () => {
  const h = setup([R12, R13], {operator: false}).ctx.rounds2Html([R12, R13], 3);
  assert.doesNotMatch(h, /r2-stop-/);
});

test('#5029 עצירה: חלון אדום בלי הקלדת מילה, ורק הסבב הזה נשלח', async () => {
  const s = setup([R12, R13]); s.ctx.r2Stop(1);
  const a = s.sheets[0];
  assert.equal(a.danger, true); assert.equal(a.submitLabel, 'עצור סבב 13'); assert.equal(a.fields, undefined);
  assert.match(a.note, /סבב 12 ממשיך כרגיל/);
  await a.onSubmit();
  assert.equal(JSON.stringify(s.posts), JSON.stringify([{p: '/room/close', b: {confirm_name: 'Linux Edu', round_id: 'room_b'}}]));
});

// ---- #5328: שדות של סבב נכנסים ל-HTML ול-style; שם אימג', מספר סבב ואחוזים לא יכולים להיות קוד
const EVIL = '<img src=x onerror=alert(1)>';
const evilRound = (over = {}) => ({...R12, image_name: EVIL, os_he: '', number: 'x' + EVIL, ...over});

test('#5328 שורת המשנה של כותרת החדר מבריחה שם אימג', () => {
  const sub = vm.runInContext('r2Sub', setup([R12, R13]).ctx)([evilRound(), evilRound({number: 2})]);
  assert.ok(!sub.includes('<img'), sub);
  assert.ok(sub.includes('&lt;img'), sub);
  assert.ok(sub.includes('סבב 1') && sub.includes('סבב 2'), sub);
});

test('#5328 os_he מבריח גם הוא, ושורת המשנה הרגילה לא השתנתה', () => {
  const r2Sub = vm.runInContext('r2Sub', setup([R12, R13]).ctx);
  assert.ok(!r2Sub([{...R12, os_he: EVIL}, R13]).includes('<img'));
  assert.equal(r2Sub([R12, R13]), 'סבב 12 · Windows · 2 משכפלים  ·  סבב 13 · לינוקס · 1 משכפלים');
});

test('#5328 אחוז שאינו מספר לא נכנס ל-style ולא ל-aria-valuenow, ומספר נחתך ל-0..100', () => {
  const hostile = (pct) => setup([R12, R13]).ctx.rounds2Html([{...R12, progress_pct: pct,
    machines: [mach('M', '10.0.0.1', 'ok', [{n: 1, pct, state: 'writing'}])]}, R13], 3);
  const h = hostile('50%"><img src=x onerror=alert(1)>');
  assert.ok(!h.includes('<img'), h);
  const nums = [...h.matchAll(/aria-valuenow="([^"]*)"/g)].map((m) => m[1]);
  assert.ok(nums.every((v) => /^\d+(\.\d+)?$/.test(v)), nums.join(','));
  assert.ok([...h.matchAll(/--w:([^%;"]*)%/g)].every((m) => /^\d+(\.\d+)?$/.test(m[1])), h);
  const high = hostile(150), low = hostile(-5);
  assert.ok(high.includes('aria-valuenow="100"') && high.includes('<b>100%</b>'), 'חתוך ל-100');
  assert.ok(low.includes('aria-valuenow="0"') && low.includes('<b>0%</b>'), 'חתוך ל-0');
  for (const none of [null, undefined, NaN, Infinity, 'abc', {}, [], true]) {
    const n = hostile(none);
    assert.ok(n.includes('<b>—</b>התקדמות'), 'ערך שאינו מספר מוצג "—": ' + String(none));
  }
});

test('#5328 כותרת החדר ב-deploy() בונה את שורת המשנה דרך r2Sub, בלי שדות גולמיים', () => {
  const dir = path.resolve(__dirname, '../server/static');
  const files = fs.readdirSync(dir).filter((f) => /^console.*\.js$/.test(f));
  const all = files.map((f) => fs.readFileSync(path.join(dir, f), 'utf8')).join('\n');
  assert.ok(all.includes('sub = r2Sub(R2);'), 'deploy() חייב לבנות את sub דרך r2Sub');
  assert.ok(!/R2\.map\(\(x, i\) => `\$\{r2Label/.test(all), 'הבנייה הגולמית חזרה');
});
