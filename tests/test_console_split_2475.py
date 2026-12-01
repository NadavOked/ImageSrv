"""#2475: console.js is split into files by area, one slice per PR, with no change of behaviour.

The console's scripts share one global scope (classic ``<script>``s), so a slice is a cut-and-paste: the text moves,
and the only things that can break are (1) the new file is not loaded, or loaded where something reads its names
at load time, and (2) the same name is now declared twice -- the later declaration silently wins (a function) or
the page dies (a ``let``/``const`` redeclared across scripts is a SyntaxError in the browser). Both are checked
here for every console file, so the next slice needs no new test.

Slice 1: ``console-tls.js`` -- the TLS certificate and the server name (#153).
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from console_src import STATIC, console_files

FUNCTION = re.compile(r"^(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(", re.MULTILINE)
LEXICAL = re.compile(r"^(?:let|const|var)\s+([A-Za-z_$][\w$]*)\b", re.MULTILINE)

#: names the first slice moved: they must be in console-tls.js and nowhere else.
TLS = ("TLS_STATUS", "loadHostCfg", "tlsModeHe", "tlsExpiryHtml", "tlsDetailsSheet",
       "tlsReissueSheet", "tlsUploadSheet", "hostnameSheet")


def _declared() -> dict[str, list[str]]:
    where: dict[str, list[str]] = defaultdict(list)
    for name in console_files():
        text = (STATIC / name).read_text(encoding="utf-8")
        for found in {m for regex in (FUNCTION, LEXICAL) for m in regex.findall(text)}:   # once per file: a repeat inside one file is not this test's business
            where[found].append(name)
    return where


def test_no_top_level_name_is_declared_in_two_console_files():
    twice = {n: files for n, files in _declared().items() if len(files) > 1}
    assert twice == {}


def test_the_tls_slice_lives_in_console_tls_js_and_only_there():
    where = _declared()
    assert {n: where.get(n) for n in TLS} == {n: ["console-tls.js"] for n in TLS}


def test_console_tls_js_is_loaded_after_console_js_with_the_same_cache_buster():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    assert names.count("console-tls.js") == 1
    assert names.index("console.js") < names.index("console-tls.js")
    assert dict(tags)["console-tls.js"] == dict(tags)["console.js"]


def test_every_console_file_is_one_the_page_loads():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    loaded = set(re.findall(r'<script src="([^"?]+)\?v=', html))
    on_disk = {p.name for p in Path(STATIC).glob("console*.js")}
    assert on_disk <= loaded, sorted(on_disk - loaded)
