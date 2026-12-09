"""#2057 (Nadav 01/12): the voluntary daily pull of the community file -- **only** when `learn_from_community` is on.

A GET of one public file (`community_models.URL`, raw.githubusercontent.com). Nothing identifying goes out: no body, no
cookie, a generic User-Agent. The setting is **off by default**, and a server with no internet never needs it (the
console upload does the same). A failure is **never swallowed** (principle 5): it is a journal row,
`community_pull_failed`, with the reason, and the console shows it as "the last pull". A file that failed the schema is
rejected whole and the table stays as it was. The daily clock is the one of `housekeeping` (`server/app.py`).
"""

from __future__ import annotations

import logging
import urllib.error
import urllib.request
from typing import Callable

from server.db import SqlConnection, journal
from server.system import community_models

log = logging.getLogger("imagesrv.community")
TIMEOUT_S = 20


def fetch(url: str = community_models.URL) -> bytes:
    """The file's bytes, at most `MAX_BYTES + 1` of them (one more than allowed, so that `parse` says "too big")."""
    request = urllib.request.Request(url, headers={"User-Agent": "imagesrv-community-file"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:      # noqa: S310 -- https, a constant address
        if response.status != 200:
            raise OSError(f"HTTP {response.status}")
        return response.read(community_models.MAX_BYTES + 1)


def pull(conn: SqlConnection, get: Callable[[], bytes] = fetch) -> bool:
    """One attempt. `True` only when a valid file was read into the table. Never raises."""
    try:
        raw = get()
    except urllib.error.HTTPError as exc:
        return _failed(conn, f"השרת של GitHub ענה {exc.code}")
    except Exception as exc:                                  # noqa: BLE001 -- no internet, DNS, timeout: all one answer
        log.warning("community pull: the file was not reached: %s: %s", type(exc).__name__, exc)
        return _failed(conn, "לא הצלחנו להגיע לקובץ. הפרטים ביומן השרת")
    try:
        n = community_models.load(conn, raw, "pull")
    except community_models.CommunityFileError as exc:       # already journaled as `community_rejected`
        return _failed(conn, f"הקובץ נדחה: {exc}")
    except Exception as exc:                                  # noqa: BLE001 -- a database failure is a failure, not "nothing new"
        log.exception("community pull: the file was valid but not stored")
        return _failed(conn, "הקובץ תקין אבל לא נשמר. הפרטים ביומן השרת")
    journal(conn, "community_pull_ok", f"{n} דגמים")
    return True


def pull_if_enabled(conn: SqlConnection, get: Callable[[], bytes] = fetch) -> bool | None:
    """The daily chore. `None` = the setting is off (nothing was tried, nothing is written)."""
    try:
        if not community_models.enabled(conn):
            return None
    except Exception:                                         # noqa: BLE001 -- an unreadable setting is "off", the safe side
        log.exception("community pull: the setting was not read")
        return None
    return pull(conn, get)


def _failed(conn: SqlConnection, why: str) -> bool:
    journal(conn, "community_pull_failed", why)
    return False
