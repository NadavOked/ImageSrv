// #2217 (חבילת 01/12, פריט 5): "כתיבה לא הושלמה" -- כיעד: הסבר תחת הצ'יפ ובחירה חופשית; כמקור: אותו צהוב, נעול.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const src = consoleJs();
const css = fs.readFileSync(path.resolve(__dirname, '../server/static/console.css'), 'utf8');
function cut(from, to) {
  const i = src.indexOf(from), j = src.indexOf(to, i);
  assert.ok(i >= 0 && j > i, `${from} is not in the console source`);
  return src.slice(i, j + to.length);
}
const ctx = vm.createContext({slotRule: (s) => (s.disk && s.disk.rule) || {color: 'grey'}});
vm.runInContext(cut('const WRITE_INCOMPLETE_TARGET_HE', 'return r.color === "yellow" && r.source_reason === "write_incomplete"; }'), ctx);
vm.runInContext(cut('function roomSourceLock(d)', 'why: inc ? WRITE_INCOMPLETE_SOURCE_HE : r.source_reason_he || "לא מותר כמקור" };\n}'), ctx);
const run = (code) => vm.runInContext(code, ctx);
const yel = (reason, short, he) => ({color: 'yellow', source: false, target: true, source_reason: reason, source_reason_short_he: short, source_reason_he: he});

test('a write-incomplete disk is locked as a source, with the approved words', () => {
  ctx.d = {rule: yel('write_incomplete', 'כתיבה לא הושלמה', 'x')};
  assert.deepEqual(JSON.parse(run('JSON.stringify(roomSourceLock(d))')), {chip: 'כתיבה לא הושלמה', why: 'לא שמיש כמקור: הכתיבה אליו לא הסתיימה'});
});
test('another yellow reason keeps the server sentence; an allowed or unread rule is not locked', () => {
  ctx.d = {rule: yel('failed_last', 'נכשל בשיכפול הקודם', 'נכשל בשיכפול הקודם — לא מעתיקים ממנו')};
  assert.equal(run('roomSourceLock(d).why'), 'נכשל בשיכפול הקודם — לא מעתיקים ממנו');
  ctx.d = {rule: {color: 'green', source: true, target: true}};
  assert.equal(run('roomSourceLock(d)'), null);
  ctx.d = {};
  assert.equal(run('roomSourceLock(d)'), null);
  assert.equal(run('roomSourceLock(null)'), null);
});
test('as a target the explanation is under the chip, and the disk stays selectable', () => {
  ctx.s = {disk: {rule: yel('write_incomplete', 'כתיבה לא הושלמה', 'x')}};
  assert.equal(run('roomIncomplete(s)'), true);
  assert.equal(run('WRITE_INCOMPLETE_TARGET_HE'), 'הכתיבה הקודמת נקטעה, הדיסק ייכתב מחדש');
  ctx.s = {disk: {rule: yel('failed_last', 'x', 'x')}};
  assert.equal(run('roomIncomplete(s)'), false);
  assert.match(src, /<div class="rn-why">\$\{esc\(WRITE_INCOMPLETE_TARGET_HE\)\}<\/div>/);
  assert.match(src, /bay\.filter\(\(l\) => !\(inc && l\[0\] === "yel"\)\)/);   // the generic yellow line is not repeated
});
test('a locked source blocks "פתח סבב" with its reason, and its option is not selectable', () => {
  assert.match(src, /if \(lk\) return \{ n: nsel, bad: true, text: `דיסק המקור נעול: \$\{lk\.why\}` \}/);
  assert.match(src, /roomSourceLock\(d\) && \(f\.disk \|\| builder\.disks\[0\]\.dev\) !== d\.dev \? " disabled" : ""/);
});
test('the SMART column is wide enough for the chip, and the explanation wraps inside it', () => {
  assert.match(src, /<col style="width:150px"><col style="width:160px"><col style="width:190px"><col style="width:60px"><col>/);
  assert.match(css, /\.rn2 \.rn-tbl \.rn-why\{white-space:normal/);
});
