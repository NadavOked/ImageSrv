"""#5521 (child of #5196, condition 4 of #4280): the RECEIVER reads the early manifest, instead of dying on a 404 until the stream closes.

`do_restore_drawers` fetched `.../images/<id>/manifest` once and `die_local`-ed when it was not there -- and the manifest of a live image
whose index grows in segments is 404 until it closes (condition 7). `restore_manifest_get` (agent/lib/restore/earlyread.sh) reads the
final manifest first, and when there is none, the early one (the layout), and sets `CHUNK_OPEN`: from then on every partition's index is
taken as segments (chunkindex.sh). The room stubs the server's answers (`http_get`) and the disk-side helpers with shell functions, so the
real functions run:

- an early manifest that is not a layout (another image, schema 2, or one field the data decides, anywhere) is not used: the machine goes
  back to its disk, as before; no manifest at all is the same;
- `CHUNK_OPEN` is cleared on every call, so a round with a final manifest never inherits the stream mode of an earlier round;
- `early_streams_gate`, before a GPT is written: every partition the layout streams has an open stream, or the drawers fail by name and
  `apply_gpt` never runs (`run_restore_drawers` itself, with its helpers stubbed); a swap, which nothing streams, is not asked for;
- `early_manifest_close`, after the last partition: the final manifest is what replaces the early one in the file the read-back reads,
  only when it is the layout that was written; another layout, or none, fails every live drawer by name.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

import json
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from sizelimit import MAX_LINES, count_lines

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "live_a1b2c3d4"

PRELUDE = r'''
RUN_DIR="$1"; LOG_FILE="$1/log"; SERVER=http://s; CHUNK_FINAL_WAIT_S=2; CHUNK_OPEN_WAIT_S=2
. agent/lib/restore/earlyread.sh
log() { echo "$*" >> "$RUN_DIR/said"; }
sleep() { :; }
round_closed() { [ -e "$RUN_DIR/closed" ]; }
_chunk_live() { printf '%s ' "$@"; }
_fail_alive() { echo "FAILALIVE $1|$2" >> "$RUN_DIR/trace"; }
fail_written_target() { echo "FAIL $1|$2|$3" >> "$RUN_DIR/trace"; }
http_get() {   # the server: a file per URL, or 22 (curl -f on a 404)
    echo "$1" >> "$RUN_DIR/asked"
    case "$1" in
        */manifest-early) [ -e "$RUN_DIR/early.json" ] && cat "$RUN_DIR/early.json" || return 22 ;;
        */manifest) [ -e "$RUN_DIR/final.json" ] && cat "$RUN_DIR/final.json" || return 22 ;;
        */segments/*) n="${1##*/}"; [ -e "$RUN_DIR/open.$n" ] || return 22 ;;
        *) return 22 ;;
    esac
}
'''


def part(index: int, **over) -> dict:
    return {"index": index, "type_guid": "C12A7328-F81F-11D2-BA4B-00A0C93EC93B", "unique_guid": "AAAA", "attrs": "0000000000000000",
            "role": "esp", "fs": "vfat", "start_sector": 2048 * index, "size_bytes": 104857600, "used_bytes": 7,
            "file": f"p{index}.esp.pcl.zst", "expandable": False, **over}


def early(**over) -> dict:
    swap = part(3, role="swap", fs="swap", file=None, used_bytes=0)
    return {"schema": 1, "image_format": 2, "id": IMAGE, "family": 256, "sector_size": 512, "disk_guid": "047B3400",
            "partitions": [part(1), part(2), swap], **over}


def final(base: dict | None = None, **over) -> dict:
    """What the final manifest is: the layout plus what only the data decides, and `name`, as the server stamps it."""
    out = json.loads(json.dumps(base or early()))
    out["partitions"] = [{**p, "sha256": ("ab" * 32 if p["file"] else None), **({"index_chain": "cd" * 32} if p["file"] else {})}
                         for p in out["partitions"]]
    return {**out, "total_compressed_bytes": 4096, "name": "gold", "readback_mode": "full", **over}


def sh(tmp: Path, body: str, *, pre: str = "") -> tuple[str, str]:
    done = subprocess.run(["sh", "-c", PRELUDE + pre + "\n" + body, "sh", tmp.as_posix()], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert done.returncode == 0, (done.stdout, done.stderr)
    trace = (tmp / "trace").read_text() if (tmp / "trace").exists() else ""
    return done.stdout.strip(), trace


def serve(tmp: Path, *, early_: object = None, final_: object = None, streams: tuple[int, ...] = ()) -> None:
    for name, body in (("early.json", early_), ("final.json", final_)):
        if body is not None:
            (tmp / name).write_text(json.dumps(body))
    for n in streams:
        (tmp / f"open.{n}").write_text("{}")


def test_the_reading_code_stays_below_the_warning_line():
    assert count_lines(ROOT / "agent/lib/restore/earlyread.sh") < MAX_LINES - 20
    assert count_lines(ROOT / "agent/imagesrv-agent") <= MAX_LINES - 20
    assert count_lines(ROOT / "agent/lib/restore/drawers.sh") <= MAX_LINES - 20


# ---- the manifest the receiver starts from -----------------------------------------------------------------------------------


@requires_native("sh", "jq")
def test_the_final_manifest_is_taken_as_it_always_was_and_no_stream_mode_is_inherited(tmp_path):
    serve(tmp_path, early_=early(), final_=final())
    out, _ = sh(tmp_path, 'restore_manifest_get ' + IMAGE + ' "$RUN_DIR/m.json"; echo "rc=$? open=[$CHUNK_OPEN]"', pre="CHUNK_OPEN=1")
    assert out == "rc=0 open=[]", "an earlier round's stream mode must not reach a round with a final manifest"
    assert json.loads((tmp_path / "m.json").read_text()) == final()
    assert "manifest-early" not in (tmp_path / "asked").read_text()


@requires_native("sh", "jq")
def test_without_a_final_manifest_the_early_one_is_read_and_the_index_grows_in_segments(tmp_path):
    serve(tmp_path, early_=early())
    out, _ = sh(tmp_path, 'restore_manifest_get ' + IMAGE + ' "$RUN_DIR/m.json"; echo "rc=$? open=[$CHUNK_OPEN]"')
    assert out == "rc=0 open=[1]", out
    assert json.loads((tmp_path / "m.json").read_text()) == early()
    assert "the early manifest" in (tmp_path / "said").read_text()
    assert not (tmp_path / "m.json.early").exists()


@requires_native("sh", "jq")
def test_neither_manifest_is_the_old_failure_and_no_stream_mode(tmp_path):
    out, _ = sh(tmp_path, 'restore_manifest_get ' + IMAGE + ' "$RUN_DIR/m.json"; echo "rc=$? open=[$CHUNK_OPEN]"', pre="CHUNK_OPEN=1")
    assert out == "rc=1 open=[]", out


def _damaged() -> dict[str, dict]:
    other = early(); other["id"] = "live_ffffffff"
    schema = early(); schema["schema"] = 2
    total = early(total_compressed_bytes=4096)
    none = early(); none["partitions"] = []
    cases = {"another image": other, "schema 2": schema, "total_compressed_bytes": total, "no partitions": none}
    for late in ("sha256", "chunk_b3", "index_chain", "index_xxh64"):
        bad = early(); bad["partitions"][1][late] = None if late == "sha256" else "ab" * 32
        cases[f"{late} in a partition"] = bad
    return cases


@requires_native("sh", "jq")
@pytest.mark.parametrize("case", sorted(_damaged()))
def test_an_early_manifest_that_is_not_a_layout_is_not_used(tmp_path, case):
    serve(tmp_path, early_=_damaged()[case])
    out, _ = sh(tmp_path, 'restore_manifest_get ' + IMAGE + ' "$RUN_DIR/m.json"; echo "rc=$? open=[$CHUNK_OPEN]"')
    assert out == "rc=1 open=[]", (case, out)
    assert "not a layout" in (tmp_path / "said").read_text()
    assert not (tmp_path / "m.json.early").exists()


# ---- before a GPT is written --------------------------------------------------------------------------------------------------


@requires_native("sh", "jq")
def test_every_partition_the_layout_streams_has_an_open_stream_and_a_swap_is_not_asked_for(tmp_path):
    serve(tmp_path, early_=early(), streams=(1, 2))
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = sh(tmp_path, 'early_streams_gate http://s ' + IMAGE + ' "$RUN_DIR/m.json" sda sdb; echo "rc=$?"')
    assert out == "rc=0" and trace == "", (out, trace)
    assert sorted(set(l.rsplit("/", 1)[1] for l in (tmp_path / "asked").read_text().split())) == ["1", "2"], "the swap (3) streams nothing"


@requires_native("sh", "jq")
def test_a_partition_with_no_stream_fails_the_drawers_by_name_before_a_gpt(tmp_path):
    serve(tmp_path, early_=early(), streams=(1,))
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = sh(tmp_path, 'early_streams_gate http://s ' + IMAGE + ' "$RUN_DIR/m.json" sda sdb; echo "rc=$?"')
    assert out == "rc=1", out
    assert trace.startswith("FAILALIVE sda sdb|") and "למחיצה 2" in trace and "טבלת המחיצות לא נכתבה" in trace, trace


@requires_native("sh", "jq")
def test_the_gate_waits_for_the_stream_a_bounded_time_and_a_closed_round_ends_the_wait(tmp_path):
    serve(tmp_path, early_=early(), streams=())
    (tmp_path / "m.json").write_text(json.dumps(early()))
    (tmp_path / "closed").write_text("")
    out, trace = sh(tmp_path, 'early_streams_gate http://s ' + IMAGE + ' "$RUN_DIR/m.json" sda; echo "rc=$?"')
    assert out == "rc=1" and "למחיצה 1" in trace, (out, trace)
    assert len((tmp_path / "asked").read_text().split()) == 1, "a closed round is not asked about again"


# A function, not a module constant: `agent_sources` raises when `imagesrv-agent` does not source `earlyread`, and
# that has to be a failure of the test that needs the wiring -- not an error in collecting the whole file (#5521).
def run_room() -> str:
    return "CHUNK_OPEN=1; _mode=chunk\n" + agent_sources("drawers", "writeback", "earlyread") + _RUN_ROOM_BODY


_RUN_ROOM_BODY = r'''
round_closed_fail() { return 1; }
resume_held() { return 1; }; discard_before_restore() { :; }; stage_at() { :; }; expand_last() { :; }; expand_fallback() { :; }
write_check_round() { :; }; wait_pid() { wait "$1"; }; _any_alive() { return 1; }
apply_gpt() { echo "$1" >> "$RUN_DIR/gpt"; }
mkdir -p "$RUN_DIR/targets/sda"; echo waiting > "$RUN_DIR/targets/sda/state"
run_restore_drawers chunk http://s ''' + IMAGE + r''' "$RUN_DIR/m.json" sda; echo "rc=$?"
'''


@requires_native("sh", "jq")
def test_no_gpt_is_written_for_a_layout_nobody_streams_and_one_is_when_the_stream_is_open(tmp_path):
    """The real `run_restore_drawers`, its helpers stubbed: the gate stands in front of `apply_gpt`."""
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = sh(tmp_path, run_room())
    assert out.endswith("rc=1") and not (tmp_path / "gpt").exists(), (out, trace)
    assert "FAILALIVE sda|" in trace
    serve(tmp_path, early_=early(), streams=(1, 2))
    (tmp_path / "trace").unlink()
    out, trace = sh(tmp_path, run_room())
    assert (tmp_path / "gpt").read_text().strip() == "sda", (out, trace)


@requires_native("sh", "jq")
def test_a_round_with_a_final_manifest_does_not_ask_for_streams(tmp_path):
    (tmp_path / "m.json").write_text(json.dumps(final()))
    out, trace = sh(tmp_path, run_room().replace("CHUNK_OPEN=1;", "CHUNK_OPEN=;"))
    assert (tmp_path / "gpt").read_text().strip() == "sda" and not (tmp_path / "asked").exists(), (out, trace)


# ---- after the last partition -------------------------------------------------------------------------------------------------


def _close(tmp: Path) -> tuple[str, str]:
    return sh(tmp, 'early_manifest_close http://s ' + IMAGE + ' "$RUN_DIR/m.json" sda sdb; echo "rc=$?"')


@requires_native("sh", "jq")
def test_the_final_manifest_replaces_the_early_one_when_it_is_the_layout_that_was_written(tmp_path):
    serve(tmp_path, final_=final())
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = _close(tmp_path)
    assert out == "rc=0" and trace == "", (out, trace)
    got = json.loads((tmp_path / "m.json").read_text())
    assert got == final() and got["total_compressed_bytes"] == 4096, "the read-back reads what the data decided"
    assert not (tmp_path / "m.json.final").exists()


def _other_layout() -> dict[str, dict]:
    start = final(); start["partitions"][0]["start_sector"] += 1
    typed = final(); typed["partitions"][1]["type_guid"] = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
    fs = final(); fs["partitions"][0]["fs"] = "ntfs"
    guid = final(disk_guid="FFFFFFFF")
    more = final(); more["partitions"].append(part(4, sha256="ab" * 32))
    fewer = final(); fewer["partitions"].pop(1)
    return {"start_sector": start, "type_guid": typed, "fs": fs, "disk_guid": guid, "a partition more": more, "a partition less": fewer}


@requires_native("sh", "jq")
@pytest.mark.parametrize("case", sorted(_other_layout()))
def test_a_final_manifest_that_is_another_layout_fails_every_live_drawer_by_name_and_keeps_the_early_one(tmp_path, case):
    serve(tmp_path, final_=_other_layout()[case])
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = _close(tmp_path)
    assert out == "rc=1", (case, out)
    assert [t.split("|")[0] for t in trace.splitlines()] == ["FAIL sda", "FAIL sdb"], trace
    assert all("אינו הפריסה שנכתבה" in t and t.endswith("|stream") for t in trace.splitlines()), trace
    assert json.loads((tmp_path / "m.json").read_text()) == early(), "nothing replaced the layout the disk was written by"


@requires_native("sh", "jq")
def test_a_final_manifest_that_never_comes_fails_every_live_drawer_by_name(tmp_path):
    (tmp_path / "m.json").write_text(json.dumps(early()))
    out, trace = _close(tmp_path)
    assert out == "rc=1" and [t.split("|")[0] for t in trace.splitlines()] == ["FAIL sda", "FAIL sdb"], (out, trace)
    assert "המניפסט הסופי לא הגיע" in trace
    (tmp_path / "trace").unlink()
    (tmp_path / "closed").write_text("")
    out, _ = _close(tmp_path)
    assert out == "rc=1"


@requires_native("sh", "jq")
def test_a_final_manifest_the_layout_of_which_cannot_be_read_is_not_a_pass(tmp_path):
    """Nothing equals nothing: an unreadable final manifest must not be "the same as" an unreadable early one."""
    (tmp_path / "final.json").write_text("not json")
    (tmp_path / "m.json").write_text("not json either")
    out, trace = _close(tmp_path)
    assert out == "rc=1" and trace.count("FAIL ") == 2, (out, trace)


# ---- where the agent calls them -------------------------------------------------------------------------------------------------


def test_the_agent_reads_the_manifest_through_the_early_reader_and_loads_it():
    """Order and presence, not behaviour (the behaviour is above): `do_restore_drawers` asks `restore_manifest_get`, not `http_get`
    on `/manifest`, and takes no total from a manifest that has none; `drawers.sh` gates before the GPT and closes before the read-back;
    the library is one imagesrv-agent loads."""
    agent = (ROOT / "agent/imagesrv-agent").read_text(encoding="utf-8")
    body = agent.split("do_restore_drawers() {", 1)[1].split("\n}\n", 1)[0]
    assert 'restore_manifest_get "$1" "$RUN_DIR/manifest.json" || die_local "manifest fetch failed"' in body
    assert 'images/$1/manifest"' not in body, "the manifest is no longer fetched by hand here"
    assert 'if [ -n "${CHUNK_OPEN:-}" ]; then _total=0;' in body
    assert '. "$LIB_DIR/earlyread.sh"' in agent
    drawers = (ROOT / "agent/lib/restore/drawers.sh").read_text(encoding="utf-8")
    run = drawers.split("run_restore_drawers() {", 1)[1]
    assert run.index("early_streams_gate") < run.index("if ! apply_gpt"), "the gate stands in front of the GPT"
    assert run.index("early_manifest_close") < run.index("readback_drawers"), "the final manifest is in place before the read-back"
