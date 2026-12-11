// #5177: console-core.js -- the shared HTTP, escaping, theme and double-click-guard helpers every console page stands on.
// busy_buttons_2840 and the theme / strip_tags tests cover the main path; this file pins the values and branches under them: which
// failures are "the server did not answer", how a secondary server's paths are routed, the error an API refusal carries, the
// server clock offset, every escaped character, the theme choices and what they store, and the busy-button bookkeeping.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const js = fs.readFileSync(path.resolve(__dirname, '../server/static/console-core.js'), 'utf8');
const J = (x) => JSON.parse(JSON.stringify(x));
const NOW = Date.UTC(2026, 11, 11, 12, 0, 0);

function setup({fetchImpl = null, button = null, store = {}, removeItem = true} = {}) {
  const calls = {fetch: [], toasts: [], login: 0, render: 0, puts: [], attrs: {}, listeners: [], timers: [], cleared: []};
  const toggle = button || {innerHTML: '', title: '', attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, addEventListener: (e, f) => calls.listeners.push([e, f])};
  class FixedDate extends Date {
    constructor(...a) { if (a.length === 0) super(NOW); else super(...a); }
    static now() { return NOW; }
  }
  const localStorage = {getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }};
  if (removeItem) localStorage.removeItem = (k) => { delete store[k]; };
  const ctx = vm.createContext({console, Promise, Error, TypeError, Object, Array, String, Number, Math, JSON, Map, Date: FixedDate, RegExp,
    encodeURIComponent, decodeURIComponent, Number, isFinite, localStorage,
    window: {event: null},
    document: {querySelector: (s) => (s === '#theme-toggle' ? toggle : null),
      documentElement: {setAttribute: (k, v) => { calls.attrs[k] = v; }}},
    fetch: fetchImpl || (async (url, options) => { calls.fetch.push([url, options]); return {status: 200, ok: true, headers: {get: () => null}, json: async () => ({ok: true})}; }),
    setTimeout: (fn, ms) => { calls.timers.push({fn, ms}); return calls.timers.length; }, clearTimeout: (id) => calls.cleared.push(id)});
  vm.runInContext(js, ctx);
  vm.runInContext('globalThis.uiIcon=(n)=>"<i "+n+">"; globalThis.ME=null; var current="x"; var showLogin=()=>{globalThis.__login=(globalThis.__login||0)+1;};'
    + 'var toast=(m)=>{(globalThis.__toasts=globalThis.__toasts||[]).push(m);}; var renderCurrent=()=>{globalThis.__render=(globalThis.__render||0)+1;};', ctx);
  return {ctx, calls, toggle, run: (s) => vm.runInContext(s, ctx), store};
}
const resp = (status, body, headers = {}) => ({status, ok: status >= 200 && status < 300, headers: {get: (k) => headers[k] ?? null}, json: async () => { if (body instanceof Error) throw body; return body; }});

test('fetch is passed through untouched on success', async () => {
  const t = setup();
  const r = await t.ctx.apiFetch('/u', {method: 'X'});
  assert.equal(r.status, 200);
  assert.deepEqual(J(t.calls.fetch), [['/u', {method: 'X'}]]);
});

test('"the server did not answer": a TypeError, AbortError, NetworkError or a known message become one named error with network=true', async () => {
  const mk = (name, message) => async () => { const e = new Error(message); e.name = name; throw e; };
  for (const [name, message] of [['TypeError', 'x'], ['AbortError', 'x'], ['NetworkError', 'x'], ['Error', 'Failed to fetch'], ['Error', 'NetworkError when attempting'],
    ['Error', 'Load failed'], ['Error', 'network request failed']]) {
    const t = setup({fetchImpl: mk(name, message)});
    await assert.rejects(t.ctx.apiFetch('/u'), (e) => e.message === 'השרת לא עונה — בדוק שהוא דלוק ונסה שוב' && e.network === true && e.status === undefined, `${name}/${message}`);
    assert.deepEqual(J(t.run('lastApiFailure')), {text: 'השרת לא עונה — בדוק שהוא דלוק ונסה שוב', at: NOW}, 'the failure is noted for the toast colour');
  }
});

test('any other failure is rethrown as it was, and does not mark an API failure', async () => {
  const boom = new Error('boom'); boom.name = 'RangeError';
  const t = setup({fetchImpl: async () => { throw boom; }});
  await assert.rejects(t.ctx.apiFetch('/u'), (e) => e === boom);
  assert.deepEqual(J(t.run('lastApiFailure')), {text: '', at: 0});
  const nul = setup({fetchImpl: async () => { throw null; }});
  await assert.rejects(nul.ctx.apiFetch('/u'), (e) => e === null);
  const odd = new Error('failed to fetch'); odd.name = 'Whatever';
  await assert.rejects(setup({fetchImpl: async () => { throw odd; }}).ctx.apiFetch('/u'), (e) => e.network === true, 'matched by message alone, in any case');
});

test('the URL of a request: the main server directly; a secondary server through its relay, except the paths that belong to the signed-in user', () => {
  const t = setup();
  assert.equal(t.run('consoleUrl("/images")'), '/api/console/images');
  t.run('SERVER_CTX="node 1/x"');
  assert.equal(t.run('consoleUrl("/images?a=1")'), "/api/console/storage-nodes/node%201%2Fx/console/images?a=1");
  assert.equal(t.run('consoleUrl("/images", true)'), '/api/console/images', 'primary=true goes to the main server');
  for (const p of ['/me', '/me/theme', '/login', '/logout', '/session', '/session/x', '/me?x=1'])
    assert.equal(t.run(`consoleUrl(${JSON.stringify(p)})`), '/api/console' + p, p);
  for (const p of ['/meters', '/me2', '/sessions', '/login-log', '/xme'])
    assert.match(t.run(`consoleUrl(${JSON.stringify(p)})`), /storage-nodes/, p);
  t.run('SERVER_CTX="it\'s"');
  assert.match(t.run('consoleUrl("/a")'), /node|storage-nodes\/it%27s\/console\/a/, 'a quote in the id is encoded too');
});

test('a read-only secondary server blocks file transfer and says why; the main server does not', () => {
  const t = setup();
  assert.equal(t.run('secondaryReadOnly()'), false);
  assert.deepEqual(J(t.run('lastApiFailure')), {text: '', at: 0});
  t.run('SERVER_CTX="n1"');
  assert.equal(t.run('secondaryReadOnly()'), true);
  assert.equal(t.run('lastApiFailure.text'), 'לא זמין על שרת המשנה מכאן — קבצים (העלאה/הורדה) אינם עוברים בערוץ בין השרתים');
});

test('an API call: JSON headers, same-origin cookies, caller options layered on top, and "primary" never reaches fetch', async () => {
  const t = setup();
  await t.ctx.api('/x', {method: 'POST', body: '{}', primary: true, headers: {A: 'b'}});
  const [url, o] = t.calls.fetch[0];
  assert.equal(url, '/api/console/x');
  assert.equal(o.credentials, 'same-origin');
  assert.equal(o.method, 'POST');
  assert.equal(o.primary, undefined);
  assert.deepEqual(J(o.headers), {A: 'b'}, 'the caller headers replace the default ones');
  await t.ctx.api('/y');
  assert.deepEqual(J(t.calls.fetch[1][1]), {headers: {'Content-Type': 'application/json'}, credentials: 'same-origin'});
});

test('401 shows the login screen and throws "not signed in"; success returns the JSON and notes the server clock', async () => {
  const t = setup({fetchImpl: async () => resp(401, {})});
  await assert.rejects(t.ctx.api('/x'), (e) => e.message === 'לא מחובר');
  assert.equal(t.run('globalThis.__login'), 1);
  const ok = setup({fetchImpl: async () => resp(200, {a: 1}, {Date: new Date(NOW + 5000).toUTCString()})});
  assert.deepEqual(J(await ok.ctx.api('/x')), {a: 1});
  assert.equal(ok.run('SERVER_CLOCK_OFFSET'), 5000);
});

test('a refusal carries its status and code, and its message is message_he, else detail, else "error N"; the body being unreadable is fine', async () => {
  const err = async (r) => { const t = setup({fetchImpl: async () => r}); try { await t.ctx.api('/x'); } catch (e) { return [e, t]; } };
  let [e, t] = await err(resp(409, {message_he: 'עברית', detail: 'english', code: 'update_busy'}));
  assert.deepEqual([e.message, e.status, e.code], ['עברית', 409, 'update_busy']);
  assert.deepEqual(J(t.run('lastApiFailure')), {text: 'עברית', at: NOW});
  [e] = await err(resp(403, {detail: 'אסור'}));
  assert.deepEqual([e.message, e.status, e.code], ['אסור', 403, undefined]);
  [e] = await err(resp(500, {}));
  assert.deepEqual([e.message, e.status], ['שגיאה 500', 500]);
  [e] = await err(resp(502, new Error('not json')));
  assert.deepEqual([e.message, e.status], ['שגיאה 502', 502]);
  assert.equal((await err(resp(404, null)))[0].message, 'שגיאה 404');
});

test('the server clock: the Date header sets an offset from the browser clock; a missing or bad header keeps the old one', () => {
  const t = setup();
  assert.equal(t.run('serverNow()'), NOW, 'no offset yet: the browser clock');
  t.run(`noteServerClock({headers:{get:()=> ${JSON.stringify(new Date(NOW - 3000).toUTCString())}}})`);
  assert.equal(t.run('SERVER_CLOCK_OFFSET'), -3000);
  assert.equal(t.run('serverNow()'), NOW - 3000);
  t.run('noteServerClock({headers:{get:()=>"garbage"}})');
  t.run('noteServerClock({headers:{get:()=>null}})');
  t.run('noteServerClock({})');
  t.run('noteServerClock(null)');
  assert.equal(t.run('SERVER_CLOCK_OFFSET'), -3000);
  t.run('SERVER_CLOCK_OFFSET=0');
  assert.equal(t.run('serverNow()'), NOW);
});

test('post, put and delete: the method, a JSON body ("{}" when none), and nothing for delete', async () => {
  const t = setup();
  await t.run("post('/a', {x: 1})"); await t.run("post('/b')"); await t.run("put('/c', {y: 2})"); await t.run("put('/d')"); await t.run("del('/e')");
  assert.deepEqual(t.calls.fetch.map(([u, o]) => [u, o.method, o.body]),
    [['/api/console/a', 'POST', '{"x":1}'], ['/api/console/b', 'POST', '{}'], ['/api/console/c', 'PUT', '{"y":2}'], ['/api/console/d', 'PUT', '{}'], ['/api/console/e', 'DELETE', undefined]]);
});

test('escaping covers all six characters, turns null and undefined into nothing, and keeps numbers and Hebrew', () => {
  const t = setup();
  assert.equal(t.run('esc(`&<>"\'\\``)'), '&amp;&lt;&gt;&quot;&#39;&#96;');
  assert.equal(t.run('esc(null)'), '');
  assert.equal(t.run('esc(undefined)'), '');
  assert.equal(t.run('esc(0)'), '0');
  assert.equal(t.run('esc(false)'), 'false');
  assert.equal(t.run('esc("שלום a&b")'), 'שלום a&amp;b');
});

test('stripping tags drops each tag up to its own ">", leaves no "<" behind and tolerates a missing value or an open tag', () => {
  const t = setup();
  assert.equal(t.run('stripTags("a<b>c</b>d")'), 'acd');
  assert.equal(t.run('stripTags("<<b>script>")'), 'script>');
  assert.equal(t.run('stripTags("x<unclosed")'), 'x');
  assert.equal(t.run('stripTags(null)'), '');
  assert.equal(t.run('stripTags(undefined)'), '');
  assert.equal(t.run('stripTags(12)'), '12');
  assert.equal(t.run('stripTags("a > b &#39; שלום")'), 'a > b &#39; שלום');
});

test('ids: a quote is escaped on top of the URL encoding, and jsStr wraps it so the page code gets the original value back', () => {
  const t = setup();
  assert.equal(t.run('encodeId("a b\'c/d")'), 'a%20b%27c%2Fd');
  assert.equal(t.run('jsStr("it\'s")'), "decodeURIComponent('it%27s')");
  assert.equal(t.run('jsStr(null)'), "decodeURIComponent('')");
  assert.equal(t.run('jsStr(undefined)'), "decodeURIComponent('')");
  assert.equal(t.run('jsStr(0)'), "decodeURIComponent('0')");
  assert.equal(t.run('eval(jsStr("a/b \'c\' שלום"))'), "a/b 'c' שלום");
});

test('the theme: dark only when dark was chosen; auto and anything else is light', () => {
  const t = setup();
  assert.equal(t.run('currentTheme()'), 'light');
  t.run('themePref="dark"'); assert.equal(t.run('currentTheme()'), 'dark');
  t.run('themePref="light"'); assert.equal(t.run('currentTheme()'), 'light');
  t.run('themePref="weird"'); assert.equal(t.run('currentTheme()'), 'light');
});

test('painting the theme sets the page attribute and the header button: its icon, title and accessible name say what a click does', () => {
  const t = setup();
  const button = t.toggle;
  t.run('themePref="dark"; paintTheme()');
  assert.equal(t.calls.attrs['data-theme'], 'dark');
  assert.equal(button.innerHTML, '<i sun>');
  assert.equal(button.title, 'מעבר למצב בהיר');
  assert.equal(button.attrs['aria-label'], 'מעבר למצב בהיר');
  t.run('themePref="auto"; paintTheme()');
  assert.equal(t.calls.attrs['data-theme'], 'light');
  assert.equal(button.innerHTML, '<i moon>');
  assert.equal(button.title, 'מעבר למצב כהה');
  assert.equal(button.attrs['aria-label'], 'מעבר למצב כהה');
  t.ctx.document.querySelector = () => null;
  t.run('themePref="dark"; paintTheme()');
  assert.equal(t.calls.attrs['data-theme'], 'dark', 'no button: only the attribute');
});

test('applying a choice: only "dark" and "light" are kept (and cached); anything else is auto, which clears the cache', () => {
  const t = setup({store: {'imagesrv-theme': 'dark'}});
  t.run('applyTheme("light")');
  assert.equal(t.run('themePref'), 'light'); assert.equal(t.store['imagesrv-theme'], 'light');
  t.run('applyTheme("dark")');
  assert.equal(t.run('themePref'), 'dark'); assert.equal(t.store['imagesrv-theme'], 'dark');
  t.run('applyTheme("sepia")');
  assert.equal(t.run('themePref'), 'auto'); assert.equal('imagesrv-theme' in t.store, false);
  assert.equal(t.calls.attrs['data-theme'], 'light');
  t.run('applyTheme(undefined)');
  assert.equal(t.run('themePref'), 'auto');
  const noRemove = setup({removeItem: false, store: {'imagesrv-theme': 'dark'}});
  noRemove.run('applyTheme("auto")');
  assert.equal(noRemove.store['imagesrv-theme'], 'dark', 'a storage without removeItem is left alone, not crashed on');
});

test('the theme the server stores for the user is applied; no user or an unknown value is auto', () => {
  const t = setup();
  t.run('applyServerTheme({theme:"dark"})'); assert.equal(t.run('themePref'), 'dark');
  t.run('applyServerTheme({theme:"light"})'); assert.equal(t.run('themePref'), 'light');
  t.run('applyServerTheme({theme:"x"})'); assert.equal(t.run('themePref'), 'auto');
  t.run('applyServerTheme(null)'); assert.equal(t.run('themePref'), 'auto');
  t.run('applyServerTheme({})'); assert.equal(t.run('themePref'), 'auto');
});

test('choosing a theme in the account card: an invalid choice is ignored; without a user nothing is sent; with one it is saved on the server', async () => {
  const puts = [];
  const t = setup({fetchImpl: async (u, o) => { puts.push([u, o.method, o.body]); return resp(200, {}); }});
  assert.equal(t.run('setThemePref("rainbow")'), undefined);
  assert.equal(t.run('themePref'), 'auto', 'not applied');
  assert.equal(t.run('setThemePref("dark")'), undefined, 'no user: applied locally only');
  assert.equal(t.run('themePref'), 'dark');
  assert.equal(puts.length, 0);
  t.run('ME={name:"n"}; current="settings"');
  await t.run('setThemePref("light")');
  assert.equal(t.run('ME.theme'), 'light');
  assert.deepEqual(puts, [['/api/console/me/theme', 'PUT', '{"theme":"light"}']]);
  assert.equal(t.run('globalThis.__render||0'), 0);
  t.run('current="account"');
  await t.run('setThemePref("dark")');
  assert.equal(t.run('__render'), 1, 'the account card redraws itself');
  const bad = setup({fetchImpl: async () => resp(500, {detail: 'נפל'})});
  bad.run('ME={}');
  await bad.run('setThemePref("dark")');
  assert.deepEqual(J(bad.run('__toasts')), ['נפל']);
});

test('the header toggle flips what is shown (auto counts as light), keeps it, and saves it for a signed-in user', async () => {
  const puts = [];
  const t = setup({fetchImpl: async (u, o) => { puts.push([u, o.body]); return resp(200, {}); }});
  assert.equal(t.run('toggleTheme()'), undefined);
  assert.equal(t.run('themePref'), 'dark', 'from auto (light) to dark');
  assert.equal(puts.length, 0);
  t.run('ME={}');
  await t.run('toggleTheme()');
  assert.equal(t.run('themePref'), 'light');
  assert.equal(t.run('ME.theme'), 'light');
  assert.deepEqual(puts, [['/api/console/me/theme', '{"theme":"light"}']]);
  assert.deepEqual(t.calls.listeners.map((x) => x[0]), ['click']);
  assert.equal(t.calls.listeners[0][1], t.run('toggleTheme'));
  const bad = setup({fetchImpl: async () => resp(500, {detail: 'נפל'})});
  bad.run('ME={}');
  await bad.run('toggleTheme()');
  assert.deepEqual(J(bad.run('__toasts')), ['נפל']);
});

const btn = () => ({disabled: false, textContent: 'שמור', attrs: {}, cls: new Set(), setAttribute(k, v) { this.attrs[k] = v; }, removeAttribute(k) { delete this.attrs[k]; },
  classList: {add: (c) => btn.last.cls.add(c), remove: (c) => btn.last.cls.delete(c)}});
const mkBtn = () => { const b = btn(); btn.last = b; return b; };
const gate = () => { let go; const p = new Promise((r) => { go = r; }); return {p, go}; };
const settle = () => new Promise((r) => setImmediate(r));

test('a busy button: disabled, aria-busy and the busy class while it runs, all restored after; a button that was disabled stays disabled', async () => {
  const t = setup();
  const b = mkBtn(); const g = gate();
  const run = t.ctx.withBusy(b, () => g.p);
  assert.equal(b.disabled, true); assert.equal(b.attrs['aria-busy'], 'true'); assert.equal(b.cls.has('busy'), true);
  assert.equal(t.run('BUSY_RUNNING.size'), 1);
  g.go('done');
  assert.equal(await run, 'done');
  assert.equal(b.disabled, false); assert.equal('aria-busy' in b.attrs, false); assert.equal(b.cls.has('busy'), false);
  assert.equal(t.run('BUSY_RUNNING.size'), 0);
  const was = mkBtn(); was.disabled = true;
  await t.ctx.withBusy(was, async () => 1);
  assert.equal(was.disabled, true, 'restored to what it was');
});

test('a second click on the same button while it runs gets the same promise and does not run the action again', async () => {
  const t = setup();
  const b = mkBtn(); const g = gate(); let runs = 0;
  const a = t.ctx.withBusy(b, () => { runs += 1; return g.p; });
  const again = t.ctx.withBusy(b, () => { runs += 1; return g.p; });
  assert.equal(again, a);
  assert.equal(runs, 1);
  g.go(1); await a;
  await t.ctx.withBusy(b, async () => { runs += 1; });
  assert.equal(runs, 2, 'after it finished a new click runs');
});

test('a key shared by two buttons blocks the second; a different key does not; no key and no button still runs', async () => {
  const t = setup();
  const g = gate(); let runs = 0;
  const a = t.ctx.withBusy(mkBtn(), () => { runs += 1; return g.p; }, {key: 'k'});
  const b = t.ctx.withBusy(mkBtn(), () => { runs += 1; return g.p; }, {key: 'k'});
  const c = t.ctx.withBusy(mkBtn(), () => { runs += 1; return g.p; }, {key: 'other'});
  assert.equal(b, a); assert.notEqual(c, a);
  assert.equal(runs, 2);
  g.go(); await a; await c;
  let n = 0;
  const x = t.ctx.withBusy(null, async () => { n += 1; }, {key: null});
  const y = t.ctx.withBusy(null, async () => { n += 1; }, {key: null});
  await x; await y;
  assert.equal(n, 2, 'a null key is never deduplicated');
  assert.equal(t.run('BUSY_RUNNING.size'), 0);
});

test('a failing action still frees the button and the key, and the error reaches the caller', async () => {
  const t = setup();
  const b = mkBtn();
  await assert.rejects(t.ctx.withBusy(b, async () => { throw new Error('נפל'); }), /נפל/);
  assert.equal(b.disabled, false); assert.equal(b.cls.has('busy'), false);
  assert.equal(t.run('BUSY_RUNNING.size'), 0);
});

test('a long action relabels the button after the delay (5 seconds unless told) and puts the text back; the timer is cleared', async () => {
  const t = setup();
  const b = mkBtn(); const g = gate();
  const run = t.ctx.withBusy(b, () => g.p, {label: 'עדיין עובד…'});
  assert.equal(t.calls.timers[0].ms, 5000);
  t.calls.timers[0].fn();
  assert.equal(b.textContent, 'עדיין עובד…');
  g.go(); await run;
  assert.equal(b.textContent, 'שמור');
  assert.deepEqual(t.calls.cleared, [1]);
  const b2 = mkBtn(); const g2 = gate();
  const r2 = t.ctx.withBusy(b2, () => g2.p, {label: 'x', after: 12});
  assert.equal(t.calls.timers[1].ms, 12000);
  g2.go(); await r2;
  t.calls.timers[1].fn();
  assert.equal(b2.textContent, 'שמור', 'a late timer does nothing once the action is over');
  const b3 = mkBtn();
  await t.ctx.withBusy(b3, async () => 1);
  assert.equal(t.calls.timers.length, 2, 'no label, no timer');
});

test('a button that is already busy (a nested guard) is only locked by the outer one: the inner finish does not release it', async () => {
  const t = setup();
  const b = mkBtn(); const outer = gate(); const inner = gate();
  const o = t.ctx.withBusy(b, () => { const i = t.ctx.withBusy(b, () => inner.p, {key: 'inner'}); return Promise.all([i, outer.p]); });
  assert.equal(b.disabled, true);
  inner.go(); await settle();
  assert.equal(b.disabled, true, 'the outer action is still running');
  assert.equal(b.cls.has('busy'), true);
  outer.go(); await o;
  assert.equal(b.disabled, false);
});

test('the clicked button comes from a click event on an element only; Enter in a field and a failing event lookup give none', () => {
  const t = setup();
  const el = {nodeType: 1};
  t.ctx.window.event = {type: 'click', currentTarget: el};
  assert.equal(t.run('clickedButton()'), el);
  t.ctx.window.event = {type: 'keydown', currentTarget: el};
  assert.equal(t.run('clickedButton()'), null);
  t.ctx.window.event = {type: 'click', currentTarget: {nodeType: 3}};
  assert.equal(t.run('clickedButton()'), null);
  t.ctx.window.event = null;
  assert.equal(t.run('clickedButton()'), null);
  Object.defineProperty(t.ctx.window, 'event', {get() { throw new Error('x'); }, configurable: true});
  assert.equal(t.run('clickedButton()'), null);
});

test('a guarded function: the key is its name plus its arguments, so two machines run side by side and a double click on one is swallowed', async () => {
  const t = setup();
  const g = gate(); const seen = [];
  const f = t.ctx.guarded('act', function (...a) { seen.push([this === undefined ? 'u' : typeof this, ...a]); return g.p; });
  const p1 = f('m1', 2); const p1b = f('m1', 2); const p2 = f('m2', 2);
  assert.equal(p1b, p1); assert.notEqual(p2, p1);
  assert.equal(seen.length, 2);
  assert.deepEqual([...t.run('BUSY_RUNNING.keys()')].sort(), ['act|m1|2', 'act|m2|2']);
  g.go(); await p1; await p2;
  const h = t.ctx.guarded('only', async () => 1, {key: 'custom'});
  const p = h(); assert.deepEqual([...t.run('BUSY_RUNNING.keys()')], ['custom'], 'options override the key'); await p;
});

test('survivors of the first scan: the relay is the default for a secondary server, the button keeps the text the action gave it, a sync re-entry gets "true", and a second use locks the button again', async () => {
  const t = setup();
  t.run('SERVER_CTX="n1"');
  await t.ctx.api('/images');
  assert.match(t.calls.fetch[0][0], /storage-nodes\/n1\/console\/images/, 'without "primary" a secondary context goes through the relay');
  const b = mkBtn(); const g = gate();
  const run = t.ctx.withBusy(b, () => { b.textContent = 'נשמר'; return g.p; });
  g.go(); await run;
  assert.equal(b.textContent, 'נשמר', 'a text the action set is not rolled back');
  let inner;
  const g2 = gate();
  const r2 = t.ctx.withBusy(mkBtn(), () => { inner = t.ctx.withBusy(null, async () => 1, {key: 'same'}); return g2.p; }, {key: 'same'});
  assert.equal(inner, true, 'a same-key call made while the action starts is turned away');
  g2.go(); await r2;
  const again = mkBtn(); const g3 = gate();
  const first = t.ctx.withBusy(again, () => g3.p); g3.go(); await first;
  const g4 = gate();
  const second = t.ctx.withBusy(again, () => g4.p);
  assert.equal(again.disabled, true, 'the second use locks the same button again');
  assert.equal(again.attrs['aria-busy'], 'true');
  g4.go(); await second;
  assert.equal(again.disabled, false);
});
