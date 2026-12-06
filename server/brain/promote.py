"""#3563 / #4636: the one way a rule is moved forward -- `stage.advance` behind the whole gate. **Called by a person; nothing calls it by itself.**

`stage.advance` only knows the steps and who may take them. This puts the evidence in front of it, so that a step is taken on the
numbers and not on someone's memory of them:

- **The first step (SHADOW -> REPLAY)** needs the gate (`shadowgate.rule_state`, with the policy of the rule's kind) to say ``READY``:
  the entry gate, and for a destructive rule the fault injection, the clean opportunities, the approval and the canary group.
  An advisory rule is never ``READY``, so it never leaves shadow.
- **Every later step of a destructive rule** needs its evidence to still be complete (a harmful mistake recorded later stops it).
- **The steps from CANARY on** (to CANARY_WIDE and ENFORCE) need the harm check (`harm.check`) to say ``OK``: measured, and no worse.
  ``NOT_MEASURED`` does not pass.

It moves one step and returns ``(moved, why)``; the way back stays `stage.check`, automatic.
"""

from __future__ import annotations

from server.brain import evalpolicy, harm, shadowgate, stage


def promote(conn, rule: str, to: str, *, by: str) -> tuple[bool, str]:
    """(moved, why). The refusal says which part of the evidence is missing."""
    row = shadowgate.rule_state(conn, rule)
    now = stage.stage(conn, rule)
    if evalpolicy.kind_of(rule) == evalpolicy.DESTRUCTIVE and now != stage.SHADOW:
        lacking = evalpolicy.destructive_reasons(evalpolicy.evidence(conn, rule))
        if lacking:
            return False, f"{rule}: חסרה ראיה לכלל הרסני ({', '.join(lacking)})"
    if now in stage.STAGES[stage.STAGES.index("CANARY"):-1]:
        got = harm.check(conn, rule, stage.since(conn, rule))
        if got["state"] != harm.OK:
            return False, f"{rule}: בדיקת ההרעה אומרת {got['state']} ({', '.join(got['reasons']) or 'ללא סיבה'}), לא OK"
    return stage.advance(conn, rule, to, by=by, gate_state=row["state"])
