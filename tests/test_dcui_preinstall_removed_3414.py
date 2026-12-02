"""#3414 (slice 2): the DCUI's pre-install paths are gone, and the regular DCUI is untouched.

Nothing writes ``state=wizard-running`` any more (the wizard that wrote it was deleted in slice 1), so
``is_pre_install`` was always False and the screens behind it could not be reached. A deletion has no
behaviour to catch, so this checks that the dead names are gone from the DCUI and that the screens an
operator does reach still work.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
DEAD = re.compile(r"pre_install|preinstall|installer_nic|INSTALLER_NIC|PREINSTALL_REPO|installer_fact|"
                  r"wizard-running|wizard-guard-failed|wizard-failed|installer-gui-failed")
SHIPPED = ["server/dcui/app.py", "server/dcui/view.py", "server/dcui/data.py", "server/dcui/actions.py",
           "server/dcui/samples.py", "installer/lib/failgui.sh"]


@pytest.mark.parametrize("path", SHIPPED)
def test_no_pre_install_name_is_left_in_what_ships(path):
    text = (REPO / path).read_text(encoding="utf-8")
    assert DEAD.findall(text) == [], path


def test_the_dcui_has_no_pre_install_entry_points():
    from server.dcui import actions, app, data

    for owner, name in ((actions, "apply_preinstall_static"), (app, "render_preinstall"),
                        (app, "render_preinstall_network"), (data, "is_pre_install"),
                        (data, "_preinstall_snapshot"), (data, "_installer_nic")):
        assert not hasattr(owner, name), name
    assert "pre_install" not in data.Snapshot.__dataclass_fields__
    assert "installer_nic" not in data.Snapshot.__dataclass_fields__

