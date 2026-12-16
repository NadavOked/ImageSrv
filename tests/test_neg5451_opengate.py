"""#5451 (child of #5173) -- opengate.sh: `session_open_gate`, positive evidence that a round is open for THIS machine before the first write to a disk (#2657).

Run for real in bash with the real `json_get` (jq) over a `progress.reply` file; `progress_send` and `progress_refused_for_good` (progress.sh) are stubs that record how they were
called and answer from files; `log` records. The gate is 0 only on `ok:true` AND the same session id back; every other thing is 1 with OPEN_GATE_WHY saying which, and the
reply of an earlier round is removed before the question is asked.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"

STUBS = r'''
log() { printf '%s\n' "$*" >> "$RUN_DIR/log"; }
progress_send() {
    printf '%s|%s|%s\n' "$1" "$2" "$3" >> "$RUN_DIR/send"
    if [ -f "$RUN_DIR/progress.reply" ]; then echo present >> "$RUN_DIR/send.saw"; fi
    [ ! -f "$RUN_DIR/send.fail" ] || return 1
    [ ! -f "$RUN_DIR/reply.body" ] || cp "$RUN_DIR/reply.body" "$RUN_DIR/progress.reply"
    return 0
}
progress_refused_for_good() { [ -f "$RUN_DIR/refused" ]; }
'''


class Gate:
    def __init__(self, tmp_path: Path):
        self.run = tmp_path / "run"
        self.run.mkdir(parents=True)

    def put(self, name: str, text: str = "") -> None:
        (self.run / name).write_text(text, encoding="utf-8", newline="\n")

    def get(self, name: str) -> str | None:
        f = self.run / name
        return f.read_text(encoding="utf-8") if f.exists() else None

    def ask(self, sid: str = "room_ab12", mac: str = "aa:bb:cc:dd:ee:01", url: str = "http://srv:7712") -> tuple[int, str]:
        script = (f"RUN_DIR={posix(self.run)!r}; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/opengate.sh; {STUBS} "
                  f"session_open_gate {sid!r} {mac!r} {url!r}; echo \"rc=$?\"; printf '%s' \"$OPEN_GATE_WHY\"")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        head, _, why = proc.stdout.partition("\n")
        return int(head.removeprefix("rc=")), why

    def log(self) -> list[str]:
        return (self.get("log") or "").splitlines()


def _gate(tmp_path: Path, reply: str | None = '{"ok":true,"session_id":"room_ab12"}', **kw) -> tuple[Gate, int, str]:
    g = Gate(tmp_path)
    if reply is not None:
        g.put("reply.body", reply)
    rc, why = g.ask(**kw)
    return g, rc, why


def test_ok_true_with_the_same_session_id_opens_the_gate_and_says_so(tmp_path):
    g, rc, _ = _gate(tmp_path)
    assert rc == 0
    assert g.log() == ["round room_ab12: the server confirmed it is open for this machine"]
    assert g.get("send") == "room_ab12|aa:bb:cc:dd:ee:01|http://srv:7712\n", "the question carries the session, the mac and the server, in that order"


@pytest.mark.parametrize("reply", [
    '{"ok":true,"session_id":"room_zz99"}',   # another round
    '{"ok":true}',                              # no id back
    '{"ok":true,"session_id":null}',
    '{"ok":false,"session_id":"room_ab12"}',
    '{"session_id":"room_ab12"}',               # no ok
    '{"ok":"yes","session_id":"room_ab12"}',
    '{"ok":1,"session_id":"room_ab12"}',
    '{"ok":null,"session_id":"room_ab12"}',
    "not json",
    "",
    "[]",
    '{"ok":true,"session_id":"ROOM_AB12"}',
    '{"ok":true,"session_id":"room_ab12x"}',
])
def test_anything_but_ok_true_and_the_same_id_stops_here_with_the_default_reason(tmp_path, reply):
    g, rc, why = _gate(tmp_path, reply)
    assert rc == 1
    assert why == "round 'room_ab12' was not confirmed open for this machine -- nothing was written"
    assert g.log() == []


def test_a_reply_that_never_arrived_is_not_evidence(tmp_path):
    g, rc, why = _gate(tmp_path, reply=None)
    assert rc == 1 and why.startswith("round 'room_ab12' was not confirmed open")


def test_a_send_that_fails_says_the_server_did_not_confirm(tmp_path):
    g = Gate(tmp_path)
    g.put("send.fail")
    g.put("reply.body", '{"ok":true,"session_id":"room_ab12"}')
    rc, why = g.ask()
    assert rc == 1 and why == "the server did not confirm round room_ab12 (no answer, or refused) -- nothing was written"
    assert g.log() == []


def test_a_round_the_server_refuses_for_good_says_it_is_not_open(tmp_path):
    g = Gate(tmp_path)
    g.put("refused")
    g.put("reply.body", '{"ok":true,"session_id":"room_ab12"}')
    rc, why = g.ask()
    assert rc == 1 and why == "the server says round room_ab12 is not open -- nothing was written"
    assert g.log() == []


def test_a_failed_send_is_judged_before_a_refusal(tmp_path):
    g = Gate(tmp_path)
    g.put("send.fail")
    g.put("refused")
    rc, why = g.ask()
    assert rc == 1 and why.startswith("the server did not confirm round")


@pytest.mark.parametrize("sid", ["", "null"])
def test_an_empty_or_null_session_is_refused_without_asking_the_server(tmp_path, sid):
    g, rc, why = _gate(tmp_path, sid=sid)
    assert rc == 1
    assert why == f"round '{sid}' was not confirmed open for this machine -- nothing was written"
    assert g.get("send") is None


def test_the_reply_of_an_earlier_round_is_removed_before_the_question_is_asked(tmp_path):
    g = Gate(tmp_path)
    g.put("progress.reply", '{"ok":true,"session_id":"room_ab12"}')    # an old, valid-looking answer
    rc, why = g.ask()
    assert rc == 1, "the stale answer must not open the gate: the new question got no reply"
    assert g.get("send.saw") is None, "it was gone when progress_send ran"


def test_a_session_id_with_regex_or_glob_characters_is_compared_as_text(tmp_path):
    g, rc, _ = _gate(tmp_path, '{"ok":true,"session_id":"a.*"}', sid="a.*")
    assert rc == 0
    g2, rc2, _ = _gate(tmp_path / "x", '{"ok":true,"session_id":"abc"}', sid="a.*")
    assert rc2 == 1
