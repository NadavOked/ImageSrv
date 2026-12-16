"""#5588: the kernel doubles ``SO_RCVBUF`` (socket(7)), so ``getsockopt`` -- the ``rcvbuf_bytes`` the agent reports -- reads back twice the
buffer that was granted. B59 (`rxlimit.diagnose`, ``RX_DROPS``) and K8's ``WAVE_RCVBUF`` (`rateguards.rcvbuf_verdict`, ``GUARD``) compared that
reading with the ask as it was, so a buffer the kernel cut by up to half still read "as much as asked": only a cut of more than 50% was caught.
Both now compare the grant (`rxlimit.granted`: the reading halved). The stored value stays as it came.

The reading is written here as `2 * share * ASK`: ``share`` is the part of the ask the kernel really granted (a lab `rmem_max` that cuts to 60%
is 0.6). **Negative control:** `server/brain/rxlimit.py` and `server/brain/rateguards.py` at the base: the 0.6 and 0.75 grants are "as much as
asked" in both, and the two behavioural tests on them fail on the verdict.
"""

from __future__ import annotations

import pytest

from server.brain import rateguards, rxlimit

ASK = 16 << 20                      # CC_RCVBUF in chunkcast.c: what a cloner asks for
MAC = "aa:bb:cc:00:00:31"
CLEAN_DROPS = {"rcvbuf": 0, "inerrors": 0, "abandoned": 0, "rcvbuf_asked": ASK}
CLEAN_WAVE = {"cpu_busy_min_core": 40.0, "rx_missed": 0.0, "disk_util_max": 30.0}


def read_back(share: float) -> int:
    """What `getsockopt(SO_RCVBUF)` says when the kernel granted `share` of the ask: twice that."""
    return int(2 * share * ASK)


def b59(share: float) -> tuple[str, str, tuple[str, ...]]:
    return rxlimit.diagnose({**CLEAN_DROPS, "rcvbuf_bytes": read_back(share)}, CLEAN_WAVE, None, None)


def k8(share: float) -> dict:
    return rateguards.rcvbuf_verdict({MAC: (ASK, read_back(share))})


@pytest.mark.parametrize("share", [0.6, 0.75, 0.99])
def test_a_buffer_cut_by_less_than_half_is_caught_by_both(share):
    verdict, reason, _ = b59(share)
    assert verdict == "RX_DROPS" and "הקרנל קיצץ את חוצץ הקבלה" in reason
    got = k8(share)
    assert got["verdict"] == rateguards.GUARD and got["short"] == [MAC]


@pytest.mark.parametrize("share", [1.0, 1.5, 2.0])
def test_a_buffer_that_was_granted_whole_is_not_a_signal(share):
    assert b59(share)[0] == "NO_LIMIT_SEEN"
    assert k8(share)["verdict"] == rateguards.OK


@pytest.mark.parametrize("share", [0.0625, 0.25, 0.5])
def test_a_buffer_cut_by_half_or_more_is_still_caught(share):
    assert b59(share)[0] == "RX_DROPS"
    assert k8(share)["verdict"] == rateguards.GUARD


def test_the_stock_rmem_max_is_caught_with_its_real_reading():
    """212992 is the stock `rmem_max`; the kernel doubles it, and the lab saw 425984 read back (B59 row, #3558)."""
    assert rxlimit.diagnose({**CLEAN_DROPS, "rcvbuf_bytes": 425984}, CLEAN_WAVE, None, None)[0] == "RX_DROPS"
    assert rateguards.rcvbuf_verdict({MAC: (ASK, 425984)})["verdict"] == rateguards.GUARD


def test_the_reason_names_the_grant_and_the_evidence_keeps_the_reading():
    """12MB were granted of 16MB asked (1.3 times less); the evidence still has what the agent reported, not the halved number."""
    _, reason, evidence = b59(0.75)
    assert "16MB" in reason and "12MB" in reason and "24MB" not in reason and "פי 1.3 פחות" in reason
    assert f"rcvbuf_bytes={read_back(0.75)}" in evidence


def test_a_looser_ratio_of_the_guard_applies_to_the_grant_too():
    """`GRANT_MIN_RATIO` is a share of the ask that must be granted: 0.75 granted passes a 0.7 bar and fails a 0.8 one."""
    grants = {MAC: (ASK, read_back(0.75))}
    assert rateguards.rcvbuf_verdict(grants, min_ratio=0.7)["verdict"] == rateguards.OK
    assert rateguards.rcvbuf_verdict(grants, min_ratio=0.8)["verdict"] == rateguards.GUARD


def test_the_stored_reading_is_not_changed_by_reading_it():
    grants = {MAC: (ASK, read_back(0.6))}
    rateguards.rcvbuf_verdict(grants)
    assert grants == {MAC: (ASK, read_back(0.6))}


def test_granted_is_the_reading_halved():
    assert rxlimit.granted(2 * ASK) == ASK and rxlimit.granted(425984) == 212992 and rxlimit.granted(0) == 0
