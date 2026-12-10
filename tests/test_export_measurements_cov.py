"""כיסוי tools/export-measurements.py (#2038) בתוך התהליך.

`test_export_measurements_2038.py` מריץ אותו כתהליך-בן מול מסד נתונים אמיתי, ושם הראיה ש"אין מזהים בפלט". כיסוי אינו
רואה תהליך-בן, ולכן כאן אותן הכרעות בקריאה ישירה על אותו מסד (`make_db` משם), ועוד מה שנתוני שטח אמיתיים עושים:
JSON פגום, תאריך פגום, ערכים שאינם מספרים, וטבלאות שגרסת שרת ישנה לא מכירה.
"""

from __future__ import annotations

import csv
import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

from test_export_measurements_2038 import MAC, SERIAL, make_db

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "export-measurements.py"
_spec = importlib.util.spec_from_file_location("export_measurements_under_test", SCRIPT)
em = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(em)


def test_json_and_time_helpers_turn_garbage_into_none_never_a_crash():
    assert em._json('{"a": 1}') == {"a": 1}
    assert em._json("") is None and em._json(None) is None
    assert em._json("{broken") is None and em._json(5) is None
    assert em._t("2026-10-25T09:00:00Z").hour == 9
    assert em._t("2026-10-25T09:00:00+00:00").year == 2026
    assert em._t("yesterday") is None and em._t(None) is None
    assert em._cell(None) == "" and em._cell(0) == 0       # empty is "not measured", which is not zero


def test_main_exports_the_row_the_database_holds_and_says_how_many(tmp_path, capsys):
    path = make_db(tmp_path / "imagesrv.db")
    out = tmp_path / "m.csv"
    assert em.main(["--db", str(path), "--out", str(out)]) == 0
    assert f"1 waves written to {out}" in capsys.readouterr().out
    [row] = list(csv.DictReader(out.open(encoding="utf-8")))
    assert row["wave"] == "1" and row["machines"] == "1" and row["drive_mb_s_median"] == "62.0"
    assert (row["receive_drops"], row["sent_gb"], row["duration_s"]) == ("7", "19.5", "312")


def test_an_identifier_in_a_cell_refuses_and_writes_nothing(tmp_path, capsys):
    out = tmp_path / "m.csv"
    path = make_db(tmp_path / "imagesrv.db", model=f"WDC {SERIAL}0")
    assert em.main(["--db", str(path), "--out", str(out)]) == 1
    assert "contains an identifier this database knows" in capsys.readouterr().err and not out.exists()
    path2 = make_db(tmp_path / "b.db", model="nic aa:bb:cc:dd:ee:99")
    assert em.main(["--db", str(path2), "--out", str(out)]) == 1
    assert "looks like a MAC or an IP" in capsys.readouterr().err and not out.exists()


def test_a_missing_or_unreadable_database_is_exit_two_and_no_closed_wave_is_exit_one(tmp_path, capsys):
    assert em.main(["--db", str(tmp_path / "nope.db"), "--out", str(tmp_path / "m.csv")]) == 2
    assert "no such database" in capsys.readouterr().err
    bad = tmp_path / "bad.db"
    bad.write_text("not sqlite", encoding="utf-8")
    assert em.main(["--db", str(bad), "--out", str(tmp_path / "m.csv")]) == 2
    assert "cannot read" in capsys.readouterr().err
    failed = make_db(tmp_path / "f.db", state="failed")
    assert em.main(["--db", str(failed), "--out", str(tmp_path / "m.csv")]) == 1
    assert "no closed multicast wave" in capsys.readouterr().err and not (tmp_path / "m.csv").exists()


def test_the_connection_the_export_reads_through_refuses_a_write(tmp_path, monkeypatch, capsys):
    """#2038: `mode=ro` is what makes "never writes to the database" a property of the tool, not of today's SELECTs.

    `test_the_export_never_writes_to_the_database` passes with `mode=ro` removed, because the tool only reads. So the read
    is made to also try a write: through a read-only connection it is refused (exit 2, nothing written, database untouched);
    through an ordinary one it would go through and the export would end 0.
    """
    path = make_db(tmp_path / "imagesrv.db")
    before = path.read_bytes()
    real_rows = em.rows

    def rows_that_also_tries_to_write(conn):
        conn.execute("CREATE TABLE sneaked_in (x)")
        return real_rows(conn)

    monkeypatch.setattr(em, "rows", rows_that_also_tries_to_write)
    out = tmp_path / "m.csv"
    assert em.main(["--db", str(path), "--out", str(out)]) == 2
    assert "readonly" in capsys.readouterr().err and not out.exists()
    assert path.read_bytes() == before


# ---- rows() on data a real server wrote badly --------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE sessions (id TEXT, kind TEXT, state TEXT, started_at TEXT, closed_at TEXT);
CREATE TABLE wave_rates (session_id TEXT, stream TEXT, drops TEXT, delivered TEXT);
CREATE TABLE drive_rates (session_id TEXT, model TEXT, serial TEXT, rate_bps REAL);
CREATE TABLE session_members (session_id TEXT, mac TEXT);
"""


def _conn(tmp_path, statements):
    path = tmp_path / "x.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    for sql, params in statements:
        conn.execute(sql, params)
    conn.commit()
    conn.close()
    ro = sqlite3.connect(path)
    ro.row_factory = sqlite3.Row
    return ro


def _wave(sid, started, closed, stream="{}", drops="{}", delivered="{}"):
    return [("INSERT INTO sessions VALUES (?, 'multicast', 'closed', ?, ?)", (sid, started, closed)),
            ("INSERT INTO wave_rates VALUES (?, ?, ?, ?)", (sid, stream, drops, delivered))]


def test_rows_leaves_a_cell_empty_when_the_measurement_is_missing_or_malformed(tmp_path):
    conn = _conn(tmp_path, _wave("s1", "2026-10-25T09:00:00", None, stream="{}", drops="{broken", delivered='{"m": 5}')
                 + [("INSERT INTO drive_rates VALUES ('s1', NULL, NULL, 50000000)", ())])
    [row] = em.rows(conn)
    assert row["month"] == "2026-10" and row["duration_s"] is None                # no end time
    assert row["drawers"] is None and row["drawers_failed"] is None and row["receive_drops"] is None
    assert row["sent_gb"] is None and row["stream_mb_s"] is None and row["loss_blocks"] is None
    assert row["drive_models"] is None and row["drive_mb_s_min"] == 50.0 and row["machines"] == 0


def test_rows_counts_only_integer_loss_and_numeric_rates_and_sums_across_machines(tmp_path):
    conn = _conn(tmp_path, _wave(
        "s1", "2026-10-25T09:00:00Z", "2026-10-25T09:10:00Z",
        stream='{"sent_bytes": 2e9, "stream_bps": 8e7, "loss_blocks": "x", "ended": "send_done"}',
        drops='{"a": {"rcvbuf": 1, "inerrors": 2, "failed_drawers": 1}, "b": {"rcvbuf": "n", "failed_drawers": 2}, "c": 9}',
        delivered='{"a": {"drawers": 2, "done": 1}, "b": {"drawers": 1, "done": 1}, "c": "x"}')
        + [("INSERT INTO drive_rates VALUES ('s1', 'M1', 'S1', 40000000)", ()),
           ("INSERT INTO drive_rates VALUES ('s1', 'M1', 'S2', 60000000)", ()),
           ("INSERT INTO drive_rates VALUES ('s1', 'M2', 'S3', 80000000)", ()),
           ("INSERT INTO session_members VALUES ('s1', 'xx')", ())])
    [row] = em.rows(conn)
    assert (row["drawers"], row["drawers_done"], row["drawers_failed"]) == (3, 2, 3)
    assert row["receive_drops"] == 3 and row["loss_blocks"] is None
    assert (row["sent_gb"], row["stream_mb_s"], row["duration_s"], row["ended"]) == (2.0, 80.0, 600, "send_done")
    assert row["drive_models"] == "M1;M2" and row["drive_mb_s_median"] == 60.0 and row["machines"] == 1


def test_known_identifiers_skips_short_values_and_tables_this_server_version_lacks(tmp_path):
    conn = _conn(tmp_path, [("INSERT INTO drive_rates VALUES ('s', 'm', 'ABC', 1)", ()),
                            ("INSERT INTO drive_rates VALUES ('s', 'm', 'LongSerial9', 1)", ()),
                            ("INSERT INTO session_members VALUES ('s', 'AA:BB:CC:00:00:01')", ())])
    # disk_inventory and machines do not exist in this schema: OperationalError, and the rest still counts
    assert em.known_identifiers(conn) == {"longserial9", "aa:bb:cc:00:00:01"}


def test_check_looks_at_every_cell_of_every_row():
    clean = {"wave": 1, "month": "2026-10", "drive_models": "WD Blue"}
    em.check([clean], {"s3cr3t-serial"})
    with pytest.raises(em.Refused, match="wave 2, column drive_models: contains an identifier"):
        em.check([clean, dict(clean, wave=2, drive_models="WD S3CR3T-SERIAL")], {"s3cr3t-serial"})
    with pytest.raises(em.Refused, match="looks like a MAC or an IP"):
        em.check([dict(clean, month="10.1.2.3")], set())
    with pytest.raises(em.Refused, match="looks like a MAC or an IP"):
        em.check([dict(clean, drive_models="00-11-22-33-44-55")], set())


def test_running_the_file_as_a_script_exits_with_the_mains_code(tmp_path, monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["export-measurements.py", "--db", str(tmp_path / "no.db"), "--out", str(tmp_path / "o.csv")])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
