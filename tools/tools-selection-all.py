#!/usr/bin/env python3
"""tools-selection-all.py -- a selection file that names every tool of the catalog (#3056).

`tools/build_initramfs.sh --tools-all` runs this and hands the answer to the same
`tools_bins_plan` that reads the operator's own `tools-selection.json`: the plan packs the
binaries of every id a station module runs (`tools_has_runner`, #1104), and names the rest.

Why every tool: the initrd is built at release/update time, before the operator has ticked
anything, so no build path could ever read `<data_dir>/tools-selection.json` (#3056). What
the station OFFERS is the operator's choice, and that arrives at run time in the hello answer
(`tools_selection`, `agent/lib/tools/toolbins.sh`); the file packed here is only the fallback of
an older server and lists the superset.

stdout: {"schema": 1, "build": [every catalog id], "student": []}. Exit 1, nothing on stdout,
when the catalog cannot be read -- never an empty selection that looks like "no tools".
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

DEFAULT_CATALOG = Path(__file__).resolve().parent.parent / "server" / "tools_catalog.json"


def catalog_ids(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = [tool["id"] for tool in data["tools"]]
    if not ids or len(set(ids)) != len(ids) or not all(isinstance(i, str) and i for i in ids):
        raise ValueError(f"the catalog lists no tools, or an id twice or empty: {ids!r}")
    return ids


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_CATALOG
    try:
        ids = catalog_ids(path)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"tools-selection-all: cannot read the catalog {path}: {exc}", file=sys.stderr)
        return 1
    # the same shape the console writes (server/console/tools.py write_selection_file); `student` is v2
    sys.stdout.write(json.dumps({"schema": 1, "build": ids, "student": []}, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
