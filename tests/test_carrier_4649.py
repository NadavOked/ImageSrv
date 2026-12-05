"""#4649 — כבל רשת שלוף מוריד את "שרת מחובר" מיד, בלי לחכות ל-hello הבא.

כלל נדב: כשהמערכת כבר יודעת על תקלה — מציגים ומתריעים מיד, בלי חסד של X שניות.
הסוכן קורא את ה-carrier של כרטיסי הרשת (`agent/lib/gui/guilink.sh`) וכותב
`carrier=0|1` לקובץ המצב; הגואי (`standby_conn`) מחזיר "לא מחובר" ב-`carrier=0`
לפני שהוא מסתכל על ה-hello.

* **הסוכן** — מצייר sysfs מדומה (`SYSFS_ROOT`) ומריץ את הפונקציה האמיתית.
* **הגואי** — `--png` מול קובץ מצב, וספירת פיקסלים בצבעי הטוקנים.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, _build_gui, _count_color, _pkgconfig, _png, _png_rgb, _token, posix, sh
from test_native_standby_1304 import MARK, TWO, _count, _render

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"

_SH = requires_native(("bash", BASH))
_GUI = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui נבנה על המעבדה בלבד",
)

LIBS = f'. {posix(AGENT)}/lib/gui/guistate.sh; . {posix(AGENT)}/lib/gui/guilink.sh; '


def _sysfs(tmp_path: Path, nics: dict[str, str | None]) -> Path:
    """{שם: תוכן קובץ carrier} — None = אין קובץ carrier בכלל (כרטיס שהורד)."""
    root = tmp_path / "sys"
    for name, value in nics.items():
        d = root / "class" / "net" / name
        d.mkdir(parents=True)
        if value is not None:
            (d / "carrier").write_text(value, newline="\n")
    (root / "class" / "net").mkdir(parents=True, exist_ok=True)
    return root


def _records(tmp_path: Path, nics: dict[str, str | None]) -> list[str]:
    root = _sysfs(tmp_path, nics)
    out = sh(f'export SYSFS_ROOT={posix(root)!r}; {LIBS} gui_carrier_records; echo rc=$?')
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[-1] == "rc=0", lines            # the function never fails the state write
    return lines[:-1]


# --- הסוכן: מה נכתב ----------------------------------------------------------------


@_SH
def test_a_pulled_cable_is_carrier_0_and_loopback_does_not_count(tmp_path):
    """lo קורא 1 תמיד: אם הוא נספר, כבל שלוף לא היה נראה לעולם."""
    assert _records(tmp_path, {"lo": "1\n", "eth0": "0\n"}) == ["carrier=0"]


@_SH
def test_one_interface_up_is_carrier_1(tmp_path):
    """שני כרטיסים, אחד שלוף: השרת עוד יכול לענות דרך השני — לא "שלוף"."""
    assert _records(tmp_path, {"lo": "1\n", "eth0": "0\n", "eth1": "1\n"}) == ["carrier=1"]


@_SH
def test_an_interface_that_cannot_be_read_says_nothing_not_pulled(tmp_path):
    """עיקרון 5: כרטיס שהורד עונה EINVAL (אין קריאה), וקובץ ריק אינו 0 —
    "לא נקרא" אינו "שלוף", ואין רשומה."""
    assert _records(tmp_path / "a", {"lo": "1\n", "eth0": None}) == []
    assert _records(tmp_path / "b", {"lo": "1\n", "eth0": ""}) == []
    assert _records(tmp_path / "c", {}) == []
    assert _records(tmp_path / "d", {"eth0": "garbage\n"}) == []


@_SH
def test_a_pulled_cable_beside_an_unreadable_card_is_still_pulled(tmp_path):
    """הכרטיס היחיד שנקרא קרא 0, ואף כרטיס אחר לא קרא 1: זו ראיה חיובית."""
    assert _records(tmp_path, {"eth0": "0\n", "eth1": None}) == ["carrier=0"]


@_SH
def test_every_screen_carries_the_record_through_gui_hello_state(tmp_path):
    root = _sysfs(tmp_path, {"eth0": "0\n"})
    run = tmp_path / "run"; run.mkdir()
    out = sh(f'export SYSFS_ROOT={posix(root)!r} RUN_DIR={posix(run)!r} IMAGESRV_TEST=1 GUI_SCREEN=cloner; '
             f'{LIBS} gui_hello_state; echo rc=$?')
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[-1] == "rc=0" and "carrier=0" in lines, lines
    assert "hello_age=" in lines and "hello_rc=" in lines, lines   # the records it always wrote are still there


@_SH
def test_the_state_still_writes_without_the_carrier_library(tmp_path):
    """guilink.sh הוא וו אופציונלי (כמו ask_gui_records): בלעדיו אין רשומה, וה-hello נכתב."""
    run = tmp_path / "run"; run.mkdir()
    out = sh(f'export RUN_DIR={posix(run)!r} IMAGESRV_TEST=1; . {posix(AGENT)}/lib/gui/guistate.sh; '
             'gui_hello_state; echo rc=$?')
    assert out.returncode == 0, out.stderr
    lines = out.stdout.splitlines()
    assert lines[-1] == "rc=0" and not [l for l in lines if l.startswith("carrier=")], lines
    assert "hello_age=" in lines, lines


def test_both_load_chains_load_the_carrier_library():
    """imagesrv-agent וגם ה-kiosk (gui_libs): ספרייה שחסרה בשרשרת היא "לא נכתב" בשקט (#834)."""
    assert 'guilink.sh' in (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    assert 'guilink.sh' in (AGENT / "lib" / "gui" / "guibridge.sh").read_text(encoding="utf-8")


# --- הגואי: מה מצויר ---------------------------------------------------------------


@_GUI
def test_standby_goes_red_at_once_on_a_pulled_cable_though_the_last_hello_was_a_fresh_200(tmp_path):
    """אותו hello טרי (200 לפני 4 שנ') פעמיים: carrier=1 = נקודה ירוקה, carrier=0 = X אדום."""
    up = _render(tmp_path, "up", "hello_age=4\nhello_rc=200\ncarrier=1\n" + TWO)
    pulled = _render(tmp_path, "pulled", "hello_age=4\nhello_rc=200\ncarrier=0\n" + TWO)
    for t in ("light", "dark"):
        green, red = _token("--clr-success", t), _token("--clr-danger", t)
        assert _count(up[t], MARK, green) >= 120 and _count(up[t], MARK, red) == 0, t
        assert _count(pulled[t], MARK, red) >= 25, t
        assert _count(pulled[t], MARK, green) == 0, t


@_GUI
def test_a_carrier_that_is_not_exactly_0_or_1_is_not_said(tmp_path):
    """רשומה ריקה או לא מוכרת אינה "שלוף" וגם לא "מחובר": ה-hello מכריע, כמו קודם."""
    for name, value in (("empty", ""), ("two", "2"), ("word", "down")):
        img = _render(tmp_path, name, f"hello_age=4\nhello_rc=200\ncarrier={value}\n" + TWO)
        assert _count(img["light"], MARK, _token("--clr-success")) >= 120, name
        assert _count(img["light"], MARK, _token("--clr-danger")) == 0, name


@_GUI
def test_a_pulled_cable_is_red_before_the_first_hello_too(tmp_path):
    """לפני hello ראשון נקודה אפורה — אבל כבל שלוף ידוע כבר עכשיו."""
    img = _render(tmp_path, "early", "hello_age=\nhello_rc=\ncarrier=0\n" + TWO)
    assert _count(img["light"], MARK, _token("--clr-danger")) >= 25


def _menu_red(tmp_path: Path, binary: Path, name: str, hello: str) -> int:
    state = tmp_path / f"{name}.txt"
    state.write_text(f"server_name=TA\nserver_addr=10.44.0.1\n{hello}message=x|y\n", newline="\n")
    _png(binary, tmp_path / name, state, "1280x800")
    _, _, ch, px = _png_rgb(tmp_path / f"{name}-menu-light.png")
    return _count_color(px, ch, _token("--clr-danger-fg"))


@_GUI
def test_the_menu_server_pill_goes_red_at_once_on_a_pulled_cable(tmp_path):
    """הפיל של תפריט הבנייה: 200 טרי + carrier=0 אדום (נאמר "לא מחובר · כבל הרשת מנותק"),
    carrier=1 ירוק. הכרטיס "שחזור" אדום בשניהם, ולכן משווים."""
    binary = _build_gui(tmp_path)
    up = _menu_red(tmp_path, binary, "up", "hello_age=4\nhello_rc=200\ncarrier=1\n")
    pulled = _menu_red(tmp_path, binary, "pulled", "hello_age=4\nhello_rc=200\ncarrier=0\n")
    assert pulled - up > 25, (pulled, up)


@_GUI
def test_a_hello_that_ran_and_got_no_answer_is_not_connected_not_unchecked(tmp_path):
    """hello שרץ (age=6) ולא קיבל תשובת HTTP (rc ריק) אמר "החיבור טרם נבדק" (אפור).
    זה כשל שנבדק — אדום. רק "אף hello עוד" נשאר אפור."""
    binary = _build_gui(tmp_path)
    failed = _menu_red(tmp_path, binary, "failed", "hello_age=6\nhello_rc=\n")
    never = _menu_red(tmp_path, binary, "never", "hello_age=\nhello_rc=\n")
    assert failed - never > 25, (failed, never)
