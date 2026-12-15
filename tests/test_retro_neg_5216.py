"""#5216 -- tests that fail on a VALUE when the production code of an already merged PR is put back.

The PRs #4995, #4978, #4954, #4918, #4806 and #4791 were merged without a negative control. Their own tests were run on the
code with the PR reversed (`tools/dev/ship.py --mutate-base`); where the only failure was a missing name (a harness that
exports a function the old code does not have, a method that is not there) and not a wrong value, a test below says the
same thing through what the code *answers*, so the control fails on a value and not on "no such name".
"""

from __future__ import annotations

import json
import re
import subprocess

from native import requires_native
from test_usb_stick_static_1920 import CONNECTED, HARNESS, NODE, STATIC

# --- #4995: the "עדכן את התוכנה…" button and the software row, through what the page renders (the plain #1920 harness,
# --- which exports only functions the old page also had) ---------------------------------------------------------------

SW_OLD = {"state": "older", "stick_version": "v0.92.0", "server_version": "v0.93.0", "format": 2, "updatable": True,
          "reason": "", "install_tag": None}
UPDATE = {"action": "update", "reason": "", "digest": "d1g3st", "from_version": "v0.92.0", "to_version": "v0.93.0",
          "target": "b", "flips": ["grub", "syslinux"], "write_bytes": 120_000_000, "notes": [], "kept": []}


def _page(tmp_path, stick) -> str:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8", newline="\n")
    out = subprocess.run([NODE, str(harness), str(STATIC / "usbstick.js"), json.dumps({"stick": stick})], capture_output=True,
                         text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["page"]


@requires_native(("node", NODE))
def test_5216_usb_page_offers_the_update_only_for_a_plan_the_server_can_carry_out(tmp_path):
    button = r'<button class="btn" type="button" onclick="usbStickUpdate\(\)">עדכן את התוכנה…</button>'
    for action in ("update", "finish"):
        page = _page(tmp_path, {**CONNECTED, "software": {**SW_OLD, "update": {**UPDATE, "action": action}}})
        assert re.search(button, page), (action, "no update button for a plan the server can carry out")
    for action in ("none", "refuse"):
        page = _page(tmp_path, {**CONNECTED, "software": {**SW_OLD, "updatable": False, "reason": "פורמט 1",
                                                          "update": {**UPDATE, "action": action}}})
        assert not re.search(button, page), (action, "a button for a plan the server said it cannot do")


@requires_native(("node", NODE))
def test_5216_usb_page_says_which_software_is_on_the_stick_and_never_calls_unread_the_same(tmp_path):
    page = _page(tmp_path, {**CONNECTED, "software": {**SW_OLD, "update": UPDATE}})
    assert "התוכנה על ההתקן" in page and "v0.92.0" in page and "ישנה מהשרת" in page
    page = _page(tmp_path, {**CONNECTED, "software": {"state": "unread", "stick_version": None, "reason": "אין מניפסט"}})
    assert "התוכנה על ההתקן" in page and "לא נקראה" in page and "אין מניפסט" in page and "אותה גרסה" not in page


# --- #4978: `targets[].backlog_bytes` in the HaveBook, through what `note()` answers (the old book has no `backlog()`) ---------

def test_5216_note_takes_a_good_backlog_and_refuses_a_bad_or_devless_one_by_name():
    from server.brain import havebook as hb

    book = hb.HaveBook()
    assert book.note("s1", "m1", {"targets": [{"dev": "sda", "backlog_bytes": 4096}]}, now=1.0) == []
    for bad in (-1, "7", 1.5, True, None):
        problems = book.note("s1", "m1", {"targets": [{"dev": "sda", "backlog_bytes": bad}]}, now=2.0)
        assert len(problems) == 1 and problems[0].startswith("sda:") and "backlog_bytes" in problems[0], (bad, problems)
    problems = book.note("s1", "m1", {"targets": [{"backlog_bytes": 5}]}, now=3.0)
    assert len(problems) == 1 and "backlog_bytes" in problems[0], problems
