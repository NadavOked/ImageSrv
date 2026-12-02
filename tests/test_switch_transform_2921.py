"""#2921 (5): the console switch knobs move by transform, mirrored for LTR.

The .cjs twin does not run on the VM lab, so the same contract is checked here."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "server/static/console.css").read_text(encoding="utf-8")

KNOBS = [r"\.switch::after", r"\.win \.n-sw \.track::after", r"\.page label\.msw \.track::after"]


def _rule(sel):
    m = re.search(sel + r"\{[^}]*\}", CSS)
    assert m, sel
    return m.group(0)


def test_no_knob_animates_inset():
    for sel in KNOBS:
        body = _rule(sel)
        assert "transition:transform" in body, sel
        assert "transition:inset" not in body, sel


def test_on_state_moves_by_transform_both_directions():
    assert re.search(r"\.switch\.on::after\{transform:translateX\(20px\)\}", CSS)
    assert re.search(r'html\[dir="ltr"\] \.switch\.on::after\{transform:translateX\(-20px\)\}', CSS)
    assert re.search(r"\.win \.n-sw input:checked\+\.track::after\{transform:translateX\(-16px\)\}", CSS)
    assert re.search(r"\.page label\.msw input:checked\+\.track::after\{transform:translateX\(-14px\)\}", CSS)
    assert "inset-inline-end:22px" not in CSS.split(".switch.on::after")[1].split("}")[0]
