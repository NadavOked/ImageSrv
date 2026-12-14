"""#2475: console.js is split into files by area, one slice per PR, with no change of behaviour.

The console's scripts share one global scope (classic ``<script>``s), so a slice is a cut-and-paste: the text moves,
and the only things that can break are (1) the new file is not loaded, or loaded where something reads its names
at load time, and (2) the same name is now declared twice -- the later declaration silently wins (a function) or
the page dies (a ``let``/``const`` redeclared across scripts is a SyntaxError in the browser). Both are checked
here for every console file, so the next slice needs no new test.

Slice 1: ``console-tls.js`` -- the TLS certificate and the server name (#153).
Slice 2: ``console-permissions.js`` -- the permissions page: users table, role matrix, user sheets (#954 wave 6).
Slice 3: ``console-journal.js`` -- the journal page: filters, loading, rows, detail (#954 wave 6).
Slice 4: ``console-wol.js`` -- Wake-on-LAN for one machine and for the build group (#984).
Slice 5: ``console-gsearch.js`` -- the global search box: groups, panel, keyboard (#554).
Slice 6: the rest of console.js is cut, in order, into console-room-status.js, console-round-start.js, console-images.js,
console-cloner-cards.js, console-machine-admin.js, console-settings.js, console-modals-status.js and console-pages.js (the page table, last)
so that no console file is over 1,499 lines.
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
#: slice 2: the permissions page.
PERMISSIONS = ("usersError", "ROLE_MATRIX", "findUser", "activeAdminCount", "userMfaPill", "userRowHtml", "userLastLoginHtml",
               "permissions", "userResetPassword", "userResetResult", "userRoleSheet", "userDisable", "userDeleteSheet",
               "userMfaDisable", "userMfaRequiredSheet", "userRevokeSessions")

#: slice 3: the journal page.
JOURNAL_NAMES = ("logInit", "LOG", "LOG_RANGES", "LOG_LEVELS", "LOG_SEV_SHORT", "LOG_SEV_HE", "logSince", "logParams", "logQuery", "logCsvHref", "loadJournalData", "logFilter", "logMore", "logEventLabel", "journalDiagnostic", "logRowHtml", "logBarHtml", "logs", "openLogDetail")

#: slice 4: Wake-on-LAN for one machine / the build group. The names the `onclick`s in console.js call are the public ones.
WOL_NAMES = ("wolResultText", "wolErrorText", "wakeMachine", "wakeGroup")

#: slice 5: the global search. `doGlobalSearch` / `SEARCH_ROWS` (filter the current page) stayed in console.js.
GSEARCH_NAMES = ("GS", "GS_LIMIT", "gsHit", "globalSearchGroups", "gsEnsureData", "gsRender", "gsClose", "gsInput", "gsPick", "gsKeydown")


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


def test_the_permissions_slice_lives_in_console_permissions_js_and_only_there():
    where = _declared()
    assert {n: where.get(n) for n in PERMISSIONS} == {n: ["console-permissions.js"] for n in PERMISSIONS}


def test_console_permissions_js_is_loaded_before_console_js_with_the_same_cache_buster():
    """`PAGES` in console.js holds `render: permissions` as a value at load time: a function declared in a LATER
    script does not exist yet there (ReferenceError, found in `tests/small_pages_wol.test.cjs`)."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    assert names.count("console-permissions.js") == 1
    assert names.index("console-permissions.js") < names.index("console.js")
    assert dict(tags)["console-permissions.js"] == dict(tags)["console.js"]


def test_the_journal_slice_lives_in_console_journal_js_and_only_there():
    where = _declared()
    assert {n: where.get(n) for n in JOURNAL_NAMES} == {n: ["console-journal.js"] for n in JOURNAL_NAMES}


def test_console_journal_js_is_loaded_before_console_js_with_the_same_cache_buster():
    """`PAGES` in console.js holds `render: logs` and `load: loadJournalData` as values at load time."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    assert names.count("console-journal.js") == 1
    assert names.index("console-journal.js") < names.index("console.js")
    assert dict(tags)["console-journal.js"] == dict(tags)["console.js"]


def test_the_wol_slice_lives_in_console_wol_js_and_only_there():
    where = _declared()
    assert {n: where.get(n) for n in WOL_NAMES} == {n: ["console-wol.js"] for n in WOL_NAMES}


def test_console_wol_js_is_loaded_after_console_js_with_the_same_cache_buster():
    """Nothing in console.js reads these names at load time (only `onclick` strings, at click time), and the
    `wakeMachine = guarded(...)` lines at the end of the file need `guarded` from console-core.js, which is earlier."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    assert names.count("console-wol.js") == 1
    assert names.index("console-core.js") < names.index("console-wol.js")
    assert names.index("console.js") < names.index("console-wol.js")
    assert dict(tags)["console-wol.js"] == dict(tags)["console.js"]


def test_the_global_search_slice_lives_in_console_gsearch_js_and_only_there():
    where = _declared()
    assert {n: where.get(n) for n in GSEARCH_NAMES} == {n: ["console-gsearch.js"] for n in GSEARCH_NAMES}


def test_console_gsearch_js_is_loaded_after_console_js_with_the_same_cache_buster():
    """Nothing reads these names at load time: `init` only attaches listeners that call them later, and the
    server switch resets `GS` behind `typeof GS !== "undefined"`."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    assert names.count("console-gsearch.js") == 1
    assert names.index("console.js") < names.index("console-gsearch.js")
    assert dict(tags)["console-gsearch.js"] == dict(tags)["console.js"]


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


#: slice 6: the parts of console.js, in the order they were cut, then the page table.
PARTS = ("console.js", "console-room-status.js", "console-round-start.js", "console-images.js", "console-cloner-cards.js",
         "console-machine-admin.js", "console-settings.js", "console-modals-status.js", "console-pages.js")


def test_no_console_file_is_over_1499_lines():
    """The done-line of #2475: ``console.js`` was 11,549 lines; every console file is under 1,500 now."""
    long = {p.name: n for p in Path(STATIC).glob("console*.js") if (n := len(p.read_text(encoding="utf-8").splitlines())) > 1499}
    assert long == {}


def test_the_parts_of_console_js_load_in_order_with_one_cache_buster_and_update_screen_after_them():
    """They were one script: a part that runs earlier than its neighbour would read names that are not declared yet
    (the page table `pages` names functions of every part, so it is the last one)."""
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tags = re.findall(r'<script src="([^"?]+)\?v=([^"]+)"></script>', html)
    names = [t[0] for t in tags]
    at = names.index("console.js")
    assert tuple(names[at:at + len(PARTS)]) == PARTS
    assert names[at + len(PARTS)] == "update_screen.js"
    assert len({dict(tags)[p] for p in PARTS}) == 1
