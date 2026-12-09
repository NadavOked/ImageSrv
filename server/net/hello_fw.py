"""#2220 (פרוסה 1): הקבוצה הדינמית `hello_macs` בחומת האש -- צד השרת. (מחובר מאז פרוסה 3: `agent/api.py::_touch_hello_fw`.)

הכרעת נדב 20/11 ב-#2220 ("מקבל"): 7712 (סוכן), DHCP ו-TFTP פתוחים לכולם. פורטי השידור (Trident, 7713-7715) נפתחים רק למחשב שעשה
hello לאחרונה: קבוצת nftables עם `timeout` שהשרת מרענן, במקום `known_macs` (רשום). **הגנה כפולה, לא תחליף ל-FW של המכללה.**

הרענון הוא `touch(mac)`: `destroy element` ואז `add element` עם `timeout`, **בטרנזקציה אחת** (`nft -f -`). `add element` לבדו על כניסה
קיימת **אינו מרענן את ה-timeout** (נמדד 07/12 ב-netns מבודד: nft 1.1.3, גרעין WSL2 6.18; כניסה עם `timeout 20s` שנוספה שוב אחרי 8 שניות
נשארה עם 11.9 ש' ולא 20, ו-`create` מסורב "File exists"): הרענון היה מצליח (rc 0) ולא עושה דבר, והמחשב נחסם עשר דקות אחרי ה-hello הראשון.
`destroy` מוחק בלי שגיאה כשהכניסה אינה שם (nft 1.0.8+, גרעין 6.3+: דביאן 13), והטרנזקציה אטומית, כך שאין רגע שבו הכניסה חסרה.
שלוש החלטות שקבעו את הצורה:

* **מחשב באמצע סבב לא נסגר.** סבב נמשך עשרות דקות, ובו המכונה שולחת דיווחי התקדמות ולא hello (`silence.judge_lost`, #450). לכן
  הקורא מרענן גם בדיווח התקדמות, לא רק ב-hello; אחרת משוב הקצב נסגר באמצע סבב, וזה יעד שאיבד בייטים (עיקרון 4).
* **לא תהליך-בן לכל דיווח.** דיווח מגיע כל ~2 ש' לכל מכונה; `touch` רץ לכל היותר פעם ב-`refresh_s` למכונה (שליש מה-timeout).
  אבל **רק רענון שהצליח נספר**: כשל ב-`nft` נותן שוב ניסיון בדיווח הבא, לא "רועננה" (עיקרון 5).
* **כשל = גלוי.** `touch` מחזיר את הסיבה בעברית (או `None` כשהצליח), והקורא כותב אותה ליומן, כמו `known_fw.apply`.

**ה-timeout (600 ש') לא הוכרע**, והוא פרמטר. הוא ערך התחלה: ארבעה דיווחים בין שני רענונים בלי מרווח, ורחוק מתקרת האובדן (180 ש').
**לא כאן (נשאר ב-#2220):** הגדרת הקבוצה ב-`deploy/nftables-rules.sh` והחלפת `known_macs` בכללי המולטיקאסט, חיבור ה-hello ודיווח ההתקדמות
(עם הזרקה כמו `known_macs_hooks`), טעינה מחדש אחרי `flush ruleset` (הקבוצה מתרוקנת עם כל טעינה), `deploy/firewall-rules.md`, ואימות
ב-hypervisor או בברזל עם Windows בכתובת סטטית ברשת ההפצה.
"""

from __future__ import annotations

import logging
import subprocess
import time
from typing import Callable

from server.net.dhcp import _guard_macs

log = logging.getLogger("imagesrv.hello_fw")

#: הקבוצה, כפי ש-`deploy/nftables-rules.sh` יגדיר אותה (עוד לא מוגדרת שם).
SET = "inet imagesrv hello_macs"
#: ערך התחלה, לא הכרעה: ראו המסמך.
TIMEOUT_S = 600


class HelloSet:
    """מרענן את `hello_macs`. מופע אחד לשרת; `run` ו-`clock` מוזרקים בבדיקות, והמכונה לא נוגעת בחומת האש שלה."""

    def __init__(self, *, timeout_s: int = TIMEOUT_S, run: Callable = subprocess.run,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if timeout_s < 3:
            raise ValueError("timeout_s must be at least 3")
        self.timeout_s, self.refresh_s = timeout_s, timeout_s / 3
        self._run, self._clock = run, clock
        self._touched: dict[str, float] = {}

    def touch(self, mac: str) -> str | None:
        """מרענן את הכניסה של `mac`. `None` = הצליח, או שרועננה לאחרונה (אין צורך). אחרת הסיבה, בעברית; לעולם אינו זורק."""
        try:
            _guard_macs([mac])
        except ValueError as exc:
            return str(exc)
        now = self._clock()
        last = self._touched.get(mac)
        if last is not None and now - last < self.refresh_s:
            return None
        try:
            script = f"destroy element {SET} {{ {mac} }}\nadd element {SET} {{ {mac} timeout {self.timeout_s}s }}\n"
            done = self._run(["nft", "-f", "-"], input=script, capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("hello_fw: nft could not run for %s: %s", mac, exc)
            return "nft לא רץ -- המחשב לא נוסף לקבוצת המחשבים שעשו hello"
        if done.returncode != 0:
            detail = (done.stderr or done.stdout or "").strip()[:300]
            log.warning("hello_fw: nft refresh of %s rc=%s: %s", mac, done.returncode, detail)
            return (f"חומת האש לא קיבלה את המחשב {mac} (nft rc={done.returncode})"
                    " -- אולי חומת האש של גרסה קודמת, בלי הקבוצה hello_macs; הפרטים ביומן השרת")
        self._touched[mac] = now
        return None

    def forget(self) -> None:
        """אחרי טעינה מחדש של חומת האש (`flush ruleset` מרוקן את הקבוצה): הרענון הבא חייב להגיע לשם, גם אם רועננה זה עתה."""
        self._touched.clear()
