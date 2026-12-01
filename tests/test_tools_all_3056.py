"""#3056 -- a build path that packs the toolbox: `build_initramfs.sh --tools-all`.

No build path passed `--tools-selection`, so no initrd carried a toolbox binary and the
station showed "no tools selected" whatever the operator ticked. The release/update builds run
before anybody ticked anything, so they pack every tool of the catalog that a station module
runs; what the station offers is the operator's choice, which arrives in the hello answer
(tests/test_tools_hello_selection_3056.py).

What these tests hold:
* the helper names every catalog id in the shape the console writes, and the plan the builder
  reads from it is exactly the whole-catalog plan -- the binaries of the ids a module runs;
* an unreadable or inconsistent catalog is exit 1 with an empty stdout, never an empty selection
  that looks like "no tools";
* the builder has the flag, refuses it together with `--tools-selection`, plans before apt and
  cleans its temp file;
* boot-payload-build.sh passes `--tools-all` on EVERY build line (run for real with a stub
  builder), and so does the USB stick build.
"""

from __future__ import annotations

import contextlib
import io
import json
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

import test_boot_payload_parallel_1465 as parallel
from native import requires_native
from test_installer_1131 import BASH, REPO, posix
from test_tools_packing import CATALOG_IDS, RUNNABLE, bins_of, sh

HELPER = REPO / "tools" / "tools-selection-all.py"
BUILDER = REPO / "tools" / "build_initramfs.sh"


def run_helper(*args: str) -> subprocess.CompletedProcess:
    """The helper as `python tools-selection-all.py ARGS`, run in this process: codecov/patch (#4290) measures only what runs
    in the pytest process, and a child process left the script at 0%. `run_name="__main__"` runs the same `sys.exit(main(...))` line."""
    out, err, code = io.StringIO(), io.StringIO(), 0
    saved = sys.argv
    sys.argv = [str(HELPER), *args]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            runpy.run_path(str(HELPER), run_name="__main__")
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    finally:
        sys.argv = saved
    return subprocess.CompletedProcess([str(HELPER), *args], code, out.getvalue(), err.getvalue())


# --- the helper ---------------------------------------------------------------------


def test_the_helper_names_every_catalog_id_in_the_shape_the_console_writes():
    out = run_helper()
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"schema": 1, "build": CATALOG_IDS, "student": []}


@requires_native(("bash", BASH), why="tools_bins_plan is the station's own sh")
def test_the_plan_of_the_helper_selection_is_every_runnable_binary_once(tmp_path):
    sel = tmp_path / "all.json"
    sel.write_text(run_helper().stdout, encoding="utf-8", newline="\n")
    out = sh(f"tools_bins_plan {posix(sel)!r}", strict=True)
    assert out.returncode == 0, out.stderr
    planned = out.stdout.split()
    assert planned and len(planned) == len(set(planned))
    assert set(planned) == {b for t in RUNNABLE for b in bins_of(t)}
    assert not {"testdisk", "photorec"} & set(planned)       # no module runs them yet (#1104)


@pytest.mark.parametrize("body", [
    "not json",
    json.dumps({"tools": []}),
    json.dumps({"tools": [{"id": "a"}, {"id": "a"}]}),
    json.dumps({"tools": [{"id": ""}]}),
    json.dumps({"schema": 1}),
])
def test_an_unusable_catalog_is_exit_1_with_nothing_on_stdout(tmp_path, body):
    catalog = tmp_path / "tools_catalog.json"
    catalog.write_text(body, encoding="utf-8", newline="\n")
    out = run_helper(str(catalog))
    assert out.returncode == 1 and out.stdout == "", (out.returncode, out.stdout)
    assert "cannot read the catalog" in out.stderr


def test_a_missing_catalog_is_exit_1_by_path(tmp_path):
    out = run_helper(str(tmp_path / "nope.json"))
    assert out.returncode == 1 and out.stdout == ""
    assert "nope.json" in out.stderr


# --- the builder text ---------------------------------------------------------------


def test_the_builder_has_the_flag_runs_the_helper_and_plans_before_apt():
    text = BUILDER.read_text(encoding="utf-8")
    assert "--tools-all)      TOOLS_ALL=1" in text
    assert "--tools-all and --tools-selection are exclusive" in text
    assert 'python3 -I "$SCRIPT_DIR/tools-selection-all.py"' in text
    assert text.index('python3 -I "$SCRIPT_DIR/tools-selection-all.py"') < text.index('tools_bins_plan "$TOOLS_SELECTION_FILE"')         < text.index("apt-get install")
    # an empty answer is a stop, and the temp file is removed by both traps
    assert 'the catalog selection is empty' in text
    assert """trap 'rm -rf "$ROOT"; rm -f "$TOOLS_ALL_TMP"' EXIT""" in text


# --- the build paths ----------------------------------------------------------------

#: A stub builder that records the arguments it was given and then behaves like the one of
#: test_boot_payload_parallel_1465 (the output, and the CA sidecars it was handed).
STUB_RECORDING = r"""#!/usr/bin/env bash
out=""; ca=""; nm=""; prev=""
for a in "$@"; do case "$prev" in --output) out="$a" ;; --server-ca) ca="$a" ;; --server-name) nm="$a" ;; esac; prev="$a"; done
printf '%s\n' "$*" > "$STUB_DIR/args-$(basename "$out" .new)"
printf 'new\n' > "$out"
if [ -n "$ca" ]; then cp "$ca" "$out.ca.pem"; printf '%s\n' "$nm" > "$out.agent-name"; fi
"""


@requires_native(("bash", BASH), why="boot-payload-build.sh is bash")
def test_every_build_line_of_the_payload_passes_tools_all(tmp_path, monkeypatch):
    monkeypatch.setattr(parallel, "STUB", STUB_RECORDING)
    proc, _, log = parallel._build(tmp_path, [parallel.PLAIN, parallel.GUI])
    assert proc.returncode == 0, proc.stderr + log
    for name in ("initrd.img", "initrd.img.gui"):
        args = (tmp_path / "stub" / f"args-{name}").read_text(encoding="utf-8").split()
        assert "--tools-all" in args, (name, args)
        assert "--tools-selection" not in args, (name, args)


def test_the_usb_stick_build_passes_tools_all_to_its_initramfs():
    text = (REPO / "tools" / "build_usb_clone.sh").read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if 'tools/build_initramfs.sh"' in l and "--with-gui" in l)
    assert "--tools-all" in line, line
