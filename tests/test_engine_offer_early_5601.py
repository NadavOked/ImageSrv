"""#5601 (child of #5006 and #5521): the engine offers itself on the layout, before the final manifest exists.

In the mode where an index grows in segments the source sends its layout first (`PUT .../manifest-early`, #5519) and the receiver
reads it (#5602, #5521). What stopped the two from meeting was the server: `DirectChunks.wants` -- the one question under
`ChunkEngine.session_fields` (what the receiver's hello gets: `session.engine`, `session.chunk`) and `task_fields` (what the source's
hello gets) -- needed a manifest that was SEALED, which in this mode is the last thing that happens. So a receiver that read the layout
stopped at `chunk_gate` ("the server did not offer the chunk engine"), and the source had no ports and no token to open its streams under.

What is pinned here (default OFF: the mode is off unless the setting `direct_stream_index` is `true`):

- mode on and a layout sent: the receiver's hello offers the engine (`engine`, `group`, `port`, `key`; no `source`: the sender is the build
  machine), and the source's hello carries the block of the wave -- `serve_ports` in the layout's order, `serve_token`, `order` empty;
- anything else is what it always was (principle 1): no layout, the mode off, a round that ended, another image, or a final manifest
  that arrived (then it is the seal that decides, as before -- a layout does not turn a manifest that signed nothing into a wave).

NOT here, and said so in the issue: the wave itself still starts only with the final manifest (`direct.source_ready`), so nothing is ordered
yet and `order` stays empty; the engine's plan on an index that is still growing is the rest of #5601.

**Negative control** (the PR's body has the numbers): with `server/rounds/directchunk.py` back at the base the offer is not made and each
test fails on its own assertion.
"""

from __future__ import annotations

import re

import pytest

pytest.importorskip("fastapi")

from test_direct_server import _build_hello, _live_manifest, _put_manifest, _setup
from test_direct_stream_index_5006 import _early, _on, _send_early
from test_server_room import CLONER1, cloner_hello, room_server  # noqa: F401 -- room_server is a fixture

from server.rounds import directchunk


def _receiver(room_server) -> dict:
    return cloner_hello(room_server["anon"], CLONER1, ["S1", "S2"])["session"]


def _source(room_server) -> dict:
    return _build_hello(room_server["anon"])["task"]["direct"]


def _early_round(room_server):
    """A direct round, the mode on, the layout sent -- and no final manifest."""
    opened = _setup(room_server)
    live = _on(room_server)
    assert _send_early(room_server, opened["task_id"]).status_code == 200
    return opened, live


def test_a_receiver_that_joins_a_round_with_a_layout_is_offered_the_engine(room_server):
    opened, _live = _early_round(room_server)
    session = _receiver(room_server)
    ctx = room_server["ctx"]
    assert session["image_id"] == opened["image_id"] and session["engine"] == "chunk", session
    assert session["chunk"]["port"] == ctx.chunk.port and session["chunk"]["group"]
    assert re.fullmatch(r"[0-9a-f]{16}", session["chunk"]["key"])
    assert "source" not in session["chunk"], "the sender is the build machine: the receiver is not told a server address to accept from"
    assert room_server["ctx"].direct_chunk.early.has(opened["image_id"]) and not _manifest_of(room_server, opened)


def _manifest_of(room_server, opened):
    row = room_server["ctx"].conn.execute("SELECT live_manifest_json FROM room_rounds WHERE image_id = ?", (opened["image_id"],)).fetchone()
    return row["live_manifest_json"]


def test_the_source_is_given_the_ports_and_the_token_but_no_order_before_the_wave(room_server):
    opened, _live = _early_round(room_server)
    ctx = room_server["ctx"]
    direct = _source(room_server)
    assert direct["engine"] == "chunk"
    chunk = direct["chunk"]
    assert chunk["serve_ports"] == {"1": ctx.chunk.port + directchunk.SERVE_OFFSET + 1}, "the first partition of the layout, the first port"
    assert re.fullmatch(r"[0-9a-f]{32}", chunk["serve_token"])
    assert chunk["order"] is None and chunk["done"] is False and chunk["error"] is None
    assert _source(room_server)["chunk"]["serve_token"] == chunk["serve_token"], "the round's token is one, hello after hello"


def test_without_a_layout_nothing_is_offered_and_the_source_is_asked_for_indexes_as_before(room_server):
    opened = _setup(room_server)
    _on(room_server)
    assert "engine" not in _receiver(room_server) and "chunk" not in _receiver(room_server)
    assert _source(room_server)["engine"] == "chunk" and "chunk" not in _source(room_server)
    assert opened["image_id"]


def test_the_mode_off_offers_nothing_even_when_a_layout_is_kept(room_server):
    opened, live = _early_round(room_server)
    live.stream_index = lambda: False
    session = _receiver(room_server)
    assert "engine" not in session and "chunk" not in session, session
    direct = _source(room_server)
    assert direct["engine"] == "chunk" and "chunk" not in direct, direct
    live.stream_index = lambda: True
    assert _receiver(room_server)["engine"] == "chunk", "and it is offered again the moment the mode is on"


def test_a_round_that_ended_is_not_offered_the_engine(room_server):
    opened, live = _early_round(room_server)
    wave = opened["wave_session_id"]
    assert live.wants(wave) is True
    room_server["ctx"].conn.execute("UPDATE room_rounds SET state = 'failed' WHERE image_id = ?", (opened["image_id"],))
    room_server["ctx"].conn.commit()
    assert live.wants(wave) is False and live.early_offer(opened["image_id"]) is False
    assert live.task_fields({"image_id": opened["image_id"]}, {"session_id": wave}) == {"engine": "chunk"}


def test_a_final_manifest_that_signed_nothing_is_not_made_a_wave_by_the_layout(room_server):
    """The offer is for the time before a manifest. Once one is there the seal decides: this one signed no index, and without
    the layout the same manifest is a wave that fails by name (`refusal`) -- the layout must not change that."""
    opened, live = _early_round(room_server)
    assert live.wants(opened["wave_session_id"]) is True
    assert _put_manifest(room_server, opened["task_id"], manifest=_live_manifest()).status_code == 200
    assert live.wants(opened["wave_session_id"]) is False
    assert room_server["ctx"].chunk.session_fields(opened["wave_session_id"]) == {}
    assert live.refusal(opened["wave_session_id"]) is not None, "the old source's wave still fails by name"


def test_only_a_live_image_with_a_layout_in_this_server_is_offered(room_server):
    opened, live = _early_round(room_server)
    assert live.early_offer(opened["image_id"]) is True
    assert live.early_offer("img_7f3a91") is False, "a library image has no layout to offer on"
    assert live.early_offer("live_00000000") is False, "a live image of which no layout was sent"
    live.early.forget(opened["image_id"])
    assert live.early_offer(opened["image_id"]) is False
    assert live.wants(opened["wave_session_id"]) is False
    assert _early()["partitions"], "the layout the tests send streams a partition"
