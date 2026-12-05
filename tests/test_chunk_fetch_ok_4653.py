"""#4653 (חצי הסוכן): ``fetch_ok`` ב-`ended` של הסוכן.

ברזל 02/12: הורדה שנקטעה (curl rc=23, apply rc=5) נרשמה בשרת כקצב 8.4MB/s. הסוכן הוא היחיד שיודע אם ההורדה
הסתיימה: `_chunk_fetch` כותב את `fetch.ok` (`<מעבר>:1` רק כש-curl **וגם** apply יצאו 0), ו-`chunk_fetch_json` מוסיף
`,"fetch_ok":true|false` ל-`ended` של אותו מעבר בלבד. אין קובץ, מעבר אחר, או הודעה שאינה `ended` = השדה לא נאמר.

מריצים את `_chunk_fetch` האמיתי של הסוכן ב-bash, עם curl ו-chunkcast מדומים שיוצאים בקודים שהטסט קובע.

**בקרה שלילית:** `chunkfetch.sh` ו-`chunkrecv.sh` חוזרים לבסיס: `chunk_fetch_json` אינו קיים, ו-`_chunk_body` אינו נושא
`fetch_ok` -- הטסטים נופלים על הערך (`''` במקום `,"fetch_ok":false`).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from native import requires_native
from test_agent import BASH, posix

REPO = Path(__file__).resolve().parent.parent
pytestmark = [requires_native(("bash", BASH)), pytest.mark.filterwarnings("ignore")]

#: curl ו-chunkcast מדומים; `_chunk_run` ממתין לצינור (הקוד שלו עצמו נבדק במקום אחר). הקודים: CURL_RC, APPLY_RC
HARNESS = r"""
export RUN_DIR="$1" LOG_FILE="$1/agent.log"; MAC=aa:bb:cc:00:46:53; CHUNK_SESSION=none
. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh
. agent/lib/restore/chunkrecv.sh; . agent/lib/restore/chunkfetch.sh
CHUNK_DIR="$RUN_DIR/chunk"; CHUNK_STATE="$CHUNK_DIR/p3.state"; CHUNK_IDX="$CHUNK_DIR/p3.idx"; CHUNK_IMAGE_ARGS=""
WAIT_STREAM_STALL_S=60; HTTP_TIMEOUT=10
curl() { return "$CURL_RC"; }
chunkcast() { cat > /dev/null; return "$APPLY_RC"; }
_chunk_run() { wait "$2"; }
"""


def run(tmp_path, script: str, *, curl_rc: int = 0, apply_rc: int = 0, ranges=((1, 1),)) -> str:
    chunk = tmp_path / "chunk"
    chunk.mkdir(exist_ok=True)
    (chunk / "p3.idx").write_text("IMAGESRV-IDX 2 raw 4194304 0 0 - 12582912 3 150\n"
                                  + "".join(f"{k * 50} 50 {k:016x}\n" for k in range(3)), encoding="ascii", newline="\n")
    (chunk / "answer.json").write_text(json.dumps({"ranges": [list(r) for r in ranges]}))
    (tmp_path / "t.sh").write_text(HARNESS + script, encoding="utf-8", newline="\n")
    done = subprocess.run([BASH, posix(tmp_path / "t.sh"), posix(tmp_path)], cwd=str(REPO), capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=120,
                          env={"PATH": __import__("os").environ["PATH"], "CURL_RC": str(curl_rc), "APPLY_RC": str(apply_rc)})
    assert done.returncode == 0, done.stdout + done.stderr
    return done.stdout


FETCH_THEN_SAY = r"""
_chunk_fetch http://srv img file 3 2 sda /dev/null
echo "ended2=[$(chunk_fetch_json ended 2)]"
"""


def test_a_download_whose_curl_and_apply_both_exited_zero_says_fetch_ok_true(tmp_path):
    assert 'ended2=[,"fetch_ok":true]' in run(tmp_path, FETCH_THEN_SAY)


@pytest.mark.parametrize("curl_rc,apply_rc", [(23, 5), (23, 0), (0, 5), (28, 0)])
def test_a_download_that_was_cut_says_fetch_ok_false(tmp_path, curl_rc, apply_rc):
    """r2528: curl rc=23 and apply rc=5 -- and either one alone is not a clean download."""
    assert 'ended2=[,"fetch_ok":false]' in run(tmp_path, FETCH_THEN_SAY, curl_rc=curl_rc, apply_rc=apply_rc)


def test_only_the_ended_of_the_same_pass_carries_it(tmp_path):
    out = run(tmp_path, r"""
_chunk_fetch http://srv img file 3 2 sda /dev/null
echo "other_pass=[$(chunk_fetch_json ended 3)] listening=[$(chunk_fetch_json listening 2)] fetching=[$(chunk_fetch_json fetching 2)]"
""")
    assert "other_pass=[] listening=[] fetching=[]" in out


def test_a_fetch_that_did_not_reach_its_end_does_not_leave_the_last_ones_word(tmp_path):
    out = run(tmp_path, r"""
_chunk_fetch http://srv img file 3 2 sda /dev/null
echo "first=[$(chunk_fetch_json ended 2)]"
echo '{"ranges": []}' > "$CHUNK_DIR/answer.json"
_chunk_fetch http://srv img file 3 2 sda /dev/null; echo "rc=$?"
echo "second=[$(chunk_fetch_json ended 2)]"
""")
    assert 'first=[,"fetch_ok":true]' in out and "second=[]" in out and "rc=1" in out, out


def test_the_ended_body_of_the_control_message_carries_it(tmp_path):
    """`_chunk_body` (what `_chunk_tell` posts): `fetch_ok` sits in the JSON and the JSON stays valid."""
    out = run(tmp_path, r"""
ledger_seq() { echo 1; }; chunk_stray_json() { :; }
_chunk_fetch http://srv img file 3 2 sda /dev/null
_chunk_body ended 2 3 > "$RUN_DIR/body.json"; _chunk_body listening 2 3 > "$RUN_DIR/body-l.json"
jq -c '{state, fetch_ok}' "$RUN_DIR/body.json" "$RUN_DIR/body-l.json"
""", curl_rc=23, apply_rc=5)
    assert '{"state":"ended","fetch_ok":false}' in out and '{"state":"listening","fetch_ok":null}' in out, out
