"""#2233 (mockup 12, approved 01/12) -- the machine card's disks tab: the "בשימוש" and "שימוש לא נבדק" badges.

A disk the agent says is in use (`in_use: true`) gets an orange "בשימוש" badge and a sentence under the table that says
where; one it could not read (`in_use: null`) gets a gray "שימוש לא נבדק" and a sentence that does not call it free.
`false` (read, not in use) and a missing field (an agent that did not look) draw nothing -- like a healthy SMART.

Negative control: console.js and console.css back to main -- the functions do not exist.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

from console_src import console_js
from native import requires_native

NODE = shutil.which("node")


def _fn(name: str, js: str) -> str:
    m = re.search(rf"^function {name}\(.*?^\}}", js, re.M | re.S)
    assert m, name
    return m.group(0)


@requires_native(("node", NODE))
def test_the_badges_and_sentences(tmp_path):
    js = console_js()
    probe = tmp_path / "probe.cjs"
    probe.write_text("""
const esc = (x) => String(x == null ? "" : x);
const rowLabel = (m, r) => "דיסק " + r.n;
""" + "\n".join(_fn(n, js) for n in ("diskUseChip", "diskUseNotes")) + """
const rows = [
  { n: 1, disk: { in_use: false } },
  { n: 2, disk: { in_use: true, in_use_why: "/dev/sda1 מעוגן ב-/boot/efi" } },
  { n: 3, disk: { in_use: null, in_use_why: "/proc/mounts לא נקרא" } },
  { n: 4, disk: {} },
  { n: 5, disk: null },
];
console.log(JSON.stringify({ chips: rows.map((r) => diskUseChip(r.disk)), notes: diskUseNotes({}, rows), none: diskUseNotes({}, [rows[0], rows[3]]) }));
""", encoding="utf-8", newline="\n")
    got = subprocess.run([NODE, str(probe)], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, timeout=60)
    assert got.returncode == 0, got.stderr
    out = json.loads(got.stdout)
    assert out["chips"] == ["", '<span class="n-chip w">בשימוש</span>', '<span class="n-chip n">שימוש לא נבדק</span>', "", ""]
    assert '<b>דיסק 2 בשימוש:</b> <bdi dir="ltr">/dev/sda1</bdi> מעוגן ב-<bdi dir="ltr">/boot/efi</bdi>. מחיקה, כתיבה וכלים הרסניים לא יתחילו' in out["notes"]
    assert '<b>דיסק 3:</b> לא הצלחנו לקרוא אם הוא בשימוש, ולכן הוא נחשב לא בטוח. לא כתוב "פנוי".' in out["notes"]
    assert "דיסק 1" not in out["notes"] and "דיסק 4" not in out["notes"], "a free or unreported disk has no sentence"
    assert out["none"] == ""


def test_the_disks_tab_draws_them_and_the_css_exists():
    js = console_js()
    assert "smartPill(d || {}, fail) + diskUseChip(d)" in js
    assert "diskUseNotes(m, rows)" in js
    from pathlib import Path
    assert ".use-notes{" in (Path(__file__).resolve().parents[1] / "server/static/console.css").read_text(encoding="utf-8")
