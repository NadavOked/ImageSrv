"""#5039: ההחזרה העצמאית של החלפת פורט הקונסולה -- יחידת systemd (`imagesrv-consoleport-rollback`), בלי FastAPI ובלי DB.

כמו `netcfg_rollback` (#56): הקונסולה שמחזיקה את המאזין השני עלולה להיות תקועה או מתה בדיוק כשצריך להחזיר, ולכן הטיימר
(`OnBootSec=0` וכל עשר שניות) מפעיל את המודול הזה, שקורא רק את הסמן מהדיסק.

* סמן שפג (`monotonic`, אותו אתחול) או שנכתב באתחול אחר -- נמחק ונכתב פירור.
* סמן שאינו קריא -- נמחק ונכתב פירור: "הפורט הישן הידוע" הוא הפורט השמור, שלא השתנה בזמן ההמתנה.
* סמן שפג **באותו אתחול** פירושו שהטיימר שבתוך השרת לא החזיר: המאזין השני אולי עדיין פתוח, ולכן `try-restart` של השרת.
  באתחול אחר אין מה להפעיל מחדש -- השרת עלה בלי המאזין.
* סמן שעוד בתוקף -- לא נוגעים.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

from server.net import console_port_swap_state, console_port_swap, netcfg_rollback
from server.net.console_port_swap import ROLLBACK

SERVER_UNIT = "imagesrv-server.service"


def systemctl_try_restart() -> bool:
    try:
        return subprocess.run(["systemctl", "try-restart", SERVER_UNIT], timeout=60, check=False,
                              stdin=subprocess.DEVNULL, capture_output=True).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def run_once(state_dir: str | Path, *, mono: float | None = None, boot: str | None = None,
             restart: Callable[[], bool] = systemctl_try_restart) -> str:
    """מה נעשה: `none` / `waiting` / `rolled-back:<reason>` / `failed:<מה>`."""
    mono = time.monotonic() if mono is None else mono
    boot = netcfg_rollback.boot_id() if boot is None else boot
    if not console_port_swap_state.swap_exists(state_dir):
        return "none"
    swap = console_port_swap_state.read_swap(state_dir)
    if swap is None:
        reason, old, new, same_boot = "unreadable", None, None, False
    else:
        decision = console_port_swap.decide(swap, now=mono, boot=boot)
        if decision.action != ROLLBACK:
            return "waiting"
        reason, old, new, same_boot = decision.reason, swap.old, swap.new, swap.boot == boot
    error = console_port_swap_state.write_crumb(state_dir, reason=reason, old=old, new=new)
    if error:
        return f"failed:{error}"          # בלי פירור לא מוחקים: ההחזרה הבאה תנסה שוב, ולא "קרה בשקט"
    if not console_port_swap_state.clear_swap(state_dir):
        return "failed:marker not removed"
    if reason == console_port_swap.REASON_EXPIRED and same_boot and not restart():
        return f"failed:try-restart of {SERVER_UNIT} did not succeed"
    return f"rolled-back:{reason}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--state-dir", required=True)
    args = parser.parse_args(argv)
    result = run_once(args.state_dir)
    print(f"console-port-rollback: {result}")
    return 1 if result.startswith("failed") else 0


if __name__ == "__main__":
    sys.exit(main())
