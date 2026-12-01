"""#4270 (K5): chunks the receivers abandoned mid-stream are the demand for the HTTP completion, not a reason to stop it.

Same decision as K7 (#4028): in a 45% loss wave (22/11) the abandoned chunks are exactly what the completion repairs, so
`NO_NEW_HTTP` because of them prefers a multicast pass over the repair of those same chunks. Network loss (`rcvbuf`) and a
loaded server disk (`io_full`) still stop new HTTP. The abandoned count stays in the evidence, named `abandoned_kept`.
K5 is shadow: this changes what the brain records, not what the server does.

**Negative control:** `server/brain/route.py` back to the base -- `abandoned=60` returns `NO_NEW_HTTP` again.
"""

from __future__ import annotations

from server.brain import route
from server.brain.route import Guard, Need

R_HTTP, R_MC = route.R_HTTP_START, route.R_MC_START


def _choose(guard: Guard, **kw) -> route.Route:
    return route.choose([Need("a", 10, 1)], 0, [], [Need("a", 10, 1)], R_HTTP, R_MC, guard, **kw)


def test_abandoned_chunks_alone_do_not_stop_new_http():
    got = _choose(Guard(rx_dropped=0, abandoned=60, io_full=0.0))
    assert got.verdict == route.TAIL and got.route == route.HTTP, got


def test_abandoned_chunks_stay_in_the_evidence_and_are_said_to_be_kept():
    got = _choose(Guard(rx_dropped=0, abandoned=60, io_full=0.0))
    assert "abandoned=60" in got.evidence and "abandoned_kept=60" in got.evidence, got.evidence


def test_no_abandoned_chunks_no_kept_line():
    got = _choose(Guard(rx_dropped=0, abandoned=0, io_full=0.0))
    assert not any(e.startswith("abandoned_kept") for e in got.evidence), got.evidence


def test_receiver_loss_still_stops_new_http_even_with_abandoned_chunks():
    got = _choose(Guard(rx_dropped=3, abandoned=60, io_full=0.0))
    assert got.verdict == route.GUARD and "RcvbufErrors" in got.reason, got
    assert "נטשו" not in got.reason, got.reason


def test_a_loaded_server_disk_still_stops_new_http_even_with_abandoned_chunks():
    got = _choose(Guard(rx_dropped=0, abandoned=60, io_full=0.5))
    assert got.verdict == route.GUARD and "לחוץ" in got.reason and "נטשו" not in got.reason, got


def test_the_old_behaviour_is_one_flag_away():
    assert route.guard_reasons(Guard(0, 60, 0.0), abandoned_stops=True) == ["המקלטים נטשו 60 חתיכות באמצע"]
    assert route.guard_reasons(Guard(0, 60, 0.0)) == []
