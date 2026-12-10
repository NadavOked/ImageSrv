"""מסך בריאות המערכת — רמזור לכל בדיקה, בקונסולה ולא בטרמינל.

העיקרון (נדב): בטרמינל נוגעים פעם אחת, בהתקנה. כדי לדעת אם פורט 67
תפוס ועל ידי מי לא מריצים `ss -ulnp` ביד — פותחים את הקונסולה.

כל בדיקה מחזירה: ok (ירוק) / warn (צהוב) / bad (אדום) / off (אפור —
לא רלוונטי או שאי אפשר לבדוק כאן). הרצת הפקודות מוזרקת, כך שהבדיקות
של הקוד עצמו רצות בלי systemd ובלי רשת.
"""

from __future__ import annotations

import re
import stat
import subprocess
import time
import urllib.request
from datetime import datetime, timezone as dt_timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Response

import hashlib
import logging
import shutil

from server.agent import loops as agent_loops, hello, identity, tls as agent_tls
from server.console import auth, monitor
from server.core import capabilities, touch
from server.net import deploy_net, dhcp, foreign_vlan, nic_share, ports
from server.system import timesync, timezone as tz_setting
from server.storage import disk_reserve
from server.db import last_disk_full, now_iso, write_wait_recent
from server import auto_reboot
from server.system import backup_job
from server.system import raid_status
from server.brain import gate_core   # #3064 (B51): מקור הבריאות של שער המוח
from server.system.health_rows import check
from server.core import ports as product_ports   # #3871

log = logging.getLogger("imagesrv.health")

#: #1000: מתי `/health` נמדד — כותרת HTTP (ISO, שעון השרת), כי הגוף הוא
#: מערך ש-`HOME`, `updateAlertBadge` וטסטי node קוראים כמות שהוא; מעטפת
#: הייתה שוברת את כולם. הקונסולה קוראת אותה ב-`loadHealth` (fetch ישיר,
#: כמו `X-Journal-Search-Truncated`) ומציגה "נבדק HH:MM" מזמן השרת.
CHECKED_AT_HEADER = "X-Health-Checked-At"

BOOT_FILES = ("bootx64.efi", "grubx64.efi", "grub/grub.cfg")

#: #976: הסימון של הבדיקה העצמית על בקשות `/boot/*` — הצד השולח של
#: `hello.PROBE_HEADER`, מאותו מקור אמת (שמות כותרות אינם תלויי-רישיות).
PROBE_HEADER = hello.PROBE_HEADER.decode("ascii")

#: מה שהתחנה מושכת ב-HTTP אחרי התפריט, מתוך תיקיית האתחול (#333).
#: ה-initramfs הגרפי (#32) אינו כאן: היעדרו נופל לטקסטואלי, ואינו חוסם.
BOOT_ASSETS = ("vmlinuz", "initrd.img")
NOT_APPLICABLE = "לא ישים עד שתוגדר רשת ההפצה"

#: רצפה גסה. קרנל ו-initramfs אמיתיים גדולים בהרבה, וגוף ה-404 של /boot
#: הוא **תשעה** בייטים — ולכן "יש תשובה ויש גודל" אינו "יש קובץ" (#332).
MIN_ASSET_BYTES = 1 << 20


def _sha256(path) -> str:
    """"" כשאי-אפשר לקרוא — נבדל מ-hash שנקרא, ואינו "תואם"."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


#: #3126 (A-NET-33): what could not be run is said once per command and reason, not on every refresh.
_said: set[tuple[str, str]] = set()


def _say_once(what: str, exc: BaseException) -> None:
    key = (what, type(exc).__name__)
    if key not in _said:
        _said.add(key)
        log.warning("health: %s could not run: %s: %s", what, type(exc).__name__, exc)


#: #3118 (A-NET-33): the health probes (ss, ...) run every refresh -- one line per window with how many ran, how many could not, how long.
_RUN_METER = touch.Meter("health command", every_s=300)


def _run(cmd: list[str], *, check: bool = False) -> str:
    started = time.monotonic()
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=5, check=check).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        _RUN_METER.add(started, True)
        _say_once(" ".join(cmd[:2]), exc)       # "" stays the answer; the journal now says why
        return ""
    _RUN_METER.add(started)
    return out


def default_hooks() -> dict:
    return {
        "ss": lambda: _run(["ss", "-ulnp"]),
        # #996: גם TCP — המאזינים של השרת עצמו (7712/443/7700) נקראים
        # מטבלת הסוקטים, לא מההגדרה. `port_listeners` (מנהל המאזינים,
        # `ports.Listeners`) מוזרק מ-main.py; None = אין מנהל בתהליך הזה.
        "ss_tcp": lambda: _run(["ss", "-ltnp"]),
        "port_listeners": None,
        # #1013: קובץ ה-dnsmasq של המתקין — אם הוא עדיין נושא enable-tftp,
        # אין מתג ל-69 (dnsmasq מצטבר). שלושה מצבים: טקסט / "" (אין קובץ) /
        # None (לא נקרא) — ראה dhcp.read_installer_conf.
        "installer_conf": dhcp.read_installer_conf,
        "shim_src": lambda: "/usr/lib/shim/shimx64.efi.signed",
        "unit_active": lambda name: _run(["systemctl", "is-active", name]).strip(),
        # #1816: only this boot's dnsmasq messages, bounded and without a pager.
        "dnsmasq_journal": lambda: _run([
            "journalctl", "-b", "-u", "dnsmasq.service", "-t", "dnsmasq",
            "-n", "20", "--no-pager", "--quiet", "-o", "cat"], check=True),
        "timesync_status": lambda: timesync.status(timesync.default_hooks()),
        "storage_egress": nic_share.egress_interface,   # #389
        "http_get": _http_probe,
        "http_size": _http_size,
        "interfaces": dhcp.list_interfaces,
        "tftp_root": lambda: Path("/srv/tftp"),
        "chunk_sender_pids": live_chunk_sender_pids,
        # #1074: חומת האש נקראת מ-nft, לא מההגדרה. None מה-hook =
        # לא הצלחנו לבדוק; מחרוזת בלי טבלת imagesrv = לא נטענה.
        "nft_ruleset": ports.read_nft_ruleset,
        # #1088: מצב רשת ההפצה (`deploy_net.DeployState`) ושורת "כתובת
        # השרתים" (`(state, detail)` מ-`ifaddr.servers_nic_status`). None =
        # לא הוזרק — אין שורה, לא "הכול בסדר". main מזריק את שניהם.
        "deploy": None,
        "servers_nic": None,
        # #1372: המארח של "עדכון ב-VM" — `(state, detail)` מ-`vmhost.VmHost.health`.
        # None = לא הוזרק (בדיקות, הרצה ישירה) — אין שורה; main מזריק.
        "vm_host": None,
        # #1972: ה-querier בכרטיס ההפצה (`igmp_querier.Querier.health`), ו-#1973:
        # ה-UPS (`ups.UpsMonitor.health`) — `(state, detail)`. None = לא הוזרק
        # (בדיקות, הרצה ישירה) — אין שורה; main מזריק את שניהם.
        "igmp_querier": None,
        # #2442 (א): `rogue_dhcp.Watch.health` — שרת DHCP/proxyDHCP זר ברשת ההפצה.
        "rogue_dhcp": None,
        "ups": None,
        # #4000: תוקף תעודת ה-CA של ערוץ הסוכן (`server.agent.tls.ca_expiry_status`) — `(state, detail)`. None = לא
        # הוזרק (בדיקות, הרצה ישירה) — אין שורה; main מזריק.
        "agent_tls_ca": None,
        # #4000: שורת "ערוץ הסוכן (TLS)" — לחיצת-יד כמו של הסוכן, והאם ה-initrd ו-`ca.img` נושאים את ה-CA והשם של
        # השרת. callable שמחזיר את תיקיית האתחול (main מזריק); None = אין שורה (בדיקות, הרצה ישירה).
        "agent_tls": None,
        "agent_tls_probe": agent_tls.probe,
        # #968: זמן הפעילות של **המכונה** (`/proc/uptime`), ל-`/me`. None =
        # לא נקרא (ווינדוס, קובץ חסר) — הקונסולה מציגה "לא נבדק", לא 0.
        "uptime": read_uptime,
        # #1892: הפנוי במחיצת ה-DB (data_dir); None = לא נמדד.
        "db_free": _db_free,
        # #4115: המתנות ארוכות לנעילת הכתיבה ב-DB בחלון האחרון (`db.write_wait_recent`). שלא הוזרק = אין שורה.
        "write_wait": write_wait_recent,
        # #1989: מערכי ה-RAID — /proc/mdstat הוא הראיה, /etc/imagesrv/raid
        # הוא מה שהמתקין יצר. None מה-hook = אין קובץ; OSError = לא נקרא.
        "mdstat": lambda: raid_status.read_optional(raid_status.MDSTAT_PATH),
        "raid_declared": lambda: raid_status.read_optional(raid_status.RAID_FACT_PATH),
        # #2627: /proc/mounts — האם ה-ESP (nofail בשרת RAID) באמת מעוגן.
        "mounts": lambda: raid_status.read_optional(raid_status.MOUNTS_PATH),
        # #3007: שורות SMART של דיסקי השרת (`server_disks.Cached`). None = לא הוזרק
        # (בדיקות, הרצה ישירה) — אין שורה; main מזריק: smartctl אמיתי רק בשרת.
        "server_disks": None,
    }


def _tftp_unit_he(hooks: dict) -> str:
    """#3488: מצב `imagesrv-tftp` בעברית, לשורות ה-TFTP וה-dnsmasq. ה-TFTP ביחידה משלו, ולכן
    "dnsmasq לא פועל / אין DHCP" אינו "TFTP כבוי", ולהפך. בדיקה שנכשלה היא "לא נבדק"."""
    try:
        active = (hooks["unit_active"]("imagesrv-tftp") or "").strip()
    except Exception:                                  # noqa: BLE001 -- שורה אחת אינה מפילה את מסך הבריאות
        return "imagesrv-tftp: לא נבדק"
    if active == "active":
        return "imagesrv-tftp: פועל"
    return f"imagesrv-tftp: לא פועל ({active})" if active else "imagesrv-tftp: לא נבדק"


def _dnsmasq_down_detail(active: str, journal: str) -> str:
    """Use the latest diagnostic, not an old missing NIC before a later start."""
    for line in reversed(journal.splitlines()):
        message = line.strip().removeprefix("dnsmasq: ")
        # dnsmasq logs this generic footer after the actual startup error.
        if not message or message == "FAILED to start up":
            continue
        missing = re.fullmatch(r"unknown interface (\S+)", message)
        if missing:
            return f"שירות dnsmasq אינו פעיל: כרטיס הרשת {missing[1]} אינו מוכר"
        break
    state = {"inactive": "השירות אינו פעיל", "failed": "השירות נכשל"}
    detail = state.get(active, "השירות לא דיווח שהוא פעיל")
    if not journal.strip():
        detail += " · יומן dnsmasq לא נקרא או ריק, ולכן סיבת התקלה לא נבדקה"
    return detail


def _db_free(data_dir) -> int | None:
    if data_dir is None:
        return None
    try:
        return shutil.disk_usage(data_dir).free
    except OSError:
        return None


#: #1892: מתחת לזה — אדום. 1 GiB הוא נתח "ה-DB ו-/var/tmp" ברזרבת המערכת
#: (`disk_reserve`, #1737); מתחת לרזרבה כולה — כתום.
DB_FREE_BAD_BYTES = 1024 ** 3


def db_space_check(free: int | None, full: dict | None) -> dict:
    """#1892: מחיצת ה-DB. כתיבה שכבר נכשלה ב-SQLITE_FULL אדומה גם אם
    המדידה עכשיו מראה מקום — היא הראיה, והיא מתנקה בכתיבה המוצלחת הבאה."""
    label = "מקום פנוי ל-DB"
    if full is not None:
        return check("db_space", label, "bad",
                     f"כתיבה ל-DB נכשלה כי המחיצה מלאה ({full['what']}, {full['at']})")
    if free is None:
        return check("db_space", label, "unknown", "לא ניתן למדוד את המחיצה — לא נבדק")
    shown = disk_reserve.gb(free)
    if free < DB_FREE_BAD_BYTES:
        return check("db_space", label, "bad",
                     f"נותרו {shown} — ה-DB עומד להתמלא ויפסיק לרשום")
    if free < disk_reserve.reserve():
        return check("db_space", label, "warn",
                     f"נותרו {shown}, פחות מרזרבת המערכת ({disk_reserve.gb(disk_reserve.reserve())})")
    return check("db_space", label, "ok", f"פנויים {shown}")


def write_lock_check(recent: dict | None) -> dict:
    """#4115: נעילת הכתיבה של ה-DB. אדום כשכותב ויתר על הנעילה, צהוב על המתנה ארוכה, ירוק רק על מדידה
    תקינה בלי אף אחד מהם; מדידה שלא נקראה היא "לא נבדק" ולא ירוק (עיקרון 5). המונה בזיכרון התהליך — לכן
    "מאז הפעלת השרת"."""
    label = "נעילת כתיבה ל-DB"
    counts = [recent.get(k) if isinstance(recent, dict) else None for k in ("long", "gave_up", "window_s")]
    if not all(isinstance(n, (int, float)) and not isinstance(n, bool) for n in counts):
        return check("write_lock", label, "unknown", "מונה ההמתנות לא נקרא — לא נבדק")
    long, gave_up, window_s = counts
    assert window_s is not None                 # ה-all() למעלה: מספר, לא None
    window = f"ב-{int(window_s // 60)} הדקות האחרונות"
    if gave_up:
        return check("write_lock", label, "bad",
                     f"{int(gave_up)} כתיבות ויתרו על הנעילה {window} — ה-DB עמוס מדי")
    if long:
        return check("write_lock", label, "warn",
                     f"{int(long)} המתנות של שנייה ומעלה לנעילת הכתיבה {window}")
    return check("write_lock", label, "ok", f"אין המתנות ארוכות {window} (נספר מאז הפעלת השרת)")


#: #968: המחשב, לא התהליך — למפעיל "השרת פעיל X" הוא המכונה; זמן
#: התהליך היה מתאפס בכל `systemctl restart` ומטעה (הערת ה-Issue).
UPTIME_PATH = "/proc/uptime"


def read_uptime(path: str = UPTIME_PATH) -> int | None:
    """שניות מאז שהמכונה עלתה, או ``None`` כשלא נקרא — שני מצבים שונים
    (עיקרון 5): קובץ חסר/פגום אינו "0 שניות"."""
    try:
        first = Path(path).read_text(encoding="ascii").split()[0]
        return int(float(first))
    except (OSError, ValueError, IndexError):
        return None


def _probe_request(url: str) -> urllib.request.Request:
    """הבקשה של הבדיקה העצמית — מסומנת (#976).

    בלי הסימון השרת רשם את הבדיקה של עצמו כמכונה: `net_seen` עם
    `127.0.0.1`, פירור `menu` שאיפס שביל אמיתי, והתקן "לא רשום"
    `00:00:00:00:00:00`. הסימון מכובד רק כשהפונה הוא השרת עצמו
    (`hello.self_probe`), ולכן הוא אינו דרך לאתחל בלי להירשם.
    """
    return urllib.request.Request(url, headers={PROBE_HEADER: "1"})


def _http_probe(url: str) -> int | None:
    # #3126 (A-NET-32): every probe is measured -- how long it took and what it answered -- in one `touch http probe` line,
    # whether it answered, answered with an error code, or did not answer at all (`failed=<kind>`; the answer is still None).
    started, where = time.monotonic(), url.split("?")[0]
    try:
        with urllib.request.urlopen(_probe_request(url), timeout=3) as response:
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except Exception as exc:
        _say_once("http probe " + where, exc)     # None stays the answer
        touch.note("http probe", started, url=where, failed=type(exc).__name__)
        return None
    touch.note("http probe", started, url=where, status=status)
    return status


def _http_size(url: str) -> tuple[int | None, int | None]:
    """קוד תשובה **וגודל מוצהר**, בלי לקרוא את הגוף — initrd הוא עשרות
    מגהבייט, ומסך בריאות אינו מושך אותם. גודל שלא הוצהר חוזר `None`,
    שאינו 0 ואינו "בסדר".

    #3126 (A-NET-32): ``touch http size`` -- the time to the answer, the code and the DECLARED bytes
    (``declared=unknown`` when the server did not say, never 0); a probe that did not answer says ``failed=<kind>``."""
    started, where = time.monotonic(), url.split("?")[0]
    try:
        with urllib.request.urlopen(_probe_request(url), timeout=5) as response:
            length = response.headers.get("Content-Length")
            status, size = response.status, int(length) if str(length).isdigit() else None
    except urllib.error.HTTPError as exc:
        touch.note("http size", started, url=where, status=exc.code, declared="unknown")
        return exc.code, None
    except Exception as exc:
        touch.note("http size", started, url=where, failed=type(exc).__name__)
        return None, None
    touch.note("http size", started, url=where, status=status, declared="unknown" if size is None else size)
    return status, size


def boot_asset_problems(probe, server_base: str) -> list[str]:
    """vmlinuz ו-initrd.img — כפי שהתחנה מושכת אותם, לא כפי שהם בדיסק.

    בהתקנה נקייה (#332) שניהם החזירו 404 בזמן שהשורה הייתה ירוקה.
    הראיה כאן חיובית ומורכבת משניים — **200 וגם** גודל שאינו יכול
    להיות גוף שגיאה — ומי מהם נכשל נאמר בשמו.
    """
    problems = []
    for name in BOOT_ASSETS:
        status, size = probe(server_base.rstrip("/") + "/boot/" + name)
        if status is None:
            problems.append(f"{name}: הבדיקה עצמה לא רצה (השרת לא ענה)")
        elif status != 200:
            problems.append(f"{name}: {status} מ-/boot")
        elif size is None:
            problems.append(f"{name}: 200 בלי גודל מוצהר — הבדיקה לא רצה")
        elif size < MIN_ASSET_BYTES:
            problems.append(f"{name}: {size} בייטים בלבד — אינו קובץ אתחול")
    return problems


def port_owner(ss_output: str, port: int) -> str | None:
    """מי מאזין על פורט UDP — שם התהליך מתוך ss -ulnp, או None."""
    for line in ss_output.splitlines():
        if f":{port} " not in line and not line.rstrip().endswith(f":{port}"):
            continue
        if '"' in line:
            return line.split('"')[1]
        return "?"
    return None


def _offset_he(offset_ms: float) -> str:
    if abs(offset_ms) >= 1000:
        return f"השעון {'מקדים' if offset_ms > 0 else 'מאחר'} ב-{abs(offset_ms) / 1000:.0f} ש'"
    return f"סטייה {offset_ms:+.3f} ms"


def _ago_he(seconds: int) -> str:
    return (f"{seconds} ש'" if seconds < 120 else f"{seconds // 60} דק'" if seconds < 7200
            else f"{seconds // 3600} שע'")


def manual_time_check(set_at: str, zone: str, now: datetime) -> dict:
    """#2765: the operator chose "no time server" (a machine without internet) -- information, never a
    problem, and not counted in "needs attention". Rule 5 still holds: the row says the time is NOT
    measured against anything. MFA codes (+-30 s) and the TLS certificate's validity lean on this clock,
    so the date it was set is shown, and how old it is once that is long (still `info`: Nadav 09/11)."""
    parts = ["שעה ידנית (בלי שרת זמן)"]
    if set_at:
        parts.append(f"הוגדרה לאחרונה {timesync.local_text(set_at, zone)}")
        age = timesync.manual_age_days(set_at, now)
        if age is not None and age >= timesync.MANUAL_STALE_DAYS:
            parts.append(f"עברו {age} ימים — כדאי לוודא שהשעה עדיין נכונה")
    else:
        parts.append("מועד ההגדרה לא ידוע")
    parts.append("קודי MFA ותוקף תעודת TLS נשענים על השעה הזו")
    return check("time_sync", "שעון", "info", " · ".join(parts))


UNSYNC_WHY = {"no_gateway": "בשרת אין שער ברירת מחדל — שרתי הזמן לא נגישים",
               "no_dns": "בשרת אין DNS — שמות שרתי הזמן לא יתורגמו"}


def _sample_limit_s(sample: dict | None) -> int | None:
    """#2800: how old the freshest sample may be before the row stops being green: two poll
    intervals and a margin for the reply. None = the poll interval is not known."""
    if not isinstance(sample, dict):
        return None
    poll = sample.get("poll_s")
    return 2 * poll + 10 if isinstance(poll, int) and isinstance(sample.get("age_s"), int) else None


def time_sync_check(status: dict | str, legacy_sync: str | None = None) -> dict:
    # Compatibility for callers from before #1773; the live route uses the
    # structured measurement above, including its explicit unknown state.
    if isinstance(status, str):
        status = {"synchronized": (legacy_sync == "yes" and status == "active") if legacy_sync else None,
                  "server": "chrony" if status == "active" else None,
                  "offset_ms": None}
    # #1814: source · synchronized or not · offset. The offset's size decides too: over
    # 1 s chrony should already have stepped (makestep 1.0 -1), and from 30 s TOTP codes
    # no longer match (±30 s) -- every MFA login fails, so that is `bad`, not `warn`.
    synchronized = status.get("synchronized")
    if synchronized is None:
        return check("time_sync", "שעון", "off", "לא נבדק")
    parts = [f"מקור {status.get('server') or 'לא ידוע'}", "מסונכרן" if synchronized else "לא מסונכרן"]
    stale = False
    if synchronized:
        offset = status.get("offset_ms")
        parts.append("סטייה לא נמדדה" if offset is None else _offset_he(offset))
        # #2800: right after a resume chrony still says "synchronised" from its old estimate; the
        # evidence is how long ago the freshest source was really heard (Nadav 12/11). Older than
        # twice its poll interval = no fresh sample, and the row is not green. No sample or no poll
        # in the status = the age is not known; that is not "stale", and not "fresh" either, so the
        # row stays as it was (the tracking figure above).
        sample = status.get("last_sample")
        limit = _sample_limit_s(sample)
        if limit is not None and isinstance(sample, dict) and sample["age_s"] > limit:
            stale = True
            parts.append(f"אין דגימה טרייה מ-{sample['server']}: האחרונה לפני {_ago_he(sample['age_s'])}")
    else:
        # #2796: unsynchronised, chronyc's "System time" is the estimate from chrony's last
        # clock update, not a measurement: after a resume it read -0.019 ms for 5 minutes
        # while the clock was 352 s behind. It is not shown. The freshest real sample from
        # `chronyc sources` is, named as such with its source and age, and it decides `bad`.
        parts.append("סטייה לא ידועה (אין מקור זמן נבחר)")
        why = UNSYNC_WHY.get(status.get("network_reason"))   # #2869: the cause, when the server can see it
        if why:
            parts.append(why)
        sample = status.get("last_sample")
        offset = sample["offset_ms"] if sample else None
        if sample:
            parts.append(f"דגימה אחרונה מ-{sample['server']} לפני {_ago_he(sample['age_s'])}: "
                         f"{_offset_he(offset)}")
    if offset is not None and abs(offset) >= 30_000:
        return check("time_sync", "שעון", "bad", " · ".join(parts + ["קודי MFA לא יתקבלו"]))
    steady = synchronized and not stale and (offset is None or abs(offset) < 1000)
    return check("time_sync", "שעון", "ok" if steady else "warn", " · ".join(parts))


def live_chunk_sender_pids(root: Path = Path("/proc")) -> list[int] | None:
    """PIDs של `chunkcast send` חיים. None = לא הצלחנו לסרוק (#439). `root` -- לבדיקות.

    לפי שורת הפקודה ולא לפי `comm`: `chunkcast b3list` (גזירת האינדקס אחרי קליטה) הוא אותו בינארי, רץ בלי
    סבב, ואינו שולח -- הוא לא יתום."""
    if not root.is_dir():
        return None
    try:
        entries = list(root.iterdir())
    except OSError:
        return None
    found: list[int] = []
    saw = False
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        saw = True
        if len(argv) > 1 and argv[0].rsplit(b"/", 1)[-1] == b"chunkcast" and argv[1] == b"send":
            found.append(int(entry.name))
    return sorted(found) if saw else None


def _hook_pids(hooks: dict) -> list[int] | None:
    getter = hooks.get("chunk_sender_pids")
    if getter is None:
        return None
    try:
        return getter()
    except Exception:  # noqa: BLE001 — בדיקה שנפלה אינה "לא רץ"
        return None


def _send_in_progress(ctx) -> bool:
    engine = getattr(ctx, "chunk", None)
    try:
        status = engine.status() if engine is not None else None
    except Exception:  # noqa: BLE001 — status שנפל אינו "אין סבב"
        status = None
    if status and status.get("state") in ("starting", "sending", "repairing"):
        return True
    try:
        return ctx.conn.execute(
            "SELECT 1 FROM sessions WHERE state = 'running' LIMIT 1"
        ).fetchone() is not None
    except Exception:  # noqa: BLE001
        return False


def sender_check(pids: list[int] | None, live_round: bool) -> dict:
    """רץ עם סבב → warn; רץ בלי סבב → bad; לא רץ → ok. לא הורג (#439).

    None (הבדיקה לא רצה) אינו ok: "לא רץ" הוא הירוק, ואי-בדיקה שנראית
    כמו ירוק היא בדיוק עיקרון 5.
    """
    label = "משדר chunkcast"
    if pids is None:
        return check("chunk_sender", label, "bad",
                     "לא הצלחנו לבדוק אם chunkcast send רץ — אין לדעת אם נשאר יתום")
    if not pids:
        return check("chunk_sender", label, "ok", "לא רץ")
    shown = ", ".join(f"PID {p}" for p in pids)
    if live_round:
        return check("chunk_sender", label, "warn",
                     f"רץ ({shown}) — יש סבב פתוח")
    return check("chunk_sender", label, "bad",
                 f"רץ בלי סבב ({shown}) — יתום אחרי סגירה, יש לעצור אותו")


def tftp_file_problems(root: Path) -> list[str]:
    """#1817: dnsmasq needs o+r on files and o+x along the whole path.

    The server may run as root: its own access is not evidence for dnsmasq.
    Inspect both the requested path and symlink targets; never change modes.
    """
    problems, missing = [], []
    checked_dirs = set()
    for name in BOOT_FILES:
        path = (root / name).absolute()
        directories = list(reversed(path.parents))
        try:
            resolved = path.resolve(strict=True)
            directories += list(reversed(resolved.parents))
        except FileNotFoundError:
            missing.append(name)     # the pre-#1817 message, by name
            continue
        except (OSError, RuntimeError) as exc:
            # #2510: ה-strerror ליומן השרת; בשורת הבריאות — הנתיב שלנו ומשפט קבוע.
            log.warning("tftp check of %s: %s", path, exc)
            problems.append(f"לא ניתן לבדוק {path} — הפרטים ביומן השרת")
        for directory in directories:
            if directory in checked_dirs:
                continue
            checked_dirs.add(directory)
            try:
                mode = directory.stat().st_mode
            except OSError as exc:
                log.warning("tftp check of %s: %s", directory, exc)
                problems.append(f"לא ניתן לבדוק {directory} — הפרטים ביומן השרת")
                continue
            if not stat.S_ISDIR(mode) or not mode & stat.S_IXOTH:
                problems.append(
                    f"{directory} (mode {stat.S_IMODE(mode):04o}): "
                    "נדרשת תיקייה עם o+x עבור dnsmasq")
        try:
            mode = path.stat().st_mode
        except OSError as exc:
            log.warning("tftp check of %s: %s", path, exc)
            problems.append(f"לא ניתן לבדוק {path} — הפרטים ביומן השרת")
            continue
        if not stat.S_ISREG(mode) or not mode & stat.S_IROTH:
            problems.append(
                f"{path} (mode {stat.S_IMODE(mode):04o}): "
                "נדרש קובץ רגיל עם o+r עבור dnsmasq")
    return ([f"חסרים ב-{root}: {', '.join(missing)}"] if missing else []) + problems


def collect(ctx, hooks: dict, server_base: str) -> list[dict]:
    results = []
    reboot_detail = auto_reboot.health_detail(ctx)
    results.append(check("auto_reboot", "הפעלה מחדש הבאה",
                         "bad" if reboot_detail == "המתזמן אינו רץ" else "not_applicable",
                         reboot_detail))
    ss_out = hooks["ss"]()

    if hooks.get("time_synchronized") is not None:  # legacy injected test hook
        sync = {"synchronized": hooks["time_synchronized"]() == "yes",
                "server": "chrony" if hooks["unit_active"]("chrony") == "active" else None,
                "offset_ms": None}
    else:
        sync = hooks["timesync_status"]() if hooks.get("timesync_status") else {"synchronized": None}
    if timesync.is_manual(ctx.conn):   # #2765: chosen by the operator; a chosen time server that is silent is still a problem
        results.append(manual_time_check(timesync.manual_at(ctx.conn), tz_setting.zone_name(ctx.conn),
                                         hooks["now"]() if hooks.get("now") else datetime.now(dt_timezone.utc)))
    else:
        results.append(time_sync_check(sync))
    results.append(db_space_check(hooks["db_free"](getattr(ctx, "data_dir", None)),
                                  last_disk_full()))
    # #4115: המתנה לנעילת הכתיבה. hook שלא הוזרק (בדיקות עם hooks בנויים ביד) = אין שורה; hook שנכשל = "לא נבדק".
    if hooks.get("write_wait") is not None:
        try:
            results.append(write_lock_check(hooks["write_wait"]()))
        except Exception:                      # noqa: BLE001 -- שורה אחת אינה מפילה את מסך הבריאות
            log.exception("health: write_wait failed")
            results.append(write_lock_check(None))
    # #1895/#1956: גיבוי המסד — "ישן" אחרי יום ושעתיים, אדום על כשל, כתום כשהוא על כונן המסד.
    results.append(backup_job.health_check(ctx.conn, getattr(ctx, "data_dir", None),
                                           hooks["unit_active"](backup_job.TIMER_UNIT)))

    # #1088: רשת ההפצה — טרם הוגדרה היא מצב **מוצהר** אחרי התקנה נקייה,
    # לא כשל: השורה אומרת מה לעשות, ובדיקות ה-PXE שתלויות בה (TFTP,
    # dnsmasq, השרת בכתובת ההפצה) הופכות ל"לא רלוונטי עדיין" ולא לאדום
    # שמכסה על הבעיה האמיתית. כשהיא מוגדרת — אין שורה, והבדיקות כרגיל.
    deploy_hook = hooks.get("deploy")
    deploy_state = deploy_hook() if deploy_hook else None
    unconfigured = deploy_state is not None and not deploy_state.configured
    if unconfigured:
        results.append(check("deploy_net", "הגדר את רשת ההפצה", "warn",
                             deploy_state.public()["hint"]))

    # #1088: כתובת כרטיס השרתים — DHCP ומתי החכירה פגה, או סטטי.
    servers_nic_hook = hooks.get("servers_nic")
    servers_nic = servers_nic_hook() if servers_nic_hook else None
    if servers_nic is not None:
        results.append(check("servers_nic", "כתובת השרתים", *servers_nic))

    # #389: אחסון מרוחק על כרטיס ההפצה. hook שלא הוזרק = אין שורה; אין אחסון מרוחק = אין שורה.
    if hooks.get("storage_egress") is not None and deploy_state is not None and deploy_state.configured:
        try:
            row = nic_share.health_row(ctx.conn, deploy_state.interface, hooks["storage_egress"])
        except Exception:                      # noqa: BLE001 -- שורה אחת אינה מפילה את מסך הבריאות
            log.exception("health: storage_nic failed")
            row = check(nic_share.ROW_ID, nic_share.LABEL, "unknown", "הבדיקה נכשלה — הפרטים ביומן השרת")
        if row is not None:
            results.append(row)

    # #3064 (K12/K13): המוח מסביר — כמה גלים השרת מחזיק לפי המעבד, ואם השירותים שהסבב צריך פעילים. hook שלא הוזרק
    # (בדיקות, הרצה ישירה) = אין שורה; כשל = "לא נבדק", לא שורה ירוקה.
    for key, label, applicable in (("brain_cpu", "כוח העיבוד של השרת (המוח)", True),
                                   ("brain_services", "שירותי השרת שהסבב צריך", not unconfigured)):
        if hooks.get(key) is None:
            continue
        try:
            results.append(hooks[key]() if applicable else check(key, label, "not_applicable", NOT_APPLICABLE))
        except Exception:                      # noqa: BLE001 -- שורה אחת אינה מפילה את מסך הבריאות
            log.exception("health: %s failed", key)
            results.append(check(key, label, "unknown", "הבדיקה נכשלה — הפרטים ביומן השרת"))

    # פורט 67 — DHCP. פנוי זה מצב לגיטימי (עוד לא הוגדר מהקונסולה).
    owner = port_owner(ss_out, 67) if ss_out else None
    if unconfigured:
        results.append(check("dhcp_port", "פורט 67 (DHCP)", "not_applicable",
                             NOT_APPLICABLE))
    elif not ss_out:
        results.append(check("dhcp_port", "פורט 67 (DHCP)", "off",
                             "אי אפשר לבדוק כאן (ss לא זמין)"))
    elif owner is None:
        results.append(check("dhcp_port", "פורט 67 (DHCP)", "warn",
                             "אף אחד לא מאזין — DHCP עוד לא הודלק מלשונית הרשת"))
    elif owner == "dnsmasq":
        results.append(check("dhcp_port", "פורט 67 (DHCP)", "ok", "dnsmasq מאזין"))
    else:
        results.append(check("dhcp_port", "פורט 67 (DHCP)", "bad",
                             f"תפוס על ידי {owner} — יתנגש עם dnsmasq"))

    # פורט 69 — TFTP. בלעדיו אין שרשרת אתחול.
    owner = port_owner(ss_out, 69) if ss_out else None
    if unconfigured:
        results.append(check("tftp_port", "פורט 69 (TFTP)", "not_applicable",
                             NOT_APPLICABLE))
    elif not ss_out:
        results.append(check("tftp_port", "פורט 69 (TFTP)", "off",
                             "אי אפשר לבדוק כאן (ss לא זמין)"))
    elif owner is None:
        results.append(check("tftp_port", "פורט 69 (TFTP)", "bad",
                             f"אף אחד לא מגיש TFTP — מחשבים לא יעלו ב-PXE · {_tftp_unit_he(hooks)}"))
    elif owner == "dnsmasq":
        results.append(check("tftp_port", "פורט 69 (TFTP)", "ok",
                             f"dnsmasq מגיש · {_tftp_unit_he(hooks)}"))
    else:
        results.append(check("tftp_port", "פורט 69 (TFTP)", "warn",
                             f"מוגש על ידי {owner}, לא על ידי dnsmasq"))

    # dnsmasq עצמו.
    # #3488: dnsmasq הוא ה-DHCP; ה-TFTP ביחידה imagesrv-tftp. השורה מראה את שתיהן, כי "אין DHCP" אינו "TFTP כבוי".
    active = hooks["unit_active"]("dnsmasq")
    tftp_unit = _tftp_unit_he(hooks)
    results.append(
        check("dnsmasq", "שירות dnsmasq", "not_applicable", NOT_APPLICABLE)
        if unconfigured
        else check("dnsmasq", "שירות dnsmasq", "ok", f"רץ · {tftp_unit}") if active == "active"
        else check("dnsmasq", "שירות dnsmasq", "off",
                   f"כלי ניהול השירותים אינו זמין כאן, ולכן מצב השירות לא נבדק · {tftp_unit}") if not active
        else check("dnsmasq", "שירות dnsmasq", "bad",
                   _dnsmasq_down_detail(active, hooks.get("dnsmasq_journal", lambda: "")())
                   + f" · {tftp_unit}"))

    # שרשרת האתחול, משני קצותיה: הקבצים על שורש ה-TFTP, ומיד אחריהם
    # הקרנל וה-initramfs כפי שהתחנה מושכת אותם ב-HTTP (#333).
    root = hooks["tftp_root"]()
    # #3486: ה-/boot מוגש ממאזין משלו, וזה הוא ש-GRUB פונה אליו — לא פורט הסוכן.
    boot_id, boot_base = boot_listener(hooks, server_base)
    problems = [] if unconfigured else tftp_file_problems(root)
    if not unconfigured:
        problems += boot_asset_problems(hooks["http_size"], boot_base)
    if unconfigured:
        results.append(check("boot_files", "קבצי האתחול", "not_applicable",
                             NOT_APPLICABLE))
    elif not problems:
        results.append(check("boot_files", "קבצי האתחול", "ok",
                             f"shim, GRUB והתפריט הקבוע נמצאים ב-{root}, "
                             "ו-vmlinuz ו-initrd.img נמשכו מ-/boot בגודל מלא"))
    else:
        results.append(check("boot_files", "קבצי האתחול", "bad",
                             " · ".join(problems) + " — הריצו את המתקין"))

    # #329: המתקין מעתיק את ה-shim פעם אחת ולא מעדכן. מיקרוסופט
    # דוחפת עדכוני SBAT שמבטלים shim ישן, ואז **כל הצי** מפסיק לעלות
    # ב-PXE בבת אחת — בלי שנגענו בכלום. `apt upgrade` אינו מספיק:
    # הוא מעדכן את /usr/lib/shim, לא את העותק כאן.
    src, tftp = hooks["shim_src"](), root / "bootx64.efi"
    a, b = _sha256(src), _sha256(tftp)
    if a and b and a == b:
        results.append(check("shim_fresh", "עדכניות ה-shim", "ok",
                             "העותק ב-TFTP תואם למה שהמערכת מספקת"))
    elif a and b:
        results.append(check("shim_fresh", "עדכניות ה-shim", "bad",
                             f"{tftp} ישן מ-{src} — הריצו את המתקין מחדש"))
    else:
        results.append(check("shim_fresh", "עדכניות ה-shim", "unknown",
                             f"לא ניתן לקרוא {src if not a else tftp} — לא נבדק"))

    # השרת עצמו, בכתובת שהלקוחות רואים. הקונסולה שקוראת את זה כבר מדברת
    # איתנו — הבדיקה היא שהכתובת הציבורית (זו שב-GRUB) אכן עונה.
    # #996: פורט שהמפעיל כיבה בדף הפורטים הוא "כבוי", לא "לא עונה" —
    # שני מצבים שונים, ורק השני הוא תקלה.
    if unconfigured:
        status = "unconfigured"
    elif not ports.enabled(ctx.conn, boot_id):
        status = "disabled"
    else:
        status = hooks["http_get"](boot_base.rstrip("/") + "/boot/menu?mac=00:00:00:00:00:00")
    if status == "unconfigured":
        results.append(check("server", "השרת בכתובת ההפצה", "not_applicable",
                             NOT_APPLICABLE))
    elif status == "disabled":
        results.append(check("server", "השרת בכתובת ההפצה", "off",
                             ("פורט ה-/boot של GRUB (7711)" if boot_id == "http_grub"
                              else "פורט הסוכן (7712)")
                             + " כבוי על ידי המפעיל בדף הפורטים — "
                             "תחנות לא יגיעו לתפריט עד שיודלק"))
    elif status == 200:
        results.append(check("server", "השרת בכתובת ההפצה", "ok",
                             f"{boot_base} עונה על תפריט האתחול"))
    elif status is None:
        results.append(check("server", "השרת בכתובת ההפצה", "bad",
                             f"{boot_base} לא עונה — מחשבים לא יגיעו לתפריט"))
    else:
        results.append(check("server", "השרת בכתובת ההפצה", "warn",
                             f"{boot_base} החזיר {status}"))

    # `chunkcast send` חי בלי סבב הוא יתום שתופס את פורט ההפצה (#439).
    # הבדיקה מזהה ומראה — היא אינה הורגת: ההריגה שייכת לנתיב הסגירה.
    results.append(sender_check(_hook_pids(hooks), _send_in_progress(ctx)))

    # כרטיסי הרשת — כמה מחוברים, וכמה מגישים DHCP (לפי ההגדרות השמורות).
    nics = hooks["interfaces"]()
    up = [n["name"] for n in nics if n.get("state") == "up"]
    serving = [
        row["key"].removeprefix(dhcp.SETTING_PREFIX)
        for row in ctx.conn.execute(
            "SELECT key, value FROM settings WHERE key LIKE ?",
            (dhcp.SETTING_PREFIX + "%",),
        )
        if '"enabled": true' in row["value"] or '"proxy": true' in row["value"]
    ]
    if not nics:
        results.append(check("nics", "כרטיסי רשת", "bad", "לא נמצאו כרטיסים"))
    elif not up:
        results.append(check("nics", "כרטיסי רשת", "warn",
                             "אף כרטיס לא מחובר (כבל?)"))
    else:
        detail = f"מחוברים: {', '.join(up)}"
        detail += f" · DHCP פעיל על: {', '.join(serving)}" if serving \
            else " · DHCP לא הודלק על אף כרטיס"
        results.append(check("nics", "כרטיסי רשת", "ok", detail))

    # #1810: כרטיס ההפצה נשמר **כשם** (nft, dnsmasq, כרטיס השידור). שם שהשתנה
    # (שדרוג דביאן, vNIC חדש, כרטיס שהוחלף) — הכול נטען ושום דבר לא נתפס.
    # כרטיס שנשמר ב-DB (`deploy:interface`) בלי שהמצב "הוגדר" הוא בדיוק המקרה
    # שבו השם השתנה באתחול: `resolve` רואה שאין כתובת על אף כרטיס ומחזיר
    # "לא הוגדר". "לא הוגדר" ו"הוגדר על כרטיס שאינו קיים" הם שני מצבים שונים,
    # והשני תקלה גלויה (עיקרון 5) — לא נקפל אותו לאזהרה "לא הוגדרה".
    configured_if = deploy_state.interface if deploy_state is not None and deploy_state.configured else None
    stored_if = deploy_net.stored(ctx.conn)[0] if unconfigured else None
    deploy_if = configured_if or stored_if
    names = [n["name"] for n in nics]
    if deploy_if and not nics:
        results.append(check("deploy_nic", "כרטיס ההפצה", "unknown",
                             f"רשימת הכרטיסים ריקה — לא נבדק אם {deploy_if} קיים"))
    elif deploy_if and deploy_if not in names:
        results.append(check("deploy_nic", "כרטיס ההפצה", "bad",
                             f"כרטיס ההפצה {deploy_if} לא קיים במערכת (יש: "
                             f"{', '.join(names)}) — DHCP, TFTP וחומת האש מפנים "
                             "לשם שאינו קיים; " + (
                                 # #4164: מוגדר = הלשונית "רשת הפצה" קיימת והכפתור מוסתר; לא מוגדר (רק שם שמור) = הכפתור, והלשונית אינה (#4026)
                                 "בחרו כרטיס בלשונית רשת הפצה" if configured_if else
                                 f"בעמוד הרשת לחצו על \"{deploy_net.SETUP_BUTTON}\" ובחרו כרטיס")))
    elif configured_if:
        results.append(check("deploy_nic", "כרטיס ההפצה", "ok",
                             f"{configured_if} קיים במערכת"))

    # #1074: חומת האש שהמתקין כותב — שלושה מצבים, לא "חסר = כבוי".
    fw_state, fw_detail = ports.firewall_status(hooks["nft_ruleset"](), names)
    results.append(check("firewall", "חומת אש", fw_state, fw_detail))

    # #1972: querier ברשת ההפצה — פעיל / יש querier אחר / כבוי. #1973: מצב ה-UPS.
    if hooks.get("igmp_querier"):
        results.append(check("igmp_querier", "שאילתות IGMP", *hooks["igmp_querier"]()))
    if hooks.get("rogue_dhcp"):
        results.append(check("rogue_dhcp", "שרת DHCP זר", *hooks["rogue_dhcp"]()))
    if hooks.get("ups"):
        results.append(check("ups", "UPS", *hooks["ups"]()))
    if hooks.get("agent_tls_ca"):
        results.append(check("agent_tls_ca", "תעודת ה-CA של ערוץ הסוכן", *hooks["agent_tls_ca"]()))
    if hooks.get("agent_tls"):
        results.append(check("agent_tls", "ערוץ הסוכן (TLS)",
                             *_agent_tls_status(ctx, hooks, server_base, unconfigured)))

    # #2454: סיסמת ה-GRUB של השרת — צהוב עד שמנהל סימן שנשמרה מחוץ לשרת.
    grub_reminder = hooks["grub_password"]() if hooks.get("grub_password") else None
    if grub_reminder:
        results.append(check("grub_password", "סיסמת GRUB", *grub_reminder))

    # #2452: האם ה-GRUB של השרת עצמו נעול (`grub_lock_state.lock_status`) — נעול / פתוח / לא נבדק. לא תזכורת הסיסמה.
    grub_lock = hooks["grub_server_lock"]() if hooks.get("grub_server_lock") else None
    if grub_lock:
        results.append(check("grub_server_lock", "נעילת GRUB של השרת", *grub_lock))

    # #1372: מארח שאינו מוכן ל-VM הוא אזהרה בשם — לא שקט ירוק אחרי עדכון.
    if hooks.get("vm_host"):
        results.append(check("vm_host", "עדכון ב-VM", *hooks["vm_host"]()))

    # #3502: אימג'ים בלי אינדקס או רשימת BLAKE3 -- הגל שלהם ימתין, והמפעיל רואה כמה ובערך כמה זמן.
    from server.library import indexwait as _indexwait
    results.extend(_indexwait.health_checks(ctx))

    # #1846: האבדן ברשת ההפצה מול הבסיס שלה — שורה לכל כרטיס הפצה שנמדד עליו גל.
    from server.learn import netloss as _learn_netloss
    results.extend(_learn_netloss.health_checks(ctx.conn))
    # #1847: מכונה שלא מתעוררת מ-WoL — רצף של הערות בלי תשובה.
    from server.learn import wol as _learn_wol
    results.extend(_learn_wol.health_checks(ctx.conn))
    # #1848: שלב אתחול שהתארך פי 2 מהבסיס של המכונה, ולפני/אחרי עדכון.
    from server.learn import boot as _learn_boot
    results.extend(_learn_boot.health_checks(ctx.conn))
    # #1884: דיסק הספרייה בגל האחרון — קצב ולחץ I/O.
    from server.learn import server_io as _server_io
    results.extend(_server_io.health_checks(ctx.conn))
    # #1886: המקום הפנוי לאורך זמן — "מתמלא בעוד ~N ימים".
    from server.storage import history as _storage_history
    results.extend(_storage_history.health_checks(ctx.conn))
    # #1889: סיכום שבועי של ההמתנה למפעיל — המלצה לאדם, לא פעולה.
    from server.learn import waits as _learn_waits
    results.extend(_learn_waits.health_checks(ctx.conn))

    # #1066: שורה לכל מיקום אחסון — מחובר / לא נגיש / מנותק / לא נבדק.
    from server.storage import locations as _storage_locations
    results.extend(_storage_locations.health_checks(ctx))
    # #1989: שורה לכל מערך RAID — תקין / פגוע / בבנייה מחדש (עם אחוז).
    results.extend(raid_status.health_checks(hooks.get("mdstat"), hooks.get("raid_declared"), hooks.get("mounts")))
    # #3007: SMART של הדיסקים של השרת עצמו (מערכת, ספרייה) — `server_disks.Cached`; None = לא הוזרק.
    if hooks.get("server_disks"):
        results.extend(hooks["server_disks"]())

    # #855: שומר הזהות — מתג כבוי הוא מצב מוצהר שנאמר כאן, וקובץ חכירות
    # שאינו נקרא הוא "כל hello מסורב", לא שקט.
    if unconfigured:
        results.append(check("identity", "זהות מכונה", "not_applicable",
                             NOT_APPLICABLE))
    else:
        results.append(check("identity", "זהות מכונה",
                             *identity.health_status(ctx.conn, getattr(ctx, "leases", None))))

    # ואחרונות, כי אורכן משתנה: מי נופל לסוכן בלולאה עכשיו (#112), ומי
    # מדבר עם השרת מרשת שאינה וילן ההפצה (#137). שתי רשימות נפרדות —
    # פנייה מרשת אחרת אינה לולאה, ואינה נספרת כאחת.
    try:
        loops = agent_loops.current(ctx.conn)
    except Exception:  # noqa: BLE001 — שאילתה שנפלה אינה "אין לולאות"
        loops = None
    results.extend(agent_loops.loop_checks(loops))

    try:
        strangers = foreign_vlan.current(ctx.conn)
    except Exception:  # noqa: BLE001 — שאילתה שנפלה אינה "אף אחד לא פנה"
        strangers = None
    results.extend(foreign_vlan.vlan_checks(
        strangers, urlsplit(server_base).hostname or server_base))

    return results


#: הפורטים של השרת עצמו כשאין מנהל מאזינים בתהליך (create_app של
#: הבדיקות): מה ש-main.py קושר כברירת מחדל. עם מנהל (#996) הפורט
#: והכתובות נקראים ממנו, ומה שבאמת מאזין — מטבלת הסוקטים.
DEFAULT_OWN_PORTS = {"http_boot": product_ports.AGENT, "http_console": product_ports.CONSOLE,
                     "interserver": product_ports.INTERSERVER}


def _agent_tls_status(ctx, hooks: dict, server_base: str, unconfigured: bool) -> tuple[str, str]:
    """#4000: (מצב, פירוט) של ערוץ הסוכן — ראה `agent.tls.health_status`. הכתובת והפורט הם אלה שהמכונות רואות
    (כמו שורת "השרת בכתובת ההפצה"); שורה שנכשלה אינה מפילה את מסך הבריאות אלא "לא נבדק"."""
    if unconfigured:
        return "not_applicable", NOT_APPLICABLE
    try:
        listeners = hooks.get("port_listeners")
        port = (listeners.spec("http_boot")["port"] if listeners is not None and "http_boot" in listeners.ids()
                else DEFAULT_OWN_PORTS["http_boot"])
        data_dir = getattr(ctx, "data_dir", None)
        if data_dir is None:
            return "unknown", "תיקיית הנתונים של השרת לא ידועה — לא נבדק"
        host = urlsplit(server_base).hostname
        if not host:
            return "unknown", f"כתובת השרת {server_base!r} לא נקראה — לא נבדק"
        return agent_tls.health_status(data_dir, hooks["agent_tls"](),
                                       host=host, port=port, enabled=ports.enabled(ctx.conn, "http_boot"),
                                       probe_fn=hooks["agent_tls_probe"])
    except Exception:                          # noqa: BLE001 -- שורה אחת אינה מפילה את מסך הבריאות
        log.exception("health: agent_tls failed")
        return "unknown", "הבדיקה נכשלה — הפרטים ביומן השרת"


def boot_listener(hooks: dict, server_base: str) -> tuple[str, str]:
    """#3486: (מזהה הפורט, כתובת הבסיס) של מה ש-GRUB פונה אליו. עם מאזין `http_grub`
    (`--boot-port`) — הוא, באותו מארח ובפורט שלו; בלעדיו — הסוכן, כמו תמיד."""
    listeners = hooks.get("port_listeners")
    if listeners is None or "http_grub" not in listeners.ids():
        return "http_boot", server_base
    parts = urlsplit(server_base)
    host = parts.hostname or ""
    host = f"[{host}]" if ":" in host else host
    return "http_grub", f"http://{host}:{listeners.spec('http_grub')['port']}"


def _port(port_id: str, name: str, port: str, proto: str, desc: str,
          target: str, state: str, detail: str, note: str, *,
          enabled: bool | None = None, listening: bool | None = None,
          bind: list[str] | tuple | None = (), toggle: str = "none",
          toggle_url: str | None = None, confirm_word: str | None = None,
          confirm_when: str | None = None, off_means: str = "",
          **extra) -> dict:
    """שורה ב-/ports. #996 הוסיף את המתג: `enabled` (המתג השמור; None =
    אין מתג), `listening` (נמדד: True/False, None = לא נקרא כאן),
    `bind` (כתובות ההאזנה מטבלת הסוקטים; #1039: None = הטבלה לא
    נקראה ≠ `[]` = נקראה ואף אחד לא מאזין; שורה בלי סוקט בשרת לא מעבירה
    ומקבלת `[]`), `toggle` (`api`/`confirm`/
    `none`), `toggle_url` (איפה המתג חי), `confirm_word`/`confirm_when`
    (מה מקלידים ומתי: `on`/`off`), `off_means`."""
    # אזהרה לפני כיבוי לכל פורט עם מתג (נדב 19/09) — מהטבלה, אלא אם השורה
    # הביאה משלה (TFTP במצב שדרוג, למשל).
    extra.setdefault("warning_he", ports.warning_for(port_id) if toggle != "none" else None)
    return {"id": port_id, "name": name, "port": port, "proto": proto,
            "desc": desc, "target": target, "state": state, "detail": detail,
            "note": note, "enabled": enabled, "listening": listening,
            "bind": None if bind is None else list(bind), "toggle": toggle,
            "toggle_url": toggle_url, "confirm_word": confirm_word,
            "confirm_when": confirm_when, "off_means": off_means, **extra}


def _dhcp_flags(ctx) -> list[dict]:
    """(שם, enabled, proxy) לכל כרטיס עם הגדרת DHCP שמורה — אותה קריאה
    כמו `collect`, כדי ששני המסכים יסכימו מי משרת."""
    rows = []
    for row in ctx.conn.execute(
            "SELECT key, value FROM settings WHERE key LIKE ?",
            (dhcp.SETTING_PREFIX + "%",)):
        cfg = dhcp.InterfaceConfig.from_json(
            row["key"].removeprefix(dhcp.SETTING_PREFIX), row["value"])
        rows.append({"name": cfg.name, "enabled": cfg.enabled, "proxy": cfg.proxy})
    return rows


def _own_row(ctx, hooks: dict, port_id: str, ss_tcp: str, *,
             name: str, desc: str, target: str, note: str) -> dict:
    """שורה של מאזין של השרת עצמו (#996): הפורט מהמנהל (או ברירת המחדל),
    ההאזנה מטבלת הסוקטים, המתג מה-DB — ושלושת המצבים נצבעים בנפרד."""
    listeners = hooks.get("port_listeners")
    registered = listeners is not None and port_id in listeners.ids()
    port = listeners.spec(port_id)["port"] if registered else DEFAULT_OWN_PORTS[port_id]
    bind = ports.bind_addresses(ss_tcp, port)
    listening = None if bind is None else bool(bind)
    toggle, off_means = ports.OWN[port_id]
    if port_id == "interserver" and not registered:
        # 7700 עולה על משני עם --interserver-host, ועל ראשי שהקונסולה שלו על
        # כרטיס שרתים ("אתה שם?" בלבד, #1310); בלעדיהם אין מה לכבות.
        state, detail = ports.measured_state(None, listening)
        return _port(port_id, name, str(port), "tcp", desc, target, state,
                     detail + " · לא מוגדר בשרת הזה (שרת משנה: עם --interserver-host; "
                     "ראשי: כשהקונסולה על כרטיס שרתים, #1310)", note,
                     listening=listening, bind=bind, off_means=off_means)
    flag = ports.enabled(ctx.conn, port_id)
    state, detail = ports.measured_state(flag, listening)
    return _port(port_id, name, str(port), "tcp", desc, target, state, detail,
                 note, enabled=flag, listening=listening, bind=bind,
                 toggle=toggle, toggle_url=f"/api/console/ports/{port_id}",
                 confirm_word=ports.server_name(ctx.conn) if toggle == "confirm" else None,
                 confirm_when="off" if toggle == "confirm" else None,
                 off_means=off_means)


def _touch_firewall(ruleset: str | None, mcast_port: int) -> None:
    """#3126 (C-NET-09, C-NET-10): שתי שורות `touch` מהכללים שנקראו זה עתה, ובלי להחליט דבר. כמה חבילות ובייטים הכללים
    זרקו (מונים של כללי drop; כללים בלי מונים = `counted_rules=0`, "לא נמדד"), והאם פורטי המולטיקאסט שהמנוע של התהליך הזה
    תופס (`mcast_port`, ועוד אחד למשוב) פתוחים בכלל accept."""
    drops = ports.drop_counters(ruleset)
    if drops is None:
        touch.note("firewall drops", None, counted_rules="unknown")
    else:
        rules, packets, octets = drops
        touch.note("firewall drops", None, counted_rules=rules,
                   packets=packets if rules else "unknown", bytes=octets if rules else "unknown")
    opened = ports.udp_range_accepted(ruleset, mcast_port, mcast_port + 1)
    touch.note("firewall multicast ports", None, ports=f"{mcast_port}-{mcast_port + 1}",
               accepted="unknown" if opened is None else str(opened).lower())


def ports_snapshot(ctx, hooks: dict, server_base: str) -> list[dict]:
    """#822: מסך "פורטים" בקונסולה. כל שורה נקראת מהשרת — לא רשימה
    קבועה ב-JS — ומצב "לא נקרא" נאמר בפירוש כשטבלת הסוקטים לא נקראה
    (עיקרון 5: לא לצייר ירוק על מה שלא נבדק).

    #996: לכל שורה מתג — `enabled`/`bind`/`toggle`/`toggle_url`/
    `off_means` (ראה `_port`) — והשורות שחסרו: DHCP 67, בין-שרתים
    7700. `listening` ו-`bind` באים מ-`ss` (udp
    ו-tcp), לא מההגדרה."""
    ss_out = hooks["ss"]()
    ss_tcp = hooks["ss_tcp"]()
    entries = []
    dhcp_flags = _dhcp_flags(ctx)
    # בדיקת יום ראשון 21/11: לפני שרשת ההפצה הוגדרה, TFTP ו-DHCP הם "לא ישים" — כמו ב-`collect`
    # (#1088), ולא "תקלה". אחרת כרטיס "שירותים" בסקירה ודף השירותים צבעו אדום את מה שהבריאות קוראת לו לא ישים.
    deploy_hook = hooks.get("deploy")
    deploy_state = deploy_hook() if deploy_hook else None
    unconfigured = deploy_state is not None and not deploy_state.configured

    # TFTP 69 (#1013): המתג נשמר כ-`port:tftp` ומוחל דרך ה-render של
    # dnsmasq; `ports.tftp_switch` מחליט אם יש מתג בכלל (קובץ המתקין).
    # המצב הנמדד נשאר `ss`: "כבוי" (המתג) ≠ "לא מאזין" ≠ "לא נקרא".
    tftp_bind = ports.bind_addresses(ss_out, 69)
    owner = port_owner(ss_out, 69) if ss_out else None
    tftp_note = "לפתוח ב-FW: UDP 69 מוילן ההפצה לשרת"
    switch = ports.tftp_switch(ctx.conn, hooks["installer_conf"]())
    flag = switch["enabled"]
    if not ss_out:
        listening, state, detail = None, "unknown",             "טבלת הסוקטים לא נקראה (ss לא זמין) — לא ידוע אם מאזין"
    elif owner is None:
        listening = False
        state, detail = (("off", "כבוי על ידי המפעיל — לא מאזין") if flag is False
                         else ("bad", f"אף אחד לא מגיש TFTP — מחשבים לא יעלו ב-PXE · {_tftp_unit_he(hooks)}"))
    elif owner == "dnsmasq":
        listening = True
        state, detail = (("bad", "המתג כבוי אבל dnsmasq עדיין מגיש — הכיבוי לא תפס")
                         if flag is False else ("ok", f"dnsmasq מגיש · {_tftp_unit_he(hooks)}"))
    else:
        listening, state, detail = True, "warn", f"מוגש על ידי {owner}, לא על ידי dnsmasq"
    if unconfigured:
        state, detail = "not_applicable", NOT_APPLICABLE
    entries.append(_port("tftp", "TFTP", "69", "udp",
        "טוען האתחול — shim, GRUB והתפריט", "תחנות (PXE)", state, detail, tftp_note,
        listening=listening, bind=tftp_bind, **switch))

    # DHCP 67 — המתג חי ב-PUT /net/interfaces/{n} (enabled, +confirm = שם
    # הכרטיס); כאן רק החיווי וההפניה. proxy גם הוא מאזין על 67.
    dhcp_bind = ports.bind_addresses(ss_out, 67)
    dhcp_on = any(f["enabled"] or f["proxy"] for f in dhcp_flags)
    owner = port_owner(ss_out, 67) if ss_out else None
    if not ss_out:
        d_state, d_detail = "unknown", "טבלת הסוקטים לא נקראה (ss לא זמין) — לא ידוע אם מאזין"
    elif owner is not None and owner != "dnsmasq":
        d_state, d_detail = "bad", f"תפוס על ידי {owner} — יתנגש עם dnsmasq"
    else:
        d_state, d_detail = ports.measured_state(dhcp_on, owner is not None)
    if unconfigured:
        d_state, d_detail = "not_applicable", NOT_APPLICABLE
    entries.append(_port("dhcp", "DHCP", "67", "udp",
        "חלוקת כתובות ו-dhcp-boot לתחנות (dnsmasq)", "תחנות (PXE)",
        d_state, d_detail, "לפתוח ב-FW: UDP 67/68 בתוך וילן ההפצה בלבד — ברודקאסט",
        enabled=dhcp_on, listening=None if not ss_out else owner is not None,
        bind=dhcp_bind, toggle="confirm", toggle_url=ports.ELSEWHERE["dhcp"],
        confirm_when="on",
        off_means="תחנות לא יקבלו כתובת ולא dhcp-boot — אין PXE מהשרת הזה",
        interfaces=dhcp_flags))

    grub_id, grub_base = boot_listener(hooks, server_base)
    split = grub_id == "http_grub"
    http = _own_row(ctx, hooks, "http_boot", ss_tcp, name="HTTPS" if split else "HTTP",
        desc="API הסוכן" if split else "אתחול (boot/vmlinuz/initrd) ו-API הסוכן",
        target="תחנות, סוכן",
        note="לפתוח ב-FW: TCP 7712 מוילן ההפצה לשרת")
    if http["state"] == "ok" and not split:
        # מאזין ודלוק — ועכשיו גם עונה? הראיה של #822 נשארת.
        status = hooks["http_get"](
            server_base.rstrip("/") + "/boot/menu?mac=00:00:00:00:00:00")
        if status == 200:
            http["detail"] = f"{server_base} עונה על תפריט האתחול"
        elif status is None:
            http["state"], http["detail"] = "bad", f"{server_base} לא עונה"
        else:
            http["state"], http["detail"] = "warn", f"{server_base} החזיר {status}"
    entries.append(http)
    if split:
        # #3486: מאזין ה-/boot של GRUB והקושחה — פורט משלו, ובדיקת התפריט עליו.
        grub = _own_row(ctx, hooks, "http_grub", ss_tcp, name="HTTP (GRUB)",
            desc="אתחול: תפריט, קרנל ו-initrd ל-GRUB ולקושחה", target="תחנות (PXE)",
            note=f"לפתוח ב-FW: TCP {hooks['port_listeners'].spec('http_grub')['port']} מוילן ההפצה לשרת")
        if grub["state"] == "ok":
            status = hooks["http_get"](
                grub_base.rstrip("/") + "/boot/menu?mac=00:00:00:00:00:00")
            if status == 200:
                grub["detail"] = f"{grub_base} עונה על תפריט האתחול"
            elif status is None:
                grub["state"], grub["detail"] = "bad", f"{grub_base} לא עונה"
            else:
                grub["state"], grub["detail"] = "warn", f"{grub_base} החזיר {status}"
        entries.append(grub)

    # #703 (tracer 5): הקונסולה מוגשת ב-HTTPS בלבד (תעודה חתומה-עצמית).
    entries.append(_own_row(ctx, hooks, "http_console", ss_tcp, name="HTTPS",
        desc="קונסולת הניהול (TLS, תעודה עצמית)", target="דפדפן (מנהל)",
        note="לפתוח ב-FW: TCP 443 (HTTPS) מתחנת הניהול בלבד — לא לוילן הכיתות"))

    # #1303 (נדב 12/10): PXE proxy שייך לכיתות (v1.2) — `PUT /net/interfaces` מסרב לו ב-409
    # כשהן כבויות. ב-v1 אין שורת 4011 בדף הפורטים (שארית מוצגת של יכולת שאין).
    if capabilities.classrooms():
        proxy_bind = ports.bind_addresses(ss_out, 4011)
        proxy_on = any(f["proxy"] for f in dhcp_flags)
        p_state, p_detail = ports.measured_state(
            proxy_on, None if proxy_bind is None else bool(proxy_bind))
        entries.append(_port("pxe_proxy", "PXE", "4011", "udp", "PXE proxy",
            "תחנות", p_state, p_detail, "לפתוח ב-FW: UDP 4011 מוילן ההפצה לשרת",
            enabled=proxy_on, listening=None if proxy_bind is None else bool(proxy_bind),
            bind=proxy_bind, toggle="api", toggle_url=ports.ELSEWHERE["pxe_proxy"],
            off_means="ברשת עם DHCP זר תחנות לא יקבלו הפניית PXE מהשרת הזה",
            interfaces=dhcp_flags))

    sender = sender_check(_hook_pids(hooks), _send_in_progress(ctx))
    # #3173, #3871: Trident משדר את הנתונים על פורט אחד ושומע את משוב הקצב על הבא אחריו (#3512). הפורט הוא זה שהמנוע
    # של התהליך הזה באמת תופס (`ctx.chunk.port`; עם `--sender-portbase` הוא אינו של הייצור), ולא טקסט קבוע.
    mcast_port = getattr(getattr(ctx, "chunk", None), "port", None) or product_ports.TRIDENT_DATA
    mcast_range = f"{mcast_port}–{mcast_port + 1}"
    entries.append(_port("multicast", "Multicast", mcast_range, "udp",
        "שידור אימג׳ (fanout)", "תחנות", sender["state"], sender["detail"],
        f"לפתוח ב-FW: UDP {mcast_range} בתוך וילן ההפצה בלבד",
        off_means="אין מתג: זה chunkcast send של סבב פתוח, לא מאזין קבוע — "
                  "עצירת סבב היא הכיבוי (מאחורי הקלדת שם)"))

    monitor_on = monitor.stations_enabled(ctx.conn)
    entries.append(_port("monitor", "Monitor (RFB)", str(monitor.MONITOR_PORT),
        "tcp", "צפייה מרחוק במחשבי בנייה/שיכפול (#690)", "תחנות (build/cloner)",
        "warn" if monitor_on else "off",
        ("המתג monitor:stations דלוק — כל תחנה שעולה מפעילה שירות RFB"
         if monitor_on else
         "המתג monitor:stations כבוי — אף תחנה לא מפעילה שירות צפייה"),
        f"לפתוח ב-FW: TCP {monitor.MONITOR_PORT} מהשרת לוילן ההפצה — "
        "רק כשהמתג דלוק",
        enabled=monitor_on, toggle="confirm", toggle_url=ports.ELSEWHERE["monitor"],
        confirm_word=monitor.MONITOR_CONFIRM, confirm_when="on",
        off_means="אין צפייה/שליטה מרחוק במחשבי בנייה ושיכפול; אף תחנה לא "
                  "מפעילה שירות RFB"))

    ntp_bind = ports.bind_addresses(ss_out, 123)
    listening = None if ntp_bind is None else bool(ntp_bind)
    nic = getattr(ctx, "nic_services", None)
    ntp_nics = nic.current_plan()["nics"]["ntp"] if nic is not None else []
    state, detail = ports.measured_state(bool(ntp_nics), listening)
    entries.append(_port("ntp", "שרת זמן (NTP)", "123", "udp",
        "השרת מספק שעה למחשבים ברשת", "מחשבים ברשתות שנבחרו",
        state, detail, "UDP 123 נכנס רק בכרטיסים שבהם השירות דלוק",
        enabled=bool(ntp_nics), listening=listening, bind=ntp_bind,
        toggle="api", toggle_url="/api/console/net/services/{name}",
        off_means="השרת לא מספק שעה", interfaces=ntp_nics))

    entries.append(_own_row(ctx, hooks, "interserver", ss_tcp, name="HTTPS (mTLS)",
        desc="רישום וסנכרון של שרתי משנה (#740)", target="שרת ראשי/שרת משנה",
        note="לפתוח ב-FW: TCP 7700 בין השרתים בלבד"))

    ruleset = hooks["nft_ruleset"]()
    fw_state, fw_detail = ports.firewall_status(
        ruleset, [n["name"] for n in hooks["interfaces"]()])   # #1810
    _touch_firewall(ruleset, mcast_port)
    entries.append(_port("firewall", "חומת אש", "—", "nft",
        "מדיניות nftables לפי וילן שהמתקין כותב (#1074)", "השרת (host)",
        fw_state, fw_detail,
        "נכתבת בהתקנה; שדרוג אינו מפעיל אותה. --no-firewall מדלג",
        toggle="none",
        off_means="אין מתג בזמן ריצה: הכללים נכתבים בהתקנה "
                  "(deploy/nftables-rules.sh). כיבוי = nft flush / "
                  "systemctl stop nftables — מחוץ לקונסולה"))

    # #1267: לכל שורה — לאיזו רשת היא שייכת; ולשורות שחוצות רשתות (ניהול,
    # בין שרתים) — מה טבלת imagesrv של השרת אומרת על הפורט הזה. ברשת ההפצה
    # השרת מנהל את הפורטים ואין חומת אש של המכללה — אין שם ערך.
    for row in entries:
        row["network"] = ports.network_of(row["id"])
        row["firewall"], row["firewall_detail"] = (
            ports.port_firewall(ruleset, row["proto"], row["port"])
            if row["network"] in ("mgmt", "interserver", "per_nic") else (None, None))
    return entries


def create_health_router(ctx, server_base: str, hooks: dict | None = None,
                         dnsmasq_apply=None, version=None) -> APIRouter:
    """`dnsmasq_apply(what, user_id)` (#1013): מה שמתג ה-TFTP מפעיל —
    `console_dhcp.apply_dnsmasq` עם ה-hooks של ה-DHCP; None = אין.
    `version()` (#1131): תג ה-git של העץ, אותו מקור כמו `/me` — ל-`/health/live`;
    #1159: מחזיר ``update.VersionRead`` — ``update.read_version``."""
    router = APIRouter(prefix="/api/console")
    current_user, admin_only = auth.dependencies(ctx.conn)
    hooks = {**default_hooks(), **(hooks or {})}
    # #3064 (K3, B51): שער הבריאות של המוח קורא את אותן שורות בדיוק, עם אותם hooks. כל קריאה מודדת מחדש, כמו `GET /health`.
    gate_core.attach_health(ctx.conn, lambda: collect(ctx, hooks, server_base))

    @router.get("/health/live")
    def live():
        """#1131: liveness **ללא הזדהות** — המתקין (לפני שהוא מפעיל חומת אש)
        ו-`tools/server-upgrade.sh` (אחרי restart) שואלים כאן מ-loopback אם
        השרת החדש עונה, ואיזו גרסה רצה. רק `ok` וגרסה — לא מצב הבדיקות
        (`/health` נשאר admin בלבד). #1159: `version: null` תמיד בא עם
        `version_error` — "לא נקרא" אינו "אין גרסה" (עיקרון 5). **רק
        הקטגוריה** (`update.VERSION_ERRORS`): ה-endpoint ללא הזדהות, והסיבה
        המלאה — נתיבים ו-stderr — ביומן וב-`GET /update` (admin)."""
        if version is None:
            return {"ok": True, "version": None, "version_error": "not-wired"}
        ver = version()
        return {"ok": True, "version": ver.version, "version_error": ver.error}

    @router.get("/health")
    def health(response: Response, user=Depends(admin_only)):
        checks = collect(ctx, hooks, server_base)
        # אחרי המדידה, לא לפניה: "נבדק" הוא הרגע שבו התוצאות נכונות.
        response.headers[CHECKED_AT_HEADER] = now_iso()
        return checks

    @router.get("/ports")
    def list_ports(user=Depends(current_user)):
        """#822: מסך הפורטים. מחובר בלבד — בניגוד ל-/health, admin
        אינו נדרש: אלה פורטי תשתית ולא רשימת דלתות פתוחות למנהל בלבד."""
        del user
        return ports_snapshot(ctx, hooks, server_base)

    # #996: המתג לכל פורט — אותם hooks (ss/ss_tcp/port_listeners) כמו החיווי.
    router.include_router(ports.create_ports_router(
        ctx, lambda: ports_snapshot(ctx, hooks, server_base),
        hooks.get("port_listeners"), dnsmasq_apply))
    return router
