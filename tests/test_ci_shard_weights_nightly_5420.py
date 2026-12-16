"""#5420 -- the nightly says how much of the collected test files the shard weights table knows, and prints a rebuilt one below 90%.

`ci_shard_weights.json` went stale twice (#4120, #5417): files added after it was built go by hash, and nobody noticed until
`test_ci_shard_balance_4117` fell on main. `ci_shard.py candidate`, run by the `weights` job of nightly.yml on the shards' own
evidence, measures the share, and below `REBUILD_BELOW` prints the table between two markers with its sha256, for an agent to read
back from the log and open the PR with. What must hold:

  * 90% or more: no table is printed (the boundary itself is "no rebuild");
  * below: the table printed is the one `weigh` builds, its sha256 is the sum of the bytes between the markers, and its `source`
    names the run, the commit and "without --cov";
  * anything missing or partial -- a shard that did not run or did not finish on this commit, a junit that cannot be read or tied
    to a file, an empty serial phase, a collection that shrank, a table too big to read back -- is `NOT BUILT: <why>`, exit 2, and
    NO table between the markers (principle 5: never a table with holes in it);
  * the workflow stays `contents: read`: it cannot write, and says so.

Negative control: the `candidate` subcommand and the `weights` job back to main -- the tests below fail on the value they read.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
# ci_shard.py is the one public file of tools/git/ (it is in [public]); the directory is not, so the path is taken from the file,
# as test_ci_shard_2952.py does.
CI_SHARD = ROOT / "tools" / "git" / "ci_shard.py"
sys.path.insert(0, str(CI_SHARD.parent))
import ci_shard

SHA = "0123456789abcdef0123456789abcdef01234567"
NAME = "gate-py3.13-shard"
N = 2
NIGHTLY = (ROOT / ".github" / "workflows" / "nightly.yml").read_text(encoding="utf-8")


def _files(count: int) -> list[str]:
    return [f"tests/test_f{i:02d}.py" for i in range(count)]


def _junit(path: Path, cases: list[tuple[str, float]]) -> None:
    rows = "".join(f'<testcase classname="{c}" name="test_a" time="{t}"/>' for c, t in cases)
    path.write_text(f'<?xml version="1.0"?><testsuites><testsuite name="pytest">{rows}</testsuite></testsuites>', encoding="utf-8")


def _evidence(tmp_path: Path, collected: list[str], serial: float = 2.0, ran: list[str] | None = None) -> Path:
    """What the shards upload: per shard collected.txt, run-parallel.xml, run-serial.xml and `finished`.
    The files are dealt over the shards by position; `ran` are the files that produced a junit entry (default: all)."""
    root = tmp_path / "shards"
    ran = collected if ran is None else ran
    for k in range(1, N + 1):
        d = root / f"{NAME}-{k}"
        d.mkdir(parents=True)
        mine = collected[k - 1::N]
        (d / "collected.txt").write_text("".join(f"{f}::test_a\n" for f in mine), encoding="utf-8")
        _junit(d / "run-parallel.xml", [(f[:-3].replace("/", "."), 1.5) for f in mine if f in ran])
        _junit(d / "run-serial.xml", [("tests.test_f00", serial)] if k == 1 and serial else [])
        (d / "finished").write_text(SHA + "\n", encoding="utf-8")
    return root


def _table(tmp_path: Path, known: list[str], workers: int = 4) -> Path:
    path = tmp_path / "table.json"
    path.write_text(json.dumps({"files": {f: 1.0 for f in known}, "serial_s": 9.0, "source": "old", "workers": workers}), encoding="utf-8")
    return path


def _tests_dir(tmp_path: Path, names: list[str]) -> Path:
    d = tmp_path / "proj" / "tests"
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / Path(n).name).write_text("", encoding="utf-8")
    return d


def _candidate(tmp_path: Path, capsys, root: Path, table: Path, tests: Path | None = None, **extra) -> tuple[int, str, str]:
    summary = tmp_path / "summary.md"
    args = ["candidate", "--dir", str(root), "--name", NAME, "--shards", str(N), "--sha", SHA, "--table", str(table),
            "--tests", str(tests or _tests_dir(tmp_path, [])), "--run", "48999000111", "--repo", "NadavOked/ImageSrv",
            "--env", "GitHub ubuntu-24.04 runners, Python 3.13 only, nightly, without --cov", "--today", "13/12/2026",
            "--summary", str(summary)]
    rc = ci_shard.main(args)
    out = capsys.readouterr().out
    return rc, out, summary.read_text(encoding="utf-8") if summary.exists() else ""


def _printed(out: str) -> str:
    inner = out.split(ci_shard.TABLE_BEGIN + "\n", 1)[1].split(ci_shard.TABLE_END, 1)[0]
    return inner


# --- below the threshold: the table is printed, and can be checked -----------------------------------------------

def test_below_90_percent_the_rebuilt_table_is_printed_with_the_sum_of_exactly_those_bytes(tmp_path, capsys):
    collected = _files(10)
    root = _evidence(tmp_path, collected)
    rc, out, summary = _candidate(tmp_path, capsys, root, _table(tmp_path, collected[:5]))
    assert rc == ci_shard.GREEN, out
    assert "5/10 collected test files = 50%" in out and "REBUILT" in out, out
    text = _printed(out)
    doc = json.loads(text)
    assert sorted(doc["files"]) == collected and doc["serial_s"] == 2.0 and doc["workers"] == 4
    assert re.search(r"^sha256 " + hashlib.sha256(text.encode("utf-8")).hexdigest() + "$", out, re.MULTILINE), out
    assert ci_shard.TABLE_BEGIN in summary and ci_shard.TABLE_END in summary, "the step summary carries the table too"


def test_the_source_of_the_table_names_the_run_the_commit_the_day_and_that_it_was_measured_without_cov(tmp_path, capsys):
    collected = _files(10)
    rc, out, _ = _candidate(tmp_path, capsys, _evidence(tmp_path, collected), _table(tmp_path, collected[:5]))
    source = json.loads(_printed(out))["source"]
    assert rc == ci_shard.GREEN
    assert "NadavOked/ImageSrv run 48999000111" in source and SHA[:10] in source and "13/12/2026" in source
    assert "Python 3.13 only" in source and "without --cov" in source, source


def test_the_workers_of_the_committed_table_carry_over(tmp_path, capsys):
    collected = _files(10)
    _, out, _ = _candidate(tmp_path, capsys, _evidence(tmp_path, collected), _table(tmp_path, collected[:5], workers=2))
    assert json.loads(_printed(out))["workers"] == 2


def test_the_printed_table_loads_as_a_weights_file(tmp_path, capsys):
    collected = _files(10)
    _, out, _ = _candidate(tmp_path, capsys, _evidence(tmp_path, collected), _table(tmp_path, collected[:5]))
    path = tmp_path / "rebuilt.json"
    path.write_text(_printed(out), encoding="utf-8", newline="\n")
    files, serial, workers = ci_shard._weights(path)
    assert set(files) == set(collected) and serial == 2.0 and workers == 4


# --- at or above it: nothing is printed --------------------------------------------------------------------------

def test_exactly_90_percent_is_no_rebuild_and_80_is(tmp_path, capsys):
    collected = _files(10)
    root = _evidence(tmp_path, collected)
    rc, out, _ = _candidate(tmp_path, capsys, root, _table(tmp_path, collected[:9]))
    assert rc == ci_shard.GREEN and "9/10" in out and "no rebuild" in out and ci_shard.TABLE_BEGIN not in out, out
    rc, out, _ = _candidate(tmp_path, capsys, root, _table(tmp_path, collected[:8]))
    assert rc == ci_shard.GREEN and "8/10" in out and "REBUILT" in out and ci_shard.TABLE_BEGIN in out, out


def test_a_test_file_that_was_not_collected_does_not_lower_the_share(tmp_path, capsys):
    collected = _files(10)
    tests = _tests_dir(tmp_path, collected + [f"tests/test_native_{i}.py" for i in range(5)])
    rc, out, _ = _candidate(tmp_path, capsys, _evidence(tmp_path, collected), _table(tmp_path, collected), tests)
    assert rc == ci_shard.GREEN and "10/10" in out and "100%" in out and ci_shard.TABLE_BEGIN not in out, out
    assert "5 test files in the tree were not collected" in out, out


# --- anything missing or partial: NOT BUILT, and no table --------------------------------------------------------

def _not_built(tmp_path, capsys, root, table, why: str) -> None:
    rc, out, summary = _candidate(tmp_path, capsys, root, table)
    assert rc == ci_shard.CANNOT, out
    assert out.startswith("NOT BUILT: ") and why in out, out
    assert ci_shard.TABLE_BEGIN not in out and ci_shard.TABLE_BEGIN not in summary, "a table with holes must never be printed"
    assert "NOT BUILT" in summary, "the step summary says it too"


@pytest.fixture
def stale(tmp_path):
    collected = _files(10)
    return _evidence(tmp_path, collected), _table(tmp_path, collected[:5]), collected


def test_a_shard_that_never_uploaded_is_not_built(tmp_path, capsys, stale):
    root, table, _ = stale
    import shutil
    shutil.rmtree(root / f"{NAME}-2")
    _not_built(tmp_path, capsys, root, table, f"{NAME}-2: no evidence")


@pytest.mark.parametrize("gone", ["collected.txt", "run-parallel.xml", "run-serial.xml"])
def test_a_shard_without_its_files_is_not_built(tmp_path, capsys, stale, gone):
    root, table, _ = stale
    (root / f"{NAME}-1" / gone).unlink()
    _not_built(tmp_path, capsys, root, table, f"{NAME}-1: {gone} is missing")


def test_a_shard_that_did_not_finish_is_not_built(tmp_path, capsys, stale):
    root, table, _ = stale
    (root / f"{NAME}-2" / "finished").unlink()
    _not_built(tmp_path, capsys, root, table, f"{NAME}-2: not marked finished")


def test_a_shard_finished_on_another_commit_is_not_built(tmp_path, capsys, stale):
    root, table, _ = stale
    (root / f"{NAME}-1" / "finished").write_text("f" * 40 + "\n", encoding="utf-8")
    _not_built(tmp_path, capsys, root, table, f"{NAME}-1: not marked finished")


def test_a_junit_that_cannot_be_read_is_not_built(tmp_path, capsys, stale):
    root, table, _ = stale
    (root / f"{NAME}-1" / "run-parallel.xml").write_text("<testsuites><testsuite>", encoding="utf-8")
    _not_built(tmp_path, capsys, root, table, "weigh stopped")


def test_a_junit_entry_that_belongs_to_no_collected_file_is_not_built(tmp_path, capsys, stale):
    root, table, _ = stale
    _junit(root / f"{NAME}-2" / "run-parallel.xml", [("tests.test_nowhere", 3.0)])
    _not_built(tmp_path, capsys, root, table, "no collected file for classname 'tests.test_nowhere'")


def test_an_empty_serial_phase_is_not_built(tmp_path, capsys):
    collected = _files(10)
    root = _evidence(tmp_path, collected, serial=0.0)
    _not_built(tmp_path, capsys, root, _table(tmp_path, collected[:5]), "the rebuilt table is empty")


def test_collected_files_that_produced_no_junit_entry_leave_the_share_low_and_are_not_built(tmp_path, capsys):
    collected = _files(10)
    root = _evidence(tmp_path, collected, ran=collected[:5])
    _not_built(tmp_path, capsys, root, _table(tmp_path, collected[:5]), "the rebuilt table knows only 50%")


def test_a_collection_that_shrank_is_not_built_not_read_as_full_coverage(tmp_path, capsys):
    known = _files(10)
    root = _evidence(tmp_path, known[:5])                       # the run collected half of what the table knows
    _not_built(tmp_path, capsys, root, _table(tmp_path, known), "the collection broke")


def test_a_run_that_collected_nothing_is_not_built(tmp_path, capsys):
    root = _evidence(tmp_path, [])
    _not_built(tmp_path, capsys, root, _table(tmp_path, _files(10)), "collected.txt of every shard is empty")


def test_a_committed_table_that_cannot_be_read_is_not_built(tmp_path, capsys, stale):
    root, _, _ = stale
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    _not_built(tmp_path, capsys, root, bad, "the committed table cannot be read")


def test_a_table_too_big_to_read_back_from_the_log_is_not_built(tmp_path, capsys, stale, monkeypatch):
    root, table, _ = stale
    monkeypatch.setattr(ci_shard, "MAX_TABLE_BYTES", 100)
    _not_built(tmp_path, capsys, root, table, "too big to read back")


# --- the workflow ------------------------------------------------------------------------------------------------

def _job(name: str) -> str:
    head = NIGHTLY.split(f"\n  {name}:\n", 1)
    assert len(head) == 2, f"nightly.yml: no `{name}` job"
    return re.split(r"\n  [a-z]+:\n", head[1], maxsplit=1)[0]


def test_the_nightly_stays_contents_read_and_the_weights_job_cannot_write():
    assert re.search(r"^permissions:\n  contents: read\n", NIGHTLY, re.MULTILINE), "the workflow-level permissions are contents: read"
    assert "contents: write" not in NIGHTLY and "pull-requests" not in NIGHTLY
    job = _job("weights")
    assert "permissions" not in job and "GH_TOKEN" not in job and "github.token" not in job and "secrets." not in job


def test_the_weights_job_reads_the_shards_evidence_of_this_run_without_the_cov_the_gate_uses():
    job = _job("weights")
    assert "needs: full" in job and "if: ${{ !cancelled() }}" in job
    assert "pattern: gate-py3.13-shard-*" in job and "tools/git/ci_shard.py candidate" in job
    assert '--sha "$GITHUB_SHA"' in job and "--name gate-py3.13-shard" in job and '--summary "$GITHUB_STEP_SUMMARY"' in job
    assert "without --cov" in job and "--cov" not in job.replace("without --cov", "")


def test_the_shard_count_of_the_weights_job_is_the_matrix():
    n = len(re.findall(r"^\s+shard: \[([\d, ]+)\]$", NIGHTLY, re.MULTILINE)[0].split(","))
    assert re.findall(r"^\s+SHARDS: (\d+)\b", _job("weights"), re.MULTILINE) == [str(n)]
    assert '--shards "$SHARDS"' in _job("weights")


def test_a_failed_weights_job_opens_the_nightly_issue():
    assert re.search(r"^  report:\n(?:.*\n)*?    needs: \[full, merge, weights\]$", NIGHTLY, re.MULTILINE)


def test_the_rebuild_threshold_is_one_number_above_the_one_that_fails_the_build():
    balance = (ROOT / "tests" / "test_ci_shard_balance_4117.py").read_text(encoding="utf-8")
    assert "known >= 0.8 * len(files)" in balance
    assert ci_shard.REBUILD_BELOW == 0.9 and len(re.findall(r"^REBUILD_BELOW = ", (ROOT / "tools/git/ci_shard.py").read_text(encoding="utf-8"), re.MULTILINE)) == 1
