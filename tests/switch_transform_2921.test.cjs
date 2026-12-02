// ‏#2921 (5): מתגים זזים ב-transform (בלי layout באנימציה), ובשני הכיוונים.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const css = fs.readFileSync(path.resolve(__dirname, '../server/static/console.css'), 'utf8');

test('#2921: no switch knob animates inset-inline-*; the knob moves by transform, mirrored for LTR', () => {
  for (const sel of ['\.switch::after', '\.win \.n-sw \.track::after', '\.page label\.msw \.track::after']) {
    const m = css.match(new RegExp(sel + '\{[^}]*\}'));
    assert.ok(m, sel);
    assert.match(m[0], /transition:transform/, sel + ' transitions transform');
    assert.doesNotMatch(m[0], /transition:inset/, sel);
  }
  assert.match(css, /\.switch\.on::after\{transform:translateX\(20px\)\}/);
  assert.match(css, /html\[dir="ltr"\] \.switch\.on::after\{transform:translateX\(-20px\)\}/);
  assert.match(css, /\.win \.n-sw input:checked\+\.track::after\{transform:translateX\(-16px\)\}/);
  assert.match(css, /\.page label\.msw input:checked\+\.track::after\{transform:translateX\(-14px\)\}/);
});
