"""#4759 -- K7 (`server/brain/budget.py`): אחרי שה-multicast נגמר, הכרטיס מודד רעש וההשלמה ב-HTTP כבר מגישה, אבל המנוע עדיין "משלים"
ולכן עדיין מבקש 900Mbps. `derive` השאיר את המבוקש כשידור, ו-`limit = ceiling - 900` יצא הרצפה (8Mbps): CLAMP. ב-shadow זה רק נרשם;
ב-enforce (ברזל 03/12, ריצה 074) ההשלמה נחנקה 3153 שניות.

מה נבדק:

1. הקלט של 073 (id 30286) ושל 074 (id 30401): רעש + הגשה -> אין CLAMP, והתקציב אינו הרצפה.
2. **בקרה על ההתנהגות שנשארה:** רעש **בלי** הגשה עדיין משאיר את המבוקש (#3838), שידור שנמדד מעל צעד עדיין נמדד (#3596), והפצה ישירה
   עדיין אינה מחליטה.
3. בלולאה המלאה (`Budget.tick`, enforce) התקציב אינו יורד לרצפה במחזורים שאחרי.
"""

from __future__ import annotations

import pytest

from server.brain import budget as B

MBPS = 1_000_000
CEIL = 900 * MBPS
CFG = B.Config(ceiling_bps=CEIL)


def card_bytes(mbps: float, seconds: float = 10.0) -> int:
    return int(mbps * MBPS * seconds / 8)


def pair(*, served_mbps: float, card_mbps: float, asked_mbps: float = 900):
    """שתי קריאות במרחק 10 ש': המנוע מבקש `asked`, ההגשה `served`, והכרטיס נשא `card` בסך הכול."""
    a = B.Reading(0, 0, asked_mbps * MBPS, 0, None, None, None, None)
    b = B.Reading(10, card_bytes(served_mbps), asked_mbps * MBPS, card_bytes(card_mbps), None, None, None, None)
    return a, b


# --- 1. הקלט של 073 ו-074 ----------------------------------------------------------------------------------------------------------


def test_073_the_card_carries_the_files_and_6mbps_noise_while_900_is_asked_so_the_budget_is_not_clamped_to_the_floor():
    """id 30286: ``broadcast 900Mbps (asked; the card measured 6Mbps, below one step: noise)``, served 585Mbps."""
    s = B.derive(*pair(served_mbps=585, card_mbps=591))
    assert s.broadcast_bps == pytest.approx(6 * MBPS, rel=0.001), "what the card measured is the broadcast, not the 900 that was asked"
    d = B.step(CEIL, CFG, s)                                 # the budget before: open, all of the ceiling (the 073 sequence)
    assert d.action != B.CLAMP, d
    assert d.limit_bps == pytest.approx(894 * MBPS, rel=0.001) and d.limit_bps > B.FLOOR_BPS, d
    assert d.rate_bps > B.FLOOR_BPS, d


def test_074_the_card_carries_the_files_and_3mbps_noise_so_the_enforced_budget_does_not_sit_on_the_floor():
    """id 30401: ``asked; card measured 3Mbps, noise``, enforce, ~4MB/s of HTTP completion."""
    s = B.derive(*pair(served_mbps=32, card_mbps=35))
    d = B.step(CEIL, CFG, s)
    assert d.action != B.CLAMP and d.rate_bps > B.FLOOR_BPS and d.limit_bps == pytest.approx(897 * MBPS, rel=0.001), d
    assert any("the stream is not on the wire" in n for n in s.notes) and "asked 900Mbps" in " ".join(s.notes), s.notes


# --- 2. מה שלא זז -------------------------------------------------------------------------------------------------------------------


def test_noise_without_any_file_served_still_keeps_what_was_asked_3838():
    """אין ראיה שהשידור פסק (ההשלמה לא החלה): המבוקש נשאר, כמו לפני #4759."""
    s = B.derive(*pair(served_mbps=0, card_mbps=6))
    assert s.broadcast_bps == 900 * MBPS and any("below one step: noise" in n for n in s.notes), s.notes
    d = B.step(CEIL, CFG, s)
    assert d.limit_bps == B.FLOOR_BPS and d.action == B.CLAMP


def test_a_broadcast_above_one_step_is_still_what_the_card_carried_besides_the_files_3596():
    s = B.derive(*pair(served_mbps=100, card_mbps=512, asked_mbps=892))
    assert s.broadcast_bps == pytest.approx(412 * MBPS, rel=0.001)


def test_a_card_that_was_not_read_is_still_not_a_measurement_of_no_broadcast():
    a = B.Reading(0, 0, 900 * MBPS)
    b = B.Reading(10, card_bytes(32), 900 * MBPS)            # nic_tx_bytes=None
    s = B.derive(a, b)
    assert s.broadcast_bps == 900 * MBPS and any("the card was not measured" in n for n in s.notes), s.notes


def test_direct_distribution_still_does_not_decide_even_when_files_are_served():
    a, b = pair(served_mbps=585, card_mbps=591)
    s = B.derive(a, B.Reading(b.at, b.served_bytes, b.broadcast_bps, b.nic_tx_bytes, direct=True))
    d = B.step(CEIL, CFG, s)
    assert d.action == B.NOT_APPLICABLE and d.rate_bps == CEIL


# --- 3. הלולאה המלאה (enforce) --------------------------------------------------------------------------------------------------------


def test_in_enforce_the_budget_never_falls_to_the_floor_over_the_cycles_after_the_multicast_ended():
    t = {"now": 1000.0, "served": 0, "tx": 0, "asked": 0}
    rows: list[dict] = []

    def remember(**row):
        rows.append(row)
        return len(rows)

    budget = B.Budget(mode=lambda: B.ENFORCE, ceiling=lambda: (CEIL, "הגדרה"),
                      read=lambda: B.Reading(t["now"], t["served"], t["asked"], t["tx"]), clock=lambda: t["now"],
                      remember=remember, resolve=lambda row, outcome: None)
    assert budget.tick().rate_bps == CEIL                    # no stream yet: all of the ceiling
    t["asked"] = 900 * MBPS                                  # the engine "repairs" (completion) and still asks for 900
    rates = []
    for _ in range(8):                                       # HTTP completion at 32Mbps; the card carries it and 3Mbps of noise
        t["now"] += 10
        t["served"] += card_bytes(32)
        t["tx"] += card_bytes(35)
        rates.append(budget.tick().rate_bps)
    assert min(rates) > B.FLOOR_BPS, rates
    assert not any(r["verdict"] == B.CLAMP for r in rows), [r["verdict"] for r in rows]
