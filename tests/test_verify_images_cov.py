"""כיסוי tools/verify-images.py (#1128) בתוך התהליך.

`test_backup_tools.py` מריץ אותו כתהליך-בן ובודק את קודי היציאה; כיסוי אינו רואה תהליך-בן. כאן אותן הכרעות
בקריאה ישירה על ספריות אימג'ים אמיתיות בדיסק, ועוד שלושת המצבים שהם ביחידה: מניפסט שאינו JSON, מניפסט בלי
רשימת מחיצות, ותיקיית שורש שאינה קיימת.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "verify-images.py"
_spec = importlib.util.spec_from_file_location("verify_images_under_test", SCRIPT)
vi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vi)


def _image(root: Path, name: str, parts: dict[str, bytes], *, unverified: bool = False) -> Path:
    d = root / name
    d.mkdir(parents=True)
    partitions = []
    for i, (fname, payload) in enumerate(parts.items(), start=1):
        (d / fname).write_bytes(payload)
        partitions.append({"index": i, "file": fname, "sha256": hashlib.sha256(payload).hexdigest()})
    partitions.append({"index": 9, "file": None, "sha256": None, "role": "swap"})     # swap: nothing to verify
    (d / "manifest.json").write_text(json.dumps({"id": name, "partitions": partitions}), encoding="utf-8")
    if unverified:
        (d / "manifest.unverified").write_text("", encoding="utf-8")
    return d


def test_sha256_of_reads_a_file_in_blocks(tmp_path):
    f = tmp_path / "big"
    data = b"abc" * (vi.CHUNK // 2)                      # more than one block
    f.write_bytes(data)
    assert vi.sha256_of(f) == hashlib.sha256(data).hexdigest()


def test_a_good_tree_passes_names_each_partition_and_skips_work_in_progress(tmp_path, capsys):
    _image(tmp_path, "win-a", {"p1.img": b"a" * 100, "p2.img": b"b" * 50})
    _image(tmp_path, ".capture-7", {"p1.img": b"half"})
    _image(tmp_path, "sub/.import-3", {"p1.img": b"half"})
    assert vi.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert out.count("OK ") == 2 and "SKIP (in progress)" in out
    assert "verified 1 images, 2 partitions, 0 problems, 0 unverified" in out


def test_quiet_prints_the_summary_and_no_line_per_partition(tmp_path, capsys):
    _image(tmp_path, "win-a", {"p1.img": b"a"})
    assert vi.main([str(tmp_path), "--quiet"]) == 0
    out = capsys.readouterr().out
    assert "OK " not in out and out.startswith("verified 1 images")


def test_a_corrupt_partition_a_missing_one_and_an_unverified_import_all_fail_by_name(tmp_path, capsys):
    bad = _image(tmp_path, "win-a", {"p1.img": b"a" * 100, "p2.img": b"b"})
    (bad / "p1.img").write_bytes(b"a" * 99 + b"X")
    (bad / "p2.img").unlink()
    _image(tmp_path, "win-b", {"p1.img": b"b"}, unverified=True)
    assert vi.main([str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "BAD SHA256" in captured.err and "p1.img" in captured.err
    assert "MISSING" in captured.err and "p2.img" in captured.err
    assert "UNVERIFIED" in captured.err
    assert "3 problems, 1 unverified" in captured.out


def test_a_manifest_that_is_not_json_or_has_no_partition_list_is_a_problem_not_a_pass(tmp_path, capsys):
    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "manifest.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "y").mkdir()
    (tmp_path / "y" / "manifest.json").write_text(json.dumps({"id": "y"}), encoding="utf-8")
    assert vi.main([str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert err.count("BAD MANIFEST") == 2 and "no partitions list" in err


def test_zero_images_is_exit_three_unless_it_was_expected(tmp_path, capsys):
    assert vi.main([str(tmp_path)]) == 3
    assert "NO IMAGES under" in capsys.readouterr().err
    assert vi.main([str(tmp_path), "--allow-empty"]) == 0


def test_a_root_that_is_not_a_directory_is_exit_one(tmp_path, capsys):
    assert vi.main([str(tmp_path / "nope")]) == 1
    assert "NOT A DIRECTORY" in capsys.readouterr().err


def test_running_the_file_as_a_script_exits_with_the_mains_code(tmp_path, monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["verify-images.py", str(tmp_path / "nope")])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 1
