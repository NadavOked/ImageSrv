"""#4636 / #3563: the evidence policy per kind of rule -- what a rule has to show before the gate says it may leave shadow.

Nadav's decision of 02/12 (#3321): **not one 10/90 for everybody.** The proof a rule needs is as heavy as the harm of its mistake:

- ``NUMERIC`` (K3, K5, B5, K-WRITE): the entry gate (10 samples / 90%, `shadowgate`) **plus** the error as numbers
  (``bias``, ``mae``, ``p90`` of the relative error), because "within the tolerance 90% of the time" hides a bias, **and the same error
  of the naive forecaster "as last time"** on the same rows (``naive``, `naive_comparison`), so a rule that does not beat it shows.
- ``BINARY`` (K1, K6, K9, K-LOST ...): the entry gate, **and the match must come from a source the brain did not read**
  (``oldmatch.Pair.independent``): a rule whose only match definition is a pair with ``independent=False`` (K4, K-REPAIR) agrees by
  construction, and that agreement is wiring, not evidence (`not_independent`).
- ``DESTRUCTIVE`` (K2, K10): **no match rate at all.** Fault injection, about zero harmful mistakes over enough clean opportunities,
  a person's approval and a named non-critical canary group (`Evidence`). Nothing in ``brain_decisions`` can fill this: a destructive
  event that did not happen in the rounds is not a measurement (#4636), so it is recorded by a person or a harness (`add_evidence`).
- ``ADVISORY`` (~8 rules): **never promoted.** A signal for a person, Observe -> Advisory; the gate says ``ADVISORY`` and nothing moves it.
- ``ENFORCING`` (K8): already decides; the gate does not apply (#3321 question 4).

``READY`` is what it always was: a recommendation to start a canary. It is the *entry* gate -- the canary and the harm check
(`brain/harm.py`) are where a rule shows it is safe. **This module moves nothing.**

⚠️ **Estimates, not measurements** (principle 5b): `FAULT_RUNS_MIN`, `HARM_RATE_MAX` and `required_clean` (the rule of three,
from the research synthesis of #3321: about 60 clean opportunities rule out a 5% harm rate with 95% confidence, about 300 rule out 1%).
Nadav sets them before a destructive rule is moved. And the placement of a rule in a kind is Nadav's only for the rules the
decision names; every other rule is placed by the writer in ``BINARY`` (`NAMED`).
"""

from __future__ import annotations

import json
import logging
import math
from datetime import datetime, timezone

from server.brain import memory, oldmatch
from server.brain.stage import NOT_A_PERSON
from server.db import get_setting, journal, set_setting

log = logging.getLogger("imagesrv.brain")

NUMERIC, BINARY, DESTRUCTIVE, ADVISORY, ENFORCING = "NUMERIC", "BINARY", "DESTRUCTIVE", "ADVISORY", "ENFORCING"
#: the states this module adds to the gate's own (``READY`` / ``NOT_READY`` / ``NOT_MEASURED`` / ``ENFORCE``)
ADVISORY_STATE = "ADVISORY"

_NAMED = {
    NUMERIC: ("K3", "K5", "B5", "K-WRITE"),
    BINARY: ("K1", "K6", "K9", "K-LOST"),
    DESTRUCTIVE: ("K2", "K10"),
    #: Nadav named six; "maybe K-FILL / K-STALL" is **his open question** -- they are advisory here, which is the safe side
    #: (an advisory rule is never promoted; moving one out is one line and a decision).
    ADVISORY: ("K-NICBANNER", "K-RATE-BOUNDS", "K-IDLE", "B23", "S-AGENT", "LINE", "K-FILL", "K-STALL",
                "K-COMMUNITY"),   # #2057: an estimate from other servers' data, no predicted value to measure -- advisory, the safe side
    ENFORCING: ("K8",),
}
#: placed by the writer, not named by the decision (rules the decision says nothing about): binary, the heaviest default that still lets them be measured
_PLACED = ("K4", "K-CABLE", "K-QUERIER", "K-SILENT", "K-REWAKE", "B31", "D29", "K-REPAIR", "K-LEARN", "K7", "K-FLOOR", "K-PLANES", "K-STUCK")
KIND: dict[str, str] = {**{r: k for k, rules in _NAMED.items() for r in rules}, **{r: BINARY for r in _PLACED}}
NAMED = frozenset(r for rules in _NAMED.values() for r in rules)

#: ⚠️ estimates -- see the module description
FAULT_RUNS_MIN = 5
HARM_RATE_MAX = 0.05
SETTING = "brain_gate_evidence"


def kind_of(rule: str) -> str:
    """A rule nobody placed is ``BINARY``: the entry gate and the independence check, never softer (and the test of the placement fails
    for any rule in `forecast.PREDICTS` that is not in ``KIND``)."""
    return KIND.get(rule, BINARY)


def required_clean(harm_rate_max: float = HARM_RATE_MAX) -> int:
    """The rule of three: with no harmful mistake in n opportunities, the 95% upper bound of the real rate is about 3/n, so ruling out
    a rate above ``harm_rate_max`` takes ``ceil(3 / harm_rate_max)`` clean opportunities (5% -> 60, 1% -> 300)."""
    return math.ceil(3 / harm_rate_max)


# --- evidence a person or a harness records (destructive rules) ---------------------------------------------------------------


def _read(conn) -> dict:
    try:
        got = json.loads(get_setting(conn, SETTING) or "{}")
    except (TypeError, ValueError):
        log.exception("brain: %s unreadable, no rule has evidence", SETTING)
        return {}
    return got if isinstance(got, dict) else {}


def evidence(conn, rule: str) -> dict:
    """What was recorded for ``rule``: ``fault_injection_runs``, ``opportunities`` and ``harmful`` (counters), ``approved_by`` and
    ``canary_group``. Not recorded = ``{}``: "no evidence", not "no harm" (principle 5)."""
    got = _read(conn).get(rule)
    return got if isinstance(got, dict) else {}


def _person(by: object) -> bool:
    return isinstance(by, str) and by.strip().lower() not in NOT_A_PERSON


def _put(conn, rule: str, entry: dict) -> None:
    state = _read(conn)
    state[rule] = entry
    set_setting(conn, SETTING, json.dumps(state, sort_keys=True, ensure_ascii=False))


def add_evidence(conn, rule: str, *, by: str, fault_injection_runs: int = 0, opportunities: int = 0, harmful: int = 0) -> tuple[bool, str]:
    """Add what a test run or the rounds showed for a destructive rule. **Counters only grow**, and each call is a journal row with who
    reported it. ``harmful`` = destructive actions the brain wanted that it should not have. Not a person / negative = refused."""
    if kind_of(rule) != DESTRUCTIVE:
        return False, f"{rule}: ראיה כזו שייכת לכלל הרסני בלבד (הכלל הוא {kind_of(rule)})"
    if not _person(by):
        return False, f"{rule}: ראיה נרשמת על ידי אדם או כלי בדיקה בשם ({by!r})"
    for name, n in (("fault_injection_runs", fault_injection_runs), ("opportunities", opportunities), ("harmful", harmful)):
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            return False, f"{rule}: {name} חייב להיות מספר שלם, אפס ומעלה"
    now = evidence(conn, rule)
    entry = {**now, "fault_injection_runs": now.get("fault_injection_runs", 0) + fault_injection_runs,
             "opportunities": now.get("opportunities", 0) + opportunities, "harmful": now.get("harmful", 0) + harmful}
    _put(conn, rule, entry)
    journal(conn, "brain_evidence", f"{rule}: +{fault_injection_runs} fault runs, +{opportunities} opportunities, +{harmful} harmful", by.strip())
    return True, f"{rule}: {entry['fault_injection_runs']} / {entry['opportunities']} / {entry['harmful']}"


def approve(conn, rule: str, *, by: str, canary_group: str) -> tuple[bool, str]:
    """A person's approval of a destructive rule's canary, and the (non-critical) group it will run on. Not a person / no group = refused."""
    if kind_of(rule) != DESTRUCTIVE:
        return False, f"{rule}: אישור כזה שייך לכלל הרסני בלבד"
    if not _person(by):
        return False, f"{rule}: אישור הוא של אדם ({by!r} אינו אדם)"
    if not isinstance(canary_group, str) or not canary_group.strip():
        return False, f"{rule}: חובה לנקוב בקבוצה שאינה קריטית שה-canary ירוץ עליה"
    _put(conn, rule, {**evidence(conn, rule), "approved_by": by.strip(), "approved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                      "canary_group": canary_group.strip()})
    journal(conn, "brain_evidence", f"{rule}: approved, canary group {canary_group.strip()!r}", by.strip())
    return True, f"{rule}: אושר על ידי {by.strip()}"


def destructive_reasons(ev: dict) -> list[str]:
    """What a destructive rule still lacks. Empty = everything the policy asks is there (a recommendation, not a move)."""
    if not ev:
        return ["no_evidence"]
    reasons = []
    if ev.get("fault_injection_runs", 0) < FAULT_RUNS_MIN:
        reasons.append("few_fault_injection_runs")
    if ev.get("harmful", 0) > 0:
        reasons.append("harmful_mistake")
    if ev.get("opportunities", 0) < required_clean():
        reasons.append("few_clean_opportunities")
    if not ev.get("approved_by"):
        reasons.append("no_human_approval")
    if not ev.get("canary_group"):
        reasons.append("no_canary_group")
    return reasons


# --- numeric error as numbers -------------------------------------------------------------------------------------------------


def error_stats(errors: list[float]) -> dict:
    """``bias`` (mean signed relative error), ``mae`` (mean absolute), ``p90`` (90th percentile of the absolute error), all in percent and
    over the rows that had both a prediction and a measured result. No rows = ``None`` for each: unknown, not zero error."""
    if not errors:
        return {"n": 0, "bias_pct": None, "mae_pct": None, "p90_pct": None}
    absolute = sorted(abs(e) for e in errors)
    p90 = absolute[min(len(absolute) - 1, math.ceil(0.9 * len(absolute)) - 1)]
    return {"n": len(errors), "bias_pct": round(100 * sum(errors) / len(errors), 1),
            "mae_pct": round(100 * sum(absolute) / len(absolute), 1), "p90_pct": round(100 * p90, 1)}


def naive_comparison(pairs: list[tuple[float, float, float]]) -> dict:
    """#4636: the rule against the dumbest forecaster there is -- "the same as the last time" (`memory.naive_pairs`). **The same rows** for
    both, so neither gets an easier sample: ``model_mae_pct`` and ``naive_mae_pct`` are the mean absolute relative error of the brain's
    prediction and of the previous result, and ``beats_naive`` is whether the brain's is smaller. No pair (no previous run) = ``None``
    everywhere: not measured, which is neither a win nor a loss (principle 5). A tie is not a win. Information for the person who promotes;
    **it moves no state** -- what a numeric rule that does not beat "same as last time" means is Nadav's to set."""
    if not pairs:
        return {"n": 0, "model_mae_pct": None, "naive_mae_pct": None, "beats_naive": None}
    model = sum(abs(a - p) / p for p, a, _ in pairs) / len(pairs)
    naive = sum(abs(a - v) / v for _, a, v in pairs) / len(pairs)
    return {"n": len(pairs), "model_mae_pct": round(100 * model, 1), "naive_mae_pct": round(100 * naive, 1), "beats_naive": model < naive}


# --- the policy over one row of the gate --------------------------------------------------------------------------------------


def independent(rule: str) -> bool:
    """False only when the rule's match is defined *only* by pairs whose old event is also the brain's input (`oldmatch`). A rule with
    no pair is judged by a measured result (K3: the real wave time) -- not read by the brain, so it is independent."""
    pairs = [p for p in oldmatch.PAIRS if p.rule == rule]
    return not pairs or any(p.independent for p in pairs)


def apply(conn, row: dict, opportunities: dict[str, int]) -> dict:
    """The row `shadowgate.judge` made, with the policy of its kind on top: ``kind``, ``opportunities`` (None = the counter is not wired
    to this rule), and a ``state`` / ``reasons`` the kind may change. Read-only."""
    rule, kind = row["rule"], kind_of(row["rule"])
    out = {**row, "kind": kind, "opportunities": opportunities.get(rule)}
    if row["state"] == "ENFORCE" or kind == ENFORCING:
        return out
    if kind == ADVISORY:
        return {**out, "state": ADVISORY_STATE, "reasons": ["advisory_never_promoted"]}
    if kind == DESTRUCTIVE:
        ev = evidence(conn, rule)
        reasons = destructive_reasons(ev)
        return {**out, "state": "NOT_MEASURED" if reasons == ["no_evidence"] else "NOT_READY" if reasons else "READY",
                "reasons": reasons, "evidence": ev}
    if kind == NUMERIC:
        out["error"] = error_stats(memory.numeric_errors(conn, rule))
        out["naive"] = naive_comparison(memory.naive_pairs(conn, rule))
    if row["state"] in ("READY", "NOT_READY") and not independent(rule):
        return {**out, "state": "NOT_READY", "reasons": [*row["reasons"], "not_independent"]}
    return out
