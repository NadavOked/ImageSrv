"""#2903: the capacity card of the storage page says its numbers once.

"קיבולת הספרייה" had the used and the total size in its own line ("X בשימוש / מתוך Y") and again under the bar
(`UI.usage`: "X / Y" and the percent). The line stays (it is the mockup's, with the image count); the bar keeps its
percent and its progressbar aria, and the second copy of the two sizes is gone. The rows of the locations table use the
same `UI.usage` with its numbers, as before. Runs the console's real files in node, in a vm with a stub DOM."""
from __future__ import annotations

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

SCRIPT = r"""

const {consoleFiles} = require('./tests/console_src.cjs');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const assert = require('node:assert/strict');
const root = path.resolve('server/static');
const stubNode = () => ({value: '', innerHTML: '', textContent: '', dataset: {}, style: {removeProperty() {}},
  classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}, removeEventListener() {},
  querySelector() { return null; }, querySelectorAll() { return []; }, setAttribute() {}, removeAttribute() {}, focus() {}});
const ctx = vm.createContext({
  console, URLSearchParams, URL, Date, Set, Map, Number, Math, JSON, Promise, encodeURIComponent, decodeURIComponent,
  document: {hidden: false, querySelectorAll: () => [], querySelector: stubNode, getElementById: stubNode,
    createElement: () => { let text = ''; return {set textContent(v) { text = String(v); },
      get innerHTML() { return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;'); }}; },
    documentElement: {setAttribute() {}}, addEventListener() {}, removeEventListener() {}},
  window: {addEventListener() {}, matchMedia: () => ({matches: false}), open() {}},
  localStorage: {getItem: () => null, setItem() {}}, CSS: {escape: x => x},
  setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
  fetch: async () => ({status: 200, ok: true, headers: {get: () => null}, json: async () => ({})}),
});
for (const f of ['progress.js', ...consoleFiles(), 'storage.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
const run = (s) => vm.runInContext(s, ctx);
const GB = 1e9;
ctx.L = [{id: 'a', state: 'connected', total_bytes: 4000 * GB, free_bytes: 1000 * GB},
         {id: 'b', state: 'connected', total_bytes: 900 * GB, free_bytes: 300 * GB}];
const card = run('storageCapacityCard(L, {images: 22})');
const count = (text, part) => text.split(part).length - 1;

// the two sizes and the percent, once each
assert.equal(count(card, '3.3 TB'), 1, card);
assert.equal(count(card, '4.5 TB'), 1, card);
assert.equal(count(card, '<span class="pct">73%</span>'), 1, card);
assert.ok(!card.includes(' / '), 'no "X / Y" copy under the bar: ' + card);
// the line above the bar is the one that carries them, with the image count
assert.ok(card.includes(`<b><bdi dir="ltr">3.3 TB</bdi> בשימוש</b><span class="muted">מתוך <bdi dir="ltr">4.5 TB</bdi> · 22 אימג'ים</span>`), card);
// the bar is still a progressbar with its value
assert.ok(card.includes('role="progressbar"') && card.includes('aria-valuenow="73"'), card);

// the same helper in a table row keeps its numbers (default), and "not measured" is not 0% in either form
assert.ok(run('UI.usage(100 * 1e9, 40 * 1e9)').includes('55.9 GB / 93.1 GB'));
assert.ok(run('UI.usage(null, 5, false)').includes('לא נמדד') && !run('UI.usage(null, 5, false)').includes('0%'));
console.log('ok');
"""


def test_capacity_card_says_its_numbers_once():
    result = subprocess.run(["node", "-"], cwd=REPO, input=SCRIPT.encode("utf-8"), capture_output=True, timeout=120)
    assert result.returncode == 0, (result.stdout + result.stderr).decode("utf-8", "replace")
    assert result.stdout.decode().strip() == "ok"
