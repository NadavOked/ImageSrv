"""#2948 (second slice) -- the wear figure travels: the agent's hello entry, then the server's room drawers.

The agent adds `smart_wear_pct` to the disk entry only when the orange reason is `ssd_worn` and the figure was
measured (`smart_wear_pct`, smartjudge.sh). Absent is "not measured", never 0. The server (`room.py`) passes an
integer 0-100 on as `smart_wear_pct`, anything else as None. The sentence the operator sees is NOT in this slice.

Negative control: diskinfo.sh and room.py back to main -- the field is missing on both sides.
"""

from __future__ import annotations

import json

import pytest

from server.rounds import room
from test_readonly_red_1742 import bash, rig, sh


def entry(tmp_path, stubs: str) -> dict:
    base, *_ = rig(tmp_path, ro="0")
    out = sh(base + stubs + " build_disk_entry sda")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@bash
def test_an_ssd_worn_disk_carries_its_figure(tmp_path):
    got = entry(tmp_path, "smart_hello_field() { echo warn; }; smart_field() { echo ssd_worn; }; smart_wear_pct() { echo 93; };")
    assert got["smart_wear_pct"] == 93 and got["smart_reason"] == "ssd_worn"


@bash
@pytest.mark.parametrize("figure,reason", [("", "ssd_worn"), ("n/a", "ssd_worn"), ("93", "hot")])
def test_no_figure_means_no_field_not_zero(tmp_path, figure, reason):
    got = entry(tmp_path, f"smart_hello_field() {{ echo warn; }}; smart_field() {{ echo {reason}; }}; smart_wear_pct() {{ echo '{figure}'; }};")
    assert "smart_wear_pct" not in got


@bash
def test_a_figure_that_could_not_be_computed_is_not_a_field(tmp_path):
    got = entry(tmp_path, "smart_hello_field() { echo warn; }; smart_field() { echo ssd_worn; }; smart_wear_pct() { return 1; };")
    assert "smart_wear_pct" not in got


@pytest.mark.parametrize("value,want", [(93, 93), (0, 0), (100, 100), (101, None), (-1, None), (True, None), ("93", None), (None, None)])
def test_the_server_passes_on_only_a_whole_percentage(value, want):
    assert room._wear_pct(value) == want
