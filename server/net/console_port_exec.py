"""#5039 (שלב 4 של #2445): **מבצע** ההחלפה של פורט הקונסולה -- פותח מאזין שני לצד הישן, ממתין לאישור מהפורט החדש, וחוזר.

ההחלטות עצמן הן של `console_port_swap` (טהור) והכללים של `console_port.check`; כאן רק מה שנוגע במאזינים ובדיסק.

* `start(port)`: הכללים, סמן על הדיסק, ורק אז מאזין שני בפורט החדש. **הישן לא נסגר.** הסמן נכתב **לפני** שהמאזין נפתח:
  סמן שלא נכתב = סירוב, כי בלעדיו אין למי להחזיר (עיקרון 5).
* `confirm(arrived_on)`: בקשה שהגיעה בפורט החדש בתוך החלון = `COMMIT` -- הפורט נשמר לדיסק, הישן נסגר והחדש הופך ל-`http_console`.
  פורט שלא נשמר לדיסק אינו מאושר (אחרת אתחול היה מחזיר בשקט לישן): החזרה.
* `tick()` (טיימר בתהליך) ו-`imagesrv-consoleport-rollback` (יחידה עצמאית, `console_port_rollback`) מחזירים בפקיעה. הראשון הוא נוחות,
  השני הוא ההגנה: הוא רץ גם כשהקונסולה תקועה או מתה. אתחול באמצע = `recover_on_boot` מחזיר מיד.
* כל מעבר נכנס ליומן דרך `_emit(event, detail)` (השם אינו `journal`: סורק האירועים של tests/test_reasons_he_1861 קורא ל-`journal(db, event, ...)` שני ארגומנטים ראשונים, וכאן הארגומנט השני הוא הפירוט).
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

from server.net import console_port, console_port_state, console_port_swap_state, console_port_swap, netcfg_rollback
from server.net.console_port_swap import COMMIT, ROLLBACK, Decision, Swap

log = logging.getLogger(__name__)

CONSOLE_ID = "http_console"
SWAP_ID = "http_console_swap"
TIMER = "imagesrv-consoleport-rollback.timer"
UNIT = "imagesrv-consoleport-rollback.service"


def _noop(event: str, detail: str) -> None:
    del event, detail


class ConsolePortSwap:
    def __init__(self, listeners, state_dir: str | Path, *,
                 factories_for: Callable[[int], tuple[list[Callable[[], object]], list[str]]],
                 round_active: Callable[[], bool],
                 in_use: Callable[[int], bool | None] = console_port.probe_in_use,
                 guard_active: Callable[[], tuple[bool, str]] | None = None,
                 journal: Callable[[str, str], None] = _noop,
                 on_commit: Callable[[int], None] = lambda port: None,
                 mono: Callable[[], float] = time.monotonic,
                 boot: Callable[[], str] = netcfg_rollback.boot_id,
                 window: float = console_port_swap.WINDOW_S) -> None:
        self.listeners, self.state_dir = listeners, Path(state_dir)
        self.factories_for, self.round_active, self.in_use = factories_for, round_active, in_use
        self.guard_active, self._emit, self.on_commit = guard_active, journal, on_commit
        self.mono, self.boot, self.window = mono, boot, window
        self._lock = threading.RLock()
        self._swap: Swap | None = None
        self._timer: threading.Timer | None = None

    # -- קריאה --

    def current_port(self) -> int:
        return int(self.listeners.spec(CONSOLE_ID)["port"])

    def pending(self) -> dict | None:
        with self._lock:
            swap = self._swap
        if swap is None:
            return None
        return {"old": swap.old, "new": swap.new, "seconds_left": max(0, int(swap.deadline - self.mono()))}

    # -- פעולות --

    def start(self, port: object) -> console_port.Verdict:
        with self._lock:
            if self._swap is not None or console_port_swap_state.swap_exists(self.state_dir):
                return self._refuse("החלפה כבר ממתינה לאישור")
            if self.guard_active is not None:
                armed, detail = self.guard_active()
                if not armed:
                    return self._refuse(f"ההחזרה האוטומטית ({TIMER}) אינה פעילה ({detail}): הגנה שלא הוכחה אינה הגנה")
            swap = console_port_swap.begin(port, current=self.current_port(), round_active=self.round_active(),
                                           in_use=self.in_use, now=self.mono(), boot=self.boot(), window=self.window)
            if isinstance(swap, console_port.Verdict):
                return self._refuse(swap.reason)
            error = console_port_swap_state.write_swap(self.state_dir, swap)
            if error:
                return self._refuse(error)
            try:
                factories, hosts = self.factories_for(swap.new)
                self.listeners.request_add_open(SWAP_ID, factories, port=swap.new, hosts=hosts)
            except Exception as exc:                          # noqa: BLE001 -- כל כשל פתיחה = אין החלפה
                console_port_swap_state.clear_swap(self.state_dir)
                return self._refuse(getattr(exc, "message", "") or f"המאזין בפורט {swap.new} לא עלה: {exc}")
            self._swap = swap
            self._arm(swap)
            self._emit("console_port_swap_begin", f"{swap.old}->{swap.new} window={self.window:g}s")
            return console_port.Verdict(True, "")

    def confirm(self, arrived_on: int | None) -> Decision:
        """בקשת אישור שהגיעה ב-`arrived_on`. `COMMIT` = הפורט הוחלף; `ROLLBACK` = חוזרים (ברקע, לא תוך כדי הבקשה)."""
        with self._lock:
            swap = self._swap
            if swap is None:
                return Decision(console_port_swap.KEEP, "אין החלפה ממתינה")
            decision = console_port_swap.decide(swap, now=self.mono(), boot=self.boot(), arrived_on=arrived_on)
            if decision.action == COMMIT:
                error = console_port_swap_state.write_port(self.state_dir, swap.new)
                if error:
                    # פורט שלא נשמר אינו מאושר: אתחול היה מחזיר לישן בשקט.
                    self._later(swap, "persist_failed", error)
                    return Decision(ROLLBACK, "persist_failed")
                try:
                    self.listeners.request_promote(CONSOLE_ID, SWAP_ID)
                except Exception as exc:                      # noqa: BLE001
                    console_port_swap_state.write_port(self.state_dir, swap.old)
                    self._later(swap, "promote_failed", str(exc))
                    return Decision(ROLLBACK, "promote_failed")
                try:        # #5040: the DCUI shows the console address by <data-dir>/console-port; `state_dir` is <data-dir>/netcfg
                    console_port_state.write(self.state_dir.parent, swap.new)
                except OSError as exc:       # the swap stands (the port is saved and listening); the screen being stale is said, not hidden
                    self._emit("console_port_swap_dcui_unwritten", f"{swap.new}: {exc.__class__.__name__}")
                self._finish(swap)
                self.on_commit(swap.new)
                self._emit("console_port_swap_commit", f"{swap.old}->{swap.new}")
            elif decision.action == ROLLBACK:
                self._later(swap, decision.reason)
            return decision

    def tick(self) -> None:
        with self._lock:
            swap = self._swap
            if swap is None:
                return
            decision = console_port_swap.decide(swap, now=self.mono(), boot=self.boot())
            if decision.action == ROLLBACK:
                self._rollback(swap, decision.reason)

    # -- פנימי --

    def _refuse(self, reason: str) -> console_port.Verdict:
        self._emit("console_port_swap_refused", reason)
        return console_port.refuse(reason)

    def _arm(self, swap: Swap) -> None:
        self._timer = threading.Timer(max(0.0, swap.deadline - self.mono()) + 0.5, self.tick)
        self._timer.daemon = True
        self._timer.start()

    def _finish(self, swap: Swap) -> None:
        console_port_swap_state.clear_swap(self.state_dir)
        self._swap = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        del swap

    def _later(self, swap: Swap, reason: str, note: str = "") -> None:
        """החזרה בתהליכון נפרד: הבקשה שמבקשת אותה מגיעה דרך המאזין שנסגר, והמתנה לו מבפנים הייתה תקועה."""
        threading.Thread(target=self._rollback_locked, args=(swap, reason, note), daemon=True).start()

    def _rollback_locked(self, swap: Swap, reason: str, note: str = "") -> None:
        with self._lock:
            if self._swap is swap:
                self._rollback(swap, reason, note)

    def _rollback(self, swap: Swap, reason: str, note: str = "") -> None:
        failure = ""
        try:
            self.listeners.request_drop(SWAP_ID)
        except Exception as exc:                              # noqa: BLE001 -- מדווחים, ולא מפסיקים: הסמן חייב להימחק
            failure = f" (סגירת המאזין {swap.new} נכשלה: {exc})"
            log.warning("console port swap: closing %s failed: %s", swap.new, exc)
        self._finish(swap)
        self._emit("console_port_swap_rollback",
                     f"{swap.old}<-{swap.new} reason={reason}{(' ' + note) if note else ''}{failure}")


def recover_on_boot(state_dir: str | Path, journal: Callable[[str, str], None]) -> None:
    """בעלייה: פירור שהיחידה השאירה הופך לשורת יומן, וסמן שנשאר הוא החלפה שאיש לא יאשר (המאזין השני נעלם עם התהליך): מחזירים.

    הפורט השמור לא השתנה בזמן ההמתנה, ולכן "החזרה" כאן היא מחיקת הסמן והצהרה: השרת עולה על הפורט הידוע.
    """
    crumb = console_port_swap_state.take_crumb(state_dir)
    if crumb is not None:
        journal("console_port_swap_rollback", f"by {UNIT}: " + " ".join(f"{k}={v}" for k, v in crumb.items()))
    if not console_port_swap_state.swap_exists(state_dir):
        return
    swap = console_port_swap_state.read_swap(state_dir)
    detail = "unreadable marker" if swap is None else f"{swap.old}<-{swap.new} reason=restart"
    if not console_port_swap_state.clear_swap(state_dir):
        detail += " (marker not removed)"
    journal("console_port_swap_rollback", detail)
