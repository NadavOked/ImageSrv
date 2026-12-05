// #2231 (מוקאפ 17) -- "רשומות אתחול" בכרטיס המכונה. boot_entries.js האמיתי רץ ב-vm עם התלויות שלו מ-console.js כפונקציות מזעריות.
//
// מה נבדק: מתה = אדום, תקינה = ירוק, ו"לא נבדקה" (dead: null) אינה אף אחת מהשתיים ואינה במחיקה; כפתור "מחיקת רשומות מתות…"
// רק למנהל ורק כשיש מתה, ומנוטרל כשיש בקשה ממתינה או שהמכונה עסוקה; חלון האישור אדום, בלי הקלדת מילה, והבקשה נושאת
// **רק** את המתות; כרטיס של סוכן ישן / תחנת כיתה / מכונת BIOS אינו מציג כותרת ריקה; שם שיש בו תגית אינו נכנס ל-HTML.
//
// בקרה שלילית: ראו את גוף ה-PR.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.resolve(__dirname, '../server/static/console-bootentries.js'), 'utf8');
const MAC = 'aa:bb:cc:00:00:20';

const e = (num, label, kind, dead) => ({num, label, active: true, kind, partuuid: null, dead});
const REPORT = {
  reported: true, supported: true, state: 'ok', reason: null, changed_at: 1790000000, order: ['0001', '0004'],
  entries: [e('0003', 'debian', 'disk', true), e('0005', 'Windows Boot Manager', 'disk', true), e('0001', 'UEFI PXE IPv4', 'network', false),
    e('0004', 'Windows Boot Manager', 'disk', false), e('0006', 'unsure', 'disk', null)],
  dead: ['0003', '0005'], pending: null, last: null, busy: null,
};

function load({admin = true, apiResult = REPORT} = {}) {
  const calls = {sheets: [], posts: [], toasts: [], apis: []};
  const ctx = vm.createContext({
    Date, JSON, Number, String, Math, Array, Set, console, setTimeout: () => 0, decodeURIComponent, encodeURIComponent,
    isAdmin: () => admin, MACHINES: [{mac: MAC, display_name: 'משכפל-1'}], machineName: (m) => m.display_name,
    drawerGeneration: 1, setDrawerBody: () => {}, machineDrawerHtml: () => '',
    esc: (s) => String(s ?? '').replace(/[&<>"'`]/g, (c) => `&#${c.charCodeAt(0)};`), encodeId: encodeURIComponent,
    ago: () => 'לפני דקה',
    UI: {
      status: (cls, text) => `[${cls}:${text}]`, note: (cls, html) => `{${cls}:${html}}`,
      datagrid: ({rows}) => rows.map((r) => r.cells.join('|')).join('\n'),
    },
    toast: (...a) => calls.toasts.push(a),
    api: async (p) => { calls.apis.push(p); if (apiResult instanceof Error) throw apiResult; return apiResult; },
    post: async (p, b) => { calls.posts.push([p, b]); return {}; },
    sheet: (spec) => { calls.sheets.push(spec); },
  });
  vm.runInContext(SRC + '\n;this.api_ = {section: bootEntriesSectionHtml, visible: bootEntriesVisible, clean: bootEntriesClean, title: bootEntriesTitle, cache: BOOT_ENTRIES};', ctx);
  return {...ctx.api_, calls, ctx};
}

test('dead entries are red, live ones green, and an unchecked one is neither', () => {
  const {section} = load();
  const html = section({mac: MAC}, REPORT);
  assert.match(html, /Boot0003.*debian.*\[err:מתה\]/s);
  assert.match(html, /Boot0001.*\[ok:תקינה\].*ראשונה בסדר/s);
  const unsure = html.split('\n').find((l) => l.includes('Boot0006'));
  assert.ok(unsure.includes('לא נבדקה') && !unsure.includes('מתה') && !unsure.includes('תקינה'), unsure);
  assert.match(html, /\{warn:2 רשומות מצביעות לדיסק/);
  assert.match(html, /חלק מהרשומות לא נבדקו/);                       // and says it will not be deleted
});

test('the red button is for an admin, when something is dead, and nothing else', () => {
  const {section} = load();
  assert.match(section({mac: MAC}, REPORT), /class="btn danger" onclick="bootEntriesClean\('aa%3Abb/);
  assert.doesNotMatch(section({mac: MAC}, {...REPORT, entries: REPORT.entries.filter((x) => x.dead !== true), dead: []}), /bootEntriesClean/);
  assert.doesNotMatch(load({admin: false}).section({mac: MAC}, REPORT), /bootEntriesClean/);
});

test('a waiting request or a busy machine disables the button and says why', () => {
  const {section} = load();
  const waiting = section({mac: MAC}, {...REPORT, pending: {id: 'bc_1', nums: ['0003']}});
  assert.match(waiting, /disabled title="בקשה ממתינה למחשב"/);
  assert.match(waiting, /הבקשה נשלחה למחשב/);
  const busy = section({mac: MAC}, {...REPORT, busy: 'למחשב יש משימה פתוחה'});
  assert.match(busy, /disabled title="למחשב יש משימה פתוחה"/);
});

test('the confirmation is red, has no typed word, and the request carries only the dead numbers', async () => {
  const t = load();
  t.cache[MAC] = REPORT;
  t.clean(encodeURIComponent(MAC));
  assert.equal(t.calls.sheets.length, 1);
  const spec = t.calls.sheets[0];
  assert.equal(spec.danger, true);
  assert.equal(spec.title, 'למחוק 2 רשומות אתחול מתות?');
  assert.equal(spec.submitLabel, 'מחק 2 רשומות');
  assert.ok(!spec.fields || spec.fields.length === 0, 'no field to type into');
  assert.match(spec.note, /Boot0003 \(debian\)/);
  assert.match(spec.note, /PXE נשאר ראשון/);
  await spec.onSubmit();
  assert.equal(JSON.stringify(t.calls.posts), JSON.stringify([[`/machines/${encodeURIComponent(MAC)}/boot-entries/clean`, {nums: ['0003', '0005']}]]));
  assert.ok(!JSON.stringify(t.calls.posts).includes('0001') && !JSON.stringify(t.calls.posts).includes('0006'));
});

test('one dead entry says "entry", not "1 entries"', () => {
  const t = load();
  t.cache[MAC] = {...REPORT, entries: REPORT.entries.filter((x) => x.num !== '0005')};
  t.clean(encodeURIComponent(MAC));
  assert.equal(t.calls.sheets[0].title, 'למחוק רשומת אתחול מתה?');
  assert.equal(t.calls.sheets[0].submitLabel, 'מחק רשומה');
});

test('with nothing dead the confirmation does not open', () => {
  const t = load();
  t.cache[MAC] = {...REPORT, entries: REPORT.entries.filter((x) => x.dead !== true)};
  t.clean(encodeURIComponent(MAC));
  assert.equal(t.calls.sheets.length, 0);
});

test('an old agent, a classroom station, a BIOS machine and a failed read show no empty section', () => {
  const {visible} = load();
  assert.equal(visible(REPORT), true);
  assert.equal(visible({...REPORT, reported: false}), false);
  assert.equal(visible({...REPORT, supported: false}), false);
  assert.equal(visible({...REPORT, state: 'skipped'}), false);
  assert.equal(visible({loading: true}), false);
  assert.equal(visible({error: 'x'}), false);
  assert.equal(visible(undefined), false);
});

test('an unchecked table says it was not read and offers no button', () => {
  const html = load().section({mac: MAC}, {...REPORT, state: 'unchecked', reason: 'efibootmgr -v rc=2', entries: [], dead: []});
  assert.match(html, /הטבלה לא נקראה במחשב: efibootmgr -v rc=2/);
  assert.doesNotMatch(html, /bootEntriesClean/);
});

test('the last outcome is told: cleaned, partial, none, failed', () => {
  const {section} = load();
  const show = (last) => section({mac: MAC}, {...REPORT, entries: [], dead: [], last});
  assert.match(show({state: 'cleaned', deleted: ['0003'], revived: []}), /\{ok:נמחקו 1 רשומות: Boot0003/);
  assert.match(show({state: 'partial', deleted: ['0003'], revived: ['0005']}), /Boot0005 כבר אינה מתה/);
  assert.match(show({state: 'none', deleted: [], revived: ['0003']}), /לא נמחק דבר: Boot0003/);
  assert.match(show({state: 'failed', deleted: [], revived: [], reason: 'rc=5'}), /\{err:המחיקה לא בוצעה: rc=5.*לא נמחק דבר/);
});

test('a label with markup does not reach the HTML', () => {
  const html = load().section({mac: MAC}, {...REPORT, entries: [e('0003', '<img src=x onerror=1>', 'disk', true)], dead: ['0003']});
  assert.ok(!html.includes('<img'), html);
});

test('a failed read is said, not turned into "no entries"', async () => {
  const t = load({apiResult: new Error('boom')});
  t.ctx.loadBootEntries(MAC, () => {});
  await new Promise((r) => setImmediate(r));
  assert.equal(t.cache[MAC].error, 'boom');
  assert.match(t.section({mac: MAC}, t.cache[MAC]), /לא נקראו: boom/);
});
