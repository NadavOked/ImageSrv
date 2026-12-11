// #5177: sessions.js -- the "Sessions" tab. sessions_tab_2552.test.cjs covers the dialogs; this file pins the pure helpers
// and the branches around them on a fixed clock: when a session started (today / yesterday / a date), whose session is
// "mine", the user grouping and its counts and plurals, the filter, the monitor chip, the placeholder and error states,
// and the exact requests the two dialogs send. The whole console runs in a vm, as in the existing test.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const NOW = Date.UTC(2026, 11, 11, 12, 0, 0);   // Fri 11 Dec 2026, 12:00 UTC (the console's timezone is UTC below)
const iso = (y, mo, d, h = 0, mi = 0, s = 0, ms = 0) => new Date(Date.UTC(y, mo - 1, d, h, mi, s, ms)).toISOString();
const S = (o = {}) => ({sid: 'a3f9c1', user: 'nadav', role: 'admin', ip: '192.168.68.20', since: iso(2026, 12, 11, 9, 5), last_seen: iso(2026, 12, 11, 11, 59, 59),
  current: false, monitor: 0, ...o});

function setup({now = NOW, fixtures = {}, admin = true, serverCtx = false} = {}) {
  const nodes = new Map(), requests = [];
  function node(key) {
    if (!nodes.has(key)) nodes.set(key, {value: '', innerHTML: '', textContent: '', hidden: false, disabled: false, dataset: {}, style: {},
      classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }}, addEventListener() {}, removeEventListener() {},
      querySelector() { return null; }, querySelectorAll() { return []; }, insertAdjacentHTML() {}, setAttribute() {}, removeAttribute() {},
      getAttribute() { return null; }, focus() {}});
    return nodes.get(key);
  }
  class FixedDate extends Date {
    constructor(...a) { if (a.length === 0) super(now); else super(...a); }
    static now() { return now; }
  }
  const ctx = vm.createContext({console, URLSearchParams, URL, Date: FixedDate, Set, Map, Number, Math, JSON, Promise, String, Array, Object,
    encodeURIComponent, decodeURIComponent,
    document: {hidden: false, querySelector: node, querySelectorAll: () => [], getElementById: (id) => node('#' + id), createElement: () => node('el' + Math.random()),
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}, body: {appendChild() {}}},
    navigator: {clipboard: {writeText: async () => {}}},
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}}, localStorage: {getItem: () => null, setItem() {}},
    sessionStorage: {getItem: () => null, setItem() {}}, CSS: {escape: (x) => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async (url, options = {}) => {
      const key = url.replace('/api/console', '').split('?')[0], method = options.method || 'GET';
      requests.push({url: key, method, body: typeof options.body === 'string' ? JSON.parse(options.body) : null});
      let f = fixtures[method + ' ' + key] ?? fixtures[key];
      if (typeof f === 'function') f = f(requests[requests.length - 1]);
      if (f && f.__status) return {status: f.__status, ok: false, json: async () => ({detail: f.detail})};
      return {status: 200, ok: true, json: async () => f ?? {}};
    }});
  for (const f of ['progress.js', ...consoleFiles(), 'net.js', 'sessions.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  const run = (s) => vm.runInContext(s, ctx);
  run(`ME={timezone:"UTC",username:"Nadav",role:${JSON.stringify(admin ? 'admin' : 'deploy')},version:"v0.78.0",capabilities:{}}; USERS=[]; current="permissions"; currentTab=1;`
    + 'globalThis.sheets=[]; globalThis.toasts=[]; globalThis.loggedOut=0; globalThis.rendered=0;'
    + 'sheet=o=>{sheets.push(o);}; toast=(m)=>{toasts.push(m);}; renderCurrent=()=>{rendered+=1;}; showLogin=()=>{loggedOut+=1;};'
    + (serverCtx ? 'SERVER_CTX={name:"sec"};' : ''));
  return {run, requests, ctx};
}
const plain = (html) => html.replace(/<[^>]*>/g, '');
const withList = (s, list) => s.run('SESS=' + JSON.stringify(list) + '; sessErr=""; SESS_Q=""');

test('who may open the tab: an admin on the main server, and only while the permissions page is on its second tab', () => {
  const a = setup();
  assert.equal(a.run('sessionsAllowed()'), true);
  assert.equal(a.run('sessionsTabOpen()'), true);
  a.run('currentTab=0'); assert.equal(a.run('sessionsTabOpen()'), false);
  a.run('currentTab=1; current="settings"'); assert.equal(a.run('sessionsTabOpen()'), false);
  const d = setup({admin: false});
  assert.equal(d.run('sessionsAllowed()'), false);
  assert.equal(d.run('sessionsTabOpen()'), false);
  const sec = setup({serverCtx: true});
  assert.equal(sec.run('sessionsAllowed()'), false);
  assert.equal(sec.run('sessionsTabOpen()'), false);
});

test('when a session started: today and yesterday by the console clock, otherwise day/month, and a bad date is a dash', () => {
  const s = setup();
  assert.equal(s.run(`sessWhen(${JSON.stringify(iso(2026, 12, 11, 8, 5))})`), 'היום 08:05');
  assert.equal(s.run(`sessWhen(${JSON.stringify(iso(2026, 12, 10, 23, 59))})`), 'אתמול 23:59');
  assert.equal(s.run(`sessWhen(${JSON.stringify(iso(2026, 12, 10, 0, 0))})`), 'אתמול 00:00');
  assert.equal(s.run(`sessWhen(${JSON.stringify(iso(2026, 12, 9, 23, 59))})`), '09/12 23:59');
  assert.equal(s.run(`sessWhen(${JSON.stringify(iso(2026, 1, 2, 3, 4))})`), '02/01 03:04');
  assert.equal(s.run('sessWhen("garbage")'), '—');
  assert.equal(s.run('sessWhen("")'), '—');
});

test('yesterday is exactly one day before now, at both ends of the day', () => {
  const midnight = setup({now: Date.UTC(2026, 11, 11, 0, 0, 0, 0)});
  assert.equal(midnight.run(`sessWhen(${JSON.stringify(iso(2026, 12, 10, 12, 0))})`), 'אתמול 12:00');
  assert.equal(midnight.run(`sessWhen(${JSON.stringify(iso(2026, 12, 9, 23, 59, 59, 999))})`), '09/12 23:59');
  const late = setup({now: Date.UTC(2026, 11, 11, 23, 59, 59, 999)});
  assert.equal(late.run(`sessWhen(${JSON.stringify(iso(2026, 12, 10, 12, 0))})`), 'אתמול 12:00');
  assert.equal(late.run(`sessWhen(${JSON.stringify(iso(2026, 12, 11, 0, 0, 0, 0))})`), 'היום 00:00');
});

test('"mine" is the signed-in user compared without case, and nobody is mine when nobody is signed in', () => {
  const s = setup();
  assert.equal(s.run('sessMine("nadav")'), true);
  assert.equal(s.run('sessMine("NADAV")'), true);
  assert.equal(s.run('sessMine("dana")'), false);
  s.run('ME=null');
  assert.equal(s.run('sessMine("nadav")'), false);
});

test('the sessions of a user are matched without case; no list is an empty list; the count has a singular form', () => {
  const s = setup();
  assert.equal(s.run('sessOf("x").length'), 0, 'SESS is null');
  withList(s, [S(), S({sid: 'b', user: 'NADAV'}), S({sid: 'c', user: 'dana'})]);
  assert.equal(s.run('sessOf("nadav").length'), 2);
  assert.equal(s.run('sessOf("Dana").length'), 1);
  assert.deepEqual([1, 2, 3, 11].map((n) => s.run(`sessCount(${n})`)), ['1 סשן', '2 סשנים', '3 סשנים', '11 סשנים']);
});

test('a row: the current one is marked and has no menu, another has one, a bridge shows a chip with a count only above one', () => {
  const s = setup();
  withList(s, []);
  const cur = s.run(`sessRow(${JSON.stringify(S({current: true, ip: ''}))})`);
  assert.equal(cur.attrs, 'data-sid="a3f9c1" class="sess-me"');
  assert.match(cur.cells[0], /<b>nadav<\/b> <span class="pill info">הסשן הזה<\/span>/);
  assert.match(cur.cells[1], />—<\/bdi>/, 'no address is a dash');
  assert.equal(cur.cells[2], 'היום 09:05');
  assert.equal(cur.cells[4], '<bdi dir="ltr" class="mono sess-hash">a3f9c1</bdi>');
  assert.equal(cur.cells[5], '');
  assert.equal(cur.cells[6], '', 'the current session cannot be revoked from its own row');
  const other = s.run(`sessRow(${JSON.stringify(S({sid: 'ffffff', monitor: 1}))})`);
  assert.equal(other.attrs, 'data-sid="ffffff"');
  assert.doesNotMatch(other.cells[0], /הסשן הזה/);
  assert.equal(other.cells[5], '<span class="pill warn">מוניטור פתוח</span>');
  assert.match(other.cells[6], /sessionRevokeSheet\(&#39;ffffff&#39;\)/);
  const two = s.run(`sessRow(${JSON.stringify(S({sid: 'ffffff', monitor: 2}))})`);
  assert.equal(two.cells[5], '<span class="pill warn">מוניטור פתוח (2)</span>');
  assert.equal(s.run(`sessRow(${JSON.stringify(S({sid: 'ffffff', monitor: 0}))})`).cells[5], '');
});

test('rows are grouped by user without case, each group says its role and count, and the button carries the encoded user', () => {
  const s = setup();
  const list = [S({sid: '1', user: 'Nadav'}), S({sid: '2', user: 'dana', role: 'deploy'}), S({sid: '3', user: 'nadav'}), S({sid: '4', user: 'x y', role: 'other'})];
  withList(s, list);
  const rows = s.run('sessRows(SESS)');
  const heads = rows.filter((r) => r.html).map((r) => r.html);
  assert.equal(heads.length, 3);
  assert.match(heads[0], /<td colspan="6">Nadav<span class="cnt">מנהל · 2 סשנים<\/span><\/td>/);
  assert.match(heads[0], /sessionsAllSheet\('Nadav'\)/);
  assert.match(heads[1], /dana<span class="cnt">הפצה · 1 סשן<\/span>/);
  assert.match(heads[2], /x y<span class="cnt">other · 1 סשן<\/span>/, 'an unknown role is shown as it is');
  assert.match(heads[2], /sessionsAllSheet\('x%20y'\)/);
  assert.deepEqual(JSON.parse(JSON.stringify(rows.map((r) => (r.html ? 'G' : r.attrs.match(/"(\w+)"/)[1])))), ['G', '1', '3', 'G', '2', 'G', '4']);
});

test('the filter trims and lowercases, matches part of a name, and an empty result says which kind of empty it is', () => {
  const s = setup();
  withList(s, [S({sid: '1', user: 'Nadav'}), S({sid: '2', user: 'dana'}), S({sid: '3', user: 'lab-deploy'})]);
  assert.deepEqual([...s.run('sessTableHtml()').matchAll(/data-sid="(\w+)"/g)].map((m) => m[1]), ['1', '2', '3']);
  s.run('SESS_Q="  NAD "');
  assert.deepEqual([...s.run('sessTableHtml()').matchAll(/data-sid="(\w+)"/g)].map((m) => m[1]), ['1']);
  s.run('SESS_Q="deploy"');
  assert.deepEqual([...s.run('sessTableHtml()').matchAll(/data-sid="(\w+)"/g)].map((m) => m[1]), ['3']);
  s.run('SESS_Q="zzz"');
  assert.match(s.run('sessTableHtml()'), /אין סשן שמתאים לסינון/);
  withList(s, []);
  assert.match(s.run('sessTableHtml()'), /אין סשנים פעילים/);
  assert.doesNotMatch(s.run('sessTableHtml()'), /שמתאים לסינון/);
  withList(s, [S()]);
  assert.match(s.run('sessTableHtml()'), /<th>משתמש<\/th><th>כתובת<\/th><th>מאז<\/th><th>פעילות אחרונה<\/th><th>מזהה סשן<\/th><th><\/th>/);
});

test('typing in the filter stores the text, redraws the table box only when there is one and there is data', () => {
  const s = setup();
  withList(s, [S({sid: '1', user: 'nadav'}), S({sid: '2', user: 'dana'})]);
  const box = s.run('document.getElementById("sess-table")');
  s.run('sessionsFilter("dan")');
  assert.equal(s.run('SESS_Q'), 'dan');
  assert.match(box.innerHTML, /data-sid="2"/);
  assert.doesNotMatch(box.innerHTML, /data-sid="1"/);
  s.run('sessionsFilter(null)');
  assert.equal(s.run('SESS_Q'), '');
  s.run('SESS=null; document.getElementById("sess-table").innerHTML="keep"; sessionsFilter("x")');
  assert.equal(box.innerHTML, 'keep', 'with nothing loaded the box is left alone');
});

test('the tab: a placeholder while loading, the error sentence when unread, otherwise the card, the bar and the footnote', () => {
  const loading = setup();
  loading.run('SESS=null; sessErr=""');
  assert.equal(loading.run('sessionsTab()'), loading.run('pagePlaceholder()'));
  const failed = setup();
  failed.run('SESS=null; sessErr="חסום <x>"');
  assert.match(failed.run('sessionsTab()'), /לא הצלחתי לקרוא את הסשנים: חסום &lt;x&gt;/);
  const ok = setup();
  withList(ok, [S({current: true}), S({sid: '2', user: 'dana'})]);
  ok.run('SESS_Q="dan"');
  const html = ok.run('sessionsTab()');
  assert.match(html, /<span>סשנים פעילים <small>2<\/small><\/span>/, 'the count is of all sessions, not of the filtered ones');
  assert.match(html, /<input type="search" id="sess-q" placeholder="סינון לפי משתמש" aria-label="סינון לפי משתמש" value="dan" oninput="sessionsFilter\(this\.value\)"/);
  assert.match(html, /onclick="sessionsAllSheet\('Nadav'\)">צא מכל המכשירים שלי…<\/button>/);
  assert.match(html, /<div id="sess-table">.*data-sid="2".*<\/div>/s);
  assert.doesNotMatch(html.slice(html.indexOf('id="sess-table"')), /data-sid="a3f9c1"/, 'the filter is applied inside the box');
  assert.match(html, /class="card-b flush"/, 'the table touches the card edges');
  assert.match(html, /<p class="cap c12">הרשימה כוללת רק סשנים שהשרת עדיין מקבל\./);
});

test('loading: a failure keeps its message and clears the list; the page redraws only while the tab is open', async () => {
  const s = setup({fixtures: {'/sessions': [S()]}});
  await s.run('loadSessions()');
  assert.equal(s.run('SESS.length'), 1);
  assert.equal(s.run('sessErr'), '');
  assert.equal(s.run('rendered'), 1);
  s.run('currentTab=0');
  await s.run('loadSessions()');
  assert.equal(s.run('rendered'), 1, 'not while another tab is open');
  const bad = setup({fixtures: {'/sessions': {__status: 500, detail: 'קרס'}}});
  withList(bad, [S()]);
  await bad.run('loadSessions()');
  assert.equal(bad.run('SESS'), null);
  assert.equal(bad.run('sessErr'), 'קרס');
});

test('revoke one session: nothing opens for an unknown id, the current session or a non-admin; the sheet names user, role, address and id', () => {
  const s = setup();
  withList(s, [S({sid: 'cur111', current: true}), S({sid: 'aaa222', user: 'dana', role: 'deploy', ip: '10.0.0.7', monitor: 1}),
    S({sid: 'bbb333', user: 'eve', role: 'weird', ip: ''})]);
  s.run('sessionRevokeSheet("nope")'); s.run('sessionRevokeSheet("cur111")');
  assert.equal(s.run('sheets.length'), 0);
  s.run('sessionRevokeSheet("aaa222")');
  const sh = s.run('sheets[0]');
  assert.equal(sh.title, 'לנתק את הסשן של dana?');
  assert.equal(sh.danger, true);
  assert.equal(sh.submitLabel, 'נתק את הסשן');
  assert.match(sh.note, /<p>הסשן ייסגר מיד\. בבקשה הבאה מהדפדפן הזה יופיע מסך הכניסה\.<\/p>/);
  assert.match(plain(sh.note), /משתמשdana · הפצה/);
  assert.match(sh.note, /<bdi dir="ltr">10\.0\.0\.7<\/bdi>/);
  assert.match(sh.note, /<bdi dir="ltr">aaa222<\/bdi>/);
  assert.match(sh.note, /גשר מוניטור פתוח\./);
  s.run('sessionRevokeSheet("bbb333")');
  const second = s.run('sheets[1]');
  assert.match(second.note, /eve · weird/, 'an unknown role is shown as it is');
  assert.match(second.note, /<bdi dir="ltr">—<\/bdi>/, 'no address is a dash');
  assert.doesNotMatch(second.note, /גשר מוניטור/, 'no bridge, no warning');
  const guest = setup({admin: false});
  withList(guest, [S({sid: 'aaa222', user: 'dana'})]);
  guest.run('sessionRevokeSheet("aaa222")');
  assert.equal(guest.run('sheets.length'), 0);
});

test('confirming a single revoke sends DELETE with the short id, toasts and re-reads the list', async () => {
  const s = setup({fixtures: {'/sessions': [S()]}});
  withList(s, [S({sid: 'a/b c', user: 'dana'})]);
  s.run('sessionRevokeSheet("a/b c")');
  await s.run('sheets[0]').onSubmit();
  assert.deepEqual(s.requests.map((r) => [r.method, r.url]), [['DELETE', '/sessions/a%2Fb%20c'], ['GET', '/sessions']]);
  assert.deepEqual(JSON.parse(JSON.stringify(s.run('toasts'))), ['הסשן נותק — נרשם ביומן']);
});

test('all devices of another user: the wording follows the count, nothing opens for a non-admin, and a bad escape is tolerated', () => {
  const s = setup();
  withList(s, [S({sid: '1', user: 'dana'}), S({sid: '2', user: 'eve'}), S({sid: '3', user: 'eve'}), S({sid: '4', user: 'eve'})]);
  s.run('sessionsAllSheet("dana")');
  s.run('sessionsAllSheet("eve")');
  s.run('sessionsAllSheet("%E0%A4%A")');
  const [one, many, bad] = s.run('sheets');
  assert.equal(one.title, 'להוציא את dana מכל המכשירים?');
  assert.equal(one.danger, true); assert.equal(one.submitLabel, 'צא מכל המכשירים');
  assert.equal(one.note, '<p>הסשן של <b>dana</b> ייסגר מיד, והמשתמש יצטרך להיכנס מחדש. הסיסמה לא משתנה.</p>');
  assert.equal(many.note, '<p>כל 3 הסשנים של <b>eve</b> ייסגרו מיד, והמשתמש יצטרך להיכנס מחדש. הסיסמה לא משתנה.</p>');
  assert.equal(bad.title, 'להוציא את %E0%A4%A מכל המכשירים?');
  const guest = setup({admin: false});
  guest.run('sessionsAllSheet("dana")');
  assert.equal(guest.run('sheets.length'), 0);
});

test('all devices for yourself: one, two or more of your sessions each have their own sentence, and the title is yours', () => {
  const sentence = (n) => {
    const s = setup();
    withList(s, Array.from({length: n}, (_, i) => S({sid: 's' + i, user: 'nadav'})));
    s.run('sessionsAllSheet("NADAV")');
    return s.run('sheets[0]');
  };
  assert.equal(sentence(1).title, 'לצאת מכל המכשירים שלך?');
  assert.equal(sentence(1).note, '<p>הסשן שלך ייסגר, כולל זה שאתה מחובר בו עכשיו. תועבר למסך הכניסה.</p>');
  assert.equal(sentence(2).note, '<p>שני הסשנים שלך ייסגרו, כולל זה שאתה מחובר בו עכשיו. תועבר למסך הכניסה.</p>');
  assert.equal(sentence(5).note, '<p>5 הסשנים שלך ייסגרו, כולל זה שאתה מחובר בו עכשיו. תועבר למסך הכניסה.</p>');
});

test('confirming "all devices": another user is revoked and the list re-read; yourself is revoked and sent to the login screen', async () => {
  const s = setup({fixtures: {'/sessions': [S()]}});
  withList(s, [S({sid: '1', user: 'dana'}), S({sid: '2', user: 'nadav'})]);
  s.run('sessionsAllSheet("dana")');
  await s.run('sheets[0]').onSubmit();
  assert.deepEqual(s.requests.map((r) => [r.method, r.url, r.body]), [['POST', '/sessions/revoke', {username: 'dana'}], ['GET', '/sessions', null]]);
  assert.deepEqual(JSON.parse(JSON.stringify(s.run('toasts'))), ['המשתמש נותק מכל המכשירים — נרשם ביומן']);
  assert.equal(s.run('loggedOut'), 0);
  const me = setup({fixtures: {'/sessions': [S()]}});
  withList(me, [S({sid: '2', user: 'nadav'})]);
  me.run('sessionsAllSheet("nadav")');
  await me.run('sheets[0]').onSubmit();
  assert.deepEqual(me.requests.map((r) => [r.method, r.url, r.body]), [['POST', '/sessions/revoke', {username: 'nadav'}]], 'no re-read: you are signed out');
  assert.equal(me.run('ME'), null);
  assert.equal(me.run('loggedOut'), 1);
  assert.deepEqual(JSON.parse(JSON.stringify(me.run('toasts'))), []);
});
