// #3675 part 3 (mockup m3675, Nadav 20/11): the brain's suggestion for a setting the user decides is a chip and an "אמץ" button in the
// setting's row. The suggestion is the server's (`SETTINGS.brain_suggestions`); the console draws it and does no arithmetic. "אמץ" is the
// ordinary write of the suggested value (POST /settings), and only an admin sees it. Measured through `settingDd`, the row's own renderer.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const js = consoleJs();

function functionSource(name) {
  const lines = js.split('\n');
  const start = lines.findIndex(line => new RegExp(`^(async )?function ${name}\\(`).test(line));
  assert.ok(start >= 0, `${name} exists in console.js`);
  if (lines[start].trimEnd().endsWith('}')) return lines[start];
  const end = lines.findIndex((line, i) => i > start && line.trimEnd() === '}');
  return lines.slice(start, end + 1).join('\n');
}
// The settings page's own functions, run on a stubbed page: `post` and `toast` are recorded, `loadSettingsData` is counted.
function ctx(settings, {admin = true, posts = [], toasts = [], reloads = []} = {}) {
  const c = vm.createContext({
    SETTINGS: settings, SERVER_CTX: null, LEARNING: null, uiIcon: () => '<svg/>',
    isAdmin: () => admin, post: async (url, body) => { posts.push([url, body]); },
    toast: (t) => toasts.push(t), loadSettingsData: async () => { reloads.push(1); },
  });
  vm.runInContext('const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", \'"\': "&quot;", "\'": "&#39;", "`": "&#96;" };', c);
  const rows = js.slice(js.indexOf('const SETTING_ROWS = ['), js.indexOf('];', js.indexOf('const SETTING_ROWS = [')) + 2);
  vm.runInContext(rows, c);
  for (const n of ['esc', 'settingRow', 'settingCurrent', 'settingSecondsText', 'ghostBtn', 'settingNumberText', 'secondaryReadOnlyRow',
                   'settingSwitchHtml', 'settingDd', 'settingSuggestion', 'settingSuggestionHtml', 'settingsAdopt'].filter(n => new RegExp(`^(async )?function ${n}\\(`, 'm').test(js)))
    vm.runInContext(functionSource(n), c);
  return c;
}
const row = (c, k) => vm.runInContext(`settingRow("${k}")`, c);
const HDD = {hdd_support: 'false', brain_suggestions: {hdd_support: {id: 7, value: 'true', why: '2 דיסקים מסתובבים ב-2 מכונות נדחים'}}};

test('a suggested switch shows what the brain suggests and an adopt button, beside the switch', () => {
  const c = ctx(HDD), html = c.settingDd(row(c, 'hdd_support'));
  assert.match(html, /role="switch"/, 'the switch itself is still there');
  assert.match(html, /המוח מציע <bdi>דלוק<\/bdi>/);
  assert.match(html, /onclick="settingsAdopt\('hdd_support'\)">אמץ<\/button>/);
  assert.match(html, /title="2 דיסקים מסתובבים ב-2 מכונות נדחים"/, 'the brain\'s reason is on the chip');
});

test('a suggested number shows its value with its unit', () => {
  const c = ctx({min_free_gb: '20', brain_suggestions: {min_free_gb: {id: 8, value: '35', why: ''}}}), html = c.settingDd(row(c, 'min_free_gb'));
  assert.match(html, /המוח מציע <bdi>35 GB<\/bdi>/);
  assert.match(html, /settingsAdopt\('min_free_gb'\)/);
  assert.doesNotMatch(html, /title=""/, 'no empty tooltip');
});

test('no suggestion, or one the server did not say, draws nothing (principle 5: not "the brain has nothing to say")', () => {
  for (const s of [{hdd_support: 'false'}, {hdd_support: 'false', brain_suggestions: {}}, {hdd_support: 'false', brain_suggestions: null},
                   {hdd_support: 'false', brain_suggestions: {hdd_support: {id: 1}}}, {hdd_support: 'false', brain_suggestions: {hdd_support: {id: 1, value: ''}}},
                   {hdd_support: 'false', brain_suggestions: {min_free_gb: {id: 2, value: '35'}}}]) {
    const c = ctx(s), html = c.settingDd(row(c, 'hdd_support'));
    assert.doesNotMatch(html, /אמץ/, JSON.stringify(s));
  }
});

test('only an admin sees the button', () => {
  const c = ctx(HDD, {admin: false});
  assert.doesNotMatch(c.settingDd(row(c, 'hdd_support')), /אמץ/);
});

test('the brain\'s words are escaped in the tooltip', () => {
  const c = ctx({hdd_support: 'false', brain_suggestions: {hdd_support: {id: 1, value: 'true', why: '"><img src=x onerror=1>'}}});
  const html = c.settingDd(row(c, 'hdd_support'));
  assert.doesNotMatch(html, /<img/);
});

test('adopting writes the suggested value as the ordinary setting write, tells the user, and reloads', async () => {
  const posts = [], toasts = [], reloads = [], c = ctx(HDD, {posts, toasts, reloads});
  await c.settingsAdopt('hdd_support');
  assert.equal(JSON.stringify(posts), JSON.stringify([['/settings', {hdd_support: 'true'}]]));
  assert.equal(reloads.length, 1);
  assert.match(toasts.join(), /תמיכה ב-HDD: ההצעה אומצה/);
});

test('adopting without a suggestion, or as a non-admin, writes nothing', async () => {
  const posts = [];
  await ctx({hdd_support: 'false'}, {posts}).settingsAdopt('hdd_support');
  await ctx(HDD, {posts, admin: false}).settingsAdopt('hdd_support');
  assert.equal(posts.length, 0);
});

test('a write the server refuses is said, and nothing reloads as if it had worked', async () => {
  const toasts = [], reloads = [], c = ctx(HDD, {toasts, reloads});
  vm.runInContext('post = async () => { throw new Error("הערך לא תקין"); }', c);
  await c.settingsAdopt('hdd_support');
  assert.equal(toasts.join('|'), 'הערך לא תקין');
  assert.equal(reloads.length, 0);
});
