"""#2057 (Nadav 01/12), `K-COMMUNITY` / `DISK_SLOW_PRIOR`: what other servers measured on a disk model is **prior knowledge**.

**Where there is room for it.** "Slower than usual for its model" (`server/learn/models.py:judge`, #1845) is judged against the
median of this server's own earlier measurements of the model, and says "no base" (`slow: None`) until it has `MIN_SAMPLES`
measurements from `MIN_SERIALS` other disks. That gap -- a model this server has not met enough -- is the only place the
community file (`server/system/community_models.py`) is read. No new mechanism: the same ratio (`SLOW_RATIO`), the same question.

**Local always wins.** The moment this server has its own base for the model, this module is not asked and writes nothing.

**Shadow.** The decision is **not** used: `judge` still answers `slow: None` and the colour of the disk is unchanged. The brain only records
(`brain_decisions`, `mode=shadow`, rule `K-COMMUNITY`, entity = the disk's serial) what it *would* have said, with
`source=community` in the evidence, the file's date, and how many servers and measurements stand behind the number. Turning it
into a real answer is a person's decision (the gate, `shadowgate.py`). `brain_veto_mode=off` records nothing.

**A prior from too few is not a prior.** `MIN_SERVERS` and `MIN_SAMPLES` are **estimates, not measurements** (principle 5b): the
local base needs 3 measurements from 2 disks, and a number that came from strangers is asked for more. The catalog lists them
with `source=estimate` (`T-COMMUNITY-SERVERS`, `T-COMMUNITY-SAMPLES`); Nadav decides the real ones.

Never raises: a failure here is a log line, and `judge` answers as it did before.
"""

from __future__ import annotations

import logging

from server.brain import memory
from server.learn import models as learn_models
from server.system import community_models

log = logging.getLogger("imagesrv.brain")

RULE, ACTION = "K-COMMUNITY", "DISK_SLOW_PRIOR"
POINT = "model_speed"
SLOW, OK = "COMMUNITY_SLOW", "COMMUNITY_OK"
#: ⚠️ estimates, not measurements -- see the module text.
MIN_SERVERS = 3
MIN_SAMPLES = 5
OUTCOME_HE = "צל: האיטיות של הדיסק לא נקבעה לפי הקהילה. 'slow' נשאר ריק עד שיש בסיס מקומי; להפוך את זה לתשובה היא החלטה של נדב"


def prior(conn, model: object) -> dict | None:
    """The community's row for the model -- only when enough servers and measurements stand behind it, else `None`."""
    got = community_models.lookup(conn, model)
    if got is None or got["servers"] < MIN_SERVERS or got["samples"] < MIN_SAMPLES:
        return None
    return got


def verdict(mbps: int, row: dict) -> tuple[str, str]:
    """`(verdict, reason in Hebrew)`: the same ratio the local base uses, against the community's median."""
    slow = mbps < learn_models.SLOW_RATIO * row["median_mbps"]
    facts = (f"{mbps} MB/s מול חציון הקהילה {row['median_mbps']} MB/s ל-{row['model']} "
             f"({row['servers']} שרתים, {row['samples']} מדידות). אין עדיין בסיס מקומי לדגם")
    return (SLOW, f"איטי מהרגיל לדגם לפי הקהילה: {facts}") if slow else (OK, f"בטווח הרגיל לדגם לפי הקהילה: {facts}")


def _unchanged(conn, serial: str, want: str, reason: str) -> bool:
    """The last row of this disk already says this (the same wave, polled again). A read that failed = "unknown": record."""
    try:
        for d in memory.decisions(conn, kind="disk", key=serial, rule=RULE, limit=12):
            if d["action"] == ACTION:
                return d["verdict"] == want and d["reason"] == reason
    except Exception:                           # noqa: BLE001
        log.exception("brain: the last %s of %s was not read", ACTION, serial)
    return False


def shadow(conn, model: object, serial: object, mbps: object) -> int | None:
    """Record what the community's number would say about this disk. The row's id, or `None` (nothing to say, or off)."""
    if not isinstance(serial, str) or not serial or isinstance(mbps, bool) or not isinstance(mbps, int):
        return None
    try:
        from server.brain import veto            # like `diskcolor`: veto loads the brain's decisions
        if veto.mode(conn) == veto.OFF:
            return None
        row = prior(conn, model)
        if row is None:
            return None
        want, reason = verdict(mbps, row)
        if _unchanged(conn, serial, want, reason):
            return None
        facts = {"model": row["model"], "mbps": mbps, "community_median_mbps": row["median_mbps"], "servers": row["servers"],
                 "samples": row["samples"], "file_generated": row["generated"], "slow_ratio": learn_models.SLOW_RATIO}
        return memory.record(conn, mode="shadow", rule=RULE, action=ACTION, verdict=want, reason=reason, point=POINT,
                             evidence=["source=community", facts], entity=("disk", serial), outcome=OUTCOME_HE)
    except Exception:                           # noqa: BLE001 -- the answer of `judge` does not depend on this
        log.exception("brain: %s of %s was not recorded", ACTION, serial)
        return None
