"""#4647 / #4649 (Nadav 02/12, metal on cloner 1): the tune and the screen are said the moment the machine KNOWS.

Measured on metal 02/12:

* a cable pulled: the "network lost" tune came ~30 s after (NETLOST_AFTER_S, the age of the last byte), and
  between partitions / after the source ended / before the first durable chunk it did not come at all (the
  stream-age sample is "" there);
* a disk pulled (D25, lab/metal-1126/runs/d25-return): DevExch at uptime 493.34, "SATA link down" at 494.07, the node left
  sysfs and the WRITE errors came at 504.95 -- the agent said "הכונן נעלם" at 20:45:13 and the tune was heard 16 s after the pull.

Here each event is a tick of a frozen clock, and the check is the delay from the event to the note the tune leaves
(`$RUN_DIR/beeps`, roundbeep.sh `_rb_note`: epoch|kind|requested) and to the record the screen reads (`net=lost`).
The kiosk ticks once a second, so the most a correct agent can lag is one tick.

Under busybox ash, the shell the agent runs under. Never a real card, disk or speaker.
"""

from __future__ import annotations

import pytest

from test_beeps_2067 import expected, frequencies, log_lines, prelude, run_ash

#: a network round, 1000..: the cable is in, the bytes flow, the tick is the kiosk's own (real stream_beep_tick over these files)
ROUND = """
    . "$LIB_DIR/stall.sh"
    command mkdir -p "$RUN_DIR/targets/sda" "$RUN_DIR/class/net/eth0" "$RUN_DIR/chunk" "$GUI_DIR"
    SYSFS_ROOT="$RUN_DIR"; echo 1 > "$RUN_DIR/class/net/eth0/carrier"
    echo writing > "$RUN_DIR/targets/sda/state"; echo writing > "$RUN_DIR/state"
    t=1000; date() { echo "$t"; }
    moved() { echo "$t 1" > "$GUI_DIR/moved.sda"; }
    cable() { echo "$1" > "$RUN_DIR/class/net/eth0/carrier"; }
    tick() { stream_beep_tick; wait; stream_net_record > "$RUN_DIR/rec"; }
"""
#: the three moments of a round (Nadav 02/12, #4649): inside a partition's stream, between partitions, after the source ended
STATES = {
    "mid-stream": 'echo 1 > "$RUN_DIR/bytes.raw"',
    "between-partitions": 'rm -f "$RUN_DIR/bytes.raw" "$RUN_DIR/source.rc"',
    "source-ended": 'echo 1 > "$RUN_DIR/bytes.raw"; echo 0 > "$RUN_DIR/source.rc"',
}


def _requested(tmp_path, kind):
    rows = [line.split("|") for line in (tmp_path / "beeps").read_text().splitlines()]
    return [int(epoch) for epoch, k, outcome in rows if k == kind and outcome == "requested"]


@pytest.mark.parametrize("state", STATES)
def test_a_pulled_cable_is_heard_and_recorded_on_the_next_tick(tmp_path, state):
    """The cable is pulled at 1005; the kiosk's next tick is 1006: the tune is asked then, and the red bar's record is there."""
    run_ash(prelude(tmp_path) + ROUND + STATES[state] + """
        for t in 1000 1001 1002 1003 1004; do moved; tick; done
        cable 0                                                # 1005: the cable is pulled
        t=1006; tick
        echo "$(cat "$RUN_DIR/rec")" > "$RUN_DIR/rec.after"
    """)
    assert frequencies(tmp_path) == expected("netlost"), log_lines(tmp_path)
    assert [at - 1005 for at in _requested(tmp_path, "netlost")] == [1], "seconds from the pull to the tune"
    record = (tmp_path / "rec.after").read_text().strip()
    assert record.startswith("net=lost|"), record
    assert record.split("|")[1] == ("1004" if state == "mid-stream" else ""), record   # the last byte is named only when one was seen


def test_the_cable_back_is_heard_once_and_only_after_the_server_answered(tmp_path):
    """4: "back" stays -- with the evidence of #3106 (a carrier that reads 1, and an answer since the outage), with or without a stream."""
    run_ash(prelude(tmp_path) + ROUND + STATES["between-partitions"] + """
        cable 0; t=1001; tick; t=1010; tick                      # lost once, not again
        cable 1; t=1011; tick                                    # the cable is in: nobody has answered yet
        echo 1012 > "$RUN_DIR/net.heard"; t=1012; tick           # the server answered: back
        t=1013; tick
    """)
    assert frequencies(tmp_path) == expected("netlost") + expected("netback"), log_lines(tmp_path)
    assert _requested(tmp_path, "netback") == [1012]


def test_a_drawer_still_flushing_is_not_the_network_back_while_the_cable_is_out(tmp_path):
    """The server answered in the very second the outage was marked and the drawers still move: a carrier that reads 0 is the answer."""
    run_ash(prelude(tmp_path) + ROUND + STATES["mid-stream"] + """
        for t in 1000 1001 1002; do moved; tick; done
        cable 0; t=1003; tick
        echo 1003 > "$RUN_DIR/net.heard"; moved; t=1004; moved; tick
    """)
    assert frequencies(tmp_path) == expected("netlost"), log_lines(tmp_path)


def test_with_the_cable_in_the_standstill_still_waits_its_thirty_seconds(tmp_path):
    """The one role the 30 s keep: bytes that stand with the cable IN (a sender, a switch past it) are only known by standing."""
    run_ash(prelude(tmp_path) + ROUND + STATES["mid-stream"] + """
        moved; tick
        t=1029; tick
        t=1030; tick
    """)
    assert frequencies(tmp_path) == expected("netlost")
    assert _requested(tmp_path, "netlost") == [1030]


@pytest.mark.parametrize("why, setup", [
    pytest.param("a carrier that cannot be read", 'rm -f "$RUN_DIR/class/net/eth0/carrier"', id="not-read"),
    pytest.param("another card has its cable in", 'command mkdir -p "$RUN_DIR/class/net/eth1"; echo 1 > "$RUN_DIR/class/net/eth1/carrier"; cable 0', id="a-card-is-up"),
    pytest.param("the machine is not writing", 'echo waiting > "$RUN_DIR/state"; cable 0', id="not-writing"),
    pytest.param("a local copy has no cable to lose", 'mkdir -p "$RUN_DIR/lc"; echo copying > "$RUN_DIR/lc/phase"; cable 0', id="local-copy"),
    pytest.param("no network round (no chunk engine)", 'rmdir "$RUN_DIR/chunk"; cable 0', id="no-chunk-dir"),
])
def test_no_cable_evidence_no_early_tune(tmp_path, why, setup):
    """The guards (principle 5): carrier 0 is heard only as positive evidence, on a round that uses the network. They pass on the old code too."""
    run_ash(prelude(tmp_path) + ROUND + STATES["between-partitions"] + "\n" + setup + "\nt=1006; tick\n")
    assert frequencies(tmp_path) == [], why


def test_the_tick_forks_nothing_in_a_network_round_with_the_cable_in(tmp_path):
    """The kiosk asks every second: with a stream standing still and no stream both, a carrier read is a builtin read."""
    run_ash(prelude(tmp_path) + ROUND + """
        for c in date cat rm json_get mkdir sed awk tr cut; do eval "$c() {{ echo $c >> \\"\\$RUN_DIR/forks\\"; }}"; done
        stream_beep_tick; stream_beep_tick; stream_beep_tick
        jobs > "$RUN_DIR/jobs"
    """.replace("{{", "{").replace("}}", "}"))
    assert not (tmp_path / "forks").exists(), (tmp_path / "forks").read_text()


# --- the drawer: the port says it, the tune follows on the same tick --------------------------------------------------

#: the metal of 02/12 (D25, c1-logs/dmesg.txt), as the kernel printed it: the pull itself, 0.7 s later, and 11.6 s later
PULL = [
    "[  493.341911] ata1.00: exception Emask 0x50 SAct 0x40ff81ff SErr 0x48d0800 action 0xe frozen",
    "[  493.341923] ata1: SError: { HostInt PHYRdyChg CommWake 10B8B LinkSeq DevExch }",
    "[  494.065924] ata1: SATA link down (SStatus 0 SControl 300)",
]
WRITE_ERR = "[  504.963130] I/O error, dev sdb, sector 101451712 op 0x1:(WRITE) flags 0x4000 phys_seg 32 prio class 2"


def _dmesg(lines):
    return "".join(f"printf '%s\\n' '{line}' >> \"$K\"; " for line in lines)


DRAWER = """
    . "$LIB_DIR/verdict.sh"
    SYSROOT="$RUN_DIR/sysroot"; command mkdir -p "$SYSROOT/sys/block/sdb" "$RUN_DIR/targets/sdb"
    echo "WD-D25|1|1" > "$RUN_DIR/targets/sdb/seen"; echo 100 > "$RUN_DIR/targets/sdb/since"   # serial|port|ata
    K="$RUN_DIR/kmsg"; : > "$K"; t=1000; date() { echo "$t"; }
"""


def test_a_pulled_disk_is_marked_and_heard_when_its_port_says_so_not_when_the_node_leaves(tmp_path):
    """D25: the pull at 1000.3; the port's words are in dmesg from 1001 (0.7 s); the node and the WRITE errors only at 1011."""
    run_ash(prelude(tmp_path) + DRAWER + f"""
        dead_at=
        for t in 1000 1001 1002 1003 1004 1005 1006 1007 1008 1009 1010 1011 1012; do
            [ "$t" != 1001 ] || {{ {_dmesg(PULL)} }}
            [ "$t" != 1011 ] || {{ rm -rf "$SYSROOT/sys/block/sdb"; {_dmesg([WRITE_ERR])} }}
            if drawer_dead_mark sdb 1 "$K"; then dead_at=$t; break; fi
        done
        wait; echo "dead_at=$dead_at"
    """.replace("{{", "{").replace("}}", "}"))
    assert frequencies(tmp_path) == expected("pulled"), log_lines(tmp_path)
    assert _requested(tmp_path, "pulled") == [1001], "the tune is asked on the first tick the port said so (the pull was at 1000.3)"
    assert (tmp_path / "targets/sdb/pulled").exists() and (tmp_path / "targets/sdb/dead").exists()


# --- 3: the window of a pulled drawer says "pulled", not "failed" (guards: the agent already did) --------------------

HOLD = """
    . "$LIB_DIR/verdict.sh"; . "$LIB_DIR/stall.sh"
    command mkdir -p "$RUN_DIR/targets/sdb"; t=1000; date() { echo "$t"; }
    echo failed > "$RUN_DIR/targets/sdb/state"; : > "$RUN_DIR/targets/sdb/pulled"; echo "WD-D25|1000" > "$RUN_DIR/targets/sdb/bound"
    echo writing > "$RUN_DIR/state"
    list_drawers() { :; }; _target_key() { :; }
"""


def test_while_the_machine_waits_for_the_pulled_drawer_the_screen_says_pulled_and_no_failure_tune_sounds(tmp_path):
    run_ash(prelude(tmp_path) + HOLD + """
        . "$LIB_DIR/drawerhold.sh"
        sleep() { t=$((t + 2)); echo "$(drawer_gui_word sdb failed)" >> "$RUN_DIR/words"; }
        STREAM_MODE=chunk; DRAWER_HOLD_S=180; CHUNK_ASK_POLL_S=2; CHUNK_DIR="$RUN_DIR/chunk"; mkdir -p "$CHUNK_DIR"
        _chunk_tell() { return 0; }; json_get() { echo wait; }; _chunk_beat() { :; }; drawer_back() { return 1; }; _any_alive() { return 1; }
        drawer_hold 3 1 srv img sdb; echo "rc=$?" > "$RUN_DIR/rc"; wait
    """)
    assert (tmp_path / "rc").read_text().strip() == "rc=1"          # the window ended without it: the machine leaves the round
    assert set((tmp_path / "words").read_text().split()) == {"pulled"}
    beeps = (tmp_path / "beeps").read_text() if (tmp_path / "beeps").exists() else ""
    assert "failure" not in beeps and "failmid" not in beeps, beeps


# --- #4649: the drawer's record "waiting_net" is shown at once when the cable READS out (stall.sh, chunkstall.sh) ---------

STALLS = [(100, 10, 10, 20), (101, 20, 20, 40), (102, 20, 20, 40)]   # everything stops at 101; the tick of 102 is the first that sees it


def _stall(tmp_path, show: int, carrier: str, steps=STALLS):
    """The real drawer_stall_tick over fake files, STALL_SHOW_S=<show> (3: the fanout watch, 6: the chunk pass). -> sda's record or None."""
    from agentlib import agent_sources
    from test_agent import BASH, posix
    from test_cloner_gui import sh

    run = tmp_path / "run"
    for d in ("sda", "sdb"):
        (run / "targets" / d).mkdir(parents=True)
        (run / "targets" / d / "state").write_text("writing\n", newline="\n")
    net = tmp_path / "sys" / "class" / "net"
    (net / "eth0").mkdir(parents=True); (net / "eth0" / "carrier").write_text(carrier + "\n", newline="\n")
    ticks = "".join(f"step {now} {a} {b} {src}; " for now, a, b, src in steps)
    out = sh(f"export RUN_DIR={posix(run)!r} SYSFS_ROOT={posix(tmp_path / 'sys')!r} WAIT_STREAM_STALL_S=300; "
             + agent_sources("common", "sysinfo", "waits", "progress", "failmark", "stall")
             + f'STALL_SHOW_S={show}; date() {{ cat "$RUN_DIR/clock"; }}; log() {{ echo "$*" >> "$RUN_DIR/log"; }}; '
             'step() { echo "$1" > "$RUN_DIR/clock"; echo "$2" > "$RUN_DIR/targets/sda/bytes.0"; '
             'echo "$3" > "$RUN_DIR/targets/sdb/bytes.0"; echo "$4" > "$RUN_DIR/bytes.raw"; drawer_stall_tick "sda sdb"; }; ' + ticks)
    assert out.returncode == 0, out.stderr
    record = run / "targets" / "sda" / "stall"
    return record.read_text().split() if record.exists() else None


@pytest.mark.parametrize("show", [3, 6])
def test_a_cable_read_out_is_shown_one_second_after_the_last_byte_not_after_the_gate(tmp_path, show):
    assert _stall(tmp_path, show, carrier="0") == ["waiting_net", "101", "300"]


@pytest.mark.parametrize("show, shown_at", [(3, 104), (6, 107)])
def test_with_the_cable_in_the_stall_is_still_shown_after_its_own_gate(tmp_path, show, shown_at):
    """The measurement stays for what has no carrier to read: the stream stopping, and a disk. Guards -- they pass on the old code too."""
    before = STALLS + [(shown_at - 1, 20, 20, 40)]
    after = before + [(shown_at, 20, 20, 40)]
    assert _stall(tmp_path / "a", show, carrier="1", steps=before) is None
    assert _stall(tmp_path / "b", show, carrier="1", steps=after) == ["waiting_net", "101", "300"]
