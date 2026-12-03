"""#3555: was the drive the limit, or did it wait for the sender? -- the gate on what a drive's rate memory learns, in shadow.

`drive_rates._limit_of` reads a sample under `KEEP_UP` of its cap as "the drive held the wave back" and the next wave is
held to that rate. But the rate of a chunk wave is the **goodput of the configuration** (`first_pass_s`): a drive that
waited for the sender in the first pass looks as slow as a drive that could not write faster. What tells the two apart is
the drive's own util **in the first pass** (`wave_senses.disks.<dev>.util_first_max`, #3555): near 100% = the drive was
busy (it is the limit); well under = it was idle (the sender or the network was).

This module only **judges and records** (`mode="shadow"`): the learning itself is unchanged until the brain has seen
enough recorded waves to move the threshold (it owns it, decision of 14/11), and the hardware checks the first numbers.
Principle 5: a util that was not read (an older agent, no row) is `UNMEASURED` -- never "idle" and never "busy".
"""

from __future__ import annotations

import json
import logging

log = logging.getLogger("imagesrv.brain.limitgate")

#: percent of the first pass a drive must be busy for its slow sample to be read as "the drive is the limit".
#: A starting estimate, not a measurement (the brain calibrates it from the recorded verdicts).
UTIL_FIRST_BUSY = 90

DRIVE_LIMITED, SENDER_LIMITED, UNMEASURED = "drive_limited", "sender_limited", "unmeasured"


def judge(util_first: object, *, busy: float = UTIL_FIRST_BUSY) -> str:
    """The verdict on one slow sample, from the drive's first-pass util."""
    if not isinstance(util_first, (int, float)) or isinstance(util_first, bool) or not 0 <= util_first <= 100:
        return UNMEASURED
    return DRIVE_LIMITED if util_first >= busy else SENDER_LIMITED


def first_pass_util(conn, session_id: str, mac: str, dev: str) -> float | None:
    """`util_first_max` of the drawer `dev` of `mac` in this wave; None = not read. Never raises."""
    try:
        row = conn.execute("SELECT senses_json FROM wave_senses WHERE session_id = ? AND mac = ?",
                           (session_id, mac)).fetchone()
        disks = (json.loads(row["senses_json"]) or {}).get("disks") if row is not None else None
        one = disks.get(dev) if isinstance(disks, dict) else None
        return one.get("util_first_max") if isinstance(one, dict) else None
    except Exception:                    # noqa: BLE001 -- a shadow note is never what stops a wave from closing
        log.exception("first-pass util of %s on %s in %s was not read", dev, mac, session_id)
        return None


def note(conn, session_id: str, rule: str, slow: list[tuple[str, str, str, int, int]]) -> None:
    """Shadow-record the verdict of every slow sample: `slow` = (serial, mac, dev, rate_bps, cap_bps). Never raises."""
    try:
        from server.brain import memory                       # noqa: PLC0415 -- the brain's memory imports a lot
        for serial, mac, dev, rate, cap in slow:
            util = first_pass_util(conn, session_id, mac, dev)
            verdict = judge(util)
            memory.record(conn, mode="shadow", rule=rule, point="#3555", action="DRIVE_MEMORY",
                          verdict="UNLEARNED" if verdict == SENDER_LIMITED else "LEARNED", reason=verdict,
                          evidence=[{"serial": serial, "mac": mac, "dev": dev, "rate_bps": rate, "cap_bps": cap,
                                     "util_first_max": util, "busy_threshold": UTIL_FIRST_BUSY}],
                          round_id=session_id, entity=("round", session_id), outcome="applied")
    except Exception:                    # noqa: BLE001
        log.exception("limit-gate notes of %s were not recorded", session_id)
