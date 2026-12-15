"""#5039: מה שמוחזק על הדיסק להחלפת פורט הקונסולה -- הפורט השמור, סמן ההחלפה הממתינה, ופירור ההחזרה.

שלושה קבצים בתיקיית המצב של #56 (`<data-dir>/netcfg`), כדי שיחידת ההחזרה העצמאית תקרא אותם בלי DB ובלי FastAPI:

* `console-port.json` -- הפורט ש**אושר**. השרת קורא אותו בעלייה; חסר או לא קריא = הפורט הידוע (ברירת המחדל / הדגל).
* `console-port-swap.json` -- ההחלפה הממתינה (`console_port_swap.to_json`). קיים רק בין "הפורט החדש נפתח" לבין אישור או החזרה.
* `console-port-swap.rollback.json` -- פירור שהיחידה משאירה כשהחזירה כשאיש לא הסתכל; השרת הופך אותו לשורת יומן בעלייה.

המודול הזה אינו מייבא FastAPI ואינו נוגע ב-DB.
"""

from __future__ import annotations

import json
from pathlib import Path

from server.core.atomicfile import write_atomic
from server.net import console_port_swap

PORT_NAME = "console-port.json"
SWAP_NAME = "console-port-swap.json"
CRUMB_NAME = "console-port-swap.rollback.json"
SCHEMA = 1


def read_port(state_dir: str | Path) -> int | None:
    """הפורט השמור, או `None` כשחסר או אינו קריא או אינו פורט. `None` אינו "אושר פורט אחר"."""
    try:
        data = json.loads((Path(state_dir) / PORT_NAME).read_text(encoding="utf-8"))
        port = data["port"]
        if data["schema"] != SCHEMA or isinstance(port, bool) or not isinstance(port, int) or not 0 < port < 65536:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return port


def write_port(state_dir: str | Path, port: int) -> str | None:
    return _write(Path(state_dir) / PORT_NAME, json.dumps({"schema": SCHEMA, "port": port}))


def read_swap(state_dir: str | Path) -> console_port_swap.Swap | None:
    try:
        text = (Path(state_dir) / SWAP_NAME).read_text(encoding="utf-8")
    except OSError:
        return None
    return console_port_swap.from_json(text)


def swap_exists(state_dir: str | Path) -> bool:
    return (Path(state_dir) / SWAP_NAME).exists()


def write_swap(state_dir: str | Path, swap: console_port_swap.Swap) -> str | None:
    return _write(Path(state_dir) / SWAP_NAME, console_port_swap.to_json(swap))


def clear_swap(state_dir: str | Path) -> bool:
    """הסמן נמחק? `False` = נשאר (או לא נקרא): הקורא אינו מדווח "הוחזר" על סמן שעדיין שם."""
    path = Path(state_dir) / SWAP_NAME
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return False
    return not path.exists()


def write_crumb(state_dir: str | Path, *, reason: str, old: int | None, new: int | None, note: str = "") -> str | None:
    return _write(Path(state_dir) / CRUMB_NAME,
                  json.dumps({"schema": SCHEMA, "reason": reason, "old": old, "new": new, "note": note}, ensure_ascii=False))


def take_crumb(state_dir: str | Path) -> dict | None:
    """הפירור ומחיקתו. פירור שלא נקרא נמחק גם הוא (אחרת היה חוזר בכל עלייה) ומוחזר כ-`{"reason": "unreadable"}`."""
    path = Path(state_dir) / CRUMB_NAME
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, ValueError):
        data = {"reason": "unreadable"}
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
    return data


def _write(path: Path, text: str) -> str | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text, mode=0o600)
    except OSError as exc:
        return f"לא ניתן לכתוב את {path}: {exc.strerror or exc}"
    return None
