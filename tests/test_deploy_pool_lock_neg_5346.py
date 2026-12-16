"""#5346 -- negative control for `deploy/security-pool-lock.py`.

The reader of `security-pool.json` is the one place that decides whether a signed release carries a
security pool, and what its hash is.  `test_security_pool_1411.py` pins the happy line and ten bad
values; this file pins what a mutation run showed was still free: the exact line, which field a
refusal names, every boundary of the size and the date, and the two ways of calling it wrong.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
LOCK_PY = ROOT / "deploy" / "security-pool-lock.py"
DAY = "2026-10-15"
ASSET = f"imagesrv-security-pool-{DAY}.tar"
SHA = "0123456789abcdef" * 4
GOOD = {"asset": ASSET, "sha256": SHA, "size": 1234, "date": DAY}


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(LOCK_PY), *args], capture_output=True, text=True,
                          encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)


def _lock(tmp_path: Path, doc) -> subprocess.CompletedProcess:
    path = tmp_path / "security-pool.json"
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")
    return _run(str(path))


def _refused(done: subprocess.CompletedProcess) -> str:
    assert done.returncode == 2, (done.stdout, done.stderr)
    assert done.stdout == ""
    lines = done.stderr.splitlines()
    assert len(lines) == 1 and lines[0].startswith("security-pool.json is not valid: "), done.stderr
    return lines[0].removeprefix("security-pool.json is not valid: ")


def test_the_answer_is_exactly_one_line_of_four_fields_and_nothing_on_stderr(tmp_path):
    done = _lock(tmp_path, GOOD)
    assert (done.returncode, done.stdout, done.stderr) == (0, f"{ASSET} {SHA} 1234 {DAY}\n", "")


def test_a_size_of_one_byte_is_the_smallest_pool(tmp_path):
    done = _lock(tmp_path, GOOD | {"size": 1})
    assert done.returncode == 0 and done.stdout.split()[2] == "1", done.stderr


def test_the_fields_may_come_in_any_order_and_other_keys_are_ignored(tmp_path):
    text = json.dumps({"suite": "trixie-security", "date": DAY, "size": 7, "sha256": SHA, "asset": ASSET})
    assert _lock(tmp_path, text).stdout == f"{ASSET} {SHA} 7 {DAY}\n"


@pytest.mark.parametrize("args", [[], ["a.json", "b.json"], ["a.json", "b.json", "c.json"]])
def test_a_wrong_number_of_arguments_is_usage_and_exit_2(args):
    done = _run(*args)
    assert done.returncode == 2 and done.stdout == ""
    assert done.stderr == "usage: security-pool-lock.py <security-pool.json>\n"


def test_a_file_that_is_not_there_is_refused_not_read_as_no_pool(tmp_path):
    done = _run(str(tmp_path / "nope.json"))
    reason = _refused(done)
    assert "nope.json" in reason


def test_a_directory_instead_of_a_file_is_refused(tmp_path):
    _refused(_run(str(tmp_path)))


def test_bytes_that_are_not_utf8_are_refused(tmp_path):
    path = tmp_path / "security-pool.json"
    path.write_bytes(b'{"asset": "\xff\xfe"}')
    _refused(_run(str(path)))


@pytest.mark.parametrize("doc", ["[]", '"text"', "5", "null", "true", '[{"asset": "x"}]'])
def test_a_document_that_is_not_an_object_says_so(tmp_path, doc):
    assert _refused(_lock(tmp_path, doc)) == "not a JSON object"


def test_a_document_that_is_not_json_is_refused(tmp_path):
    reason = _refused(_lock(tmp_path, "{'asset': 1}"))
    assert "Expecting" in reason or "line 1" in reason


@pytest.mark.parametrize("field", ["asset", "sha256", "size", "date"])
def test_a_missing_field_is_refused_and_named(tmp_path, field):
    doc = {k: v for k, v in GOOD.items() if k != field}
    assert _refused(_lock(tmp_path, doc)) == f"{field}: None"


@pytest.mark.parametrize(("field", "value"), [
    ("asset", ""), ("asset", 5), ("asset", ["x"]),
    ("asset", "imagesrv-security-pool-2026-10-15.tar.sig"),
    ("asset", "x-imagesrv-security-pool-2026-10-15.tar"),
    ("asset", "imagesrv-security-pool-2026-1-15.tar"),
    ("asset", "imagesrv-security-pool-26-10-15.tar"),
    ("asset", "IMAGESRV-SECURITY-POOL-2026-10-15.tar"),
    ("asset", "imagesrv-security-pool-2026-10-15.tar/x"),
    ("asset", "imagesrv-security-pool-2026-10-15xtar"),
    ("asset", ASSET + "\n"),
    ("sha256", ""), ("sha256", "a" * 65), ("sha256", "a" * 63), ("sha256", "g" * 64), ("sha256", 5), ("sha256", 10**63), ("sha256", "A" * 64), ("sha256", "a" * 63 + "F"),
    ("sha256", "0x" + "a" * 62), ("sha256", " " + "a" * 63),
    ("sha256", "a" * 64 + "\n"),
    ("size", 0), ("size", -1), ("size", True), ("size", False), ("size", 1.0), ("size", 12.5),
    ("size", "1234"), ("size", None), ("size", [1]),
])
def test_a_bad_field_is_refused_and_the_message_names_the_field_and_the_value(tmp_path, field, value):
    assert _refused(_lock(tmp_path, GOOD | {field: value})) == f"{field}: {value!r}"


@pytest.mark.parametrize("value", [20261015, None, True, ["2026-10-15"]])
def test_a_date_that_is_not_text_is_refused_and_named(tmp_path, value):
    assert _refused(_lock(tmp_path, GOOD | {"date": value})) == f"date: {value!r}"


@pytest.mark.parametrize("day", ["2026-13-01", "2026-02-30", "2026-10-32", "0000-00-00", "2026-00-10"])
def test_a_day_that_is_not_on_the_calendar_is_refused_even_when_the_asset_carries_the_same_digits(tmp_path, day):
    """The shape of the asset name and of the date are both satisfied here; only the calendar says no."""
    reason = _refused(_lock(tmp_path, GOOD | {"asset": f"imagesrv-security-pool-{day}.tar", "date": day}))
    assert "does not match" not in reason and reason, reason


@pytest.mark.parametrize("value", ["", "tomorrow", "15-10-2026", "2026-1-5", "2026/10/15"])
def test_a_date_that_is_not_written_as_a_day_is_refused(tmp_path, value):
    assert _refused(_lock(tmp_path, GOOD | {"date": value}))


@pytest.mark.parametrize("value", ["20261015", "2026-W42-4"])
def test_a_date_python_reads_but_that_is_not_year_month_day_is_refused(tmp_path, value):
    """`date.fromisoformat` takes both of these as 2026-10-15 (Python 3.11 and later); the lock is
    written as YYYY-MM-DD and the asset name carries it that way, so only that form passes."""
    assert _refused(_lock(tmp_path, GOOD | {"date": value})) == f"date {value!r} does not match asset {ASSET!r}"


def test_a_date_that_is_a_real_day_but_not_the_day_of_the_asset_is_refused(tmp_path):
    reason = _refused(_lock(tmp_path, GOOD | {"date": "2026-10-16"}))
    assert reason == f"date '2026-10-16' does not match asset {ASSET!r}"


def test_the_day_of_the_asset_is_what_the_date_must_be_not_any_day_inside_it(tmp_path):
    other = "imagesrv-security-pool-2026-10-14.tar"
    assert _refused(_lock(tmp_path, GOOD | {"asset": other})).startswith("date '2026-10-15' does not match")


def test_a_lowercase_hex_digest_of_any_digits_is_accepted(tmp_path):
    for sha in ("0" * 64, "f" * 64, "9" * 64):
        done = _lock(tmp_path, GOOD | {"sha256": sha})
        assert done.returncode == 0 and done.stdout.split()[1] == sha, done.stderr


@pytest.mark.skipif(os.name == "nt", reason="the C locale")
def test_the_file_is_read_as_utf8_whatever_the_locale_says(tmp_path):
    path = tmp_path / "security-pool.json"
    path.write_text(json.dumps(GOOD | {"note": "א"}, ensure_ascii=False), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LC_", "LANG", "PYTHON"))} | {"LC_ALL": "C"}
    done = subprocess.run([sys.executable, "-I", "-X", "utf8=0", str(LOCK_PY), str(path)], capture_output=True,
                          text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False, env=env)
    assert (done.returncode, done.stdout) == (0, f"{ASSET} {SHA} 1234 {DAY}\n"), done.stderr
