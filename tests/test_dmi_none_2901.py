"""#2901: the string "None" of an old stored DMI inventory is never shown as part of a machine's model.

The VMware firmware reports "None" for an empty DMI field. The server stopped keeping it
(`inventory.well_formed`), but an inventory stored before that still has it, and the console took
`product_version || product_name` -- so "None" won over the real product name ("VMware, Inc. None").
This runs the console's real files in node, in a vm with a stub DOM, on three screens that name the model:
the machines list (`machineModel`), the drivers coverage table (`driverCoverageRow`) and the machine card
(`machineDrawerHtml`)."""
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
for (const f of ['progress.js', ...consoleFiles(), 'net.js', 'drivers.js']) vm.runInContext(fs.readFileSync(path.join(root, f), 'utf8'), ctx);
const run = (s) => vm.runInContext(s, ctx);
run('ME={username:"u",role:"admin",idle_seconds:300,capabilities:{}}; current="drivers";');
const machine = (dmi) => ({mac: 'a0:48:1c:8a:18:40', inventory: {dmi, pci: [], tpm: null}});
const screens = (dmi) => { ctx.M = machine(dmi); return {
  list: run('machineModel(M)'), coverage: run('driverCoverageRow(M).cells[0]'), card: run('machineDrawerHtml(M)') }; };

// 1. the case of the Issue: VMware, every empty field says "None"
const vmw = screens({sys_vendor: 'VMware, Inc.', product_name: 'VMware Virtual Platform', product_version: 'None', board_name: 'None'});
assert.equal(vmw.list, 'VMware, Inc. VMware Virtual Platform');
assert.ok(vmw.coverage.includes('VMware, Inc. VMware Virtual Platform'), vmw.coverage);
assert.ok(vmw.card.includes('<span class="v">VMware, Inc. VMware Virtual Platform</span><span class="k">לוח</span><span class="v">—</span>'), 'the machine card: model without "None", board "—"');
for (const [name, text] of Object.entries(vmw)) assert.ok(!/none/i.test(text), name + ' shows "None": ' + text);

// 2. the same string in any case, around spaces
assert.equal(screens({sys_vendor: ' NONE ', product_name: 'X1', product_version: 'none'}).list, 'X1');

// 3. a real model is untouched: product_version still wins over product_name, and the card keeps its "· version"
const real = screens({sys_vendor: 'LENOVO', product_name: '10T7', product_version: 'ThinkCentre M720q', board_name: '3128'});
assert.equal(real.list, 'LENOVO ThinkCentre M720q');
assert.ok(real.coverage.includes('LENOVO ThinkCentre M720q'));
assert.ok(real.card.includes('<span class="v">LENOVO 10T7 · ThinkCentre M720q</span><span class="k">לוח</span><span class="v">3128</span>'), real.card);
console.log('ok');
"""


def test_none_of_an_old_inventory_is_not_part_of_a_model_name():
    result = subprocess.run(["node", "-"], cwd=REPO, input=SCRIPT.encode("utf-8"),
                            capture_output=True, timeout=120)
    assert result.returncode == 0, (result.stdout + result.stderr).decode("utf-8", "replace")
    assert result.stdout.decode().strip() == "ok"
