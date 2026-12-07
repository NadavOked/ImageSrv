"""First-pass packet loss evidence for a hypothetical FEC policy (#3514)."""

from functools import reduce
from operator import and_, or_

from server.brain import memory

K = 32
PAYLOAD = 1440
#: the most (chunk, group) rows a receiver's ``loss_shape`` carries (``LOSS_DETAIL`` in ``agent/chunkcast.c``). A partition
#: with more lossy groups than this arrives with ``groups`` > ``len(masks)``: the agent kept the first rows and counted the rest.
MAX_ROWS = 128


def _read(report, sizes, packets):
    """``(masks, complete)`` of one receiver's report, or ``None`` when it cannot be believed.

    ``complete`` = every lossy group has its row: full coverage is needed to count a missing identity as private.
    A report cut at ``MAX_ROWS`` (``groups`` > ``MAX_ROWS`` and exactly ``MAX_ROWS`` rows) is read as incomplete: its rows are
    true but they are not all of the loss, so ``lost`` can only be bounded from below by them."""
    if not isinstance(report, dict) or any(type(report.get(key)) is not int for key in
                                           ("k", "chunks", "packets", "groups", "lost", "longest")):
        return None
    rows = report.get("masks")
    if (report["k"] != K or report["chunks"] != len(sizes) or report["packets"] != packets
            or not isinstance(rows, list) or len(rows) > MAX_ROWS):
        return None
    complete = len(rows) == report["groups"]
    if not complete and not (len(rows) == MAX_ROWS and report["groups"] > MAX_ROWS):
        return None
    masks = {}
    for row in rows:
        if not isinstance(row, list) or len(row) != 3 or any(type(n) is not int for n in row):
            return None
        chunk, group, mask = row
        if not 0 <= chunk < len(sizes) or group < 0 or not 0 < mask < 1 << K:
            return None
        count = (sizes[chunk] + PAYLOAD - 1) // PAYLOAD
        if group * K + mask.bit_length() > count or (chunk, group) in masks:
            return None
        masks[chunk, group] = mask
    lost = sum(m.bit_count() for m in masks.values())
    if complete:
        known = lost == report["lost"]
    else:                                        # the rows are a part: the rest of the loss is in `groups - MAX_ROWS` groups, each of 1..K
        known = lost <= report["lost"] and report["groups"] <= report["lost"] <= report["groups"] * K
    if not known or not int(report["lost"] > 0) <= report["longest"] <= report["lost"]:
        return None
    return masks, complete


def _depth_at_least(report, masks, complete):
    """The least the deepest group of this receiver can be: the deepest row it sent, and -- when the rows are a part -- the
    mean of all its groups rounded up (the deepest group is never shallower than the mean)."""
    deepest = max((m.bit_count() for m in masks.values()), default=0)
    return deepest if complete else max(deepest, -(-report["lost"] // report["groups"]))


def partition(reports, sizes):
    counts = [(n + PAYLOAD - 1) // PAYLOAD for n in sizes]
    packets = sum(counts)
    reads = [_read(report, sizes, packets) for report in reports]
    masks = [r[0] if r and r[1] else None for r in reads]
    evidence = {"receivers": len(masks), "measured": sum(m is not None for m in masks),
                "source_groups": sum((n + K - 1) // K for n in counts)}
    if not masks or None in masks:
        # not measured, but not blind: the rows a receiver did send prove the loss is at least this deep (#3514, 01/12: the
        # partition where the loss really was had more than MAX_ROWS lossy groups, and the whole wave read "unmeasured")
        floors = [_depth_at_least(rep, *r) for rep, r in zip(reports, reads) if r]
        if floors:
            evidence["truncated"] = sum(r is not None and not r[1] for r in reads)
            evidence["depth_at_least"] = max(floors)
        return evidence
    shared = private = repairs = peak = 0
    for key in set().union(*masks):
        values = [m.get(key, 0) for m in masks]
        common = reduce(and_, values).bit_count()
        shared += common
        private += reduce(or_, values).bit_count() - common
        depth = max(v.bit_count() for v in values)
        repairs += depth
        peak = max(peak, depth)
    return dict(evidence, shared=shared, private=private, repairs=repairs, peak=peak,
                longest=max(r["longest"] for r in reports))


def judge(parts):
    if not parts or any("peak" not in p for p in parts):
        # a part nobody could measure fully still says how deep its loss is AT LEAST. Deeper than one packet per group
        # means XOR cannot repair it, whatever the rest is -- so the method is known; how many packets and when are not.
        floor = max((p["peak"] if "peak" in p else p.get("depth_at_least", 0) for p in parts), default=0)
        if floor > 1:
            return {"method": "reed-solomon", "packets": None, "timing": None, "depth_at_least": floor}
        return {"method": "unmeasured", "packets": None, "timing": None}
    peak = max(p["peak"] for p in parts)
    proactive = any(p["shared"] for p in parts)
    return {"method": "none" if not peak else "xor" if peak == 1 else "reed-solomon",
            "packets": (peak * sum(p["source_groups"] for p in parts) if proactive
                        else sum(p["repairs"] for p in parts)),
            "timing": "proactive" if proactive else "on-demand"}


def record(conn, wave, partitions):
    if conn is None:
        return
    choice = judge(list(partitions.values()))
    memory.record(conn, mode="shadow", rule="K-FEC", action="FEC_POLICY", verdict=choice["method"],
                  reason="הערכת תיקון חבילות לפי צורת האובדן במעבר הראשון",
                  evidence=[{"partitions": partitions, **choice}], round_id=wave,
                  entity=("round", wave), outcome="n/a: shadow")
