"""#4671 (החצי של `client_failed`): השרת נוקב את הדיסק לפי שמו **הנוכחי**, לא לפי השם שהסבב בחר בו.

**נמדד על ברזל, 02/12, סבב #2528:** `client_failed` נקב `sda`, והיה `sdb` שנכשל. הדיסק הזר נכנס כ-`sda`, והמגירה המקורית
(שהסבב בחר בה כ-`sda`) חזרה כ-`sdb`. הסוכן שומר את `dev` לשם שבו היעד נבחר (`drawerback.sh`: `targets/<d>/dev`), והשרת
הדפיס אותו. המפעיל קרא "sda" והחליף דיסק תקין.

כאן `build_progress` ו-`drawer_back_json` האמיתיים בונים את הדיווח, והדיווח הזה (בלי נגיעה) נשלח לשרת האמיתי:
1. הסוכן אומר `node` רק ליעד שהשם הנוכחי שלו שונה מזה שנבחר, ו-`dev` נשאר השם שנבחר.
2. השרת נוקב ב-`node` בשורת הכשל של היומן ובשגיאת החבר; `node` לא תקין (או חסר) = `dev`, כמו סוכן ישן.

**בקרה שלילית:** החזרת `agent/lib/restore/drawerplug.sh` ו-`server/agent/reports.py` לבסיס מפילה את השלושה הראשונים;
השומר של הערך הלא תקין עובר על הבסיס, כי שם `dev` הוא כל מה שהיה.
"""

from __future__ import annotations

import json

import pytest

from agentlib import agent_sources
from native import requires_native
from test_agent import AGENT, BASH, posix, sh

pytest.importorskip("fastapi")

from test_server_api import running_room                    # noqa: E402
from test_server_room import CLONER1                        # noqa: E402

needs_bash = requires_native(("bash", BASH), "jq", why="הדיווח נבנה מקוד הסוכן האמיתי")

REPORT = r'''
export RUN_DIR={run} SYSROOT={run}/sysroot LOG_FILE={run}/agent.log
. {agent}/lib/core/common.sh; {sources}
disk_serial() {{ cat "$SYSROOT/sys/block/$1/serial" 2>/dev/null; }}; disk_port() {{ cat "$SYSROOT/sys/block/$1/port" 2>/dev/null; }}
build_progress {session} {mac}
'''

PIECES = ("sysinfo", "diskinfo", "progress", "failmark", "drawerplug")


def _agent_report(tmp_path, session: str, targets: dict[str, tuple[str | None, str]]) -> dict:
    """הדיווח של `build_progress`. `targets`: שם התיקייה הנוכחי -> (תוכן קובץ `dev`, או None אם אין, שגיאה)."""
    run = tmp_path / "run"
    for name, (dev, error) in targets.items():
        t = run / "targets" / name
        t.mkdir(parents=True, exist_ok=True)
        (t / "bytes.0").write_text("0")
        (t / "total").write_text("1000")
        (t / "state").write_text("failed")
        (t / "error").write_text(error)
        if dev is not None:
            (t / "dev").write_text(dev + "\n")
    (run / "state").write_text("failed")
    out = sh(REPORT.format(run=posix(run), agent=posix(AGENT), sources=agent_sources(*PIECES),
                           session=session, mac=CLONER1))
    return json.loads(out)


def _failure_text(server) -> str:
    journal = server["admin"].get("/api/console/journal").json()
    failures = [row for row in journal if row["event"] == "client_failed"]
    assert len(failures) == 1, failures
    return failures[0]["text"]


def _member_error(server) -> str:
    members = server["admin"].get("/api/console/overview").json()["session"]["members"]
    return next(m for m in members if m["mac"] == CLONER1)["error"]


@needs_bash
def test_the_agent_says_node_only_for_a_drawer_that_came_back_under_another_name(tmp_path):
    report = _agent_report(tmp_path, "ses_1", {
        "sdb": ("sda", "הכונן נעלם"),    # the round chose it as sda; it is sdb now (drawerback.sh renamed the directory)
        "sdc": (None, "שגיאת כתיבה"),    # never renamed: no `dev` file
        "sdd": ("sdd", "שגיאת כתיבה"),   # a `dev` file with its own name
    })
    by = {t["dev"]: t for t in report["targets"]}
    assert set(by) == {"sda", "sdc", "sdd"}, "`dev` is the name the round chose: it must not change"
    assert by["sda"]["node"] == "sdb", by["sda"]
    assert "node" not in by["sdc"] and "node" not in by["sdd"], by


@needs_bash
def test_the_failure_line_names_the_disk_the_agent_reported_not_the_name_the_round_chose(server, tmp_path):
    """#2528: the report is the agent's own, untouched. `sda` is by now another disk's name."""
    wave = running_room(server)
    report = _agent_report(tmp_path, wave, {"sdb": ("sda", "הכונן נעלם מהמערכת (נשלף או נותק)")})
    assert report["targets"][0]["dev"] == "sda"
    assert server["anon"].post("/api/v1/agent/progress", json=report).json()["ok"]
    assert "sdb: הכונן נעלם" in _failure_text(server)
    assert "sda" not in _failure_text(server)
    assert _member_error(server).startswith("sdb: ")


def _failed_report(wave: str, **extra) -> dict:
    return {"session_id": wave, "mac": CLONER1, "state": "failed",
            "targets": [{"dev": "sda", "bytes_written": 1, "bytes_total": 100, "state": "failed",
                         "error": "I/O error", **extra}]}


@pytest.mark.parametrize("node", [None, "", "sdb; rm -rf /", "x" * 33, 7, ["sdb"], "sd b"])
def test_a_node_that_is_not_a_device_name_is_not_read_and_the_line_names_dev(server, node):
    wave = running_room(server)
    extra = {} if node is None else {"node": node}
    assert server["anon"].post("/api/v1/agent/progress", json=_failed_report(wave, **extra)).json()["ok"]
    assert _member_error(server) == "sda: I/O error", _member_error(server)
    assert "sda: I/O error" in _failure_text(server)


def test_a_valid_node_beside_dev_is_the_name_in_the_failure_line(server):
    wave = running_room(server)
    assert server["anon"].post("/api/v1/agent/progress", json=_failed_report(wave, node="nvme1n1")).json()["ok"]
    assert _member_error(server) == "nvme1n1: I/O error", _member_error(server)
