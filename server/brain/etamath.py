"""החישוב הטהור של תחזית ה-ETA (#2531: עלה; `etasmooth` ו-`etahistory` תלויים בו, ואין ביניהם ייבוא)."""

from __future__ import annotations

from typing import TypeGuard

#: the share of the wave done at which the live rate alone is trusted. Before it, the history carries the rest of the weight.
LIVE_FULL_AT = 0.5
#: the range a set of past rates gives: this percentile and its mirror.
RANGE_PERCENT = 20


def _rate_ok(value: object) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


def history_key(image_id: object, model: object) -> tuple[str, str] | None:
    """What a past wave is filed under: the image and the machine model. `None` when either is not known (no guessing)."""
    if isinstance(image_id, str) and image_id and isinstance(model, str) and model.strip():
        return image_id, " ".join(model.split()).lower()
    return None


def blend(history: object, live: object, done_share: object) -> float | None:
    """The rate to forecast with: history while the wave is young, the live rate as it grows (`LIVE_FULL_AT`).
    One of the two missing = the other; both missing = `None`."""
    h, l = (history if _rate_ok(history) else None), (live if _rate_ok(live) else None)
    if h is None or l is None:
        return float(l) if l is not None else (float(h) if h is not None else None)
    share = done_share if isinstance(done_share, (int, float)) and not isinstance(done_share, bool) else 0.0
    weight = min(1.0, max(0.0, share / LIVE_FULL_AT))
    return weight * l + (1 - weight) * h


def seconds_range(remaining_bytes: object, rates: list) -> tuple[float, float] | None:
    """(fast, slow) seconds to finish, from the spread of past rates: the `RANGE_PERCENT` percentile either way.
    Fewer than 3 usable rates = `None` -- two points are not a spread."""
    good = sorted(r for r in rates if _rate_ok(r))
    if not _rate_ok(remaining_bytes) or len(good) < 3:
        return None
    k = int((len(good) - 1) * RANGE_PERCENT / 100)   # the index below the percentile: the range errs wide
    slow_rate, fast_rate = good[k], good[len(good) - 1 - k]
    return remaining_bytes / fast_rate, remaining_bytes / slow_rate
