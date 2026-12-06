"""#3032 items 6 and 8 (Nadav's polish audit, 12/11): the role order and the refresh title.

Item 8: the permissions page and its matrix list the roles "מנהל, ואז הפצה"; the two dialogs that pick a role
("משתמש חדש" in console.js, "שינוי תפקיד" in console-permissions.js) listed them the other way round. The same two
roles, two orders, in one screen flow. The dialogs now start with the admin.
What stays: the default choice in "משתמש חדש" is still `deploy` (the lower role; a new user is never an admin by
accident), and every option keeps its value, label and hint.

Item 6: the header's refresh icon said "רענן" while every refresh button reads "ריענון".

Real here: the two dialog functions, sliced from the real console files and run in node with a stub `sheet` that records
the fields they pass (nothing is read from the source text by pattern); the title is read from index.html.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

NODE = r"""
const {consoleJs} = require('./tests/console_src.cjs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const js = consoleJs();
// one top-level function: from its `function name(` to the first line that is exactly the closing brace of the body
const fn = (name, close) => {
  const i = js.indexOf('function ' + name + '(');
  assert.ok(i >= 0, name + ' is not in the console source');
  const j = js.indexOf(close, i);
  assert.ok(j > i, name + ' has no end marker');
  return js.slice(i, j + close.length);
};
const calls = [];
const ctx = vm.createContext({
  sheet: (cfg) => calls.push(cfg),
  UI: { note: () => '' },
  isAdmin: () => true,
  findUser: (n) => ({ username: n, role: 'deploy' }),
});
vm.runInContext(fn('openNewUser', '\n}); }'), ctx);
vm.runInContext(fn('userRoleSheet', '\n}\n'), ctx);

const roleField = (cfg) => cfg.fields.find((f) => f.id === 'role');
const order = (cfg) => Array.from(roleField(cfg).options, (o) => o.value + ':' + o.label);   // Array.from: the vm realm's arrays have another prototype

vm.runInContext('openNewUser()', ctx);
vm.runInContext('userRoleSheet("dana")', ctx);
assert.equal(calls.length, 2, 'both dialogs should open');
const [added, changed] = calls;

// item 8: the admin first, then deploy, in both dialogs
assert.deepEqual(order(added), ['admin:מנהל', 'deploy:הפצה'], 'new-user dialog order');
assert.deepEqual(order(changed), ['admin:מנהל', 'deploy:הפצה'], 'change-role dialog order');
// nothing else about the choice moved: the new user still defaults to the lower role; the change dialog to the current one
assert.equal(roleField(added).value, 'deploy');
assert.equal(roleField(changed).value, 'deploy');
for (const cfg of calls) {
  const hints = Object.fromEntries(roleField(cfg).options.map((o) => [o.value, o.hint]));
  assert.ok(hints.deploy.includes('בלי כניסה לקונסולה'), 'deploy hint kept');
  assert.ok(hints.admin.startsWith('הכול'), 'admin hint kept');
}
"""


def test_both_role_dialogs_list_the_admin_first_like_the_page_and_the_matrix():
    result = subprocess.run(["node", "-"], cwd=REPO, capture_output=True, input=NODE.encode())
    assert result.returncode == 0, result.stderr.decode()


def test_the_header_refresh_icon_says_the_same_word_as_every_refresh_button():
    html = (REPO / "server" / "static" / "index.html").read_text(encoding="utf-8")
    icon = re.search(r'<button class="icon-btn" title="([^"]*)"[^>]*onclick="refreshPage\(\)"', html)   # #2061: aria-label sits between
    assert icon, "the header refresh icon is not in index.html"
    assert icon.group(1) == "ריענון"
