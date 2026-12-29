"""#1233 part three, the primary: send an image from server A to server B instead of from here.

`source_routing.choose_source` names the stop (part two). This is the part that acts on it, under one rule: **the primary
stays the only root of trust, and the primary is always the way back.**

1. the primary asks A, over the channel it already has, to accept a one-time grant for *this* image and *this* transfer,
   tied to B's key (`peer_grants`);
2. the primary tells B -- over B's own authenticated channel -- where A is, **A's key fingerprint**, the grant token, and
   the image's manifest as the primary has it; B connects to A pinned to that fingerprint, downloads, checks every file
   against the primary's sha256, and only then puts the image in its library (`peer_pull`);
3. the primary revokes the grant, however it ended.

Any failure in any step -- the grant, the connection, the fingerprint, the token, a byte, the sha256, the clock -- returns
`False` after a journal line with the stage and a Hebrew reason, and the caller sends the image from the primary exactly
as before. A silent fallback would look like routing "worked"; the line is the proof it did not (principle 5). Secrets
(the token, the fingerprints in an error text) never reach the journal.

The whole thing is off unless `intersite_location_routing` is `true`.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from server.db import journal
from server.interserver import auth as interserver_auth
from server.interserver import (
    peer_grants,
    source_routing,
    storage_client,
    storage_nodes,
)

log = logging.getLogger("imagesrv.peer_route")

#: floor for the direct pull's speed, to size how long B may take (source: estimate -- half of a 100Mbit link; a branch LAN
#: is faster, and a pull slower than this has a problem the operator should hear about as a fallback, not wait on)
PEER_MIN_RATE = 6 * 1024 * 1024
#: B's own deadline is at least this (source: estimate -- connection, token and a small image)
PEER_MIN_DEADLINE_S = 120.0
#: how long the primary waits *after* B's deadline for B's answer: B's sha256 pass over the files (source: estimate)
PEER_VERIFY_RATE = 20 * 1024 * 1024
PEER_SLACK_S = 60.0


class _Stage(Exception):
    """A step that failed, by name: `code` for the machine, `detail` (Hebrew) for the operator."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def _ineligible(manifest: dict) -> str | None:
    """Why this image cannot go straight from server to server, or `None`. What B cannot verify, B does not take."""
    from server.library.images import streamed_partitions
    if manifest.get("db_update") is not None:
        return "באימג' יש עדכון UEFI db, שאין לו sha256 במניפסט לבדיקה"
    parts = streamed_partitions(manifest)
    if not parts:
        return "במניפסט אין קבצי מחיצה"
    if any(not peer_grants.valid_spki(p.get("sha256")) for p in parts):
        return "קובץ מחיצה במניפסט בלי sha256 תקין"
    return None


def _files_bytes(manifest: dict) -> int:
    from server.library.images import guarded_image_path, streamed_partitions
    directory = Path(manifest["_dir"])
    total = 0
    for part in streamed_partitions(manifest):
        path = guarded_image_path(directory, part["file"])
        if path is None:
            raise _Stage("peer_local_file", f"קובץ המחיצה {part['file']} חסר או אינו תקין בספריית הראשי")
        total += path.stat().st_size
    return total


def _fallback(conn, transfer_id: str, image_id: str, code: str, detail: str) -> None:
    journal(conn, "storage_transfer_peer_fallback",
            f"{transfer_id} {image_id}: {code}: {interserver_auth.redact_secrets(detail)}", "")


def _asker(conn, data_dir, image_id: str):
    """`has_image(stop)` for `choose_source`: `True`/`False` only on a clear answer, `None` for anything else."""
    def ask(stop: str):
        node = storage_nodes.node_row(conn, stop)
        if node is None:
            return None
        client, token = storage_nodes.node_client(conn, data_dir, node)
        with client:
            present = client.get_json(f"/images/{image_id}", token).get("present")
        return present if isinstance(present, bool) else None
    return ask


def _said(who: str, exc: Exception) -> str:
    """What the journal says of a failed call. Our own `InterserverClientError` is a sentence written for the
    operator; an `OSError` is the system's text (a path, a strerror) and goes to the server log -- the journal gets ours."""
    if isinstance(exc, storage_client.InterserverClientError):
        return interserver_auth.redact_secrets(str(exc))
    log.warning("peer route: the call to %s failed: %s: %s", who, type(exc).__name__,
                interserver_auth.redact_secrets(str(exc)))   # the server log keeps the detail, never a secret
    return "החיבור נכשל — הפרטים ביומן השרת"


def _unreachable(who: str, exc: Exception) -> _Stage:
    return _Stage("peer_unreachable", f"{who} לא ענה: {_said(who, exc)}")


def _grant(conn, data_dir, source, transfer_id: str, image_id: str, dest, token: str) -> None:
    who = f'שרת המקור "{source["label"]}"'
    client, parent_token = storage_nodes.node_client(conn, data_dir, source)
    try:
        with client:
            status, answer = client.send_answer("POST", "/pull-grants", parent_token, {
                "token_hash": peer_grants.token_hash(token), "image_id": image_id, "transfer_id": transfer_id,
                "grantee_spki": dest["pinned_spki"]})
    except (storage_client.InterserverClientError, OSError) as exc:
        raise _unreachable(who, exc) from exc
    if status != 200 or answer.get("ok") is not True:
        raise _Stage(str(answer.get("code") or "peer_grant_refused"),
                     f"{who} סירב להנפיק הרשאה ({status}): {answer.get('detail')}")


def _revoke(conn, data_dir, source, transfer_id: str) -> None:
    """Best effort: a grant that outlives this call dies by its own clock, and the primary has nothing else to do about it."""
    try:
        client, parent_token = storage_nodes.node_client(conn, data_dir, source)
        with client:
            client.send_answer("POST", "/pull-grants/revoke", parent_token, {"transfer_id": transfer_id})
    except Exception as exc:                                                 # noqa: BLE001
        log.warning("revoking grant of %s on %s failed: %s", transfer_id, source["id"], type(exc).__name__)


def _command(dest_client, dest_token: str, source, token: str, transfer_id: str, row, manifest: dict) -> dict:
    """Returns what B reported and the primary measured (#4937): `bytes` is B's own count, `None` when B did not say
    (not measured -- never read as zero or as the plan), `planned` the manifest's sum, `seconds` the primary's clock."""
    total = _files_bytes(manifest)
    deadline = max(PEER_MIN_DEADLINE_S, total / PEER_MIN_RATE)
    deadline = min(deadline, peer_grants.TRANSFER_TTL_S)
    body = {"image_id": row["image_id"], "transfer_id": transfer_id, "location_id": row["location_id"], "token": token,
            "source": {"url": source["base_url"], "spki": source["pinned_spki"]},
            "manifest": {k: v for k, v in manifest.items() if not str(k).startswith("_")},
            "total_bytes": total, "deadline_seconds": deadline}
    started = time.monotonic()
    try:
        status, answer = dest_client.send_answer("POST", "/pull-from-peer", dest_token, body,
                                                 timeout=deadline + max(PEER_SLACK_S, total / PEER_VERIFY_RATE))
    except (storage_client.InterserverClientError, OSError) as exc:
        raise _unreachable("שרת היעד", exc) from exc
    if status != 200 or answer.get("ok") is not True or answer.get("id") != row["image_id"]:
        raise _Stage(str(answer.get("code") or "peer_pull_failed"),
                     f'שרת היעד לא קלט את האימג\' משרת המקור ({status}): {answer.get("detail")}')
    got = answer.get("bytes")
    return {"bytes": got if isinstance(got, int) and not isinstance(got, bool) else None, "planned": total,
            "seconds": round(time.monotonic() - started, 3)}


def _reopen(client) -> None:
    """After a request whose answer never came, the connection's state is unknown (a late answer would be read as the
    reply to the next request). A fresh one, or the transfer fails by name."""
    client.close()
    try:
        client.open()
    except (storage_client.InterserverClientError, OSError) as exc:
        raise RuntimeError("החיבור לשרת היעד אבד במשיכה הישירה בין שרתי המשנה ולא נפתח מחדש: "
                           + _said("שרת היעד", exc)) from exc


def deliver(ctx, data_dir, transfer_id: str, row, dest, manifest: dict, dest_client, dest_token: str) -> dict | None:
    """A dict (`bytes`, `planned`, `seconds`; see `_command`): B has the image, verified, from another secondary. `None`: send it from the primary (routing off, no
    source, or any failure -- the failures say why in the journal). Raises only when the transfer itself is lost
    (B's connection could not be reopened)."""
    conn = ctx.conn
    if not source_routing.enabled(conn):
        return None
    image_id = row["image_id"]
    problem = _ineligible(manifest)
    if problem is not None:
        _fallback(conn, transfer_id, image_id, "peer_unsupported", f"{problem} — מועבר מהראשי")
        return None
    chosen = source_routing.choose_source(conn, dest["id"], _asker(conn, data_dir, image_id))
    if chosen["source"] == source_routing.PRIMARY:
        if chosen["tried"]:
            said = "; ".join(f'{(storage_nodes.node_row(conn, t["stop"]) or {"label": t["stop"]})["label"]}: '
                             + ("אין לו את האימג'" if t["answer"] == "no" else "לא ענה") for t in chosen["tried"])
            _fallback(conn, transfer_id, image_id, "peer_no_source", f"{said} — מועבר מהראשי")
        return None
    source = storage_nodes.node_row(conn, chosen["source"])
    if source is None:
        _fallback(conn, transfer_id, image_id, "peer_no_source", "שרת המקור שנבחר נמחק — מועבר מהראשי")
        return None
    journal(conn, "storage_transfer_peer_source",
            f'{transfer_id} {image_id}: {source["label"]} -> {dest["label"]}', "")
    token, sent, lost_answer, measured = peer_grants.new_token(), False, False, {}
    try:
        sent = True
        _grant(conn, data_dir, source, transfer_id, image_id, dest, token)
        try:
            measured = _command(dest_client, dest_token, source, token, transfer_id, row, manifest)
        except _Stage as stage:
            lost_answer = stage.code == "peer_unreachable"
            raise
        return measured
    except _Stage as stage:
        _fallback(conn, transfer_id, image_id, stage.code, f"{stage.detail} — מועבר מהראשי")
    except Exception as exc:                                                 # noqa: BLE001 -- any step: back to the primary
        log.warning("peer delivery of %s crashed: %s", transfer_id, type(exc).__name__)
        lost_answer = True
        _fallback(conn, transfer_id, image_id, "peer_internal", f"שגיאה פנימית: {type(exc).__name__} — מועבר מהראשי")
    finally:
        if sent:
            _revoke(conn, data_dir, source, transfer_id)
    if lost_answer:
        _reopen(dest_client)
    return None
