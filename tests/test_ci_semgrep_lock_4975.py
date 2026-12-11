"""#4975: the semgrep lock does not pin a version Dependabot flagged as patched later.

Dependabot (10/12, #4975) listed alerts on `.github/ci-requirements/ci-semgrep.txt`.
Re-resolving at semgrep 1.189.0 lifted the ones semgrep lets go of. `mcp` (1.30.0)
and `wcmatch` (11.2) are pinned exactly by semgrep itself, so they stay below their
patched versions until semgrep moves; they are not in the table on purpose.
"""
import re
from pathlib import Path

LOCK = Path(__file__).resolve().parent.parent / ".github" / "ci-requirements" / "ci-semgrep.txt"

# package -> lowest version the alert named as patched (read from the alerts API, 10/12)
PATCHED_FROM = {
    "pyjwt": (2, 15, 0),
    "opentelemetry-api": (1, 45, 2),
    "cryptography": (50, 0, 2),
}


def _pins():
    pins = {}
    for m in re.finditer(r"^([A-Za-z0-9_.-]+)==([0-9.]+)", LOCK.read_text(encoding="utf-8"), re.M):
        pins[m.group(1).lower()] = tuple(int(p) for p in re.findall(r"\d+", m.group(2))[:3])
    return pins


def test_the_semgrep_lock_is_not_below_the_patched_version_of_its_alerts():
    pins = _pins()
    assert pins, "the lock was not read"
    below = {}
    for name, floor in PATCHED_FROM.items():
        assert name in pins, f"{name} is not in the lock: the table is stale"
        if pins[name] < floor:
            below[name] = (pins[name], floor)
    assert not below, f"pinned below the patched version: {below}"
