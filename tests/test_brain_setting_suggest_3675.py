"""#3675, part 2: the brain suggests a value of a setting the user decides, and the user's write adopts it.

A suggestion is one ``SETTING_SUGGEST`` row (shadow, entity ``settings`` / the key) with the setting's current value, the suggested one
and the facts it stands on. **It never writes the setting.** Adopting is the ordinary write: `usersetting.record` notes ``adopts=<id>``
in the ``SETTING_CHANGE`` row and closes the suggestion; another value closes it too. The first producer is `suggest_hdd`, daily in
`housekeeping.run`.

**Negative control (bakara-shlilit):** `server/brain/usersetting.py` and `server/system/housekeeping.py` back at the base: the base has no
`suggest` (every test here fails on the missing function) and a write of a setting leaves no ``adopts=``.
"""

from __future__ import annotations

import json

import pytest

from server import db
from server.brain import memory, usersetting
from server.system import housekeeping

MAC_A, MAC_B = "aa:bb:cc:00:00:31", "aa:bb:cc:00:00:32"
HDD = {"serial": "HDD1", "model": "WD Blue", "rotational": 1}
SSD = {"serial": "SSD1", "model": "EVO 870", "rotational": 0}
URL = "/api/console/settings"


@pytest.fixture()
def conn(tmp_path):
    return db.connect(tmp_path / "imagesrv.db")


def inventory(conn, mac, disks) -> None:
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)", (mac, json.dumps(disks)))
    conn.commit()


def suggestions(conn, key=None) -> list[dict]:
    rows = [d for d in memory.decisions(conn, rule="B3675", limit=100) if d["action"] == "SETTING_SUGGEST"]
    return [d for d in rows if key is None or d["entity_key"] == key]


# --- 1. a suggestion is a row, and nothing else -------------------------------------------------------------------

def test_a_suggestion_is_a_shadow_row_with_the_current_and_the_suggested_value(conn):
    row = usersetting.suggest(conn, "min_free_gb", "40", "הצעה", ("facts=1",))
    [got] = suggestions(conn, "min_free_gb")
    assert got["id"] == row and (got["mode"], got["verdict"], got["entity_kind"]) == ("shadow", "SUGGEST", "settings")
    ev = usersetting._ev(got)
    assert (ev["current"], ev["suggested"], ev["facts"]) == ("default", "40", "1") and got["outcome"] is None


def test_a_suggestion_never_writes_the_setting(conn):
    was = db.get_setting(conn, "min_free_gb")
    usersetting.suggest(conn, "min_free_gb", "40", "הצעה")
    assert db.get_setting(conn, "min_free_gb") == was


def test_the_same_open_suggestion_is_the_same_row(conn):
    first = usersetting.suggest(conn, "min_free_gb", "40", "הצעה")
    assert usersetting.suggest(conn, "min_free_gb", "40", "הצעה") == first
    assert len(suggestions(conn)) == 1
    assert usersetting.suggest(conn, "min_free_gb", "50", "הצעה אחרת") != first          # another value is another suggestion


def test_a_value_the_setting_already_has_is_not_suggested(conn):
    db.set_setting(conn, "min_free_gb", "40")
    assert usersetting.suggest(conn, "min_free_gb", "40", "הצעה") is None and suggestions(conn) == []


def test_a_key_that_is_not_the_users_decision_is_not_suggested(conn):
    assert usersetting.suggest(conn, "cloner_beep", "false", "הצעה") is None and suggestions(conn) == []


# --- 2. the HDD producer ------------------------------------------------------------------------------------------

def test_rotational_drives_with_the_switch_off_suggest_turning_it_on_with_the_count(conn):
    inventory(conn, MAC_A, [HDD, SSD])
    inventory(conn, MAC_B, [{**HDD, "serial": "HDD2"}])
    row = usersetting.suggest_hdd(conn)
    [got] = suggestions(conn, "hdd_support")
    ev = usersetting._ev(got)
    assert got["id"] == row and (ev["current"], ev["suggested"], ev["hdd_drives"], ev["machines"]) == ("false", "true", "2", "2")
    assert "2 דיסקים מסתובבים ב-2 מכונות" in got["reason"]


@pytest.mark.parametrize("disks", [[SSD], [{**HDD, "rotational": None}], []])
def test_no_rotational_drive_that_was_read_is_no_suggestion(conn, disks):
    inventory(conn, MAC_A, disks)
    assert usersetting.suggest_hdd(conn) is None and suggestions(conn) == []


def test_an_empty_inventory_is_no_suggestion_not_a_claim_about_drives(conn):
    assert usersetting.suggest_hdd(conn) is None and suggestions(conn) == []


def test_with_the_switch_on_there_is_nothing_to_suggest(conn):
    db.set_setting(conn, "hdd_support", "true")
    inventory(conn, MAC_A, [HDD])
    assert usersetting.suggest_hdd(conn) is None


def test_the_daily_round_runs_the_producer_and_a_failure_does_not_fail_the_round(conn, tmp_path, monkeypatch):
    inventory(conn, MAC_A, [HDD])
    housekeeping.run(conn, lambda: [tmp_path])
    assert len(suggestions(conn, "hdd_support")) == 1
    monkeypatch.setattr(usersetting, "suggest_all", lambda c: 1 / 0)
    assert housekeeping.run(conn, lambda: [tmp_path])["tables"] is not None                # the round went on


# --- 3. adopting is the ordinary write ----------------------------------------------------------------------------

def _changes(conn, key):
    return [d for d in memory.decisions(conn, rule="B3675", limit=100) if d["action"] == "SETTING_CHANGE" and d["entity_key"] == key]


def test_writing_the_suggested_value_adopts_it_and_closes_the_suggestion(server):
    conn = server["ctx"].conn
    inventory(conn, MAC_A, [HDD])
    sid = usersetting.suggest_hdd(conn)
    assert server["admin"].post(URL, json={"hdd_support": "true"}).status_code == 200
    [change] = _changes(conn, "hdd_support")
    assert usersetting._ev(change)["adopts"] == str(sid) and "אימץ את הצעת המוח" in change["reason"]
    [closed] = suggestions(conn, "hdd_support")
    assert closed["outcome"] and "אימץ" in closed["outcome"] and closed["matched"] == 1


def test_writing_another_value_closes_the_suggestion_without_adopting_it(server):
    conn = server["ctx"].conn
    usersetting.suggest(conn, "min_free_gb", "40", "הצעה")
    assert server["admin"].post(URL, json={"min_free_gb": "35"}).status_code == 200
    [change] = _changes(conn, "min_free_gb")
    assert "adopts" not in usersetting._ev(change)
    [closed] = suggestions(conn, "min_free_gb")
    assert "בחר ערך אחר: 35" in closed["outcome"] and closed["matched"] == 0


def test_a_write_with_no_suggestion_is_as_it_was(server):
    assert server["admin"].post(URL, json={"min_free_gb": "35"}).status_code == 200
    [change] = _changes(server["ctx"].conn, "min_free_gb")
    assert "adopts" not in usersetting._ev(change) and "אימץ" not in change["reason"]
