"""#3658 (אפיק #3653, נדב 18/11) A16/A20/A14: תקרות ההמתנה של הסוכן -- מקור אחד, המוח (`server/brain/waitceil.py`, כלל K-WAIT), והסוכן מחיל.

מה נבדק:

- **הערכים לא השתנו, ואי אפשר שיסטו.** ההחלטה במוח שווה לערכים שהסוכן טוען בעצמו כשאין החלטה (`waits.sh`, `discard.sh`, `common.sh`): הטסט טוען את הקבצים
  ומשווה. והטבלה בסוכן (`WAITCEIL_TABLE` ב-`timing.sh`) היא תאום של `CEILINGS` בשרת: שדה, משתנה וטווח.
- **הסוכן מחיל מה שהמוח אמר** (`wait_ceilings_take`, נקרא מ-`timing_take` בכל תשובה): מספר שלם בטווח בלבד. שדה חסר, ערך לא תקין או סוג לא נכון = הערך שהסוכן טען, ובחזרה אליו
  כשההחלטה נעלמת. משתנה שהסביבה קבעה (התקרות הקצרות של הטסטים) גובר ואינו מוחל.
- **ההחלטה משנה את ההמתנה בפועל**: `wait_pid` ממתין את `WAIT_HELPER_S` שהמוח אמר.
- **ה-hello נושא `wait_ceilings`** לכל תפקיד רשום; נרשם ב-`brain_decisions` פעם אחת לכל שינוי (גם שינוי של אחת משתי הגדרות המגירה, שהן הקלט); `off` ו-hello בקריאה בלבד אינם רושמים; כלל שנפל = אין שדה.
- **אין טיימר שמחליט לבד**: כל `WAIT_*_S` בסוכן נמצא בטבלה או ברישום "אין החלטה" (`# no-decision:` ב-`timing.sh`). משתנה חדש בלי אחד מהם נופל כאן, בשמו.

**בקרה שלילית:** בבסיס אין `waitceil.py` (`waitceil = None`: נבדקת ההתנהגות), אין `wait_ceilings` בתשובה, ו-`wait_ceilings_take` אינו קיים: הסוכן ממתין את הקבוע גם כשהמוח אמר אחרת.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from agentlib import agent_sources
from native import requires_native
from server import db
from server.brain import memory, veto
from test_agent import AGENT, BASH, fake_machine, posix, sh  # noqa: F401
from test_agent_timing_2056_2059 import UNSET, _path

try:                                    # בקרה שלילית: בלי המודול נבדקת ההתנהגות, לא ה-import
    from server.brain import waitceil
except ImportError:                     # pragma: no cover
    waitceil = None

MAC = "aa:bb:cc:00:00:58"
TODAY = {"stream_start_s": 600, "stream_start_later_s": 900, "drawer_drain_s": 300, "helper_s": 30, "shrink_gui_s": 1800,
         "smart_gui_s": 1800, "writecheck_s": 30, "readback_s": 7200, "smartctl_s": 30, "nvme_s": 30, "discard_s": 180,
         "http_stall_s": 120, "drawer_plug_settle_s": 15, "drawer_out_gone_s": 5, "line_word_s": 60, "line_ask_s": 60, "direct_silent_s": 60}
# #3656 PR 2 (A17/A18): the receiver's three ceilings are DERIVED from the user's net wait, so the agent holds no value for them before an answer (tests/test_recv_ceilings_3656.py)
RECV = {"recv_quiet_grace_s": 420, "recv_ask_s": 540, "recv_server_silent_s": 120}
RECV_VARS = {"recv_quiet_grace_s": "CHUNK_QUIET_GRACE_S", "recv_ask_s": "CHUNK_ASK_S", "recv_server_silent_s": "CHUNK_SILENT_S"}
VARS = {"stream_start_s": "WAIT_STREAM_START_S", "stream_start_later_s": "WAIT_STREAM_START_LATER_S", "drawer_drain_s": "WAIT_DRAWER_S",
        "helper_s": "WAIT_HELPER_S", "shrink_gui_s": "WAIT_SHRINK_GUI_S", "smart_gui_s": "WAIT_SMART_GUI_S",
        "writecheck_s": "WAIT_WRITECHECK_S", "readback_s": "WAIT_READBACK_S", "smartctl_s": "SMARTCTL_MAX_S", "nvme_s": "NVME_MAX_S",
        "discard_s": "DISCARD_MAX_S", "http_stall_s": "HTTP_STALL_TIMEOUT", "drawer_plug_settle_s": "DRAWER_PLUG_SETTLE_S",
        "drawer_out_gone_s": "DRAWER_OUT_GONE_S", "line_word_s": "PL_WORD_S", "line_ask_s": "LINE_WAIT_ASK_S", "direct_silent_s": "DIRECT_SILENT_S"}
TIMING = AGENT / "lib" / "core" / "timing.sh"
LATE = ("drawerplug", "drawerout", "prodline", "linewait", "directsend")   # #3660/#3661: the libraries that hold the four constants added after waits.sh
native = requires_native(("bash", BASH))


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    if waitceil is not None:
        waitceil.forget()
    yield
    veto.forget()
    if waitceil is not None:
        waitceil.forget()


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


def _need() -> None:
    assert waitceil is not None, "server/brain/waitceil.py is missing: nothing decides the wait ceilings of the agent"


def rows(conn):
    return memory.decisions(conn, rule="K-WAIT", limit=64)


# --- the brain ------------------------------------------------------------------------------------------------------

def test_every_registered_machine_gets_the_ceilings_of_today_and_a_bad_role_gets_none(conn):
    _need()
    for role in ("cloner", "build", "deploy"):
        assert waitceil.judge(role) == {**TODAY, **RECV}, role
        assert waitceil.decide(conn, MAC, role) == {**TODAY, **RECV}, role
    for role in ("", None, 1, ["cloner"]):
        assert waitceil.judge(role) is None, role
        assert waitceil.decide(conn, MAC, role) is None, role


def test_the_table_in_the_agent_is_the_twin_of_the_one_in_the_brain():
    _need()
    text = TIMING.read_text(encoding="utf-8")
    table = re.search(r'WAITCEIL_TABLE="(.*?)"', text, re.S).group(1).split("\n")
    agent = {f: (v, int(lo), int(hi)) for f, v, lo, hi in (line.split() for line in table)}
    server = {f: (c.var, c.low, c.high) for f, c in waitceil.CEILINGS.items()}
    assert agent == server, "the agent's table and the brain's disagree (field, variable or range)"
    assert {f: v for f, (v, _, _) in agent.items()} == {**VARS, **RECV_VARS}


@native
def test_the_brain_and_the_agent_agree_on_the_values_of_today(tmp_path):
    """What the agent holds when nobody decides is exactly what the brain decides: one without the other cannot move."""
    _need()
    run = tmp_path / "run"; run.mkdir()
    names = " ".join(f'"{v}=${v}"' for v in VARS.values())
    out = sh(UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; '
             + agent_sources("common", "timing", "waits", "discard", *LATE) + f"printf '%s\\n' {names}")
    got = dict(line.split("=") for line in out.split())
    assert {f: int(got[v]) for f, v in VARS.items()} == {f: c.value for f, c in waitceil.CEILINGS.items() if f in VARS} == TODAY


def test_the_decision_is_recorded_once_and_again_only_when_it_changes(conn, monkeypatch):
    _need()
    from server.db import set_setting
    for _ in range(4):
        waitceil.decide(conn, MAC, "cloner")
    (row,) = rows(conn)
    assert (row["point"], row["action"], row["verdict"], row["mode"]) == ("A16", "WAIT_CEILINGS", "SET", "shadow")
    assert (row["entity_kind"], row["entity_key"]) == ("machine", MAC)
    assert row["evidence"] == [f"{k}={v}" for k, v in {**TODAY, **RECV}.items()] + ["input:drawer_net_wait_seconds=120", "input:drawer_disk_wait_seconds=120",
                                                                      "input:gui_idle_poweroff_seconds=300", "input:gui_end_poweroff_seconds=20"]
    set_setting(conn, "drawer_net_wait_seconds", "90")          # the user's input moved: the decision is in force under a new input
    waitceil.decide(conn, MAC, "cloner")
    assert len(rows(conn)) == 2 and "input:drawer_net_wait_seconds=90" in rows(conn)[0]["evidence"]
    monkeypatch.setitem(waitceil.CEILINGS, "helper_s", waitceil.Ceiling("WAIT_HELPER_S", 20, 5, 600))
    assert waitceil.decide(conn, MAC, "cloner")["helper_s"] == 20
    assert len(rows(conn)) == 3


def test_the_poweroff_counts_are_read_as_input_and_a_change_is_a_new_row_3664(conn):
    """#3664 (A34/A35, K10): the idle and end-of-task power-off counts are the operator's settings (#2059); the brain reads them as
    input, so the count it left in force is in its record and a change of it is a new row, not a silent one."""
    _need()
    from server.db import set_setting
    waitceil.decide(conn, MAC, "cloner")
    assert rows(conn)[0]["evidence"][-2:] == ["input:gui_idle_poweroff_seconds=300", "input:gui_end_poweroff_seconds=20"]
    set_setting(conn, "gui_end_poweroff_seconds", "45")
    waitceil.decide(conn, MAC, "cloner")
    assert len(rows(conn)) == 2 and rows(conn)[0]["evidence"][-1] == "input:gui_end_poweroff_seconds=45"
    set_setting(conn, "gui_idle_poweroff_seconds", "600")
    waitceil.decide(conn, MAC, "cloner")
    assert len(rows(conn)) == 3 and "input:gui_idle_poweroff_seconds=600" in rows(conn)[0]["evidence"]


def test_off_and_a_read_only_hello_decide_and_do_not_record(conn):
    _need()
    assert waitceil.decide(conn, MAC, "cloner", record=False) == {**TODAY, **RECV}
    assert rows(conn) == []
    from server.db import set_setting
    set_setting(conn, veto.SETTING, "off")
    assert waitceil.decide(conn, MAC, "cloner") == {**TODAY, **RECV}
    assert rows(conn) == []


def test_a_rule_that_raised_is_no_field_and_one_undecided_row(conn, monkeypatch):
    _need()
    def boom(_role, _net=None):
        raise RuntimeError("the rule fell")
    monkeypatch.setattr(waitceil, "judge", boom)
    for _ in range(3):
        assert waitceil.decide(conn, MAC, "cloner") is None
    (row,) = rows(conn)
    assert row["verdict"] == "UNDECIDED" and "RuntimeError" in row["reason"], row


# --- the hello answer --------------------------------------------------------------------------------------------------

pytest.importorskip("fastapi")
from test_nic_live_3277 import _hello  # noqa: E402
from test_server_room import room_server  # noqa: E402,F401 -- fixture


def test_a_hello_answer_carries_the_ceilings_and_records_once(room_server):
    out = _hello(room_server["anon"], ["S1"])
    assert out["wait_ceilings"] == {**TODAY, **RECV}, out.get("wait_ceilings")
    again = _hello(room_server["anon"], ["S1"])
    assert again["wait_ceilings"] == {**TODAY, **RECV}
    assert [r["verdict"] for r in rows(room_server["ctx"].conn)] == ["SET"], "one row per change, not one per hello"


# --- the agent ---------------------------------------------------------------------------------------------------------

def _take(tmp_path: Path, answers: list, env: str = "", then: str = "") -> dict[str, str]:
    """What the agent holds after `timing_take` on each answer in turn (a dict, a str written as is, or None = no file).
    The environment line `env` is set before the libraries load, as a test's short ceilings are."""
    run = tmp_path / "run"; run.mkdir(parents=True, exist_ok=True)
    feed = ""
    for i, a in enumerate(answers):
        if a is not None:
            (run / f"a{i}.json").write_text(a if isinstance(a, str) else json.dumps(a), newline="\n")
        feed += f'cp {posix(run)!r}/a{i}.json "$RESP" 2>/dev/null || rm -f "$RESP"; timing_take "$RESP"; '
    show = " ".join(f'"{v}=${v}"' for v in VARS.values())
    out = sh(_path(run) + UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; ' + env
             + agent_sources("common", "timing", "waits", "jsonq", "discard", *LATE)
             + f"log() {{ printf 'LOG %s\\n' \"$*\"; }}; RESP={posix(run)!r}/response.json; " + feed + then
             + f"printf '%s\\n' {show}")
    return dict(line.split("=") for line in out.split("\n") if re.fullmatch(r"[A-Z_]+=\d+", line))


def _wc(**fields) -> dict:
    return {"schema": 1, "known": True, "role": "cloner", "wait_ceilings": fields}


@native
def test_the_agent_applies_what_the_brain_said(tmp_path):
    got = _take(tmp_path, [_wc(helper_s=12, drawer_drain_s=200, discard_s=77, http_stall_s=45, readback_s=900, smartctl_s=20)])
    assert (got["WAIT_HELPER_S"], got["WAIT_DRAWER_S"], got["DISCARD_MAX_S"], got["HTTP_STALL_TIMEOUT"],
            got["WAIT_READBACK_S"], got["SMARTCTL_MAX_S"]) == ("12", "200", "77", "45", "900", "20")
    assert got["WAIT_STREAM_START_S"] == "600" and got["NVME_MAX_S"] == "30", "a ceiling the answer did not bring stays the agent's own"


@native
def test_no_answer_field_or_a_bad_one_is_the_values_of_today(tmp_path):
    today = {v: str(TODAY[f]) for f, v in VARS.items()}
    assert _take(tmp_path / "a", [None]) == today                                   # no answer yet
    assert _take(tmp_path / "b", [{"schema": 1}]) == today                          # an old server
    assert _take(tmp_path / "c", ["{not json"]) == today                            # an answer cut in the middle
    for n, wrong in enumerate([0, -1, 4, 99999999, 1.5, "10", "010", True, None, [], {}, 1e9]):
        got = _take(tmp_path / f"d{n}", [_wc(**{f: wrong for f in VARS})])
        assert got == today, (wrong, got)


@native
@pytest.mark.parametrize("not_an_object", ["slow", 7, [30], None, True])
def test_ceilings_that_are_not_an_object_are_no_decision(tmp_path, not_an_object):
    answer = {"schema": 1, "wait_ceilings": not_an_object}
    assert _take(tmp_path, [answer])["WAIT_HELPER_S"] == "30"


@native
def test_a_value_outside_its_own_range_is_no_decision_and_the_others_still_apply(tmp_path):
    got = _take(tmp_path, [_wc(helper_s=4, smartctl_s=36, nvme_s=301, writecheck_s=601, drawer_drain_s=31)])
    assert (got["WAIT_HELPER_S"], got["SMARTCTL_MAX_S"], got["NVME_MAX_S"], got["WAIT_WRITECHECK_S"], got["WAIT_DRAWER_S"]) == \
        ("30", "30", "30", "30", "31")


@native
def test_a_decision_that_goes_away_returns_to_the_values_of_today(tmp_path):
    """In ONE process: the brain said 12, then the answer has nothing -- the 12 does not outlive the decision."""
    run = tmp_path / "run"; run.mkdir()
    (run / "a0.json").write_text(json.dumps(_wc(helper_s=12)), newline="\n")
    (run / "a1.json").write_text('{"schema":1}', newline="\n")
    out = sh(_path(run) + UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; '
             + agent_sources("common", "timing", "waits", "jsonq", "discard") + "log() { :; }; "
             f'RESP={posix(run)!r}/response.json; cp {posix(run)!r}/a0.json "$RESP"; timing_take "$RESP"; echo "first=$WAIT_HELPER_S"; '
             f'cp {posix(run)!r}/a1.json "$RESP"; timing_take "$RESP"; echo "then=$WAIT_HELPER_S"')
    assert "first=12" in out and "then=30" in out, out


@native
def test_the_environment_wins_over_the_brain_and_is_not_applied(tmp_path):
    got = _take(tmp_path, [_wc(helper_s=12, drawer_drain_s=200)], env="export WAIT_HELPER_S=2 HTTP_STALL_TIMEOUT=3; ")
    assert got["WAIT_HELPER_S"] == "2" and got["WAIT_DRAWER_S"] == "200"
    got = _take(tmp_path / "h", [_wc(http_stall_s=45)], env="export HTTP_STALL_TIMEOUT=3; ")
    assert got["HTTP_STALL_TIMEOUT"] == "3", "common.sh fills HTTP_STALL_TIMEOUT before timing.sh: its own marker tells the test's from the default"
    got = _take(tmp_path / "i", [_wc(http_stall_s=45)])
    assert got["HTTP_STALL_TIMEOUT"] == "45"


@native
def test_what_was_applied_is_said_once_per_change(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "a.json").write_text(json.dumps(_wc(helper_s=12)), newline="\n")
    out = sh(_path(run) + UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; '
             + agent_sources("common", "timing", "waits", "jsonq", "discard") + "log() { printf 'LOG %s\\n' \"$*\"; }; "
             f'RESP={posix(run)!r}/response.json; cp {posix(run)!r}/a.json "$RESP"; timing_take "$RESP"; timing_take "$RESP"; timing_take "$RESP"')
    said = [line for line in out.splitlines() if line.startswith("LOG wait ceilings:")]
    assert len(said) == 1 and "helper_s=12;" in said[0] and "stream_start_s: the agent's own;" in said[0], out


@native
def test_the_brains_helper_ceiling_is_how_long_wait_pid_waits(tmp_path):
    """The decision changes a real wait: a process that never ends is failed after the brain's 5 s, not the agent's 30."""
    run = tmp_path / "run"; run.mkdir()
    (run / "a.json").write_text(json.dumps(_wc(helper_s=5)), newline="\n")
    out = sh(_path(run) + UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; '
             + agent_sources("common", "timing", "waits", "jsonq", "discard") + "log() { :; }; "
             f'RESP={posix(run)!r}/response.json; cp {posix(run)!r}/a.json "$RESP"; timing_take "$RESP"; '
             'sleep 120 & p=$!; t0=$(date +%s); wait_pid "$p" "$WAIT_HELPER_S" "a helper"; rc=$?; '
             'echo "rc=$rc after=$(( $(date +%s) - t0 ))"; kill "$p" 2>/dev/null; true')
    m = re.search(r"rc=(\d+) after=(\d+)", out)
    assert m and m.group(1) == "1" and 4 <= int(m.group(2)) <= 15, out


# --- the registry: no timer decides on its own ---------------------------------------------------------------------------

def test_every_wait_variable_of_the_agent_is_the_brains_or_says_why_it_is_not():
    _need()
    registry = set(re.findall(r"^# no-decision: (\w+) -- \S", TIMING.read_text(encoding="utf-8"), re.M))
    assert registry >= {"WAIT_POLL_S", "WAIT_STREAM_STALL_S"}
    seen: dict[str, Path] = {}
    for path in sorted((AGENT / "lib").rglob("*.sh")):
        for name in re.findall(r"^\s*(WAIT_[A-Z_]+_S)=", path.read_text(encoding="utf-8", errors="replace"), re.M):
            seen.setdefault(name, path)
    undecided = {n: p.name for n, p in seen.items() if n not in set(VARS.values()) | registry}
    assert undecided == {}, f"a WAIT_*_S that neither the brain decides nor the registry names (timing.sh `# no-decision:`): {undecided}"
    assert set(VARS.values()) - {"SMARTCTL_MAX_S", "NVME_MAX_S", "DISCARD_MAX_S", "HTTP_STALL_TIMEOUT", "DIRECT_SILENT_S",
                                                 *(v for v, *_ in LATE_FIELDS.values())} <= set(seen), "a table variable the agent no longer defines"
    for name in registry:
        assert name in seen, f"{name} is on the registry but the agent no longer has it"


# --- #3660 / #3661: four more timers come from the same channel ---------------------------------------------------------------

LATE_FIELDS = {"drawer_plug_settle_s": ("DRAWER_PLUG_SETTLE_S", 15, 5, 300), "drawer_out_gone_s": ("DRAWER_OUT_GONE_S", 5, 5, 60),
               "line_word_s": ("PL_WORD_S", 60, 5, 1800), "line_ask_s": ("LINE_WAIT_ASK_S", 60, 5, 1800)}


def test_the_four_timers_of_the_drawer_cycle_and_the_line_are_in_the_brains_table_with_the_value_of_today():
    _need()
    got = {f: (c.var, c.value, c.low, c.high) for f, c in waitceil.CEILINGS.items() if f in LATE_FIELDS}
    assert got == LATE_FIELDS


@native
def test_the_agent_applies_the_four_late_timers_the_brain_said(tmp_path):
    got = _take(tmp_path, [_wc(drawer_plug_settle_s=40, drawer_out_gone_s=9, line_word_s=90, line_ask_s=45)])
    assert (got["DRAWER_PLUG_SETTLE_S"], got["DRAWER_OUT_GONE_S"], got["PL_WORD_S"], got["LINE_WAIT_ASK_S"]) == ("40", "9", "90", "45")
    assert got["WAIT_HELPER_S"] == "30", "a field the answer did not bring stays the agent's own"


@native
def test_a_late_timer_outside_its_range_is_no_decision(tmp_path):
    """The floor is 5: the brain may raise the wait of today, never cut it under what the code was written for."""
    got = _take(tmp_path, [_wc(drawer_plug_settle_s=301, drawer_out_gone_s=4, line_word_s=1801, line_ask_s=0)])
    assert (got["DRAWER_PLUG_SETTLE_S"], got["DRAWER_OUT_GONE_S"], got["PL_WORD_S"], got["LINE_WAIT_ASK_S"]) == ("15", "5", "60", "60")


@native
def test_the_brains_line_ask_ceiling_is_how_long_a_production_line_machine_asks(tmp_path):
    """The decision changes a real wait: linewait.sh ends the question after the brain's 10 s, and not after the agent's 60."""
    def ask(sub: str, answer: str | None) -> str:
        run = tmp_path / sub / "run"; run.mkdir(parents=True)
        if answer is not None:
            (run / "a.json").write_text(answer, newline="\n")
        return sh(UNSET + f'export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)!r}/agent.log; CHUNK_DIR={posix(run)!r}/chunk; mkdir -p "$CHUNK_DIR"; '
                  + agent_sources("common", "timing", "waits", "jsonq", "linewait")
                  + f'RESP={posix(run)!r}/response.json; [ -f {posix(run)!r}/a.json ] && cp {posix(run)!r}/a.json "$RESP"; timing_take "$RESP"; '
                  'round_closed() { false; }; date() { cat "$RUN_DIR/clock"; }; clock() { echo "$1" > "$RUN_DIR/clock"; }; '
                  'clock 1000; line_wait; echo "first=$?"; clock 1011; line_wait; echo "later=$?"; echo "ask=$LINE_WAIT_ASK_S"')
    decided = ask("a", json.dumps(_wc(line_ask_s=10)))
    assert "first=0" in decided and "later=1" in decided and "ask=10" in decided, decided
    alone = ask("b", None)
    assert "first=0" in alone and "later=0" in alone and "ask=60" in alone, alone
