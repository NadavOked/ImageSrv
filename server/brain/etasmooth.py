"""#3567: the inner part of a better ETA -- an EMA inside the wave, history by image and model, a low-high range.

Internal only: no text for the operator (that waits for an approved mock-up) and nothing here is wired to the screen. The
numbers the ETA shows today are `server/brain/waveeta.py` (static, at the opening) and `room._eta_rate` (a cumulative
mean, deliberately not a window: a window jumped between 88 and 184 s, #3638). This module is what replaces that mean with
something that follows a sharp change, and what mixes history with the live rate while the wave is young.

The constants are technical thresholds: the brain owns them (decision of 14/11) and will calibrate them from recorded
waves; the values here are where it starts, each named once.

Principle 5: a missing sample or a missing history is `None` -- never 0, never an invented rate.
"""

from __future__ import annotations

from typing import TypeGuard

#: weight of the newest sample in the EMA (0 < ALPHA <= 1). Small = steady, large = follows quickly.
ALPHA = 0.3
#: a sample this many times above, or this many times below, the estimate is a sharp change: the estimate restarts from it.
RESET_RATIO = 2.0
#: the share of the wave done at which the live rate alone is trusted. Before it, the history carries the rest of the weight.
LIVE_FULL_AT = 0.5
#: the range a set of past rates gives: this percentile and its mirror.
RANGE_PERCENT = 20


def _rate_ok(value: object) -> TypeGuard[float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


class RateEma:
    """The live rate of one wave. `update(sample)` returns the estimate; `None` samples leave it as it was."""

    def __init__(self, alpha: float = ALPHA, reset_ratio: float = RESET_RATIO) -> None:
        self.alpha, self.reset_ratio = alpha, reset_ratio
        self.estimate: float | None = None
        self.resets = 0

    def update(self, sample: object) -> float | None:
        if not _rate_ok(sample):
            return self.estimate
        if self.estimate is None:
            self.estimate = float(sample)
        elif sample > self.estimate * self.reset_ratio or sample < self.estimate / self.reset_ratio:
            self.estimate = float(sample)       # a sharp change: the old estimate is of a different regime
            self.resets += 1
        else:
            self.estimate += self.alpha * (sample - self.estimate)
        return self.estimate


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
