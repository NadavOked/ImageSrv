"""#2901: the services page describes each service in the operator's words -- no internal protocol or message names.

The audit table named "hello" next to the HTTP boot service ("תפריט אתחול, קרנל, hello ואימג'ים (/boot)"): "hello" is the name of the
agent's report message, not a word of the operator. `test_operator_wording_2901_1201.py` checks the rows of the approved table
(`mTLS`, `loc_local`, ...); this one reads every `name:` and `desc:` of the services page (`SVC_ROWS` in `console-services.js`) for the
internal words the audit named, so a new row cannot bring one back.

Negative control: see the PR body -- `server/static/console-services.js` back to main.
"""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "server" / "static"
#: internal words an operator never reads (whole words, any case): the agent's message, the tool, the transport, the framework
INTERNAL = re.compile(r"\b(hello|fanout|partclone|mtls|depends|endpoint|session|none)\b", re.IGNORECASE)


def _rows() -> list[tuple[str, str, str]]:
    text = (STATIC / "console-services.js").read_text(encoding="utf-8")
    block = text.split("const SVC_ROWS = [", 1)[1].split("\n];", 1)[0]
    rows = re.findall(r'\{ id: "([^"]+)", name: "([^"]*)"(?:, desc: "([^"]*)")?', block)
    assert len(rows) >= 7, rows                                     # the scan is not blind: every row of the page was read
    return rows


def test_no_service_row_names_an_internal_word():
    bad = [(rid, w.group(0)) for rid, name, desc in _rows() for w in INTERNAL.finditer(f"{name} {desc}")]
    assert not bad, f"an internal word in a services-page row (#2901): {bad}"


def test_the_http_boot_row_says_the_machines_report_not_hello():
    desc = {rid: d for rid, _name, d in _rows()}["http_boot"]
    assert desc == "תפריט אתחול, קרנל, דיווח המחשבים ואימג'ים (/boot)", desc


def test_the_scan_sees_the_word_it_guards_against():
    assert INTERNAL.search("תפריט אתחול, קרנל, hello ואימג'ים (/boot)")
    assert not INTERNAL.search("חלוקת כתובות ל-PXE (dnsmasq). מצב בלבד")
