// #5177: console-bootentries.js ("Boot entries" in the machine card). boot_entries_2231.test.cjs pins the main screens;
// this file pins the rest: the loading cache, the polling schedule and its stop conditions, the first-in-order mark,
// the title timestamp, which reports are visible, the plural forms and the join of names in the confirmation.
'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.resolve(__dirname, '../server/static/console-bootentries.js'), 'utf8');
const MAC = 'aa:bb:cc:00:00:20';
const tick = () => new Promise((r) => setImmediate(r));
const e = (num, label, kind, dead) => ({num, label, active: true, kind, partuuid: null, dead});

function load({admin = true, results = [], machines = [{mac: MAC, display_name: 'משכפל-1'}], gen = 1} = {}) {
  const calls = {sheets: [], posts: [], toasts: [], apis: [], bodies: [], rerenders: 0};
  const timers = [];
  let n = 0;
  const ctx = vm.createContext({
    Date, JSON, Number, String, Math, Array, Set, console, decodeURIComponent, encodeURIComponent,
    setTimeout: (fn, ms) => { timers.push({fn, ms}); return timers.length; },
    isAdmin: () => admin, MACHINES: machines, machineName: (m) => m.display_name,
    drawerGeneration: gen, setDrawerBody: (h) => calls.bodies.push(h), machineDrawerHtml: (m) => 'drawer:' + m.mac,
    esc: (s) => String(s ?? '').replace(/[&<>"'`]/g, (c) => `&#${c.charCodeAt(0)};`), encodeId: encodeURIComponent,
    ago: (iso) => 'ago:' + iso,
    UI: {
      status: (cls, text) => `[${cls}:${text}]`, note: (cls, html) => `{${cls}:${html}}`,
      datagrid: ({rows, empty}) => (rows.length ? rows.map((r) => r.cells.join('|')).join('\n') : empty),
    },
    toast: (...a) => calls.toasts.push(a),
    api: async (p) => {
      calls.apis.push(p);
      const r = results[Math.min(n, results.length - 1)]; n += 1;
      if (r instanceof Error) throw r;
      return r;
    },
    post: async (p, b) => { calls.posts.push([p, b]); return {}; },
    sheet: (spec) => { calls.sheets.push(spec); },
  });
  vm.runInContext(SRC + `
;this.x = {load: loadBootEntries, reload: reloadBootEntries, poll: pollBootEntries, label: bootEntryLabel, state: bootEntryState,
  last: bootEntriesLastHtml, title: bootEntriesTitle, visible: bootEntriesVisible, section: bootEntriesSectionHtml, clean: bootEntriesClean,
  cache: BOOT_ENTRIES, POLL_MS: BOOT_ENTRIES_POLL_MS, POLL_MAX: BOOT_ENTRIES_POLL_MAX};`, ctx);
  return {...ctx.x, calls, ctx, timers};
}
const pend = (over = {}) => ({reported: true, supported: true, state: 'ok', entries: [e('0003', 'debian', 'disk', true)], order: [], pending: {}, ...over});

test('the poll interval is 5 seconds and the poll gives up after 24 rounds (two minutes)', () => {
  const x = load();
  assert.equal(x.POLL_MS, 5000);
  assert.equal(x.POLL_MAX, 24);
});

test('loading: only an admin, only once per machine; the placeholder is "loading" until the answer lands, then the page re-renders', async () => {
  const report = pend({pending: null});
  const guest = load({admin: false, results: [report]});
  guest.load(MAC, () => {});
  assert.deepEqual([guest.calls.apis, Object.keys(guest.cache)], [[], []]);

  const x = load({results: [report]});
  let drawn = 0;
  x.load(MAC, () => { drawn += 1; });
  assert.deepEqual(JSON.parse(JSON.stringify(x.cache[MAC])), {loading: true});
  assert.equal(x.calls.apis.length, 1);
  assert.equal(x.calls.apis[0], '/machines/aa%3Abb%3Acc%3A00%3A00%3A20/boot-entries');
  await tick();
  assert.equal(x.cache[MAC], report);
  assert.equal(drawn, 1, 'the card is redrawn once the answer is in');
  x.load(MAC, () => {});
  assert.equal(x.calls.apis.length, 1, 'a machine already loaded (or loading) is not asked again');
});

test('a failed read is stored as its message and still re-renders', async () => {
  const x = load({results: [new Error('השרת לא עונה')]});
  let drawn = 0;
  await x.reload(MAC, () => { drawn += 1; });
  assert.deepEqual(JSON.parse(JSON.stringify(x.cache[MAC])), {error: 'השרת לא עונה'});
  assert.equal(drawn, 1);
});

test('polling: first look after 5 s, then every 5 s while the request is pending, exactly 24 looks in all', async () => {
  const x = load({results: [pend()]});
  x.poll(MAC, () => {});
  assert.equal(x.timers.length, 1);
  assert.equal(x.timers[0].ms, 5000);
  assert.equal(x.calls.apis.length, 0, 'nothing is asked before the first 5 s');
  let looks = 0;
  while (x.timers.length) {
    x.timers.shift().fn();
    await tick(); await tick();
    looks += 1;
    assert.ok(looks <= 30, 'must stop');
  }
  assert.equal(looks, 24);
  assert.equal(x.calls.apis.length, 24);
});

test('polling stops as soon as the request is no longer pending, even with rounds left', async () => {
  const x = load({results: [pend(), pend(), pend({pending: null})]});
  x.poll(MAC, () => {});
  let looks = 0;
  while (x.timers.length) { x.timers.shift().fn(); await tick(); await tick(); looks += 1; assert.ok(looks < 10); }
  assert.equal(looks, 3);
});

test('polling stops when the read fails (an error is not "still pending")', async () => {
  const x = load({results: [new Error('x')]});
  x.poll(MAC, () => {});
  x.timers.shift().fn(); await tick(); await tick();
  assert.equal(x.timers.length, 0);
});

test('polling with 1 round left looks once and does not schedule another; with 2 left it looks twice', async () => {
  for (const [left, expect] of [[1, 1], [2, 2], [3, 3]]) {
    const x = load({results: [pend()]});
    x.poll(MAC, () => {}, left);
    let looks = 0;
    while (x.timers.length) { x.timers.shift().fn(); await tick(); await tick(); looks += 1; assert.ok(looks < 10); }
    assert.equal(looks, expect, `left=${left}`);
  }
});

test('the label is BootNNNN with the name in brackets only when there is one', () => {
  const x = load();
  assert.equal(x.label({num: '0003', label: 'debian'}), 'Boot0003 (debian)');
  assert.equal(x.label({num: '0001', label: ''}), 'Boot0001');
  assert.equal(x.label({num: '0001'}), 'Boot0001');
});

test('state: dead is red and names the reason; unchecked is neither; live is green', () => {
  const x = load();
  assert.equal(x.state(e('0003', 'a', 'disk', true), []), '[err:מתה] <span class="muted">הדיסק לא נמצא</span>');
  assert.equal(x.state(e('0003', 'a', 'disk', null), []), '<span class="muted">לא נבדקה</span>');
  assert.equal(x.state(e('0003', 'a', 'disk', false), []), '[ok:תקינה]');
});

test('"first in order" needs all three: a network entry, that is the first number of an order that exists', () => {
  const x = load();
  const net = e('0001', 'PXE', 'network', false);
  assert.equal(x.state(net, ['0001', '0004']), '[ok:תקינה] <span class="muted">ראשונה בסדר</span>');
  assert.equal(x.state(e('0001', 'disk', 'disk', false), ['0001']), '[ok:תקינה]', 'a disk entry first in order is not marked');
  assert.equal(x.state(net, ['0004', '0001']), '[ok:תקינה]', 'not first');
  assert.equal(x.state(net, []), '[ok:תקינה]', 'an empty order has no first');
  assert.equal(x.state(net, undefined), '[ok:תקינה]', 'no order at all');
  assert.equal(x.state(net, null), '[ok:תקינה]');
});

test('the last outcome: each state has its own wording and an unknown one is a failure', () => {
  const x = load();
  assert.equal(x.last(null), '');
  assert.equal(x.last({state: 'cleaned', deleted: ['0003', '0005']}), '{ok:נמחקו 2 רשומות: Boot0003, Boot0005. הטבלה נקראה מחדש מהקושחה.}');
  assert.equal(x.last({state: 'partial', deleted: ['0003'], revived: ['0005']}),
    '{warn:נמחקו Boot0003. Boot0005 כבר אינה מתה (הדיסק חזר), ולכן נשארה.}');
  assert.equal(x.last({state: 'none', revived: ['0003', '0005']}), '{ok:לא נמחק דבר: Boot0003, Boot0005 כבר אינה מתה.}');
  assert.equal(x.last({state: 'failed', reason: 'efivars <ro>'}), '{err:המחיקה לא בוצעה: efivars &#60;ro&#62;. לא נמחק דבר.}');
  assert.equal(x.last({state: 'failed'}), '{err:המחיקה לא בוצעה. לא נמחק דבר.}');
});

test('the title says when the table changed, as a timestamp in seconds converted to an ISO time', () => {
  const x = load();
  assert.equal(x.title(null), 'רשומות אתחול');
  assert.equal(x.title({reported: false, changed_at: 1790000000}), 'רשומות אתחול');
  assert.equal(x.title({reported: true}), 'רשומות אתחול', 'no changed_at, no suffix');
  assert.equal(x.title({reported: true, changed_at: 1790000000}),
    `רשומות אתחול <small>הטבלה השתנתה: ago:${new Date(1790000000 * 1000).toISOString()}</small>`);
});

test('visible: only a loaded, reported, supported, not-skipped report', () => {
  const x = load();
  const ok = {reported: true};
  assert.equal(x.visible(ok), true);
  assert.equal(x.visible({reported: true, supported: true}), true);
  assert.equal(x.visible(null), false);
  assert.equal(x.visible({reported: true, loading: true}), false);
  assert.equal(x.visible({reported: true, error: 'x'}), false);
  assert.equal(x.visible({reported: false}), false);
  assert.ok(!x.visible({}));
  assert.equal(x.visible({reported: true, supported: false}), false);
  assert.equal(x.visible({reported: true, state: 'skipped'}), false);
  assert.equal(x.visible({reported: true, state: 'ok'}), true);
});

test('section: error, loading and unchecked each have their own sentence', () => {
  const x = load();
  assert.equal(x.section({mac: MAC}, {error: 'נפל'}), '{warn:רשומות האתחול לא נקראו: נפל}');
  assert.equal(x.section({mac: MAC}, null), '<div class="muted">טוען…</div>');
  assert.equal(x.section({mac: MAC}, {loading: true}), '<div class="muted">טוען…</div>');
  assert.equal(x.section({mac: MAC}, {state: 'unchecked', reason: 'אין efivars'}),
    '<div class="muted">הטבלה לא נקראה במחשב: אין efivars. אין מה להציג, ואין מה למחוק.</div>');
  assert.equal(x.section({mac: MAC}, {state: 'unchecked'}),
    '<div class="muted">הטבלה לא נקראה במחשב: . אין מה להציג, ואין מה למחוק.</div>');
});

test('section: one dead entry is singular, several are counted; the alert is absent when nothing is dead', () => {
  const x = load();
  const one = x.section({mac: MAC}, pend({pending: null, entries: [e('0003', 'a', 'disk', true), e('0001', 'b', 'disk', false)]}));
  assert.match(one, /^\{warn:רשומה אחת מצביעה לדיסק שכבר לא קיים במחשב\. היא גורמת לעיכוב באתחול ולהודעה "אין התקן אתחול"\.\}/);
  const three = x.section({mac: MAC}, pend({pending: null, entries: [e('1', 'a', 'disk', true), e('2', 'b', 'disk', true), e('3', 'c', 'disk', true)]}));
  assert.match(three, /^\{warn:3 רשומות מצביעות לדיסק שכבר לא קיים במחשב\. הן גורמות לעיכוב/);
  const two = x.section({mac: MAC}, pend({pending: null, entries: [e('1', 'a', 'disk', true), e('2', 'b', 'disk', true)]}));
  assert.match(two, /^\{warn:2 רשומות מצביעות/);
  const none = x.section({mac: MAC}, pend({pending: null, entries: [e('1', 'a', 'disk', false)]}));
  assert.doesNotMatch(none, /warn:/);
});

test('section: the table has one row per entry (number, name or a dash, state); empty says so', () => {
  const x = load();
  const html = x.section({mac: MAC}, pend({pending: null, entries: [e('0003', '', 'disk', true), e('0001', 'PXE <x>', 'network', false)], order: ['0001']}));
  assert.match(html, /<span class="mono" dir="ltr">Boot0003<\/span>\|—\|\[err:מתה\]/);
  assert.match(html, /Boot0001<\/span>\|PXE &#60;x&#62;\|\[ok:תקינה\] <span class="muted">ראשונה בסדר<\/span>/);
  assert.equal(x.section({mac: MAC}, {reported: true, entries: []}), 'אין רשומות אתחול בקושחה.');
});

test('section: an unchecked entry adds a caption, with the reason when there is one', () => {
  const x = load();
  const base = {pending: null, entries: [e('0006', 'u', 'disk', null)]};
  assert.match(x.section({mac: MAC}, pend({...base, reason: 'חסר'})), /<div class="cap">חלק מהרשומות לא נבדקו: חסר\. רשומה שלא נבדקה אינה נמחקת\.<\/div>/);
  assert.match(x.section({mac: MAC}, pend(base)), /<div class="cap">חלק מהרשומות לא נבדקו\. רשומה שלא נבדקה אינה נמחקת\.<\/div>/);
  assert.doesNotMatch(x.section({mac: MAC}, pend({pending: null, entries: [e('1', 'a', 'disk', false)]})), /לא נבדקו/);
});

test('section: the delete button is for an admin when something is dead; a pending request or a busy machine disables it and says why', () => {
  const x = load();
  const free = x.section({mac: MAC}, pend({pending: null}));
  assert.match(free, /<button class="btn danger" onclick="bootEntriesClean\('aa%3Abb%3Acc%3A00%3A00%3A20'\)">מחק רשומות מתות…<\/button>/);
  assert.doesNotMatch(free, /disabled/);
  assert.match(free, /<div class="cap">נמחקות רק רשומות/);
  const pending = x.section({mac: MAC}, pend());
  assert.match(pending, /<button class="btn danger" onclick="bootEntriesClean\('[^']*'\)" disabled title="בקשה ממתינה למחשב">/);
  assert.match(pending, /<div class="cap">בקשה ממתינה למחשב\. נמחקות רק/);
  const busy = x.section({mac: MAC}, pend({pending: null, busy: 'המחשב בשיכפול'}));
  assert.match(busy, / disabled title="המחשב בשיכפול">/);
  assert.match(busy, /<div class="cap">המחשב בשיכפול\. נמחקות/);
  const guest = load({admin: false});
  assert.doesNotMatch(guest.section({mac: MAC}, pend({pending: null})), /button/);
  assert.doesNotMatch(x.section({mac: MAC}, pend({pending: null, entries: [e('1', 'a', 'disk', false)]})), /button/);
});

test('section: while a request is pending the info note shows and the last outcome is hidden; otherwise the outcome shows', () => {
  const x = load();
  const last = {state: 'none', revived: ['0003']};
  const waiting = x.section({mac: MAC}, pend({last}));
  assert.match(waiting, /\{info:הבקשה נשלחה למחשב\./);
  assert.doesNotMatch(waiting, /לא נמחק דבר/);
  const done = x.section({mac: MAC}, pend({last, pending: null}));
  assert.match(done, /\{ok:לא נמחק דבר: Boot0003 כבר אינה מתה\.\}/);
  assert.doesNotMatch(done, /info:/);
});

test('clean: nothing to confirm when there is no report, no entries array, or nothing dead', () => {
  const x = load();
  x.clean(encodeURIComponent(MAC));
  x.cache[MAC] = {entries: 'x'};
  x.clean(encodeURIComponent(MAC));
  x.cache[MAC] = {entries: [e('1', 'a', 'disk', false), e('2', 'b', 'disk', null)]};
  x.clean(encodeURIComponent(MAC));
  assert.deepEqual(x.calls.sheets, []);
});

test('clean: one dead entry is singular; two are joined with " ו-"; three with commas; the title and button carry the count', () => {
  const mk = (nums) => {
    const x = load();
    x.cache[MAC] = {entries: nums.map((n) => e(n, 'n' + n, 'disk', true))};
    x.clean(encodeURIComponent(MAC));
    return x.calls.sheets[0];
  };
  const one = mk(['0003']);
  assert.equal(one.title, 'למחוק רשומת אתחול מתה?'); assert.equal(one.submitLabel, 'מחק רשומה');
  assert.equal(one.sub, 'משכפל-1'); assert.equal(one.danger, true);
  assert.match(one.note, /<li>נמחקות: <b dir="ltr">Boot0003 \(n0003\)<\/b>\.<\/li><li>סדר האתחול לא משתנה: PXE נשאר ראשון\.<\/li>/);
  const two = mk(['0003', '0005']);
  assert.equal(two.title, 'למחוק 2 רשומות אתחול מתות?'); assert.equal(two.submitLabel, 'מחק 2 רשומות');
  assert.match(two.note, /<b dir="ltr">Boot0003 \(n0003\)<\/b> ו-<b dir="ltr">Boot0005 \(n0005\)<\/b>\./);
  const three = mk(['0003', '0005', '0007']);
  assert.equal(three.title, 'למחוק 3 רשומות אתחול מתות?');
  assert.match(three.note, /Boot0003 \(n0003\)<\/b>, <b dir="ltr">Boot0005 \(n0005\)<\/b>, <b dir="ltr">Boot0007/);
});

test('clean: the sheet is titled by the raw mac when the machine is unknown', () => {
  const x = load({machines: []});
  x.cache[MAC] = {entries: [e('0003', 'a', 'disk', true)]};
  x.clean(encodeURIComponent(MAC));
  assert.equal(x.calls.sheets[0].sub, MAC);
});

test('clean: confirming posts the dead numbers, toasts, reads again, starts polling, and the redraw follows the open card', async () => {
  const fresh = pend({pending: null});
  const x = load({results: [fresh]});
  x.cache[MAC] = {entries: [e('0003', 'a', 'disk', true), e('0001', 'b', 'disk', false), e('0005', 'c', 'disk', true)]};
  x.clean(encodeURIComponent(MAC));
  await x.calls.sheets[0].onSubmit();
  assert.deepEqual(JSON.parse(JSON.stringify(x.calls.posts)), [['/machines/aa%3Abb%3Acc%3A00%3A00%3A20/boot-entries/clean', {nums: ['0003', '0005']}]]);
  assert.equal(x.calls.toasts.length, 1);
  assert.equal(x.calls.toasts[0][0], 'הבקשה נשלחה למחשב — נרשם ביומן');
  assert.equal(x.calls.apis.length, 1, 'read again right away');
  assert.deepEqual(x.calls.bodies, ['drawer:' + MAC], 'the open card is redrawn with the new report');
  assert.equal(x.timers.length, 1);
  assert.equal(x.timers[0].ms, 5000, 'and polling starts');
});

test('clean: a card that was closed or replaced is not drawn over', async () => {
  const x = load({results: [pend({pending: null})]});
  x.cache[MAC] = {entries: [e('0003', 'a', 'disk', true)]};
  x.clean(encodeURIComponent(MAC));
  vm.runInContext('drawerGeneration = 2', x.ctx);
  await x.calls.sheets[0].onSubmit();
  assert.deepEqual(x.calls.bodies, []);
  const y = load({results: [pend({pending: null})], machines: []});
  y.cache[MAC] = {entries: [e('0003', 'a', 'disk', true)]};
  y.clean(encodeURIComponent(MAC));
  await y.calls.sheets[0].onSubmit();
  assert.deepEqual(y.calls.bodies, [], 'a machine that is gone is not drawn');
});
