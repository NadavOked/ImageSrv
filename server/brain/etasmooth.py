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

import logging

from server.brain.etamath import LIVE_FULL_AT, RANGE_PERCENT, _rate_ok, blend, history_key, seconds_range   # noqa: F401  (#2531: a leaf; the names stay here)

log = logging.getLogger("imagesrv.brain.etasmooth")

#: weight of the newest sample in the EMA (0 < ALPHA <= 1). Small = steady, large = follows quickly.
ALPHA = 0.3
#: a sample this many times above, or this many times below, the estimate is a sharp change: the estimate restarts from it.
RESET_RATIO = 2.0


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


#: how often (seconds) one drawer's shadow ETA is written down: the console polls every few seconds, a row per poll is noise.
NOTE_EVERY_S = 120
_BOOK_MAX = 512
_book: dict[tuple, tuple[RateEma, float]] = {}


def watch(conn, session_id: object, mac: object, dev: object, target: dict, shown_eta_s: object, *, now: float,
          model: object = None) -> None:
    """Shadow (#3567): feed the drawer's window rate to its EMA, and every `NOTE_EVERY_S` write the ETA it gives beside the
    one the screen shows (`room._average_bps`, the cumulative mean). Changes nothing the operator sees; never raises."""
    try:
        from server.agent import reports   # noqa: PLC0415 -- #4658: the same counters the screen's ETA is counted in
        sample = target.get("recent_bps")
        written, total = reports.rate_counters(target) or (None, None)
        if not isinstance(session_id, str) or not _rate_ok(sample):
            return
        key = (session_id, mac, dev)
        if key not in _book and len(_book) >= _BOOK_MAX:
            _book.clear()                        # a bounded memory: a wave that ran long ago is gone from it
        ema, last = _book.get(key) or (RateEma(), None)
        estimate = ema.update(sample)
        if last is not None and now - last < NOTE_EVERY_S:
            _book[key] = (ema, last)
            return
        _book[key] = (ema, now)
        left = total - written if isinstance(total, int) and isinstance(written, int) and total > written >= 0 else None
        from server.brain import etahistory, memory   # noqa: PLC0415 -- the brain's memory imports a lot
        image = conn.execute("SELECT image_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
        past = etahistory.rates(conn, image["image_id"] if image else None, model, not_session=session_id)
        share = written / total if isinstance(total, int) and isinstance(written, int) and total > 0 else None
        history = etahistory.forecast(past, estimate, left, share)       # #3567: the history of this image and model beside it
        memory.record(conn, mode="shadow", rule="K3", point="#3567", action="ETA_SMOOTH", verdict="NOTED",
                      reason="ema" if estimate is not None else "no_rate", round_id=session_id,
                      entity=("round", session_id), outcome="applied",
                      evidence=[{"mac": mac, "dev": dev, "shown_eta_s": shown_eta_s, "window_bps": sample,
                                 "ema_bps": None if estimate is None else int(estimate), "resets": ema.resets,
                                 "model": model,
                                 "ema_eta_s": None if estimate is None or left is None else int(left / estimate),
                                 **history}])
    except Exception:                            # noqa: BLE001 -- a shadow note is never what stops the room from drawing
        log.exception("shadow ETA of %s was not recorded", dev)
