"""#2057 (Nadav 01/12), slice 2: the public repository's daily build of `community/hardware-models.json` from the Discussions
of the category `hardware-reports` -- the parser, the aggregation, the exit codes, and the workflow that opens a pull request."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from server.system import community_models, model_share

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "community" / "build_models.py"
WORKFLOW = ROOT / ".github" / "workflows" / "community-hardware-models.yml"
SEED = ROOT / "community" / "hardware-models.json"

_spec = importlib.util.spec_from_file_location("build_models_2057", TOOL)
bm = importlib.util.module_from_spec(_spec)
sys.modules["build_models_2057"] = bm
_spec.loader.exec_module(bm)

NOW = datetime(2026, 12, 2, 3, 41, 0, tzinfo=timezone.utc)


def _report(*disks, **over):
    doc = {"schema": 1, "disks": [{"model": m, "median_mbps": b, "samples": n} for m, b, n in disks],
           "computers": ["OptiPlex 7090"], "omitted": {"disks": 0, "computers": 0}}
    doc.update(over)
    return "Hardware report\n\n```json\n" + json.dumps(doc, ensure_ascii=False, indent=2) + "\n```\n"


def _d(body, login="alice", at="2026-12-01T10:00:00Z", slug="hardware-reports"):
    return {"createdAt": at, "url": f"https://x/{login}/{at}", "body": body, "author": {"login": login}, "category": {"slug": slug}}


def _pages(*nodes, hundred=False):
    return [{"data": {"repository": {"discussions": {"pageInfo": {"hasNextPage": False}, "nodes": list(nodes)}}}}]


# --- one report: taken whole or not at all -----------------------------------------------------------


def test_a_report_built_by_the_server_is_taken():
    disks, why = bm.parse_report(_report(("WDC WDS240G2G0A", 410, 7), ("ST500DM002", 90, 2)))
    assert why == "" and [d["model"] for d in disks] == ["WDC WDS240G2G0A", "ST500DM002"]


def test_the_real_report_of_the_server_is_taken_by_the_builder(tmp_path):
    """The two halves agree on the format: what `model_share.report` builds is what `parse_report` takes."""
    from server import db
    conn = db.connect(tmp_path / "x.db")
    conn.execute("INSERT INTO model_speeds (session_id, serial, model, mac, mbps, at) VALUES ('s','S1','WDC WDS240G2G0A','aa:bb:cc:dd:ee:01',400,?)", (db.now_iso(),))
    conn.commit()
    disks, why = bm.parse_report("```json\n" + model_share.export_text(model_share.report(conn)) + "```\n")
    assert why == "" and disks == [{"model": "WDC WDS240G2G0A", "median_mbps": 400, "samples": 1}]


@pytest.mark.parametrize("body,why", [
    (None, "no-body-or-too-big"),
    ("no block here", "no-json-block"),
    ("```json\n{nope\n```", "not-json"),
    (_report(("A Disk", 1, 1), schema=2), "wrong-schema"),
    (_report(("A Disk", 1, 1), schema=True), "wrong-schema"),
    (_report(("A Disk", 1, 1), serials=["WD-1"]), "bad-shape"),
    (_report(("A Disk", 1, 1), disks="x"), "bad-shape"),
    (_report(("10.55.0.77", 100, 1)), "identity-looking-model"),
    (_report(("Fine Disk", 100, 1), ("aabbccddeeff", 100, 1)), "identity-looking-model"),
    (_report(("WD aa:bb:cc:dd:ee:01", 100, 1)), "identity-looking-model"),
    (_report(("Fine Disk", 100, 1), ("Fine Disk", 100, 1)), "duplicate-model"),
    (_report(("A Disk", 0, 1)), "number-out-of-range"),
    (_report(("A Disk", community_models.MAX_MBPS + 1, 1)), "number-out-of-range"),
    (_report(("A Disk", 100, 0)), "number-out-of-range"),
    (_report(("A Disk", 100, bm.MAX_REPORT_SAMPLES + 1)), "number-out-of-range"),
])
def test_a_bad_report_is_left_out_whole_with_its_reason(body, why):
    assert bm.parse_report(body) == (None, why)


def test_a_report_over_the_size_ceiling_is_left_out():
    assert bm.parse_report("x" * (bm.MAX_REPORT_BYTES + 1)) == (None, "no-body-or-too-big")


def test_a_disk_entry_with_a_serial_is_left_out_whole():
    body = "```json\n" + json.dumps({"schema": 1, "disks": [{"model": "A Disk", "median_mbps": 5, "samples": 1, "serial": "WD-1"}]}) + "\n```"
    assert bm.parse_report(body) == (None, "bad-disk-entry")


# --- reading the pages: "could not read" is not "no reports" ------------------------------------------


def test_only_the_category_is_read_and_a_page_error_stops_everything(tmp_path):
    f = tmp_path / "p.json"
    f.write_text(json.dumps(_pages(_d(_report(("A Disk", 1, 1))), _d("x", slug="general"))))
    assert len(bm.read_pages(f)) == 1
    f.write_text(json.dumps([{"errors": [{"message": "rate limited"}]}]))
    with pytest.raises(bm.InputError, match="rate limited"):
        bm.read_pages(f)
    for bad in ("not json", "[]", "{}", json.dumps([{"data": None}]), json.dumps([{"data": {"repository": {"discussions": {"nodes": 5}}}}])):
        f.write_text(bad)
        with pytest.raises(bm.InputError):
            bm.read_pages(f)
    with pytest.raises(bm.InputError):
        bm.read_pages(tmp_path / "missing.json")


# --- folding -----------------------------------------------------------------------------------------


def test_every_server_counts_once_and_the_median_is_of_the_servers_medians():
    reports = [[{"model": "A Disk", "median_mbps": m, "samples": n}] for m, n in ((100, 1), (200, 50), (400, 2))]
    assert bm.aggregate(reports) == [{"model": "A Disk", "median_mbps": 200, "servers": 3, "samples": 53}]


def test_one_report_per_author_the_latest_one():
    old = _d(_report(("A Disk", 100, 1)), login="alice", at="2026-11-01T00:00:00Z")
    new = _d(_report(("A Disk", 300, 4)), login="alice", at="2026-12-01T00:00:00Z")
    other = _d(_report(("A Disk", 500, 2)), login="bob")
    gone1, gone2 = {**_d(_report(("A Disk", 10, 1)), login=""), "author": None, "url": "u1"}, {**_d(_report(("A Disk", 20, 1)), login=""), "author": None, "url": "u2"}
    got, _ = bm.build([old, new, other, gone1, gone2], None, NOW)
    # alice once (her latest, 300), bob (500), and the two accounts we cannot name, each its own report (10, 20): the median of four
    assert got["disks"] == [{"model": "A Disk", "median_mbps": 160, "servers": 4, "samples": 8}]


def test_spamming_discussions_does_not_move_a_number():
    honest = [_d(_report(("A Disk", 400, 5)), login=f"h{i}") for i in range(3)]
    spam = [_d(_report(("A Disk", 1, 1)), login="troll", at=f"2026-12-01T10:{i:02d}:00Z") for i in range(30)]
    got, summary = bm.build(honest + spam, None, NOW)
    assert got["disks"][0]["median_mbps"] == 400 and got["disks"][0]["servers"] == 4 and summary["authors"] == 4


def test_a_refused_report_is_counted_and_never_reaches_the_file():
    got, summary = bm.build([_d(_report(("A Disk", 100, 1)), login="a"), _d(_report(("10.1.1.1", 100, 1)), login="b"), _d("hi", login="c")], None, NOW)
    assert summary["reports_taken"] == 1 and summary["refused"] == {"identity-looking-model": 1, "no-json-block": 1}
    assert "10.1.1.1" not in json.dumps(got)


def test_the_built_file_always_passes_the_servers_own_validator():
    got, _ = bm.build([_d(_report(("A Disk", 100, 3), ("B Disk", 200, 9)), login=f"u{i}") for i in range(4)], None, NOW)
    assert community_models.parse(json.dumps(got))["disks"] == got["disks"]


def test_generated_moves_only_when_the_content_does():
    current = {"schema": 1, "generated": "2026-11-30T03:41:00Z", "disks": [{"model": "A Disk", "median_mbps": 100, "servers": 1, "samples": 3}]}
    same, s1 = bm.build([_d(_report(("A Disk", 100, 3)))], current, NOW)
    assert same["generated"] == "2026-11-30T03:41:00Z" and s1["changed"] is False
    more, s2 = bm.build([_d(_report(("A Disk", 100, 4)))], current, NOW)
    assert more["generated"] == "2026-12-02T03:41:00Z" and s2["changed"] is True


# --- the command: exit codes -------------------------------------------------------------------------


def _run(tmp_path, pages_text, current_text=None):
    pages, cur, out = tmp_path / "p.json", tmp_path / "cur.json", tmp_path / "out.json"
    pages.write_text(pages_text, encoding="utf-8")
    cur.write_text(current_text if current_text is not None else SEED.read_text(encoding="utf-8"), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-I", str(TOOL), "--discussions", str(pages), "--current", str(cur), "--out", str(out)],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=tmp_path)
    return proc, out


def test_the_command_writes_a_new_file_when_there_are_reports(tmp_path):
    proc, out = _run(tmp_path, json.dumps(_pages(*[_d(_report(("A Disk", 100, 3)), login=f"u{i}") for i in range(3)])))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout)["changed"] is True
    got = json.loads(out.read_text(encoding="utf-8"))
    assert got["disks"] == [{"model": "A Disk", "median_mbps": 100, "servers": 3, "samples": 9}]


def test_the_command_writes_nothing_on_a_quiet_day(tmp_path):
    proc, out = _run(tmp_path, json.dumps(_pages()))
    assert proc.returncode == 0 and json.loads(proc.stdout)["changed"] is False and not out.exists()


def test_the_command_fails_loudly_when_the_discussions_could_not_be_read(tmp_path):
    for text in ("garbage", json.dumps([{"errors": [{"message": "boom"}]}])):
        proc, out = _run(tmp_path, text)
        assert proc.returncode == 2 and "input" in proc.stderr and not out.exists()


def test_the_command_fails_when_the_current_file_is_broken(tmp_path):
    proc, out = _run(tmp_path, json.dumps(_pages()), current_text="{}")
    assert proc.returncode == 2 and not out.exists()


# --- the seed and the workflow -----------------------------------------------------------------------


def test_the_seed_is_a_valid_empty_file():
    assert community_models.parse(SEED.read_bytes()) == {"schema": 1, "generated": "2026-12-01T00:00:00Z", "disks": []}


def _code(path):
    return "\n".join(l for l in path.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#"))


def test_the_workflow_runs_daily_and_by_hand_only_in_the_public_repo():
    code = _code(WORKFLOW)
    assert re.search(r'^    - cron: "\d+ \d+ \* \* \*"$', code, re.M) and "workflow_dispatch:" in code
    assert re.search(r"^    if: github\.repository == 'NadavOked/ImageSrv'$", code, re.M)
    assert "pull_request_target" not in code


def test_the_workflow_reads_discussions_through_graphql_and_opens_a_pull_request_never_pushes_to_main():
    code = _code(WORKFLOW)
    assert "gh api graphql --paginate --slurp" in code and "discussions(first: 100, after: $endCursor)" in code
    assert "category { slug }" in code, "the category is filtered by the tool, from model_share.CATEGORY"
    assert model_share.CATEGORY == "hardware-reports" and bm.CATEGORY == model_share.CATEGORY
    assert "gh pr create" in code and '--base main --head "$BRANCH"' in code
    assert not re.search(r"push[^\n]*(origin\s+)?(HEAD:)?(refs/heads/)?main\b", code), "never a push to main"
    assert 'refs/heads/${BRANCH}' in code and "BRANCH: community/hardware-models" in code


def test_the_workflow_is_pinned_least_privilege_and_has_no_token_in_a_script():
    text = WORKFLOW.read_text(encoding="utf-8")
    uses = [l for l in _code(WORKFLOW).splitlines() if re.match(r"^\s*(?:- )?uses:", l)]
    assert uses and all(re.match(r"^\s*(?:- )?uses: [\w.-]+/[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+\s*$", l) for l in uses)
    assert "persist-credentials: false" in text
    top = text.split("\njobs:\n", 1)[0]
    assert re.search(r"^permissions:\n  contents: read$", top, re.M), "write permissions belong to the job, not the workflow"
    for script in re.findall(r"run: \|\n((?:          .*\n|\n)+)", text):
        assert "${{" not in script, "no expression inside a run script (injection)"
