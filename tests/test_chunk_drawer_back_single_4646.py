"""#4646 -- a round of ONE target whose drawer was pulled in the first pass, pushed back and completed.

Metal 02/12 (d25-return, cloner 1, one drawer): the drawer was pulled 41 s into partition 3 and was back 20 s later; it
completed the partition over HTTP in the background (agent: "a pulled drawer is back and completed -- the machine is in the
round again"). Two things on the server then failed the round:

1. the sender went on multicasting a whole 17GB partition to nobody for 15 minutes -- its only receiver had told the server
   `ended` (every target failed) 41 s in;
2. at the end of the pass `left` ("a live machine with a disk that did not fail") was empty, because the failed mark of the
   pulled drawer is never lifted: `send_failed`, and the agent, told the round was closed, wiped the GPT of the finished disk.

What is asserted is what the server does and tells the machine: the sender is cut when nobody of the pass listens any more,
the wave WAITS for a machine that says its drawer is pulled and goes on to the next partition when the machine is back, and
everything that was true before stays true -- a drawer that never comes back still fails the wave by name, and a pass is never
cut while another machine still listens.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.rounds import chunksend

from fakesend import FakeProcess
from test_chunksend_2533 import ALL, SID, Lib, Runner, rig, wait_for  # noqa: F401  (rig is a fixture)


class Blocking(Runner):
    """A sender that goes on until it is told to stop, and that raises `TimeoutExpired` for a bounded wait, like the real one."""

    def __call__(self, cmd):
        self.lists.append(None)
        self.commands.append(cmd)
        self.processes.append(FakeProcess(cmd, block=True))
        return self.processes[-1]

PULLED = [{"serial": "A1", "write_mbps": 120, "failed": True, "pulled": True, "durable": [{"part": 3, "ranges": [[0, 1]]}]}]


class Two(Lib):
    """Partition 3 (ten chunks) and a second one, 5 (one chunk): the wave must go on to it."""

    def get(self, image_id):
        return {"id": image_id, "partitions": [
            {"index": 3, "file": "p3.windows.pcl.zst", "index_xxh64": "0" * 16, "readback_chunks": 10},
            {"index": 5, "file": "p5.recovery.pcl.zst", "index_xxh64": "0" * 16, "readback_chunks": 1}]}


@pytest.fixture()
def lib(tmp_path):
    root = tmp_path / "two"
    root.mkdir()
    made = Two(root)
    (root / "p5.recovery.pcl.zst").write_bytes(b"z")
    (root / "p5.recovery.pcl.zst.idx").write_text(
        "IMAGESRV-IDX 2 raw 4194304 0 0 - 4194304 1 1\n0 1 0000000000000000\n", encoding="ascii")
    return made


def ended(engine, mac, targets, part=3):
    return engine.report(SID, mac, {"part": part, "pass": 1, "state": "ended", "targets": targets})


def test_the_only_drawer_pulled_and_back_and_complete_goes_on_to_the_next_partition_and_the_round_is_done(rig, lib):
    rig.members = ["a"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    assert ended(engine, "a", PULLED)["action"] == "wait"
    # the machine says its last drawer is pulled: the wave waits for it, and does not fail by name
    assert not wait_for(lambda: rig.named("send_failed"), 0.5), rig.named("send_failed")
    assert engine.status()["state"] != "failed"
    # the drawer is back and completed in the background: the machine asks again, and its drawer is no longer said pulled
    got = []
    assert wait_for(lambda: (got.append(ended(engine, "a", [])) or got[-1].get("action") != "wait")), got[-1]
    assert got[-1]["action"] == "done", got[-1]                              # partition 3 is closed for it
    assert "fail" not in got[-1], got[-1]                                    # and the drawer that is back is not told to fail again
    assert wait_for(lambda: engine.status()["partition"] == 5, 5), engine.status()
    assert rig.tell("a", 1, "listening", {"A1": []}, part=5) == {"ok": True, "action": "receive", "pass": 1}
    assert rig.ask_part("a", 5, {"A1": [[0, 0]]})["action"] == "done"
    assert wait_for(lambda: engine.status()["state"] == "done"), engine.status()
    assert rig.named("send_failed") == [] and len(rig.named("send_done")) == 1


def test_a_drawer_that_never_comes_back_still_fails_the_wave_by_name_after_the_wait(rig, lib, monkeypatch):
    monkeypatch.setattr(chunksend, "PULLED_BACK_S", 0.3, raising=False)   # not there before the fix: the test fails on what happens
    rig.members = ["a"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    ended(engine, "a", PULLED)
    assert wait_for(lambda: engine.status()["state"] == "failed", 5), engine.status()
    # the failure has its name from the first moment it is visible: `_fail` sets state and error together, under the lock
    assert "לא נשאר אף מחשב חי" in engine.status()["error"], engine.status()
    # #5347: and it records `send_failed` AFTER the lock (`on_event` writes to the DB): wait for the event, do not assume it
    assert wait_for(lambda: rig.named("send_failed"), 5), rig.events
    assert "לא נשאר אף מחשב חי" in rig.named("send_failed")[0]


def test_a_machine_that_left_while_its_drawer_was_pulled_fails_the_wave_at_once(rig, lib):
    rig.members = ["a"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    ended(engine, "a", PULLED)
    rig.members = []                                   # the agent left the round (its hold ran out): nobody to wait for
    assert wait_for(lambda: engine.status()["state"] == "failed", 3), engine.status()


def test_a_drawer_that_failed_for_good_is_not_waited_for(rig, lib):
    """`failed` without `pulled` is a write error, not a drawer that can come back: the wave fails now, as it did."""
    rig.members = ["a"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    ended(engine, "a", [{**PULLED[0], "pulled": False}])
    assert wait_for(lambda: engine.status()["state"] == "failed", 3), engine.status()


def test_the_sender_is_cut_when_every_receiver_of_the_pass_has_ended(rig, lib):
    rig.runner = Blocking()
    rig.members = ["a"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    ended(engine, "a", PULLED)
    assert wait_for(lambda: rig.runner.processes[0].poll() is not None, 3), "the sender kept sending to nobody"
    assert rig.runner.processes[0].terminated and rig.runner.processes[0].code == -15
    assert engine.status()["state"] != "failed"        # the cut pass is not the sender failing
    got = []
    assert wait_for(lambda: (got.append(ended(engine, "a", [])) or got[-1].get("action") != "wait")), got[-1]
    assert got[-1]["action"] == "done"


def test_the_sender_is_not_cut_while_another_machine_still_listens(rig, lib):
    rig.runner = Blocking()
    rig.members = ["a", "b"]
    engine = rig.make(lib=lib)
    rig.tell("a", 1, "listening", {"A1": []})
    rig.tell("b", 1, "listening", {"B1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    ended(engine, "a", PULLED)
    assert not wait_for(lambda: rig.runner.processes[0].poll() is not None, 0.5), "b is still receiving"
    rig.runner.processes[0].release()                  # the pass ends by itself
    rig.tell("b", 1, "ended", {"B1": ALL})
    assert wait_for(lambda: engine.status()["partition"] == 5, 5), engine.status()
    assert rig.named("send_failed") == []
