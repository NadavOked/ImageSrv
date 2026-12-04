"""דגלי שורת הפקודה של השרת (#2594, פיצול הדרגתי, פרוסה 2).

הועבר כמות שהוא מ-`server/main.py`, בלי שינוי התנהגות. `main` ממשיך
לחשוף `build_parser` (טסטים וה-e2e קוראים לו שם).
"""

from __future__ import annotations

import argparse
import os

from server.agent import identity
from server.core import ports as product_ports   # #3871: the one place a port is named


def build_parser() -> argparse.ArgumentParser:
    """הדגלים של השרת, בנפרד מההרצה — כדי שאפשר יהיה לפרוס שורת פקודה
    בבדיקה בלי להרים uvicorn (#201: ה-e2e מרכיב argv, וצריך ראיה שהוא
    מתפרס כאן ולא נבלע)."""
    parser = argparse.ArgumentParser(description="ImageSrv server + console")
    # #1088: אינו חובה עוד. ריק = הכתובת נקראת ממה שנרשם מהקונסולה
    # (`deploy:url`, בהדלקת DHCP על כרטיס), ואם גם זה חסר — "רשת ההפצה לא
    # הוגדרה": הסוכן על loopback בלבד, והקונסולה אומרת מה לעשות.
    # היחידה מעבירה ``${IMAGESRV_URL}`` גם כשהוא ריק (ארגומנט ריק אחד).
    parser.add_argument("--server-url", default="",
                        help="כתובת ערוץ הסוכן שהלקוחות רואים: https://<IP>:7712 "
                             "(נכתבת לשורת הקרנל; ה-/boot של GRUB במאזין נפרד, "
                             "--boot-port). ריק = מה שהוגדר מהקונסולה (#1088)")
    # #4014: only `tools/restore-drill.sh` passes this (its copy runs as nobody, and `nft` refuses nobody). It waives
    # "nft could not be read" alone, aloud; a table that is readable and missing still stops the server (#2440).
    parser.add_argument("--firewall-gate-unreadable-ok", action="store_true",
                        help="the #2440 gate: if nft cannot be read, start and say 'not checked' (restore drill only)")
    parser.add_argument("--tftp-root", default="/srv/tftp",
                        help="שורש ה-TFTP שהמתקין פרס אליו — לשם נכתב grub.cfg "
                             "כשרשת ההפצה מוגדרת מהקונסולה (#1088)")
    parser.add_argument("--data-dir", default="/var/lib/imagesrv")
    parser.add_argument("--images", default="/srv/imagesrv/images")
    # #748: עץ הקוד עצמו — משם ``git describe``/``fetch``/``checkout``
    # של כפתור העדכון. ברירת המחדל היא תיקיית הקוד (ImageStore ->
    # server/main.py -> parents[1]), שזהה ל-``WorkingDirectory`` ביחידת
    # systemd (/opt/imagesrv) בלי לצטט אותה כאן כברירת מחדל שנייה.
    parser.add_argument("--repo-dir", default=None,
                        help="עץ הגיט של השרת; ברירת מחדל: תיקיית הקוד")
    parser.add_argument("--boot-dir", default="/srv/imagesrv/boot",
                        help="הקרנל וה-initramfs שהמתקין הניח; מוגש תחת \u200e/boot")
    parser.add_argument("--ca-initrd", action="store_true",
                        help="#2966: לכתוב את ca.img (ה-CA כ-initrd שני) לתיקיית ה-boot בכל עלייה. "
                             "בלי הדגל (מצב צל) הקובץ אינו נכתב; קובץ ישן שאינו תואם ל-CA נמחק")
    parser.add_argument("--dhcp-leases", default=identity.DEFAULT_LEASES,
                        help="קובץ החכירות של dnsmasq — שומר הזהות (#855) "
                             "משווה אליו את כתובת המקור של hello/progress")
    parser.add_argument("--interface", default=None,
                        help="עוקף במפורש את כרטיס השידור שנבחר לפי שירותים פר-כרטיס; "
                             "ברירת מחדל: הכרטיס של --server-url (שרת שלא נערך) או בחירת המפעיל")
    parser.add_argument("--extra-cmdline",
                        default=os.environ.get("IMAGESRV_EXTRA_CMDLINE", ""),
                        help="תוספות לשורת הקרנל של הסוכן (למשל קונסולה "
                             "טורית ו-debug במעבדה); גם IMAGESRV_EXTRA_CMDLINE")
    # #1074 (R20-F1): ברירת המחדל היא כתובת כרטיס ההפצה, לא 0.0.0.0.
    # None כאן = "לא ביקשו"; main ממלא מ-`--interface` (או מ-server-url
    # כשאין `ip`). 0.0.0.0 רק בבקשה מפורשת, ועם אזהרה ביומן.
    parser.add_argument("--host", default=None,
                        help="כתובת ה-bind של הסוכן. ברירת מחדל: "
                             "כתובת כרטיס ההפצה (--interface). 0.0.0.0 רק "
                             "בבקשה מפורשת (R20-F1)")
    parser.add_argument("--port", type=int, default=product_ports.AGENT,
                        help="פורט הסוכן (HTTPS): hello/pulls/progress/images. "
                             "/boot של GRUB במאזין נפרד (--boot-port)")
    # #731 (tracer 1 של #703): הקונסולה/הניהול מאזינים על פורט **נפרד**
    # מהסוכן, כדי שחומת אש תוכל לחשוף רק אותו לווילן הניהול.
    parser.add_argument("--console-port", type=int, default=product_ports.CONSOLE,
                        help="פורט הקונסולה/הניהול: /api/console ו-/console")
    # #770 (tracer 4 של #703): הקונסולה נקשרת פר-ממשק — לכרטיס הניהול/
    # המשרדים בלבד, ולא ל-`--host` (וילן ההפצה). קשירה ל-`0.0.0.0` חשפה
    # את API הניהול בכל הכרטיסים (כולל ההפצה/כיתות) והתנגשה עם ה-preseed
    # על 443. ברירת המחדל **fail-closed** היא loopback ולא `0.0.0.0`:
    # בלי כתובת ניהול מפורשת הקונסולה נגישה מקומית בלבד, ואינה תופסת 443
    # בממשקים אחרים — "הגבול הוא ה-socket" (#703), ועיקרון 5 (השומר עובד
    # כברירת מחדל, לא רק אם המפעיל זכר דגל). המפעיל קובע את כתובת הניהול
    # דרך היחידה (systemctl edit). TLS לקונסולה הוא tracer 5.
    # #1088: הדגל מקבל גם **שם כרטיס** (`eth0`/`ens18`) — כרטיס וילן השרתים
    # הוא לקוח DHCP של המכללה; השרת פותר את הכתובת בעלייה ומאזין מחדש
    # כשהיא משתנה (`ifaddr.AddressWatcher`). בלי כתובת על הכרטיס (lease
    # שעוד לא הגיע) הקונסולה על 127.0.0.1 בלבד, עד שתגיע.
    parser.add_argument("--console-host", default="127.0.0.1",
                        help="כתובת ה-bind של הקונסולה — כרטיס הניהול/"
                             "המשרדים בלבד: כתובת, או שם כרטיס (ואז מאזין "
                             "מחדש בהחלפת כתובת, #1088). ברירת מחדל loopback "
                             "(fail-closed); לעולם לא 0.0.0.0 בלי בקשה מפורשת")
    # #703 (tracer 5): הקונסולה מוגשת ב-HTTPS בלבד — תעודה חתומה-עצמית
    # שנוצרת פעם אחת ל-`<data_dir>/console-tls/` ונשארת. HTTP על 443
    # אינו מוגש (fail-closed, בלי הפניה). `off` מותר **רק** על loopback —
    # הרצת פיתוח ו-`tools/e2e`; על כרטיס ניהול הסיסמה הייתה עוברת גלויה.
    parser.add_argument("--console-tls", choices=("on", "off"), default="on",
                        help="TLS לקונסולה (443). off מותר רק עם "
                             "--console-host על loopback (127.0.0.1) — "
                             "פיתוח/e2e; ברירת מחדל on")
    # #201: הבסיס של פורט השידור. מנוע החתיכות משדר על portbase+2 ושומע את משוב הקצב על portbase+3 (#3512);
    # הסוכן מקבל את הפורט ב-`session.chunk.port`. בייצור לא נוגעים בו: חומת האש של המתקין פותחת רק את פורטי Trident של `server/core/ports.py` (#3871).
    # #3487: כשהקונסולה כותבת את חומת האש מחדש היא גוזרת את הטווח מהערך הזה (`--mcast-ports`).
    # הדגל קיים בשביל מי שמריץ שרת אמיתי במקום שאסור לו להתנגש בהפצה:
    # `tools/e2e/harness.py`. **בכוונה דגל ולא משתנה סביבה** — משתנה
    # סביבה שנשאר תקוע ב-shell או ביחידה משנה את פורט ההפצה של הייצור
    # בשקט, ודווקא כאן זה הכשל שמנסים למנוע. דגל נראה ב-`ps`.
    parser.add_argument("--sender-portbase", type=int, default=None,
                        help="הבסיס של פורט השידור (מנוע החתיכות משדר על +2); ברירת המחדל "
                             "היא של הייצור (Trident, server/core/ports.py). לשימוש הסימולציה בלבד")
    parser.add_argument("--sender-simulate", action="store_true",
                        help="שולח מדומה — בלי chunkcast send; לשרת שאסור לו לשדר "
                             "(tools/restore-drill.sh), לעולם לא בשרת אמיתי")
    # Storage Nodes (#655/#723): תפקיד ההתקנה של השרת. **תצורת שרת
    # בלבד** — אינה נכנסת לשורת הפקודה של הקרנל (עיקרון 2), רק להגדרות.
    # #732: ברירת המחדל היא ``None`` (לא ``standalone``). ריסטארט בלי
    # הדגל **אינו** כותב תפקיד, ולכן אינו דורס ``secondary`` שמור בשקט
    # (fail-open קריטי — משני שהופך לראשי חושף ניהול+בין-סניפים). התפקיד
    # נקרא ממילא fail-closed; כותבים רק כשהדגל ניתן במפורש.
    parser.add_argument("--storage-role", choices=("standalone", "secondary"),
                        default=None,
                        help="תפקיד השרת: standalone (רשאי להחזיק שרתי משנה) או "
                             "secondary. ללא הדגל — התפקיד השמור נשאר כפי שהוא")
    parser.add_argument("--primary-url", default=None,
                        help="כתובת השרת הראשי — חובה ל-secondary, מתעלמים "
                             "ב-standalone")
    # #740 (tracer 2.1): מאזין ה-enrollment הבין-שרתי — **נפרד** מהסוכן/
    # קונסולה/קיוסק, TLS 1.3 + mTLS בלבד, וללא נתיבי ניהול או עוגיות. עולה
    # רק כשמסופק --interserver-host/port והשרת הוא secondary (#1313: משני
    # בלי הדגל — על --console-host שאינו loopback). --interserver-url
    # הוא הכתובת המפורשת שהמשני מציג (מאומתת קפדנית: https+פורט מפורש).
    parser.add_argument("--interserver-host", default=None,
                        help="כתובת ה-bind של מאזין ה-enrollment הבין-שרתי — "
                             "כתובת או שם כרטיס (#1088, כמו --console-host)")
    parser.add_argument("--interserver-port", type=int, default=product_ports.INTERSERVER,
                        help="פורט מאזין ה-enrollment הבין-שרתי (mTLS 1.3)")
    parser.add_argument("--interserver-url", default=None,
                        help="הכתובת הבין-שרתית המפורשת ששרת המשנה מציג "
                             "(https://host:port/…, פורט מפורש חובה)")
    # #3486: /boot של GRUB והקושחה במאזין **משלו**, תמיד. הוא השירות היחיד שפתוח למחשב
    # לא רשום, ופורט הסוכן משרת רק רשומים. הערך קובע גם את grub.cfg על ה-TFTP; את כלל
    # חומת האש המחולל מקבל מ-`DeployContext.boot_port` (ברירת מחדל זהה בשניהם).
    parser.add_argument("--boot-port", type=int, default=product_ports.BOOT,
                        help="פורט מאזין ה-/boot של GRUB והקושחה (תפריט, קרנל, "
                             "initrd). נכתב ל-grub.cfg בכל עלייה, ונפתח בחומת האש "
                             "(deploy/nftables-rules.sh --boot-port) — שניהם חייבים "
                             "להסכים. ברירת מחדל %(default)s")
    return parser
