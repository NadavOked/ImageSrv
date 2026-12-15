"""#2219 -- which ImageSrv is on the stick, read-only: the first half of "update the stick from the server".

The stick's software is all on its boot partition (IMGSRV_USB): the kernel, the initramfs and
``imagesrv-usb.json``, which ``tools/build_usb_clone.sh`` writes with the version it was built from.
What the operator set is all on the data partition (IMGSRV_DATA), which this module never opens.

``read`` takes the mounted boot partition (read-only, ``device.open_stick(which="boot")``) and
``judge`` says how the stick stands against this server:

* ``same``  -- the very version string of the server;
* ``older`` / ``newer`` -- by the leading MAJOR.MINOR.PATCH of the two tags;
* ``other_build`` -- the same release number, another build (``v0.93.0`` against ``v0.93.0-3-gabc``);
* ``unread`` -- it could not be told. **Not checked is not "the same version"** (principle 5): a
  manifest that is missing, not an object, without a version, or a server that does not know its own
  version all end here, with the reason by name.

``updatable`` is true only for a stick that says ``"format": 2`` -- two software slots and a
one-sector pointer (``slots.py``), the only layout that can be updated on FAT without a moment in
which the stick does not boot. Its version is **the version of the slot its pointers name**
(``slot.json``), not the ``version`` of ``imagesrv-usb.json``, which stays what the stick was first
written with; pointers that disagree are ``split`` (an update stopped between them). A stick of
format 1 (no ``format`` key: every stick before #2219) is named, with both versions, and told to be
written again -- "old sticks are not supported" (#2862) -- never changed in place.

Nothing here writes. The update itself is ``update.py``.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("imagesrv.usbstick")

MANIFEST = "imagesrv-usb.json"
MAX_MANIFEST = 64 * 1024
SAME, OLDER, NEWER, OTHER_BUILD, UNREAD, SPLIT = "same", "older", "newer", "other_build", "unread", "split"
_TAG = re.compile(r"^v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:[-+][A-Za-z0-9._+-]*)?$")
_PLAIN = re.compile(r"^[A-Za-z0-9._+-]{1,80}$")


class SoftwareError(Exception):
    """The stick's manifest could not be read -- the message is for the operator."""


@dataclass(frozen=True)
class Software:
    state: str
    stick_version: str | None
    server_version: str | None
    format: int | None
    updatable: bool
    reason: str
    install_tag: str | None = None        # #2062: the server ISO on the stick's third partition, or None

    def public(self) -> dict:
        return {"state": self.state, "stick_version": self.stick_version, "server_version": self.server_version,
                "format": self.format, "updatable": self.updatable, "reason": self.reason,
                "install_tag": self.install_tag}


def release(version: str) -> tuple[int, int, int] | None:
    """The leading MAJOR.MINOR.PATCH of a tag; None when the string is not one (a bare hash, "unknown")."""
    m = _TAG.fullmatch(version or "")
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def read(root: Path) -> dict:
    """``imagesrv-usb.json`` of the mounted boot partition. Raises ``SoftwareError`` by name."""
    path = Path(root) / MANIFEST
    try:
        if path.is_symlink() or not path.is_file():
            raise SoftwareError(f"במחיצת התוכנה של הדיסק-און-קי אין {MANIFEST} — הגרסה שלו לא נקראה")
        with open(path, "rb") as fh:
            raw = fh.read(MAX_MANIFEST + 1)
    except OSError as exc:
        log.warning("usb stick: %s not read: %s", MANIFEST, exc)
        raise SoftwareError(f"{MANIFEST} לא נקרא מהדיסק-און-קי (הפרטים ביומן השרת)") from exc
    if len(raw) > MAX_MANIFEST:
        raise SoftwareError(f"{MANIFEST} גדול מ-{MAX_MANIFEST} בייט — לא קראתי אותו")
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SoftwareError(f"{MANIFEST} אינו JSON תקין — הגרסה של הדיסק-און-קי לא נקראה") from exc
    if not isinstance(doc, dict):
        raise SoftwareError(f"{MANIFEST} אינו אובייקט JSON — הגרסה של הדיסק-און-קי לא נקראה")
    return doc


def _unread(reason: str, stick: str | None = None, server: str | None = None) -> Software:
    return Software(UNREAD, stick, server, None, False, reason)


def judge(manifest: dict, server_version: str, layout=None) -> Software:
    """How the stick stands against this server. Never raises: what cannot be told is ``unread``.
    ``layout`` (``slots.Layout``) is what a format-2 stick's pointers and slots say."""
    stick = manifest.get("version")
    if not isinstance(stick, str) or not _PLAIN.fullmatch(stick):
        return _unread(f"ב-{MANIFEST} של הדיסק-און-קי אין גרסה תקינה — לא ידוע איזו גרסה עליו")
    server = server_version if isinstance(server_version, str) and _PLAIN.fullmatch(server_version) else None
    if server is None:
        return _unread("השרת אינו יודע את הגרסה של עצמו — לא ניתן להשוות לדיסק-און-קי", stick)
    fmt = manifest.get("format", 1)
    if isinstance(fmt, bool) or fmt not in (1, 2):
        return _unread(f"פורמט הדיסק-און-קי ({fmt!r}) אינו מוכר לשרת הזה — לא נגעתי בו", stick, server)
    install = manifest.get("install")
    tag = install.get("tag") if isinstance(install, dict) and isinstance(install.get("tag"), str) else None
    if fmt == 2:
        if layout is None:
            return _unread("המשבצות וההצבעות של הדיסק-און-קי לא נקראו — לא ידוע מאיזו גרסה הוא עולה", stick, server)
        if layout.active is None:
            said = ", ".join(f"{ld}: {layout.slots[s].version if layout.slots[s] else 'משבצת לא שלמה'}"
                             for ld, s in layout.pointing.items())
            return Software(SPLIT, None, server, fmt, True,
                            f"עדכון קודם של הדיסק-און-קי נעצר באמצע החלפת ההצבעה ({said}). השלימו את העדכון.", tag)
        booted = layout.slots[layout.active]
        if booted is None or not _PLAIN.fullmatch(booted.version):
            return _unread(f"המשבצת שממנה הדיסק-און-קי עולה ({layout.active}) אינה שלמה — הגרסה שלו לא נקראה",
                           None, server)
        stick = booted.version
    if stick == server:
        return Software(SAME, stick, server, fmt, False, "", tag)
    a, b = release(stick), release(server)
    if a is None or b is None:
        return _unread(f"הגרסה של הדיסק-און-קי ({stick}) או של השרת ({server}) אינה תג גרסה — לא ניתן להשוות",
                       stick, server)
    state = OLDER if a < b else NEWER if a > b else OTHER_BUILD
    said = {OLDER: "ישנה מ", NEWER: "חדשה מ", OTHER_BUILD: "בנייה אחרת של "}[state]
    reason = f"הדיסק-און-קי בגרסה {stick}, {said}גרסת השרת ({server})."
    if fmt != 2:
        # #2862: an old stick is named and not adapted to. In place it cannot be updated without a moment
        # in which it does not boot (FAT has no atomic replace) -- it is written again.
        reason += " הוא בפורמט ישן שאינו מתעדכן במקום: צרבו אותו מחדש מהתמונה של הגרסה הזו."
    return Software(state, stick, server, fmt, fmt == 2, reason, tag)
