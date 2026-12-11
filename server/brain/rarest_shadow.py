"""#3497 slice 3c (shadow) + 4 (enforce, behind a flag that is off): `rarest.plan` fed with what the server really knows.

Slice 3c: at every rejoin report `Brain` asks `rarest.plan` what it would do for the same missing chunks that `choose`
(B29) just decided about, and writes one `brain_decisions` row with `agree=` against `choose`. Nothing is executed.
**The first number to read:** in what share of the missing chunks `plan` would have named a neighbour, and which one.

A donor is built only from what it SAID (principle 5): no `have` in the `HaveBook` (or an old one) = not a donor,
no `backlog_bytes` = `rarest.eligible` refuses it, and `load`, `ok/bad` and `disk_ok` stay unmeasured = 0 points.
So until the agent sends the backlog (#5026) every chunk is answered "server" and `agree=` measures that, by name.

Slice 4: with the setting `brain_rarest_enforce = true` (absent or anything else = off) AND `brain_peer_mode = enforce`,
when `choose` already picked a neighbour, the pairing carries the rarest-first window of `plan` (at most
`rarest.WINDOW_CHUNKS` chunks, from the donor `plan` ranked first) instead of everything that neighbour holds.
It never turns an HTTP or drawer decision into a neighbour one. Needs hardware before anyone turns it on (needs:metal).
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from server.brain import rarest

ACTION = "RAREST_PLAN"
SETTING = "brain_rarest_enforce"


@dataclass(frozen=True)
class Verdict:
    picks: tuple[rarest.Pick, ...]
    peer_chunks: int            # chunks `plan` gave to a neighbour
    server_chunks: int          # chunks `plan` left to the server
    donors: int                 # how many neighbours said enough to be considered at all
    agree: bool                 # `choose` said PEER  <=>  `plan` named a neighbour for at least one chunk


def donors_of(havebook, session: str, part: int, others, now: float | None = None) -> list[rarest.Donor]:
    """`others` = [(mac, dev)] of the neighbours' drawers. Only what a drawer said: silence is not a donor."""
    out = []
    for mac, dev in others:
        have = havebook.get(session, mac, dev, part, now=now)
        if have is None:
            continue
        said = havebook.backlog_aged(session, mac, dev, now=now)
        out.append(rarest.Donor(mac=mac, have=have[0], announce_age_s=have[1],
                                backlog_bytes=None if said is None else said[0]))
    return out


def judge(mac: str, lacking: rarest.Ranges, donors: list[rarest.Donor], choose_source: str) -> Verdict:
    # only what some neighbour holds: a chunk nobody holds yet is the rarest of all and would eat the whole window, but it
    # is not a question for a neighbour (it is still coming from the server's stream, which B29 and K5 already handle)
    wanted = _ranges([k for k in rarest.expand(tuple(lacking)) if any(rarest.holds(d.have, k) for d in donors)])
    picks = tuple(rarest.plan({mac: wanted}, donors)) if wanted else ()
    peer = sum(hi - lo + 1 for p in picks if p.primary != "server" for lo, hi in p.chunks)
    server = sum(hi - lo + 1 for p in picks if p.primary == "server" for lo, hi in p.chunks)
    return Verdict(picks, peer, server, len(donors), (choose_source == "PEER") == (peer > 0))


def _ranges(ks: list[int]) -> rarest.Ranges:
    out: list[list[int]] = []
    for k in sorted(ks):
        if out and out[-1][1] + 1 == k:
            out[-1][1] = k
        else:
            out.append([k, k])
    return tuple((lo, hi) for lo, hi in out)


def evidence(v: Verdict) -> tuple[str, ...]:
    total = v.peer_chunks + v.server_chunks
    named = sorted({p.primary for p in v.picks if p.primary != "server"})
    return (f"agree={'yes' if v.agree else 'no'}", f"window={total}", f"peer_chunks={v.peer_chunks}",
            f"server_chunks={v.server_chunks}", f"donors_said={v.donors}", f"named={','.join(named) or 'none'}")


def enforced(raw: object) -> bool:
    return raw == "true"


def override(choice, peers, v: Verdict):
    """The neighbour and the chunks `plan` ranked first, when `choose` already chose a neighbour; else `None`."""
    if choice.source != "PEER":
        return None
    first = next((p for p in v.picks if p.primary != "server"), None)
    if first is None:
        return None
    peer = next((p for p in peers if p.mac == first.primary and not p.banned and p.ip and p.dev), None)
    if peer is None:
        return None
    window = tuple(c for p in v.picks if p.primary == peer.mac for c in p.chunks)
    ranges = _intersect(peer.ranges, window)
    if not ranges:
        return None
    return replace(choice, peer=replace(peer, ranges=ranges),
                   reason=f"{choice.reason} (3497: rarest-first, חלון של {sum(hi - lo + 1 for lo, hi in ranges)} חתיכות)")


def _intersect(a, b):
    out = []
    for lo, hi in sorted(b):
        for alo, ahi in a:
            x, y = max(lo, alo), min(hi, ahi)
            if x <= y:
                out.append((x, y))
    return tuple(sorted(out))
