"""Starts the DCUI: the graphical screen first, the text screen when it cannot run (#2531: moved out of `app`, so `app` need not import `gui`, which imports `app`)."""

from __future__ import annotations

import functools
import sys
from pathlib import Path

from . import app, gui


def run(data_dir: Path = app.DATA_DIR, text_only: bool = False,
        cmdline: Path | None = None) -> None:
    """#1203: the graphical screen first; the 80x25 text screen only when the
    graphical one cannot run (no DRM/fbdev, no binary, no fonts) or stops.

    #2438: the graphical screen drops Alt+Fn -- tty2-6 is an OS login. Booted
    from the recovery entry the text screen comes straight away: it grabs no
    keyboard, so Alt+F2 is the kernel's and the technician gets tty2's login."""
    import curses                       # here, not above: the tests fake the module (and a machine without curses still imports this one)

    cmdline = cmdline or app.CMDLINE
    recovery = False
    if not text_only:
        try:
            recovery = app.recovery_boot(cmdline.read_text(encoding="ascii", errors="replace"))
        except OSError as exc:
            print(f"imagesrv-dcui: {cmdline} unreadable ({exc}) -- a normal boot",
                  file=sys.stderr, flush=True)
    while True:
        watch = None
        if text_only:
            why = "text screen requested (--text)"
        elif recovery:
            why = "recovery boot: the text screen, so Alt+F2 reaches tty2's login (#2438)"
        else:
            # #2768: the state before the attempt -- a display connected while
            # the GUI was failing is a change too, and worth one more try.
            watch = gui.DisplayWatch()
            why = gui.run(data_dir)
        print(f"imagesrv-dcui: text screen: {why}", file=sys.stderr, flush=True)
        main = app.curses_main if watch is None else functools.partial(
            app.curses_main, display_changed=watch.changed)
        curses.wrapper(main, data_dir, why)
        if watch is None or not watch.fired:
            return
        print("imagesrv-dcui: the display changed -- trying the graphical screen again (#2768)",
              file=sys.stderr, flush=True)
