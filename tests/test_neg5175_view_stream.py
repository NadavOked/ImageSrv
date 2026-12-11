"""#5175 (a child of #2215, wave 2): behavioural tests for `server/rounds/session_view.py` and `server/rounds/room_stream.py`.

The values the console and the room page read: the label, the member rows, the hostname, the card of the network and its
verdict. Each assertion runs the function against a real database or a stand-in engine and reads a value back.
"""

from __future__ import annotations

import json

import pytest

from server.db import connect
from server.rounds import room_stream, session_view
from server.rounds.session_kinds import MULTICAST, UNICAST

MAC_A = "aa:bb:cc:00:00:01"
MAC_B = "aa:bb:cc:00:00:02"


@pytest.fixture()
def conn(tmp_path):
    return connect(tmp_path / "imagesrv.db")


# ================================================================ session_view

class _Library:
    def __init__(self, manifests):
        self.manifests = manifests

    def get(self, image_id):
        return self.manifests.get(image_id)


class _Store:
    def __init__(self, conn, members=(), starts_in=7):
        self.conn, self._members, self._starts_in = conn, list(members), starts_in

    def members(self, session_id):
        return self._members

    def starts_in_seconds(self, session):
        return self._starts_in


def _group(conn, group_id="grp_room", role="classroom", label="כיתה 7"):
    conn.execute("INSERT INTO groups (id, label, role) VALUES (?, ?, ?)", (group_id, label, role))
    conn.commit()
    return group_id


def _session(conn, group_id, **over):
    row = {"id": "ses_1", "group_id": group_id, "image_id": "img1", "prefix": "ROOM", "expected_clients": 3, "wait_seconds": 60,
           "state": "open", "opened_by": "nadav", "created_at": "2026-01-01T00:00:00+00:00", "last_join_at": 0,
           "started_at": None, "closed_at": None, "failed_reason": None, "roster_json": None, "kind": MULTICAST,
           "expand_partition": None}
    row.update(over)
    conn.execute(f"INSERT INTO sessions ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    conn.commit()
    return conn.execute("SELECT * FROM sessions WHERE id = ?", (row["id"],)).fetchone()


def _member(mac, **over):
    row = {"mac": mac, "state": "writing", "done": 0, "bytes_written": 10, "bytes_total": 100, "error": None,
           "updated_at": "t", "drivers_json": None}
    row.update(over)
    return row


def test_label_is_the_image_name_and_falls_back_to_the_id_when_the_image_is_gone():
    session = {"image_id": "img1"}
    assert session_view.label(session, _Library({"img1": {"name": "Windows 11 Lab"}})) == "Windows 11 Lab"
    assert session_view.label(session, _Library({})) == "img1"


def test_role_of_reads_the_users_role_ignoring_case_and_says_none_for_nobody(conn):
    conn.execute("INSERT INTO users (username, pw_hash, role, created_at) VALUES ('Nadav', 'x', 'admin', 'x')")
    conn.commit()
    assert session_view.role_of(conn, "nadav") == "admin"
    assert session_view.role_of(conn, "NADAV") == "admin"
    assert session_view.role_of(conn, "ghost") is None
    assert session_view.role_of(conn, "") is None
    assert session_view.role_of(conn, None) is None


def test_console_extras_names_who_opened_it_and_when(conn):
    conn.execute("INSERT INTO users (username, pw_hash, role, created_at) VALUES ('dana', 'x', 'deploy', 'x')")
    conn.commit()
    row = {"opened_by": "dana", "created_at": "c", "started_at": "s", "closed_at": "e"}
    assert session_view.console_extras(_Store(conn), row) == {
        "opened_by": "dana", "opened_by_role": "deploy", "created_at": "c", "started_at": "s", "closed_at": "e"}
    unknown = session_view.console_extras(_Store(conn), {**row, "opened_by": ""})
    assert (unknown["opened_by"], unknown["opened_by_role"]) == (None, None)


def test_build_names_the_session_the_way_the_screen_shows_it(conn):
    group = _group(conn)
    session = _session(conn, group, roster_json=json.dumps([MAC_A]), expand_partition="2")
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '01', ?, 'x')", (MAC_A, group))
    conn.commit()
    store = _Store(conn, [_member(MAC_A, done=1, drivers_json=json.dumps({"ok": True})), _member(MAC_B, state="waiting")])
    got = session_view.build(store, session, _Library({"img1": {"name": "Win"}}))
    assert (got["id"], got["state"], got["kind"], got["group_id"]) == ("ses_1", "open", MULTICAST, group)
    assert (got["group_label"], got["group_role"], got["image_id"], got["image_name"]) == ("כיתה 7", "classroom", "img1", "Win")
    assert (got["prefix"], got["expected_clients"], got["expand_partition"], got["single"], got["joined"]) == ("ROOM", 3, "2", False, 2)
    assert got["roster"] == [MAC_A]
    assert got["failed_reason"] is None
    assert got["starts_in_seconds"] == 7
    first, second = got["members"]
    assert (first["mac"], first["name"], first["hostname"], first["state"], first["done"]) == (MAC_A, "01", "ROOM-01", "writing", True)
    assert (first["bytes_written"], first["bytes_total"], first["error"], first["updated_at"]) == (10, 100, None, "t")
    assert first["drivers"] == {"ok": True} and first["disks"] == []
    assert (second["name"], second["hostname"], second["done"], second["drivers"]) == (None, None, False, None)


def test_build_defaults_when_nothing_was_chosen_and_the_group_is_gone(conn):
    session = _session(conn, "grp_CLONERS", expected_clients=1, state="running", failed_reason="boom")
    store = _Store(conn, [_member(MAC_A)])
    got = session_view.build(store, session, _Library({}))
    assert got["roster"] is None and got["expand_partition"] == "auto"
    assert got["single"] is True and got["joined"] == 1
    assert got["starts_in_seconds"] == 0                        # only an open session counts down
    assert got["failed_reason"] == "boom"
    assert got["image_name"] == "img1"
    assert got["members"][0]["hostname"] is None                # a cloner group is not a classroom: no hostname from the prefix


def test_build_without_a_group_row_says_unknown_and_keeps_the_id_as_label(conn):
    session = _session(conn, "grp_CLONERS")
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("DELETE FROM groups WHERE id = 'grp_CLONERS'")
    conn.commit()
    got = session_view.build(_Store(conn), session, _Library({}))
    assert (got["group_label"], got["group_role"]) == ("grp_CLONERS", "unknown")


def test_a_unicast_pull_has_no_hostname_even_in_a_classroom(conn):
    group = _group(conn)
    session = _session(conn, group, kind=UNICAST)
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, '01', ?, 'x')", (MAC_A, group))
    conn.commit()
    got = session_view.build(_Store(conn, [_member(MAC_A)]), session, _Library({}))
    assert got["kind"] == UNICAST and got["members"][0]["hostname"] is None and got["members"][0]["name"] == "01"


def test_build_groups_the_disk_events_by_machine_and_marks_who_is_stuck(conn):
    group = _group(conn)
    session = _session(conn, group)
    conn.execute("INSERT INTO disk_events (session_id, mac, disk, port, verdict, updated_at) VALUES ('ses_1', ?, 'sda', 1, 'warn', 'x')", (MAC_A,))
    conn.execute("INSERT INTO boot_attempts (mac, context, attempts, first_at, last_at) VALUES (?, 'session:ses_1', 4, 'x', 'x')", (MAC_B,))
    conn.execute("INSERT INTO boot_attempts (mac, context, attempts, first_at, last_at) VALUES (?, 'session:ses_1', 1, 'x', 'x')", (MAC_A,))
    conn.commit()
    got = session_view.build(_Store(conn, [_member(MAC_A), _member(MAC_B)]), session, _Library({}))
    assert [d["disk"] for d in got["members"][0]["disks"]] == ["sda"]
    assert got["members"][1]["disks"] == []
    assert got["stuck"] == {MAC_B: {"attempts": 4, "blocked": True}}


def test_pull_forecast_is_only_for_a_running_single_machine_unicast_pull(conn, monkeypatch):
    asked = []
    monkeypatch.setattr(session_view.learn_eta, "pull",
                        lambda c, mac, size, started, sid: asked.append((mac, size, started, sid)) or {"eta": 1})
    group = _group(conn)
    running = _session(conn, group, kind=UNICAST, state="running", started_at="2026-01-01T00:00:00+00:00")
    library = _Library({"img1": {"total_compressed_bytes": 5000}})
    assert session_view.pull_forecast(_Store(conn, [_member(MAC_A)]), running, library) == {"eta": 1}
    assert asked == [(MAC_A, 5000, "2026-01-01T00:00:00+00:00", "ses_1")]
    assert session_view.pull_forecast(_Store(conn, [_member(MAC_A), _member(MAC_B)]), running, library) is None
    assert session_view.pull_forecast(_Store(conn, []), running, library) is None
    multicast = {**dict(running), "kind": MULTICAST}
    assert session_view.pull_forecast(_Store(conn, [_member(MAC_A)]), multicast, library) is None
    open_ = {**dict(running), "state": "open"}
    assert session_view.pull_forecast(_Store(conn, [_member(MAC_A)]), open_, library) is None
    assert len(asked) == 1


def test_pull_forecast_says_unknown_size_when_there_is_no_library_or_no_manifest(conn, monkeypatch):
    sizes = []
    monkeypatch.setattr(session_view.learn_eta, "pull", lambda c, mac, size, started, sid: sizes.append(size))
    running = {"id": "s", "kind": UNICAST, "state": "running", "image_id": "img1", "started_at": "t"}
    store = _Store(conn, [_member(MAC_A)])
    session_view.pull_forecast(store, running, None)
    session_view.pull_forecast(store, running, _Library({}))
    session_view.pull_forecast(store, running, _Library({"img1": "not-a-dict"}))
    session_view.pull_forecast(store, running, _Library({"img1": {"name": "x"}}))
    assert sizes == [None, None, None, None]


# ================================================================ room_stream

def test_the_verdict_thresholds():
    ok, bad = room_stream.NET_OK_PERMILLE, room_stream.NET_BAD_PERMILLE
    assert (ok, bad) == (1, 100)
    assert room_stream.verdict(None) is None
    assert room_stream.verdict(0) == "ok" and room_stream.verdict(ok) == "ok"
    assert room_stream.verdict(ok + 0.5) == "loss" and room_stream.verdict(bad) == "loss"
    assert room_stream.verdict(bad + 0.5) == "bad" and room_stream.verdict(1000) == "bad"


def test_network_of_no_wave_is_none_and_of_a_wave_still_measuring_has_no_numbers():
    assert room_stream.network(None) is None
    assert room_stream.network({"chunks": 10}, measuring=False)["measuring"] is False
    got = room_stream.network({"chunks": 10, "lost_chunks": 1}, measuring=True)
    assert got["measuring"] is True and got["state"] is None and got["loss_permille"] is None
    assert got["repair_warn"] is None and got["paced_ms"] is None
    assert set(room_stream.NUMBERS) <= set(got) and all(got[k] is None for k in room_stream.NUMBERS)


def test_network_card_of_a_finished_wave():
    wave = {"chunks": 1000, "lost_chunks": 50, "repair_rounds": 3, "multicast_chunks": 40, "fetched_chunks": 10,
            "first_pass_s": 12.5, "stream_zbytes": 123456, "away": 1, "write_kbps": 800, "paced_ms": {"wire": 5, "disk": 7}}
    got = room_stream.network(wave)
    assert got["measuring"] is False
    assert got["loss_permille"] == 50 and got["state"] == "loss"
    assert got["repair_warn"] is True
    assert got["paced_ms"] == {"wire": 5, "disk": 7}
    assert {k: got[k] for k in room_stream.NUMBERS} == {
        "chunks": 1000, "lost_chunks": 50, "repair_rounds": 3, "multicast_chunks": 40, "fetched_chunks": 10,
        "first_pass_s": 12.5, "stream_zbytes": 123456, "away": 1, "write_kbps": 800}


@pytest.mark.parametrize("rounds, warn", [(0, False), (1, False), (2, False), (3, True), (None, None)])
def test_repair_warn_starts_after_two_rounds(rounds, warn):
    assert room_stream.network({"chunks": 10, "lost_chunks": 0, "repair_rounds": rounds})["repair_warn"] is warn


def test_loss_is_not_measured_without_chunks_or_without_the_lost_count():
    for wave in ({"chunks": 0, "lost_chunks": 0}, {"chunks": 10}, {"lost_chunks": 3}, {}):
        got = room_stream.network(wave)
        assert (got["loss_permille"], got["state"]) == (None, None)
    assert room_stream.network({"chunks": 10, "lost_chunks": 0})["loss_permille"] == 0


@pytest.mark.parametrize("bad", [True, False, -1, 1.5, "7", None, [3]])
def test_a_count_that_is_not_a_non_negative_int_is_not_measured(bad):
    assert room_stream.network({"chunks": bad})["chunks"] is None
    assert room_stream.network({"chunks": 9})["chunks"] == 9


def test_first_pass_seconds_take_a_float_and_zero_but_not_a_bool_or_negative():
    assert room_stream.network({"first_pass_s": 0})["first_pass_s"] == 0
    assert room_stream.network({"first_pass_s": 2.5})["first_pass_s"] == 2.5
    for bad in (True, -0.1, "3", None):
        assert room_stream.network({"first_pass_s": bad})["first_pass_s"] is None


@pytest.mark.parametrize("paced", [{"wire": 1}, {"disk": 1}, {"wire": -1, "disk": 1}, {"wire": 1, "disk": 1.5},
                                   {"wire": True, "disk": 1}, "x", None, 5])
def test_paced_ms_needs_both_counts_else_it_is_not_measured(paced):
    assert room_stream.network({"paced_ms": paced})["paced_ms"] is None


def _wave_row(conn, sid, created, stream, kind="multicast", group="grp_CLONERS"):
    conn.execute(
        "INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
        " last_join_at, kind) VALUES (?, ?, 'img', 'p', 1, 1, 'closed', 'u', ?, 0, ?)", (sid, group, created, kind))
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream) VALUES (?, 'x', 'x', ?)", (sid, stream))
    conn.commit()


def _chunk(**kw):
    return json.dumps({"chunk": kw})


def test_recorded_is_the_newest_kept_wave_inside_the_round_window(conn):
    _wave_row(conn, "old", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=1))
    _wave_row(conn, "mid", "2026-01-01T11:00:00+00:00", _chunk(sent_bps=2))
    _wave_row(conn, "new", "2026-01-01T12:00:00+00:00", _chunk(sent_bps=3))
    _wave_row(conn, "after", "2026-01-01T15:00:00+00:00", _chunk(sent_bps=4))
    _wave_row(conn, "before", "2026-01-01T08:00:00+00:00", _chunk(sent_bps=5))
    assert room_stream.recorded(conn, "2026-01-01T09:00:00+00:00", "2026-01-01T13:00:00+00:00") == {"sent_bps": 3}
    assert room_stream.recorded(conn, "2026-01-01T09:00:00+00:00", None) == {"sent_bps": 4}     # an open round has no end
    assert room_stream.recorded(conn, "2026-01-01T10:00:00+00:00", "2026-01-01T11:00:00+00:00") == {"sent_bps": 2}   # both ends inclusive
    assert room_stream.recorded(conn, "2026-02-01T00:00:00+00:00", None) is None


def test_recorded_skips_rows_that_are_not_a_chunk_wave_and_keeps_looking(conn):
    _wave_row(conn, "a", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=10))
    _wave_row(conn, "b", "2026-01-01T11:00:00+00:00", "not json")
    _wave_row(conn, "c", "2026-01-01T12:00:00+00:00", json.dumps({"multicast": {"x": 1}}))     # the removed sender: no `chunk`
    _wave_row(conn, "d", "2026-01-01T13:00:00+00:00", json.dumps({"chunk": "x"}))
    _wave_row(conn, "e", "2026-01-01T14:00:00+00:00", None)
    _wave_row(conn, "f", "2026-01-01T15:00:00+00:00", json.dumps([1, 2]))
    assert room_stream.recorded(conn, "2026-01-01T00:00:00+00:00", None) == {"sent_bps": 10}


def test_recorded_reads_multicast_waves_of_cloner_groups_only(conn):
    conn.execute("INSERT INTO groups (id, label, role) VALUES ('grp_room', 'כיתה', 'classroom')")
    _wave_row(conn, "unicast", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=1), kind="unicast")
    _wave_row(conn, "classroom", "2026-01-01T11:00:00+00:00", _chunk(sent_bps=2), group="grp_room")
    assert room_stream.recorded(conn, "2026-01-01T00:00:00+00:00", None) is None


def test_recorded_reads_no_more_than_the_scan_window_of_newest_waves(conn):
    _wave_row(conn, "w0", "2026-01-01T00:00:00+00:00", _chunk(sent_bps=99))
    for n in range(1, 51):                                   # fifty newer rows that carry nothing
        _wave_row(conn, f"w{n}", f"2026-01-01T00:{n:02d}:00+00:00", "not json")
    assert room_stream.SCAN == 50
    assert room_stream.recorded(conn, "2026-01-01T00:00:00+00:00", None) is None     # the one good row is the 51st newest


class _Engine:
    def __init__(self, live):
        self.live, self.asked = live, []

    def stream_view(self, session_id):
        self.asked.append(session_id)
        return self.live


def _round_row(wave="ses_1", created="2026-01-01T00:00:00+00:00", closed=None):
    return {"wave_session_id": wave, "created_at": created, "closed_at": closed}


def test_view_prefers_the_live_wave_and_its_own_rate(conn):
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=8000, chunks=100, lost_chunks=0))
    live = {"throughput_bps": 555, "first_pass": True, "chunks": 100, "lost_chunks": 20}
    engine = _Engine(live)
    got = room_stream.view(conn, engine, _round_row())
    assert engine.asked == ["ses_1"]
    assert got["throughput_bps"] == 555
    assert got["network"]["measuring"] is False and got["network"]["loss_permille"] == 200 and got["network"]["state"] == "bad"


def test_view_while_the_live_wave_has_not_finished_a_first_pass_says_measuring_but_keeps_the_last_rate(conn):
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=8000))
    got = room_stream.view(conn, _Engine({"throughput_bps": None, "first_pass": False}), _round_row())
    assert got["network"]["measuring"] is True
    assert got["throughput_bps"] == 1000                      # the kept wave's sent_bps / 8, in bytes a second


def test_view_without_a_live_wave_reads_the_kept_one(conn):
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=8001, chunks=1000, lost_chunks=0))
    got = room_stream.view(conn, _Engine(None), _round_row())
    assert got["throughput_bps"] == 1000                      # integer division: 8001 // 8
    assert got["network"]["loss_permille"] == 0 and got["network"]["state"] == "ok"


def test_view_with_nothing_measured_is_none_not_zero(conn):
    assert room_stream.view(conn, _Engine(None), _round_row()) == {"throughput_bps": None, "network": None}
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=-5))
    assert room_stream.view(conn, _Engine(None), _round_row())["throughput_bps"] is None


def test_view_with_an_engine_that_has_no_stream_view_or_a_round_with_no_wave_reads_only_the_kept_wave(conn):
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=800))
    assert room_stream.view(conn, object(), _round_row())["throughput_bps"] == 100
    engine = _Engine({"throughput_bps": 1, "first_pass": True})
    assert room_stream.view(conn, engine, _round_row(wave=None))["throughput_bps"] == 100
    assert engine.asked == []                                 # no wave id: the engine is not asked about "None"


def test_a_live_rate_of_zero_is_a_measurement_and_is_not_replaced_by_the_kept_one(conn):
    _wave_row(conn, "kept", "2026-01-01T10:00:00+00:00", _chunk(sent_bps=8000))
    assert room_stream.view(conn, _Engine({"throughput_bps": 0, "first_pass": True}), _round_row())["throughput_bps"] == 0
