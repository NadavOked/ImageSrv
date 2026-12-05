"""#4427 (הכרעת נדב 01/12): `agent/lib/hw/netcapprobe.sh` -- המקלט של בדיקת הקיבולת של 10 שניות, במשכפל הממתין.

רץ על ה-sh האמיתי, ו-`curl` הוא פונקציה מזויפת (לא רשת): מה שנבדק הוא מה שהסוכן **עושה** עם ההצעה שבתשובת ה-hello, ומה הוא שולח.
הצד של השרת (הצעה, שידור, שיפוט, הוכחה ב-learn) נבדק ב-`test_netprobe_4427.py`.

מה נבדק:
- **רק מה שהוצע**: בלי `net_probe` בתשובה, עם טוקן לא חוקי או משך מעל התקרה של הסוכן -- `curl` לא נקרא.
- **רק כשהמשכפל ממתין** (כמו `cable_live_check`): בלי סבב פתוח, בלי משימה, ורק משכפל.
- **פעם אחת לכל טוקן**, ולא יותר מניסיון אחד ב-`NETCAP_PROBE_GAP` שניות של uptime גם כשהדיווח לא הגיע.
- **הסוכן אינו שופט ואינו ממציא**: הוא שולח את מה ש-curl מדד (בייטים, מילי-שניות) ואת ה-`rc` שלו כמו שהם -- curl שנפל עם בייטים נשלח
  עם ה-rc שלו, וקריאה שלא החזירה כלום נשלחת כ-0 בייטים. ההכרעה אם זו מדידה היא של השרת.
- דיווח שלא הגיע לשרת נרשם ביומן בשמו ואינו מפיל את הלולאה.

**בקרה שלילית:** `agent/lib/hw/netcapprobe.sh` מוחלף בפונקציה ריקה -- כל הטסטים שמצפים לקריאה ל-curl נופלים.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import sizelimit
from native import requires_native
from test_agent import AGENT, BASH, fake_machine, posix, sh  # noqa: F401

pytestmark = requires_native(("bash", BASH))

TOKEN = "0123456789abcdef"
OTHER_TOKEN = "0123456789abcdef0123456789abcdef"   # fake, allowlisted in .gitleaks.toml
MAC = "b4:2e:99:07:1a:c4"
# The probe is the one call with `-w %{size_download}`: since #3126 the report's POST also carries a `-w`.
CURL = r'''
curl() {
    case " $* " in
        *" -w %{size_download} "*) printf '%s\n' "$*" >> "$CALLS"; printf '%s' "$CURL_OUT"; return "${CURL_RC:-0}" ;;
    esac
    for _a in "$@"; do case "$_a" in @*) cat "${_a#@}" >> "$POSTS"; echo >> "$POSTS" ;; esac; done
    [ "${POST_RC:-0}" = 0 ] && echo '{"ok":true,"verdict":"MEASURED"}'
    return "${POST_RC:-0}"
}
'''


def _answer(run: Path, net_probe: object = "default", **extra) -> None:
    body: dict = {"schema": 1, **extra}
    if net_probe == "default":
        net_probe = {"seconds": 10, "token": TOKEN}
    if net_probe is not None:
        body["net_probe"] = net_probe
    (run / "response.json").write_text(json.dumps(body), encoding="utf-8")


def _room(fake_machine, extra: str = "", uptime: int = 5000) -> str:
    sysroot, run = fake_machine["sysroot"], fake_machine["run"]
    (run / "uptime").write_text(f"{uptime}.00 100.00\n")
    return (f"export SYSROOT={posix(sysroot)!r} RUN_DIR={posix(run)!r} IFACE=eth0 MAC={MAC} SERVER=https://srv "
            f"RESP={posix(run)}/response.json LOG_FILE={posix(run)}/agent.log UPTIME_FILE={posix(run)}/uptime "
            f"CALLS={posix(run)}/calls POSTS={posix(run)}/posts D_ROLE=cloner D_SESSION_STATE=none D_TASK=null "
            f"CURL_OUT='1250000000 10.003' {extra}; "
            f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/hw/netcache.sh; . {posix(AGENT)}/lib/hw/netcapprobe.sh; "
            + CURL)


def _calls(fake_machine) -> list[str]:
    path = fake_machine["run"] / "calls"
    return path.read_text().splitlines() if path.exists() else []


def _posts(fake_machine) -> list[dict]:
    path = fake_machine["run"] / "posts"
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def test_the_wall_and_the_wiring():
    assert sizelimit.count_lines(AGENT / "lib" / "hw" / "netcapprobe.sh") <= 100
    assert sizelimit.count_lines(AGENT / "imagesrv-agent") <= 300
    agent = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    assert '. "$LIB_DIR/netcapprobe.sh"' in agent and "netcap_probe_check" in agent
    # only the cloner's idle branch (wait_poll) runs it
    idle = agent.split("wait_poll)")[1].split(";;")[0]
    assert "netcap_probe_check" in idle and agent.count("netcap_probe_check") == 1


def test_an_idle_cloner_with_an_offer_measures_and_reports_what_curl_said(fake_machine):
    _answer(fake_machine["run"])
    sh(_room(fake_machine) + "netcap_probe_check")
    (call,) = _calls(fake_machine)
    assert f"mac={MAC}&token={TOKEN}" in call and "https://srv/api/v1/agent/netprobe" in call and "--max-time 12" in call
    assert "-o /dev/null" in call and "-w %{size_download} %{time_total}" in call          # nothing is written to a disk
    assert _posts(fake_machine) == [{"mac": MAC, "token": TOKEN, "bytes": 1250000000, "elapsed_ms": 10003, "rc": 0}]


def test_a_curl_that_died_is_reported_with_its_rc_and_its_bytes_not_as_a_number_the_agent_made_up(fake_machine):
    _answer(fake_machine["run"])
    sh(_room(fake_machine, "CURL_OUT='400000000 12.000' CURL_RC=28") + "netcap_probe_check")
    assert _posts(fake_machine) == [{"mac": MAC, "token": TOKEN, "bytes": 400000000, "elapsed_ms": 12000, "rc": 28}]


def test_a_curl_that_printed_nothing_is_zero_bytes_with_its_rc(fake_machine):
    _answer(fake_machine["run"])
    sh(_room(fake_machine, "CURL_OUT= CURL_RC=7") + "netcap_probe_check")
    assert _posts(fake_machine) == [{"mac": MAC, "token": TOKEN, "bytes": 0, "elapsed_ms": 0, "rc": 7}]


@pytest.mark.parametrize("net_probe", [
    None,                                                       # no offer in the answer (the brain said nothing)
    {"seconds": 10},                                            # no token
    {"seconds": 10, "token": "NOT-HEX!"}, {"seconds": 10, "token": ""},
    {"token": TOKEN}, {"seconds": "ten", "token": TOKEN}, {"seconds": 0, "token": TOKEN},
    {"seconds": 99, "token": TOKEN},                            # over the agent's own ceiling: never streams longer than it allows
], ids=["none", "no-token", "bad-token", "empty-token", "no-seconds", "words", "zero", "too-long"])
def test_nothing_that_was_not_offered_validly_runs(fake_machine, net_probe):
    _answer(fake_machine["run"], net_probe)
    sh(_room(fake_machine) + "netcap_probe_check")
    assert _calls(fake_machine) == [] and _posts(fake_machine) == []


def test_no_answer_file_at_all_runs_nothing(fake_machine):
    sh(_room(fake_machine) + "netcap_probe_check")
    assert _calls(fake_machine) == []


@pytest.mark.parametrize("extra", ["D_ROLE=build", "D_SESSION_STATE=open", "D_TASK='{\"x\":1}'"],
                         ids=["not-a-cloner", "round-open", "task"])
def test_only_a_waiting_cloner_measures(fake_machine, extra):
    _answer(fake_machine["run"])
    sh(_room(fake_machine, extra) + "netcap_probe_check")
    assert _calls(fake_machine) == []


def test_one_probe_per_token_even_when_the_hello_repeats_it(fake_machine):
    _answer(fake_machine["run"])
    sh(_room(fake_machine) + "netcap_probe_check; netcap_probe_check; netcap_probe_check")
    assert len(_calls(fake_machine)) == 1 and len(_posts(fake_machine)) == 1


def test_a_new_token_waits_for_the_gap_and_then_runs(fake_machine):
    run = fake_machine["run"]
    _answer(run)
    sh(_room(fake_machine) + "netcap_probe_check")
    _answer(run, {"seconds": 10, "token": OTHER_TOKEN})
    sh(_room(fake_machine) + "netcap_probe_check")
    assert len(_calls(fake_machine)) == 1                       # 0 s of uptime later: the gap has not passed
    sh(_room(fake_machine, uptime=5301) + "netcap_probe_check")
    assert [p["token"] for p in _posts(fake_machine)] == [TOKEN, OTHER_TOKEN]


def test_a_report_that_did_not_arrive_is_logged_by_name_and_does_not_fail_the_loop(fake_machine):
    _answer(fake_machine["run"])
    out = sh(_room(fake_machine, "POST_RC=22") + "netcap_probe_check; echo loop-rc=$?")
    log = (fake_machine["run"] / "agent.log").read_text(encoding="utf-8")
    assert "did not reach the server" in log and "loop-rc=0" in out
    assert len(_calls(fake_machine)) == 1
