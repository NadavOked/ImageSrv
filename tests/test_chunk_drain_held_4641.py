"""#4641 (F4): מקלט שאמר `draining` ולא כתב `pass` אחרי תקרת הדיסק אינו מחכה ל-`kill -9` של 1000 השניות.

חלון `ended` בשרת הוא 330 שניות. `_chunk_run` ממתין לשקט `STREAM_START_CEILING + WAIT_STREAM_STALL_S + WAIT_DRAWER_S`
(1020/1320 ש') לפני שהוא הורג מקלט שלא הסתיים, ויוצא ככשל 99 ("פג הזמן") במקום להגיע ל-`ended` עם מה שעמיד.
עכשיו `chunkcast` אומר `draining` כשהוא עובר מהזרם לדיסקים, והמעטפת, שרואה אותו ואת התקרה (`CHUNK_DRAIN_CEIL_S`,
ברירת מחדל `CHUNKCAST_WRITE_STALL_MS` + 90 ש') עברה בלי `pass`, ממשיכה בלעדיו עם קוד 4 ("stalled": המצב כתוב והלדג'ר
אומר מה שם). מקלט שסיים בזמן, או שכתב `pass`, מטופל בדיוק כמו קודם.

הצד של ה-C: `draining` נאמר לפני `pass`, במעבר אמיתי.
"""

from __future__ import annotations

import subprocess

import pytest

import chunkcast_rig as C
from native import requires_native
from test_agent import AGENT, BASH, posix

REPO = AGENT.parent
pytestmark = requires_native(("bash", BASH), why="the agent's shell, and a real sleep")

SCRIPT = r'''
export RUN_DIR="$1" LOG_FILE="$1/agent.log"; mkdir -p "$RUN_DIR/chunk"
. agent/lib/core/common.sh; . agent/lib/core/jsonq.sh; . agent/lib/core/waits.sh
. agent/lib/restore/chunkledger.sh; . agent/lib/restore/chunkrc.sh; . agent/lib/restore/chunkrecv.sh; . agent/lib/restore/chunkwatch.sh
CHUNK_STATE="$RUN_DIR/chunk/p3.state"; CHUNK_OUT="$RUN_DIR/chunk/recv.out"; : > "$CHUNK_OUT"; CHUNK_DIR="$RUN_DIR/chunk"
STREAM_START_CEILING=100; WAIT_STREAM_STALL_S=100; WAIT_DRAWER_S=100   # the silence ceiling: 300 s, far past the test
chunk_watch_start() { _dh_at=""; }; chunk_watch_end() { :; }; chunk_loss_tell() { :; }; _chunk_counters() { :; }   # the watch and the ledger are not what is measured
round_closed() { return 1; }
chunk_watch_start
( echo draining >> "$CHUNK_OUT"; [ -z "$EARLY" ] || echo "pass $EARLY" >> "$CHUNK_OUT"; command sleep "$LIFE"; [ -z "$VERDICT" ] || echo "pass $VERDICT" >> "$CHUNK_OUT" ) &
t0=$(date +%s)
_chunk_run "the receiver" "$!" 3 sda; echo "RC=$?"
echo "TOOK_S=$(( $(date +%s) - t0 ))"
'''


def _run(tmp_path, life: str, verdict: str = "", ceil: str = "2", early: str = "") -> dict:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "run.sh").write_text(SCRIPT, encoding="utf-8", newline="\n")
    proc = subprocess.run([BASH, "-c", f"LIFE={life} VERDICT={verdict} EARLY={early} CHUNK_DRAIN_CEIL_S={ceil} "
                                       f". {posix(tmp_path / 'run.sh')!r} {posix(tmp_path)!r}"],
                          capture_output=True, text=True, encoding="utf-8", cwd=str(REPO), stdin=subprocess.DEVNULL, timeout=120)
    out = proc.stdout
    assert "RC=" in out and "TOOK_S=" in out, proc.stdout + proc.stderr
    log = (tmp_path / "agent.log").read_text(encoding="utf-8") if (tmp_path / "agent.log").exists() else ""
    return {"rc": int(out.split("RC=")[1].split()[0]), "took": int(out.split("TOOK_S=")[1].split()[0]), "log": log, "out": out}


def test_a_receiver_that_drains_past_the_disk_ceiling_without_a_verdict_is_gone_on_without(tmp_path):
    """תקרה 2 ש', המקלט ישן 40 בלי `pass`. `_chunk_run` חוזר תוך שניות עם 4 ("stalled": המצב כתוב) ושורת יומן שאומרת
    למה. לפני התיקון הוא היה ממתין 300 שניות (כאן; 1020/1320 בייצור) ויוצא 99."""
    got = _run(tmp_path, "40")
    assert got["rc"] == 4 and got["took"] < 15, got
    assert "draining past the disk ceiling with no verdict" in got["log"], got["log"]


def test_a_receiver_that_ends_within_the_ceiling_is_not_touched(tmp_path):
    got = _run(tmp_path, "1", verdict="complete", ceil="30")
    assert got["rc"] == 0 and "draining past" not in got["log"], got


def test_a_verdict_that_was_written_is_the_one_returned_even_while_the_process_is_held(tmp_path):
    """הדרך הקיימת (`pass` נכתב והתהליך נתפס ב-D): 15 טיקים ואז הפסק שנכתב, לא 4 של הדרך החדשה."""
    got = _run(tmp_path, "40", early="no-target", ceil="60")
    assert got["rc"] == 5 and "verdict written" in got["log"], got


def test_the_receiver_says_draining_before_its_verdict(tmp_path_factory):
    """צד ה-C: `draining` יוצא פעם אחת, אחרי הזרם ולפני `pass`."""
    pytest.importorskip("pytest")
    cc = C.build_binaries(tmp_path_factory.mktemp("drain4641-bin"))
    tmp = tmp_path_factory.mktemp("drain4641")
    img = C.build(tmp / "img", cc / "fanout", noisy=(0,))
    disk = img.blank(tmp / "a.disk")
    port, state, session = C.free_port(), tmp / "state", C.new_session()
    r = C.recv(cc, img, [disk], f"127.0.0.1:{port}", session, state, tag=tmp / "recv")
    s = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp / "send")
    assert s.wait() == 0, s.log()
    assert r.wait() == 0, r.log()
    lines = r.out.read_text().splitlines()
    assert lines.count("draining") == 1 and lines.index("draining") < lines.index("pass complete"), lines
