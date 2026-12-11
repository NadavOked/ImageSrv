// #5177: welcome.js -- "first steps" and "what's new". The existing welcome_3039.test.cjs covers the main path; this file
// pins every branch it leaves open: who may see the window, what each write path sends, which toggles are skipped,
// how a failed write is reported, what the closer does, and what boot / reopen do on an empty or failing answer.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const js = fs.readFileSync(path.resolve(__dirname, '../server/static/welcome.js'), 'utf8');
const plain = (x) => JSON.parse(JSON.stringify(x));

function ctx({admin = true, secondary = null, view = null, failOn = null, secondaries = false, noIsAdmin = false, sheetEl = null,
  noDocument = false, noLoad = false} = {}) {
  const calls = {posts: [], sheets: [], toasts: [], monitor: [], pages: [], tabs: [], gets: [], reloads: 0, order: []};
  const env = {
    calls, SERVER_CTX: secondary, Object, Array, JSON, Promise, encodeURIComponent, Error,
    esc: (s) => String(s).replace(/[&<>"]/g, (x) => `&#${x.charCodeAt(0)};`),
    toast: (m) => calls.toasts.push(m), sheet: (o) => calls.sheets.push(o),
    api: async (url) => { calls.gets.push(url); calls.order.push('api'); if (view instanceof Error) throw view; return view; },
    post: async (url, body) => {
      calls.posts.push([url, body]); calls.order.push('post:' + url);
      if (failOn && JSON.stringify(body).includes(failOn)) throw new Error('השרת סירב');
      return {};
    },
    monitorToggle: (want) => calls.monitor.push(want), selectPageById: (id) => calls.pages.push(id),
    activateTab: (i) => calls.tabs.push(i), settingsSecondariesAllowed: () => secondaries,
  };
  if (!noIsAdmin) env.isAdmin = () => admin;
  if (!noLoad) env.loadSettingsData = () => { calls.reloads += 1; };
  if (!noDocument) env.document = {getElementById: (id) => (id === 'sheet' ? sheetEl : null)};
  const c = vm.createContext(env);
  vm.runInContext(js, c);
  return c;
}
const el = () => { const cls = new Set(); return {classList: {add: (c) => cls.add(c)}, has: (c) => cls.has(c)}; };
const item = (key, over = {}) => ({key, label: 'L-' + key, text: 'T-' + key, how: 'settings:' + key, on: false, ...over});

test('only an admin on the main server may see the window; no isAdmin at all means no window', () => {
  assert.equal(ctx().welcomeAllowed(), true);
  assert.equal(ctx({admin: false}).welcomeAllowed(), false);
  assert.equal(ctx({secondary: {name: 'sec'}}).welcomeAllowed(), false);
  assert.equal(ctx({noIsAdmin: true}).welcomeAllowed(), false);
});

test('a settings switch writes "true"/"false" strings to POST /settings under its own key and returns no error', async () => {
  const c = ctx();
  assert.equal(await c.welcomeWrite('settings:cloner_beep', true), '');
  assert.equal(await c.welcomeWrite('settings:cloner_beep', false), '');
  assert.deepEqual(plain(c.calls.posts), [['/settings', {cloner_beep: 'true'}], ['/settings', {cloner_beep: 'false'}]]);
});

test('the backup switch writes a boolean to POST /backup-policy', async () => {
  const c = ctx();
  assert.equal(await c.welcomeWrite('backup', true), '');
  assert.equal(await c.welcomeWrite('backup', false), '');
  assert.deepEqual(plain(c.calls.posts), [['/backup-policy', {enabled: true}], ['/backup-policy', {enabled: false}]]);
});

test('an unknown path writes nothing and names itself; a server refusal comes back as its message, never thrown', async () => {
  const c = ctx({failOn: 'refuse_me'});
  assert.equal(await c.welcomeWrite('elsewhere', true), 'נתיב לא מוכר: elsewhere');
  assert.equal(await c.welcomeWrite('monitor', true), 'נתיב לא מוכר: monitor', 'monitor has its own confirmation window');
  assert.deepEqual(c.calls.posts, []);
  assert.equal(await c.welcomeWrite('settings:refuse_me', true), 'השרת סירב');
});

test('the sheet gets the class welcome-win once, only when it is open; a missing sheet or document is fine', () => {
  const sheetEl = el();
  ctx({sheetEl}).welcomeStyle();
  assert.equal(sheetEl.has('welcome-win'), true);
  ctx({sheetEl: null}).welcomeStyle();
  ctx({noDocument: true}).welcomeStyle();
});

test('a field is a checkbox with the real state; the help text carries why a disabled one is disabled', () => {
  const c = ctx();
  assert.deepEqual(plain(c.welcomeItemField({label: 'A', text: 'x', on: true}, 'w-a')),
    {id: 'w-a', type: 'checkbox', label: 'A', value: true, disabled: false, help: 'x'});
  assert.deepEqual(plain(c.welcomeItemField({label: 'B', text: 'x', on: 0, disabled: 1, disabled_he: 'כי לא'}, 'w-b')),
    {id: 'w-b', type: 'checkbox', label: 'B', value: false, disabled: true, help: 'x כי לא'});
});

test('first steps: the window is registered as open and a view without items still opens, empty', () => {
  const c = ctx();
  c.welcomeShow({mode: 'first_steps'});
  assert.equal(vm.runInContext('WELCOME.open', c), true);
  assert.deepEqual(plain(c.calls.sheets[0].fields), []);
});

test('first steps apply: writes only what changed, skips disabled rows, reports the failed ones and keeps the window open', async () => {
  const c = ctx({failOn: 'bad_one'});
  c.welcomeShow({mode: 'first_steps', items: [
    item('a', {on: false}), item('bad_one', {label: 'רע', on: false}), item('same', {on: true}),
    item('off', {on: false, disabled: true}), {key: 'backup', label: 'גיבוי', text: 't', how: 'backup', on: true}]});
  const s = c.calls.sheets[0];
  await assert.rejects(s.onSubmit({'w-a': true, 'w-bad_one': true, 'w-same': true, 'w-off': true, 'w-backup': false}),
    (e) => e.message === 'לא נשמרו: רע: השרת סירב');
  assert.deepEqual(plain(c.calls.posts), [['/settings', {a: 'true'}], ['/settings', {bad_one: 'true'}], ['/backup-policy', {enabled: false}]]);
  assert.equal(vm.runInContext('WELCOME.open', c), true, 'a failure leaves the window open');
  assert.deepEqual(c.calls.toasts, [], 'no success toast on failure');
  assert.equal(c.calls.reloads, 0);
});

test('first steps apply: several failures are joined with a middle dot', async () => {
  const c = ctx({failOn: 'bad'});
  c.welcomeShow({mode: 'first_steps', items: [item('bad1', {label: 'א'}), item('bad2', {label: 'ב'})]});
  await assert.rejects(c.calls.sheets[0].onSubmit({'w-bad1': true, 'w-bad2': true}), (e) => e.message === 'לא נשמרו: א: השרת סירב · ב: השרת סירב');
});

test('first steps apply: success toasts, reloads the settings, and the closer runs monitor and mail after the window closes', async () => {
  const c = ctx();
  c.welcomeShow({mode: 'first_steps', items: [
    {key: 'monitor', label: 'מוניטור', text: 't', how: 'monitor', on: false},
    item('mail', {on: false}), item('learning', {on: true})]});
  const after = await c.calls.sheets[0].onSubmit({'w-monitor': true, 'w-mail': true, 'w-learning': false});
  assert.deepEqual(plain(c.calls.posts), [['/settings', {mail: 'true'}], ['/settings', {learning: 'false'}]]);
  assert.deepEqual(c.calls.toasts, ['הבחירות נשמרו ונרשמו ביומן']);
  assert.equal(c.calls.reloads, 1);
  assert.deepEqual(c.calls.monitor, [], 'not before the window closes');
  assert.deepEqual(c.calls.pages, []);
  after();
  assert.equal(vm.runInContext('WELCOME.open', c), false);
  assert.deepEqual(c.calls.monitor, [true]);
  assert.deepEqual(c.calls.pages, ['settings'], 'mail turned on opens the mail settings, in that order after monitor');
});

test('first steps apply: turning mail OFF opens nothing, and a monitor switched off is passed as false', async () => {
  const c = ctx();
  c.welcomeShow({mode: 'first_steps', items: [
    {key: 'monitor', label: 'מוניטור', text: 't', how: 'monitor', on: true}, item('mail', {on: true})]});
  const after = await c.calls.sheets[0].onSubmit({'w-monitor': false, 'w-mail': false});
  after();
  assert.deepEqual(c.calls.monitor, [false]);
  assert.deepEqual(c.calls.pages, []);
});

test('first steps apply: a missing loadSettingsData does not break the save', async () => {
  const c = ctx({noLoad: true});
  c.welcomeShow({mode: 'first_steps', items: [item('a')]});
  const after = await c.calls.sheets[0].onSubmit({'w-a': true});
  assert.equal(typeof after, 'function');
});

test('the mail settings open on tab 2, or tab 3 when the secondaries tab is there', () => {
  const a = ctx(); a.welcomeOpenMailSettings();
  assert.deepEqual([a.calls.pages, a.calls.tabs], [['settings'], [2]]);
  const b = ctx({secondaries: true}); b.welcomeOpenMailSettings();
  assert.deepEqual(b.calls.tabs, [3]);
});

const NEWS = {mode: 'whats_new', version: '0.103.0', whatsnew: {version: '0.104.1', sections: [
  {title: 'חדש', text: 'הקדמה', items: [
    {label: 'מתג', text: 'הסבר', setting: 'sw_one', on: true},
    {label: 'כתבה', text: 'סתם טקסט <b>'},
    {label: 'בלי טקסט'}]},
  {title: 'עוד', items: [{label: 'מתג2', text: '', setting: 'sw_two', on: false}]}]}};

test('what is new: sections, an escaped paragraph, switches only for items with a setting, plain text for the rest', () => {
  const c = ctx(); c.welcomeShow(NEWS);
  const s = c.calls.sheets[0];
  assert.equal(s.title, 'מה חדש בגרסה 0.104.1');
  assert.deepEqual(plain(s.fields.map((f) => f.type)), ['section', 'html', 'checkbox', 'html', 'html', 'section', 'checkbox']);
  assert.equal(s.fields[0].label, 'חדש');
  assert.equal(s.fields[1].html, '<p class="n-help">הקדמה</p>');
  assert.deepEqual(plain(s.fields[2]), {id: 'n-0-0', type: 'checkbox', label: 'מתג', value: true, help: 'הסבר'});
  assert.equal(s.fields[3].html, '<div class="n-f"><strong>כתבה</strong><div class="n-help">סתם טקסט &#60;b&#62;</div></div>');
  assert.equal(s.fields[4].html, '<div class="n-f"><strong>בלי טקסט</strong></div>', 'no empty help block');
  assert.equal(s.fields[6].id, 'n-1-0');
  assert.equal(s.submitLabel, 'החל את הבחירות'); assert.equal(s.cancelLabel, 'סגור');
  assert.equal(s.hint, 'אפשר לפתוח שוב: עזרה, מה חדש');
  assert.equal(s.size, 'narrow');
  assert.equal(vm.runInContext('WELCOME.open', c), true);
});

test('what is new: the title falls back to the view version, then to nothing; with no switches the buttons say close', () => {
  const a = ctx(); a.welcomeShow({mode: 'whats_new', version: '0.9.0', whatsnew: {sections: [{title: 't', items: [{label: 'x', text: 'y'}]}]}});
  assert.equal(a.calls.sheets[0].title, 'מה חדש בגרסה 0.9.0');
  assert.equal(a.calls.sheets[0].submitLabel, 'סגור'); assert.equal(a.calls.sheets[0].cancelLabel, 'ביטול');
  const b = ctx(); b.welcomeShow({mode: 'whats_new'});
  assert.equal(b.calls.sheets[0].title, 'מה חדש בגרסה', 'trimmed');
  assert.deepEqual(plain(b.calls.sheets[0].fields), []);
});

test('what is new apply: writes only the switches that changed, reports failures, toasts only when there were switches', async () => {
  const c = ctx(); c.welcomeShow(NEWS);
  const after = await c.calls.sheets[0].onSubmit({'n-0-0': false, 'n-1-0': true});
  assert.deepEqual(plain(c.calls.posts), [['/settings', {sw_one: 'false'}], ['/settings', {sw_two: 'true'}]]);
  assert.deepEqual(c.calls.toasts, ['הבחירות נשמרו ונרשמו ביומן']);
  after();
  assert.equal(vm.runInContext('WELCOME.open', c), false);
  const d = ctx(); d.welcomeShow(NEWS);
  await d.calls.sheets[0].onSubmit({'n-0-0': true, 'n-1-0': false});
  assert.deepEqual(d.calls.posts, [], 'unchanged switches are not written');
  assert.deepEqual(d.calls.toasts, ['הבחירות נשמרו ונרשמו ביומן'], 'toast even when nothing changed, because the window had switches');
  const e = ctx(); e.welcomeShow({mode: 'whats_new', whatsnew: {sections: [{title: 't', items: [{label: 'x', text: 'y'}]}]}});
  await e.calls.sheets[0].onSubmit({});
  assert.deepEqual(e.calls.toasts, [], 'no switches, no toast');
});

test('what is new apply: a failed switch is named and the window stays open', async () => {
  const c = ctx({failOn: 'sw_one'}); c.welcomeShow(NEWS);
  await assert.rejects(c.calls.sheets[0].onSubmit({'n-0-0': false, 'n-1-0': true}), (e) => e.message === 'לא נשמרו: מתג: השרת סירב');
  assert.deepEqual(plain(c.calls.posts), [['/settings', {sw_one: 'false'}], ['/settings', {sw_two: 'true'}]], 'the second still went through');
  assert.equal(vm.runInContext('WELCOME.open', c), true);
});

test('welcomeShow opens nothing for an empty view or an unknown mode', () => {
  const c = ctx();
  c.welcomeShow(null); c.welcomeShow({}); c.welcomeShow({mode: 'other'});
  assert.deepEqual(c.calls.sheets, []);
});

test('boot: not allowed or already open asks the server nothing', async () => {
  const a = ctx({admin: false, view: {mode: 'first_steps', items: []}}); await a.welcomeBoot();
  const b = ctx({view: {mode: 'first_steps', items: []}}); vm.runInContext('WELCOME.open = true', b); await b.welcomeBoot();
  assert.deepEqual([a.calls.gets, b.calls.gets, a.calls.sheets, b.calls.sheets], [[], [], [], []]);
});

test('boot: an empty answer shows nothing and records nothing', async () => {
  for (const view of [null, {}, {mode: ''}]) {
    const c = ctx({view}); await c.welcomeBoot();
    assert.deepEqual(c.calls.gets, ['/welcome']);
    assert.deepEqual(c.calls.posts, []);
    assert.deepEqual(c.calls.sheets, []);
  }
});

test('boot: the window is recorded as seen BEFORE it is shown, with its own mode', async () => {
  const c = ctx({view: {mode: 'whats_new', version: '1', whatsnew: {sections: []}}});
  await c.welcomeBoot();
  assert.deepEqual(plain(c.calls.posts), [['/welcome/seen', {mode: 'whats_new'}]]);
  assert.equal(c.calls.sheets.length, 1);
  assert.deepEqual(c.calls.order, ['api', 'post:/welcome/seen']);
});

test('boot: a failing read or a failing seen-mark is swallowed and no window opens on a failed mark', async () => {
  const a = ctx({view: new Error('down')}); await a.welcomeBoot();
  assert.deepEqual(a.calls.sheets, []);
  const b = ctx({view: {mode: 'first_steps', items: []}, failOn: 'first_steps'}); await b.welcomeBoot();
  assert.deepEqual(b.calls.sheets, [], 'if the server could not record it, the window is not shown (it would show every time)');
});

test('reopen: asks for the given mode (encoded), shows it, and does nothing for a non-admin', async () => {
  const c = ctx({view: {mode: 'first_steps', items: []}});
  await c.welcomeReopen('first steps/1');
  assert.deepEqual(c.calls.gets, ['/welcome?mode=first%20steps%2F1']);
  assert.equal(c.calls.sheets.length, 1);
  assert.deepEqual(c.calls.posts, [], 'a reopen is not a new "seen"');
  const d = ctx({admin: false, view: {mode: 'first_steps', items: []}}); await d.welcomeReopen('x');
  assert.deepEqual([d.calls.gets, d.calls.sheets], [[], []]);
});

test('reopen: a failure is shown to the person, not swallowed', async () => {
  const c = ctx({view: new Error('השרת לא עונה')});
  await c.welcomeReopen('whats_new');
  assert.deepEqual(c.calls.toasts, ['השרת לא עונה']);
});

test('opening either window marks the open sheet as the welcome window (after the sheet exists)', () => {
  const first = el(), news = el();
  ctx({sheetEl: first}).welcomeFirstSteps({items: [item('a')]});
  assert.equal(first.has('welcome-win'), true, 'first steps');
  ctx({sheetEl: news}).welcomeWhatsNew({version: '0.9.0', whatsnew: {sections: []}});
  assert.equal(news.has('welcome-win'), true, 'what is new');
});
