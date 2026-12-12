"""#5259 (child of #5179) -- chunkb3.sh: the BLAKE3 list of one partition, fetched and checked before any chunk is written.

The existing tests (test_chunk_b3_agent_3332) run the real receive loop; this file runs `chunk_b3_fetch` alone, with an
`http_get` that serves a file, and asks each refusal by its own sentence and each success by the value it leaves behind.
Mutation survivors of the existing tests are the reason this file exists: each test below fails on a value when the
line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from test_agent import BASH, posix

pytestmark = pytest.mark.skipif(shutil.which("jq") is None or (shutil.which(BASH) is None and not Path(BASH).exists()),
                                reason="needs jq and bash")

LIBS = agent_sources("chunkb3")
H64 = "ab12" * 16                    # a BLAKE3 list's hash: 64 lower-case hex digits
LIST_BYTES = bytes(range(64))        # two chunks, 32 bytes each


def _fetch(tmp_path: Path, manifest, *, part: int = 3, idx_line: str | None = "0 0 0 0 0 0 0 0 2", body: bytes | None = LIST_BYTES,
           pre_args: str = "--index x", pre_why: str = "") -> dict:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    (tmp_path / "manifest.json").write_text(manifest if isinstance(manifest, str) else json.dumps(manifest), encoding="utf-8")
    if idx_line is not None:
        (chunk / "p.idx").write_text(idx_line + "\n", encoding="utf-8")
    if body is not None:
        (tmp_path / "body.bin").write_bytes(body)
    script = (f"export CHUNK_DIR={posix(chunk)!r} CHUNK_IDX={posix(chunk / 'p.idx')!r} LOG_FILE={posix(tmp_path / 'log')!r}; "
              f"CHUNK_IMAGE_ARGS={pre_args!r}; CHUNK_B3_WHY={pre_why!r}; "
              'log() { echo "LOG $*" >> "$LOG_FILE"; }; '
              f'http_get() {{ echo "GET $1" >> {posix(tmp_path / "trace")!r}; [ -f {posix(tmp_path / "body.bin")!r} ] && cat {posix(tmp_path / "body.bin")!r}; }}; '
              + LIBS
              + f'chunk_b3_fetch http://srv img_1 {part} {posix(tmp_path / "manifest.json")!r}; echo "rc=$?"; '
              'echo "why=$CHUNK_B3_WHY"; echo "args=$CHUNK_IMAGE_ARGS"')
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=30, check=False)
    out = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    trace = tmp_path / "trace"
    out["gets"] = trace.read_text().splitlines() if trace.exists() else []
    out["stderr"] = proc.stderr
    return out


def _part(index: int = 3, h: str | None = H64) -> dict:
    p = {"index": index}
    if h is not None:
        p["chunk_b3"] = h
    return p


def test_a_good_list_sets_the_flags_in_order_clears_an_old_reason_and_is_saved_whole(tmp_path):
    got = _fetch(tmp_path, {"partitions": [_part(2, "0" * 64), _part(3)]}, pre_why="stale reason from the last partition")
    assert got["rc"] == "0" and got["why"] == "", got
    assert got["args"] == f"--index x --b3-file {posix(tmp_path / 'chunk')}/p3.b3 --b3-file-hash {H64}", got
    assert (tmp_path / "chunk" / "p3.b3").read_bytes() == LIST_BYTES
    assert got["gets"] == ["GET http://srv/api/v1/images/img_1/b3/3"], got


def test_a_volume_of_the_lvm_part_of_the_manifest_is_found_by_its_index(tmp_path):
    manifest = {"partitions": [_part(1, "0" * 64)], "lvm": {"volumes": [{"index": 7, "chunk_b3": H64}]}}
    got = _fetch(tmp_path, manifest, part=7)
    assert got["rc"] == "0" and f"--b3-file-hash {H64}" in got["args"], got
    assert got["gets"] == ["GET http://srv/api/v1/images/img_1/b3/7"], got


@pytest.mark.parametrize("h", [H64 + "0", H64[:-1], H64.upper(), "g" + H64[1:]])
def test_a_hash_that_is_not_exactly_64_lower_case_hex_digits_is_refused_before_the_download(tmp_path, h):
    got = _fetch(tmp_path, {"partitions": [_part(3, h)]})
    assert got["rc"] == "1" and "אינה 64 ספרות hex" in got["why"], got
    assert got["gets"] == [] and got["args"] == "--index x", got


def test_a_manifest_that_is_not_json_is_a_manifest_that_was_not_read_not_a_manifest_without_a_list(tmp_path):
    got = _fetch(tmp_path, "{ not json")
    assert got["rc"] == "1" and "המניפסט לא נקרא" in got["why"] and "אין רשימת" not in got["why"], got
    assert got["gets"] == [], got


@pytest.mark.parametrize("idx_line", [None, "", "0 0 0 0 0 0 0 0", "0 0 0 0 0 0 0 0 x2"])
def test_an_index_without_a_count_in_its_ninth_field_is_refused_before_the_download(tmp_path, idx_line):
    got = _fetch(tmp_path, {"partitions": [_part()]}, idx_line=idx_line)
    assert got["rc"] == "1" and "האינדקס של המחיצה לא נקרא" in got["why"], got
    assert got["gets"] == [], got


def test_the_count_is_the_ninth_field_and_not_the_eighth(tmp_path):
    got = _fetch(tmp_path, {"partitions": [_part()]}, idx_line="0 0 0 0 0 0 0 2 0")    # eighth field = 2, ninth = 0
    assert got["rc"] == "1" and "אינה באורך האינדקס (64 בייט, 0 חתיכות)" in got["why"], got


@pytest.mark.parametrize("size", [63, 65, 0, 96])
def test_a_list_of_any_other_length_than_32_bytes_a_chunk_is_refused_by_its_size(tmp_path, size):
    got = _fetch(tmp_path, {"partitions": [_part()]}, body=bytes(size))
    assert got["rc"] == "1" and f"({size} בייט, 2 חתיכות)" in got["why"], got
    assert got["args"] == "--index x", got


def test_a_download_that_failed_leaves_the_flags_as_they_were(tmp_path):
    got = _fetch(tmp_path, {"partitions": [_part()]}, body=None)
    assert got["rc"] == "1" and "לא הורדה מהשרת" in got["why"] and got["args"] == "--index x", got
    assert got["gets"] == ["GET http://srv/api/v1/images/img_1/b3/3"], got
