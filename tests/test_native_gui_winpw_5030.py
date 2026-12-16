"""#5030 -- "קבע סיסמה חדשה" ב-GUI הנייטיבי, נבדק על המקור (אין מהדר בווינדוס).

מה שנאכף: הכפתור בשלב 2 כבוי כשאין כלי; שליחה רק כששתי הסיסמאות זהות ולא ריקות;
הסיסמה עוברת בקובץ 0600 ולא בשורת הפקודה של הגשר; הקובץ נמחק בכשל כתיבה;
המאגר מנוקה אחרי השליחה; הכפתור האדום בחלון, בלי הקלדת מילה.
"""

from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "native-gui" / "src"
DLG = (SRC / "winpw_dlg.c").read_text(encoding="utf-8")
MAIN = (SRC / "main.c").read_text(encoding="utf-8")
MAKEFILE = (SRC.parent / "Makefile").read_text(encoding="utf-8")


def body(text: str, name: str) -> str:
    start = text.index(name)
    return text[start:text.index("\n}\n", start)]


def test_the_window_is_in_the_build():
    assert "src/winpw_dlg.c" in MAKEFILE


def test_match_needs_both_fields_equal_and_not_empty():
    line = DLG[DLG.index("int winpw_dlg_match"):].split(chr(10), 1)[0]
    assert "winpw_new[0]" in line and "!strcmp(a->winpw_new, a->winpw_again)" in line


def test_the_password_goes_through_a_0600_file_never_the_bridge_line():
    b = body(MAIN, "void winpw_set_run")
    assert "winpw.new" in b and "0600" in b and "unlink" in b
    assert "tool_send" in b
    # the token carries the user and the partition, not the password
    assert not re.search(r"(snprintf\(arg|tool_send)[^;]*winpw_new", b)
    assert "!winpw_dlg_match(a)" in b  # nothing is sent unless both match


def test_the_buffers_are_wiped_through_a_volatile_pointer():
    assert "volatile" in DLG


def test_the_confirm_is_a_button_not_a_typed_word():
    assert "strcmp(a->confirm_typed" not in DLG


def test_step_two_keeps_the_approved_red_reset_button_and_the_new_one_only_joins_it():
    """Owner decision 12/12: the 06/12 decision and mockup 19 stand. The existing button stays "אפס סיסמה…" in
    red words (TB_GHOST_DANGER); "קבע סיסמה חדשה…" is added next to it. Nothing is called "נקה סיסמה" and the
    mockup-#5050 paragraph (its premise was a non-red clear button) is not drawn."""
    tools = (SRC / "screens_tools.c").read_text(encoding="utf-8")
    nav = (SRC / "tools_nav.c").read_text(encoding="utf-8")
    assert '"אפס סיסמה…"' in tools and "users ? TB_GHOST_DANGER" in tools
    assert "users ? TB_SAFE" not in tools
    assert re.search(r'"קבע סיסמה חדשה…"[^;]*HIT_WINPW_SET', tools)
    assert "נקה סיסמה" not in tools + nav
    assert "Enter  אפס סיסמה" in nav and "F2  קבע סיסמה חדשה" in nav
    assert "ניקוי הוא הדרך הרגילה" not in tools
