"""#5196 item 3 (decision 16/12): the multicast key (`session.chunk.key`, interface 3) is **per wave**, not per partition.

The key is not a secret (`ChunkEngine.key_for`): it tells streams apart. The identity of a partition's stream is its own
ANNOUNCE stream id, which comes from `chain_0` of the index (`chunkcast.c`), and hello hands out the key before the engine has
started and before any partition is chosen -- so a per-partition key would have to be sent again, in a message that does not exist.

What is pinned: in a wave of two partitions every `chunkcast send` carries the one key that hello gave
(`session_fields(SID)["chunk"]["key"]`), and a second wave has a different key.

**Negative control:** `server/rounds/chunksend.py` with `"--session", w.key` made a per-partition key -> the second partition's
`--session` is not the key of hello.
"""

from __future__ import annotations

import pytest

from test_chunksend_2533 import ALL, SID, Lib, rig, wait_for   # noqa: F401 -- rig is a fixture


def _two_partitions(rig, tmp_path):
    class Two(Lib):
        def get(self, image_id):
            return {"id": image_id, "partitions": [
                {"index": 3, "file": "p3.windows.pcl.zst", "index_xxh64": "0" * 16, "readback_chunks": 10},
                {"index": 5, "file": "p5.recovery.pcl.zst", "index_xxh64": "0" * 16, "readback_chunks": 1}]}
    two = tmp_path / "two"
    two.mkdir()
    lib = Two(two)
    (two / "p5.recovery.pcl.zst").write_bytes(b"z")
    (two / "p5.recovery.pcl.zst.idx").write_text(
        "IMAGESRV-IDX 2 raw 4194304 0 0 - 4194304 1 1\n0 1 0000000000000000\n", encoding="ascii")
    return rig.make(lib=lib)


def test_every_partition_of_a_wave_is_sent_with_the_key_hello_gave(rig, tmp_path):
    rig.members = ["a"]
    engine = _two_partitions(rig, tmp_path)
    key = engine.session_fields(SID)["chunk"]["key"]                    # what hello says, before anything was sent
    assert rig.tell("a", 1, "listening", {"A1": []})["action"] == "receive"
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    assert rig.ask("a", 1, {"A1": ALL})["action"] in ("done", "receive")
    assert wait_for(lambda: engine.status()["partition"] == 5, 5), engine.status()
    assert rig.tell("a", 1, "listening", {"A1": []}, part=5)["action"] == "receive"
    assert wait_for(lambda: any(c[c.index("--part") + 1] == "5" for c in rig.runner.commands))
    sent = {c[c.index("--part") + 1]: c[c.index("--session") + 1] for c in rig.runner.commands}
    assert set(sent) == {"3", "5"}
    assert set(sent.values()) == {key}, sent                            # one key for both partitions
    assert engine.session_fields(SID)["chunk"]["key"] == key            # and hello still says the same after the wave started


def test_another_wave_has_another_key(rig, tmp_path):
    engine = _two_partitions(rig, tmp_path)
    assert engine.key_for("S-1") != engine.key_for("S-2")
    assert engine.key_for("S-1") == engine.key_for("S-1")
