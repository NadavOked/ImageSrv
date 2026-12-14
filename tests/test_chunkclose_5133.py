"""#5133 (part of #5006, part E): a partition whose index grew in segments is closed on POSITIVE EVIDENCE only (condition 6).

`chunk_open_close` (agent/lib/restore/chunkindex.sh) asks for the final manifest until it carries `index_chain`, and closes the
partition only when (1) that chain is the one the receiver computed itself from the segments it read, (2) the manifest's `chunk_b3`
is the BLAKE3 of the list of the rows it took, and (3) the rows it took are the header's `chunks`. Each one missing, alone, fails every
live drawer by name; "no mismatch was found" is never a pass. The room stubs the server and the disk-side helpers with shell
functions, so the real functions run. The last test runs the real `chunk_partition_drawers` (the harness of test_chunkrecv_2533) over
an open partition, to hold the closing of drawers to the function.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

import json
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from sizelimit import MAX_LINES, count_lines
from test_agent import posix
from test_chunkrecv_2533 import B3_HASH, DONE, RECEIVE1, _run

ROOT = Path(__file__).resolve().parents[1]

CHAIN = "c" * 64
LIST = "d" * 64

PRELUDE = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; CHUNK_DIR="$1/chunk"; mkdir -p "$CHUNK_DIR"; _cp_xxh=open; CHUNK_OPEN_CHUNKS=5; CHUNK_FINAL_WAIT_S=2
. agent/lib/restore/chunkindex.sh
log() { echo "$*" >> "$RUN_DIR/said"; }
sleep() { :; }
round_closed() { [ -e "$RUN_DIR/closed" ]; }
_chunk_live() { printf '%s ' "$@"; }
fail_written_target() { echo "FAIL $1|$2|$3" >> "$RUN_DIR/trace"; }
http_get() { [ -e "$RUN_DIR/final.json" ] || return 22; cat "$RUN_DIR/final.json"; }
'''


def _room(tmp: Path, *, manifest: dict | None, line: str | None) -> None:
    (tmp / "chunk").mkdir(exist_ok=True)
    for d in ("sda", "sdb"):                        # what the drawers' ledger says is durable, as chunkledger.sh left it
        (tmp / "targets" / d / "ledger").mkdir(parents=True, exist_ok=True)
        (tmp / "targets" / d / "ledger" / "durable.3").write_text("0-4\n")
    if manifest is not None:
        (tmp / "final.json").write_text(json.dumps({"partitions": [manifest]}))
    if line is not None:
        (tmp / "chunk/recv.out").write_text("listening\nstream\n" + line + "\npass complete\n")


def _close(tmp: Path) -> tuple[str, list[str]]:
    out = subprocess.run(["sh", "-c", PRELUDE + 'chunk_open_close http://s img 3 sda sdb; echo "rc=$?"', "sh", tmp.as_posix()],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, cwd=ROOT)
    trace = (tmp / "trace").read_text().splitlines() if (tmp / "trace").exists() else []
    return out.stdout.strip(), trace


def _line(rows: int = 5, chunks: int = 5, chain: str = CHAIN, b3: str = LIST) -> str:
    return f"open rows={rows} chunks={chunks} segments=2 chain={chain} chunk_b3={b3} file_zbytes=1000"


def _manifest(**over) -> dict:
    return {"index": 3, "index_chain": CHAIN, "chunk_b3": LIST, **over}


def test_the_closing_code_stays_below_the_warning_line():
    assert count_lines(ROOT / "agent/lib/restore/chunkindex.sh") < MAX_LINES - 20
    assert count_lines(ROOT / "agent/lib/restore/chunkrecv.sh") <= MAX_LINES - 20


@requires_native("sh", "jq")
def test_a_partition_with_every_evidence_is_closed_and_no_drawer_is_failed(tmp_path):
    _room(tmp_path, manifest=_manifest(), line=_line())
    out, trace = _close(tmp_path)
    assert out == "rc=0" and trace == [], (out, trace)
    assert (tmp_path / "targets/sda/ledger/durable.3").exists() and (tmp_path / "targets/sdb/ledger/durable.3").exists()
    assert "closed on evidence" in (tmp_path / "said").read_text()


CASES = {
    "no final manifest": (None, _line(), "המניפסט הסופי לא הגיע"),
    "a manifest without index_chain": ({"index": 3, "chunk_b3": LIST}, _line(), "המניפסט הסופי לא הגיע"),
    "another chain": (_manifest(index_chain="e" * 64), _line(), "השרשרת שהמקלט חישב"),
    "no chain computed": (_manifest(), _line(chain="-"), "לא חישב שרשרת"),
    "no open line": (_manifest(), "pass complete", "לא חישב שרשרת"),
    "another list": (_manifest(chunk_b3="e" * 64), _line(), "chunk_b3"),
    "no chunk_b3 in the manifest": ({"index": 3, "index_chain": CHAIN}, _line(), "chunk_b3"),
    "rows that are not the chunks": (_manifest(), _line(rows=4), "מספר השורות"),
    "chunks that are not the header's": (_manifest(), _line(rows=6, chunks=6), "מספר השורות"),
}


@requires_native("sh", "jq")
@pytest.mark.parametrize("case", sorted(CASES))
def test_each_evidence_missing_on_its_own_fails_every_live_drawer_by_name(tmp_path, case):
    manifest, line, why = CASES[case]
    _room(tmp_path, manifest=manifest, line=line)
    out, trace = _close(tmp_path)
    assert out == "rc=1", (out, trace)
    assert [t.split("|")[0] for t in trace] == ["FAIL sda", "FAIL sdb"], trace
    assert all(why in t and t.endswith("|stream") and "מחיצה 3:" in t for t in trace), trace
    assert not (tmp_path / "targets/sda/ledger/durable.3").exists(), "the ledger lines of a stream that failed its chain are voided"
    assert not (tmp_path / "targets/sdb/ledger/durable.3").exists()


@requires_native("sh")
def test_the_total_is_the_headers_when_the_index_grew_and_the_index_files_when_it_did_not(tmp_path):
    (tmp_path / "idx").write_text("IMAGESRV-IDX 2 raw 4194304 0 0 - 20971520 5 1000\n")
    out = subprocess.run(["sh", "-c", PRELUDE + 'chunk_total "$RUN_DIR/none"; _cp_xxh=abc; chunk_total "$RUN_DIR/idx"', "sh",
                          tmp_path.as_posix()], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, cwd=ROOT)
    assert out.stdout.split() == ["5", "5"], out


EXTRA = r'''
eval "_chunkcast_plain() $(declare -f chunkcast | tail -n +2)"
chunkcast() { _chunkcast_plain "$@"; _x=$?; [ "$1" != recv ] || echo "open rows=5 chunks=5 segments=1 chain=$MYCHAIN chunk_b3=$MYB3 file_zbytes=1000"; return $_x; }
chunk_index_get() { _cp_xxh=open; CHUNK_OPEN_CHUNKS=5; CHUNK_IMAGE_ARGS="--open $CHUNK_DIR/p3.seg --raw"; return 0; }
http_get() { case "$1" in */manifest) cat "$RUN_DIR/final.json" ;; *) cat "$RUN_DIR/idx" ;; esac; }
CHUNK_FINAL_WAIT_S=2
'''


def _open_round(tmp_path, *, chain: str, b3: str, manifest: dict | None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "extra.sh").write_text(EXTRA, encoding="utf-8", newline="\n")
    (tmp_path / "final.json").write_text(json.dumps({"partitions": [manifest or _manifest()]}))
    return _run(tmp_path, [RECEIVE1, DONE], env=f"MYCHAIN={chain} MYB3={b3} HARNESS_EXTRA={posix(tmp_path / 'extra.sh')}",
                part={"index": 3, "chunk_b3": B3_HASH})


@requires_native("bash", "jq")
def test_the_real_closing_of_drawers_goes_through_the_evidence(tmp_path):
    got = _open_round(tmp_path / "ok", chain=CHAIN, b3=LIST, manifest=None)
    assert "DONE sda" in got["trace"] and "DONE sdb" in got["trace"] and not any(t.startswith("FAIL") for t in got["trace"]), got
    assert got["trace"][-1] == "rc=0"


@requires_native("bash", "jq")
def test_a_chain_that_does_not_match_fails_both_drawers_and_none_is_done(tmp_path):
    got = _open_round(tmp_path / "bad", chain="e" * 64, b3=LIST, manifest=None)
    assert "DONE sda" not in got["trace"] and "DONE sdb" not in got["trace"], got
    assert sum(1 for t in got["trace"] if t.startswith("FAIL") and "השרשרת שהמקלט חישב" in t) == 2, got["trace"]


@requires_native("sh")
@pytest.mark.parametrize("mode", ["open", "abc"])
def test_an_http_fetch_of_an_index_that_grew_is_refused_by_name_and_a_whole_index_is_not_touched(tmp_path, mode):
    """`chunkcast apply` and chunkfetch.sh's ranges read an index FILE; a partition whose index grew in segments has none, so a
    fetch is refused by name (and completes by receive passes only) instead of dying in an awk over a file that is not there."""
    out = subprocess.run(["sh", "-c", PRELUDE + f'. agent/lib/restore/chunkfetch.sh; _cp_xxh={mode}\n'
                          '_chunk_fetch http://s img f 3 2 "sda sdb" /dev/sda3; echo "rc=$?"', "sh", tmp_path.as_posix()],
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30, cwd=ROOT)
    said = (tmp_path / "said").read_text() if (tmp_path / "said").exists() else ""
    assert "rc=1" in out.stdout, out
    assert ("grew in segments" in said) == (mode == "open"), said
