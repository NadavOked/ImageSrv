"""#3675: the brain's decision history as the input of `min_free_gb`, behind a flag that is off by default.

The stored setting and the brain's history are made to disagree on purpose (the user set 40 through the console, then the stored value
was written straight to 25), so the answer says where it was read from. Off (default): the stored setting, as always. On: what the user
last decided, from `brain_decisions`. On with no decision in the history: the stored setting, never a guess and never the default over
a stored value. Not proved here: a real server with the flag on (needs:metal).
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from server.db import set_setting
from server.library import minfree


def test_off_reads_the_stored_setting_on_reads_the_brain(server):
    conn = server["ctx"].conn
    assert server["admin"].post("/api/console/settings", json={"min_free_gb": 40}).status_code == 200
    set_setting(conn, minfree.SETTING, "25")            # the stored value moved without a decision
    assert minfree.min_free_gb(conn) == 25              # flag off: the old reader
    set_setting(conn, minfree.BRAIN_INPUT_FLAG, "true")
    assert minfree.min_free_gb(conn) == 40              # flag on: what the user last decided


def test_on_without_a_decision_falls_back_to_the_stored_setting(server):
    conn = server["ctx"].conn
    set_setting(conn, minfree.SETTING, "25")
    set_setting(conn, minfree.BRAIN_INPUT_FLAG, "true")
    assert minfree.min_free_gb(conn) == 25


def test_the_flag_is_off_unless_it_says_true(server):
    conn = server["ctx"].conn
    assert server["admin"].post("/api/console/settings", json={"min_free_gb": 40}).status_code == 200
    set_setting(conn, minfree.SETTING, "25")
    for value in ("false", "1", "True", ""):
        set_setting(conn, minfree.BRAIN_INPUT_FLAG, value)
        assert minfree.min_free_gb(conn) == 25, value
