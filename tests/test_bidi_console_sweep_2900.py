"""#2900 (the rest of its "what is not verified": the list of assembly sites) -- number+unit inside a Hebrew sentence in the console.

#2900: a Hebrew sentence with "256 GB" or "33 MB/s" inside, assembled as plain text, renders "GB 256" without a bidi isolate. The
console has `ltr()` / `ltrRuns()` (HTML) and now `ltrPlain()` (LRI...PDI, for an option, a toast, a hint). Nobody had listed the
sites, so the fix was by report. This test lists them: every line of the console's JavaScript (server/static/*.js, not vendor/) that
has a Hebrew letter and a number+unit (`GB`, `MB/s`, `MiB`, `Mb/s`...) must carry an isolate (`ltr(`, `ltrRuns(`, `ltrPlain(`,
`<bdi`, U+2066) -- or be in BASELINE with the reason it is not a sentence the operator reads that way.

BASELINE only shrinks: an entry that matches no line (the site was fixed, or went away) fails, so the list stays the list of what
is still open. A new unisolated site fails the first test with its file, line and text.

The helper itself (`ltrPlain`) runs in node: the same slice-and-run as tests/test_bidi_gui_text_2900_2903.py.

Negative control: console.js / branches.js back to main, tests kept -- the scan lists the sites this change isolates, and
`ltrPlain` does not exist.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "server" / "static"
HEBREW = re.compile(r"[א-ת]")
NUMBER_UNIT = re.compile(r"(?:\}|\d)\s?(?:GB|MB/s|MB|GiB|MiB|TB|KB|Mbps|Gbps|Mb/s|MiB/s|GB/s)\b")
ISOLATED = re.compile(r"ltr\(|ltrRuns\(|ltrPlain\(|<bdi|\\u2066|\u2066")

#: (file, text that is on the line, why it is not isolated). An entry that matches no line fails.
BASELINE = [
    ("branches.js", "STALL_AFTER_S = 30", "code with a trailing comment; the unit is in the comment"),
    ("console.js", "הוא ${Math.round(floor.size_bytes / 1e9)}GB", "imageFitReason: the server's 409 text, character for character (#953, tested as such); the row isolates it when it renders (`ltrRuns`)"),
    ("console.js", "(כולל ${img.min_free_gb}GB", "the same sentence (the layout suffix)"),
    ("storage.js", "R10: כ-46 MB/s", "a note in a `<div>` of its own, the number is mid-sentence between Hebrew words but the sentence is a UI.note (HTML) -- to isolate with ltrRuns when storage.js moves to it"),
    ("storage.js", "1 MB הראשונים והאחרונים", "a kv value: the number leads the line, so there is no word before it to swap with"),
    ("vmupdate.js", 'Math.round(res.memory_mib / 1024) : "?"} GB</b>', "inside its own `<b class=\"mono\">`: the number and the unit are one element"),
]


def console_lines() -> list[tuple[str, int, str]]:
    out = []
    for path in sorted(STATIC.glob("*.js")):
        in_block = False
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            text = line.strip()
            was_block = in_block
            if "/*" in text and "*/" not in text.split("/*", 1)[1]:
                in_block = True
            if in_block and "*/" in text:
                in_block = False
            if was_block or text.startswith(("//", "/*", "*")):
                continue                                  # a comment line is not a sentence the operator reads
            if HEBREW.search(line) and NUMBER_UNIT.search(line) and not ISOLATED.search(line):
                out.append((path.name, number, text))
    assert len(out) > 0, "the scan found no sites at all: it is not looking where the console is"
    return out


def test_every_number_with_a_unit_in_a_hebrew_line_is_isolated_or_listed():
    open_ = [(f, n, t) for f, n, t in console_lines() if not any(f == bf and part in t for bf, part, _ in BASELINE)]
    assert not open_, (
        "a Hebrew line with a number+unit and no bidi isolate (#2900: the sentence renders \"GB 256\"). Wrap it with ltr() / ltrRuns() "
        "(HTML) or ltrPlain() (plain text), or list it in BASELINE with the reason:\n"
        + "\n".join(f"  {f}:{n}: {t[:170]}" for f, n, t in open_))


def test_the_baseline_only_shrinks():
    lines = console_lines()
    stale = [(f, part) for f, part, _ in BASELINE if not any(f == lf and part in t for lf, _, t in lines)]
    assert not stale, "BASELINE lists a site that is isolated now, or gone -- remove it:\n" + "\n".join(f"  {f}: {p}" for f, p in stale)


def test_the_sites_this_change_isolates_stay_isolated():
    text = (STATIC / "console.js").read_text(encoding="utf-8")
    branches = (STATIC / "branches.js").read_text(encoding="utf-8")
    for must in (
        'ltrPlain(g + " GB")',                         # the image option of the new-round window
        'ltrPlain(d.write_mbps + " MB/s")',            # the write speed before the wave, in the drawer's reasons
        'ltrPlain(p.min_gb + " GB")',                  # the backup policy help
        'ltrPlain(Math.round(u.size / 1048576) + " MB")',   # the USB download sheet
        "${ltrRuns(t)}",                               # the picker row's reasons
    ):
        assert must in text, must
    assert 'ltrPlain(n + " Mb/s")' in branches


@pytest.mark.parametrize("text,want", [
    ("מינימום 5 GB. עד 12.5 MB/s", "מינימום \u20665 GB\u2069. עד \u206612.5 MB/s\u2069"),
    ("הקצב מוגבל ל-100 Mb/s", "הקצב מוגבל ל-\u2066100 Mb/s\u2069"),
    ("אין יחידה כאן: 5", "אין יחידה כאן: 5"),
    ("256GB ו-300GB", "\u2066256GB\u2069 ו-\u2066300GB\u2069"),
])
def test_ltr_plain_isolates_each_number_with_its_unit(text, want):
    src = (STATIC / "console.js").read_text(encoding="utf-8")
    start = src.index("const LTR_NUM_UNIT")
    end = src.index("\n", src.index("function ltrPlain(", start)) + 1
    script = (
        "const vm = require('node:vm'); const assert = require('node:assert/strict');" + chr(10)
        + f"const ctx = vm.createContext({{}}); vm.runInContext({json.dumps(src[start:end])}, ctx);" + chr(10)
        + f"assert.equal(vm.runInContext('ltrPlain(' + JSON.stringify({json.dumps(text)}) + ')', ctx), {json.dumps(want)});" + chr(10)
    )
    result = subprocess.run(["node", "-"], cwd=REPO, capture_output=True, input=script.encode("utf-8"), timeout=60)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
