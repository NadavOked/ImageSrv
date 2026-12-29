"""#1233 part three, server B: pull an image straight from server A, on the primary's orders.

The primary decides *everything* and sends it in one authenticated request: which image, where A is, **A's key
fingerprint**, the one-time token A will honour, and **the image's manifest as the primary has it**. B trusts none of
what A says about the content: each partition file A serves is checked against the sha256 in the *primary's* manifest
(principle 6) in the staging area, and only then renamed into the library. A server that serves different bytes is
refused by name, and the primary then sends the image itself.

B refuses to start what it cannot finish correctly: an image with a file that has no sha256 to check (`db_update`), a
full disk, a location that is not mounted. It also stops on its own at `deadline_seconds`, a little before the primary
stops waiting, so a slow pull never keeps running behind a primary that has already fallen back.

Every failure is a `PeerPullError` with a stable `code` and a Hebrew sentence -- the primary writes both to its journal.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path
from typing import NoReturn
from urllib.parse import quote

from server.core.atomicfile import fsync_dir, fsync_file, write_atomic
from server.core import touch
from server.db import journal
from server.interserver import auth as interserver_auth
from server.interserver import (
    peer_grants,
    storage_client,
    storage_nodes,
    storage_transfer,
)
from server.storage import disk_reserve

log = logging.getLogger("imagesrv.peer_pull")

#: the longest a pull may be asked to run (source: estimate -- the same four hours as the grant's `TRANSFER_TTL_S`)
MAX_DEADLINE_S = peer_grants.TRANSFER_TTL_S

_busy: set[str] = set()
_busy_lock = threading.Lock()


class PeerPullError(Exception):
    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail


def _local(image_id: str, what: str, exc: OSError) -> str:
    """The system's text of a failure of this server's disk or socket (a path, a strerror) goes to the server log.
    What the primary is answered -- and what the journal of both servers holds -- is `what`, our sentence."""
    log.warning("peer pull of %s: %s: %s: %s", image_id, what, type(exc).__name__,
                interserver_auth.redact_secrets(str(exc)))
    return f"{what} — הפרטים ביומן השרת"


def _classify(exc: Exception) -> tuple[int, str]:
    """From the text of a client error (`... נכשל (403): ...`): A refusing the token is not a broken connection."""
    found = re.search(r"\((\d{3})\)", str(exc))
    if found and found.group(1) in ("401", "403"):
        return 502, "peer_grant_refused"
    return 502, "peer_download"


def _parse(image_id: str, body: dict) -> dict:
    """Everything the request must say, checked before the disk or the network is touched."""
    from server.library.images import (
        ImageLibrary,
        safe_partition_filename,
        streamed_partitions,
        validate_display_name,
    )

    def bad(detail: str, code: str = "peer_bad_request") -> NoReturn:
        raise PeerPullError(400, code, detail)

    token = body.get("token")
    if not isinstance(token, str) or not token.startswith(peer_grants.PREFIX) or len(token) > 200:
        bad("אסימון המשיכה חסר או אינו תקין")
    source = body.get("source")
    if not isinstance(source, dict) or not peer_grants.valid_spki(source.get("spki")):
        bad("טביעת המפתח של שרת המקור חסרה או אינה תקינה")
    try:
        host, port, _ = interserver_auth.parse_interserver_url(str(source.get("url") or ""))
    except interserver_auth.InterserverURLError as exc:
        bad(f"כתובת שרת המקור אינה תקינה: {exc}")
    if not peer_grants.valid_transfer_id(body.get("transfer_id")):
        bad("מזהה ההעברה אינו תקין")
    deadline = body.get("deadline_seconds")
    if isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not 1 <= deadline <= MAX_DEADLINE_S:
        bad("זמן ההמתנה אינו תקין")
    total = body.get("total_bytes")
    if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
        bad("גודל האימג' חסר או אינו תקין")
    manifest = body.get("manifest")
    if not isinstance(manifest, dict) or manifest.get("id") != image_id:
        bad("המניפסט חסר או שאינו של האימג' המבוקש")
    if manifest.get("db_update") is not None:
        # a file with no sha256 in the manifest cannot be checked here, and an unchecked file does not enter (principle 6)
        raise PeerPullError(409, "peer_unsupported", "באימג' יש עדכון UEFI db, שאין לו sha256 במניפסט לבדיקה — הוא מועבר מהראשי")
    problem = ImageLibrary._validate(manifest)
    if problem is not None:
        bad(f"המניפסט נפסל: {problem}")
    try:
        validate_display_name(str(manifest.get("name") or ""), "שם האימג'")
        if manifest.get("folder"):
            validate_display_name(str(manifest["folder"]), "שם התיקייה")
    except ValueError as exc:
        bad(str(exc))
    parts = streamed_partitions(manifest)
    for part in parts:
        if not safe_partition_filename(part["file"]) or not peer_grants.valid_spki(part.get("sha256")):
            bad(f"הקובץ {part['file']!r} במניפסט בלי שם בטוח או בלי sha256 תקין")
        if part["file"].lower() == "manifest.json":     # #4789: `_enter` writes the manifest under this name, after the sha256 check passed
            bad(f"הקובץ {part['file']!r} במניפסט הוא שם שמור של תיקיית האימג'")
    if not parts:
        bad("במניפסט אין קבצי מחיצה")
    return {"token": token, "host": host, "port": port, "spki": source["spki"], "deadline": float(deadline),
            "total": total, "manifest": manifest, "parts": parts,
            "location_id": str(body.get("location_id") or "loc_local")}


def run(ctx, *, image_id: str, body: dict) -> dict:
    """Pulls `image_id` from A and puts it in the library; the reply is what a push would answer. Journals the outcome."""
    from server.library.images import inside, valid_image_id
    from server.system import inflight

    if not isinstance(image_id, str) or not valid_image_id(image_id):
        raise PeerPullError(400, "peer_bad_request", f"מזהה אימג' לא תקין: {image_id!r}")
    try:
        req = _parse(image_id, body)
        if ctx.library.get(image_id) is not None:
            raise PeerPullError(409, "peer_exists", f"האימג' {image_id} כבר קיים בספריית המשני")
        with _busy_lock:
            if image_id in _busy:
                raise PeerPullError(409, "peer_busy", f"כבר רצה משיכה של {image_id} בשרת הזה")
            _busy.add(image_id)
        try:
            with inflight.holding("משיכת אימג' משרת משנה אחר"):
                done = _pull(ctx, image_id, req, inside)
        finally:
            with _busy_lock:
                _busy.discard(image_id)
    except PeerPullError as err:
        journal(ctx.conn, "storage_peer_pull_failed", f"{image_id}: {err.code}: {err.detail}", "")
        raise
    except Exception as exc:
        log.exception("peer pull of %s crashed", image_id)
        code = "peer_internal"
        detail = f"שגיאה פנימית במשיכה: {type(exc).__name__}"
        journal(ctx.conn, "storage_peer_pull_failed", f"{image_id}: {code}: {detail}", "")
        raise PeerPullError(500, code, detail) from exc
    # #4937: what crossed and how long it took -- measured here (the bytes that landed in the staging area, the clock of
    # this pull), not the primary's plan; the primary compares `bytes` with what it ordered.
    journal(ctx.conn, "storage_peer_pull_done",
            f'{image_id} "{done["name"]}" <- {req["host"]}:{req["port"]} — {done["bytes"]} בייטים ב-{done["seconds"]} שניות', "")
    return done


def _pull(ctx, image_id: str, req: dict, inside) -> dict:
    manifest, parts = req["manifest"], req["parts"]
    try:
        root, where = storage_transfer._pull_root(ctx, req["location_id"])
    except storage_transfer.TransferError as exc:
        raise PeerPullError(exc.status, "peer_location", exc.detail)
    incoming = inside(root / storage_transfer.INCOMING / image_id, root)
    if incoming is None:
        raise PeerPullError(500, "peer_location", "תיקיית הביניים יוצאת משורש הספרייה")
    files = [p["file"] for p in parts]
    try:
        root.mkdir(parents=True, exist_ok=True)
        storage_transfer._clear_incoming(incoming)        # never resume from an earlier try: the grant is one read per file
        storage_transfer._check_pull_space(root, incoming, files, req["total"], where)
    except RuntimeError as exc:
        raise PeerPullError(507, "peer_space", str(exc))
    except OSError as exc:
        raise PeerPullError(507, "peer_space", _local(image_id, "לא ניתן להכין את תיקיית הביניים", exc))
    started = time.monotonic()
    try:
        got = _download(ctx, image_id, req, files, incoming, root, started)
        _verify(req, parts, incoming)
        answer = _enter(ctx, image_id, manifest, files, incoming, root, inside, got)
        answer["seconds"] = round(time.monotonic() - started, 3)
        touch.note("interserver pull-from-peer", started, bytes=got, planned=req["total"])
        return answer
    except BaseException:
        storage_transfer._clear_incoming(incoming)
        raise


def _download(ctx, image_id: str, req: dict, files: list[str], incoming: Path, root: Path, started: float) -> int:
    """Returns the bytes that landed in `incoming`: the sizes of the files on disk, not the manifest's sum."""
    ident = storage_nodes.identity(ctx.conn)
    guard = disk_reserve.StreamGuard(lambda: shutil.disk_usage(root).free, "המשיכה משרת משנה אחר")
    seen = {"n": 0}
    timed_out: list[PeerPullError] = []     # the client wraps what a callback raises; this is how the cause survives

    def late() -> PeerPullError | None:
        if time.monotonic() - started > req["deadline"]:
            timed_out[:] = [PeerPullError(504, "peer_timeout",
                                          f"המשיכה משרת המקור לא הסתיימה תוך {int(req['deadline'])} שניות")]
            return timed_out[0]
        return None

    def on_progress(sent: int) -> None:
        if (err := late()) is not None:
            raise err
        if sent > seen["n"]:
            guard.wrote(sent - seen["n"])
        seen["n"] = sent

    client = storage_client.PinnedMTLSClient(
        req["host"], req["port"], expected_secondary_spki=req["spki"],
        cert_pem=ident["cert_pem"], key_pem=ident["key_pem"])
    try:
        client.open()
    except storage_client.InterserverClientError as exc:
        raise PeerPullError(502, "peer_connect", f"החיבור לשרת המקור נכשל — טביעת המפתח אינה תואמת או שאין חיבור: {exc}")
    except OSError as exc:
        raise PeerPullError(502, "peer_connect", _local(image_id, "החיבור לשרת המקור נכשל", exc))
    done = 0
    try:
        for name in files:
            if (err := late()) is not None:
                raise err
            seen["n"] = 0
            # #5197: the file name came from A's manifest; it is resolved and checked right here, and the download
            # and the size read below act on the resolved path -- `..` or a symlink out of `incoming` is refused.
            resolved = os.path.realpath(os.path.join(incoming, name))
            if not resolved.startswith(os.path.realpath(incoming) + os.sep):
                raise PeerPullError(502, "peer_download", f"הקובץ {name!r} במניפסט יוצא מתיקיית הביניים")
            dest = Path(resolved)
            try:
                client.get_stream(f"/images/{image_id}/files/{quote(name, safe='')}", req["token"], dest,
                                  on_progress=lambda n, base=done: on_progress(base + n), root=incoming)
            except PeerPullError:
                raise
            except (storage_client.InterserverClientError, OSError) as exc:
                if timed_out:
                    raise timed_out[0]
                status, code = _classify(exc)
                said = (_local(image_id, f"הורדת {name} משרת המקור נכשלה", exc) if isinstance(exc, OSError)
                        else f"הורדת {name} משרת המקור נכשלה: {interserver_auth.redact_secrets(str(exc))}")
                raise PeerPullError(status, code, said)
            done += dest.stat().st_size
            seen["n"] = done
    finally:
        client.close()
    return done


def _verify(req: dict, parts: list[dict], incoming: Path) -> None:
    """Every file against the sha256 **the primary sent**. A is not asked, and its own manifest is not read."""
    for part in parts:
        path = incoming / part["file"]
        if not path.is_file():
            raise PeerPullError(502, "peer_sha", f"חסר קובץ מחיצה אחרי ההורדה: {part['file']}")
        if storage_transfer._sha256_file(path) != part["sha256"]:
            raise PeerPullError(502, "peer_sha", f"אימות נכשל: {part['file']} שהגיש שרת המקור אינו תואם ל-sha256 של הראשי")


def _enter(ctx, image_id: str, manifest: dict, files: list[str], incoming: Path, root: Path, inside, measured: int) -> dict:
    """Manifest and files to disk, then the one `rename` that makes the image visible -- like the primary's own pull."""
    public = {k: v for k, v in manifest.items() if not str(k).startswith("_")}
    for name in files:
        fsync_file(incoming / name)
    write_atomic(incoming / "manifest.json", json.dumps(public, ensure_ascii=False, indent=2) + "\n")
    fsync_dir(incoming)
    target = inside(root / image_id, root)
    if target is None:
        raise PeerPullError(500, "peer_enter", "יעד האימג' יוצא משורש הספרייה")
    if ctx.library.get(image_id) is not None or target.exists():
        raise PeerPullError(409, "peer_exists", f"האימג' {image_id} כבר קיים בספריית המשני")
    try:
        incoming.rename(target)
    except OSError as exc:
        raise PeerPullError(500, "peer_enter", _local(image_id, "לא ניתן להכניס את האימג' לספרייה", exc))
    fsync_dir(root)
    return {"ok": True, "id": image_id, "name": manifest["name"], "bytes": measured}
