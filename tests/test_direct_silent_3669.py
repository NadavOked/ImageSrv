"""#3669 (B8, אפיק #3653) -- כמה זמן מקור הפצה ישירה ממתין לשרת שלא עונה הוא פסק של המוח (`wait_ceilings.direct_silent_s`), לא "30" בשתי לולאות.

ההתנהגות: שתי הלולאות (`direct_wait_running` לפני הגל, `_direct_chunk_loop` בזמנו) נכשלות אחרי `DIRECT_SILENT_S` שניות של hello שלא נענה, בדגימות של
`DIRECT_POLL_S`. בלי החלטה: 60 ש' = 30 דגימות, כמו הקבוע שהיה. **בקרה שלילית:** בבסיס שתי הלולאות סופרות 30 תמיד, והמוח שאמר 10 ש' לא משנה דבר.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from native import requires_native
from test_agent import BASH, posix, sh

AGENT = Path(__file__).resolve().parent.parent / "agent"
pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")))


def polls(tmp_path: Path, call: str, silent: str = "") -> tuple[int, int]:
    """(כמה hello נשלחו עד שהלולאה ויתרה, קוד היציאה). השרת אינו עונה אף פעם; ה-sleep ריק."""
    run_dir = tmp_path / "run"
    run_dir.mkdir(exist_ok=True)
    pre = (f"export LC_ALL=C RUN_DIR={posix(run_dir)!r} RESP={posix(run_dir)!r}/resp.json MAC=aa:bb:cc:00:00:01 SERVER=http://srv; {silent}"
           'log() { echo "$*" >&2; }; ui_clear() { :; }; ui_header() { :; }; _direct_failed() { :; }; sleep() { :; }; '
           + "".join(f". {posix(AGENT)}/lib/{n}.sh; " for n in ("core/jsonq", "capture/directsend", "capture/directchunk"))
           + f'n=0; send_hello() {{ n=$((n + 1)); return 1; }}; ')
    out = sh(pre + f"{call}; echo rc=$? n=$n").strip().splitlines()[-1]
    rc, n = out.split()
    return int(n[2:]), int(rc[3:])


LOOPS = ["direct_wait_running tsk_1", "_direct_chunk_loop tsk_1 sda"]


@pytest.mark.parametrize("call", LOOPS)
def test_without_a_decision_a_silent_server_is_waited_for_thirty_polls(tmp_path, call):
    assert polls(tmp_path, call) == (30, 1)


@pytest.mark.parametrize("call", LOOPS)
def test_the_brains_ceiling_sets_the_number_of_polls(tmp_path, call):
    assert polls(tmp_path, call, "DIRECT_SILENT_S=10 DIRECT_POLL_S=2; ") == (5, 1)


@pytest.mark.parametrize("call", LOOPS)
def test_the_ceiling_is_over_the_poll_rounded_up_and_never_below_one(tmp_path, call):
    assert polls(tmp_path, call, "DIRECT_SILENT_S=11 DIRECT_POLL_S=4; ") == (3, 1)
    assert polls(tmp_path, call, "DIRECT_SILENT_S=0 DIRECT_POLL_S=2; ") == (1, 1)
