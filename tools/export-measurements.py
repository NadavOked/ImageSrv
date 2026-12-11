#!/usr/bin/env python3
"""#2038: an anonymous export of the multicast measurements a server recorded.

  tools/export-measurements.py --db /var/lib/imagesrv/imagesrv.db --out measurements.csv

One row per closed multicast wave. Numbers only: which engine sent it, how many
machines and drawers, how long, the stream rate, lost blocks (the old sender) or
lost chunks and packets (the chunk engine), the per-drive write rates, what each
drawer of a chunk wave took from the first passes, the drive models (a product
name, not a unit) and the kernel's receive drops.

What it never writes: serial numbers (not even hashed), MAC and IP addresses,
host or station or user names, the college's name, image names, exact dates (the
month only). The wave is numbered 1..N by start time, not by its id.

The guard does not trust the column list: before writing, every cell is checked
for a MAC or an IPv4 address, and for any serial or MAC that this very database
knows. A hit stops the tool (exit 1) and writes nothing; so does a database it
could not read (exit 2). "Nothing exported" is never reported as success.

Publishing is not done here: Nadav sees the whole report first (#2038).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import statistics
import sys
from datetime import datetime
from pathlib import Path

COLUMNS = [
    "wave", "month", "engine", "machines", "drawers", "drawers_done", "drawers_failed",
    "duration_s", "sent_gb", "stream_mb_s", "loss_blocks", "chunks", "lost_chunks", "ended",
    "drive_mb_s_min", "drive_mb_s_median", "drive_mb_s_max", "drive_models",
    "receive_drops",
    "first_pass_s", "packets", "lost_packets",
    "drawer_pass_mb_s_min", "drawer_pass_mb_s_median", "drawer_pass_mb_s_max",
]

MAC = re.compile(r"(?i)\b[0-9a-f]{2}([:-])[0-9a-f]{2}(?:\1[0-9a-f]{2}){4}\b")
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
MIN_ID = 4          # a known serial shorter than this would match anything


class Refused(Exception):
    pass


def _json(raw):
    try:
        return json.loads(raw) if raw else None
    except (TypeError, ValueError):
        return None


def _object(raw, column, wave):
    """The column's JSON object. {} = not measured (empty or unreadable JSON, as before).

    A JSON value of another type (a list, a number, a string) is not "not measured": it means this database was not
    written by this server, so the tool refuses by name instead of crashing on `.get` (#4611)."""
    value = _json(raw)
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise Refused(f"wave {wave}, column {column}: JSON that is not an object ({type(value).__name__})")
    return value


def _t(raw):
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None


def _count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _cell(value):
    return "" if value is None else value       # empty = not measured, which is not 0


def rows(conn: sqlite3.Connection) -> list[dict]:
    waves = conn.execute(
        "SELECT s.id, s.started_at, s.closed_at, w.stream, w.drops, w.delivered "
        "FROM sessions s JOIN wave_rates w ON w.session_id = s.id "
        "WHERE s.kind = 'multicast' AND s.state = 'closed' AND s.started_at IS NOT NULL "
        "ORDER BY s.started_at, s.id").fetchall()
    out = []
    for n, w in enumerate(waves, 1):
        stream = _object(w["stream"], "stream", n)
        delivered = _object(w["delivered"], "delivered", n)
        drops = _object(w["drops"], "drops", n)
        rates = [r["rate_bps"] / 1e6 for r in conn.execute(
            "SELECT rate_bps FROM drive_rates WHERE session_id = ?", (w["id"],))]
        models = sorted({r["model"] for r in conn.execute(
            "SELECT model FROM drive_rates WHERE session_id = ?", (w["id"],)) if r["model"]})
        start, end = _t(w["started_at"]), _t(w["closed_at"])
        counted = [d for d in delivered.values() if isinstance(d, dict)]
        drop_vals = [sum(v for k, v in d.items() if k in ("rcvbuf", "inerrors") and isinstance(v, int))
                     for d in drops.values() if isinstance(d, dict)]
        failed = [d.get("failed_drawers") for d in drops.values() if isinstance(d, dict)
                  and isinstance(d.get("failed_drawers"), int)]
        # #2038: the chunk engine keeps its numbers in stream["chunk"] (`chunk_rate.sample_of`), not in the old sender's keys:
        # `stream_zbytes` is what it put on the wire (the unit of `sent_bytes`), `sent_bps` is bits per second
        chunk = stream.get("chunk") if isinstance(stream.get("chunk"), dict) else {}
        sent = stream.get("sent_bytes") if stream.get("sent_bytes") is not None else _number(chunk.get("stream_zbytes"))
        bps = stream.get("stream_bps")
        if bps is None and _number(chunk.get("sent_bps")) is not None:
            bps = chunk["sent_bps"] / 8
        engine = "chunk" if chunk else "udpcast" if stream else None
        # #2038: what each drawer took from the first passes (`chunk.drives` = {mac: {serial: bytes}}, over `first_pass_s`):
        # the per-drawer rate of the waves that `drive_rates` has no row for. Only the numbers are read, never the keys.
        seconds = _number(chunk.get("first_pass_s"))
        drives = chunk.get("drives") if isinstance(chunk.get("drives"), dict) else {}
        pass_rates = [n / seconds / 1e6 for got in drives.values() if isinstance(got, dict)
                      for n in got.values() if _count(n)] if seconds else []
        out.append({
            "wave": n,
            "month": start.strftime("%Y-%m") if start else None,
            "engine": engine,
            "machines": conn.execute("SELECT COUNT(*) FROM session_members WHERE session_id = ?",
                                     (w["id"],)).fetchone()[0],
            "drawers": sum(d.get("drawers", 0) for d in counted) if counted else None,
            "drawers_done": sum(d.get("done", 0) for d in counted) if counted else None,
            "drawers_failed": sum(failed) if failed else None,
            "duration_s": round((end - start).total_seconds()) if start and end else None,
            "sent_gb": round(sent / 1e9, 2) if isinstance(sent, (int, float)) else None,
            "stream_mb_s": round(bps / 1e6, 1) if isinstance(bps, (int, float)) else None,
            "loss_blocks": stream.get("loss_blocks") if isinstance(stream.get("loss_blocks"), int) else None,
            "chunks": _count(chunk.get("chunks")),
            "lost_chunks": _count(chunk.get("lost_chunks")),
            "ended": stream.get("ended") if stream.get("ended") is not None else chunk.get("ended"),
            "drive_mb_s_min": round(min(rates), 1) if rates else None,
            "drive_mb_s_median": round(statistics.median(rates), 1) if rates else None,
            "drive_mb_s_max": round(max(rates), 1) if rates else None,
            "drive_models": ";".join(models) if models else None,
            "receive_drops": sum(drop_vals) if drop_vals else None,
            "first_pass_s": seconds if seconds else None,
            "packets": _count(chunk.get("packets")),
            "lost_packets": _count(chunk.get("lost_packets")),
            "drawer_pass_mb_s_min": round(min(pass_rates), 1) if pass_rates else None,
            "drawer_pass_mb_s_median": round(statistics.median(pass_rates), 1) if pass_rates else None,
            "drawer_pass_mb_s_max": round(max(pass_rates), 1) if pass_rates else None,
        })
    return out


def known_identifiers(conn: sqlite3.Connection) -> set[str]:
    """Everything this database could use to name a unit or a machine."""
    found: set[str] = set()
    for table, column in (("disk_inventory", "serial"), ("disk_inventory", "mac"), ("drive_rates", "serial"),
                          ("machines", "mac"), ("session_members", "mac")):
        try:
            found |= {str(r[0]).lower() for r in conn.execute(f"SELECT DISTINCT {column} FROM {table}")
                      if r[0] and len(str(r[0])) >= MIN_ID}
        except sqlite3.OperationalError:
            continue            # a table this server version does not have: nothing to learn from it
    return found


def check(data: list[dict], known: set[str]) -> None:
    for row in data:
        for column, value in row.items():
            text = str(_cell(value)).lower()
            if MAC.search(text) or IPV4.search(text):
                raise Refused(f"wave {row['wave']}, column {column}: looks like a MAC or an IP address")
            for ident in known:
                if ident in text:
                    raise Refused(f"wave {row['wave']}, column {column}: contains an identifier this database knows")


def export(db: Path, out: Path) -> int:
    try:
        conn = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        data = rows(conn)
        check(data, known_identifiers(conn))
    except sqlite3.Error as exc:
        print(f"cannot read {db}: {exc}", file=sys.stderr)
        return 2
    except Refused as exc:
        print(f"refused, nothing written: {exc}", file=sys.stderr)
        return 1
    if not data:
        print("refused, nothing written: no closed multicast wave with recorded rates in this database", file=sys.stderr)
        return 1
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows({k: _cell(v) for k, v in row.items()} for row in data)
    print(f"{len(data)} waves written to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Anonymous export of multicast measurements (#2038).")
    ap.add_argument("--db", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args(argv)
    if not args.db.is_file():
        print(f"no such database: {args.db}", file=sys.stderr)
        return 2
    return export(args.db, args.out)


if __name__ == "__main__":
    sys.exit(main())
