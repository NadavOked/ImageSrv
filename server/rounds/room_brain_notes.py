"""#3667 (Nadav 01/12, mock-up bundle B item 4): the brain's three lines under the room -- a cloner that does not wake, a jump
in packet loss, and a wiring recommendation.

Each line already exists as a *finding* of the brain's learning (`learn/wol.py`, `learn/netloss.py`, `learn/wiring.py`) and
reaches the health page; this puts the same findings, in the mock-up's words, where the operator is looking while the wave
runs. **The brain suggests, it does not disqualify** (Nadav 16/11): a line is a sentence with a colour, never a block, and a
person decides.

`view()` returns `[{kind, level, lead_he, text_he}]`: `level` is `warn` (orange) or `info` (light blue, the recommendation);
`lead_he` is the bold start of the sentence. No finding = no line -- and a finding that could not be read is no line either
(the learning modules log it, and the health page says "לא נבדק"): the room does not invent a problem and does not say "all well".

Nothing here decides anything: the thresholds are the learning modules' (`FAIL_STREAK`, `JUMP`, `MIN_WAVES`), where the brain's
catalog holds them.
"""

from __future__ import annotations

import logging
import time

from server.brain import wolrule
from server.db import SqlConnection
from server.learn import netloss, wiring
from server.learn import wol as learn_wol

log = logging.getLogger("imagesrv.room_brain_notes")


def _wol(conn: SqlConnection, macs: list[str], name_of) -> list[dict]:
    out = []
    for mac in macs:
        streak = learn_wol.stats(conn, mac)["streak"]
        if wolrule.no_wake(streak):
            out.append({"kind": "wol_no_wake", "level": "warn", "lead_he": f"{name_of(mac)} לא מתעורר.",
                        "text_he": f"ההפעלה מרחוק נשלחה שוב ושוב ואין תשובה ({streak} פעמים ברצף)."
                                   " בדקו חשמל וכבל רשת, או הדליקו אותו ביד."})
    return out


def _ratio_he(ratio: float) -> str:
    return str(round(ratio)) if ratio >= 10 else f"{ratio:.1f}".rstrip("0").rstrip(".")


def _loss(conn: SqlConnection) -> list[dict]:
    out = []
    for got in netloss.latest_jumps(conn):
        base = got.get("baseline")
        if got.get("basis") == "first_pass" or not base:
            permille = got.get("first_pass_permille")
            if permille is None:
                continue          # a jump with no figure to say: the health page has it, a line without a number would be a guess
            out.append({"kind": "net_loss_jump", "level": "warn", "lead_he": "איבוד חבילות ברשת קפץ.",
                        "text_he": f"בשידור הראשון לא הגיעו {permille:.0f}‰ מהחתיכות. בדקו כבל וסוויץ'."})
            continue
        out.append({"kind": "net_loss_jump", "level": "warn",
                    "lead_he": f"איבוד חבילות ברשת קפץ פי {_ratio_he(got['loss'] / base)}",
                    "text_he": f"לעומת הגלים הקודמים ({got['waves']} גלים באותם תנאים). בדקו כבל וסוויץ'."})
    return out


def _wiring(conn: SqlConnection, macs: list[str]) -> list[dict]:
    out, seen = [], set()
    for mac in macs:
        got = wiring.advice(conn, mac)
        model = got.get("model")
        if not got.get("enough") or model in seen or not (got.get("moves") or got.get("avoid")):
            continue          # no evidence, or nothing to do: not a line
        seen.add(model)
        out.append({"kind": "wiring", "level": "info", "lead_he": "המלצה:",
                    "text_he": f"הדגם {model}: " + " ".join(got.get("move_notes_he") or []) if got.get("moves")
                    else f"הדגם {model}: {got['text_he']}"})
    return out


# the room page asks every few seconds and the three sources read the learning tables: the answer is kept 30 s (per set of cloners)
_cache: dict = {"key": None, "at": 0.0, "lines": []}


def view(conn: SqlConnection, macs: list[str], name_of, cache_s: float = 30) -> list[dict]:
    """The lines for the cloners `macs` of the room; `name_of(mac)` is the operator's name of a machine (משכפל-N).
    Never raises: a source that fails is logged and its lines are missing, the others stay."""
    key = tuple(sorted(macs))
    now = time.monotonic()
    if cache_s > 0 and _cache["key"] == key and 0 <= now - _cache["at"] < cache_s:
        return list(_cache["lines"])
    out: list[dict] = []
    for label, make in (("wol", lambda: _wol(conn, macs, name_of)), ("loss", lambda: _loss(conn)),
                        ("wiring", lambda: _wiring(conn, macs))):
        try:
            out += make()
        except Exception:             # noqa: BLE001 -- the room page must open; "not read" is not a line
            log.exception("room brain notes (%s) failed", label)
    _cache.update(key=key, at=now, lines=out)
    return list(out)
