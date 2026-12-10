"""#3497 / #3568, slice 2 (shadow): what each drawer says it HAS -- the `targets[].have` of a progress report.

The brain's P2P plan (`rarest.plan`) needs to know who holds which chunk *now*. The ledger (`chunkledger.py`) is the
durable, acknowledged, database record and answers "what is on the disk"; this is the live snapshot the agent sends
beside it, kept in memory only (a restarted server knows nothing and the next report, two seconds later, is the whole
picture). Nothing reads it yet: slice 3 feeds it to `rarest.plan` beside `choose` and writes `agree=`, slice 4 acts.

`have` is cumulative, not a delta: each report replaces what was held for that (round, machine, drawer, partition).
It is a LOWER bound: the agent builds it from chunkcast's state ranges, which are chunks written, verified and covered by
a flush that succeeded -- so nothing in it is a chunk that might not be on the disk (principle 4), and a chunk that is
written but not yet flushed is simply not there yet (open question 1 of the design, not decided here).

Principle 5: a report without `have`, or with a `have` that cannot be read, gives no information about that drawer --
never "holds nothing". A malformed `have` is refused whole and by name; what an earlier report said is kept.
"""

from __future__ import annotations

import logging
import time

log = logging.getLogger("imagesrv.brain.havebook")

Ranges = tuple[tuple[int, int], ...]

#: the most ranges one partition of one drawer may carry. A start value (`source = estimate`): a drawer with more gaps
#: than this sends nothing for that partition (the agent, `HAVE_MAX_RANGES`) -- a cut list would claim holes that are not.
MAX_RANGES = 128
#: the most (round, machine, drawer, partition) rows kept; past it the oldest go. Memory only, so a bound is the rule.
MAX_ROWS = 4096
_CHUNK_LIMIT = 1 << 32


class HaveProblem(ValueError):
    """The `have` of a target is not what the contract says. The text says which part."""


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def parse(have: object) -> dict[int, Ranges]:
    """`[{"part": 3, "ranges": [[0, 8811], [8815, 9000]]}, ...]` -> `{3: ((0, 8811), (8815, 9000))}`, or `HaveProblem`.

    Closed ranges, sorted, not overlapping, at most `MAX_RANGES` of them, and a partition at most once."""
    if not isinstance(have, list):
        raise HaveProblem("have is not a list")
    out: dict[int, Ranges] = {}
    for item in have:
        if not isinstance(item, dict) or not _int(item.get("part")) or item["part"] < 0:
            raise HaveProblem("a have entry has no partition number")
        part, raw = item["part"], item.get("ranges")
        if part in out:
            raise HaveProblem(f"partition {part} appears twice")
        if not isinstance(raw, list) or not raw or len(raw) > MAX_RANGES:
            raise HaveProblem(f"partition {part}: ranges is not a list of 1..{MAX_RANGES}")
        rows: list[tuple[int, int]] = []
        for pair in raw:
            if not (isinstance(pair, list) and len(pair) == 2 and all(_int(x) for x in pair)):
                raise HaveProblem(f"partition {part}: a range is not [first, last]")
            lo, hi = pair
            if not 0 <= lo <= hi < _CHUNK_LIMIT:
                raise HaveProblem(f"partition {part}: the range [{lo}, {hi}] is outside 0..{_CHUNK_LIMIT - 1}")
            if rows and lo <= rows[-1][1]:
                raise HaveProblem(f"partition {part}: the range [{lo}, {hi}] is not after the one before it")
            rows.append((lo, hi))
        out[part] = tuple(rows)
    return out


class HaveBook:
    """The newest `have` of every (round, machine, drawer, partition), with the time it arrived."""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str, int], tuple[Ranges, float]] = {}
        #: #3568: `targets[].backlog_bytes` -- the write the drawer still owes its disk (the donor's own signal), per drawer
        self._backlog: dict[tuple[str, str, str], tuple[int, float]] = {}

    def note(self, session_id: object, mac: object, body: dict, *, now: float | None = None) -> list[str]:
        """Take the `have` of every target of one progress report. Returns what was refused, by name; never raises:
        a snapshot that cannot be kept is not what fails a report."""
        problems: list[str] = []
        try:
            if not isinstance(session_id, str) or not session_id or not isinstance(mac, str) or not mac:
                return problems
            at = time.monotonic() if now is None else now
            targets = body.get("targets")
            for target in targets if isinstance(targets, list) else []:
                if not isinstance(target, dict) or ("have" not in target and "backlog_bytes" not in target):
                    continue
                dev = target.get("dev")
                try:
                    if not isinstance(dev, str) or not dev:
                        raise HaveProblem("a target with a have has no dev")
                    parts = parse(target["have"]) if "have" in target else {}
                    if "backlog_bytes" in target and not (_int(target["backlog_bytes"]) and target["backlog_bytes"] >= 0):
                        raise HaveProblem("backlog_bytes is not a non-negative integer")
                except HaveProblem as exc:
                    problems.append(f"{dev}: {exc}")
                    continue
                if "backlog_bytes" in target:
                    bkey = (session_id, mac, dev)
                    self._backlog.pop(bkey, None)
                    self._backlog[bkey] = (target["backlog_bytes"], at)
                for part, ranges in parts.items():
                    key = (session_id, mac, dev, part)
                    self._rows.pop(key, None)                 # re-inserted last: the dict's order is the age
                    self._rows[key] = (ranges, at)
            while len(self._rows) > MAX_ROWS:
                del self._rows[next(iter(self._rows))]
            while len(self._backlog) > MAX_ROWS:
                del self._backlog[next(iter(self._backlog))]
        except Exception:
            log.exception("have of %s was not kept", mac)
        for line in problems:
            log.warning("have refused (%s): %s", mac, line)
        return problems

    def get(self, session_id: str, mac: str, dev: str, part: int, *, now: float | None = None,
            max_age_s: float | None = None) -> tuple[Ranges, float] | None:
        """(ranges, age in seconds), or `None` = nothing was said (or it is older than `max_age_s`): never "holds nothing"."""
        row = self._rows.get((session_id, mac, dev, part))
        if row is None:
            return None
        age = (time.monotonic() if now is None else now) - row[1]
        if max_age_s is not None and age > max_age_s:
            return None
        return row[0], age

    def backlog(self, session_id: str, mac: str, dev: str, *, now: float | None = None,
                max_age_s: float | None = None) -> int | None:
        """The drawer's last said `backlog_bytes`, or `None` = nothing was said (or it is older than `max_age_s`):
        never 0 -- `rarest.eligible` turns `None` into "not a donor" (principle 5)."""
        row = self._backlog.get((session_id, mac, dev))
        if row is None:
            return None
        if max_age_s is not None and (time.monotonic() if now is None else now) - row[1] > max_age_s:
            return None
        return row[0]

    def drop_round(self, session_id: str) -> int:
        """Forget a finished round. Returns how many rows went."""
        for bk in [bk for bk in self._backlog if bk[0] == session_id]:
            del self._backlog[bk]
        gone = [k for k in self._rows if k[0] == session_id]
        for k in gone:
            del self._rows[k]
        return len(gone)
