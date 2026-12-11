"""#3105: the link is up, the cloner sends, nothing comes in -- the agent says so, resets the card once, and the screen says it.

Metal 13/11 (cloner 2, e1000e): after the second cable pull the card sent ARP and took nothing in. The hello never got
through and nothing on the machine knew. `rx_stall_check` (agent/lib/hw/rxstall.sh, called after every failed hello) reads
rx_packets/tx_packets of the NIC that has carrier:

- sent (tx rose) and nothing in (rx flat) for RXSTALL_S -> a log line, ONE `ethtool -r` per boot, and die_local's reason says
  the card is not receiving (a Hebrew line on the fatal screen);
- rx moved, or nothing was sent (a quiet network), or no carrier -> no verdict, no reset (the "forbidden" list of the issue).

Rooms run under busybox ash on a fake sysfs, a fake /proc/uptime and an ethtool stub that writes down its arguments.
Negative control: rxstall.sh without the stall rule, imagesrv-agent / failscreen.sh of the base -- see the PR.
"""

from __future__ import annotations

import re
from pathlib import Path

from agentlib import agent_sources
from native import requires_native
from test_agent import AGENT, posix
from test_beeps_2067 import BUSYBOX, run_ash
from test_failure_screen_1569 import run_agent, values

pytestmark = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")


def room(tmp_path: Path, body: str, *, carrier: int = 1) -> str:
    """eth0 with `carrier`; set RX/TX/UP (uptime seconds) before each check()."""
    run = tmp_path / "run"; run.mkdir()
    nic = tmp_path / "sys/class/net/eth0"; (nic / "statistics").mkdir(parents=True)
    (nic / "carrier").write_text(f"{carrier}\n", encoding="utf-8")
    ethtool = tmp_path / "ethtool"
    ethtool.write_text(f'#!/bin/sh\necho "$@" >> {posix(tmp_path)}/ethtool.calls\n', encoding="utf-8", newline="\n")
    ethtool.chmod(0o755)
    return (f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)}/agent.log SYSFS_ROOT={posix(tmp_path)}/sys "
            f"IFACE=eth0 ETHTOOL={posix(ethtool)!r} UPTIME_FILE={posix(tmp_path)}/uptime; "
            + agent_sources("netprobe", "netcache", "rxstall")
            + f"""log() {{ printf '%s\n' "$*" >> "$LOG_FILE"; }}
            NIC={posix(nic)!r}
            check() {{ echo "$RX" > "$NIC/statistics/rx_packets"; echo "$TX" > "$NIC/statistics/tx_packets"
                      echo "$UP.00 1.00" > "{posix(tmp_path)}/uptime"; rx_stall_check; }}
            """ + body)


def outcome(tmp_path: Path) -> tuple[list[str], list[str], bool]:
    log = tmp_path / "run/agent.log"
    calls = tmp_path / "ethtool.calls"
    return (log.read_text(encoding="utf-8").splitlines() if log.exists() else [],
            calls.read_text(encoding="utf-8").splitlines() if calls.exists() else [],
            (tmp_path / "run/rxstall.said").exists())


def test_link_up_we_send_and_nothing_comes_in_for_n_seconds_is_declared_and_the_card_reset_once(tmp_path):
    run_ash(room(tmp_path, """
        RX=500; TX=10;  UP=100; check          # the window opens
        RX=500; TX=14;  UP=115; check          # 15 s: not yet N (30 s)
        RX=500; TX=19;  UP=131; check          # 31 s, sent 9 packets, took none: declared
        echo "[$(rx_stall_reason)]" > "$RUN_DIR/reason"
        RX=500; TX=25;  UP=170; check          # still stuck: said once, not again
        RX=507; TX=26;  UP=180; check          # it hears (the reset, or luck): the verdict clears
        RX=507; TX=30;  UP=190; check
        RX=507; TX=36;  UP=225; check          # stuck again for 35 s: declared again, but NO second reset this boot
    """))
    log, calls, said = outcome(tmp_path)
    assert said and calls == ["-r eth0"], (log, calls)
    assert sum("took nothing in for 31 s" in line for line in log) == 1, log
    assert "sent 9 packets" in " ".join(log) and "reset once already" in " ".join(log), log
    assert (tmp_path / "run/reason").read_text().strip() == "[server unreachable -- NIC not receiving]"


def test_a_card_that_hears_again_clears_the_verdict_and_says_the_reset_brought_it_back(tmp_path):
    run_ash(room(tmp_path, """
        RX=500; TX=10; UP=100; check
        RX=500; TX=19; UP=131; check           # declared, reset
        RX=503; TX=21; UP=140; check           # the server's answer got in
        echo "[$(rx_stall_reason)]" > "$RUN_DIR/reason"
    """))
    log, calls, said = outcome(tmp_path)
    assert not said and calls == ["-r eth0"], (log, calls)
    assert any("hears again after the reset (rx_packets 500 -> 503)" in line for line in log), log
    assert (tmp_path / "run/reason").read_text().strip() == "[server unreachable]"


def test_rx_that_moves_inside_the_window_is_a_healthy_card_no_verdict_no_reset(tmp_path):
    run_ash(room(tmp_path, """
        RX=500; TX=10; UP=100; check
        RX=500; TX=15; UP=125; check
        RX=501; TX=20; UP=140; check           # a broadcast came in: a new window starts here
        RX=501; TX=25; UP=165; check           # 25 s into the new window
    """))
    log, calls, said = outcome(tmp_path)
    assert not said and calls == [] and log == [], (log, calls)


def test_a_quiet_network_the_cloner_sends_nothing_into_is_no_verdict(tmp_path):
    """The issue's "forbidden": never declare a card stuck on a quiet net -- rx flat AND tx flat means nothing was asked."""
    run_ash(room(tmp_path, """
        RX=500; TX=10; UP=100; check
        RX=500; TX=10; UP=200; check
        RX=500; TX=10; UP=400; check
    """))
    log, calls, said = outcome(tmp_path)
    assert not said and calls == [] and log == [], (log, calls)


def test_no_carrier_is_the_cables_case_not_the_cards(tmp_path):
    run_ash(room(tmp_path, """
        RX=500; TX=10; UP=100; check
        RX=500; TX=40; UP=300; check
    """, carrier=0))
    log, calls, said = outcome(tmp_path)
    assert not said and calls == [] and log == [], (log, calls)


def test_the_fatal_screen_says_the_card_is_not_receiving(tmp_path):
    r = run_agent(tmp_path, "die_local 'server unreachable -- NIC not receiving'")
    why = values(r["recs"], "fail_why")[0]
    assert "לא נקלטה אף חבילה" in why and "השרת לא ענה במשך יותר מדקה" not in why, r["recs"]


def loop_block() -> str:
    """The real text of the main loop's failed-hello branch in imagesrv-agent (`if ! send_hello; then ... fi`)."""
    text = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    m = re.search(r"^    if ! send_hello; then\n.*?^    fi\n", text, re.S | re.M)
    assert m, "the failed-hello branch of the main loop is not where this test looks for it"
    return m.group(0)


def loop_room(tmp_path: Path, rx_step: int) -> str:
    """The agent's own branch, with a hello that never gets through. Each `sleep 2` is 2 s of uptime and one packet sent;
    the card takes `rx_step` packets in per sleep (0 = stuck)."""
    return room(tmp_path, f"""
        RX=500; TX=10; UP=100
        send_hello() {{ return 1; }}
        die_local() {{ echo "$1" > "$RUN_DIR/died"; exit 0; }}
        sleep() {{ RX=$((RX + {rx_step})); TX=$((TX + 1)); UP=$((UP + $1)); echo "$RX" > "$NIC/statistics/rx_packets"
                  echo "$TX" > "$NIC/statistics/tx_packets"; echo "$UP.00 1.00" > "{posix(tmp_path)}/uptime"; }}
        echo "$RX" > "$NIC/statistics/rx_packets"; echo "$TX" > "$NIC/statistics/tx_packets"; echo "$UP.00 1.00" > "{posix(tmp_path)}/uptime"
        _fails=0
        while :; do
{loop_block()}
        done
    """)


def test_the_hello_loop_dies_with_the_cards_reason_when_the_hello_fails_and_nothing_comes_in(tmp_path):
    run_ash(loop_room(tmp_path, 0))
    log, calls, said = outcome(tmp_path)
    assert (tmp_path / "run/died").read_text().strip() == "server unreachable -- NIC not receiving", (log, calls)
    assert calls == ["-r eth0"], calls


def test_the_hello_loop_keeps_the_plain_reason_when_the_card_hears_the_network(tmp_path):
    """A server that is down on a live network: broadcasts keep coming in, so the card is not blamed and not reset."""
    run_ash(loop_room(tmp_path, 1))
    log, calls, said = outcome(tmp_path)
    assert (tmp_path / "run/died").read_text().strip() == "server unreachable", (log, calls)
    assert calls == [] and not said, (log, calls)
