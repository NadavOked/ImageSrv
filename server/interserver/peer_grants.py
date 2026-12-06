"""#1233 part three: the one-time pull grant -- how server A lets server B read an image without trusting B.

Secondaries trust **only the primary** (`parent_credentials`). So when the routing rule picks A as B's source, the primary
mints a *grant* and registers it on A over the normal, already-authenticated parent channel. B then presents the token
to A. A serves nothing to a token the primary did not register.

A grant is, on purpose, narrow:

* **one image** and **one transfer** (`transfer_id`), and only the files of that image's manifest -- each file **once**;
* bound to **B's key** (`grantee_spki`): the token is useless with any other client certificate (RFC 8705 style, like the
  parent token);
* **short-lived**: `START_TTL_S` to start; once the first file is requested, `TRANSFER_TTL_S` to finish;
* **revocable**: the primary revokes it when the transfer ends, however it ends;
* kept **in memory only**, as a sha256 -- A's restart forgets every grant, and the transfer then falls back to the
  primary (a lost grant is a refusal, never an opening). The token itself is never stored or logged here.

State is per server (`book_of(ctx)`), not per process: tests run several servers in one process.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

#: a grant token starts with this, so a file request knows which kind of credential it carries (a parent token never does)
PREFIX = "pg_"
#: how long B has to make its first request after the primary registered the grant (source: estimate -- a LAN handshake
#: and one TLS connection take seconds; 2 minutes covers a busy server without leaving a long window)
START_TTL_S = 120.0
#: after the first request, how long the whole pull may take (source: estimate -- a 100GB image at 25MB/s is ~70 minutes;
#: four hours is the ceiling, and the primary revokes the grant the moment the transfer ends)
TRANSFER_TTL_S = 4 * 3600.0
#: grants kept at once; beyond this, issuing is refused rather than evicting a live one (source: estimate)
MAX_GRANTS = 64

_HEX64 = re.compile(r"[0-9a-f]{64}")
_TRANSFER_ID = re.compile(r"[0-9a-f]{32}")


class GrantRefused(Exception):
    """A request for a grant, or with a token, that is refused. `code` is a stable name; `detail` is Hebrew for the
    operator and goes to the journal."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def new_token() -> str:
    """256 random bits, `pg_`-prefixed. The primary keeps it only in memory, for the length of one transfer."""
    return PREFIX + secrets.token_hex(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def valid_spki(value: object) -> bool:
    return isinstance(value, str) and _HEX64.fullmatch(value) is not None


def valid_transfer_id(value: object) -> bool:
    return isinstance(value, str) and _TRANSFER_ID.fullmatch(value) is not None


@dataclass
class Grant:
    image_id: str
    transfer_id: str
    grantee_spki: str
    deadline: float
    started: bool = False
    served: set[str] = field(default_factory=set)


class GrantBook:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._grants: dict[str, Grant] = {}        # sha256(token) -> grant

    def _sweep(self, now: float) -> None:
        for key in [k for k, g in self._grants.items() if g.deadline <= now]:
            del self._grants[key]

    def issue(self, *, hashed: str, image_id: str, transfer_id: str, grantee_spki: str) -> float:
        """Registers a grant by the sha256 of its token; returns how many seconds B has to start."""
        if not _HEX64.fullmatch(hashed or ""):
            raise GrantRefused("peer_grant_bad_request", "גיבוב האסימון אינו sha256 תקין")
        if not valid_spki(grantee_spki):
            raise GrantRefused("peer_grant_bad_request", "טביעת המפתח של שרת היעד אינה תקינה")
        if not valid_transfer_id(transfer_id):
            raise GrantRefused("peer_grant_bad_request", "מזהה ההעברה אינו תקין")
        with self._lock:
            now = self._clock()
            self._sweep(now)
            if hashed in self._grants:
                raise GrantRefused("peer_grant_bad_request", "האסימון כבר רשום")
            if len(self._grants) >= MAX_GRANTS:
                raise GrantRefused("peer_grant_full", f"יש כבר {MAX_GRANTS} הרשאות משיכה פתוחות")
            self._grants[hashed] = Grant(image_id, transfer_id, grantee_spki.lower(), now + START_TTL_S)
        return START_TTL_S

    def revoke(self, transfer_id: str) -> int:
        """Removes every grant of that transfer; how many were there. 0 is fine -- it may have expired already."""
        with self._lock:
            keys = [k for k, g in self._grants.items() if g.transfer_id == transfer_id]
            for key in keys:
                del self._grants[key]
        return len(keys)

    def authorize(self, token: str, *, peer_spki: str, image_id: str, filename: str) -> Grant:
        """The grant for this exact request, and the file is marked as served -- or `GrantRefused`.

        Every check is a positive one: the token is registered and alive, the *caller's* key is the one the primary named,
        the image is the granted one, and the file was not served yet. Registering the file is the last step, under the
        same lock, so two parallel requests for one file cannot both pass."""
        with self._lock:
            now = self._clock()
            self._sweep(now)
            grant = self._grants.get(token_hash(token or ""))
            if grant is None:
                raise GrantRefused("peer_grant_unknown", "אסימון המשיכה אינו מוכר, שפג תוקפו או שבוטל")
            if not peer_spki or not hmac.compare_digest(peer_spki.lower(), grant.grantee_spki):
                raise GrantRefused("peer_grant_wrong_peer", "אסימון המשיכה הונפק לשרת אחר")
            if image_id != grant.image_id:
                raise GrantRefused("peer_grant_wrong_image", "אסימון המשיכה הונפק לאימג' אחר")
            if filename in grant.served:
                raise GrantRefused("peer_grant_file_served", "הקובץ הזה כבר הוגש לאסימון הזה")
            if not grant.started:
                grant.started = True
                grant.deadline = now + TRANSFER_TTL_S
            grant.served.add(filename)
            return grant


def book_of(ctx) -> GrantBook:
    """The grant book of this server (created on first use, and kept on `ctx`)."""
    with _create_lock:
        book = getattr(ctx, "_peer_grants", None)
        if book is None:
            book = GrantBook()
            ctx._peer_grants = book
        return book


_create_lock = threading.Lock()
