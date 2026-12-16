"""#3123: the agent's GUI says "משכפל-3" / "בנייה-3" where the server's technical name is cloner-3 / build-3.

The server shows the operator `משכפל-N` and keeps `cloner-N` as the hostname (server/core/machine_names.py). The agent's screens
(the cloner's "where" line, the build machine's login and restore cards, the brain's question tag) printed the technical name.
`state_parse` now fills `machine_label` from `machine_name=` by the same rule as `machine_names.label`: only cloner-N / build-N with
N 1..99 and no leading zero; any other name stays as it is. The typed confirmation keeps `machine_name`.

The test runs the real `state_parse` (the GUI built as on the lab) and the screens are read as text: no display site reads
`machine_name` any more except the confirmation.

Negative control: state.c, ui.h and the five screen files back to main, this test kept -- the build breaks (no `machine_label`), and the
scan below lists the five sites.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from server.core import machine_names
from test_shrink_gui import GUI_TOOLS

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"

DRIVER = r'''
#include <stdio.h>
#include <string.h>
#include "ui.h"
#include "state.h"
int app_typing_lang(const App *a) { (void)a; return LANG_NONE; }   /* main.c's, which this driver replaces */
void winpw_set_run(App *a) { (void)a; }  /* main.c is not linked; winpw_dlg.c (#5030) calls it */
int main(int argc, char **argv) {
    static State s;
    FILE *fp = fopen(argv[1], "r");
    if (!fp) return 2;
    state_parse(&s, fp);
    fclose(fp);
    printf("%s|%s\n", s.machine_name, s.machine_label);
    return 0;
}
'''

CASES = [
    ("cloner-3", "משכפל-3"), ("cloner-12", "משכפל-12"), ("cloner-99", "משכפל-99"),
    ("build-1", "בנייה-1"), ("build-45", "בנייה-45"),
    ("cloner-03", "cloner-03"), ("cloner-100", "cloner-100"), ("build-0", "build-0"), ("cloner-", "cloner-"),
    ("cloner-3x", "cloner-3x"), ("cloner--3", "cloner--3"), ("CLONER-02", "CLONER-02"), ("INS-04", "INS-04"), ("", ""),
]


@pytest.fixture(scope="module")
def driver(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("label-drv")
    (d / "drv.c").write_text(DRIVER, encoding="utf-8")
    srcs = subprocess.run(["make", "-s", "-C", str(REPO / "native-gui"), "print-gui-src"],
                          capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    others = [str(REPO / "native-gui" / s) for s in srcs if s != "src/main.c"]
    pk = subprocess.run(["pkg-config", "--cflags", "--libs", "pangocairo", "cairo", "libdrm"],
                        capture_output=True, text=True, timeout=60, check=True, stdin=subprocess.DEVNULL).stdout.split()
    cc = shutil.which("cc") or shutil.which("gcc")
    build = subprocess.run([cc, "-O1", "-std=c11", "-D_GNU_SOURCE", f"-I{SRC}", "-o", str(d / "drv"),
                            str(d / "drv.c"), *others, *pk, "-lm"],
                           capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr[-3000:]
    return d / "drv"


@GUI_TOOLS
@pytest.mark.parametrize("name,shown", CASES)
def test_the_state_gives_the_label_the_server_gives(driver, tmp_path, name, shown):
    (tmp_path / "state").write_text(f"machine_name={name}\n", encoding="utf-8", newline="\n")
    r = subprocess.run([str(driver), str(tmp_path / "state")], capture_output=True, text=True, timeout=60,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stderr
    assert r.stdout.rstrip("\n") == f"{name}|{shown}"


@pytest.mark.parametrize("name,shown", [c for c in CASES if c[0] and c[0] == c[0].lower() and c[1] != c[0]])
def test_the_gui_label_is_the_servers_label(name, shown):
    role = "cloner" if name.startswith("cloner") else "build"
    assert machine_names.label(role, name) == shown


def test_only_the_confirmation_reads_the_technical_name():
    """A screen that prints `machine_name` shows cloner-3 to the operator again."""
    allowed = {("main.c", "emit_kv"), ("state.c", "cp(s->machine_name"), ("lc_text.c", "snprintf(s->machine_name"),
               ("main.c", "snprintf(s->machine_name"), ("main.c", "snprintf(a->st.machine_name")}
    bad = []
    for path in sorted(SRC.glob("*.c")):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not re.search(r"machine_name", line) or line.lstrip().startswith(("/*", "*", "//")):
                continue
            if "machine_label" in line or "[0]) return" in line or "[0]) {" in line:
                continue
            if any(path.name == f and k in line for f, k in allowed):
                continue
            bad.append(f"{path.name}:{n}: {line.strip()[:110]}")
    assert bad == [], "\n".join(bad)
