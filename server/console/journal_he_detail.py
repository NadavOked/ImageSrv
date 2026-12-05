"""פירוט אירועי יומן שנכתב באנגלית — מתורגם בקריאה (#1503).

`journal(conn, event, detail)` כותב את הפירוט כמו שהקוד כתב אותו; חלק
מהקוראים כתבו משפט באנגלית (``"<mac> from <ip>"``, ``"… (reconciled on
start)"``). המפעיל קורא את היומן בקונסולה בעברית RTL, ולכן `translate`
ב-`journal_he` מעביר כל פירוט דרך `he_detail` לפני שהוא מוצג.

תרגום **בקריאה** ולא בכתיבה, ממש כמו שאר `journal_he`: שורות שכבר נכתבו
לפני התיקון (המסד חי) מתורגמות גם הן, ואין צורך להגר את הנתונים.
המפתחות וה-MAC, ה-IP ושמות הקבצים נשארים כמות שהם — רק המילים
האנגליות שביניהם מוחלפות.

אירוע בלי כלל כאן אינו נשבר — הפירוט עובר כמות שהוא. הטסט
`tests/test_journal_detail_he.py` מחזיק את הרשימה ולא נותן לה להיסחף.
"""

from __future__ import annotations

import re

_LOGIN_HE = {
    "deploy": "משתמש deploy אינו נכנס לקונסולה",
    "kiosk": "כניסת מחשב בנייה",
    "must_change_password": "נדרשת החלפת סיסמה",
    "mfa_required": "נדרש קוד אימות",
    "mfa_enrollment_required": "נדרשת הגדרת אימות דו-שלבי",
    "mfa": "אימות דו-שלבי",
    "mfa_backup": "קוד גיבוי",
}
_ANSWER_HE = {"replace": "החלפה", "rescue": "כתיבה בכל זאת", "skip": "דילוג"}
_FROM = [(r" progress from ", " התקדמות מ-"), (r" from ", " מ-")]
_FOR = [(r" for ", " עבור ")]
_AT_OPEN = [(r" at station round open$", " בפתיחת סבב מהתחנה")]
_NET_NAME = r"^(\S+) "
# #2509: "<פירוט> [+N identical refusals in the last Ss not journaled]" (api._identity_refusal)
_REFUSALS = [(r" \[\+(\d+) identical refusals in the last (\d+)s not journaled\]$",
              r" [ועוד \1 סירובים זהים ב-\2 השניות האחרונות שלא נרשמו]")]

# #3157: אזהרת שרת חוזרת (serverlog.JournalBridge) -- המונה באותה שורה
_REPEATS = [(r" \[\+(\d+) identical in (\d+)s\]$", r" [חזרה עוד \1 פעמים ב-\2 השניות שאחריה]")]
_ROOM_PROGRESS = [(r"\bwritten=(\d+)/(\d+)\b", r"נכתבו \1 מתוך \2")]

#: event -> [(regex, replacement)], applied in order with re.sub.
RULES: dict[str, list[tuple[str, str]]] = {
    "task_token_refused": _FROM,
    # #2509: האירוע מגיע מ-`verdict.event` (identity.py), לא מקבוע, ולכן הסורק של הטסט אינו רואה אותו.
    "identity_refused": _REFUSALS,
    "identity_unverifiable": _REFUSALS,
    "image_fetch_refused": _REFUSALS,
    "off_vlan_contact": _FROM,
    # #2487/#2498: "<mac> from <ip>[ [+N identical requests in the last Ss not journaled]]"
    "unknown_mac": _FROM + [(r" \[\+(\d+) identical requests in the last (\d+)s not journaled\]$",
                             r" [ועוד \1 בקשות זהות ב-\2 השניות האחרונות שלא נרשמו]")],
    # #3633: "<ip>: <סיבה> (<N> bytes, error at char <P>)[ [+N identical requests in the last Ss not journaled]]"
    "hello_bad_json": [
        (r"^(\S+): body is not JSON \((\d+) bytes, error at char (\d+)\)",
         r"\1: הגוף אינו JSON (\2 בייטים, השגיאה בתו \3)"),
        (r"^(\S+): body is nested too deeply \((\d+) bytes\)", r"\1: הגוף מקונן עמוק מדי (\2 בייטים)"),
        (r"^(\S+): body is not an object \((\d+) bytes\)", r"\1: הגוף אינו אובייקט (\2 בייטים)"),
        (r"^(\S+): (.+) \(length unknown\)", r"\1: \2 (אורך לא ידוע)"),
        (r" \[\+(\d+) identical requests in the last (\d+)s not journaled\]$",
         r" [ועוד \1 בקשות זהות ב-\2 השניות האחרונות שלא נרשמו]")],
    # #2498: "<event>: over <K> different in <W>s -- the rest are counted, not journaled one by one"
    #         "<event>: +<N> more different not journaled one by one in the last <S>s"
    "journal_flood": [
        (r"^(\S+): over (\d+) different in (\d+)s -- the rest are counted, not journaled one by one$",
         r"\1: יותר מ-\2 מקורות שונים ב-\3 שניות — השאר נספרים ולא נרשמים אחד-אחד"),
        (r"^(\S+): \+(\d+) more different not journaled one by one in the last (\d+)s$",
         r"\1: עוד \2 מקורות שונים שלא נרשמו אחד-אחד ב-\3 השניות האחרונות"),
        # #2489: "<event>: over <K> different from <ip> in <W>s -- the rest from it are counted, …"
        (r"^(\S+): over (\d+) different from (\S+) in (\d+)s -- the rest from it are counted,"
         r" not journaled one by one$",
         r"\1: יותר מ-\2 שונים מהכתובת \3 ב-\4 שניות — השאר ממנה נספרים ולא נרשמים אחד-אחד"),
        # #3157: "server_warning: +<N> lost, the queue was full" (serverlog.JournalBridge)
        (r"^(\S+): \+(\d+) lost, the queue was full$",
         r"\1: \2 הודעות לא נרשמו — התור היה מלא")],
    # #3157: "<מקור>: <ההודעה> [+N identical in Ss]" -- רק המונה מתורגם; ההודעה כמו שהקוד כתב
    "server_warning": _REPEATS,
    "server_error": _REPEATS,
    # #1814: "code rejected (setup|enable|login) while the server clock is off by <N>s | is not synchronized"
    "mfa_clock_skew": [
        (r"^code rejected \(setup\)", "קוד נדחה בהגדרת MFA"),
        (r"^code rejected \(enable\)", "קוד נדחה בהפעלת MFA"),
        (r"^code rejected \(login\)", "קוד נדחה בכניסה"),
        (r"^code rejected \((\S+)\)", r"קוד נדחה (\1)"),
        (r" while the server clock is off by (\d+)s$", r" בזמן שהשעון בשרת סוטה ב-\1 שניות"),
        (r" while the server clock is not synchronized$", " בזמן שהשעון בשרת אינו מסונכרן")],
    "report_on_closed_session": _FOR,
    "report_from_nonmember": _FOR,
    "report_on_closed_task": _FOR,
    "room_close": _ROOM_PROGRESS,
    "room_done": _ROOM_PROGRESS,
    "room_failed": _ROOM_PROGRESS,
    "room_wave": [(r"\bwave=(\d+)\b", r"גל \1")] + _ROOM_PROGRESS,
    "room_tick_failed": [(r"^background — ", "ברקע — ")],
    # #1988: "<מיקום> <התקן> UUID=<uuid> <שם>"
    "storage_location_add_disk": [(r"\bUUID=", "מזהה מערכת הקבצים (UUID)=")],
    # #1947: "<±שניות>s <סבבים>"; "?" = חותמת בעתיד שהגלאי לא ראה את הקפיצה שלה.
    "clock_jump": [(r"^\? ", "גודל לא ידוע (חותמת בעתיד) "), (r"^([+-]\d+)s\b", r"\1 שניות")],
    "capture_done": [(r"\(reconciled on start\)", "(הותאם בעלייה)"),
                     # #1470: האימות ברקע — כמה ובכמה זמן; ואימות שהושלם לפני אתחול
                     (r" verified (\d+) bytes in ([\d.]+)s$", r" אומת: \1 בייט ב-\2 שניות"),
                     (r"\(verified before the restart; reconciled on start\)",
                      "(אומת לפני האתחול; הותאם בעלייה)")],
    "capture_verifying": [(r" (\d+) bytes$", r" \1 בייט"),
                          (r" — the server restarted; verifying again from the start$",
                           " — השרת אותחל; האימות מתחיל מההתחלה")],   # #1470
    "vmupdate_lease": [(r"\(DHCP ", "(שרת DHCP ")],   # #1468
    "shrink_open": [(r" partitions ", " מחיצות "), (r"(\d+) sectors", r"\1 סקטורים")],
    "class_deploy_refused": _AT_OPEN,
    "agent_role_refused": _AT_OPEN,
    "update_apply_failed": [(r": script — ", ": הסקריפט — "), (r": interrupted — ", ": נקטע — ")],   # #1893
    "settings_backup_downloaded": [(r" (\d+) bytes$", r" \1 בייט")],
    "vmupdate_saved": [(r" from ", " מתוך ")],
    "nic_services_apply_failed": [(r" errors: ", " שגיאות: "), (r" · restore: ", " · שחזור: "),
                                  (r" · restored$", " · שוחזר")],
    "dhcp_apply_failed": [(r"^startup ", "בעלייה: ")],
    "dhcp_synced_at_startup": [(r"^TFTP/DHCP conf rewritten from the DB$",
                                "קובץ ההגדרות של TFTP/DHCP נכתב מחדש מהמסד")],
    "driver_upload": [(r" \((\d+) files\)", r" (\1 קבצים)")],
    "login_failed": [(r"\(mfa\)", "(אימות דו-שלבי)")],
    "smart_answered": [(r" console:", " בקונסולה · "), (r" machine$", " במכונה")],
    # ---- המסך הפיזי של השרת (DCUI) ----
    "dcui_auth_failure": [(r"^admin attempt=(\d+)", r"admin · ניסיון \1")],
    "dcui_reset_failure": [(r"^admin attempt=(\d+) reason=(\S+?)(?: locked=(\d+)s)?$",
                            r"admin · ניסיון \1 · סיבה: \2")],
    "admin_password_reset_dcui": [
        (r"^refused: no admin account$", "נדחה: אין חשבון admin"),
        (r"^admin password reset from the server console \(DCUI\); verified=(\w+)$",
         r"איפוס סיסמת admin מהמסך הפיזי של השרת (DCUI); אומת=\1")],
    "dcui_tls_display": [(r"^console certificate$", "תעודת הקונסולה")],
    "net_config_refused": [
        (r"^validation fields=", "בדיקת הטופס נכשלה · שדות="),
        (_NET_NAME + r"conflicts=(\d+)$", r"\1 · התנגשויות=\2"),
        (_NET_NAME + r"pending change$", r"\1 · יש שינוי ממתין לאישור"),
        (_NET_NAME + r"rollback timer inactive$", r"\1 · טיימר ההחזרה אינו פעיל"),
        (_NET_NAME + r"marker write failed$", r"\1 · כתיבת סמן ההחזרה נכשלה")],
    "net_config_unverified": [(r" live state mismatch$", " · המצב החי שונה מהמבוקש")],
    "dcui_management_network_restart": [
        (r" ok=false no saved configuration$", " · אין הגדרה שמורה"),
        (r" ok=false invalid saved configuration$", " · ההגדרה השמורה אינה תקינה"),
        (r" ok=false pending change$", " · יש שינוי ממתין לאישור"),        # #1537
        (r" ok=false apply failed$", " · ההפעלה מחדש נכשלה"),
        (r" ok=false live state mismatch$", " · הכתובת לא נקראה בחזרה")],
    "dcui_net_confirm_refused": [
        (r"^no pending change$", "אין שינוי ממתין"),
        (_NET_NAME + r"expired$", r"\1 · פג תוקף האישור"),
        (_NET_NAME + r"marker still present$", r"\1 · סמן ההחזרה עדיין קיים"),
        (_NET_NAME + r"management selection not read back$",
         r"\1 · בחירת כרטיס הניהול לא נקראה בחזרה")],
    "dcui_net_rollback_requested": [(r"^no pending change$", "אין שינוי ממתין")],
    # #1848 / #1846: הלמידה — מזהים ומספרים נשארים, המילים בעברית
    "boot_step_slow": [(r" baseline=", " (רגיל: "), (r"s \((\d+) boots\)$", r"s, לפי \1 אתחולים)")],
    "net_loss_jump": [(r" baseline=", " (רגיל: "), (r"% \((\d+) waves\)", r"%, לפי \1 גלים)"),
                      (r"/GB \((\d+) waves\)", r"/GB, לפי \1 גלים)"),     # #3164: גל חתיכות, חתיכות לכל GB
                      (r" first_pass=(\d+)permille \(threshold (\d+)\)",
                       r" (בשידור הראשון לא הגיעו \1‰ מהחתיכות, מעל הסף \2‰)")],     # #3164 (30/11): גל עם ניתוק/אבדן, בלי בסיס
    # #2413: "<נתיב>: <mac> is not <mac>, which opened the record of serial=<סידורי>"
    "shrink_refused": [(r"^(\S+): (\S+) is not (\S+), which opened the record of ",
                        r"\1: \2 אינה \3, שפתחה את רשומת הכיווץ של ")],
    # #2421: "<סבב> <mac> <dev> serial=<סידורי> also on <mac>"
    "room_drawer_serial_conflict": [(r" also on ", " נמצא גם אצל ")],
    # #3123: "<משתמש> (<תפקיד>) keep_on" -- בקשת פתיחת סבב עם "השאר דלוקים" מתפקיד שאינו מנהל (`room.open_`)
    "room_role_denied": [(r" keep_on$", " · בקשה לכבות את המשכפלים שלא נבחרו (keep_on)"),
                         (r" interrupt$", " · תשובה לשאלה על מכונה שכבתה באמצע הסבב")],
    # #3225: "<mac> is a card of <mac> (from <ip>)" -- כרטיס האתחול שנלמד ככרטיס של מכונה רשומה (`agent.api._learn_boot_card`)
    "nic_alias_learned": [(r"^(\S+) is a card of (\S+) \(from (\S+)\)$",
                           r"\1 הוא כרטיס של \2 (מהכתובת \3)")],
    # #2443: "<שם> — <N> failures in <M> min from many addresses via console|agent (last ip=<ip>)"
    # (בלי "via" — שורות שנכתבו לפני שהתקרה פוצלה לפי משטח)
    "login_account_lockout": [
        (r" via console \(last ip=", " via בקונסולה (last ip="),
        (r" via agent \(last ip=", " via ברשת ההפצה (last ip="),
        (r" — (\d+) failures in (\d+) min from many addresses via (.+?) \(last ip=(\S+)\)$",
         r" — \1 ניסיונות כושלים ב-\2 דקות מכמה כתובות, \3 (האחרונה: \4)"),
        (r" — (\d+) failures in (\d+) min from many addresses \(last ip=(\S+)\)$",
         r" — \1 ניסיונות כושלים ב-\2 דקות מכמה כתובות (האחרונה: \3)")],
    # #2459: "<N> keys — over <MAX> (last ip=<ip>)"
    "login_attempts_trimmed": [
        (r"^(\d+) keys — over (\d+) \(last ip=(\S+)\)$",
         r"נמחקו \1 רשומות ניסיונות כניסה — הטבלה עברה \2 (הכתובת האחרונה: \3)")],
    # #2478: "<N> rows — over <MAX> (last ip=<ip>)"
    "login_account_failures_trimmed": [
        (r"^(\d+) rows — over (\d+) \(last ip=(\S+)\)$",
         r"נמחקו \1 רשומות כשלי כניסה לפי חשבון — הטבלה עברה \2 (הכתובת האחרונה: \3)")],
    # #2442: "mac=<mac> ip=<ip> kind=offer|proxy nic=<כרטיס>[ as=server]"
    "foreign_dhcp_seen": [
        (r" as=server$", " · מתחזה לשרת (הכתובת שלו במסגרת)"),
        (r"^mac=(\S+) ip=(\S+) kind=offer nic=(\S+)",
         r"כתובת MAC \1 · כתובת IP \2 · מציע כתובות (DHCPOFFER) · כרטיס \3"),
        (r"^mac=(\S+) ip=(\S+) kind=proxy nic=(\S+)",
         r"כתובת MAC \1 · כתובת IP \2 · מציע אתחול רשת (proxyDHCP) · כרטיס \3")],
    # #2442 (הצפה): "count=<N> last_mac=<mac> last_ip=<ip> nic=<כרטיס>"
    "foreign_dhcp_more": [
        (r"^count=(\d+) last_mac=(\S+) last_ip=(\S+) nic=(\S+)$",
         r"\1 תשובות ממקורות שלא נרשמו אחד-אחד · האחרון: MAC \2, IP \3 · כרטיס \4")],
    # #3268: "<mac> serial=<s> id=<id> -- restored and verified by the agent" (write_backup.py)
    "write_backup_released": [(r" -- restored and verified by the agent$", " — הסוכן החזיר את הבלוקים ואימת אותם")],
    # #3284: "<mac> serial=<s> id=<id> stale=<yes|no> -- released by <user>" (write_copies.py)
    "write_backup_admin_released": [(r" -- released by (\S+)$", r" — שוחרר על ידי \1")],
    # #2218: "<אימג'> sample -> full: … (<כתובת המשכפל>)"
    "readback_mode_switched": [(r" sample -> full: a direct send has no list on the server;"
                                r" every chunk is compared with the live manifest's readback_xxh64",
                                " ממדגם למלא: בהפצה ישירה אין לשרת רשימת בדיקה;"
                                " כל חתיכה מושווית ל-readback_xxh64 של המניפסט החי")],
    # #4636: "<כלל>: +N fault runs, +N opportunities, +N harmful" ו-"<כלל>: approved, canary group '<קבוצה>'" (evalpolicy.add_evidence / approve)
    "brain_evidence": [
        (r"^(\S+): \+(\d+) fault runs, \+(\d+) opportunities, \+(\d+) harmful$",
         r"\1: נוספו \2 ריצות הזרקת תקלות, \3 הזדמנויות ו-\4 טעויות מזיקות"),
        (r"^(\S+): approved, canary group (.+)$", r"\1: אושר, קבוצת canary \2")],
    # #2442: a fixed sentence (app.py, the UKI boot fallback)
    "uki_boot_failed": [(r"^the signed UKI did not start; the machine continued with the kernel and initrd$",
                         "ה-UKI החתום לא עלה; המחשב המשיך עם הקרנל וה-initrd")],
    # #3185: "<image id>: the summary of the image was not saved" (library.py, image delete)
    "image_memory_not_kept": [(r": the summary of the image was not saved$", ": סיכום האימג' לא נשמר")],
}


def he_detail(event: str, detail: str) -> str:
    """הפירוט בעברית; אירוע או ניסוח לא מוכרים עוברים כמות שהם."""
    if event in ("login", "login_refused_console") and detail in _LOGIN_HE:
        return _LOGIN_HE[detail]
    text = detail
    for pattern, repl in RULES.get(event, ()):
        text = re.sub(pattern, repl, text)
    if event == "smart_answered":
        for word, he in _ANSWER_HE.items():
            text = re.sub(rf" {word}( |$)", rf" {he}\1", text)
    return text
