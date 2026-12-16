"""#4698 (metal 03/12, n1202-020): the server restarted mid-broadcast, opened wave 2 -- and the cloner stayed on
"ממתין ל'כבה'" and did not join. The restart had failed its healthy drawers ("השרת סגר את הסבב"), and #2024 holds a
cloner on any drawer with a problem. Nadav (10/12): a restart is no bad disk -- a drawer that failed *only* because of
`session_orphaned` does not hold the cloner. Every other cause of a hold stays.

Behavioural: the real `idle.sh` + `endorphan.sh` under bash (jq for `end_problems`), and the server's answer to the
report of a round it closed.
"""

from __future__ import annotations

import pytest

from test_agent import AGENT, posix
from test_closed_session_report import _payload, _session
from test_end_hold_2024 import CLEAN, HARNESS, needs_jq, problems, world
from test_end_of_task_1560 import bash, q, trace_of

pytest.importorskip("fastapi")

from server.agent import reports  # noqa: E402
from server.db import journal  # noqa: E402
from server.rounds import reconcile  # noqa: E402

REASON = "השרת עלה מחדש — המשדר אבד"
CLOSED = f"מחיצה 1: השרת סגר את הסבב: {REASON} -- הכתיבה הופסקה"   # verdict.sh round_closed_why, as the drawer writes it
ORPHAN = {"state": "failed", "error": CLOSED}
# #5613: the operator's stop from the console -- reports._closed_reason (test_round_closed_reason_1928) says it as "המפעיל <user> עצר את הסבב"
STOPPED = "המפעיל admin עצר את הסבב"
STOP = {"state": "failed", "error": f"מחיצה 1: השרת סגר את הסבב: {STOPPED} -- הכתיבה הופסקה"}


def end(tmp_path, targets, call, why=REASON):
    run = world(tmp_path, targets)
    if why is not None:
        (run / "session-closed.why").write_text(why + "\n", encoding="utf-8", newline="\n")
    script = (
        f"export RUN_DIR={q(run)} LC={q(run / 'lc')} LOG_FILE={q(run / 'agent.log')} MAC=aa:bb:cc:dd:ee:ff "
        f"SERVER=http://127.0.0.1:9 IMAGESRV_TEST=0 PRESS_AT=40; "
        f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/attended.sh; "
        f". {posix(AGENT)}/lib/core/endorphan.sh; . {posix(AGENT)}/lib/core/idle.sh; "
        + HARNESS + call + '; echo "rc=$?"'
    )
    return bash(script, timeout=120), run


def held(out, run):
    trace = trace_of(run)
    assert out.stdout.strip().endswith("rc=0"), out.stdout + out.stderr
    assert trace[-1] == "FINISH 40", trace           # off only on "כבה" (pressed at tick 40, after the 20 s a count would take)
    at, _kind, _done, _total, flag = (run / "seen").read_text().strip().split("|")
    assert (at, flag) == ("0", "1")


def counted(out, run):
    assert out.stdout.strip().endswith("rc=0"), out.stdout + out.stderr
    assert trace_of(run) == ["FINISH 20"], trace_of(run)      # the ordinary 20 s count, the ordinary power-off
    assert not (run / "end.problems").exists()                 # cleared at the end; nothing was held


@needs_jq
@pytest.mark.parametrize("kind", ["failed", "partial"])
def test_a_round_the_servers_restart_failed_does_not_hold_the_cloner(tmp_path, kind):
    out, run = end(tmp_path, {"sdb": ORPHAN, "sdc": ORPHAN}, f'end_countdown {kind} "x" 0 2 sdb sdc')
    counted(out, run)
    assert (run / "seen").read_text().strip().endswith("|0"), "no hold flag on the screen"


@needs_jq
def test_a_drawer_done_before_the_restart_and_one_it_failed_still_count(tmp_path):
    out, run = end(tmp_path, {"sdb": CLEAN, "sdc": ORPHAN}, 'end_countdown partial "x" 1 2 sdb sdc')
    counted(out, run)


# --- the controls: every other reason to hold stays ---------------------------------------


@needs_jq
def test_without_the_servers_reason_it_holds_as_before(tmp_path):
    """The old server (no reason on the answer) or a closed round for any other cause: the line is the same, the hold stays."""
    out, run = end(tmp_path, {"sdb": ORPHAN}, 'end_countdown failed "x" 0 1 sdb', why=None)
    held(out, run)
    out, run = end(tmp_path / "other", {"sdb": ORPHAN}, 'end_countdown failed "x" 0 1 sdb', why="קובץ מחיצה חסר באימג'")
    held(out, run)


@needs_jq
def test_a_drawer_that_failed_for_its_own_reason_still_holds(tmp_path):
    out, run = end(tmp_path, {"sdb": ORPHAN, "sdc": {"state": "failed", "error": "partclone: write error"}},
                   'end_countdown failed "x" 0 2 sdb sdc')
    held(out, run)
    assert problems(run) == {"sdc": ("r", "partclone: write error")}, "only the real problem is named"


@needs_jq
def test_a_slow_or_orange_drawer_in_a_restarted_round_still_holds(tmp_path):
    out, run = end(tmp_path, {"sdb": ORPHAN, "sdc": {**CLEAN, "error": "x"}}, 'end_countdown failed "x" 1 2 sdb sdc')
    held(out, run)


@needs_jq
def test_a_failure_with_no_error_text_and_a_restart_still_holds(tmp_path):
    """The reason names the *round*; a drawer whose own line does not say "the server closed the round" is not its victim."""
    out, run = end(tmp_path, {"sdb": {"state": "failed"}}, 'end_countdown failed "x" 0 1 sdb')
    held(out, run)


@needs_jq
def test_no_target_named_is_still_no_clean_end_after_a_restart(tmp_path):
    out, run = end(tmp_path, {}, 'end_countdown failed "x" "" ""')
    held(out, run)


# --- #5613: the operator's own stop is no bad disk either ----------------------------------


@needs_jq
@pytest.mark.parametrize("kind", ["failed", "partial"])
@pytest.mark.parametrize("who", ["admin", "אבי"])
def test_a_round_the_operator_stopped_does_not_hold_the_cloner(tmp_path, kind, who):
    """Bench 16/12: "close" on the console left the cloner on "ממתין ל'כבה'" and out of the next round until a reboot."""
    drawer = {"state": "failed", "error": STOP["error"].replace("admin", who)}
    out, run = end(tmp_path, {"sdb": drawer, "sdc": drawer}, f'end_countdown {kind} "x" 0 2 sdb sdc',
                   why=f"המפעיל {who} עצר את הסבב")
    counted(out, run)
    assert (run / "seen").read_text().strip().endswith("|0"), "no hold flag on the screen"


@needs_jq
def test_a_drawer_done_before_the_operators_stop_and_one_it_stopped_both_count(tmp_path):
    out, run = end(tmp_path, {"sdb": CLEAN, "sdc": STOP}, 'end_countdown partial "x" 1 2 sdb sdc', why=STOPPED)
    counted(out, run)


@needs_jq
def test_a_drawer_that_lost_bytes_in_a_stopped_round_still_holds(tmp_path):
    """The stop forgives only the drawers whose own line is "the server closed the round": a real fault stays named."""
    out, run = end(tmp_path, {"sdb": STOP, "sdc": {"state": "failed", "error": "partclone: write error"}},
                   'end_countdown failed "x" 0 2 sdb sdc', why=STOPPED)
    held(out, run)
    assert problems(run) == {"sdc": ("r", "partclone: write error")}, "only the real problem is named"


@needs_jq
def test_a_stopped_round_with_an_orange_drawer_still_holds(tmp_path):
    out, run = end(tmp_path, {"sdb": STOP, "sdc": {**CLEAN, "error": "x"}}, 'end_countdown failed "x" 1 2 sdb sdc', why=STOPPED)
    held(out, run)


@needs_jq
def test_the_operators_words_without_the_server_closed_line_do_not_forgive_a_drawer(tmp_path):
    out, run = end(tmp_path, {"sdb": {"state": "failed"}}, 'end_countdown failed "x" 0 1 sdb', why=STOPPED)
    held(out, run)


@needs_jq
def test_the_reason_the_server_gives_for_a_stop_is_the_one_the_agent_forgives(server, tmp_path):
    """Both sides in one run: the answer the real server gives a cloner of a round the console stopped, fed to the agent."""
    mac = _session(server, "ses_stop5613")
    assert server["ctx"].store.close("ses_stop5613", "nadav")
    answer = reports.ingest(server["app"].state.ctx.conn, _payload("ses_stop5613", mac))
    reason = answer["reason"]
    drawer = {"state": "failed", "error": f"מחיצה 1: השרת סגר את הסבב: {reason} -- הכתיבה הופסקה"}
    out, run = end(tmp_path, {"sdb": drawer}, 'end_countdown failed "x" 0 1 sdb', why=reason)
    counted(out, run)


# --- the two sides of the sentence --------------------------------------------------------


def test_the_agents_words_are_the_servers_and_the_drawers():
    text = (AGENT / "lib" / "core" / "endorphan.sh").read_text(encoding="utf-8")
    assert '"השרת עלה מחדש"' in text and getattr(reports, "ORPHANED_REASON", "").startswith("השרת עלה מחדש")
    assert reconcile.RESTARTED_SESSION == getattr(reports, "ORPHANED_REASON", None) == REASON
    verdict = (AGENT / "lib" / "restore" / "verdict.sh").read_text(encoding="utf-8")
    assert 'ROUND_CLOSED_WHY="השרת סגר את הסבב' in verdict and '"השרת סגר את הסבב"' in text
    assert '. "$LIB_DIR/endorphan.sh"' in (AGENT / "imagesrv-agent").read_text(encoding="utf-8")


def test_a_room_wave_the_restart_closed_tells_its_cloner_why(server):
    """The room's wave stays `closed` (no failed_reason): its not_open answer carries the restart as the reason."""
    mac = _session(server, "ses_orph", state="closed")
    conn = server["app"].state.ctx.conn
    journal(conn, "session_orphaned", f"ses_orph {reconcile.RESTARTED_SESSION}; failed=1", round_id="ses_orph")
    answer = reports.ingest(conn, _payload("ses_orph", mac))
    assert answer.get("code") == "not_open" and answer.get("reason") == REASON, answer


def test_a_round_the_server_closed_for_any_other_reason_says_nothing_new(server):
    mac = _session(server, "ses_other", state="closed")
    answer = reports.ingest(server["app"].state.ctx.conn, _payload("ses_other", mac))
    assert answer["code"] == "not_open" and "reason" not in answer, answer
