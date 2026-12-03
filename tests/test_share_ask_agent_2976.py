"""#2976 — הסוכן: שאלת חלוקת המקום של המשכפל נשאלת גם בערוץ של השרת, ותשובה משם מחליפה את המסך.

* `gui_ask_choice share` ממתין גם לשרת: כשהשרת אומר שהשאלה נענתה (מחשב הבנייה או הקונסולה) -- התשובה חוזרת, והדיאלוג
  במסך המשכפל נסגר. שאלה פתוחה, שנסגרה בפקיעה, או שהשרת לא אמר עליה דבר -- אינן תשובה.
* `ask_open_share` שולח לשרת את שורות השאלה כמו שהן, ומחזיר את מספר השאלה; תשובה בלי מספר = לא נפתחה.
* המשכפל אינו מצייר את השאלה של עצמו פעמיים: ברשימת הגואי (`ask_gui_records`) שאלה `SHARE` על עצמו נשמטת, ושאלה על
  משכפל אחר (מחשב הבנייה) נשארת.

**בקרה שלילית:** ראו את גוף ה-PR.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from native import requires_native
from test_agent import BASH, posix, sh

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "agent"
JQ = shutil.which("jq")

pytestmark = requires_native(("bash", BASH), ("jq", JQ))

ROWS = "2|1|107000000000|127000000000\n2|3|60000000000|160000000000\n"   # port|idx|now|after; gui_ask_choice refuses a row whose after is not above now


def setup(tmp_path: Path, asks: str = "[]") -> tuple[str, Path]:
    run = tmp_path / "run"; run.mkdir(parents=True)
    gui = run / "gui"; gui.mkdir()
    (run / "share.rows").write_text(ROWS, newline="\n")
    (run / "asks.json").write_text(asks, newline="\n")
    pre = (f'export RUN_DIR={posix(run)!r} GUI_DIR={posix(gui)!r} IMAGESRV_TEST=1 MAC=aa:bb:cc:00:00:01 SERVER=http://x; '
           f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/waits.sh; '
           f'. {posix(AGENT)}/lib/core/ask.sh; . {posix(AGENT)}/lib/gui/askgui.sh; ')
    return pre, run


def choose(tmp_path: Path, asks: str, ceiling: int = 3, question: str = "7") -> str:
    pre, run = setup(tmp_path, asks)
    (run / "share.ask").write_text(question + "\n", newline="\n")
    return sh(pre + f"""
sleep 30 & _gui_pid=$!
out=$(gui_ask_choice share sda "$RUN_DIR/share.rows" {ceiling}); rc=$?
kill $_gui_pid 2>/dev/null
echo "rc=$rc out=$out request=$([ -e "$GUI_DIR/ask-request" ] && echo left || echo gone)"
""").strip().splitlines()[-1]


def test_an_answer_from_the_server_returns_and_closes_the_dialog(tmp_path):
    asks = '[{"id":7,"state":"answered","effective":"split","by_user":true,"point":"SHARE"}]'
    assert choose(tmp_path, asks) == "rc=0 out=split request=gone"


def test_a_skip_from_the_server_is_a_skip(tmp_path):
    asks = '[{"id":7,"state":"answered","effective":"skip","by_user":true}]'
    assert choose(tmp_path, asks) == "rc=0 out=skip request=gone"


def test_an_open_expired_or_other_question_is_not_an_answer(tmp_path):
    for asks in ('[{"id":7,"state":"open","effective":null}]',
                 '[{"id":7,"state":"expired","effective":"skip","by_user":false}]',
                 '[{"id":8,"state":"answered","effective":"split","by_user":true}]', '[]'):
        assert choose(tmp_path / str(len(asks)), asks, ceiling=2) == "rc=1 out= request=gone", asks


def test_a_question_that_was_not_opened_in_the_server_waits_for_the_screen_only(tmp_path):
    pre, run = setup(tmp_path, '[{"id":7,"state":"answered","effective":"split","by_user":true}]')
    out = sh(pre + """
sleep 30 & _gui_pid=$!
out=$(gui_ask_choice share sda "$RUN_DIR/share.rows" 2); echo "rc=$? out=$out"; kill $_gui_pid 2>/dev/null
""").strip().splitlines()[-1]
    assert out == "rc=1 out="


def test_the_share_question_is_sent_to_the_server_with_its_rows(tmp_path):
    pre, run = setup(tmp_path)
    out = sh(pre + """
http_post_json() { cp "$2" "$RUN_DIR/sent.json"; echo '{"ok":true,"ask_id":41}'; }
n=$(ask_open_share "$RUN_DIR/share.rows"); echo "rc=$? n=$n"
""").strip().splitlines()[-1]
    assert out == "rc=0 n=41"
    assert (run / "sent.json").read_text() == ('{"mac":"aa:bb:cc:00:00:01","kind":"share","rows":'
                                               '["2|1|107000000000|127000000000","2|3|60000000000|160000000000"]}')


def test_a_server_that_did_not_open_it_gives_no_number(tmp_path):
    pre, _ = setup(tmp_path)
    for reply in ("return 1", "echo '{\"ok\":true}'", "echo 'garbage'"):
        out = sh(pre + f"""
http_post_json() {{ {reply}; }}
n=$(ask_open_share "$RUN_DIR/share.rows"); rc=$?; [ "$rc" -eq 0 ] || rc=nonzero; echo "rc=$rc n=$n"
""").strip().splitlines()[-1]
        assert out == "rc=nonzero n=", reply   # jq -e says 4 for no number and 2 for garbage: "not opened" is any non-zero


def test_the_cloner_does_not_draw_its_own_share_question_twice_but_the_build_machine_does(tmp_path):
    asks = ('[{"id":7,"state":"open","point":"SHARE","about_other":false,"options":[{"id":"split"},{"id":"skip"}],"title_he":"own"},'
            '{"id":8,"state":"open","point":"SHARE","about_other":true,"options":[{"id":"split"},{"id":"skip"}],"title_he":"other"}]')
    pre, run = setup(tmp_path, asks)
    (run / "asks.at").write_text("1000\n", newline="\n")
    out = sh(pre + "ask_gui_records | grep '^bask=' | cut -d'|' -f1")
    assert out.split() == ["bask=8"]


# --- the server is the only source of the answer (#2976, Zeus 19/11) -----------------------------------------------

OPEN7 = '[{"id":7,"state":"open","effective":null}]'


def decide_here(tmp_path: Path, stub: str, choice: str = "split", settle: int = 3) -> str:
    """The person presses `choice` on the cloner's own dialog while the server's list still says open; `stub` is
    what ask_answer does with it. Prints "rc=<rc> out=<answer>"."""
    pre, run = setup(tmp_path, OPEN7)
    (run / "share.ask").write_text("7\n", newline="\n")
    return sh(pre + f"""
export ASK_SETTLE_S={settle}
{stub}
sleep 30 & _gui_pid=$!
( out=$(gui_ask_choice share sda "$RUN_DIR/share.rows" 20); echo "rc=$? out=$out" > "$RUN_DIR/result" ) &
CH=$!
for _ in $(seq 1 50); do [ -s "$GUI_DIR/ask-request" ] && break; sleep 0.2; done
N=$(IFS='|' read -r n _ < "$GUI_DIR/ask-request"; echo "$n")
printf '%s|{choice}\n' "$N" > "$GUI_DIR/ask-decision"
wait $CH; kill $_gui_pid 2>/dev/null
cat "$RUN_DIR/result"
""").strip().splitlines()[-1]


def test_two_conflicting_answers_end_as_the_one_the_server_took_first(tmp_path):
    """The build machine said skip first; the person at the cloner pressed "אשר וכתוב" a moment later: the server answers
    409 and its list says skip -- the cloner carries out skip, the same as the build machine."""
    lost = ("ask_answer() { printf '%s' '[{\"id\":7,\"state\":\"answered\",\"effective\":\"skip\",\"by_user\":true}]'"
            " > \"$RUN_DIR/asks.json\"; return 2; }")
    assert decide_here(tmp_path, lost, "split") == "rc=0 out=skip"


def test_an_answer_the_server_took_is_the_answer(tmp_path):
    assert decide_here(tmp_path, "ask_answer() { return 0; }", "split") == "rc=0 out=split"


def test_a_server_that_cannot_be_reached_is_no_answer_so_nothing_is_written(tmp_path):
    assert decide_here(tmp_path, "ask_answer() { return 1; }", "split") == "rc=1 out="


def test_closed_by_the_server_without_an_answer_is_no_answer(tmp_path):
    expired = ("ask_answer() { printf '%s' '[{\"id\":7,\"state\":\"expired\",\"effective\":\"skip\"}]' > \"$RUN_DIR/asks.json\"; "
               "return 2; }")
    assert decide_here(tmp_path, expired, "split") == "rc=1 out="
    assert decide_here(tmp_path / "b", "ask_answer() { return 2; }", "split", settle=2) == "rc=1 out="
