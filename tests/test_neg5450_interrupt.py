"""#5450 (child of #5173) -- interrupt.sh: the question a round asks when a cloner was powered off or rebooted mid-round (#2528), as the agent shows it.

Three functions, each run for real in bash with the real `jq`/`sed`, and the neighbours stubbed where they are other files: `attended` (the dialog; records what it was
asked and answers from a file), `interrupt_rows` (roomflow.sh), `console_post` (the POST) and `log`.

* `interrupt_keep` (cloner only): the question is over when a READ hello answer no longer names it -> `interrupt.gone`.
* `interrupt_told` (the cloner's idle loop): the answer names the question -> the cloner is TOLD, once per question.
* `interrupt_ask_build` (the build machine's menu loop): the kiosk bridge's `room.interrupt` (line 1 = the MACs, then the rows) -> ask, POST, remember "not now".
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
MACS = '["aa:bb:cc:dd:ee:01","aa:bb:cc:dd:ee:02"]'
TITLE_SELF = "הסבב ממתין להכרעה: המחשב כבה או אותחל באמצע הסבב"
TITLE_BUILD = "הסבב ממתין להכרעה: מחשב שיכפול כבה או אותחל באמצע הסבב"

STUBS = r'''
log() { printf '%s\n' "$*" >> "$RUN_DIR/log"; }
attended() { printf '%s\n' "$*" >> "$RUN_DIR/attended"; [ ! -f "$RUN_DIR/attended.ans" ] || cat "$RUN_DIR/attended.ans"; return "$(cat "$RUN_DIR/attended.rc" 2>/dev/null || echo 0)"; }
interrupt_rows() { printf '%s|%s\n' "$1" "$2" >> "$RUN_DIR/rows.args"; [ ! -f "$RUN_DIR/rows.fail" ] || return 1; printf 'row-one\nrow-two\n'; }
console_post() { printf '%s|%s|%s\n' "$1" "$2" "$3" >> "$RUN_DIR/post"; printf '%s' "$(cat "$RUN_DIR/post.code" 2>/dev/null)"; return "$(cat "$RUN_DIR/post.rc" 2>/dev/null || echo 0)"; }
'''


class Room:
    def __init__(self, tmp_path: Path):
        self.run = tmp_path / "run"
        self.run.mkdir(parents=True)

    def put(self, name: str, text: str) -> None:
        (self.run / name).write_text(text, encoding="utf-8", newline="\n")

    def get(self, name: str) -> str | None:
        f = self.run / name
        return f.read_text(encoding="utf-8") if f.exists() else None

    def sh(self, body: str, env: str = "") -> int:
        script = f"RUN_DIR={posix(self.run)!r}; RESP={posix(self.run)}/resp.json; {env} . {posix(AGENT)}/lib/core/interrupt.sh; {STUBS} {body}; echo \"|rc=$?\""
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        return int(proc.stdout.rpartition("|rc=")[2])

    def log(self) -> list[str]:
        return (self.get("log") or "").splitlines()

    def asked(self) -> list[str]:
        return (self.get("attended") or "").splitlines()


# --- interrupt_keep -----------------------------------------------------------------------------------------------------------------------------------------------------


def _keep(tmp_path: Path, answer: str | None, role: str = "cloner") -> Room:
    r = Room(tmp_path)
    if answer is not None:
        r.put("hello.json", answer)
    assert r.sh(f'interrupt_keep "$RUN_DIR/hello.json"', env=f"D_ROLE={role};") == 0
    return r


def test_an_answer_that_no_longer_names_the_question_ends_it_on_a_cloner(tmp_path):
    r = _keep(tmp_path, '{"action":"wait"}')
    assert r.get("interrupt.gone") == ""


def test_an_answer_whose_interrupt_has_no_round_ends_the_question(tmp_path):
    assert _keep(tmp_path, '{"interrupt":{}}').get("interrupt.gone") == ""
    assert _keep(tmp_path / "b", '{"interrupt":{"round_id":null}}').get("interrupt.gone") == ""


def test_an_answer_that_still_names_the_question_keeps_it_open(tmp_path):
    assert _keep(tmp_path, '{"interrupt":{"round_id":"room_ab12"}}').get("interrupt.gone") is None


@pytest.mark.parametrize("answer", ["not json", "[]", '"x"', "", None])
def test_an_answer_that_could_not_be_read_says_nothing(tmp_path, answer):
    assert _keep(tmp_path, answer).get("interrupt.gone") is None


def test_only_a_cloner_ends_the_question(tmp_path):
    for i, role in enumerate(("build", "", "installer")):
        assert _keep(tmp_path / str(i), '{"action":"wait"}', role=role).get("interrupt.gone") is None


# --- interrupt_told -----------------------------------------------------------------------------------------------------------------------------------------------------


def _told(tmp_path: Path, answer: str | None, *, pre: dict[str, str] | None = None, env: str = "", ans: str | None = None, rc: int = 0, rows_fail: bool = False) -> Room:
    r = Room(tmp_path)
    if answer is not None:
        r.put("resp.json", answer)
    for k, v in (pre or {}).items():
        r.put(k, v)
    if ans is not None:
        r.put("attended.ans", ans)
    if rc:
        r.put("attended.rc", str(rc))
    if rows_fail:
        r.put("rows.fail", "")
    assert r.sh("interrupt_told", env=env) == 0
    return r


ASK = '{"interrupt":{"round_id":"room_ab12","disks":[]}}'


def test_a_question_about_this_cloner_is_told_once_with_the_rows_and_the_dialog_arguments(tmp_path):
    r = _told(tmp_path, ASK, pre={"interrupt.gone": ""})
    assert r.get("rows.args") == f"{posix(r.run)}/resp.json|.interrupt.disks\n"
    assert r.get("interrupt.rows") == "row-one\nrow-two\n"
    assert r.asked() == [f"{TITLE_SELF} gui_ask_choice interrupt self {posix(r.run)}/interrupt.rows 14700"]
    assert r.get("interrupt.told") == "room_ab12\n"
    assert r.get("interrupt.gone") is None, "a new question is open again"
    assert r.log() == ["round room_ab12 waits for a decision: this cloner was powered off or rebooted mid-round"]


def test_the_dialogs_ceiling_can_be_set_by_the_environment(tmp_path):
    r = _told(tmp_path, ASK, env="INTERRUPT_ASK_S=77;")
    assert r.asked()[0].endswith(" 77")


def test_the_same_question_is_not_told_twice(tmp_path):
    r = _told(tmp_path, ASK, pre={"interrupt.told": "room_ab12\n"})
    assert r.asked() == [] and r.get("rows.args") is None and r.log() == []


def test_another_question_is_told_even_after_an_earlier_one(tmp_path):
    r = _told(tmp_path, ASK, pre={"interrupt.told": "room_zz99\n"})
    assert len(r.asked()) == 1 and r.get("interrupt.told") == "room_ab12\n"


@pytest.mark.parametrize("round_id", ["room_Az09", "room_ZZ99", "room_a9", "room_0"])
def test_a_round_id_of_letters_and_digits_of_any_kind_is_told(tmp_path, round_id):
    r = _told(tmp_path, '{"interrupt":{"round_id":"%s","disks":[]}}' % round_id)
    assert len(r.asked()) == 1 and r.get("interrupt.told") == round_id + "\n"


def test_a_dialog_that_fails_still_remembers_that_the_question_was_told(tmp_path):
    r = _told(tmp_path, ASK, rc=1)
    assert len(r.asked()) == 1 and r.get("interrupt.told") == "room_ab12\n"


def test_rows_that_cannot_be_written_are_logged_and_nothing_is_shown(tmp_path):
    r = Room(tmp_path)
    r.put("resp.json", ASK)
    (r.run / "interrupt.rows").mkdir()
    assert r.sh("interrupt_told") == 0
    assert r.asked() == [] and r.get("interrupt.told") is None
    assert r.log() == ["round room_ab12 waits for a decision about this cloner; its disks could not be listed -- not shown"]


def test_rows_that_cannot_be_listed_are_logged_and_nothing_is_shown_or_remembered(tmp_path):
    r = _told(tmp_path, ASK, rows_fail=True, pre={"interrupt.gone": ""})
    assert r.asked() == [] and r.get("interrupt.told") is None
    assert r.get("interrupt.gone") == "", "the question was not shown: the gone-marker is not touched"
    assert r.log() == ["round room_ab12 waits for a decision about this cloner; its disks could not be listed -- not shown"]


@pytest.mark.parametrize("answer", ['{"interrupt":{}}', '{}', '{"interrupt":{"round_id":null}}', '{"interrupt":{"round_id":"build_7"}}', '{"interrupt":{"round_id":5}}'])
def test_an_answer_with_no_question_about_a_room_round_forgets_the_told_marker(tmp_path, answer):
    r = _told(tmp_path, answer, pre={"interrupt.told": "room_ab12\n"})
    assert r.get("interrupt.told") is None and r.asked() == [] and r.log() == []


@pytest.mark.parametrize("answer", ['{"interrupt":{"round_id":"room_"}}', '{"interrupt":{"round_id":"room_a-b"}}', '{"interrupt":{"round_id":"room_a b"}}', '{"interrupt":{"round_id":"room_a/b"}}', '{"interrupt":{"round_id":""}}'])  # "" since #5457: says nothing, does not forget
def test_a_round_id_that_is_not_plain_alphanumeric_is_not_shown_and_the_marker_is_kept(tmp_path, answer):
    r = _told(tmp_path, answer, pre={"interrupt.told": "room_ab12\n"})
    assert r.get("interrupt.told") == "room_ab12\n" and r.asked() == [] and r.log() == []


@pytest.mark.parametrize("answer", ["not json", "[]", '"room_ab12"', None])
def test_an_answer_that_could_not_be_read_changes_nothing(tmp_path, answer):
    r = _told(tmp_path, answer, pre={"interrupt.told": "room_ab12\n"})
    assert r.get("interrupt.told") == "room_ab12\n" and r.asked() == [] and r.log() == []


# --- interrupt_ask_build ------------------------------------------------------------------------------------------------------------------------------------------------


def _build(tmp_path: Path, *, room: str | None = MACS + "\nr1\nr2\n", ans: str | None = "rewrite\n", code: str = "200", post_rc: int = 0, pre: dict[str, str] | None = None,
           rc: int = 0) -> Room:
    r = Room(tmp_path)
    if room is not None:
        r.put("room.interrupt", room)
    if ans is not None:
        r.put("attended.ans", ans)
    r.put("post.code", code)
    if post_rc:
        r.put("post.rc", str(post_rc))
    if rc:
        r.put("attended.rc", str(rc))
    for k, v in (pre or {}).items():
        r.put(k, v)
    assert r.sh("interrupt_ask_build") == 0
    return r


@pytest.mark.parametrize("answer", ["rewrite", "close"])
def test_an_answer_here_is_posted_with_the_machines_the_dialog_was_about(tmp_path, answer):
    r = _build(tmp_path, ans=answer + "\n", pre={"interrupt.gone": ""})
    assert r.get("interrupt.rows") == "r1\nr2\n", "the rows are everything after the MACs line"
    assert r.asked() == [f"{TITLE_BUILD} gui_ask_choice interrupt cloner {posix(r.run)}/interrupt.rows 14700"]
    assert r.get("interrupt.gone") is None
    assert r.get("interrupt.json") == '{"answer":"%s","machines":%s}' % (answer, MACS)
    assert r.get("post") == f"room/interrupt|{posix(r.run)}/interrupt.json|{posix(r.run)}/interrupt.resp\n"
    assert r.get("interrupt.asked") == MACS + "\n"
    assert r.log() == [f"the round's question was answered here: {answer}"]


def test_a_409_is_said_to_be_answered_elsewhere_and_is_not_asked_again(tmp_path):
    r = _build(tmp_path, code="409")
    assert r.log() == ["the round's question was already answered elsewhere (http 409)"]
    assert r.get("interrupt.asked") == MACS + "\n"


@pytest.mark.parametrize("code", ["500", "000", "401", "201", ""])
def test_a_post_that_did_not_get_200_or_409_is_asked_again_and_says_so(tmp_path, code):
    r = _build(tmp_path, code=code, ans="close\n")
    assert r.get("interrupt.asked") is None, "the answer did not reach the server: ask again"
    assert r.log() == [f"the answer 'close' did not reach the server (http {code}) -- the question stays open"]


def test_a_post_that_fails_is_code_000(tmp_path):
    r = _build(tmp_path, code="200", post_rc=22)
    assert r.get("interrupt.asked") is None
    assert r.log() == ["the answer 'rewrite' did not reach the server (http 000) -- the question stays open"]


@pytest.mark.parametrize("ans", ["later\n", "", "REWRITE\n", "rewrite now\n"])
def test_an_answer_that_is_not_rewrite_or_close_posts_nothing_and_is_not_asked_again(tmp_path, ans):
    r = _build(tmp_path, ans=ans)
    shown = ans.strip() or "no answer"
    assert r.get("post") is None and r.get("interrupt.json") is None
    assert r.get("interrupt.asked") == MACS + "\n"
    assert r.log() == [f"the round's question was not answered here ({shown}) -- it stays open on the server"]


def test_a_dialog_that_fails_is_no_answer(tmp_path):
    r = _build(tmp_path, ans="rewrite\n", rc=1)
    assert r.get("post") is None and r.log() == ["the round's question was not answered here (no answer) -- it stays open on the server"]
    assert r.get("interrupt.asked") == MACS + "\n"


@pytest.mark.parametrize("blocked", ["interrupt.rows", "interrupt.json"])
def test_a_file_that_cannot_be_written_stops_the_question_before_anything_is_posted(tmp_path, blocked):
    r = Room(tmp_path)
    r.put("room.interrupt", MACS + "\nr1\n")
    r.put("attended.ans", "rewrite\n")
    r.put("post.code", "200")
    (r.run / blocked).mkdir()
    assert r.sh("interrupt_ask_build") == 0
    assert r.get("post") is None and r.log() == []
    assert (len(r.asked()) == 1) == (blocked == "interrupt.json")


def test_the_same_machines_are_not_asked_again_after_not_now(tmp_path):
    r = _build(tmp_path, pre={"interrupt.asked": MACS + "\n"})
    assert r.asked() == [] and r.get("post") is None and r.log() == []


def test_other_machines_are_asked_even_after_a_not_now(tmp_path):
    r = _build(tmp_path, pre={"interrupt.asked": '["aa:bb:cc:dd:ee:09"]\n'})
    assert len(r.asked()) == 1 and r.get("interrupt.asked") == MACS + "\n"


@pytest.mark.parametrize("room", [None, "", "\n"])
def test_a_question_that_is_missing_empty_or_blank_is_ignored(tmp_path, room):
    r = _build(tmp_path, room=room)
    assert r.asked() == [] and r.get("post") is None and r.get("interrupt.asked") is None and r.log() == []


def test_a_question_with_no_rows_after_the_macs_is_still_asked(tmp_path):
    r = _build(tmp_path, room=MACS + "\n")
    assert len(r.asked()) == 1 and r.get("interrupt.rows") == ""


@pytest.mark.parametrize("macs", ['"aa:bb"', "aa:bb", '["AA:BB"]', '["aa:bb";"x"]', '[$(id)]', '["aa:bb"] x', "[", "]", '["aa bb"]', '["aa:bb","zz"]', '["aa:bb"}'])
def test_a_first_line_that_is_not_a_list_of_lowercase_hex_macs_is_ignored(tmp_path, macs):
    r = _build(tmp_path, room=macs + "\nr1\n")
    assert r.asked() == [] and r.get("post") is None and r.get("interrupt.asked") is None and r.log() == []


@pytest.mark.parametrize("macs", ['["aa:bb:cc:dd:ee:01"]', '[]', '["0:1","f:e"]', '["09:19:29:39:49:59:69:79:89:99"]', '["ff:f0:af:0a"]'])
def test_a_first_line_of_quoted_hex_with_colons_and_commas_is_a_question(tmp_path, macs):
    r = _build(tmp_path, room=macs + "\nr1\n")
    assert len(r.asked()) == 1 and r.get("interrupt.json") == '{"answer":"rewrite","machines":%s}' % macs
