"""עדיפות מעבד ודיסק לעבודה הכבדה של השרת (#1974, הכרעת נדב 22/10).

בזמן שידור או קליטה הקונסולה וה-DB צריכים להישאר מהירים. השידור
(`chunkcast send`) והכתיבה של הקליטה רצים לכן **בעדיפות נמוכה מהשרת עצמו** —
nice 10 למעבד, ionice best-effort 7 לדיסק — ולא idle: עדיפות idle
עלולה להרעיב את השידור לכיתה כשיש עבודת דיסק אחרת, ו-"מהירות מרבית
אצלנו" (נדב 17/10) אומר שהגבלה באה רק כהגנה. כשהמכונה פנויה העדיפות אינה
משנה דבר; היא מכריעה רק כשיש תחרות, ואז הקונסולה קודמת.

שני מנגנונים, לפי מי שמבצע את העבודה:

* **תהליך-בן** (`chunkcast send`): קידומת `nice`/`ionice` לשורת הפקודה. `nice`
  ו-`ionice` מבצעים `exec`, ולכן ה-PID שהשרת שומר הוא של השולח
  עצמו — העצירה וה-`/proc/<pid>/comm` של #439 אינם משתנים.
* **תהליכון בתוך השרת** (הכתיבה והגיבוב של הקליטה, האימות שאחריה):
  `setpriority` ו-`ioprio_set` על ה-TID — בלינוקס כל תהליכון הוא משימה
  משלו, וההנמכה חלה עליו בלבד, לא על הלולאה של uvicorn.

**גבול ידוע:** עדיפות הדיסק נאכפת רק במתזמן שמכבד אותה (BFQ; mq-deadline
מבחין במחלקה בלבד, ו-`none` — NVMe ו-virtio — לא בכלל). עדיפות המעבד
נאכפת תמיד. ההנמכה אינה נכשלת בשקט: כלי חסר או קריאת מערכת שנדחתה נרשמים
ביומן השרת (עיקרון 5), והעבודה ממשיכה בעדיפות רגילה.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from server.core import touch

log = logging.getLogger("imagesrv.priority")

NICE = 10
#: ionice: מחלקה 2 (best-effort), רמה 7 — הנמוכה במחלקה, ואינה מרעיבה.
IO_CLASS, IO_LEVEL = 2, 7
BACKGROUND_PREFIX = ("nice", "-n", str(NICE), "ionice", "-c", str(IO_CLASS), "-n", str(IO_LEVEL))

#: ioprio_set(2) — אין לו עטיפה בספרייה התקנית. מספר קריאת המערכת לפי
#: ארכיטקטורה; ארכיטקטורה שאינה כאן — ההנמכה של הדיסק נאמרת ביומן ומדולגת.
_IOPRIO_SET = {"x86_64": 251, "aarch64": 30, "i686": 289, "i386": 289}
_IOPRIO_WHO_PROCESS = 1
_IOPRIO_CLASS_SHIFT = 13


def background_cmd(cmd: list[str], which=None) -> list[str]:
    """`cmd` בעדיפות הרקע — או `cmd` כמות שהוא, ובקול, כשאחד הכלים חסר."""
    which = which or shutil.which
    if which("nice") and which("ionice"):
        touch.note("sender priority", None, lowered="true", nice=NICE, ionice=f"{IO_CLASS}/{IO_LEVEL}", tool=cmd[0])   # #3126 (A-NET-23)
        return [*BACKGROUND_PREFIX, *cmd]
    log.warning("priority: nice/ionice missing -- %s runs at normal priority", cmd[0])
    touch.note("sender priority", None, lowered="false", tool=cmd[0])
    return list(cmd)


#: ioprio_get(2) -- the read-back of what `ioprio_set` / `ionice` applied (#3126, A-NET-23).
_IOPRIO_GET = {"x86_64": 252, "aarch64": 31, "i686": 290, "i386": 290}


def _comm_of(pid: int) -> str | None:
    """`/proc/<pid>/comm`, or None when it is not readable (the process is gone, or not Linux)."""
    try:
        with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return None


def read_back(pid: object, tool: str, *, wait_s: float = 0.5, comm=_comm_of,
              getpriority=getattr(os, "getpriority", None), syscall=None, machine: str | None = None) -> None:
    """#3126 (A-NET-23): what the kernel APPLIED to the sender, read back, not what `background_cmd` built.

    The sender starts as `nice ... ionice ... <tool>`, each `exec`-ing the next, so right after `Popen` the process may still
    be the parent, `nice` or `ionice`. This waits (at most ``wait_s``, ~ms in practice) until its `comm` is the tool's, then reads the nice
    (`getpriority`) and the I/O priority (`ioprio_get`) of that pid and writes ONE line:

        touch sender priority applied: ms=<wait> tool=<t> nice=<n|unknown> ionice=<class/level|unknown> settled=<bool> match=<true|false|unknown>

    ``match=true`` needs positive evidence for all three: settled, nice == NICE and ionice == IO_CLASS/IO_LEVEL. A value that
    could not be read, or a process that was not settled, is ``unknown`` and never "true" (principle 5). It never raises and
    changes nothing the sender does: the answer to "is it lowered" is still the caller's, this only says what the kernel holds."""
    started = time.monotonic()
    if not isinstance(pid, int) or pid <= 0:
        touch.note("sender priority applied", started, tool=os.path.basename(tool), nice="unknown", ionice="unknown",
                   settled="false", match="unknown", why="no pid")
        return
    settled = False
    # The sender is settled only when /proc says it IS the tool (the kernel keeps the first 15 characters of the file name as
    # `comm`). "Not nice and not ionice" is not that: between the fork and the first exec `comm` is still the PARENT's name
    # (`python3`), and then the nice and the ioprio have not been applied yet (#5411: `nice=0 ionice=0/0 settled=true ms=0`).
    final = os.path.basename(tool)[:15]
    while True:
        name = comm(pid)
        if name is None:
            break
        if name == final:
            settled = True
            break
        if time.monotonic() - started >= wait_s:
            break
        time.sleep(0.005)
    nice: int | None = None
    if getpriority is not None:
        try:
            nice = int(getpriority(getattr(os, "PRIO_PROCESS", 0), pid))
        except (OSError, ValueError, TypeError):
            nice = None
    arch = machine if machine is not None else (os.uname().machine if hasattr(os, "uname") else "")
    number = _IOPRIO_GET.get(arch)
    io: tuple[int, int] | None = None
    if number is not None and (syscall is not None or sys.platform.startswith("linux")):
        call = syscall or ctypes.CDLL(None, use_errno=True).syscall
        value = call(number, _IOPRIO_WHO_PROCESS, pid)
        if isinstance(value, int) and value >= 0:
            io = (value >> _IOPRIO_CLASS_SHIFT, value & ((1 << _IOPRIO_CLASS_SHIFT) - 1))
    if not settled or nice is None or io is None:
        match = "unknown"
    else:
        match = str(nice == NICE and io == (IO_CLASS, IO_LEVEL)).lower()
    touch.note("sender priority applied", started, tool=os.path.basename(tool), nice="unknown" if nice is None else nice,
               ionice="unknown" if io is None else f"{io[0]}/{io[1]}", settled=str(settled).lower(), match=match)


def ioprio_value(io_class: int = IO_CLASS, level: int = IO_LEVEL) -> int:
    return (io_class << _IOPRIO_CLASS_SHIFT) | level


def lower_this_thread(*, setpriority=getattr(os, "setpriority", None),
                      syscall=None, machine: str | None = None) -> list[str]:
    """מנמיך את התהליכון **הנוכחי** בלבד. מחזיר את מה שלא הונמך (ריק = הכול).

    `setpriority`/`syscall`/`machine` מוזרקים בבדיקות. כשל אינו זורק — זו
    עדיפות, לא תנאי לעבודה — אבל הוא נרשם ביומן ומוחזר."""
    problems: list[str] = []
    tid = threading.get_native_id()
    if setpriority is None:
        problems.append("cpu: setpriority unavailable on this platform")
    else:
        try:
            setpriority(getattr(os, "PRIO_PROCESS", 0), tid, NICE)
        except OSError as exc:
            problems.append(f"cpu: {exc}")
    arch = machine if machine is not None else (os.uname().machine if hasattr(os, "uname") else "")
    number = _IOPRIO_SET.get(arch)
    native = sys.platform.startswith("linux") or syscall is not None
    if number is None or not native:
        problems.append(f"io: ioprio_set unknown on {arch or sys.platform}")
    else:
        call = syscall or ctypes.CDLL(None, use_errno=True).syscall
        if call(number, _IOPRIO_WHO_PROCESS, tid, ioprio_value()) != 0:
            problems.append(f"io: ioprio_set failed (errno {ctypes.get_errno()})")
    if problems:
        log.warning("priority: thread %s not fully lowered: %s", tid, "; ".join(problems))
    return problems


#: #1974: הכתיבה והגיבוב של הקליטה — מאגר משלה, שכל תהליכון בו מונמך פעם
#: אחת בהיווצרו. `asyncio.to_thread` הוא מאגר **משותף** עם כל endpoint
#: סינכרוני של הקונסולה, והנמכה שם הייתה מנמיכה גם את הקונסולה.
CAPTURE_IO = ThreadPoolExecutor(max_workers=8, thread_name_prefix="capture-io",
                                initializer=lower_this_thread)
