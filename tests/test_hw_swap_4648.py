"""#4648 (metal 02/12, cloner 1) -- a disk swapped in a drawer on the waiting screen is not a drawer that dropped.

The operator pulled disk 1 and put it back while no round ran. The drawer went red -- "SATA problem, the drawer
dropped, do not write" -- until the next boot, though the disk wrote fine: the swap's own `SATA link down` is a dmesg
line after the drawer's baseline (`.hw0`, written once at boot) and dmesg keeps it for ever.

`hw_drawers_seen` (hwissues.sh, called by `idle_wc_scan` once a pass) sees a drawer leave and come back, or another
serial in its place, and `hw_rebase` moves the baseline to now. A link down that is NOT a swap -- the disk never
left, or it leaves again and again, or it happens under a round -- stays red (principles 4 and 5).
The real dmesg of the pull is `lab/metal-1126/runs/d25-idle-pull/dmesg.txt`; its line times are the model here.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentlib import flat_lib
from test_idlecheck_3268 import STUB, _make, _run, _seed, posix, pytestmark  # noqa: F401

UP = "[    2.100] ata3: SATA link up 3.0 Gbps (SStatus 123 SControl 300)\n"
DOWN = "[  %7.3f] ata3: SATA link down (SStatus 0 SControl 300)\n"
IDENT = "[  %7.3f] ata3.00: ATA-9: SAMSUNG MZ7LN256HCHP-00000, EMT0100Q, max UDMA/133\n"
ATTACHED = "[  %7.3f] sd 0:0:0:0: [sda] Attached SCSI disk\n"


def _prelude(t: Path) -> str:
    return (f". {posix(flat_lib())}/hwissues.sh; _hw_ata() {{ echo 3; }}; "
            f"dm() {{ cat {posix(t)}/dmesg; }}; DMESG=dm; HW_REBASE_MIN_S=10; "
            # a file that has no hw_drawers_seen (the code before #4648) does nothing here -- as idle_wc_scan, which guards
            # the call -- so the tests fail on the drawer's words, not on "command not found"
            "command -v hw_drawers_seen > /dev/null 2>&1 || hw_drawers_seen() { :; }; ")


def _hw(t: Path, script: str) -> str:
    out = _run(t, _prelude(t) + script)
    assert out.returncode == 0, out.stderr
    return out.stdout


def _dmesg(t: Path, *lines: str, new: bool = False) -> None:
    f = t / "dmesg"
    f.write_text("".join(lines) if new else (f.read_text() if f.exists() else "") + "".join(lines), newline="\n")


def _start(tmp_path: Path) -> Path:
    """A cloner whose drawer sdx was identified at boot (baseline 5.0) and is seen by one pass."""
    _make(tmp_path)
    _dmesg(tmp_path, UP, new=True)
    (tmp_path / "run" / "smart").mkdir(parents=True, exist_ok=True)
    (tmp_path / "run" / "smart" / "sdx.hw0").write_text("5.0\n")
    assert _hw(tmp_path, "hw_drawers_seen sdx; hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == []
    return tmp_path


def _pull(t: Path) -> None:
    """The operator pulls the disk: the node leaves /sys/block, and a pass sees the drawer empty."""
    import shutil
    shutil.move(t / "sys/block/sdx", t / "sdx.pulled")
    _hw(t, "hw_drawers_seen")


def _push(t: Path, serial: str = "SER1") -> None:
    import shutil
    shutil.move(t / "sdx.pulled", t / "sys/block/sdx")
    (t / "sys/block/sdx/device/serial").write_text(serial)


def _words(t: Path) -> list[str]:
    return (t / "run/smart/sdx.hw").read_text().split()


def test_a_disk_pulled_and_put_back_on_the_waiting_screen_is_not_a_drawer_that_dropped(tmp_path):
    t = _start(tmp_path)
    _pull(t)
    _dmesg(t, DOWN % 900.0, IDENT % 911.0, ATTACHED % 911.1)
    _push(t)
    # the bug, before the pass that sees it back: a refresh now says the drawer dropped
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"]
    _hw(t, "hw_drawers_seen sdx")
    assert _words(t) == [], "a swap on the waiting screen left the drawer red"
    assert float((t / "run/smart/sdx.hw0").read_text()) == 911.1, "the baseline did not move to the last line of dmesg"
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == [], "the next refresh brought the swap's link down back"


def test_another_disk_in_the_drawer_is_a_swap_too_even_between_two_passes(tmp_path):
    t = _start(tmp_path)
    _dmesg(t, DOWN % 900.0, IDENT % 911.0)   # pulled and another pushed in within one second: no pass saw it empty
    (t / "sys/block/sdx/device/serial").write_text("SER2")
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"]
    _hw(t, "hw_drawers_seen sdx")
    assert _words(t) == []


def test_a_link_down_while_the_disk_never_left_stays_red(tmp_path):
    t = _start(tmp_path)
    _dmesg(t, DOWN % 900.0)   # the node stayed in /sys/block, the serial is the same: a cable or a drawer, not an operator
    _hw(t, "hw_drawers_seen sdx; hw_drawers_seen sdx")
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"]
    assert float((t / "run/smart/sdx.hw0").read_text()) == 5.0, "the baseline moved without a swap"


def test_a_drawer_that_leaves_and_comes_back_again_and_again_stays_red(tmp_path):
    t = _start(tmp_path)
    _pull(t); _dmesg(t, DOWN % 900.0, IDENT % 911.0); _push(t)
    _hw(t, "hw_drawers_seen sdx")
    assert _words(t) == [], "the first swap is an operator's"
    _pull(t); _dmesg(t, DOWN % 915.0, IDENT % 918.0); _push(t)   # out again 4 s after: not a hand
    _hw(t, "hw_drawers_seen sdx")
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"], "a flapping drawer was forgiven twice"
    _pull(t); _dmesg(t, DOWN % 940.0, IDENT % 960.0); _push(t)   # and a swap long after is an operator's again
    _hw(t, "hw_drawers_seen sdx")
    assert _words(t) == []


def test_a_link_down_after_the_swap_counts(tmp_path):
    t = _start(tmp_path)
    _pull(t); _dmesg(t, DOWN % 900.0, IDENT % 911.0); _push(t)
    _hw(t, "hw_drawers_seen sdx")
    assert _words(t) == []
    _dmesg(t, DOWN % 2000.0)   # the disk stays; the link goes
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"]


def test_dmesg_that_cannot_be_read_does_not_move_the_baseline(tmp_path):
    t = _start(tmp_path)
    _pull(t); _dmesg(t, DOWN % 900.0, IDENT % 911.0); _push(t)
    _hw(t, "dm() { return 1; }; hw_drawers_seen sdx")   # not read is not "fine" (principle 5)
    assert float((t / "run/smart/sdx.hw0").read_text()) == 5.0
    assert _hw(t, "hw_refresh sdx; cat $RUN_DIR/smart/sdx.hw").split() == ["drawer_gone"]


def _scan(t: Path) -> None:
    out = _run(t, _prelude(t) + STUB % (posix(t), "echo sdx") + "; idle_wc_scan; wait")
    assert out.returncode == 0, out.stderr


def test_the_waiting_screens_pass_is_what_sees_the_swap(tmp_path):
    t = _start(tmp_path)
    _seed(t, "sdx", "ok", mbps="120", key="SER1|131072")
    _scan(t)   # a pass with the drawer there: noted
    (t / "sys/block/sdx/device/serial").write_text("SER2")
    _dmesg(t, DOWN % 900.0, IDENT % 911.0)
    _scan(t)
    assert float((t / "run/smart/sdx.hw0").read_text()) == 911.0, "idle_wc_scan did not hand the swap to hw_drawers_seen"


def test_a_drawer_that_dropped_under_a_round_is_not_forgiven_by_a_swap_during_it(tmp_path):
    t = _start(tmp_path)
    _seed(t, "sdx", "ok", mbps="120", key="SER1|131072")
    _scan(t)
    (t / "run/idlecheck/hold").write_text("")   # a round or a task holds the drawers: the pass does not look
    (t / "sys/block/sdx/device/serial").write_text("SER2")
    _dmesg(t, DOWN % 900.0, IDENT % 911.0)
    _scan(t)
    assert float((t / "run/smart/sdx.hw0").read_text()) == 5.0, "a swap under a hold moved the baseline"
