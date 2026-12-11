"""#2219 -- the console button of the stick update ("עדכן את התוכנה…"), run for real under node.

The server side (plan, digest, slots, read-back) is ``test_usb_stick_update_2219.py``. Here: what the operator
reads, that nothing is posted before the one approval, and that what is posted is the digest of the plan shown.
"""

from __future__ import annotations

import json
import re
import subprocess

from native import requires_native
from test_usb_stick_static_1920 import CONNECTED, HARNESS, NODE, STATIC

SW_OLD = {"state": "older", "stick_version": "v0.92.0", "server_version": "v0.93.0", "format": 2, "updatable": True,
          "reason": "", "install_tag": None}
UPDATE = {"action": "update", "reason": "", "digest": "d1g3st", "from_version": "v0.92.0", "to_version": "v0.93.0",
          "target": "b", "flips": ["grub", "syslinux"], "write_bytes": 120_000_000, "notes": ["הערה מהשרת"],
          "kept": ["כל ההגדרות (settings.json)", "דוחות השיכפול ויומן הלמידה (reports/)"]}

# the harness of #1920 plus the update flow: the same stubs, one more exported function and one more branch
UPDATE_HARNESS = HARNESS.replace("usbsPartialText};", "usbsPartialText, usbStickUpdate, usbsUpdateHtml};").replace(
    "  if (state.sync) {", """  if (state.update) {
    API_RESULT = state.stick; POST_RESULT = state.post || {state: "ok"};
    await ctx.__fns.usbStickUpdate();
    out.sheetOpened = !!SHEET;
    if (SHEET) { out.sheet = {title: SHEET.title, submit: SHEET.submitLabel, note: SHEET.note}; await SHEET.onSubmit({}); }
  }
  if (state.sync) {""", 1)
assert "usbStickUpdate" in UPDATE_HARNESS and "state.update" in UPDATE_HARNESS


def stick(software, update=None):
    sw = {**software, "update": update}
    return {**CONNECTED, "software": sw}


def run(tmp_path, **state) -> dict:
    harness = tmp_path / "harness.cjs"
    harness.write_text(UPDATE_HARNESS, encoding="utf-8", newline="\n")
    out = subprocess.run([NODE, str(harness), str(STATIC / "usbstick.js"), json.dumps(state)], capture_output=True, text=True,
                         encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@requires_native(("node", NODE))
def test_a_stick_that_can_be_updated_shows_the_version_and_an_update_button(tmp_path):
    page = run(tmp_path, stick=stick(SW_OLD, UPDATE))["page"]
    assert re.search(r'<button class="btn" type="button" onclick="usbStickUpdate\(\)">עדכן את התוכנה…</button>', page)
    assert "התוכנה על ההתקן" in page and "v0.92.0" in page and "ישנה מהשרת" in page


@requires_native(("node", NODE))
def test_no_button_when_the_server_says_there_is_nothing_it_can_do(tmp_path):
    for action in ("none", "refuse"):
        page = run(tmp_path, stick=stick({**SW_OLD, "updatable": False, "reason": "פורמט 1: לצרוב מחדש"},
                                          {**UPDATE, "action": action}))["page"]
        assert "usbStickUpdate" not in page and "פורמט 1: לצרוב מחדש" in page
    page = run(tmp_path, stick=stick({"state": "unread", "stick_version": None, "reason": "אין מניפסט"}))["page"]
    assert "usbStickUpdate" not in page and "לא נקראה" in page and "אין מניפסט" in page   # not read is never "same"


@requires_native(("node", NODE))
def test_update_reads_again_asks_once_and_posts_only_the_digest_it_showed(tmp_path):
    got = run(tmp_path, stick=stick(SW_OLD, UPDATE), update=True)
    assert got["sheetOpened"] and got["sheet"]["submit"] == "עדכן"
    kinds = [c[0] for c in got["calls"]]
    assert kinds[:2] == ["api", "sheet"] and kinds.count("sheet") == 1 and kinds.count("post") == 1
    post = next(c for c in got["calls"] if c[0] == "post")
    assert post[1] == "/usb-stick/update" and post[2] == {"digest": "d1g3st", "confirm": True}
    note = got["sheet"]["note"]
    for text in ("v0.92.0", "v0.93.0", "משבצת b", "הערה מהשרת", "כל ההגדרות (settings.json)", "מה לא ייגע"):
        assert text in note, text


@requires_native(("node", NODE))
def test_a_failed_update_is_said_with_its_reason_and_never_as_updated(tmp_path):
    got = run(tmp_path, stick=stick(SW_OLD, UPDATE), update=True,
              post={"state": "unverified", "error": "ההצבעה לא אושרה"})
    toasts = [c[1] for c in got["calls"] if c[0] == "toast"]
    assert any("העדכון לא הושלם: ההצבעה לא אושרה" in t for t in toasts)
    assert not any("עודכנה" in t for t in toasts)


@requires_native(("node", NODE))
def test_an_update_the_server_cannot_do_opens_no_window_and_posts_nothing(tmp_path):
    got = run(tmp_path, stick=stick({**SW_OLD, "state": "same"}, {**UPDATE, "action": "none", "reason": "כבר מעודכן"}), update=True)
    assert not got["sheetOpened"] and not any(c[0] == "post" for c in got["calls"])
    assert any(c[0] == "toast" and "כבר מעודכן" in c[1] for c in got["calls"])
