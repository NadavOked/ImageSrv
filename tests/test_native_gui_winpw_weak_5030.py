"""#5030 -- ``winpw_dlg.c`` carries a weak no-op ``winpw_set_run``, so a screen driver links without stubbing it.

``winpw_dlg.c`` calls ``winpw_set_run`` and the real one is in ``main.c``. The screen-driver tests build every
``src/*.c`` except ``main.c``; each of them had to add ``void winpw_set_run(App *a) { (void)a; }`` or the link failed
with an undefined reference, and the next driver written without it failed the same way (the 12/12 and 16/12 rounds).
The weak definition is what those drivers link; the strong one in ``main.c`` wins in the real binary.

This driver has no stub of its own: it links, and calling the symbol does nothing.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, GUI, _pkgconfig, posix

pytestmark = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)

DRIVER = r'''
#include <stdio.h>
#include "state.h"
#include "widgets.h"
#include "tools.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }
int main(void) {
    static App a;
    winpw_set_run(&a);   /* no stub in this file: the weak one in winpw_dlg.c answers, and does nothing */
    puts("linked");
    return 0;
}
'''


def _build(d: Path) -> subprocess.CompletedProcess:
    (d / "driver.c").write_text(DRIVER, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    assert any(s.endswith("winpw_dlg.c") for s in srcs), "winpw_dlg.c is not in the build: the test would prove nothing"
    return subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                           '-o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                           "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                          capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)


def test_a_screen_driver_links_without_stubbing_winpw_set_run_and_calling_it_does_nothing(tmp_path: Path):
    # the build is inside the test, not a fixture: an undefined reference is a failed assertion here, not a fixture ERROR
    build = _build(tmp_path)
    assert build.returncode == 0, build.stderr
    out = subprocess.run([posix(tmp_path / "drv")], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == ["linked"], out.stdout
