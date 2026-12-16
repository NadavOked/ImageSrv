<div dir="rtl">

# התיעוד של ImageSrv

דף כניסה לתיקייה `docs/`. שורה אחת לכל מסמך מרכזי.

## מי אתה? לאן ללכת?

| מי אתה | מה עושים | מתחילים כאן |
|---|---|---|
| **מתקין שרת** | מורידים ISO, מתקינים, מכינים רשת | [server-install.md](guides/server-install.md), ואז [switch-setup-cisco.md](guides/switch-setup-cisco.md) ו-[compatibility.md](guides/compatibility.md): מה נבדק על איזו חומרה |
| **מנהל IT במכללה** | חומת אש, מתגים, וילנים, הרשאות | [admin-guide-he.md](guides/admin-guide-he.md), [firewall-rules.md](guides/firewall-rules.md) ו-[security-model.md](architecture/security-model.md) |
| **מפעיל עם תקלה** | מחשב שלא עולה, דיסק איטי, סבב שנתקע | [troubleshooting.md](guides/troubleshooting.md), ובמחשב בודד [local-clone.md](guides/local-clone.md) |
| **מפתח** | להבין את החוזים בין הרכיבים ולהריץ את הבדיקות | [imagesrv-spec.md](architecture/imagesrv-spec.md), [interfaces.md](architecture/interfaces.md), [agent.md](architecture/agent.md), [server.md](architecture/server.md) |
| **מי שמתעניין ב-Trident** | איך מועבר אימג' לעשרות מחשבים בשידור אחד | [trident.md](architecture/trident.md), ומספרי מדידה ב-[benchmarks.md](benchmarks.md) |
| **מי שמתעניין ב-Poseidon** | איך המוח מחליט על קצב, תיקון ופעולה הרסנית | [poseidon.md](architecture/poseidon.md) |
| **מעריך את הפרויקט** | מה בהיקף, ומה נתמך | [roadmap.md](roadmap.md) ו-[compatibility.md](guides/compatibility.md) |

## ארכיטקטורה (`architecture/`)

| מסמך | מה יש בו |
|---|---|
| [imagesrv-spec.md](architecture/imagesrv-spec.md) | אפיון המערכת: מה היא עושה, למה, ובאילו אילוצים |
| [interfaces.md](architecture/interfaces.md) | החוזה בין הרכיבים (API, מניפסט, משימות). מקור האמת למה שעובר ביניהם. **תוכן עניינים:** כל סעיף יושב בקובץ `interfaces-<תחום>.md` לידו (#2579) |
| [server.md](architecture/server.md) | השרת והקונסולה, כולל הפעלה כשירות |
| [agent.md](architecture/agent.md) | הסוכן שרץ על המחשבים: החלטות, שחזור, קליטה, חדר שיכפולים |
| [grub-generator.md](architecture/grub-generator.md) | מחולל תפריט האתחול (GRUB) |
| [security-model.md](architecture/security-model.md) | מודל האמון: מה מאומת באתחול ובמשימה, ומה לא |
| [poseidon.md](architecture/poseidon.md) | המוח (Poseidon): אילו החלטות הוא מקבל, מאיזה מידע, צל מול אכיפה, והווטו שמונע כשל מסוכן |
| [trident.md](architecture/trident.md) | Trident, מנוע השידור: חבילות, משוב קצב, תיקון חסרים ואימות |

## מדריכים (`guides/`)

| מסמך | מה יש בו |
|---|---|
| [server-install.md](guides/server-install.md) | התקנת שרת |
| [admin-guide-he.md](guides/admin-guide-he.md) | מדריך למנהל ה-IT: חומת אש, מתגים ומכונה וירטואלית ([PDF](guides/admin-guide-he.pdf)) |
| [admin-guide-sources.md](guides/admin-guide-sources.md) | מאיפה בקוד נלקח כל כלל במדריך המנהל |
| [switch-checklist-cisco.md](guides/switch-checklist-cisco.md) | רשימת בדיקה לסוויץ' Cisco בוילן ההפצה |
| [switch-setup-cisco.md](guides/switch-setup-cisco.md) | מה מגדירים בסוויץ' לפני התקנה: וילנים, PortFast, IGMP snooping ו-querier (דוגמה ל-Cisco) |
| [firewall-rules.md](guides/firewall-rules.md) | כללי חומת האש של המכללה להעתקה, ומה נשאר בתוך וילן ההפצה |
| [local-clone.md](guides/local-clone.md) | שיכפול מקומי, דיסק לדיסק, והתקן ה-USB |
| [driver-packages.md](guides/driver-packages.md) | חבילות דרייברים |
| [vm-update.md](guides/vm-update.md) | עדכון אימג' Windows בתוך מכונה וירטואלית על השרת |
| [email-alerts.md](guides/email-alerts.md) | התראות במייל: הגדרת שליחה ו-OAuth |
| [troubleshooting.md](guides/troubleshooting.md) | שאלות נפוצות ותקלות: PXE, IGMP snooping, Secure Boot, מחשב שעולה מהדיסק, דיסק איטי, BitLocker, שרת שקט |
| [compatibility.md](guides/compatibility.md) | מטריצת תאימות: איזו חומרה, קושחה ומערכות הפעלה מתועדות כנתמכות ואילו נבדקו, עם מקור לכל שורה |

## היקף

| מסמך | מה יש בו |
|---|---|
| [roadmap.md](roadmap.md) | שלוש אבני הדרך (v1.0, אחרי v1 לפני v2, כיתות) ומה בכל אחת. בלי תאריכים |

## תרשימים ומיתוג

| קובץ | מה יש בו |
|---|---|
| [architecture-v1.svg](architecture-v1.svg) | תרשים הארכיטקטורה ([גרסה כהה](architecture-v1-dark.svg)) |
| [flow-v1.svg](flow-v1.svg) | תרשים הזרימות ([גרסה כהה](flow-v1-dark.svg)) |
| [usb-clone.svg](usb-clone.svg) | השיכפול מהתקן USB ([גרסה כהה](usb-clone-dark.svg)) |
| [brand/](brand/) | הלוגו, בגרסה בהירה וכהה |

## עיצוב (`design/`)

| מסמך | מה יש בו |
|---|---|
| [native-gui-mockup-2026-09-18.html](design/native-gui-mockup-2026-09-18.html) | המוקאפ המאושר של הממשק הנייטיבי, שהטסטים בודקים מולו את הצבעים |
| [native-gui-mockup-2026-09-13.html](design/archive/native-gui-mockup-2026-09-13.html) | המוקאפ הקודם של אותו ממשק |

דיווח על חולשת אבטחה: [SECURITY.md](../SECURITY.md).

</div>
