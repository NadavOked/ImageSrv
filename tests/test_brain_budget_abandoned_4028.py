"""#4028 (K7): חתיכות שהמקלטים נטשו באמצע השידור הן הביקוש להשלמה ב-HTTP, ולא סיבה לקצץ את תקציב ההשלמה.

המקרה (22/11, `room_f4c650ef`, אובדן 45%, `brain_veto_mode=enforce`): הנטישות (50-78 חתיכות למחזור) חתכו את התקציב בחצי כל 10 ש'
עד הרצפה (8Mbps), בזמן שההשלמה של אותן חתיכות הוגשה ב-75Mbps. הכרעת נדב, 30/11: המוח מבחין בין חתיכות שננטשו באמצע השידור לבין
הורדות ההשלמה.

- **נטישה לבדה לא מקצצת**: התקציב עולה בצעד כשהרשת נמדדה נקייה, ונשאר כשאין מדידה אחרת.
- **היא אינה "שקט"**: נטישה שנמדדה מעל אפס אינה "נמדדה נקייה", ולכן לבדה אינה מעלה.
- **הראיה לא נעלמת**: `abandoned=N`, `abandoned_kept=N` והסיבה אומרת שלא נספרה.
- **אובדן של הרשת עדיין מקצץ** (`rcvbuf`, `tx_dropped`), גם כשיש נטישות.
- **שורה ב-`brain_decisions`** נפתחת כשהנטישה מתחילה בלי חיתוך, ונסגרת עם תוצאה כשהיא נגמרת.
- **`abandoned_cuts_budget=True` משחזר את ההתנהגות הישנה.**

**בקרה שלילית:** `server/brain/budget.py` בלבד חוזר לבסיס (`grep -c abandoned_cuts_budget` על העץ = 0).
"""

from __future__ import annotations

import pytest

from server.brain import budget as B

MBPS = 1_000_000
CEIL = 900 * MBPS
NET = B.Config(ceiling_bps=CEIL)


def old():
    """ההתנהגות שלפני #4028. בפונקציה ולא בקבוע: בקרה שלילית מפילה את הטסטים שקוראים לה, לא את כל הקובץ בייבוא."""
    return B.Config(ceiling_bps=CEIL, abandoned_cuts_budget=True)


def sample(broadcast=500 * MBPS, *, rx=None, tx=None, abandoned=None, served=0.0):
    return B.Sample(broadcast, served, rx, tx, None, abandoned=abandoned)


def test_the_abandoned_chunks_of_22_11_do_not_cut_the_budget_to_the_floor():
    """אובדן 45%: 50-78 נטישות בכל מחזור, והתקציב היה יורד 606 -> ... -> 8Mbps. כאן ארבעים מחזורים כאלה (rcvbuf נקי) והתקציב לא יורד."""
    rate = 300 * MBPS
    for lost in [50, 78, 61, 74] * 10:
        d = B.step(rate, NET, sample(rx=0, tx=0, abandoned=lost))
        assert d.action != B.CUT_ and d.action != "AT_FLOOR", (lost, d)
        rate = d.rate_bps
    assert rate >= 300 * MBPS and rate != B.FLOOR_BPS


def test_with_a_clean_network_the_budget_still_rises_and_says_the_abandoned_chunks_were_kept_out():
    d = B.step(300 * MBPS, NET, sample(rx=0, tx=0, abandoned=60))
    assert d.action == B.RAISE and d.rate_bps == 300 * MBPS + B.STEP_BPS
    assert d.abandoned_kept == 60
    assert "#4028" in d.reason and "60" in d.reason and "אינן ראיה לקצץ" in d.reason
    assert "abandoned_kept=60" in d.evidence and "abandoned=60" in d.evidence, "the evidence stays"


def test_abandoned_chunks_alone_are_not_the_silence_that_raises_the_budget():
    """הנטישה היא המדידה היחידה, והיא מעל אפס: אין ראיה לשקט ואין ראיה לקצץ -- לא זז, ו'אין מדידה' ולא 'שקט'."""
    d = B.step(300 * MBPS, NET, sample(abandoned=60))
    assert (d.action, d.rate_bps) == (B.HOLD, 300 * MBPS)
    assert "אין מדידה" in d.reason and "שקט" not in d.reason.split("; המקלטים נטשו")[0]
    assert "נטישות" not in d.reason.split("; המקלטים נטשו")[0], "not counted as measured clean"


def test_zero_abandoned_is_still_a_clean_measurement():
    d = B.step(300 * MBPS, NET, sample(abandoned=0))
    assert d.action == B.RAISE and "נטישות" in d.reason and d.abandoned_kept == 0
    assert not any("abandoned_kept" in e for e in d.evidence)


@pytest.mark.parametrize("signal,expect", [({"rx": 5}, "המקלטים זרקו"), ({"tx": 9}, "כרטיס השרת")])
def test_loss_of_the_network_still_cuts_when_chunks_were_abandoned_too(signal, expect):
    d = B.step(300 * MBPS, NET, sample(abandoned=60, **signal))
    assert d.action == B.CUT_ and d.rate_bps == 150 * MBPS and expect in d.reason
    assert "נטשו" not in d.reason.split(";")[0], "the cut is for the network's loss, not for the abandoned chunks"
    assert d.abandoned_kept == 60, "and the abandoned chunks are still said not to be the reason"


def test_the_old_behaviour_is_one_flag_away():
    cut = B.step(300 * MBPS, old(), sample(rx=0, tx=0, abandoned=60))
    assert cut.action == B.CUT_ and cut.rate_bps == 150 * MBPS and "נטשו 60" in cut.reason
    assert cut.abandoned_kept == 0 and not any("abandoned_kept" in e for e in cut.evidence)
    up = B.step(100 * MBPS, old(), sample(abandoned=0))
    assert up.action == B.RAISE


def test_the_default_config_does_not_cut_on_abandoned_chunks():
    assert B.Config(ceiling_bps=CEIL).abandoned_cuts_budget is False


# --- brain_decisions ----------------------------------------------------------------------------------------------------------------


class Harness:
    def __init__(self, **budget):
        self.t, self.reading, self.rows, self.outcomes = 1000.0, {"served_bytes": 0, "broadcast_bps": 300 * MBPS, "rx_dropped": 0}, [], {}

        def remember(**row):
            self.rows.append(row)
            return len(self.rows)

        self.budget = B.Budget(mode=lambda: B.SHADOW, ceiling=lambda: (CEIL, "הגדרה"),
                               read=lambda: B.Reading(self.t, **self.reading), clock=lambda: self.t, remember=remember,
                               resolve=lambda row, outcome: self.outcomes.__setitem__(row, outcome), **budget)

    def tick(self, **reading):
        self.t += 10
        self.reading.update(reading)
        return self.budget.tick()


def test_the_start_of_abandoned_chunks_without_a_cut_is_one_decision_and_gets_its_outcome():
    h = Harness()
    h.tick(rx_abandoned=0)
    h.tick(rx_abandoned=0)
    before = len(h.rows)
    for total in (50, 128, 190):                          # three cycles with abandoned chunks, no loss on the network
        assert h.tick(rx_abandoned=total).abandoned_kept > 0
    kept = [(i, r) for i, r in enumerate(h.rows, 1) if any(e.startswith("abandoned_kept=") for e in r["evidence"])]
    assert len(kept) == 1, ("one row when it starts, not one per cycle", [r["verdict"] for r in h.rows])
    assert len(h.rows) == before + 1 and "אינן ראיה לקצץ" in kept[0][1]["reason"]
    row = kept[0][0]
    assert row not in h.outcomes, "still in force"
    h.tick(rx_abandoned=190)                              # nothing more abandoned: the family changes
    assert row in h.outcomes and "אחרי" in h.outcomes[row], h.outcomes


def test_the_abandoned_chunks_of_the_wave_never_make_a_cut_row_in_the_production_budget():
    h = Harness()
    h.tick(rx_abandoned=0)
    for total in range(50, 800, 50):
        h.tick(rx_abandoned=total)
    assert not any(r["verdict"] in (B.CUT_, "AT_FLOOR") for r in h.rows), [r["verdict"] for r in h.rows]
    assert h.budget.rate_bps > B.FLOOR_BPS


def test_the_harness_with_the_old_behaviour_does_cut_which_is_what_the_test_above_rules_out():
    h = Harness(abandoned_cuts=True)
    h.tick(rx_abandoned=0)
    h.tick(rx_abandoned=50)
    assert any(r["verdict"] == B.CUT_ for r in h.rows)
