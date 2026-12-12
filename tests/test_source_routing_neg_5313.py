"""#5313 -- negative control for `server/interserver/source_routing.py`: the mutants that survived
`test_source_routing_1233.py`, each killed here.

* `table` lists the nodes by label, then id (a node named "Aaa" with id "z" comes first)
* a stored preferred source that is the node itself reads as none; a stored route that is not an object is ignored
* `set_route` drops the rows of deleted nodes and stores Hebrew as Hebrew (the setting is read by people)
* a preferred source that is also in the same location is tried once
* the primary's own location is read through `parse_location`; a question that fails in any way is "unknown"

Equivalent, and not tested: `if stop == PRIMARY: break` -> `continue` in `choose_source`: `candidates` always ends
with `PRIMARY`, so the loop ends there either way.
"""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.interserver import source_routing as sr

USER = ("noc", "admin")


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "x.db")
    for nid, label in {"z": "Aaa", "a": "Bbb", "b": "Bbb", "c": "Ccc"}.items():
        c.execute("INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at) VALUES (?,?,?,?,?)",
                  (nid, label, f"https://{nid}:7700", "ref", db.now_iso()))
    c.commit()
    return c


def test_the_table_is_ordered_by_label_and_then_by_id(conn):
    assert [r["id"] for r in sr.table(conn)] == ["z", "a", "b", "c"]


def test_a_stored_preferred_source_that_is_the_node_itself_reads_as_none(conn):
    db.set_setting(conn, sr.ROUTES, json.dumps({"a": {"location": "x", "preferred_source": "a"}}))
    assert {r["id"]: r["preferred_source"] for r in sr.table(conn)}["a"] is None


def test_a_stored_route_that_is_not_an_object_is_ignored_and_the_others_are_kept(conn):
    db.set_setting(conn, sr.ROUTES, json.dumps({"a": "garbage", "b": {"location": "Haifa", "preferred_source": None}}))
    rows = {r["id"]: r for r in sr.table(conn)}
    assert rows["a"]["location"] == "" and rows["b"]["location"] == "Haifa"


def test_set_route_leaves_no_row_behind_for_a_deleted_node_and_keeps_hebrew_readable(conn):
    db.set_setting(conn, sr.ROUTES, json.dumps({"c": {"location": "Eilat", "preferred_source": None}}))
    conn.execute("DELETE FROM storage_nodes WHERE id = 'c'")
    conn.commit()
    sr.set_route(conn, "a", USER, location="חיפה", preferred_source=None)
    raw = db.get_setting(conn, sr.ROUTES)
    assert set(json.loads(raw)) == {"a"}
    assert "חיפה" in raw


def test_a_preferred_source_in_the_same_location_is_tried_once(conn):
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="b")
    sr.set_route(conn, "b", USER, location="Haifa", preferred_source=None)
    assert sr.candidates(conn, "a") == ["b", sr.PRIMARY]


@pytest.mark.parametrize("stored, expected", [("  Tel   Aviv ", "Tel Aviv"), ("a\0b", ""), ("x" * 41, ""), (None, "")])
def test_the_primary_location_is_read_as_a_clean_place_name_or_nothing(conn, stored, expected):
    if stored is not None:
        db.set_setting(conn, sr.PRIMARY_LOCATION, stored)
    assert sr.primary_location(conn) == expected


@pytest.mark.parametrize("error", [RuntimeError("boom"), KeyError("k"), ValueError("v")])
def test_a_question_that_fails_in_any_way_is_unknown_and_never_raises(conn, caplog, error):
    db.set_setting(conn, sr.ENABLED, "true")
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="b")

    def ask(stop):
        raise error

    with caplog.at_level(logging.WARNING, logger="imagesrv.source_routing"):
        got = sr.choose_source(conn, "a", ask)
    assert got == {"source": sr.PRIMARY, "tried": [{"stop": "b", "answer": "unknown"}]}
    assert type(error).__name__ in caplog.text
