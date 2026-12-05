"""#2057 (Nadav 01/12, in v1, **off by default**): voluntary sharing of computer models and disk speeds.

Decision 23/10: the sending goes through GitHub and is done **by the administrator himself** -- a Discussion in the
public repository, signed in with his own account. There is no token in the product and **this module never opens a
connection**: it builds a text, and a link whose address carries that text. The administrator reads it, clicks, and
sends it from his browser. A server with no internet exports the same text as a file and uploads it from any other
computer. (`tests/test_model_share_2057.py` fails if this file imports anything that can open a socket.)

What the report holds -- a model and a rate, nothing else:

    {"schema": 1,
     "disks":     [{"model": "WDC WDS240G2G0A", "median_mbps": 410, "samples": 7}],
     "computers": ["OptiPlex 7090", ...],
     "omitted":   {"disks": 0, "computers": 0}}

No MAC address, no computer name, no IP, no disk serial. A model string that *looks like* one of those (an IP, a MAC,
or the name of a machine we know) is left out and counted in `omitted`, so a person who typed a hostname into a
DMI field does not leak it (principle 5: the check is positive -- a string is sent only when nothing matched).
The report is public (a public repository): the confirmation screen must say so.
"""

from __future__ import annotations

import json
import re
import statistics
from urllib.parse import quote, urlencode

SETTING = "share_models"
SCHEMA = 1
REPO = "NadavOked/ImageSrv"                  # the public repository (the private one is not visible to outsiders)
CATEGORY = "hardware-reports"                # the Discussions category "דיווחי חומרה"
TITLE = "Hardware report (models and disk speeds)"
MAX_MODEL = 80
#: browsers and GitHub cut long addresses; beyond this the link carries no text and the file is used instead.
MAX_URL = 7000

_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_MAC = re.compile(r"\b[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}\b|\b[0-9a-f]{12}\b", re.IGNORECASE)


def enabled(conn) -> bool:
    """Only the exact word `true`. Unset, or anything else, is off."""
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (SETTING,)).fetchone()
    return row is not None and row["value"] == "true"


def _known_names(conn) -> list[str]:
    """Words that identify *this* installation: computer names the operator chose, and descriptions."""
    out = [r["description"] for r in conn.execute("SELECT description FROM net_devices WHERE description != ''")]
    for r in conn.execute("SELECT hostnames_json FROM room_rounds WHERE hostnames_json IS NOT NULL"):
        try:
            names = json.loads(r["hostnames_json"])
        except ValueError:
            continue
        out += [v for v in (names.values() if isinstance(names, dict) else []) if isinstance(v, str)]
    return [n.strip().casefold() for n in out if len(n.strip()) >= 3]


def clean(model: object, names: list[str]) -> str | None:
    """The model text, or `None` when it must not be sent: not text, empty, too long, a control character, or it
    contains an IP, a MAC, a serial-looking 12-hex run, or the name of one of our machines."""
    if not isinstance(model, str):
        return None
    text = " ".join(model.split())
    if not text or len(text) > MAX_MODEL or any(ord(c) < 32 or ord(c) == 127 for c in text):
        return None
    if _IP.search(text) or _MAC.search(text):
        return None
    low = text.casefold()
    return None if any(n in low for n in names) else text


def report(conn) -> dict:
    """What would be sent. Reads the local database only."""
    from server.disks import model_slots
    names = _known_names(conn)
    by_model: dict[str, list[int]] = {}
    omitted_disks = 0
    for r in conn.execute("SELECT model, mbps FROM model_speeds"):
        model = clean(r["model"], names)
        if model is None:
            omitted_disks += 1
            continue
        by_model.setdefault(model, []).append(int(r["mbps"]))
    disks = [{"model": m, "median_mbps": int(statistics.median(v)), "samples": len(v)}
             for m, v in sorted(by_model.items())]
    computers, omitted_computers = set(), 0
    for model in model_slots.models_by_mac(conn).values():
        got = clean(model, names)
        if got is None:
            omitted_computers += 1
        else:
            computers.add(got)
    return {"schema": SCHEMA, "disks": disks, "computers": sorted(computers),
            "omitted": {"disks": omitted_disks, "computers": omitted_computers}}


def export_text(rep: dict) -> str:
    return json.dumps(rep, ensure_ascii=False, indent=2) + "\n"


def github_link(rep: dict) -> dict:
    """`{url, with_text}` -- a "new Discussion" address in the public repository with the report filled in.
    `with_text` is False when the report is too long for an address: the link then opens an empty form, and the
    administrator pastes the exported file."""
    body = "```json\n" + export_text(rep) + "```\n"
    base = f"https://github.com/{REPO}/discussions/new"
    full = f"{base}?{urlencode({'category': CATEGORY, 'title': TITLE, 'body': body}, quote_via=quote)}"
    if len(full) <= MAX_URL:
        return {"url": full, "with_text": True}
    return {"url": f"{base}?{urlencode({'category': CATEGORY, 'title': TITLE}, quote_via=quote)}", "with_text": False}
