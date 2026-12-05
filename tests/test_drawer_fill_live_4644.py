"""#4644 + #4658 (הכרעת נדב 03/12): מגירה שחזרה ומשלימה היא שורת כתיבה רגילה, ומתחתיה שורה אחת שיורדת בזמן אמת.

ברזל 02/12 (D25, משכפל 1): התג "מצטרף ומשלים" נשאר לכל הסבב, והמספר "חסרות 17408 חתיכות" עמד על אותו ערך בשלושה
צילומים לאורך שמונה דקות, בזמן שנכתבו עוד 30GB. שורש: `_fl_note` (`drawerfill.sh`) כתב את `targets/<dev>/rejoin` פעם אחת,
ברגע ההחלטה, והמסך הציג "מצטרף ומשלים" כל עוד הקובץ היה קיים.

ההכרעה: אחרי חזרה לזרם התג הוא "כותב" רגיל, ומתחתיו השורה "משלים: נשארו N חתיכות" שיורדת ונעלמת ב-0 (#4644). פס אחד וזמן
אחד לכל הדיסק, וההשלמה רק בשורה המשנית, בלי פס שני ובלי זמן משלה (#4658).

* **הסוכן:** `_db_part` האמיתית (`drawerfill.sh`) על הרתמה של test_chunkrecv_2533.py: בזמן ש-`chunkcast apply` כותב, הקובץ
  `rejoin` נקרא מחדש ויורד. נמדד בשלוש נקודות -- לפני ההבזקה הראשונה, אחרי שהיא נכתבה, ואחרי שההשלמה נגמרה.
* **המסך:** המנתח האמיתי והציור האמיתי, כמו test_drawer_fill_screen_3064.py.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import test_chunkrecv_2533 as base
from native import requires_native
from test_agent import AGENT, BASH, posix
from test_chunkrecv_2533 import DONE, RECEIVE1, _run
from test_cloner_gui import GUI, _pkgconfig
from test_drawer_fill_screen_3064 import DRIVER, G, bays, run_driver, state

# the same two settings as test_drawer_rejoin_3181.py: a real second in `sleep`, a drawer pulled and back as sdc -- and chunks 2, 3 and 4 missing
MID = ("RECV_DIES=sdb:vanish RECV_PARTIAL=1 REAL_SLEEP=1 TEST_START_CEILING=30 RECV_BACK_AS=sdc PLUG_EVENT=1 RECV_TAIL=8 "
       "SIDE_STATE='2 0-1' DRAWER_FILL_TICK_S=1")


def _patched_harness() -> str:
    """The fake `chunkcast apply` writes two flushes. Between them the harness copies the drawer's `rejoin` -- what the screen is
    told -- and it waits for the agent's own count to fall (an event, not a number of seconds), so the test is not load-sensitive."""
    h = base.HARNESS
    first = 'command sleep 1.5; echo FLUSH >> "$RUN_DIR/order"; _fake_state 3 "0-2" "$@"'
    second = 'else command sleep "${APPLY_SLOW:-1.5}"; fi'
    assert first in h and second in h, "the harness changed: the snapshots have nowhere to go"
    rj = '"$RUN_DIR/targets/sdc/rejoin"'
    h = h.replace(first, f'command sleep 1.5; cp -f {rj} "$RUN_DIR/rejoin.pre" 2>/dev/null; echo FLUSH >> "$RUN_DIR/order"; _fake_state 3 "0-2" "$@"')
    return h.replace(second, 'else for _w in $(seq 1 150); do grep -q \'"missing":1,\' ' + rj + ' 2>/dev/null && break; command sleep 0.1; done; '
                     f'cp -f {rj} "$RUN_DIR/rejoin.mid" 2>/dev/null; fi')


@requires_native(("bash", BASH), "jq", why="התשובות של השרת נקראות ב-jq, כמו בסוכן")
def test_what_a_returned_drawer_lacks_falls_while_the_fetch_writes_and_is_gone_when_it_is_whole(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "HARNESS", _patched_harness())
    got = _run(tmp_path, [RECEIVE1, DONE], env=MID)
    assert got["trace"][-1] == "rc=0" and "DONE sdc" in got["trace"], got
    pre = json.loads((tmp_path / "rejoin.pre").read_text())
    mid = json.loads((tmp_path / "rejoin.mid").read_text())
    # three chunks lacked (2, 3, 4) when the fetch began: the first flush made chunk 2 durable (its ledger: 0-2) -> two lacked,
    # said while `apply` still ran
    assert (pre["missing"], pre["step"], pre["part"], pre["chunks"]) == (3, "http", 3, 5), pre
    assert (mid["missing"], mid["step"], mid["part"], mid["chunks"]) == (2, "http", 3, 5), mid
    assert not (tmp_path / "targets" / "sdc" / "rejoin").exists(), "whole: the report says nothing more of it"


# --- the guard: a count that did not fall is no news ------------------------------------------------------------

TICK = r'''
RUN_DIR="$1"; _dp_bs="$RUN_DIR/p3.state"; _dp_ls="$RUN_DIR/missing.list"; LOG_FILE=/dev/null
log() { :; }
. "$2"
_db_line() { awk -v n="$2" '$1 == n { print; f = 1 } END { exit !f }' "$1" 2>/dev/null; }
mkdir -p "$RUN_DIR/targets/sdc"; echo writing > "$RUN_DIR/targets/sdc/state"
_ft_was=3
_fl_tick sdc 3 /dev/sdc3 5
cat "$RUN_DIR/targets/sdc/rejoin" 2>/dev/null || echo NOTHING
'''


@requires_native(("bash", BASH), why="the agent's shell")
@pytest.mark.parametrize("state_file, want", [
    ("chunkcast-state 1 abc 3 5\n/dev/sdc3 ok 4 0-3\n", 1),         # it fell (5 chunks, 4 durable): said
    ("chunkcast-state 1 abc 3 5\n/dev/sdc3 ok 2 0-1\n", None),      # 3 lack, as before: nothing new
    (None, None),                                                   # the file is not read: it counts every chunk as missing -- no news
])
def test_only_a_count_that_fell_is_said(tmp_path, state_file, want):
    run = tmp_path / "run"
    run.mkdir()
    if state_file is not None:
        (run / "p3.state").write_text(state_file, newline="\n")
    (tmp_path / "t.sh").write_text(TICK, newline="\n")
    out = subprocess.run([BASH, str(tmp_path / "t.sh"), posix(run), posix(AGENT / "lib" / "restore" / "drawerfill.sh")],
                         capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL).stdout.strip()
    if want is None:
        assert out == "NOTHING", out
    else:
        assert json.loads(out)["missing"] == want, out


# --- the screen ----------------------------------------------------------------------------------------------------

# the existing driver prints the line raw; a line of two lines would be two lines of its output: this one prints \n as text, and line2
DRIVER2 = DRIVER.replace(
    'printf("bay=%d|%s|%s|%.2f\\n", g->kind, g->pill ? g->pill : "", g->line, g->share);',
    'printf("bay=%d|%s|", g->kind, g->pill ? g->pill : ""); for (const char *c = g->line; *c; c++) { if (*c == \'\\n\') fputs("\\\\n", stdout); else putchar(*c); } '
    'printf("|%.2f|%d\\n", g->share, g->line2);')
assert DRIVER2 != DRIVER, "the base driver changed"

_GUI = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    ("bash", BASH),
    why="native-gui נבנה על המעבדה בלבד",
)


@pytest.fixture(scope="module")
def driver2(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("fill4644")
    (d / "driver.c").write_text(DRIVER2, newline="\n")
    srcs = subprocess.run(["make", "-s", "-f", "Makefile", "print-gui-src"], cwd=str(GUI), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL).stdout.split()
    srcs = [str(GUI / s) for s in srcs if not s.endswith("main.c")]
    build = subprocess.run([BASH, "-c", 'cc -O1 -Wall -Wextra -Werror -std=c11 -D_GNU_SOURCE -I"$1/src" $(pkg-config --cflags pangocairo cairo libdrm) '
                            '-Wl,--wrap=lc_bay_draw -o "$2" "$3" ${@:4} $(pkg-config --libs pangocairo cairo libdrm) -lm',
                            "_", posix(GUI), posix(d / "drv"), posix(d / "driver.c"), *srcs],
                           capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    assert build.returncode == 0, build.stderr
    return d / "drv"


def first_bay(driver: Path, tmp_path: Path, extra: str, *, rate: int = 55_000_000) -> list[str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    text = state(extra).replace("|55000000|840|1|SATA 0", f"|{rate}|840|1|SATA 0", 1)
    return bays(run_driver(driver, tmp_path, text))[0]    # kind, pill, line, share, line2


@_GUI
@pytest.mark.parametrize("missing", [17408, 412, 1])
def test_a_completing_drawer_is_a_plain_writing_row_with_one_second_line_that_says_what_is_left(driver2, tmp_path, missing):
    kind, pill, line, share, line2 = first_bay(driver2, tmp_path, f"drawer_fill=sda|3|{missing}|18254\n")
    assert pill == "", "the tag is the writing row's own: no 'מצטרף ומשלים'"
    assert line.startswith("כותב") and "55 MB/s" in line, line          # the disk's own line and rate, as on any writing drawer
    assert line.endswith(f"\\nמשלים: נשארו {missing} חתיכות"), line      # a second line, under it
    assert (share, line2) == ("0.40", "1"), (share, line2)               # the ONE bar is the disk's: 8 of 20 GB. No bar of its own


@_GUI
def test_the_second_line_follows_the_count_it_is_given_and_is_gone_at_zero(driver2, tmp_path):
    falling = [first_bay(driver2, tmp_path / str(n), f"drawer_fill=sda|3|{n}|100\n")[2] for n in (30, 7, 0)]
    assert falling[0].endswith("נשארו 30 חתיכות") and falling[1].endswith("נשארו 7 חתיכות"), falling
    assert "משלים" not in falling[2] and falling[2].startswith("כותב"), falling[2]


@_GUI
@pytest.mark.parametrize("extra, rate", [
    ("drawer_fill=sda|3|412|1000\ndrawer_stall=sda|waiting_disk|12|120\n", 55_000_000),   # the agent says it stands
    ("drawer_fill=sda|3|412|1000\n", 0),                                                  # the rate is measured still
])
def test_a_completion_that_stands_is_a_wait_and_not_a_completing_line(driver2, tmp_path, extra, rate):
    kind, pill, line, share, line2 = first_bay(driver2, tmp_path, extra, rate=rate)
    assert "משלים" not in line and "ממתין" in line, line


@_GUI
def test_a_drawer_that_does_not_complete_is_as_it_was(driver2, tmp_path):
    kind, pill, line, share, line2 = first_bay(driver2, tmp_path, "")
    assert pill == "" and line.startswith("כותב") and "משלים" not in line and line2 == "0", (pill, line, line2)
