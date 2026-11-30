"""#3050 -- the stick's size is watched against the Release file cap, and the chain stops on it.

A GitHub Release takes 2 GiB (2147483648) a file. Nadav 12/11: continue under 2 GB, and when the image
passes 1.9 GB (1,900,000,000 bytes) say so by name. Before this, the first release past the cap would have
died at the attach step, after the whole gate had passed. Two places now stop it:

* `tools/build_usb_clone.sh` prints `usb-size: <bytes> bytes (limit N)` for every build and refuses a
  release stick over the limit with `usb-size: OVER the limit` -- before any image is written. A lab stick
  (`--lab-iso`) is never attached, so for it the same line is a warning.
* `tools/git/release-assets.sh` refuses an ISO or a stick over the limit before it reads the install log or
  touches a Release.

The limit is 1.9 GB by default; the tests lower it with `IMAGESRV_USB_MAX_BYTES` / `RELEASE_ASSET_LIMIT_BYTES`
(the build test strips every `USB_*` variable, so the build's knob has another prefix).

Negative control (bakara-shlilit): both production files reverted to the base.
This is the first slice of #3050 only: the compressed attach and its sha256 of the raw image are not here.
"""

from __future__ import annotations

import pytest

from native import requires_native
from test_cloner_gui import BASH, posix
from test_dev_tools_release_assets import ISO, USB, Box
from test_usb_install_build_2062 import build, make_iso

DEFAULT_LIMIT = 1_900_000_000


# --- the release gate (bash + a fake gh: runs anywhere the neighbouring release-assets tests run) -------


@pytest.fixture()
def box(tmp_path):
    return Box(tmp_path)


def test_a_file_over_the_limit_stops_the_upload_by_name(box):
    iso_size = (box.files / ISO).stat().st_size
    p = box.run(RELEASE_ASSET_LIMIT_BYTES=str(iso_size - 1))
    assert p.returncode == 1, p.stdout + p.stderr
    assert f"{ISO} הוא {iso_size} בייט" in p.stderr and "#3050" in p.stderr
    assert box.uploaded() == [] and box.uploaded("o_private") == []


def test_a_usb_image_over_the_limit_stops_the_upload_too(box):
    usb_size = (box.files / USB).stat().st_size
    (box.files / ISO).write_bytes(b"i" * 100)   # only the stick is over now, so it is the one named
    p = box.run(RELEASE_ASSET_LIMIT_BYTES=str(usb_size - 1))
    assert p.returncode == 1 and f"{USB} הוא {usb_size} בייט" in p.stderr, p.stdout + p.stderr
    assert box.uploaded() == []


def test_files_at_exactly_the_limit_still_upload(box):
    biggest = max((box.files / ISO).stat().st_size, (box.files / USB).stat().st_size)
    p = box.run(RELEASE_ASSET_LIMIT_BYTES=str(biggest))
    assert p.returncode == 0, p.stderr
    assert box.uploaded() == sorted([ISO, ISO + ".sha256", USB, USB + ".sha256"])


def test_the_default_limit_is_1_9_gb():
    from test_dev_tools_release_assets import TOOL
    assert f"RELEASE_ASSET_LIMIT_BYTES:-{DEFAULT_LIMIT}" in TOOL.read_text(encoding="utf-8")


# --- the stick build (needs the real image tools: runs where test_usb_install_build_2062 runs) ------------

needs_build_tools = requires_native(("bash", BASH), "mformat", "mcopy", "mmd", "mdir", "mtype", "sfdisk", "cpio",
                                    "zstd", "git", "od", "python3", posix=True)


@needs_build_tools
def test_every_build_says_its_size_and_a_stick_over_the_limit_is_refused_before_any_image(tmp_path, monkeypatch):
    result, img = build(tmp_path)
    assert result.returncode == 0 and img is not None, result.stdout + result.stderr
    size = img.stat().st_size
    assert f"usb-size: {size} bytes (limit {DEFAULT_LIMIT})" in result.stderr, result.stderr

    monkeypatch.setenv("IMAGESRV_USB_MAX_BYTES", str(size))      # at the limit: builds
    at, img_at = build(tmp_path)
    assert at.returncode == 0 and img_at is not None, at.stdout + at.stderr

    monkeypatch.setenv("IMAGESRV_USB_MAX_BYTES", str(size - 1))  # one byte over: refused, by name
    over_dir = tmp_path / "over"
    over_dir.mkdir()
    over, img_over = build(over_dir)
    assert over.returncode != 0 and img_over is None, over.stdout + over.stderr
    assert f"usb-size: OVER the limit: {size} bytes, limit {size - 1} (#3050)" in over.stderr, over.stderr
    assert not list(over_dir.rglob("imagesrv-usb-*.img")), "an image was written before the size was refused"


@requires_native(("bash", BASH), "mformat", "mcopy", "mmd", "mdir", "mtype", "sfdisk", "cpio", "zstd", "git", "od",
                 "xorriso", "python3", posix=True)
def test_a_lab_stick_over_the_limit_only_warns(tmp_path, monkeypatch):
    monkeypatch.setenv("IMAGESRV_USB_MAX_BYTES", "1000")
    iso = make_iso(tmp_path, manifest={"imagesrv_tag": "v0.0.1-other", "lab_overlay": False})
    result, img = build(tmp_path, "--server-iso", posix(iso), "--lab-iso")
    assert result.returncode == 0 and img is not None, result.stdout + result.stderr
    assert "WARNING: usb-size: over the 1000 limit" in result.stderr
