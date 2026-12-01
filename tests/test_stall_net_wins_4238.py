"""#4238: the agent said `waiting_disk` for a wait that was the network's.

stall.sh names a drawer `waiting_disk` when the stream kept coming STALL_GAP_S after the drawer stopped taking
bytes. A cable pulled right after the last datagrams looks exactly so (the drawer's counter lags the stream's by a
flush), and the order of the checks let the disk win even when no carrier was read: the screen and the brain were
told "the disk", the drawer showed the disk's wait, and the real cause stayed unnamed.

The rule now (``_stall_disk_ok``): a cable that reads out, and a stream that did not move in this very tick, is the
network's evidence and wins -- unless the disk was named first (the record stays), or the stream still moves.
"""

from __future__ import annotations

from native import requires_native
from test_agent import BASH, posix
from test_bay_messages_2987_2988 import DISK, _stall_run

pytestmark = requires_native(("bash", BASH))

#: both drawers stop at 101; the last datagrams come at 103 (2 s later); nothing moves at 104
LAG = [(100, 10, 10, 20), (101, 20, 20, 40), (102, 20, 20, 60), (103, 20, 20, 80), (104, 20, 20, 80)]


def test_a_cable_that_reads_out_after_the_last_datagrams_is_the_network_not_the_disk(tmp_path):
    got = _stall_run(tmp_path, LAG, carrier="0")
    assert got["sda"] == ["waiting_net", "101", "300"] and got["sdb"] == ["waiting_net", "101", "300"], got
    assert "waiting_disk" not in got["log"]


def test_the_same_lag_with_the_cable_in_is_still_the_disk(tmp_path):
    """The other side: nothing about a carrier that reads 1 changed."""
    got = _stall_run(tmp_path, LAG, carrier="1")
    assert got["sda"][0] == "waiting_disk" and got["sdb"][0] == "waiting_disk", got


def test_a_stream_that_still_moves_is_the_disk_whatever_the_carrier_reads(tmp_path):
    """A carrier file that reads 0 while datagrams arrive in this very tick is a bad read, not a cut cable."""
    assert _stall_run(tmp_path, DISK, carrier="0")["sda"][0] == "waiting_disk"


def test_a_disk_named_first_stays_when_the_cable_goes_later(tmp_path):
    carrier = posix(tmp_path / "sys/class/net/eth0/carrier")
    got = _stall_run(tmp_path, DISK, tail=f'echo 0 > "{carrier}"; step 107 20 50 100')
    assert got["sda"] is not None and got["sda"][0] == "waiting_disk", got
