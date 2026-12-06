"""#2057 (Nadav 01/12): the server learns from other servers -- the **receiving** side of the community file.

"If the server can learn from other servers, that is the goal" (Nadav, 01/12). `server/system/model_share.py` builds the
report one administrator sends; a workflow in the public repository (`.github/workflows/community-hardware-models.yml`)
folds the reports into **one file**, `community/hardware-models.json`; this module reads that file into the server.

The file (`schema` 1) -- a disk model and what the servers measured on it, nothing else:

    {"schema": 1, "generated": "2026-12-01T03:00:00Z",
     "disks": [{"model": "WDC WDS240G2G0A", "median_mbps": 410, "servers": 5, "samples": 31}]}

`median_mbps` = the median of the per-server medians (every server counts once), `servers` = how many servers reported
the model, `samples` = all their measurements together. No other key is allowed: a key nobody planned for is how a
serial number gets in. A model text goes through **the same identity filter** as an outgoing report
(`model_share.clean`: IP, MAC, a 12-hex run, a control character, longer than 80): a file with one such string is
rejected whole, with the reason in Hebrew (principle 5: a file is taken only when every line of it passed).

Two ways in, and the server needs no internet for either: the administrator uploads the file from the console
(`POST /api/console/community-models`), or -- with the setting `learn_from_community` on, **off by default** -- the server
pulls it once a day (`community_pull.py`). A valid file replaces the whole table in one transaction; an invalid one
changes nothing. The data is **prior knowledge only** (`server/brain/community.py`): a local measurement of the same
model always wins.
"""

from __future__ import annotations

import json
from datetime import datetime

from server.db import SqlConnection, _write_lock, journal, now_iso, writing
from server.system import model_share

SETTING = "learn_from_community"
SCHEMA = 1
URL = f"https://raw.githubusercontent.com/{model_share.REPO}/main/community/hardware-models.json"
MAX_BYTES = 1_000_000
MAX_DISKS = 20_000
#: no disk writes faster than this on a college machine; a larger number is a typo or a lie, not a measurement.
MAX_MBPS = 10_000
MAX_COUNT = 10_000_000
_DISK_KEYS = frozenset({"model", "median_mbps", "servers", "samples"})
_TOP_KEYS = frozenset({"schema", "generated", "disks"})


class CommunityFileError(ValueError):
    """The file is not taken. `str()` is the reason, in Hebrew, for the administrator."""


def enabled(conn: SqlConnection) -> bool:
    """Only the exact word `true`. Unset, or anything else, is off."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
    return row is not None and row["value"] == "true"


def _count(value: object, low: int, high: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and low <= value <= high


def _generated(value: object) -> str:
    if not isinstance(value, str) or len(value) > 40:
        raise CommunityFileError("הקובץ לא תקין: generated חייב להיות תאריך ושעה בטקסט")
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise CommunityFileError("הקובץ לא תקין: generated אינו תאריך ושעה") from None
    return value


def _disk(entry: object, position: int) -> dict:
    where = f"דגם מספר {position + 1}"
    if not isinstance(entry, dict):
        raise CommunityFileError(f"הקובץ לא תקין: {where} אינו אובייקט")
    if set(entry) != _DISK_KEYS:
        extra, missing = sorted(set(entry) - _DISK_KEYS), sorted(_DISK_KEYS - set(entry))
        raise CommunityFileError(f"הקובץ לא תקין: {where}: " + (f"שדות לא מוכרים {extra}" if extra else f"חסרים שדות {missing}"))
    model = entry["model"]
    if not isinstance(model, str) or model_share.clean(model, []) != model:
        shown = model[:40] if isinstance(model, str) else type(model).__name__
        raise CommunityFileError(f"הקובץ נדחה: {where} נראה כמו זהות או אינו טקסט תקין ({shown!r})")
    if not _count(entry["median_mbps"], 1, MAX_MBPS):
        raise CommunityFileError(f"הקובץ לא תקין: {where}: median_mbps חייב להיות מספר שלם בין 1 ל-{MAX_MBPS}")
    if not _count(entry["servers"], 1, MAX_COUNT) or not _count(entry["samples"], 1, MAX_COUNT):
        raise CommunityFileError(f"הקובץ לא תקין: {where}: servers ו-samples חייבים להיות מספרים שלמים חיוביים")
    if entry["samples"] < entry["servers"]:
        raise CommunityFileError(f"הקובץ לא תקין: {where}: samples קטן מ-servers (כל שרת מדד לפחות פעם אחת)")
    return {k: entry[k] for k in ("model", "median_mbps", "servers", "samples")}


def parse(raw: bytes | str) -> dict:
    """The validated file, normalized -- or `CommunityFileError`. Never a half-read file."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise CommunityFileError(f"הקובץ גדול מדי ({len(raw)} בתים, התקרה {MAX_BYTES})")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise CommunityFileError("הקובץ אינו JSON תקין בקידוד UTF-8") from None
    if not isinstance(doc, dict):
        raise CommunityFileError("הקובץ לא תקין: השורש חייב להיות אובייקט")
    if doc.get("schema") != SCHEMA or isinstance(doc.get("schema"), bool):
        raise CommunityFileError(f"גרסת הסכמה {doc.get('schema')!r} אינה נתמכת (נתמכת: {SCHEMA})")
    if set(doc) != _TOP_KEYS:
        raise CommunityFileError(f"הקובץ לא תקין: שדות ברמה העליונה חייבים להיות {sorted(_TOP_KEYS)}")
    disks = doc["disks"]
    if not isinstance(disks, list) or len(disks) > MAX_DISKS:
        raise CommunityFileError(f"הקובץ לא תקין: disks חייב להיות רשימה של עד {MAX_DISKS} דגמים")
    rows = [_disk(e, i) for i, e in enumerate(disks)]
    if len({r["model"] for r in rows}) != len(rows):
        raise CommunityFileError("הקובץ לא תקין: אותו דגם מופיע יותר מפעם אחת")
    return {"schema": SCHEMA, "generated": _generated(doc["generated"]), "disks": rows}


def replace(conn: SqlConnection, doc: dict, via: str, user: str = "") -> int:
    """Whole-table replacement, one transaction: all of the file or none of it. Returns the number of models."""
    stamp = now_iso()
    with _write_lock, writing(conn):
        conn.execute("DELETE FROM community_models")
        conn.executemany(
            "INSERT INTO community_models (model, median_mbps, servers, samples, generated, loaded_at, via) VALUES (?,?,?,?,?,?,?)",
            [(d["model"], d["median_mbps"], d["servers"], d["samples"], doc["generated"], stamp, via) for d in doc["disks"]])
    journal(conn, "community_loaded", f"{via}: {len(doc['disks'])} דגמים, הקובץ מ-{doc['generated']}", user)
    return len(doc["disks"])


def load(conn: SqlConnection, raw: bytes | str, via: str, user: str = "") -> int:
    """Validate, then replace. A rejected file is journaled with its reason and leaves the table as it was."""
    try:
        doc = parse(raw)
    except CommunityFileError as exc:
        journal(conn, "community_rejected", f"{via}: {exc}", user)
        raise
    return replace(conn, doc, via, user)


def lookup(conn: SqlConnection, model: object) -> dict | None:
    """What the community says about one model, or `None` -- nothing loaded, or an unknown model."""
    if not isinstance(model, str) or not model:
        return None
    row = conn.execute("SELECT model, median_mbps, servers, samples, generated FROM community_models WHERE model = ?",
                       (model,)).fetchone()
    return dict(row) if row else None


def status(conn: SqlConnection) -> dict:
    """For the console: the setting, what is loaded, and how the **last pull** ended (`None` = never tried)."""
    head = conn.execute("SELECT COUNT(*) AS n, MAX(generated) AS generated, MAX(loaded_at) AS loaded_at, MAX(via) AS via"
                        " FROM community_models").fetchone()
    last = conn.execute("SELECT ts, event, detail FROM journal WHERE event IN ('community_pull_ok', 'community_pull_failed')"
                        " ORDER BY id DESC LIMIT 1").fetchone()
    return {"enabled": enabled(conn), "url": URL, "repo": model_share.REPO,
            "loaded": {"models": head["n"], "generated": head["generated"], "loaded_at": head["loaded_at"], "via": head["via"]},
            "last_pull": None if last is None else {"at": last["ts"], "ok": last["event"] == "community_pull_ok", "detail": last["detail"]}}
