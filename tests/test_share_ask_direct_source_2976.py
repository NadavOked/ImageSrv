"""#2976 -- מחשב הבנייה שהוא מקור הגל שומר את `asks` מכל hello שלו, גם בזמן שהוא ממתין ובזמן הגל.

עד #3173 ההמתנה לשאלה הזאת רצה בתהליך צד (`direct_ask_watch`, `directrecv.sh`) שעשה hello משלו. היום המקור הוא
חתיכות בלבד: ה-hello היחיד של מחשב הבנייה באמצע הפצה ישירה הוא של `direct_wait_running` (לפני הגל) ושל
`_direct_chunk_loop` (בזמנו). שתי הלולאות קראו ל-`send_hello` בלי `ask_keep`, ולכן שאלת חלוקת המקום של משכפל
(`about_other`) הגיעה אל מחשב הבנייה ולא נשמרה: הגואי שלו לא ראה אותה, והגל נראה תקוע.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from native import requires_native
from test_agent import BASH, posix, sh

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
JQ = shutil.which("jq")

pytestmark = requires_native(("bash", BASH), ("jq", JQ))

ASKS = [{"id": 8, "state": "open", "point": "SHARE", "about_other": True,
         "options": [{"id": "split"}, {"id": "skip"}], "title_he": "other"}]


def _answer(session_state: str, task: str = "tsk_1") -> dict:
    return {"schema": 1, "known": True, "role": "build", "asks": ASKS,
            "task": {"id": task, "type": "direct_send", "direct": {"session_state": session_state, "operator_wait": 0}}}


def run(tmp_path: Path, answer: dict, call: str) -> tuple[str, Path]:
    box = tmp_path / "box"
    run_dir = box / "run"
    run_dir.mkdir(parents=True)
    (box / "hello.json").write_text(json.dumps(answer), encoding="utf-8", newline="\n")
    pre = (f"export LC_ALL=C RUN_DIR={posix(run_dir)!r} RESP={posix(run_dir)!r}/resp.json DIRECT_POLL_S=0 "
           f"MAC=aa:bb:cc:00:00:01 SERVER=http://srv; "
           'log() { echo "$*" >&2; }; ui_clear() { :; }; ui_header() { :; }; _direct_failed() { echo "failed: $2" >&2; }; '
           + "".join(f". {posix(AGENT)}/lib/{n}.sh; " for n in ("core/jsonq", "core/ask", "capture/directsend", "capture/directchunk"))
           + f'send_hello() {{ cp {posix(box / "hello.json")!r} "$RESP"; }}; ')
    return sh(pre + f"{call}; echo rc=$?").strip().splitlines()[-1], run_dir


def kept(run_dir: Path) -> list:
    path = run_dir / "asks.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def test_the_source_keeps_the_asks_while_it_waits_for_the_wave(tmp_path):
    out, run_dir = run(tmp_path, _answer("running"), "direct_wait_running tsk_1")
    assert out == "rc=0"
    assert [a["id"] for a in kept(run_dir)] == [8], "the hello's asks were not kept: the build machine's screen cannot show the question"
    assert (run_dir / "asks.at").exists()


def test_the_source_keeps_the_asks_during_the_wave(tmp_path):
    out, run_dir = run(tmp_path, _answer("failed"), "_direct_chunk_loop tsk_1 sda")
    assert out == "rc=1"
    assert [a["id"] for a in kept(run_dir)] == [8]
