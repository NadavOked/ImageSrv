"""#1289 (mockup 11, approved 01/12) -- the machine card says "הגואי: לא עלה" when the machine reported it.

The row comes from the machine's last `gui_failed` journal event: "לא עלה", when, and what came up instead -- taken from
the event's own words ("האתחול הבא כוון לדיסק המקומי" / "הכתיבה נמשכת בלי מסך"); words it does not know add nothing, they
are not guessed. No event, no row: silence is not "the GUI came up" (principle 5).

Negative control: console.js and console.css back to main -- there is no `guiDownRow`.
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


def _fn(name: str, js: str) -> str:
    m = re.search(rf"^function {name}\(.*?^\}}", js, re.M | re.S)
    assert m, name
    return m.group(0)


@requires_native(("node", NODE))
def test_the_row_is_drawn_from_the_last_gui_failed_event(tmp_path):
    js = console_js()
    probe = tmp_path / "probe.cjs"
    probe.write_text("""
const esc = (x) => String(x == null ? "" : x);
const fmtWhenShort = (ts) => "היום 12:29";
""" + _fn("guiDownRow", js) + """
const ev = (text, event = "gui_failed") => ({ event, ts: "2026-12-01T10:29:00Z", text });
const out = {
  none: guiDownRow(null), empty: guiDownRow([]), other: guiDownRow([ev("x", "wol_resent")]),
  local: guiDownRow([ev("wol", "wol_resent"), ev("במחשב aa:bb (מסך מחשב הבנייה) — האתחול הבא כוון לדיסק המקומי")]),
  cloner: guiDownRow([ev("במשכפל aa:bb הגואי לא עלה — הכתיבה נמשכת בלי מסך")]),
  failed: guiDownRow([ev("במחשב aa:bb (מסך השחזור) — לא הצלחנו לכוון את האתחול הבא לדיסק המקומי: x")]),
  skipped: guiDownRow([ev("במחשב aa:bb (מסך השחזור) — האתחול הבא לא כוון לדיסק המקומי")]),
};
console.log(JSON.stringify(out));
""", encoding="utf-8", newline="\n")
    got = subprocess.run([NODE, str(probe)], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=60)
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout)
    assert out["none"] is None and out["empty"] is None and out["other"] is None, "no event, no row"
    assert out["local"][0] == "הגואי"
    assert "<b>לא עלה</b> · היום 12:29 · המחשב עלה מהדיסק המקומי" in out["local"][1]
    assert "הגואי נסגר ארבע פעמים ברצף ולא הופעל מחדש. אין תפריט טקסט על מסך המחשב." in out["local"][1]
    assert "· הכתיבה נמשכת בלי מסך" in out["cloner"][1]
    for unknown in ("failed", "skipped"):
        assert "<b>לא עלה</b> · היום 12:29</span>" in out[unknown][1], "no guess about what came up"


def test_the_firmware_group_draws_the_row_and_the_css_exists():
    js = console_js()
    assert "firmwareSectionHtml(m, fw, guiDownRow(h))" in js
    assert ".concat(guiRow ? [guiRow] : [])" in js
    root = Path(__file__).resolve().parents[1]
    assert ".gui-down .gdot{" in (root / "server/static/console.css").read_text(encoding="utf-8")
