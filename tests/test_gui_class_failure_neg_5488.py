"""#5488 -- negative control for `native-gui/src/screens_class.c` (the class picker and the live class round) and
`native-gui/src/screens_failure.c` (the one failure screen), child of #5267 and #5178.

The tests that existed for the two screens look at a badge's colour and at what the agent writes into the state file; none of
them reads what the screen *says* for each state. Here the real GUI is built (`_build_gui`), a state file is injected and the
text it drew is read back from `--png` with `IMAGESRV_GUI_TEXTLOG` (the same oracle as `test_native_smart_table_1859.py`);
the colour of a card is read from the pixels. The expectations are written from what the two files say they do (their
comments, the mockup of #1550 and the words in the code), not copied from an output.

screens_class.c
* the picker: one card per class with its machine count, "none registered" for a class with no machines, the empty-list
  sentence when there are no classes at all; a class without machines is dimmed and a class with machines is not drawn as
  hovered when nothing is hovered.
* the live round: the id line, the meta line, the hint that depends on whether the round is still open (and the time left),
  "מחשבים בסבב" as `joined / expected`, the "start now" button only while the round is open, the stop and back buttons, the
  three metric boxes and the class error.

screens_failure.c
* the status word of the top bar for each kind of failure (a failure, a server that was not told, a machine not registered,
  a server screen, no contact with the server, a reboot counting down), the "stays on" pill and when it is not drawn, the
  context strip, the reasons, the numbered rows, the steps, the buttons (the first carries Enter, unless it is the F2 one),
  and that every list stops at its last item.

Mutations (12/12/2026, WSL Debian, 12 of the 44 drawn up, one at a time): 10 are failed by a test of this file, 2 are not.

Not tested -- not equivalent, no test of this file can tell them apart (#5543):
* screens_class.c `int hov = !dim && hovered(a, c);` -> `hovered(a, c)`: a class with no machines drawn as hovered when the pointer is
  on it. `--png` draws one card and has no pointer; the live GUI, driven by a pointer made with uinput, did not reach the class screen
  (it draws the build machine's home), so there is no way to put a pointer on a dim card without changing production code.
* screens_failure.c `s->fail_hold && s->end_poweroff_at <= 0` -> `s->fail_hold`: the "stays on" pill while the machine counts to its
  power-off. `--png` zeroes `end_poweroff_at` for every card but the end ones (main.c), so the failure card never has it.

Equivalent: none found.
"""

from __future__ import annotations

import shutil

import pytest
from native import requires_native
from test_cloner_gui import _build_gui, _pkgconfig, _png_rgb, _token
from test_native_smart_table_1859 import count, render

GUI_BUILD = requires_native(
    ("cc", shutil.which("cc") or shutil.which("gcc")),
    ("pango/cairo/libdrm", _pkgconfig("pangocairo", "cairo", "libdrm")),
    why="native-gui is built on the lab only",
)

HEAD = ("machine_name=BUILD-01\nserver_name=imagesrv-ta\nserver_addr=10.44.0.1\nmessage=x|y\n"
        "hello_age=4\nhello_rc=200\n")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5488"))


def card(binary, tmp_path, text: str, name: str, size: str = "1920x1080") -> list[str]:
    return render(binary, tmp_path, text, size)[name]


def between(lines: list[str], first: str, last: str) -> list[str]:
    """What the screen drew: from its first text up to (not including) the next text that is not its own."""
    return lines[lines.index(first):lines.index(last, lines.index(first))]


# --- the class picker -------------------------------------------------------------------------------------------

CLASSES = "class=g1|כיתה א׳|12\nclass=g2|כיתה ב׳|0\nclass=g3|מעבדת מחשבים|30\n"
NO_MACHINES = "אין מחשבים רשומים — מוסיפים בקונסולה, במסך המחשבים"


@GUI_BUILD
def test_the_picker_has_one_card_per_class_and_says_how_many_machines_each_has(binary, tmp_path):
    lines = card(binary, tmp_path, HEAD + CLASSES, "class-light")
    assert between(lines, "הפצה לכיתות", "חזרה") == [
        "הפצה לכיתות", "לאיזו כיתה נפתח הסבב",
        "כיתה א׳", "12 מחשבים רשומים", "כיתה ב׳", NO_MACHINES, "מעבדת מחשבים", "30 מחשבים רשומים"], \
        "three cards, the second one with its own words for a class with no machines, and nothing after the last class"
    one = card(binary, tmp_path, HEAD + "class=g9|כיתה ט׳|1\n", "class-light")
    assert "1 מחשבים רשומים" in one and "אין עדיין כיתות — מגדירים אותן בקונסולה, במסך המחשבים." not in one


@GUI_BUILD
def test_without_classes_the_picker_says_so_and_without_machines_the_card_is_dimmed(binary, tmp_path):
    empty = card(binary, tmp_path, HEAD, "class-light")
    sentence = "אין עדיין כיתות — מגדירים אותן בקונסולה, במסך המחשבים."
    assert empty.count(sentence) == 1, "no classes: the sentence, once"
    assert between(empty, "הפצה לכיתות", "חזרה")[2:] == [sentence], "and no card"
    assert sentence not in card(binary, tmp_path, HEAD + CLASSES, "class-light"), "classes: no sentence"
    ink = _token("--clr-text")
    full = render(binary, tmp_path, HEAD + "class=g1|כיתה א׳|12\n", "1920x1080")   # noqa: F841 -- the PNG is written by render
    full_ink = count(_png_rgb(tmp_path / "p-class-light.png"), (0, 0, 1920, 1080), ink, tol=6)
    render(binary, tmp_path, HEAD + "class=g1|כיתה א׳|0\n", "1920x1080")
    dim_ink = count(_png_rgb(tmp_path / "p-class-light.png"), (0, 0, 1920, 1080), ink, tol=6)
    assert dim_ink < full_ink - 150, f"a class with no machines is drawn at .55 opacity: {dim_ink} px of full ink against {full_ink}"


@GUI_BUILD
def test_a_card_is_drawn_as_hovered_only_when_the_mouse_is_on_it(binary, tmp_path):
    render(binary, tmp_path, HEAD + CLASSES, "1920x1080")
    soft = count(_png_rgb(tmp_path / "p-class-light.png"), (0, 0, 1920, 1080), _token("--clr-action-soft"), tol=2)
    assert soft < 400, f"{soft} px of the hover fill with the mouse nowhere"


# --- the live class round ---------------------------------------------------------------------------------------

LIVE = "class=g1|כיתה א׳|12\nsession=office365|PC-|כיתה א׳|{open}|{joined}|{expected}|{left}\n"
OPEN_HINT = "הסבב פתוח — כל מחשב שעולה מצטרף. השידור יתחיל כשכולם יגיעו, בעוד {m}:{s:02d} דקות, או בלחיצה."
RUNNING_HINT = "השידור רץ. עומדים בכיתה ורואים מי תקוע — בלי לעבור בין מסכים."


def live(binary, tmp_path, extra="", **kw) -> list[str]:
    fields = {"open": 1, "joined": 5, "expected": 12, "left": 125} | kw
    return card(binary, tmp_path, HEAD + LIVE.format(**fields) + extra, "class-live-light")


@GUI_BUILD
def test_an_open_round_says_how_long_it_waits_and_offers_to_start_now(binary, tmp_path):
    lines = live(binary, tmp_path)
    assert between(lines, "הפצה לכיתות", "עוד לא הצטרף אף מחשב — הכיתה מתעוררת.")[:11] == [
        "הפצה לכיתות", "משדר: office365 · PC- — כיתה א׳", "כיתה א׳ · סבב פעיל", "office365 · PC-",
        OPEN_HINT.format(m=2, s=5), "מחשבים בסבב", "5 / 12", "התחל עכשיו", "עצור סבב…", "חזרה", "Xgל"], \
        "the id, the meta, the hint with the time left, the count, then the three buttons in this order"
    assert OPEN_HINT.format(m=0, s=7) in live(binary, tmp_path, left=7), "seconds are two digits and the minutes are not padded"
    assert OPEN_HINT.format(m=10, s=0) in live(binary, tmp_path, left=600)


@GUI_BUILD
def test_a_running_round_has_no_start_button_and_no_waiting_hint(binary, tmp_path):
    lines = live(binary, tmp_path, open=0)
    top = between(lines, "הפצה לכיתות", "עוד לא הצטרף אף מחשב — הכיתה מתעוררת.")
    assert RUNNING_HINT in top and "התחל עכשיו" not in top and "עצור סבב…" in top and "חזרה" in top
    assert not any(line.startswith("הסבב פתוח") for line in lines)
    assert not any(line.startswith("השידור רץ") for line in live(binary, tmp_path)), "the open round has the other hint"


@GUI_BUILD
def test_the_round_card_has_three_metrics_and_the_class_error(binary, tmp_path):
    lines = live(binary, tmp_path, extra="class_error=הכיתה לא נפתחה\n")
    tail = lines[lines.index("הכיתה לא נפתחה"):]
    assert tail[:8] == ["הכיתה לא נפתחה", "כיתה", "כיתה א׳", "Xgל", "מחשבים בסבב", "5 / 12", "Xgל", "אימג'"], tail[:9]
    assert tail[8] == "office365"
    none = live(binary, tmp_path)
    assert none[none.index("עוד לא הצטרף אף מחשב — הכיתה מתעוררת.") + 1] == "", "no error: an empty line, not an old one"
    assert none.count("5 / 12") == 2, "the count is on the round card and in its metric"


# --- the failure screen -----------------------------------------------------------------------------------------

BAD = "fail=bad|1|הכתיבה נכשלה|write failed on sda|cloner\n"
FAILED_WORD = "נכשל · המחשב נשאר דלוק"
STAYS_ON = "המחשב נשאר דלוק — לא ייכבה לבד"
FULL = (BAD + "fail_why=שגיאת כתיבה בדיסק היעד\nfail_safe=המידע במקור לא נפגע\n"
        "fail_ctx=מכונה|CLONER-02\nfail_ctx=כתובת|3C:52:82:A1:00:1F\nfail_ctx=משימה|clone\n"
        "fail_row=דיסק 1|WDC WD5000AAKX|bad|נכשל\nfail_row=דיסק 2|Samsung|ok|תקין\n"
        "fail_step=בדוק את הכבל\nfail_step=נסה דיסק אחר\n"
        "fail_btn=retry|נסה שוב\nfail_btn=reboot|אתחל מהדיסק המקומי\n")


def fail(binary, tmp_path, block: str, hello="hello_age=4\nhello_rc=200\n") -> list[str]:
    return card(binary, tmp_path, "machine_name=CLONER-02\nserver_name=imagesrv-ta\nserver_addr=10.44.0.1\nmessage=x|y\n" + hello + block,
                "failure-light")


def body(lines: list[str], title: str, word: str) -> list[str]:
    """What screen_failure drew: from the title to the status word of the top bar."""
    return between(lines, title, word)


@GUI_BUILD
def test_the_failure_screen_draws_each_part_once_in_the_order_of_the_mockup(binary, tmp_path):
    lines = fail(binary, tmp_path, FULL)
    assert body(lines, "הכתיבה נכשלה", FAILED_WORD) == [
        "הכתיבה נכשלה", "write failed on sda", STAYS_ON, STAYS_ON,            # the title row: title, the English line, the pill
        "מכונה", "CLONER-02", "כתובת", "3C:52:82:A1:00:1F", "משימה", "clone",    # the strip: three cells, label then value
        "מה קרה", "מה אפשר לעשות", "שגיאת כתיבה בדיסק היעד", "המידע במקור לא נפגע",   # the two cards: the reason and the safe line
        "נכשל", "דיסק 1", "WDC WD5000AAKX", "תקין", "דיסק 2", "Samsung",       # the rows, measured
        "בדוק את הכבל", "נסה דיסק אחר",                                          # the steps
        " Enter   נסה שוב", "אתחל מהדיסק המקומי",                                # the buttons, measured
        "1", "נכשל", "נכשל", "2", "תקין", "תקין",                               # the rows, drawn: number then pill
        " Enter   נסה שוב", "אתחל מהדיסק המקומי"], "each list stops at its last item and nothing is drawn for an item that is not there"


@GUI_BUILD
def test_a_screen_with_only_a_title_has_no_strip_no_rows_no_steps_and_no_buttons(binary, tmp_path):
    lines = fail(binary, tmp_path, "fail=bad|1|הכתיבה נכשלה||cloner\n")
    assert body(lines, "הכתיבה נכשלה", FAILED_WORD) == ["הכתיבה נכשלה", STAYS_ON, STAYS_ON, "מה קרה", "מה אפשר לעשות", "הכתיבה נכשלה"], \
        "no English line, no strip, no safe line; the reason falls back to the title"
    why = fail(binary, tmp_path, "fail=bad|1|הכתיבה נכשלה||cloner\nfail_why=הסיבה\n")
    assert "הסיבה" in body(why, "הכתיבה נכשלה", FAILED_WORD) and body(why, "הכתיבה נכשלה", FAILED_WORD).count("הכתיבה נכשלה") == 1


@GUI_BUILD
def test_the_first_button_carries_enter_unless_it_is_the_f2_one(binary, tmp_path):
    f2 = body(fail(binary, tmp_path, BAD + "fail_btn=a|F2 אתחל\nfail_btn=b|נסה שוב\n"), "הכתיבה נכשלה", FAILED_WORD)
    assert "F2 אתחל" in f2 and "נסה שוב" in f2, "the F2 button has its key in its label and no Enter chip"
    assert not any("Enter" in line for line in f2)
    plain = body(fail(binary, tmp_path, BAD + "fail_btn=a|אתחל\nfail_btn=b|נסה שוב\n"), "הכתיבה נכשלה", FAILED_WORD)
    assert [line for line in plain if "Enter" in line] == [" Enter   אתחל"] * 2, "only the first, once measured and once drawn"
    assert "נסה שוב" in plain


@GUI_BUILD
@pytest.mark.parametrize(("block", "hello", "word"), [
    (BAD, "hello_age=4\nhello_rc=200\n", FAILED_WORD),
    ("fail=warn|1|השרת לא עודכן|s|cloner\n", "hello_age=4\nhello_rc=200\n", "ממתין לאישור השרת"),
    ("fail=inf|1|מכונה לא מוכרת|s|unknown\n", "hello_age=4\nhello_rc=200\n", "לא רשום בשרת"),
    (BAD, "hello_age=4\nhello_rc=0\n", "אין קשר עם השרת"),
    (BAD, "hello_age=400\nhello_rc=200\n", "אין קשר עם השרת"),
    ("fail=warn|1|השרת לא עודכן|s|cloner\n", "hello_age=4\nhello_rc=0\n", "אין קשר עם השרת"),
    ("fail=inf|1|מכונה לא מוכרת|s|unknown\n", "hello_age=4\nhello_rc=0\n", "אין קשר עם השרת"),
    (BAD + "fail_at=99999999999\n", "hello_age=4\nhello_rc=200\n", "מאתחל"),
    ("fail=inf|1|מכונה לא מוכרת|s|unknown\nfail_at=99999999999\n", "hello_age=4\nhello_rc=200\n", "עולה מהדיסק המקומי"),
    (BAD + "fail_at=99999999999\n", "hello_age=4\nhello_rc=0\n", "אין קשר עם השרת"),
    ("fail=bad|1|שרת לא מותקן|s|server\n", "hello_age=4\nhello_rc=0\n", FAILED_WORD),
    ("fail=warn|1|שרת לא מותקן|s|server\n", "hello_age=4\nhello_rc=0\n", FAILED_WORD),
])
def test_the_status_word_of_the_top_bar_says_what_the_machine_is_doing(binary, tmp_path, block, hello, word):
    """A server screen has no hello to hear, so its word does not depend on the contact; the others say the contact first."""
    lines = fail(binary, tmp_path, block, hello)
    words = ["נכשל · המחשב נשאר דלוק", "ממתין לאישור השרת", "לא רשום בשרת", "אין קשר עם השרת", "מאתחל", "עולה מהדיסק המקומי"]
    assert [w for w in words if w in lines] == [word], (word, [w for w in words if w in lines])


@GUI_BUILD
def test_the_server_screen_that_is_not_a_failure_says_its_title_as_its_word(binary, tmp_path):
    lines = fail(binary, tmp_path, "fail=inf|1|השרת עדיין לא מותקן|s|server\n", "hello_age=4\nhello_rc=0\n")
    assert lines.count("השרת עדיין לא מותקן") >= 3, "the title row, and the word of the top bar says the same"
    assert FAILED_WORD not in lines and "אין קשר עם השרת" not in lines


@GUI_BUILD
def test_the_pill_says_the_machine_stays_on_or_how_long_to_the_restart(binary, tmp_path):
    stays = fail(binary, tmp_path, BAD)
    assert stays.count(STAYS_ON) == 2
    assert STAYS_ON not in fail(binary, tmp_path, "fail=bad|0|הכתיבה נכשלה|s|cloner\n"), "a screen that is not held has no such pill"
    boot = fail(binary, tmp_path, BAD + "fail_at=99999999999\n")
    assert boot.count("מאתחל בעוד 10 שניות") == 2 and STAYS_ON not in boot, "a restart counting down replaces the pill"
    local = fail(binary, tmp_path, "fail=inf|1|מכונה לא מוכרת|s|unknown\nfail_at=99999999999\n")
    assert local.count("עולה מהדיסק בעוד 10 שניות") == 2 and "מאתחל בעוד 10 שניות" not in local


#: the three glyphs of the badge (24-unit drawings, stroked 2.2): a circle with an X, a triangle with a bar, a circle with an i.
#: Three probes, in units from the middle of the glyph: the circle's left side, a point on the X's diagonal, and the triangle's left
#: side. Only the probes that tell a glyph from the other two are listed for it (the triangle's edge passes near the X's diagonal).
PROBES = {"circle": (-9.5, 0), "diagonal": (-2.5, -2.5), "triangle": (-4.75, -0.25)}
GLYPHS = {
    "bad": ("--clr-danger-soft", "cloner", {"circle": 1, "diagonal": 1, "triangle": 0}),
    "warn": ("--clr-warning-soft", "cloner", {"circle": 0, "triangle": 1}),
    "inf": ("--clr-action-soft", "unknown", {"circle": 1, "diagonal": 0, "triangle": 0}),
}


@GUI_BUILD
@pytest.mark.parametrize("kind", ["bad", "warn", "inf"])
def test_the_badge_is_red_with_an_x_for_a_failure_orange_with_a_bar_for_a_server_not_told_and_blue_with_an_i_for_a_machine_not_registered(
        binary, tmp_path, kind):
    token, who, expected = GLYPHS[kind]
    render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n" + f"fail={kind}|0|כותרת|s|{who}\n", "1920x1080")
    w, _h, ch, px = _png_rgb(tmp_path / "p-failure-light.png")
    tokens = ("--clr-danger-soft", "--clr-warning-soft", "--clr-action-soft")
    found = {t: count((w, _h, ch, px), (0, 0, 1920, 1080), _token(t), tol=3) for t in tokens}
    assert found[token] > 1500, found
    assert all(n < 300 for t, n in found.items() if t != token), found

    def pixel(x, y):
        return tuple(px[(y * w + x) * ch:(y * w + x) * ch + 3])
    soft = _token(token)
    xs, ys = zip(*[(x, y) for y in range(70, 220) for x in range(1300, 1700) if all(abs(a - b) <= 3 for a, b in zip(pixel(x, y), soft, strict=True))],
                 strict=True)
    cx, cy, unit = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (max(xs) - min(xs) + 1) / 60 * 30 / 24

    def inked(dx, dy):
        x, y = round(cx + dx * unit), round(cy + dy * unit)
        return int(any(max(abs(a - b) for a, b in zip(pixel(x + i, y + j), soft, strict=True)) > 80 for i in (-1, 0, 1) for j in (-1, 0, 1)))
    assert {name: inked(*PROBES[name]) for name in expected} == expected, kind


def _drawn_width(binary, tmp_path, value: str) -> int:
    """Width in pixels of what the strip's value cell draws: the picture with the value against the picture with an empty one."""
    def shot(v):
        render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n" + f"fail=bad|0|כותרת|s|cloner\nfail_ctx=שם|{v}\n",
               "1920x1080")
        return _png_rgb(tmp_path / "p-failure-light.png")
    a, b = shot(value), shot("")
    w, h, ch, pa = a
    xs = [x for y in range(min(h, 420)) for x in range(w) if any(abs(pa[(y * w + x) * ch + k] - b[3][(y * w + x) * ch + k]) > 12 for k in range(3))]
    return max(xs) - min(xs) + 1


@GUI_BUILD
def test_a_value_of_capitals_digits_and_colons_is_drawn_in_the_mono_font_and_a_word_is_not(binary, tmp_path):
    """.ctx b.mono: a name or a MAC is a fixed-pitch run, so ten of the thinnest digit and ten of the widest capital take the same room;
    in the sans font they do not."""
    ones, wides = _drawn_width(binary, tmp_path, "1" * 10), _drawn_width(binary, tmp_path, "W" * 10)
    assert abs(ones - wides) <= 3, (ones, wides)
    low = _drawn_width(binary, tmp_path, "i" * 10), _drawn_width(binary, tmp_path, "w" * 10)
    assert low[1] - low[0] > 30, f"lowercase is not a name: it is drawn in the proportional font ({low})"
    mac, zeros = _drawn_width(binary, tmp_path, "3C:52:82:A1:00:1F"), _drawn_width(binary, tmp_path, "00:00:00:00:00:00")
    assert abs(mac - zeros) <= 3 and mac > 100, (mac, zeros)


# --- the room the second card takes (pixels) ---------------------------------------------------------------------

PAGE = (238, 241, 245)


def _shape(binary, tmp_path, buttons: tuple[str, ...] = (), steps: int = 0, texts: list[str] | None = None) -> dict[str, int]:
    """Where the "מה אפשר לעשות" card (the left one) ends, where its first button ends, and how far right its first
    button and its heading reach, from the picture at 1920x1080 (the column x=500 lies inside the card)."""
    block = "fail=bad|0|כותרת|s|cloner\n" + "".join(f"fail_btn=b{i}|{label}\n" for i, label in enumerate(buttons)) + "".join(f"fail_step={t}\n" for t in (texts or ["שלב"] * steps))
    render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n" + block, "1920x1080")
    w, _h, ch, px = _png_rgb(tmp_path / "p-failure-light.png")

    def at(x, y):
        return tuple(px[(y * w + x) * ch:(y * w + x) * ch + 3])
    whites = [y for y in range(150, 1030) if at(500, y) == (255, 255, 255)]
    top, bottom = whites[0], whites[-1]
    action = _token("--clr-action")
    blue = [(x, y) for y in range(top, bottom) for x in range(380, 930) if all(abs(a - b) <= 2 for a, b in zip(at(x, y), action, strict=True))]
    heading = [x for y in range(top + 10, top + 45) for x in range(380, 915) if at(x, y) != (255, 255, 255)]
    return {"top": top, "bottom": bottom, "btn_bottom": max((y for _x, y in blue), default=0), "btn_right": max((x for x, _y in blue), default=0),
            "head_right": max(heading, default=0), "below": sum(1 for y in range(bottom + 4, bottom + 60) for x in range(380, 915) if at(x, y) != PAGE)}


def _step_bands(binary, tmp_path, texts: list[str]) -> list[int]:
    """The first row of every line of ink in the "מה אפשר לעשות" card above its first button: the heading, then the steps' lines."""
    tmp_path.mkdir()
    render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\nfail=bad|0|כותרת|s|cloner\nfail_btn=b0|שלום\n"
           + "".join(f"fail_step={t}\n" for t in texts), "1920x1080")
    w, _h, ch, px = _png_rgb(tmp_path / "p-failure-light.png")

    def at(x, y):
        return tuple(px[(y * w + x) * ch:(y * w + x) * ch + 3])
    whites = [y for y in range(150, 1030) if at(500, y) == (255, 255, 255)]
    action = _token("--clr-action")
    btn_top = min(y for y in range(whites[0], whites[-1]) for x in range(380, 930) if all(abs(a - b) <= 2 for a, b in zip(at(x, y), action, strict=True)))
    ink = [y for y in range(whites[0] + 2, btn_top - 2) if any(at(x, y) != (255, 255, 255) for x in range(512, 900))]
    return [y for i, y in enumerate(ink) if i == 0 or y != ink[i - 1] + 1]


@GUI_BUILD
def test_the_buttons_take_a_row_each_time_they_do_not_fit_and_never_leave_the_card(binary, tmp_path):
    short, long3, mid3 = ("שלום", "עולם"), ("כפתור ארוך אחד", "כפתור ארוך שתיים", "כפתור ארוך שלוש"), ("כפתור אחד", "כפתור שניים", "כפתור שלוש")
    none, one = _shape(binary, tmp_path, (), 2), _shape(binary, tmp_path, short[:1], 2)
    row = one["bottom"] - none["bottom"]
    assert row > 30, "a row of buttons: its height and the gap below it"
    assert _shape(binary, tmp_path, short, 2)["bottom"] == one["bottom"], "two short buttons share the row"
    fits = _shape(binary, tmp_path, mid3, 2)
    assert fits["bottom"] == one["bottom"] and fits["below"] == 0, "three that fit take one row and stay in the card"
    wrapped = _shape(binary, tmp_path, long3, 2)
    assert abs(wrapped["bottom"] - one["bottom"] - row) <= 1 and wrapped["below"] == 0, "three that do not fit take a second row, and the card grows by it"


@GUI_BUILD
def test_the_first_button_is_flush_with_the_heading_and_the_gap_after_the_steps_is_the_same_for_one_step_and_two(binary, tmp_path):
    one, two = _shape(binary, tmp_path, ("שלום",), 1), _shape(binary, tmp_path, ("שלום",), 2)
    assert abs(one["btn_right"] - one["head_right"]) <= 3, f"the first button starts at the card's right padding like the heading: {one}"
    assert one["bottom"] - one["btn_bottom"] == two["bottom"] - two["btn_bottom"], \
        f"what the card reserves below the last step is what the buttons are drawn at: {one} {two}"
    zero = _shape(binary, tmp_path, ("שלום",), 0)
    first, second = one["bottom"] - zero["bottom"] - 14, two["bottom"] - one["bottom"] - 10   # a step's height, the first one and the next
    assert first + 4 > second, f"the first step is 14.5 pt on a 1.3 line, the others 13 pt on a single line: {first} against {second}"


@GUI_BUILD
def test_the_safe_line_has_its_green_shield_and_a_screen_without_one_has_none(binary, tmp_path):
    ok = _token("--clr-success")
    shields = []
    for safe in ("fail_safe=המידע במקור לא נפגע\n", ""):
        render(binary, tmp_path, "machine_name=C\nmessage=x|y\nhello_age=4\nhello_rc=200\n" + BAD + safe, "1920x1080")
        shields.append(count(_png_rgb(tmp_path / "p-failure-light.png"), (0, 150, 1920, 1000), ok, tol=3))
    assert shields[0] > 30 and shields[1] == 0, f"green pixels with the safe line and without it: {shields}"


@GUI_BUILD
def test_only_the_first_step_has_the_loose_line_spacing_of_a_text_that_wraps(binary, tmp_path):
    """.fx-box: the first step is 14.5 pt on a 1.3 line, the rest are 13 pt on a single line; a line spacing only shows when a step
    wraps. It is read from the picture: the distance between the first two lines of a wrapped step, not the height the card
    reserves. That is what the first version of this test measured, and it saw nothing: while it was written, screen_failure set
    the spacing after the step was measured, so the card did not grow by it (#5522; fixed by #5526). The lines' own distance
    is the oracle that holds before and after that fix.
    Measured 12/12 (WSL Debian, Pango, 1920x1080, before #5526): 39 px between the lines of the first step, 23 px for the second (1.70). With the
    spacing removed the two are 24 and 23 px; with it on every step, 39 and 35 px. 16 words wrap both (at 14 words the 13 pt
    step still fits on one line and nothing is measured)."""
    long_step = " ".join(["מילה"] * 16)
    one = _step_bands(binary, tmp_path / "one", [long_step])        # heading, then the two lines of the first step
    two = _step_bands(binary, tmp_path / "two", ["שלב", long_step])  # heading, "שלב", then the two lines of the second step
    assert len(one) == 3 and len(two) == 4, f"both long steps wrap to two lines: {one} {two}"
    pitch_first, pitch_second = one[2] - one[1], two[3] - two[2]
    assert pitch_second > 15 and pitch_first > 1.4 * pitch_second, \
        f"the lines of a wrapped first step are {pitch_first} px apart, those of a wrapped second step {pitch_second}"
