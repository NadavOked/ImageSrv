"""כיסוי tools/imagefit.py (#87) בתוך התהליך: "האם האימג' נכנס לכונן הזה, ואם לא, בכמה".

`test_image_fit.py` מריץ את הכלי כתהליך-בן, ושם הראיה על אימג' tiny11 אמיתי. כיסוי אינו רואה תהליך-בן, ולכן כאן אותן
הכרעות בקריאה ישירה, ועוד כל ענף של `verdict`: מניפסט בלי גיאומטריה, בלי מועמד לכיווץ, ומחיצה קטנה מדי לכיווץ.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from server.library.images import required_bytes
from test_image_fit import GOLDEN_FROM_VM, LAB_TINY11, NVME_256, variant

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "imagefit.py"
_spec = importlib.util.spec_from_file_location("imagefit_under_test", SCRIPT)
iff = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(iff)


def _manifest_file(tmp_path, data, name="manifest.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_gb_is_decimal_like_the_drive_makers_and_not_like_windows():
    assert iff.gb(256_060_514_304) == "256.1GB"
    assert iff.gb(0) == "0.0GB"


def test_a_manifest_that_does_not_say_what_it_needs_is_unknown_not_fits():
    broken = json.loads(json.dumps(GOLDEN_FROM_VM))
    broken["partitions"][0].pop("size_bytes")
    broken.pop("min_target_bytes")
    assert required_bytes(broken) is None
    state, lines = iff.verdict(broken, NVME_256)
    assert state == "unknown" and "חסרה גיאומטריה" in lines[0]


def test_without_a_measured_drive_the_verdict_says_what_to_measure_and_does_not_decide():
    state, lines = iff.verdict(GOLDEN_FROM_VM, None)
    assert state == "unknown" and iff.MEASURE in lines[1] and lines[0].startswith("צריך ")


def test_an_image_that_fits_says_how_many_bytes_are_left():
    state, lines = iff.verdict(GOLDEN_FROM_VM, NVME_256)
    left = NVME_256 - required_bytes(GOLDEN_FROM_VM)
    assert state == "fits" and f"{left:,} בייט להותיר" in lines[1]
    assert iff.verdict(GOLDEN_FROM_VM, required_bytes(GOLDEN_FROM_VM))[0] == "fits"       # exactly the floor still fits
    assert iff.verdict(GOLDEN_FROM_VM, required_bytes(GOLDEN_FROM_VM) - 1)[0] == "shrink"  # one byte less does not


def test_an_image_too_big_names_the_exact_overflow_the_partition_and_what_it_must_shrink_to():
    state, lines = iff.verdict(variant(p3=True), NVME_256)
    overflow = required_bytes(LAB_TINY11) - NVME_256
    text = "\n".join(lines)
    assert state == "shrink" and f"{overflow:,} בייט" in text
    assert "המחיצה שהשחזור מותח היא #3 (ntfs)" in text and "ntfsresize --info -f" in text
    size = LAB_TINY11["partitions"][2]["size_bytes"]
    assert f"{size - overflow:,} בייט לכל היותר" in text


def test_a_too_big_image_with_no_expandable_partition_is_not_auto_adjustable():
    nothing = variant()
    for part in nothing["partitions"]:
        part["role"] = "esp"                                              # no windows/linux partition to shrink
    state, lines = iff.verdict(nothing, NVME_256)
    assert state == "shrink" and "אינו ניתן להתאמה אוטומטית" in lines[-1]


def test_a_partition_too_small_to_give_the_missing_bytes_says_it_cannot_be_derived():
    tiny = variant(p3=True)
    tiny["partitions"][2]["size_bytes"] = 1 << 20                           # 1 MiB cannot give back ~18 GB
    # the geometry still ends where it ended, so the requirement is unchanged; only this partition shrank on paper
    state, lines = iff.verdict(tiny, 1)
    assert state == "shrink" and "אי אפשר לגזור ממנה כיווץ בגודל הזה" in lines[-1]


def test_a_manifest_with_only_the_declared_minimum_cannot_say_by_how_much_to_shrink():
    declared = {"schema": 1, "min_target_bytes": 500_000_000_000, "partitions": []}
    assert required_bytes(declared) == 500_000_000_000
    state, lines = iff.verdict(declared, NVME_256)
    assert state == "shrink" and "אין במניפסט גיאומטריה מלאה" in lines[-1]


# ---- main ------------------------------------------------------------------------------------------------------------------

def test_main_on_one_manifest_prints_the_verdict_and_returns_zero_only_when_it_fits(tmp_path, capsys):
    path = _manifest_file(tmp_path, GOLDEN_FROM_VM)
    assert iff.main(["--manifest", path, "--target-bytes", str(NVME_256)]) == 0
    assert "[נכנס]" in capsys.readouterr().out
    big = _manifest_file(tmp_path, variant(p3=True), name="big.json")
    assert iff.main(["--manifest", big, "--target-bytes", str(NVME_256)]) == 1
    assert "[אינו נכנס]" in capsys.readouterr().out
    assert iff.main(["--manifest", path]) == 1                           # no drive measured: not decided, not zero
    assert "[לא הוכרע]" in capsys.readouterr().out


def test_main_refuses_a_target_that_is_not_a_positive_number(tmp_path, capsys):
    path = _manifest_file(tmp_path, GOLDEN_FROM_VM)
    for bad in ("0", "-5"):
        assert iff.main(["--manifest", path, "--target-bytes", bad]) == 1
        assert "חייב להיות חיובי" in capsys.readouterr().out


def test_main_over_a_library_judges_every_image_and_an_empty_one_is_not_a_pass(tmp_path, capsys):
    assert iff.main(["--images", str(tmp_path), "--target-bytes", str(NVME_256)]) == 1
    assert "לא נמצא אף מניפסט תקין" in capsys.readouterr().out


def test_main_over_a_library_takes_the_worst_verdict_of_all_its_images(tmp_path, monkeypatch, capsys):
    class Library:
        def __init__(self, root):
            assert root == str(tmp_path)

        def scan(self):
            return {"img_b": dict(variant(p3=True), name="big"), "img_a": dict(GOLDEN_FROM_VM, name="small")}

    monkeypatch.setattr(iff, "ImageLibrary", Library)
    assert iff.main(["--images", str(tmp_path), "--target-bytes", str(NVME_256)]) == 1
    out = capsys.readouterr().out
    assert out.index("img_a") < out.index("img_b")                       # sorted by id
    assert "img_a  [נכנס]  small" in out and "img_b  [אינו נכנס]  big" in out


def test_running_the_file_as_a_script_exits_with_the_mains_code(tmp_path, monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["imagefit.py", "--manifest", _manifest_file(tmp_path, GOLDEN_FROM_VM),
                                      "--target-bytes", str(NVME_256)])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 0
