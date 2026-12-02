// #3674 (A38, מוקאפ מאושר 20/11 `m3674` מסך 3) -- שאלה בלי שעון: "ממתין לאדם · בלי שעון" במקום הספירה. brain_asks.js האמיתי רץ ב-vm.
//
// מה נבדק: אין ספירה, אין פס ואין "עומד להיגמר" לשאלה בלי שעון; חלון התשובה אומר "בלי תשובה לא יבוצע דבר לבד"; היא ממוינת אחרי
// השאלות שיש להן שעון ואינה מזיזה את "הקרובה להיגמר"; שאלה עם שעון נשארת כמו שהייתה.
//
// בקרה שלילית: ראו את גוף ה-PR.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.resolve(__dirname, '../server/static/brain_asks.js'), 'utf8');
const KEEP = {id: 'keep', label_he: 'להשאיר דלוק על מסך הכשל', destructive: false, verb_he: '', consequence_he: '', outcome_he: 'המחשב נשאר דלוק'};
const REBOOT = {id: 'reboot', label_he: 'לאתחל את המחשב', destructive: false, verb_he: '', consequence_he: '', outcome_he: ''};
const WAITING = {id: 9, title_he: 'השיכפול נכשל והמחשב ממתין לאדם', detail_he: '', state: 'open', options: [KEEP, REBOOT], safe_default: 'keep',
  safe_default_he: KEEP.label_he, expires_in_s: null, ttl_s: null, no_clock: true, columns: 1, rows: null, entity: {kind: 'machine', key: 'aa:bb'}};
const TIMED = {...WAITING, id: 4, title_he: 'מחיצה 3 לא נקראת', expires_in_s: 47, ttl_s: 60, no_clock: false};

function load() {
  const calls = {sheets: []};
  const ctx = vm.createContext({
    Date, JSON, Number, String, Math, Array, Set, console,
    isAdmin: () => true, SERVER_CTX: null, MACHINES: [], closeModal() {}, machineName: (m) => m.display_name,
    fmtEta: (s) => String(s), esc: (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])),
    UI: {pill: () => ''}, impactList: () => '', toast() {}, updateAlertBadge() {},
    api: async () => ({}), post: async () => ({}), sheet: (spec) => { calls.sheets.push(spec); },
    document: {getElementById: () => null, querySelector: () => null, querySelectorAll: () => []},
  });
  vm.runInContext(SRC, ctx);
  return {ctx, calls};
}
const run = (h, code) => vm.runInContext(code, h.ctx);

test('a question with no clock says it waits for a person, with no countdown and no bar', () => {
  const h = load();
  h.ctx.__a = WAITING;
  const html = run(h, 'brainCd(__a)');
  assert.match(html, /ממתין לאדם · בלי שעון/);
  assert.doesNotMatch(html, /progressbar|data-cd|\d\d:\d\d/);
});

test('the answer window of a question with no clock never says "about to end"', () => {
  const h = load();
  run(h, `BRAIN_ASKS = {open: [${JSON.stringify(WAITING)}], recent: []}; BRAIN_ASKS_OK_AT = Date.now()`);
  run(h, 'brainAskSheet(9)');
  const note = h.calls.sheets[0].note;
  assert.match(note, /ממתין לאדם/);
  assert.match(note, /בלי תשובה לא יבוצע דבר לבד/);
  assert.match(note, /«להשאיר דלוק על מסך הכשל»/);
  assert.doesNotMatch(note, /עוד רגע|בעוד|progressbar|data-cd/);
});

test('a question that has a clock still has its countdown', () => {
  const h = load();
  h.ctx.__a = TIMED;
  run(h, 'BRAIN_ASKS_OK_AT = Date.now()');
  const html = run(h, 'brainCd(__a)');
  assert.match(html, /progressbar/);
  assert.match(html, /00:4[67]/);
});

test('with no clock the question is last, and it does not move "the nearest to end"', () => {
  const h = load();
  run(h, `BRAIN_ASKS = {open: [${JSON.stringify(WAITING)}, ${JSON.stringify(TIMED)}], recent: []}; BRAIN_ASKS_OK_AT = Date.now()`);
  h.ctx.__w = WAITING; h.ctx.__t = TIMED;
  assert.ok(run(h, 'brainLeft(__w) > brainLeft(__t)'));
  const near = {textContent: ''};
  h.ctx.document.getElementById = (id) => (id === 'askNearest' ? near : null);
  h.ctx.document.querySelectorAll = () => [];
  run(h, 'brainPaintCd()');
  assert.match(near.textContent, /^00:4[67]$/);
});
