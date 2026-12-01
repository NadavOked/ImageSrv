"""#2900 -- the native GUI's own list of number+unit sites in a Hebrew sentence (the part of "what is not verified" that said: no scan).

The console has its scan (tests/test_bidi_console_sweep_2900.py); this is the GUI's. Every line of `native-gui/src/*.c` that formats a number
with a unit (`%.1f GB`, `%.0f MB/s`) **inside a string that also has Hebrew** must carry an isolate (`bidi_isolate`, U+2066 as `\\xE2\\x81\\xA6`,
`RLM`), or be listed in BASELINE with the reason it is not a sentence. The system-partition picker's labels ("מחיצה 2 · 238.5 GB · 120.3 GB בשימוש")
were the one real site: the unit in front of a Hebrew word flipped it ("GB 120.3 בשימוש").

The five in BASELINE are the big number of a tile ("71 MB/s") alone in its string: the Hebrew on the same line is the other branch of the
ternary ("עוד לא נמדדה"), never in the string that holds the unit.

BASELINE only shrinks: an entry that matches no line fails.

Negative control: screens_syspart.c back to main, tests kept -- the scan lists its two lines, and the label test sees no isolates.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "native-gui" / "src"
HEBREW = re.compile(r"[א-ת]")
FORMAT_UNIT = re.compile(r'"[^"]*%[0-9.l]*[dfsu] ?(?:GB|MB/s|MB|MiB|GiB|TB|Mbps|Gbps)[^"]*"')
ISOLATED = re.compile(r"bidi_isolate|\\xE2\\x81\\xA[678]|LRI|RLM")   # LRI, RLI, FSI as C escapes

BASELINE = [
    ("screens_cloner.c", 'snprintf(v1, sizeof v1, "%.0f MB/s", rate / 1e6)', "a tile's big number: the string is the number and the unit only"),
    ("screens_cloner.c", 'snprintf(v1, sizeof v1, "%.0f MB/s", rbs.rate / 1e6)', "the same, the read-back's tile"),
    ("screens_lcrun.c", 'snprintf(v1, sizeof v1, "%.0f MB/s", rate / 1e6)', "the local clone's tile"),
    ("screens_lcrun.c", 'snprintf(v1, sizeof v1, "%.0f MB/s", rbs.rate / 1e6)', "the same, the read-back's tile"),
    ("screens_room.c", 'snprintf(v1, sizeof v1, "%.0f MB/s", s->rate_bps / 1e6)', "the room's tile"),
]


def gui_lines() -> list[tuple[str, int, str]]:
    out = []
    for path in sorted(SRC.glob("*.c")):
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
            code = text.split("/*", 1)[0]
            if any(HEBREW.search(m) and not ISOLATED.search(m) for m in FORMAT_UNIT.findall(code)):
                out.append((path.name, number, text))
            elif HEBREW.search(code) and FORMAT_UNIT.search(code) and not ISOLATED.search(code):
                out.append((path.name, number, text))        # a format string and Hebrew in one call
    return out


def test_a_formatted_number_with_a_unit_in_a_hebrew_string_is_isolated_or_listed():
    open_ = [(f, n, t) for f, n, t in gui_lines() if not any(f == bf and part in t for bf, part, _ in BASELINE)]
    assert not open_, (
        "a C format with a number+unit in a Hebrew string and no bidi isolate (#2900: renders \"GB 12.3\"). Wrap the number and unit in LRI..PDI "
        "(\"\\xE2\\x81\\xA6%.1f GB\\xE2\\x81\\xA9\") or bidi_isolate(), or list it in BASELINE with the reason:\n"
        + "\n".join(f"  {f}:{n}: {t[:170]}" for f, n, t in open_))


def test_the_baseline_only_shrinks():
    lines = gui_lines()
    stale = [(f, part) for f, part, _ in BASELINE if not any(f == lf and part in t for lf, _, t in lines)]
    assert not stale, "BASELINE lists a site that is isolated now, or gone -- remove it:\n" + "\n".join(f"  {f}: {p}" for f, p in stale)


def test_the_system_partition_labels_isolate_their_sizes():
    src = (SRC / "screens_syspart.c").read_text(encoding="utf-8")
    assert src.count("\\xE2\\x81\\xA6%.1f GB\\xE2\\x81\\xA9") == 2, "both sizes of the label (the partition's and what is in use) are isolated"
    assert '"%.1f GB בשימוש"' not in src and '· %.1f GB · %s"' not in src
