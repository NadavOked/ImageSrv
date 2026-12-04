"""#4697 (second part): a machine the server already marked lost is not a failed disk.

`_fail_silent` named a disk failed ("did not report for 330 seconds") for any machine that went quiet in a repair round, also one the server itself
had seen disappear in the first pass (`w.away`, #3141). For that machine the server knows one thing, that it was lost; about its disk it knows
nothing (principle 5: "not known" is not "failed"). So no `chunk_disk_failed` is written for it, the screen keeps the single reason "the machine
was lost", and the wave goes on without it, as for any lost machine. A machine that was never lost and went silent still fails by name
(`test_a_fetcher_that_died_fails_alone...`).

**Negative control:** `server/rounds/chunksend.py` back at the base: the disk `C1` is named failed with the silence reason, and the test fails
on the value of `chunk_disk_failed`.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_chunksend_2533 import ALL, rig, wait_for   # noqa: F401 -- rig is a fixture


def test_a_machine_lost_in_the_first_pass_is_not_failed_by_the_silence_of_the_repair_round(rig):
    engine = rig.make()
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper() + "1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    rig.tell("a", 1, "ended", {"A1": ALL})
    rig.members = ["a", "b"]                                  # c is lost in the first pass: the server noted it
    assert wait_for(lambda: engine._wave is not None and engine._wave.away), "the engine never noticed c was gone"
    rig.members = ["a", "b", "c"]
    rig.tell("b", 1, "ended", {"B1": ALL})
    assert rig.ask("c", 1, {"C1": [[0, 4]]}) == {"ok": True, "action": "fetch", "pass": 2, "ranges": [[5, 9]]}
    rig.members = ["a", "b"]                                  # and it is gone again before the repair round ends
    assert wait_for(lambda: engine.status()["state"] == "done", 5), engine.status()
    assert rig.named("chunk_disk_failed") == [], rig.named("chunk_disk_failed")
    assert rig.named("send_failed") == []
