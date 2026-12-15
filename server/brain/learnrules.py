"""#3667 (S40): the thresholds of the learning checks are the brain's; `server/learn/` asks and executes.

Until #3667 six modules of `server/learn/` each carried a number and decided with it: a boot step that took `FACTOR` times its
baseline (`boot.py`, LR15), a loss that jumped `JUMP` times its baseline or went over `NET_JUMP_PERMILLE` (`netloss.py`, LR16),
a disk below `SLOW_RATIO` of its model (`models.py`, LR7), a library disk busy and slow (`server_io.py`, LR20) or saturated
(`server_cap.py`), and a wiring advice that needs `MIN_MACHINES` machines and `MIN_WAVES` waves (`wiring.py`, LR9). The numbers and
the comparisons live here now; the learners still compute the baselines (they read the tables) and still act (journal line,
health row), and keep exporting the same names for the console and the tests. Nothing the operator sees changes: same lines,
same thresholds. Every number is an opening value (`source = estimate` or `unknown` in the catalog, items LR7, LR9, LR15, LR16,
LR20, T46, T47): the brain may calibrate it from its memory later (Nadav 14/11: technical thresholds are not settings).

Each action that ran leaves a shadow row in `brain_decisions` (``outcome`` = "the existing code acted"): a slow boot step (LR15)
and a wave the library disk held back (LR20). `brain_veto_mode=off` switches only the row off. Decisions that only fill a screen
(a model's orange, the wiring advice, the cap) leave no row of their own: the wiring advice is already noted by the room
(`room_brain_notes`), and the cap by K8 (`WAVE_SERVER_CAP`).

This module imports nothing from `server/learn/`, and `memory`/`veto` only when a row is written: the learners import it at load.
"""

from __future__ import annotations

import logging

log = logging.getLogger("imagesrv.brain")

#: LR15: a boot step is slow at this many times its baseline, **and** at least this many seconds above it (most steps are a
#: fraction of a second, and there "twice" is the network's noise; 3 s is under a third of the 10.7 s of `_PSL`).
BOOT_FACTOR = 2
BOOT_MIN_DELTA_S = 3.0
#: LR16: a chunk wave's loss per GB is a jump at this many times its baseline, and only above the floor (one abandoned chunk per
#: GB; without it a zero baseline turns one chunk into a jump).
NET_JUMP = 3
CHUNK_FLOOR_PER_GB = 1.0
#: LR16 (#3164): a wave with a net gap is a jump only over this many chunks per mille not delivered in the first pass.
NET_JUMP_PERMILLE = 500
#: LR7: a disk is orange below this part of its model's base (the agent's red, #1366, is half the median of the other drawers).
MODEL_SLOW_RATIO = 0.7
#: LR20 (#3365): the library disk is the bottleneck when it was busy this part of the time **and** a request took this long.
SERVER_DISK_UTIL = 0.20
SERVER_DISK_AWAIT_MS = 10.0
#: (#3525): saturated -- its `read_mbps` is what it gives, not what was asked of it.
SATURATED_UTIL = 0.90
#: LR9: a wiring advice needs at least this many machines of the model and this many waves.
WIRING_MIN_MACHINES = 2
WIRING_MIN_WAVES = 5

RULE_BOOT, BOOT_SLOW = "LR15", "BOOT_STEP_SLOW"
RULE_DISK, DISK_BOUND = "LR20", "SERVER_DISK_BOUND"


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def boot_slow(seconds: float, baseline: float) -> bool:
    """LR15: the step took `BOOT_FACTOR` times its baseline, and `BOOT_MIN_DELTA_S` seconds more."""
    return seconds >= BOOT_FACTOR * baseline and seconds - baseline >= BOOT_MIN_DELTA_S


def net_jumped(loss: float, baseline: float) -> bool:
    """LR16: the wave's loss per GB against the median of the waves before it, in the same conditions."""
    return loss >= NET_JUMP * baseline and loss > CHUNK_FLOOR_PER_GB


def first_pass_jumped(permille: object) -> bool:
    """LR16: a wave with a net gap. Not measured (`None`) is never a jump (principle 5)."""
    return permille is not None and permille > NET_JUMP_PERMILLE      # type: ignore[operator]


def model_slow(mbps: float, median: float) -> bool:
    """LR7."""
    return mbps < MODEL_SLOW_RATIO * median


def disk_bound(util: float | None, await_ms: float | None) -> bool:
    """LR20: both counters were read and both are over their thresholds; one missing is not "bound"."""
    return util is not None and await_ms is not None and util >= SERVER_DISK_UTIL and await_ms >= SERVER_DISK_AWAIT_MS


def disk_saturated(util: object) -> bool:
    """(#3525): positive evidence of saturation only -- a missing or non-numeric `util` is no evidence."""
    return _number(util) and util >= SATURATED_UTIL                   # type: ignore[operator]


def wiring_enough(machines: int, waves: int) -> bool:
    """LR9: enough of the model's machines and waves to advise on the cables."""
    return machines >= WIRING_MIN_MACHINES and waves >= WIRING_MIN_WAVES


def _note(conn, rule: str, action: str, verdict: str, reason: str, evidence: list, entity: tuple[str, str],
          round_id: str | None = None) -> int | None:
    from server.brain import memory, veto                              # noqa: PLC0415 -- see the module doc
    mode = veto.mode(conn)
    if mode == "off":
        return None
    return memory.record(conn, mode=mode, rule=rule, action=action, verdict=verdict, reason=f"{reason}. {veto.SHADOW_DONE_HE}",
                         evidence=evidence, entity=entity, round_id=round_id, outcome=veto.SHADOW_DONE_HE)


def note_boot_slow(conn, mac: str, step: str, seconds: float, baseline: float, samples: int) -> int | None:
    """Shadow row: the server wrote `boot_step_slow` to the journal."""
    try:
        return _note(conn, RULE_BOOT, BOOT_SLOW, "SLOW",
                     f"שלב האתחול {step} ארך {seconds:.1f} ש' מול בסיס {baseline:.1f} ש' (סף פי {BOOT_FACTOR} ועוד {BOOT_MIN_DELTA_S:g} ש')",
                     [f"step={step}", f"seconds={seconds:.1f}", f"baseline={baseline:.1f}", f"samples={samples}",
                      f"factor={BOOT_FACTOR}", f"min_delta_s={BOOT_MIN_DELTA_S:g}"], ("machine", mac))
    except Exception:                          # noqa: BLE001 -- the brain does not fail the boot trace
        log.exception("brain: the slow boot step of %s was not recorded", mac)
        return None


def note_disk_bound(conn, ref: str, util: float | None, await_ms: float | None, mbps: float | None) -> int | None:
    """Shadow row: the library disk held a wave back (`server_disk_slow` in the journal)."""
    try:
        return _note(conn, RULE_DISK, DISK_BOUND, "BOUND",
                     f"דיסק הספרייה עסוק {100 * (util or 0):.0f}% מהזמן, {await_ms or 0:.1f} מ\"ש לבקשה (סף {100 * SERVER_DISK_UTIL:.0f}% ו-{SERVER_DISK_AWAIT_MS:g} מ\"ש)",
                     [f"util={util}", f"await_ms={await_ms}", f"read_mbps={mbps}", f"util_threshold={SERVER_DISK_UTIL}",
                      f"await_threshold_ms={SERVER_DISK_AWAIT_MS:g}"], ("round", ref), round_id=ref)
    except Exception:                          # noqa: BLE001
        log.exception("brain: the library disk bound of %s was not recorded", ref)
        return None
