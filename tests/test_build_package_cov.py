"""כיסוי tools/drivers/build-package.py (#959) בתוך התהליך.

`test_driver_package_tool.py` מריץ אותו כתהליך-בן (והעלאה אמיתית לשרת), ושם הראיה שהפורמט תואם. כיסוי אינו רואה
תהליך-בן, ולכן כאן אותן הכרעות בקריאה ישירה, ועוד כל סירוב בשמו. כלי הפריסה (`cabextract`, `7z`, `expand.exe`) הם
סקריפטים קטנים שפורשים קבצים בפועל: נבדק מה הכלי מחליט כשהם מצליחים, נכשלים, או "מצליחים" בלי לפרוש דבר.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tarfile
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "drivers" / "build-package.py"
_spec = importlib.util.spec_from_file_location("build_package_under_test", SCRIPT)
bp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bp)

NET_INF = 'Class=Net\n%A% = A.ndi, PCI\\VEN_8086&DEV_15BC&SUBSYS_1\n%B% = B.ndi, PCI\\VEN_8086&DEV_15BD\n'
AHCI_INF = 'Class = "HDC"\n%A% = A.inst, PCI\\VEN_8086&DEV_A352\n'
GPU_INF = "Class=Display\n%G% = G.inst, PCI\\VEN_8086&DEV_3E92\n"

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="shell-script stand-ins for the extractors")


def _exe(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def _args(**kw):
    base = dict(source="x", model="EliteDesk 800", vendor="HP", name=None, version=None, description=None, out=None)
    base.update(kw)
    return argparse.Namespace(**base)


@pytest.fixture
def pack(tmp_path):
    root = tmp_path / "pack"
    (root / "net").mkdir(parents=True)
    (root / "net" / "nic.inf").write_bytes(b"\xff\xfe" + NET_INF.encode("utf-16-le"))
    (root / "net" / "nic.sys").write_bytes(b"MZ nic")
    (root / "ahci.inf").write_text(AHCI_INF, encoding="utf-8")
    (root / "gpu.inf").write_text(GPU_INF, encoding="utf-8")
    (root / "noclass.inf").write_text("; nothing\n", encoding="utf-8")
    return root


# ---- INF reading ------------------------------------------------------------------------------------------------------

def test_read_inf_handles_both_utf16_orders_utf8_bom_and_a_legacy_codepage(tmp_path):
    p = tmp_path / "a.inf"
    p.write_bytes(b"\xff\xfe" + "Class=Net".encode("utf-16-le"))
    assert bp.read_inf(p) == "Class=Net"
    p.write_bytes(b"\xfe\xff" + "Class=Net".encode("utf-16-be"))
    assert bp.read_inf(p) == "Class=Net"
    p.write_bytes(b"\xef\xbb\xbfClass=Net")
    assert bp.read_inf(p) == "Class=Net"
    p.write_bytes(b"; caf\xe9\nClass=Net")                       # not UTF-8: cp1252, never a crash
    assert bp.read_inf(p) == "; café\nClass=Net"


def test_scan_inf_lowercases_the_class_and_dedupes_and_sorts_the_pci_ids():
    klass, ids = bp.scan_inf('Class = "Net"\nPCI\\VEN_8086&DEV_15BD\nPCI\\VEN_8086&DEV_15BC&SUBSYS_1\npci\\ven_8086&dev_15bd\n'.replace("pci\\ven", "PCI\\VEN"))
    assert klass == "net" and ids == ["8086:15bc", "8086:15bd"]
    assert bp.scan_inf("; no class, no ids") == ("", [])


# ---- collect ----------------------------------------------------------------------------------------------------------

def test_collect_keeps_ids_of_network_and_storage_infs_and_counts_what_it_skipped(pack):
    files, ids, skipped = bp.collect(pack)
    assert ids == ["8086:15bc", "8086:15bd", "8086:a352"]               # the Display INF's id is not in the inventory
    assert skipped == {"display": 1, "?": 1}
    assert files == sorted(files) and "net/nic.sys" in files


def test_collect_refuses_a_manifest_json_a_hostile_path_and_an_empty_source(tmp_path):
    only_manifest = tmp_path / "m"
    only_manifest.mkdir()
    (only_manifest / "manifest.json").write_text("{}", encoding="utf-8")
    with pytest.raises(bp.Refusal, match="manifest.json"):
        bp.collect(only_manifest)
    unicode_name = tmp_path / "u"
    unicode_name.mkdir()
    (unicode_name / "דרייבר.sys").write_bytes(b"x")
    with pytest.raises(bp.Refusal, match="נתיב שהשרת לא יקבל"):
        bp.collect(unicode_name)
    empty = tmp_path / "e"
    empty.mkdir()
    with pytest.raises(bp.Refusal, match="אין קבצים"):
        bp.collect(empty)


def test_collect_refuses_more_files_or_more_pci_ids_than_the_server_takes(pack, monkeypatch):
    monkeypatch.setattr(bp, "FILES_LIMIT", 2)
    with pytest.raises(bp.Refusal, match=r"5 קבצים.*עד 2"):
        bp.collect(pack)
    monkeypatch.setattr(bp, "FILES_LIMIT", 100)
    monkeypatch.setattr(bp, "PCI_ANY_LIMIT", 1)
    with pytest.raises(bp.Refusal, match="מזהי PCI"):
        bp.collect(pack)


# ---- manifest and tar -------------------------------------------------------------------------------------------------

def test_slug_is_ascii_lowercase_dashes_and_at_most_64():
    assert bp.slug("HP  EliteDesk_800 G6!") == "hp-elitedesk-800-g6"
    assert bp.slug("דגם") == ""
    assert len(bp.slug("a" * 100)) == 64


def test_build_manifest_writes_a_model_rule_and_a_pci_rule_and_hashes_each_file(pack):
    files, ids, _ = bp.collect(pack)
    m = bp.build_manifest(_args(version="SP150"), pack, files, ids, inf_count=4)
    assert m["name"] == "hp-eliteDesk-800".lower() and m["schema"] == 1
    assert m["match"] == [{"vendor": "HP", "model": "EliteDesk 800"}, {"pci_any": ids}]
    assert "driver pack SP150" in m["description"] and "4 INF" in m["description"]
    nic = next(f for f in m["files"] if f["path"] == "net/nic.sys")
    assert nic["sha256"] == hashlib.sha256(b"MZ nic").hexdigest()


def test_build_manifest_without_a_vendor_has_only_the_pci_rule_and_without_anything_it_refuses(pack):
    _files, ids, _ = bp.collect(pack)
    only_pci = bp.build_manifest(_args(vendor=None, name="my-pack", description="d"), pack, ["ahci.inf"], ids, 1)
    assert only_pci["match"] == [{"pci_any": ids}] and only_pci["description"] == "d"
    with pytest.raises(bp.Refusal, match="אין על מה להתאים"):
        bp.build_manifest(_args(vendor=None), pack, ["ahci.inf"], [], 1)


def test_build_manifest_refuses_a_name_the_server_would_refuse_and_a_manifest_it_would_reject(pack, monkeypatch):
    with pytest.raises(bp.Refusal, match="שם החבילה"):
        bp.build_manifest(_args(vendor=None, model="דגם"), pack, ["ahci.inf"], ["8086:a352"], 1)
    monkeypatch.setattr(bp, "validate_manifest", lambda _m: "rule 3 is not a rule")
    with pytest.raises(bp.Refusal, match="rule 3 is not a rule"):
        bp.build_manifest(_args(), pack, ["ahci.inf"], ["8086:a352"], 1)


def test_write_tar_is_one_folder_with_the_manifest_first_and_only_regular_files(pack, tmp_path):
    files, ids, _ = bp.collect(pack)
    m = bp.build_manifest(_args(), pack, files, ids, 3)
    out = tmp_path / "o.tar"
    bp.write_tar(m, pack, out)
    with tarfile.open(out) as tar:
        names = tar.getnames()
        assert names[0] == f"{m['name']}/manifest.json"
        assert sorted(names[1:]) == sorted(f"{m['name']}/{f}" for f in files)
        assert all(i.isfile() for i in tar.getmembers())
        assert json.loads(tar.extractfile(names[0]).read())["name"] == m["name"]


# ---- the extractors ----------------------------------------------------------------------------------------------------

def test_the_extractor_on_windows_is_expand_exe_from_system32_and_not_the_coreutils_one(tmp_path, monkeypatch):
    system = tmp_path / "Windows" / "System32"
    system.mkdir(parents=True)
    (system / "expand.exe").write_bytes(b"")
    monkeypatch.setattr(bp.sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    assert bp._extractor() == [str(system / "expand.exe"), "-F:*"]


def test_the_extractor_falls_back_to_cabextract_then_7z_then_none(monkeypatch):
    monkeypatch.setattr(bp.sys, "platform", "linux")
    monkeypatch.setattr(bp.shutil, "which", lambda n: "/x/cabextract" if n == "cabextract" else None)
    assert bp._extractor()[0] == "cabextract"
    monkeypatch.setattr(bp.shutil, "which", lambda n: "/x/7za" if n == "7za" else None)
    assert bp._extractor()[0] == "7za"
    monkeypatch.setattr(bp.shutil, "which", lambda n: None)
    assert bp._extractor() is None
    # on Windows without System32\expand.exe the search continues to the others instead of failing
    monkeypatch.setattr(bp.sys, "platform", "win32")
    monkeypatch.setenv("SystemRoot", "/no/such/root")
    assert bp._extractor() is None


@pytest.fixture
def cab(tmp_path):
    path = tmp_path / "x.cab"
    path.write_bytes(b"MSCF-not-really" * 10)
    dest = tmp_path / "dest"
    dest.mkdir()
    return path, dest


def test_extract_cab_with_no_tool_names_what_to_install(cab, monkeypatch):
    monkeypatch.setattr(bp, "_extractor", lambda: None)
    with pytest.raises(bp.Refusal, match="אין כלי לפריסת CAB"):
        bp.extract_cab(*cab)


@posix_only
def test_extract_cab_with_cabextract_and_with_7z_builds_each_tools_command_line(cab, tmp_path, monkeypatch):
    path, dest = cab
    bindir = tmp_path / "bin"
    bindir.mkdir()
    # both stand-ins unpack one file into the directory they were given, where each tool takes it
    _exe(bindir, "cabextract", 'while [ $# -gt 2 ]; do shift; done; echo drv > "$1/a.inf"\n')   # cabextract -q -d DEST CAB
    _exe(bindir, "7z", 'for a; do case "$a" in -o*) d="${a#-o}";; esac; done; echo drv > "$d/b.inf"\n')
    # only the stand-ins on PATH: a real cabextract installed on the machine (the testrunner has one) must not win after the stub is removed
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.setattr(bp.sys, "platform", "linux")
    bp.extract_cab(path, dest)
    assert (dest / "a.inf").exists()
    (bindir / "cabextract").unlink()
    bp.extract_cab(path, dest)
    assert (dest / "b.inf").exists()


@posix_only
def test_extract_cab_with_expand_exe_passes_the_cab_then_the_destination(cab, tmp_path, monkeypatch):
    path, dest = cab
    exe = tmp_path / "expand.exe"
    _exe(tmp_path, "expand.exe", 'echo drv > "$3/c.inf"\n')                    # expand.exe -F:* CAB DEST
    monkeypatch.setattr(bp, "_extractor", lambda: [str(exe), "-F:*"])
    bp.extract_cab(path, dest)
    assert (dest / "c.inf").exists()


@posix_only
def test_extract_cab_refusals_a_failing_tool_an_empty_result_and_a_copy_of_the_input(cab, tmp_path, monkeypatch):
    path, dest = cab
    bindir = tmp_path / "bin"
    bindir.mkdir()
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(bp, "_extractor", lambda: ["cabextract", "-q", "-d"])
    _exe(bindir, "cabextract", 'echo "not a cabinet" >&2; exit 2\n')
    with pytest.raises(bp.Refusal, match=r"נכשלה.*יצא 2.*not a cabinet"):
        bp.extract_cab(path, dest)
    _exe(bindir, "cabextract", "exit 0\n")
    with pytest.raises(bp.Refusal, match="לא פרש אף קובץ"):
        bp.extract_cab(path, dest)
    # expand.exe on a non-CAB exits 0 and copies the file: exit 0 is not evidence
    _exe(bindir, "cabextract", 'while [ $# -gt 2 ]; do shift; done; cp "$2" "$1/x.cab"\n')
    with pytest.raises(bp.Refusal, match="העתיק את x.cab"):
        bp.extract_cab(path, dest)


# ---- run / __main__ -----------------------------------------------------------------------------------------------------

def test_run_builds_a_tar_from_a_directory_and_prints_the_summary(pack, tmp_path, capsys):
    out = tmp_path / "out.tar"
    assert bp.run([str(pack), "--vendor", "HP", "--model", "EliteDesk 800", "--version", "5", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "hp-elitedesk-800" in text and "מזהי PCI:   3" in text and "דולגו: ?=1, display=1" in text
    assert f"sha256:     {hashlib.sha256(out.read_bytes()).hexdigest()}" in text


def test_run_without_vendor_and_without_ids_says_so_and_names_the_tar_after_the_package(tmp_path, monkeypatch, capsys):
    src = tmp_path / "src"
    src.mkdir()
    (src / "a.inf").write_text(GPU_INF, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(bp.Refusal, match="אין על מה להתאים"):
        bp.run([str(src), "--model", "X"])
    (src / "b.inf").write_text(AHCI_INF, encoding="utf-8")
    assert bp.run([str(src), "--model", "Box One"]) == 0
    text = capsys.readouterr().out
    assert "(בלי vendor — אין כלל דגם)" in text and (tmp_path / "box-one.tar").exists()


@posix_only
def test_run_from_a_cab_file_extracts_into_a_temp_dir(tmp_path, monkeypatch, capsys):
    path = tmp_path / "pack.cab"
    path.write_bytes(b"MSCF" * 8)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _exe(bindir, "cabextract", f'while [ $# -gt 2 ]; do shift; done; printf %s "{NET_INF}" > "$1/n.inf"\n')
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setattr(bp.sys, "platform", "linux")
    assert bp.run([str(path), "--vendor", "HP", "--model", "M", "--out", str(tmp_path / "o.tar")]) == 0
    assert "מזהי PCI:   2" in capsys.readouterr().out


def test_run_refuses_a_source_that_is_neither_a_directory_nor_a_cab(tmp_path):
    f = tmp_path / "x.zip"
    f.write_bytes(b"PK")
    with pytest.raises(bp.Refusal, match="אינו תיקייה ואינו קובץ .cab"):
        bp.run([str(f), "--model", "M"])


def test_running_the_file_as_a_script_prints_a_refusal_in_name_and_exits_one(tmp_path, monkeypatch, capsys):
    import runpy
    monkeypatch.setattr(sys, "argv", ["build-package.py", str(tmp_path / "nope"), "--model", "M"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 1
    assert capsys.readouterr().err.startswith("build-package: ")
