"""#2948 (first slice) -- the agent knows HOW worn a disk is, not only that it is past 90%.

`ssd_worn` is a word that fires at 90% used (or 10% remaining) and the screens say "הדיסק שחוק -- 90% או יותר".
The approved mockup says the real figure ("שחיקה 87% ..."). `smart_wear_pct` (smartjudge.sh) reads the disk's own
`ssd_worn` finding and the knowledge table's row for it: a row that counts USED life gives its value, one that counts
REMAINING life gives 100 minus it. A row that is no percentage (Endurance_Limit_Met), or a disk with no such finding,
prints nothing -- not measured, not 0. The threshold stays 90% (Nadav 15/11: 87% in the mockup was an example).

NOT in this slice (the issue stays open): carrying the figure to the server, and the new sentence in the three
implementations of the rule (smart.sh smart_reason_he, console.js, screens_rounds.c) with a parity test.

Negative control: smartjudge.sh back to main -- `smart_wear_pct` does not exist, every case fails on its output.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentlib import flat_lib
from native import requires_native
from test_agent import AGENT, BASH, posix, sh

pytestmark = requires_native(("bash", BASH))

KB = AGENT / "lib" / "data"


def wear(tmp_path: Path, finding: str | None) -> tuple[str, str]:
    run = tmp_path / "run"
    (run / "smart").mkdir(parents=True, exist_ok=True)
    if finding is not None:
        (run / "smart" / "sda.find").write_text(finding + "\n", encoding="utf-8", newline="\n")
    out = sh(f"export RUN_DIR={posix(run)!r} SMART_KB={posix(KB)!r} IMAGESRV_TEST=1; . {posix(flat_lib())}/smartjudge.sh; "
             "smart_wear_pct sda; echo rc=$?")
    got, _, rc = out.rpartition("rc=")
    return got.strip(), rc.strip()


@pytest.mark.parametrize("finding,want", [
    ("orange|ssd_worn|nvme|percentage_used|Percentage Used|93", "93"),                       # used, nvme
    ("orange|ssd_worn|ata|173|Percent_Life_Used|95", "95"),                                  # used, raw
    ("orange|ssd_worn|ata|177|Wear_Leveling_Count|8", "92"),                                 # remaining, normalized
    ("orange|ssd_worn|ata|233|Remaining_Lifetime_Perc|4", "96"),                             # remaining, raw
    ("orange|ssd_worn|devstat|-|Percentage Used Endurance Indicator|91", "91"),              # devstat, by name
    ("orange|ssd_worn|nvme|percentage_used|Percentage Used|130", "100"),                     # the drive may say over 100
])
def test_the_figure_is_the_used_life(tmp_path, finding, want):
    assert wear(tmp_path, finding) == (want, "0")


@pytest.mark.parametrize("finding", [
    "orange|ssd_worn|ata|177|Endurance_Limit_Met|1",                  # a row that is no percentage
    "orange|hot|ata|194|Temperature_Celsius|60",                      # another reason
    "orange|ssd_worn|ata|173|Percent_Life_Used|n/a",                  # a value that is no number
    "orange|ssd_worn|ata|999|Unknown_Attr|95",                        # a name the table does not know
    "",                                                               # an empty finding file
])
def test_what_is_not_a_percentage_prints_nothing_not_zero(tmp_path, finding):
    assert wear(tmp_path, finding) == ("", "0")


def test_a_finding_file_that_is_not_there_is_not_read(tmp_path):
    assert wear(tmp_path, None) == ("", "1")
