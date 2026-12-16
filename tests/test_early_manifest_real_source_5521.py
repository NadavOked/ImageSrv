"""#5521 (item 3 of #5196) -- the late fields of the early manifest cover what a REAL direct source writes after the cut.

`earlymanifest.LATE_TOP` / `LATE_PART` are the fields the final manifest may carry that the early one does not. They were written
from the design, and nobody had run a source against them: the final manifest of a direct send (`CAPTURE_SINK=discard`) carries, from
`rb_capture_json` (`readbacklc.sh`), `readback_xxh64`, `readback_chunks`, `readback_bytes` and `readback_chunk_bytes` -- derived from
the index chunkcut cut, so unknown before the data -- and none of them was in `LATE_PART`. The first real final manifest would have
failed its own layout check, by name, on a source that did nothing wrong.

Here the agent's real function runs (bash, a real `fanout` for the list's XXH64) on a real index file; its output is put in a final
manifest the way `capture_disk` does, and `layout_mismatch` must call it the early layout.

**Negative control:** `server/rounds/earlymanifest.py` at the base: `partition 1: readback_bytes differs from the early manifest`.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from test_direct_readback_from_index_4756 import GOOD, _capture_json, needs_tools
from test_direct_stream_index_5006 import _early
from test_readback_1805 import fanout  # noqa: F401 -- a module fixture (gcc builds fanout)

from server.rounds import earlymanifest as em

READBACK = {"readback_xxh64", "readback_chunks", "readback_bytes", "readback_chunk_bytes"}


def _source_fields(fanout, tmp_path) -> dict:
    index = tmp_path / "idx"
    index.write_text("\n".join(GOOD) + "\n", encoding="ascii")
    out, log = _capture_json(tmp_path, index, fanout)
    assert out.startswith(',"readback_xxh64":"'), (out, log)
    return json.loads("{" + out[1:] + "}")           # the fragment capture_disk splices into a partition's JSON


@needs_tools
def test_what_a_direct_source_writes_after_the_cut_is_late_not_layout(fanout, tmp_path):
    fields = _source_fields(fanout, tmp_path)
    assert set(fields) == READBACK
    early = _early()
    final = {**early, "total_compressed_bytes": 4096}
    final["partitions"] = [{**p, "sha256": "ab" * 32, "index_chain": "cd" * 32, "chunk_b3": "ef" * 32, "index_xxh64": "0123456789abcdef",
                            **fields} for p in early["partitions"]]
    assert em.layout_mismatch(early, final) is None


@needs_tools
def test_a_layout_change_next_to_those_fields_is_still_named(fanout, tmp_path):
    """The fields are late; the layout beside them is not excused: a changed file system is named, not passed with the rest."""
    fields = _source_fields(fanout, tmp_path)
    early = _early()
    final = {**early, "total_compressed_bytes": 4096}
    final["partitions"] = [{**p, **fields} for p in early["partitions"]]
    final["partitions"][0]["fs"] = "ext4" if final["partitions"][0].get("fs") != "ext4" else "ntfs"
    why = em.layout_mismatch(early, final)
    assert why is not None and why.endswith("fs differs from the early manifest"), why


@pytest.mark.parametrize("field", sorted(READBACK))
def test_an_early_manifest_with_one_of_them_is_refused_by_name(field):
    early = _early()
    early["partitions"][0][field] = 1
    why = em.early_refusal(early)
    assert why is not None and field in why and "before the data" in why
