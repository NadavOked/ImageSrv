"""#3563: the stages between shadow and enforce, and the automatic way back. **A mechanism; the switch stays off.**

The gate (`shadowgate.py`) says whether a rule is READY for a canary. This module is what comes after: five stages per rule,
``SHADOW`` -> ``REPLAY`` -> ``CANARY`` -> ``CANARY_WIDE`` -> ``ENFORCE`` (the issue's order), kept in the setting
``brain_stages`` (a JSON object, **not** in the console's writable settings: no screen and no request moves a rule).

- **Forward is a person's, one step at a time** (`advance`). Nothing moves a rule on its own, and the first step needs the gate to
  say READY (`gate_state`, passed by the caller: this module does not import the gate). The brain suggests and a person
  disqualifies (Nadav 16/11): ``by`` is the name of the person, and ``brain`` / ``auto`` / empty are refused.
- **Back is automatic, and only to ``SHADOW``** (`check` -> `rollback`): when the decisions the rule *enforced* since it entered
  its stage disagree with what happened more than `RED_MAX_DISAGREE_PCT` percent (with at least `RED_MIN_SAMPLES` of them
  measured), the rule goes back to shadow, with a journal row. Not enough measured is ``NOT_MEASURED``: not "fine" (principle 5).
- **The unit of a canary is a wave or a round, never a single receiver** (`enrolled`): a stable hash of ``rule|unit`` against the
  stage's share (`PERCENT`). A rule asks `enrolled` before it enforces; **no rule asks yet**, so every rule enforces exactly as
  before. A rule that is not in the setting is ``SHADOW``; an unreadable setting is ``SHADOW`` for every rule.

⚠️ **The shares and the red line are estimates, not measurements** (principle 5b): chosen so the mechanism answers something.
Nadav decides them before a rule is moved. The red line is *prediction* mismatch (`matched = 0`, `forecast.py`) **or** harm to the waves
(`harm.py`: the wave time and the failure rate of the waves where the rule enforced, against the others of the same period): either
one puts the rule back. Not measured is neither: it never rolls back and it never passes.
"""

from __future__ import annotations

import json
import logging
import zlib
from datetime import datetime, timezone

from server.brain import harm, memory
from server.db import get_setting, journal, set_setting

log = logging.getLogger("imagesrv.brain")

SETTING = "brain_stages"
STAGES = ("SHADOW", "REPLAY", "CANARY", "CANARY_WIDE", "ENFORCE")
SHADOW, ENFORCE = STAGES[0], STAGES[-1]
#: the share of units (waves / rounds) a stage enforces. ⚠️ an estimate. ``REPLAY`` enforces nothing: it is a replay on history.
PERCENT = {"SHADOW": 0, "REPLAY": 0, "CANARY": 10, "CANARY_WIDE": 50, "ENFORCE": 100}
#: the red line: enforced and measured decisions needed to judge, and the share of them that disagreed. ⚠️ estimates.
RED_MIN_SAMPLES, RED_MAX_DISAGREE_PCT = 10, 20
#: who may not be the one that moves a rule forward
NOT_A_PERSON = ("", "brain", "auto", "system")
OK, RED, NOT_MEASURED = "OK", "RED", "NOT_MEASURED"


def _read(conn) -> dict:
    """{rule: {"stage", "since", "by"}}. Not readable = ``{}``: every rule is in shadow (the safe side)."""
    try:
        got = json.loads(get_setting(conn, SETTING) or "{}")
    except (TypeError, ValueError):
        log.exception("brain: %s unreadable, every rule is in %s", SETTING, SHADOW)
        return {}
    return got if isinstance(got, dict) else {}


def _entry(conn, rule: str) -> dict:
    got = _read(conn).get(rule)
    return got if isinstance(got, dict) and got.get("stage") in STAGES else {"stage": SHADOW}


def stage(conn, rule: str) -> str:
    return _entry(conn, rule)["stage"]


def since(conn, rule: str) -> str:
    """When the rule entered its stage (ISO); the epoch for a rule that never moved: every decision counts, as in `check`."""
    return _entry(conn, rule).get("since") or "1970-01-01T00:00:00+00:00"


def enrolled(conn, rule: str, unit: str) -> bool:
    """Does the stage of `rule` enforce for this wave / round? Stable: one unit gets the same answer every time it is asked."""
    share = PERCENT[stage(conn, rule)]
    return share > 0 and zlib.crc32(f"{rule}|{unit}".encode()) % 100 < share


def consult(conn, rule: str, unit: str) -> bool:
    """#4636: כלל שואל "האם השלב שלי אוכף ליחידה הזו?" **בצל**: התשובה נרשמת (`memory.enrolment`: השלב, והאם היה אוכף) ומוחזרת, אבל
    **הקורא אינו מבצע לפיה כלום** (המתג כבוי; אף כלל לא אוכף). כשל ברישום אינו משנה את התשובה, ואינו זורק."""
    would = enrolled(conn, rule, unit)
    memory.enrolment(conn, rule, unit, stage(conn, rule), would)
    return would


def _put(conn, rule: str, to: str, by: str) -> None:
    state = _read(conn)
    state[rule] = {"stage": to, "since": datetime.now(timezone.utc).isoformat(timespec="seconds"), "by": by}
    set_setting(conn, SETTING, json.dumps(state, sort_keys=True))


def advance(conn, rule: str, to: str, *, by: str, gate_state: str) -> tuple[bool, str]:
    """(moved, why). One step forward, by a person. ``gate_state`` = the gate's state of the rule (`shadowgate.READY`...)."""
    now = stage(conn, rule)
    if to not in STAGES or STAGES.index(to) != STAGES.index(now) + 1:
        return False, f"{rule}: רק צעד אחד קדימה מ-{now}"
    if not isinstance(by, str) or by.strip().lower() in NOT_A_PERSON:
        return False, f"{rule}: מעבר קדימה הוא החלטה של אדם ({by!r} אינו אדם)"
    if now == SHADOW and gate_state != "READY":
        return False, f"{rule}: השער אומר {gate_state}, לא READY"
    _put(conn, rule, to, by.strip())
    journal(conn, "brain_stage", f"{rule}: {now} -> {to}", by.strip())
    return True, f"{rule}: {now} -> {to}"


def rollback(conn, rule: str, why: str) -> None:
    """Back to shadow. The only movement nobody has to approve."""
    now = stage(conn, rule)
    if now == SHADOW:
        return
    _put(conn, rule, SHADOW, "auto")
    journal(conn, "brain_stage", f"{rule}: {now} -> {SHADOW} ({why})", "auto")


def check(conn, rule: str) -> dict:
    """The red line of a rule that enforces (stage CANARY or later): ``RED`` (and a rollback), ``OK``, or ``NOT_MEASURED``."""
    entry = _entry(conn, rule)
    if PERCENT[entry["stage"]] == 0:
        return {"rule": rule, "stage": entry["stage"], "state": NOT_MEASURED, "measured": 0, "disagreed": 0}
    began = since(conn, rule)
    got = memory.enforced_tally(conn, rule, began)
    measured, disagreed = got["measured"], got["disagreed"]
    state = (NOT_MEASURED if measured < RED_MIN_SAMPLES
             else RED if disagreed * 100 > RED_MAX_DISAGREE_PCT * measured else OK)
    if state == RED:
        rollback(conn, rule, f"{disagreed} מתוך {measured} החלטות שנאכפו לא תאמו")
    worse = harm.check(conn, rule, began)       # #3563: not only "did the prediction match" but "did the waves get worse"
    if worse["state"] == harm.HARM and stage(conn, rule) != SHADOW:
        state = RED
        rollback(conn, rule, f"הגלים הורעו ({', '.join(worse['reasons'])}: זמן x{worse['duration_ratio']}, כשל +{worse['failure_rise']})")
    return {"rule": rule, "stage": stage(conn, rule), "state": state, "measured": measured, "disagreed": disagreed, "harm": worse}


def report(conn) -> dict:
    """#3563: where every rule stands, for a person to read. Read-only -- unlike `check` it never rolls anything back. Every rule that has
    a decision, plus every rule that has a stage of its own; a rule with none is ``SHADOW`` (``since``/``by`` None). ``percent`` is
    the share of units the stage enforces (an estimate, see `PERCENT`)."""
    state = _read(conn)
    rules = sorted({r["rule"] for r in memory.rule_tally(conn)} | {k for k in state if isinstance(k, str)})
    out = []
    for rule in rules:
        entry = _entry(conn, rule)
        out.append({"rule": rule, "stage": entry["stage"], "percent": PERCENT[entry["stage"]],
                    "since": entry.get("since"), "by": entry.get("by")})
    return {"order": list(STAGES), "rules": out}


def create_console_router(ctx):
    from fastapi import APIRouter, Depends                 # noqa: PLC0415 -- lazy import, like `shadowgate`
    from fastapi.concurrency import run_in_threadpool      # noqa: PLC0415
    from server.console import auth                        # noqa: PLC0415
    router = APIRouter(prefix="/api/console/brain")
    _current_user, admin_only = auth.dependencies(ctx.conn)

    @router.get("/stages")
    async def stages(user=Depends(admin_only)):
        """The stage of every rule. Read-only: no request moves a rule (`advance` is not reachable from here)."""
        return await run_in_threadpool(report, ctx.conn)

    return router
