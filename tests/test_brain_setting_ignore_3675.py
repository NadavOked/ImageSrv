"""#3675, part 4: "התעלם" -- the user answers a suggestion of the brain with "no" (mockup m3675, window 2: "התעלם סוגר את ההצעה עד
שהראיה תשתנה. שני המקרים נרשמים").

`POST /api/console/settings/suggestions/{id}/ignore` (admin) closes the open ``SETTING_SUGGEST`` (``matched=0``: not adopted) and writes
one ``SETTING_IGNORE`` row (enforce, verdict ``IGNORED``) with the value that was refused and **the facts the suggestion stood on**.
`suggest` does not make the same suggestion again while those facts are the same; when the evidence changes it does. The setting is
never written by an ignore. The button in the window "שינוי..." is not here (part 5).

**Negative control (bakara-shlilit):** `server/brain/usersetting.py`, `server/console/api.py` and `server/brain/say.py` back at the base:
the route is a 404/405 and `usersetting.ignore` does not exist, so every test here fails on the answer or the missing function; the
(guard) tests assert what the base also does (a setting is not written by an ignore; a suggestion is made on new evidence).
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import memory, usersetting

MAC_A, MAC_B = "aa:bb:cc:00:00:31", "aa:bb:cc:00:00:32"
HDD1 = {"serial": "HDD1", "model": "WD Blue", "rotational": 1}
HDD2 = {"serial": "HDD2", "model": "WD Blue", "rotational": 1}
URL = "/api/console/settings"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def inventory(conn, mac, disks) -> None:
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)", (mac, json.dumps(disks)))
    conn.commit()


def rows(conn, action, key="hdd_support"):
    return [d for d in memory.decisions(conn, rule="B3675", limit=100) if d["action"] == action and d["entity_key"] == key]


def test_ignoring_a_suggestion_closes_it_and_records_who_what_and_on_which_facts(conn):
    inventory(conn, MAC_A, [HDD1])
    sid = usersetting.suggest_hdd(conn)

    assert usersetting.ignore(conn, sid, "noc") == {"key": "hdd_support", "value": "true"}

    [closed] = rows(conn, "SETTING_SUGGEST")
    assert closed["id"] == sid and "התעלם" in closed["outcome"] and closed["matched"] == 0, closed
    [ign] = rows(conn, "SETTING_IGNORE")
    assert (ign["mode"], ign["verdict"], ign["entity_kind"], ign["rule"]) == ("enforce", "IGNORED", "settings", "B3675"), ign
    ev = usersetting._ev(ign)
    assert (ev["key"], ev["suggested"], ev["ignores"], ev["by"]) == ("hdd_support", "true", str(sid), "noc"), ev
    assert {"hdd_drives=1", "machines=1"} <= set(ign["evidence"]), ign["evidence"]     # the facts it stood on travel with the refusal


def test_an_ignore_never_writes_the_setting(conn):
    """(guard) The user said no to a value; nothing about the setting itself changes."""
    inventory(conn, MAC_A, [HDD1])
    was = db.get_setting(conn, "hdd_support")
    usersetting.ignore(conn, usersetting.suggest_hdd(conn), "noc")
    assert db.get_setting(conn, "hdd_support") == was


def test_the_same_evidence_does_not_bring_the_same_suggestion_back(conn):
    inventory(conn, MAC_A, [HDD1])
    usersetting.ignore(conn, usersetting.suggest_hdd(conn), "noc")

    assert usersetting.suggest_hdd(conn) is None                    # the daily round, the next day, nothing changed
    assert usersetting.suggest_hdd(conn) is None
    assert len(rows(conn, "SETTING_SUGGEST")) == 1                  # still the one that was closed


def test_a_change_in_the_evidence_is_suggested_again(conn):
    """The mockup: ignore closes the suggestion "until the evidence changes"."""
    inventory(conn, MAC_A, [HDD1])
    first = usersetting.suggest_hdd(conn)
    usersetting.ignore(conn, first, "noc")

    inventory(conn, MAC_B, [HDD2])                                  # a second machine with a spinning drive: 2 drives, 2 machines

    again = usersetting.suggest_hdd(conn)
    assert again is not None and again != first
    assert {"hdd_drives=2", "machines=2"} <= set(rows(conn, "SETTING_SUGGEST")[0]["evidence"])


def test_another_value_for_the_same_setting_is_not_covered_by_the_ignore(conn):
    """(guard) What was refused is one value on one set of facts, not the setting."""
    sid = usersetting.suggest(conn, "min_free_gb", "40", "הצעה", ("facts=1",))
    usersetting.ignore(conn, sid, "noc")

    assert usersetting.suggest(conn, "min_free_gb", "40", "הצעה", ("facts=1",)) is None
    assert usersetting.suggest(conn, "min_free_gb", "50", "הצעה", ("facts=1",)) is not None


def test_a_suggestion_that_is_not_open_is_not_ignored_and_nothing_is_written(conn):
    inventory(conn, MAC_A, [HDD1])
    sid = usersetting.suggest_hdd(conn)
    assert usersetting.ignore(conn, sid + 1000, "noc") is None       # no such number
    assert usersetting.ignore(conn, sid, "noc") is not None
    assert usersetting.ignore(conn, sid, "noc") is None              # already answered
    assert len(rows(conn, "SETTING_IGNORE")) == 1


def test_the_route_ignores_the_suggestion_and_the_page_stops_offering_it(server):
    conn = server["ctx"].conn
    inventory(conn, MAC_A, [HDD1])
    sid = usersetting.suggest_hdd(conn)
    assert server["admin"].get(URL).json()["brain_suggestions"]["hdd_support"]["id"] == sid

    r = server["admin"].post(f"{URL}/suggestions/{sid}/ignore")

    assert r.status_code == 200 and r.json() == {"ok": True, "key": "hdd_support", "value": "true"}, r.text
    assert server["admin"].get(URL).json()["brain_suggestions"] == {}
    assert server["admin"].get(URL).json()["hdd_support"] == "false"            # (guard) not adopted, not written
    assert usersetting._ev(rows(conn, "SETTING_IGNORE")[0])["by"] == "noc"      # the user of the session, not a body field


def test_the_route_is_a_404_for_a_suggestion_that_is_not_open_and_writes_nothing(server):
    conn = server["ctx"].conn
    r = server["admin"].post(f"{URL}/suggestions/4242/ignore")
    assert r.status_code == 404, r.text
    assert rows(conn, "SETTING_IGNORE") == []


def test_only_an_admin_may_ignore(server):
    conn = server["ctx"].conn
    inventory(conn, MAC_A, [HDD1])
    sid = usersetting.suggest_hdd(conn)
    assert server["deploy"].post(f"{URL}/suggestions/{sid}/ignore").status_code == 403
    assert rows(conn, "SETTING_IGNORE") == [] and rows(conn, "SETTING_SUGGEST")[0]["outcome"] is None   # still open


def test_the_history_line_of_an_ignore_is_in_hebrew(conn):
    inventory(conn, MAC_A, [HDD1])
    usersetting.ignore(conn, usersetting.suggest_hdd(conn), "noc")
    [ign] = rows(conn, "SETTING_IGNORE")
    assert "SETTING_IGNORE" not in ign["line_he"] and "IGNORED" not in ign["line_he"], ign["line_he"]
