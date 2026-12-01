"""#4198 -- `server/osv-scanner.toml`: every OSV finding on the pinned requirements is triaged in writing.

The pins are the Debian 13 versions (the server installs them with apt), and OSV reads the version
string, so it reports vulnerabilities that Debian backported a fix for, or that our code cannot
reach. The ignore list is allowed to exist only if every entry says WHICH of three things it is
and carries a link, and only for the IDs that OSV returned on 30/11/2026. A new ignore therefore
needs a new line here too -- it cannot slip in "to turn the alert off".

* `[fixed-in-debian]` -- the reason names the Debian version that carries the fix (`+deb13u`).
* `[wheel-only]` -- the OpenSSL inside the PyPI wheel; the reason says it is the wheel.
* `[not-reachable]` -- trixie has no fix to take; the CVE must be locked by
  `tests/test_pinned_deps_unreachable_paths.py`, which fails the day our code reaches the path.

Negative control (bakara-shlilit): the file is new, so lines of it are mutated (the `ignoreUntil` and
the `reason` lines deleted) -- see the PR body.
"""

from __future__ import annotations

import datetime
import re
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TOML = REPO / "server" / "osv-scanner.toml"
UNREACHABLE_TEST = REPO / "tests" / "test_pinned_deps_unreachable_paths.py"

#: What OSV returned for the seven pins on 30/11/2026 (POST api.osv.dev/v1/query, PyPI, per pin):
#: anyio==4.8.0 (4), cryptography==43.0.0 (11), pyOpenSSL==25.0.0 (4); the other four pins returned none.
#: PYSEC-2026-3554 is the only record of CVE-2026-69248 there.
OSV_IDS_30_11 = {
    "GHSA-5p39-cfhj-2xmp", "PYSEC-2026-4024",
    "GHSA-82r6-8w77-94w6", "PYSEC-2026-4025",
    "GHSA-537c-gmf6-5ccf",
    "GHSA-79v4-65xg-pq4g", "PYSEC-2026-1284",
    "GHSA-h4gh-qq45-vh27",
    "GHSA-jwv3-5hgf-82ww", "PYSEC-2026-3553",
    "GHSA-m959-cc7f-wv43", "PYSEC-2026-35",
    "GHSA-r6ph-v2qm-q3c2", "PYSEC-2026-2141",
    "PYSEC-2026-3554",
    "GHSA-5pwr-322w-8jr4", "PYSEC-2026-2269",
    "GHSA-vp96-hxj8-p424", "PYSEC-2026-2268",
}


def _entries() -> list[dict]:
    return tomllib.loads(TOML.read_text(encoding="utf-8")).get("IgnoredVulns", [])


def test_the_ignore_list_is_exactly_what_osv_returned():
    ids = [e.get("id") for e in _entries()]
    assert len(ids) == len(set(ids)), "an ID is ignored twice"
    assert set(ids) == OSV_IDS_30_11, (
        f"extra: {sorted(set(ids) - OSV_IDS_30_11)}, missing: {sorted(OSV_IDS_30_11 - set(ids))}")


def test_every_entry_expires_and_says_why():
    for e in _entries():
        who = e.get("id")
        assert isinstance(e.get("ignoreUntil"), datetime.date), f"{who}: no ignoreUntil (an ignore must expire)"
        reason = e.get("reason") or ""
        assert re.search(r"https://\S+", reason), f"{who}: the reason carries no link"
        assert re.match(r"\[(fixed-in-debian|wheel-only|not-reachable)\] ", reason), f"{who}: no triage tag in {reason[:40]!r}"


def test_each_tag_keeps_its_promise():
    locked = UNREACHABLE_TEST.read_text(encoding="utf-8")
    for e in _entries():
        who, reason = e.get("id"), e.get("reason") or ""
        if reason.startswith("[fixed-in-debian]"):
            assert "+deb13u" in reason, f"{who}: says Debian fixed it but names no deb13u version"
        elif reason.startswith("[wheel-only]"):
            assert "wheel" in reason, f"{who}: says wheel-only but never says it is the wheel"
        elif reason.startswith("[not-reachable]"):
            cve = re.search(r"CVE-\d{4}-\d+", reason)
            assert cve, f"{who}: not-reachable without a CVE"
            assert cve.group(0) in locked, (
                f"{who}: {cve.group(0)} is not locked by tests/test_pinned_deps_unreachable_paths.py")
