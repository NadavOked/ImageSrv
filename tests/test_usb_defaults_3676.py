"""#3676 (m3676 scene 3, slice 1): the clone stick's defaults as a server setting -- stored, validated with the stick's own bounds.

The bounds are `agent/lib/usb/usbclone.sh` (`usb_settings_load`): a value the console takes is never one the stick refuses."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from server.usbstick import defaults

URL = "/api/console/settings"
REPO = Path(__file__).resolve().parent.parent


def test_the_effective_values_are_the_sticks_own_defaults_when_nothing_is_set(server):
    got = server["admin"].get(URL).json()
    assert (got["usb_min_free_gb"], got["usb_readback_mode"], got["usb_temp_warn_c"], got["usb_poweroff_s"]) == ("20", "sample", "60", "20")


def test_a_written_value_is_stored_and_read_back(server):
    body = {"usb_min_free_gb": "50", "usb_readback_mode": "full", "usb_temp_warn_c": 70, "usb_poweroff_s": "0"}
    assert server["admin"].post(URL, json=body).status_code == 200
    got = server["admin"].get(URL).json()
    assert (got["usb_min_free_gb"], got["usb_readback_mode"], got["usb_temp_warn_c"], got["usb_poweroff_s"]) == ("50", "full", "70", "0")


@pytest.mark.parametrize("key,bad", [("usb_min_free_gb", "501"), ("usb_min_free_gb", "-1"), ("usb_min_free_gb", "020"),
                                     ("usb_temp_warn_c", "29"), ("usb_temp_warn_c", "101"), ("usb_poweroff_s", "3601"),
                                     ("usb_poweroff_s", True), ("usb_readback_mode", "fast"), ("usb_readback_mode", 1)])
def test_a_value_outside_the_sticks_bounds_is_refused_and_nothing_is_stored(server, key, bad):
    assert server["admin"].post(URL, json={key: bad}).status_code == 400
    assert server["admin"].get(URL).json()[key] == str(defaults.RANGES[key][0] if key != "usb_readback_mode" else "sample")


def test_a_damaged_stored_value_is_the_default_never_a_number_nobody_chose(server):
    from server.db import set_setting
    set_setting(server["ctx"].conn, "usb_min_free_gb", "9999")
    assert server["admin"].get(URL).json()["usb_min_free_gb"] == "20"


def test_the_bounds_here_are_the_bounds_of_the_stick():
    """The stick enforces `_usb_int V LOW HIGH` per field; the server must not accept a wider range than that."""
    script = (REPO / "agent/lib/usb/usbclone.sh").read_text(encoding="utf-8")
    for key, field in (("usb_min_free_gb", "min_free_gb"), ("usb_temp_warn_c", "temp_warn_c"), ("usb_poweroff_s", "poweroff_s")):
        m = re.search(rf"_usb_int \"\$_us_v\" (\d+) (\d+) && USB_\w+=\$_us_v \|\| _us_bad=\"\$_us_bad {field}=", script)
        assert m, field
        assert (int(m.group(1)), int(m.group(2))) == defaults.RANGES[key][1:], field
    for default, name in ((20, "USB_DEF_MIN_FREE_GB"), (60, "USB_DEF_TEMP_WARN_C"), (20, "USB_DEF_POWEROFF_S")):
        assert f"{name}={default}" in script
