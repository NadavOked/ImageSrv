"""#1233 (mockup 11, Nadav 01/12): how many secondary servers receive an image at the same time.

`intersite_parallel_transfers` (0-10, 0 = no queue, the default) caps the secondaries a push goes to at once.
A transfer over the cap stays `queued` and starts when a slot frees, in the order they were opened; a
secondary that is already receiving takes no second slot; pulls are not counted.
"""
from __future__ import annotations

import logging
import threading
import time

import pytest

from server import db
from server.interserver import storage_transfer, transfer_parallel as tp

NODES = ("n1", "n2", "n3", "n4")


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "x.db")
    for n in NODES:
        c.execute("INSERT INTO storage_nodes (id, label, base_url, credential_ref, enrolled_at) VALUES (?,?,?,?,?)",
                  (n, n, f"https://{n}:7700", "ref", db.now_iso()))
    c.commit()
    return c


def _add(conn, tid, node, state="queued", direction="push"):
    now = db.now_iso()
    conn.execute("INSERT INTO storage_transfers (id, node_id, image_id, image_name, state, bytes_total, started_by,"
                 " created_at, updated_at, direction) VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (tid, node, "img", "img", state, 1, "noc", now, now, direction))
    conn.commit()


def _state(conn, tid):
    return conn.execute("SELECT state FROM storage_transfers WHERE id = ?", (tid,)).fetchone()["state"]


# --- the setting ----------------------------------------------------------------


@pytest.mark.parametrize("raw, want", [("0", 0), (0, 0), ("2", 2), (10, 10), ("10", 10),
                                       ("11", None), (11, None), ("-1", None), ("02", None), ("1.5", None), ("", None),
                                       ("x", None), (True, None), (None, None), ("1000", None)])
def test_parse_takes_a_whole_number_0_to_10_only(raw, want):
    assert tp.parse(raw) == want


def test_unset_means_no_queue_and_a_garbled_value_says_so(conn, caplog):
    assert tp.limit(conn) == 0
    db.set_setting(conn, tp.SETTING, "many")
    with caplog.at_level(logging.WARNING, logger="imagesrv.transfer_parallel"):
        assert tp.limit(conn) == 0
    assert "many" in caplog.text


def test_the_console_refuses_a_bad_value_and_journals_a_good_one(server):
    admin = server["admin"]
    bad = admin.post("/api/console/settings", json={tp.SETTING: 11})
    assert bad.status_code == 400 and "העברות במקביל" in bad.json()["detail"]
    assert admin.get("/api/console/settings").json()[tp.SETTING] == "0"
    assert admin.post("/api/console/settings", json={tp.SETTING: 2}).status_code == 200
    assert admin.get("/api/console/settings").json()[tp.SETTING] == "2"
    assert server["deploy"].post("/api/console/settings", json={tp.SETTING: 3}).status_code == 403


# --- who may start ----------------------------------------------------------------


def test_without_a_cap_everyone_starts(conn):
    for i, n in enumerate(NODES):
        _add(conn, f"t{i}", n, "sending" if i < 3 else "queued")
    assert tp.may_start(conn, "t3") is True


def test_over_the_cap_a_new_secondary_waits_and_a_receiving_one_does_not(conn):
    db.set_setting(conn, tp.SETTING, "2")
    _add(conn, "a", "n1", "sending")
    _add(conn, "b", "n2", "verifying")
    _add(conn, "c", "n3")
    _add(conn, "d", "n1")                      # n1 already receives: no second slot
    assert tp.may_start(conn, "c") is False
    assert tp.may_start(conn, "d") is True


def test_the_queue_goes_in_the_order_of_opening_and_a_late_one_does_not_overtake(conn):
    db.set_setting(conn, tp.SETTING, "1")
    _add(conn, "a", "n1", "sending")
    _add(conn, "b", "n2")
    _add(conn, "c", "n3")
    conn.execute("UPDATE storage_transfers SET state = 'done' WHERE id = 'a'")
    conn.commit()
    assert tp.may_start(conn, "c") is False    # b opened first
    assert tp.may_start(conn, "b") is True


def test_a_pull_is_not_counted(conn):
    db.set_setting(conn, tp.SETTING, "1")
    _add(conn, "p", "n1", "sending", direction="pull")
    _add(conn, "q", "n2")
    assert tp.may_start(conn, "q") is True


# --- the queue, with the real worker loop ---------------------------------------------


def test_a_third_secondary_waits_in_the_queue_until_one_finishes(conn, monkeypatch):
    monkeypatch.setattr(tp, "POLL_S", 0.02)
    db.set_setting(conn, tp.SETTING, "2")
    gate = {tid: threading.Event() for tid in ("a", "b", "c")}
    started = []

    def fake_push(ctx, data_dir, tid, row):
        started.append(tid)
        assert gate[tid].wait(10)
        storage_transfer._set_state(ctx.conn, tid, "done")

    monkeypatch.setattr(storage_transfer, "_push", fake_push)

    class Ctx:
        pass

    ctx = Ctx()
    ctx.conn = conn
    for tid, node in (("a", "n1"), ("b", "n2"), ("c", "n3")):
        _add(conn, tid, node)
    threads = [threading.Thread(target=storage_transfer.run_transfer, args=(ctx, None, tid), daemon=True) for tid in "abc"]
    for t in threads:
        t.start()
        time.sleep(0.15)                       # opened in this order
    deadline = time.time() + 5
    while len(started) < 2 and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.2)
    assert sorted(started) == ["a", "b"] and _state(conn, "c") == "queued", (started, _state(conn, "c"))
    gate["a"].set()
    deadline = time.time() + 5
    while "c" not in started and time.time() < deadline:
        time.sleep(0.02)
    assert "c" in started, "the third secondary never started after a slot freed"
    gate["b"].set(); gate["c"].set()
    for t in threads:
        t.join(10)
    assert {_state(conn, t) for t in "abc"} == {"done"}


def test_raising_the_cap_to_zero_releases_the_queue(conn, monkeypatch):
    monkeypatch.setattr(tp, "POLL_S", 0.02)
    db.set_setting(conn, tp.SETTING, "1")
    _add(conn, "a", "n1", "sending")
    _add(conn, "b", "n2")
    assert tp.may_start(conn, "b") is False
    db.set_setting(conn, tp.SETTING, "0")
    assert tp.may_start(conn, "b") is True
