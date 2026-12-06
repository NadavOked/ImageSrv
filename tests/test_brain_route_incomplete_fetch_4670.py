"""#4670 (פריט 3, צד המוח): K5 לא רושם הצלחה להורדה שנגמרה בלי להשלים.

ברזל 02/12: השלמה עם curl rc=23 / apply rc=5 (430 מ-7621 חתיכות) נרשמה "ההורדה הסתיימה אחרי 36s, בתוך החוזה". "בתוך החוזה" הוא ענין
של השעון בלבד; הורדה שחסרות בה חתיכות (לפי הדיווח העמיד של אותו `ended`) לא עשתה את מה שהחוזה נועד לו.

כאן אותה רתמה של `test_brain_route_server_3064.py` (שרת אמיתי, `chunk-pass` אמיתי): `ended` אחרון שהדיסק של המשכפל עדיין חסר בו.
- הורדה שהושלמה: מה שהיה (הטסט הקיים נשאר) -- השמירה הזו עוברת בשני המצבים.
- הורדה שלא הושלמה: ה-outcome של `FETCH_LEASE` ושורת `HTTP_FETCH` אומרים "לא הושלמה" וכמה חסר, והראיה נושאת `left_chunks`.

**בקרה שלילית:** החזרת `server/brain/route.py` לבסיס (קובץ הייצור היחיד שנגעתי בו): ה-outcome אינו אומר "לא הושלמה", והטסט נכשל על הערך.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from test_brain_route_server_3064 import _evidence, _open_wave, _rows
from test_chunksend_2533 import wait_for
from test_server_room import room_server  # noqa: F401 -- shared fixture


def _fetch_round(room_server, final_s2):
    ctx, wave, part, tell = _open_wave(room_server)
    assert tell(1, "listening", [], [])["action"] == "receive"
    assert room_server["recorder"].spawned.wait(timeout=5)
    assert wait_for(lambda: tell(1, "ended", [[0, 9]], [[0, 4]]).get("action") == "fetch", 10)
    assert wait_for(lambda: _rows(ctx, "FETCH_LEASE"))
    assert tell(2, "ended", [[0, 9]], final_s2)["ok"] is True
    assert wait_for(lambda: _rows(ctx, "HTTP_FETCH") and (_rows(ctx, "FETCH_LEASE")[0]["outcome"] or ""))
    return ctx


def test_a_download_that_ended_with_chunks_missing_is_not_recorded_as_done_within_the_contract(room_server):
    """(neg) the cloner lacked 5-9; its last `ended` says it holds 0-6: two chunks came, three did not."""
    ctx = _fetch_round(room_server, [[0, 6]])
    outcome = _rows(ctx, "FETCH_LEASE")[0]["outcome"]
    assert "לא הושלמה" in outcome and "חסרות 3 מתוך 5" in outcome, outcome
    fetched = _rows(ctx, "HTTP_FETCH")[0]
    assert _evidence(fetched, "left_chunks") == "3" and _evidence(fetched, "chunks") == "2", fetched
    assert "לא הושלמה" in fetched["reason"], fetched["reason"]


def test_a_download_that_completed_is_what_it_was(room_server):
    """Guard, both states: nothing is missing -> no "not completed" and the evidence says 0 is left."""
    ctx = _fetch_round(room_server, [[0, 9]])
    outcome = _rows(ctx, "FETCH_LEASE")[0]["outcome"]
    assert "בתוך" in outcome and "לא הושלמה" not in outcome, outcome
    fetched = _rows(ctx, "HTTP_FETCH")[0]
    assert _evidence(fetched, "chunks") == "5" and "לא הושלמה" not in fetched["reason"]
