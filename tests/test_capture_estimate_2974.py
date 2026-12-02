"""#2974: a capture whose partitions are all measured shows its estimate from the first minute.

The total is the sum of `used_bytes` (an estimate); it no longer disappears while partclone reads
the partition map (no `source_progress` yet). Through `capture_detail` (console) and `estimate`
(`/api/v1/agent/state`, the build machine's own screen).
"""
from __future__ import annotations

import json

import pytest

from server.library import capture_detail as cd
from test_capture_detail import GB, part, targets, row, _post, _running  # noqa: F401  (fixtures: _clean_samples)

pytest.importorskip("fastapi")


@pytest.fixture(autouse=True)
def _clean_samples():
    cd._samples.clear(); cd._first.clear()
    yield
    cd._samples.clear(); cd._first.clear()


MAP = [part(1, "done", 100 * GB // 1000, "esp", "vfat"), part(2, "reading", 150 * GB), part(3, "waiting", 20 * GB),
       part(4, "waiting", 0, "swap", "swap")]


def test_the_total_is_known_while_the_partition_map_is_being_read():
    d = cd.view(row("t", targets(MAP)), now=1000.0)
    assert d["total_used_bytes"] == sum(p["used_bytes"] for p in MAP)
    assert d["estimate"] is True and d["phase"] == "map"
    assert d["read_bytes"] is None and d["pct"] is None, "אין עוד בייט שנקרא: לא 0% שנראה כמו התקדמות"
    assert (d["partition_seq"], d["partitions_total"]) == (2, 3), "swap נרשמת ואינה נקראת"


def test_the_estimated_percent_follows_the_blocks_once_partclone_reports():
    d = cd.view(row("t", targets(MAP, blocks=(2, 500, 1000))), now=1000.0)
    assert d["phase"] == "read"
    assert d["read_bytes"] == 100 * GB // 1000 + 75 * GB
    assert d["pct"] == int(100 * d["read_bytes"] / d["total_used_bytes"])


def test_an_unmeasured_partition_leaves_the_total_and_the_estimate_unknown():
    tg = targets([part(1, "done", 5), part(2, "reading", None)])
    d = cd.view(row("t", tg), now=1000.0)
    assert d["total_used_bytes"] is None and d["estimate"] is False and d["pct"] is None


def test_estimate_for_the_build_machine_is_only_for_a_running_capture():
    assert cd.estimate(row("t", targets(MAP), state="pending")) is None
    assert cd.estimate({"id": "t", "state": "running", "targets_json": "[]"}) is None
    e = cd.estimate(row("t", targets(MAP, blocks=(2, 500, 1000))), now=1000.0)
    assert e["phase"] == "read" and e["pct"] > 0 and e["eta_s"] is None


def test_the_agent_state_carries_the_estimate_and_the_console_the_total(server):
    mac, tid = _running(server)
    tgt = {"dev": "sda", "bytes_written": 0, "bytes_total": 0, "state": "capturing", "partitions": MAP}
    assert _post(server, tid, mac, tgt).json()["ok"]
    assert server["admin"].get("/api/console/tasks").json()[0]["capture_detail"]["total_used_bytes"] > 0
    task = server["ctx"].conn.execute("SELECT state FROM tasks WHERE id = ?", (tid,)).fetchone()
    assert task["state"] == "running"
    st = server["anon"].get(f"/api/v1/agent/state?mac={mac}").json()["task"]
    assert st["estimate"]["phase"] == "map" and st["estimate"]["pct"] is None
    assert st["estimate"]["partitions_total"] == 3


# --- the build machine's own screen: guistate.sh turns the estimate into state records -------------

from native import requires_native  # noqa: E402
from test_agent import AGENT, BASH, posix  # noqa: E402
from test_agent_version import shell  # noqa: E402


def _gui_records(tmp_path, task):
    state = tmp_path / "station-input.json"
    state.write_text(json.dumps({"known": True, "name": "build", "disks": [], "task": task, "server_version": "v0.1.0"}))
    (tmp_path / "mode").write_text("build\n")
    result = shell(tmp_path, f'''
RUN_DIR={posix(tmp_path)!r}; GUI_DIR=$RUN_DIR
. {posix(AGENT / 'lib/gui/guistate.sh')!r}
. {posix(AGENT / 'lib/gui/askgui.sh')!r}
AGENT_VERSION=v0.1.0
http_get() {{ cat {posix(state)!r}; }}
class_deploy_on() {{ return 1; }}
tools_on() {{ return 1; }}
gui_shrink_state() {{ :; }}
disk_slot_records() {{ :; }}
gui_state
''')
    assert result.returncode == 0, result.stderr
    return (tmp_path / "state").read_text().splitlines()


TASK = {"id": "t", "type": "capture", "state": "running", "disk": "sda", "name": "img", "error": None,
        "bytes_written": 1_000, "bytes_total": None}


@requires_native(("bash", BASH), "jq")
def test_the_estimate_becomes_the_percent_the_time_left_and_the_partition(tmp_path):
    task = dict(TASK, source_progress={"partition": 2, "blocks_read": 50, "blocks_total": 100},
                estimate={"pct": 2, "eta_s": 3240, "phase": "read", "partition_seq": 2, "partitions_total": 4})
    lines = _gui_records(tmp_path, task)
    for want in ("pct=2", "pct_est=1", "cap_eta_s=3240", "cap_seq=2", "cap_parts=4", "partition=2"):
        assert want in lines, (want, lines)
    assert "pct=50" not in lines, "אחוז המחיצה לבדה אינו התקדמות הקליטה"
    assert "cap_map=1" not in lines


@requires_native(("bash", BASH), "jq")
def test_while_the_map_is_read_the_screen_is_told_so_and_no_percent_is_invented(tmp_path):
    task = dict(TASK, bytes_written=0, source_progress=None,
                estimate={"pct": None, "eta_s": None, "phase": "map", "partition_seq": 1, "partitions_total": 3})
    lines = _gui_records(tmp_path, task)
    assert "cap_map=1" in lines and "pct=-1" in lines
    assert not any(l.startswith(("pct_est=", "cap_eta_s=")) for l in lines)


@requires_native(("bash", BASH), "jq")
def test_an_old_server_without_an_estimate_keeps_the_old_records(tmp_path):
    task = dict(TASK, source_progress={"partition": 2, "blocks_read": 50, "blocks_total": 100})
    lines = _gui_records(tmp_path, task)
    assert "pct=50" in lines and "partition=2" in lines
    assert not any(l.startswith(("pct_est=", "cap_")) for l in lines)
