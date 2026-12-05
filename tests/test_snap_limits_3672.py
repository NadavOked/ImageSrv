"""#3672 (אפיק #3653, נדב 18/11) L2: מגבלות הזיכרון של כיווץ המקור בשיכפול המקומי -- המוח קובע (`server/brain/snapceil.py`, כלל K-SNAP), הסוכן מחיל.

מה נבדק:

- **הערכים לא השתנו, ואי אפשר שיסטו.** ההחלטה במוח (1024 / 1024) שווה לערכים שהסוכן טוען בעצמו כשאין החלטה (`lcsnap.sh`): הטסט טוען את הקובץ ומשווה.
- **הסוכן מחיל את מה שהמוח אמר** (`lc_snap_refresh`, מהתשובה האחרונה, `$RUN_DIR/response.json`): מספר שלם בין 1 ל-65536 בלבד. שדה חסר, תשובה שלא
  נקראה, ערך לא תקין או סוג לא נכון = הערך שהסוכן טען (אין החלטה = הערכים של היום, גם כשהסביבה קבעה אחרים, ובחזרה אליהם כשההחלטה נעלמת).
- **ה-hello של משכפל נושא `lc_snap`**; נרשם ב-`brain_decisions` פעם אחת לכל שינוי; `off` ו-hello בקריאה בלבד אינם רושמים; כלל שנפל = אין שדה.
- מסך הסירוב (`LC_SNAP_WHY`) לא נגעתי בו: שום דבר ממה שהמפעיל רואה לא השתנה.

**בקרה שלילית:** בבסיס אין `snapceil.py` (`snapceil = None`: נבדקת ההתנהגות), אין `lc_snap` בתשובה, ו-`lc_snap_refresh` אינו קיים: הסוכן מחיל את הערך
שבסביבה גם כשהמוח אמר אחרת.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from native import requires_native
from server import db
from server.brain import memory, veto
from test_agent import AGENT, posix
from test_beeps_2067 import BUSYBOX, run_ash

try:                                    # בקרה שלילית: בלי המודול נבדקת ההתנהגות, לא ה-import
    from server.brain import snapceil
except ImportError:                     # pragma: no cover
    snapceil = None

MAC = "aa:bb:cc:00:00:21"
_ASH = requires_native(("busybox", BUSYBOX), posix=True, why="the agent runs under busybox ash")
TODAY = {"fit_mb": 1024, "reserve_mb": 1024}
LCSNAP = f"{posix(AGENT)}/lib/localclone/lcsnap.sh"


@pytest.fixture(autouse=True)
def _forget():
    veto.forget()
    if snapceil is not None:
        snapceil.forget()
    yield
    veto.forget()
    if snapceil is not None:
        snapceil.forget()


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "brain.db")


def _need() -> None:
    assert snapceil is not None, "server/brain/snapceil.py is missing: nothing decides the snapshot limits of the local clone"


def rows(conn):
    return memory.decisions(conn, rule="K-SNAP", limit=64)


# --- the brain ------------------------------------------------------------------------------------------------------

def test_a_cloner_and_a_build_machine_get_the_limits_of_today_and_nobody_else_does(conn):
    _need()
    for role in ("cloner", "build"):
        assert snapceil.judge(role) == TODAY
        assert snapceil.decide(conn, MAC, role) == TODAY
    for role in ("deploy", "student", "", None, 1, ["cloner"]):
        assert snapceil.judge(role) is None, role
        assert snapceil.decide(conn, MAC, role) is None, role


@_ASH
def test_the_brain_and_the_agent_agree_on_the_values_of_today(tmp_path):
    """What the agent holds when nobody decides is exactly what the brain decides: one without the other cannot move."""
    _need()
    run = tmp_path / "run"; run.mkdir()
    out = run_ash(f'export RUN_DIR={posix(run)!r}; . {LCSNAP}; echo "$LC_SNAP_FIT_MB $LC_SNAP_RESERVE_MB"', timeout=30)
    assert out.split() == [str(TODAY["fit_mb"]), str(TODAY["reserve_mb"])], out


def test_the_decision_is_recorded_once_and_again_only_when_it_changes(conn, monkeypatch):
    _need()
    for _ in range(4):
        snapceil.decide(conn, MAC, "cloner")
    (row,) = rows(conn)
    assert (row["point"], row["action"], row["verdict"], row["mode"]) == ("L2", "SNAP_LIMITS", "SET", "shadow")
    assert (row["entity_kind"], row["entity_key"]) == ("machine", MAC)
    assert row["evidence"] == ["fit_mb=1024", "reserve_mb=1024"], row["evidence"]
    monkeypatch.setattr(snapceil, "FIT_MB", 512)
    assert snapceil.decide(conn, MAC, "cloner")["fit_mb"] == 512
    assert [r["evidence"][0] for r in rows(conn)] == ["fit_mb=512", "fit_mb=1024"]


def test_off_and_a_read_only_hello_decide_and_do_not_record(conn):
    _need()
    assert snapceil.decide(conn, MAC, "cloner", record=False) == TODAY
    assert rows(conn) == []
    from server.db import set_setting
    set_setting(conn, veto.SETTING, "off")
    assert snapceil.decide(conn, MAC, "cloner") == TODAY
    assert rows(conn) == []


def test_a_rule_that_raised_is_no_field_and_one_undecided_row(conn, monkeypatch):
    _need()
    def boom(_role):
        raise RuntimeError("the rule fell")
    monkeypatch.setattr(snapceil, "judge", boom)
    for _ in range(3):
        assert snapceil.decide(conn, MAC, "cloner") is None
    (row,) = rows(conn)
    assert row["verdict"] == "UNDECIDED" and "RuntimeError" in row["reason"], row


# --- the hello answer --------------------------------------------------------------------------------------------------

pytest.importorskip("fastapi")
from test_nic_live_3277 import _hello  # noqa: E402
from test_server_room import room_server  # noqa: E402,F401 -- fixture


def test_a_cloners_hello_answer_carries_the_limits(room_server):
    out = _hello(room_server["anon"], ["S1"])
    assert out["lc_snap"] == TODAY, out.get("lc_snap")
    again = _hello(room_server["anon"], ["S1"])
    assert again["lc_snap"] == TODAY
    assert [r["verdict"] for r in rows(room_server["ctx"].conn)] == ["SET"], "one row per change, not one per hello"


# --- the agent ---------------------------------------------------------------------------------------------------------

def _refresh(tmp_path: Path, answer: object, env: str = "") -> list[str]:
    """What the agent holds after `lc_snap_refresh` against this answer: fit reserve. ``answer``: a dict (written as json), a str (written as is), or None (no file)."""
    run = tmp_path / "run"; run.mkdir(parents=True, exist_ok=True)
    if answer is not None:
        (run / "response.json").write_text(answer if isinstance(answer, str) else json.dumps(answer), newline="\n")
    script = f'export RUN_DIR={posix(run)!r}; {env} . {LCSNAP}; lc_snap_refresh; echo "$LC_SNAP_FIT_MB $LC_SNAP_RESERVE_MB"'
    return run_ash(script, timeout=30).split()


@_ASH
def test_the_agent_applies_what_the_brain_said(tmp_path):
    assert _refresh(tmp_path, {"lc_snap": {"fit_mb": 512, "reserve_mb": 2048}}) == ["512", "2048"]


@_ASH
def test_a_missing_answer_or_field_is_the_values_of_today(tmp_path):
    assert _refresh(tmp_path / "a", None) == ["1024", "1024"]                                   # no response.json yet
    assert _refresh(tmp_path / "b", {"schema": 1}) == ["1024", "1024"]                          # an old server
    assert _refresh(tmp_path / "c", "{not json") == ["1024", "1024"]                            # an answer cut in the middle
    assert _refresh(tmp_path / "d", {"lc_snap": {"fit_mb": 64}}) == ["64", "1024"]              # one of two: the other stays


@_ASH
@pytest.mark.parametrize("bad", [0, -1, 65537, 1.5, "10", True, None, [], {}, 1e9])
def test_a_value_that_is_not_a_whole_number_of_mb_in_range_is_no_decision(tmp_path, bad):
    got = _refresh(tmp_path, {"lc_snap": {"fit_mb": bad, "reserve_mb": bad}})
    assert got == ["1024", "1024"], (bad, got)


@_ASH
@pytest.mark.parametrize("not_an_object", ["slow", 7, [1024, 1024], None, True])
def test_limits_that_are_not_an_object_are_no_decision(tmp_path, not_an_object):
    assert _refresh(tmp_path, {"lc_snap": not_an_object}) == ["1024", "1024"]


@_ASH
def test_the_environment_is_the_value_of_today_and_the_brain_wins_over_it(tmp_path):
    env = "LC_SNAP_FIT_MB=32; LC_SNAP_RESERVE_MB=100;"
    assert _refresh(tmp_path / "a", None, env) == ["32", "100"]
    assert _refresh(tmp_path / "b", {"lc_snap": {"fit_mb": 40, "reserve_mb": 41}}, env) == ["40", "41"]


@_ASH
def test_a_decision_that_goes_away_returns_to_the_values_of_today(tmp_path):
    """In ONE process: the brain said 512, then the answer has nothing -- the 512 does not outlive the decision."""
    run = tmp_path / "run"; run.mkdir()
    answer = run / "response.json"
    answer.write_text(json.dumps({"lc_snap": {"fit_mb": 512, "reserve_mb": 2048}}), newline="\n")
    out = run_ash(f'export RUN_DIR={posix(run)!r}; . {LCSNAP}; lc_snap_refresh; echo "$LC_SNAP_FIT_MB $LC_SNAP_RESERVE_MB"; '
                  f'echo \'{{"schema":1}}\' > {posix(answer)!r}; '
                  'lc_snap_refresh; echo "$LC_SNAP_FIT_MB $LC_SNAP_RESERVE_MB"', timeout=30)
    assert [l.split() for l in out.strip().splitlines()[-2:]] == [["512", "2048"], ["1024", "1024"]], out


# --- the agent shares one namespace: POSIX sh has no locals ---------------------------------------------------------------

AGENT_DIR = Path(__file__).resolve().parents[1] / "agent"
_LC_RUN = AGENT_DIR / "lib" / "localclone" / "localclone.sh"
LCSNAP_FILE = AGENT_DIR / "lib" / "localclone" / "lcsnap.sh"


@_ASH
@pytest.mark.parametrize("answer", [None, {"schema": 1}, {"lc_snap": {"fit_mb": 512, "reserve_mb": 2048}}], ids=["no-answer", "no-field", "decided"])
def test_the_refresh_leaves_the_variables_of_the_engine_that_calls_it_alone(tmp_path, answer):
    """lc_snap_refresh runs from inside lc_run (via lc_snap_shrink), which keeps its run directory in `_lr_r` and its loop target
    in `_lr_t`: the refresh read its two numbers into `_lr_f`/`_lr_r`, so the engine's `$_lr_r/snap` became "-/snap" (or "/snap"),
    its teardown never ran and its `ended`/`stopped` marks went to the wrong place (the engine tests of the public gate, 03/12)."""
    import re
    names = sorted(set(re.findall(r"\b_lr_[a-z0-9_]+", _LC_RUN.read_text(encoding="utf-8"))))
    assert "_lr_r" in names and len(names) > 5, names                        # the engine's own: the test reads them from the file
    run = tmp_path / "run"; run.mkdir()
    if answer is not None:
        (run / "response.json").write_text(json.dumps(answer), newline="\n")
    keep = " ".join(f"{n}=keep-{n}" for n in names)
    check = "; ".join(f'[ "${n}" = keep-{n} ] || echo "CLOBBERED {n}=${n}"' for n in names)
    out = run_ash(f'export RUN_DIR={posix(run)!r}; . {LCSNAP}; {keep}; lc_snap_refresh; {check}; echo end', timeout=30)
    assert out.strip() == "end", out


def test_no_name_the_refresh_assigns_is_used_anywhere_else_in_the_agent():
    """The general form of the one above, for a name no engine variable list names today: the refresh's private names are its own."""
    import re
    text = LCSNAP_FILE.read_text(encoding="utf-8")
    body = re.search(r"^lc_snap_refresh\(\) \{.*?^\}\n", text, re.S | re.M).group(0)
    names = set(re.findall(r"(?<![\w$])(_[a-z0-9_]+)=", body)) | set(re.findall(r"\bread -r ((?:_\w+ ?)+)", body)[0].split())
    names |= set(re.findall(r"\$\{(_[a-z0-9_]+):=", body))   # the jq-skip cache (_lsr_df/_lsr_dr) is assigned by ${x:=...}, which `x=` does not see
    assert len(names) >= 6, names                                              # the refresh's own: read from its body
    rest = text.replace(body, "")
    for path in sorted(AGENT_DIR.rglob("*.sh")):
        src = rest if path == LCSNAP_FILE else path.read_text(encoding="utf-8")
        clash = sorted(n for n in names if re.search(rf"(?<![\w]){n}(?![\w])", src))
        assert not clash, f"{path.name} uses a variable of lc_snap_refresh: {clash}"
