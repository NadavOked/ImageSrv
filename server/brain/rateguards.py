"""#3977 (slice 2): the two inputs of the wave rate (K8) that are not yet read -- timeouts per GB and the rcvbuf guard.

The removed sender (#3173) lowered its rate by how many timeouts a gigabyte of stream cost, and it did not climb into
receivers whose socket buffer the kernel had cut. The chunk engine has the raw material and nobody reads it for the rate:
``repair_rounds`` (a repair round is what a timeout of a pass became) and ``udp_drops.rcvbuf_bytes`` / ``rcvbuf_asked``.

**Slice 2 only records.** At the end of a wave (`chunk_rate.record`) each verdict is a row of K8 in `brain_decisions`
with ``mode=shadow``: what the brain WOULD say about the wave that ended. These rows move no rate. Nadav 21/11: "צל 3 פעמים
ואז בלי צל פעם אחת ולבדוק עם Jev" -- the wave that moves the rate is slice 3 (16/12, after the shadow rounds): `holds` is read by
`chunk_rate._inputs`, which holds the next wave's climb at the rate the last one went out at, **only** with `brain_rate_inputs=enforce`
(the default is ``shadow``: the same verdicts as rows, and the rate is the AIMD's).
``brain_veto_mode=off`` = nothing is read or written.

1. ``WAVE_TIMEOUTS`` (`timeouts_verdict`, pure): `repair_rounds` over the GB of the stream (`stream_zbytes`). ``HOLD``: over
   `REPAIR_ROUNDS_PER_GB_MAX` -- the wave pays for its rate in repair rounds, and the next wave should not climb.
   ``OK``. ``UNDECIDED``: a field that was not measured, or a stream under `MIN_STREAM_GB` (one round in 3GB is not a rate).
2. ``WAVE_RCVBUF`` (`rcvbuf_verdict`, pure; `grants_of` reads): each cloner of the wave asked the kernel for a buffer and was
   given one (`rcvbuf_bytes`, `rcvbuf_asked`; the code's 16MB when the report does not say, like B59). ``rcvbuf_bytes`` is what
   `getsockopt` read back, which the kernel doubles (socket(7)): the grant is half of it (`rxlimit.granted`, #5588; the stored value is
   as it came). ``GUARD``: some cloner was given less than `GRANT_MIN_RATIO` of what it asked -- a climb into it is a climb into a buffer that overflows.
   ``OK``: every cloner got what it asked. ``UNDECIDED``: a cloner did not report, or nobody did (principle 5: not "OK").

**Not measured is no decision.** Both thresholds are opening constants of the code, NOT settings (Nadav 14/11), each with a
row in `catalog.toml` (``source=estimate``): none was measured on the chunk engine, and the metal calibrates them.
Nothing here raises into a wave.
"""

from __future__ import annotations

import json
import logging
from typing import TypeGuard

from server.brain import memory, rxlimit, veto

log = logging.getLogger("imagesrv.brain")

RULE = "K8"                             # `chunk_rate.RULE`: the rate of a wave
TIMEOUTS_ACTION, RCVBUF_ACTION = "WAVE_TIMEOUTS", "WAVE_RCVBUF"
HOLD, GUARD, OK, UNDECIDED = "HOLD", "GUARD", "OK", "UNDECIDED"

#: repair rounds per GB of stream above which the wave is "paying for its rate". An estimate: nothing measured it on the
#: chunk engine (a wave of ~20GB with 5 rounds is 0.25). Calibrated on metal.
REPAIR_ROUNDS_PER_GB_MAX = 0.25
#: under this many GB of stream the ratio is noise: one round in a small wave says nothing about the rate. An estimate.
MIN_STREAM_GB = 2.0
#: a cloner given less than this share of the buffer it asked for is short. 1.0 = any cut at all, which is what B59 calls
#: `RX_DROPS` ("the kernel cut the receive buffer"); an estimate until a metal round shows the cut that costs loss.
GRANT_MIN_RATIO = 1.0
GB = 1 << 30


def _count(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def timeouts_verdict(repair_rounds: object, stream_zbytes: object, max_per_gb: float = REPAIR_ROUNDS_PER_GB_MAX,
                     min_gb: float = MIN_STREAM_GB) -> dict:
    """The timeouts of a wave -> `{"verdict", "why", "per_gb", "repair_rounds", "stream_gb"}`. Pure. A wave that measured
    nothing is ``UNDECIDED`` (never ``OK``)."""
    answer: dict = {"verdict": UNDECIDED, "why": "not_measured", "per_gb": None, "repair_rounds": None, "stream_gb": None}
    if not _count(repair_rounds) or not _count(stream_zbytes) or stream_zbytes <= 0:
        return answer
    gb = stream_zbytes / GB
    answer = {**answer, "repair_rounds": repair_rounds, "stream_gb": round(gb, 2)}
    if gb < min_gb:
        return {**answer, "why": "stream_too_small"}
    per_gb = repair_rounds / gb
    answer["per_gb"] = round(per_gb, 3)
    if per_gb > max_per_gb:
        return {**answer, "verdict": HOLD, "why": "repair_rounds_per_gb"}
    return {**answer, "verdict": OK, "why": "within_limit"}


def grants_of(conn, session_id: str) -> dict[str, tuple[int, int | None]] | None:
    """{mac: (asked, given)} of the cloners of a wave, from `session_members.udp_drops_json`. ``given`` is None when the
    cloner did not say (an old agent). None = the members were not read, or the wave has none -- not "nobody was cut"."""
    try:
        rows = conn.execute("SELECT mac, udp_drops_json FROM session_members WHERE session_id = ?", (session_id,)).fetchall()
    except Exception:                       # noqa: BLE001 -- a sense that fell is "not read"
        log.exception("brain: the receive buffers of %s were not read", session_id)
        return None
    out: dict[str, tuple[int, int | None]] = {}
    for mac, raw in rows:
        try:
            got = json.loads(raw) if raw else None
        except (TypeError, ValueError):
            got = None
        got = got if isinstance(got, dict) else {}
        asked = got["rcvbuf_asked"] if _count(got.get("rcvbuf_asked")) else rxlimit.DEFAULT_ASK
        out[mac] = (asked, got["rcvbuf_bytes"] if _count(got.get("rcvbuf_bytes")) else None)
    return out or None


def rcvbuf_verdict(grants: dict[str, tuple[int, int | None]] | None, min_ratio: float = GRANT_MIN_RATIO) -> dict:
    """The receive buffers of a wave -> `{"verdict", "why", "short", "cloners"}`. Pure. ``GUARD``: `short` lists the cloners
    given under `min_ratio` of what they asked. A cloner that did not report makes the answer ``UNDECIDED`` unless another
    one was short already (a short buffer stands whatever the others said)."""
    grants = grants or {}
    cloners = {mac: {"asked": asked, "given": given} for mac, (asked, given) in sorted(grants.items())}
    answer: dict = {"verdict": UNDECIDED, "why": "not_measured", "short": [], "cloners": cloners}
    if not cloners:
        return answer
    short = [mac for mac, (asked, given) in sorted(grants.items()) if given is not None and rxlimit.granted(given) < asked * min_ratio]
    unread = [mac for mac, (_asked, given) in grants.items() if given is None]
    if short:
        return {**answer, "verdict": GUARD, "why": "kernel_cut_the_buffer", "short": short}
    if unread:
        return {**answer, "why": "cloner_did_not_report"}
    return {**answer, "verdict": OK, "why": "every_cloner_got_what_it_asked"}


def holds(conn, last: dict | None, macs) -> list[dict]:
    """#3977 (slice 3): what the wave `last` -- the newest wave that taught, with its `session_id` and its sample -- says to the
    wave that follows it: the guards that say **do not climb**, as `[{"action", "verdict", ...the verdict's own fields}]`. Pure
    reading; `chunk_rate._inputs` decides what to do with it (hold at the rate `last` went out at, in ``enforce`` only).

    ``WAVE_TIMEOUTS`` stands for the whole wave (``HOLD``). ``WAVE_RCVBUF`` stands only when a cloner that was short in `last` is one
    of `macs`: the climb is into *its* buffer. Not measured (``UNDECIDED``) is no hold (principle 5: it is not a measurement that
    the climb is safe either, which is why the rows say "not decided" and the rate stays the AIMD's)."""
    if not isinstance(last, dict) or not last.get("session_id"):
        return []
    out = []
    t = timeouts_verdict(last.get("repair_rounds"), last.get("stream_zbytes"))
    if t["verdict"] == HOLD:
        out.append({"action": TIMEOUTS_ACTION, **t})
    r = rcvbuf_verdict(grants_of(conn, last["session_id"]))
    short = [mac for mac in r["short"] if mac in macs]
    if r["verdict"] == GUARD and short:
        out.append({"action": RCVBUF_ACTION, **{**r, "short": short}})
    return out


def note(conn, session_id: str, sample: dict) -> list[int | None]:
    """The two rows of the wave that ended (`chunk_rate.record`), both shadow. Returns the row numbers. Never raises;
    `brain_veto_mode=off` writes nothing."""
    try:
        if veto.mode(conn) == veto.OFF:
            return []
        out = []
        t = timeouts_verdict(sample.get("repair_rounds"), sample.get("stream_zbytes"))
        say = {HOLD: f"{t['repair_rounds']} סבבי השלמה על {t['stream_gb']}GB ({t['per_gb']} לכל GB, מעל {REPAIR_ROUNDS_PER_GB_MAX}): הגל הבא לא היה מטפס",
               OK: f"{t['repair_rounds']} סבבי השלמה על {t['stream_gb']}GB: בתוך הגבול"}.get(
                   t["verdict"], f"לא הוכרע ({t['why']}): הקצב לא מושפע")
        out.append(memory.record(conn, mode="shadow", rule=RULE, point="#3977", action=TIMEOUTS_ACTION, verdict=t["verdict"],
                                 reason=say, evidence=[t], round_id=session_id, entity=("round", session_id),
                                 outcome="shadow"))
        r = rcvbuf_verdict(grants_of(conn, session_id))
        say = {GUARD: f"הקרנל נתן פחות ממה שביקשו: {', '.join(r['short'])} -- הגל הבא לא היה מטפס אליהם",
               OK: "כל משכפל קיבל את חוצץ הקבלה שביקש"}.get(r["verdict"], f"לא הוכרע ({r['why']}): הקצב לא מושפע")
        out.append(memory.record(conn, mode="shadow", rule=RULE, point="#3977", action=RCVBUF_ACTION, verdict=r["verdict"],
                                 reason=say, evidence=[r], round_id=session_id, entity=("round", session_id),
                                 outcome="shadow"))
        return out
    except Exception:                       # noqa: BLE001 -- the brain never stops a wave
        log.exception("brain: the timeouts and receive buffers of %s were not recorded", session_id)
        return []
