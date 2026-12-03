"""#3039 (נדב 01/12, מוקאפ 4) -- חלון "צעדים ראשונים" / "מה חדש" וההגדרות שהיו חסרות לו.

שני חלקים. (1) שתי ההגדרות החדשות הן הגדרות אמיתיות: `smart_check_enabled` משפיעה על מה
ש-hello מחזיר, ו-`email_alerts_enabled` על מה שנכנס לתור המייל. (2) החלון: מה שהשרת אומר
על ששת המתגים, פעם אחת לכל מנהל ולכל גרסה, ו"מה חדש" מקובץ לכל גרסה.

Negative control: ``server/console/welcome.py`` removed and ``server/agent/hello.py``,
``server/system/email_alerts.py``, ``server/console/api.py``, ``server/console/journal_he.py``,
``server/db.py`` back to the base -> the two settings are refused as unknown, hello still returns the
SMART history with the switch off, mail still queues, and ``/welcome`` is a 404.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("fastapi")

from conftest import hello_body, setup_classroom
from server.agent import hello as hello_mod
from server.console import welcome
from server.db import connect, get_setting
from server.system import email_alerts as ea
from server.system import email_config as ec

ACCOUNT = {"id": "acc_test", "name": "בדיקה", "provider": "custom", "host": "127.0.0.1", "port": 25,
           "security": "none", "auth": "none", "username": "", "from_addr": "imagesrv@college.test",
           "oauth_client_id": "", "oauth_tenant": "organizations"}
RULE = {"id": "r1", "name": "", "enabled": True, "account_id": "acc_test", "categories": list(ec.CATEGORIES),
        "min_severity": "info", "recipients": [{"address": "nadav@college.test", "lang": "he"}]}


@pytest.fixture
def version(monkeypatch, tmp_path):
    """הגרסה שהשרת חושב שהוא, ותיקיית "מה חדש" שלו."""
    import server.core.agent_version as av
    state = {"v": "v0.102.2"}
    monkeypatch.setattr(av, "server_version", lambda: state["v"])
    news = tmp_path / "whatsnew"
    news.mkdir()
    monkeypatch.setattr(welcome, "WHATSNEW_DIR", news)
    state["dir"] = news
    return state


def write_news(state, version_name, doc):
    (state["dir"] / f"v{version_name}.json").write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")


NEWS = {"title": "x", "sections": [
    {"title": "סבב לפי חתיכות", "text": "ברירת המחדל.", "items": [
        {"label": "אזהרת קישור נמוך לפני סבב", "text": "מזהירה.", "setting": "smart_check_enabled"},
        {"label": "סטי דיסקים", "text": "טקסט בלבד, ההגדרה אינה מתג.", "setting": "no_such_switch"},
        {"label": "שורה בלי הגדרה", "text": "רק טקסט."}]}]}


# --- (1) ההגדרות עצמן ---------------------------------------------------------------


def test_the_two_new_settings_default_on_and_are_writable_switches(server):
    admin = server["admin"]
    values = admin.get("/api/console/settings").json()
    assert values["smart_check_enabled"] == "true" and values["email_alerts_enabled"] == "true"
    for key in ("smart_check_enabled", "email_alerts_enabled"):
        assert admin.post("/api/console/settings", json={key: "false"}).status_code == 200
        assert admin.get("/api/console/settings").json()[key] == "false"
        assert admin.post("/api/console/settings", json={key: "maybe"}).status_code == 400
    rows = server["ctx"].conn.execute(
        "SELECT user, detail FROM journal WHERE event = 'setting_change'").fetchall()
    assert ("noc", "smart_check_enabled=false") in [(r["user"], r["detail"]) for r in rows]


def test_a_deploy_user_cannot_write_them(server):
    assert server["deploy"].post("/api/console/settings", json={"smart_check_enabled": "false"}).status_code == 403


def test_smart_off_empties_the_history_comparison_and_says_so(server, monkeypatch):
    ids = setup_classroom(server)
    monkeypatch.setattr(hello_mod.smart_history, "learned_for", lambda conn, disks: [{"serial": "S1", "reason": "x"}])
    monkeypatch.setattr(hello_mod.smart_history, "rose_for", lambda conn, disks: [{"serial": "S1", "rose": {"5": 3}}])

    def ask():
        return server["anon"].post("/api/v1/agent/hello", json=hello_body(ids["mac1"])).json()

    on = ask()
    assert on["smart_learned"] and on["smart_rose"] and "smart_check" not in on["ui"]
    assert server["admin"].post("/api/console/settings", json={"smart_check_enabled": "false"}).status_code == 200
    off = ask()
    assert off["smart_learned"] == [] and off["smart_rose"] == [] and off["ui"]["smart_check"] is False


def test_mail_off_queues_nothing_even_with_an_account_and_a_rule(tmp_path):
    conn = connect(tmp_path / "imagesrv.db")
    ec.save(conn, {"accounts": [ACCOUNT], "rules": [RULE]})
    assert ea.enqueue(conn, "round_failed", lambda lang: "x") == 1
    conn.execute("UPDATE settings SET value = 'false' WHERE key = 'email_alerts_enabled'")
    conn.commit()
    assert get_setting(conn, "email_alerts_enabled") == "false"
    assert ea.enqueue(conn, "round_failed", lambda lang: "x") == 0


# --- (2) החלון -----------------------------------------------------------------------


def items_of(view):
    return {i["key"]: i for i in view["items"]}


def test_first_steps_lists_the_six_switches_as_the_real_settings(server, version):
    view = server["admin"].get("/api/console/welcome").json()
    assert view["mode"] == "first_steps"
    assert [i["key"] for i in view["items"]] == ["learning", "monitor", "beep", "backup", "mail", "smart"]
    items = items_of(view)
    assert items["learning"]["on"] is False and items["monitor"]["on"] is False      # כבויים כברירת מחדל
    assert items["beep"]["on"] is True and items["smart"]["on"] is True and items["backup"]["on"] is True
    assert {i["how"] for i in view["items"]} == {"settings:learning_enabled", "monitor", "settings:cloner_beep",
                                                  "backup", "settings:email_alerts_enabled",
                                                  "settings:smart_check_enabled"}


def test_the_mail_switch_is_disabled_with_a_reason_until_there_is_an_account(server, version):
    admin = server["admin"]
    mail = items_of(admin.get("/api/console/welcome").json())["mail"]
    assert mail["disabled"] is True and mail["on"] is False and "חשבון שליחה" in mail["disabled_he"]
    ec.save(server["ctx"].conn, {"accounts": [ACCOUNT], "rules": []})
    mail = items_of(admin.get("/api/console/welcome").json())["mail"]
    assert "disabled" not in mail and mail["on"] is True
    admin.post("/api/console/settings", json={"email_alerts_enabled": "false"})
    assert items_of(admin.get("/api/console/welcome").json())["mail"]["on"] is False


def test_each_switch_reads_the_setting_it_writes(server, version):
    admin = server["admin"]
    admin.post("/api/console/settings", json={"learning_enabled": "true", "cloner_beep": "false",
                                              "smart_check_enabled": "false"})
    admin.post("/api/console/backup-policy", json={"enabled": False})
    items = items_of(admin.get("/api/console/welcome").json())
    assert (items["learning"]["on"], items["beep"]["on"], items["smart"]["on"], items["backup"]["on"]) == (
        True, False, False, False)


def test_once_per_admin_and_version_and_reopening_from_help(server, version):
    admin = server["admin"]
    assert admin.get("/api/console/welcome").json()["mode"] == "first_steps"
    assert admin.post("/api/console/welcome/seen", json={"mode": "first_steps"}).status_code == 200
    assert admin.get("/api/console/welcome").json()["mode"] is None            # נסגר, לא חוזר
    reopened = admin.get("/api/console/welcome", params={"mode": "first_steps"}).json()
    assert reopened["mode"] == "first_steps" and reopened["reopened"] is True and len(reopened["items"]) == 6
    assert admin.get("/api/console/welcome", params={"mode": "nope"}).status_code == 400
    assert admin.post("/api/console/welcome/seen", json={"mode": "nope"}).status_code == 400
    # מנהל אחר עדיין לא ראה
    conn = server["ctx"].conn
    assert get_setting(conn, "welcome_first_steps:noc") == "0.102.2"
    assert get_setting(conn, "welcome_first_steps:other") is None


def test_a_deploy_user_gets_no_window(server, version):
    assert server["deploy"].get("/api/console/welcome").status_code == 403


def test_whats_new_comes_from_the_versions_file_and_only_once(server, version):
    admin = server["admin"]
    admin.post("/api/console/welcome/seen", json={"mode": "first_steps"})
    assert admin.get("/api/console/welcome").json()["mode"] is None            # אין קובץ לגרסה = אין חלון
    version["v"] = "v0.102.3"                                                  # עדכון: גרסה חדשה עם קובץ משלה
    assert admin.get("/api/console/welcome").json()["mode"] is None            # עוד אין לה קובץ
    write_news(version, "0.102.3", NEWS)
    view = admin.get("/api/console/welcome").json()
    assert view["mode"] == "whats_new" and view["version"] == "0.102.3" and view["whatsnew_available"] is True
    items = view["whatsnew"]["sections"][0]["items"]
    assert items[0]["setting"] == "smart_check_enabled" and items[0]["on"] is True
    assert "setting" not in items[1], "a name that is not a real switch is text, not a switch that writes nowhere"
    assert "setting" not in items[2]
    admin.post("/api/console/welcome/seen", json={"mode": "whats_new"})
    assert admin.get("/api/console/welcome").json()["mode"] is None
    version["v"] = "v0.102.4"                                                  # גרסה חדשה, קובץ חדש = חלון חדש
    write_news(version, "0.102.4", NEWS)
    assert admin.get("/api/console/welcome").json()["mode"] == "whats_new"


def test_a_new_admin_sees_first_steps_not_whats_new_for_the_same_version(server, version):
    write_news(version, "0.102.2", NEWS)
    admin = server["admin"]
    assert admin.get("/api/console/welcome").json()["mode"] == "first_steps"
    admin.post("/api/console/welcome/seen", json={"mode": "first_steps"})
    assert admin.get("/api/console/welcome").json()["mode"] is None


def test_a_broken_or_empty_whats_new_file_is_no_window(version, caplog):
    (version["dir"] / "v1.0.0.json").write_text("{not json", encoding="utf-8")
    assert welcome.whatsnew("v1.0.0") is None
    write_news(version, "1.0.1", {"sections": []})
    assert welcome.whatsnew("1.0.1") is None
    assert welcome.whatsnew(None) is None and welcome.whatsnew("not-a-version") is None
    assert "unreadable" in caplog.text


def test_reopening_whats_new_without_a_file_is_a_404(server, version):
    assert server["admin"].get("/api/console/welcome", params={"mode": "whats_new"}).status_code == 404
