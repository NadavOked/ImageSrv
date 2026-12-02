"""#4454 (נדב 01/12, כלל 3): כפתור שפותח אישור הרסני הוא טקסט אדום עם מסגרת (גואי: `BTN_GHOST_DANGER`),
ורק כפתור האישור בתוך החלון הוא אדום מלא (`BTN_DANGER`). נועל את שלושת הכפתורים הפותחים בגואי
שהיו ניטרליים או אדומים מלאים: עצור שיכפול מקומי, מחק ושחזר, בטל שחזור."""
from __future__ import annotations

import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "native-gui" / "src"


def _src(name: str) -> str:
    return (SRC / name).read_text(encoding="utf-8")


def test_restore_start_opens_a_confirm_so_it_is_ghost_red_not_filled():
    src = _src("screens_restore.c")
    assert re.search(r"&start, BTN_GHOST_DANGER, HIT_RESTORE_START", src)
    assert not re.search(r"&start, BTN_DANGER, HIT_RESTORE_START", src)


def test_local_clone_stop_opens_a_confirm_so_it_is_ghost_red_with_dots():
    src = _src("screens_lcrun.c")
    assert '"עצור…", "Esc", live ? BTN_GHOST_DANGER : BTN_OFF, HIT_LC_STOP' in src
    assert '"עצור", "Esc", live ? BTN_PLAIN' not in src


def test_cancel_restore_is_ghost_red_and_says_a_verb():
    src = _src("screens_capture.c")
    assert 'btn_label(cr, "בטל שחזור…")' in src and "&cb, BTN_GHOST_DANGER, HIT_RESTORE_CANCEL" in src
    assert 'btn_label(cr, "ביטול השחזור")' not in src


def test_the_local_clone_button_draws_the_ghost_style_instead_of_falling_back_to_plain():
    """`lc_btn` knew only primary/danger/off; a ghost kind silently drew a neutral button."""
    assert "kind == BTN_GHOST_DANGER" in _src("screens_local.c")
