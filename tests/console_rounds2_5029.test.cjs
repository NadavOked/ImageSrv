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
