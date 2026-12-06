"""#1233 part two (mockup 11, Nadav 01/12): routing by location.

The rule: the secondary's preferred source, then any other enabled secondary with the same location text, then the
primary -- and a stop is used only when it was *proved* to have the image ("could not ask" is not "has it").
"""
from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.interserver import source_routing as sr

NODES = {"a": "Haifa-1", "b": "Haifa-2", "c": "Nazareth", "d": "Eilat"}
USER = ("noc", "admin")


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "x.db")
    for n, label in NODES.items():
        c.execute("INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at) VALUES (?,?,?,?,?)",
                  (n, label, f"https://{n}:7700", "ref", db.now_iso()))
    c.commit()
    return c


def _has(*ids, unknown=(), boom=()):
    def ask(stop):
        if stop in boom:
            raise OSError("down")
        return None if stop in unknown else stop in ids
    return ask


def _on(conn):
    db.set_setting(conn, sr.ENABLED, "true")


# --- the data ---------------------------------------------------------------------


@pytest.mark.parametrize("raw, want", [("חיפה", "חיפה"), ("  Tel   Aviv ", "Tel Aviv"), ("", ""), ("x" * 40, "x" * 40),
                                       ("x" * 41, None), ("a\x00b", None), ("a\nb", "a b"), (5, None), (None, None)])
def test_a_location_is_short_text_without_control_characters(raw, want):
    assert sr.parse_location(raw) == want


def test_off_by_default_and_a_garbled_value_stays_off_with_a_log_line(conn, caplog):
    assert sr.enabled(conn) is False
    db.set_setting(conn, sr.ENABLED, "maybe")
    with caplog.at_level(logging.WARNING, logger="imagesrv.source_routing"):
        assert sr.enabled(conn) is False
    assert "maybe" in caplog.text
    _on(conn)
    assert sr.enabled(conn) is True


def test_set_route_stores_location_and_source_and_journals(conn):
    sr.set_route(conn, "a", USER, location="חיפה", preferred_source="c")
    row = next(r for r in sr.table(conn) if r["id"] == "a")
    assert (row["location"], row["preferred_source"]) == ("חיפה", "c")
    assert conn.execute("SELECT 1 FROM journal WHERE event = 'storage_node_route'").fetchone() is not None


@pytest.mark.parametrize("node, loc, pref, why", [
    ("zz", "x", None, "לא קיים"), ("a", "x" * 41, None, "מיקום"), ("a", "x", "a", "של עצמו"),
    ("a", "x", "zz", "אינו שרת משנה רשום"), ("a", "x", 7, "אינו שרת משנה רשום")])
def test_a_bad_route_is_refused_and_nothing_is_written(conn, node, loc, pref, why):
    sr.set_route(conn, "b", USER, location="keep", preferred_source=None)
    before = db.get_setting(conn, sr.ROUTES)
    with pytest.raises(ValueError, match=why):
        sr.set_route(conn, node, USER, location=loc, preferred_source=pref)
    assert db.get_setting(conn, sr.ROUTES) == before


def test_a_deleted_preferred_source_and_garbage_json_read_as_none(conn):
    sr.set_route(conn, "a", USER, location="H", preferred_source="c")
    conn.execute("DELETE FROM storage_nodes WHERE id = 'c'")
    conn.commit()
    assert next(r for r in sr.table(conn) if r["id"] == "a")["preferred_source"] is None
    db.set_setting(conn, sr.ROUTES, "[1, 2]")
    assert all(r["location"] == "" for r in sr.table(conn))
    db.set_setting(conn, sr.ROUTES, json.dumps({"a": {"location": 7, "preferred_source": ["x"]}}))
    assert next(r for r in sr.table(conn) if r["id"] == "a")["location"] == ""


# --- the rule ---------------------------------------------------------------------


def test_candidates_are_preferred_then_same_location_then_the_primary(conn):
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    sr.set_route(conn, "b", USER, location="haifa", preferred_source=None)        # same text, any case
    sr.set_route(conn, "c", USER, location="North", preferred_source=None)
    sr.set_route(conn, "d", USER, location="", preferred_source=None)
    assert sr.candidates(conn, "a") == ["c", "b", sr.PRIMARY]
    assert sr.candidates(conn, "d") == [sr.PRIMARY]                              # no location, no source: primary only
    assert sr.candidates(conn, "nope") == [sr.PRIMARY]


def test_a_disabled_server_is_not_a_candidate(conn):
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    sr.set_route(conn, "b", USER, location="Haifa", preferred_source=None)
    conn.execute("UPDATE storage_nodes SET disabled_at = ? WHERE id IN ('b', 'c')", (db.now_iso(),))
    conn.commit()
    assert sr.candidates(conn, "a") == [sr.PRIMARY]


def test_the_first_candidate_that_has_the_image_wins(conn):
    _on(conn)
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    sr.set_route(conn, "b", USER, location="Haifa", preferred_source=None)
    assert sr.choose_source(conn, "a", _has("c", "b")) == {"source": "c", "tried": []}
    assert sr.choose_source(conn, "a", _has("b")) == {"source": "b", "tried": [{"stop": "c", "answer": "no"}]}
    assert sr.choose_source(conn, "a", _has()) == {
        "source": sr.PRIMARY, "tried": [{"stop": "c", "answer": "no"}, {"stop": "b", "answer": "no"}]}


def test_could_not_ask_is_skipped_and_reported_never_taken_as_yes(conn):
    _on(conn)
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    sr.set_route(conn, "b", USER, location="Haifa", preferred_source=None)
    got = sr.choose_source(conn, "a", _has("c", "b", unknown=("c",), boom=("b",)))
    assert got["source"] == sr.PRIMARY
    assert got["tried"] == [{"stop": "c", "answer": "unknown"}, {"stop": "b", "answer": "unknown"}]


def test_routing_off_is_the_primary_and_asks_nobody(conn):
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    asked = []
    assert sr.choose_source(conn, "a", lambda s: asked.append(s) or True) == {"source": sr.PRIMARY, "tried": []}
    assert asked == []


def test_a_truthy_non_true_answer_is_not_a_yes(conn):
    _on(conn)
    sr.set_route(conn, "a", USER, location="Haifa", preferred_source="c")
    assert sr.choose_source(conn, "a", lambda s: "yes")["source"] == sr.PRIMARY    # only the exact True counts


# --- the API ----------------------------------------------------------------------


def _seed(server):
    for n, label in NODES.items():
        server["ctx"].conn.execute(
            "INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at) VALUES (?,?,?,?,?)",
            (n, label, f"https://{n}:7700", "ref", db.now_iso()))
    server["ctx"].conn.commit()


def test_api_table_edit_and_the_two_settings(server):
    admin = server["admin"]
    _seed(server)
    first = admin.get("/api/console/storage-routing").json()
    assert first["enabled"] is False and first["primary_location"] == "" and len(first["nodes"]) == 4
    assert admin.put("/api/console/storage-routing/a", json={"location": "חיפה", "preferred_source": "c"}).status_code == 200
    assert admin.post("/api/console/settings", json={sr.ENABLED: True, sr.PRIMARY_LOCATION: "תל אביב"}).status_code == 200
    got = admin.get("/api/console/storage-routing").json()
    assert got["enabled"] is True and got["primary_location"] == "תל אביב"
    assert next(r for r in got["nodes"] if r["id"] == "a")["preferred_source"] == "c"
    settings = admin.get("/api/console/settings").json()
    assert settings[sr.ENABLED] == "true" and settings[sr.PRIMARY_LOCATION] == "תל אביב"


def test_api_refuses_a_bad_route_and_deploy_may_not(server):
    _seed(server)
    admin, deploy = server["admin"], server["deploy"]
    assert admin.put("/api/console/storage-routing/a", json={"location": "x", "preferred_source": "a"}).status_code == 400
    assert admin.put("/api/console/storage-routing/zz", json={"location": "x"}).status_code == 404
    assert admin.put("/api/console/storage-routing/a", json=[1]).status_code == 400
    assert deploy.put("/api/console/storage-routing/a", json={"location": "x"}).status_code == 403
    assert deploy.get("/api/console/storage-routing").status_code == 403
    assert deploy.post("/api/console/settings", json={sr.ENABLED: "true"}).status_code == 403


def test_api_source_asks_each_candidate_and_falls_back_to_the_primary(server, monkeypatch):
    from server.interserver import storage_nodes

    class Fake:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_json(self, path, token):
            return {"present": True}

    seen = []

    def node_client(conn, data_dir, node):
        seen.append(node["id"])
        if node["id"] == "c":
            raise OSError("down")
        return Fake(), "t"

    monkeypatch.setattr(storage_nodes, "node_client", node_client)
    _seed(server)
    admin = server["admin"]
    admin.put("/api/console/storage-routing/a", json={"location": "H", "preferred_source": "c"})
    admin.put("/api/console/storage-routing/b", json={"location": "H"})
    url = "/api/console/storage-nodes/a/source?image=img_abcdef"
    assert admin.get(url).json() == {"source": "primary", "tried": []}            # routing is off: nobody is asked
    admin.post("/api/console/settings", json={sr.ENABLED: "true"})
    assert admin.get(url).json() == {"source": "b", "tried": [{"stop": "c", "answer": "unknown"}]}
    assert admin.get("/api/console/storage-nodes/zz/source?image=img_abcdef").status_code == 404
    assert admin.get("/api/console/storage-nodes/a/source?image=../x").status_code == 400
    assert seen == ["c", "b"]
