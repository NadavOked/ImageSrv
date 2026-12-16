"""#3871: שרת משנה ששודך לפני פורטי 77xx נשאר עם כתובת שמורה על הפורט הבין-שרתי של אז.

ההכרעה (16/11, "אין שרת מותקן מחוץ למעבדה, אין צורך בתאימות לאחור", ו-16/12): הכתובת אינה מומרת, כך שהפנייה אליה
נכשלת. הכישלון חייב להיות גלוי **ולהסביר את עצמו** (עיקרון 5): "לא עונה" בלי סיבה השאיר מפעיל לנחש, והפורט הישן נראה
כמו כל פורט. הפורט הישן אינו נכתב כאן כמספר: אין מספר ישן בריפו (`tests/test_ports_3871.py`).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.console import storage
from server.core import ports

RETIRED = 8000 + 443   # נבנה בחשבון, כמו ב-ports.py


def test_a_secondary_paired_on_the_retired_port_is_told_to_pair_again() -> None:
    text = storage.contact_failure(ConnectionRefusedError("refused"), RETIRED)
    assert f"פורט {RETIRED}" in text, text           # הכתובת שנשמרה מופיעה כמו שהיא
    assert f"{ports.INTERSERVER}" in text, text      # והפורט שהשרת עונה בו היום
    assert "שדכו אותו מחדש" in text, text


def test_a_secondary_on_the_current_port_gets_the_plain_message() -> None:
    text = storage.contact_failure(ConnectionRefusedError("refused"), ports.INTERSERVER)
    assert text == f"שרת המשנה לא עונה בכתובת הזו — בדקו כתובת, פורט {ports.INTERSERVER} וחומת אש"


def test_an_address_with_no_readable_port_gets_the_plain_message() -> None:
    text = storage.contact_failure(ConnectionRefusedError("refused"), None)
    assert "שדכו" not in text, text
    assert f"פורט {ports.INTERSERVER}" in text, text


def test_the_retired_port_is_not_the_current_one() -> None:
    assert ports.RETIRED_INTERSERVER == RETIRED
    assert ports.RETIRED_INTERSERVER != ports.INTERSERVER
