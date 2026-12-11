// #5177: memory_ui.js -- the brain's long-term memory inside the entity pages (disk card, machine drawer, round history).
// memory_ui_3185.test.cjs pins the mockup's states; this file pins the values and branches under them: the loading cache, every
// plural form and date, the chart geometry, which counter and rows the SMART block shows, the thresholds (70% of the model,
// 'rose' versus equal), each 'not measured' sentence, and the open/close logic of the round rows.
'use strict';
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

class El {
  constructor(tag, cls = '') {
    this.tag = tag; this.cls = new Set(cls.split(' ').filter(Boolean)); this.style = ''; this.text = ''; this.children = [];
    this.parent = null; this.hidden = false; this.dataset = {}; this.attrs = {};
    const self = this; this.classList = {contains: (c) => self.cls.has(c), add: (...c) => c.forEach((x) => self.cls.add(x)), remove: (c) => self.cls.delete(c)};
  }
  get firstElementChild() { return this.children[0] || null; }
  set className(v) { this.cls = new Set(String(v).split(' ').filter(Boolean)); }
  getAttribute(k) { return k === 'style' ? this.style : this.attrs[k] ?? null; }
  setAttribute(k, v) { this.attrs[k] = v; } addEventListener() {} removeEventListener() {}
  appendChild(c) { if (c.parent) c.remove(); c.parent = this; this.children.push(c); return c; }
  remove() { if (this.parent) { this.parent.children = this.parent.children.filter((x) => x !== this); this.parent = null; } }
  get textContent() { return this.text + this.children.map((c) => c.textContent).join(''); }
  set textContent(v) { this.text = String(v); }
  set innerHTML(v) { this.children = []; this.text = ''; }
  descendants() { return this.children.flatMap((c) => [c, ...c.descendants()]); }
  querySelectorAll(sel) { return this.descendants().filter((e) => (sel.includes('button') && e.tag === 'button')); }
  querySelector() { return this.children[0] || null; }
}
const el = (tag, cls, kids = [], text = '') => { const e = new El(tag, cls); e.text = text; kids.forEach((k) => e.appendChild(k)); return e; };

function load() {
  const nodes = {drawerSub: new El('div'), drawerTabs: new El('div'), drawerFoot: new El('div')};
  const ctx = vm.createContext({console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, String, Array, encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelector: () => new El('div'), querySelectorAll: () => [], getElementById: (id) => nodes[id] || new El('div'), createElement: (t) => new El(t),
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false})}, localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})})});
  vm.runInContext(fs.readFileSync(path.join(root, 'progress.js'), 'utf8'), ctx);
  for (const f of consoleFiles()) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  for (const f of ['disks.js', 'memory_ui.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  return {nodes, ctx, run: (s) => vm.runInContext(s, ctx)};
}
const strip = (html) => html.replace(/<[^>]+>/g, ' ').replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, '&').replace(/\s+/g, ' ');

const TREND = (o) => ({state: 'rose', counter: 'reallocated', from: 0, to: 24, rounds: 4, ...o});
const DISK = (o) => ({serial: 'S21PNXAG812001', model: 'Samsung MZ7LN256', size_bytes: 256e9, set_id: null, label: null, suffix: null, state: 'orange', reason: 'critical_rose',
  last_good_write: '2026-11-12T10:47:00+00:00', last_fail: null, in_machine: true, mac: '64:31:50:42:b1:9c', machine: 'משכפל 01', port: 2, last_seen: null, f1: null,
  first_seen: '2026-07-14T10:00:00+00:00', trend: TREND(), ...o});
const ROUND = (o) => ({session_id: 's', at: '2026-11-05T11:12:00+00:00', mac: '64:31:50:42:b1:9c', machine: 'משכפל 01', port: 2, temp: 41, reallocated: 9, pending: 1, media_errors: null,
  mbps: 352, link_gbps: 6, crc_delta: 0, written: true, pct_of_model: 82, ...o});
const CARD = (o) => ({serial: 'S21PNXAG812001', model: 'Samsung MZ7LN256', first_seen: '2026-07-14T10:00:00+00:00', rounds: {total: 13, detailed: 4, summarized: 9}, trend: TREND(),
  smart: {rounds: [ROUND({at: '2026-11-12T11:12:00+00:00', reallocated: 24, pending: 3, mbps: 301, pct_of_model: 67}), ROUND({reallocated: 9}), ROUND({at: '2026-10-25T11:12:00+00:00', reallocated: 2, pending: 0}),
    ROUND({at: '2026-10-04T11:12:00+00:00', reallocated: 0, pending: 0})], older: {rounds: 9, reallocated: 0, pending: 0, media_errors: null, temp: 41}},
  write: {failures: 0, failures_last_at: null, last_mbps: 301, model_avg_mbps: 452, model_n: 38, older: {rounds: 9, avg: 388, min: 371}, mbps: {n: 13, avg: 377}},
  link: {rounds: 13, last_gbps: 6, max_gbps: 6, crc_total: 0, cable_fails: 0}, failures: [], decisions: [], ...o});
const DECISION = (o) => ({at: '2026-11-12T10:00:00+00:00', reason: 'סקטורים מוחלפים עלו מ-9 ל-24: הומלץ להחליף', outcome: null, outcome_state: 'open', ...o});
const MEMORY = (o) => ({mac: '64:31:50:42:b1:9c', since: '2026-08-03T10:00:00+00:00',
  nic: {samples: 13, since: '2026-08-03T10:00:00+00:00', speed: {last: 1000, min: 100, max: 1000, low_at: '2026-11-05T10:05:00+00:00', n: 13}, crc: {first: 0, last: 2, max: 2}, dropped: {last: 0, max: 0}},
  drops: {waves: 13, rcvbuf: {read: 13, sum: 0}, inerrors: {read: 13, sum: 3}, abandoned: {read: 0, sum: null}},
  wol: {sent: 3, answered: 3, avg_s: 38, resent: 0, early: 0, alerted: 0, since: '2026-08-03T10:00:00+00:00'},
  boot: {transitions: 13, steps: 4, since: '2026-08-03T10:00:00+00:00', slowest: {step: 'agent-net', avg_s: 41, max_s: 74, n: 4}},
  hardware: {versions: 2, last_at: '2026-10-10T10:00:00+00:00'},
  slots: [{port: 1, rounds: 13, since: '2026-08-03T10:00:00+00:00', crc: 0, cable_fails: 0, link: {last: 6, min: 6}, link_max: 6, failures: 0, disk: null},
    {port: 2, rounds: 13, since: '2026-08-03T10:00:00+00:00', crc: 0, cable_fails: 0, link: {last: 6, min: 6}, link_max: 6, failures: 0,
      disk: {serial: 'S21PNXAG812001', first_seen: '2026-07-14T10:00:00+00:00', trend: TREND()}},
    {port: 3, rounds: 0, since: null, crc: null, cable_fails: null, link: null, link_max: null, failures: 0, disk: null}],
  decisions: [DECISION({reason: 'הדלקה איטית מהרגיל: 74 ש\' מול ממוצע 41', outcome: 'השרת הופעל מחדש לפני שההחלטה נסגרה: התוצאה לא ידועה', outcome_state: 'unknown'})], ...o});

const J = (x) => JSON.parse(JSON.stringify(x));
const settle = () => new Promise((r) => setImmediate(r));

test('loading a path: "loading" first, then the answer or the error message, then the redraw; the getters never return a loading or failed entry', async () => {
  const t = load();
  let redraws = 0;
  t.ctx.api = async (p) => { if (p === '/bad') throw new Error('נפל'); return {ok: p}; };
  t.run('globalThis.__go = (p, f) => memLoad(p, f)');
  t.ctx.__go('/good', () => { redraws += 1; });
  assert.deepEqual(J(t.run('MEM["/good"]')), {loading: true}, 'marked loading synchronously');
  assert.equal(t.run('memGet("/good")'), null);
  await settle();
  assert.deepEqual(J(t.run('MEM["/good"]')), {ok: '/good'});
  assert.deepEqual(J(t.run('memGet("/good")')), {ok: '/good'});
  assert.equal(t.run('memError("/good")'), '');
  assert.equal(redraws, 1);
  t.ctx.__go('/bad', () => { redraws += 1; });
  await settle();
  assert.equal(t.run('memGet("/bad")'), null);
  assert.equal(t.run('memError("/bad")'), 'נפל');
  assert.equal(redraws, 2);
  assert.equal(t.run('memError("/never")'), '');
});

test('counts, days and numbers: one round is singular; this year drops the year; a missing date stays a dash; units go outside the bidi box only in Hebrew', () => {
  const {run} = load();
  assert.deepEqual([0, 1, 2, 13].map((n) => run(`memRounds(${n})`)), ['0 סבבים', 'סבב אחד', '2 סבבים', '13 סבבים']);
  const y = new Date().getFullYear();
  assert.equal(run(`memDay("${y}-11-05T11:12:00+00:00")`), '05/11');
  assert.equal(run('memDay("2019-11-05T11:12:00+00:00")'), '05/11/2019');
  assert.equal(run('memDay(null)'), '—');
  assert.equal(run('memGbps(6)'), '6.0');
  assert.equal(run('memGbps("1.26")'), '1.3');
  assert.match(run('memNum(null)'), /<span class="muted">לא נמדד<\/span>/);
  assert.equal(run('memNum(41)'), '<bdi dir="ltr">41</bdi>');
  assert.equal(run('memNum(0, "")'), '<bdi dir="ltr">0</bdi>');
  assert.equal(run('memNum(41, "Mb/s")'), '<bdi dir="ltr">41 Mb/s</bdi>');
  assert.equal(run('memNum(41, "ש\'")'), `<bdi dir="ltr">41</bdi> ש&#39;`);
});

test('the decision pill and the timeline: open is info, unknown says the server restarted, a closed one shows its outcome; newest first, bad dates last', () => {
  const {run} = load();
  assert.match(run('memOutcomePill({outcome_state:"open"})'), /pill info">עוד פתוחה/);
  assert.match(run('memOutcomePill({outcome_state:"unknown"})'), /תוצאה לא ידועה: השרת הופעל מחדש/);
  assert.match(run('memOutcomePill({outcome_state:"closed",outcome:"בוצע כך"})'), /^<span class="pill ">בוצע כך<\/span>$/);
  assert.match(run('memOutcomePill({outcome_state:"closed",outcome:null})'), /תוצאה לא ידועה<\/span>$/);
  const ev = J(run(`memDecisionEvents(${JSON.stringify([
    {at: '2026-11-01T10:00:00+00:00', reason: 'ישן', outcome_state: 'closed', outcome: 'x'},
    {at: '2026-11-12T10:00:00+00:00', reason: 'חדש', line_he: 'שורה', outcome_state: 'open'},
    {at: 'garbage', reason: 'שבור', outcome_state: 'closed', outcome: 'y'}])})`));
  assert.deepEqual(ev.map((e) => [e.cls, e.who]), [['', 'המוח'], ['info', 'המוח'], ['', 'המוח']]);
  assert.match(ev[1].text, /^שורה /, 'the line from the server wins over the reason');
  assert.match(ev[0].text, /^ישן /);
  assert.equal(run('memDecisionEvents(null)').length, 0);
  const sorted = J(run(`[{at:"2026-01-01"},{at:"garbage"},{at:"2026-06-01"},{at:null}].sort(memByTimeDesc).map((e) => e.at)`));
  assert.deepEqual(sorted, ['2026-06-01', '2026-01-01', 'garbage', null]);
  assert.equal(run('memByTimeDesc({at:"2026-01-02"},{at:"2026-01-01"})') < 0, true, 'negative when the first is newer');
  assert.equal(run('memByTimeDesc({at:"2026-01-01"},{at:"2026-01-02"})') > 0, true, 'positive when the second is newer');
  assert.equal(run('memByTimeDesc({at:"junk"},{at:"2026-01-02"})') > 0, true, 'a bad date counts as zero');
  assert.equal(run('memByTimeDesc({at:"2026-01-02"},{at:"junk"})') < 0, true);
});

function diskCtx() {
  const t = load();
  const calls = {drawers: [], bodies: [], closed: 0, assign: 0, machine: [], loads: []};
  t.ctx.isAdmin = () => true;
  t.run('DK.disks=' + JSON.stringify([DISK(), DISK({serial: 'OTHER', in_machine: false, mac: null, machine: null})]));
  t.ctx.__calls = calls;
  t.run('openDrawer=(k,h)=>{__calls.drawers.push([k,h]);}; setDrawerBody=(h)=>{__calls.bodies.push(h);}; closeDrawer=()=>{__calls.closed+=1;};'
    + 'diskAssignPickedSheet=()=>{__calls.assign+=1;}; openMachineDetail=(m)=>{__calls.machine.push(m);}; drawerGeneration=7;');
  return {...t, calls};
}

test('opening a card: an unknown disk does nothing; a known one opens the drawer with the overview and loads the card', async () => {
  const t = diskCtx();
  t.ctx.api = async (p) => { t.calls.loads.push(p); return CARD(); };
  t.run('dkOpenCard("nope")');
  assert.equal(t.calls.drawers.length, 0);
  assert.equal(t.run('MEM["/disks/nope/card"]'), undefined);
  t.run('dkOpenCard("S21PNXAG812001")');
  assert.equal(t.calls.drawers[0][0], 'S21PNXAG812001');
  assert.match(t.calls.drawers[0][1], /טוען…/);
  assert.deepEqual(t.calls.loads, ['/disks/S21PNXAG812001/card']);
  await settle();
  assert.equal(t.calls.bodies.length, 1);
  assert.match(t.calls.bodies[0], /מה השרת יודע על הדיסק/);
  t.run('dkOpenCard("S21PNXAG812001"); drawerGeneration=8;');
  await settle();
  assert.equal(t.calls.bodies.length, 1, 'a drawer that was closed or replaced in the meantime is left alone');
  assert.equal(t.run('dkCardPath("a/b c")'), '/disks/a%2Fb%20c/card');
});

test('assigning one disk picks only it, closes the drawer and opens the assign window; opening its machine closes the drawer first', () => {
  const t = diskCtx();
  t.run('DK.picked=new Set(["x","y"]); dkAssignOne("S1")');
  assert.deepEqual(J([...t.run('DK.picked')]), ['S1']);
  assert.equal(t.calls.closed, 1);
  assert.equal(t.calls.assign, 1);
  t.run('dkOpenMachine("64:31:50")');
  assert.equal(t.calls.closed, 2);
  assert.deepEqual(J(t.calls.machine), ['64%3A31%3A50']);
});

test('the card header chips: the state word with its colour class, an unknown state reads "not checked", and the set or "no set"', () => {
  const {ctx} = load();
  const chip = (d) => ctx.dkCardChips(d);
  assert.match(chip(DISK({state: 'red', label: null})), /<span class="n-chip d">אדום<\/span><span class="n-chip n">בלי סט<\/span>/);
  assert.match(chip(DISK({state: 'orange', label: 'סט <1>'})), /<span class="n-chip w">כתום<\/span><span class="n-chip n">סט (&#60;|&lt;)1(&#62;|&gt;)<\/span>/);
  assert.match(chip(DISK({state: 'ok'})), /<span class="n-chip n">תקין<\/span>/);
  assert.match(chip(DISK({state: 'weird'})), /<span class="n-chip n">לא נבדק<\/span>/);
});

test('the header note: only for red and orange, red is an error, the reason is the F1 sign first, else the reason text', () => {
  const {ctx} = load();
  assert.equal(ctx.dkCardNote(DISK({state: 'ok'})), '');
  assert.equal(ctx.dkCardNote(DISK({state: 'unchecked'})), '');
  const red = ctx.dkCardNote(DISK({state: 'red', f1: true, reason: 'critical_rose'}));
  assert.match(red, /^<div class="note err">/);
  assert.match(red, /<b>אדום<\/b>: נצפה F1 בהדלקה/);
  const orange = ctx.dkCardNote(DISK({state: 'orange', f1: null, reason: 'critical_rose'}));
  assert.match(orange, /^<div class="note warn">/);
  assert.match(orange, /<b>כתום<\/b>: /);
  assert.doesNotMatch(orange, /F1/);
  assert.equal(strip(ctx.dkCardNote(DISK({state: 'orange', f1: null, reason: ''}))).trim(), '● כתום', 'no reason, no colon');
});

test('"now": the machine and drawer with an open link, the drawer left out when unknown, else the place of the disk; the set', () => {
  const {ctx} = load();
  const at = (d) => strip(ctx.dkCardNow(d));
  assert.match(at(DISK()), /איפה עכשיו משכפל 01 · מגירה 2 פתח/);
  assert.match(at(DISK({port: null})), /איפה עכשיו משכפל 01 פתח/);
  assert.doesNotMatch(at(DISK({port: null})), /מגירה/);
  assert.match(at(DISK({port: 0})), /מגירה 0/, 'drawer 0 is a drawer');
  assert.match(ctx.dkCardNow(DISK()), /dkOpenMachine\(/);
  assert.doesNotMatch(at(DISK({in_machine: false, machine: null})), /פתח\s/);
  assert.doesNotMatch(at(DISK({in_machine: true, machine: null})), /משכפל 01 ·/);
  assert.match(at(DISK({label: null})), /סט בלי סט/);
  assert.match(at(DISK({label: 'סט א'})), /סט סט א/);
});

test('the overview: first seen with the rounds, write failures, speed against the model, each with its "not measured" form', () => {
  const {ctx} = load();
  const known = (o) => strip(ctx.dkCardKnown(CARD(o)));
  assert.match(known({}), /מה השרת יודע על הדיסק 13 סבבים, מאז 14\/07\/2026/);
  assert.match(known({first_seen: null}), /מה השרת יודע על הדיסק 13 סבבים נראה לראשונה לא נרשם/);
  assert.match(known({rounds: {total: 1, detailed: 1, summarized: 0}}), /סבב אחד/);
  assert.match(known({rounds: {total: 0, detailed: 0, summarized: 0}}), /עוד לא נכתב בסבב/);
  assert.match(known({write: {...CARD().write, failures: 2, failures_last_at: '2019-03-04T10:00:00+00:00'}}), /כשלי כתיבה 2 · האחרון 04\/03\/2019/);
  assert.match(known({}), /כשלי כתיבה אין · ב-13 סבבים/);
  const high = ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 350, model_avg_mbps: 500}}));
  assert.match(strip(high), /70% מהממוצע של הדגם: 500 MB\/s\s*, לפי 38 מדידות/);
  assert.doesNotMatch(high, /class="bar warn"/, 'exactly 70% is not slow');
  const slow = ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 349, model_avg_mbps: 500}}));
  assert.match(slow, /class="bar warn"/);
  assert.match(strip(ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 500, model_avg_mbps: 500}}))), /100% מהממוצע של הדגם/);
  assert.match(strip(ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 400, model_avg_mbps: 0}}))), /400 MB\/s בסבב האחרון\s*חיבור/);
  assert.doesNotMatch(strip(ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 400, model_avg_mbps: null}}))), /מהממוצע/);
  assert.match(known({write: {...CARD().write, last_mbps: null}}), /מהירות כתיבה לא נמדד/);
});

test('the overview link row: speed with its maximum, CRC in three states, cable failures, and the number of rounds', () => {
  const {ctx} = load();
  const conn = (link) => strip(ctx.dkCardKnown(CARD({link: {rounds: 13, last_gbps: 6, max_gbps: 6, crc_total: 0, cable_fails: 0, ...link}}))).match(/חיבור (.*)$/)[1].trim();
  assert.equal(conn({}), '6.0 Gb/s מתוך 6.0 · CRC לא עלה · 13 סבבים');
  assert.equal(conn({last_gbps: 3, max_gbps: null}), '3.0 Gb/s · CRC לא עלה · 13 סבבים');
  assert.equal(conn({crc_total: 5}), '6.0 Gb/s מתוך 6.0 · CRC עלה ב-5 · 13 סבבים');
  assert.equal(conn({crc_total: null}), '6.0 Gb/s מתוך 6.0 · CRC לא נמדד · 13 סבבים');
  assert.equal(conn({cable_fails: 2}), '6.0 Gb/s מתוך 6.0 · CRC לא עלה · כשלי כבל: 2 · 13 סבבים');
  assert.equal(conn({last_gbps: null}), 'לא נקרא');
  assert.equal(conn({last_gbps: 0}), '0.0 Gb/s מתוך 6.0 · CRC לא עלה · 13 סבבים', 'a link of zero is a measured zero');
  assert.equal(conn({max_gbps: 0}), '6.0 Gb/s מתוך 0.0 · CRC לא עלה · 13 סבבים');
});

test('the decisions block: a count of the latest ones and the caption, or the sentence that the brain has not decided anything', () => {
  const {ctx} = load();
  const some = ctx.dkCardDecisions(CARD({decisions: [DECISION(), DECISION({reason: 'עוד'})]}));
  assert.match(strip(some), /החלטות המוח על הדיסק 2 אחרונות/);
  assert.match(strip(some), /כאן: מה הוחלט ומה יצא מזה\. הראיות המלאות נשארות במוח\./);
  const none = ctx.dkCardDecisions(CARD({decisions: []}));
  assert.doesNotMatch(strip(none), /אחרונות/);
  assert.match(none, /<div class="muted">המוח עוד לא החליט דבר על הדיסק הזה\.<\/div>/);
});

const PTS = (vals, key = 'reallocated') => vals.map((v, i) => ({at: `2026-11-0${i + 1}T10:00:00+00:00`, [key]: v}));

test('the chart: the axis from zero, points spread over 40..378, the top is the largest value, the line colour says whether it rose', () => {
  const {ctx} = load();
  const svg = ctx.dkCardChart(PTS([0, 24]), 'reallocated');
  assert.match(svg, /<polyline fill="none" stroke="var\(--warn-ink\)" stroke-width="2" points="40,84 378,14"\/>/);
  assert.match(svg, /<circle cx="40" cy="84" r="3"\/><circle cx="378" cy="14" r="3"\/>/);
  assert.match(svg, /<text x="8" y="10">24<\/text><text x="8" y="80">0<\/text>/);
  assert.match(svg, /<text x="40" y="95" text-anchor="middle">01\/11[^<]*<\/text><text x="378" y="95"/);
  assert.match(svg, /aria-label="סקטורים מוחלפים בסבבים האחרונים: 0, 24"/);
  assert.match(svg, /<line x1="8" y1="84" x2="392" y2="84" stroke="var\(--hair\)"\/><line x1="8" y1="14" x2="392" y2="14"/);
  const three = ctx.dkCardChart(PTS([2, 10, 6]), 'reallocated');
  assert.match(three, /points="40,70 209,14 378,42"/);
  assert.match(ctx.dkCardChart(PTS([5, 5]), 'reallocated'), /stroke="var\(--muted\)"/, 'equal first and last is not a rise');
  assert.match(ctx.dkCardChart(PTS([9, 3]), 'reallocated'), /stroke="var\(--muted\)"/);
  const zero = ctx.dkCardChart(PTS([0, 0]), 'reallocated');
  assert.match(zero, /points="40,84 378,84"/, 'the top is never below 1');
  assert.match(zero, /<text x="8" y="10">1<\/text>/);
  assert.match(ctx.dkCardChart(PTS([0, 1]), 'reallocated'), /points="40,84 378,14"/);
  const gap = PTS([0, 24, 30, 0]); gap[1].reallocated = null;
  assert.match(ctx.dkCardChart(gap, 'reallocated'), /: 0, 30, 0"/, 'a missing measurement is skipped, not a zero');
});

test('the chart needs two measurements of the counter; with one or none it is the note', () => {
  const {ctx} = load();
  for (const rounds of [[], PTS([3]), [{at: 'x', reallocated: null}, {at: 'y', reallocated: 4}]])
    assert.match(ctx.dkCardChart(rounds, 'reallocated'), /<div class="note info">.*אין עדיין גרף: פחות משתי מדידות SMART בפירוט\./s);
  assert.match(ctx.dkCardChart(PTS([1, 2]), 'reallocated'), /^<svg/);
});

test('SMART block: the counter comes from the server trend, else from what was measured, and rounds with no SMART reading are left out', () => {
  const {ctx} = load();
  const r = (o) => ROUND({reallocated: null, pending: null, media_errors: null, temp: null, ...o});
  const smart = (rounds, trend = {counter: null}) => ctx.dkCardSmart(CARD({smart: {rounds, older: null}, trend}), DISK());
  const old = {at: '2026-10-01T00:00:00+00:00'};
  assert.match(strip(smart([r({reallocated: 1}), r({reallocated: 0, ...old})])), /סקטורים מוחלפים הציר מתחיל באפס/);
  assert.match(strip(smart([r({media_errors: 3}), r({media_errors: 1, ...old})])), /שגיאות מדיה הציר מתחיל באפס/);
  assert.match(strip(smart([r({pending: 3}), r({pending: 1, ...old})])), /סקטורים מוחלפים הציר מתחיל באפס/, 'only pending: the default counter');
  assert.match(strip(smart([r({reallocated: 1}), r({reallocated: 2, ...old})], {counter: 'media_errors'})), /שגיאות מדיה הציר/, 'the server trend wins');
  const none = smart([r({mbps: 300, written: true})]);
  assert.match(none, /<div class="muted">אין עדיין מדידות SMART לדיסק הזה\.<\/div>/);
  assert.match(none, /אין עדיין גרף/);
  const rows = (html) => (html.match(/<tr><td>/g) || []).length;
  assert.equal(rows(smart([r({reallocated: 1}), r({temp: 40, ...old}), r({mbps: 200, at: '2026-09-01T00:00:00+00:00'})])), 2, 'the round with only a speed is not a SMART row');
});

test('SMART rows run oldest to newest with the day, the counters, the temperature in degrees and the speed; unmeasured cells say so', () => {
  const {ctx} = load();
  const r = (o) => ROUND({reallocated: null, pending: null, media_errors: null, temp: null, mbps: null, ...o});
  const html = ctx.dkCardSmart(CARD({smart: {rounds: [r({at: '2026-11-12T10:00:00+00:00', reallocated: 4, pending: 1, temp: 41, mbps: 300}), r({at: '2026-10-12T10:00:00+00:00', reallocated: 2})],
    older: {rounds: 1, reallocated: 7, pending: 0, temp: null, media_errors: null}}, trend: {counter: null}}), DISK());
  const cells = [...html.matchAll(/<tr><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map((m) => m.slice(1).map((c) => strip(c).trim()));
  assert.equal(cells.length, 3);
  assert.deepEqual(cells[0], ['ישנים סבב אחד, מקסימום', '7', '0', 'לא נמדד', '—']);
  assert.deepEqual(cells[1].slice(1), ['2', 'לא נמדד', 'לא נמדד', 'לא נמדד']);
  assert.deepEqual(cells[2].slice(1), ['4 +2', '1', '41°', '300']);
  assert.match(html, /<b>4<\/b> <span class="pill warn"><bdi dir="ltr">\+2<\/bdi><\/span>/);
  const oldTemp = ctx.dkCardSmart(CARD({smart: {rounds: [r({reallocated: 1})], older: {rounds: 2, reallocated: 0, pending: 0, temp: 39, media_errors: null}}, trend: {counter: null}}), DISK());
  assert.match(strip(oldTemp), /ישנים 2 סבבים, מקסימום 0 0 39° —/);
});

test('a counter that went up is bold with +delta only on the newest row; equal or lower or unmeasured is plain', () => {
  const {ctx} = load();
  const r = (m, v) => ROUND({at: `2026-1${m}-01T10:00:00+00:00`, reallocated: v, pending: 0, media_errors: null, temp: 40, mbps: 100});
  const html = (vals) => ctx.dkCardSmart(CARD({smart: {rounds: vals.map((v, i) => r(vals.length - i - 1, v)), older: null}, trend: {counter: null}}), DISK());
  assert.match(html([5, 3]), /<b>5<\/b> <span class="pill warn"><bdi dir="ltr">\+2<\/bdi><\/span>/);
  assert.doesNotMatch(html([3, 3]), /pill warn/, 'equal is not a rise');
  assert.doesNotMatch(html([3, 5]), /pill warn/, 'a fall is not a rise');
  assert.doesNotMatch(html([3, null]), /pill warn/);
  const mid = html([9, 5, 1]);
  assert.equal((mid.match(/pill warn/g) || []).length, 2, 'each rise has its delta');
  assert.equal((mid.match(/<b>/g) || []).length, 1, 'only the newest row is bold');
});

test('the SMART footer links to the machine card only for a disk that is in a machine and has an address', () => {
  const {ctx} = load();
  const f = (d) => ctx.dkCardSmart(CARD(), DISK(d));
  assert.match(f({}), /כל מאפייני ה-SMART של הסבב האחרון: <a[^>]*>בכרטיס המחשב<\/a>\./);
  assert.doesNotMatch(f({in_machine: false}), /בכרטיס המחשב/);
  assert.doesNotMatch(f({mac: null}), /בכרטיס המחשב/);
  assert.doesNotMatch(f({in_machine: false, mac: null}), /בכרטיס המחשב/);
});

test('writes: a row per round with a speed, where it was written, the share of the model (orange under 70), the older summary', () => {
  const {ctx} = load();
  const base = CARD();
  const rounds = [ROUND({at: '2026-11-12T10:00:00+00:00', mbps: 300, pct_of_model: 69, machine: 'משכפל 01', port: 2}),
    ROUND({at: '2026-11-11T10:00:00+00:00', mbps: 400, pct_of_model: 70, machine: 'משכפל 02', port: null}),
    ROUND({at: '2026-11-10T10:00:00+00:00', mbps: 350, pct_of_model: null, machine: null, port: 3}),
    ROUND({at: '2026-11-09T10:00:00+00:00', mbps: null, pct_of_model: 90})];
  const html = ctx.dkCardWrites(CARD({smart: {rounds, older: null}}));
  const rows = [...html.matchAll(/<tr><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map((m) => m.slice(1).map((c) => strip(c).trim()));
  assert.deepEqual(rows.map((x) => x.slice(1)), [['משכפל 01 · מגירה 2', '300', '69%'], ['משכפל 02', '400', '70%'], ['לא נרשם', '350', 'לא נמדד']]);
  assert.match(html, /<span class="pill warn">69%<\/span>/);
  assert.match(html, /<span class="pill ">70%<\/span>/, 'exactly 70% is not slow');
  assert.match(strip(html), /מקור: בדיקת הכתיבה שלפני הזרם\./);
  assert.match(strip(ctx.dkCardWrites(CARD({smart: {rounds: [], older: null}}))), /עוד לא נכתב בסבב\./);
  assert.match(strip(ctx.dkCardWrites(CARD({write: {...base.write, older: {rounds: 1, avg: null, min: null}}}))), /סבב אחד ישנים בסיכום: ממוצע —, הנמוך —\./);
  assert.match(strip(ctx.dkCardWrites(CARD({write: {...base.write, older: {rounds: 9, avg: 388, min: 371}}}))), /9 סבבים ישנים בסיכום: ממוצע 388, הנמוך 371\./);
  assert.doesNotMatch(strip(ctx.dkCardWrites(CARD({write: {...base.write, older: null}}))), /ישנים בסיכום/);
});

test('writes, the connection group: speed with maximum, CRC three ways, cable failures three ways', () => {
  const {ctx} = load();
  const g = (link) => strip(ctx.dkCardWrites(CARD({link: {rounds: 13, last_gbps: 6, max_gbps: 6, crc_total: 0, cable_fails: 0, ...link}}))).match(/מהירות החיבור (.*)$/)[1].trim();
  assert.equal(g({}), '6.0 Gb/s מתוך 6.0 · 13 סבבים CRC לא עלה ב-13 סבבים כשלי כבל אין');
  assert.equal(g({max_gbps: null}), '6.0 Gb/s · 13 סבבים CRC לא עלה ב-13 סבבים כשלי כבל אין');
  assert.match(g({crc_total: 4}), /CRC עלה ב-4 כשלי/);
  assert.match(g({crc_total: null}), /CRC לא נמדד כשלי/);
  assert.match(g({cable_fails: 3}), /כשלי כבל 3$/);
  assert.match(g({cable_fails: null}), /כשלי כבל לא נמדד$/);
  assert.match(g({last_gbps: null}), /^לא נקרא CRC/);
});

test('history: written rounds and failures newest first, the first sighting last, a count on the tab, an empty message otherwise', () => {
  const {ctx} = load();
  const card = CARD({smart: {rounds: [ROUND({at: '2026-11-12T10:00:00+00:00', written: true, machine: 'משכפל 01', port: 2}), ROUND({at: '2026-11-01T10:00:00+00:00', written: false}),
    ROUND({at: '2026-11-03T10:00:00+00:00', written: true, machine: null, port: 4})], older: null},
    failures: [{at: '2026-11-08T10:00:00+00:00', cause: 'timeout', machine: 'משכפל 03', port: null}], first_seen: '2026-07-14T10:00:00+00:00'});
  const html = ctx.dkCardHistory(card);
  assert.match(html, /<div class="sec" data-cnt="4">היסטוריה<\/div>/);
  const at = ['משכפל 01 · מגירה 2', 'כשל כתיבה (timeout) · משכפל 03', 'נכתב בסבב · מגירה 4', 'נראה לראשונה'].map((x) => strip(html).indexOf(x));
  assert.ok(at.every((x) => x >= 0), String(at));
  assert.deepEqual([...at].sort((a, b) => a - b), at, 'newest first, the first sighting last');
  assert.match(html, /err/, 'a failure has the error class');
  assert.match(strip(html), /אירועים בלבד\. הידע נמצא בלשוניות האחרות\./);
  assert.match(html, /closeDrawer\(\);selectPageById\((&#39;|')logs(&#39;|')\)/);
  const empty = ctx.dkCardHistory(CARD({smart: {rounds: [], older: null}, failures: [], first_seen: null}));
  assert.match(empty, /<div class="sec" data-cnt="">היסטוריה<\/div>/);
  assert.match(empty, /<div class="muted">אין אירועים\.<\/div>/);
});

test('the card: size and model in the header, the buttons only for an admin, "open the machine" only for a disk in a machine, the unread message', () => {
  const t = load();
  const {ctx} = t;
  ctx.isAdmin = () => true;
  const full = ctx.dkCardHtml(DISK(), null);
  assert.match(full, /<div class="obj-sub"><bdi dir="ltr">[^<]*<\/bdi> · Samsung MZ7LN256<span class="n-meta">/);
  assert.match(full, /dkAssignOne\([^"]*\)">שייך לסט…<\/button><button class="btn primary" onclick="dkOpenMachine\([^"]*\)">פתח את משכפל 01<\/button>/);
  assert.match(ctx.dkCardHtml(DISK({size_bytes: 0, model: ''}), null), /<div class="obj-sub">—<span class="n-meta">/, 'no size and no model');
  assert.doesNotMatch(ctx.dkCardHtml(DISK({in_machine: false}), null), /btn primary/);
  assert.doesNotMatch(ctx.dkCardHtml(DISK({mac: null}), null), /btn primary/);
  assert.match(ctx.dkCardHtml(DISK({machine: ''}), null), /פתח את המחשב/);
  ctx.isAdmin = () => false;
  assert.doesNotMatch(ctx.dkCardHtml(DISK(), null), /class="acts"/);
  t.run('MEM["/disks/S21PNXAG812001/card"] = {error: "נפל <b>"}');
  assert.match(ctx.dkCardHtml(DISK(), null), /לא נקרא: נפל (&#60;|&lt;)b(&#62;|&gt;)/);
  assert.match(ctx.dkCardHtml(DISK({state: 'ok'}), null), /^<div class="page drw"><div class="obj-sub">.*<div><div class="sec">עכשיו<\/div>/s);
});

test('the NIC cell: no data keeps the raw rows; with data it says the speed history and the CRC, with the raw rows folded behind it', () => {
  const {ctx} = load();
  const m = (o) => ({nic: {samples: 13, speed: {last: 1000, min: 100, max: 1000, low_at: '2026-11-05T10:05:00+00:00'}, crc: {first: 0, last: 2}, ...o}});
  assert.equal(ctx.memNicCell(null, 'RAW'), 'RAW');
  assert.equal(ctx.memNicCell({nic: null}, 'RAW'), 'RAW');
  assert.match(strip(ctx.memNicCell(m({}), 'RAW')), /^\s*1000 Mb\/s עכשיו\. ירד ל-\s*100 Mb\/s ב-05\/11\s*· 13 דגימות/);
  assert.match(strip(ctx.memNicCell(m({speed: {last: 1000, min: 100, max: 1000, low_at: null}}), 'RAW')), /ירד ל- ?100 Mb\/s · 13 דגימות/);
  assert.match(strip(ctx.memNicCell(m({speed: {last: 1000, min: 1000, max: 1000}}), 'RAW')), /^\s*1000 Mb\/s בכל 13 הדגימות/);
  assert.match(strip(ctx.memNicCell(m({speed: null}), 'RAW')), /^\s*מהירות הקישור לא נמדדה/);
  assert.match(strip(ctx.memNicCell(m({crc: {first: 0, last: 2}}), 'RAW')), /CRC עלה מ-0 ל-2/);
  assert.match(strip(ctx.memNicCell(m({crc: {first: 3, last: 3}}), 'RAW')), /CRC לא עלה \(3\)/);
  assert.match(strip(ctx.memNicCell(m({crc: {first: 5, last: 1}}), 'RAW')), /CRC לא עלה \(1\)/);
  assert.match(strip(ctx.memNicCell(m({crc: null}), 'RAW')), /CRC לא נמדד/);
  assert.match(ctx.memNicCell(m({}), 'RAW'), /<details class="tech"><summary>5 הדגימות האחרונות<\/summary>RAW<\/details>$/);
});

test('the drops cell: unread, clean, with drops, wave plural, input errors, "gave up", and the coverage caption', () => {
  const {ctx} = load();
  const d = (o) => ({drops: {waves: 13, rcvbuf: {read: 13, sum: 0}, inerrors: {read: 13, sum: 3}, abandoned: {read: 0, sum: null}, ...o}});
  assert.equal(ctx.memDropsCell(null, 'RAW'), 'RAW');
  assert.equal(ctx.memDropsCell({drops: null}, 'RAW'), 'RAW');
  assert.match(strip(ctx.memDropsCell(d({}), 'RAW')), /^אין זריקות ב-13 גלים · שגיאות קלט: 3 נקרא ב-13 מתוך 13 גלים/);
  assert.match(strip(ctx.memDropsCell(d({waves: 1, rcvbuf: {read: 1, sum: 0}}), 'RAW')), /^אין זריקות ב-גל אחד/);
  assert.match(strip(ctx.memDropsCell(d({rcvbuf: {read: 13, sum: 7}}), 'RAW')), /^זריקות buffer: 7 ב-13 גלים/);
  assert.match(strip(ctx.memDropsCell(d({rcvbuf: {read: 0, sum: 0}}), 'RAW')), /^זריקות buffer לא נקראו/);
  assert.match(strip(ctx.memDropsCell(d({rcvbuf: {read: 5, sum: 0}, waves: 13}), 'RAW')), /נקרא ב-5 מתוך 13 גלים/);
  assert.match(strip(ctx.memDropsCell(d({inerrors: {read: 0, sum: 0}}), 'RAW')), /שגיאות קלט: לא נקרא/);
  assert.match(strip(ctx.memDropsCell(d({abandoned: {read: 4, sum: 2}}), 'RAW')), /· ויתר: 2 נקרא/);
  assert.doesNotMatch(strip(ctx.memDropsCell(d({}), 'RAW')), /ויתר/);
  assert.match(ctx.memDropsCell(d({}), 'RAW'), /<details class="tech"><summary>4 הגלים האחרונים<\/summary>RAW<\/details>$/);
});

test('the machine rows: slowest boot step, WoL answered of sent, and hardware versions, each with its "not collected" sentence', () => {
  const {ctx} = load();
  assert.deepEqual(J(ctx.memMachineRows(null)), []);
  const rows = (o) => ctx.memMachineRows({wol: null, boot: null, hardware: null, ...o}).map(([k, v]) => [k, strip(v).trim()]);
  assert.deepEqual(J(rows({})), [['שלב האתחול האיטי ביותר', 'לא נמדד'], ['הדלקות מרחוק (WoL)', 'עוד לא נשלחה הדלקה'], ['גרסאות חומרה', 'לא נרשמה חומרה']]);
  const full = rows(MEMORY());
  assert.equal(full[0][1], 'agent-net · ממוצע 41 ש\' · הכי איטי 74 ש\' 13 מעברים נמדדו, ב-4 שלבים');
  assert.equal(full[1][1], 'נענה ב-3 מתוך 3 · ממוצע 38 ש\' · בלי שליחה חוזרת');
  assert.match(full[2][1], /^2 גרסאות נרשמו · האחרונה ב-10\/10/);
  assert.match(rows({wol: {sent: 4, answered: null, avg_s: null, resent: 2}})[1][1], /^נענה ב-0 מתוך 4 · זמן לא נמדד · שליחה חוזרת: 2$/);
  assert.match(rows({wol: {sent: 4, answered: 0, avg_s: 0, resent: 0}})[1][1], /^נענה ב-0 מתוך 4 · ממוצע 0 ש' · בלי שליחה חוזרת$/, 'zero seconds is measured');
  assert.match(rows({hardware: {versions: 1, last_at: '2026-10-10T10:00:00+00:00'}})[2][1], /^1 גרסה נרשמה/);
});

test('the machine title says since when; the history is the journal and the brain together, newest first, without the sort keys', () => {
  const {ctx} = load();
  assert.equal(ctx.memMachineTitle(null), 'נתונים שנאספו');
  assert.equal(ctx.memMachineTitle({since: null}), 'נתונים שנאספו');
  assert.equal(strip(ctx.memMachineTitle({since: '2019-08-03T10:00:00+00:00'})).trim(), 'נתונים שנאספו מאז 03/08/2019');
  const ev = J(ctx.memHistoryEvents([{at: '2026-11-10T10:00:00+00:00', t: 'a', cls: 'c', text: 'יומן', who: 'w', extra: 1}], {decisions: [DECISION({at: '2026-11-12T10:00:00+00:00', reason: 'ר'})]}));
  assert.deepEqual(ev.map((e) => Object.keys(e).sort().join()), ['cls,t,text,who', 'cls,t,text,who']);
  assert.deepEqual(ev.map((e) => e.who), ['המוח', 'w']);
  assert.deepEqual(J(ctx.memHistoryEvents([], null)), []);
});

test('the slots: a never-written slot says so; a clean one says "no faults" with its rounds; faults list their counts; a rising counter is bold', () => {
  const {ctx} = load();
  ctx.portLabel = (m, p) => `מגירה ${p}`;
  const line = (s) => { const [k, v] = ctx.memSlotLine({mac: 'm'}, s); return [k, strip(v).trim()]; };
  assert.deepEqual(line({port: 3, rounds: 0, failures: 0, disk: null}), ['מגירה 3', 'עוד לא נרשם בו סבב']);
  assert.deepEqual(line({port: 1, rounds: 13, failures: 0, crc: 0, cable_fails: 0, disk: null}), ['מגירה 1', 'אין תקלות · 13 סבבים']);
  assert.deepEqual(line({port: 1, rounds: 0, failures: 0, crc: 0, cable_fails: 0, disk: {trend: {state: 'rose', counter: 'pending'}, first_seen: '2026-07-14T10:00:00+00:00'}}),
    ['מגירה 1', 'סקטורים ממתינים עלו הדיסק הנוכחי בחריץ מאז 14/07/2026']);
  assert.deepEqual(line({port: 2, rounds: 5, failures: 2, crc: 3, cable_fails: 1, disk: null}), ['מגירה 2', 'כשלי כבל: 1 · CRC עלה ב-3 · כשלי כתיבה: 2']);
  assert.deepEqual(line({port: 2, rounds: 0, failures: 1, crc: 0, cable_fails: 0, disk: null}), ['מגירה 2', 'כשלי כתיבה: 1']);
  assert.match(ctx.memSlotLine({mac: 'm'}, {port: 2, rounds: 5, failures: 1, crc: 0, cable_fails: 0, disk: {trend: {state: 'rose', counter: 'reallocated'}, first_seen: '2026-07-14T10:00:00+00:00'}})[1], /כשלי כתיבה: 1<br><b>סקטורים מוחלפים עלו<\/b>/);
  assert.match(strip(ctx.memSlotLine({mac: 'm'}, {port: 2, rounds: 5, failures: 0, crc: 0, cable_fails: 0, disk: {trend: {state: 'rose', counter: 'zzz'}, first_seen: null}})[1]), /^\s*מונה SMART עלו/);
  assert.match(ctx.memSlotLine({mac: 'm'}, {port: 2, rounds: 5, failures: 0, crc: 0, cable_fails: 0, disk: {trend: {state: 'stable', counter: 'pending'}, first_seen: null}})[1], /^אין תקלות/);
});

test('the slots block: empty without data, titled with the earliest start, one row per slot, and the explanation caption', () => {
  const {ctx, run} = load();
  ctx.portLabel = (m, p) => `מגירה ${p}`;
  assert.equal(ctx.memSlotsHtml({mac: 'm'}), '');
  run('MEM["/machines/m/memory"] = ' + JSON.stringify(MEMORY({slots: []})));
  assert.equal(ctx.memSlotsHtml({mac: 'm'}), '', 'no slots at all');
  const slot = (port, rounds, since) => ({port, rounds, since, crc: 0, cable_fails: 0, failures: 0, disk: null});
  run('MEM["/machines/m/memory"] = ' + JSON.stringify(MEMORY({slots: [slot(1, 3, '2026-09-01T10:00:00+00:00'), slot(2, 3, '2026-08-01T10:00:00+00:00'), slot(3, 0, null)]})));
  const html = ctx.memSlotsHtml({mac: 'm'});
  assert.match(html, /^<div class="mem-slots">/);
  assert.match(strip(html), /מה היה בחריצים מאז 01\/08\/2026/);
  assert.equal((html.match(/מגירה [123]/g) || []).length, 3);
  assert.match(html, /מקור: חיבורי ה-SATA בכל סבב וכשלי כתיבה\. החריץ אינו הדיסק/);
  run('MEM["/machines/m/memory"] = ' + JSON.stringify(MEMORY({slots: [slot(3, 0, null)]})));
  assert.doesNotMatch(strip(ctx.memSlotsHtml({mac: 'm'})), /מאז/, 'no start date at all');
  assert.equal(ctx.memMachinePath('a:b'), '/machines/a%3Ab/memory');
  assert.equal(ctx.memMachineError('m'), '');
  assert.equal(J(ctx.memMachine('m')).mac, '64:31:50:42:b1:9c');
});

test('opening and closing a round: one at a time, the same one again closes it, and only the deploy page is redrawn', async () => {
  const {ctx, run} = load();
  ctx.api = async (p) => ({waves: [], receivers: [], drives: [], decisions: [], path: p});
  run('globalThis.__r=0; renderCurrent=()=>{__r+=1;}; current="deploy";');
  run('memRoundToggle("a b")');
  assert.equal(run('MEM_OPEN_ROUND'), 'a b');
  assert.equal(run('__r'), 1);
  assert.equal(run('MEM["/room/history/a%20b/summary"].loading'), true);
  await settle();
  assert.equal(run('__r'), 2, 'redrawn when the summary arrives');
  run('memRoundToggle("a b")');
  assert.equal(run('MEM_OPEN_ROUND'), null);
  assert.equal(run('__r'), 3);
  run('memRoundToggle("x"); memRoundToggle("y")');
  assert.equal(run('MEM_OPEN_ROUND'), 'y');
  await settle();
  assert.equal(run('__r'), 3 + 2 + 1, 'the late answer of the round that was replaced does not redraw');
  run('current="settings"; __r=0; memRoundToggle("z")');
  await settle();
  assert.equal(run('__r'), 0, 'no redraw away from the deploy page');
  assert.equal(run('memRoundPath("a/b")'), '/room/history/a%2Fb/summary');
  assert.equal(run('memRateText(250000000)'), '250 Mbps');
  assert.equal(run('memRateText(null)'), '');
  assert.equal(run('memLost({loss_blocks:0,lost_chunks:5})'), 0, 'the old sender count wins when present, even zero');
  assert.equal(run('memLost({lost_chunks:5})'), 5);
});

test('round row attributes: a button that is open says so for assistive tech, and Enter or Space toggles it', () => {
  const {run} = load();
  run('MEM_OPEN_ROUND="r1"');
  const open = run('memRoundRowAttrs({id:"r1"})');
  assert.match(open, /^class="clickable row-selected" tabindex="0" role="button" aria-expanded="true" onclick="memRoundToggle\(/);
  const closed = run('memRoundRowAttrs({id:"r2"})');
  assert.match(closed, /^class="clickable" tabindex="0" role="button" aria-expanded="false" /);
  assert.doesNotMatch(closed, /row-selected/);
  assert.match(closed, /event\.key==='Enter'\|\|event\.key===' '\)\{event\.preventDefault\(\);memRoundToggle\(/);
});

const SUMMARY = (o = {}) => ({waves: [{kept: true, rate_bps: 250e6, sent_bytes: 5e9, loss_blocks: null, lost_chunks: 4}], receivers: [{machine: 'משכפל 01', mac: 'm1', rcvbuf: 0, inerrors: 2, abandoned: null}],
  drives: [{machine: 'משכפל 01', mac: 'm1', port: 2, serial: 'S1', model: 'Samsung', mbps: 300, state: 'done', pct_of_model: 82}], decisions: [], ...o});
function roundCtx(summary, err = '') {
  const t = load();
  t.ctx.roomRoundMinutes = () => '12 דק\'';
  if (summary) t.run('MEM["/room/history/h1/summary"] = ' + JSON.stringify(summary));
  if (err) t.run(`MEM["/room/history/h1/summary"] = {error: ${JSON.stringify(err)}}`);
  return t;
}
const H = {id: 'h1', image_name: 'Win <11>', image_id: 'img', created_at: '2026-11-12T10:00:00+00:00'};

test('the round detail: the header, the loading line, and the failure message', () => {
  const t = roundCtx(null);
  assert.match(t.ctx.memRoundDetail(H, 7), /^<tr class="rd"><td colspan="7"><div class="mgrp"><div class="grp">/);
  assert.match(strip(t.ctx.memRoundDetail(H, 7)), /Win &lt;11&gt; · 12\/11\/2026\s+טוען…/);
  assert.match(strip(t.ctx.memRoundDetail({...H, image_name: '', image_id: 'img'}, 3)), /^\s*img · /);
  assert.match(strip(t.ctx.memRoundDetail({...H, image_name: null, image_id: null}, 3)), /^\s*· /);
  assert.match(strip(roundCtx(null, 'נפל').ctx.memRoundDetail(H, 7)), /סיכום הסבב לא נקרא: נפל/);
  assert.doesNotMatch(strip(roundCtx(null, 'נפל').ctx.memRoundDetail(H, 7)), /טוען/);
});

test('one wave: the rate, the bytes sent, the lost chunks and the round time, each as "not measured" or "not kept" when missing', () => {
  const row = (wave) => strip(roundCtx(SUMMARY({waves: [wave]})).ctx.memRoundDetail(H, 5)).match(/קצב שנבחר (.*?) זמן הסבב 12 דק'/)[1];
  assert.match(row({kept: true, rate_bps: 250e6, sent_bytes: 5e9, lost_chunks: 4}), /^250 Mbps נשלחו .* חתיכות שאבדו 4 · שודרו מחדש$/);
  assert.match(row({kept: true, rate_bps: 250e6, sent_bytes: 5e9, lost_chunks: 0}), /חתיכות שאבדו אין$/);
  assert.match(row({kept: true, rate_bps: 250e6, sent_bytes: 5e9, loss_blocks: 3, lost_chunks: 0}), /חתיכות שאבדו 3 · שודרו מחדש$/);
  assert.match(row({kept: true, rate_bps: null, sent_bytes: null, lost_chunks: null}), /^לא נמדד נשלחו לא נמדד חתיכות שאבדו לא נמדד$/);
  assert.match(row({kept: false, rate_bps: null, sent_bytes: null, lost_chunks: null}), /^לא נשמר נשלחו לא נשמר חתיכות שאבדו לא נשמר$/, 'a single wave that was not kept is "not kept"');
  const none = strip(roundCtx(SUMMARY({waves: []})).ctx.memRoundDetail(H, 5));
  assert.match(none, /לא נמצא גל לסבב הזה\./);
  assert.doesNotMatch(none, /קצב שנבחר/);
});

test('several waves: a row per wave, only kept waves show their numbers, the others say "not kept"', () => {
  const html = roundCtx(SUMMARY({waves: [{kept: false, rate_bps: 1e9, sent_bytes: 1, lost_chunks: 1}, {kept: true, rate_bps: 200e6, sent_bytes: 2e9, lost_chunks: 0},
    {kept: true, rate_bps: null, sent_bytes: null, lost_chunks: null}, {kept: true, rate_bps: 100e6, sent_bytes: 1e9, loss_blocks: 6}]})).ctx.memRoundDetail(H, 5);
  const rows = [...html.matchAll(/<tr><td>(\d)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map((m) => [m[1], ...m.slice(2).map((c) => strip(c).trim())]);
  assert.equal(rows.length, 4);
  assert.deepEqual(rows[0], ['1', 'לא נשמר', '—', 'לא נשמר']);
  assert.deepEqual([rows[1][0], rows[1][1], rows[1][3]], ['2', '200 Mbps', '0']);
  assert.notEqual(rows[1][2], '—');
  assert.deepEqual(rows[2], ['3', 'לא נמדד', '—', 'לא נמדד']);
  assert.deepEqual([rows[3][0], rows[3][1], rows[3][3]], ['4', '100 Mbps', '6']);
});

test('receivers and drives: a row each with unread values as such, input errors bold, the result pill, and the share of the model', () => {
  const html = roundCtx(SUMMARY({receivers: [{machine: 'משכפל 01', mac: 'm1', rcvbuf: 0, inerrors: 2, abandoned: null}, {machine: '', mac: 'm2', rcvbuf: null, inerrors: 0, abandoned: 5}],
    drives: [{machine: 'משכפל 01', mac: 'm1', port: 2, serial: 'S1', model: 'Samsung', mbps: 300, state: 'done', pct_of_model: 82},
      {machine: '', mac: 'm2', port: null, serial: 'S2', model: '', mbps: null, state: 'failed', pct_of_model: null},
      {machine: 'x', mac: 'm3', port: 0, serial: 'S3', model: 'M', mbps: 0, state: null, pct_of_model: 0}]})).ctx.memRoundDetail(H, 5);
  const recHtml = html.slice(html.indexOf('>מקלטים<'), html.indexOf('>דיסקים בסבב<'));
  const rec = [...recHtml.matchAll(/<tr><td>(משכפל 01|m2)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map((m) => [m[1], ...m.slice(2).map((c) => strip(c).trim())]);
  assert.deepEqual(rec, [['משכפל 01', '0', '2', 'לא נקרא'], ['m2', 'לא נקרא', '0', '5']]);
  assert.match(html, /<b>2<\/b>/);
  assert.match(html, /זריקות ושגיאות קלט בסוף הגל\. לא נקרא מוצג כך, לא 0\./);
  const drv = [...html.matchAll(/<tr><td>([^<]*)<\/td><td><span class="mono">(S\d)<\/span><\/td><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td><\/tr>/g)].map((m) => [m[1], m[2], strip(m[3]).trim(), strip(m[4]).trim(), strip(m[5]).trim()]);
  assert.deepEqual(drv, [['משכפל 01 · 2', 'S1', 'Samsung', '300', 'נכתב 82% מהממוצע של הדגם'], ['m2', 'S2', '—', 'לא נמדד', 'לא נכתב'], ['x · 0', 'S3', 'M', '0', 'לא ידוע 0% מהממוצע של הדגם']]);
  assert.match(html, /<span class="pill ok">נכתב<\/span>/);
  assert.match(html, /<span class="pill warn">לא נכתב<\/span>/);
});

test('empty receivers, drives and decisions each have their own sentence, and decisions with data are the timeline', () => {
  const empty = strip(roundCtx(SUMMARY({receivers: [], drives: [], decisions: []})).ctx.memRoundDetail(H, 5));
  assert.match(empty, /אין נתוני מקלטים לסבב הזה\./);
  assert.match(empty, /אין דיסקים רשומים לסבב הזה\./);
  assert.match(empty, /המוח לא החליט דבר בסבב הזה\./);
  const full = roundCtx(SUMMARY({decisions: [DECISION()]})).ctx.memRoundDetail(H, 5);
  assert.doesNotMatch(strip(full), /המוח לא החליט/);
  assert.match(strip(full), /סקטורים מוחלפים עלו מ-9 ל-24/);
  for (const t of ['הגל', 'מקלטים', 'דיסקים בסבב', 'החלטות המוח בסבב']) assert.ok(full.includes(`<div class="section-title">${t}</div>`), t);
});

test('survivors of the first scan: bar width is the rounded share, the "open" link needs both flags, the chart end label is the last point, the break appears only for both', () => {
  const {ctx} = load();
  const high = ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 350, model_avg_mbps: 500}}));
  assert.match(high, /<i style="--w:70%"><\/i>/, 'the bar is as wide as the share the text says');
  const some = ctx.dkCardKnown(CARD({write: {...CARD().write, last_mbps: 345, model_avg_mbps: 500}}));
  assert.match(some, /<i style="--w:69%"><\/i>/);
  const raw = (d) => ctx.dkCardNow(d);
  assert.doesNotMatch(raw(DISK({in_machine: false, machine: 'משכפל 01'})), /dkOpenMachine/, 'a machine name without being in it is not a link');
  assert.doesNotMatch(raw(DISK({in_machine: true, machine: null})), /dkOpenMachine/);
  assert.match(raw(DISK({in_machine: true, machine: 'משכפל 01'})), /dkOpenMachine/);
  const three = ctx.dkCardChart(PTS([1, 5, 9]), 'reallocated');
  assert.match(three, /<text x="378" y="95" text-anchor="middle">03\/11/);
  assert.match(three, /<text x="40" y="95" text-anchor="middle">01\/11/);
  ctx.portLabel = (m, p) => `מגירה ${p}`;
  const v = (s) => ctx.memSlotLine({mac: 'm'}, {port: 2, rounds: 5, failures: 0, crc: 0, cable_fails: 0, disk: null, ...s})[1];
  assert.doesNotMatch(v({failures: 2}), /<br>/, 'faults alone: no line break');
  assert.doesNotMatch(v({disk: {trend: {state: 'rose', counter: 'pending'}, first_seen: null}}), /<br>/, 'a rising counter alone: no line break');
  assert.equal((v({failures: 2, disk: {trend: {state: 'rose', counter: 'pending'}, first_seen: null}}).match(/<br>/g) || []).length, 1);
});

test('a click on a disk row opens its card; a click on a checkbox, button, link, label or select inside the row does not', () => {
  const t = diskCtx();
  t.ctx.api = async () => CARD();
  const click = (event) => { t.calls.drawers.length = 0; t.ctx.dkRowClick(event, 'S21PNXAG812001'); return t.calls.drawers.length; };
  assert.equal(click(null), 1, 'no event: opens');
  assert.equal(click(undefined), 1);
  assert.equal(click({}), 1, 'no target: opens');
  assert.equal(click({target: {}}), 1, 'a target that cannot say what it is inside: opens');
  assert.equal(click({target: {closest: () => null}}), 1, 'a click on the row itself');
  let asked;
  assert.equal(click({target: {closest: (sel) => { asked = sel; return {}; }}}), 0, 'inside a control: nothing');
  assert.equal(asked, 'input,button,a,label,select');
});
