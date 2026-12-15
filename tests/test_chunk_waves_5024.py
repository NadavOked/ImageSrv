"""#5024 (S3a of #3898): the chunk engine holds several waves -- one engine per wave, each on the port pair of its slot.

Two waves run at once on one `ChunkEngine` (`ctx.chunk`): they do not share a port, a stop of one does not touch the other, and
`session_fields` (hello) gives each machine the port of ITS wave. Without `slot_of` (what every server does today, because
`PARALLEL_ROUNDS` is off) the engine is the single-wave engine it always was."""

from __future__ import annotations

import time

import pytest

import chunkcast_rig as C
from server.core import ports
from server.rounds import chunkctx, chunksend
from server.brain import ceilings as brain_ceilings

SLOTS = {"S-1": 0, "S-2": 1}


class Proc:
    def __init__(self):
        self.code, self.stopped = 0, False

    def wait(self, timeout=None):
        end = time.monotonic() + 10
        while not self.stopped and time.monotonic() < end:
            time.sleep(0.01)
        assert self.stopped, "the fake chunkcast was never released"
        return self.code

    def poll(self):
        return self.code if self.stopped else None

    def terminate(self):
        self.code, self.stopped = -15, True

    kill = terminate


class Runner:
    def __init__(self):
        self.commands, self.processes = [], []

    def __call__(self, cmd):
        self.commands.append(cmd)
        self.processes.append(Proc())
        return self.processes[-1]


class Lib:
    def __init__(self, root, chunks=10):
        self.root = root
        (root / "p3.windows.pcl.zst").write_bytes(b"z" * chunks)
        (root / "p3.windows.pcl.zst.idx").write_text(
            f"IMAGESRV-IDX 2 raw 4194304 0 0 - {chunks * 4194304} {chunks} {chunks}\n"
            + "".join(f"{k} 1 {k:016x}\n" for k in range(chunks)), encoding="ascii")

    def get(self, image_id):
        return {"id": image_id, "partitions": [{"index": 3, "file": "p3.windows.pcl.zst", "index_xxh64": "0" * 16,
                                                "readback_chunks": 10}, {"index": 4, "file": None}]}

    def file_path(self, image_id, name):
        return self.root / name


def wait_for(check, seconds=5.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


MEMBERS = {"S-1": ["a"], "S-2": ["b"]}
MAC_OF = {"S-1": "a", "S-2": "b"}


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(chunksend, "POLL_S", 0.01)
    monkeypatch.setattr(brain_ceilings, "ENDED_GRACE_S", 0)

    class Rig:
        runner = Runner()

        def make(self, slots=SLOTS):
            self.engine = chunksend.ChunkEngine(
                Lib(tmp_path), live_members=lambda sid: list(MEMBERS[sid]), lost_wait=lambda: 1, write_floor=lambda: 50,
                runner=self.runner, portbase=chunkctx.PRODUCTION_PORTBASE, max_wait=1, start_timeout=1,
                wave_bitrate=lambda session: "700m", ledger=C.MemLedger(), wants=lambda sid: sid in MEMBERS)
            self.engine.slot_of = None if slots is None else slots.get
            for mac in ("a", "b"):
                self.engine.note_agent(mac, ["chunk"])
            return self.engine

        def listen(self, sid):
            """The wave's one machine says "listening": the engine starts to send."""
            return self.engine.report(sid, MAC_OF[sid], {"part": 3, "pass": 1, "state": "listening", "targets": [
                {"serial": MAC_OF[sid].upper() + "1", "write_mbps": 120, "durable": [{"part": 3, "ranges": []}]}]})

        def run(self, sid):
            assert self.engine.start({"id": sid, "image_id": "img_1"}) is None
            assert self.listen(sid)["action"] == "receive"

    rig = Rig()
    yield rig
    if hasattr(rig, "engine"):
        rig.engine.close()


def flag(cmd, name):
    return cmd[cmd.index(name) + 1]


def test_two_waves_run_at_once_each_on_the_port_pair_of_its_slot(rig):
    engine = rig.make()
    rig.run("S-1")
    rig.run("S-2")           # before #5024: "המנוע עדיין משדר את הסבב S-1" -- the second wave was refused
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    first, second = sorted(rig.runner.commands, key=lambda c: flag(c, "--session") != engine.key_for("S-1"))
    assert flag(first, "--to") == f"{chunksend.GROUP}:{ports.wave_ports(0)[0]}"
    assert flag(first, "--control-port") == str(ports.wave_ports(0)[1])
    assert flag(second, "--to") == f"{chunksend.GROUP}:{ports.wave_ports(1)[0]}"
    assert flag(second, "--control-port") == str(ports.wave_ports(1)[1])
    assert flag(first, "--session") != flag(second, "--session")
    assert {s["session_id"] for s in engine.statuses()} == {"S-1", "S-2"}


def test_stopping_one_wave_leaves_the_other_sending(rig):
    engine = rig.make()
    rig.run("S-1")
    rig.run("S-2")
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    assert engine.stop("S-2") is None
    assert wait_for(lambda: engine.status("S-2")["state"] == "stopped")
    assert engine.status("S-1")["state"] not in ("stopped", "failed", "done")
    assert [p.poll() for p in rig.runner.processes] == [None, -15] or [p.poll() for p in rig.runner.processes] == [-15, None]
    assert sum(p.poll() is None for p in rig.runner.processes) == 1       # the wave of S-1 still has its send
    assert engine.status()["session_id"] == "S-1"                          # "the" status is the live wave
    engine.stop()                                                          # no id: every wave
    assert wait_for(lambda: engine.status("S-1")["state"] == "stopped")


def test_hello_gives_each_machine_the_port_of_its_own_wave_even_before_start(rig):
    engine = rig.make()
    assert engine.session_fields("S-2")["chunk"]["port"] == ports.wave_ports(1)[0]       # `wants`, no `start` yet
    assert engine.session_fields("S-1")["chunk"]["port"] == ports.wave_ports(0)[0]
    rig.run("S-1")
    rig.run("S-2")
    assert engine.session_fields("S-1")["chunk"]["port"] == ports.wave_ports(0)[0]
    assert engine.session_fields("S-2")["chunk"]["port"] == ports.wave_ports(1)[0]
    assert engine.session_fields("S-1")["chunk"]["key"] != engine.session_fields("S-2")["chunk"]["key"]


def test_the_budget_is_what_all_the_waves_ask_for_together(rig):
    engine = rig.make()
    rig.run("S-1")
    assert wait_for(lambda: engine.sending_bps() > 0)
    one = engine.sending_bps()
    rig.run("S-2")
    assert wait_for(lambda: engine.sending_bps() == 2 * one)


def test_a_slot_that_has_no_port_pair_or_that_cannot_be_read_refuses_the_wave_by_name(rig):
    engine = rig.make({"S-1": 0, "S-2": ports.WAVE_SLOTS})
    assert "אין זוג פורטים" in engine.start({"id": "S-2", "image_id": "img_1"})
    engine = rig.make()

    def unreadable(sid):
        raise OSError("db is locked")
    engine.slot_of = unreadable
    refused = engine.start({"id": "S-1", "image_id": "img_1"})
    assert "לא הצלחנו לקרוא את החריץ" in refused
    assert rig.runner.commands == [] and engine.status() is None             # not started on slot 0 by default


def test_without_slot_of_it_is_the_single_wave_engine_of_before(rig):
    engine = rig.make(slots=None)
    rig.run("S-1")
    assert engine.start({"id": "S-2", "image_id": "img_1"}) == "השידור של S-2 לא הופעל: המנוע עדיין משדר את הסבב S-1"
    assert engine._siblings == {}
    assert engine.port == ports.wave_ports(0)[0]


def test_the_status_of_a_wave_is_read_from_the_engine_that_holds_it_not_from_the_newest_wave(rig):
    """The brain's `_repair`, the server senses and the join watch ask "what is wave X doing": with two waves the unnamed
    `status()` is the newest one, so they ask by the wave (`chunkwaves.status_for`)."""
    from server.rounds import chunkwaves
    engine = rig.make()
    rig.run("S-1")
    rig.run("S-2")
    assert wait_for(lambda: len(rig.runner.commands) == 2)
    assert chunkwaves.status_for(engine, "S-1")["session_id"] == "S-1"
    assert chunkwaves.status_for(engine, "S-2")["session_id"] == "S-2"
    assert chunkwaves.status_for(engine, "S-3") is None

    class Fake:                          # an engine that holds one wave (a test's fake, or the single-wave engine of before)
        def status(self):
            return {"session_id": "S-9"}
    assert chunkwaves.status_for(Fake(), "S-9") == {"session_id": "S-9"}
    assert chunkwaves.status_for(Fake(), "S-1") is None
