"""רשת ההפצה שמוגדרת **מהקונסולה**, לא במתקין (#1088).

הכרעת נדב (18/09): במסירה למכללה רשת ההפצה אינה מוגדרת — כרטיס השרתים
מקבל DHCP, שאר הכרטיסים "לא מוגדר", והמנהל שלו מגדיר את ההפצה מדף
"רשת": בחר כרטיס → כתובת סטטית → "הגדר כרשת הפצה" (הדלקת DHCP, עם השומר
של #53). המסלול הזה הוא **מבחן הקבלה**: הוא חייב להשלים כל מה שהמתקין
היה עושה כשהוא ידע מי כרטיס ההפצה.

מה המתקין כותב שתלוי בכרטיס ההפצה, ומי משלים אותו כאן:

| במתקין | כאן |
|---|---|
| `IMAGESRV_URL` + `--interface` ביחידה | הגדרות `deploy:url` / `deploy:interface` ב-DB — `main` קורא אותן כשאין `--server-url` |
| `grub/grub.cfg` עם כתובת הנפילה | `write_grub_cfg` — אותו `render_bootstrap` |
| `interface=<הפצה>` ב-`imagesrv.conf` | `dhcp.render(..., deploy_interface=)` בקובץ שהקונסולה כותבת |
| `systemctl enable dnsmasq` | `enable_dnsmasq` |
| nftables עם `--deploy-if` | `firewall` — המחולל רץ שוב עם שני הכרטיסים |
| — | `restart_server`: השרת עולה מחדש עם כתובת ההפצה (`server_base` נקבע בעלייה) |

**מקור הכתובת נאמר, לא מנוחש** (עיקרון 5): `source` הוא `cli` (הדגל
ביחידה — המעבדה, שרת שהותקן עם כרטיס הפצה), `console` (הוגדר מכאן) או
`none` (טרם הוגדר — הסוכן והקיוסק על loopback בלבד, ומסך הבריאות אומר
"רשת ההפצה לא הוגדרה"). כשהמקור הוא `cli` הקונסולה **מסרבת** לרשום
הפצה: ההגדרה שהייתה נכתבת ל-DB לא הייתה משפיעה על כלום, וזה בדיוק
"נשמר" שאינו "נכנס לתוקף".
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import socket
import subprocess
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from server.core import touch
from server.core.atomicfile import fsync_dir, write_atomic
from server.core.logtext import one_line
from server.db import get_setting, set_settings
from server.net.dhcp_host import list_interfaces
from server.system.timedrun import run_timed

log = logging.getLogger(__name__)

SETTING_INTERFACE = "deploy:interface"
SETTING_URL = "deploy:url"

#: הכתובת שהסוכן והקיוסק נקשרים אליה כשרשת ההפצה טרם הוגדרה — loopback,
#: כדי שמסך הבריאות והמתקין (verify-boot-payload) יוכלו לשאול אותו, ואף
#: כרטיס חיצוני לא יראה אותו (fail-closed, כמו הקונסולה ב-#770).
UNCONFIGURED_HOST = "127.0.0.1"

NFTABLES_CONF = "/etc/nftables.conf"
DNSMASQ_UNIT = "dnsmasq"
SERVER_UNIT = "imagesrv-server"
#: כמה שניות בין התשובה לקונסולה לאתחול השירות — כדי שהתשובה תצא לפני
#: שהתהליך שכתב אותה נהרג.
RESTART_DELAY_SECONDS = 3

#: #4026: the button the console shows while no deploy network exists (the "רשת הפצה" tab appears only after one is set, #3029).
#: Texts that send the operator somewhere name this button, not the tab. `tests/test_deploy_text_4026.py` pins it to console.js.
SETUP_BUTTON = "הגדרת רשת הפצה…"

Hooks = dict[str, Callable]


def missing_nic(name: str, interfaces: list[dict]) -> str | None:
    """Refuse a missing deploy NIC, including when its presence cannot be checked."""
    names = [nic["name"] for nic in interfaces]
    if not names:
        return f"רשימת כרטיסי הרשת ריקה — לא ניתן לבדוק שכרטיס ההפצה {name} קיים; לא נכתב דבר"
    if name not in names:
        return (f"כרטיס ההפצה {name} לא קיים במערכת (יש: {', '.join(names)}) — "
                "חומת האש, ה-DHCP והשידור היו מפנים לשם שאינו קיים; "
                "לא נכתב דבר. בחרו כרטיס בלשונית רשת הפצה")
    return None


def primary_ip_of(url: str, resolve: Callable | None = None) -> tuple[str | None, str | None]:
    """הכתובת שחומת האש של משני פותחת לה את 7700 → ``(ip, None)`` או ``(None, סיבה)``.

    #2160: ``--primary-url`` עם שם מארח השאיר ``primary_ip=None`` בשקט, והמחולל
    בלי ``--primary-ip`` פותח את 7700 מכל הכרטיס — חומת אש רחבה שנראית תקינה.
    כמו המתקין (``getent ahostsv4``, הראשונה): שם נפתר ל-IPv4. שם שלא נפתר
    אינו "בלי הגבלה" — זו סיבה, וחומת האש לא מחוללת מחדש עד שהיא נפתרת."""
    host = urllib.parse.urlsplit(url or "").hostname or ""
    if not host:
        return None, f"אין שם מארח בכתובת השרת הראשי ({url!r})"
    try:
        ipaddress.ip_address(host)
        return host, None
    except ValueError:
        pass
    try:
        infos = (resolve or socket.getaddrinfo)(host, None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError as exc:
        # #2510: טקסט החריגה ליומן השרת; ללקוח — משפט קבוע.
        log.warning("primary %s did not resolve: %s", one_line(host), exc)
        return None, f"השם {host} של השרת הראשי לא נפתר לכתובת — הפרטים ביומן השרת"
    for info in infos or ():
        return info[4][0], None
    return None, f"השם {host} של השרת הראשי לא נפתר לכתובת IPv4"


@dataclass(frozen=True)
class DeployState:
    """מה השרת יודע על רשת ההפצה **בריצה הזו**."""

    source: str                       # "cli" | "console" | "none"
    interface: str | None
    url: str | None

    @property
    def configured(self) -> bool:
        return self.source != "none"

    def public(self) -> dict:
        return {"configured": self.configured, "source": self.source,
                "interface": self.interface, "url": self.url,
                "hint": None if self.configured else
                f"רשת ההפצה לא הוגדרה — לחץ על \"{SETUP_BUTTON}\" בעמוד הרשת, בחר כרטיס "
                "והגדר את הרשת שלו; כתובת השרת נגזרת ממנה (#1263)"}


def stored(conn) -> tuple[str | None, str | None]:
    """(כרטיס, כתובת) כפי שנרשמו מהקונסולה, או (None, None)."""
    return (get_setting(conn, SETTING_INTERFACE) or None,
            get_setting(conn, SETTING_URL) or None)


def resolve(conn, cli_url: str | None, cli_interface: str | None) -> DeployState:
    """סדר העדיפות: הדגל ביחידה > מה שנרשם מהקונסולה > לא הוגדר."""
    if cli_url:
        return DeployState("cli", cli_interface, cli_url)
    interface, url = stored(conn)
    if interface and url:
        return DeployState("console", interface, url)
    return DeployState("none", None, None)


def record(conn, interface: str, url: str) -> None:
    """רושם את כרטיס ההפצה וכתובתו — בטרנזאקציה אחת, כמו תצורת האחסון
    (#732): כרטיס בלי כתובת או להפך הוא תצורה שנקראת כתקינה ואינה."""
    set_settings(conn, {SETTING_INTERFACE: interface, SETTING_URL: url})


def deploy_url(server_ip: str, port: int) -> str:
    return f"https://{server_ip}:{port}"


def with_agent_port(url: str, port: int) -> str:
    """#3871: כתובת ההפצה, עם הפורט שהסוכן באמת מאזין בו.

    הכתובת שנשמרה (ביחידה, ב-`deploy:url`, או ב-bootstrap שעל ה-TFTP) נושאת את הפורט של יום ההתקנה. שרת
    ששודרג מגרסה שבה פורט הסוכן היה אחר מאזין בפורט החדש, והכתובת השמורה הייתה שולחת כל תחנה (GRUB, שורת
    הקרנל) לפורט שאיש אינו מאזין בו. פורט מפורש שונה מוחלף; כתובת בלי פורט מפורש, או כתובת שלא פוענחה,
    חוזרת כמות שהיא."""
    try:
        parts = urllib.parse.urlsplit(url)
        explicit, host = parts.port, parts.hostname
    except ValueError:
        return url
    if explicit is None or explicit == port or not host:
        return url
    if ":" in host:
        host = f"[{host}]"
    return urllib.parse.urlunsplit((parts.scheme, f"{host}:{port}", parts.path, parts.query, parts.fragment))


def deploy_ip(server_base: str, state: "DeployState | None") -> str | None:
    """#968: הכתובת שהתחנות רואות — המארח של ``server_base`` (מה שב-GRUB
    ובשורת הקרנל). ``None`` כשרשת ההפצה טרם הוגדרה: אז ``server_base`` הוא
    loopback, ו-"127.0.0.1" בסקירה היה נתון מומצא (עיקרון 5). ``state``
    ``None`` = אין הקשר הפצה (בדיקות/קוד ישן) — הכתובת כפי שהיא."""
    if state is not None and not state.configured:
        return None
    from urllib.parse import urlsplit
    return urlsplit(server_base).hostname or None


# --- מה שנוגע במכונה (hooks) --------------------------------------------------


def _run(cmd: list[str], *, stdin_text: str | None = None,
         timeout: float = 30) -> tuple[bool, str, str]:
    """(הצליח, stdout, stderr). stdout ו-stderr נפרדים בכוונה: הפלט של
    מחולל חומת האש הוא stdout, ואזהרה ב-stderr אסור שתחליף אותו."""
    kwargs = ({"input": stdin_text} if stdin_text is not None
              else {"stdin": subprocess.DEVNULL})
    try:
        done = run_timed(cmd, what=" ".join(cmd[:2]), capture_output=True, text=True,
                         timeout=timeout, check=False, **kwargs)   # #3127: how long, and how it ended
    except (OSError, subprocess.SubprocessError) as exc:
        # הטקסט הגולמי של מערכת ההפעלה ([WinError 2]…) — ללוג בלבד (#1016).
        logging.getLogger(__name__).warning("deploy_net: %s failed to run: %s", cmd[:3], exc)
        return False, "", f"הפקודה {cmd[0]} לא הצליחה לרוץ — הפרטים ביומן השרת"
    return done.returncode == 0, done.stdout, (done.stderr or "").strip()


def write_grub_cfg(url: str, tftp_root: str | Path, password_hash: str = "") -> str | None:
    """`grub/grub.cfg` על שורש ה-TFTP — מאותו מחולל שהמתקין מוטמע ממנו
    (`tests/test_installer_matches_generator.py` שומר שהם זהים).

    #2437: `password_hash` הוא ה-hash של סיסמת העורך; ריק = נעול בלי סיסמה."""
    from boot.grub_menu import GrubConfig, render_bootstrap
    path = Path(tftp_root) / "grub" / "grub.cfg"
    started = time.monotonic()
    try:
        created = not path.parent.is_dir()
        path.parent.mkdir(parents=True, exist_ok=True)
        if created:
            path.parent.chmod(0o755)   # #1817: not the process umask (dnsmasq traverses it)
        # #1908: אטומי — grub.cfg חתוך הוא אף מחשב שלא מגיע לתפריט.
        # #1817: dnsmasq must also read a formerly private file, regardless of umask.
        text = render_bootstrap(GrubConfig(server_base=url, password_hash=password_hash))
        write_atomic(path, text, encoding="ascii", mode=0o644)
        # #3130 (A-CFG-05): the file the machines will read, read back -- written is not served.
        if path.read_text(encoding="ascii") != text:
            log.warning("%s read back different from what was written (%d bytes expected)", path, len(text))
            return f"{path}: הקריאה בחזרה אחרי הכתיבה שונה ממה שנכתב — הפרטים ביומן השרת"
        touch.note("grub.cfg write", started, bytes=len(text), readback="same")   # #3118 (A-CFG-05): the proof is the read-back, with its size and time
    except (OSError, ValueError) as exc:
        log.warning("%s not written: %s", path, exc)
        return f"לא ניתן לכתוב את {path} — הפרטים ביומן השרת"
    return None


_FALLBACK_LINE = re.compile(r"^set imagesrv_fallback=(\S+)$", re.M)


def refresh_grub_cfg(tftp_root: str | Path, password_hash: str, agent_port: int | None = None) -> str | None:
    """#2437: שרת משודרג נועל את ה-bootstrap שהשאיר על ה-TFTP — בעלייה.

    #2491: נכתב מחדש **בכל עלייה**, עם ה-hash של הסיסמה הנוכחית. קובץ שכבר
    נעול נשא את ה-hash של הסיסמה שהייתה בעלייה שכתבה אותו; אחרי החלפת
    `/etc/imagesrv/grub-password` ביד הוא המשיך לאמת את הסיסמה הישנה. מלח חדש
    בכל עלייה בסדר (`grub_password`). hash ריק (הסיסמה לא נקראה) = נעול בלי
    סיסמה, כמו התפריטים שהשרת מגיש באותה עלייה. הכתובת נלקחת **מהקובץ עצמו**
    (`set imagesrv_fallback=`), כך שהנעילה אינה משנה לאן התחנות פונות. #3871: הפורט
    שבקובץ הולך אחרי `agent_port`, הפורט שהסוכן מאזין בו בעלייה הזו (`with_agent_port`):
    bootstrap של גרסה עם פורט אחר היה שולח את GRUB לפורט סגור. #3486: הקורא מעביר את הפורט ש-GRUB
    פונה אליו (`DeployContext.grub_port`: מאזין ה-/boot, 7711). `None` = לא נוגעים בפורט. אין
    קובץ — אין מה לרענן (#1088: הקונסולה תכתוב אותו). קובץ שלא אנחנו כתבנו
    נשאר כמות שהוא, ונאמר.

    #3486: `port` — הפורט ש-GRUB צריך לפנות אליו (פורט ה-/boot אם יש, אחרת פורט
    הסוכן). המארח נשאר זה שבקובץ; הפורט הוא מה שהשרת הזה מאזין עליו **עכשיו**,
    ולכן גם החזרה מ-`--boot-port` לברירת המחדל מחזירה את הקובץ לפורט הסוכן.
    `None` = הפורט שבקובץ (כמו קודם)."""
    path = Path(tftp_root) / "grub" / "grub.cfg"
    try:
        text = path.read_text(encoding="ascii")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        log.warning("%s could not be read to lock it: %s", path, exc)
        return f"{path}: could not be read to lock it — details in the server log (#2437)"
    found = _FALLBACK_LINE.search(text)
    if not found:
        return (f"{path} has no 'set imagesrv_fallback=' line -- not a file this server "
                "wrote; left unlocked as it is (#2437)")
    base = f"http://{found.group(1)}"
    if agent_port is not None:
        base = with_agent_port(base, agent_port)
    return write_grub_cfg(base, tftp_root, password_hash)


def enable_dnsmasq() -> str | None:
    """המתקין לא הפעיל את dnsmasq כשלא ידע מי כרטיס ההפצה; מכאן הוא
    חייב לעלות גם באתחול הבא. ה-restart עצמו — `dhcp_host.apply`."""
    ok, out, err = _run(["systemctl", "enable", DNSMASQ_UNIT])
    return None if ok else f"systemctl enable {DNSMASQ_UNIT} נכשל: {err or out.strip()}"


#: #2440: מה ש-`regenerate_firewall` מחזיר כשהמתקין לא כתב חומת אש (`--no-firewall`,
#: או קובץ שאיבד את הכללים). זה כישלון בשם ולא הצלחה: אף כלל לא נכתב. הקוראים
#: שמתזמרים (ההשלמה, שירותים לכל כרטיס) ממשיכים בגלוי, כאזהרה, כי שרת בלי חומת
#: אש הוא מצב שהמתקין תומך בו; כל קורא אחר רואה אותו כשגיאה.
NO_FIREWALL = ("לא הותקנה חומת אש (\u200f/etc/nftables.conf אינו של ImageSrv — "
               "--no-firewall?) — אף כלל לא נכתב, וכל הפורטים פתוחים לכל כרטיס")


def firewall_installed(conf: str | Path = NFTABLES_CONF) -> bool | None:
    """האם המתקין כתב חומת אש. None = לא הצלחנו לקרוא (ואינו "לא")."""
    try:
        return "ImageSrv" in Path(conf).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return False
    except OSError:
        return None


#: #3224: מה שהמחולל כותב כשהוא מצהיר על הקבוצה (`deploy/nftables-rules.sh`).
KNOWN_MACS_DECL = "set known_macs"
#: #2220 (נדב 01/12): the two sets of the build machine's block (`build_macs`: who is a build machine; `hello_macs`: who said hello
#: lately). A ruleset with the 77xx marks but without them was written before the block: the server's `build_fw.sync` and
#: `hello_fw.touch` would fail at every start and every hello (journal only), and the block would not be active.
BUILD_MACS_DECL = "set build_macs"
HELLO_MACS_DECL = "set hello_macs"
#: #3871: the line every ruleset the generator wrote since the 77xx ports carries (`deploy/nftables-rules.sh`). A file
#: without it opens the ports of before: after the upgrade the console, the agent and Trident would be closed, and the
#: ports nothing listens on any more would stay open. It also covers what #3512 and #3173 told by their ranges (a file
#: without the feedback port, a file that still opens the removed sender's two ports): each was written before the mark.
PORTS_MARK = "# פורטים 77xx (#3871)"
#: #3486: the line a ruleset carries since `/boot` has a listener of its own. A 77xx file without it opens the agent's
#: port but not the boot port, and GRUB, which the server sends to the boot port at every start, would find it closed.
TLS_MARK = "# Agent API requires TLS (#3580)"
BOOT_MARK = "# /boot במאזין משלו (#3486)"
#: the marker `tools/server-upgrade.sh` keeps in the data dir from its first stage until the upgrade is verified or
#: rolled back (`UPGRADE_STATE`), and the key its 77xx version writes into it.
UPGRADE_MARKER = "server-upgrade.state"
UPGRADE_PORTS_KEY = "ports"
UPGRADE_PORTS_77XX = "77xx"


def upgrade_hold(data_dir: str | Path) -> str | None:
    """#3871: האם העלייה הזו היא בתוך שדרוג שמריץ סקריפט של גרסה שקדמה לפורטי 77xx.

    כפתור העדכון מריץ את `server-upgrade.sh` של התג **הישן** (#2350). הסקריפט הזה מחפש את השרת החדש בפורט
    הקונסולה הקודם, לא מוצא אותו, ומחזיר את התג הישן. אם השרת החדש כבר כתב בינתיים את חומת האש ואת ה-bootstrap
    של GRUB בפורטים החדשים, השרת הישן שחוזר נשאר סגור מאחוריהם. לכן כל עוד שדרוג כזה לא אומת, שום דבר שנשאר
    אחרי החזרה אינו נכתב. הסקריפט של 77xx כותב `"ports": "77xx"` לסמן, ואינו מעוכב.

    None = אין סמן (אין שדרוג רץ), או שהסמן של סקריפט 77xx. אחרת הסיבה, בעברית. סמן שלא נקרא אינו "אין שדרוג"
    (עיקרון 5): גם הוא סיבה, ולא כותבים על סמך ניחוש."""
    path = Path(data_dir) / UPGRADE_MARKER
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        return f"סמן השדרוג {path} לא נקרא ({exc.__class__.__name__}) — לא ידוע איזה סקריפט מריץ את השדרוג"
    if isinstance(doc, dict) and doc.get(UPGRADE_PORTS_KEY) == UPGRADE_PORTS_77XX:
        return None
    return ("השדרוג רץ בסקריפט של גרסה שקדמה לפורטי 77xx (#3871); הוא יחזיר את התג הקודם, "
            "ולכן מה שנשאר אחרי החזרה לא נכתב")


def stale_firewall(conf: str | Path = NFTABLES_CONF) -> str | None:
    """#3224, #3871: האם `/etc/nftables.conf` הוא של גרסה שקדמה ל-`known_macs`, או לפורטי 77xx.

    None = אין מה לכתוב מחדש: אין חומת אש של ImageSrv (`--no-firewall`, #2440 --
    שדרוג אינו מדליק אותה), או שהקובץ כבר מצהיר על הקבוצה ונושא את סימן הפורטים. אחרת הסיבה, בעברית.
    קובץ שלא ניתן לקרוא אינו "תקין" (עיקרון 5): הסיבה חוזרת, והקורא לא מדלג."""
    try:
        text = Path(conf).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"לא ניתן לקרוא את {conf} ({exc.__class__.__name__}) — לא ידוע אם חומת האש מעודכנת"
    if "ImageSrv" not in text:
        return None
    if KNOWN_MACS_DECL in text:
        if PORTS_MARK not in text:          # #3871: with known_macs, but the ports of before 77xx (#3512 and #3173 too)
            return (f"{conf} נכתב לפני פורטי 77xx (#3871): הוא פותח את הפורטים הקודמים, והקונסולה (443), "
                    "הסוכן ו-Trident היו נשארים סגורים")
        if BOOT_MARK not in text:           # #3486: 77xx, but /boot still on the agent's port
            return (f"{conf} נכתב לפני המאזין הנפרד של /boot (#3486): פורט האתחול (7711) סגור בו, "
                    "ו-GRUB לא היה מגיע לתפריט")
        if TLS_MARK not in text:
            return f"{conf} נכתב לפני הצפנת ערוץ הסוכן (#3580)"
        if BUILD_MACS_DECL not in text or HELLO_MACS_DECL not in text:
            return (f"{conf} נכתב לפני חסימת מחשב הבנייה (#2220): אין בו את הקבוצות build_macs ו-hello_macs, "
                    "ומחשב בנייה שעלה ל-Windows לא היה נחסם בפורטי השידור")
        return None
    return (f"{conf} הוא של גרסה קודמת: אין בו את הקבוצה known_macs, ופורטי השידור "
            "פתוחים לכל מחשב בכרטיס ההפצה")


def regenerate_firewall(repo_dir: str | Path, *, deploy_if: str | None, servers_if: str | None,
                        primary_ip: str | None = None,
                        conf: str | Path = NFTABLES_CONF,
                        services: list[tuple[str, list[str]]] | None = None,
                        proxy_interfaces: list[str] | None = None,
                        sender_portbase: int | None = None,
                        boot_port: int | None = None,
                        console_port: int | None = None,
                        console_port_also: int | None = None) -> str | None:
    """מריץ שוב את `deploy/nftables-rules.sh` עם שני הכרטיסים, בודק תחביר
    (`nft -c`), כותב ומטעין. חומת אש שלא הותקנה — לא נוגעים; הותקנה
    וכרטיס השרתים אינו ידוע — שגיאה בשם (הכללים לוילן ההפצה לא ייכתבו).

    `services` (#705): [(כרטיס, [שירותים])] — המפעיל בחר שירותים לכל כרטיס,
    והכללים נגזרים מהם בלבד (`--per-nic`); אז שני הכרטיסים אינם נדרשים.
    `proxy_interfaces` (#1829) names the interfaces configured for PXE proxy;
    UDP 4011 additionally requires a deploy/netboot rule for that interface.
    `sender_portbase`: the portbase the server was started with (`--sender-portbase`); the generator opens
    `portbase+2`..`portbase+3` (the chunk engine and its feedback port, #3512). None = the generator's own defaults (Trident, `server/core/ports.py`).
    `boot_port` (#3486): פורט מאזין ה-/boot של GRUB — כלל משלו (`--boot-port`);
    None = ברירת המחדל של המחולל (`ports.BOOT`).
    `console_port` / `console_port_also` (#5040): פורט הקונסולה שרץ עכשיו, ובזמן החלפה שממתינה לאישור גם הפורט השני
    (הכלל שלו באותו כרטיס בדיוק; הישן נסגר רק אחרי אישור, בקריאה שבלי `console_port_also`). None = ברירת המחדל של המחולל."""
    installed = firewall_installed(conf)
    if installed is None:
        return f"לא ניתן לקרוא את {conf} — חומת האש לא עודכנה"
    if not installed:
        return NO_FIREWALL          # #2440: לא "הצליח" — לא נכתב דבר
    gen = Path(repo_dir) / "deploy" / "nftables-rules.sh"
    if services is not None:
        args = ["sh", str(gen), "--per-nic"]
        for nic, names in services:
            args += ["--service", f"{nic}:{','.join(names)}"]
    elif not servers_if:
        return ("כרטיס השרתים אינו ידוע (\u200e--console-host אינו שם כרטיס) — "
                "הכללים לוילן ההפצה לא נוספו")
    else:
        args = ["sh", str(gen), "--servers-if", servers_if]
        if deploy_if:
            args[2:2] = ["--deploy-if", deploy_if]
    if primary_ip:
        args += ["--primary-ip", primary_ip]
    for nic in proxy_interfaces or []:
        args += ["--proxy-if", nic]
    if sender_portbase is not None:
        # P+2..P+3: מנוע החתיכות (P+2) ומשוב הקצב שלו (P+3, #3512). P ו-P+1 היו של השולח שהוסר (#3173), ונשארים סגורים
        args += ["--mcast-ports", f"{sender_portbase + 2}-{sender_portbase + 3}"]
    if boot_port:
        args += ["--boot-port", str(boot_port)]
    if console_port:
        args += ["--console-port", str(console_port)]
        if console_port_also:
            args += ["--console-port-also", str(console_port_also)]
    ok, ruleset, err = _run(args)
    if not ok or not ruleset.strip():
        log.warning("firewall generator failed: %s", err or "empty output")      # #3021
        return "מחולל חומת האש נכשל — הפרטים ביומן השרת"
    # #1121: candidate ליד הקובץ → `nft -c` → `nft -f candidate` → ורק אז
    # החלפה אטומית. הקובץ הישן נדרס רק אחרי שהקרנל קיבל את החדש; טעינה
    # שנכשלה מחזירה את ה-ruleset הישן מהקובץ הישן (שעדיין שם), כדי שמה
    # שרץ עכשיו ומה שיעלה אחרי reboot יהיו אותו דבר.
    conf = Path(conf)
    candidate = conf.with_name(conf.name + ".candidate")
    try:
        write_atomic(candidate, ruleset)   # #1908: עם fsync, לפני ה-replace
    except OSError as exc:
        log.warning("%s not written: %s", candidate, exc)
        return f"לא ניתן לכתוב את {candidate} — הפרטים ביומן השרת"
    try:
        ok, _out, err = _run(["nft", "-c", "-f", str(candidate)])
        if not ok:
            return f"תחביר חומת האש אינו תקין (nft -c): {err}"
        ok, _out, err = _run(["nft", "-f", str(candidate)])
        if not ok:
            restored, _o, r_err = _run(["nft", "-f", str(conf)])
            return (f"טעינת חומת האש נכשלה: {err}; {conf} לא שונה, "
                    + ("ה-ruleset הקודם הוחזר" if restored
                       else f"והחזרת ה-ruleset הקודם נכשלה גם היא: {r_err}"))
        try:
            os.replace(candidate, conf)
            fsync_dir(conf.parent)
        except OSError as exc:
            log.warning("firewall loaded but %s not replaced: %s", conf, exc)
            return f"חומת האש נטענה אך {conf} לא הוחלף — הפרטים ביומן השרת"
        return None
    finally:
        candidate.unlink(missing_ok=True)


def restart_server_later(delay: int = RESTART_DELAY_SECONDS) -> str | None:
    """אתחול השירות **אחרי** שהתשובה יצאה — יחידת systemd חולפת עם
    `--on-active`, כמו העדכון (`update.py`): תהליך-ילד היה נהרג יחד איתנו."""
    # #1121: שם יחידה ייחודי — יחידה חולפת בשם קבוע שעדיין ממתינה (3 ש')
    # הייתה מכשילה השלמה שנייה ב-"Unit already exists"; --collect מנקה.
    # uuid ולא זמן: רזולוציית השעון בווינדוס (הבדיקות) היא מילישניות.
    unit = f"imagesrv-deploy-restart-{uuid.uuid4().hex[:12]}"
    ok, out, err = _run(["systemd-run", f"--on-active={delay}",
                         f"--unit={unit}", "--collect",
                         "systemctl", "restart", SERVER_UNIT], timeout=15)
    if ok:
        return None
    log.warning("systemd-run (server restart) failed: %s", err or out.strip())     # #3091
    return "לא ניתן לתזמן אתחול לשרת — הפרטים ביומן השרת"


def default_hooks(password_hash: str = "") -> Hooks:
    return {
        "interfaces": list_interfaces,
        # #2437: אותה חתימה כמו hook מוזרק (url, root) — ה-hash נקשר כאן.
        "write_grub_cfg": lambda url, root: write_grub_cfg(url, root, password_hash),
        "enable_dnsmasq": enable_dnsmasq,
        "firewall": regenerate_firewall,
        "restart_server": restart_server_later,
    }


#: #4014: the line the server prints when the gate was told it may not read `nft` and could not. `restore-drill.sh`
#: greps it to report "firewall: not checked" instead of a silent pass.
GATE_UNCHECKED = "חומת אש: לא נבדק"


def firewall_gate(conf: str | Path = NFTABLES_CONF,
                  read_ruleset: Callable[[], str | None] | None = None,
                  *, unreadable_ok: bool = False,
                  note: Callable[[str], None] | None = None) -> str | None:
    """#2440: האם מותר לשרת לעלות ולהגיש. None = מותר; אחרת הסיבה.

    המתקין כתב חומת אש (`firewall_installed`) — אז הטבלה `inet imagesrv` חייבת
    להיות טעונה עכשיו. nftables שלא עלה באתחול (קובץ פגום, מודול חסר) השאיר
    את 7712/443/7700 פתוחים לכל כרטיס, והשרת עלה כאילו כלום. `nft` שלא נקרא
    אינו "טעונה" (עיקרון 5). שרת בלי חומת אש מותקנת (`--no-firewall`) עולה —
    זה מצב שהמתקין תומך בו, ומסך הבריאות מציג "לא נטענה".

    #4014: `unreadable_ok` (רק `--firewall-gate-unreadable-ok`, שרק תרגיל השחזור מעביר — העותק רץ כ-nobody ו-`nft`
    מסרב לו) מוותר על **דבר אחד בלבד**: "nft לא נקרא". זה לא "טעונה" — ולכן `note` מקבל את `GATE_UNCHECKED` בקול
    רם. `nft` שנקרא והטבלה לא בו עדיין חוסם, וללא הדגל (שרת אמיתי) "לא נקרא" נשאר כישלון."""
    installed = firewall_installed(conf)
    if installed is None:
        return f"לא ניתן לקרוא את {conf} — אי אפשר לדעת אם חומת האש אמורה להיות טעונה"
    if not installed:
        return None
    if read_ruleset is None:
        from server.net.ports import read_nft_ruleset    # noqa: PLC0415 — ports כבד
        read_ruleset = read_nft_ruleset
    ruleset = read_ruleset()
    if ruleset is None and unreadable_ok:
        if note:
            note(f"{GATE_UNCHECKED} (nft list ruleset נכשל, והשרת הופעל עם --firewall-gate-unreadable-ok)")
        return None
    if ruleset is None:
        return ("לא ניתן לקרוא את חומת האש (nft list ruleset נכשל) — אי אפשר לוודא "
                "שהטבלה inet imagesrv טעונה")
    if "table inet imagesrv" not in ruleset:
        return (f"חומת האש הותקנה ({conf}) אבל הטבלה inet imagesrv אינה טעונה — "
                "nftables לא עלה? (systemctl status nftables). בלעדיה כל הפורטים "
                "פתוחים לכל כרטיס, ולכן השרת אינו עולה")
    return None


def firewall_proxy_interfaces(conn) -> list[str]:
    """#1829: same saved mode and edition gate as the proxy dnsmasq instance.

    Unreadable settings propagate an error; they must not look like proxy off.
    """
    from server.net import dhcp, dhcp_configs
    configs = dhcp_configs.proxy_configs(dhcp_configs.load_configs(conn))
    names = []
    for cfg in dhcp.proxy_only(configs):
        dhcp.validate_name(cfg.name)
        names.append(cfg.name)
    return names


@dataclass
class DeployContext:
    """מה שהקונסולה צריכה כדי להשלים את ההתקנה — נבנה ב-`main` ומוזרק
    ל-runtime. `servers_interface` הוא כרטיס הניהול (`--console-host`
    כשם), ובלעדיו חומת האש אינה מחוללת מחדש."""

    state: DeployState
    agent_port: int
    tftp_root: Path
    repo_dir: Path
    servers_interface: str | None = None
    primary_ip: str | None = None
    hooks: Hooks | None = None
    #: #705: `services(deploy_if)` → [(כרטיס, [שירותים])] כשהמפעיל ערך שירותים
    #: לכרטיסים, או None (ההתנהגות של היום). בלעדיו ההשלמה הייתה כותבת חומת
    #: אש לפי שני תפקידים — ודורסת בשקט את מה שהמפעיל בחר לכל כרטיס.
    services: Callable[[str], list | None] | None = None
    #: #2160: משני שכתובת הראשי שלו לא נפתרה — חומת האש **לא** מחוללת מחדש
    #: (הכללים הקיימים נשארים), והסיבה חוזרת כשגיאה. None = אין מה לחסום.
    primary_ip_error: str | None = None
    #: #2437: ה-hash של סיסמת עורך ה-GRUB, ל-`grub/grub.cfg` שההשלמה כותבת.
    #: `create_runtime` ממלא אותו; ריק = נעול בלי סיסמה.
    grub_password_hash: str = ""
    #: #3486: פורט מאזין ה-/boot של GRUB (`--boot-port`). `main` מעביר תמיד; None =
    #: בדיקות בלי מאזין כזה (/boot על פורט הסוכן). קובע את ה-`grub.cfg` וכלל חומת האש.
    boot_port: int | None = None
    #: #5040: פורט הקונסולה שרץ (`--console-port`; `main` מעביר תמיד, None = בדיקות) וכשהחלפה ממתינה לאישור -- הפורט
    #: השני, שנפתח לצד הראשון באותם כרטיסים. חומת האש והכתובות שמוצגות נגזרות משניהם, ולא מקבוע 443.
    console_port: int | None = None
    console_port_also: int | None = None

    def console_ports(self) -> dict[str, int]:
        """מה ש-`regenerate_firewall` מקבל על הקונסולה: רק מה שידוע (הפורט השני בלי הראשון אינו נשלח)."""
        if not self.console_port:
            return {}
        return {"console_port": self.console_port,
                **({"console_port_also": self.console_port_also} if self.console_port_also else {})}

    @property
    def grub_port(self) -> int:
        """הפורט ש-GRUB פונה אליו: פורט ה-/boot אם יש, אחרת פורט הסוכן."""
        return self.boot_port or self.agent_port


def complete(ctx: DeployContext, conn, *, interface: str, server_ip: str,
             management_confirmed: bool = False) -> dict:
    """משלים את ההתקנה לכרטיס שהודלק עליו DHCP — **apply לפני commit** (#1121).

    הסדר: grub.cfg → dnsmasq באתחול → חומת אש → תזמון אתחול → ורק אז
    `deploy:*` ב-DB. שלב שנכשל עוצר: אין אתחול, אין רישום, ו-`errors`
    נוקב בו — כדי שהמנהל יוכל לתקן ולהדליק שוב (רישום לפני apply היה
    משאיר `source=console` על שרת שחומת האש שלו לא נכתבה, ואתחול היה
    מעלה אותו כך). מה שכבר נכתב לדיסק (grub.cfg) הוא idempotent ונכתב
    שוב בניסיון הבא. מחזיר `ok` רק כשהכול הצליח."""
    hooks = {**default_hooks(ctx.grub_password_hash), **(ctx.hooks or {})}
    url = deploy_url(server_ip, ctx.agent_port)
    result = {"ok": False, "url": url, "interface": interface,
              "errors": [], "restarting": False, "recorded": False}
    # #2428: כרטיס הניהול אינו רשת ההפצה — בכל מסלול שמגיע לכאן, לפני כל
    # צעד. אחרת dnsmasq, 67/69/7712 ומולטיקאסט נפתחים ברשת המכללה.
    # #2668: החריג היחיד — שרת עם כרטיס יחיד, מחלון רשת ההפצה בלבד, אחרי
    # שהשומר של DHCP קיים החזיר "נבדק, נקי" והמפעיל אישר (`management_confirmed`).
    if (ctx.servers_interface and interface == ctx.servers_interface
            and not management_confirmed):
        result["errors"].append(
            f"{interface} הוא כרטיס הניהול (הקונסולה נקשרת אליו) — הוא אינו "
            "יכול להיות רשת ההפצה")
        return result
    error = missing_nic(interface, hooks["interfaces"]())
    if error:
        result["errors"].append(error)
        return result
    steps = [
        # #3486: ל-GRUB — פורט ה-/boot; `url` (פורט הסוכן) הוא מה שנרשם ב-DB.
        ("grub.cfg", lambda: hooks["write_grub_cfg"](
            f"http://{server_ip}:{ctx.grub_port}", ctx.tftp_root)),
        ("dnsmasq", hooks["enable_dnsmasq"]),
    ]
    per_nic = ctx.services(interface) if ctx.services is not None else None
    # #2160 before #1829: an unresolved primary refuses the firewall by name, and
    # nothing else (the proxy read included) runs first and answers in its place.
    proxy = None
    if not ctx.primary_ip_error:
        try:
            proxy = firewall_proxy_interfaces(conn)
        except Exception as exc:                          # noqa: BLE001
            log.warning("proxy settings for the firewall unreadable: %s", exc)
            result["errors"].append("חומת אש: לא ניתן לקרוא הגדרות proxy — הפרטים ביומן השרת")
            return result
    steps.append(("חומת אש", lambda: ctx.primary_ip_error or hooks["firewall"](
        ctx.repo_dir, deploy_if=interface, servers_if=ctx.servers_interface,
        primary_ip=ctx.primary_ip,
        **({"proxy_interfaces": proxy} if proxy else {}),
        **({"boot_port": ctx.boot_port} if ctx.boot_port else {}),   # #3486
        **ctx.console_ports(),                                          # #5040
        **({"services": per_nic} if per_nic is not None else {}))))
    for label, call in steps:
        err = call()
        if err == NO_FIREWALL:
            # #2440: שרת שהותקן בלי חומת אש — ממשיכים, ואומרים זאת בתשובה.
            result.setdefault("warnings", []).append(f"{label}: {err}")
            continue
        if err:
            result["errors"].append(f"{label}: {err}")
            return result
    restart_error = hooks["restart_server"]()
    if restart_error:
        result["errors"].append(f"אתחול: {restart_error}")
        return result
    record(conn, interface, url)
    result.update(ok=True, restarting=True, recorded=True)
    return result
