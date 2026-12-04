// #3665 (S20, חבילת 01/12 פריט 6): אזהרת "קישור נמוך" של המוח בחלון "התחל סבב" -- כתומה, לא חוסמת, עם הזמן מול קישור מלא;
// לא נקרא = צ'יפ אפור (לעולם לא "תקין"); המוח לא החליט = המדידה בלבד.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const src = consoleJs();
const css = fs.readFileSync(path.resolve(__dirname, '../server/static/console.css'), 'utf8');
const fn = (name) => {
  const i = src.indexOf(`function ${name}(`);
  assert.ok(i >= 0, `${name} is not in the console source`);
  const j = src.indexOf('\n}\n', i);
  return src.slice(i, j + 3);
};
function make(room, linkWarn) {
  const ctx = vm.createContext({
    esc: (t) => String(t), ltr: (t) => `<bdi dir="ltr">${t}</bdi>`,
    rnTag: (tone, text) => `<span class="tg ${tone}"><i></i>${text}</span>`,
    roomMachine: (mac) => room.find((m) => m.mac === mac) || null,
    roomMachines: () => room, DEPLOY: {linkWarn},
  });
  for (const n of ['linkEtaHe', 'roomLinkChip', 'roomLinkBrainInner']) vm.runInContext(fn(n), ctx);
  // the real ltrPlain (#2900): the chip text goes through it, so the harness must run the same code, not a stub
  vm.runInContext(src.match(/^const LTR_NUM_UNIT = .*$/m)[0] + '\n' + src.match(/^function ltrPlain\(.*$/m)[0], ctx);
  return ctx;
}
const rm = (mac, link, awake = true) => ({mac, awake, link});

test('the duration is words, in the units a person says', () => {
  const c = make([], null);
  const e = (s) => vm.runInContext(`linkEtaHe(${s})`, c);
  assert.equal(e(40), '40 שניות');
  assert.equal(e(1200), '20 דקות');
  assert.equal(e(9600), '2 שעות ו-40 דקות');
  assert.equal(e(3600), 'שעה');
  assert.equal(e('null'), null);
});
test('the banner names the machine, the speed, the forecast against a full link, and does not block', () => {
  const c = make([rm('a', null)], {machines: [{mac: 'a', name: 'משכפל-1', mbps: 100, eta_s: 9600, normal_eta_s: 1200}]});
  const html = vm.runInContext('roomLinkBrainInner()', c);
  assert.match(html, /משכפל-1: קישור נמוך, <bdi dir="ltr">100Mb\/s<\/bdi>\./);
  assert.match(html, /ייקח כ-2 שעות ו-40 דקות במקום כ-20 דקות/);
  assert.match(html, /אפשר להמשיך; המגירות שלו לא יוחרגו מהשידור/);
});
test('without a known image size there is no forecast, not a zero', () => {
  const c = make([rm('a', null)], {machines: [{mac: 'a', name: 'משכפל-1', mbps: 100, eta_s: null, normal_eta_s: null}]});
  const html = vm.runInContext('roomLinkBrainInner()', c);
  assert.doesNotMatch(html, /ייקח/);
  assert.match(html, /הגל כולו ירוץ בקצב שלו\. לבדוק כבל/);
});
test('a machine that is not in the room, or no verdict from the brain, shows no banner', () => {
  assert.equal(vm.runInContext('roomLinkBrainInner()', make([rm('b', null)], {machines: [{mac: 'a', name: 'x', mbps: 100}]})), '');
  assert.equal(vm.runInContext('roomLinkBrainInner()', make([rm('a', null)], undefined)), '');
});
test('chips: low is orange, unread is grey and only for an awake machine, undecided is the measurement alone, ok is silent', () => {
  const chip = (link, awake) => vm.runInContext('roomLinkChip({mac: "a"})', make([rm('a', link, awake)], null));
  assert.match(chip({state: 'low', mbps: 100}), /tg or.*קישור ⁦100Mb\/s⁩/);
  assert.match(chip({state: 'unread', mbps: null}, true), /tg gr.*קישור לא נקרא/);
  assert.equal(chip({state: 'unread', mbps: null}, false), '');
  assert.match(chip({state: 'undecided', mbps: 100}), /tg m.*קישור ⁦100Mb\/s⁩/);
  assert.equal(chip({state: 'ok', mbps: 1000}), '');
  assert.equal(chip(undefined), '');
});
test('the window asks the server on open and on a new image, and the banner has its own orange style', () => {
  assert.match(src, /roomFooterSync\(kids\);\n  roomLinkWarnLoad\(\);/);
  assert.match(src, /if \(key === "image"\) \{ roomHibSync\(\); roomLinkWarnLoad\(\); \}/);
  assert.match(src, /<div id="rn-link-brain">\$\{roomLinkBrainInner\(\)\}<\/div>\$\{roomPickGrid\(kids\)\}/);
  assert.match(css, /\.rn2 \.rn-lnk\{[^}]*var\(--clr-warning-soft\)/);
});
