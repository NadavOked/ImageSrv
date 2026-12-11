"""#3675 (part 6, mockup m3675 window 3): the decision history of a setting the user decides, in the console.

The functions of `console.js` run under node with the rows `GET /brain/decisions?kind=settings&key=` returns (evidence as `key=value`
strings). What is proved: a change row shows when / old -> new / who; an adopted suggestion is marked as such; a key with no row shows
the default as the old value; rows that are not a change (a suggestion, an ignore) are not shown as one; the button exists only for an
admin and only for the settings the brain records. Not proved here: the drawer in a real browser.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from console_src import console_js
from native import requires_native

NODE = shutil.which("node")


def _js(name: str, js: str) -> str:
    m = re.search(rf"^(?:async )?function {name}\(.*?^\}}", js, re.M | re.S)
    assert m, name
    return m.group(0)


@requires_native(("node", NODE))
def test_the_history_rows_and_the_button(tmp_path):
    js = console_js()
    keys = re.search(r"^const SETTING_HISTORY_KEYS = .*?;", js, re.M | re.S).group(0)
    probe = tmp_path / "probe.cjs"
    probe.write_text("""
const esc = (x) => String(x == null ? "" : x);
const fmtWhen = (t) => "T:" + t;
const ghostBtn = (label, fn) => `<button onclick="${fn}">${label}</button>`;
let admin = true; const isAdmin = () => admin;
""" + keys + "\n" + "\n".join(_js(n, js) for n in ("settingHistoryBtn", "settingHistoryRows")) + """
const row = (action, ev, at) => ({ action, evidence: ev, at });
const out = {};
out.rows = settingHistoryRows([
  row("SETTING_CHANGE", ["key=min_free_gb", "old=20", "new=35", "by=noc", "adopts=7"], "2026-12-10T14:21"),
  row("SETTING_CHANGE", ["key=min_free_gb", "old=default", "new=20", "by=noc"], "2026-11-12T09:03"),
  row("SETTING_SUGGEST", ["key=min_free_gb", "suggested=35"], "2026-12-10T14:00"),
  row("SETTING_IGNORE", ["key=min_free_gb", "ignores=3"], "2026-12-09T14:00"),
]);
out.none = settingHistoryRows([]);
out.btn = settingHistoryBtn({ key: "min_free_gb" });
out.other = settingHistoryBtn({ key: "cloner_beep" });
admin = false; out.deploy = settingHistoryBtn({ key: "min_free_gb" });
console.log(JSON.stringify(out));
""", encoding="utf-8", newline="\n")
    got = subprocess.run([NODE, str(probe)], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout)
    assert len(out["rows"]) == 2, out["rows"]                      # the suggestion and the ignore are not changes
    first, second = out["rows"]
    assert first[0] == "T:2026-12-10T14:21" and "<s>20</s>" in first[1] and "<bdi>35</bdi>" in first[1]
    assert "אומצה הצעת המוח" in first[2] and "noc" in first[2]
    assert "ברירת מחדל" in second[1] and "<bdi>20</bdi>" in second[1] and "משתמש" in second[2]
    assert out["none"] == []
    assert "settingHistorySheet('min_free_gb')" in out["btn"]
    assert out["other"] == "" and out["deploy"] == ""
