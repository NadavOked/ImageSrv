"""#5597: a fixed address in `/etc/dnsmasq.d` for a REGISTERED machine is hidden by the known-macs hostsfile -- and nothing says so.

`dhcp.render_known_macs` writes every registered MAC as a hostsfile line with no address; dnsmasq answers a request from that line
and never offers the address of a `dhcp-host=<mac>,<ip>` line of the same MAC (`dhcp.hidden_fixed_addresses`). The machine gets an
address from the pool, in silence. This module is the hook `known_macs_hooks["shadowed"]` that the two writers of the file
(`app.create_runtime`'s start-up write, the console's `_sync_known_macs`) call after it, and that they journal.

It only says; it changes no file. Which way to fix it -- a fixed address kept with the machine in the console, or the console not
writing the line for a machine that has one -- is a design decision (an Issue of its own), not something to guess in a writer
that runs as root. What works today is `dhcp-range=tag:X,<ip>,<ip>,...` with `dhcp-mac=set:X,<mac>`, which the hostsfile does not hide.
"""
from __future__ import annotations

import logging
from pathlib import Path

from server.net import dhcp

log = logging.getLogger(__name__)

DNSMASQ_D = "/etc/dnsmasq.d"

#: what was already said, per process: the file is rewritten at every machine change, and a journal row per rewrite would be noise.
_told: set[tuple[str, str, str]] = set()


def forget() -> None:
    """Say everything again at the next check (tests; and a restart does it by itself)."""
    _told.clear()


def check(macs: list[str], conf_dir: str | Path = DNSMASQ_D) -> list[str]:
    """One Hebrew sentence for each registered MAC whose `dhcp-host=` address is hidden, that was not said yet in this process.

    A conf that could not be read is a sentence too ("not checked"), never an empty answer that reads as "nothing hidden" (principle 5);
    a directory that does not exist has no confs, so nothing there can hide anything."""
    root = Path(conf_dir)
    if not root.is_dir():
        return []
    try:
        files = sorted(p for p in root.iterdir() if p.name.endswith(".conf") and p.is_file())
    except OSError as exc:
        log.warning("known_shadow: %s could not be listed: %s", root, exc)
        sentence = _say(("*", str(root), "list"), f"לא ניתן היה לבדוק אם כתובת קבועה של מכונה רשומה מוסתרת: התיקייה {root} לא נקראה (#5597)")
        return [sentence] if sentence else []   # said before: nothing, not an empty journal row
    said: list[str] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            log.warning("known_shadow: %s could not be read: %s", path, exc)
            said.append(_say(("*", path.name, "read"), f"לא ניתן היה לבדוק אם כתובת קבועה של מכונה רשומה מוסתרת: הקובץ {path.name} לא נקרא (#5597)"))
            continue
        for mac, ip in dhcp.hidden_fixed_addresses(macs, text):
            said.append(_say((mac, path.name, ip),
                             f"{mac}: ב-{path.name} יש dhcp-host עם כתובת קבועה {ip}, ורשימת המכונות הרשומות (known-macs) מסתירה אותה — "
                             f"המכונה תקבל כתובת מהמאגר. כתובת קבועה למכונה רשומה: dhcp-range בן כתובת אחת עם תג ו-dhcp-mac, לא dhcp-host (#5597)"))
    return [s for s in said if s]


def _say(key: tuple[str, str, str], sentence: str) -> str:
    if key in _told:
        return ""
    _told.add(key)
    log.warning("known_shadow: %s", sentence)
    return sentence
