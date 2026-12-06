"""#2231 -- רשומות האתחול (Boot####) בשרת: מה נשמר מה-hello, ה-API שקורא אותו, והערוץ לסוכן.

הסוכן מדווח ב-hello `boot_entries` (כל הרשומות, ולכל אחת `dead`); הקונסולה קוראת
`GET /machines/{mac}/boot-entries` ומבקשת `POST …/clean` עם מספרים; הבקשה נוסעת בתשובת ה-hello
(`boot_clean`) עד שהתוצאה חוזרת (`boot_clean_done`). נבדק: מה שאינו מת לפי הדיווח לא נרשם לעולם, בקשה
נמסרת רק למכונה שלה ונסגרת רק בתוצאה של **אותו id**, ושדה פגום לא דורס דיווח תקין.
"""

from __future__ import annotations

import pytest
from conftest import hello_body

pytest.importorskip("fastapi")

pytestmark = pytest.mark.usefixtures("classrooms_on")

from test_machine_reboot import BUILD, CLONER, STATION, journal, server  # noqa: E402,F401 -- fixture

PXE = {"num": "0001", "label": "UEFI PXEv4", "active": True, "kind": "network", "partuuid": None, "dead": False}
WIN = {"num": "0000", "label": "Windows Boot Manager", "active": True, "kind": "disk", "partuuid": "3a7f", "dead": False}
UBUNTU = {"num": "0003", "label": "ubuntu", "active": True, "kind": "disk", "partuuid": "1111", "dead": True}
OLDWIN = {"num": "0004", "label": "Windows Boot Manager", "active": True, "kind": "disk", "partuuid": "6666", "dead": True}
UNSURE = {"num": "0005", "label": "x", "active": False, "kind": "disk", "partuuid": "7777", "dead": None}


def report(*entries, state="ok", order=("0001", "0000")) -> dict:
    return {"state": state, "order": list(order), "entries": list(entries)}


def say(server, mac, boot_entries=None, done=None, who="anon") -> dict:
    body = hello_body(mac)
    if boot_entries is not None:
        body["boot_entries"] = boot_entries
    if done is not None:
        body["boot_clean_done"] = done
    response = server[who].post("/api/v1/agent/hello", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def get(server, mac, who="admin"):
    return server[who].get(f"/api/console/machines/{mac}/boot-entries")


def clean(server, mac, nums, who="admin"):
    return server[who].post(f"/api/console/machines/{mac}/boot-entries/clean", json={"nums": nums})


def stored(server, mac):
    row = server["ctx"].conn.execute("SELECT value FROM settings WHERE key = ?", (f"boot_entries:{mac}",)).fetchone()
    return row[0] if row else None


# --- what is kept and shown -----------------------------------------------------


def test_the_hello_table_is_shown_with_the_dead_ones_listed(server):
    say(server, CLONER, report(PXE, WIN, UBUNTU, OLDWIN))
    got = get(server, CLONER).json()
    assert got["reported"] and got["state"] == "ok" and got["dead"] == ["0003", "0004"]
    assert [e["num"] for e in got["entries"]] == ["0001", "0000", "0003", "0004"]
    assert got["order"] == ["0001", "0000"] and got["pending"] is None and got["last"] is None
    assert got["supported"] is True and got["busy"] is None


def test_a_machine_that_never_reported_says_so(server):
    got = get(server, BUILD).json()
    assert got["reported"] is False and got["entries"] == [] and got["dead"] == []


def test_an_unknown_mac_leaves_nothing_behind(server):
    say(server, "aa:bb:cc:dd:ee:99", report(PXE, UBUNTU))
    assert server["ctx"].conn.execute("SELECT 1 FROM settings WHERE key LIKE 'boot_entries:%'").fetchone() is None


@pytest.mark.parametrize("bad", ["x", {"state": "ok", "entries": "no"}, {"state": "weird"}, [], 7])
def test_a_malformed_field_does_not_overwrite_a_good_report(server, bad):
    say(server, CLONER, report(PXE, UBUNTU))
    say(server, CLONER, bad)
    assert get(server, CLONER).json()["dead"] == ["0003"]


def test_unknown_liveness_stays_unknown_and_is_never_dead(server):
    say(server, CLONER, report(PXE, UNSURE))
    got = get(server, CLONER).json()
    assert got["entries"][1]["dead"] is None and got["dead"] == []


def test_an_unchecked_report_keeps_its_reason_and_lists_nothing(server):
    say(server, CLONER, {"state": "unchecked", "reason": "efibootmgr -v rc=2"})
    got = get(server, CLONER).json()
    assert got["state"] == "unchecked" and got["reason"] == "efibootmgr -v rc=2" and got["entries"] == []


def test_the_report_is_written_only_when_it_changes(server):
    say(server, CLONER, report(PXE, UBUNTU))
    first = stored(server, CLONER)
    say(server, CLONER, report(PXE, UBUNTU))
    assert first == stored(server, CLONER)               # same table: not even the timestamp moved


# --- the request: only what the last report says is dead ------------------------


def test_a_request_rides_every_hello_of_that_machine_until_the_result_comes_back(server):
    say(server, CLONER, report(PXE, WIN, UBUNTU, OLDWIN))
    response = clean(server, CLONER, ["0003", "0004"])
    assert response.status_code == 200, response.text
    request_id = response.json()["id"]
    assert response.json()["requested"] == 2 and response.json()["ttl_s"] == 300
    assert "boot_clean" not in say(server, BUILD)                                   # not another machine
    first, second = say(server, CLONER), say(server, CLONER)
    assert first["boot_clean"] == second["boot_clean"] == {"id": request_id, "nums": ["0003", "0004"]}
    assert get(server, CLONER).json()["pending"]["id"] == request_id
    assert journal(server, "boot_clean_requested") == [f"{CLONER} Boot0003, Boot0004"]


@pytest.mark.parametrize("nums", [["0000"], ["0001"], ["0009"], ["0003", "0000"], ["0005"]])
def test_a_live_pxe_unknown_or_unsure_entry_is_never_requested(server, nums):
    say(server, CLONER, report(PXE, WIN, UBUNTU, UNSURE))
    response = clean(server, CLONER, nums)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_dead"
    assert "boot_clean" not in say(server, CLONER) and journal(server, "boot_clean_requested") == []


@pytest.mark.parametrize("nums", [[], None, "0003", ["3"], ["zzzz"], [3], ["0003;x"]])
def test_a_malformed_list_is_refused(server, nums):
    say(server, CLONER, report(PXE, UBUNTU))
    assert clean(server, CLONER, nums).status_code == 400
    assert "boot_clean" not in say(server, CLONER)


def test_a_machine_that_did_not_report_cannot_be_asked(server):
    response = clean(server, BUILD, ["0003"])
    assert response.status_code == 409 and response.json()["detail"]["code"] == "not_reported"


def test_an_unchecked_report_cannot_be_asked_either(server):
    say(server, CLONER, {"state": "unchecked", "reason": "x"})
    assert clean(server, CLONER, ["0003"]).status_code == 409


def test_a_second_request_while_one_is_waiting_is_refused(server):
    say(server, CLONER, report(PXE, UBUNTU, OLDWIN))
    assert clean(server, CLONER, ["0003"]).status_code == 200
    again = clean(server, CLONER, ["0004"])
    assert again.status_code == 409 and again.json()["detail"]["code"] == "pending"


def test_only_an_admin_may_read_or_ask(server):
    say(server, CLONER, report(PXE, UBUNTU))
    assert get(server, CLONER, "deploy").status_code == 403
    assert clean(server, CLONER, ["0003"], "deploy").status_code == 403
    assert get(server, CLONER, "anon").status_code == 401
    assert clean(server, CLONER, ["0003"], "anon").status_code == 401
    assert "boot_clean" not in say(server, CLONER)


def test_a_classroom_station_is_v2_and_an_unknown_machine_is_404(server):
    assert clean(server, STATION, ["0003"]).status_code == 403
    assert get(server, "aa:bb:cc:dd:ee:ff").status_code == 404
    assert clean(server, "aa:bb:cc:dd:ee:ff", ["0003"]).status_code == 404


def test_a_machine_with_an_open_task_is_refused_and_the_card_is_told_why(server):
    say(server, BUILD, report(PXE, UBUNTU))
    server["ctx"].conn.execute(
        "INSERT INTO tasks (id, mac, type, disk, image_id, name, state, created_at, updated_at, created_by) "
        "VALUES ('tsk_x', ?, 'capture', 'sda', 'img_x', 'x', 'running', 'now', 'now', 'noc')", (BUILD,))
    server["ctx"].conn.commit()
    assert "משימה" in get(server, BUILD).json()["busy"]
    assert clean(server, BUILD, ["0003"]).status_code == 409


# --- the result ----------------------------------------------------------------


def done(request_id, state="cleaned", deleted=("0003",), revived=(), reason=""):
    return {"id": request_id, "state": state, "deleted": list(deleted), "revived": list(revived), "reason": reason}


def test_the_result_closes_the_request_and_is_kept_once(server):
    say(server, CLONER, report(PXE, WIN, UBUNTU, OLDWIN))
    rid = clean(server, CLONER, ["0003", "0004"]).json()["id"]
    answer = say(server, CLONER, report(PXE, WIN), done(rid, "partial", ["0003"], ["0004"]))
    assert "boot_clean" not in answer                                               # closed in the same hello
    got = get(server, CLONER).json()
    assert got["pending"] is None and got["dead"] == []
    assert got["last"]["id"] == rid and got["last"]["state"] == "partial"
    assert got["last"]["deleted"] == ["0003"] and got["last"]["revived"] == ["0004"]
    say(server, CLONER, report(PXE, WIN), done(rid, "partial", ["0003"], ["0004"]))   # every later hello repeats it
    assert len(journal(server, "boot_clean_done")) == 1
    assert "Boot0003" in journal(server, "boot_clean_done")[0]


def test_a_result_of_another_request_changes_nothing(server):
    say(server, CLONER, report(PXE, UBUNTU))
    rid = clean(server, CLONER, ["0003"]).json()["id"]
    answer = say(server, CLONER, done=done("bc_old"))
    assert answer["boot_clean"]["id"] == rid and get(server, CLONER).json()["last"] is None


@pytest.mark.parametrize("bad", ["x", {"id": 1}, {"id": "../x", "state": "cleaned"}, {"state": "cleaned"}])
def test_a_malformed_result_changes_nothing(server, bad):
    say(server, CLONER, report(PXE, UBUNTU))
    rid = clean(server, CLONER, ["0003"]).json()["id"]
    assert say(server, CLONER, done=bad)["boot_clean"]["id"] == rid


def test_a_result_with_an_unknown_state_does_not_close_the_request(server):
    say(server, CLONER, report(PXE, UBUNTU))
    rid = clean(server, CLONER, ["0003"]).json()["id"]
    assert say(server, CLONER, done=done(rid, "banana"))["boot_clean"]["id"] == rid


def test_a_refused_or_failed_result_is_kept_with_its_reason(server):
    say(server, CLONER, report(PXE, UBUNTU))
    rid = clean(server, CLONER, ["0003"]).json()["id"]
    say(server, CLONER, done=done(rid, "failed", [], [], "efibootmgr -B -b 0003 rc=5"))
    last = get(server, CLONER).json()["last"]
    assert last["state"] == "failed" and "rc=5" in last["reason"] and last["deleted"] == []
    assert clean(server, CLONER, ["0003"]).status_code == 200                       # the operator may ask again


def test_a_request_the_machine_never_answered_expires_and_is_not_delivered(server, monkeypatch):
    from server.agent import bootentries
    say(server, CLONER, report(PXE, UBUNTU))
    assert clean(server, CLONER, ["0003"]).status_code == 200
    monkeypatch.setattr(bootentries, "REQUEST_TTL_SECONDS", -1)
    assert "boot_clean" not in say(server, CLONER)
    assert journal(server, "boot_clean_expired") == [f"{CLONER} Boot0003"]
    assert get(server, CLONER).json()["pending"] is None


def test_the_journal_names_the_machine_and_the_entries_not_the_mac(server):
    say(server, CLONER, report(PXE, UBUNTU))
    rid = clean(server, CLONER, ["0003"]).json()["id"]
    say(server, CLONER, done=done(rid))
    shown = {r["event"]: r["text"] for r in server["admin"].get("/api/console/journal").json()}
    for event in ("boot_clean_requested", "boot_clean_done"):
        assert shown[event].startswith("CLONER-1") and "Boot0003" in shown[event] and CLONER not in shown[event]
