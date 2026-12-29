// #4985 (m3676 scene 3): the clone stick's defaults -- a row in the cloning card and one sheet() with four fields.
// The values and the bounds are the server's (usbstick/defaults.py, #4982); the console only shows them and sends them back.
const {consoleJs} = require('./console_src.cjs');
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const js = consoleJs();

// A function's source by name, or '' when console.js does not have it (the assertions below then fail on the value, by name).
function functionSource(name) {
  const lines = js.split('\n');
  const start = lines.findIndex(line => new RegExp(`^(async )?function ${name}\\(`).test(line));
  if (start < 0) return '';
  if (lines[start].trimEnd().endsWith('}')) return lines[start];
  const end = lines.findIndex((line, i) => i > start && line.trimEnd() === '}');
  return lines.slice(start, end + 1).join('\n');
}
function constSource(name) {
  const start = js.indexOf(`const ${name} = [`);
  return start < 0 ? '' : js.slice(start, js.indexOf('];', start) + 2);
}
function ctx(settings, {admin = true, postImpl} = {}) {
  const sheets = [], posts = [], toasts = [];
  const c = vm.createContext({
    SETTINGS: settings, uiIcon: () => '<svg/>', isAdmin: () => admin,
    sheet: (o) => sheets.push(o),
    post: async (path, body) => { posts.push([path, body]); if (postImpl) return postImpl(path, body); return {}; },
    toast: (t) => toasts.push(t), loadSettingsData: async () => { toasts.push('reloaded'); },
  });
  vm.runInContext('const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", \'"\': "&quot;", "\'": "&#39;", "`": "&#96;" };', c);
  vm.runInContext(constSource('SETTING_ROWS') + '\n' + constSource('USB_READBACK'), c);
  for (const n of ['esc', 'settingRow', 'ghostBtn', 'usbDefaultsValues', 'usbDefaultsRowHtml', 'usbDefaultsSheet'])
    vm.runInContext(functionSource(n), c);
  return Object.assign(c, {sheets, posts, toasts});
}
const full = {usb_min_free_gb: '20', usb_temp_warn_c: '60', usb_poweroff_s: '20', usb_readback_mode: 'sample'};
const row = (c) => vm.runInContext('settingRow("usb_defaults")', c);

test('the row is in the cloning card, named as in the mockup, and shows the four values', () => {
  const c = ctx(full);
  assert.equal(row(c) && row(c).label, 'ברירות הדיסק-און-קי');
  assert.equal(row(c) && row(c).card, 'deploy');
  const html = c.usbDefaultsRowHtml();
  assert.match(html, /20 GB/); assert.match(html, /60°C/); assert.match(html, /אחרי 20 ש׳/); assert.match(html, /אימות במדגם/);
  assert.match(html, /usbDefaultsSheet\(\)/);
});

test('0 seconds is "waiting for a person", and a value that did not arrive is "not read" -- not a default of ours', () => {
  assert.match(ctx({...full, usb_poweroff_s: '0', usb_readback_mode: 'full'}).usbDefaultsRowHtml(), /ממתין לאדם.*אימות מלא/);
  assert.match(ctx({...full, usb_temp_warn_c: undefined}).usbDefaultsRowHtml(), /לא נקרא/);
  assert.match(ctx(null).usbDefaultsRowHtml(), /לא נקרא/);
});

test('the sheet: the mockup fields in order, no crc_warn, the footer note, the stored values filled in', () => {
  const c = ctx({...full, usb_min_free_gb: '35', usb_readback_mode: 'full'});
  c.usbDefaultsSheet();
  assert.equal(c.sheets.length, 1);
  const s = c.sheets[0];
  assert.equal(s.title, 'ברירות הדיסק-און-קי');
  assert.equal(s.hint, 'נכתב לדיסק-און-קי בעדכון הבא');
  assert.equal(s.submitLabel, 'שמור');   // a verb on every button (#4454); the mockup drew the noun
  assert.equal(s.fields.map(f => f.id).join(), 'free,temp,off,mode');
  assert.equal(s.fields.map(f => f.value).join(), '35,60,20,full');
  assert.equal(s.fields[3].type, 'segment');
  assert.equal(s.fields[3].options.map(o => o.value + '=' + o.label).join(), 'sample=במדגם,full=מלא');
  assert.ok(!/crc/i.test(JSON.stringify(s)), 'the stick has no crc_warn field yet');
});

test('save posts the four stick keys, once, and reloads; the server answer is the only validation', async () => {
  const c = ctx(full);
  c.usbDefaultsSheet();
  await c.sheets[0].onSubmit({free: ' 40 ', temp: '70', off: '0', mode: 'full'});
  assert.equal(JSON.stringify(c.posts), JSON.stringify([['/settings', {usb_min_free_gb: '40', usb_temp_warn_c: '70', usb_poweroff_s: '0', usb_readback_mode: 'full'}]]));
  assert.ok(c.toasts.includes('reloaded'));
});

test('an invalid value shows the server 400 text in the sheet and saves nothing locally', async () => {
  const c = ctx(full, {postImpl: async () => { throw new Error('אזהרת טמפרטורה (C): ערך לא תקין'); }});
  c.usbDefaultsSheet();
  await assert.rejects(c.sheets[0].onSubmit({free: '20', temp: '999', off: '20', mode: 'sample'}), /אזהרת טמפרטורה \(C\): ערך לא תקין/);
  assert.ok(!c.toasts.includes('reloaded'), 'a refused save does not claim "saved"');
});

test('only an admin gets the sheet', () => {
  const c = ctx(full, {admin: false});
  c.usbDefaultsSheet();
  assert.equal(c.sheets.length, 0);
});
