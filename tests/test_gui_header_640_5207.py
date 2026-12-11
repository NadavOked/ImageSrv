"""#5207: at 640x480 the header's server address ran left over the F2/F3 buttons.

Builds the GUI, renders the `progress` card (`--png`, no display) at 640x480 and at 1280x800, and reads back the text
the screen laid out (`IMAGESRV_GUI_TEXTLOG`). Wide: the machine, the server ("name · address") and the versions line are
all said. Narrow: the machine keeps its place, the server is said by its address alone or not at all, and the versions
line is left out rather than drawn under the buttons.
"""

from __future__ import annotations

import pytest

from test_cloner_gui import _build_gui
from test_native_smart_table_1859 import GUI_BUILD, render

STATE = ("machine_name=BUILD-01\nserver_name=imagesrv-ta\nserver_addr=10.44.0.1\nhello_age=4\nhello_rc=200\n"
         "agent_version=v0.59.2\nserver_version=v0.59.2\nmessage=x|y\ntask=running\n")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return _build_gui(tmp_path_factory.mktemp("gui5207"))


@GUI_BUILD
def test_wide_header_says_machine_server_and_versions(binary, tmp_path):
    lines = render(binary, tmp_path, STATE, size="1280x800")["progress-light"]
    assert "imagesrv-ta · 10.44.0.1" in lines
    assert any("סוכן v0.59.2 · שרת v0.59.2" in l for l in lines), lines[:8]


@GUI_BUILD
def test_640x480_header_keeps_the_machine_and_never_draws_the_long_server_or_versions_over_the_buttons(binary, tmp_path):
    lines = render(binary, tmp_path, STATE, size="640x480")["progress-light"]
    assert "BUILD-01" in lines, "the machine keeps its place"
    assert "imagesrv-ta · 10.44.0.1" not in lines, "the long server value runs over F2/F3 at this width"
    assert not any("סוכן v0.59.2 · שרת v0.59.2" in l for l in lines), "the versions line has no room at this width"
