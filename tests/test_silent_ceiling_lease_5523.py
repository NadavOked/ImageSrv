"""#5523: the ceiling of a silent server stays under the watchdog's lease, whatever the user's net wait is.

The watchdog (`watchdog.sh`) reboots a cloner after 600 s with no beat. The receiver's question loop beats on an ANSWERED question and
not on a silent one, so a silent server has a ceiling of its own (`_cp_silent`) that ends the pass, by name, before the lease. That
ceiling is `WAIT_STREAM_STALL_S` -- the user's `drawer_net_wait_seconds`, 30..900 -- and `test_timeouts` only looked at its default
(120). A user who set 900 got a ceiling past the lease: `reboot -f`, no reason given.

Now the ceiling is the net wait or `CHUNK_SILENT_MAX_S` (480), the lower of the two, and the log says when it was lowered (the user's
setting is not shortened without a word). 480 + one question in flight (47) + one poll (2) is under 600 with a margin for the loop's own work.

The loop is run for real (`test_chunkrecv_2533`'s harness, the real shell) against a server that stops answering: the sleeps are
stubbed and each unanswered question costs `CHUNK_ASK_POLL_S` (1 here) of the count, so the number of questions is the ceiling in seconds.
Not measured on a cloner (#5523).

The cap lives in `agent/lib/restore/chunksilent.sh` (chunkrecv.sh was at its 280-line warning line).

**Negative control** (the PR's body has the numbers): with `agent/lib/restore/chunkrecv.sh`, `chunksilent.sh` (a new file: removed) and `agent/imagesrv-agent` back at the base, a net wait of 900 is
waited for 900 questions, and the log says nothing.
"""

from __future__ import annotations

import re

import test_chunkrecv_2533 as recv

HARNESS = recv.HARNESS.replace("WAIT_STREAM_STALL_S=1;", "WAIT_STREAM_STALL_S=${TEST_STALL:-1};")
LEASE = int(re.search(r"-ge (\d+)", (recv.REPO / "agent" / "lib" / "core" / "watchdog.sh").read_text(encoding="utf-8")).group(1))
CAP = int(re.search(r'CHUNK_SILENT_MAX_S="\$\{CHUNK_SILENT_MAX_S:-(\d+)\}"', (recv.REPO / "agent" / "lib" / "restore" / "chunksilent.sh").read_text(encoding="utf-8")).group(1))


def _silent(tmp_path, stall: int, env: str = "") -> dict:
    assert HARNESS != recv.HARNESS, "the harness's stall hook did not take"
    old, recv.HARNESS = recv.HARNESS, HARNESS
    try:
        got = recv._run(tmp_path, [recv.RECEIVE1, recv.DONE], env=f"SERVER_GONE_AFTER=1 TEST_START_CEILING=30 TEST_STALL={stall} {env}")
    finally:
        recv.HARNESS = old
    assert got["trace"][-1] == "rc=1" and any(t.startswith("FAIL sda") and "השרת לא ענה במשך" in t for t in got["trace"]), got["trace"][-5:]
    return got


def _questions(got: dict) -> int:
    return got["trace"].count("post-failed")


def _about(asked: int, ceiling: int) -> bool:
    """One question is one second of the count -- plus the whole seconds the real clock moved meanwhile (the forks), which only make it
    fewer. So: never more than the ceiling, and not less than three quarters of it (900 against 480 is the difference this tests)."""
    return ceiling * 3 // 4 <= asked <= ceiling + 3


def test_the_cap_with_one_question_in_flight_and_a_poll_is_under_the_lease():
    """The numbers the cap rests on, read from the files: curl's ceiling and retries (common.sh), the poll, the lease."""
    common = (recv.REPO / "agent" / "lib" / "core" / "common.sh").read_text(encoding="utf-8")
    timeout = int(re.search(r'HTTP_TIMEOUT="\$\{HTTP_TIMEOUT:-(\d+)\}"', common).group(1))
    retries = int(re.search(r'HTTP_RETRIES="\$\{HTTP_RETRIES:-(\d+)\}"', common).group(1))
    poll = int(re.search(r'CHUNK_ASK_POLL_S="\$\{CHUNK_ASK_POLL_S:-(\d+)\}"', (recv.REPO / "agent" / "lib" / "restore" / "chunkrecv.sh").read_text(encoding="utf-8")).group(1))
    one_question = timeout * (retries + 1) + (2 ** retries - 1)
    assert CAP + one_question + poll < LEASE, f"{CAP} + {one_question} + {poll} is not under the lease of {LEASE}"
    assert LEASE - (CAP + one_question + poll) >= 60, "no margin left for the loop's own work (jq, the plug check, a slow fork)"


def test_a_net_wait_over_the_cap_is_waited_for_only_to_the_cap_and_the_log_says_so(tmp_path):
    got = _silent(tmp_path, 900)
    asked = _questions(got)
    assert _about(asked, CAP), f"{asked} questions for a cap of {CAP}"
    assert f"המתנת הרשת (900 ש') מעל מה שה-watchdog מרשה -- התקרה היא {CAP} ש'" in got["log"], got["log"]
    said = [int(m.group(1)) for t in got["trace"] if (m := re.search(r"השרת לא ענה במשך (\d+) שניות", t))]
    assert said and CAP < said[0] <= CAP + 3, said          # the name says how long, and it is the cap's, not 900


def test_a_net_wait_under_the_cap_is_the_ceiling_as_it_was_and_says_nothing(tmp_path):
    got = _silent(tmp_path, 120)
    assert _about(_questions(got), 120), _questions(got)
    assert "מעל מה שה-watchdog מרשה" not in got["log"], got["log"]


def test_the_cap_is_a_setting_not_a_number_in_the_loop(tmp_path):
    got = _silent(tmp_path, 900, env="CHUNK_SILENT_MAX_S=60")
    assert _about(_questions(got), 60), _questions(got)
    assert "התקרה היא 60 ש'" in got["log"]


def test_the_server_that_answers_is_never_cut_by_the_cap(tmp_path):
    """The cap is for silence only: a server that keeps answering `wait` is the ask ceiling's, as before (`CHUNK_ASK_S`)."""
    waiting = {"ok": True, "action": "wait", "poll": 2, "whole": True}
    old, recv.HARNESS = recv.HARNESS, HARNESS
    try:
        got = recv._run(tmp_path, [recv.RECEIVE1, *[waiting] * 30, recv.DONE], env="TEST_START_CEILING=30 TEST_STALL=900 CHUNK_SILENT_MAX_S=5")
    finally:
        recv.HARNESS = old
    assert got["trace"][-1] == "rc=0", got["trace"][-5:]
