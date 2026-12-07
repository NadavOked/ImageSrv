"""#4665 -- a pass on the air whose listeners are all gone is cut, in any round; it used to wait for `chunkcast send` with no limit.

`_wait_pass` had one bounded wait: the carousel (B7), and since #4646 the first pass when every machine that listened to it said
`ended`. Any other pass -- a repair pass, or a first pass whose listeners did not say `ended` but vanished -- was
`process.wait()` with no timeout and no look at who was still receiving. Metal 02/12 (#4646): a sender held a partition for ~907 s
with `no-feedback` repeating and nobody there.

Now, for every pass, when none of the machines that listened to it is live for `lost_wait()` seconds, the sender is terminated and
the round goes on from the ledger, as after any pass; the machines get the grace of the wave's own wait for a lost machine, so a
reconnect inside it is not a cut. NOT done here (a decision, not code): a time ceiling for a pass whose listeners are live and
silent -- a legitimate pass of a big partition can take longer than any number written here -- and a journal line for the cut.

The senders here are fakes that block until told, like the real one mid-pass; `lost_wait` is 1 s in the rig.
"""

from __future__ import annotations

import time

import pytest

pytest.importorskip("fastapi")

from fakesend import FakeProcess
from test_chunksend_2533 import ALL, Lib, Runner, rig, wait_for  # noqa: F401  (rig is a fixture)


class Blocking(Runner):
    """A sender that goes on until it is told to stop, and that raises `TimeoutExpired` for a bounded wait, like the real one."""

    def __call__(self, cmd):
        self.lists.append(None)
        self.commands.append(cmd)
        self.processes.append(FakeProcess(cmd, block=True))
        return self.processes[-1]


def cut(process) -> bool:
    return process.poll() is not None and process.terminated


def test_a_first_pass_whose_only_listener_is_gone_is_cut_after_the_wait_for_a_lost_machine(rig):
    rig.runner = Blocking()
    rig.members = ["a"]
    rig.make()
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.members = []                                    # the agent left the round: nobody receives
    began = time.monotonic()
    assert wait_for(lambda: cut(rig.runner.processes[0]), 6), "the sender went on for a pass nobody receives"
    assert time.monotonic() - began >= 0.9, "cut before the grace of a lost machine (lost_wait is 1s here)"
    assert rig.runner.processes[0].code == -15


def test_a_listener_that_is_back_inside_the_grace_does_not_cut_the_pass(rig):
    """Control: a reconnect is not a departure."""
    rig.runner = Blocking()
    rig.members = ["a"]
    rig.make()
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.members = []
    time.sleep(0.3)
    rig.members = ["a"]
    assert not wait_for(lambda: cut(rig.runner.processes[0]), 2.0), "a machine that came back inside the grace cut the pass"


def test_a_pass_is_not_cut_while_one_of_its_listeners_is_live(rig):
    """Control: the check is "none of them", not "one of them left"."""
    rig.runner = Blocking()
    rig.members = ["a", "b"]
    rig.make()
    rig.tell("a", 1, "listening", {"A1": []})
    rig.tell("b", 1, "listening", {"B1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.members = ["b"]
    assert not wait_for(lambda: cut(rig.runner.processes[0]), 2.0), "b is still receiving"


def _repair_pass_on_the_air(rig):
    """Round 1 ends (a whole; b and c lack chunks), and the engine sends a repair pass to b and c, which have said `listening`."""
    rig.runner = Blocking()
    engine = rig.make()
    for mac in ("a", "b", "c"):
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    lacks = [[0, 4], [7, 9]]
    rig.tell("a", 1, "ended", {"A1": ALL})
    rig.tell("b", 1, "ended", {"B1": lacks})
    assert rig.ask("c", 1, {"C1": lacks}) == {"ok": True, "action": "receive", "pass": 2}
    rig.tell("b", 2, "listening", {"B1": lacks})
    rig.tell("c", 2, "listening", {"C1": lacks})
    assert wait_for(lambda: len(rig.runner.commands) == 2), rig.runner.commands
    return engine


def test_a_repair_pass_whose_listeners_are_all_gone_is_cut(rig):
    _repair_pass_on_the_air(rig)
    rig.members = ["a"]                                 # b and c, the pass's listeners, are lost; a is whole and not in it
    assert wait_for(lambda: cut(rig.runner.processes[1]), 6), "the sender went on with a repair pass nobody receives"
    assert rig.runner.processes[1].code == -15


def test_a_repair_pass_with_a_live_listener_is_not_cut(rig):
    """Control: c is still there."""
    _repair_pass_on_the_air(rig)
    rig.members = ["a", "c"]
    assert not wait_for(lambda: cut(rig.runner.processes[1]), 2.0), "c is still receiving"


def test_a_repair_pass_is_not_cut_because_its_listeners_said_ended(rig):
    """Control (what #4646 left alone, and so does this): only the FIRST pass is cut when every listener said `ended`."""
    _repair_pass_on_the_air(rig)
    rig.tell("b", 2, "ended", {"B1": ALL})
    rig.tell("c", 2, "ended", {"C1": ALL})
    assert not wait_for(lambda: cut(rig.runner.processes[1]), 1.0), "a repair pass was cut by `ended` (that is not what this changes)"
