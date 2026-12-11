"""#5027 (S of #3898): the network budget between the live waves -- a brain rule, **in shadow**.

With one wave the K7 budget (`budget.ceiling_bps`) is the wave's own. With two or more waves at once (`PARALLEL_ROUNDS`, off) the
ceiling is for all of them together: a wave that asks for the whole card while another one sends is a congested network
(`server-must-not-congest-network`). The rule gives every live wave a share and never lets the shares add up above the ceiling.

``split`` is max-min fairness (water-filling): the waves, from the one that asks for least, each get ``min(asked, what is left /
the waves not yet served)``; what a small wave does not use goes to the bigger ones. A wave whose ask is not known (``None``) asks
for "the rest" -- it is never counted as 0. Without a ceiling (``None``) nothing is split: ``NOT_MEASURED``, never "everyone gets
all of it".

The engine only **executes** (principle: the agent and the server execute, the brain decides). Until this rule is switched on
(`obey`, not wired: the same as `planes.obey`) it writes one row per wave to ``brain_decisions`` -- ``K-WAVESHARE`` /
``WAVE_SHARE``, entity ``("round", <the wave>)``, ``mode="shadow"`` -- and no command line changes. A switch of ``brain_veto_mode``
= ``off`` is not computed and not written. Once per wave: a wave that is noted again does not multiply its row.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from server.brain import memory

log = logging.getLogger("imagesrv.brain")

RULE = "K-WAVESHARE"
ACTION = "WAVE_SHARE"
POINT = "5027"
RULE_VERSION = 1
OFF = "off"
ALONE, SPLIT, CUT, NOT_MEASURED = "ALONE", "SPLIT", "CUT", "NOT_MEASURED"
OUTCOME = "צל: רק נרשם, קצב הגל לא שונה"


@dataclass(frozen=True)
class Share:
    session_id: str
    asked_bps: int | None
    share_bps: int | None


@dataclass(frozen=True)
class Split:
    verdict: str
    ceiling_bps: int | None
    shares: tuple[Share, ...]
    reason: str


def _count(value) -> int | None:
    """A positive whole number of bits per second, else None (not measured -- not 0)."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def split(ceiling_bps, asked: dict[str, int | None]) -> Split:
    """The shares of the live waves out of the one ceiling. ``asked``: wave -> what it asks of the stream (None = not known)."""
    ceiling = _count(ceiling_bps)
    waves = sorted(asked)
    if not waves:
        return Split(NOT_MEASURED, ceiling, (), "אין גל חי")
    if ceiling is None:
        return Split(NOT_MEASURED, None, tuple(Share(w, _count(asked[w]), None) for w in waves),
                     "תקרת הרשת אינה ידועה: אין מה לחלק (לא 'לכל גל כל התקרה')")
    if len(waves) == 1:
        got = _count(asked[waves[0]])
        return Split(ALONE, ceiling, (Share(waves[0], got, ceiling if got is None else min(got, ceiling)),),
                     "גל אחד: התקציב כולו שלו")
    # the waves that ask for least first; a wave whose ask is not known asks for what is left, so it goes last
    order = sorted(waves, key=lambda w: (_count(asked[w]) is None, _count(asked[w]) or 0, w))
    left, shares = ceiling, {}
    for n, wave in enumerate(order):
        fair = left // (len(order) - n)
        want = _count(asked[wave])
        shares[wave] = fair if want is None else min(want, fair)
        left -= shares[wave]
    cut = [w for w in waves if (ask := _count(asked[w])) is not None and shares[w] < ask]
    return Split(CUT if cut else SPLIT, ceiling, tuple(Share(w, _count(asked[w]), shares[w]) for w in waves),
                 (f"{len(waves)} גלים חיים חולקים תקרה של {ceiling // 1000} kbps; " +
                  (f"נחתך הקצב המבוקש של {', '.join(cut)}" if cut else "כל גל מקבל מה שביקש")))


def _mode(conn) -> str:
    from server.brain import veto
    return veto.mode(conn)


def note(conn, *, session_id: str, ceiling: Callable[[], int | None], asked: Callable[[], dict[str, int | None]],
         noted: set[str]) -> Split | None:
    """Once per wave, when it is about to send and another wave is alive: the split, written in shadow. Does not raise; nothing
    changes in the wave. ``None`` = nothing noted (one wave, off, already noted, or a read that failed -- the failure is in the log)."""
    if conn is None or session_id in noted:
        return None
    try:
        live = asked()
        if len(live) < 2 or session_id not in live:
            return None
        mode = _mode(conn)
        if mode == OFF:
            return None
        found = split(ceiling(), live)
        noted.add(session_id)
        mine = next(s for s in found.shares if s.session_id == session_id)
        evidence = (f"ceiling_bps={found.ceiling_bps}", f"waves={len(found.shares)}",
                    f"asked_bps={mine.asked_bps}", f"share_bps={mine.share_bps}",
                    *(f"{s.session_id}: asked={s.asked_bps} share={s.share_bps}" for s in found.shares))
        memory.record(conn, mode=mode, rule=RULE, point=POINT, round_id=session_id, entity=("round", session_id),
                      rule_version=RULE_VERSION, action=ACTION, verdict=found.verdict, reason=found.reason,
                      evidence=evidence, outcome=OUTCOME)
        return found
    except Exception:  # noqa: BLE001 -- a shadow note never reaches the wave
        log.exception("brain: the wave share of %s was not noted", session_id)
        return None
