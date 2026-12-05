"""#4666: one receiver rejects a chunk against the index -- the server reads its own file before a disk is blamed.

The rule of #3933/#4154 ("every receiver rejected the same chunk") needs two machines and two disks. A class of one
(one cloner, one disk) can never satisfy it, so a damaged chunk in the library went round the repair passes until the cap
and was written off as the disk's failure: the operator swapped a good disk and the damaged image stayed in the library
(principle 6: damage is caught in the library, not in front of a class).

The engine, the ledger and the library are the real ones; the file is a real image_format 2 file (stored frames, byte for
byte, `chunk_image.py`) read with the Python decoder (`STORED_DC`), so the test needs no zstd.
"""

import logging

import pytest

import chunk_image as CI
from server.library import chunkformat
from test_chunksend_2533 import SID, Lib, rig, wait_for  # noqa: F401  (rig is a fixture)

STREAM = bytes(range(256)) * 4          # 1024 bytes: one chunk of the partition


class RealLib(Lib):
    """A library whose partition 3 is a real file with its real index; `damaged`: the file holds a chunk that is not the
    one the index hashed (what a bad sector or a bad copy leaves behind)."""

    def __init__(self, root, damaged):
        self.root, self.chunks = root, 1
        blob, text = CI.build(STREAM, raw=True, damage=(lambda _k, chunk: chunk[:-1] + bytes([chunk[-1] ^ 1])) if damaged else None)
        (root / "p3.windows.pcl.zst").write_bytes(blob)
        (root / "p3.windows.pcl.zst.idx").write_text(text, encoding="ascii")


@pytest.fixture()
def stored_decoder(monkeypatch):
    real = chunkformat.decode_frame
    monkeypatch.setattr(chunkformat, "decode_frame", lambda frame, cmd=None: real(frame, cmd=CI.STORED_DC))


def _one_cloner_rejects_chunk_0(rig, tmp_path, damaged):
    rig.members = ["a"]
    engine = rig.make(lib=RealLib(tmp_path, damaged))
    rig.tell("a", 1, "listening", {"A1": []})
    assert wait_for(lambda: len(rig.runner.commands) == 1)
    engine.report(SID, "a", {"part": 3, "pass": 1, "state": "ended", "bad_chunks": [0],
                            "targets": [{"serial": "A1", "skipped": 0, "durable": [{"part": 3, "ranges": []}]}]})
    assert wait_for(lambda: engine.status()["state"] in ("failed", "repairing"))
    return engine


def test_a_damaged_source_chunk_is_the_images_failure_with_a_single_receiver(rig, tmp_path, stored_decoder):
    engine = _one_cloner_rejects_chunk_0(rig, tmp_path, damaged=True)
    status = engine.status()
    assert status["state"] == "failed"
    assert "SOURCE_FAILURE p3/chunk0" in status["error"], status["error"]
    assert "xxh64" in status["error"]                         # the file's own mismatch is named, not "every receiver"
    assert status["repair_rounds"] == 0                       # no repair pass was spent on a chunk that cannot be repaired
    assert not rig.named("chunk_disk_failed")                 # and no disk is blamed


def test_an_intact_source_leaves_the_rejection_to_the_repair_pass(rig, tmp_path, stored_decoder):
    engine = _one_cloner_rejects_chunk_0(rig, tmp_path, damaged=False)
    assert engine.status()["state"] == "repairing", engine.status()["error"]
    assert not rig.named("send_failed")


def test_a_check_that_could_not_run_is_said_and_does_not_decide(rig, tmp_path, monkeypatch, caplog):
    def not_run(path, k, **_kw):
        raise chunkformat.Underived("zstd did not finish")

    monkeypatch.setattr(chunkformat, "source_problem", not_run, raising=False)
    with caplog.at_level(logging.WARNING, logger="imagesrv.chunksend"):
        engine = _one_cloner_rejects_chunk_0(rig, tmp_path, damaged=True)
    assert engine.status()["state"] == "repairing"            # neither "the image is bad" nor "the image is good"
    said = [r.getMessage() for r in caplog.records if "was not checked" in r.getMessage()]
    assert said and "chunk 0" in said[0] and "zstd did not finish" in said[0], caplog.text
