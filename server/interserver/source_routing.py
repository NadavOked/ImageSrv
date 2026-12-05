"""#1233 (mockup 11, Nadav 01/12): routing by location -- from which server a secondary should get an image.

Three pieces of data, all in `settings` (no schema change):

* `intersite_location_routing` -- `"true"` / `"false"`; **off by default**, so nothing changes until it is set
* `intersite_primary_location` -- a free-text place name for the primary ("תל אביב")
* `intersite_node_routes` -- JSON `{<storage_nodes.id>: {"location": str, "preferred_source": <node id> | null}}`

The rule (Nadav 01/12: "the closest that has the image, then the primary"), in this order:

1. the secondary's **preferred source** -- the operator names the closest server by hand;
2. any other enabled secondary with the **same location text**;
3. the **primary**, always the last stop.

A candidate is used only if the caller *proved* it has the image. "Could not ask" (offline, error) is not "has it":
it is skipped by name and reported, never silently treated as a yes (principle 5).
"""

from __future__ import annotations

import json
import logging
from typing import Callable

from server.db import get_setting, journal, set_settings

log = logging.getLogger("imagesrv.source_routing")

ENABLED = "intersite_location_routing"
PRIMARY_LOCATION = "intersite_primary_location"
ROUTES = "intersite_node_routes"
PRIMARY = "primary"      # the stop that always has the image
MAX_LOCATION = 40


def parse_location(raw: object) -> str | None:
    """A place name, 0-40 characters, no control characters; "" = none. Anything else (not text) -> `None`."""
    if not isinstance(raw, str):
        return None
    text = " ".join(raw.split())
    if len(text) > MAX_LOCATION or any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        return None
    return text


def enabled(conn) -> bool:
    """Only the exact word `true` turns it on; a garbled value is "off", with a log line."""
    raw = get_setting(conn, ENABLED)
    if raw in (None, "false"):
        return False
    if raw != "true":
        log.warning("setting %s=%r is not true/false -- routing stays off", ENABLED, raw)
        return False
    return True


def primary_location(conn) -> str:
    return parse_location(get_setting(conn, PRIMARY_LOCATION) or "") or ""


def _routes(conn) -> dict[str, dict]:
    raw = get_setting(conn, ROUTES)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        log.warning("setting %s is not a JSON object -- no routes", ROUTES)
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict)}


def _nodes(conn) -> dict[str, dict]:
    return {r["id"]: dict(r) for r in conn.execute("SELECT id, label, disabled_at FROM storage_nodes")}


def table(conn) -> list[dict]:
    """One row per registered secondary: `{id, label, location, preferred_source}`. A preferred source that no
    longer exists (deleted) or location text that is not text reads as none -- the stored JSON is never trusted."""
    nodes, routes, out = _nodes(conn), _routes(conn), []
    for nid, node in sorted(nodes.items(), key=lambda kv: (kv[1]["label"], kv[0])):
        r = routes.get(nid, {})
        pref = r.get("preferred_source")
        out.append({"id": nid, "label": node["label"], "disabled": bool(node["disabled_at"]),
                    "location": parse_location(r.get("location")) or "",
                    "preferred_source": pref if isinstance(pref, str) and pref in nodes and pref != nid else None})
    return out


def set_route(conn, node_id: str, user: tuple[str, str], *, location: object, preferred_source: object) -> None:
    """Sets one secondary's location and preferred source in one write. `ValueError` in Hebrew on a bad value;
    nothing is written then."""
    nodes = _nodes(conn)
    if node_id not in nodes:
        raise ValueError("שרת משנה לא קיים")
    place = parse_location(location)
    if place is None:
        raise ValueError(f"מיקום: טקסט עד {MAX_LOCATION} תווים, בלי תווי בקרה")
    if preferred_source in ("", None):
        preferred_source = None
    elif preferred_source == node_id:
        raise ValueError("שרת אינו יכול להיות המקור המועדף של עצמו")
    elif not isinstance(preferred_source, str) or preferred_source not in nodes:
        raise ValueError("המקור המועדף אינו שרת משנה רשום")
    routes = _routes(conn)
    routes[node_id] = {"location": place, "preferred_source": preferred_source}
    routes = {k: v for k, v in routes.items() if k in nodes}              # a deleted server leaves no row behind
    set_settings(conn, {ROUTES: json.dumps(routes, ensure_ascii=False, sort_keys=True)})   # one transaction, own lock
    journal(conn, "storage_node_route",
            f"{node_id} location={place or '—'} source={preferred_source or '—'}", user[0])


def candidates(conn, node_id: str) -> list[str]:
    """The stops to try for `node_id`, in order; the last is always `PRIMARY`. Disabled servers are left out."""
    rows = {r["id"]: r for r in table(conn)}
    me = rows.get(node_id)
    if me is None:
        return [PRIMARY]
    out: list[str] = []
    pref = me["preferred_source"]
    if pref and not rows[pref]["disabled"]:
        out.append(pref)
    if me["location"]:
        out += [nid for nid, r in rows.items() if nid != node_id and nid not in out and not r["disabled"]
                and r["location"].casefold() == me["location"].casefold()]
    return out + [PRIMARY]


def choose_source(conn, node_id: str, has_image: Callable[[str], bool | None]) -> dict:
    """`{source, tried}`: the first candidate for which `has_image(stop)` is exactly `True`. `False` and `None`
    ("could not ask") both skip it, and `tried` says which -- `{stop, answer: "no" | "unknown"}`. Routing off, or
    nobody before the primary has it, gives the primary: the way it worked before this setting."""
    if not enabled(conn):
        return {"source": PRIMARY, "tried": []}
    tried: list[dict[str, str]] = []
    for stop in candidates(conn, node_id):
        if stop == PRIMARY:
            break
        try:
            got = has_image(stop)
        except Exception as exc:                                          # noqa: BLE001 -- "could not ask"
            log.warning("source %s: asking failed: %s", stop, type(exc).__name__)
            got = None
        if got is True:
            return {"source": stop, "tried": tried}
        tried.append({"stop": stop, "answer": "no" if got is False else "unknown"})
    return {"source": PRIMARY, "tried": tried}
