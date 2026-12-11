// #5177: learning.js -- the automatic-learning window and offer. learning_2028.test.cjs covers the main screens; this file pins what
// it leaves open: the row sentence per state (including "enabled, no run" and an unknown run state), plural forms, the order of the
// link speeds, the loss percentage, which cells say "running now", which changes count as applied, who may open the window, and
// that every action reopens it.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const js = fs.readFileSync(path.resolve(__dirname, '../server/static/learning.js'), 'utf8');
const J = (x) => JSON.parse(JSON.stringify(x));

function ctx({admin = true, state = null, fail = null, role = 'cloner', secondary = null} = {}) {
  const calls = {posts: [], sheets: [], toasts: [], reloads: 0, gets: 0, cancel: null};
  const cancel = {style: {display: ''}};
  const c = vm.createContext({
    calls, SERVER_CTX: secondary, Number, Object, Array, Math, JSON, Promise, decodeURIComponent, encodeURIComponent,
    esc: (s) => String(s).replace(/[&<>"]/g, (x) => `&#${x.charCodeAt(0)};`),
    UI: {link: (t, fn) => `<a data-fn="${fn}">${t}</a>`, note: (cls, html) => `<div class="note ${cls}">${html}</div>`},
    fmtDate: (s) => String(s).slice(5, 10), isAdmin: () => admin, machineRole: () => role, encodeId: encodeURIComponent,
    settingSwitchHtml: (r) => `<switch ${r.key}>`, toast: (m) => calls.toasts.push(m),
    sheet: (o) => calls.sheets.push(o), document: {getElementById: (id) => (id === 'sf-cancel' ? cancel : null)},
    api: async () => { calls.gets += 1; if (fail) throw new Error(fail); return state; },
    post: async (url, body) => { calls.posts.push([url, body]); return {}; },
    loadSettingsData: async () => { calls.reloads += 1; }, loadMachines: async () => {}, guarded: (_n, fn) => fn,
    findMachine: (mac) => ({mac}), setDrawerBody() {}, machineDrawerHtml: () => 'drawer',
  });
  vm.runInContext(js, c);
  c.cancel = cancel;
  return c;
}
const levels = (o = {}) => ({disks: {count: 1, min_mbps: 118, max_mbps: 210}, machines: {count: 1, ports: 1, links: {'6': 1}},
  network: {top_mbit: 700, loss: 0.0125, interface: 'ens224'}, ...o});
const run = (o = {}) => ({id: 1, state: 'collecting', required: 3, started_at: 'x', ended_at: null, attempts: 0, learned: 0, waves: [], running: true, levels: levels(), unchanged: [], ...o});
const change = (o = {}) => ({id: 5, key: 'k', label_he: 'ל', previous_he: 'a', value_he: 'b', why_he: 'w', state: 'applied', at: 'x', ...o});
const state = (o = {}) => ({enabled: true, required: 3, run: run(), changes: [], adjusted_keys: [], ...o});
const settle = () => new Promise((r) => setImmediate(r));
const load = async (c) => { await c.loadLearning(); };

test('the row sentence when learning is on: no run yet, a run in an unknown state and a finished run without a date are all explicit', async () => {
  const off = ctx({state: state({enabled: true, run: null})}); await load(off);
  assert.match(off.learningRowSub(), /^כבוי: כל הגדרות המולטיקאסט ידניות/, 'enabled with no run yet is the idle sentence');
  const odd = ctx({state: state({run: run({state: 'weird'})})}); await load(odd);
  assert.match(odd.learningRowSub(), /^כבוי: כל הגדרות המולטיקאסט ידניות/, 'an unknown run state is not "done"');
  const noDate = ctx({state: state({run: run({state: 'done', learned: 3, ended_at: null}), adjusted_keys: []})}); await load(noDate);
  assert.equal(noDate.learningRowSub(), 'השרת למד מ-3 שיכפולים. לא הותאמה אף הגדרה.');
  const one = ctx({state: state({run: run({state: 'done', learned: 3, ended_at: '2026-11-04T10:00:00+00:00'}), adjusted_keys: ['a']})}); await load(one);
  assert.equal(one.learningRowSub(), 'השרת למד מ-3 שיכפולים (נגמר ב-11-04). הגדרה אחת הותאמה, אפשר לחזור לכל אחת.');
  const disabledCollecting = ctx({state: state({enabled: false, run: run({attempts: 1})})}); await load(disabledCollecting);
  assert.match(disabledCollecting.learningRowSub(), /1 מתוך 3/, 'a collecting run is shown even when the switch is already off');
});

test('the steps: finished, not counted, running now (only the next one, and only while running), waiting', () => {
  const c = ctx();
  const cells = (r) => [...c.learningStepsHtml(r).matchAll(/<div class="(st[^"]*)"><b>שיכפול (\d)<\/b>([^<]*)<\/div>/g)].map((m) => [m[1], m[2], m[3]]);
  const waves = [{at: '2026-11-03T09:00:00+00:00', ok: true}];
  assert.deepEqual(cells(run({waves, running: true})), [['st done', '1', 'הסתיים · 11-03'], ['st now', '2', 'רץ עכשיו'], ['st', '3', 'ממתין לסבב הבא']]);
  assert.deepEqual(cells(run({waves, running: false})), [['st done', '1', 'הסתיים · 11-03'], ['st', '2', 'ממתין לסבב הבא'], ['st', '3', 'ממתין לסבב הבא']]);
  assert.deepEqual(cells(run({waves: [], running: true})).map((x) => x[0]), ['st now', 'st', 'st']);
  assert.deepEqual(cells(run({waves: [{at: 'x', ok: false, why_he: null}], running: true, required: 2})),
    [['st bad', '1', 'לא נספר: אין ראיה'], ['st now', '2', 'רץ עכשיו']]);
});

test('levels: singular and plural forms, the speeds from the fastest link, and the loss as a percentage with two decimals', () => {
  const c = ctx();
  const one = c.learningLevelsHtml(levels());
  assert.match(one, /דיסק אחד נמדד\./);
  assert.match(one, /משכפל אחד, חיבור אחד\./);
  assert.match(one, /אבדן חבילות 1\.25%, בכרטיס <bdi dir="ltr">ens224<\/bdi>/);
  assert.match(one, /כתיבה בין 118 ל-<bdi dir="ltr">210 MB\/s<\/bdi>/);
  const many = c.learningLevelsHtml(levels({disks: {count: 7, min_mbps: 1, max_mbps: 2}, machines: {count: 2, ports: 9, links: {'3': 8, '6': 1, '10': 5}}, network: {top_mbit: 5, loss: 0, interface: null}}));
  assert.match(many, /7 דיסקים נמדדו\./);
  assert.match(many, /2 משכפלים, 9 חיבורים\./);
  assert.match(many, /קישור SATA: 5 ב-<bdi dir="ltr">10 Gb\/s<\/bdi>, 1 ב-<bdi dir="ltr">6 Gb\/s<\/bdi>, 8 ב-<bdi dir="ltr">3 Gb\/s<\/bdi>\. נשאר במקום\./, 'sorted by speed, not by count');
  assert.match(many, /אבדן חבילות 0\.00%\./, 'zero loss is a measured zero, without a card');
  assert.doesNotMatch(many, /בכרטיס/);
  assert.match(many, /זרם עד <bdi dir="ltr">5 Mb\/s<\/bdi>/);
  const noLinks = c.learningLevelsHtml(levels({machines: {count: 1, ports: 1, links: {}}}));
  assert.doesNotMatch(noLinks, /קישור SATA/);
  assert.match(noLinks, /<small>נשאר במקום\.<\/small>/);
});

test('the title counts the clone in progress and never passes the required number', () => {
  const c = ctx();
  assert.equal(c.learningView(state({run: run({attempts: 0, required: 3})})).title, 'למידה אוטומטית: שיכפול 1 מתוך 3');
  assert.equal(c.learningView(state({run: run({attempts: 2, required: 3})})).title, 'למידה אוטומטית: שיכפול 3 מתוך 3');
  assert.equal(c.learningView(state({run: run({attempts: 3, required: 3})})).title, 'למידה אוטומטית: שיכפול 3 מתוך 3');
});

test('the summary counts only changes that are still applied, in singular and plural, and offers revert-all only for them', () => {
  const c = ctx();
  const done = (changes) => c.learningView(state({run: run({state: 'done', learned: 3}), changes}));
  const one = done([change(), change({id: 6, state: 'reverted'}), change({id: 7, state: 'overridden'})]);
  assert.match(one.sub, /^השרת התאים הגדרה אחת\. ערך קודם בקו/);
  assert.equal(one.extra.label, 'החזר הכול');
  const two = done([change(), change({id: 6})]);
  assert.match(two.sub, /^השרת התאים 2 הגדרות\./);
  const none = done([change({state: 'reverted'})]);
  assert.equal(none.sub, 'אף הגדרה לא הותאמה: לא נמצאה ראיה לשינוי.');
  assert.equal(none.extra, null);
  assert.match(none.note, /הוחזר/);
  const states = done([change({state: 'overridden', id: 1}), change({state: 'replaced', id: 2}), change({state: 'x', id: 3})]);
  assert.match(states.note, /שונה ידנית/); assert.match(states.note, /הוחלף בלמידה מאוחרת/); assert.match(states.note, /<span class="muted">x<\/span>/);
  assert.equal(c.learningView(state({run: null, changes: []})).title, 'למידה אוטומטית');
});

test('a run that was not learned offers revert-all when something is still applied, and shows the changes table only when there are changes', () => {
  const c = ctx();
  const v = (changes) => c.learningView(state({run: run({state: 'not_learned', learned: 1, running: false, required: 2}), changes}));
  assert.equal(v([]).extra, null);
  assert.doesNotMatch(v([]).note, /learn-delta/);
  assert.equal(v([change()]).extra.label, 'החזר הכול');
  assert.match(v([change()]).note, /learn-delta/);
  assert.equal(v([change({state: 'reverted'})]).extra, null);
});

test('opening the window: only an admin; an unread state is a toast; otherwise a wide sheet and the second button hidden', async () => {
  const guest = ctx({admin: false, state: state()});
  await guest.openLearning();
  assert.equal(guest.calls.gets, 0, 'no request');
  assert.equal(guest.calls.sheets.length, 0);
  const bad = ctx({fail: 'קרס'});
  await bad.openLearning();
  assert.deepEqual(J(bad.calls.toasts), ['מצב הלמידה לא נקרא: קרס']);
  assert.equal(bad.calls.sheets.length, 0);
  const ok = ctx({state: state()});
  await ok.openLearning();
  assert.equal(ok.calls.sheets.length, 1);
  assert.equal(ok.calls.sheets[0].size, 'wide');
  assert.equal(ok.calls.sheets[0].submitLabel, 'סגור, הלמידה ממשיכה');
  assert.equal(await ok.calls.sheets[0].onSubmit(), undefined);
  assert.equal(ok.cancel.style.display, 'none');
});

test('after every action the settings are re-read and the window reopens with the fresh state', async () => {
  const c = ctx({state: state({run: run({state: 'done', learned: 3}), changes: [change()]})});
  await c.learningRevert(5); await settle();
  assert.equal(c.calls.reloads, 1);
  assert.equal(c.calls.gets, 1, 'the window re-reads the learning state');
  assert.equal(c.calls.sheets.length, 1, 'and is shown again');
  assert.deepEqual(J(c.calls.toasts), ['ההגדרה הוחזרה — נרשם ביומן']);
  await c.learningRevertAll(); await settle();
  assert.deepEqual(c.calls.posts.map((p) => p[0]), ['/learning/changes/5/revert', '/learning/revert-all']);
  assert.equal(c.calls.toasts[1], 'ההגדרות הוחזרו — נרשם ביומן');
  assert.equal(c.calls.sheets.length, 2);
  await c.learningOff(); await settle();
  assert.equal(c.calls.toasts[2], 'הלמידה כובתה — ההגדרות נשארו כפי שהן');
  assert.equal(c.calls.reloads, 3);
  assert.equal(c.calls.sheets.length, 2, 'turning it off does not reopen the window');
});

const M = (st, o = {}) => ({mac: 'aa:bb', learning: {state: st, waves: 2, ports: 6, required: 3}, ...o});

test('the settings row: the link to the summary needs a run or changes; the chip is only for a key the learning adjusted', async () => {
  const none = ctx({state: state({run: null, changes: []})}); await load(none);
  assert.equal(none.learningRowHtml({key: 'k'}), '<switch k>', 'nothing to open: only the switch');
  const withRun = ctx({state: state({run: run(), changes: []})}); await load(withRun);
  assert.match(withRun.learningRowHtml({key: 'k'}), /^<a data-fn="openLearning\(\)">פתח סיכום<\/a> <switch k>$/);
  const withChanges = ctx({state: state({run: null, changes: [change()]})}); await load(withChanges);
  assert.match(withChanges.learningRowHtml({key: 'k'}), /openLearning/);
  assert.equal(ctx().learningRowHtml({key: 'k'}), '<switch k>', 'nothing loaded: only the switch');
  const adj = ctx({state: state({adjusted_keys: ['a']})}); await load(adj);
  assert.match(adj.learningChip('a'), /הותאם אוטומטית/);
  assert.equal(adj.learningChip('b'), '');
  assert.equal(ctx().learningChip('a'), '', 'nothing loaded: no chip');
});

test('the table of changes: each change, then each unchanged setting with its value and reason and an empty action cell', () => {
  const c = ctx();
  const html = c.learningDeltaHtml([change({label_he: 'א', state: 'applied', id: 7})], [{label_he: 'ב', value_he: '9', why_he: 'כי'}]);
  const rows = [...html.matchAll(/<tr><td>(.*?)<\/tr>/g)].map((m) => m[1]);
  assert.equal(rows.length, 2);
  assert.match(rows[0], /^א<\/td>.*learningRevert\(7\)/);
  assert.equal(rows[1], 'ב</td><td colspan="2">לא שונה (<bdi>9</bdi>)</td><td>כי</td><td></td>');
});

test('the offer is for an admin on the primary server, for a build or cloner machine whose state is offer; every other state has its own line or nothing', () => {
  const offer = ctx().learningOfferHtml(M('offer'));
  assert.match(offer, /המחשב הזה עוד לא נלמד/);
  assert.match(offer, /ב-3 השיכפולים הבאים/);
  assert.match(offer, /learningMachine\('aa%3Abb','start'\)/);
  assert.match(offer, /learningMachine\('aa%3Abb','dismiss'\)/);
  assert.equal(ctx({admin: false}).learningOfferHtml(M('offer')), '');
  assert.equal(ctx({role: 'student'}).learningOfferHtml(M('offer')), '');
  assert.equal(ctx({role: 'build'}).learningOfferHtml(M('offer')) === '', false, 'a build machine is offered too');
  assert.equal(ctx({secondary: 'n1'}).learningOfferHtml(M('offer')), '');
  assert.equal(ctx().learningOfferHtml({mac: 'x', learning: null}), '');
  assert.equal(ctx().learningOfferHtml(M('dismissed')), '');
  assert.equal(ctx().learningOfferHtml(M('weird')), '');
  assert.equal(ctx().learningOfferHtml(M('learned')), '<div class="note ok">נלמד: 2 שיכפולים, 6 חיבורים נמדדו. אין מה להפעיל.</div>');
  assert.equal(ctx().learningOfferHtml(M('started')), '<div class="note info">למידה פעילה: 2 מתוך 3 שיכפולים נמדדו. לא נכתב דבר לדיסקים רק בשביל מדידה.</div>');
  assert.equal(ctx({admin: false}).learningOfferHtml(M('learned')), '', 'the other states are for the admin too');
  assert.equal(ctx({secondary: 'n1'}).learningOfferHtml(M('started')), '');
});

test('the machine-row pill "not learned" needs all of: state offer, the primary server, an admin and a build or cloner machine', () => {
  const pill = (c, m) => c.learningRowPill(m);
  assert.match(pill(ctx(), M('offer')), /לא נלמד/);
  assert.match(pill(ctx({role: 'build'}), M('offer')), /לא נלמד/);
  for (const [c, m] of [[ctx(), M('learned')], [ctx(), M('started')], [ctx(), M('dismissed')], [ctx(), {mac: 'x', learning: null}], [ctx(), {mac: 'x'}],
    [ctx({secondary: 'n1'}), M('offer')], [ctx({admin: false}), M('offer')], [ctx({role: 'student'}), M('offer')]])
    assert.equal(pill(c, m), '');
});

test('a machine action does nothing for a non-admin', async () => {
  const c = ctx({admin: false});
  await c.learningMachine('aa%3Abb', 'start');
  assert.deepEqual(J(c.calls.posts), []);
  assert.deepEqual(c.calls.toasts, []);
});
