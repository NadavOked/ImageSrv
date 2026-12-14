"""#5262 -- בקרה שלילית ל-`server/brain/joiner.py`: הערך המדויק של כל גבול, של כל עיגול בראיות ושל כל טקסט שהחלטה מחזירה.

הטסטים הקיימים (`test_brain_joiner_3064.py`) בודקים את הפסק; כאן נבדקים הגבולות (שווה בדיוק לסף), הראיות שנרשמות
ביומן החלטות הצל (עיגול לספרה אחת, `unmeasured`), וסדר התור בתיקו.
"""

from __future__ import annotations

from server.brain import joiner as J

START = J.Threshold(50.0, False, 0)


# --- הקבועים והטקסט -------------------------------------------------------------------------------------------


def test_mib_is_exactly_a_mebibyte_and_the_chunk_is_four_of_them():
    assert J.MIB == 1_048_576
    assert J.CHUNK_BYTES == 4_194_304


def test_a_threshold_says_its_name_value_source_and_sample_count():
    assert START.say("x1_s") == "x1_s=50 (start, n=0)"
    assert J.Threshold(12.5, True, 7).say("x17") == "x17=12.5 (learned, n=7)"


def test_known_names_what_was_not_measured_and_keeps_what_was():
    assert J._known(a=None, b=3, c=False) == ("a=unmeasured", "b=3", "c=False")


# --- B1: ההודעה על מה שלא נמדד ---------------------------------------------------------------------------------


def _accept(**kw):
    facts = {"serial": "N1", "smart": "ok", "writecheck": "ok", "other_round": False, "post": J.POST_OCCUPIED, "actual": None}
    return J.accept(**{**facts, **kw})


def test_an_unmeasured_write_check_and_one_with_an_odd_state_are_named_differently():
    assert _accept(writecheck=None).reason == "לא הוכרע: לא נמדד בדיקת הכתיבה"
    assert _accept(writecheck="unchecked").reason == "לא הוכרע: לא נמדד בדיקת הכתיבה (unchecked)"
    assert _accept(smart=None, other_round=None).reason == "לא הוכרע: לא נמדד SMART, סבב אחר"


# --- B25 ----------------------------------------------------------------------------------------------------------


def test_an_empty_post_set_is_written_as_a_dash_and_a_full_one_sorted():
    assert J.slot_at_post(1, frozenset()).evidence == ("port=1", "post_ports=-")
    assert J.slot_at_post(1, frozenset({3, 1, 2})).evidence == ("port=1", "post_ports=1,2,3")
    assert J.slot_at_post(None, None).evidence == ("port=unmeasured", "post_ports=unmeasured")


# --- B44: הסדר בתיקו ----------------------------------------------------------------------------------------------


def test_the_queue_is_by_time_then_by_cloner_then_by_serial():
    waiting = [("Z", 5.0, "m1"), ("A", 5.0, "m1"), ("M", 5.0, "m0"), ("B", 1.0, "m9")]
    call = J.order(waiting, 4)
    assert call.evidence[0] == "queue=B,M,A,Z"


def test_two_disks_of_the_same_second_and_cloner_are_ordered_by_serial_whatever_the_input_order():
    for waiting in ([("B", 5.0, "m"), ("A", 5.0, "m")], [("A", 5.0, "m"), ("B", 5.0, "m")]):
        assert J.order(waiting, 2).evidence[0] == "queue=A,B"


def test_the_ones_without_a_name_are_the_last_in_the_queue():
    call = J.order([("A", 1.0, "m"), ("B", 2.0, "m"), ("C", 3.0, "m")], 1)
    assert "בלי שם: B, C" in call.reason and "3 ממתינים ו-1 שמות" in call.reason


# --- B45, B2: הסף בדיוק, והעיגול בראיות -----------------------------------------------------------------------


def test_a_part_exactly_as_long_as_x1_is_not_short():
    assert J.short_part(50.0, START) is None
    assert J.short_part(49.9, START).verdict == J.NEXT_PART


def test_the_short_part_evidence_is_rounded_to_one_digit():
    assert J.short_part(12.34, START).evidence[0] == "pass_s=12.3"
    assert J.short_part(None, START).evidence[0] == "pass_s=unmeasured"


def test_a_tail_exactly_x1_joins_live_and_one_just_under_waits():
    assert J.join_now(True, 50.0, START).verdict == J.LIVE
    assert J.join_now(True, 49.99, START).verdict == J.NEXT_PART


def test_the_join_evidence_is_rounded_to_one_digit_and_says_the_threshold():
    call = J.join_now(True, 12.34, START)
    assert call.evidence == ("on_air=True", "tail_s=12.3", "x1_s=50 (start, n=0)")


# --- B4 ----------------------------------------------------------------------------------------------------------------


def test_a_gap_exactly_the_size_of_a_few_is_no_decision_and_one_more_is():
    assert J.big_gap(5, 5, 1) is None
    assert J.big_gap(6, 5, 1).verdict == J.STREAM_THEN_HTTP


# --- B17/B18 ------------------------------------------------------------------------------------------------------


def test_a_catchup_that_ends_exactly_when_the_next_part_starts_is_in_time():
    rate = J.Threshold(10.0, False, 0)
    assert J.catchup(100, rate, 10.0).verdict == J.IN_TIME
    assert J.catchup(101, rate, 10.0).verdict == J.DEFER_TO_END


def test_the_catchup_evidence_rounds_the_next_part_to_one_digit():
    call = J.catchup(10, J.Threshold(10.0, False, 0), 12.34)
    assert call.evidence[-1] == "next_part_in_s=12.3"
    assert call.evidence[0] == "missing=10" and call.evidence[2] == "expected_s=1"


# --- B46 -----------------------------------------------------------------------------------------------------------


def test_the_sibling_evidence_names_the_budget_in_mebibytes_one_digit_and_the_ceiling():
    call = J.sibling([5, 6], int(12.34 * J.MIB), 100 * J.MIB)
    assert call.evidence == ("siblings=2", "siblings_missing=11", "budget_mibps=12.3", "ceiling_mibps=100")
    assert call.verdict == J.SERIAL and "12MiB/s" in call.reason


def test_a_budget_exactly_the_ceiling_is_whole():
    assert J.sibling([1], 100 * J.MIB, 100 * J.MIB).verdict == J.PARALLEL
    assert J.sibling([1], 100 * J.MIB - 1, 100 * J.MIB).verdict == J.SERIAL


# --- R5: הטקסט של ההשלמה --------------------------------------------------------------------------------------------


def test_the_percent_is_the_share_already_on_the_drawer_and_is_clamped_to_zero_and_a_hundred():
    assert "60% כבר עליה" in J.completing_text(1, 400, 1000)
    assert "0% כבר עליה" in J.completing_text(1, 10, 10)
    assert "0% כבר עליה" in J.completing_text(1, 20, 10)
    assert "100% כבר עליה" in J.completing_text(1, 0, 10)
    assert "100% כבר עליה" in J.completing_text(1, -1, 10)


def test_the_completing_text_has_the_drawer_the_thousands_and_a_fallback_without_totals():
    assert J.completing_text(2, 1500, 3000) == "משלים מגירה 2: חסרות 1,500 חתיכות, 50% כבר עליה"
    assert J.completing_text(None, 7, None) == "משלים מגירה (מספר לא ידוע): חסרות 7 חתיכות"
    assert J.completing_text(1, 7, 0) == "משלים מגירה 1: חסרות 7 חתיכות"
