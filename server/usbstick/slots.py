"""#2219 -- the stick's two software slots and the one-sector pointers that say which one boots.

A format-2 stick (``tools/usb/slots.sh``) keeps its software twice on the boot partition:
``imagesrv/a`` and ``imagesrv/b``, each ``vmlinuz`` + ``initrd.img`` + ``slot.json`` (the version,
a sequence number, and the sha256 and size of the two files; **written last**, so a slot without it
is a slot that was not finished). Which slot boots is said by a pointer file of exactly one sector per
boot loader -- ``imagesrv/slot.cfg`` for GRUB, ``imagesrv/slot.sys`` for syslinux -- and
``imagesrv-usb.json`` records the sector of each inside the partition.

This module only reads and judges; it never writes. ``pointer_bytes`` is the one definition of what a
pointer's sector holds on the server side (the build has its own, and a test compares the two): a
sector that is not, byte for byte, one of the two pointers of its loader **is not a pointer**, and
nothing is concluded from it.
"""

from __future__ import annotations

import builtins
import json
import logging
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("imagesrv.usbstick")

SECTOR = 512
SLOTS = ("a", "b")
#: the order the pointers are rewritten in: UEFI first, then BIOS.
LOADERS = ("grub", "syslinux")
POINTER_PATHS = {"grub": "imagesrv/slot.cfg", "syslinux": "imagesrv/slot.sys"}
FILES = ("vmlinuz", "initrd.img")
SLOT_JSON = "slot.json"
MAX_SLOT_JSON = 16 * 1024


class SlotError(Exception):
    """The stick's slots or pointers could not be read as what they must be -- the message is for the operator."""


def other(slot: str) -> str:
    return "b" if slot == "a" else "a"


def pointer_bytes(loader: str, slot: str) -> bytes:
    """The whole sector of ``loader``'s pointer when it names ``slot``."""
    if loader not in LOADERS or slot not in SLOTS:
        raise ValueError(f"no such pointer: {loader}/{slot}")
    head = {"grub": f"set slot={slot}\n",
            "syslinux": f"KERNEL /imagesrv/{slot}/vmlinuz\nINITRD /imagesrv/{slot}/initrd.img\n"}[loader]
    head += f"# imagesrv-slot-pointer {loader} -- one sector, rewritten in place (#2219)\n"
    return (head + "\n" * (SECTOR - len(head))).encode("ascii")


def pointer_slot(loader: str, sector: bytes) -> str | None:
    """Which slot this sector names; None when it is not exactly one of the loader's two pointers."""
    for slot in SLOTS:
        if sector == pointer_bytes(loader, slot):
            return slot
    return None


@dataclass(frozen=True)
class Slot:
    name: str
    version: str
    seq: int
    files: tuple[tuple[str, str, int], ...]       # (file name, sha256, bytes), in FILES order

    def bytes(self) -> int:
        return sum(size for _name, _sha, size in self.files)

    def document(self) -> builtins.bytes:      # not ``bytes``: inside this class that name is the method above
        """slot.json as it is written -- and as it must read back."""
        doc = {"slot": self.name, "version": self.version, "seq": self.seq,
               "files": {name: {"sha256": sha, "bytes": size} for name, sha, size in self.files}}
        return (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")


def parse_slot(raw: bytes, where: str) -> Slot:
    """slot.json under a hard schema. Raises ``SlotError`` naming what is wrong."""
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SlotError(f"{where}: \u200fslot.json אינו JSON תקין") from exc
    if not isinstance(doc, dict):
        raise SlotError(f"{where}: \u200fslot.json אינו אובייקט")
    version, seq, files = doc.get("version"), doc.get("seq"), doc.get("files")
    if not isinstance(version, str) or not version or len(version) > 80:
        raise SlotError(f"{where}: אין גרסה ב-slot.json")
    if isinstance(seq, bool) or not isinstance(seq, int) or not 0 < seq < 10**9:
        raise SlotError(f"{where}: מספר הרצף ב-slot.json אינו תקין")
    if not isinstance(files, dict) or set(files) != set(FILES):
        raise SlotError(f"{where}: \u200fslot.json אינו מונה בדיוק את {' ו-'.join(FILES)}")
    out = []
    for name in FILES:
        one = files[name]
        sha, size = (one.get("sha256"), one.get("bytes")) if isinstance(one, dict) else (None, None)
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
            raise SlotError(f"{where}: \u200fsha256 של {name} ב-slot.json אינו תקין")
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            raise SlotError(f"{where}: הגודל של {name} ב-slot.json אינו תקין")
        out.append((name, sha, size))
    return Slot(str(doc.get("slot") or ""), version, seq, tuple(out))


def read_slot(directory: Path, where: str, name: str | None = None) -> Slot | None:
    """The slot in ``directory``. None = there is no slot.json: the slot was never finished.
    A slot.json that is there and wrong raises -- it is not "an empty slot". ``name``: the slot it
    must say it is (on the stick, the directory it is in)."""
    path = Path(directory) / SLOT_JSON
    try:
        if path.is_symlink():
            raise SlotError(f"{where}: \u200fslot.json אינו קובץ רגיל")
        if not path.exists():
            return None
        with open(path, "rb") as fh:
            raw = fh.read(MAX_SLOT_JSON + 1)
    except OSError as exc:
        log.warning("usb stick: slot.json of %s not read: %s", where, exc)
        raise SlotError(f"{where}: \u200fslot.json לא נקרא (הפרטים ביומן השרת)") from exc
    if len(raw) > MAX_SLOT_JSON:
        raise SlotError(f"{where}: \u200fslot.json גדול מדי")
    slot = parse_slot(raw, where)
    if name is not None and slot.name != name:
        raise SlotError(f"{where}: \u200fslot.json אומר שהוא המשבצת {slot.name or '?'}")
    return slot


@dataclass(frozen=True)
class Layout:
    sectors: dict[str, int]              # loader -> the pointer's sector in the boot partition
    pointing: dict[str, str]             # loader -> the slot its pointer names
    slots: dict[str, Slot | None]        # a, b -> what is there (None: not finished)
    notes: tuple[str, ...] = ()          # a slot.json that is there and wrong, by name

    @property
    def active(self) -> str | None:
        """The slot every pointer names; None when they disagree (an update stopped between them)."""
        named = set(self.pointing.values())
        return next(iter(named)) if len(named) == 1 else None

    def newest_complete(self) -> str | None:
        done = {s: v for s in SLOTS if (v := self.slots[s]) is not None}
        return max(done, key=lambda s: done[s].seq) if done else None


def read_layout(root: Path, manifest: dict) -> Layout:
    """The slots and pointers of a mounted format-2 boot partition. Raises ``SlotError`` by name."""
    listed = manifest.get("pointers")
    if not isinstance(listed, dict) or "grub" not in listed or not set(listed) <= set(LOADERS):
        raise SlotError("ב-imagesrv-usb.json של הדיסק-און-קי אין רשימת הצבעות תקינה — לא נגעתי בו")
    sectors, pointing = {}, {}
    for loader in LOADERS:
        if loader not in listed:
            continue
        one = listed[loader]
        sector = one.get("sector") if isinstance(one, dict) else None
        if not isinstance(one, dict) or one.get("path") != POINTER_PATHS[loader] \
                or isinstance(sector, bool) or not isinstance(sector, int) or sector <= 0:
            raise SlotError(f"ההצבעה של {loader} ב-imagesrv-usb.json אינה תקינה — לא נגעתי בדיסק-און-קי")
        path = Path(root) / POINTER_PATHS[loader]
        try:
            if path.is_symlink() or not path.is_file():
                raise SlotError(f"קובץ ההצבעה {POINTER_PATHS[loader]} חסר בדיסק-און-קי")
            with open(path, "rb") as fh:
                data = fh.read(SECTOR + 1)
        except OSError as exc:
            log.warning("usb stick: pointer %s not read: %s", POINTER_PATHS[loader], exc)
            raise SlotError(f"קובץ ההצבעה {POINTER_PATHS[loader]} לא נקרא (הפרטים ביומן השרת)") from exc
        slot = pointer_slot(loader, data)
        if slot is None:
            raise SlotError(f"קובץ ההצבעה {POINTER_PATHS[loader]} אינו הצבעה תקינה (סקטור אחד, a או b) — לא נגעתי בדיסק-און-קי")
        sectors[loader], pointing[loader] = sector, slot
    if len(set(sectors.values())) != len(sectors):
        raise SlotError("שתי ההצבעות ב-imagesrv-usb.json על אותו סקטור — לא נגעתי בדיסק-און-קי")
    found: dict[str, Slot | None] = {}
    notes = []
    for name in SLOTS:
        try:
            found[name] = read_slot(Path(root) / "imagesrv" / name, f"משבצת {name}", name)
        except SlotError as exc:
            # a slot whose slot.json is wrong is a slot that is not whole -- named, never booted into
            found[name] = None
            notes.append(str(exc))
    return Layout(sectors, pointing, found, tuple(notes))
