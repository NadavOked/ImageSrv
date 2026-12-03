"""#3655: the brain calibrates the write-rate loop of K8 (`chunk_rate.write_next`) from what the loop did -- in shadow.

Zeus 22/11, after Nadav 14/11 ("technical thresholds are not settings, the brain decides"): the brain calibrates the write thresholds
itself, from what it learned; the opening constants stay only as the starting point until there is a measurement. `chunk_rate.config`
was written as the hook for it ("the brain's hook to calibrate them") and calibrated nothing. This is the mechanism, for the first
threshold that has evidence in the brain's own memory: **`WRITE_STEP_PERCENT`, the size of one step up of `--write-kbps`.**

**What is observed.** Every wave of a partition is a row of K8, ``WAVE_WRITE_RATE`` (``PROBE`` / ``HOLD`` / ``RAISE`` / ``CUT``), with
the serials of the drives it was decided for. A ``RAISE`` is a step up; the next verdict for the same drives and partition says what the
step cost: a ``CUT`` after a ``RAISE`` is an overshoot (a drive fell behind at the rate the step reached), anything else is a step the
drives took. Only a ``RAISE`` followed by another row of the same drives is a transition: the newest ``RAISE`` has no answer yet.

**What is learned** (`calibrate`, pure). With at least `MIN_TRANSITIONS` transitions:
- one overshoot or more: ``LOWER`` -- half the step, not under `STEP_MIN_PERCENT`;
- none: ``RAISE`` -- `STEP_BY_PERCENT` more, not over `STEP_MAX_PERCENT`;
- already at the end of its range: ``KEEP``.
Fewer transitions, or rows that were not read: ``UNDECIDED``, and the step is the opening constant (principle 5: "not enough" and "not
read" are two reasons, written in the row). The direction of the learning is the same as S37's (`tuning.py`): a bounded step, never a jump.

**This slice only records.** The row is ``WRITE_CALIBRATE`` (K8, ``mode=shadow``): the step in force, the step the brain would calibrate to,
and the transitions it stands on. `chunk_rate.config` still returns the opening constants and no wave goes out at another rate: moving
`config` is the wave after three shadow rounds and Jev's read (Nadav 21/11), and it needs the gate of #3563. The other eight constants of
K8 have no history of their own to learn from yet and are not calibrated here. ``brain_veto_mode=off``: nothing is read or written.

All four numbers below are opening estimates (`source=estimate` in `catalog.toml`); none was measured on the chunk engine.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from server.brain import memory, veto

log = logging.getLogger("imagesrv.brain")

RULE, POINT, ACTION = "K8", "#3655", "WRITE_CALIBRATE"
LOWER, RAISE, KEEP, UNDECIDED = "LOWER", "RAISE", "KEEP", "UNDECIDED"
#: `chunk_rate`'s ``WAVE_WRITE_RATE`` rows: the action and the verdicts that matter here
SOURCE_ACTION = "WAVE_WRITE_RATE"
#: how many answered steps are the least that say anything (like `calibrate.MIN_OBSERVATIONS`: under three is not a pattern). An estimate.
MIN_TRANSITIONS = 3
#: the range of the step, in percent of `--write-kbps`. The opening step is 10 (`chunk_rate.WRITE_STEP_PERCENT`); an estimate.
STEP_MIN_PERCENT = 5
STEP_MAX_PERCENT = 20
#: how much one calibration adds when the steps were taken. An estimate.
STEP_BY_PERCENT = 5
#: how many of the newest ``WAVE_WRITE_RATE`` rows are read
LIMIT = 200


def _key(row: dict) -> tuple | None:
    """The drives and the partition a row was decided for -- or None: the row does not say (not a transition's side)."""
    ev = row.get("evidence")
    if not (isinstance(ev, list) and ev and isinstance(ev[0], dict)):
        return None
    ev = ev[0]
    serials = ev.get("serials")
    if not isinstance(serials, list) or not serials or not all(isinstance(s, str) for s in serials):
        return None
    return (tuple(sorted(serials)), ev.get("part"))


def transitions(rows: Sequence[dict]) -> list[str]:
    """The verdicts that followed a ``RAISE`` of the same drives and partition. `rows`: ``WAVE_WRITE_RATE`` rows, oldest first. Pure."""
    last: dict[tuple, str] = {}
    out: list[str] = []
    for row in rows:
        key, verdict = _key(row), row.get("verdict")
        if key is None or not isinstance(verdict, str):
            continue
        if last.get(key) == "RAISE":
            out.append(verdict)
        last[key] = verdict
    return out


def calibrate(rows: Sequence[dict] | None, step: int) -> dict:
    """`WRITE_STEP_PERCENT` -> `{"verdict", "why", "step", "now", "transitions", "overshoots"}`. Pure. `rows` None = not read."""
    answer: dict = {"verdict": UNDECIDED, "why": "rows_not_read", "step": step, "now": step, "transitions": None, "overshoots": None}
    if rows is None:
        return answer
    got = transitions(rows)
    over = sum(1 for verdict in got if verdict == "CUT")
    answer = {**answer, "transitions": len(got), "overshoots": over}
    if len(got) < MIN_TRANSITIONS:
        return {**answer, "why": "few_transitions"}
    if over:
        new = max(STEP_MIN_PERCENT, step // 2)
        return {**answer, "verdict": LOWER if new < step else KEEP, "why": "overshoot" if new < step else "at_min", "step": new}
    new = min(STEP_MAX_PERCENT, step + STEP_BY_PERCENT)
    return {**answer, "verdict": RAISE if new > step else KEEP, "why": "steps_taken" if new > step else "at_max", "step": new}


def read(conn) -> list[dict] | None:
    """The newest `LIMIT` ``WAVE_WRITE_RATE`` rows, oldest first; None = not read (not "no rows")."""
    try:
        got = [r for r in memory.decisions(conn, rule=RULE, limit=LIMIT) if r.get("action") == SOURCE_ACTION]
    except Exception:                       # noqa: BLE001 -- the memory never stops a wave
        log.exception("brain: the write-rate rows were not read")
        return None
    return list(reversed(got))


def note(conn, session_id: str, step: int) -> int | None:
    """One ``WRITE_CALIBRATE`` row (shadow) for the wave that ended: `step` is the one in force (`Config.write_step_percent`). Returns
    the row number. Never raises; `brain_veto_mode=off` writes nothing."""
    try:
        if veto.mode(conn) == veto.OFF:
            return None
        got = calibrate(read(conn), step)
        say = {LOWER: f"{got['overshoots']} מתוך {got['transitions']} צעדים למעלה נגמרו בחיתוך: צעד של {got['step']}% במקום {step}%",
               RAISE: f"כל {got['transitions']} הצעדים למעלה נלקחו: צעד של {got['step']}% במקום {step}%",
               KEEP: f"הצעד {step}% כבר בקצה הטווח ({got['why']})"}.get(got["verdict"], f"לא הוכרע ({got['why']}): הצעד נשאר {step}%")
        return memory.record(conn, mode="shadow", rule=RULE, point=POINT, action=ACTION, verdict=got["verdict"], reason=say,
                             evidence=[got], round_id=session_id, entity=("round", session_id), outcome="shadow")
    except Exception:                       # noqa: BLE001 -- the brain never stops a wave
        log.exception("brain: the write-step calibration of %s was not recorded", session_id)
        return None
