# ImageSrv — ממשקי הנתונים

**גרסה 1.1** · נספח למסמך האפיון

מסמך זה מגדיר את המבנים שעוברים בין רכיבי המערכת. כל רכיב עובד לפי המבנים האלה בדיוק — בלי שדות מאולתרים ובלי מבנים כפולים. זה מה שמאפשר לבנות את הרכיבים בנפרד ולחבר אותם בסוף.

---

> **#1353:** VM version capture in `server/vm/vmdisk.py` now runs the agent's
> `_shrink_tail` rule against `disk.raw` and the measured layout, so VM-saved
> versions reserve the same 64MiB tail. The older note below saying that the VM
> path has no tail reservation is superseded by this change.

> **Goodput failure rule (#1793).** A failed drawer with a matching
> `disk_failures` row for the same wave, machine, and device is excluded from
> both the byte total and drawer count; the learned rate is held, never lowered
> or climbed. A stream loss (sender `Dropping client`, `send_failed`, or the
> existing stream interruption/length evidence) still contributes zero
> goodput. A failed drawer with neither disk nor stream evidence makes the wave
> `unmeasured`: unknown is neither `back` nor clean.

### Room wave scheduling

Scheduled-Cast (#3569) applies to automatic room-wave transmission after the existing readiness checks.
`brain_scheduled_cast=true` together with `brain_veto_mode=enforce` enables a hold until two cloners join
or 30 seconds elapse from wave creation. The switch defaults off. Manual start overrides the hold.
At start, the brain records `SCHEDULED_CAST` against the wave and parent round, with the joined count,
minimum, deadline and actual start. `BOTH` means both conditions held at observation. `WAIT` means
the wave started while the proposed rule would still have waited. Global off suppresses recording.

A round also starts **by time** (#3569, Nadav 01/12): with the same two switches on, an open wave that is still waiting for cloners
that have not connected goes out with the ones that are ready once `WAIT_BUDGET_S` (300 s, an estimate, catalog
`T-SCHEDULED-CAST-BUDGET`) has passed since the wave was created. With the switch off the wave waits for everyone, as before.
`GET /api/console/room`, in `round`: **`wait`** -- for an open wave `{"enforced": bool, "budget_s": 300, "ends_at": iso|null,
"remaining_s": int|null}`; `ends_at` and `remaining_s` are set only when `enforced` (the wave really starts by time), so the console
never shows a countdown the server will not keep; `null` = no open wave.


## תוכן עניינים (#2579)

המסמך פוצל לפי תחום. **אין כאן חוזים** מלבד ההקדמה שלמעלה: כל סעיף יושב בקובץ אחד, והמספר שלו לא השתנה.

| § | סעיף | קובץ | שורות |
|---|---|---|---|
| 1 | מניפסט אימג' | [interfaces-image.md](interfaces-image.md) | 214 |
| 2 | דיווח הסוכן לשרת | [interfaces-agent.md](interfaces-agent.md) | 998 |
| 3 | תשובת השרת | [interfaces-agent.md](interfaces-agent.md) | 1499 |
| 4 | דיווח התקדמות | [interfaces-agent.md](interfaces-agent.md) | 511 |
| 5 | כתיבת שם מחשב | [interfaces-agent.md](interfaces-agent.md) | 82 |
| 6 | מוסכמות רוחביות | [interfaces-agent.md](interfaces-agent.md) | 55 |
| 7 | פורמט הזרם | [interfaces-image.md](interfaces-image.md) | 712 |
| 8 | ‏SSH — הוסר מהמוצר (‏#1266) | [interfaces-server.md](interfaces-server.md) | 28 |
| 9 | הגדרות הרשת של השרת עצמו (‏#55–#57) | [interfaces-server.md](interfaces-server.md) | 449 |
| 10 | מחשבים שנופלים לסוכן בלולאה (‏#112) | [interfaces-agent.md](interfaces-agent.md) | 56 |
| 11 | מחשבים שפונים מרשת שאינה וילן ההפצה (‏#137) | [interfaces-agent.md](interfaces-agent.md) | 43 |
| 12 | שביל פירורים של האתחול (‏#400) | [interfaces-agent.md](interfaces-agent.md) | 119 |
| 13 | בריאות SMART וההכרעה על דיסק יעד (‏#652) | [interfaces-disks.md](interfaces-disks.md) | 528 |
| 14 | מוניטור מרחוק — פרוקסי RFB (‏#690) | [interfaces-screens.md](interfaces-screens.md) | 253 |
| 15 | ‏framebuffer בזיכרון — גואי ומוניטור בלי מסך (‏#835) | [interfaces-screens.md](interfaces-screens.md) | 41 |
| 16 | מסך "פורטים" בקונסולה (‏#822) | [interfaces-screens.md](interfaces-screens.md) | 221 |
| 17 | חבילות דרייברים — ספרייה, התאמה ו-staging (‏#720) | [interfaces-screens.md](interfaces-screens.md) | 199 |
| 18 | שרתים משניים — הערוץ הבין-שרתי (‏#655 v1, ‏#740) | [interfaces-server.md](interfaces-server.md) | 582 |
| 19 | כפתור "עדכן" בהגדרות השרת (‏#748) | [interfaces-server.md](interfaces-server.md) | 398 |
| 20 | זיכרון הכיווץ של דיסק המקור (‏#926) | [interfaces-image.md](interfaces-image.md) | 144 |
| 21 | זהות מכונה — ‏MAC מוצהר מול חכירת ה-DHCP (‏#855) | [interfaces-machines.md](interfaces-machines.md) | 286 |
| 22 | TLS לקונסולה (‏#703, tracer 5) | [interfaces-server.md](interfaces-server.md) | 239 |
| 23 | ארגז הכלים — קטלוג, בחירה ואריזה (‏#649 שלב 1, ‏#1050 שלב 2) | [interfaces-screens.md](interfaces-screens.md) | 196 |
| 24 | מודל התפקידים ל-v1 (‏#1073) | [interfaces-server.md](interfaces-server.md) | 74 |
| 25 | מיקומי אחסון — תיקייה / NFS / SMB / iSCSI (‏#1066 שלב א') | [interfaces-image.md](interfaces-image.md) | 350 |
| 26 | ערכת נושא לפי משתמש (‏#1093) | [interfaces-server.md](interfaces-server.md) | 82 |
| 27 | כניסה ומשתמשים (#1085, #1075) | [interfaces-server.md](interfaces-server.md) | 213 |
| 28 | כרטיס השרתים כלקוח DHCP ורשת הפצה מהקונסולה (‏#1088) | [interfaces-server.md](interfaces-server.md) | 172 |
| 29 | פערי ה-API של העיצוב מחדש (‏#968, ‏#1000, ‏#1017) | [interfaces-screens.md](interfaces-screens.md) | 257 |
| 31 | מסך השרת הפיזי — DCUI (#910 חלק 2) | [interfaces-screens.md](interfaces-screens.md) | 311 |
| 32 | מתקין ה-live — חוזי מנוע/GUI (#1190) | [interfaces-screens.md](interfaces-screens.md) | 176 |
| 33 | עדכון אימג' בתוך VM על השרת (‏#1334) | [interfaces-image.md](interfaces-image.md) | 288 |
| 34 | שיכפול מקומי במחשב השיכפול (‏#1322) | [interfaces-disks.md](interfaces-disks.md) | 340 |
| 35 | רזרבה למערכת ותקרה לכל מה שאינו אימג' (‏#1737) | [interfaces-image.md](interfaces-image.md) | 87 |
| 36 | השרת לומד את מחשבי השיכפול והבנייה (‏#1843–#1848, v1) | [interfaces-machines.md](interfaces-machines.md) | 193 |
| 37 | השרת אוסף נתונים על המשכפלים ועל עצמו (‏#1882–#1889, v1) | [interfaces-machines.md](interfaces-machines.md) | 333 |
| 38 | יכולות לינוקס בשרת: IGMP querier, ‏UPS ועדיפות לקונסולה (‏#1972–#1974, נדב 22/10) | [interfaces-server.md](interfaces-server.md) | 73 |
| 39 | RAID במתקין החי ומצב המערך בבריאות (‏#1989) | [interfaces-disks.md](interfaces-disks.md) | 61 |
| 40 | סטים של דיסקים ודף "דיסקים" (‏#1857, מוקאפ 04, נדב 24/10) | [interfaces-disks.md](interfaces-disks.md) | 50 |
| 41 | תמונת הקושחה של מכונה ו"השתנה מאז ההדלקה הקודמת" (‏#2080, מוקאפ 06, נדב 24/10) | [interfaces-screens.md](interfaces-screens.md) | 56 |
| 42 | התראות במייל מהשרת (‏#1751) | [interfaces-server.md](interfaces-server.md) | 182 |
| 43 | נעילת עורך ה-GRUB של התחנות (‏#2437) | [interfaces-server.md](interfaces-server.md) | 183 |
| 44 | ISO מעבדה במתקין ובמסך השרת (‏#1412) | [interfaces-screens.md](interfaces-screens.md) | 27 |
| 45 | מה מחשב יקבל באתחול הבא — תצוגה בקונסולה (‏#2550, מוקאפ 07/11) | [interfaces-screens.md](interfaces-screens.md) | 88 |
| 46 | לשונית ISO — העלאה, רשימה ומחיקה (‏#404, מוקאפ 07/11) | [interfaces-image.md](interfaces-image.md) | 44 |
| 47 | הדיסק-און-קי בשרת: יומן למידה וסנכרון דו-כיווני (‏#1920, מוקאפ 07/11) | [interfaces-screens.md](interfaces-screens.md) | 123 |
| 48 | מכונה שכבתה או אותחלה באמצע סבב — יומן הכתיבה והשאלה למפעיל (‏#2528, שלב 1) | [interfaces-machines.md](interfaces-machines.md) | 535 |
| 49 | ‏HDD — המתג "תמיכה ב-HDD" (‏X16, נדב 14/11) | [interfaces-disks.md](interfaces-disks.md) | 131 |
| 50 | ערוץ אחד שבו המוח שואל את המשתמש (‏#3654, אפיק #3653, הכרעת נדב 18/11) | [interfaces-brain.md](interfaces-brain.md) | 102 |
| — | ‏#3655 (אפיק #3653) — הקצב שהדיסקים נדרשים לכתוב וגבולות הבקר: המוח מחליט, המנוע מבצע | [interfaces-brain.md](interfaces-brain.md) | 21 |
| — | ‏#3655 (אפיק #3653) — רצפת הכתיבה לדיסק וציפיית ה-HDD: המוח מחליט (S34) | [interfaces-brain.md](interfaces-brain.md) | 16 |
| — | ‏#3655 (אפיק #3653) — הלמידה שכותבת הגדרות: המוח מחליט (S37) | [interfaces-brain.md](interfaces-brain.md) | 14 |
| — | ‏#3659 (אפיק #3653) — ניתוב ההשלמה: סף, מכסה ו"איטי משלים", המוח מחליט (S10, S11, S12) | [interfaces-brain.md](interfaces-brain.md) | 56 |
| 51 | שער המעבר מצל לאכיפה: מדידה לכל כלל (‏#3563, אפיק #3653) | [interfaces-brain.md](interfaces-brain.md) | 43 |
| — | #3039 — חלון "צעדים ראשונים" ו"מה חדש" (קונסולה, מוקאפ 4 מחבילת 01/12) | [interfaces-screens.md](interfaces-screens.md) | 42 |

מוסיפים חוזה חדש לקובץ של התחום שלו, עם המספר הבא. `tests/test_interfaces_split_2579.py` נופל על סעיף שחסר מהטבלה, על סעיף כפול, ועל קישור שבור.
