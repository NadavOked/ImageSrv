"""#5103: the agent reports what it APPLIED, so K-WAIT, K-FILL and B3669c have an old value to be matched against (`matched`).

Before this, the brain recorded the three rules in shadow with `matched` empty: the old code's value (the agent's constants) never reached the server, and the only
thing to compare to was the brain's own table (agreement by construction). Now:

- K-WAIT: the hello carries `applied_wait` -- per ceiling `[own, applied, "b"|"o"]` (`timing.sh`); `waitceil.note_applied` matches the last `SET` row of the machine.
- K-FILL: a target of the progress report carries `fill_applied` (`fillword.sh` -> `drawer_back_json`); `fill.Brain` matches the `FILL_LIMITS` row of (wave, drawer, part).
- B3669c: the hello of a machine that sends directly carries `applied_direct` (`directsend.sh`); `ingest.silence_applied` matches the `DIRECT_SILENCE` row of the task.

The rule for all three: **the old value is the one the agent reported** (`own`), never the brain's table; **no report = NULL**, not a match; a mismatch is proven by
one reported value, a match only by all of them.

**Negative control:** `ship.py --revert` of every production file the change touched. The server tests then see `matched` stay `None` (the path through the
`note_applied`/`silence_applied`/`observe` calls, with a DB) and the agent tests see no `applied_wait`/`fill_applied`/`applied_direct` in what the real scripts print.
The pure functions (`old_match`, `silence_matches`) fail on the base with an `AttributeError`, which is not a control by itself: the DB paths are.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from server import db
from server.brain import fill, ingest, memory, oldmatch, veto, waitceil
from test_agent import BASH, fake_machine, posix, sh  # noqa: F401
import test_agent_timing_2056_2059 as timing_test
from test_agent_timing_2056_2059 import UNSET, _path, answer, run_answers

MAC = "aa:bb:cc:00:51:03"
MIB = 1024 * 1024
TODAY = {field: c.value for field, c in waitceil.CEILINGS.items()}
pytestmark_agent = requires_native("jq", ("bash", BASH), posix=True, why="the real scripts run under bash with jq")


def _full(**over) -> dict:
    """A complete `applied_wait`: every ceiling at its own value of today, from the agent's own constant (src o)."""
    rep = {f: [v, v, "o"] for f, v in TODAY.items()}
    rep.update(over)
    return rep


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    waitceil.forget()
    getattr(ingest, "_silence_rows", {}).clear()   # getattr: the negative control (the code before #5103) has no such table, and must fail on the value, not ERROR in this fixture
    yield
    veto.forget()
    waitceil.forget()
    getattr(ingest, "_silence_rows", {}).clear()   # getattr: the negative control (the code before #5103) has no such table, and must fail on the value, not ERROR in this fixture


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


def _rows(conn, rule):
    return memory.decisions(conn, rule=rule, limit=64)


# --- K-WAIT: the pure comparison ----------------------------------------------------------------------------------------


def test_every_ceiling_reported_and_equal_to_the_agents_own_is_a_match():
    assert waitceil.old_match(TODAY, _full()) is True


def test_one_ceiling_whose_own_constant_differs_is_a_mismatch_even_when_the_rest_were_not_reported():
    assert waitceil.old_match(TODAY, {"helper_s": [45, 45, "o"]}) is False       # the agent held 45, the brain says 30
    assert waitceil.old_match(TODAY, _full(readback_s=[3600, 7200, "b"])) is False


def test_a_ceiling_that_was_not_reported_is_not_measured_not_a_match():
    partial = _full()
    del partial["nvme_s"]
    assert waitceil.old_match(TODAY, partial) is None
    assert waitceil.old_match(TODAY, {"helper_s": [30, 30, "o"]}) is None, "one equal value does not prove the other fifteen"


@pytest.mark.parametrize("bad", [[30, 30], [30, 30, "x"], ["30", 30, "o"], [True, 30, "o"], [0, 30, "o"], [30, 0, "o"], None, "30", 30,
                                 [30.5, 30, "o"], [30, 30, "o", 1]])
def test_a_value_that_is_not_a_proper_triple_is_unreported(bad):
    got = waitceil.old_match(TODAY, _full(helper_s=bad))
    assert got is None, "it must not count as a match (and not as a mismatch): it was not reported"


@pytest.mark.parametrize("report", [None, {}, "x", [], 7])
def test_no_report_is_not_measured(report):
    assert waitceil.old_match(TODAY, report) is None


def test_what_the_agent_applied_and_who_said_it_do_not_decide_the_match():
    """The brain's word reached the agent (`applied` differs from `own`, src b): the OLD value is still `own`."""
    assert waitceil.old_match(TODAY, _full(helper_s=[30, 12, "b"])) is True


# --- K-WAIT: through the rows ---------------------------------------------------------------------------------------------


def test_the_report_after_the_decision_writes_matched_and_what_the_agent_said(conn):
    assert waitceil.decide(conn, MAC, "cloner") == TODAY
    [row] = _rows(conn, "K-WAIT")
    assert row["matched"] is None
    assert waitceil.note_applied(conn, MAC, _full(helper_s=[30, 12, "b"])) is True
    [row] = _rows(conn, "K-WAIT")
    assert row["matched"] == 1
    assert any(isinstance(e, str) and e.startswith("agent_reported") and "helper_s=30/12/b" in e for e in row["evidence"]), row["evidence"]


def test_an_own_constant_that_differs_writes_zero(conn):
    waitceil.decide(conn, MAC, "cloner")
    assert waitceil.note_applied(conn, MAC, _full(discard_s=[300, 300, "o"])) is False
    assert _rows(conn, "K-WAIT")[0]["matched"] == 0


def test_a_partial_report_leaves_null_and_the_complete_one_later_fills_it(conn):
    waitceil.decide(conn, MAC, "cloner")
    first = _full()
    del first["line_ask_s"]
    assert waitceil.note_applied(conn, MAC, first) is None
    assert _rows(conn, "K-WAIT")[0]["matched"] is None
    assert waitceil.note_applied(conn, MAC, _full()) is True
    assert _rows(conn, "K-WAIT")[0]["matched"] == 1


def test_a_row_that_has_matched_is_not_overwritten_by_a_later_report(conn):
    waitceil.decide(conn, MAC, "cloner")
    waitceil.note_applied(conn, MAC, _full())
    assert waitceil.note_applied(conn, MAC, _full(helper_s=[99, 99, "o"])) is None
    assert _rows(conn, "K-WAIT")[0]["matched"] == 1


def test_no_decision_row_for_the_machine_means_nothing_is_written(conn):
    assert waitceil.note_applied(conn, MAC, _full()) is None            # never decided
    waitceil.decide(conn, MAC, "cloner")
    assert waitceil.note_applied(conn, "aa:bb:cc:00:51:99", _full()) is None   # another machine
    assert _rows(conn, "K-WAIT")[0]["matched"] is None


def test_a_brain_that_is_off_records_no_row_so_there_is_nothing_to_match(conn):
    from server.db import set_setting
    set_setting(conn, "brain_veto_mode", "off")
    veto.forget()
    waitceil.decide(conn, MAC, "cloner")
    assert waitceil.note_applied(conn, MAC, _full()) is None
    assert _rows(conn, "K-WAIT") == []


def test_a_rule_that_fell_leaves_no_row_for_the_report_to_match(conn, monkeypatch):
    waitceil.decide(conn, MAC, "cloner")                                  # a SET row first
    monkeypatch.setattr(waitceil, "judge", lambda role: (_ for _ in ()).throw(RuntimeError("fell")))
    waitceil._last.clear()
    waitceil.decide(conn, MAC, "cloner")
    assert waitceil.note_applied(conn, MAC, _full()) is None
    assert [r["matched"] for r in _rows(conn, "K-WAIT")] == [None, None]


# --- K-FILL ---------------------------------------------------------------------------------------------------------------


def _limits(budget=100 * MIB):
    plan = fill.Plan("FEW", fill.NEIGHBOR, ("sdb",), budget, budget, "r")
    return fill.limits(plan)


def _fa(bad=(3, 3, "o"), word=(6, 6, "o"), ceiling=(100, 100, "o"), part=3) -> dict:
    return {"part": part, "bad_max": list(bad), "word_s": list(word), "ceiling_mibps": list(ceiling)}


def test_fill_limits_equal_to_the_agents_own_constants_match():
    assert fill.old_match(_limits(), _fa()) is True


@pytest.mark.parametrize("field,value", [("bad_max", (5, 5, "o")), ("word_s", (10, 10, "o")), ("ceiling_mibps", (50, 50, "o"))])
def test_one_constant_that_differs_is_a_mismatch(field, value):
    assert fill.old_match(_limits(), {**_fa(), field: list(value)}) is False


def test_a_k5_budget_the_brain_cut_is_not_the_agents_fixed_hundred():
    assert fill.old_match(_limits(budget=50 * MIB), _fa()) is False, "the brain says 50MiB/s, the old code kept 100"


def test_a_missing_field_is_not_measured_and_the_brains_own_table_is_never_read():
    partial = _fa()
    del partial["word_s"]
    assert fill.old_match(_limits(), partial) is None
    assert fill.old_match(_limits(), None) is None and fill.old_match(_limits(), {"part": 3}) is None
    assert fill.old_match(None, _fa()) is None


def _observe(brain, conn, report_targets, session="W-5103"):
    round_row = {"id": "R-5103"}
    body = {"session_id": session, "mac": MAC, "state": "writing", "targets": report_targets}
    return brain.observe(conn, round_row, MAC, body, mode="shadow", round_drawers=3)


def _targets(**extra):
    return [{"dev": "sda", "serial": "A1", "state": "writing", "rejoin": {"part": 3, "missing": 30, "chunks": 18254, "away_s": 2}, **extra},
            {"dev": "sdb", "serial": "A2", "state": "done"}]


def test_the_report_after_the_limits_row_writes_matched_through_observe(conn):
    brain = fill.Brain()
    _observe(brain, conn, _targets())
    [row] = _rows(conn, "K-FILL")
    assert row["matched"] is None, "the agent has not said what it applied yet"
    _observe(brain, conn, _targets(fill_applied=_fa()))
    [row] = _rows(conn, "K-FILL")
    assert row["matched"] == 1
    assert any(isinstance(e, str) and "bad_max=3/3/o" in e for e in row["evidence"]), row["evidence"]


def test_an_applied_report_that_arrives_in_the_same_report_still_matches(conn):
    brain = fill.Brain()
    _observe(brain, conn, _targets(fill_applied=_fa(bad=(2, 2, "o"))))
    assert _rows(conn, "K-FILL")[0]["matched"] == 0


def test_a_report_for_another_partition_does_not_touch_the_row(conn):
    brain = fill.Brain()
    _observe(brain, conn, _targets())
    _observe(brain, conn, _targets(fill_applied=_fa(part=4)))
    assert _rows(conn, "K-FILL")[0]["matched"] is None


def test_no_applied_report_leaves_the_fill_row_null(conn):
    brain = fill.Brain()
    for _ in range(3):
        _observe(brain, conn, _targets())
    assert [r["matched"] for r in _rows(conn, "K-FILL")] == [None]


# --- B3669c ---------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("report,want", [
    ({"miss_limit": 30, "poll_s": 2}, True),
    ({"miss_limit": 60, "poll_s": 2}, False),
    ({"miss_limit": 30, "poll_s": 5}, False),
    ({"miss_limit": 60}, False),                    # one reported value that differs is enough
    ({"miss_limit": 30}, None),                     # one equal value does not prove the other
    ({"miss_limit": "30", "poll_s": 2}, None),
    ({"miss_limit": 0, "poll_s": 2}, None),
    ({"miss_limit": True, "poll_s": 2}, None),
    ({}, None), (None, None), ("x", None),
])
def test_the_silence_limits_are_compared_with_what_the_agent_reported(report, want):
    assert ingest.silence_matches(report) is want


def test_the_applied_direct_report_writes_matched_to_the_row_of_its_task(conn):
    ingest.silence_shadow(conn, "R-1", "T-1")
    assert _rows(conn, "B3669c")[0]["matched"] is None
    assert ingest.silence_applied(conn, "T-1", {"miss_limit": 30, "poll_s": 2}) is True
    [row] = _rows(conn, "B3669c")
    assert row["matched"] == 1 and any(isinstance(e, str) and "miss_limit=30" in e for e in row["evidence"]), row


def test_a_different_value_writes_zero_and_another_task_or_no_report_writes_nothing(conn):
    ingest.silence_shadow(conn, "R-1", "T-1")
    assert ingest.silence_applied(conn, "T-2", {"miss_limit": 30, "poll_s": 2}) is None
    assert ingest.silence_applied(conn, "T-1", None) is None
    assert ingest.silence_applied(conn, None, {"miss_limit": 30, "poll_s": 2}) is None
    assert _rows(conn, "B3669c")[0]["matched"] is None
    assert ingest.silence_applied(conn, "T-1", {"miss_limit": 15, "poll_s": 2}) is False
    assert _rows(conn, "B3669c")[0]["matched"] == 0


# --- the registry ---------------------------------------------------------------------------------------------------------


def test_the_three_rules_are_defined_at_their_site_and_blocked_no_more():
    for rule, action in (("K-WAIT", "WAIT_CEILINGS"), ("K-FILL", "FILL_LIMITS"), ("B3669c", "DIRECT_SILENCE")):
        assert action in oldmatch.AT_SITE[rule]
        assert rule not in oldmatch.BLOCKED and rule not in oldmatch.QUESTIONS
    from server.brain import evalpolicy
    assert all(evalpolicy.independent(r) for r in ("K-WAIT", "K-FILL", "B3669c")), "no journal pair: the match comes from the agent's report"


# --- the hello and the progress report, through the API --------------------------------------------------------------------

pytest.importorskip("fastapi")
from test_nic_live_3277 import _hello  # noqa: E402
from test_server_room import CLONER1, room_server  # noqa: E402,F401 -- fixture
from test_prodline_3181 import _nine, _open, _progress, _t, _wave  # noqa: E402


def test_a_hello_with_applied_wait_matches_the_row_it_just_recorded(room_server):
    conn = room_server["ctx"].conn
    _hello(room_server["anon"], ["S1"], applied_wait=_full(helper_s=[30, 12, "b"]))
    assert [r["matched"] for r in _rows(conn, "K-WAIT")] == [1]


def test_a_hello_with_a_different_own_constant_writes_zero_and_one_without_the_field_writes_nothing(room_server):
    conn = room_server["ctx"].conn
    _hello(room_server["anon"], ["S1"])
    assert [r["matched"] for r in _rows(conn, "K-WAIT")] == [None]
    _hello(room_server["anon"], ["S1"], applied_wait=_full(readback_s=[100, 100, "o"]))
    assert [r["matched"] for r in _rows(conn, "K-WAIT")] == [0]


def test_a_hello_with_a_broken_applied_wait_is_still_answered_and_nothing_is_written(room_server):
    for junk in ("x", 7, [1], {"helper_s": "30"}, None):
        assert "wait_ceilings" in _hello(room_server["anon"], ["S1"], applied_wait=junk, applied_direct=junk)
    assert [r["matched"] for r in _rows(room_server["ctx"].conn, "K-WAIT")] == [None]


def test_a_progress_report_with_fill_applied_matches_the_limits_row(room_server):
    _nine(room_server)
    assert _open(room_server["deploy"], 10).status_code == 200
    wave = _wave(room_server)
    mine = [_t("sda", "A1", 1, "writing", rejoin={"part": 3, "missing": 30, "chunks": 18254, "away_s": 2}), _t("sdb", "A2", 2, "done")]
    _progress(room_server, wave, CLONER1, mine)
    conn = room_server["ctx"].conn
    assert [r["matched"] for r in _rows(conn, "K-FILL")] == [None]
    mine[0]["fill_applied"] = _fa()
    _progress(room_server, wave, CLONER1, mine)
    assert [r["matched"] for r in _rows(conn, "K-FILL")] == [1]


# --- the agent: what the real scripts say ----------------------------------------------------------------------------------


def _wc(**fields) -> dict:
    return answer(wait_ceilings=fields)


@pytestmark_agent
def test_the_agents_hello_says_own_applied_and_who_spoke_for_every_ceiling(fake_machine, monkeypatch):
    # the table's last rows are constants of libraries the timing test's LIBS leaves out; the real agent loads them all, after timing.sh
    monkeypatch.setattr(timing_test, "LIBS", (*timing_test.LIBS, "discard", "drawerplug", "drawerout", "prodline", "linewait", "directsend"))
    hello, _, _ = run_answers(fake_machine, [_wc(helper_s=12, discard_s=77)])
    report = hello["applied_wait"]
    assert set(report) == set(TODAY) - set(waitceil.DERIVED), set(TODAY) ^ set(report)   # #3656: a derived ceiling has no constant of its own to report
    assert report["helper_s"] == [30, 12, "b"] and report["discard_s"] == [180, 77, "b"]
    assert report["readback_s"] == [7200, 7200, "o"], "the answer did not bring it: the agent's own"
    assert waitceil.old_match({f: v for f, v in TODAY.items() if f not in waitceil.DERIVED}, report) is True, "the report the real agent writes is what the server matches"


@pytestmark_agent
def test_a_ceiling_outside_its_range_is_applied_as_the_agents_own_and_said_so(fake_machine):
    hello, _, _ = run_answers(fake_machine, [_wc(helper_s=1)])
    assert hello["applied_wait"]["helper_s"] == [30, 30, "o"]


@pytestmark_agent
def test_before_the_first_answer_the_hello_has_no_applied_wait(fake_machine):
    hello, _, _ = run_answers(fake_machine, [])
    assert "applied_wait" not in hello, "nothing was applied yet: nothing is said (not an empty object the server could read as unmeasured-equal)"


@pytestmark_agent
def test_a_ceiling_the_environment_set_is_not_reported(fake_machine):
    hello, _, _ = run_answers(fake_machine, [_wc(helper_s=12)], env="export WAIT_HELPER_S=7; ")
    assert "helper_s" not in hello["applied_wait"] and "stream_start_s" in hello["applied_wait"]


def _run(tmp_path: Path, script: str, libs: tuple[str, ...], env: dict | None = None) -> subprocess.CompletedProcess:
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    body = (f"export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log DEVROOT={posix(tmp_path / 'dev')!r}; "
            + agent_sources(*libs) + "log() { :; }; " + script)
    return subprocess.run([BASH, "-c", body], capture_output=True, text=True, encoding="utf-8", timeout=60, stdin=subprocess.DEVNULL,
                          env={**os.environ, **(env or {})})


FILL_LIBS = ("common", "waits", "restore", "neighborfill", "fillword")


def _fill_word(tmp_path: Path, reply: dict | None, files: dict | None = None) -> dict | None:
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    if reply is not None:
        (run / "reply.json").write_text(json.dumps(reply), newline="\n")
    for name, text in (files or {}).items():
        (run / name).write_text(text, newline="\n")
    proc = _run(tmp_path, '_pl_heard() { PL_REPLY=$(cat "$RUN_DIR/reply.json" 2>/dev/null) || return 1; [ -n "$PL_REPLY" ]; }; '
                          'target_bound_serial() { echo A1; }; FILL_WORD_S=1; fill_word sda 3 30', FILL_LIBS)
    assert proc.returncode in (0, 1), proc.stderr
    got = run / "targets" / "sda" / "fill.applied"
    return json.loads(got.read_text(encoding="utf-8")) if got.exists() else None


@pytestmark_agent
def test_a_measure_the_brain_answered_in_enforce_reports_its_words_as_b(tmp_path):
    plan = {"verdict": "FEW", "source": "NEIGHBOR", "neighbors": ["sdb"], "per_neighbor_bps": 50 * MIB, "budget_bps": 50 * MIB,
            "bad_max": 2, "word_s": 4}
    got = _fill_word(tmp_path, {"ok": True, "fill": {"A1": plan}})
    assert got == {"part": 3, "bad_max": [3, 2, "b"], "word_s": [1, 1, "o"], "ceiling_mibps": [100, 50, "b"]}, got
    # word_s: this measure waited with the agent's own (the brain's word applies from the NEXT measure, fillword.sh); here FILL_WORD_S=1 for a fast test


@pytestmark_agent
def test_no_answer_or_no_plan_reports_the_agents_own_as_o_and_the_real_defaults_are_the_constants_of_the_scripts(tmp_path):
    got = _fill_word(tmp_path, {"ok": True, "fill": {}})
    assert got == {"part": 3, "bad_max": [3, 3, "o"], "word_s": [1, 1, "o"], "ceiling_mibps": [100, 100, "o"]}, got
    assert _fill_word(tmp_path / "second", None) == {"part": 3, "bad_max": [3, 3, "o"], "word_s": [1, 1, "o"], "ceiling_mibps": [100, 100, "o"]}


@pytestmark_agent
def test_a_word_from_an_earlier_measure_is_b_for_the_wait_it_set(tmp_path):
    got = _fill_word(tmp_path, {"ok": True, "fill": {}}, files={"fillword.word_s": "4\n"})
    assert got["word_s"] == [1, 4, "b"], got


@pytestmark_agent
def test_a_word_that_is_not_a_whole_number_is_not_reported_not_guessed(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    (run / "neighborfill.bad").write_text("many\n", newline="\n")
    (run / "reply.json").write_text(json.dumps({"ok": True, "fill": {}}), newline="\n")
    proc = _run(tmp_path, '_pl_heard() { PL_REPLY=$(cat "$RUN_DIR/reply.json"); }; target_bound_serial() { echo A1; }; '
                          'FILL_WORD_S=1; _fill_applied sda 3; cat "$RUN_DIR/targets/sda/fill.applied"', FILL_LIBS)
    reported = json.loads(proc.stdout)
    assert "bad_max" not in reported and reported["ceiling_mibps"] == [100, 100, "o"], reported


@pytestmark_agent
def test_the_progress_target_carries_fill_applied_beside_rejoin(tmp_path):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    (run / "targets" / "sda" / "fill.applied").write_text('{"part":3,"bad_max":[3,3,"o"]}\n', newline="\n")
    (run / "targets" / "sda" / "rejoin").write_text('{"part":3,"missing":5}\n', newline="\n")
    proc = _run(tmp_path, 'drawer_waits() { return 1; }; target_same() { return 1; }; drawer_back_json sda', ("common", "drawerplug"))
    assert proc.returncode == 0, proc.stderr
    body = json.loads("{" + proc.stdout.lstrip(",") + "}")
    assert body["fill_applied"] == {"part": 3, "bad_max": [3, 3, "o"]} and body["rejoin"] == {"part": 3, "missing": 5}


@pytestmark_agent
def test_a_direct_sender_says_its_silence_limits_only_while_it_sends(tmp_path):
    off = _run(tmp_path, 'direct_applied_json; echo "[end]"', ("common", "directsend"))
    assert off.stdout.strip() == "[end]", off.stdout
    on = _run(tmp_path, 'DIRECT_ON=1; direct_applied_json', ("common", "directsend"))
    assert json.loads("{" + on.stdout.lstrip(",") + "}") == {"applied_direct": {"miss_limit": 30, "poll_s": 2}}
    both = _run(tmp_path, 'DIRECT_ON=1; DIRECT_SILENT_S=135 DIRECT_POLL_S=3; export DIRECT_SILENT_S DIRECT_POLL_S; direct_applied_json', ("common", "directsend"))
    assert json.loads("{" + both.stdout.lstrip(",") + "}")["applied_direct"] == {"miss_limit": 45, "poll_s": 3}
    assert ingest.silence_matches(json.loads("{" + on.stdout.lstrip(",") + "}")["applied_direct"]) is True, "the real agent's numbers are the brain's"


@pytestmark_agent
def test_direct_on_is_set_while_the_task_runs_and_cleared_when_it_ends_whatever_it_returned(tmp_path):
    script = ('_direct_send_task() { echo "during=[$DIRECT_ON]"; return 3; }; direct_send_task T1; echo "rc=$? after=[$DIRECT_ON]"')
    out = _run(tmp_path, script, ("common", "directsend")).stdout.strip().splitlines()
    assert out == ["during=[1]", "rc=3 after=[]"], out
