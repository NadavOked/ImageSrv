"""#4294 -- the three real CodeQL warnings on the public main (found in #2160).

* `py/file-not-closed` -- `tools/iso/check-pool.py` read the package index with
  `open(path, "rb").read()`. It must close the file itself, not leave it to the GC.
* `py/unreachable-statement` -- `server/agent/reports.py:ingest` had an `if not session_id`
  after a check that already refused a report with neither session nor task. The branch is gone,
  so that first check is the only guard: a report with no `session_id` and no `task_id` must
  get `bad_report` (400) and must not fall through to the session path.
* `py/multiple-definition` -- `tools/usb/stick-install-test.py:main` set `rc = 1` before the
  `try` and every path overwrote it before use.

Negative control (bakara-shlilit): check-pool.py and stick-install-test.py reverted to the base;
reports.py has no "before" that fails (the removed branch was dead), so the guard that now stands
alone is mutated instead -- see the PR body.
"""

from __future__ import annotations

import ast
import builtins
import importlib.util
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from conftest import hello_body, setup_classroom  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
CHECK_POOL = REPO / "tools" / "iso" / "check-pool.py"
STICK_TEST = REPO / "tools" / "usb" / "stick-install-test.py"
MAC = "b4:2e:99:07:1a:c4"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location("_q4294_" + path.stem.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Watched:
    """A file wrapper that remembers whether the CALLER closed it (the GC would not go through here)."""

    opened: list["_Watched"] = []

    def __init__(self, real):
        self._real = real
        self.closed_by_caller = False
        _Watched.opened.append(self)

    def read(self, *a):
        return self._real.read(*a)

    def close(self):
        self.closed_by_caller = True
        self._real.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def test_read_stanzas_closes_the_index_file_itself(tmp_path, monkeypatch):
    check_pool = _load(CHECK_POOL)
    index = tmp_path / "Packages"
    index.write_text("Package: apt\nVersion: 3.0.4\n\nPackage: dpkg\nVersion: 1.22\n", encoding="utf-8")

    real_open = builtins.open

    def watching_open(p, *a, **k):
        f = real_open(p, *a, **k)
        return _Watched(f) if str(p) == str(index) else f

    _Watched.opened = []
    monkeypatch.setattr(builtins, "open", watching_open)

    stanzas = list(check_pool.read_stanzas(str(index)))

    assert [s["Package"] for s in stanzas] == ["apt", "dpkg"]
    assert len(_Watched.opened) == 1, "the index must be opened exactly once"
    assert _Watched.opened[0].closed_by_caller, "read_stanzas left the file for the garbage collector"


def test_stick_install_test_main_has_no_dead_rc_before_the_try():
    tree = ast.parse(STICK_TEST.read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    dead = [n.lineno for n in main.body
            if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "rc" for t in n.targets)]
    assert dead == [], f"main() assigns rc at its top level before the try that always sets it: lines {dead}"


# --- reports.ingest: the first check is now the only guard ------------------------------------


@pytest.mark.parametrize("extra", [{}, {"session_id": "", "task_id": ""}, {"session_id": None, "task_id": None}])
def test_a_report_with_neither_session_nor_task_is_bad_report(server, extra):
    setup_classroom(server, 1)
    assert server["anon"].post("/api/v1/agent/hello", json=hello_body(MAC)).status_code == 200
    body = {"mac": MAC, "state": "writing",
            "targets": [{"dev": "sda", "bytes_written": 1, "bytes_total": 2, "state": "writing"}], **extra}

    response = server["anon"].post("/api/v1/agent/progress", json=body)

    assert response.status_code == 400
    assert response.json()["code"] == "bad_report"
    events = [row["event"] for row in server["admin"].get("/api/console/journal").json()]
    assert "report_on_closed_session" not in events
