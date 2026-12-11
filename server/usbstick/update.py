"""#2219 -- update the software on the stick from the server, and never leave a stick that does not boot.

Built on the sync's shape (#1920, ``sync.py``): ``plan`` opens the stick **read-only** and says exactly
what an update would do, with a ``digest``; ``run`` takes the digest the operator approved, plans again
from what is on the stick now, and refuses (``sync.PlanChanged``) when it is not that plan.

**What is written, and in which order** (a stick pulled at any point boots a whole version):

1. the slot the stick does NOT boot from (``slots.py``): its ``slot.json`` is removed first, then
   ``vmlinuz`` and ``initrd.img`` are written and fsynced, then the new ``slot.json`` -- with the boot
   partition mounted read-write for this step only. Pulled here: every pointer still names the old slot,
   which no byte of this step touched; the half-written slot has no ``slot.json`` and is written again
   next time.
2. the partition is unmounted, **mounted read-only and the slot read back**: ``slot.json`` byte for
   byte, both files by sha256 against what the server holds. Not the same = stop; nothing points there.
3. each pointer -- one sector -- is read from the partition itself and must be, byte for byte, the pointer
   that names the old slot; then that sector is rewritten in place, and read back. GRUB's first, then
   syslinux's. Pulled between the two: UEFI boots the new version, BIOS the old one, both whole; the next
   plan says ``finish`` and only rewrites the pointer that is behind. A write that was started and could
   not be confirmed is ``unverified`` -- the pointer is the old one or the new one, and both slots are whole.
4. the partition is mounted read-only once more and the layout read through the filesystem: every
   pointer names the new slot, and its ``slot.json`` says the new version. Only that is "updated".

**What the update never opens:** the data partition (``IMGSRV_DATA`` -- ``settings.json`` with every
setting and the drawer mapping, ``reports/``, ``server-sync/``, ``survey/``) and the install partition
(#2062) -- except for one thing, after a successful update and only when the admin stored the stick's defaults
on the server (#4986): ``defaults.carry`` adds to ``settings.json`` the fields the stick does not have yet.
``KEPT`` is that list, as the operator reads it. On the boot partition it writes two files and
``slot.json`` in one slot directory and at most two sectors; the boot loaders, their configs and
``imagesrv-usb.json`` are never rewritten.

**What the server writes** is what ``tools/build_usb_clone.sh --publish`` put in ``<data_dir>/usb/slot/``:
the stick's own kernel and initramfs of a release, with their ``slot.json``. It is offered only when its
version is this server's version -- a server never writes another release's software to a stick.

**What this cannot promise:** a flash controller that tears the write of a single sector. Everything
above it -- FAT, the directory, a rename -- is kept out of the switch on purpose.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from server.db import SqlConnection, journal, now_iso
from server.usbstick import defaults, slots, software, sync
from server.usbstick.device import Stick, StickError

log = logging.getLogger("imagesrv.usbstick_update")


def _said(exc: BaseException) -> str:
    """What the console may show of a failure: our own refusals (StickError, UpdateError, ...) say it in our words;
    an OSError's text (errno, path) goes to the server log and the answer gets a fixed sentence (CodeQL
    py/stack-trace-exposure, as in #2510)."""
    if isinstance(exc, OSError):
        log.warning("usb stick update: %s: %s", type(exc).__name__, exc)
        return "שגיאת קלט/פלט מול הדיסק-און-קי או מול השרת (הפרטים ביומן השרת)"
    return str(exc)

PAYLOAD_DIR = ("usb", "slot")
NONE, UPDATE, FINISH, REFUSE = "none", "update", "finish", "refuse"
#: beyond the two files: slot.json and the directory entries.
MARGIN = 1 << 20
BLOCK = 1 << 20

#: what an update leaves exactly as it was -- shown to the operator before they approve.
KEPT = (
    "כל ההגדרות (settings.json): מקום פנוי מינימלי, אימות מלא או מדגם, אזהרת CRC, סף חום, צליל, כיבוי אוטומטי",
    "מיפוי החיבורים ושמות המגירות, לכל הדגמים שנשמרו",
    "דוחות השיכפול ויומן הלמידה (reports/), ודוחות האבחון",
    "מה שהשרת כתב בסנכרון (server-sync/)",
    "נתוני הסקר (survey/), בדיסק-און-קי של סקר",
    "מחיצת חבילות התקנת השרת, אם יש — היא נשארת בגרסה שבה נצרבה",
    "הגרסה הקודמת של התוכנה: היא נשארת במשבצת השנייה עד העדכון הבא",
)


class UpdateError(Exception):
    """The update could not be planned or stopped part-way -- the message is for the operator."""


class Unconfirmed(UpdateError):
    """A pointer's sector was sent to be written and the write could not be confirmed: it may be the old
    pointer or the new one. Never reported as "nothing changed"."""


@dataclass(frozen=True)
class Payload:
    directory: Path
    slot: slots.Slot                     # the version and the two files' sha256 and size


def read_payload(data_dir: Path | None) -> Payload:
    """The stick software this server holds. Raises ``UpdateError`` by name; sizes are checked here,
    the sha256 of each file while it is copied (``write_slot``)."""
    if data_dir is None:
        raise UpdateError("לשרת אין תיקיית נתונים — אין בו תוכנה לדיסק-און-קי")
    directory = Path(data_dir).joinpath(*PAYLOAD_DIR)
    try:
        slot = slots.read_slot(directory, "תוכנת הדיסק-און-קי שבשרת")
    except slots.SlotError as exc:
        raise UpdateError(str(exc)) from exc
    if slot is None:
        raise UpdateError("בשרת אין תוכנה לדיסק-און-קי (usb/slot) — בנו אותה: "
                          "sudo tools/build_usb_clone.sh --out /var/tmp/usb --publish <data_dir>")
    for name, _sha, size in slot.files:
        path = directory / name
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
                raise UpdateError(f"הקובץ {name} של תוכנת הדיסק-און-קי שבשרת חסר או אינו בגודל שרשום לו")
        except OSError as exc:
            raise UpdateError(f"הקובץ {name} של תוכנת הדיסק-און-קי שבשרת לא נקרא: {_said(exc)}") from exc
    return Payload(directory, slot)


@dataclass
class Plan:
    device_id: str
    action: str                          # none | update | finish | refuse
    reason: str = ""
    from_version: str | None = None
    to_version: str | None = None
    target: str | None = None            # the slot that will boot afterwards
    flips: tuple[str, ...] = ()          # the loaders whose pointer is rewritten, in order
    write_bytes: int = 0
    layout: slots.Layout | None = None
    payload: Payload | None = None
    notes: list[str] = field(default_factory=list)
    manifest: dict | None = None         # imagesrv-usb.json as read; None = it was not read

    def digest(self) -> str:
        lay = self.layout
        doc = {"device": self.device_id, "action": self.action, "target": self.target, "flips": list(self.flips),
               "from": self.from_version, "to": self.to_version,
               "files": list(self.payload.slot.files) if self.payload and self.action == UPDATE else [],
               "pointing": lay.pointing if lay else {}, "sectors": lay.sectors if lay else {},
               "seq": {s: (v.seq if v else None) for s, v in lay.slots.items()} if lay else {}}
        return hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()[:32]

    def public(self) -> dict:
        lay = self.layout
        return {"action": self.action, "reason": self.reason, "digest": self.digest(),
                "from_version": self.from_version, "to_version": self.to_version, "target": self.target,
                "flips": list(self.flips), "write_bytes": self.write_bytes, "notes": list(self.notes),
                "pointing": dict(lay.pointing) if lay else None,
                "slots": ({s: ({"version": v.version, "seq": v.seq} if v else None) for s, v in lay.slots.items()}
                          if lay else None),
                "kept": list(KEPT) if self.action in (UPDATE, FINISH) else []}


def _refuse(stick: Stick, reason: str, **extra) -> Plan:
    return Plan(stick.device_id, REFUSE, reason, **extra)


def plan(hooks: dict, stick: Stick, server_version: str, data_dir: Path | None) -> Plan:
    """Read-only. Never raises for a stick it cannot update: that is ``refuse`` with the reason."""
    manifest = None
    try:
        with hooks["open_boot"](stick) as root:
            manifest = software.read(root)
            if manifest.get("format", 1) != 2:
                return _refuse(stick, "הדיסק-און-קי בפורמט ישן (משבצת תוכנה אחת) ואינו מתעדכן במקום: עדכון כזה היה משאיר, "
                                      "אם נקטע, דיסק-און-קי שאינו עולה. צרבו אותו מחדש מהתמונה של הגרסה הזו.",
                               manifest=manifest)
            layout = slots.read_layout(root, manifest)
            room = _room(root)
            held = {s: _held(Path(root) / "imagesrv" / s) for s in slots.SLOTS}
    except (StickError, software.SoftwareError, OSError) as exc:
        return _refuse(stick, _said(exc) if manifest is None else f"מחיצת התוכנה של הדיסק-און-קי לא נקראה עד הסוף: {_said(exc)}")
    except slots.SlotError as exc:
        return _refuse(stick, str(exc), manifest=manifest)
    notes = list(layout.notes)
    if layout.active is None:
        # an update stopped between the two pointers: both slots boot. Finish towards the newer whole one.
        target = layout.newest_complete()
        newest = layout.slots[target] if target is not None else None
        if target is None or newest is None:
            return _refuse(stick, "ההצבעות של הדיסק-און-קי חלוקות ואין משבצת שלמה — צרבו אותו מחדש", layout=layout, manifest=manifest)
        flips = tuple(ld for ld in slots.LOADERS if layout.pointing.get(ld, target) != target)
        behind = layout.slots[slots.other(target)]
        return Plan(stick.device_id, FINISH, "עדכון קודם נעצר בין שתי ההצבעות: חלק מהמחשבים עולים מהגרסה החדשה וחלק מהישנה. "
                    "ההשלמה כותבת רק את ההצבעה שנשארה מאחור.", behind.version if behind else None,
                    newest.version, target, flips, 0, layout, None, notes, manifest)
    active = layout.slots[layout.active]
    if active is None:
        return _refuse(stick, f"המשבצת שממנה הדיסק-און-קי עולה ({layout.active}) אינה שלמה — לא נגעתי בו. צרבו אותו מחדש.",
                       layout=layout, manifest=manifest)
    if active.version == server_version:
        return Plan(stick.device_id, NONE, "", active.version, server_version, layout.active, (), 0, layout, None, notes, manifest)
    mine, theirs = software.release(server_version or ""), software.release(active.version)
    if mine is None or theirs is None:
        return _refuse(stick, f"הגרסה של הדיסק-און-קי ({active.version}) או של השרת ({server_version or 'לא ידועה'}) "
                              "אינה תג גרסה — לא ניתן להשוות", from_version=active.version, layout=layout, manifest=manifest)
    if theirs > mine:
        return _refuse(stick, f"הדיסק-און-קי בגרסה {active.version}, חדשה מגרסת השרת ({server_version}) — "
                              "השרת אינו מוריד גרסה לדיסק-און-קי", from_version=active.version, layout=layout, manifest=manifest)
    try:
        payload = read_payload(data_dir)
    except UpdateError as exc:
        return _refuse(stick, str(exc), from_version=active.version, layout=layout, manifest=manifest)
    if payload.slot.version != server_version:
        return _refuse(stick, f"תוכנת הדיסק-און-קי שבשרת היא מגרסה {payload.slot.version}, והשרת בגרסה {server_version} — "
                              "בנו אותה מחדש לגרסת השרת לפני שמעדכנים דיסק-און-קי", from_version=active.version, layout=layout, manifest=manifest)
    target = slots.other(layout.active)
    need = payload.slot.bytes() + MARGIN
    have = room + held[target]           # what is in the target slot now is replaced
    if need > have:
        return _refuse(stick, f"במחיצת התוכנה של הדיסק-און-קי אין מקום לגרסה החדשה (צריך {need} בייט, יש {have}) — "
                              "צרבו אותו מחדש", from_version=active.version, layout=layout, manifest=manifest)
    return Plan(stick.device_id, UPDATE, "", active.version, server_version, target,
                tuple(ld for ld in slots.LOADERS if ld in layout.sectors), payload.slot.bytes(), layout, payload, notes, manifest)


def _room(root: Path) -> int:
    st = os.statvfs(root)
    return st.f_bavail * st.f_frsize


def _held(directory: Path) -> int:
    try:
        return sum(p.stat().st_size for p in directory.iterdir() if p.is_file() and not p.is_symlink())
    except OSError:
        return 0


def write_slot(root: Path, new: slots.Slot, source: Path) -> None:
    """Step 1. slot.json goes first and comes back last: a slot without it was not finished."""
    directory = Path(root) / "imagesrv" / new.name
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise UpdateError(f"המשבצת {new.name} בדיסק-און-קי אינה תיקייה רגילה — לא כתבתי אליה")
    directory.mkdir(exist_ok=True)
    marker = directory / slots.SLOT_JSON
    if marker.exists():
        marker.unlink()
        _fsync_dir(directory)
    for name, sha, size in new.files:
        h, done = hashlib.sha256(), 0
        with open(source / name, "rb") as src, open(directory / name, "wb") as dst:
            for block in iter(lambda: src.read(BLOCK), b""):
                h.update(block)
                dst.write(block)
                done += len(block)
            dst.flush()
            os.fsync(dst.fileno())
        if done != size or h.hexdigest() != sha:
            raise UpdateError(f"הקובץ {name} שבשרת אינו מה שרשום לו (גודל או sha256) — המשבצת {new.name} לא הושלמה")
    with open(marker, "wb") as fh:
        fh.write(new.document())
        fh.flush()
        os.fsync(fh.fileno())
    _fsync_dir(directory)


def _fsync_dir(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def verify_slot(root: Path, want: slots.Slot) -> list[str]:
    """Step 2: what in the slot does not read back as ``want``. [] = the slot is whole."""
    directory = Path(root) / "imagesrv" / want.name
    bad = []
    try:
        with open(directory / slots.SLOT_JSON, "rb") as fh:
            if fh.read(slots.MAX_SLOT_JSON + 1) != want.document():
                bad.append(slots.SLOT_JSON)
    except OSError:
        bad.append(slots.SLOT_JSON)
    for name, sha, size in want.files:
        h, done = hashlib.sha256(), 0
        try:
            with open(directory / name, "rb") as fh:
                for block in iter(lambda: fh.read(BLOCK), b""):
                    h.update(block)
                    done += len(block)
        except OSError:
            bad.append(name)
            continue
        if done != size or h.hexdigest() != sha:
            bad.append(name)
    return bad


def _flip(hooks: dict, stick: Stick, loader: str, sector: int, old: str, new: str) -> None:
    """Step 3, one pointer: the sector must be the old pointer, becomes the new one, and reads back as it."""
    seen = hooks["read_sector"](stick, sector)
    if seen == slots.pointer_bytes(loader, new):
        return                                           # already there (a finish after a full first flip)
    if seen != slots.pointer_bytes(loader, old):
        raise UpdateError(f"סקטור {sector} של מחיצת התוכנה אינו ההצבעה של {loader} — לא כתבתי אליו")
    try:
        hooks["write_sector"](stick, sector, slots.pointer_bytes(loader, new))
        back = hooks["read_sector"](stick, sector)
    except (StickError, OSError) as exc:
        raise Unconfirmed(f"ההצבעה של {loader} (סקטור {sector}) נשלחה לכתיבה ולא אושרה: {_said(exc)}") from exc
    if back != slots.pointer_bytes(loader, new):
        raise Unconfirmed(f"ההצבעה של {loader} לא נקראה בחזרה כמו שנכתבה (סקטור {sector})")


def run(conn: SqlConnection, hooks: dict, stick: Stick, digest: str, user: str, server_version: str,
        data_dir: Path | None) -> dict:
    if not sync.LOCK.acquire(blocking=False):
        raise sync.Busy()
    try:
        current = plan(hooks, stick, server_version, data_dir)
        if current.digest() != digest:
            raise sync.PlanChanged()
        if current.action not in (UPDATE, FINISH):
            raise UpdateError(current.reason or "אין מה לעדכן בדיסק-און-קי")
        out = _apply(hooks, stick, current)
        if out["state"] == "ok":
            out["defaults"] = defaults.carry(conn, hooks, stick)   # #4986: the server's stick defaults, only the fields the stick lacks
        out.update({"device_id": stick.device_id, "by": user, "at": now_iso(), "action": current.action,
                    "from_version": current.from_version, "to_version": current.to_version, "target": current.target})
        journal(conn, "usb_stick_update",
                f"{out['state']} {stick.device_id}: {current.from_version} → {current.to_version} (משבצת {current.target})"
                + (f" · {out['error']}" if out.get("error") else "")
                + (f" · הגדרות ברירת מחדל: {out['defaults']['state']} {','.join(out['defaults']['written'])}".rstrip()
                   if out.get("defaults", {}).get("state") not in (None, "none") else ""), user)
        return out
    finally:
        sync.LOCK.release()


def _apply(hooks: dict, stick: Stick, p: Plan) -> dict:
    layout, target, payload = p.layout, p.target, p.payload
    # a plan that says update or finish always carries these; if one does not, nothing is written
    incomplete = UpdateError("התוכנית של העדכון אינה שלמה — לא נכתב דבר")
    if layout is None or target is None:
        raise incomplete
    source: Path | None = None            # where the new slot's files come from; None = finish, nothing to copy
    if p.action == UPDATE:
        active = layout.slots[layout.active] if layout.active is not None else None
        if payload is None or active is None:
            raise incomplete
        want = slots.Slot(target, payload.slot.version, active.seq + 1, payload.slot.files)
        source = payload.directory
    else:
        finish = layout.slots[target]
        if finish is None:
            raise incomplete
        want = finish
    boots = "הדיסק-און-קי עולה מהגרסה שהייתה עליו, כמו קודם"
    try:
        if source is not None:
            with hooks["open_slots"](stick) as root:
                write_slot(root, want, source)
        with hooks["open_boot"](stick) as root:
            bad = verify_slot(root, want)
    except (StickError, UpdateError, OSError) as exc:
        return {"state": "failed", "flipped": [], "error": f"המשבצת {target} לא נכתבה עד הסוף: {_said(exc)}. {boots}."}
    if bad:
        return {"state": "failed", "flipped": [],
                "error": f"המשבצת {target} לא נקראה בחזרה כמו שנכתבה ({', '.join(bad)}). {boots}."}
    flipped: list[str] = []
    try:
        for loader in p.flips:
            _flip(hooks, stick, loader, layout.sectors[loader], slots.other(target), target)
            flipped.append(loader)
    except Unconfirmed as exc:
        return {"state": "unverified", "flipped": flipped,
                "error": f"{exc}. שתי הגרסאות שלמות על הדיסק-און-קי, והוא עולה מאחת מהן; חברו אותו שוב: "
                         "השרת יגיד מאיזו, וישלים את העדכון אם צריך."}
    except (StickError, UpdateError, OSError) as exc:
        if not flipped:
            return {"state": "failed", "flipped": [], "error": f"ההצבעה לא הוחלפה: {_said(exc)}. {boots}."}
        return {"state": "split", "flipped": flipped,
                "error": f"ההצבעה הוחלפה רק בחלקה ({', '.join(flipped)}): {_said(exc)}. שתי הגרסאות שלמות על הדיסק-און-קי; "
                         "חברו אותו שוב והשלימו את העדכון."}
    # step 4: through the filesystem again. Written is not the same as there (principle 5).
    unverified = "ההצבעות נכתבו ונקראו בחזרה, אבל הבדיקה האחרונה דרך מערכת הקבצים לא עברה"
    try:
        with hooks["open_boot"](stick) as root:
            after = slots.read_layout(root, software.read(root))
    except (StickError, software.SoftwareError, slots.SlotError, OSError) as exc:
        return {"state": "unverified", "flipped": flipped,
                "error": f"{unverified}: {_said(exc)}. חברו את הדיסק-און-קי שוב ובדקו את הגרסה שלו."}
    landed = after.slots[target]
    if after.active != target or landed is None or landed.version != want.version:
        return {"state": "unverified", "flipped": flipped,
                "error": f"{unverified}: הדיסק-און-קי אינו מצביע על הגרסה החדשה כפי שנכתבה. בדקו אותו שוב לפני שמנתקים."}
    return {"state": "ok", "flipped": flipped, "verified": True}
