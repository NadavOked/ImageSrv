"""#5264 -- בקרה שלילית ל-`server/brain/share_ask.py` (שאלת חלוקת המקום): `detail` על גבולות הצורה, ו-`open_share` ישירות מול חיבור
SQLite אמיתי (הטסט הקיים, `test_share_ask_2976`, עובר דרך שרת מלא ולכן איטי).
"""

from __future__ import annotations

import pytest

from server import db
from server.brain import ask, share_ask

MAC = "aa:bb:cc:dd:ee:01"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "share.db")
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO groups (id, label, role, sort) VALUES ('cloners', 'x', 'cloner', 1)")
    c.commit()
    return c


def _machine(conn, mac=MAC, suffix="cloner-3"):
    conn.execute("INSERT INTO machines (mac, suffix, group_id, added_at) VALUES (?, ?, 'cloners', 't')", (mac, suffix))
    conn.commit()


def _round(conn, mac=MAC, state="active", created="2026-01-01T00:00:00", rid="round-1", sid="wave-1"):
    conn.execute("INSERT INTO room_rounds (id, image_id, target_drives, state, wave_session_id, opened_by, created_at)"
                 " VALUES (?, 'img', 1, ?, ?, 'x', ?)", (rid, state, sid, created))
    conn.execute("INSERT OR IGNORE INTO session_members (session_id, mac, updated_at) VALUES (?, ?, 't')", (sid, mac))
    conn.commit()


# --- the constants ---------------------------------------------------------------------------------------------------


def test_the_constants_and_the_two_options_are_what_the_cloner_agent_expects():
    assert (share_ask.POINT, share_ask.TTL_S, share_ask.SPLIT, share_ask.SKIP, share_ask.MAX_ROWS) == ("SHARE", 1800, "split", "skip", 16)
    assert [(o.id, o.label_he, o.outcome_he) for o in share_ask.OPTIONS] == [
        ("split", "אשר וכתוב", "החלוקה אושרה, והדיסק ייכתב"), ("skip", "דלג", "הדיסק לא ייכתב")]


# --- detail ---------------------------------------------------------------------------------------------------------


def test_a_gigabyte_is_one_decimal_of_a_thousand_million_bytes():
    assert share_ask._gb("107000000000") == "107.0 GB" and share_ask._gb("0") == "0.0 GB" and share_ask._gb("1550000000") == "1.6 GB"


def test_each_row_says_the_disk_the_partition_and_what_it_becomes():
    assert share_ask.detail(["2|1|107000000000|107000000000", "2|3|60000000000|160000000000"]) == (
        "דיסק 2 · מחיצה 1: 107.0 GB במקום 107.0 GB\nדיסק 2 · מחיצה 3: 160.0 GB במקום 60.0 GB")


def test_a_row_of_port_zero_has_no_disk_prefix_and_a_leading_zero_is_a_number():
    assert share_ask.detail(["0|4|1000000000|2000000000"]) == "מחיצה 4: 2.0 GB במקום 1.0 GB"
    assert share_ask.detail(["007|08|1000000000|2000000000"]) == "דיסק 7 · מחיצה 8: 2.0 GB במקום 1.0 GB"


def test_from_one_to_sixteen_rows_are_a_question_and_anything_else_is_not():
    row = "1|1|1|1"
    assert share_ask.detail([row] * 16).count("\n") == 15
    assert share_ask.detail([row]) is not None
    assert share_ask.detail([]) is None and share_ask.detail([row] * 17) is None


@pytest.mark.parametrize("rows", [None, "1|1|1|1", ("1|1|1|1",), {"a": "1|1|1|1"}, 5])
def test_rows_that_are_not_a_list_are_not_a_question(rows):
    assert share_ask.detail(rows) is None


@pytest.mark.parametrize("raw", ["1|1|1", "1|1|1|1|1", "", "|1|1|1", "1|1|1|", "a|1|1|1", "1|a|1|1", "1|1|a|1", "1|1|1|a", "1|1|1|-1", "1|1|1|1.5",
                                 "1|1|1| 1", "1|1|1|١", "1|1|1|" + "1" * 16, 7, None, ["1|1|1|1"]])
def test_a_row_that_is_not_four_ascii_digit_fields_of_at_most_fifteen_makes_the_whole_question_not_open(raw):
    assert share_ask.detail(["1|1|1|1", raw]) is None


def test_a_field_of_exactly_fifteen_digits_is_still_a_number():
    assert share_ask.detail(["1|1|" + "9" * 15 + "|" + "9" * 15]) is not None


# --- the round of a cloner ---------------------------------------------------------------------------------------------


def test_the_round_of_a_cloner_is_its_newest_active_round_with_it_as_a_member(conn):
    assert share_ask._round_of(conn, MAC) is None
    _round(conn, state="closed", rid="old", sid="w0", created="2026-01-01T00:00:00")
    assert share_ask._round_of(conn, MAC) is None
    _round(conn, rid="r1", sid="w1", created="2026-01-02T00:00:00")
    _round(conn, rid="r2", sid="w2", created="2026-01-03T00:00:00")
    _round(conn, mac="aa:bb:cc:dd:ee:99", rid="r3", sid="w3", created="2026-01-04T00:00:00")
    assert share_ask._round_of(conn, MAC) == "r2"
    assert share_ask._round_of(conn, "aa:bb:cc:dd:ee:77") is None


# --- open_share -------------------------------------------------------------------------------------------------------------


def test_a_registered_cloner_with_good_rows_opens_the_question_in_enforce_mode(conn):
    _machine(conn)
    _round(conn)
    ask_id = share_ask.open_share(conn, MAC, ["2|1|107000000000|107000000000"])
    assert isinstance(ask_id, int)
    row = dict(conn.execute("SELECT * FROM brain_asks WHERE id = ?", (ask_id,)).fetchone())
    assert (row["point"], row["mode"], row["safe_default"], row["state"]) == ("SHARE", "enforce", "skip", "open")
    assert row["title_he"] == "ממתין לאישור חלוקת המקום במשכפל-3"
    assert row["detail_he"] == "דיסק 2 · מחיצה 1: 107.0 GB במקום 107.0 GB"
    assert (row["entity_kind"], row["entity_key"], row["round_id"]) == ("machine", MAC, "round-1")
    assert '"split"' in row["options_json"] and '"skip"' in row["options_json"]
    assert ask.resolution(conn, ask_id).state == "open"


def test_a_cloner_with_an_old_style_name_is_named_by_it(conn):
    _machine(conn, suffix="old-name")
    ask_id = share_ask.open_share(conn, MAC, ["1|1|1|1"])
    row = conn.execute("SELECT title_he, round_id FROM brain_asks WHERE id = ?", (ask_id,)).fetchone()
    assert row["title_he"] == "ממתין לאישור חלוקת המקום במחשב שיכפול old-name" and row["round_id"] is None


def test_a_cloner_that_is_not_registered_or_with_bad_rows_opens_nothing(conn):
    assert share_ask.open_share(conn, MAC, ["1|1|1|1"]) is None
    _machine(conn)
    assert share_ask.open_share(conn, MAC, ["1|1|1"]) is None
    assert share_ask.open_share(conn, MAC, None) is None
    assert conn.execute("SELECT COUNT(*) FROM brain_asks").fetchone()[0] == 0


def test_asking_again_while_it_is_open_gives_the_same_question(conn):
    _machine(conn)
    first = share_ask.open_share(conn, MAC, ["1|1|1|1"])
    assert share_ask.open_share(conn, MAC, ["1|1|1|1"]) == first
    assert conn.execute("SELECT COUNT(*) FROM brain_asks").fetchone()[0] == 1
