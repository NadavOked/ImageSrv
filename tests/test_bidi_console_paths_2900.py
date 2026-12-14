"""#2900 (the other half of "the list of assembly sites") -- a Unix path inside a Hebrew sentence in the console.

`test_bidi_console_sweep_2900.py` lists every Hebrew line of the console's JavaScript that has a number+unit and no bidi isolate.
The issue names a second family: a path. "\u200f/etc/network/interfaces אינו טוען ..." starts a right-to-left sentence with a bare path,
and the leading slash takes the sentence's direction: the reader sees "etc/network/interfaces/". This scan lists them the same
way: every non-comment line of `server/static/*.js` that has a Hebrew letter and a path (a slash, a known root, at least one
more segment) must carry an isolate (`ltr(`, `ltrRuns(`, `ltrPlain(`, `<bdi`, U+2066) -- or be in BASELINE with the reason.

BASELINE only shrinks: an entry that matches no line fails. The sites this change isolates are also run in node: the sentence
the operator reads has the path inside a `<bdi dir="ltr">`.

Negative control: see the PR body -- console.js and netcfg.js back to main, tests kept.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from console_src import console_js

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "server" / "static"
HEBREW = re.compile(r"[א-ת]")
PATH = re.compile(r"(?<![\w./:])/(?:etc|var|srv|mnt|boot|dev|data|opt|usr|home|tmp|proc|sys|run|root)/[\w.@~+-]+")
ISOLATED = re.compile(r"ltr\(|ltrRuns\(|ltrPlain\(|<bdi|\u2066|\u2066")

#: (file, text that is on the line, why it is not isolated). An entry that matches no line fails.
BASELINE: list[tuple[str, str, str]] = [
    ("console-settings.js", 'placeholder: "/mnt/backup"', "the placeholder of an input of its own (`dir: \"ltr\"`), not a path inside a sentence; the Hebrew on the line is the label"),
    ("storage.js", 'placeholder: "/mnt/disk2/images"', "the placeholder of a `mono` input of its own, not a path inside a sentence"),
    ("storage.js", 'placeholder="/mnt/pool/images"', "the placeholder of an input of its own, not a path inside a sentence"),
]


def path_lines() -> list[tuple[str, int, str]]:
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
                continue
            if HEBREW.search(line) and PATH.search(line) and not ISOLATED.search(line):
                out.append((path.name, number, text))
    return out


def test_every_path_in_a_hebrew_line_is_isolated_or_listed():
    open_ = [(f, n, t) for f, n, t in path_lines() if not any(f == bf and part in t for bf, part, _ in BASELINE)]
    assert not open_, (
        "a Hebrew line with a Unix path and no bidi isolate (#2900: the path renders with its slash on the wrong side). Wrap it with "
        "ltr() / ltrRuns() or list it in BASELINE with the reason:\n"
        + "\n".join(f"  {f}:{n}: {t[:170]}" for f, n, t in open_))


def test_the_baseline_only_shrinks():
    lines = path_lines()
    stale = [(f, part) for f, part, _ in BASELINE if not any(f == lf and part in t for lf, _, t in lines)]
    assert not stale, "BASELINE lists a site that is isolated now, or gone -- remove it:\n" + "\n".join(f"  {f}: {p}" for f, p in stale)


def test_the_scan_sees_the_shape_it_guards_against():
    """A green scan must not be a blind one: the old line of the network page is a hit, the new one is not."""
    old = 'UI.note("err", "\u200f/etc/network/interfaces אינו טוען את interfaces.d")'
    new = 'UI.note("err", `\u200f${ltr("/etc/network/interfaces")} אינו טוען את interfaces.d`)'
    assert HEBREW.search(old) and PATH.search(old) and not ISOLATED.search(old)
    assert PATH.search(new) and ISOLATED.search(new)
    assert not PATH.search("הקלידו 1/2 או a/b")                      # a fraction is not a path
    assert not PATH.search("הכתובת http://host/etc/x")               # the part of a URL is not a path


def test_the_network_page_sentences_isolate_the_path():
    console = console_js()  # #2579: console source through the helper
    netcfg = (STATIC / "netcfg.js").read_text(encoding="utf-8")
    assert '${ltr("/etc/network/interfaces")} אינו טוען את interfaces.d' in console
    assert '${ltr("/etc/network/interfaces")} אינו טוען את' in netcfg
    assert 'ב-${ltr("/etc/network/interfaces.d")}, ששורד אתחול' in netcfg
    # UI.empty escapes its text (`esc`): a <bdi> would be shown as text, so the plain-text isolate (LRI...PDI) is the one that works
    assert 'אף כרטיס ב-\\u2066/sys/class/net\\u2069, ואין' in console


@pytest.mark.parametrize("name", ["console.js", "netcfg.js"])
def test_the_changed_files_still_parse(name):
    """The sites above sit inside template literals and quoted strings; a `${...}` in a plain "..." string is text, and its inner quote ends the string."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("תחנת פיתוח בלבד: node חסר")
    result = subprocess.run([node, "--check", str(STATIC / name)], capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
