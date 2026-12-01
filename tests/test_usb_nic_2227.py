"""#2227: a USB network adapter appears only after the USB host controller is bound.

initmods.sh's NIC phase, with no NIC from modalias, loads every packaged NIC driver
(now including r8152/ax88179_178a/cdc_ether); the host controller used to come only
later, from the fixed list. Here: with no NIC at all, the controller is asked of
modprobe before the first NIC driver.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from native import requires_native
from test_cloner_gui import BASH, posix

REPO = Path(__file__).resolve().parent.parent
INITMODS = REPO / "agent" / "lib" / "core" / "initmods.sh"

pytestmark = requires_native(("bash", BASH))


def boot(tmp_path: Path, nics: list[str], with_nic: bool) -> list[str]:
    sysd = tmp_path / "sys"
    (sysd / "class" / "net").mkdir(parents=True)
    (sysd / "bus" / "pci" / "devices").mkdir(parents=True)
    if with_nic:   # a physical NIC has a `device` link
        (sysd / "class" / "net" / "eth0").mkdir()
        (sysd / "class" / "net" / "eth0" / "device").mkdir()
    mod = tmp_path / "mod"; mod.mkdir()
    (mod / "modules").write_text("usbcore\nxhci_hcd\nahci\n", newline="\n")
    (mod / "modules.nic").write_text("\n".join(nics) + "\n", newline="\n")
    log = tmp_path / "modprobe.log"
    script = (f'SYS_DIR={posix(sysd)!r}; MOD_DIR={posix(mod)!r}; _required=" "; '
              'poll_tick() { _tk=10; }; platform_module_expected() { return 1; }; '
              f'modprobe() {{ echo "$1" >> {posix(log)!r}; }}; '
              f'. {posix(INITMODS)!r}; mods_load_all')
    out = subprocess.run([BASH, "-c", script], capture_output=True, text=True, timeout=60,
                         stdin=subprocess.DEVNULL)
    assert out.returncode == 0, out.stderr
    return log.read_text().split() if log.exists() else []


def test_with_no_nic_the_usb_host_controller_loads_before_the_nic_drivers(tmp_path):
    asked = boot(tmp_path, ["e1000e", "r8152", "cdc_ether"], with_nic=False)
    assert "xhci_hcd" in asked and "r8152" in asked, asked
    assert asked.index("xhci_hcd") < asked.index("e1000e"), asked
    assert asked.index("xhci_hcd") < asked.index("r8152"), asked


def test_with_a_nic_present_the_nic_drivers_are_not_loaded_at_all(tmp_path):
    asked = boot(tmp_path, ["e1000e", "r8152"], with_nic=True)
    assert "r8152" not in asked and "e1000e" not in asked, asked
