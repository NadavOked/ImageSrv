"""#4986 -- after an update the server's stick defaults reach the stick's ``settings.json``: only the fields it lacks.

The stick is the one of test_usb_stick_update_2219 (two directories). What is held here:

* a field the stick already has stays exactly as the stick has it (the operator may have changed it there); a field it lacks is
  added from what the admin stored on the server; every other field of the file, and the rest of the data partition, is unchanged;
* nothing stored on the server = the data partition is not even opened (the update's old promise stands);
* a ``settings.json`` that is not an object is not touched, and says so; a data partition that does not open is said -- and in both
  the update itself is still ``ok``: the stick boots the new version;
* the new file is written whole (``.new`` and a rename: no leftover), and read back.
"""

from __future__ import annotations

import json
import os

import pytest

pytest.importorskip("fastapi")

from server.db import set_setting  # noqa: E402
from server.usbstick.device import StickError  # noqa: E402
from test_usb_stick_update_2219 import NEW, FakeStick, env, plan_of, update  # noqa: E402,F401

pytestmark = pytest.mark.skipif(os.name == "nt", reason="the stick update runs on the server: Linux only")


def settings_of(fake: FakeStick) -> dict:
    return json.loads((fake.data / "settings.json").read_text(encoding="utf-8"))


def test_only_the_fields_the_stick_lacks_are_added_and_what_it_has_stays(tmp_path, env):
    fake = FakeStick(tmp_path)               # settings.json: min_free_gb 30 and a drawer map
    e = env(fake)
    set_setting(e.conn, "usb_min_free_gb", "50")           # the stick has 30: the stick's value stays
    set_setting(e.conn, "usb_readback_mode", "full")
    set_setting(e.conn, "usb_poweroff_s", "0")
    reports = fake.snapshot(fake.data / "reports")
    got = update(e).json()
    assert got["state"] == "ok" and got["defaults"] == {"state": "ok", "written": ["poweroff_s", "readback_mode"]}, got
    assert settings_of(fake) == {"min_free_gb": 30, "drawer_slots": {"HP 8100": {"ata1": 2}}, "readback_mode": "full", "poweroff_s": 0}
    assert fake.snapshot(fake.data / "reports") == reports and (fake.data / "server-sync" / "rates.json").exists()
    assert sorted(p.name for p in fake.data.iterdir()) == ["reports", "server-sync", "settings.json"], "a .new file was left behind"
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}
    detail = e.conn.execute("SELECT detail FROM journal WHERE event = 'usb_stick_update'").fetchone()["detail"]
    assert "readback_mode" in detail, detail


def test_a_stick_with_no_settings_file_gets_the_stored_fields_and_the_rest_stay_the_sticks_default(tmp_path, env):
    fake = FakeStick(tmp_path)
    (fake.data / "settings.json").unlink()
    e = env(fake)
    set_setting(e.conn, "usb_temp_warn_c", "70")
    got = update(e).json()
    assert got["defaults"] == {"state": "ok", "written": ["temp_warn_c"]}, got
    assert settings_of(fake) == {"temp_warn_c": 70}        # a number, not "70"; the keys nobody set are not pinned


def test_nothing_stored_means_the_data_partition_is_not_opened(tmp_path, env):
    fake = FakeStick(tmp_path)
    before = fake.snapshot(fake.data)
    e = env(fake)
    digest = plan_of(e)["update"]["digest"]       # the page reads the data partition (read-only); the update itself must not
    fake.events.clear()
    got = update(e, digest).json()
    assert got["state"] == "ok" and got["defaults"] == {"state": "none", "written": []}, got
    assert not [ev for ev in fake.events if ev.startswith("data:")], fake.events
    assert fake.snapshot(fake.data) == before


def test_a_stick_that_has_every_stored_field_is_not_written(tmp_path, env):
    fake = FakeStick(tmp_path)
    before = (fake.data / "settings.json").read_bytes()
    e = env(fake)
    set_setting(e.conn, "usb_min_free_gb", "50")
    got = update(e).json()
    assert got["defaults"] == {"state": "none", "written": []}, got
    assert (fake.data / "settings.json").read_bytes() == before


@pytest.mark.parametrize("content", [b"{not json", b"[1, 2]"], ids=["not-json", "a-list"])
def test_a_settings_file_that_is_not_an_object_is_left_as_it_is_and_said(tmp_path, env, content):
    fake = FakeStick(tmp_path)
    (fake.data / "settings.json").write_bytes(content)
    e = env(fake)
    set_setting(e.conn, "usb_readback_mode", "full")
    got = update(e).json()
    assert got["state"] == "ok" and got["defaults"]["state"] == "refused" and got["defaults"]["error"], got
    assert (fake.data / "settings.json").read_bytes() == content
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}


def test_a_data_partition_that_does_not_open_is_said_and_the_update_still_stands(tmp_path, env):
    fake = FakeStick(tmp_path)

    def broken(stick, *, write=False):
        raise StickError("העיגון נכשל")
    e = env(fake, hooks={**fake.hooks(), "open": broken})     # the update's own hooks never use "open"
    set_setting(e.conn, "usb_readback_mode", "full")
    got = update(e).json()
    assert got["state"] == "ok" and got["defaults"]["state"] == "failed" and got["defaults"]["error"], got
    assert fake.boots() == {"grub": NEW, "syslinux": NEW}


def test_a_failed_update_does_not_touch_the_data_partition(tmp_path, env):
    fake = FakeStick(tmp_path)
    e = env(fake)
    set_setting(e.conn, "usb_readback_mode", "full")
    digest = plan_of(e)["update"]["digest"]
    before = fake.snapshot(fake.data)
    fake.pull_at = 1                                       # the stick is gone from the next operation on
    got = update(e, digest)
    assert not (got.status_code == 200 and got.json()["state"] == "ok"), got.text
    assert fake.snapshot(fake.data) == before
