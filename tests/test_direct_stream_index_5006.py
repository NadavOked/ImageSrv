"""#5006 (the server's half of #4282): a direct send's index grows in segments, and the manifest closes it.

What a build machine may now do, behind a mode that is OFF unless the setting `direct_stream_index` is `true` (design
`docs/design/direct-streaming-index-4280.md`, the 13 conditions of the security review):

- open a partition's stream with its header, then `PUT` its segments, each answered by the server's `ack` and by
  `segments_ready` (conditions 8 and 10); a segment is final: the same bytes again are the same segment, other bytes fail the
  task by name, a hole is refused and not stored;
- receivers pull `segments_ready` and the segments over HTTPS, through the gate of a sealed image's index (`source_gate`) and a
  ceiling per source address, never "open until sealed" (conditions 9, 10 and 12);
- the manifest of the live image closes EVERY partition's index against its `index_chain` (conditions 6 and 8): the chain is
  computed by the server from the segments it kept; no `index_chain` for a stream that opened = refused (no downgrade); one
  that does not match fails the task and leaves nothing in the store. A closed stream becomes the index file and the BLAKE3 list
  of today -- with `index_xxh64`, the hard anchor, derived by the server from the bytes the chain was verified over -- so a
  drawer that comes back, a neighbour and `apply` read it as they always did.

**Negative control** (the PR's body has the numbers): with `server/rounds/directchunk.py`, `direct.py`, `api.py` and
`indexsegments.py` back at the base, the routes are 404 and the manifest of a stream is refused, and each test fails on its own
assertion.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from test_direct_server import CH, HEAD, _b3_of, _live_manifest, _put_manifest, _setup, _token
from test_fanout import xxh64_reference
from test_server_room import room, room_server  # noqa: F401 -- room_server is a fixture

from server.agent import identity
from server.core.tasks import TOKEN_HEADER
from server.rounds import direct, indexchain, directchunk, indexsegments as seg

CHUNKS = 10


def _on(room_server) -> directchunk.DirectChunks:
    live = room_server["ctx"].direct_chunk
    live.stream_index = lambda: True
    return live


def _state(room_server, task_id: str) -> str:
    return room_server["ctx"].conn.execute("SELECT state FROM tasks WHERE id = ?", (task_id,)).fetchone()["state"]


def _header(kind: str = "raw", chunks: int = CHUNKS) -> dict:
    """The header a stream opens with: `file_zbytes` is 0 (#5130). The real value, `_real_zbytes`, is the server's to derive."""
    if kind == "raw":
        return {"kind": "raw", "chunk_bytes": CH, "head_bytes": 0, "head_zbytes": 0, "head_xxh64": "-",
                "data_bytes": chunks * CH, "chunks": chunks, "file_zbytes": 0}
    return {"kind": "partclone", "chunk_bytes": CH, "head_bytes": 200, "head_zbytes": len(HEAD),
            "head_xxh64": xxh64_reference(HEAD), "data_bytes": chunks * CH, "chunks": chunks, "file_zbytes": 0}


def _real_zbytes(header: dict) -> int:
    """What `file_zbytes` really is for the rows of `_lines` (a one-byte frame each): the head and the frames."""
    return header["head_zbytes"] + header["chunks"]


def _lines(header: dict) -> list[str]:
    """A row to a chunk: offset, length, XXH64 and BLAKE3 (one-byte frames, as `test_direct_server._index`)."""
    return [f"{header['head_zbytes'] + k} 1 {k:016x} {bytes((k + i) % 256 for i in range(32)).hex()}\n"
            for k in range(header["chunks"])]


def _segments(header: dict, size: int = 4) -> list[bytes]:
    rows = _lines(header)
    return ["".join(rows[i:i + size]).encode("ascii") for i in range(0, len(rows), size)]


def _put(room_server, task_id: str, path: str, body: bytes, token: str | None = None):
    return room_server["anon"].put(f"/api/v1/direct/{task_id}/{path}", content=body,
                                   headers={TOKEN_HEADER: _token(room_server, task_id) if token is None else token})


def _early(more: dict | None = None) -> dict:
    """#5519: the layout `_live_manifest` carries, without what the data decides -- what a stream needs before it opens."""
    manifest = _live_manifest()
    manifest.pop("total_compressed_bytes")
    manifest["partitions"][0].pop("sha256")
    return {**manifest, **(more or {})}


def _send_early(room_server, task_id: str, manifest: dict | None = None):
    return _put(room_server, task_id, "manifest-early", json.dumps(_early() if manifest is None else manifest).encode())


def _open(room_server, task_id: str, header: dict, part: int = 1):
    _send_early(room_server, task_id)           # #5519: a stream opens after the layout (idempotent: the same body is the same)
    return _put(room_server, task_id, f"segments/{part}", json.dumps(header).encode())


def _stream(room_server, opened, header=None, segments=None, part: int = 1):
    """Open the stream and put every segment: what the build machine does before it sends the manifest."""
    header = header or _header()
    segments = segments if segments is not None else _segments(header)
    assert _open(room_server, opened["task_id"], header, part).status_code == 200
    for seq, data in enumerate(segments):
        put = _put(room_server, opened["task_id"], f"segments/{part}/{seq}", data)
        assert put.status_code == 200, put.text
    return header, segments


def _chain_manifest(opened, header, segments, part: int = 1, **more) -> dict:
    manifest = _live_manifest()
    listed = bytes.fromhex("".join(line.split(" ")[3].strip() for seg_ in segments for line in seg_.decode().splitlines()))
    manifest["partitions"][0].update(
        {"index_chain": indexchain.compute_chain(opened["image_id"], part, header, list(enumerate(segments))),
         "chunk_b3": _b3_of(listed), **more})
    return manifest


def _get(room_server, path: str):
    return room_server["anon"].get(f"/api/v1/images/{path}")


# ---- the mode is off unless it is set ---------------------------------------------------------------------------------


def test_the_mode_is_off_by_default_and_a_stream_is_refused_by_name(room_server):
    opened = _setup(room_server)
    assert room_server["ctx"].direct_chunk.stream_index() is False
    refused = _open(room_server, opened["task_id"], _header())
    assert refused.status_code == 404 and refused.json()["code"] == "no_stream_index", refused.text
    assert room_server["ctx"].direct_chunk.open_indexes.parts_of(opened["image_id"]) == []


def test_the_setting_turns_the_mode_on(room_server):
    from server.db import set_setting
    opened = _setup(room_server)
    live = room_server["ctx"].direct_chunk
    assert live.stream_index() is False
    set_setting(room_server["ctx"].conn, "direct_stream_index", "true")
    assert live.stream_index() is True                  # the flag `server.app` wired: read at each question, not at the start
    assert _open(room_server, opened["task_id"], _header()).status_code == 200
    set_setting(room_server["ctx"].conn, "direct_stream_index", "false")
    assert live.stream_index() is False


# ---- the intake -------------------------------------------------------------------------------------------------------


def test_a_segment_is_acked_with_segments_ready_and_the_receiver_reads_the_same_bytes(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    header, segments = _header(), _segments(_header())
    assert _open(room_server, opened["task_id"], header).json() == {"ok": True, "segments_ready": 0}
    for seq, data in enumerate(segments):
        put = _put(room_server, opened["task_id"], f"segments/1/{seq}", data)
        assert put.json() == {"ok": True, "status": "stored", "segments_ready": seq + 1}, put.text
    state = _get(room_server, f"{opened['image_id']}/segments/1").json()
    assert state["segments_ready"] == len(segments) and state["header"] == header and state["sealed"] is False
    for seq, data in enumerate(segments):
        assert _get(room_server, f"{opened['image_id']}/segments/1/{seq}").content == data
    late = _get(room_server, f"{opened['image_id']}/segments/1/{len(segments)}")
    assert late.status_code == 404 and late.json()["code"] == "not_ready"
    assert live.open_indexes.get(opened["image_id"], 1).ready() == len(segments)


def test_the_same_segment_again_is_the_same_and_other_bytes_fail_the_task(room_server):
    opened = _setup(room_server)
    _on(room_server)
    header, segments = _stream(room_server, opened)
    again = _put(room_server, opened["task_id"], "segments/1/0", segments[0])
    assert again.json()["status"] == "same" and _state(room_server, opened["task_id"]) != "failed"
    other = _put(room_server, opened["task_id"], "segments/1/0", segments[1])
    assert other.status_code == 409 and other.json()["code"] == "conflict", other.text
    assert _state(room_server, opened["task_id"]) == "failed"


def test_a_hole_is_refused_and_not_stored_and_fails_the_task(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    header, segments = _header(), _segments(_header())
    assert _open(room_server, opened["task_id"], header).status_code == 200
    refused = _put(room_server, opened["task_id"], "segments/1/1", segments[1])
    assert refused.status_code == 409 and refused.json()["code"] == "hole", refused.text
    assert live.open_indexes.get(opened["image_id"], 1).ready() == 0
    assert _state(room_server, opened["task_id"]) == "failed"


def test_a_segment_over_the_cap_is_refused_before_it_is_kept(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    assert _open(room_server, opened["task_id"], _header()).status_code == 200
    refused = _put(room_server, opened["task_id"], "segments/1/0", b"x" * (seg.SEGMENT_MAX + 1))
    assert refused.status_code == 413 and refused.json()["code"] == "too_big", refused.text
    assert live.open_indexes.get(opened["image_id"], 1).ready() == 0


def test_a_header_that_is_not_a_header_is_refused_by_name(room_server):
    opened = _setup(room_server)
    _on(room_server)
    bad = {**_header(), "chunks": "ten"}
    refused = _open(room_server, opened["task_id"], bad)
    assert refused.status_code == 400 and refused.json()["code"] == "bad_header", refused.text
    assert _state(room_server, opened["task_id"]) == "failed"


@pytest.mark.parametrize("kind", ["raw", "partclone"])
def test_a_stream_that_opens_with_a_real_file_zbytes_is_refused_by_name_and_opens_nothing(room_server, kind):
    """#5130: the stream opens with `file_zbytes` 0; the value a sender could only guess is refused, not accepted and ignored."""
    opened = _setup(room_server)
    live = _on(room_server)
    header = _header(kind)
    refused = _open(room_server, opened["task_id"], {**header, "file_zbytes": _real_zbytes(header)})
    assert refused.status_code == 400 and refused.json()["code"] == "bad_header", refused.text
    assert "file_zbytes" in refused.json()["error"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert live.open_indexes.parts_of(opened["image_id"]) == [], "nothing is opened for a header that was refused"


def test_the_stream_header_is_final(room_server):
    opened = _setup(room_server)
    _on(room_server)
    assert _open(room_server, opened["task_id"], _header()).status_code == 200
    again = _open(room_server, opened["task_id"], _header(chunks=CHUNKS - 1))
    assert again.status_code == 409 and again.json()["code"] == "header_changed", again.text
    assert _state(room_server, opened["task_id"]) == "failed"


def test_a_partition_number_outside_the_range_never_opens_a_stream(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    refused = _open(room_server, opened["task_id"], _header(), part=directchunk.MAX_PART + 1)
    assert refused.status_code == 400 and refused.json()["code"] == "bad_part", refused.text
    assert live.open_indexes.parts_of(opened["image_id"]) == []


def test_the_eleventh_partition_stream_is_refused_by_name(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    for part in range(1, directchunk.MAX_SERVED_PARTITIONS + 1):
        assert _open(room_server, opened["task_id"], _header(), part=part).status_code == 200
    refused = _open(room_server, opened["task_id"], _header(), part=directchunk.MAX_SERVED_PARTITIONS + 1)
    assert refused.status_code == 409 and "at most" in refused.json()["error"], refused.text
    assert len(live.open_indexes.parts_of(opened["image_id"])) == directchunk.MAX_SERVED_PARTITIONS


def test_a_partition_that_streams_takes_no_whole_index_beside_it(room_server):
    opened = _setup(room_server)
    _on(room_server)
    _stream(room_server, opened)
    whole = _put(room_server, opened["task_id"], "index/1", b"IMAGESRV-IDX ...\n")
    assert whole.status_code == 400 and "grows in segments" in whole.json()["detail"], whole.text
    assert _state(room_server, opened["task_id"]) == "failed"


# ---- the receivers' side: the gate, `segments_ready` over HTTPS, a ceiling per source ----------------------------------


def test_the_segments_go_through_the_gate_of_a_sealed_images_index(room_server, tmp_path):
    opened = _setup(room_server)
    _on(room_server)
    _stream(room_server, opened)
    ctx = room_server["ctx"]
    assert _get(room_server, f"{opened['image_id']}/segments/1/0").status_code == 200
    ctx.leases = identity.LeaseFile(tmp_path / "no-such-leases")        # the gate cannot say who is asking: refused
    for path in ("segments/1", "segments/1/0"):
        refused = _get(room_server, f"{opened['image_id']}/{path}")
        assert refused.status_code == 403 and refused.json()["code"] == "identity_unverifiable", (path, refused.text)
        assert b"segments_ready" not in refused.content


def test_a_source_address_has_a_ceiling_on_what_it_pulls(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    _stream(room_server, opened)
    live.segment_rate = directchunk.RateCap(3, 60.0)
    answers = [_get(room_server, f"{opened['image_id']}/segments/1/0").status_code for _ in range(5)]
    assert answers == [200, 200, 200, 429, 429]


def test_only_a_live_image_with_the_mode_on_has_segments(room_server):
    opened = _setup(room_server)
    assert _get(room_server, f"img_7f3a91/segments/1").status_code == 404
    off = _get(room_server, f"{opened['image_id']}/segments/1")          # the mode is off here
    assert off.status_code == 404 and off.json()["code"] == "no_segments"


# ---- the manifest closes the stream -----------------------------------------------------------------------------------


def test_the_manifest_closes_every_partition_and_leaves_the_index_of_today(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    header, segments = _stream(room_server, opened)
    manifest = _chain_manifest(opened, header, segments)
    done = _put_manifest(room_server, opened["task_id"], manifest)
    assert done.status_code == 200, done.text
    image_id = opened["image_id"]
    index = live.store.index(image_id, 1)
    assert header["file_zbytes"] == 0, "the stream opened with 0 ..."
    assert index is not None and index.chunks == CHUNKS and index.file_zbytes == _real_zbytes(header) == CHUNKS, \
        "... and the index file of the store says what the rows add up to, as the server derived it (#5130)"
    assert live.store.b3_bytes(image_id, 1) == bytes.fromhex(
        "".join(line.split(" ")[3].strip() for s in segments for line in s.decode().splitlines()))
    sealed = direct.live_manifest(room_server["ctx"].conn, image_id)
    part = sealed["partitions"][0]
    assert sealed[directchunk.MARK] is True and part["index_chain"] == manifest["partitions"][0]["index_chain"]
    assert part["index_xxh64"] == directchunk.xxh64_hex(live.store.index_bytes(image_id, 1))
    # a drawer that comes back reads the sealed file by the hard anchor, as it always did
    got = live.index_response(image_id, 1)
    assert got.status_code == 200 and xxh64_reference(got.body) == part["index_xxh64"]
    assert _state(room_server, opened["task_id"]) != "failed"


def test_a_partclone_head_is_checked_against_the_stream_header_and_survives_the_seal(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    header = _header("partclone")
    _stream(room_server, opened, header)
    bad = _put(room_server, opened["task_id"], "head/1", b"\x28\xb5\x2f\xfd" + b"x" * (len(HEAD) - 4))
    assert bad.status_code in (400, 409) and _state(room_server, opened["task_id"]) == "failed", bad.text
    opened2 = _setup_again(room_server)
    header, segments = _stream(room_server, opened2, header)
    assert _put(room_server, opened2["task_id"], "head/1", HEAD).status_code == 200
    manifest = _chain_manifest(opened2, header, segments)
    done = _put_manifest(room_server, opened2["task_id"], manifest)
    assert done.status_code == 200, done.text
    assert live.store.head(opened2["image_id"], 1) == HEAD
    assert live.store.index(opened2["image_id"], 1).file_zbytes == _real_zbytes(header) == len(HEAD) + CHUNKS, \
        "a partclone head counts in the derived value (#5130)"


def _setup_again(room_server):
    """A second round after the first one failed: the slot is free (`test_a_failed_round_frees_the_slot_for_a_new_round`)."""
    from test_direct_server import _open_direct
    from test_server_room import CLONER1
    r = _open_direct(room_server["admin"], [{"mac": CLONER1, "ports": [1, 2]}])
    assert r.status_code == 200, r.text
    return r.json()


def test_no_downgrade_a_stream_that_opened_cannot_be_sealed_by_the_hard_anchor(room_server):
    opened = _setup(room_server)
    _on(room_server)
    header, segments = _stream(room_server, opened)
    manifest = _chain_manifest(opened, header, segments)
    del manifest["partitions"][0]["index_chain"]
    manifest["partitions"][0]["index_xxh64"] = "00" * 8
    refused = _put_manifest(room_server, opened["task_id"], manifest)
    assert refused.status_code == 400 and "index_chain" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert direct.live_manifest(room_server["ctx"].conn, opened["image_id"]) is None


def test_a_chain_that_is_not_the_segments_fails_the_task_and_keeps_nothing(room_server):
    opened = _setup(room_server)
    live = _on(room_server)
    header, segments = _stream(room_server, opened)
    manifest = _chain_manifest(opened, header, segments, index_chain="ab" * 32)
    refused = _put_manifest(room_server, opened["task_id"], manifest)
    assert refused.status_code == 400 and "index_chain" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert not live.store.uploaded(opened["image_id"]) and live.store.index(opened["image_id"], 1) is None
    assert live.open_indexes.parts_of(opened["image_id"]) == [], "a failed stream's segments are not kept"


def test_the_chain_is_committed_to_the_zero_and_not_to_the_value_the_server_derives(room_server):
    """#5130, condition 3: `chain_0` is committed to the header the stream opened with. A chain computed over the real value
    (what the index file says after the seal) is not that chain, so a receiver that took the value from the sealed file would
    fail by name instead of agreeing by accident."""
    opened = _setup(room_server)
    live = _on(room_server)
    header, segments = _stream(room_server, opened)
    assert indexchain.chain_0(opened["image_id"], 1, header) != indexchain.chain_0(
        opened["image_id"], 1, {**header, "file_zbytes": _real_zbytes(header)})
    manifest = _chain_manifest(opened, {**header, "file_zbytes": _real_zbytes(header)}, segments)
    refused = _put_manifest(room_server, opened["task_id"], manifest)
    assert refused.status_code == 400 and "index_chain" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"
    assert live.store.index(opened["image_id"], 1) is None and live.open_indexes.parts_of(opened["image_id"]) == []


def test_a_manifest_with_an_index_chain_is_refused_when_the_mode_is_off(room_server):
    opened = _setup(room_server)
    header, segments = _header(), _segments(_header())
    refused = _put_manifest(room_server, opened["task_id"], _chain_manifest(opened, header, segments))
    assert refused.status_code == 400 and "mode is off" in refused.json()["detail"], refused.text
    assert _state(room_server, opened["task_id"]) == "failed"


def test_a_list_of_blake3_that_is_not_the_one_the_manifest_names_is_refused(room_server):
    opened = _setup(room_server)
    _on(room_server)
    header, segments = _stream(room_server, opened)
    manifest = _chain_manifest(opened, header, segments, chunk_b3="cd" * 32)
    refused = _put_manifest(room_server, opened["task_id"], manifest)
    assert refused.status_code == 400 and "chunk_b3" in refused.json()["detail"], refused.text
    assert direct.live_manifest(room_server["ctx"].conn, opened["image_id"]) is None


def test_the_whole_index_road_is_untouched_with_the_mode_on(room_server):
    from test_direct_server import _index, _manifest, _upload
    opened = _setup(room_server)
    live = _on(room_server)
    index = _index()
    assert _upload(room_server, opened["task_id"], "index", 1, index).status_code == 200
    done = _put_manifest(room_server, opened["task_id"], _manifest(index))
    assert done.status_code == 200, done.text
    assert live.open_indexes.parts_of(opened["image_id"]) == []


# ---- the unit rules the routes stand on -------------------------------------------------------------------------------


def test_rebuild_refuses_a_chunk_with_no_blake3():
    header = _header(chunks=2)
    rows = _lines(header)
    rows[1] = rows[1].rsplit(" ", 1)[0] + "\n"                       # the XXH64 alone: #3332
    why = seg.rebuild(header, "".join(rows).encode())
    assert isinstance(why, str) and "BLAKE3" in why or "fields" in why


def test_rebuild_refuses_a_count_that_is_not_the_headers_and_an_index_that_is_not_consistent():
    header = _header(chunks=3)
    short = seg.rebuild(header, "".join(_lines(header)[:2]).encode())
    assert isinstance(short, str) and "2 chunks" in short
    skewed = _lines(header)
    skewed[1] = skewed[1].replace(f"{header['head_zbytes'] + 1} ", "7 ", 1)
    why = seg.rebuild(header, "".join(skewed).encode())
    assert isinstance(why, str) and "consistent" in why


def test_rebuild_gives_the_index_file_and_the_list_the_engine_reads():
    header = _header(chunks=3)
    made = seg.rebuild(header, "".join(_lines(header)).encode())
    assert not isinstance(made, str)
    text, listed = made
    from server.library import chunkformat
    assert chunkformat.parse_index(text.decode()).chunks == 3 and len(listed) == 96


def test_rebuild_derives_file_zbytes_from_the_rows_not_from_the_header():
    """#5130: frames of different lengths, so that the sum is not the count; the header says 0 and the file says the sum."""
    for kind in ("raw", "partclone"):
        header = _header(kind, chunks=4)
        sizes, at, rows = (3, 17, 1, 1000), header["head_zbytes"], []
        for k, size in enumerate(sizes):
            rows.append(f"{at} {size} {k:016x} {bytes((k + i) % 256 for i in range(32)).hex()}\n")
            at += size
        before = dict(header)
        made = seg.rebuild(header, "".join(rows).encode())
        assert not isinstance(made, str), made
        from server.library import chunkformat
        index = chunkformat.parse_index(made[0].decode())
        assert index.file_zbytes == header["head_zbytes"] + sum(sizes) == at
        assert header == before and header["file_zbytes"] == 0, "the header the chain is committed to is not touched"


@pytest.mark.parametrize("bad", [{"file_zbytes": 1}, {"file_zbytes": 5368709120}, {"file_zbytes": 10, "kind": "raw"}])
def test_header_from_json_refuses_a_file_zbytes_that_is_not_zero(bad):
    header, why = seg.header_from_json({**_header(), **bad})
    assert header is None and why and "file_zbytes" in why and "not 0" in why, why


@pytest.mark.parametrize("value", [None, "0", 0.0, False, -1])
def test_header_from_json_still_needs_a_file_zbytes_that_is_the_integer_zero(value):
    body = {**_header(), "file_zbytes": value}
    if value is None:
        del body["file_zbytes"]
    header, why = seg.header_from_json(body)
    assert header is None and why and "file_zbytes" in why, why


def test_rebuild_refuses_a_header_that_does_not_carry_zero_and_a_length_that_is_not_a_plain_number():
    """The second door: a header that reached `rebuild` with a value (not through `header_from_json`) is refused by name, and a
    length is a plain decimal number of a sane size before it is added to anything."""
    header = _header(chunks=2)
    rows = "".join(_lines(header)).encode()
    why = seg.rebuild({**header, "file_zbytes": _real_zbytes(header)}, rows)
    assert isinstance(why, str) and "file_zbytes 0" in why, why
    for length in ("+1", "-1", "1_0", "0x1", "9" * 19, "9" * 5000):
        row = _lines(header)
        row[1] = row[1].replace(" 1 ", f" {length} ", 1)
        why = seg.rebuild(header, "".join(row).encode())
        assert isinstance(why, str) and "plain decimal" in why, (length[:8], why)


@pytest.mark.parametrize("bad", [None, [], {**_header(), "x": 1}, {**_header(), "chunks": True}, {**_header(), "kind": "ntfs"},
                                 {**_header(), "chunk_bytes": 1}, {**_header(), "head_xxh64": "00"},
                                 {**_header("partclone"), "head_xxh64": "-"}])
def test_header_from_json_refuses(bad):
    header, why = seg.header_from_json(bad)
    assert header is None and why


def test_header_from_json_takes_both_kinds():
    for kind in ("raw", "partclone"):
        header, why = seg.header_from_json(_header(kind))
        assert why is None and header == _header(kind)
