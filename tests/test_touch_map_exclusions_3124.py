"""#3124: the touch-map exclusions file (Nadav's 14/11 decision) is well formed and never excludes a disk-domain point.

The map itself lives outside the repo; the rule is enforced by `tools/dev/touch_score.py --exclusions`. This test
checks the committed file against the same shape, so a typo is caught here and not when the score is computed.
"""

from __future__ import annotations

import csv
from pathlib import Path

FILE = Path(__file__).resolve().parent.parent / "docs" / "research" / "touch-map-exclusions.tsv"


def test_every_exclusion_has_a_reason_and_a_reviewer_who_is_not_the_proposer():
    rows = list(csv.DictReader(FILE.read_text(encoding="utf-8").splitlines(), delimiter="\t"))
    assert [r["id"] for r in rows] == ["A-NET-08", "A-DB-06", "A-DB-07"]
    for r in rows:
        assert r["reason"].strip() and r["proposed_by"].strip() and r["reviewer"].strip(), r
        assert r["proposed_by"] != r["reviewer"], r


def test_no_disk_domain_point_is_excluded():
    ids = [r["id"] for r in csv.DictReader(FILE.read_text(encoding="utf-8").splitlines(), delimiter="\t")]
    assert not [i for i in ids if i.startswith("B-DSK") or i.startswith("A-DSK")], ids
