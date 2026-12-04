"""#4611: a JSON column of `wave_rates` that is valid JSON but not an object refuses by name, it does not crash.

`stream`, `drops` and `delivered` are objects when this server writes them. A list, a number or a string there means the
database came from somewhere else, so the tool says which wave and which column (exit 1, nothing written) and not an
`AttributeError` out of `.get`. "Not measured" (empty, `null`, unreadable JSON) stays an empty cell, as before.
"""

from __future__ import annotations

import csv
import importlib.util
import sqlite3
from pathlib import Path

import pytest

from test_export_measurements_2038 import make_db

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("export_measurements_under_test_4611", REPO / "tools" / "export-measurements.py")
em = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(em)


def _set(path: Path, **columns: str) -> None:
    conn = sqlite3.connect(path)
    for column, value in columns.items():
        conn.execute(f"UPDATE wave_rates SET {column} = ?", (value,))
    conn.commit()
    conn.close()


@pytest.mark.parametrize("column", ["stream", "drops", "delivered"])
@pytest.mark.parametrize("value", ["[1, 2]", "5", '"text"', "[]", "0", "true"])
def test_a_json_value_that_is_not_an_object_refuses_by_column_and_writes_nothing(tmp_path, capsys, column, value):
    path = make_db(tmp_path / "imagesrv.db")
    _set(path, **{column: value})
    out = tmp_path / "m.csv"
    assert em.main(["--db", str(path), "--out", str(out)]) == 1
    err = capsys.readouterr().err
    assert f"wave 1, column {column}: JSON that is not an object" in err and "refused, nothing written" in err
    assert not out.exists()


def test_the_two_columns_from_the_issue_together_still_name_a_column(tmp_path, capsys):
    path = make_db(tmp_path / "imagesrv.db")
    _set(path, stream="[1, 2]", delivered="5")
    assert em.main(["--db", str(path), "--out", str(tmp_path / "m.csv")]) == 1
    assert "wave 1, column stream: JSON that is not an object (list)" in capsys.readouterr().err


def test_a_missing_or_unreadable_column_is_still_an_empty_cell_not_a_refusal(tmp_path, capsys):
    path = make_db(tmp_path / "imagesrv.db")
    _set(path, stream="null", drops="{broken", delivered="")
    out = tmp_path / "m.csv"
    assert em.main(["--db", str(path), "--out", str(out)]) == 0
    [row] = list(csv.DictReader(out.open(encoding="utf-8")))
    assert row["sent_gb"] == "" and row["receive_drops"] == "" and row["drawers"] == ""
    assert "refused" not in capsys.readouterr().err
