"""#5228 (part of) -- code moved out of the three local-clone files that stood at the 300-line wall, with no change.

``lccopy.sh`` (297), ``localclone.sh`` (298) and ``lcsnap.sh`` (294) had no room for the next feature (a smaller target for an LVM disk).
``lc_finish`` and ``_lc_wait_stream`` (moved again on 16/12, when main grew ``lccopy.sh`` by three lines), ``lc_boot_choice`` and ``_snap_unhib``/``_snap_cut`` now live in ``lcfinish.sh``, ``lcboot.sh`` and ``lcsnapcut.sh``.
A function in two files would be the older one winning silently (the last sourced), and a moved one that the agent does not source would be
"command not found" in the middle of a copy -- so each function is in exactly one file and every new file is sourced by the agent.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import sizelimit

AGENT = Path(__file__).resolve().parent.parent / "agent"
LC = AGENT / "lib" / "localclone"

MOVED = {
    "lcfinish.sh": ("lc_finish", "_lc_wait_stream"),
    "lcboot.sh": ("lc_boot_choice",),
    "lcsnapcut.sh": ("_snap_unhib", "_snap_cut"),
}


def _definers(func: str) -> list[str]:
    return sorted(p.name for p in AGENT.rglob("*.sh") if re.search(rf"^{re.escape(func)}\(\) \{{", p.read_text(encoding="utf-8"), re.M))


@pytest.mark.parametrize("name,funcs", MOVED.items())
def test_a_moved_function_is_defined_in_its_new_file_and_nowhere_else(name, funcs):
    for func in funcs:
        assert _definers(func) == [name], (func, _definers(func))


@pytest.mark.parametrize("name", MOVED)
def test_the_agent_sources_every_new_file(name):
    agent = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    assert f'. "$LIB_DIR/{name}"' in agent


@pytest.mark.parametrize("name", ["lccopy.sh", "localclone.sh", "lcsnap.sh"])
def test_the_three_files_have_room_for_the_next_feature(name):
    n = len((LC / name).read_text(encoding="utf-8").splitlines())
    assert n <= sizelimit.WARN_LINES - 10, f"{name}: {n} lines -- the next feature needs room, not the last 10"
