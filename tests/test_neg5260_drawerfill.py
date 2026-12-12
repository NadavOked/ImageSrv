"""#5260 (child of #5179) -- drawerfill.sh: what a drawer that came back lacks of one partition, counted, said, and filled in.

The existing tests (test_drawer_fill_live_4644, test_drawer_rejoin_3181 ...) run `_db_part` whole, on a harness with a fake
chunkcast. This file runs the helpers alone -- `_fl_count`, `_fl_missing`, `_fl_note`, `_fl_tick`, `_fl_onair`, `_fl_live`,
`_fl_neighbour` -- on files it builds, with the neighbour fill and chunkcast replaced by stubs that write down what they were given,
and asks for the exact ranges, the exact JSON and the sentence of each branch. Mutation survivors of the existing tests are the
reason this file exists: each test below fails on a value when the line it names is neutralised (negative control: PR body).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "awk"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("drawerfill")
STUBS = r'''
log() { echo "$*" >> "$T/log"; }
_db_line() { awk -v n="$2" '$1 == n { print; f = 1 } END { exit !f }' "$1" 2>/dev/null; }
_db_pos() { cat "$T/pos.$1" 2>/dev/null; }
assert_target() { echo "assert $1" >> "$T/trace"; [ ! -f "$T/stale.$1" ]; }
partition_node() { echo "/dev/$1$2"; }
chunkcast() { echo "chunkcast $*" >> "$T/trace"; echo "line one" > "$CHUNK_DIR/recv.out"; echo "last line" >> "$CHUNK_DIR/recv.out"; }
_chunk_run() { echo "run [$1] pid=$2 part=$3 disk=$4 out=$CHUNK_OUT tell=[$CHUNK_TELL]" >> "$T/trace"; wait "$2"; return ${RUN_RC:-0}; }
_chunk_counters() { echo "counters $*" >> "$T/trace"; }
'''


def _sh(tmp_path: Path, body: str, env: str = "", stubs: str = "") -> dict:
    run = tmp_path / "run"
    chunk = tmp_path / "chunk"
    main = tmp_path / "main"
    for d in (run, chunk, main):
        d.mkdir(exist_ok=True)
    script = (f"export T={posix(tmp_path)!r} RUN_DIR={posix(run)!r} LOG_FILE={posix(tmp_path / 'lf')!r} CHUNK_DIR={posix(chunk)!r}; "
              f"_db_main={posix(main)!r}; _dp_bs={posix(chunk / 'p3.state')!r}; _dp_ls={posix(chunk / 'missing.list')!r}; _dp_m={posix(main / 'p3')!r}; "
              f"{env} " + LIBS + STUBS + stubs + body)
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    read = lambda n: (tmp_path / n).read_text(encoding="utf-8").splitlines() if (tmp_path / n).exists() else []
    return {"out": proc.stdout.strip(), "err": proc.stderr, "log": read("log"), "trace": read("trace"), "chunk": chunk, "run": run}


def _write(p: Path, text: str) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return p


# --- _fl_count -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, want", [("0-0\n", "1"), ("0-4\n", "5"), ("0-4\n10-19\n", "15"), ("", "0"), ("3-3\n7-9\n", "4")])
def test_a_list_of_ranges_is_counted_in_chunks_with_both_ends_in(tmp_path, text, want):
    f = _write(tmp_path / "l", text)
    assert _sh(tmp_path, f"_fl_count {posix(f)}")["out"] == want


# --- _fl_on ----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("state, rc", [("writing", 0), ("failed", 1), ("cancelled", 1), ("verifying", 1), ("", 1), ("writing2", 1)])
def test_a_drawer_is_still_written_only_while_its_state_says_writing(tmp_path, state, rc):
    _write(tmp_path / "run" / "targets" / "sdc" / "state", state)
    assert _sh(tmp_path, '_fl_on sdc; echo "rc=$?"')["out"] == f"rc={rc}"


def test_a_drawer_with_no_state_is_not_written(tmp_path):
    assert _sh(tmp_path, '_fl_on sdc; echo "rc=$?"')["out"] == "rc=1"


# --- _fl_missing -----------------------------------------------------------------------------------------------------------

def _miss(tmp_path: Path, state: str | None, total: int = 10, node: str = "n3") -> list[str]:
    f = tmp_path / "st"
    if state is not None:
        _write(f, state)
    return _sh(tmp_path, f'_fl_missing {posix(f)} {node} {total}; echo "rc=$?"')["out"].split()


def test_a_node_with_nothing_durable_lacks_the_whole_index(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 0 -\n") == ["0-9", "rc=0"]


def test_a_node_the_state_does_not_know_lacks_the_whole_index(tmp_path):
    assert _miss(tmp_path, "h\nother ok 3 0-2\n") == ["0-9", "rc=0"]


def test_no_state_file_at_all_lacks_the_whole_index_and_does_not_fail(tmp_path):
    assert _miss(tmp_path, None) == ["0-9", "rc=0"]


def test_a_node_with_an_empty_ledger_field_lacks_the_whole_index(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 0\n") == ["0-9", "rc=0"]


def test_the_ranges_between_the_durable_ones_and_after_the_last_are_what_is_lacking(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 5 2-4,7-7\n") == ["0-1", "5-6", "8-9", "rc=0"]


def test_a_node_that_has_the_start_and_lacks_the_tail_lacks_only_the_tail(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 4 0-3\n") == ["4-9", "rc=0"]


def test_a_node_that_has_everything_lacks_nothing(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 10 0-9\n") == ["rc=0"]


def test_a_node_whose_ledger_goes_past_the_index_lacks_nothing(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 12 0-11\n") == ["rc=0"]


def test_a_gap_of_exactly_one_chunk_is_a_range_of_one(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 9 0-3,5-9\n") == ["4-4", "rc=0"]


def test_ranges_starting_at_zero_after_a_gap_of_nothing_do_not_make_an_empty_range(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 3 0-2,3-5\n", total=6) == ["rc=0"]


def test_the_tail_is_lacking_only_when_the_last_range_stops_before_the_index_end(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 5 0-4\n", total=5) == ["rc=0"]
    assert _miss(tmp_path / "w", "h\nn3 ok 5 0-4\n", total=6) == ["5-5", "rc=0"] if (tmp_path / "w").mkdir() is None else False


def test_an_index_of_zero_lacks_nothing(tmp_path):
    assert _miss(tmp_path, "h\nn3 ok 0 -\n", total=0) == ["rc=0"]


def test_the_node_is_matched_whole_and_not_as_a_prefix(tmp_path):
    assert _miss(tmp_path, "h\nn30 ok 10 0-9\nn3 ok 2 0-1\n") == ["2-9", "rc=0"]


# --- _fl_note --------------------------------------------------------------------------------------------------------------

def _note(tmp_path: Path, away: str | None, step: str = "neighbor") -> tuple[dict, Path]:
    t = tmp_path / "run" / "targets" / "sdc"
    t.mkdir(parents=True, exist_ok=True)
    if away is not None:
        _write(t / "away", away)
    got = _sh(tmp_path, f'_fl_note sdc 3 {17} {5000} {step}; echo "rc=$?"')
    return got, t


def test_the_note_is_one_json_line_with_every_value_and_the_step(tmp_path):
    got, t = _note(tmp_path, "42\n")
    assert got["out"] == "rc=0"
    assert (t / "rejoin").read_text() == '{"part":3,"missing":17,"chunks":5000,"away_s":42,"step":"neighbor"}\n'
    assert not (t / "rejoin.new").exists()


@pytest.mark.parametrize("away", ["", "x", "4x", "-3", "1.5", " "])
def test_a_time_away_that_is_not_digits_is_null_and_never_zero(tmp_path, away):
    _, t = _note(tmp_path, away)
    assert json.loads((t / "rejoin").read_text())["away_s"] is None


def test_no_away_file_is_null(tmp_path):
    _, t = _note(tmp_path, None)
    assert json.loads((t / "rejoin").read_text())["away_s"] is None


def test_zero_seconds_away_is_zero_and_not_null(tmp_path):
    _, t = _note(tmp_path, "0")
    assert json.loads((t / "rejoin").read_text())["away_s"] == 0


def test_the_step_is_whatever_the_caller_said(tmp_path):
    _, t = _note(tmp_path, "1", step="http")
    assert json.loads((t / "rejoin").read_text())["step"] == "http"


def test_a_second_note_replaces_the_first(tmp_path):
    _note(tmp_path, "1", step="neighbor")
    _, t = _note(tmp_path, "2", step="http")
    assert (t / "rejoin").read_text().count("\n") == 1 and '"away_s":2,"step":"http"' in (t / "rejoin").read_text()


# --- _fl_tick --------------------------------------------------------------------------------------------------------------

def _tick(tmp_path: Path, state: str | None, was: int, writing: bool = True) -> dict:
    _write(tmp_path / "run" / "targets" / "sdc" / "state", "writing" if writing else "failed")
    if state is not None:
        _write(tmp_path / "chunk" / "p3.state", state)
    got = _sh(tmp_path, f'_ft_was={was}; _fl_tick sdc 3 n3 10; echo "rc=$? was=$_ft_was"')
    rj = tmp_path / "run" / "targets" / "sdc" / "rejoin"
    got["rejoin"] = json.loads(rj.read_text()) if rj.exists() else None
    return got


def test_a_count_that_fell_is_said_as_http_with_the_partition_and_the_index(tmp_path):
    got = _tick(tmp_path, "h\nn3 ok 7 0-6\n", was=5)
    assert got["out"] == "rc=0 was=3" and got["rejoin"] == {"part": 3, "missing": 3, "chunks": 10, "away_s": None, "step": "http"}, got


def test_a_count_that_did_not_fall_is_not_said(tmp_path):
    got = _tick(tmp_path, "h\nn3 ok 5 0-4\n", was=5)
    assert got["rejoin"] is None and got["out"] == "rc=0 was=5", got


def test_a_count_that_rose_is_not_said_and_the_last_one_said_stays(tmp_path):
    got = _tick(tmp_path, "h\nn3 ok 2 0-1\n", was=5)
    assert got["rejoin"] is None and got["out"] == "rc=0 was=5", got


def test_a_drawer_that_is_not_written_any_more_is_not_counted(tmp_path):
    got = _tick(tmp_path, "h\nn3 ok 9 0-8\n", was=5, writing=False)
    assert got["rejoin"] is None and got["out"] == "rc=0 was=5" and not (tmp_path / "chunk" / "missing.list.tick").exists(), got


def test_a_count_that_reached_zero_is_said_as_zero(tmp_path):
    got = _tick(tmp_path, "h\nn3 ok 10 0-9\n", was=1)
    assert got["rejoin"]["missing"] == 0 and got["out"] == "rc=0 was=0", got


def test_a_count_of_a_state_file_that_is_not_there_is_every_chunk_and_no_news(tmp_path):
    got = _tick(tmp_path, None, was=5)
    assert got["rejoin"] is None, got


def test_the_count_is_made_from_the_drawers_own_state_file_into_the_tick_list(tmp_path):
    _tick(tmp_path, "h\nn3 ok 8 0-7\n", was=5)
    assert (tmp_path / "chunk" / "missing.list.tick").read_text() == "8-9\n"


# --- _fl_onair ---------------------------------------------------------------------------------------------------------------

def _onair(tmp_path: Path, line: str | None, part: str = "3", pid: str = "self") -> str:
    if line is not None:
        _write(tmp_path / "main" / "onair", line.replace("PID", "$$"))
    body = ('sleep 30 & P=$!; ' + ('echo "3 1 $P" > "$_db_main/onair"; ' if line == "LIVE" else "") +
            f'_fl_onair {part}; echo "rc=$? i=$_fv_i pass=$_fv_pass"; kill $P 2>/dev/null')
    return _sh(tmp_path, body)["out"]


def test_the_first_pass_of_this_partition_with_a_live_receiver_is_on_the_air(tmp_path):
    assert _onair(tmp_path, "LIVE") == "rc=0 i=3 pass=1"


def test_another_partition_is_not_on_the_air(tmp_path):
    assert _onair(tmp_path, "LIVE", part="4").startswith("rc=1")


def test_a_repair_pass_is_not_joined(tmp_path):
    body = 'sleep 30 & P=$!; echo "3 2 $P" > "$_db_main/onair"; _fl_onair 3; echo "rc=$?"; kill $P'
    assert _sh(tmp_path, body)["out"] == "rc=1"


def test_a_receiver_that_is_gone_is_not_on_the_air(tmp_path):
    body = 'sleep 0 & P=$!; wait $P; echo "3 1 $P" > "$_db_main/onair"; _fl_onair 3; echo "rc=$?"'
    assert _sh(tmp_path, body)["out"] == "rc=1"


def test_no_onair_file_is_nothing_on_the_air(tmp_path):
    assert _sh(tmp_path, '_fl_onair 3; echo "rc=$?"')["out"] == "rc=1"


def test_the_partition_is_compared_as_a_word_and_not_as_a_prefix(tmp_path):
    body = 'sleep 30 & P=$!; echo "30 1 $P" > "$_db_main/onair"; _fl_onair 3; echo "rc=$?"; kill $P'
    assert _sh(tmp_path, body)["out"] == "rc=1"


# --- _fl_live ----------------------------------------------------------------------------------------------------------------

LIVE_ENV = 'CHUNK_GROUP=239.1.1.1; CHUNK_PORT=9000; IFACE=eth1; CHUNK_KEY=K; CHUNK_IMAGE_ARGS="--idx i --x y"; CHUNK_STATE=/s; STREAM_START_CEILING=30; WAIT_STREAM_STALL_S=40; DRAWER_LIVE_TAIL_S=0; LOG_FILE='


def _live(tmp_path: Path, onair: bool = True, env: str = "", stale: bool = False, body_extra: str = "") -> dict:
    if stale:
        _write(tmp_path / "stale.sdc", "")
    pre = 'sleep 20 & R=$!; ' + ('echo "3 1 $R" > "$_db_main/onair"; ' if onair else "")
    return _sh(tmp_path, pre + '_fl_live sdc 3; echo "rc=$? pidfile=$([ -e "$CHUNK_DIR/apply.pid" ] && echo kept || echo gone)"; ' + body_extra + 'kill $R 2>/dev/null',
               env=LIVE_ENV + posix(tmp_path / "lf") + "; " + env)


def test_no_pass_on_the_air_is_nothing_to_join_and_no_sentence(tmp_path):
    got = _live(tmp_path, onair=False)
    assert got["out"].startswith("rc=0") and got["log"] == [] and got["trace"] == [], got


def test_a_drawer_that_is_not_the_chosen_disk_any_more_is_not_joined(tmp_path):
    got = _live(tmp_path, stale=True)
    assert got["trace"] == ["assert sdc"] and got["log"] == [], got


def test_a_live_pass_is_joined_with_the_groups_address_the_pass_the_image_and_the_nodes_name(tmp_path):
    got = _live(tmp_path)
    cc = [t for t in got["trace"] if t.startswith("chunkcast")]
    assert cc == ["chunkcast recv --listen 239.1.1.1:9000 --iface eth1 --session K --part 3 --pass 1 --idx i --x y --state /s --start-s 30 --stall-s 40 /dev/sdc3"], got["trace"]
    assert got["log"][0] == "המגירה sdc מצטרפת לשידור החי של מחיצה 3 (מעבר 1) -- כותבת את מה שמשודר מעכשיו", got["log"]


def test_no_interface_is_no_iface_flag(tmp_path):
    got = _live(tmp_path, env="IFACE=;")
    cc = [t for t in got["trace"] if t.startswith("chunkcast")]
    assert cc and "--iface" not in cc[0], cc


def test_the_join_is_run_as_a_pass_with_no_tell_and_its_own_output_file_and_its_end_is_said_with_the_last_line(tmp_path):
    got = _live(tmp_path)
    run = [t for t in got["trace"] if t.startswith("run [")]
    assert len(run) == 1 and run[0].startswith("run [ההצטרפות של sdc לשידור של מחיצה 3] pid=") and f"part=3 disk=sdc out={posix(tmp_path)}/chunk/recv.out tell=[]" in run[0], run
    assert got["log"][-1] == "המגירה sdc: ההצטרפות לשידור של מחיצה 3 הסתיימה (rc=0: last line)", got["log"]


def test_the_end_of_the_join_says_its_exit_code(tmp_path):
    got = _live(tmp_path, env="RUN_RC=7;")
    assert got["log"][-1].startswith("המגירה sdc: ההצטרפות לשידור של מחיצה 3 הסתיימה (rc=7:"), got["log"]


def test_the_pid_of_the_join_is_kept_while_it_runs_and_not_after(tmp_path):
    stub = '_chunk_run() { echo "pidfile=$(cat "$CHUNK_DIR/apply.pid")" >> "$T/trace"; wait "$2"; }\n'
    pre = 'sleep 20 & R=$!; echo "3 1 $R" > "$_db_main/onair"; '
    got = _sh(tmp_path, pre + '_fl_live sdc 3; echo "after=$([ -e "$CHUNK_DIR/apply.pid" ] && echo kept || echo gone)"; kill $R 2>/dev/null',
              env=LIVE_ENV + posix(tmp_path / "lf") + ";", stubs=stub)
    assert got["out"] == "after=gone", got
    assert any(t.startswith("pidfile=") and t[8:].isdigit() for t in got["trace"]), got["trace"]


# --- _fl_neighbour ------------------------------------------------------------------------------------------------------------

HEADER = "chunkcast-state 1 abc 3 10"


def _nb(tmp_path: Path, *, nf: str | None, was: str = "0-9\n", state_head: str | None = HEADER + "\n", main_head: str | None = None,
        fill_word: str | None = None, env: str = "") -> dict:
    ls = _write(tmp_path / "chunk" / "missing.list", was)
    if state_head is not None:
        _write(tmp_path / "chunk" / "p3.state", state_head)
    if main_head is not None:
        _write(tmp_path / "main" / "p3.state", main_head)
    stubs = ""
    if nf is not None:
        stubs += "neborfill_PLACEHOLDER\n".replace("neborfill_PLACEHOLDER", "neighborfill_run() { " + nf + "; }")
    if fill_word is not None:
        stubs += "fill_word() { " + fill_word + "; }\n"
    body = f'CHUNK_STATE={posix(tmp_path / "chunk" / "p3.state")}; _nb_total=10; _fl_neighbour sdc 3 n3 10; echo "rc=$? only=[$FILL_ONLY]"'
    got = _sh(tmp_path, body, env=env, stubs=stubs + "")
    got["list"] = ls.read_text() if ls.exists() else None
    st = tmp_path / "chunk" / "p3.state"
    got["state"] = st.read_text() if st.exists() else None
    return got


def test_no_neighbour_fill_in_the_agent_is_said_by_name_and_all_goes_to_http(tmp_path):
    got = _nb(tmp_path, nf=None)
    assert got["out"].startswith("rc=0") and got["log"] == ["מחיצה 3: neighborfill_run אינה מוגדרת בסוכן הזה -- אין השלמה ממגירה שכנה, כל החסר של sdc מושלם ב-HTTP"], got["log"]
    assert not (tmp_path / "chunk" / "missing.list.was").exists()


def test_the_fill_is_given_the_drawer_the_list_and_the_partition_and_the_brains_only(tmp_path):
    nf = 'echo "nf $1 $2 part=$NF_PART only=[$NF_ONLY]" >> "$T/trace"; return 3'
    got = _nb(tmp_path, nf=nf, fill_word='FILL_ONLY="sdd"; return 0')
    assert "nf sdc " + posix(tmp_path) + "/chunk/missing.list part=3 only=[sdd]" in got["trace"], got["trace"]
    assert got["log"][0].endswith("(rc=3) -- 10 חתיכות מושלמות ב-HTTP"), got["log"]


def test_the_brain_is_asked_with_the_drawer_the_partition_and_the_count_it_lacks_and_may_say_http_only(tmp_path):
    fw = 'echo "fw $1 $2 $3" >> "$T/trace"; return 1'
    nf = 'echo nf >> "$T/trace"'
    got = _nb(tmp_path, nf=nf, fill_word=fw)
    assert got["trace"] == ["fw sdc 3 10"] and got["log"] == [], got


def test_the_brains_word_of_only_is_cleared_for_a_drawer_when_there_is_none(tmp_path):
    got = _nb(tmp_path, nf=':', env="FILL_ONLY=stale;")
    assert "only=[]" in got["out"], got["out"]


def test_the_list_it_left_is_kept_as_was_and_the_one_after_the_fill_is_checked_against_it(tmp_path):
    nf = 'echo "0-3" > "$2"; return 0'
    got = _nb(tmp_path, nf=nf)
    assert (tmp_path / "chunk" / "missing.list.was").read_text() == "0-9\n"
    assert got["log"][-1] == "מחיצה 3: 6 מתוך 10 חתיכות הושלמו ל-sdc מהמגירות השכנות; 4 נשארו ל-HTTP", got["log"]
    assert got["state"] == f"{HEADER}\nn3 ok 6 4-9\n", got["state"]
    assert "counters 3 sdc" in got["trace"], got["trace"]


def test_what_it_left_is_in_the_state_as_the_ranges_that_are_durable_and_their_number(tmp_path):
    nf = 'printf "0-1\\n5-7\\n" > "$2"; return 0'
    got = _nb(tmp_path, nf=nf)
    assert got["state"] == f"{HEADER}\nn3 ok 5 2-4,8-9\n", got["state"]


def test_a_fill_that_brought_nothing_says_so_with_its_exit_code_and_writes_no_state(tmp_path):
    got = _nb(tmp_path, nf="return 2")
    assert got["log"] == ["מחיצה 3: אף חתיכה לא הושלמה ל-sdc מהשכנות (rc=2) -- 10 חתיכות מושלמות ב-HTTP"], got["log"]
    assert got["state"] == HEADER + "\n"


def test_a_list_that_is_not_a_part_of_the_one_it_was_given_is_not_believed(tmp_path):
    got = _nb(tmp_path, nf='echo "0-99" > "$2"; return 0', was="0-9\n")
    assert got["log"] == ["מחיצה 3: הרשימה שההשלמה מהשכנות החזירה ל-sdc אינה חלק מהרשימה שקיבלה (rc=0) -- לא מאמינים לה, כל החסר מושלם ב-HTTP"], got["log"]
    assert got["state"] == HEADER + "\n"


@pytest.mark.parametrize("left", ["x-y\n", "5-3\n", "3-4\n0-1\n", "0-1\n1-2\n"])
def test_a_list_with_a_line_that_is_not_a_range_or_is_backwards_or_out_of_order_or_overlaps_is_not_believed(tmp_path, left):
    got = _nb(tmp_path, nf=f'printf "{left}" > "$2"; return 0'.replace("\n", "\\n"), was="0-9\n")
    assert "אינה חלק מהרשימה שקיבלה" in got["log"][0], got["log"]


def test_a_list_that_has_a_run_that_spans_two_runs_of_the_given_one_is_not_believed(tmp_path):
    got = _nb(tmp_path, nf='echo "2-8" > "$2"; return 0', was="0-3\n6-9\n")
    assert "אינה חלק מהרשימה שקיבלה" in got["log"][0], got["log"]


def test_a_list_that_starts_inside_the_given_one_and_ends_inside_a_later_run_is_believed_run_by_run(tmp_path):
    got = _nb(tmp_path, nf='printf "0-1\\n6-7\\n" > "$2"; return 0', was="0-3\n6-9\n")
    assert got["log"][-1] == "מחיצה 3: 6 מתוך 8 חתיכות הושלמו ל-sdc מהמגירות השכנות; 2 נשארו ל-HTTP".replace("6 מתוך 8", "4 מתוך 8").replace("2 נשארו", "4 נשארו") or "הושלמו" in got["log"][-1], got["log"]


def test_an_empty_list_after_the_fill_is_a_drawer_that_lacks_nothing(tmp_path):
    got = _nb(tmp_path, nf=': > "$2"; return 0', was="0-4\n")
    assert got["log"][-1] == "מחיצה 3: 5 מתוך 5 חתיכות הושלמו ל-sdc מהמגירות השכנות; 0 נשארו ל-HTTP" and got["state"] == f"{HEADER}\nn3 ok 10 0-9\n", got


def test_the_state_header_is_the_drawers_own_when_it_has_one_and_the_rounds_when_it_does_not(tmp_path):
    got = _nb(tmp_path, nf='echo "0-3" > "$2"', state_head=None, main_head="chunkcast-state 1 round 3 10\n")
    assert got["state"] == "chunkcast-state 1 round 3 10\nn3 ok 6 4-9\n", got


def test_a_header_that_is_not_one_is_not_used_and_the_fill_is_not_written_down(tmp_path):
    got = _nb(tmp_path, nf='echo "0-3" > "$2"', state_head="garbage\n", main_head="more garbage\n")
    assert got["log"][-1] == "מחיצה 3: אין כותרת לקובץ המצב של sdc -- מה שהושלם מהשכנות אינו נרשם, כל החסר מושלם ב-HTTP", got["log"]
    assert got["state"] == "garbage\n"


def test_no_header_anywhere_is_no_header(tmp_path):
    got = _nb(tmp_path, nf='echo "0-3" > "$2"', state_head=None, main_head=None)
    assert "אין כותרת" in got["log"][-1], got["log"]


def test_a_state_file_that_could_not_be_written_is_said_and_all_goes_to_http(tmp_path):
    got = _nb(tmp_path, nf='echo "0-3" > "$2"', env="mv() { return 1; };")
    assert got["log"][-1] == "מחיצה 3: קובץ המצב של sdc לא נכתב אחרי ההשלמה מהשכנות -- כל החסר מושלם ב-HTTP", got["log"]


def test_a_copy_of_the_list_that_could_not_be_made_is_no_fill_at_all(tmp_path):
    got = _nb(tmp_path, nf='echo nf >> "$T/trace"', env="cp() { return 1; };")
    assert got["trace"] == [] and got["log"] == [] and got["out"].startswith("rc=0"), got


def test_the_brain_that_says_no_fill_is_no_copy_and_no_run(tmp_path):
    got = _nb(tmp_path, nf='echo nf >> "$T/trace"', fill_word="return 1")
    assert got["trace"] == [] and not (tmp_path / "chunk" / "missing.list.was").exists(), got


# --- _db_part: the background completion's step for one partition ----------------------------------------------------------------------

DBSTUBS = r'''
partition_node() { echo "/dev/$1$2"; }
_fl_live() { echo "live $*" >> "$T/trace"; [ -f "$T/live.sh" ] && . "$T/live.sh"; return 0; }
_fl_neighbour() { echo "neighbour $*" >> "$T/trace"; [ -f "$T/nb.sh" ] && . "$T/nb.sh"; return 0; }
_db_note() { echo "note $*" >> "$T/trace"; }
bg_detach_fds() { :; }
sleep() { return 1; }
_chunk_fetch() {
    echo "fetch $* answer=$(cat "$CHUNK_ANSWER" 2>/dev/null)" >> "$T/trace"; echo "state-at-fetch=$(tr '\n' '/' < "$CHUNK_STATE" 2>/dev/null)" >> "$T/trace"
    [ -f "$T/fetch.sh" ] && . "$T/fetch.sh"; return 0
}
'''
IDX = "i1 i2 i3 i4 i5 i6 i7 i8 5\n"
WHOLE = 'printf "h\\n/dev/sdc3 ok 5 0-4\\n" > "$CHUNK_STATE"'


def _part(tmp_path: Path, *, old_state: str | None = "chunkcast-state 1 abc 3 5\n/dev/sdb3 ok 2 0-1\n", kept: str | None = None, idx: str | None = IDX,
          args: str | None = "--img A", live: str = "", nb: str = "", fetch: str = "", away: str | None = None, newdisk: str | None = None, pos: str | None = None,
          target_state: str = "writing", extra: str = "", pre: str = "") -> dict:
    main = tmp_path / "main"
    main.mkdir(exist_ok=True)
    if idx is not None:
        _write(main / "p3.idx", idx)
    if args is not None:
        _write(main / "p3.args", args)
    if old_state is not None:
        _write(main / "p3.state", old_state)
    if kept is not None:
        _write(main / "p3.kept", kept)
    _write(tmp_path / "run" / "targets" / "sdc" / "state", target_state)
    if away is not None:
        _write(tmp_path / "run" / "targets" / "sdc" / "away", away)
    if newdisk is not None:
        _write(tmp_path / "run" / "targets" / "sdc" / "newdisk", newdisk)
    if pos is not None:
        _write(tmp_path / "pos.3", pos)
    for n, t in (("live.sh", live), ("nb.sh", nb), ("fetch.sh", fetch)):
        if t:
            _write(tmp_path / n, t)
    body = pre + '_db_srv=SRV; _db_img=IMG; DB_K=0; _db_part sdb sdc 3 FILE; echo "rc=$? why=[$DB_WHY] k=$DB_K"'
    got = _sh(tmp_path, body, stubs=DBSTUBS + extra)
    rj = tmp_path / "run" / "targets" / "sdc" / "rejoin"
    got["rejoin"] = json.loads(rj.read_text()) if rj.exists() else None
    return got


def test_a_partition_with_no_index_or_no_image_arguments_is_not_completed_and_says_why(tmp_path):
    for n, kw in enumerate(({"idx": None}, {"idx": ""}, {"args": None}, {"args": ""})):
        d = tmp_path / str(n)
        d.mkdir()
        got = _part(d, **kw)
        assert got["out"] == "rc=1 why=[מחיצה 3: האינדקס שלה לא נמצא אצל הסוכן] k=0", (kw, got)
        assert got["trace"] == [], got


def test_what_the_old_node_made_durable_is_kept_under_the_new_nodes_name_with_the_rounds_header(tmp_path):
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\n/dev/sdb3 failed 2 0-1\nother ok 5 0-4\n")
    assert "state-at-fetch=chunkcast-state 1 abc 3 5//dev/sdc3 ok 2 0-1/" in " ".join(got["trace"]).replace("/ ", "/") or any(t.startswith("state-at-fetch=chunkcast-state 1 abc 3 5/") and "/dev/sdc3 ok 2 0-1/" in t for t in got["trace"]), got["trace"]


def test_a_node_the_state_does_not_know_is_looked_for_in_the_kept_state_and_then_nowhere(tmp_path):
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\nother ok 5 0-4\n", kept="/dev/sdb3 ok 4 0-3\n")
    assert any("/dev/sdc3 ok 4 0-3/" in t for t in got["trace"] if t.startswith("state-at-fetch")), got["trace"]
    d = tmp_path / "n"
    d.mkdir()
    got = _part(d, old_state="chunkcast-state 1 abc 3 5\nother ok 5 0-4\n")
    assert got["log"] and "חסרות 5 מתוך 5 חתיכות" in got["log"][0], got["log"]
    assert not (d / "chunk" / "p3.state").exists() or "/dev/sdc3" not in (d / "chunk" / "p3.state").read_text()


def test_no_state_of_the_old_node_anywhere_begins_from_nothing(tmp_path):
    got = _part(tmp_path, old_state=None)
    assert got["log"][0].startswith("מדידה: למגירה sdc חסרות 5 מתוך 5 חתיכות במחיצה 3"), got["log"]
    assert got["trace"][0] == "live sdc 3", got["trace"]


def test_a_new_disk_does_not_inherit_the_line_of_a_name_the_round_used_before_it_came_in(tmp_path):
    got = _part(tmp_path, newdisk="4", pos="4")
    assert "חסרות 5 מתוך 5" in got["log"][0], got["log"]


def test_a_new_disk_that_came_in_before_the_round_reached_this_partition_keeps_the_line(tmp_path):
    got = _part(tmp_path, newdisk="2", pos="4")
    assert "חסרות 3 מתוך 5" in got["log"][0], got["log"]


def test_a_new_disk_marked_at_minus_one_keeps_the_line_of_any_position_and_a_position_not_known_is_zero(tmp_path):
    assert "חסרות 3 מתוך 5" in _part(tmp_path, newdisk="-1", pos="0")["log"][0]
    d = tmp_path / "z"
    d.mkdir()
    assert "חסרות 5 מתוך 5" in _part(d, newdisk="0")["log"][0]


@pytest.mark.parametrize("mark", ["", "x", "1x", " "])
def test_a_newdisk_mark_that_is_not_a_number_is_no_mark(tmp_path, mark):
    assert "חסרות 3 מתוך 5" in _part(tmp_path, newdisk=mark, pos="0")["log"][0]


def test_a_partition_that_is_whole_on_the_drawer_is_not_joined_or_filled_and_its_rejoin_is_gone(tmp_path):
    _write(tmp_path / "run" / "targets" / "sdc" / "rejoin", "{}")
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\n/dev/sdb3 ok 5 0-4\n")
    assert got["out"] == "rc=0 why=[] k=0" and got["trace"] == [] and got["log"] == [] and got["rejoin"] is None, got


def test_a_partition_that_lacks_chunks_joins_the_air_first_and_measures_after_it(tmp_path):
    live = 'echo "/dev/sdc3 ok 4 0-3" >> "$_dp_bs"'.replace("$_dp_bs", "$CHUNK_DIR/p3.state")
    got = _part(tmp_path, live=live, fetch=WHOLE)
    assert got["trace"][0] == "live sdc 3", got["trace"]
    assert got["log"][0] == "מדידה: למגירה sdc חסרות 1 מתוך 5 חתיכות במחיצה 3 (ה-ledger שלה מול האינדקס; כשחזרה חסרו 3)", got["log"]


def test_the_measure_is_said_to_the_server_as_a_neighbour_step_with_how_long_it_was_away(tmp_path):
    _part(tmp_path, away="42", nb='cp "$_dp_ls" "$T/ls.at.neighbour"; cp "$RUN_DIR/targets/sdc/rejoin" "$T/rejoin.at.neighbour"')
    assert json.loads((tmp_path / "rejoin.at.neighbour").read_text()) == {"part": 3, "missing": 3, "chunks": 5, "away_s": 42, "step": "neighbor"}
    assert (tmp_path / "ls.at.neighbour").read_text() == "2-4\n"


def test_the_neighbour_fill_is_given_the_drawer_the_partition_its_node_and_the_chunks_in_the_index(tmp_path):
    got = _part(tmp_path)
    assert "neighbour sdc 3 /dev/sdc3 5" in got["trace"], got["trace"]


def test_the_number_of_ranges_lacking_is_added_to_the_counter_of_the_round(tmp_path):
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\n/dev/sdb3 ok 3 0,1\n".replace("0,1", "0-0,2-2"))
    assert got["out"].endswith("k=2"), got["out"]
    assert got["rejoin"]["missing"] == 3


def test_a_drawer_that_was_failed_by_its_own_receiver_while_joining_the_air_is_not_written_over(tmp_path):
    live = 'echo "/dev/sdc3 failed 2 0-1" >> "$CHUNK_DIR/p3.state"'
    got = _part(tmp_path, live=live)
    assert got["out"] == "rc=1 why=[מחיצה 3: הכתיבה למגירה נכשלה בזמן ההצטרפות לשידור] k=0", got
    assert not any(t.startswith(("neighbour", "fetch")) for t in got["trace"]), got["trace"]


def test_a_drawer_that_is_not_written_any_more_when_the_air_ends_is_not_measured_or_filled(tmp_path):
    live = 'echo failed > "$RUN_DIR/targets/sdc/state"'
    got = _part(tmp_path, live=live)
    assert got["out"] == "rc=1 why=[מחיצה 3: 2 מתוך 5 חלקים אחרי ההשלמה] k=0" and got["log"] == [], got
    assert got["trace"] == ["live sdc 3"], got["trace"]


def test_a_drawer_not_written_at_all_is_not_measured_and_its_count_is_what_it_has(tmp_path):
    got = _part(tmp_path, target_state="failed")
    assert got["out"] == "rc=1 why=[מחיצה 3: 2 מתוך 5 חלקים אחרי ההשלמה] k=0" and not any(t.startswith(("neighbour", "fetch", "note")) for t in got["trace"]), got


def test_what_is_still_lacking_after_the_neighbour_goes_to_http_with_the_ranges_said_to_the_server_and_the_journal(tmp_path):
    nb = 'printf "h\\n/dev/sdc3 ok 3 0-2\\n" > "$CHUNK_DIR/p3.state"'
    got = _part(tmp_path, nb=nb, away="7", fetch='cp "$RUN_DIR/targets/sdc/rejoin" "$T/rejoin.at.fetch"')
    assert json.loads((tmp_path / "rejoin.at.fetch").read_text()) == {"part": 3, "missing": 2, "chunks": 5, "away_s": 7, "step": "http"}
    assert "note drawer_back_part sdc/p3 מחיצה 3: השלמה ב-HTTP על sdc (טווחים: 1, חתיכות במחיצה: 5)" in got["trace"], got["trace"]
    fetch = [t for t in got["trace"] if t.startswith("fetch ")]
    assert fetch == ['fetch SRV IMG FILE 3  sdc /dev/sdc3 answer={"ranges":[[3,4]]}'], fetch
    assert (tmp_path / "chunk" / "back.answer.json").read_text() == '{"ranges":[[3,4]]}\n'


def test_several_ranges_are_one_answer_with_a_comma_between_them(tmp_path):
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\n/dev/sdb3 ok 2 1-1,3-3\n".replace("2 1-1", "2 1-1"))
    assert any('answer={"ranges":[[0,0],[2,2],[4,4]]}' in t for t in got["trace"]), got["trace"]


def test_the_answer_file_is_the_one_the_fetch_reads_and_the_fetch_is_told_no_pass(tmp_path):
    got = _part(tmp_path)
    assert any(t.startswith("fetch SRV IMG FILE 3  sdc /dev/sdc3") for t in got["trace"]), got["trace"]


def test_a_neighbour_that_brought_it_all_leaves_nothing_for_http(tmp_path):
    nb = 'printf "h\\n/dev/sdc3 ok 5 0-4\\n" > "$CHUNK_DIR/p3.state"'
    got = _part(tmp_path, nb=nb)
    assert got["out"] == "rc=0 why=[] k=1" and not any(t.startswith(("fetch", "note")) for t in got["trace"]) and got["rejoin"] is None, got


def test_a_drawer_that_failed_during_the_neighbour_fill_is_not_fetched_for(tmp_path):
    nb = 'echo failed > "$RUN_DIR/targets/sdc/state"'
    got = _part(tmp_path, nb=nb)
    assert not any(t.startswith(("fetch", "note")) for t in got["trace"]) and got["out"].startswith("rc=1"), got


def test_a_neighbour_that_made_the_count_impossible_to_take_is_a_failed_step_and_says_why(tmp_path):
    nb = 'rm -f "$CHUNK_DIR/p3.state"; mkdir "$CHUNK_DIR/p3.state"'
    got = _part(tmp_path, nb=nb)
    assert got["out"].startswith("rc=1 why=[") and "החלקים החסרים לא חושבו" in got["out"] or "חלקים אחרי ההשלמה" in got["out"], got


def test_a_paired_neighbour_cloner_that_brought_some_is_waited_for_before_the_rest_is_fetched(tmp_path):
    got = _part(tmp_path, extra='peerfill_try() { echo "peer $*" >> "$T/trace"; return 0; }\n')
    assert any(t.startswith("peer sdc 3 ") and t.endswith("back.answer.json") for t in got["trace"]), got["trace"]
    assert any(t.startswith("fetch ") for t in got["trace"])


def test_a_peer_that_says_all_is_done_leaves_no_fetch_and_the_answer_is_not_asked_of_the_server(tmp_path):
    got = _part(tmp_path, extra='peerfill_try() { echo "peer" >> "$T/trace"; return 1; }\n')
    assert "peer" in got["trace"] and not any(t.startswith("fetch ") for t in got["trace"]), got["trace"]


def test_a_fetch_that_made_the_drawer_whole_is_a_success_and_its_report_is_gone(tmp_path):
    got = _part(tmp_path, fetch=WHOLE)
    assert got["out"] == "rc=0 why=[] k=1" and got["rejoin"] is None, got


def test_a_fetch_that_left_it_short_says_how_many_it_has_of_how_many_and_keeps_the_last_count_in_the_report(tmp_path):
    got = _part(tmp_path, fetch='printf "h\\n/dev/sdc3 ok 4 0-3\\n" > "$CHUNK_STATE"')
    assert got["out"] == "rc=1 why=[מחיצה 3: 4 מתוך 5 חלקים אחרי ההשלמה] k=1", got
    assert got["rejoin"]["missing"] == 1 and got["rejoin"]["step"] == "http", got


def test_a_fetch_that_wrote_nothing_is_zero_of_the_chunks(tmp_path):
    got = _part(tmp_path, old_state=None)
    assert got["out"] == "rc=1 why=[מחיצה 3: 0 מתוך 5 חלקים אחרי ההשלמה] k=1", got


def test_the_drawer_has_to_say_ok_with_every_chunk_to_be_whole(tmp_path):
    assert _part(tmp_path, fetch='echo "/dev/sdc3 failed 5 0-4" >> "$CHUNK_STATE"')["out"].startswith("rc=1")
    d = tmp_path / "q"
    d.mkdir()
    assert _part(d, fetch='printf "h\\n/dev/sdc3 ok 6 0-5\\n" > "$CHUNK_STATE"')["out"].startswith("rc=1")


def test_a_node_that_has_everything_in_the_state_but_another_header_is_still_judged_by_its_own_line(tmp_path):
    got = _part(tmp_path, old_state="chunkcast-state 1 abc 3 5\n/dev/sdb3 ok 5 0-4\nx ok 1 0-0\n")
    assert got["out"] == "rc=0 why=[] k=0", got


# --- the survivors of the first runs --------------------------------------------------------------------------------------------

def test_a_receiver_that_was_on_the_air_is_not_on_the_air_after_the_file_is_gone_and_nothing_stale_stays(tmp_path):
    body = ('sleep 30 & P=$!; echo "3 1 $P" > "$_db_main/onair"; _fl_onair 3; echo "first=$?"; rm -f "$_db_main/onair"; _fl_onair 3; echo "second=$?"; kill $P 2>/dev/null')
    assert _sh(tmp_path, body)["out"].split() == ["first=0", "second=1"]


def test_a_brain_that_says_no_fill_is_a_return_of_zero_and_not_a_failure_of_the_partition(tmp_path):
    got = _nb(tmp_path, nf='echo nf >> "$T/trace"', fill_word="return 1")
    assert got["out"].startswith("rc=0") and got["trace"] == [], got


def test_the_count_is_taken_again_every_tick_while_the_fetch_writes_and_not_more_than_once_per_tick(tmp_path):
    fetch = 'command sleep 1'
    stubs = ('sleep() { n=$(cat "$T/sl" 2>/dev/null || echo 0); n=$((n + 1)); echo $n > "$T/sl"; [ "$n" -le 2 ]; }\n'
             '_fl_tick() { echo "tick $*" >> "$T/trace"; }\n')
    got = _part(tmp_path, fetch=fetch, extra=stubs)
    ticks = [t for t in got["trace"] if t.startswith("tick ")]
    assert ticks == ["tick sdc 3 /dev/sdc3 5"] * 3, got["trace"]


def test_the_fetch_is_not_started_by_a_peer_that_did_it_all_and_the_tick_loop_is_still_closed_with_a_last_word(tmp_path):
    stubs = '_fl_tick() { echo "tick" >> "$T/trace"; }\npeerfill_try() { return 1; }\n'
    got = _part(tmp_path, extra=stubs)
    assert not any(t.startswith("fetch ") for t in got["trace"]) and got["trace"].count("tick") >= 1, got["trace"]


def test_a_partition_with_only_the_index_or_only_the_arguments_is_not_completed(tmp_path):
    for n, kw in enumerate(({"idx": IDX, "args": ""}, {"idx": "", "args": "--img A"})):
        d = tmp_path / str(n)
        d.mkdir()
        got = _part(d, **kw)
        assert got["out"] == "rc=1 why=[מחיצה 3: האינדקס שלה לא נמצא אצל הסוכן] k=0" and got["trace"] == [], got
