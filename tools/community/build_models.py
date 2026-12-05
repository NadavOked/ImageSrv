#!/usr/bin/env python3
"""#2057: fold the hardware reports (Discussions, category `hardware-reports`) into `community/hardware-models.json`.

  build_models.py --discussions pages.json --current community/hardware-models.json --out community/hardware-models.json

`pages.json` is `gh api graphql --paginate --slurp` of the query in `.github/workflows/community-hardware-models.yml`. This
tool opens no connection: it reads that file and writes the result, and the workflow does the rest (a pull request, never a
push to `main`).

A report is the JSON block that `server/system/model_share.py` builds. **A report is taken whole or not at all**: not JSON,
not schema 1, an unknown key, a number that is not a number, or a model text that the identity filter
(`model_share.clean`: IP, MAC, 12 hex digits, control characters, > 80) does not pass -- the report is left out and counted
by its reason. One report per author (the latest), so a person with many discussions does not move a number. Per model:
`median_mbps` = the median of the per-server medians, `servers` = how many reports, `samples` = their measurements together.
The result goes through `community_models.parse` -- **the very validator a server runs** -- before it is written, so a file the
servers would refuse is never proposed.

Exit: 0 written or unchanged (the summary says which) · 1 the result failed the validator · 2 the input could not be read
(a GraphQL error, a missing page, a file that is not JSON): "could not read" is never "no reports" (principle 5).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.system import community_models, model_share   # noqa: E402 -- the repo root must be on the path first

CATEGORY = model_share.CATEGORY
MAX_REPORT_BYTES = 200_000
MAX_REPORT_DISKS = 500
MAX_REPORT_SAMPLES = 100_000
_BLOCK = re.compile(r"```json[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)
_REPORT_KEYS = frozenset({"schema", "disks", "computers", "omitted"})
_DISK_KEYS = frozenset({"model", "median_mbps", "samples"})


class InputError(Exception):
    """The discussions could not be read: not the same as "there are none"."""


def parse_report(body: object) -> tuple[list[dict] | None, str]:
    """`(disks, "")` for a good report, or `(None, reason)`. The reason is a short English word for the summary."""
    if not isinstance(body, str) or len(body.encode("utf-8")) > MAX_REPORT_BYTES:
        return None, "no-body-or-too-big"
    block = _BLOCK.search(body)
    if block is None:
        return None, "no-json-block"
    try:
        doc = json.loads(block.group(1))
    except (ValueError, RecursionError):
        return None, "not-json"
    if not isinstance(doc, dict) or doc.get("schema") != model_share.SCHEMA or isinstance(doc.get("schema"), bool):
        return None, "wrong-schema"
    if not set(doc) <= _REPORT_KEYS or not isinstance(doc.get("disks"), list) or len(doc["disks"]) > MAX_REPORT_DISKS:
        return None, "bad-shape"
    seen: set[str] = set()
    for entry in doc["disks"]:
        if not isinstance(entry, dict) or set(entry) != _DISK_KEYS:
            return None, "bad-disk-entry"
        model, mbps, samples = entry["model"], entry["median_mbps"], entry["samples"]
        if not isinstance(model, str) or model_share.clean(model, []) != model:
            return None, "identity-looking-model"
        if model in seen:
            return None, "duplicate-model"
        seen.add(model)
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (mbps, samples)):
            return None, "bad-number"
        if not 1 <= mbps <= community_models.MAX_MBPS or not 1 <= samples <= MAX_REPORT_SAMPLES:
            return None, "number-out-of-range"
    return doc["disks"], ""


def read_pages(path: Path, category: str = CATEGORY) -> list[dict]:
    """The discussions of the category, from `gh api graphql --paginate --slurp`. `InputError` when it cannot be trusted."""
    try:
        pages = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    if not isinstance(pages, list) or not pages:
        raise InputError("the file is not a non-empty list of pages (was --slurp given?)")
    found: list[dict] = []
    for number, page in enumerate(pages, 1):
        if not isinstance(page, dict) or page.get("errors"):
            raise InputError(f"page {number}: GraphQL errors: {json.dumps(page.get('errors') if isinstance(page, dict) else page)[:300]}")
        try:
            nodes = page["data"]["repository"]["discussions"]["nodes"]
        except (KeyError, TypeError):
            raise InputError(f"page {number}: no data.repository.discussions.nodes") from None
        if not isinstance(nodes, list):
            raise InputError(f"page {number}: nodes is not a list")
        found += [n for n in nodes if isinstance(n, dict) and isinstance(n.get("category"), dict)
                  and n["category"].get("slug") == category]
    return found


def latest_per_author(discussions: list[dict]) -> list[dict]:
    """One discussion per author, the most recent. An author we cannot name (a deleted account) counts per discussion."""
    best: dict[str, dict] = {}
    for d in discussions:
        author = d.get("author") if isinstance(d.get("author"), dict) else {}
        key = author.get("login") if isinstance(author.get("login"), str) and author.get("login") else f"url:{d.get('url')}"
        if key not in best or str(d.get("createdAt") or "") > str(best[key].get("createdAt") or ""):
            best[key] = d
    return list(best.values())


def aggregate(reports: list[list[dict]]) -> list[dict]:
    """Per model across reports -- see the module text. Sorted by model, so the same reports give the same bytes."""
    by_model: dict[str, list[dict]] = {}
    for disks in reports:
        for d in disks:
            by_model.setdefault(d["model"], []).append(d)
    return [{"model": m, "median_mbps": int(statistics.median(d["median_mbps"] for d in rows)),
             "servers": len(rows), "samples": sum(d["samples"] for d in rows)} for m, rows in sorted(by_model.items())]


def build(discussions: list[dict], current: dict | None, now: datetime | None = None) -> tuple[dict, dict]:
    """`(file, summary)`. `generated` moves only when the content did, so a quiet day opens no pull request."""
    reports, refused = [], {}
    for d in latest_per_author(discussions):
        disks, why = parse_report(d.get("body"))
        if disks is None:
            refused[why] = refused.get(why, 0) + 1
        else:
            reports.append(disks)
    result = {"schema": community_models.SCHEMA, "generated": "", "disks": aggregate(reports)}
    unchanged = current is not None and current.get("disks") == result["disks"]
    result["generated"] = current["generated"] if unchanged else (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary = {"discussions": len(discussions), "authors": len(latest_per_author(discussions)), "reports_taken": len(reports),
               "refused": refused, "models": len(result["disks"]), "changed": not unchanged}
    return result, summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--discussions", type=Path, required=True)
    ap.add_argument("--current", type=Path, required=True, help="the file in the repository now (the seed has no disks)")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        discussions = read_pages(args.discussions)
        current = community_models.parse(args.current.read_bytes())
    except InputError as exc:
        print(f"build_models: input: {exc}", file=sys.stderr)
        return 2
    except (OSError, community_models.CommunityFileError) as exc:
        print(f"build_models: the current file cannot be read: {exc}", file=sys.stderr)
        return 2
    result, summary = build(discussions, current)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    try:
        community_models.parse(text)
    except community_models.CommunityFileError as exc:
        print(f"build_models: the result fails the servers' own validator, nothing written: {exc}", file=sys.stderr)
        return 1
    if summary["changed"]:
        args.out.write_text(text, encoding="utf-8", newline="\n")
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
