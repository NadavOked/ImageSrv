"""#5452 (child of #5173) -- poll.sh: how long the agent waits between two idle hellos (#136), the ladder 2 -> 5 -> 15 and its two brakes.

The real functions run in bash; `sleep` is a function that records what it was asked for (and never sleeps), `idle_check` is present or absent. The ladder: a CHANGED answer
(`poll_signature`: schema, known, role, task, session state, session id) resets to the first rung; an OPEN session pins the first rung; otherwise it widens 2 -> 5 -> 15 and stays
at 15. `poll_off_deploy_vlan` is true only for the exact string `true` (positive evidence).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"
FIELDS = ("D_SCHEMA", "D_KNOWN", "D_ROLE", "D_TASK", "D_SESSION_STATE", "D_SESSION_ID")
BASE = {"D_SCHEMA": "1", "D_KNOWN": "true", "D_ROLE": "cloner", "D_TASK": "none", "D_SESSION_STATE": "none", "D_SESSION_ID": "null"}


def _sh(body: str, env: dict[str, str] | None = None, *, idle: bool = False) -> list[str]:
    sets = "; ".join(f"{k}={v!r}" for k, v in {**BASE, **(env or {})}.items())
    idle_fn = "idle_check() { echo idle >> \"$T/trace\"; };" if idle else ""
    script = (f"T=$(mktemp -d); {sets}; sleep() {{ echo \"sleep $1\" >> \"$T/trace\"; }}; {idle_fn} . {posix(AGENT)}/lib/core/poll.sh; {body}; echo ---; cat \"$T/trace\" 2>/dev/null; rm -rf \"$T\"")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    return proc.stdout.splitlines()


def _beats(n: int, env: dict[str, str] | None = None, *, between: str = "") -> list[str]:
    """n idle beats; prints `<sleep>/<changed>` after each"""
    out = _sh(f"for i in $(seq 1 {n}); do poll_sleep; echo \"$POLL_SLEEP/$POLL_MARK_CHANGED\"; {between} done", env)
    return out[:n]


# --- the constants ------------------------------------------------------------------------------------------------------------------------------------------------------


def test_the_ladder_is_2_5_15_and_starts_on_the_first_rung_with_no_mark():
    out = _sh('echo "$POLL_FIRST $POLL_MID $POLL_MAX [$POLL_MARK] $POLL_SLEEP"')
    assert out[0] == "2 5 15 [] 2"


# --- poll_widen ---------------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("now", "next_"), [("2", "5"), ("3", "5"), ("4", "5"), ("1", "5"), ("0", "5"), ("5", "15"), ("6", "15"), ("14", "15"), ("15", "15"), ("40", "15")])
def test_widen_goes_to_the_middle_below_it_and_to_the_ceiling_from_it_and_never_past(now, next_):
    assert _sh(f"poll_widen {now}")[0] == next_


# --- poll_signature -----------------------------------------------------------------------------------------------------------------------------------------------------


def test_the_signature_is_the_six_fields_in_order_joined_by_bars():
    assert _sh("poll_signature; echo")[0] == "1|true|cloner|none|none|null"


@pytest.mark.parametrize("field", FIELDS)
def test_every_one_of_the_six_fields_changes_the_signature(field):
    a = _sh("poll_signature; echo")[0]
    b = _sh("poll_signature; echo", {field: "changed"})[0]
    assert a != b and "changed" in b


def test_other_answer_fields_do_not_change_the_signature():
    assert _sh("poll_signature; echo", {"D_JOINED": "3", "D_STARTS_IN": "9"})[0] == _sh("poll_signature; echo")[0]


# --- poll_sleep ---------------------------------------------------------------------------------------------------------------------------------------------------------


def test_an_unchanging_idle_answer_widens_2_5_15_15_after_the_first_change_is_seen():
    assert _beats(5) == ["2/1", "5/0", "15/0", "15/0", "15/0"]


def test_each_beat_sleeps_for_the_wait_in_force_after_the_decision():
    out = _sh("poll_sleep; poll_sleep; poll_sleep; poll_sleep")
    assert out[out.index("---") + 1:] == ["sleep 2", "sleep 5", "sleep 15", "sleep 15"]


def test_a_changed_answer_resets_the_ladder_and_says_so():
    seq = _beats(6, between='[ "$i" != 3 ] || D_TASK=capture;')
    assert seq == ["2/1", "5/0", "15/0", "2/1", "5/0", "15/0"]


@pytest.mark.parametrize("field", FIELDS)
def test_a_change_in_any_one_field_resets_to_the_first_rung(field):
    seq = _beats(5, between=f'[ "$i" != 3 ] || {field}=changed;')
    assert seq == ["2/1", "5/0", "15/0", "2/1", "5/0"], field


def test_an_open_session_pins_the_first_rung_and_is_not_called_a_change():
    assert _beats(4, {"D_SESSION_STATE": "open"}) == ["2/1", "2/0", "2/0", "2/0"]


def test_a_round_that_opens_after_the_ladder_widened_pins_it_back_to_the_first_rung():
    seq = _beats(5, between='[ "$i" != 3 ] || D_SESSION_STATE=open;')
    assert seq == ["2/1", "5/0", "15/0", "2/1", "2/0"]


def test_the_state_open_exactly_is_what_pins():
    seq = _beats(3, {"D_SESSION_STATE": "opening"})
    assert seq == ["2/1", "5/0", "15/0"]
    seq = _beats(3, {"D_SESSION_STATE": "OPEN"})
    assert seq == ["2/1", "5/0", "15/0"]


def test_the_idle_clock_beats_once_per_poll_before_the_sleep_when_idle_sh_is_loaded():
    out = _sh("poll_sleep; poll_sleep", idle=True)
    assert out[out.index("---") + 1:] == ["idle", "sleep 2", "idle", "sleep 5"]


def test_without_idle_sh_the_beat_is_just_the_sleep():
    out = _sh("poll_sleep; poll_sleep; echo $?", idle=False)
    assert out[0] == "0" and out[out.index("---") + 1:] == ["sleep 2", "sleep 5"]


def test_the_beat_returns_what_sleep_returns():
    script = (f"sleep() {{ return 3; }}; . {posix(AGENT)}/lib/core/poll.sh; D_SCHEMA=1 D_KNOWN=1 D_ROLE=r D_TASK=t D_SESSION_STATE=s D_SESSION_ID=i; poll_sleep; echo $?")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.strip() == "3"


def test_the_mark_is_the_signature_of_the_last_beat_that_changed_it():
    out = _sh('poll_sleep; echo "$POLL_MARK"; D_ROLE=build; poll_sleep; echo "$POLL_MARK"')
    assert out[:2] == ["1|true|cloner|none|none|null", "1|true|build|none|none|null"]


# --- poll_off_deploy_vlan -----------------------------------------------------------------------------------------------------------------------------------------------


def test_only_the_exact_word_true_means_off_the_deployment_vlan():
    for val, want in (("true", "yes"), ("false", "no"), ("", "no"), ("null", "no"), ("TRUE", "no"), ("True", "no"), ("true ", "no"), ("1", "no")):
        out = _sh('poll_off_deploy_vlan && echo yes || echo no', {"D_REQUIRE_LOGIN": val})
        assert out[0] == want, repr(val)


def test_a_missing_field_is_not_evidence_of_being_off_the_vlan():
    out = _sh('unset D_REQUIRE_LOGIN; poll_off_deploy_vlan && echo yes || echo no')
    assert out[0] == "no"


def test_without_idle_sh_the_beat_says_nothing_on_stderr():
    script = (f"sleep() {{ :; }}; . {posix(AGENT)}/lib/core/poll.sh; D_SCHEMA=1 D_KNOWN=1 D_ROLE=r D_TASK=t D_SESSION_STATE=s D_SESSION_ID=i; poll_sleep")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert (proc.stdout, proc.stderr, proc.returncode) == ("", "", 0)
