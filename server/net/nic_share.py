"""#389: אחסון ברשת (NFS/SMB/iSCSI) ורשת ההפצה על אותו כרטיס — שורת בריאות.

נדב, 05/09: לשרת יהיו חיבורי אחסון נפרדים מהחיבורים לווילן. במולטיקאסט אין
בקרת זרימה: מגירה שלא בלעה בזמן **נושרת**, ולכן תחרות של תעבורת אחסון על
כרטיס ההפצה היא כיתה שנופלת, לא "קצת יותר איטי". השרת בודק בעצמו דרך איזה
כרטיס הוא מגיע לכל אחסון מרוחק (`ip route get`), ומתריע כשזה כרטיס ההפצה.
עיקרון 5: כתובת שלא נקראה היא "לא נבדק", לא "תקין".
"""
from __future__ import annotations

import json
import socket
import subprocess
from collections.abc import Callable

from server.system.health_rows import check

ROW_ID = "storage_nic"
LABEL = "אחסון ורשת ההפצה על כרטיסים נפרדים"
_PARAM = {"nfs": "server", "smb": "server", "iscsi": "portal"}


def _host_of(value: str) -> str:
    """`host`, `host:port`, `[v6]:port` — רק המארח."""
    value = value.strip()
    if value.startswith("["):
        return value[1:value.index("]")] if "]" in value else value[1:]
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def endpoints(conn) -> list[tuple[str, str]]:
    """(שם המיקום, מארח) לכל מיקום אחסון מרוחק. תיקייה מקומית אינה ברשת."""
    found = []
    for row in conn.execute("SELECT name, type, params_json FROM storage_locations "
                            "WHERE type IN ('nfs', 'smb', 'iscsi') ORDER BY name"):
        try:
            host = _host_of(str(json.loads(row["params_json"]).get(_PARAM[row["type"]]) or ""))
        except (ValueError, AttributeError):
            host = ""
        found.append((row["name"], host))
    return found


def egress_interface(host: str) -> str | None:
    """הכרטיס שדרכו השרת מגיע ל-`host`, או `None` כשלא נקרא."""
    try:
        address = str(socket.getaddrinfo(host, None)[0][4][0])
        done = subprocess.run(["ip", "-j", "route", "get", address], capture_output=True,
                              text=True, timeout=5, check=False, stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            return None
        dev = json.loads(done.stdout)[0].get("dev")
    except (OSError, ValueError, IndexError, KeyError, subprocess.SubprocessError):
        return None
    return dev if isinstance(dev, str) and dev else None


def health_row(conn, deploy_interface: str | None,
               egress: Callable[[str], str | None] = egress_interface) -> dict | None:
    """שורת הבריאות, או `None` כשאין אחסון מרוחק (אין מה לבדוק)."""
    found = endpoints(conn)
    if not found:
        return None
    if not deploy_interface:
        return check(ROW_ID, LABEL, "unknown", "כרטיס ההפצה לא ידוע — לא נבדק")
    shared, unread = [], []
    for name, host in found:
        nic = egress(host) if host else None
        if nic is None:
            unread.append(name)
        elif nic == deploy_interface:
            shared.append(name)
    if shared:
        return check(ROW_ID, LABEL, "warn",
                     f"האחסון {', '.join(shared)} יוצא מכרטיס ההפצה ({deploy_interface}). "
                     "במולטיקאסט אין בקרת זרימה, ותחרות על הכרטיס מפילה מגירות. "
                     "יש לחבר את האחסון לכרטיס נפרד (שני מתאמים על שני VLANים)")
    if unread:
        return check(ROW_ID, LABEL, "unknown",
                     f"לא נקרא דרך איזה כרטיס מגיעים אל {', '.join(unread)} — לא נבדק")
    return check(ROW_ID, LABEL, "ok", f"האחסון אינו על כרטיס ההפצה ({deploy_interface})")
