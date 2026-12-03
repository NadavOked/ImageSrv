"""כיסוי tools/iso/install-test.py מול ISO אמיתי: `extract` ו-`build_fat32_stick` (#2761).

מי שבונה כאן את ה-ISO הוא xorriso עצמו (כמו `test_iso_sbom_2999.py`), ומי שבונה את המקל הוא `build_fat32_stick` עם sfdisk
ו-mtools אמיתיים: אין QEMU, אין root, הכול קבצים. נבדק מה שנכתב על המקל: ה-grub.cfg עם המסוף הטורי, קישור סמלי
שהפך לקובץ טקסט (כמו ש-Rufus כותב), תווית FAT של 11 תווים, וטבלת GPT עם מחיצה אחת.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "iso" / "install-test.py"
_spec = importlib.util.spec_from_file_location("install_test_iso_under_test", SCRIPT)
it = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(it)

TOOLS = ("xorriso", "mformat", "mcopy", "mdir", "mlabel", "mtype")
pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or any(shutil.which(t) is None for t in TOOLS)
    or shutil.which("sfdisk", path=os.environ.get("PATH", "") + ":/usr/sbin:/sbin") is None,
    reason="needs xorriso, mtools and sfdisk (the public CI installs them)")

GRUB_CFG = "menuentry 'install' {\n  linux /live/vmlinuz imagesrv.mode=installer --- quiet\n  initrd /live/initrd.img\n}\n"


def _iso(tmp_path, *, grub=GRUB_CFG, big=True, marker=True, name="x.iso"):
    tree = tmp_path / ("tree-" + name)
    (tree / "live").mkdir(parents=True)
    (tree / "boot" / "grub").mkdir(parents=True)
    (tree / "live" / "vmlinuz").write_bytes(b"k" * ((2 << 20) if big else 10))
    (tree / "live" / "initrd.img").write_bytes(b"i" * ((2 << 20) if big else 10))
    (tree / "boot" / "grub" / "grub.cfg").write_text(grub, encoding="utf-8")
    if marker:
        (tree / "imagesrv-iso.json").write_text('{"imagesrv": "test"}', encoding="utf-8")
    os.symlink("vmlinuz", tree / "live" / "kernel-link")
    iso = tmp_path / name
    done = subprocess.run(["xorriso", "-as", "mkisofs", "-R", "-o", str(iso), str(tree)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120)
    assert done.returncode == 0, done.stderr
    return str(iso)


def _mtools(img, *args):
    done = subprocess.run([args[0], "-i", f"{img}@@{it.PART_OFFSET}", *args[1:]], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def test_extract_takes_the_kernel_and_initrd_out_of_the_iso_and_replaces_old_files(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "vmlinuz").write_bytes(b"old")
    kernel, initrd = it.extract(_iso(tmp_path), str(out))
    assert os.path.getsize(kernel) == os.path.getsize(initrd) == 2 << 20
    assert Path(kernel).read_bytes()[:4] == b"kkkk" and Path(initrd).read_bytes()[:4] == b"iiii"


def test_extract_of_an_iso_whose_kernel_is_a_stub_or_missing_is_not_run(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(it.NotRun, match="could not take /live/vmlinuz"):
        it.extract(_iso(tmp_path, big=False, name="small.iso"), str(out))
    empty = tmp_path / "empty.iso"
    subprocess.run(["xorriso", "-as", "mkisofs", "-o", str(empty), str(tmp_path / "out")], capture_output=True,
                   stdin=subprocess.DEVNULL, check=True, timeout=60)
    with pytest.raises(it.NotRun, match="could not take"):
        it.extract(str(empty), str(out))


def test_build_fat32_stick_copies_the_iso_as_rufus_does_with_the_serial_console_added(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    img, links = it.build_fat32_stick(_iso(tmp_path), str(out))
    assert links == [os.path.join("live", "kernel-link")]
    listing = _mtools(img, "mdir", "-/", "::")
    assert it.FAT_LABEL in listing and "imagesrv-iso.json" in _mtools(img, "mdir", "::/")
    cfg = _mtools(img, "mtype", "::/boot/grub/grub.cfg")
    assert " console=ttyS0,115200 INSTALLER_BIN=/bin/sh --- quiet" in cfg and cfg.count("console=ttyS0") == 1
    assert _mtools(img, "mtype", "::/live/kernel-link") == "vmlinuz"        # the link's target, as a small text file
    assert _mtools(img, "mtype", "::/imagesrv-iso.json") == '{"imagesrv": "test"}'
    table = subprocess.run([it.tool("sfdisk"), "-d", img], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60).stdout
    assert "label: gpt" in table and table.count(f"{img}1") == 1 and not os.path.exists(os.path.join(out, "fat-tree"))


def test_build_fat32_stick_a_second_time_starts_clean(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    iso = _iso(tmp_path)
    first, _ = it.build_fat32_stick(iso, str(out))
    (out / "fat-tree").mkdir()
    (out / "fat-tree" / "stale").write_text("left over from a run that died", encoding="utf-8")
    second, links = it.build_fat32_stick(iso, str(out))
    assert first == second and links and "stale" not in _mtools(second, "mdir", "::/")


def test_build_fat32_stick_without_the_serial_console_anchor_or_the_marker_file_is_not_run(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(it.NotRun, match="no ' --- quiet'"):
        it.build_fat32_stick(_iso(tmp_path, grub="menuentry 'x' { linux /live/vmlinuz }\n", name="noanchor.iso"), str(out))
    with pytest.raises(it.NotRun, match="mdir imagesrv-iso.json failed"):
        it.build_fat32_stick(_iso(tmp_path, marker=False, name="nomarker.iso"), str(out))


def test_build_fat32_stick_of_a_file_that_is_not_an_iso_or_an_iso_without_grub_cfg_is_not_run_4614(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    junk = tmp_path / "junk.iso"
    junk.write_bytes(b"not an iso")
    with pytest.raises(it.NotRun, match=r"junk\.iso has no boot/grub/grub\.cfg"):
        it.build_fat32_stick(str(junk), str(out))
    nogrub = tmp_path / "tree-nogrub"
    (nogrub / "live").mkdir(parents=True)
    (nogrub / "live" / "vmlinuz").write_bytes(b"k")
    iso = tmp_path / "nogrub.iso"
    done = subprocess.run(["xorriso", "-as", "mkisofs", "-R", "-o", str(iso), str(nogrub)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120)
    assert done.returncode == 0, done.stderr
    with pytest.raises(it.NotRun, match=r"nogrub\.iso has no boot/grub/grub\.cfg"):
        it.build_fat32_stick(str(iso), str(out))
