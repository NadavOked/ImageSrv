"""כיסוי tools/e2e/machines.py: המכונה המדומה, בכל מקום שבו היא אמורה להיכשל בגלוי.

`test_e2e_chunk_sim_3173.py` בודק את המסלול התקין מול שרת מדומה (`_Server`), והסימולציה המלאה מריצה אותה מול שרת
אמיתי. כאן הצדדים שנשארו: תשובת שרת שאינה 200, מניפסט בלי `readback_chunks`, השולח שאינו מדווח, מעבר שלא נסגר
בזמן (השעון כאן מזויף וקופץ, כדי שה-60 שניות לא יעלו 60 שניות), וקריאת הקובץ בהפצה ישירה.
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest

from tools.e2e import harness, machines
from tools.e2e.machines import SimMachine

from test_e2e_chunk_sim_3173 import CHUNK_WAVE, _Server, _machine


class Scripted:
    """A client that answers each (method, path-suffix) from a table of (status, body) -- or raises."""

    def __init__(self, table):
        self.table = table
        self.calls = []

    def json(self, method, path, body=None):
        self.calls.append((method, path, body))
        for suffix, answer in self.table.items():
            if path.endswith(suffix):
                if isinstance(answer, Exception):
                    raise answer
                return answer(body) if callable(answer) else answer
        return 200, {}

    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        return self.table["files"](path)


@pytest.fixture
def fast_clock(monkeypatch):
    """time.time() jumps 25 seconds per call and sleep returns at once: a 60-second deadline passes in a few reads, with a sleep between."""
    state = {"now": 1000.0}

    def now():
        state["now"] += 25
        return state["now"]
    monkeypatch.setattr(machines, "time", SimpleNamespace(time=now, sleep=lambda _s: None))


MANIFEST = {"total_compressed_bytes": 100, "partitions": [{"index": 1, "file": "p1.esp.pcl.zst", "readback_chunks": 2}]}


def _scripted_machine(table, **kw):
    m = SimMachine("aa:bb:cc:00:00:20", [harness.disk("sda", harness.GB256, "DRW-A", port=1)], **kw)
    m.client = Scripted({"/manifest": (200, MANIFEST), **table})
    m.pass_sent = lambda session, part: True
    m.write_plans = [[("sda", "done")]]
    return m


# ---- the thread ------------------------------------------------------------------------------------------------------------

def test_a_machine_whose_hello_fails_stops_its_thread_and_keeps_the_exception_for_the_run_to_report():
    m = SimMachine("aa:bb:cc:00:00:20", [], interval=0.01)
    m.client = Scripted({"/hello": (500, {"error": "boom"})})
    m.run()                                                           # directly: it must return, not loop forever
    assert isinstance(m.error, RuntimeError) and "החזיר 500" in str(m.error)


def test_a_silent_machine_does_not_poll_and_stop_ends_the_loop():
    m = SimMachine("aa:bb:cc:00:00:20", [], interval=0.01)
    m.client = Scripted({})
    m.silent = True
    thread = threading.Thread(target=m.run, daemon=True)
    thread.start()
    time.sleep(0.1)
    m.stop()
    thread.join(5)
    assert not thread.is_alive() and m.client.calls == [] and m.error is None


def test_a_machine_that_joins_and_then_falls_goes_silent_and_one_that_sees_no_session_just_answers():
    m = SimMachine("aa:bb:cc:00:00:20", [], interval=0.01)
    m.silent_after_join = True
    m.client = Scripted({"/hello": (200, {"session": None})})
    m._poll()
    assert m.silent is False and m.answer == {"session": None}
    m.client = Scripted({"/hello": (200, {"session": {"id": "s", "state": "open"}})})
    m._poll()
    assert m.silent is True


def test_a_running_wave_is_written_once_and_remembered(monkeypatch):
    m = _scripted_machine({"/hello": (200, {"session": {"id": "s1", "state": "running", "image_id": "i", "engine": "chunk"}}),
                           "/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "done"})})
    m._poll()
    m._poll()                                                          # the same wave again: not written twice
    assert [w["id"] for w in m.waves] == ["s1"] and m.handled_sessions == {"s1"}
    assert sum(1 for c in m.client.calls if c[1].endswith("/progress")) == 2      # midway + final, once


# ---- _write ------------------------------------------------------------------------------------------------------------------

def test_every_target_failing_reports_failed_and_a_mix_reports_done_and_the_names_follow_the_port():
    server = _Server()
    m = _machine(server)
    m.write_plans = [[("sda", "failed", "I/O error"), ("sdb", "failed", "I/O error")]]
    m._write(dict(CHUNK_WAVE))
    assert [b["state"] for p, b in server.calls if p.endswith("/progress")][-1] == "failed"
    m.write_plans = [[("sda", "done"), ("sdb", "failed", "x")]]
    m._write(dict(CHUNK_WAVE, hostnames={"1": "PC-01", "2": "PC-02"}))
    assert m.named == [{"sda": "PC-01"}]                               # only the drawer that finished, by its slot
    assert [b["state"] for p, b in server.calls if p.endswith("/progress")][-1] == "done"


def test_a_progress_the_server_refuses_fails_the_machine_in_name():
    m = _scripted_machine({"/progress": (409, {"error": "no"}),
                           "/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "done"})})
    with pytest.raises(RuntimeError, match="progress של aa:bb:cc:00:00:20 החזיר 409"):
        m._write(dict(CHUNK_WAVE))


def test_more_plans_than_one_are_used_in_order_and_the_last_one_repeats():
    m = _scripted_machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "done"})})
    m.write_plans = [[("sda", "failed", "a")], [("sda", "done")]]
    m._write(dict(CHUNK_WAVE))
    assert len(m.write_plans) == 1 and m.write_plans[0] == [("sda", "done")]
    m._write(dict(CHUNK_WAVE, id="ses_2"))
    assert len(m.write_plans) == 1


# ---- _chunk_wave --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("chunks", [None, 0, "3", True and "x"])
def test_a_partition_without_a_usable_readback_chunks_is_a_simulation_failure(chunks):
    part = {"index": 1, "file": "p1.esp.pcl.zst"}
    if chunks is not None:
        part["readback_chunks"] = chunks
    m = _scripted_machine({"/manifest": (200, {"total_compressed_bytes": 1, "partitions": [part]})})
    with pytest.raises(RuntimeError, match="אין readback_chunks"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])


def test_a_listening_that_is_not_answered_receive_and_a_sender_nobody_reports_are_failures():
    m = _scripted_machine({"/chunk-pass": (200, {"action": "wait"})})
    with pytest.raises(RuntimeError, match="listening על מחיצה 1 נענה"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])
    m = _scripted_machine({"/chunk-pass": (200, {"action": "receive"})})
    m.pass_sent = None
    with pytest.raises(RuntimeError, match="אין לסימולציה איך לדעת"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])


def test_a_pass_the_sender_never_finishes_and_a_partition_the_server_never_closes_time_out_by_name(fast_clock):
    m = _scripted_machine({"/chunk-pass": (200, {"action": "receive"})})
    m.pass_sent = lambda session, part: False
    with pytest.raises(RuntimeError, match="לא שודר תוך 60 שניות"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])
    m = _scripted_machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "wait"})})
    with pytest.raises(RuntimeError, match="לא נסגרה תוך 60 שניות"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])


def test_with_pull_files_the_whole_partition_file_is_fetched_and_kept(monkeypatch):
    m = _scripted_machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "done"}),
                           "files": lambda path: (200, b"payload-of-" + path.rsplit("/", 1)[1].encode())})
    m.pull_files = True
    m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])
    assert m.pulled == {("img_a", "p1.esp.pcl.zst"): (200, b"payload-of-p1.esp.pcl.zst")}


def test_a_chunk_pass_or_a_manifest_the_server_refuses_fails_the_machine_in_name_and_the_manifest_is_cached():
    m = _scripted_machine({"/chunk-pass": (503, {"error": "busy"})})
    with pytest.raises(RuntimeError, match=r"chunk-pass של aa:bb:cc:00:00:20 \(listening, מחיצה 1\) החזיר 503"):
        m._chunk_pass(dict(CHUNK_WAVE), 1, "listening", [])
    m = _scripted_machine({"/manifest": (404, {"error": "gone"})})
    with pytest.raises(RuntimeError, match="משיכת מניפסט img_a החזירה 404"):
        m._manifest("img_a")
    m = _scripted_machine({})
    assert m._total_bytes("img_a") == 100 and m._total_bytes("img_a") == 100
    assert sum(1 for c in m.client.calls if c[1].endswith("/manifest")) == 1


def test_a_wave_that_the_hello_did_not_say_is_chunk_fails_the_machine_before_any_progress():
    m = _scripted_machine({})
    with pytest.raises(RuntimeError, match="אינו במנוע החתיכות"):
        m._write({"id": "ses_x", "image_id": "img_a", "state": "running"})
    assert not [c for c in m.client.calls if c[1].endswith("/progress")]


def test_an_ended_answer_that_is_neither_wait_nor_done_fails_the_machine_by_name():
    m = _scripted_machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "fetch"})})
    with pytest.raises(RuntimeError, match="ended על מחיצה 1 נענה"):
        m._chunk_wave(dict(CHUNK_WAVE), m.write_plans[0])
