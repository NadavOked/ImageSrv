"""#3567: the history of a drawer's write rate, filed by image and disk model -- the part `etasmooth.blend` needs.

Nothing new is stored. The rate each drive wrote in a finished wave is already a row of `drive_rates` (#447, one per
wave and serial, with the disk model), and the wave's image is in `sessions`. This module only reads them back under
the key `etasmooth.history_key` defines (image, model with its spaces and case normalised), so a model written
`"WDC  WD10"` and `"wdc wd10"` is one model, and a rate of another image is never lent to this one.

Shadow only: `etasmooth.watch` calls it to put the history beside the live estimate in `brain_decisions`. The operator
sees nothing from here. Principle 5: no history is `None` and an empty list, never a rate of 0 and never "the average
of everything".
"""

from __future__ import annotations

import statistics

from server.brain import etasmooth

#: how many past waves of the same image and model are read (the newest first). A start value, not a measurement:
#: the brain calibrates it from recorded waves (`source = estimate` in the catalog).
HISTORY_WAVES = 10
#: how many `drive_rates` rows of the image are looked through to find those of one model.
_SCAN_ROWS = 500


def rates(conn, image_id: object, model: object, *, not_session: str | None = None, limit: int = HISTORY_WAVES) -> list[int]:
    """The rates (bytes/s) of the last `limit` waves in which this model wrote this image, newest first.
    `not_session` leaves the running wave out. Anything that cannot be keyed (`history_key`) gives `[]`."""
    key = etasmooth.history_key(image_id, model)
    if key is None:
        return []
    out: list[int] = []
    for row in conn.execute(
            "SELECT d.model, d.rate_bps FROM drive_rates d JOIN sessions s ON s.id = d.session_id"
            " WHERE s.image_id = ? AND d.session_id != ? AND d.rate_bps > 0 ORDER BY d.id DESC LIMIT ?",
            (image_id, not_session or "", _SCAN_ROWS)):
        if etasmooth.history_key(image_id, row["model"]) == key:
            out.append(int(row["rate_bps"]))
            if len(out) >= limit:
                break
    return out


def forecast(past: list[int], live_bps: object, bytes_left: object, done_share: object) -> dict:
    """What the history adds to the live estimate, as the numbers the shadow row carries.

    `history_bps` is the median of the past rates, `blend_bps` the mix with the live rate (`etasmooth.blend`),
    `blend_eta_s` the time to finish at that rate and `range_s` the (fast, slow) spread of the past rates. Each is `None`
    when what it needs is missing."""
    history = float(statistics.median(past)) if past else None
    mixed = etasmooth.blend(history, live_bps, done_share)
    left = bytes_left if isinstance(bytes_left, (int, float)) and not isinstance(bytes_left, bool) and bytes_left > 0 else None
    left_ok = left is not None
    span = etasmooth.seconds_range(bytes_left, past) if left_ok else None
    return {"history_n": len(past), "history_bps": None if history is None else int(history),
            "blend_bps": None if mixed is None else int(mixed),
            "blend_eta_s": int(left / mixed) if mixed and left is not None else None,
            "range_s": None if span is None else [int(span[0]), int(span[1])]}
