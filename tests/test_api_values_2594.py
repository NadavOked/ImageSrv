"""#2594 (פרוסה): ערכי העזר של `console/api.py` יושבים ב-`api_values.py`, ו-`api` ממשיך לחשוף אותם בשמם."""

import pytest
from fastapi import HTTPException

from server.console import api, api_values
from server.db import connect


def test_api_exposes_the_moved_names_as_the_same_objects():
    for name in ("TEXT_FIELD_MAX", "_csv_cell", "_drawer_count", "_reported_drawer_count", "_text_field_ok"):
        assert getattr(api, name) is getattr(api_values, name), name


def test_csv_cell_quotes_a_formula_start_and_leaves_the_rest():
    assert api._csv_cell("=1+1") == "'=1+1"
    assert api._csv_cell("\tx") == "'\tx"
    assert api._csv_cell("plain") == "plain"
    assert api._csv_cell(7) == 7


def test_drawer_count_accepts_one_to_eight_and_refuses_the_rest():
    assert api._drawer_count(None) is None
    assert api._drawer_count("3") == 3
    for bad in (0, 9, "x"):
        with pytest.raises(HTTPException) as e:
            api._drawer_count(bad)
        assert e.value.status_code == 400


def test_text_field_cap():
    api._text_field_ok("x" * api.TEXT_FIELD_MAX, "שם")
    with pytest.raises(HTTPException) as e:
        api._text_field_ok("x" * (api.TEXT_FIELD_MAX + 1), "שם")
    assert e.value.status_code == 400


def test_reported_drawer_count_reads_the_port_count_from_the_last_inventory(tmp_path):
    conn = connect(tmp_path / "t.db").connection
    assert api._reported_drawer_count(conn, "not-a-mac") is None
    assert api._reported_drawer_count(conn, "aa:bb:cc:dd:ee:01") is None
    conn.execute("INSERT INTO net_devices (mac, disks_json) VALUES (?, ?)",
                 ("aa:bb:cc:dd:ee:02", '[{"port": 1}, {"port": 1}, {"port": 2}]'))
    assert api._reported_drawer_count(conn, "aa:bb:cc:dd:ee:02") == 2
