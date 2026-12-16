"""#3127 -- the last touch points of the system / processes / services area that said nothing about time or ending
(touch map A-SYS-13, A-TIME-06, B-SYS-02, B-SYS-10, B-SYS-12, C-SYS-17).

* **A-SYS-13** (`server/system/bootsplash.py`): the boot screen says after how long it was up, and how the watch ended
  (the DCUI took tty1 / the mode was unknown / the watch ran out and the DCUI never came).
* **A-TIME-06** (`server/agent/api.py`, the file-path cache): a miss of the cache is one library scan; its time is a line.
  A hit is not a scan and says nothing.
* **B-SYS-02** (`agent/init`): the efivarfs mount says its rc and ms.
* **B-SYS-10** (`agent/lib/core/roundbeep.sh`): a tune says how long it took (and a tune the speaker refused says rc=1).
* **B-SYS-12** (`agent/lib/hw/diskuevent.sh`): the uevent listener, when it ends, says how long it lived and its rc.
* **C-SYS-17** (`tools/server-upgrade.sh` `drop_marker`): the marker's two syncs say how long they took.

Not changed, and why: C-SYS-12 (WatchdogSec) was decided out (Zeus 01/12); C-SYS-21 (`NTPSynchronized` unknown counts as
"yes") is the strict direction on purpose and the line already says the value it used; C-SYS-14 (journald eviction) runs
inside systemd -- a comment in `deploy/journald-imagesrv.conf` says what to read on a real server.

**Negative control:** `server/system/bootsplash.py`, `server/agent/api.py`, `agent/init`, `agent/lib/core/roundbeep.sh`,
`agent/lib/hw/diskuevent.sh` and `tools/server-upgrade.sh` back to the base -- every test here fails (no line).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from native import requires_native
from test_agent import AGENT, BASH, posix
from test_server_boot_splash import Clock, _machine
from test_timeouts import run_sh

from server.system import bootsplash

TOUCH_LOG = "imagesrv.touch"


# --- A-SYS-13 ---------------------------------------------------------------------------------------------------------


def test_the_boot_screen_says_how_long_until_it_was_up_and_that_the_dcui_never_came(tmp_path, monkeypatch, capsys):
    _machine(tmp_path, monkeypatch)
    monkeypatch.setattr(bootsplash, "tty_is_graphics", lambda tty: False)
    clock = Clock()
    assert bootsplash.run(clock, clock.sleep) == 0
    out = capsys.readouterr().out
    assert re.search(r"the boot screen is up \(.*\) after \d+\.\ds", out), out
    assert re.search(r"the watch ended after \d+\.\ds and the DCUI never took tty1", out), out


def test_the_dcui_taking_tty1_says_how_long_the_screen_was_up(tmp_path, monkeypatch, capsys):
    _machine(tmp_path, monkeypatch)
    monkeypatch.setattr(bootsplash, "WATCH_S", 60.0)
    answers = iter([False, False, True])
    monkeypatch.setattr(bootsplash, "tty_is_graphics", lambda tty: next(answers))
    clock = Clock()
    assert bootsplash.run(clock, clock.sleep) == 0
    out = capsys.readouterr().out
    assert re.search(r"the DCUI has tty1 -- done, the boot screen was up \d+\.\ds", out), out
    assert "never took tty1" not in out


# --- A-TIME-06 --------------------------------------------------------------------------------------------------------


def test_a_miss_of_the_file_path_cache_is_one_timed_scan_and_a_hit_says_nothing(server, monkeypatch, caplog):
    from conftest import MANIFEST_256
    from server.agent import api
    monkeypatch.setattr(api, "FILE_PATH_TTL_S", 3600.0)
    name = next(p["file"] for p in MANIFEST_256["partitions"] if p.get("file"))
    with caplog.at_level(logging.INFO, logger=TOUCH_LOG):
        for k in range(5):
            got = server["anon"].get(f"/api/v1/images/img_7f3a91/files/{name}", headers={"Range": f"bytes={k}-{k}"})
            assert got.status_code == 206
    scans = [r.getMessage() for r in caplog.records if r.getMessage().startswith("touch image file path scan:")]
    assert len(scans) == 1, scans
    assert re.search(r"ms=\d+ found=True", scans[0]), scans[0]


# --- B-SYS-02 ---------------------------------------------------------------------------------------------------------


@requires_native(("bash", BASH))
def test_the_efivarfs_mount_says_its_rc_and_ms_and_a_refused_mount_is_still_said_by_name(tmp_path):
    text = (AGENT / "init").read_text(encoding="utf-8")
    block = text[text.index("if [ -d /sys/firmware/efi ]; then"):]
    block = block[:block.index("\nfi\n") + 4]
    efi = tmp_path / "efi"
    efi.mkdir()
    block = block.replace("/sys/firmware/efi", posix(efi))
    run = tmp_path / "run"
    run.mkdir()
    script = (f"export LOG_FILE={posix(run)}/agent.log RUN_DIR={posix(run)}; . {posix(AGENT)}/lib/core/touch.sh\n"
              f"mount() {{ return 32; }}\n{block}\n")
    out = run_sh(script)
    log = (run / "agent.log").read_text(encoding="utf-8")
    assert re.search(r"touch B-SYS-02\.efivarfs: rc=32 ms=\d+", log), log
    assert "efivarfs would not mount (mount rc=32) -- SecureBoot state unknown" in out   # #3118 (B-SYS-02): the message says mount's rc too


# --- B-SYS-10 ---------------------------------------------------------------------------------------------------------


def _beep(tmp_path: Path, speaker_writes: bool = True) -> str:
    root, dev = tmp_path / "root", tmp_path / "dev"
    (dev / "input").mkdir(parents=True, exist_ok=True)
    d = root / "sys/class/input" / "event5" / "device"
    d.mkdir(parents=True, exist_ok=True)
    (d / "name").write_text("PC Speaker\n", encoding="utf-8")
    if not speaker_writes:
        (dev / "input/event5").mkdir()          # a directory where the device should be: the write fails
    resp = tmp_path / "resp.json"
    resp.write_text("{}", encoding="utf-8")
    run_sh(f"export SYSROOT={posix(root)!r} DEVROOT={posix(dev)!r} RUN_DIR={posix(tmp_path)!r} RESP={posix(resp)!r} "
           f"D_ROLE=cloner LIB_DIR={posix(AGENT)}/lib/core; "
           f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/roundbeep.sh; "
           f"sleep() {{ :; }}; round_beep success; wait")
    return (tmp_path / "agent.log").read_text(encoding="utf-8")


@requires_native(("bash", BASH))
def test_a_tune_that_played_says_how_long_it_took(tmp_path):
    log = _beep(tmp_path)
    assert re.search(r"touch B-SYS-10\.tune: rc=0 ms=(?:\d+|unknown) success$", log, re.M), log
    assert re.search(r"beep success: played$", log, re.M), log


@requires_native(("bash", BASH))
def test_a_tune_the_speaker_refused_says_rc_1_and_never_played(tmp_path):
    log = _beep(tmp_path, speaker_writes=False)
    assert re.search(r"touch B-SYS-10\.tune: rc=1 ms=(?:\d+|unknown) success$", log, re.M), log
    assert "played" not in log


# --- B-SYS-12 ---------------------------------------------------------------------------------------------------------


@requires_native(("bash", BASH))
def test_the_uevent_listener_that_ends_says_its_rc_and_how_long_it_lived(tmp_path):
    run_sh(f"export RUN_DIR={posix(tmp_path)!r} GUI_DIR={posix(tmp_path)!r} D_ROLE=cloner LIB_DIR={posix(AGENT)}/lib/core; "
           f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/hw/diskuevent.sh; "
           "imagesrv-uevent() { return 3; }; disk_uevent_start; wait")
    log = (tmp_path / "agent.log").read_text(encoding="utf-8")
    assert re.search(r"touch B-SYS-12\.uevent: rc=3 ms=\d+", log), log


# --- C-SYS-17 ---------------------------------------------------------------------------------------------------------


@requires_native(("bash", BASH))
def test_the_upgrade_says_how_long_the_markers_syncs_took(tmp_path):
    from test_server_upgrade_1193 import _run, _success_tools
    from test_server_upgrade_1301 import TAG, _setup
    bindir = tmp_path / "bin"
    bindir.mkdir()
    data, repo = _setup(tmp_path)
    _success_tools(bindir)
    proc = _run(tmp_path, bindir, repo, data, TAG)
    log = (tmp_path / "upgrade.log").read_text(encoding="utf-8")
    assert proc.returncode == 0, log
    assert re.search(r"^server-upgrade: marker dropped, syncs took \d+ s$", log, re.M), log

