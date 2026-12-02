"""#2445 (שלב 1): הכללים לעריכת פורט הקונסולה (443) מהקונסולה -- **ההחלטה בלבד**, בלי החלפת מאזין.

הכרעת נדב 20/11 ב-#2445: "מסכים רק הקונסולה". שאר הפורטים קבועים (`server/core/ports.py`, #3871), והקונסולה היא היחידה שאינה
משרתת מכונות, ולכן פורט שמשתנה אצלה לא מנתק תחנות. הכללים שכבר נקבעו ב-Issue:

* לא באמצע סבב פעיל (סירוב מפורש, עם הסבר) -- תחנה שעלתה עם הכתובת הישנה לא נבדקה.
* לא פורט תפוס, ולא פורט מתחת ל-1024 שתפוס. **"לא הצלחנו לבדוק" הוא סירוב**, לא אישור (עיקרון 5).
* לא פורט שמתנגש בפורט אחר שלנו: כל הטווח `7700-7739` של `server/core/ports.py` (גם הפורטים השמורים), DHCP 67 ו-68, TFTP 69,
  NTP 123, ו-proxy 4011.

פונקציה טהורה: `in_use` מוזרק (ב-`probe_in_use` האמיתי: `bind` על כל הכתובות), כך שהכללים נבדקים בלי סוקט.
**לא כאן (נשאר ב-#2445):** ה-endpoint, פתיחת הפורט החדש לצד הישן וההחזרה האוטומטית אם לא מאשרים מהכתובת החדשה, חומת האש,
`imagesrv.server` בשורת הקרנל, ה-bootstrap וה-grub.cfg, המסך (דורש מוקאפ מאושר), ובדיקה על ברזל.
"""

from __future__ import annotations

import errno
import socket
from dataclasses import dataclass
from typing import Callable

from server.core import ports as product_ports

#: ה-`ports.py` של המוצר שומר את הטווח הזה לשירותים שלנו, כולל הפורטים השמורים (7715, 7716, 7719, 7730-7739).
PRODUCT_FIRST, PRODUCT_LAST = product_ports.INTERSERVER, 7739
#: פורטים של שירותים אחרים שרצים על המכונה הזו: DHCP (67, 68), TFTP, NTP ו-proxy-DHCP.
FOREIGN = {67: "DHCP", 68: "לקוח DHCP", 69: "TFTP", 123: "NTP", 4011: "proxy-DHCP"}
PRIVILEGED = 1024
IN_USE_ERRNOS = {errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", errno.EADDRINUSE)}


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str = ""      # בעברית, למפעיל; ריק כש-`ok`


def refuse(reason: str) -> Verdict:
    return Verdict(False, reason)


def check(port: object, *, current: int, round_active: bool,
          in_use: Callable[[int], bool | None]) -> Verdict:
    """האם מותר להחליף את פורט הקונסולה `current` ל-`port`. `in_use(p)`: True תפוס, False פנוי, None = לא הצלחנו לבדוק."""
    if isinstance(port, bool) or not isinstance(port, int):
        return refuse("הפורט חייב להיות מספר שלם")
    if not 1 <= port <= 65535:
        return refuse("הפורט חייב להיות בין 1 ל-65535")
    if port == current:
        return refuse("זה הפורט הנוכחי של הקונסולה")
    if round_active:
        return refuse("יש סבב פעיל: משנים את פורט הקונסולה רק כשאין סבב (תחנות שכבר עלו עם הכתובת הישנה לא נבדקו)")
    if PRODUCT_FIRST <= port <= PRODUCT_LAST:
        return refuse(f"הפורט {port} שמור לשירותי המוצר (הטווח {PRODUCT_FIRST}-{PRODUCT_LAST})")
    if port in FOREIGN:
        return refuse(f"הפורט {port} הוא של {FOREIGN[port]} במכונה הזו")
    busy = in_use(port)
    if busy is None:
        return refuse(f"לא הצלחנו לבדוק אם הפורט {port} פנוי, ולכן לא משנים")
    if busy:
        low = f" (פורט מתחת ל-{PRIVILEGED} שתפוס)" if port < PRIVILEGED else ""
        return refuse(f"הפורט {port} תפוס במכונה הזו{low}")
    return Verdict(True)


def probe_in_use(port: int) -> bool | None:
    """תפוס = `bind` נכשל עם "הכתובת בשימוש" על כל הכתובות; פנוי = `bind` הצליח; כל שגיאה אחרת (הרשאה, כתובת לא נתמכת) = None."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("0.0.0.0", port))
        except OSError as exc:
            return True if exc.errno in IN_USE_ERRNOS else None
        return False
