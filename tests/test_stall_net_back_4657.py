"""#4657: a standstill the network began is not renamed "waiting for the disk" the moment the network is back.

Metal 02/12 (r2528-cable, chunk round): the cable is pulled, the drawer says `waiting_net`, and when the cable goes
back in the stream's datagrams come again 2-3 s before the drawer's durable counter moves (it moves once a flush).
`drawer_stall_tick` saw "the stream kept coming after the drawer stopped" and named the WHOLE standstill -- 32 s, 113 s
-- `waiting_disk` for those seconds ("no bytes for 113s -- waiting_disk"), though its cause was the cable.

The rule now: the stream moving again ends the network's wait (`the network came back` in the log) and the drawer's
clock restarts there. A drawer that then stays behind is still the disk's -- after STALL_SHOW_S of its own.
"""

from __future__ import annotations

from native import requires_native
from test_agent import BASH, posix
from test_bay_messages_2987_2988 import _stall_run

pytestmark = requires_native(("bash", BASH))

#: the stream and both drawers stop at 101; the cable reads out; the net is named from 104 (STALL_SHOW_S = 3)
CUT = [(100, 10, 10, 20), (101, 20, 20, 40), (102, 20, 20, 40), (103, 20, 20, 40), (104, 20, 20, 40),
       (105, 20, 20, 40), (106, 20, 20, 40)]


def _back(tmp_path, after: str) -> list[str]:
    """The cable goes back in at 107 (the stream moves, the drawers stand); `after` = more ticks. One line per record read."""
    carrier = posix(tmp_path / "sys/class/net/eth0/carrier")
    rec = 'echo "$(cat "$RUN_DIR/targets/sda/stall" 2>/dev/null | cut -d" " -f1)"'
    tail = f'echo "pre: $(cat "$RUN_DIR/targets/sda/stall" | cut -d" " -f1)"; echo 1 > "{carrier}"; ' + after.replace("REC", rec)
    got = _stall_run(tmp_path, CUT, carrier="0", tail=tail)
    return got["out"].splitlines() + ["LOG:" + got["log"]]


def test_the_network_was_named_before_the_cable_went_back(tmp_path):
    """The setup is what it says: without it the next tests prove nothing."""
    assert _back(tmp_path, "")[0] == "pre: waiting_net"


def test_a_stream_that_comes_back_ends_the_networks_wait_it_does_not_turn_it_into_the_disk(tmp_path):
    out = _back(tmp_path, 'step 107 20 20 60; REC; step 108 20 20 80; REC')
    assert out[1:3] == ["", ""], out
    assert "waiting_disk" not in out[-1]
    assert "(waiting_net), then the network came back" in out[-1], out[-1]


def test_a_drawer_that_moves_after_the_stream_is_back_was_never_the_disk(tmp_path):
    out = _back(tmp_path, 'step 107 20 20 60; step 108 20 20 80; step 109 30 30 100; step 110 40 40 120; step 111 50 50 140; REC')
    assert out[1] == "" and "waiting_disk" not in out[-1], out


def test_a_drawer_that_stays_behind_after_the_stream_is_back_is_the_disk_after_its_own_seconds(tmp_path):
    """The other side: the disk is still named -- counted from the stream's return, not from the cable."""
    out = _back(tmp_path, 'step 107 20 20 60; step 108 20 20 80; step 109 20 20 100; step 110 20 20 120; REC')
    assert out[1] == "waiting_disk", out
