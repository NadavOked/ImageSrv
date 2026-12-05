"""#3676 (group (ב) of #3653), S52: a change of `intersite_rate_cap_mbps` -- the cap on a transfer between servers, the user's
setting -- is a row in `brain_decisions`, the same channel as the settings of #3675 (`usersetting.record`), under rule `B3676`.

The value, the default (0, unlimited) and the pacing (`transfer_cap`) are not touched: the row is a fact about the user's choice.

**Negative control (bakara-shlilit):** `server/brain/usersetting.py` and `server/brain/catalog.toml` back at the base: the key is not
one of `KEYS`, so the setting is stored and the history has no row (the behavioural tests fail on the empty `[row]`), and the catalog
test fails on `B3676`. The (guard) tests assert what the base also does: the value is stored, and a refused write records nothing.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.brain import memory

URL = "/api/console/settings"
KEY = "intersite_rate_cap_mbps"
REPO = Path(__file__).resolve().parent.parent


def _rows(server):
    return [d for d in memory.decisions(server["ctx"].conn, rule="B3676", limit=50) if d["action"] == "SETTING_CHANGE"]


def _ev(row):
    return dict(e.split("=", 1) for e in row["evidence"] if "=" in e)


def test_a_changed_cap_is_a_decision_with_old_new_and_who(server):
    assert server["admin"].post(URL, json={KEY: "500"}).status_code == 200
    [row] = _rows(server)
    assert (row["rule"], row["mode"], row["verdict"], row["entity_kind"], row["entity_key"]) == ("B3676", "enforce", "SET", "settings", KEY), row
    ev = _ev(row)
    assert (ev["key"], ev["old"], ev["new"]) == (KEY, "default", "500") and ev["by"], ev    # old = the key had no row: unlimited
    assert server["admin"].get(URL).json()[KEY] == "500"                                    # (guard) and the value is stored


def test_the_next_change_carries_the_value_it_replaced(server):
    assert server["admin"].post(URL, json={KEY: "500"}).status_code == 200
    assert server["admin"].post(URL, json={KEY: "0"}).status_code == 200                     # back to unlimited is a decision too
    assert {(_ev(r)["old"], _ev(r)["new"]) for r in _rows(server)} == {("default", "500"), ("500", "0")}


def test_a_write_that_leaves_the_cap_as_it_was_records_nothing(server):
    assert server["admin"].post(URL, json={KEY: "500"}).status_code == 200
    assert server["admin"].post(URL, json={KEY: 500}).status_code == 200                     # the same value, as a number
    assert len(_rows(server)) == 1


def test_a_refused_cap_records_nothing_and_stores_nothing(server):
    assert server["admin"].post(URL, json={KEY: "100001"}).status_code == 400                # above the 100,000 Mb/s maximum
    assert _rows(server) == []                                                               # (guard) validated before any write
    assert server["admin"].get(URL).json()[KEY] == "0"                                       # the effective value is still unlimited


def test_the_cap_does_not_take_the_rule_of_the_other_settings(server):
    """The five settings of #3675 stay under `B3675`: the history tells which Issue each point belongs to."""
    assert server["admin"].post(URL, json={KEY: "500", "min_free_gb": "35"}).status_code == 200
    by_rule = {d["entity_key"]: d["rule"] for d in memory.decisions(server["ctx"].conn, limit=50) if d["action"] == "SETTING_CHANGE"}
    assert by_rule == {KEY: "B3676", "min_free_gb": "B3675"}, by_rule


def test_the_history_line_of_the_cap_change_is_in_hebrew(server):
    assert server["admin"].post(URL, json={KEY: "500"}).status_code == 200
    [row] = _rows(server)
    assert "SETTING_CHANGE" not in row["line_he"], row["line_he"]


def test_the_rule_is_in_the_catalog_and_points_at_the_setting():
    with (REPO / "server" / "brain" / "catalog.toml").open("rb") as f:
        items = {it["id"]: it for it in tomllib.load(f)["item"]}
    item = items.get("B3676")
    assert item is not None, "B3676 אינו בקטלוג"
    assert (item["file"], item["symbol"]) == ("server/brain/usersetting.py", "record")
    assert ("server/interserver/transfer_cap.py", "SETTING") in {(a["file"], a["symbol"]) for a in item["also"]}
