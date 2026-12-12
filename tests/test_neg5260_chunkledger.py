"""#5260 (child of #5179) -- chunkledger.sh: the drawer's ledger of durable chunks, what it reports and what it forgets.

The existing tests (test_chunk_ledger_2533, test_chunk_ledger_adopt_3117, test_have_3497 ...) cover the main flows. This file
runs every function alone on a RUN_DIR it builds, and asks for the exact JSON, the exact files that are left, the return
codes, the room a report has and the sentence of a failed fsync. Mutation survivors of the existing tests are the reason this
file exists: each test below fails on a value when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "jq", "awk"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("chunkledger")
STUBS = 'log() { echo "$*" >> "$T/log"; }\n'


def _sh(tmp_path: Path, body: str, env: str = "", extra: str = "") -> dict:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    script = f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r}; {env} " + LIBS + STUBS + extra + body
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    log = tmp_path / "log"
    return {"out": proc.stdout, "err": proc.stderr, "log": log.read_text(encoding="utf-8").splitlines() if log.exists() else [], "run": run}


def _put(run: Path, rel: str, text: str = "") -> Path:
    f = run / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="\n")
    return f


def _ls(d: Path) -> list[str]:
    return sorted(p.name for p in d.iterdir()) if d.exists() else []


# --- ledger_sync -----------------------------------------------------------------------------------------------------

def test_the_ranges_written_before_the_fsync_are_the_ones_reported_durable_after_it(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/written.3", "0-9\n")
    dev = tmp_path / "dev"
    dev.write_bytes(b"")
    grow = 'dd() { printf "10-19\\n" >> "$RUN_DIR/targets/sda/ledger/written.3"; printf "0-1\\n" > "$RUN_DIR/targets/sda/ledger/written.9"; command dd "$@"; }\n'
    got = _sh(tmp_path, f'ledger_sync sda {posix(dev)!r}; echo "rc=$?"', extra=grow)
    d = run / "targets" / "sda" / "ledger"
    assert got["out"].strip() == "rc=0", got
    assert (d / "durable.3").read_text() == "0-9\n" and not (d / "durable.9").exists(), _ls(d)
    assert (d / "written.3").read_text() == "0-9\n10-19\n"                                   # what was written is still there to be reported next time


def test_a_second_sync_replaces_the_snapshot_and_the_durable_file_with_the_newer_one(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/written.3", "0-9\n")
    _put(run, "targets/sda/ledger/snap/written.7", "old\n")
    _put(run, "targets/sda/ledger/durable.3", "old\n")
    dev = tmp_path / "dev"
    dev.write_bytes(b"")
    got = _sh(tmp_path, f'ledger_sync sda {posix(dev)!r}; echo "rc=$?"')
    d = run / "targets" / "sda" / "ledger"
    assert got["out"].strip() == "rc=0" and (d / "durable.3").read_text() == "0-9\n"
    assert _ls(d / "snap") == [], _ls(d / "snap")


def test_no_written_file_at_all_is_a_sync_that_reports_nothing_and_succeeds(tmp_path):
    dev = tmp_path / "dev"
    dev.write_bytes(b"")
    got = _sh(tmp_path, f'ledger_sync sda {posix(dev)!r}; echo "rc=$?"')
    assert got["out"].strip() == "rc=0" and not list((tmp_path / "run" / "targets" / "sda" / "ledger").glob("durable.*"))


def test_a_ledger_directory_that_cannot_be_made_fails_the_sync_before_anything_is_flushed(tmp_path):
    _put(tmp_path / "run", "targets", "a file where the directory should be")
    got = _sh(tmp_path, 'ledger_sync sda /dev/null; echo "rc=$?"', extra='dd() { echo dd >> "$T/dd"; }\n')
    assert got["out"].strip().endswith("rc=1") and not (tmp_path / "dd").exists(), got


def test_a_snapshot_that_cannot_be_copied_fails_the_sync_before_the_flush(tmp_path):
    _put(tmp_path / "run", "targets/sda/ledger/written.3", "0-9\n")
    got = _sh(tmp_path, 'ledger_sync sda /dev/null; echo "rc=$?"', extra='cp() { return 1; }\ndd() { echo dd >> "$T/dd"; }\n')
    assert got["out"].strip() == "rc=1" and not (tmp_path / "dd").exists(), got


def test_a_failed_flush_says_so_with_the_last_line_of_its_error_and_reports_nothing_durable(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/written.3", "0-9\n")
    fail = 'dd() { echo "first" >&2; echo "no space left" >&2; return 1; }\n'
    got = _sh(tmp_path, 'ledger_sync sda /dev/xx; echo "rc=$?"', extra=fail)
    d = run / "targets" / "sda" / "ledger"
    assert got["out"].strip() == "rc=1" and got["log"] == ["/dev/xx: fsync failed -- nothing more is reported durable on sda: no space left"], got["log"]
    assert not (d / "durable.3").exists()


def test_a_snapshot_that_cannot_be_moved_into_place_fails_the_sync(tmp_path):
    _put(tmp_path / "run", "targets/sda/ledger/written.3", "0-9\n")
    dev = tmp_path / "dev"
    dev.write_bytes(b"")
    got = _sh(tmp_path, f'ledger_sync sda {posix(dev)!r}; echo "rc=$?"', extra='mv() { return 1; }\n')
    assert got["out"].strip() == "rc=1", got


# --- _ledger_forget and ledger_seq -------------------------------------------------------------------------------------

def _channel_files(run: Path) -> None:
    for t in ("sda", "sdb"):
        for ch in ("progress", "other"):
            _put(run, f"targets/{t}/ledger/acked.{ch}.3", "0-1\n")
            _put(run, f"targets/{t}/ledger/piece.{ch}.3", "0-1\n")
    for ch in ("progress", "other"):
        _put(run, f"ledger.{ch}.left", "5\n")
        _put(run, f"ledger.{ch}.more", "")


def test_forgetting_a_channel_removes_its_acks_pieces_and_markers_from_every_target_and_no_other(tmp_path):
    run = tmp_path / "run"
    _channel_files(run)
    _sh(tmp_path, "_ledger_forget progress")
    assert _ls(run / "targets" / "sda" / "ledger") == ["acked.other.3", "piece.other.3"]
    assert _ls(run / "targets" / "sdb" / "ledger") == ["acked.other.3", "piece.other.3"]
    assert [n for n in _ls(run) if n.startswith("ledger.")] == ["ledger.other.left", "ledger.other.more"]


def test_a_known_session_hands_back_the_number_it_had_and_keeps_everything(tmp_path):
    run = tmp_path / "run"
    _channel_files(run)
    _put(run, "ledger.progress.seq", "S1 42\n")
    got = _sh(tmp_path, 'echo "[$(ledger_seq progress S1)]"')
    assert got["out"].strip() == "[42]"
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").exists() and (run / "ledger.progress.left").exists()
    assert (run / "ledger.progress.seq").read_text() == "S1 42\n"


def test_another_session_starts_the_channel_again_from_zero_and_remembers_the_new_one(tmp_path):
    run = tmp_path / "run"
    _channel_files(run)
    _put(run, "ledger.progress.seq", "S1 42\n")
    got = _sh(tmp_path, 'ledger_seq progress S2 > "$T/o"; echo "rc=$?"')
    assert (tmp_path / "o").read_text() == "0\n"
    assert (run / "ledger.progress.seq").read_text() == "S2 0\n"
    assert not (run / "targets" / "sda" / "ledger" / "acked.progress.3").exists() and (run / "targets" / "sda" / "ledger" / "acked.other.3").exists(), got


def test_no_session_at_all_forgets_the_channel_and_writes_no_seq_file(tmp_path):
    run = tmp_path / "run"
    _channel_files(run)
    got = _sh(tmp_path, 'ledger_seq progress "" > "$T/o"')
    assert (tmp_path / "o").read_text() == "0\n" and not (run / "ledger.progress.seq").exists(), got
    assert not (run / "ledger.progress.left").exists()


@pytest.mark.parametrize("line", ["S1 abc\n", "S1 4x\n", "S1 -3\n", "S1\n"])
def test_a_number_that_is_not_one_is_zero(tmp_path, line):
    _put(tmp_path / "run", "ledger.progress.seq", line)
    assert _sh(tmp_path, 'echo "[$(ledger_seq progress S1)]"')["out"].strip() == "[0]"


def test_an_empty_seq_file_is_no_session_and_is_started_again(tmp_path):
    _put(tmp_path / "run", "ledger.progress.seq", "")
    got = _sh(tmp_path, 'ledger_seq progress S1 > "$T/o"')
    assert (tmp_path / "o").read_text() == "0\n" and (tmp_path / "run" / "ledger.progress.seq").read_text() == "S1 0\n", got


# --- ledger_seq_json ---------------------------------------------------------------------------------------------------

def test_the_seq_is_added_only_when_a_session_is_set_and_a_piece_of_this_channel_has_ranges(tmp_path):
    run = tmp_path / "run"
    _put(run, "ledger.progress.seq", "S1 7\n")
    _put(run, "targets/sda/ledger/piece.progress.3", "0-1\n")
    assert _sh(tmp_path, "ledger_seq_json progress", env="LEDGER_SESSION=S1;")["out"] == ',"durable_seq":7'
    assert _sh(tmp_path, "ledger_seq_json progress")["out"] == ""
    assert _sh(tmp_path, "ledger_seq_json other", env="LEDGER_SESSION=S1;")["out"] == ""


def test_an_empty_piece_is_no_ranges_and_the_seq_is_said_once_however_many_pieces_there_are(tmp_path):
    run = tmp_path / "run"
    _put(run, "ledger.progress.seq", "S1 7\n")
    _put(run, "targets/sda/ledger/piece.progress.3", "")
    assert _sh(tmp_path, "ledger_seq_json progress", env="LEDGER_SESSION=S1;")["out"] == ""
    _put(run, "targets/sda/ledger/piece.progress.4", "0-1\n")
    _put(run, "targets/sdb/ledger/piece.progress.3", "0-1\n")
    assert _sh(tmp_path, "ledger_seq_json progress", env="LEDGER_SESSION=S1;")["out"] == ',"durable_seq":7'


# --- ledger_json ------------------------------------------------------------------------------------------------------

def _json(tmp_path: Path, args: str = "sda", env: str = "") -> dict:
    run = tmp_path / "run"
    for ch in ("progress", "other"):
        if not (run / f"ledger.{ch}.seq").exists():
            _put(run, f"ledger.{ch}.seq", "S1 3\n")                    # a known session: its acks are kept (no session forgets them)
    return _sh(tmp_path, f"ledger_json {args}; echo \"rc=$?\"", env="LEDGER_SESSION=S1; " + env)


def test_the_durable_ranges_are_reported_as_json_per_partition_in_the_files_order(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n20-29\n")
    _put(run, "targets/sda/ledger/durable.4", "5-5\n")
    got = _json(tmp_path)
    assert got["out"] == ',"durable":[{"part":3,"ranges":[[0,9],[20,29]]},{"part":4,"ranges":[[5,5]]}]rc=0\n', got["out"]


def test_the_room_left_in_the_report_is_written_after_every_piece_and_the_next_piece_gets_what_is_left(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n20-29\n40-49\n")
    got = _json(tmp_path, env="LEDGER_PIECE_RANGES=10;")
    assert (run / "ledger.progress.left").read_text() == "7\n", got
    _put(run, "targets/sda/ledger/durable.4", "1-1\n2-2\n")
    got = _json(tmp_path, env="LEDGER_PIECE_RANGES=10;")
    assert (run / "ledger.progress.left").read_text() == "2\n", got                    # 7 left, three ranges of part 3 told again, two of part 4


def test_the_default_room_of_a_report_is_thirty_thousand_ranges(tmp_path):
    _put(tmp_path / "run", "targets/sda/ledger/durable.3", "0-9\n")
    _json(tmp_path)
    assert (tmp_path / "run" / "ledger.progress.left").read_text() == "29999\n"
    assert _sh(tmp_path, 'echo "[$LEDGER_PIECE_RANGES]"')["out"].strip() == "[30000]"


def test_a_range_that_does_not_fit_the_room_is_left_for_the_next_report_and_the_more_marker_says_so(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n20-29\n40-49\n")
    got = _json(tmp_path, env="LEDGER_PIECE_RANGES=2;")
    assert got["out"] == ',"durable":[{"part":3,"ranges":[[0,9],[20,29]]}]rc=0\n', got["out"]
    assert (run / "ledger.progress.more").exists() and (run / "ledger.progress.left").read_text() == "0\n"


def test_a_report_that_fits_leaves_no_more_marker(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n20-29\n")
    _json(tmp_path, env="LEDGER_PIECE_RANGES=2;")
    assert not (run / "ledger.progress.more").exists()


def test_a_room_that_is_not_a_number_is_the_default_room(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n")
    _put(run, "ledger.progress.left", "x\n")
    _json(tmp_path)
    assert (run / "ledger.progress.left").read_text() == "29999\n"


def test_what_the_server_already_has_is_cut_out_of_the_ranges_that_are_told_again(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-29\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "5-9\n20-22\n")
    got = _json(tmp_path)
    assert got["out"] == ',"durable":[{"part":3,"ranges":[[0,4],[10,19],[23,29]]}]rc=0\n', got["out"]


def test_a_range_the_server_already_has_whole_is_not_told_and_a_partition_with_nothing_new_is_not_in_the_report(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "5-9\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-20\n")
    _put(run, "targets/sda/ledger/durable.4", "1-2\n")
    got = _json(tmp_path)
    assert got["out"] == ',"durable":[{"part":4,"ranges":[[1,2]]}]rc=0\n', got["out"]
    assert (run / "targets" / "sda" / "ledger" / "piece.progress.4").read_text() == "1-2\n"


def test_an_ack_that_ends_before_a_range_starts_does_not_touch_it(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "10-19\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n")
    assert _json(tmp_path)["out"] == ',"durable":[{"part":3,"ranges":[[10,19]]}]rc=0\n'


def test_an_ack_that_starts_after_a_range_ends_does_not_touch_it(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "10-19\n")
    assert _json(tmp_path)["out"] == ',"durable":[{"part":3,"ranges":[[0,9]]}]rc=0\n'


@pytest.mark.parametrize("bad", ["0-9\nx-y\n", "0-9\n9-3\n", "0-9\n5\n", "0-9\n1-2-3\n", "0-9\n-5\n"])
def test_a_ledger_with_a_line_that_is_not_a_range_reports_nothing_and_forgets_the_pieces(tmp_path, bad):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", bad)
    _put(run, "targets/sda/ledger/piece.progress.9", "old\n")
    got = _json(tmp_path)
    assert got["out"] == "rc=0\n", got["out"]
    assert not (run / "targets" / "sda" / "ledger" / "piece.progress.9").exists() and not list((run / "targets" / "sda" / "ledger").glob("piece.progress.*"))


def test_a_durable_file_whose_partition_is_not_a_number_reports_nothing_and_forgets_the_pieces(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.x", "0-9\n")
    _put(run, "targets/sda/ledger/piece.progress.9", "old\n")
    got = _json(tmp_path)
    assert got["out"] == "rc=0\n" and not (run / "targets" / "sda" / "ledger" / "piece.progress.9").exists(), got


def test_the_third_argument_limits_the_report_to_one_partition(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n")
    _put(run, "targets/sda/ledger/durable.4", "1-1\n")
    assert _json(tmp_path, "sda progress 4")["out"] == ',"durable":[{"part":4,"ranges":[[1,1]]}]rc=0\n'


def test_another_channel_has_its_own_acks_and_its_own_room(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n")
    assert _json(tmp_path, "sda other")["out"] == ',"durable":[{"part":3,"ranges":[[0,9]]}]rc=0\n'
    assert (run / "ledger.other.left").read_text() == "29999\n" and not (run / "ledger.progress.left").exists()


def test_an_empty_durable_file_is_nothing_and_leaves_no_piece(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "")
    got = _json(tmp_path)
    assert got["out"] == "rc=0\n" and not (run / "targets" / "sda" / "ledger" / "piece.progress.3").exists()


def test_the_session_of_the_run_is_checked_before_anything_is_reported(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-9\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n")
    _put(run, "ledger.progress.seq", "S1 7\n")
    got = _json(tmp_path, env="LEDGER_SESSION=S2;")
    assert got["out"] == ',"durable":[{"part":3,"ranges":[[0,9]]}]rc=0\n', got["out"]                      # the other session's acks are forgotten
    assert (run / "ledger.progress.seq").read_text() == "S2 0\n"


# --- have_json ---------------------------------------------------------------------------------------------------------

def _have(tmp_path: Path, env: str = "") -> str:
    return _sh(tmp_path, "have_json sda", env=env)["out"]


def test_the_have_list_names_every_partition_with_all_its_ranges(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-8811\n8815-9000\n")
    _put(run, "targets/sda/ledger/durable.4", "7-7\n")
    assert _have(tmp_path) == ',"have":[{"part":3,"ranges":[[0,8811],[8815,9000]]},{"part":4,"ranges":[[7,7]]}]'


def test_nothing_durable_is_no_have_field(tmp_path):
    assert _have(tmp_path) == ""
    _put(tmp_path / "run", "targets/sda/ledger/durable.3", "")
    assert _have(tmp_path) == ""


def test_a_have_list_with_exactly_the_most_ranges_is_told_and_one_more_is_not(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "0-0\n2-2\n4-4\n")
    assert _have(tmp_path, "HAVE_MAX_RANGES=3;") == ',"have":[{"part":3,"ranges":[[0,0],[2,2],[4,4]]}]'
    assert _have(tmp_path, "HAVE_MAX_RANGES=2;") == ""


def test_the_most_ranges_of_a_have_list_is_128_unless_the_run_says_other(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", "".join(f"{2 * k}-{2 * k}\n" for k in range(128)))
    assert _have(tmp_path).startswith(',"have":[{"part":3,"ranges":[[0,0],[2,2]')
    _put(run, "targets/sda/ledger/durable.3", "".join(f"{2 * k}-{2 * k}\n" for k in range(129)))
    assert _have(tmp_path) == ""


@pytest.mark.parametrize("bad", ["0-9\nx-y\n", "0-9\n9-3\n", "0-9\n5\n", "0-9\n1-2-3\n"])
def test_a_have_list_with_a_line_that_is_not_a_range_is_not_told_and_the_other_partitions_are(tmp_path, bad):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.3", bad)
    _put(run, "targets/sda/ledger/durable.4", "1-2\n")
    assert _have(tmp_path) == ',"have":[{"part":4,"ranges":[[1,2]]}]'


def test_a_have_list_of_a_partition_that_is_not_a_number_is_left_out(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/durable.x", "0-9\n")
    _put(run, "targets/sda/ledger/durable.4", "1-2\n")
    assert _have(tmp_path) == ',"have":[{"part":4,"ranges":[[1,2]]}]'


# --- ledger_ack --------------------------------------------------------------------------------------------------------

REPLY = '{"ok":true,"durable_seq":5}'


def _ack(tmp_path: Path, reply: str | None, *, session: str = "S1", http: str = "0", chan: str = "progress") -> dict:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    arg = '""'
    if reply is not None:
        (tmp_path / "reply.json").write_text(reply)
        arg = posix(tmp_path / "reply.json")
    return _sh(tmp_path, f"ledger_ack {chan} {arg} {session!r} {http}; echo \"rc=$?\"")


def _pieces(run: Path) -> None:
    _put(run, "targets/sda/ledger/piece.progress.3", "10-19\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n")
    _put(run, "ledger.progress.left", "5\n")
    _put(run, "ledger.progress.more", "")


def test_a_reply_with_a_durable_seq_acknowledges_the_pieces_merges_them_into_the_acks_and_ends_ok(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    (run / "ledger.progress.more").unlink()
    got = _ack(tmp_path, REPLY)
    assert got["out"].strip() == "rc=0"
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "0-19\n"
    assert (run / "ledger.progress.seq").read_text() == "S1 5\n"
    assert _ls(run / "targets" / "sda" / "ledger") == ["acked.progress.3"] and not (run / "ledger.progress.left").exists()


def test_a_more_marker_makes_the_ack_say_three(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    got = _ack(tmp_path, REPLY)
    assert got["out"].strip() == "rc=3" and not (run / "ledger.progress.more").exists()


def test_a_durable_full_reply_forgets_everything_of_the_channel_and_says_two(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    got = _ack(tmp_path, '{"ok":true,"durable_seq":5,"durable_full":true}')
    assert got["out"].strip() == "rc=2"
    assert _ls(run / "targets" / "sda" / "ledger") == [] and (run / "ledger.progress.seq").read_text() == "S1 5\n"


def test_the_ranges_that_touch_are_one_range_and_the_ones_that_do_not_are_two(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/piece.progress.3", "10-19\n30-40\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n25-27\n")
    _ack(tmp_path, REPLY)
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "0-19\n25-27\n30-40\n"


def test_a_range_inside_an_ack_does_not_shrink_it(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/piece.progress.3", "2-3\n")
    _put(run, "targets/sda/ledger/acked.progress.3", "0-9\n")
    _ack(tmp_path, REPLY)
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "0-9\n"


def test_a_piece_with_no_acks_yet_makes_the_acks_file(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/piece.progress.3", "10-19\n")
    _ack(tmp_path, REPLY)
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "10-19\n"


def test_an_empty_piece_is_not_acknowledged_into_a_file(tmp_path):
    run = tmp_path / "run"
    _put(run, "targets/sda/ledger/piece.progress.3", "")
    got = _ack(tmp_path, REPLY)
    assert got["out"].strip() == "rc=0" and not list((run / "targets" / "sda" / "ledger").glob("acked.*"))


@pytest.mark.parametrize("reply", ['{"ok":true}', '{"ok":true,"durable_seq":"x"}', '{"ok":true,"durable_seq":"5x"}', "not json", ""])
def test_a_reply_without_a_number_for_a_seq_acknowledges_nothing_and_says_one_but_still_clears_the_pieces(tmp_path, reply):
    run = tmp_path / "run"
    _pieces(run)
    got = _ack(tmp_path, reply)
    assert got["out"].strip() == "rc=1"
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "0-9\n" and not (run / "ledger.progress.seq").exists()
    assert _ls(run / "targets" / "sda" / "ledger") == ["acked.progress.3"] and not (run / "ledger.progress.left").exists()


def test_a_request_that_did_not_end_well_acknowledges_nothing_even_when_a_reply_is_there(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    got = _ack(tmp_path, REPLY, http="1")
    assert got["out"].strip() == "rc=1" and not (run / "ledger.progress.seq").exists()
    assert (run / "targets" / "sda" / "ledger" / "acked.progress.3").read_text() == "0-9\n"


def test_no_reply_file_acknowledges_nothing(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    assert _ack(tmp_path, None)["out"].strip() == "rc=1"
    (tmp_path / "reply.json").write_text("")
    got = _sh(tmp_path, f"ledger_ack progress {posix(tmp_path / 'reply.json')} S1 0; echo \"rc=$?\"")
    assert got["out"].strip() == "rc=1"


def test_a_reply_that_names_no_session_acknowledges_but_does_not_write_a_seq(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    got = _ack(tmp_path, REPLY, session="")
    assert got["out"].strip() == "rc=3" and not (run / "ledger.progress.seq").exists()


def test_another_channels_pieces_and_acks_are_not_touched_by_an_ack(tmp_path):
    run = tmp_path / "run"
    _pieces(run)
    _put(run, "targets/sda/ledger/piece.other.3", "1-1\n")
    _put(run, "ledger.other.left", "4\n")
    _ack(tmp_path, REPLY)
    assert (run / "targets" / "sda" / "ledger" / "piece.other.3").exists() and (run / "ledger.other.left").exists()


# --- the survivors of the first run: the return codes and the log line of the guards ------------------------------------------

def test_a_ledger_directory_that_cannot_be_made_is_no_fsync_failure_in_the_log(tmp_path):
    _put(tmp_path / "run", "targets", "a file where the directory should be")
    got = _sh(tmp_path, 'ledger_sync sda /dev/null; echo "rc=$?"')
    assert got["out"].strip().endswith("rc=1") and got["log"] == [], got


def test_no_session_is_no_seq_even_when_a_piece_with_ranges_is_there(tmp_path):
    run = tmp_path / "run"
    _put(run, "ledger.progress.seq", "S1 7\n")
    _put(run, "targets/sda/ledger/piece.progress.3", "0-1\n")
    assert _sh(tmp_path, 'ledger_seq_json progress; echo "[rc=$?]"')["out"].strip() == "[rc=0]"
    assert _sh(tmp_path, 'LEDGER_SESSION=; ledger_seq_json progress; echo "[rc=$?]"')["out"].strip() == "[rc=0]"


def test_the_seq_is_said_with_a_success_return_code(tmp_path):
    run = tmp_path / "run"
    _put(run, "ledger.progress.seq", "S1 7\n")
    _put(run, "targets/sda/ledger/piece.progress.3", "0-1\n")
    assert _sh(tmp_path, 'ledger_seq_json progress; echo "[rc=$?]"', env="LEDGER_SESSION=S1;")["out"].strip() == ',"durable_seq":7[rc=0]'


def test_a_channel_with_no_piece_at_all_succeeds_and_says_nothing(tmp_path):
    assert _sh(tmp_path, 'ledger_seq_json progress; echo "[rc=$?]"', env="LEDGER_SESSION=S1;")["out"].strip() == "[rc=0]"
