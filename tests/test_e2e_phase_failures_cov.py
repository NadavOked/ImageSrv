"""כיסוי הצדדים של שלבי הסימולציה (`tools/e2e/phase_*.py`) שרק שרת שמתקלקל מגיע אליהם.

הסימולציה המלאה עוברת אותם ברצף הירוק (וה-CI מודד אותה). מה שהיא אינה מגיעה אליו: מסך החדר שמחזיר שגיאה, מכונת
הבנייה שה-hello שלה נדחה, והמכונה המדומה של שלב 9ג כשהשרת עונה לה דבר שאינו מה שצפוי, או משלים לה בייטים שאינם של
המקור. כל אחד מאלה צריך להיות כשל בשם, ולא תקלה שנראית כתקלת שרת.
"""

from __future__ import annotations

import http.server
import threading
from types import SimpleNamespace

import pytest

from tools.e2e import harness, phase_chunk, phase_direct, phase_room
from tools.e2e.phase_chunk import ChunkMachine, _index, _union


class FakeClient:
    """A client answering each path suffix from a table of (status, body) -- or a callable of the request body."""

    def __init__(self, table):
        self.table = table
        self.calls = []

    def json(self, method, path, body=None):
        self.calls.append((method, path, body))
        for suffix, answer in self.table.items():
            if path.endswith(suffix):
                return answer(body) if callable(answer) else answer
        return 200, {}

    def request(self, method, path, body=None, **kw):
        self.calls.append((method, path, body))
        for suffix, answer in self.table.items():
            if path.endswith(suffix):
                return answer
        return 200, b""


# ---- the room screen and the builder's hello ---------------------------------------------------------------------------------

@pytest.mark.parametrize("module", [phase_room, phase_direct])
def test_the_room_screen_names_a_stopped_heartbeat_and_a_non_200_answer(module):
    ctx = SimpleNamespace(cloner=SimpleNamespace(error=RuntimeError("hello 500")), deploy=FakeClient({"/room": (200, {"round": None})}))
    with pytest.raises(SystemExit, match="room heartbeat stopped: hello 500"):
        module._room(ctx)
    ctx = SimpleNamespace(cloner=SimpleNamespace(error=None), deploy=FakeClient({"/room": (503, {"error": "down"})}))
    with pytest.raises(SystemExit, match="מסך החדר החזיר 503"):
        module._room(ctx)
    ctx = SimpleNamespace(cloner=SimpleNamespace(error=None), deploy=FakeClient({"/room": (200, {"round": None})}))
    assert module._room(ctx) == {"round": None}


def test_the_builders_hello_is_refused_in_name_and_otherwise_its_task_is_returned(monkeypatch):
    builder = SimpleNamespace(mac="aa:bb:cc:00:00:10", disks=[], answer=None)
    monkeypatch.setattr(phase_direct, "_builder", FakeClient({"/hello": (409, {"error": "not now"})}))
    with pytest.raises(SystemExit, match="hello של מחשב הבנייה החזיר 409"):
        phase_direct._task(SimpleNamespace(builder=builder))
    monkeypatch.setattr(phase_direct, "_builder", FakeClient({"/hello": (200, {"task": {"id": "t1"}})}))
    assert phase_direct._task(SimpleNamespace(builder=builder)) == {"id": "t1"} and builder.answer == {"task": {"id": "t1"}}
    monkeypatch.setattr(phase_direct, "_builder", FakeClient({"/hello": (200, {})}))
    assert phase_direct._task(SimpleNamespace(builder=builder)) is None


# ---- the 9c machine -------------------------------------------------------------------------------------------------------------

INDEX = "header\n0 4194304\n4194304 4194304\n8388608 1048576\n\n"
SESSION = {"id": "ses_1", "image_id": "img_a"}


def _machine(table, **kw):
    m = ChunkMachine("aa:bb:cc:00:00:31", [harness.disk("sda", harness.GB256, "S1", port=1)], missed={3: 1},
                     image_id="img_a", source={3: b"x" * (9 << 20)}, file_names={3: "p3.windows.pcl.zst"}, **kw)
    m.client = FakeClient({"/index/3": (200, INDEX.encode("ascii")), **table})
    m.pass_sent = lambda session, part: True
    return m


def test_the_index_is_read_as_offset_and_length_per_chunk_and_a_refused_one_is_named():
    assert _index(FakeClient({"/index/3": (200, INDEX.encode("ascii"))}), "img_a", 3) == [(0, 4194304), (4194304, 4194304), (8388608, 1048576)]
    with pytest.raises(RuntimeError, match="האינדקס של מחיצה 3 לא הוגש לחבר בסבב: 403"):
        _index(FakeClient({"/index/3": (403, b"")}), "img_a", 3)


def test_union_merges_overlapping_and_adjacent_ranges_and_keeps_separate_ones_apart():
    assert _union([[0, 2]], [[3, 5]]) == [[0, 5]]
    assert _union([[0, 4]], [[2, 3]]) == [[0, 4]]
    assert _union([[5, 6]], [[0, 1]]) == [[0, 1], [5, 6]]
    assert _union([], []) == []


def test_a_chunk_pass_the_server_refuses_fails_the_machine_in_name():
    m = _machine({"/chunk-pass": (500, {"error": "x"})})
    m.held[3] = []
    with pytest.raises(RuntimeError, match=r"chunk-pass של aa:bb:cc:00:00:31 \(מחיצה 3, listening\) החזיר 500"):
        m._post(dict(SESSION), 3, 1, "listening")


def test_a_listening_that_is_not_answered_receive_fails_the_machine():
    m = _machine({"/chunk-pass": (200, {"action": "wait"})})
    with pytest.raises(RuntimeError, match="האזנה למחיצה 3 נענתה"):
        m._chunk_wave(dict(SESSION), [("sda", "done")])


def test_an_answer_that_is_not_done_fetch_or_wait_fails_the_machine_and_is_recorded():
    m = _machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "multicast"})})
    with pytest.raises(RuntimeError, match="המעבר בהשלמה במולטיקאסט אינו כאן"):
        m._chunk_wave(dict(SESSION), [("sda", "done")])
    assert m.actions == [(3, "multicast")]


@pytest.fixture
def fast_clock(monkeypatch):
    state = {"now": 1000.0}

    def now():
        state["now"] += 50
        return state["now"]
    monkeypatch.setattr(phase_chunk, "time", SimpleNamespace(time=now, sleep=lambda _s: None))


def test_a_partition_the_server_keeps_answering_wait_to_times_out_in_name(fast_clock):
    m = _machine({"/chunk-pass": lambda b: (200, {"action": "receive" if b["state"] == "listening" else "wait", "poll": 4})})
    with pytest.raises(RuntimeError, match="לא נסגרה תוך 120 שניות"):
        m._chunk_wave(dict(SESSION), [("sda", "done")])


def test_a_pass_the_engine_never_sent_times_out_in_name(fast_clock):
    m = _machine({})
    m.pass_sent = lambda session, part: False
    with pytest.raises(RuntimeError, match="השרת לא שידר את מחיצה 3 תוך 90 שניות"):
        m._wait_pass_sent(dict(SESSION), 3)


@pytest.fixture
def files_server():
    """Serves /api/v1/images/img_a/files/p3.windows.pcl.zst for a Range request, with bytes the case chooses."""
    state = {"body": b"", "status": 206}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = state["body"]
            self.send_response(state["status"])
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", state
    srv.shutdown()
    srv.server_close()


def test_fetch_downloads_the_range_compares_it_to_the_source_and_remembers_what_it_now_holds(files_server):
    base, state = files_server
    m = _machine({"/chunk-pass": (200, {"ok": True})})
    m.client = FakeClient({"/chunk-pass": (200, {"ok": True})})
    m.client.base, m.client.console_base = base, base
    m.index[3] = [(0, 4), (4, 4), (8, 4)]
    m.source[3] = b"AAAABBBBCCCC"
    m.held[3] = [[0, 0]]
    state["body"] = b"BBBBCCCC"
    m._fetch(dict(SESSION), 3, 2, [[1, 2]])
    assert m.fetched[3] == [("1-2", True)] and m.held[3] == [[0, 2]]
    assert any(c[1].endswith("/chunk-pass") and c[2]["state"] == "fetching" and c[2]["pass"] == 2 for c in m.client.calls)


def test_fetch_of_bytes_that_are_not_the_sources_fails_the_machine_and_does_not_claim_them(files_server):
    base, state = files_server
    m = _machine({})
    m.client = FakeClient({})
    m.client.base, m.client.console_base = base, base
    m.index[3] = [(0, 4), (4, 4)]
    m.source[3] = b"AAAABBBB"
    m.held[3] = []
    state["body"] = b"XXXX"
    with pytest.raises(RuntimeError, match=r"טווח 1-1 של מחיצה 3: 206, הבייטים אינם של המקור"):
        m._fetch(dict(SESSION), 3, 2, [[1, 1]])
    assert m.fetched[3] == [("1-1", False)] and m.held[3] == []
    state["body"], state["status"] = b"BBBB", 200                              # right bytes, wrong status: a whole file, not a range
    with pytest.raises(RuntimeError, match="200, הבייטים אינם של המקור"):
        m._fetch(dict(SESSION), 3, 2, [[1, 1]])
