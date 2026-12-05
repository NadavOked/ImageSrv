"""#3563: "no worsening in wave time and failure rate" -- the check a canary has to pass before a rule goes wider. **A measurement; it moves nothing.**

The gate (`shadowgate`) only says the rule's *predictions* matched. That is not "the rule does no harm": a rule can predict well and
still make the wave slower or fail more disks. This module compares what happened in the waves where the rule **enforced** (the
``treated`` arm: `memory.enforced_units`) with the waves of the same period where it did not (``control``), from the tables of the
waves themselves (``sessions``, ``session_members``) -- not from ``brain_decisions``, which does not hold them.

- **Stratified** (the issue: by image and group size): a wave is only compared with waves of the same image and the same size bucket
  (`bucket`). A stratum with fewer than `MIN_ARM` waves in either arm says nothing and is left out; it is never a pass.
- ``duration_ratio`` = the median over strata of (median wave time treated / median wave time control). ``failure_rise`` = the failure
  rate of treated members minus that of control members, pooled over the strata used.
- ``OK`` only when **both** were measured and neither is over its limit. ``HARM`` as soon as one measured one is over. Anything else
  is ``NOT_MEASURED`` -- "not enough waves" is not "no harm" (principle 5). A round id that is not a wave (some rules write the
  room round's id) matches no session: the treated arm is empty, which is ``NOT_MEASURED``.

⚠️ **The limits are estimates, not measurements** (principle 5b): `MAX_DURATION_RATIO`, `MAX_FAILURE_RISE`, `MIN_ARM`. Nadav decides them.
A wave counts as failed members = members with an ``error``; a wave whose state is ``failed`` with no member error counts all of them.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass

from server.brain import memory

log = logging.getLogger("imagesrv.brain")

OK, HARM, NOT_MEASURED = "OK", "HARM", "NOT_MEASURED"
#: ⚠️ estimates: a canary may not make the median wave more than 10% slower, nor add more than 2 points of failed members.
MAX_DURATION_RATIO, MAX_FAILURE_RISE = 1.10, 0.02
#: waves needed in **each** arm of a stratum for it to count
MIN_ARM = 3
BUCKETS = ((5, "<=5"), (15, "<=15"))


@dataclass(frozen=True)
class Wave:
    id: str
    image: str
    size: int
    seconds: float | None      #: None = the wave did not run to its close: no duration, which is not a short one
    members: int
    failed: int


def bucket(size: int) -> str:
    return next((name for top, name in BUCKETS if size <= top), ">15")


def waves(conn, since: str) -> list[Wave]:
    """Waves that ended (``closed`` or ``failed``) since ``since`` (ISO)."""
    out = []
    for r in conn.execute(
            "SELECT s.id, s.image_id, s.expected_clients, s.state,"
            " CASE WHEN s.started_at IS NOT NULL AND s.closed_at IS NOT NULL"
            "      THEN (julianday(s.closed_at) - julianday(s.started_at)) * 86400.0 END AS seconds,"
            " COUNT(m.mac) AS members, COALESCE(SUM(m.error IS NOT NULL), 0) AS failed"
            " FROM sessions s LEFT JOIN session_members m ON m.session_id = s.id"
            " WHERE s.state IN ('closed', 'failed') AND julianday(COALESCE(s.closed_at, s.created_at)) >= julianday(?)"
            " GROUP BY s.id", (since,)):
        failed = r["members"] if r["state"] == "failed" and not r["failed"] else r["failed"]
        out.append(Wave(r["id"], r["image_id"], r["expected_clients"], r["seconds"], r["members"], failed))
    return out


def judge(treated: list[Wave], control: list[Wave]) -> dict:
    """The comparison, pure. See the module description."""
    strata: dict[tuple, dict[str, list[Wave]]] = {}
    for arm, sample in (("t", treated), ("c", control)):
        for w in sample:
            strata.setdefault((w.image, bucket(w.size)), {"t": [], "c": []})[arm].append(w)
    ratios, t_failed, t_members, c_failed, c_members = [], 0, 0, 0, 0
    for arms in strata.values():
        t_s = [w.seconds for w in arms["t"] if w.seconds is not None]
        c_s = [w.seconds for w in arms["c"] if w.seconds is not None]
        if len(t_s) >= MIN_ARM and len(c_s) >= MIN_ARM and statistics.median(c_s) > 0:
            ratios.append(statistics.median(t_s) / statistics.median(c_s))
        if len(arms["t"]) >= MIN_ARM and len(arms["c"]) >= MIN_ARM:
            t_failed, t_members = t_failed + sum(w.failed for w in arms["t"]), t_members + sum(w.members for w in arms["t"])
            c_failed, c_members = c_failed + sum(w.failed for w in arms["c"]), c_members + sum(w.members for w in arms["c"])
    ratio = round(statistics.median(ratios), 3) if ratios else None
    rise = round(t_failed / t_members - c_failed / c_members, 4) if t_members and c_members else None
    reasons = ([] if ratio is None else ["slower"] if ratio > MAX_DURATION_RATIO else []) + (
        [] if rise is None else ["more_failures"] if rise > MAX_FAILURE_RISE else [])
    if reasons:
        state = HARM
    elif ratio is None or rise is None:
        state, reasons = NOT_MEASURED, [n for n, v in (("duration_not_measured", ratio), ("failures_not_measured", rise)) if v is None]
    else:
        state = OK
    return {"state": state, "reasons": reasons, "duration_ratio": ratio, "failure_rise": rise, "treated_waves": len(treated),
            "control_waves": len(control), "strata_used": len(ratios)}


def check(conn, rule: str, since: str) -> dict:
    """Treated = the waves where ``rule`` enforced a decision since ``since``; control = the other waves that ended in the same period."""
    try:
        units = set(memory.enforced_units(conn, rule, since))
        sample = waves(conn, since)
    except Exception:                           # noqa: BLE001 -- a check that failed is "not measured", never "fine"
        log.exception("brain: the harm check of %s failed", rule)
        return {"state": NOT_MEASURED, "reasons": ["check_failed"], "duration_ratio": None, "failure_rise": None,
                "treated_waves": 0, "control_waves": 0, "strata_used": 0}
    return judge([w for w in sample if w.id in units], [w for w in sample if w.id not in units])
