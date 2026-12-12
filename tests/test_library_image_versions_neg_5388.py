"""#5388 -- negative control for `server/library/image_versions.py`.

Image versions and the default of a lineage (#1334): what the console lists, what "make this the default"
writes (a pointer in `settings`, one journal line, no image deleted), and how many open rounds use each
version.  `test_vmupdate_api.py` walks the happy path once.  A mutation run showed what was still free: the
`LIKE` prefix and the key it strips, which round states count as open, the sort (version, then `created`,
newest first), `latest_id`, every field of a row and its default, the 404 texts, the exact journal line and
who it names, and that the answer to PUT is the same list.
"""

from __future__ import annotations

import copy
import sqlite3

import pytest
from conftest import MANIFEST_256, write_image

from server.library import image_versions
from server.library.image_versions import POINTER_PREFIX, open_round_images, pointers

BASE = "img_7f3a91"


def add_version(server, new_id, version, previous, **more):
    manifest = copy.deepcopy(MANIFEST_256)
    manifest.update(id=new_id, name=f"Office v{version}", version=version, previous_id=previous,
                    lineage=BASE, origin="vm")
    manifest.update(more)
    write_image(server["ctx"].library.root, manifest)


def listing(server, image_id=BASE):
    done = server["admin"].get(f"/api/console/images/{image_id}/versions")
    assert done.status_code == 200, done.text
    return done.json()


# ---- pointers / open_round_images (plain SQL) -----------------------------------------------------------------

@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    conn.execute("CREATE TABLE sessions (id INTEGER PRIMARY KEY, image_id TEXT NOT NULL, state TEXT NOT NULL)")
    return conn


def test_the_prefix_is_the_one_the_console_writes():
    assert POINTER_PREFIX == "image_default:"


def test_only_keys_with_the_pointer_prefix_are_pointers_and_the_prefix_is_stripped(db):
    db.executemany("INSERT INTO settings VALUES (?, ?)", [
        ("image_default:img_aaaaaa", "img_bbbbbb"), ("image_default:img_cccccc", "img_dddddd"),
        ("dhcp_range", "10.0.0.1"), ("x_image_default:img_aaaaaa", "img_zzzzzz"), ("image_default", "img_eeeeee"),
    ])
    assert pointers(db) == {"img_aaaaaa": "img_bbbbbb", "img_cccccc": "img_dddddd"}


def test_no_pointers_is_an_empty_mapping(db):
    assert pointers(db) == {}


def test_a_round_counts_for_its_image_while_it_is_open_or_running_and_not_after(db):
    rows = [("img_a", "open"), ("img_a", "running"), ("img_a", "closed"), ("img_a", "failed"),
            ("img_b", "running"), ("img_c", "closed"), ("img_c", "failed"), ("img_a", "open")]
    db.executemany("INSERT INTO sessions (image_id, state) VALUES (?, ?)", rows)
    assert open_round_images(db) == {"img_a": 3, "img_b": 1}


def test_no_rounds_is_an_empty_mapping(db):
    assert open_round_images(db) == {}


# ---- GET /versions ------------------------------------------------------------------------------------------------

def test_a_single_image_is_its_own_lineage_default_and_latest_with_every_field(server):
    done = listing(server)
    assert list(done) == ["lineage", "default_id", "latest_id", "versions"]
    assert (done["lineage"], done["default_id"], done["latest_id"]) == (BASE, BASE, BASE)
    row, = done["versions"]
    assert list(row) == ["id", "name", "description", "version", "previous_id", "origin", "created", "created_by",
                         "total_compressed_bytes", "is_default", "open_rounds", "available"]
    assert row == {"id": BASE, "name": "Office 2024 Standard", "description": "האימג' הנפוץ ביותר", "version": 1,
                   "previous_id": None, "origin": "capture", "created": "2026-08-22T09:14:00+03:00",
                   "created_by": "nadav", "total_compressed_bytes": 57982058496, "is_default": True,
                   "open_rounds": 0, "available": True}


def test_a_manifest_with_none_of_the_optional_fields_gets_their_defaults(server):
    manifest = copy.deepcopy(MANIFEST_256)
    manifest.update(id="img_00a001", name="Bare")
    for key in ("description", "created_by", "total_compressed_bytes", "created"):
        manifest.pop(key, None)
    write_image(server["ctx"].library.root, manifest)
    row = listing(server, "img_00a001")["versions"][0]
    assert row["description"] == "" and row["created_by"] == "" and row["created"] == ""
    assert row["total_compressed_bytes"] is None and row["origin"] == "capture" and row["previous_id"] is None


def test_an_empty_origin_is_read_as_capture(server):
    add_version(server, "img_00a002", 2, BASE, origin="")
    rows = {r["id"]: r for r in listing(server)["versions"]}
    assert rows["img_00a002"]["origin"] == "capture"


def test_versions_are_listed_newest_version_first_and_the_latest_is_the_first(server):
    add_version(server, "img_00a002", 2, BASE)
    add_version(server, "img_00a003", 3, "img_00a002")
    done = listing(server)
    assert [r["version"] for r in done["versions"]] == [3, 2, 1]
    assert [r["id"] for r in done["versions"]] == ["img_00a003", "img_00a002", BASE]
    assert done["latest_id"] == "img_00a003"
    assert [r["previous_id"] for r in done["versions"]] == ["img_00a002", BASE, None]


def test_the_same_version_number_is_ordered_by_created_newest_first(server):
    add_version(server, "img_00a002", 2, BASE, created="2026-09-01T00:00:00+03:00")
    add_version(server, "img_00a003", 2, BASE, created="2026-10-01T00:00:00+03:00")
    ids = [r["id"] for r in listing(server)["versions"]]
    assert ids[:2] == ["img_00a003", "img_00a002"] and ids[2] == BASE


def test_a_version_listed_from_any_member_gives_the_same_lineage(server):
    add_version(server, "img_00a002", 2, BASE)
    assert listing(server, "img_00a002") == listing(server, BASE)


def test_an_image_of_another_lineage_is_not_a_member(server):
    add_version(server, "img_00a002", 2, BASE)
    other = copy.deepcopy(MANIFEST_256)
    other.update(id="img_00b001", name="Other")
    write_image(server["ctx"].library.root, other)
    assert {r["id"] for r in listing(server)["versions"]} == {BASE, "img_00a002"}
    assert [r["id"] for r in listing(server, "img_00b001")["versions"]] == ["img_00b001"]


def test_the_default_without_a_decision_is_the_highest_version_and_only_it_is_marked(server):
    add_version(server, "img_00a002", 2, BASE)
    done = listing(server)
    assert done["default_id"] == "img_00a002"
    assert [(r["id"], r["is_default"]) for r in done["versions"]] == [("img_00a002", True), (BASE, False)]


def test_open_rounds_are_counted_per_version_and_zero_for_the_rest(server, monkeypatch):
    add_version(server, "img_00a002", 2, BASE)
    monkeypatch.setattr(image_versions, "open_round_images", lambda conn: {"img_00a002": 2})
    assert {r["id"]: r["open_rounds"] for r in listing(server)["versions"]} == {"img_00a002": 2, BASE: 0}


def test_an_image_that_its_location_cannot_reach_is_listed_as_not_available(server, monkeypatch):
    library = server["ctx"].library
    scanned = library.scan()
    scanned[BASE] = {**scanned[BASE], "_available": False}
    monkeypatch.setattr(library, "scan", lambda: scanned)
    assert listing(server)["versions"][0]["available"] is False


def test_an_unknown_image_is_404_with_the_texts_of_the_console(server):
    done = server["admin"].get("/api/console/images/img_ffffff/versions")
    assert done.status_code == 404 and done.json()["detail"] == "אין אימג' כזה בספרייה"


def test_the_list_and_the_default_are_for_admins_only(server):
    assert server["deploy"].get(f"/api/console/images/{BASE}/versions").status_code == 403
    assert server["deploy"].put(f"/api/console/images/{BASE}/default").status_code == 403
    assert server["anon"].get(f"/api/console/images/{BASE}/versions").status_code in (401, 403)


# ---- PUT /default ---------------------------------------------------------------------------------------------------

def test_making_a_version_the_default_writes_one_pointer_one_journal_line_and_deletes_nothing(server):
    add_version(server, "img_00a002", 2, BASE)
    ctx = server["ctx"]
    done = server["admin"].put(f"/api/console/images/{BASE}/default")
    assert done.status_code == 200
    assert done.json() == listing(server)
    assert done.json()["default_id"] == BASE
    assert pointers(ctx.conn) == {BASE: BASE}
    rows = ctx.conn.execute("SELECT user, event, detail FROM journal WHERE event = 'image_default_set'").fetchall()
    assert [tuple(r) for r in rows] == [("noc", "image_default_set", f"{BASE}: img_00a002 → {BASE} (v1)")]
    assert ctx.library.get("img_00a002") is not None and ctx.library.get(BASE) is not None


def test_the_journal_line_says_none_when_there_was_no_earlier_default_pointer_and_the_version_chosen(server):
    add_version(server, "img_00a002", 2, BASE)
    server["admin"].put("/api/console/images/img_00a002/default")
    server["admin"].put(f"/api/console/images/{BASE}/default")
    details = [r[0] for r in server["ctx"].conn.execute(
        "SELECT detail FROM journal WHERE event = 'image_default_set' ORDER BY id")]
    assert details == [f"{BASE}: img_00a002 → img_00a002 (v2)", f"{BASE}: img_00a002 → {BASE} (v1)"]


def test_the_pointer_is_keyed_by_the_lineage_even_when_a_later_version_is_chosen(server):
    add_version(server, "img_00a002", 2, BASE)
    server["admin"].put(f"/api/console/images/{BASE}/default")
    assert server["ctx"].conn.execute("SELECT key, value FROM settings WHERE key LIKE 'image_default:%'").fetchall() \
        and pointers(server["ctx"].conn) == {BASE: BASE}
    back = server["admin"].put("/api/console/images/img_00a002/default").json()
    assert back["default_id"] == "img_00a002" and pointers(server["ctx"].conn) == {BASE: "img_00a002"}


def test_making_an_unknown_image_the_default_is_404_and_writes_nothing(server):
    done = server["admin"].put("/api/console/images/img_ffffff/default")
    assert done.status_code == 404 and done.json()["detail"] == "אין אימג' כזה בספרייה"
    assert pointers(server["ctx"].conn) == {}
    assert server["ctx"].conn.execute("SELECT COUNT(*) FROM journal WHERE event = 'image_default_set'").fetchone()[0] == 0


def test_a_higher_version_is_listed_first_even_when_it_was_created_earlier(server):
    add_version(server, "img_00a002", 2, BASE, created="2026-12-01T00:00:00+03:00")
    add_version(server, "img_00a003", 3, "img_00a002", created="2026-01-01T00:00:00+03:00")
    done = listing(server)
    assert [r["id"] for r in done["versions"]][:2] == ["img_00a003", "img_00a002"]
    assert done["latest_id"] == "img_00a003"


def test_a_manifest_with_no_availability_flag_is_listed_as_available(server, monkeypatch):
    library = server["ctx"].library
    scanned = {key: {k: v for k, v in value.items() if k != "_available"} for key, value in library.scan().items()}
    monkeypatch.setattr(library, "scan", lambda: scanned)
    assert listing(server)["versions"][0]["available"] is True


def test_the_router_alone_refuses_a_deploy_user_so_it_does_not_lean_on_the_app_wide_gate(server):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from server.console import auth
    from server.library.image_versions import create_versions_router

    alone = FastAPI()
    alone.include_router(create_versions_router(server["ctx"]))
    client = TestClient(alone)
    client.cookies.set(auth.COOKIE_NAME, server["deploy"].cookies.get(auth.COOKIE_NAME))
    assert client.get(f"/api/console/images/{BASE}/versions").status_code == 403
    assert client.put(f"/api/console/images/{BASE}/default").status_code == 403
    admin = TestClient(alone)
    admin.cookies.set(auth.COOKIE_NAME, server["admin"].cookies.get(auth.COOKIE_NAME))
    assert admin.get(f"/api/console/images/{BASE}/versions").status_code == 200


def test_the_latest_version_is_not_the_default_once_an_older_one_is_chosen(server):
    add_version(server, "img_00a002", 2, BASE)
    done = server["admin"].put(f"/api/console/images/{BASE}/default").json()
    assert done["default_id"] == BASE and done["latest_id"] == "img_00a002"
    assert [r["is_default"] for r in done["versions"]] == [False, True]
