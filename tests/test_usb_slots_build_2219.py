"""#2219 -- the stick is built with two software slots and one-sector pointers (format 2).

``tools/build_usb_clone.sh`` on a fake host (its kernel, shim and GRUB are small files; mtools, sfdisk
and syslinux are the real ones), and what is read here is **the image**, not the script:

* the software is in ``/imagesrv/a``; ``/imagesrv/b`` is there and empty; nothing boots from the old
  single place (``/imagesrv/vmlinuz``);
* each pointer is exactly one sector, at the sector ``imagesrv-usb.json`` says, and it is byte for byte
  what the server calls a pointer (``server/usbstick/slots.py``) -- the build has its own definition,
  and this is the test that fails when the two differ;
* ``slot.json`` is what the server parses, and its bytes are what the server would write and read back;
* ``--publish`` leaves in ``<data_dir>/usb/slot`` a payload ``update.read_payload`` accepts.

The boot configs are read as text: one kernel line still (principle 2), and the slot comes from the
pointer -- ``source`` in GRUB, ``INCLUDE`` inside the one LABEL in syslinux.

The pointer's bytes are spelled out here (``pointer``), and the server's modules are imported inside
the tests that compare against them: on a tree without the change, each test fails on what the image
holds, and none of them on an import at collection.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from test_usb_clone import REPO

SCRIPT = REPO / "tools" / "build_usb_clone.sh"
USB = REPO / "tools" / "usb"
KVER = "6.0.0-test2219"
P1 = 2048

TOOLS = (("bash", BASH), "mformat", "mcopy", "mmd", "mtype", "mdir", "sfdisk", "cpio", "zstd", "git", "od", "syslinux")
needs_tools = requires_native(*TOOLS, posix=True, paths=("/usr/lib/syslinux/mbr/mbr.bin",))


def pointer(loader: str, slot: str) -> bytes:
    """One sector, as tools/usb/slots.sh writes it."""
    head = {"grub": f"set slot={slot}\n",
            "syslinux": f"KERNEL /imagesrv/{slot}/vmlinuz\nINITRD /imagesrv/{slot}/initrd.img\n"}[loader]
    head += f"# imagesrv-slot-pointer {loader} -- one sector, rewritten in place (#2219)\n"
    return (head + "\n" * (512 - len(head))).encode("ascii")


# --- the configs, as text -----------------------------------------------------------------------------

def words(text: str) -> list[list[str]]:
    return [ln.split() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]


def test_grub_reads_the_slot_from_the_pointer_before_its_one_kernel_line():
    lines = words((USB / "grub.cfg.in").read_text(encoding="utf-8"))
    assert lines.count(["source", "/imagesrv/slot.cfg"]) == 1, lines
    at = lines.index(["source", "/imagesrv/slot.cfg"])
    entry = next(i for i, ln in enumerate(lines) if ln[:1] == ["menuentry"])
    assert at < entry, "the pointer is read after the entry that needs it"
    assert [ln[:2] for ln in lines if ln[:1] == ["linux"]] == [["linux", "/imagesrv/$slot/vmlinuz"]], lines
    assert [ln for ln in lines if ln[:1] == ["initrd"]] == [["initrd", "/imagesrv/$slot/initrd.img"]], lines
    assert not any(ln[:2] == ["set", "slot=a"] or ln[:2] == ["set", "slot=b"] for ln in lines), \
        "a slot named in grub.cfg itself: the pointer would not be the only thing that says it"


def test_syslinux_takes_kernel_and_initrd_from_the_pointer_inside_its_one_label():
    lines = words((USB / "syslinux.cfg.in").read_text(encoding="utf-8"))
    label = lines.index(["LABEL", "imagesrv"])
    assert [ln for ln in lines if ln[:1] == ["LABEL"]] == [["LABEL", "imagesrv"]], lines
    assert lines[label + 1] == ["INCLUDE", "/imagesrv/slot.sys"], lines[label:]
    assert lines[label + 2][0] == "APPEND", lines[label:]
    assert not [ln for ln in lines if ln[0] in ("KERNEL", "INITRD", "LINUX")], \
        "a kernel named in syslinux.cfg itself: it would be read whatever the pointer says"


@pytest.mark.parametrize("loader,slot", [("grub", "a"), ("grub", "b"), ("syslinux", "a"), ("syslinux", "b")])
def test_a_pointer_is_one_sector_of_plain_lines_and_no_quote_mark(loader, slot):
    from server.usbstick import slots
    data = slots.pointer_bytes(loader, slot)
    assert data == pointer(loader, slot), "the server and this test do not mean the same sector"
    assert len(data) == 512 and data.endswith(b"\n") and data.isascii()
    assert b'"' not in data and b"'" not in data      # #2186: an unpaired quote in a comment stopped GRUB at its prompt
    assert slots.pointer_slot(loader, data) == slot
    assert slots.pointer_slot(loader, data[:-1] + b" ") is None, "a sector that is almost a pointer was read as one"
    other = "syslinux" if loader == "grub" else "grub"
    assert slots.pointer_slot(other, data) is None


# --- the image ----------------------------------------------------------------------------------------

def build(tmp: Path, *args: str, **env: str) -> tuple[subprocess.CompletedProcess, Path | None]:
    """build_usb_clone.sh --initrd on a fake host (as tests/test_usb_bios_grub_2186.py does)."""
    host = tmp / "host"
    (host / "modules" / KVER).mkdir(parents=True)
    (host / "boot").mkdir()
    (host / "boot" / f"vmlinuz-{KVER}").write_bytes(b"fake kernel #2219\n" * 4096)
    for name in ("shim", "grub", "mok"):
        (host / name).write_bytes(f"fake {name}\n".encode() * 32)
    tree = host / "initrd-tree"
    (tree / "lib" / "modules" / KVER).mkdir(parents=True)
    (tree / "lib" / "modules" / KVER / "filler").write_bytes(os.urandom(300_000))
    # #3077: build_initramfs.sh writes the package list into the initrd; the stick build refuses one without it
    pkglist = tree / "usr" / "share" / "doc" / "licenses" / "packages.tsv"
    pkglist.parent.mkdir(parents=True)
    pkglist.write_text("firmware-amd-graphics\t20250410-2\tnon-free-firmware/kernel\tGPL-2+\n")
    initrd = host / "initrd.img"
    subprocess.run([BASH, "-o", "pipefail", "-c",
                    f"cd {posix(tree)!r} && find lib usr | cpio -o -H newc --quiet | zstd -q > {posix(initrd)!r}"],
                   check=True, timeout=60, stdin=subprocess.DEVNULL)
    run_env = {k: v for k, v in os.environ.items() if not k.startswith("USB_")}
    run_env.update(IMAGESRV_MODULES_DIR=posix(host / "modules"), IMAGESRV_KERNEL_DIR=posix(host / "boot"),
                   USB_SHIM=posix(host / "shim"), USB_GRUB=posix(host / "grub"), USB_MOKMGR=posix(host / "mok"), **env)
    out = tmp / "out"
    result = subprocess.run([BASH, posix(SCRIPT), "--out", posix(out), "--initrd", posix(initrd), *args], env=run_env,
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                            stdin=subprocess.DEVNULL)
    imgs = sorted(out.glob("imagesrv-usb-*.img"))
    return result, (imgs[0] if imgs else None)


def mtools(img: Path, tool: str, *args: str, binary: bool = False):
    out = subprocess.run([tool, "-i", f"{posix(img)}@@{P1 * 512}", *args], capture_output=True, timeout=60,
                         stdin=subprocess.DEVNULL)
    assert out.returncode == 0, (tool, args, out.stderr.decode(errors="replace"))
    return out.stdout if binary else out.stdout.decode("utf-8", errors="replace")


@pytest.fixture(scope="module")
def stick(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("slots")
    result, img = build(tmp, "--publish", posix(tmp / "data"))
    assert result.returncode == 0 and img is not None, result.stdout + result.stderr
    return {"img": img, "tmp": tmp, "host": tmp / "host", "data": tmp / "data",
            "manifest": json.loads(mtools(img, "mtype", "::/imagesrv-usb.json"))}


def sector(img: Path, n: int) -> bytes:
    with img.open("rb") as f:
        f.seek((P1 + n) * 512)
        return f.read(512)


@needs_tools
def test_the_software_is_in_slot_a_and_slot_b_is_there_and_empty(stick):
    listing = mtools(stick["img"], "mdir", "-a", "-b", "-/", "::/imagesrv")
    files = sorted(ln.strip().removeprefix("::/imagesrv/") for ln in listing.splitlines() if ln.strip())
    # the directories end in "/": slot b is there, and nothing is in it
    assert files == ["a/", "a/initrd.img", "a/slot.json", "a/vmlinuz", "b/", "slot.cfg", "slot.sys"], files
    assert mtools(stick["img"], "mtype", "::/imagesrv/a/vmlinuz", binary=True) == \
        (stick["host"] / "boot" / f"vmlinuz-{KVER}").read_bytes()
    assert mtools(stick["img"], "mtype", "::/imagesrv/a/initrd.img", binary=True) == (stick["host"] / "initrd.img").read_bytes()


@needs_tools
def test_each_pointer_is_at_the_sector_the_manifest_says_and_is_what_the_server_calls_a_pointer(stick):
    m = stick["manifest"]
    assert m.get("format") == 2, m
    assert set(m.get("pointers") or {}) == {"grub", "syslinux"}, m.get("pointers")
    seen = set()
    for loader, path in (("grub", "imagesrv/slot.cfg"), ("syslinux", "imagesrv/slot.sys")):
        at = m["pointers"][loader]
        assert at["path"] == path and isinstance(at["sector"], int) and at["sector"] > 0, at
        want = pointer(loader, "a")
        assert sector(stick["img"], at["sector"]) == want, f"sector {at['sector']} is not the {loader} pointer"
        assert mtools(stick["img"], "mtype", f"::/{path}", binary=True) == want, f"{path} is not that sector"
        seen.add(at["sector"])
    assert len(seen) == 2


@needs_tools
def test_slot_json_is_what_the_server_parses_and_its_bytes_are_what_the_server_writes(stick):
    raw = mtools(stick["img"], "mtype", "::/imagesrv/a/slot.json", binary=True)
    from server.usbstick import slots
    slot = slots.parse_slot(raw, "slot a")
    assert (slot.name, slot.seq, slot.version) == ("a", 1, stick["manifest"]["version"]), slot
    for name, sha, size in slot.files:
        data = mtools(stick["img"], "mtype", f"::/imagesrv/a/{name}", binary=True)
        assert (hashlib.sha256(data).hexdigest(), len(data)) == (sha, size), name
    assert slot.document() == raw, "the build and the server do not write the same slot.json"


@needs_tools
def test_the_server_reads_the_built_stick_as_booting_slot_a(stick, tmp_path):
    root = tmp_path / "boot"
    (root / "imagesrv" / "a").mkdir(parents=True)
    (root / "imagesrv" / "b").mkdir()
    for path in ("imagesrv/slot.cfg", "imagesrv/slot.sys", "imagesrv/a/slot.json"):
        (root / path).write_bytes(mtools(stick["img"], "mtype", f"::/{path}", binary=True))
    from server.usbstick import slots
    layout = slots.read_layout(root, stick["manifest"])
    assert layout.active == "a" and layout.pointing == {"grub": "a", "syslinux": "a"}, layout
    assert layout.slots["a"].version == stick["manifest"]["version"] and layout.slots["b"] is None
    assert layout.sectors == {ld: stick["manifest"]["pointers"][ld]["sector"] for ld in ("grub", "syslinux")}


@needs_tools
def test_the_configs_in_the_image_read_the_pointers(stick):
    grub = mtools(stick["img"], "mtype", "::/EFI/debian/grub.cfg")
    assert re.search(r"^source /imagesrv/slot\.cfg$", grub, re.M) and "/imagesrv/$slot/vmlinuz" in grub, grub
    for copy in ("EFI/BOOT/grub.cfg", "boot/grub/grub.cfg"):
        assert mtools(stick["img"], "mtype", f"::/{copy}") == grub, copy
    sysl = mtools(stick["img"], "mtype", "::/syslinux/syslinux.cfg")
    assert re.search(r"^\s*INCLUDE /imagesrv/slot\.sys$", sysl, re.M), sysl


@needs_tools
def test_publish_leaves_the_software_where_the_server_takes_an_update_from(stick):
    published = stick["data"] / "usb" / "slot"
    assert sorted(p.name for p in published.iterdir()) == ["initrd.img", "slot.json", "vmlinuz"] if published.is_dir() \
        else False, f"--publish left no software in {published}"
    from server.usbstick import update
    payload = update.read_payload(stick["data"])
    assert payload.slot.version == stick["manifest"]["version"]
    for name, sha, size in payload.slot.files:
        data = (payload.directory / name).read_bytes()
        assert (hashlib.sha256(data).hexdigest(), len(data)) == (sha, size), name
        assert data == mtools(stick["img"], "mtype", f"::/imagesrv/a/{name}", binary=True), name
    assert sorted(p.name for p in payload.directory.iterdir()) == ["initrd.img", "slot.json", "vmlinuz"]


@needs_tools
def test_the_boot_partition_has_room_for_the_second_slot(stick):
    free = int(re.search(r"([\d ]+) bytes free", mtools(stick["img"], "mdir", "::/")).group(1).replace(" ", ""))
    held = sum(len(mtools(stick["img"], "mtype", f"::/imagesrv/a/{n}", binary=True)) for n in ("vmlinuz", "initrd.img"))
    assert free >= held * 115 // 100 + (1 << 20), (free, held)


@requires_native(*TOOLS, "grub-mkimage", posix=True,
                 paths=("/usr/lib/grub/i386-pc/boot.img", "/usr/lib/grub/i386-pc/diskboot.img"))
def test_a_stick_with_grub_for_bios_has_one_pointer(tmp_path_factory):
    result, img = build(tmp_path_factory.mktemp("grubslots"), USB_BIOS_LOADER="grub")
    assert result.returncode == 0 and img is not None, result.stdout + result.stderr
    manifest = json.loads(mtools(img, "mtype", "::/imagesrv-usb.json"))
    assert set(manifest.get("pointers") or {}) == {"grub"}, manifest.get("pointers")
    assert sector(img, manifest["pointers"]["grub"]["sector"]) == pointer("grub", "a")
    assert "slot.sys" not in mtools(img, "mdir", "-b", "::/imagesrv")
