"""#3118, first slice: `tools/dev/touch_score.py` computes the touch-map score from the file.

The definition is the one locked in #3118: score = rows that are measured (`measured = Y`) AND not
swallowed (`logged != S`), over all rows. Exit code alone (`P`) is not a measurement. The tool must also
refuse what it cannot read (exit 2, no score line), and a number without its source (principle 5b).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "tools" / "dev" / "touch_score.py"
HEADER = "id\tdomain\tfile\tline\ttouch\top\tmeasured\tlogged\tdecides\trisk\tnote\n"


def _row(i: str, measured: str, logged: str, decides: str) -> str:
    return f"{i}\tdisk\tf.sh\t1\tx\twrite\t{measured}\t{logged}\t{decides}\tL\t-\n"


def _run(tmp_path: Path, text: str, *extra: str) -> subprocess.CompletedProcess:
    tsv = tmp_path / "map.tsv"
    tsv.write_text(text, encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(TOOL), str(tsv), *extra],
        capture_output=True, stdin=subprocess.DEVNULL, timeout=60, encoding="utf-8",
    )


def test_the_score_counts_measured_and_not_swallowed_over_all_rows(tmp_path):
    rows = [
        _row("A1", "Y", "Y", "Y"),   # measured, said: counts
        _row("A2", "Y", "S", "N"),   # measured but swallowed: does not count
        _row("A3", "P", "Y", "Y"),   # exit code only: not a measurement
        _row("A4", "N", "S", "N"),   # swallowed, nobody decides on it
        _row("A5", "Y", "P", "Y"),   # measured, exit code logged: counts (logged is not S)
        _row("A6", "N", "Y", "Y"),
        _row("A7", "?", "?", "?"),   # unclassified: reported, never folded
        _row("A8", "N", "S", "Y"),
    ]
    out = _run(tmp_path, HEADER + "".join(rows), "--source", "fixture")
    assert out.returncode == 0, out.stderr
    assert "מקור: fixture" in out.stdout
    assert "2/8 = 25.0%" in out.stdout, out.stdout
    assert "נמדדות (Y): 3 · נבלעות (S): 3 · נבלעות וגם איש לא מחליט: 2" in out.stdout, out.stdout
    assert "לא סווגו (? ב-measured או ב-logged): 1" in out.stdout, out.stdout


def test_a_number_without_its_source_is_refused(tmp_path):
    out = _run(tmp_path, HEADER + _row("A1", "Y", "Y", "Y"))
    assert out.returncode == 2
    assert "מקור" not in out.stdout and "%" not in out.stdout


def test_what_cannot_be_read_is_not_computed_never_zero(tmp_path):
    cases = {
        "empty": HEADER,
        "no columns": "a\tb\n1\t2\n",
        "bad value": HEADER + _row("A1", "yes", "Y", "Y"),
        "bad logged": HEADER + _row("A1", "Y", "Z", "Y"),
    }
    for name, text in cases.items():
        out = _run(tmp_path, text, "--source", "fixture")
        assert out.returncode == 2, (name, out.stdout, out.stderr)
        assert "%" not in out.stdout, (name, out.stdout)
        assert "לא חושב" in out.stderr, (name, out.stderr)


def test_a_missing_file_is_not_computed(tmp_path):
    out = subprocess.run(
        [sys.executable, str(TOOL), str(tmp_path / "nope.tsv"), "--source", "x"],
        capture_output=True, stdin=subprocess.DEVNULL, timeout=60, encoding="utf-8",
    )
    assert out.returncode == 2
    assert "לא חושב" in out.stderr and "%" not in out.stdout
