"""#3003/#2594: `ServerRuntime`, the state the agent and console apps share — one owner (#731/#703).

Moved out of `server/app.py` as is, with no change in behaviour (#3003/#2594, Nadav 30/11); `server.app` still exports every name.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import auto_reboot
from server.net import deploy_net
from server.agent.api import ServerContext
from server.console.tls import ConsoleTLS
from server.storage import locations as storage_locations
from server.interserver import storage_heartbeat
from server.system import housekeeping
from .db import SqlConnection
from server.library.images import ImageLibrary
from server.rounds.sessions import SessionStore
from server.vm.vmhost import VmHost
from server.vm.vmupdate import VmUpdate

if TYPE_CHECKING:
    from server.runtime_wave import RuntimeWave


#: כל כמה שניות שעון-הרקע מריץ את הדופק של חדר השיכפולים (#456). זהו רק
#: רשת-הביטחון לחדר **שקט לגמרי**: כשמכונות מדברות, ה-hello שלהן מקדם את
#: ה-tick בקצב ~2ש' ממילא. סף האובדן בפועל הוא הקלט להחלטת K-LOST,
#: ולכן דגימה כל 5ש' מכריזה אובד תוך ~5ש' אחרי שהסף חלף — מספיק דק.
ROOM_CLOCK_SECONDS = 5.0


@dataclass
class ServerRuntime:
    """המצב המשותף לשתי האפליקציות — בעל יחיד (#731/#703).

    `create_runtime` בונה אותו **פעם אחת** ומריץ בו את האתחול החד-פעמי
    (`sweep_work_areas`, `drain_crumbs`, `ensure_admin`); `create_agent_app`
    ו-`create_console_app` מקבלים אותו כמות שהוא. שני runtime = שני DB,
    שני sweep, שני תהליכי-רקע — וזה בדיוק מה שהפיצול הזה מונע."""

    ctx: ServerContext
    conn: SqlConnection
    library: ImageLibrary
    store: SessionStore
    server_base: str
    data_dir: Path
    netcfg_dir: Path
    wol_send: Callable[[bytes], None] | None = None
    boot_dir: str | Path | None = None
    extra_cmdline: tuple[str, ...] = ()
    dhcp_hooks: dict | None = None
    health_hooks: dict | None = None
    storage_hooks: dict | None = None
    storage_check_interval: float = storage_locations.CHECK_INTERVAL
    netcfg_hooks: dict | None = None
    known_macs_hooks: dict | None = None
    #: #748: תיקיית עץ השרת (ל-``git describe``/``fetch``/``checkout``)
    #: וה-hooks של בדיקת/הרצת העדכון. ברירת המחדל בפועל נקבעת ב-main.py.
    repo_dir: str | Path | None = None
    update_hooks: dict | None = None
    #: הקצב של שעון-הרקע של החדר (#456). ברירת המחדל היא הייצור; בדיקות
    #: מעבירות ערך קצר כדי שהלולאה תדגום מהר בלי להמתין 5ש'.
    room_clock_interval: float = ROOM_CLOCK_SECONDS
    retry_chunk_failures: Callable[[], None] | None = None
    #: #3003 slice 5: the chunk engine and the brain around it (`server.runtime_wave`). None = a runtime built by hand (tests).
    wave: "RuntimeWave | None" = None
    #: #1564: קצב הדופק למשניים המצומדים. בדיקות מעבירות ערך קצר.
    heartbeat_interval: float = storage_heartbeat.HEARTBEAT_SECONDS
    # #703 (tracer 5): זהות ה-TLS של הקונסולה, כשהיא מוגשת ב-HTTPS. ``None``
    # = ``--console-tls off`` (loopback) או בדיקות — ואז העוגייה בלי
    # ``Secure`` ו-``/me`` מדווח ``tls: null``. main מעביר ערך אמיתי.
    console_tls: ConsoleTLS | None = None
    # #1088: רשת ההפצה — מקורה (יחידה/קונסולה/לא הוגדרה) ומה שהקונסולה
    # צריכה כדי להשלים את ההתקנה בהדלקת DHCP. ``None`` = בדיקות/קוד ישן:
    # ההדלקה מתנהגת כמו קודם, בלי השלמה.
    deploy: "deploy_net.DeployContext | None" = None
    #: #153: hooks של לשונית התעודה/שם המארח (``console_hostcfg``) —
    #: ``None`` = ברירות המחדל האמיתיות; בדיקות מזריקות, כמו ``dhcp_hooks``.
    host_hooks: dict | None = None
    #: #1920: הדיסק-און-קי שמחובר לשרת — ``{"scan", "open"}`` של ``server.usbstick.device``. ``None`` = ההתקן האמיתי;
    #: בדיקות מזריקות תיקייה במקום התקן (לעולם לא נוגעים בדיסק של המכונה שהן רצות עליה).
    usb_hooks: dict | None = None
    #: #1334: עדכון אימג' ב-VM — מנוע אחד לתהליך (VM אחד בכל פעם).
    vmupdate: "VmUpdate | None" = None
    #: #1372: המארח של עדכון ה-VM — אזהרה בסטטוס העדכון ובבריאות, וההכנה
    #: בעלייה. None = לא הודלק (בדיקות); main מדליק.
    vm_host: "VmHost | None" = None
    auto_reboot_hook: object = auto_reboot.default_reboot
    auto_reboot_interval: float = auto_reboot.CHECK_SECONDS
    #: #2407: זמן ההפעלה מחדש המתוזמנת שהעלייה הזו באה ממנה (``consume_marker``);
    #: המתזמן קורא אותו כדי לא לבצע את אותו מופע שוב. None = עלייה רגילה.
    auto_reboot_last: "datetime | None" = None
    #: #1737: הסיבוב היומי (`housekeeping`) — מתי הראשון ובאיזה קצב. בדיקות מקצרות.
    housekeeping_first: float = housekeeping.FIRST_RUN_S
    housekeeping_every: float = housekeeping.EVERY_S
    #: #2437: ה-hash של סיסמת עורך ה-GRUB לכל grub.cfg שמוגש. ריק = נעול בלי
    #: סיסמה (בדיקות, תחנת פיתוח, או סיסמה שלא נקראה).
    grub_password_hash: str = ""
    #: #2450: הקובץ עצמו — למנהל שרואה את הסיסמה בהגדרות. None = אין כזה.
    grub_password_file: "str | Path | None" = None
    #: #3486: פורט מאזין ה-/boot של GRUB והקושחה. ``main`` מעביר תמיד: ה-/boot מוגש
    #: **רק** משם, ופורט הסוכן אינו מגיש אותו. None = המעטפת המשולבת של הבדיקות
    #: (``create_app``), שבה הכול על אפליקציה אחת: התפריט מפנה את GRUB לפורט הסוכן.
    boot_port: int | None = None
