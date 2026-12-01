"""זיהוי הכרטיס והכתובת של השרת מ-`ip -json addr` (#514, #1074).

הועבר כמות שהוא מ-`server/main.py` (#2594, פיצול הדרגתי, בלי שינוי
התנהגות). `main` ממשיך לחשוף את אותם שמות (`_interface_for`,
`_address_for_interface`, `InterfaceDetectionError`), כי טסטים מחליפים
אותם שם והפונקציה `main()` קוראת להם דרך המרחב שלו.
"""

from __future__ import annotations

import json
import socket
import subprocess
import urllib.parse


class InterfaceDetectionError(RuntimeError):
    """`ip` קיים ורץ, אבל אף כרטיס אינו נושא את כתובת ה-server-url — או
    שהבדיקה עצמה נשברה. זהו שרת לינוקס אמיתי שהשידור שלו ייצא לכרטיס הלא
    נכון, ולכן עדיף להיכשל בגלוי מלשדר לרשת הרגילה (#514, #19)."""


def ip_nics() -> list | None:
    """כרטיסים מ-`ip -json addr`. None רק כשאין `ip` (תחנת פיתוח)."""
    try:
        out = subprocess.run(
            ["ip", "-json", "addr"], capture_output=True, text=True,
            check=True, stdin=subprocess.DEVNULL,
        ).stdout
    except FileNotFoundError:
        return None            # אין `ip` — לא לינוקס (תחנת פיתוח)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise InterfaceDetectionError(f"'ip -json addr' נכשל: {exc}") from exc
    try:
        return json.loads(out)
    except json.JSONDecodeError as exc:
        raise InterfaceDetectionError(f"פלט 'ip -json addr' אינו JSON: {exc}") from exc


def interface_for(server_url: str) -> str | None:
    """הכרטיס שנושא את כתובת ה-server-url — הוא ממשק וילן ההפצה.

    השידור (`chunkcast send`) חייב לצאת דווקא ממנו: בלי כרטיס מפורש המולטיקאסט
    יוצא לפי ברירת המחדל של הניתוב, וברשת עם שני כרטיסים זה ה-LAN —
    השידור לא פוגש אף מקבל ונכשל, וגרוע מזה, הוא מדבר ברשת הרגילה (#19).

    מחזיר `None` **רק** כשאין `ip` כלל — תחנת פיתוח (לא לינוקס), שם
    השידור ממילא מזויף. `ip` שקיים ונכשל, או שרץ ולא מצא התאמה, הם שרת
    אמיתי במצב שגוי — ומעלים `InterfaceDetectionError` במקום `None` שקט
    (עיקרון 5: פעולה שלא הצליחה לבדוק נכשלת, לא מוותרת) (#514).
    """
    host = urllib.parse.urlsplit(server_url).hostname
    nics = ip_nics()
    if nics is None:
        return None
    # --server-url עם שם מארח (ולא IP) לא יתאים ל-addr.local לעולם —
    # פותרים אותו לכתובותיו לפני ההשוואה.
    candidates: set[str | None] = {host}
    try:
        candidates |= {str(info[4][0]) for info in socket.getaddrinfo(host, None)}
    except (socket.gaierror, OSError):
        pass  # שם המארח לא נפתר — נשארים עם השם עצמו בהשוואה
    for nic in nics:
        for addr in nic.get("addr_info") or []:
            if addr.get("local") in candidates:
                return nic.get("ifname")
    raise InterfaceDetectionError(
        f"אף כרטיס אינו נושא את {host} — השידור היה יוצא מהכרטיס הלא "
        f"נכון. העבר \u200e--interface\u200f במפורש.")


def address_for_interface(name: str) -> str | None:
    """IPv4 של הכרטיס — כתובת ה-bind של הסוכן/קיוסק (#1074).

    None רק כשאין `ip` (תחנת פיתוח). כרטיס שקיים בלי IPv4, או `ip`
    שנכשל — `InterfaceDetectionError`, לא נפילה ל-0.0.0.0 בשקט.
    """
    nics = ip_nics()
    if nics is None:
        return None
    for nic in nics:
        if nic.get("ifname") != name:
            continue
        for addr in nic.get("addr_info") or []:
            local = addr.get("local") or ""
            if local.count(".") == 3:
                return local
        raise InterfaceDetectionError(
            f"לכרטיס {name} אין כתובת IPv4 — הסוכן היה נקשר לכל הכרטיסים")
    raise InterfaceDetectionError(f"לא נמצא כרטיס בשם {name}")
