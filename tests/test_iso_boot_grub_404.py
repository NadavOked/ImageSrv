"""#404: the GRUB side of a one-time ISO boot -- the file that is generated for a machine the server
said to boot from an ISO, and the El Torito check that tells a bootable ISO from a data ISO.

Nothing sets ``iso_boot`` in the answer yet (the server side is the next slice), so these tests are
what keeps the generator honest until a machine does."""

from __future__ import annotations

import re

import pytest

from boot.grub_menu import ISO, ISO_LOADER_BIOS_PATH, ISO_LOADER_PATH, LOCAL, GrubConfig, decide, render
from server.library import isos

CFG = GrubConfig(server_base="http://10.44.12.10:7712")
ISO_ID = "iso_ab12cd"


def answer(**overrides) -> dict:
    base = {"schema": 1, "known": True, "role": "classroom", "task": None, "session": None,
            "iso_boot": {"id": ISO_ID}}
    base.update(overrides)
    return base


def test_a_known_machine_with_an_iso_boot_gets_the_iso_entry_first_and_the_local_disk_after_it():
    assert decide(answer()).action == ISO
    text = render(answer(), CFG)
    assert "set default=iso" in text and "set timeout=0" in text and "set timeout_style=hidden" in text
    assert text.index('--id iso {') < text.index("--id local {")
    assert f"chainloader (http,10.44.12.10:7712){ISO_LOADER_PATH}" in text
    # Legacy BIOS (#404, owner 01/12): the same iPXE as a .lkrn that GRUB loads with linux16
    assert f"linux16 (http,10.44.12.10:7712){ISO_LOADER_BIOS_PATH}" in text
    assert f"# iso: {ISO_ID}" in text


def test_the_iso_file_carries_no_kernel_line_and_nothing_of_the_machine():
    text = render(answer(role="build"), CFG)
    for forbidden in ("linux (", "initrd (", "imagesrv.server", "imagesrv.mode", "b4:2e", "build"):
        assert forbidden not in text, forbidden


def test_every_way_the_iso_does_not_load_ends_on_the_local_disk():
    text = render(answer(), CFG)
    entry = text[text.index("--id iso {"):text.index("--id local {")]
    assert "function chain_local" in text and "function try_local" in text
    # retries are bounded and the exhausted retry falls to the local disk, as for the agent entry
    assert "for attempt in 1 2 3" in entry and "sleep --interruptible 3\n        try_local" in entry
    # a loader that returns without booting also ends on the local disk, with a line that says so
    assert entry.index("    boot\n") < entry.rindex("try_local")
    assert 'if [ "$grub_platform" = "efi" ]; then' in entry and "Falling back after a short delay." in entry
    # the retry flag is a valid GRUB variable name (a hyphen is not)
    assert re.search(r"\bimagesrv_iso_loader_loaded\b", entry)


def test_the_generated_file_is_ascii():
    text = render(answer(), CFG)
    assert text.isascii()


@pytest.mark.parametrize("extra", [
    {"task": {"type": "clone_to_disk"}},
    {"session": {"state": "open"}},
    {"boot_guard": "exhausted"},
    {"known": False},
])
def test_a_task_a_round_a_cloner_a_boot_guard_or_an_unknown_machine_never_gets_the_iso(extra):
    assert decide(answer(**extra)).action != ISO
    assert "--id iso " not in render(answer(**extra), CFG)


@pytest.mark.parametrize("value", [
    None, True, "iso_ab12cd", ["iso_ab12cd"], {}, {"id": None}, {"id": 5}, {"id": "iso_AB12CD"},
    {"id": "iso_ab12c"}, {"id": "iso_ab12cde"}, {"id": "iso_ab12cd\n"}, {"id": "iso_ab12cd; reboot"},
    {"id": "../iso_ab12cd"}, {"id": "img_ab12cd"},
])
def test_a_malformed_iso_boot_is_ignored_and_the_machine_gets_its_usual_decision(value):
    usual = render(answer(iso_boot=None), CFG)
    assert render(answer(iso_boot=value), CFG) == usual
    assert decide(answer(iso_boot=value)).action != ISO


def test_without_the_key_nothing_changes_for_a_machine_with_no_task():
    assert decide(answer(iso_boot=None)).action in (LOCAL, "agent")
    assert render({k: v for k, v in answer().items() if k != "iso_boot"}, CFG) == render(answer(iso_boot=None), CFG)


# --- El Torito -----------------------------------------------------------------------------------


def _iso_bytes(*, boot: bool) -> bytes:
    data = bytearray(20 * isos.SECTOR)
    data[isos.PVD_AT:isos.PVD_AT + 7] = b"\x01CD001\x01"
    if boot:
        data[isos.BOOT_AT:isos.BOOT_AT + len(isos.BOOT_RECORD)] = isos.BOOT_RECORD
    return bytes(data)


def test_a_boot_record_is_told_from_a_data_iso(tmp_path):
    bootable, data = tmp_path / "b.iso", tmp_path / "d.iso"
    bootable.write_bytes(_iso_bytes(boot=True))
    data.write_bytes(_iso_bytes(boot=False))
    assert isos.boot_record_present(bootable) is True
    assert isos.boot_record_present(data) is False


def test_a_file_that_could_not_be_read_is_not_checked_not_not_bootable(tmp_path):
    assert isos.boot_record_present(tmp_path / "missing.iso") is None
    short = tmp_path / "short.iso"
    short.write_bytes(b"x" * 100)
    assert isos.boot_record_present(short) is False


def test_the_library_listing_says_bootable_from_the_file_and_none_when_the_file_is_gone(tmp_path):
    store = isos.IsoStore(tmp_path)
    for name, boot in (("Win", True), ("Tools", False)):
        temp = tmp_path / f"{name}.tmp"
        raw = _iso_bytes(boot=boot)
        temp.write_bytes(raw)
        store.admit(temp, name=name, folder="", filename=f"{name}.iso", size=len(raw),
                    sha256=isos.file_sha256(temp) if temp.exists() else "", user="admin")
    by_name = {m["name"]: m for m in store.list()}
    assert by_name["Win"]["bootable"] is True and by_name["Tools"]["bootable"] is False
    (tmp_path / isos.DIRNAME / by_name["Win"]["id"] / isos.FILE).unlink()
    gone = {m["name"]: m for m in store.list()}["Win"]
    assert gone["present"] is False and gone["bootable"] is None


# --- cloners: Legacy BIOS, no local disk (owner 01/12) ------------------------------------------


def test_a_cloner_gets_the_iso_entry_and_its_every_failure_falls_to_the_agent_not_to_a_disk():
    cloner = answer(role="cloner")
    assert decide(cloner).action == ISO and decide(cloner).offer_local is False
    text = render(cloner, CFG)
    assert "--id iso {" in text and "linux16 (http,10.44.12.10:7712)/boot/ipxe.lkrn" in text
    # no local system to go back to: no local entry, no chain_local, no try_local anywhere
    assert "--id local" not in text and "chainloader (hd" not in text
    assert "try_local" not in text and "chain_local" not in text
    # today's path for a cloner is the agent: it is a function in the file, and the entry ends on it
    assert "function try_agent {" in text and "imagesrv.server=" in text
    entry = text[text.index("--id iso {"):]
    assert entry.count("try_agent") == 3, "two retry loops and the loader that returned"


def test_a_cloner_with_a_round_or_a_task_is_not_sent_to_the_installer():
    for extra in ({"task": {"type": "clone_to_disk"}}, {"session": {"state": "open"}}):
        assert decide(answer(role="cloner", **extra)).action != ISO


def test_the_cloner_file_is_ascii_and_its_kernel_line_is_the_clean_one_of_today():
    text = render(answer(role="cloner"), CFG)
    assert text.isascii()
    today = render(answer(role="cloner", iso_boot=None), CFG)
    kernel = [line for line in today.splitlines() if line.strip().startswith("if linux (http")][0].strip()[3:]
    assert kernel in text, "the agent fallback carries exactly today's kernel line"
    for forbidden in ("iso_ab12cd", "b4:2e"):
        assert not any(forbidden in line for line in text.splitlines() if "linux (" in line or "initrd (" in line)
