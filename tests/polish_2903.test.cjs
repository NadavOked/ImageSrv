// #2903 (מאסף קוסמטי, פרוסה 03/12): שלושה פריטים של הקונסולה שנשארו שבורים ב-main.
//   1. אחסון: כפתור ראשי אחד ("+ מיקום אחסון" בכותרת); זה שבכרטיס המיקומים משני (F4).
//   2. תפריט ⋯: פריט כבוי נראה כבוי (צבע מושתק, בלי רקע במעבר עכבר), לא כצבע של פריט פעיל.
//   3. כפתור ערכת הנושא: ה-title וה-aria-label אומרים מה הלחיצה עושה, לא באיזה מצב אנחנו.
const {consoleFiles} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '../server/static');

const stubNode = () => ({value: '', innerHTML: '', textContent: '', dataset: {}, style: {removeProperty() {}}, disabled: false, title: '',
  classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}, removeEventListener() {},
  querySelector() { return null; }, querySelectorAll() { return []; }, setAttribute() {}, removeAttribute() {}, focus() {}});

function setup(extra = {}) {
  const ctx = vm.createContext({
    console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise,
    encodeURIComponent, decodeURIComponent,
    document: {
      hidden: false, querySelectorAll: () => [], querySelector: stubNode, getElementById: stubNode,
      createElement: () => { let text = ''; return {set textContent(v) { text = String(v); },
        get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
      documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {},
    },
    window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}},
    localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: x => x},
    setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
    fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})}),
    ...extra,
  });
  for (const f of ['progress.js', ...consoleFiles(), 'net.js', 'storage.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
  const run = s => vm.runInContext(s, ctx);
  run('ME={timezone:"UTC",username:"u",role:"admin",idle_seconds:300,capabilities:{}}; current="storage";');
  return run;
}

const LOCAL = {id: 'loc_local', name: 'מקומי', type: 'local', type_label: 'תיקייה', target: '/srv/imagesrv/images', mount_point: '/srv/imagesrv/images',
  state: 'connected', state_label: 'מחובר', state_since: '2026-09-18T09:00:00+00:00', state_detail: '', free_bytes: 312 * 1024 ** 3, total_bytes: 926 * 1024 ** 3,
  images: 6, unavailable_images: 0, subtitle: 'דיסק השרת', params: {}, removable: false};
const LIST = {locations: [LOCAL], summary: {locations: 1, unreachable: 0, images: 6, unavailable_images: 0, free_bytes: 312 * 1024 ** 3, total_bytes: 926 * 1024 ** 3, checked_at: '2026-09-18T09:40:00+00:00'}};

test('storage: both "+ מיקום אחסון" buttons stay, but only the header one is primary', () => {
  const run = setup();
  run(`STORAGE = ${JSON.stringify(LIST)}; storageError = "";`);
  const html = run('storageListView()');
  const buttons = [...html.matchAll(/<button class="([^"]*)" onclick="storageGo\('add'\)">/g)].map(m => m[1].split(' '));
  assert.equal(buttons.length, 2, 'header and card both offer "add a location"');
  assert.equal(buttons.filter(c => c.includes('primary')).length, 1, 'one primary button on the screen (F4)');
  const header = html.slice(0, html.indexOf('בדוק הכול'));
  assert.match(header, /class="btn primary" onclick="storageGo\('add'\)"/, 'the primary one is the header button');
  assert.match(html, /<button class="btn sm" onclick="storageGo\('add'\)">/, 'the card button is a plain small button');
});

/* ה-CSS נקרא כטקסט: מוצאים את בלוקי הכללים שהסלקטור שלהם כולל את הפריט, ובודקים את הערך שהם קובעים וסדר הכללים. */
function cssRules(css) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) out.push({selector: m[1].trim().replace(/^\/\*[\s\S]*?\*\/\s*/, ''), body: m[2], index: m.index});
  return out;
}

test('row menu: a disabled item is muted, has no hover background, and comes after the hover rule', () => {
  const css = fs.readFileSync(path.join(root, 'console.css'), 'utf8');
  const rules = cssRules(css).filter(r => r.selector.split(',').map(s => s.trim()).includes('.row-menu button:disabled'));
  assert.equal(rules.length, 1, 'one rule for a disabled menu item');
  const decl = Object.fromEntries(rules[0].body.split(';').map(d => d.split(':').map(x => x.trim())).filter(d => d[0]));
  assert.equal(decl.color, 'var(--muted)', 'muted, not the active ink colour');
  assert.equal(decl.background, 'none', 'no hover/focus background on an item that does nothing');
  assert.equal(decl.cursor, 'not-allowed');
  const hover = cssRules(css).find(r => r.selector.startsWith('.row-menu button:hover'));
  assert.ok(hover && hover.index < rules[0].index, 'same specificity as the hover rule, so it must come later to win');
  // והפריט הכבוי שה-JS מצייר באמת `disabled`, אחרת הכלל לא חל עליו
  const run = setup();
  assert.match(run('rowMenuHtml([["עדכן ב-VM… (רק לאימג\' Windows)", "", "disabled"]])'), /<button type="button" role="menuitem" tabindex="-1" aria-disabled="true" disabled>/);
});

test('theme toggle: title and aria-label name the action, in both modes', () => {
  const attrs = {};
  const button = {innerHTML: '', title: '', addEventListener() {}, setAttribute(k, v) { attrs[k] = v; }};
  const run = setup({document: {...stubDoc(), querySelector: (sel) => (sel === '#theme-toggle' ? button : stubNode())}});
  run('applyTheme("light")');
  assert.equal(button.title, 'מעבר למצב כהה', 'light now: the click goes dark');
  assert.equal(attrs['aria-label'], 'מעבר למצב כהה');
  run('applyTheme("dark")');
  assert.equal(button.title, 'מעבר למצב בהיר', 'dark now: the click goes light');
  assert.equal(attrs['aria-label'], 'מעבר למצב בהיר');
});

// #2061 C4: the header's icon buttons are named by an aria-label, and the bell's name carries the count (a label hides the badge inside it).
test('header: the bell button is named "התראות" with the open-alert count, and the icon buttons carry an aria-label', () => {
  const nodes = {};
  const node = (id) => nodes[id] || (nodes[id] = {...stubNode(), attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }});
  const run = setup({document: {...stubDoc(), getElementById: node, querySelector: stubNode}});
  run('MACHINES = []; HEALTH = []; SECONDARY_STATUS = {haifa: {connected: false}, tlv: {connected: false}}; updateAlertBadge()');
  assert.equal(node('alertBtn').attrs['aria-label'], 'התראות: 2');
  run('SECONDARY_STATUS = {}; updateAlertBadge()');
  assert.equal(node('alertBtn').attrs['aria-label'], 'התראות', 'no alerts: the plain name');
  const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
  for (const name of ['ריענון', 'התראות', 'עזרה']) assert.match(html, new RegExp(`<button class="icon-btn"[^>]*title="${name}" aria-label="${name}"`), name);
});

function stubDoc() {
  return {hidden: false, querySelectorAll: () => [], getElementById: stubNode,
    createElement: () => { let text = ''; return {set textContent(v) { text = String(v); },
      get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
    documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}};
}
