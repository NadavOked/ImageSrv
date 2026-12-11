"""#3675, part 1 (group (ב) of #3653: "המשתמש מחליט"): every change of a setting the brain may not invent or change by itself is a
decision in `brain_decisions`: the value, who changed it, when.

**The settings** (the owner's product choices; the brain reads them as inputs and may suggest, never write): `hdd_support` (A6, L5),
`tail_shrink_enabled` (A13), `min_free_gb` (S46, A12 part 2) and the agent timings (S44: lost / idle / end / the two drawer waits).
`stream_engine` (S1) is not here: #3173 retired it, there is one engine and nothing to choose. **#3676 (S52):** `intersite_rate_cap_mbps`, the cap on a
transfer between servers, is the same kind of setting and is recorded the same way, under rule ``B3676``.

**What is recorded.** One row per changed key: rule ``B3675`` (catalog item), action ``SETTING_CHANGE``, verdict ``SET``, entity
``settings`` / the key, evidence ``key=``, ``old=`` (``default`` when the key had no row), ``new=``, ``by=``. A write that leaves the
stored value as it was is not a change and records nothing. The row is a fact about the user's decision, not a brain judgment: it is
written whatever `brain_veto_mode` says (`off` is the brain's own rules, and the console's `setting_change` journal line is not
gated by it either) and it is ``enforce`` -- the choice stands, nothing waits for a shadow proof.

**Never raises into the write of the setting:** a brain that fell is a log line (`memory.record` returns None), the setting is
already stored.

**Part 2: the brain suggests, the user decides** (Nadav 16/11: "המוח מציע, לא פוסל"; the adopt button is mockup m3675).
`suggest` writes one ``SETTING_SUGGEST`` row (``mode=shadow``, verdict ``SUGGEST``, entity ``settings`` / the key; evidence
``key=``, ``current=``, ``suggested=`` and the facts it stands on) and **never writes the setting**. One open row per key and value:
the same suggestion again is the same row. A setting that already has the suggested value is not suggested. **Adopting is an ordinary
write of the setting** (`POST /api/console/settings`, the button posts the suggested value): `record` sees that the new value is the
one an open suggestion asked for, notes ``adopts=<id>`` in the ``SETTING_CHANGE`` row and closes the suggestion; a different value
closes it too ("the user chose another value"). The first producer is `suggest_hdd`
(daily, `system/housekeeping.py`): ``hdd_support`` is off and the machines' hello lists rotational drives -- the brain says how many are
refused as targets; the other four settings have no evidence the brain reads yet, and there is no rule for them.
"""

from __future__ import annotations

from collections.abc import Mapping

import logging

from server.agent import timing as agent_timing
from server.brain import memory
from server.db import get_setting
from server.disks import hdd_policy
from server.interserver import transfer_cap

log = logging.getLogger("imagesrv.brain")

RULE = "B3675"
#: #3676 (group (ב), S52): the cap on a transfer between servers is the user's setting too (Nadav 16/10: the default is unlimited, the
#: value is his), so a change of it is the same kind of row, under its own rule so the history says which Issue the point belongs to.
RULE_3676 = "B3676"
ACTION = "SETTING_CHANGE"
VERDICT = "SET"
SUGGEST_ACTION, SUGGEST_VERDICT = "SETTING_SUGGEST", "SUGGEST"
#: part 4 ("התעלם", mockup m3675 window 2): the user answers a suggestion with "no". Both answers are rows: the adopt is `SETTING_CHANGE` with
#: ``adopts=``, the refusal is this one.
IGNORE_ACTION, IGNORE_VERDICT = "SETTING_IGNORE", "IGNORED"
#: the evidence keys of a suggestion (and of an ignore row) that are not "facts": the rest (`hdd_drives=`, `machines=`) is what the brain stood on.
_NOT_FACTS = ("key", "current", "suggested", "ignores", "by")
#: #3676 (S47): the orphan work areas the server sweeps by itself (Nadav 01/12: the automatic deletion stays) are a row too, so no deletion
#: of the server's own happens without a record in the channel.
SWEEP_ACTION, SWEEP_VERDICT = "WORK_AREA_SWEEP", "SWEPT"
SWEEP_IDS_SHOWN = 20
#: #3676 (S51): the daily retention purge of the server's tables (`housekeeping.purge_tables`; Nadav 18/10: automatic, 90 days, the journal a year) is
#: a row too, with how many rows left each table.
PURGE_ACTION, PURGE_VERDICT = "RETENTION_PURGE", "PURGED"
#: the five settings of #3675 (the agent timings are five keys, the other two one each); `minfree.SETTING` is `min_free_gb`.
KEYS_3676 = (transfer_cap.SETTING,)
KEYS = ("hdd_support", agent_timing.TAIL_SHRINK, "min_free_gb", *agent_timing.KEYS, *KEYS_3676)


def record(conn, before: Mapping[str, str | None], after: Mapping[str, str], who: str) -> list[int]:
    """The ids of the rows written for ``after`` (the validated body of the write) against ``before`` (the stored values read
    just before it, ``None`` = no row). Keys that are not user decisions of #3675, and keys whose value did not change, are skipped."""
    ids: list[int] = []
    for key in KEYS:
        if key not in after or before.get(key) == after[key]:
            continue
        old = before.get(key)
        asked = open_suggestions(conn, key)
        adopted = next((r for r in asked if _ev(r).get("suggested") == after[key]), None)
        row = memory.record(
            conn, mode="enforce", rule=RULE_3676 if key in KEYS_3676 else RULE, action=ACTION, verdict=VERDICT, entity=("settings", key),
            reason=f"{who} שינה את ההגדרה {key} מ-{'ברירת המחדל' if old is None else old} ל-{after[key]}"
                   + (" (אימץ את הצעת המוח)" if adopted else ""),
            evidence=(f"key={key}", f"old={'default' if old is None else old}", f"new={after[key]}", f"by={who}",
                      *((f"adopts={adopted['id']}",) if adopted else ())),
            outcome="ההגדרה נשמרה", orphans=False)
        if row is not None:
            ids.append(row)
        for r in asked:
            memory.resolve(conn, [r["id"]], f"{who} אימץ את ההצעה" if r is adopted
                           else f"{who} בחר ערך אחר: {after[key]}", matched=r is adopted)
    return ids


def latest(conn, key: str) -> str | None:
    """#3675: the value the user last set for ``key``, as the brain's decision history says it (the newest ``SETTING_CHANGE`` row's
    ``new=``). The brain's input for a setting it may not change. ``None`` = no row, or the history could not be read: never a guess."""
    try:
        rows = memory.decisions(conn, kind="settings", key=key, limit=50)
    except Exception:                       # noqa: BLE001 -- a brain that cannot read says so; the caller falls back to the stored setting
        log.exception("brain: the decision history of %s was not read", key)
        return None
    for r in rows:                          # newest first
        if r.get("action") == ACTION:
            new = _ev(r).get("new")
            if new is not None:
                return new
    return None


def record_sweep(conn, swept: list[str], freed_bytes: int, freed_human: str, stale_after_s: int) -> int | None:
    """#3676 (S47): one row for a sweep of orphan work areas that deleted something (`work_areas.sweep`): rule ``B3676``, action
    ``WORK_AREA_SWEEP``, verdict ``SWEPT``, entity ``server`` / ``work_areas``, evidence ``swept=`` (how many), ``freed_bytes=``,
    ``stale_after_s=`` (the owner's standing threshold: nothing was written under the area for that long) and ``ids=`` (the first
    `SWEEP_IDS_SHOWN`; the journal line ``work_area_swept`` has them all). Like `record` it is a fact about the owner's standing choice,
    written in every mode and ``enforce``. A sweep that deleted nothing records nothing. **Never raises into the sweep** (None: not written)."""
    if not swept:
        return None
    shown = swept[:SWEEP_IDS_SHOWN]
    return memory.record(
        conn, mode="enforce", rule=RULE_3676, action=SWEEP_ACTION, verdict=SWEEP_VERDICT, entity=("server", "work_areas"),
        reason=f"נמחקו {len(swept)} אזורי עבודה יתומים ({freed_human}): אף בייט לא נכתב תחתם {stale_after_s // 3600} שעות, "
               "לפי ההכרעה שהמחיקה האוטומטית נשארת",
        evidence=(f"swept={len(swept)}", f"freed_bytes={freed_bytes}", f"stale_after_s={stale_after_s}", f"ids={','.join(shown)}",
                  *((f"more={len(swept) - len(shown)}",) if len(swept) > len(shown) else ())),
        outcome=f"נמחקו {len(swept)}, התפנו {freed_human}", orphans=False)


def record_purge(conn, deleted: Mapping[str, int], retention_days: int, journal_days: int) -> int | None:
    """#3676 (S51): one row for a retention purge that deleted something (`housekeeping.purge_tables`): rule ``B3676``, action
    ``RETENTION_PURGE``, verdict ``PURGED``, entity ``server`` / ``retention``, evidence ``tables=`` (how many), ``rows=`` (in all),
    ``retention_days=``, ``journal_days=`` (the owner's standing rule) and ``<table>=<rows>`` for each table, sorted. ``deleted`` is the
    purge's own count (what the database says it removed). Like `record_sweep` it is a fact about the owner's standing choice, written
    in every mode and ``enforce``. A purge that deleted nothing records nothing. **Never raises into the purge** (None: not written)."""
    counts = {table: n for table, n in deleted.items() if n}
    if not counts:
        return None
    total = sum(counts.values())
    return memory.record(
        conn, mode="enforce", rule=RULE_3676, action=PURGE_ACTION, verdict=PURGE_VERDICT, entity=("server", "retention"),
        reason=f"נמחקו {total} שורות ב-{len(counts)} טבלאות לפי כללי השימור ({retention_days} יום; יומן {journal_days} יום), "
               "לפי ההכרעה שהניקוי האוטומטי נשאר",
        evidence=(f"tables={len(counts)}", f"rows={total}", f"retention_days={retention_days}", f"journal_days={journal_days}",
                  *(f"{table}={counts[table]}" for table in sorted(counts))),
        outcome=f"נמחקו {total} שורות ב-{len(counts)} טבלאות", orphans=False)


def _ev(row: dict) -> dict[str, str]:
    return dict(e.split("=", 1) for e in row.get("evidence", []) if isinstance(e, str) and "=" in e)


def open_suggestions(conn, key: str) -> list[dict]:
    """The suggestions of the brain for ``key`` nobody answered yet (no outcome), newest first. Not read = none."""
    try:
        rows = memory.decisions(conn, kind="settings", key=key, rule=RULE, limit=50)
    except Exception:                       # noqa: BLE001 -- the brain never stops the write of a setting
        log.exception("brain: the open suggestions for %s were not read", key)
        return []
    return [r for r in rows if r.get("action") == SUGGEST_ACTION and r.get("outcome") is None]


def _facts(row: dict) -> frozenset[str]:
    """What a suggestion stood on: its evidence without ``key=`` / ``current=`` / ``suggested=`` (and the ``ignores=`` / ``by=`` of an ignore row)."""
    return frozenset(e for e in row.get("evidence", []) if isinstance(e, str) and e.split("=", 1)[0] not in _NOT_FACTS)


def ignore(conn, suggestion_id: int, who: str) -> dict | None:
    """Part 4 (mockup m3675, window 2): "התעלם" -- the user does not want this suggestion. One ``SETTING_IGNORE`` row (enforce, verdict
    ``IGNORED``; the key, the value that was refused, ``ignores=<id>``, ``by=`` and **the facts the suggestion stood on**) and the
    suggestion is closed (``matched=False``: it was not adopted). `suggest` then does not make the same suggestion again **until the
    facts change** (`_ignored`). The setting itself is not touched. ``{key, value}``, or None when no open suggestion has that number
    (already answered, or never one): nothing is written then."""
    for key in KEYS:
        for row in open_suggestions(conn, key):
            if row["id"] != suggestion_id:
                continue
            value = _ev(row).get("suggested")
            memory.record(
                conn, mode="enforce", rule=RULE, action=IGNORE_ACTION, verdict=IGNORE_VERDICT, entity=("settings", key),
                reason=f"{who} התעלם מהצעת המוח להגדרה {key}: {value}",
                evidence=(f"key={key}", f"suggested={value}", f"ignores={suggestion_id}", f"by={who}", *sorted(_facts(row))),
                outcome="ההצעה נסגרה עד שהראיה תשתנה", orphans=False)
            memory.resolve(conn, [suggestion_id], f"{who} התעלם מההצעה", matched=False)
            return {"key": key, "value": value}
    return None


def _ignored(conn, key: str, value: str, facts: tuple[str, ...]) -> bool:
    """The newest answer of the user to a suggestion for ``key`` was "ignore" of this very value, on these very facts: the evidence
    has not changed, so it is not offered again. Not read = False (an offer is harmless; a suppression nobody can see is not)."""
    try:
        rows = memory.decisions(conn, kind="settings", key=key, rule=RULE, limit=50)
    except Exception:                       # noqa: BLE001 -- the brain never stops a round of housekeeping
        log.exception("brain: the ignored suggestions for %s were not read", key)
        return False
    last = next((r for r in rows if r.get("action") == IGNORE_ACTION), None)
    return last is not None and _ev(last).get("suggested") == value and _facts(last) == frozenset(facts)


def open_by_key(conn) -> dict[str, dict]:
    """Part 3 (the adopt button, mockup m3675): ``{key: {id, value, why}}`` of the newest open suggestion of each setting, for the
    settings page. A suggestion whose value the setting already has (it was written some other way) is not offered. Not read = none: the
    page then draws no suggestion, which is not a claim that the brain has nothing to say."""
    out: dict[str, dict] = {}
    for key in KEYS:
        for row in open_suggestions(conn, key)[:1]:
            value = _ev(row).get("suggested")
            if value is not None and get_setting(conn, key) != value:
                out[key] = {"id": row["id"], "value": value, "why": row.get("reason") or ""}
    return out


def suggest(conn, key: str, value: str, why: str, facts: tuple[str, ...] = ()) -> int | None:
    """One open ``SETTING_SUGGEST`` row (shadow) for ``key`` = ``value`` and its number; the same open suggestion is the same
    row. None: the key is not one of `KEYS`, the setting already has this value, the user ignored this very suggestion on these very
    facts (`ignore`), or the row was not written. **Never writes the
    setting** -- adopting is the user's write."""
    if key not in KEYS:
        return None
    current = get_setting(conn, key)
    if current == value:
        return None
    for row in open_suggestions(conn, key):
        if _ev(row).get("suggested") == value:
            return row["id"]
    if _ignored(conn, key, value, facts):
        return None
    return memory.record(
        conn, mode="shadow", rule=RULE, action=SUGGEST_ACTION, verdict=SUGGEST_VERDICT, entity=("settings", key),
        reason=why, evidence=(f"key={key}", f"current={'default' if current is None else current}", f"suggested={value}", *facts),
        orphans=False)


def suggest_hdd(conn) -> int | None:
    """``hdd_support`` is off and the machines' hello lists rotational drives: suggest turning it on, with the count of the drives
    that are refused as targets today. Nothing listed = no suggestion (not "no drives": an empty inventory says nothing)."""
    try:
        if hdd_policy.enabled(conn):
            return None
        drives = [(mac, d) for mac, d in hdd_policy._inventory(conn) if d.get("rotational") == 1]   # noqa: SLF001
    except Exception:                       # noqa: BLE001 -- a suggestion is never worth a failed housekeeping round
        log.exception("brain: the HDD suggestion was not computed")
        return None
    if not drives:
        return None
    machines = sorted({mac for mac, _d in drives})
    return suggest(conn, "hdd_support", "true",
                   f"{len(drives)} דיסקים מסתובבים ב-{len(machines)} מכונות נדחים כיעד כל עוד התמיכה ב-HDD כבויה",
                   (f"hdd_drives={len(drives)}", f"machines={len(machines)}"))


def suggest_all(conn) -> list[int]:
    """The daily round (`housekeeping.run`): every producer, the numbers of the rows. Never raises."""
    return [i for i in (suggest_hdd(conn),) if i is not None]
