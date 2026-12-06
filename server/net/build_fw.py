"""#2220 (פרוסה 2): מחשבי הבנייה בחומת האש -- הקבוצה `build_macs`, **עוד לא מחוברת לרשימת המכונות**.

הכרעת נדב 01/12: "במחשב הבנייה יהיו שני כרטיסי רשת, ונדב בוחר מה-BIOS ממה לעלות. כשמחשב הבנייה עולה למערכת מקומית (Windows, לינוקס וכו')
ולא ל-ImageSrv, השרת חוסם לו את רשת ההפצה." השרת לא רואה את מערכת ההפעלה; הוא רואה **hello**. מחשב בנייה שאין לו hello פעיל
(`hello_fw`, הקבוצה `hello_macs`) נחשב כמי שאינו ב-ImageSrv, ו-`deploy/nftables-rules.sh` זורק ממנו את פורטי המולטיקאסט.

* **DHCP, TFTP, /boot והסוכן נשארים פתוחים לו** -- הם הדרך חזרה: כשהוא עולה שוב מהרשת, ה-hello הבא מרענן את `hello_macs`
  והחסימה משתחררת, בלי שום פעולה ידנית. חסימה גם שלהם הייתה נועלת אותו בחוץ לצמיתות.
* **DHCP של מערכת מקומית כבר חסום** (`dhcp-ignore=tag:!imagesrv-boot`, אומת על ברזל ב-24/10); כאן נסגר החלק שכתובת סטטית עוקפת.
* **הגנה כפולה, לא תחליף ל-FW של המכללה** (הכרעת 31/10).

`build_macs` היא נגזרת של טבלת המכונות (קבוצות בתפקיד `build`), בדיוק כמו `known_macs` (`known_fw`): קובץ ב-`nft.d` שכל טעינה של
חומת האש קוראת מחדש, ו-`apply` שמחזיר את הסיבה בעברית כשנכשל (עיקרון 5). קבוצה ריקה = אין מחשב בנייה, וזה קובץ תקין.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from server.core.atomicfile import write_atomic
from server.net.dhcp import _guard_macs
from server.net.known_fw import INCLUDE_GLOB  # noqa: F401  (אותה תיקייה: nftables.conf כולל את כל *.nft)

log = logging.getLogger("imagesrv.build_fw")

SET = "inet imagesrv build_macs"
CONF = "/etc/imagesrv/nft.d/build-macs.nft"


def build_macs(conn) -> list[str]:
    """ה-MAC של מחשבי הבנייה הרשומים, לפי הסדר."""
    return [r["mac"] for r in conn.execute(
        "SELECT m.mac FROM machines m JOIN groups g ON g.id = m.group_id WHERE g.role = 'build' ORDER BY m.mac")]


def render(macs: list[str]) -> str:
    """ריקון הקבוצה ואז כל MAC. MAC לא קנוני -- `ValueError` (השורה נקראת בידי nft כ-root)."""
    _guard_macs(macs)
    lines = ["# ImageSrv -- build machines on the deploy NIC (Nadav 01/12, #2220).",
             "# Generated from the machines table: the next add/edit/delete rewrites it.",
             f"flush set {SET}"]
    if macs:
        lines.append(f"add element {SET} {{ {', '.join(macs)} }}")
    return "\n".join(lines) + "\n"


def sync(conn) -> str | None:
    """הקורא של שינוי ברשימת המכונות ושל עליית השרת: קורא את מחשבי הבנייה מהטבלה וטוען אותם. None = נטען; אחרת הסיבה."""
    return apply(build_macs(conn))


def apply(macs: list[str], conf_path: str | Path = CONF, run=subprocess.run) -> str | None:
    """כותב וטוען. None = נטען; אחרת הסיבה, בעברית. כשל = גלוי, והכיוון הוא **פתיחה**: קבוצה שלא נטענה אינה חוסמת איש,
    כלומר חומת האש נשארת כמו לפני #2220 -- ולכן הכשל חייב להגיע ליומן, כי אחרת "נראה חסום" ואינו."""
    try:
        text = render(macs)
    except ValueError as exc:
        return str(exc)
    path = Path(conf_path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text)
    except OSError as exc:
        log.warning("build_fw: writing %s failed: %s", path, exc)
        return f"כתיבת {path} נכשלה — הפרטים ביומן השרת"
    try:
        done = run(["nft", "-f", str(path)], capture_output=True, text=True,
                   timeout=20, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("build_fw: nft could not run: %s", exc)
        return "nft לא רץ — רשימת מחשבי הבנייה לא נטענה לחומת האש"
    if done.returncode != 0:
        detail = (done.stderr or done.stdout or "").strip()[:300]
        log.warning("build_fw: nft -f %s rc=%s: %s", path, done.returncode, detail)
        return (f"חומת האש לא קיבלה את רשימת מחשבי הבנייה (nft rc={done.returncode})"
                " — אולי חומת האש של גרסה קודמת, בלי הקבוצה build_macs; הפרטים ביומן השרת")
    return None
