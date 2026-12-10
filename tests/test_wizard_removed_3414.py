"""#3414 (slice 1): the browser install wizard's code is gone, and what the ISO uses is still there.

Nadav, 15/11: "the part where you install over the network was from before the ISO. It was supposed to be
deleted." #3412 (docs) and #3413 (first boot starts none of it) came first; this deletes the code. A deletion has
no behaviour for a test to catch, so the two things that can go wrong are checked instead: something that was
deleted is still there (or still named by code that ships), and something the ISO and the installed server
depend on went with it.

Not in this slice (the Issue lists them): the DCUI pre-install paths (``state=wizard-running``), the
``failgui.sh`` states, the install screen's rerun field. (``imagesrv-installer-gui.service`` went in slice 4: nothing started it.)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from interfaces_doc import interfaces_text
from test_agent import BASH

REPO = Path(__file__).resolve().parent.parent

GONE = [
    "server/wizard/__init__.py", "server/wizard/__main__.py", "server/wizard/bridge.py", "server/wizard/core.py",
    "server/wizard/httpd.py", "server/wizard/serverguard.py", "server/wizard/static/index.html",
    "server/wizard/static/wizard.css", "server/wizard/static/wizard.js",
    "deploy/imagesrv-wizard.service", "deploy/imagesrv-wizard-rerun.service", "deploy/nftables-wizard.sh",
    "deploy/imagesrv-installer-gui.service",           # slice 4: dead since #3413 (firstboot stopped starting it)
]

#: what the ISO (firstboot, the live installer, the failure screen) and the installed server use -- "מה שאסור".
STAYS = [
    "deploy/setup-boot-server.sh", "tools/iso/firstboot.sh", "tools/iso/firstboot-answers.sh",
    "installer/imagesrv-install", "installer/lib/failgui.sh", "installer/lib/finish.sh",
    "deploy/imagesrv-dcui.service", "server/core/hostname_rule.py",
    "native-gui/src/install.c", "server/dcui/data.py",
]

#: code that ships; docs, tests and the changelog may still tell the story.
SHIPPED_DIRS = ("server", "deploy", "installer", "tools", "boot", "agent")
NAMES = re.compile(r"imagesrv-wizard|nftables-wizard|server\.wizard|server/wizard|IMAGESRV_WIZARD|imagesrv-installer-gui")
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


# ---------------------------------------------------------------------------
# slice 3 (#3414): the words that still sent a person to the wizard
# ---------------------------------------------------------------------------

def test_the_first_boot_unit_no_longer_says_it_starts_an_installation_wizard():
    unit = (REPO / "tools" / "iso" / "imagesrv-firstboot.service").read_text(encoding="utf-8")
    description = re.search(r"^Description=(.*)$", unit, re.M)
    assert description, "the first-boot unit has no Description="
    assert "wizard" not in description.group(1).lower(), description.group(1)
    assert "ExecStart=/usr/local/sbin/imagesrv-firstboot" in unit      # the unit itself is what the ISO installs


@pytest.mark.skipif(BASH is None, reason="bash is required")
def test_the_live_installers_hold_notice_does_not_send_a_person_to_a_web_wizard(tmp_path):
    """The notice a person reads on a screen with no keyboard, repeated every minute: run for real (the
    installer sourced by bash, the hold's `sleep 60` ends the run), not read as text."""
    from test_failure_gui_server_1741 import _hold

    out = _hold(tmp_path, fb=False)["got"]
    assert "HOLD-LOOP" in out.stdout, out.stdout + out.stderr
    assert "Attach a screen and keyboard and power-cycle." in out.stdout
    assert "wizard" not in out.stdout.lower(), out.stdout


def test_interfaces_md_has_no_section_for_the_removed_wizard_and_keeps_the_numbers_of_the_rest():
    text = interfaces_text()          # #2579: the contract is the index plus its part files
    numbers = [int(n) for n in re.findall(r"^## (\d+)\. ", text, re.M)]
    assert 30 not in numbers, "the wizard's stub section is back"
    assert 29 in numbers and 31 in numbers and 32 in numbers, numbers        # nobody was renumbered
    assert "/api/wizard" not in text


# ---------------------------------------------------------------------------
# slice 6 (#3414): the stop of firstboot's temporary DHCP clients
# ---------------------------------------------------------------------------

@pytest.mark.skipif(BASH is None, reason="bash is required")
def test_writing_the_servers_nic_kills_no_dhcp_client_on_the_other_nics(tmp_path):
    """The Issue: "deploy/setup-boot-server.sh (dhcpcd -k): check first that no other path starts temporary DHCP; if
    so, delete". It was for the wizard's firstboot (#1181), which ran DHCP on every NIC; firstboot starts none since
    #2763 (test_iso_build), and the installed system gets no NIC config but the one this script writes. On a server
    whose other NICs have a DHCP client of their own, the loop took their address. Run for real: the installer's
    section that writes the servers NIC, three NICs in a fake /sys/class/net, a `dhcpcd` on PATH that logs its calls."""
    from test_installer_1131 import fake_tool, installer_function, run_bash

    text = (REPO / "deploy" / "setup-boot-server.sh").read_text(encoding="utf-8")
    start = text.index('say "כותב את הגדרת כרטיס השרתים')
    section = text[start:text.index("if (( ! DRY_RUN )); then", start)]
    sysnet = tmp_path / "sysnet"
    for nic in ("lo", "eth-srv", "eth-deploy", "eth-lab"):
        (sysnet / nic).mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake_tool(bindir, "dhcpcd", "exit 0")
    script = ("GRN=''; YEL=''; DIM=''; OFF=''; RED=''; DRY_RUN=0\n"
              f'SERVERS_IF=eth-srv; SERVERS_MODE=dhcp; SYS_NET="{sysnet.as_posix()}"\n'
              + "".join(installer_function(n) for n in ("say", "warn", "die", "run")) + section)
    proc = run_bash(script, tmp_path, bindir)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "eth-srv" in proc.stdout, proc.stdout                      # the section ran
    calls = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert [c for c in calls if c.startswith("dhcpcd")] == [], calls
    assert "temporary DHCP" not in proc.stdout + proc.stderr, proc.stdout + proc.stderr
