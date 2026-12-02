"""#2097 section 5 (mockup 12, Nadav 01/12): four DCUI texts that said more or less than they knew.

1. Caps Lock state is its own line (a pill), not squeezed beside the password hint where it was cut.
2. A technical detail line in the failure window has no sentence period (the Hebrew sentence keeps its own).
3. "גרסה לא מאומתת" becomes the fact: the signature was not checked -- a chip beside the version number.
4. "לא נכנסו למסך (N)" becomes a sentence that says where the rest is (F2).
"""
from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

from server.dcui import actions, samples, view

ROOT = Path(__file__).resolve().parent.parent


def _frame(name: str) -> list[list[str]]:
    text = samples.frames()[name]
    return [line.split("\t") for line in text.splitlines()]


def _first(frame, kind):
    return next(rec for rec in frame if rec[0] == kind)


def test_unchecked_version_is_a_chip_not_a_suffix_on_the_number() -> None:
    hdr = _first(_frame("19-version-unchecked"), "hdr")
    assert hdr[4] == samples.PRIMARY.version, hdr          # the number is the number, nothing appended
    assert hdr[8] == "חתימה לא נבדקה", hdr
    assert "לא מאומת" not in "\t".join(hdr)
    assert _first(_frame("1-primary-ok"), "hdr")[8] == ""  # a signed tag: no chip


def test_caps_lock_state_is_its_own_text_beside_the_password_hint() -> None:
    hint = _first(_frame("4-admin-password"), "d.hint")
    assert hint[3] == "מקש Caps Lock: כבוי"
    assert _first(_frame("7-auth-locked"), "d.hint")[3] == "מקש Caps Lock: מופעל"


def test_a_technical_detail_has_no_sentence_period_and_a_hebrew_one_keeps_it() -> None:
    frame = _frame("11b-result-failed")
    kv = [rec for rec in frame if rec[0] == "d.kv"]
    assert [rec[2] for rec in kv] == ["nftables.service: Job failed"], kv
    runtime = samples.runtimes()["11b-result-failed"]
    runtime.result = actions.ActionResult(False, "x", ("השירות לא עלה.", "dnsmasq.service: failed."), he="נכשל.")
    text = view.render(runtime, samples.NOW, samples.NOW, samples.CLOCK, samples.TODAY, rollback_left=47)
    details = [line.split("\t")[2] for line in text.splitlines() if line.startswith("d.kv\t")]
    assert details == ["השירות לא עלה.", "dnsmasq.service: failed"], details


def test_the_row_overflow_line_is_a_sentence_that_points_to_f2() -> None:
    source = (ROOT / "native-gui" / "src" / "screens_dcui.c").read_text(encoding="utf-8")
    assert "לא נכנסו למסך" not in source
    assert "עוד פריט אחד לא מוצג כאן: %s. הכול ב-F2." in source
    assert "עוד %d פריטים לא מוצגים כאן: %s. הכול ב-F2." in source
    assert 'pill[0] ? " ("' in source                       # the state is in brackets after the name
