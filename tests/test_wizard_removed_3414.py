"""#3414 (slice 1): the browser install wizard's code is gone, and what the ISO uses is still there.

Nadav, 15/11: "the part where you install over the network was from before the ISO. It was supposed to be
deleted." #3412 (docs) and #3413 (first boot starts none of it) came first; this deletes the code. A deletion has
no behaviour for a test to catch, so the two things that can go wrong are checked instead: something that was
deleted is still there (or still named by code that ships), and something the ISO and the installed server
depend on went with it.

Not in this slice (the Issue lists them): the DCUI pre-install paths (``state=wizard-running``), the
``failgui.sh`` states, ``imagesrv-installer-gui.service``, the install screen's rerun field.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

GONE = [
    "server/wizard/__init__.py", "server/wizard/__main__.py", "server/wizard/bridge.py", "server/wizard/core.py",
    "server/wizard/httpd.py", "server/wizard/serverguard.py", "server/wizard/static/index.html",
    "server/wizard/static/wizard.css", "server/wizard/static/wizard.js",
    "deploy/imagesrv-wizard.service", "deploy/imagesrv-wizard-rerun.service", "deploy/nftables-wizard.sh",
]

#: what the ISO (firstboot, the live installer, the failure screen) and the installed server use -- "מה שאסור".
STAYS = [
    "deploy/setup-boot-server.sh", "tools/iso/firstboot.sh", "tools/iso/firstboot-answers.sh",
    "installer/imagesrv-install", "installer/lib/failgui.sh", "installer/lib/finish.sh",
    "deploy/imagesrv-dcui.service", "deploy/imagesrv-installer-gui.service", "server/core/hostname_rule.py",
    "native-gui/src/install.c", "server/dcui/data.py",
]

#: code that ships; docs, tests and the changelog may still tell the story.
SHIPPED_DIRS = ("server", "deploy", "installer", "tools", "boot", "agent")
NAMES = re.compile(r"imagesrv-wizard|nftables-wizard|server\.wizard|server/wizard|IMAGESRV_WIZARD")
#: code that tells the story in a comment: the deleted file's name as the origin of something that stays.
STORY = {"tools/iso/firstboot-answers.sh", "server/dcui/data.py"}


@pytest.mark.parametrize("path", GONE)
def test_the_wizards_files_are_gone(path):
    assert not (REPO / path).exists(), path


@pytest.mark.parametrize("path", STAYS)
def test_what_the_iso_and_the_installed_server_use_stays(path):
    assert (REPO / path).is_file(), path


def test_the_journal_still_reads_the_wizard_event_old_servers_wrote():
    assert '"dcui_wizard_rerun"' in (REPO / "server" / "console" / "journal_he.py").read_text(encoding="utf-8")


def test_the_data_dir_keeps_wizard_reserved_a_folder_from_an_old_server_may_still_be_there():
    from server.storage import locations

    assert "wizard" in locations.DATA_DIR_RESERVED


def test_no_shipped_file_names_the_deleted_units_or_module():
    named = []
    for top in SHIPPED_DIRS:
        for path in (REPO / top).rglob("*"):
            if not path.is_file() or path.suffix in {".pyc", ".png", ".ico", ".bin", ".gz", ".zst"}:
                continue
            if "__pycache__" in path.parts or "node_modules" in path.parts or "vendor" in path.parts:
                continue
            rel = path.relative_to(REPO).as_posix()
            if rel in STORY:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            hits = NAMES.findall(text)
            if hits:
                named.append(f"{rel}: {sorted(set(hits))}")
    assert named == []


def test_setup_boot_server_no_longer_installs_wizard_units_or_waits_for_a_handoff():
    code = (REPO / "deploy" / "setup-boot-server.sh").read_text(encoding="utf-8")
    assert "wizard" not in code.lower()
    assert "run systemctl enable --now imagesrv-server" in code      # the server still starts


def test_first_boot_still_starts_the_dcui_from_the_answers():
    code = (REPO / "tools" / "iso" / "firstboot.sh").read_text(encoding="utf-8")
    assert "systemctl restart imagesrv-dcui.service" in code
