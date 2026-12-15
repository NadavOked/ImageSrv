"""#5439 -- negative control for `agent/lib/hw/inventory.sh` and `netwatch.sh`: the mutants that survived
`test_inventory.py` and `test_netwatch_agent_3064.py`, each killed here.

(`test_netwatch_neg_5168.py` of #5431 is the negative control of `agent/netwatch.c`, the C tool this script runs. It does not
mention `netwatch.sh`; nothing here repeats it.)

inventory.sh
* a PCI function whose device id cannot be read is left out, not listed with an empty id (`|| continue` -> `|| :` on
  the device id) -> `test_a_function_whose_device_id_cannot_be_read_is_left_out`

netwatch.sh
* `_nw_running`: a pid file that holds a pid which is gone is not "running" (`&&` -> `||`)
  -> `test_a_pid_file_that_holds_a_dead_pid_is_not_a_running_sample`
* a sample the tool was killed in (rc 130-299) is dropped and says rc 0 (`return 0` -> `return 1`)
  -> `test_a_killed_sample_is_dropped_and_says_rc_0`
* `netwatch_idle_start` never fails its caller and starts nothing when it should not: not a cloner, a sample already running,
  no clock, no interface (`return 0` -> `return 1`, four times) -> `test_the_idle_start_that_does_not_start_says_rc_0_and_starts_nothing`
* the gap between samples is "at least NETWATCH_GAP seconds" (`-ge` -> `-gt`) -> `test_a_sample_starts_when_the_gap_is_exactly_over`
* `netwatch_json` says rc 0 when it says nothing and when it says "pending" (`return 0` -> `return 1`, twice)
  -> `test_the_fragment_that_says_nothing_or_pending_says_rc_0`

Equivalent, and not tested (5 of 54), each with its reason:
* `inventory_pci`, `[ -e "$_d" ] || continue` -> `|| :` (`invent003`): a glob that matched nothing leaves the pattern itself,
  and the class read below fails on it and continues.
* `inventory_pci`, `_c=$(_pci_hex class) || continue` -> `|| :` (`invent005`): the class is then empty, and the `case` on it
  has its own `continue`.
* `netwatch_idle_start`, `[ -d "$RUN_DIR" ] && _nw_have` -> `||` (`netwat011`): with no RUN_DIR every file the sample would write
  is a failed redirect, the tool is never run, and nothing is kept: the same as not starting.
* `netwatch_json`, `[ "$_nw_age" -ge 0 ] || _nw_age=0` -> `-gt 0` and `-ge 1` (`netwat035`, `netwat037`): the only value that
  tells them from the original is 0, and the assignment they skip is also 0.
"""

from __future__ import annotations

from test_agent import fake_machine, sh  # noqa: F401 -- fixture
from test_inventory import _pci_device, inventory_of
from test_netprobe import _stub
from test_netwatch_agent_3064 import (  # noqa: F401 -- pytestmark: the first file's marker (bash is needed)
    _env,
    pytestmark,
)


def test_a_function_whose_device_id_cannot_be_read_is_left_out(tmp_path):
    root = tmp_path / "root"
    _pci_device(root, "0000:00:1f.6", "0x8086", "0x15bc", "0x020000")
    _pci_device(root, "0000:00:1f.7", "0x8086", "not-hex", "0x020000")
    assert inventory_of(root)["pci"] == ["8086:15bc:020000"]


def _calls(tmp_path, fake_machine, extra: str = "", prelude: str = "", name: str = "nw") -> tuple[str, str]:  # noqa: F811
    """(what the script said, how many times the tool ran) for `netwatch_idle_start`; `extra` goes into the environment,
    `prelude` runs first."""
    log = tmp_path / f"{name}.calls"
    log.unlink(missing_ok=True)
    tool = _stub(tmp_path, name, f"echo x >> {str(log).replace(chr(92), '/')}; echo '{{\"v\":1}}'; exit 0")
    out = sh(_env(fake_machine, tool, extra) + prelude + 'netwatch_idle_start; echo "rc=$?"; wait; kill $LIVE 2>/dev/null; true')
    return out.strip(), str(len(log.read_text().split()) if log.exists() else 0)


def test_a_pid_file_that_holds_a_dead_pid_is_not_a_running_sample(fake_machine, tmp_path):  # noqa: F811
    tool = _stub(tmp_path, "nw", "exit 0")
    out = sh(_env(fake_machine, tool) + '''
echo 999999 > "$RUN_DIR/netwatch.pid"; _nw_running; echo "dead=$?"
sleep 30 & echo $! > "$RUN_DIR/netwatch.pid"; _nw_running; echo "live=$?"; kill $!
''')
    assert out.split() == ["dead=1", "live=0"]


def test_a_killed_sample_is_dropped_and_says_rc_0(fake_machine, tmp_path):  # noqa: F811
    tool = _stub(tmp_path, "nw", "exit 0")
    out = sh(_env(fake_machine, tool) + 'echo x > "$RUN_DIR/netwatch.work"; _nw_finish 137; echo "rc=$?"; '
             '[ -e "$RUN_DIR/netwatch.work" ] && echo KEPT; [ -e "$RUN_DIR/netwatch.json" ] && echo SAMPLE; true')
    assert out.split() == ["rc=0"], "no sample, no half file"


def test_the_idle_start_that_does_not_start_says_rc_0_and_starts_nothing(fake_machine, tmp_path):  # noqa: F811
    assert _calls(tmp_path, fake_machine, "D_ROLE=build") == ("rc=0", "0"), "not a cloner"
    live = 'sleep 30 & LIVE=$!; echo $LIVE > "$RUN_DIR/netwatch.pid"; '
    assert _calls(tmp_path, fake_machine, prelude=live, name="nw2") == ("rc=0", "0"), "a sample is already running"
    (fake_machine["run"] / "netwatch.pid").unlink()
    assert _calls(tmp_path, fake_machine, prelude="date() { return 1; }; ", name="nw3") == ("rc=0", "0"), "no clock"
    assert _calls(tmp_path, fake_machine, "IFACE=", "SYSFS_ROOT=/nonexistent; ", name="nw4") == ("rc=0", "0"), "no interface"
    assert _calls(tmp_path, fake_machine, "RUN_DIR=/nonexistent-5439", name="nw5") == ("rc=0", "0"), "no run directory"
    assert _calls(tmp_path, fake_machine, "NETWATCH=/nonexistent-5439/nw", name="nw6") == ("rc=0", "0"), "no tool"
    assert _calls(tmp_path, fake_machine, name="nw7") == ("rc=0", "1"), "and it does start when nothing is in the way"


def test_a_sample_starts_when_the_gap_is_exactly_over(fake_machine, tmp_path):  # noqa: F811
    for now, calls in ((1029, "0"), (1030, "1")):
        (fake_machine["run"] / "netwatch.json.at").write_text("1000\n")
        clock = f'date() {{ [ "$1" = +%s ] && echo {now}; }}; '
        assert _calls(tmp_path, fake_machine, "NETWATCH_GAP=30", clock, name=f"gap{now}") == ("rc=0", calls), now


def test_the_fragment_that_says_nothing_or_pending_says_rc_0(fake_machine, tmp_path):  # noqa: F811
    tool = _stub(tmp_path, "nw", "exit 0")
    out = sh(_env(fake_machine, tool, "D_ROLE=build") + 'netwatch_json; echo " rc1=$?"')
    assert out.strip() == "rc1=0"
    out = sh(_env(fake_machine, tool) + 'netwatch_json; echo " rc2=$?"')
    assert out.strip() == ',"netwatch":{"pending":true} rc2=0'
