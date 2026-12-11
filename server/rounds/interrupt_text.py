"""#2531: the texts and the setting name of the "round interrupted" question (``interrupt``, ``interrupt_ask``).

A leaf: imports nothing from ``server.rounds``. ``interrupt`` re-exports every name (``interrupt._name`` is the same object), and
``interrupt_ask`` reads them from here, so the channel question no longer imports ``interrupt``.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from server.db import SqlConnection

#: how many minutes an open question waits for its answer -- a console setting (Nadav 12/11); its twin is the `interrupt_ask_minutes` row of
#: `console.js`, `tests/test_interrupt_setting_2528.py` compares them.
SETTING = "interrupt_ask_minutes"


def _name(conn: SqlConnection, mac: str) -> str:
    row = conn.execute("SELECT suffix FROM machines WHERE mac = ?", (mac,)).fetchone()
    return row["suffix"] if row is not None and row["suffix"] else mac


def _what_he(who: list[dict]) -> str:
    """"המשכפל X כבה או אותחל באמצע הסבב" — ביחיד או ברבים."""
    names = ", ".join(m["name"] for m in who)
    return (f"המשכפל {names} כבה או אותחל באמצע הסבב" if len(who) == 1
            else f"המשכפלים {names} כבו או אותחלו באמצע הסבב")


def _left_he(count: int) -> str:
    return "דיסק אחד לא הושלם." if count == 1 else f"{count} דיסקים לא הושלמו."
