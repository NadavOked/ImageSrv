// #2885 (חבילת 01/12 פריט 3): דוק המשימות -- שורה אחת לסבב, שורת סיכום, ושורה לכל מגירה; "4 דק'" לא מתהפך; צ'יפ אזהרה מעוצב.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '../server/static');
const src = consoleJs();
const css = fs.readFileSync(path.join(root, 'console.css'), 'utf8');
function fn(name) {
  const lines = src.split(/\r?\n/);
  const start = lines.findIndex((l) => l.startsWith(`function ${name}(`));
  assert.ok(start >= 0, name);
  const end = lines.findIndex((l, i) => i > start && l === '}');
  return lines.slice(start, end + 1).join('\n');
}
function ctx(tasks, room) {
  const c = vm.createContext({
    esc: (t) => String(t).replace(/'/g, '&#39;'), OVERVIEW: room ? {room} : null, HOME: {}, CAPTURE_TASKS: tasks, isAdmin: () => true,
    activityInitiator: (u) => u || 'לא ידוע', ACTIVITY_UNKNOWN: 'לא ידוע', stateLabel: (s) => s,
    ACTIVITY_PILL: {done: 'ok', failed: 'err', cancelled: '', running: 'info', pending: 'info'},
    activityStart: (t) => 'היום ' + String(t).slice(11, 16), activityDuration: () => "4 דק'", taskWhen: String, toast() {},
    localStorage: {getItem: () => null, setItem() {}}, document: {querySelector: () => null}, $: () => null, overviewError: '', renderActivity() {},
    sessionProgressPct: () => null, sessionImage: () => '', sessionGroup: () => '', sessionStateText: () => '', vmuActivityRow: () => null,
  });
  vm.runInContext(fs.readFileSync(path.join(root, 'progress.js'), 'utf8'), c);
  vm.runInContext('const ACTIVITY_CLEARED_KEY = "k"; const ACTIVITY_RECENT_MS = 600000; let SERVER_CLOCK_OFFSET = null;', c);
  vm.runInContext(src.slice(src.indexOf('const DRAWER_CHIP'), src.indexOf('\n', src.indexOf('const DRAWER_CHIP'))), c);
  for (const n of ['noteServerClock', 'serverNow', 'directTaskRound', 'directDrawersRound', 'activityEndLabel', 'activityClearedAt', 'activityRows', 'activityRowHtml'])
    vm.runInContext(fn(n), c);
  return c;
}
const ago = (min) => new Date(Date.now() - min * 60000).toISOString();
const D = (state, drawer, reason = '', machine = 'משכפל-1') => ({machine, drawer, state, reason});
const T = (round, o = {}) => ({id: 'a', type: 'direct_send', name: 'debian13-ext4-8300-v2585', state: 'done', created_at: ago(20), updated_at: ago(2),
  bytes_written: 0, bytes_total: null, source_progress: null, error: null, folder: '', created_by: 'admin', round, ...o});
const R = (o) => ({id: 'room_1', state: 'closed', target_drives: 3, written_drives: 1, skipped_drives: 0, failed_reason: null, ...o});
const MIXED = [D('written', 1), D('failed', 2, 'אבדו בייטים בבלוק 41,200'), D('silent', 3, 'המשכפל הפסיק לדווח לפני שהאימות הסתיים')];

test('a finished round is one row: target = machine + drawers, summary line, a row per drawer, orange when not all were written', () => {
  const c = ctx([T(R({drawers: MIXED}))]);
  const {recent} = vm.runInContext('activityRows()', c), r = recent[0];
  assert.equal(recent.length, 1);
  assert.equal(r.target, 'משכפל-1, 3 מגירות');
  assert.equal(r.label, 'הסתיים עם בעיות'); assert.equal(r.cls, 'warn');
  assert.equal(r.summary, '1 מתוך 3 נכתבו · 1 נכשלה · 1 לא דווחה');
  assert.deepEqual(r.sub.map((x) => [x.label, x.chip, x.cls, x.detail]), [
    ['מגירה 1', '✓ נכתב ואומת', 'ok', ''], ['מגירה 2', '✗ נכשל', 'err', 'אבדו בייטים בבלוק 41,200'],
    ['מגירה 3', '⚠ הפסיק לדווח', 'warn', 'המשכפל הפסיק לדווח לפני שהאימות הסתיים']]);
  const html = vm.runInContext('activityRowHtml', c)(r);
  assert.equal((html.match(/<tr/g) || []).length, 4);                       // the round + three drawers
  assert.match(html, /<div class="tsum">1 מתוך 3 נכתבו · 1 נכשלה · 1 לא דווחה<\/div>/);
});
test('all drawers written is "הושלם", and a failed round with nothing written keeps "נכשל · reason"', () => {
  const all = vm.runInContext('activityRows()', ctx([T(R({written_drives: 2, drawers: [D('written', 1), D('written', 2)]}))])).recent[0];
  assert.equal(all.label, 'הושלם'); assert.equal(all.summary, '2 מתוך 2 נכתבו');
  const bad = vm.runInContext('activityRows()', ctx([T(R({state: 'failed', written_drives: 0, failed_reason: 'המשכפל הפסיק לדווח באימות',
    drawers: [D('silent', 1)]}))])).recent[0];
  assert.equal(bad.label, 'נכשל · המשכפל הפסיק לדווח באימות'); assert.equal(bad.cls, 'err');
});
test('a drawer nobody can vouch for is never counted as written', () => {
  const r = vm.runInContext('activityRows()', ctx([T(R({drawers: [D('unknown', 1)]}))])).recent[0];
  assert.equal(r.summary, '0 מתוך 1 נכתבו · 1 לא ידועה');
});
test('the round and its direct task are ONE active row, with the start and the opener the server knows', () => {
  const task = T(R({state: 'active'}), {state: 'running', created_by: 'nadav', created_at: ago(5)});
  const room = {id: 'room_1', state: 'active', image_name: 'סבב שיכפול', written_drives: 2, target_drives: 3, started_at: null, opened_by: null, wave_state: 'running'};
  const {rows} = vm.runInContext('activityRows()', ctx([task], room));
  assert.equal(rows.length, 1);
  assert.equal(rows[0].name, 'debian13-ext4-8300-v2585');                    // the task's name, not "סבב שיכפול"
  assert.equal(rows[0].start, task.created_at);                             // not "לא ידוע"
  assert.equal(rows[0].by, 'nadav');
});
test('a task of another round does not disappear', () => {
  const task = T(R({id: 'room_other', state: 'active'}), {state: 'running'});
  const room = {id: 'room_1', state: 'active', written_drives: 0, target_drives: 3, wave_state: 'running'};
  assert.equal(vm.runInContext('activityRows()', ctx([task], room)).rows.length, 2);
});
test('start and duration cannot flip: each is its own rtl run inside the ltr cell; the warn pill has a style', () => {
  const html = vm.runInContext('activityRowHtml', ctx([], null))({name: 'n', target: 't', start: ago(3), end: null, label: 'x', cls: 'warn', by: 'u'});
  assert.match(html, /<td class="num"><bdi dir="rtl">[^<]*<\/bdi><\/td><td class="num"><bdi dir="rtl">4 דק&#39;<\/bdi><\/td>/);
  assert.match(css, /\.task-table \.pill\.warn\{background:var\(--clr-warning-soft\)/);
  assert.match(css, /\.task-table tr\.tsub td\{/);
});
