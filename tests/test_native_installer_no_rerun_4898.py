"""#4898: מסך ה-admin במתקין אין בו שדה "סיסמת admin הקיימת", ואין בו `rerun`.

השדה היה של הרצה חוזרת של אשף הדפדפן שנמחק (#3414). הגשר (`installer/gui-bridge.sh`)
פלט `rerun=0` תמיד, ושום מסלול לא הפעיל אותו. כאן נבדקת **ההתנהגות** שנשארת אחרי המחיקה:

* גם גשר ש**אומר** `rerun=1` (גשר ישן, או עתידי) לא מוסיף שדה לסדר הפוקוס של מסך ה-admin;
* ה-JSON ש"הבא" שולח אינו נושא `current_password`;
* המספרים של שאר שדות ה-admin (חריץ השגיאה של כל שדה, ולפיו ניקוי השגיאה כשהשדה
  נערך) לא זזו: 13 נשאר ריק, ו-14..20 נשארו במקומם.

הדרייבר כולל את `install.c` ישירות (`#include`), כמו `test_native_installer_keyboard.py`.
הוא לא מזכיר שום סמל של השדה שנמחק, כדי שיתקמפל גם על הקוד הישן, ויכשל שם על הערכים.
cc + כותרות cairo = לינוקס בלבד; בווינדוס זה דילוג, לא מעבר.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
ADMIN = 7   # install_state.h: the admin screen is view 7, as in test_native_installer_keyboard.py


def _pkgconfig(*pkgs: str) -> bool:
    if not shutil.which("pkg-config"):
        return False
    return subprocess.run(["pkg-config", "--exists", *pkgs], stdin=subprocess.DEVNULL).returncode == 0


NATIVE = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("cairo", _pkgconfig("cairo")),
    posix=True, why="install.c נבנה ומורץ על לינוקס בלבד",
)

DRIVER = r'''
#include "%(install_c)s"
#include <stdio.h>

int app_hit(const App *a, double x, double y) { (void)a; (void)x; (void)y; return 0; }

static App app;

#define NAME(x) { #x, x }
static const struct { const char *name; int id; } IDS[] = {
    NAME(HIT_INSTALL_ADMIN_USER), NAME(HIT_INSTALL_PASSWORD), NAME(HIT_INSTALL_CONFIRM),
    NAME(HIT_INSTALL_SHOW_PASSWORD), NAME(HIT_INSTALL_SHOW_CONFIRM),
    NAME(HIT_INSTALL_ROOT_PASSWORD), NAME(HIT_INSTALL_ROOT_CONFIRM),
    NAME(HIT_INSTALL_SHOW_ROOT), NAME(HIT_INSTALL_SHOW_ROOT_CONFIRM),
    NAME(HIT_INSTALL_NEXT), NAME(HIT_INSTALL_BACK),
};

static const char *name_of(int id) {
    for (unsigned i = 0; i < sizeof IDS / sizeof *IDS; i++) if (IDS[i].id == id) return IDS[i].name;
    return "UNKNOWN";
}

int main(int argc, char **argv) {
    (void)argc;
    App *a = &app;
    InstallBridge b = { argv[1], NULL, 0 };
    install_demo(a, atoi(argv[2]));
    /* the wire: a bridge that still says rerun=1, as a stale or future one could */
    char wire[] = "rerun=1\nadmin_user=admin\n";
    parse_lines(&a->install, wire, "x");
    refocus(a);
    printf("start %%s\n", name_of(a->focus));
    for (int i = 0; i < 24; i++) {
        Event e = { 0 };
        e.type = UIEV_KEY; e.key = KEYSYM_TAB;
        install_handle(a, &b, &e);
        printf("tab %%s\n", name_of(a->focus));
    }
    /* the form sent by "next" */
    char json[8192]; config_json(a, json, sizeof json, 0);
    printf("json %%s\n", json);
    /* the error slot of every field: what the bridge's errors.<key> lands in, and what editing the field clears */
    printf("slot admin_user %%d\n", slot_of(HIT_INSTALL_ADMIN_USER));
    printf("slot password %%d\n", slot_of(HIT_INSTALL_PASSWORD));
    printf("slot confirm %%d\n", slot_of(HIT_INSTALL_CONFIRM));
    printf("slot root_password %%d\n", slot_of(HIT_INSTALL_ROOT_PASSWORD));
    printf("slot root_confirm %%d\n", slot_of(HIT_INSTALL_ROOT_CONFIRM));
    printf("slot timezone %%d\n", slot_of(HIT_INSTALL_TIMEZONE));
    printf("slot ntp_servers %%d\n", slot_of(HIT_INSTALL_NTP_SERVERS));
    printf("slot backup_other %%d\n", slot_of(HIT_INSTALL_BACKUP_OTHER_GB));
    printf("slot backup_time %%d\n", slot_of(HIT_INSTALL_BACKUP_TIME));
    static const char *KEYS[] = { "admin_user", "password", "password_confirm", "current_password", "timezone",
        "root_password", "root_password_confirm", "ntp_servers", "backup_reserve_gb", "backup_time", "clock_manual" };
    for (unsigned i = 0; i < sizeof KEYS / sizeof *KEYS; i++) printf("err %%s %%d\n", KEYS[i], error_slot(KEYS[i]));
    return 0;
}
'''


@pytest.fixture(scope="module")
def out(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("no-rerun-4898")
    source = tmp / "no_rerun.c"
    source.write_text(DRIVER % {"install_c": (SRC / "install.c").as_posix()}, encoding="utf-8")
    binary = tmp / "no_rerun"
    command = ('set -e; cc -O2 -Wall -Wextra -std=c11 -D_GNU_SOURCE $(pkg-config --cflags cairo) '
               '-I"$1" -o "$2" "$3" $(pkg-config --libs cairo) -lm')
    build = subprocess.run(["sh", "-c", command, "_", str(SRC), str(binary), str(source)],
                           capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(binary), "cat >/dev/null", str(ADMIN)], capture_output=True, text=True,
                         timeout=30, stdin=subprocess.DEVNULL)
    assert run.returncode == 0, run.stderr
    got: dict = {"tabs": [], "slot": {}, "err": {}}
    for line in run.stdout.splitlines():
        kind, _, rest = line.partition(" ")
        if kind == "start":
            got["start"] = rest
        elif kind == "tab":
            got["tabs"].append(rest)
        elif kind == "json":
            got["json"] = rest
        elif kind in ("slot", "err"):
            key, _, value = rest.partition(" ")
            got[kind][key] = int(value)
    assert len(got["tabs"]) == 24, run.stdout
    return got


#: the admin screen's keyboard ring, in reading order -- nothing between the user and the password
RING = ["HIT_INSTALL_ADMIN_USER", "HIT_INSTALL_PASSWORD", "HIT_INSTALL_SHOW_PASSWORD", "HIT_INSTALL_CONFIRM",
        "HIT_INSTALL_SHOW_CONFIRM", "HIT_INSTALL_ROOT_PASSWORD", "HIT_INSTALL_SHOW_ROOT",
        "HIT_INSTALL_ROOT_CONFIRM", "HIT_INSTALL_SHOW_ROOT_CONFIRM"]


@NATIVE
def test_a_bridge_that_says_rerun_adds_no_field_to_the_admin_screen(out):
    """24 Tabs walk the ring two and a half times: the same nine stops, in reading order, nothing between them."""
    assert out["start"] == "HIT_INSTALL_ADMIN_USER"
    assert out["tabs"] == [RING[(i + 1) % len(RING)] for i in range(24)], out["tabs"]


@NATIVE
def test_the_form_next_sends_has_no_current_password(out):
    assert '"current_password"' not in out["json"], out["json"]
    assert '"password_confirm"' in out["json"], "the guard must see the form it is checking"


@NATIVE
def test_the_other_admin_fields_keep_their_error_slots(out):
    """13 was the existing password's. It stays empty, so no other number in `field_error` moves."""
    assert out["slot"] == {"admin_user": 10, "password": 11, "confirm": 12, "root_password": 15, "root_confirm": 16,
                           "timezone": 14, "ntp_servers": 17, "backup_other": 18, "backup_time": 19}
    assert out["err"]["admin_user"] == 10 and out["err"]["password"] == 11 and out["err"]["password_confirm"] == 12
    assert out["err"]["timezone"] == 14 and out["err"]["root_password"] == 15
    assert out["err"]["root_password_confirm"] == 16 and out["err"]["ntp_servers"] == 17
    assert out["err"]["backup_reserve_gb"] == 18 and out["err"]["backup_time"] == 19 and out["err"]["clock_manual"] == 20


@NATIVE
def test_an_error_for_the_deleted_field_lands_nowhere(out):
    assert out["err"]["current_password"] == -1
