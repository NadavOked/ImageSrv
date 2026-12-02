// #3039 (נדב 01/12, מוקאפ 4): חלון "צעדים ראשונים" / "מה חדש". welcome.js ב-vm מול מסגרת מזערית.
// כל מתג כותב דרך הנתיב הקיים של אותה הגדרה; "דלג" לא כותב דבר; הכישלון של מתג אחד לא עוצר את השאר.
const {consoleJs: readConsoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const js = fs.readFileSync(path.resolve(__dirname, '../server/static/welcome.js'), 'utf8');
const consoleJs = readConsoleJs();
const index = fs.readFileSync(path.resolve(__dirname, '../server/static/index.html'), 'utf8');

const plain = (x) => JSON.parse(JSON.stringify(x));

function ctx({admin = true, secondary = null, view = null, failOn = null, secondaries = false} = {}) {
  const calls = {posts: [], sheets: [], toasts: [], monitor: [], pages: [], tabs: [], gets: [], reloads: 0};
  const c = vm.createContext({
    calls, SERVER_CTX: secondary, Object, Array, JSON, Promise, encodeURIComponent, Error,
    esc: (s) => String(s).replace(/[&<>"]/g, (x) => `&#${x.charCodeAt(0)};`),
    isAdmin: () => admin, toast: (m) => calls.toasts.push(m), sheet: (o) => calls.sheets.push(o),
    api: async (url) => { calls.gets.push(url); if (view instanceof Error) throw view; return view; },
    post: async (url, body) => {
      calls.posts.push([url, body]);
      if (failOn && JSON.stringify(body).includes(failOn)) throw new Error('השרת סירב');
      return {};
    },
    monitorToggle: (want) => calls.monitor.push(want), selectPageById: (id) => calls.pages.push(id),
    activateTab: (i) => calls.tabs.push(i), settingsSecondariesAllowed: () => secondaries,
    loadSettingsData: () => { calls.reloads += 1; },
  });
  vm.runInContext(js, c);
  return c;
}

const item = (key, over = {}) => ({key, label: 'L-' + key, text: 'T-' + key, how: 'settings:' + key, on: false, ...over});
const FIRST = {mode: 'first_steps', version: '0.102.2', items: [
  item('learning_enabled', {key: 'learning', on: false}),
  {key: 'monitor', label: 'מוניטור', text: 'T', how: 'monitor', on: false},
  {key: 'beep', label: 'צפצוף', text: 'T', how: 'settings:cloner_beep', on: true},
  {key: 'backup', label: 'גיבוי', text: 'T', how: 'backup', on: true},
  {key: 'mail', label: 'מייל', text: 'דורש חשבון.', how: 'settings:email_alerts_enabled', on: false, disabled: true,
    disabled_he: 'אין חשבון שליחה.'},
  {key: 'smart', label: 'SMART', text: 'T', how: 'settings:smart_check_enabled', on: true}]};
FIRST.items[0].how = 'settings:learning_enabled';

test('first steps: one checkbox per switch, the disabled mail row says why, buttons as in the mockup', () => {
  const c = ctx(); c.welcomeShow(FIRST);
  const s = c.calls.sheets[0];
  assert.equal(s.title, 'צעדים ראשונים');
  assert.equal(s.submitLabel, 'החל את הבחירות'); assert.equal(s.cancelLabel, 'דלג');
  assert.equal(s.hint, 'אפשר לפתוח שוב מתפריט העזרה');
  assert.deepEqual(plain(s.fields.map((f) => f.type)), Array(6).fill('checkbox'));
  assert.deepEqual(plain(s.fields.map((f) => f.value)), [false, false, true, true, false, true], 'the real states');
  const mail = s.fields[4];
  assert.equal(mail.disabled, true); assert.match(mail.help, /אין חשבון שליחה/);
  assert.ok(!s.fields[0].disabled);
  assert.doesNotMatch(s.sub, /prompt|confirm/);
});

test('apply writes only what changed, through the existing paths, and opens monitor/mail after the window closes', async () => {
  const c = ctx(); c.welcomeShow(FIRST);
  const s = c.calls.sheets[0];
  const values = {'w-learning': true, 'w-monitor': true, 'w-beep': false, 'w-backup': false, 'w-mail': true, 'w-smart': true};
  const after = await s.onSubmit(values);
  assert.deepEqual(plain(c.calls.posts), [
    ['/settings', {learning_enabled: 'true'}],
    ['/settings', {cloner_beep: 'false'}],
    ['/backup-policy', {enabled: false}]], 'monitor waits for its own confirm; mail is disabled; smart unchanged');
  assert.equal(c.calls.monitor.length, 0, 'not yet: the window is still open');
  assert.equal(typeof after, 'function'); after();
  assert.deepEqual(plain(c.calls.monitor), [true]);
  assert.equal(c.calls.reloads, 1);
});

test('nothing changed: nothing is written ("skip" and "apply with no change" both leave everything as it is)', async () => {
  const c = ctx(); c.welcomeShow(FIRST);
  const after = await c.calls.sheets[0].onSubmit({'w-learning': false, 'w-monitor': false, 'w-beep': true, 'w-backup': true,
    'w-mail': false, 'w-smart': true});
  assert.deepEqual(plain(c.calls.posts), []); after();
  assert.deepEqual(plain(c.calls.monitor), []);
});

test('a switch that fails does not stop the others, and the failure is named in the window', async () => {
  const c = ctx({failOn: 'cloner_beep'}); c.welcomeShow(FIRST);
  await assert.rejects(
    c.calls.sheets[0].onSubmit({'w-learning': true, 'w-monitor': false, 'w-beep': false, 'w-backup': true, 'w-mail': false, 'w-smart': false}),
    /לא נשמרו: צפצוף: השרת סירב/);
  assert.deepEqual(plain(c.calls.posts.map((p) => Object.keys(p[1])[0]).sort()), ['cloner_beep', 'learning_enabled', 'smart_check_enabled']);
});

test('turning the mail switch on opens the mail settings tab after the window closes (secondaries tab shifts it)', async () => {
  const enabled = {...FIRST, items: FIRST.items.map((i) => i.key === 'mail' ? {...i, disabled: false, disabled_he: undefined} : i)};
  for (const [secondaries, tab] of [[false, 2], [true, 3]]) {
    const c = ctx({secondaries}); c.welcomeShow(enabled);
    const after = await c.calls.sheets[0].onSubmit({'w-learning': false, 'w-monitor': false, 'w-beep': true, 'w-backup': true, 'w-mail': true, 'w-smart': true});
    after();
    assert.deepEqual(plain(c.calls.posts), [['/settings', {email_alerts_enabled: 'true'}]]);
    assert.deepEqual(plain(c.calls.pages), ['settings']); assert.deepEqual(plain(c.calls.tabs), [tab]);
  }
});

test('boot: shown once (marked seen before it opens), never to a deploy user or in a secondary server', async () => {
  let c = ctx({view: FIRST}); await c.welcomeBoot();
  assert.deepEqual(plain(c.calls.posts), [['/welcome/seen', {mode: 'first_steps'}]]);
  assert.equal(c.calls.sheets.length, 1);
  c = ctx({view: {mode: null}}); await c.welcomeBoot();
  assert.deepEqual([c.calls.posts.length, c.calls.sheets.length], [0, 0]);
  c = ctx({admin: false, view: FIRST}); await c.welcomeBoot();
  assert.deepEqual([c.calls.gets.length, c.calls.sheets.length], [0, 0]);
  c = ctx({secondary: 'node1', view: FIRST}); await c.welcomeBoot();
  assert.deepEqual([c.calls.gets.length, c.calls.sheets.length], [0, 0]);
  c = ctx({view: new Error('נפל')}); await c.welcomeBoot();
  assert.equal(c.calls.sheets.length, 0, 'a greeting that did not load never blocks the console');
});

test('reopen from the help menu asks for the mode and does not mark anything seen', async () => {
  const c = ctx({view: FIRST}); await c.welcomeReopen('first_steps');
  assert.deepEqual(plain(c.calls.gets), ['/welcome?mode=first_steps']); assert.deepEqual(plain(c.calls.posts), []);
  assert.equal(c.calls.sheets.length, 1);
});

const NEWS = {mode: 'whats_new', version: '1.0.0', whatsnew: {version: '1.0.0', sections: [
  {title: 'סבב לפי חתיכות', text: 'ברירת המחדל החדשה.', items: [
    {label: 'אזהרת קישור נמוך לפני סבב', text: 'מזהירה.', setting: 'smart_check_enabled', on: true},
    {label: 'סטי דיסקים', text: 'מקבצים.', setting: 'hdd_support', on: false},
    {label: 'כבר פועל', text: 'בלי הפעלה.'}]}]}};

test('what is new: a switch only for items that carry a setting, the rest is text; only changes are written', async () => {
  const c = ctx(); c.welcomeShow(NEWS);
  const s = c.calls.sheets[0];
  assert.equal(s.title, 'מה חדש בגרסה 1.0.0');
  assert.deepEqual(plain(s.fields.map((f) => f.type)), ['section', 'html', 'checkbox', 'checkbox', 'html']);
  assert.equal(s.submitLabel, 'החל את הבחירות');
  const after = await s.onSubmit({'n-0-0': false, 'n-0-1': false});
  assert.deepEqual(plain(c.calls.posts), [['/settings', {smart_check_enabled: 'false'}]]); after();
});

test('what is new with no switches is a plain close, and item text is escaped', async () => {
  const bare = {mode: 'whats_new', whatsnew: {version: '1.0.1', sections: [{title: 'ט', items: [{label: '<b>x</b>', text: 'y'}]}]}};
  const c = ctx(); c.welcomeShow(bare);
  const s = c.calls.sheets[0];
  assert.equal(s.submitLabel, 'סגור');
  assert.doesNotMatch(s.fields[1].html, /<b>x/); assert.match(s.fields[1].html, /&#60;b&#62;/);
  await s.onSubmit({}); assert.deepEqual(plain(c.calls.posts), []);
});

test('wiring: the script is loaded, the help menu reopens it, the sheet can render a disabled switch, the console boots it', () => {
  assert.match(index, /<script src="welcome\.js\?v=__IMAGESRV_V__"><\/script>/);
  assert.match(consoleJs, /function helpWelcomeHtml\(\)/);
  assert.match(consoleJs, /welcomeReopen\('first_steps'\)[\s\S]*welcomeReopen\('whats_new'\)/);
  assert.match(consoleJs, /id="sf-\$\{f\.id\}" \$\{f\.value \? "checked" : ""\}\$\{f\.disabled \? " disabled" : ""\}/);
  assert.match(consoleJs, /if \(typeof welcomeBoot === "function"\) welcomeBoot\(\);/);
  assert.doesNotMatch(js, /\b(prompt|confirm)\(/, 'no prompt()/confirm(): the console modal only');
});

test('the two new settings have a switch row each, on by default, like the server', () => {
  for (const key of ['smart_check_enabled', 'email_alerts_enabled']) {
    const at = consoleJs.indexOf(`{ key: "${key}"`);
    assert.ok(at > 0, key);
    assert.match(consoleJs.slice(at, at + 200), /type: "switch", defaultOn: true/);
  }
});
