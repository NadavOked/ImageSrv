"""#3131 (C-NET-04) -- the installer bridge says when the chosen card has no readable MAC.

`write_answers` read the card's address with `2>/dev/null || printf ''`: a card whose address file
could not be read became an empty `servers_mac=` in the answers and nothing anywhere said so. The
answers are unchanged (an empty MAC is still what is written); the bridge's log now names the card.
"""

from __future__ import annotations

import os
import shutil

import pytest

from test_installer_gui_bridge import FORM, _machine, bridge

pytestmark = pytest.mark.skipif(shutil.which("sh") is None or shutil.which("jq") is None or os.name == "nt",
                                reason="sh + jq on Linux (Testrunner) -- the bridge is busybox-sh with jq")


def test_an_unreadable_mac_is_named_in_the_log_and_still_written_empty(tmp_path):
    m = _machine(tmp_path)
    (m["root"] / "sys/class/net/ens33/address").unlink()
    rc, _out, err = bridge(m, "apply", FORM)
    assert rc == 0, err                                                    # the apply itself is unchanged
    assert "gui-bridge: interface ens33 has no readable MAC" in err and "servers_mac is written empty" in err
    assert "servers_mac=\n" in (m["run"] / "answers").read_text()


def test_a_readable_mac_says_nothing(tmp_path):
    m = _machine(tmp_path)
    rc, _out, err = bridge(m, "apply", FORM)
    assert rc == 0, err
    assert "no readable MAC" not in err
    assert "servers_mac=00:50:56:01:02:01\n" in (m["run"] / "answers").read_text()
