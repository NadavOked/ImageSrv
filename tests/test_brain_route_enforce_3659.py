"""#3659 (K5, `enforce`): a small completion tail goes to HTTP now, instead of one more multicast pass.

Before: with `brain_veto_mode=enforce` the brain wrote `COMPLETE_ROUTE = HTTP_TAIL` ("the whole completion over HTTP, in
seconds") and the engine went on to multicast the chunks two cloners lacked, once more. In a lossy network that pass
loses the same chunks again (VM lab 03/12, `s12-2x1-loss5`: two drives wiped), and the HTTP completion that would have
saved the round only came a round later.

Here: the real server (`room_server`), two cloners with one drawer each, a partition of 10 chunks. After the first pass
the first cloner holds 0-4 and the second 0-3: 5-9 are lacking to both, so the code of today multicasts them again (D8)
and the second one fetches 4 alone (D10). In `enforce` both fetch their own over HTTP at once (D9) and the sender is not
run again; in `shadow` and `off` the round is exactly the one of today.

This file does not import `server.brain.route` (the unit half, `test_brain_route_enforce_3659_unit.py`, does): the tests
here read what the server answered and wrote, so with the production files back at the base they fail on behaviour.

**Negative control:** `server/brain/route.py` and `server/app.py` back at the base: the (neg) test fails -- the cloners are
told `receive` instead of `fetch` (and a second `chunkcast send` would follow). The `shadow`, default and `off` tests pass in
both states: they are the proof that only `enforce` changed.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fakesend import Cloners, wait_for
from server.brain import memory
from server.db import set_setting

from conftest import MANIFEST_256
from test_chunksend_2533 import _index_the_image
from test_server_room import CLONER1, CLONER2, cloner_hello, room, room_body, room_server  # noqa: F401 -- a fixture

CHUNKS = 10
DRAWERS = {CLONER1: ["S1"], CLONER2: ["S2"]}
FIRST_PART = next(p["index"] for p in MANIFEST_256["partitions"] if p.get("file"))
#: what each cloner holds after the first pass: 5-9 lack to both, and 4 only to the second
HELD = {CLONER1: [[0, 4]], CLONER2: [[0, 3]]}


def _rows(ctx, action: str = "COMPLETE_ROUTE") -> list[dict]:
    return [d for d in memory.decisions(ctx.conn, rule="K5", limit=200) if d["action"] == action]


def _evidence(row: dict, key: str) -> str | None:
    return next((e.split("=", 1)[1] for e in row.get("evidence") or [] if str(e).startswith(key + "=")), None)


def _wave(room_server, mode: str | None) -> tuple[str, Cloners]:
    """A room round of two cloners, one drawer each, up to a running wave, with `brain_veto_mode` as `mode`."""
    ctx, deploy, anon = room_server["ctx"], room_server["deploy"], room_server["anon"]
    _index_the_image(ctx, chunks=CHUNKS)
    if mode is not None:
        set_setting(ctx.conn, "brain_veto_mode", mode)
    opened = deploy.post("/api/console/room", json=room_body(room_server, 2, DRAWERS))
    assert opened.status_code == 200, opened.text
    wave = ctx.conn.execute("SELECT wave_session_id FROM room_rounds ORDER BY rowid DESC LIMIT 1").fetchone()[0]
    for mac, serials in DRAWERS.items():
        cloner_hello(anon, mac, serials)
    if room(deploy)["round"]["wave_state"] != "running":
        deploy.post("/api/console/room/start")
    assert wait_for(lambda: room(deploy)["round"]["wave_state"] == "running", 10), room(deploy)["round"]
    return wave, Cloners(anon, wave, DRAWERS)


def _first_pass_then_ask(room_server, cloners: Cloners) -> dict[str, dict]:
    """Both cloners listen, the engine sends the first pass, both report `ended` with what they hold; each one's answer
    for the next round (the server answers `wait` until everyone reported)."""
    recorder = room_server["recorder"]
    cloners.listen(FIRST_PART)
    assert wait_for(lambda: len(recorder.commands) == 1, 10), recorder.commands
    answers: dict[str, dict] = {}

    def asked() -> bool:
        for mac, held in HELD.items():
            got = cloners.tell(mac, FIRST_PART, "ended", durable=held)
            assert got.status_code == 200, got.text
            answers[mac] = got.json()
        return all(a.get("action") != "wait" for a in answers.values())

    assert wait_for(asked, 10), answers
    return answers


def test_enforce_a_shared_small_tail_is_fetched_over_http_and_no_second_pass_is_sent(room_server):
    """(neg) HTTP_TAIL in enforce: both cloners are told to fetch their own (5-9, and 4-9), the sender does not run again,
    the wave finishes, and the K5 row says `enforce` with what happened."""
    ctx, recorder = room_server["ctx"], room_server["recorder"]
    wave, cloners = _wave(room_server, "enforce")
    answers = _first_pass_then_ask(room_server, cloners)

    assert answers[CLONER1] == {"ok": True, "action": "fetch", "pass": 2, "ranges": [[5, 9]]}, answers
    assert answers[CLONER2] == {"ok": True, "action": "fetch", "pass": 2, "ranges": [[4, 9]]}, answers
    assert not wait_for(lambda: len(recorder.commands) > 1, 0.5), recorder.commands      # no second multicast pass

    for mac in DRAWERS:
        assert cloners.tell(mac, FIRST_PART, "ended", pass_=2, durable=[[0, CHUNKS - 1]]).json()["ok"] is True
    assert wait_for(lambda: len(_rows(ctx)) == 1 and (_rows(ctx)[0]["outcome"] or "").startswith("בוצע"), 10), _rows(ctx)
    row = _rows(ctx)[0]
    assert row["mode"] == "enforce" and row["verdict"] == "HTTP_TAIL" and row["round_id"] == wave, row
    assert _evidence(row, "executed") == "HTTP" and _evidence(row, "engine_plan") == "matches", row["evidence"]
    assert _evidence(row, "today") == "MULTICAST" and _evidence(row, "shared") == "5"       # what the code of today would have done
    assert "HTTP" in row["outcome"] and "המנוע לא שידר" in row["outcome"], row["outcome"]
    assert row["actual"] is not None and row["predicted"] is not None                         # still measured (#3446)

    ctx.chunk.stop(wave)
    assert wait_for(lambda: ctx.chunk.status()["state"] == "stopped", 10)
    assert ctx.chunk.status()["multicast_chunks"] == 0 and ctx.chunk.status()["fetched_chunks"] == 5 + 6


@pytest.mark.parametrize("mode", ["shadow", None], ids=["shadow", "the default"])
def test_shadow_and_the_default_the_round_is_the_one_of_today_and_the_row_says_shadow(room_server, mode):
    """Guard, both states: the brain's mode is `shadow` (set, or by default) -- the shared chunks are multicast again, and
    the second cloner fetches only what it lacks alone."""
    ctx, recorder = room_server["ctx"], room_server["recorder"]
    wave, cloners = _wave(room_server, mode)
    answers = _first_pass_then_ask(room_server, cloners)

    assert answers[CLONER1] == {"ok": True, "action": "receive", "pass": 2}, answers
    assert answers[CLONER2] == {"ok": True, "action": "receive", "pass": 2}, answers
    for mac in DRAWERS:
        cloners.tell(mac, FIRST_PART, "listening", pass_=2)
    assert wait_for(lambda: len(recorder.commands) == 2, 10), recorder.commands              # the second pass is sent

    assert wait_for(lambda: len(_rows(ctx)) == 1, 10)
    row = _rows(ctx)[0]
    assert row["mode"] == "shadow" and row["verdict"] == "HTTP_TAIL", row
    assert _evidence(row, "executed") is None and _evidence(row, "engine_plan") == "matches", row["evidence"]
    ctx.chunk.stop(wave)


def test_off_the_round_is_the_one_of_today_and_the_brain_writes_nothing(room_server):
    """Guard, both states: `brain_veto_mode=off`."""
    ctx, recorder = room_server["ctx"], room_server["recorder"]
    wave, cloners = _wave(room_server, "off")
    answers = _first_pass_then_ask(room_server, cloners)

    assert answers[CLONER1]["action"] == "receive" and answers[CLONER2]["action"] == "receive", answers
    for mac in DRAWERS:
        cloners.tell(mac, FIRST_PART, "listening", pass_=2)
    assert wait_for(lambda: len(recorder.commands) == 2, 10), recorder.commands
    assert _rows(ctx) == []
    ctx.chunk.stop(wave)
