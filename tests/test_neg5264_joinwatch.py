"""#5264 -- בקרה שלילית ל-`server/brain/joinwatch.py` (#3064/#3181): האיסוף והרישום של המוח של המצטרף. כל הבדיקות מריצות `Watch.observe` מול
DB אמיתי בתיקייה זמנית, עם שעון (monotonic ו-wall) שהטסט שולט בו, וקוראות בחזרה את `brain_decisions`, את שורות היומן ואת ציר הזמן. הערכים הצפויים
(המחרוזות בעברית והראיות) כתובים כאן, ולא נקראים מהמודול. ההחלטות הטהורות עצמן (`joiner.py`) נבדקות בקובץ הקיים."""

from __future__ import annotations

import json
import logging

import pytest

from server import db
from server.brain import joinwatch, memory

MIB = 1024 * 1024
MAC, MAC2 = "aa:00:00:00:00:01", "aa:00:00:00:00:02"
ON = {"partition": 3, "round": 1, "state": "sending"}


class Room:
    def __init__(self, tmp_path, *, line=False, queued=0, boot="B1", disks='[{"port":1},{"port":2}]', name="jw.db"):
        self.conn = db.connect(tmp_path / name)
        self.t = [1000.0]
        self.wall = [1_700_000_000.0]
        self.w = joinwatch.Watch(clock=lambda: self.t[0], wall=lambda: self.wall[0])
        self.row = {"id": "room_1", "wave_session_id": "ses_1"}
        self.conn.execute("INSERT INTO net_devices (mac, disks_json, boot_id) VALUES (?, ?, ?)", (MAC, disks, boot))
        if line:
            self.conn.execute("INSERT INTO prodline_rounds (round_id, drawers, target, created_at) VALUES ('room_1', 3, 6, 'now')")
            for i in range(queued):
                self.conn.execute("INSERT INTO prodline_disks (round_id, seq, name, state, changed_at) VALUES ('room_1', ?, ?, 'queued', 'now')",
                                  (i, f"n{i}"))
        self.conn.commit()

    def rep(self, targets, engine=None, *, mac=MAC, session="ses_1", mode="shadow", stream=100 * MIB, budget=None, floor=None):
        self.w.observe(self.conn, self.row, mac, {"session_id": session, "targets": targets}, mode=mode, engine=engine, stream_Bps=stream,
                       budget_bps=budget, floor_mbps=floor)

    def rows(self, *rules):
        got = reversed(memory.decisions(self.conn, limit=500))
        return [(r["rule"], r["action"], r["verdict"], r["reason"], list(r["evidence"] or ()), r["entity_key"]) for r in got
                if not rules or r["rule"] in rules]

    def ledger(self, serial, chunks, part=3):
        self.conn.execute("INSERT INTO chunk_ledger (serial, size_bytes, part, round_id, mac, image_id, index_xxh64, chunks, ranges_json, updated_at)"
                          " VALUES (?, 1, ?, 'ses_1', ?, 'img', 'x', ?, '[]', 'now')", (serial, part, MAC, chunks))
        self.conn.commit()

    def session(self, sid, members, state="running"):
        self.conn.execute("INSERT OR IGNORE INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
        self.conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at,"
                          " last_join_at, kind) VALUES (?, 'g', 'img', 'p', 1, 1, ?, 'x', 'now', 0, 'multicast')", (sid, state))
        for mac, targets in members:
            self.conn.execute("INSERT INTO session_members (session_id, mac, state, updated_at, targets_json) VALUES (?, ?, 'waiting', 'now', ?)",
                              (sid, mac, targets))
        self.conn.commit()

    def smart(self, serial, verdict, disk="sdc", at="2026-01-01"):
        self.conn.execute("INSERT INTO disk_events (session_id, mac, disk, port, serial, verdict, updated_at) VALUES ('x', ?, ?, 3, ?, ?, ?)",
                          (MAC, disk, serial, verdict, at))
        self.conn.commit()


def d(serial, port, state="writing", **extra):
    return {"dev": f"sd{chr(96 + port)}", "serial": serial, "port": port, "state": state, **extra}


def rj(missing, chunks=18254, part=3):
    return {"part": part, "missing": missing, "chunks": chunks}


@pytest.fixture()
def room(tmp_path):
    return Room(tmp_path)


def passes(room):
    return room.w._sessions["ses_1"].pass_t0


# --- the small readers --------------------------------------------------------------------------------------------------------------


def test_a_count_is_a_non_negative_integer_and_never_a_boolean():
    assert joinwatch._int(0) == 0 and joinwatch._int(7) == 7
    for bad in (-1, True, False, 1.0, "1", None, [1]):
        assert joinwatch._int(bad) is None
    assert joinwatch.LEARN_LIMIT == 150
    assert joinwatch.WROTE == ("writing", "verifying", "done")


def test_the_engine_pass_is_the_partition_and_the_round_with_zero_a_real_number():
    assert joinwatch._engine_pass({"partition": 0, "round": 0}) == (0, 0)
    assert joinwatch._engine_pass({"partition": 3, "round": True}) == (3, None)
    assert joinwatch._engine_pass({"partition": -1, "round": 2}) == (None, 2)
    assert joinwatch._engine_pass(None) == (None, None) and joinwatch._engine_pass([1]) == (None, None)


def test_an_evidence_value_is_the_float_after_the_first_equals_and_nothing_else():
    assert joinwatch._evidence_value(["a=1", "fill_cps=2.5"], "fill_cps") == 2.5
    assert joinwatch._evidence_value(["fill_cps=1.5=2"], "fill_cps") is None
    assert joinwatch._evidence_value(["fill_cps=zz"], "fill_cps") is None
    assert joinwatch._evidence_value([5, "xfill_cps=1"], "fill_cps") is None
    assert joinwatch._evidence_value("fill_cps=1", "fill_cps") is None and joinwatch._evidence_value(None, "fill_cps") is None


# --- the switch, the session, the failures --------------------------------------------------------------------------------------------


def test_with_the_brain_off_nothing_is_computed_or_recorded(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON, mode="off")
    assert room.rows() == [] and room.w._sessions == {}


def test_enforce_is_recorded_as_shadow_because_no_rule_has_an_enforcement_path_yet(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON, mode="enforce")
    got = memory.decisions(room.conn, rule="B2", limit=5)
    assert [r["mode"] for r in got] == ["shadow"]


def test_a_report_without_a_session_text_is_ignored_and_a_new_session_forgets_the_old(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON, session=None)
    room.rep([d("S1", 1, rejoin=rj(30))], ON, session=7)
    assert room.rows() == [] and room.w._sessions == {}
    room.rep([d("S1", 1)], ON, session="A")
    room.rep([d("S1", 1)], ON, session="B")
    assert list(room.w._sessions) == ["B"]
    assert room.w.queue("A") == [] and room.w.queue("nope") == []


def test_observe_never_raises_and_logs_what_failed(room, monkeypatch, caplog):
    monkeypatch.setattr(joinwatch.prodline, "line_of", lambda conn, rid: (_ for _ in ()).throw(RuntimeError("boom")))
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        room.rep([d("S1", 1)], ON)
    assert any(r.getMessage() == f"brain: the joiner decisions for {MAC} failed" for r in caplog.records)


# --- B2 / B45 / B4 / B17-18: the first report of a returning drawer --------------------------------------------------------------------------


def test_a_returning_drawer_on_the_live_pass_joins_with_the_tail_measured_from_the_pass_start(room):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1)], ON)
    room.t[0] = 1010.0
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    assert room.rows("B2", "B17", "B18") == [
        ("B2", "JOIN", "LIVE", "נשארו כ-720 ש' למעבר: מצטרף לשידור החי עכשיו",
         ["on_air=True", "tail_s=720.2", "x1_s=50 (start, n=0)", "scope=CURRENT"], "S1"),
        ("B17", "CATCHUP", "IN_TIME", "ההשלמה (כ-1 ש') מסתיימת לפני המחיצה הבאה: ברקע, והמשכפל ממשיך עם המגירות הבריאות",
         ["missing=30", "x17_cps=49.3095 (start, n=0)", "expected_s=1", "next_part_in_s=720.2"], "S1")]


@pytest.mark.parametrize("elapsed,verdict,said,tail", [
    (679.0, "LIVE", "נשארו כ-51 ש' למעבר: מצטרף לשידור החי עכשיו", "51.2"),
    (700.0, "NEXT_PART", "נשארו כ-30 ש' בלבד (פחות מ-50): לא שווה להצטרף, ממתין למחיצה הבאה", "30.2")])
def test_the_tail_decides_live_or_next_part_against_the_threshold(room, elapsed, verdict, said, tail):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1)], ON)
    room.t[0] = 1000.0 + elapsed
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    [(_rule, _a, got, reason, ev, _k)] = room.rows("B2")
    assert (got, reason, ev[1]) == (verdict, said, f"tail_s={tail}")


def test_a_deep_catchup_that_does_not_end_before_the_next_part_waits_for_the_end_of_the_round(room):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1)], ON)
    room.t[0] = 1010.0
    room.rep([d("S1", 1, rejoin=rj(40000))], ON)
    assert room.rows("B17", "B18") == [
        ("B18", "CATCHUP", "DEFER_TO_END", "ההשלמה (כ-811 ש') לא תסתיים לפני המחיצה הבאה (עוד 720 ש'): נדחית לסוף הסבב, והגל לא מחכה לה",
         ["missing=40000", "x17_cps=49.3095 (start, n=0)", "expected_s=811", "next_part_in_s=720.2"], "S1")]


@pytest.mark.parametrize("engine", [{"partition": 4, "round": 1, "state": "sending"}, {"partition": 3, "round": 2, "state": "sending"},
                                    {"partition": 3, "round": 1, "state": "idle"}])
def test_a_partition_that_is_not_in_the_first_pass_on_air_joins_at_the_start_of_the_next(room, engine):
    room.rep([d("S1", 1, rejoin=rj(30))], engine)
    assert room.rows("B2") == [("B2", "JOIN", "NEXT_PART", "המחיצה שלו אינה במעבר הראשון עכשיו: מצטרף בתחילת הבאה",
                                ["on_air=False", "tail_s=unmeasured", "x1_s=50 (start, n=0)", "scope=CURRENT"], "S1")]


def test_what_is_on_air_unknown_is_undecided_and_never_a_guess(room):
    room.rep([d("S1", 1, rejoin=rj(30))], None)
    room.rep([d("S2", 2, rejoin={"missing": 30, "chunks": 18254})], ON)
    assert room.rows("B2") == [
        ("B2", "JOIN", "UNDECIDED", "לא ידוע מה באוויר עכשיו", ["on_air=unmeasured", "tail_s=unmeasured", "x1_s=50 (start, n=0)", "scope=CURRENT"], "S1"),
        ("B2", "JOIN", "UNDECIDED", "לא ידוע מה באוויר עכשיו", ["on_air=unmeasured", "tail_s=unmeasured", "x1_s=50 (start, n=0)", "scope=ALL"], "S2")]


def test_a_short_partition_on_air_holds_the_joiner_for_the_next_one(room):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1, rejoin=rj(30, 100))], ON)
    assert room.rows("B45") == [("B45", "SHORT_PART", "NEXT_PART", "המחיצה שבאוויר קצרה (4 ש' כולה, פחות מ-50): המצטרף ממתין למחיצה הבאה",
                                 ["pass_s=4.0", "x1_s=50 (start, n=0)", "scope=CURRENT"], "S1")]
    assert room.rows("B2") == [], "the short-part decision replaces the join decision"


def test_an_unknown_partition_length_on_air_is_a_short_part_question_left_undecided(room):
    room.rep([d("S1", 1, rejoin={"part": 3, "missing": 30})], ON)
    assert room.rows("B45") == [("B45", "SHORT_PART", "UNDECIDED", "לא ידוע כמה ארוכה המחיצה שבאוויר",
                                 ["pass_s=unmeasured", "x1_s=50 (start, n=0)", "scope=CURRENT"], "S1")]


def test_a_pass_that_was_already_running_when_the_server_first_saw_it_has_no_known_start(room):
    room.rep([d("S1", 1)], ON)
    assert passes(room) == {(3, 1): None}
    room.t[0] = 1005.0
    room.rep([d("S1", 1)], {"partition": 3, "round": 2, "state": "idle"})
    assert passes(room) == {(3, 1): None}, "a pass that only exists as idle is not a pass that started"
    room.rep([d("S1", 1)], {"partition": 3, "round": 2, "state": "sending"})
    assert passes(room) == {(3, 1): None, (3, 2): 1005.0}


def test_a_pass_the_server_saw_start_keeps_its_first_time(room):
    room.rep([d("S1", 1)], None)
    room.t[0] = 1002.0
    room.rep([d("S1", 1)], ON)
    room.t[0] = 1050.0
    room.rep([d("S1", 1)], {**ON, "state": "idle"})
    room.rep([d("S1", 1)], ON)
    assert passes(room) == {(3, 1): 1002.0}


def test_an_engine_without_a_partition_starts_no_pass(room):
    room.rep([d("S1", 1)], {"state": "sending"})
    assert passes(room) == {}
    assert room.w._sessions["ses_1"].engine_key == (None, None, "sending")


def test_the_threshold_learned_from_earlier_joiners_uses_only_the_newest_150_measurements(room):
    for i in range(151):
        value = "join_latency_s=100" if i >= 76 else "join_latency_s=10"      # the oldest row is the 151st, and it is a 100
        memory.record(room.conn, mode="shadow", rule="R4", action="STAGE", verdict="FILLED", reason="x", evidence=[value], round_id="old",
                      entity=("disk", f"O{i}"))
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    assert room.rows("B2")[0][4][2] == "x1_s=110 (learned, n=150)"


def test_a_gap_of_exactly_the_few_limit_is_small_and_one_more_is_big(room):
    room.rep([d("S1", 1, rejoin=rj(64))], ON)
    assert room.rows("B4") == []
    room.rep([d("S2", 2, rejoin=rj(65))], ON)
    assert room.rows("B4") == [("B4", "BIG_GAP", "STREAM_THEN_HTTP",
                                "רק משכפל אחד חסר הרבה (65 חתיכות): מצטרף לזרם, ואת ההתחלה משלים ב-HTTP אחרי המעבר",
                                ["missing=65", "few_max=64", "cloners_big=1"], "S2")]


@pytest.mark.parametrize("later,second", [(120.0, "REPASS_CANDIDATE"), (120.5, "STREAM_THEN_HTTP")])
def test_two_cloners_missing_a_lot_within_two_minutes_make_a_second_pass_a_candidate(room, later, second):
    room.rep([d("S1", 1, rejoin=rj(100))], ON, mac=MAC)
    room.t[0] = 1000.0 + later
    room.rep([d("S2", 1, rejoin=rj(100))], ON, mac=MAC2)
    assert [x[2] for x in room.rows("B4")] == ["STREAM_THEN_HTTP", second]
    if second == "REPASS_CANDIDATE":
        assert room.rows("B4")[1][3:5] == ("2 משכפלים חסרים הרבה: מעבר נוסף אולי זול יותר (ההחלטה של K5)",
                                           ["missing=100", "few_max=64", "cloners_big=2"])


def test_the_siblings_still_completing_are_the_other_drawers_with_something_missing(room):
    room.rep([d("S1", 1, rejoin=rj(30)), d("S2", 2, rejoin=rj(20)), d("S3", 3, rejoin=rj(0)), d("S4", 4, rejoin=rj(1)), d("S5", 5)], ON,
             budget=100 * MIB)
    got = {r[5]: r[4] for r in room.rows("B46")}
    assert got == {"S1": ["siblings=2", "siblings_missing=21", "budget_mibps=100.0", "ceiling_mibps=100"],
                   "S2": ["siblings=2", "siblings_missing=31", "budget_mibps=100.0", "ceiling_mibps=100"],
                   "S3": ["siblings=3", "siblings_missing=51", "budget_mibps=100.0", "ceiling_mibps=100"],
                   "S4": ["siblings=2", "siblings_missing=50", "budget_mibps=100.0", "ceiling_mibps=100"]}
    assert room.rows("B46")[0][2:4] == ("PARALLEL", "2 מגירות אחרות במשכפל משלימות, והתקציב שלם: משלימים במקביל")


@pytest.mark.parametrize("budget,verdict,said", [
    (50 * MIB, "SERIAL", "1 מגירות אחרות במשכפל משלימות, והתקציב קוצץ ל-50MiB/s: משלים אחריהן"),
    (100 * MIB - 1, "SERIAL", "1 מגירות אחרות במשכפל משלימות, והתקציב קוצץ ל-100MiB/s: משלים אחריהן"),
    (None, "UNDECIDED", "מגירה אחרת במשכפל משלימה, ותקציב ההשלמה לא נקרא")])
def test_a_cut_budget_serialises_the_siblings_and_an_unread_one_is_undecided(room, budget, verdict, said):
    room.rep([d("S1", 1, rejoin=rj(30)), d("S2", 2, rejoin=rj(20))], ON, budget=budget)
    assert room.rows("B46")[0][2:4] == (verdict, said)


# --- B41: the slow late joiner --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("chunks,missing,skipped,stream,floor,speaks", [
    (1000, 600, 400, 100 * MIB, 60, True), (1000, 1000, 5, 100 * MIB, 60, True), (1000, 600, 100, 100 * MIB, 60, False),
    (1000, 600, None, 100 * MIB, 60, False), (1000, 600, 400, 0, 60, False), (1000, 600, 400, 100 * MIB, None, False),
    (None, 600, 400, 100 * MIB, 60, False)])
def test_a_joiner_that_wrote_slower_than_the_floor_is_exempt_from_the_slow_rule_and_only_on_evidence(room, chunks, missing, skipped, stream, floor, speaks):
    need = {"part": 3, "missing": missing}
    if chunks:
        need["chunks"] = chunks
    extra = {} if skipped is None else {"skipped": skipped}
    room.rep([d("S1", 1, rejoin=need, **extra)], ON, stream=stream, floor=floor)
    got = room.rows("B41")
    assert bool(got) is speaks
    if speaks and skipped == 400:
        assert got == [("B41", "LATE_SLOW", "EXEMPT", "מצטרף מאוחר: D11 אינו חל עליו -- הוא משלים אחר כך, משכנה או ב-HTTP (#3295 ב')",
                        [("d11=הדיסק פיגר בשידור הראשון: כתב בכ-52MB/s (400 מתוך 800 החלקים שהגיעו לא נכתבו כי הוא פיגר) — מתחת למהירות המינימלית"
                          " לכונן (60MB/s). הוא אינו נכשל: החלקים החסרים משלימים לו מהמגירה השכנה או מהשרת")], "S1")]
    if speaks and skipped == 5:
        assert "כתב בכ-0MB/s (5 מתוך 5 החלקים שהגיעו" in got[0][4][0]


# --- R4: FILLED, and the stages ------------------------------------------------------------------------------------------------------


def test_a_completion_with_no_progress_seen_says_only_how_much_was_missing(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.t[0] = 1006.0
    room.rep([d("S1", 1)], ON)
    assert room.rows("R4") == [("R4", "STAGE", "FILLED", "דיסק S1 השלים את מה שחסר לו", ["missing0=30"], "S1")]


def test_a_completion_after_the_missing_count_dropped_says_the_join_latency_and_the_rate(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.t[0] = 1004.0
    room.rep([d("S1", 1, rejoin=rj(20))], ON)
    room.t[0] = 1010.0
    room.rep([d("S1", 1)], ON)
    assert room.rows("R4") == [("R4", "STAGE", "FILLED", "דיסק S1 השלים את מה שחסר לו",
                                ["missing0=30", "join_latency_s=4.0", "fill_cps=3.00"], "S1")]


def test_a_completion_in_the_same_instant_as_the_drop_has_a_latency_but_no_rate(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.t[0] = 1004.0
    room.rep([d("S1", 1, rejoin=rj(20))], ON)
    room.rep([d("S1", 1)], ON)
    assert room.rows("R4")[0][4] == ["missing0=30", "join_latency_s=4.0"]


def test_a_single_missing_chunk_that_arrives_still_has_a_rate(room):
    room.rep([d("S1", 1, rejoin=rj(1))], ON)
    room.t[0] = 1004.0
    room.rep([d("S1", 1, rejoin=rj(0))], ON)
    room.t[0] = 1008.0
    room.rep([d("S1", 1)], ON)
    assert room.rows("R4")[0][4] == ["missing0=1", "join_latency_s=4.0", "fill_cps=0.12"]


def test_a_drawer_that_completes_twice_is_recorded_twice(room):
    for _ in range(2):
        room.rep([d("S1", 1, rejoin=rj(30))], ON)
        room.t[0] += 5
        room.rep([d("S1", 1)], ON)
        room.t[0] += 5
    assert [r[2] for r in room.rows("R4")] == ["FILLED", "FILLED"]


def test_the_measurements_of_a_finished_joiner_calibrate_the_next_one_in_the_same_session(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.t[0] = 1004.0
    room.rep([d("S1", 1, rejoin=rj(20))], ON)
    room.t[0] = 1010.0
    room.rep([d("S1", 1)], ON)
    assert room.w._sessions["ses_1"].learned == {"X1": [4.0], "X17": [3.0]}


def test_the_stage_of_a_drawer_that_came_back_is_said_once_and_a_stage_that_did_not_change_is_silent(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.rep([d("S1", 1, "verifying", rejoin=rj(30))], ON)
    room.rep([d("S1", 1, "verifying", rejoin=rj(30))], ON)
    room.rep([d("S1", 1, "done")], ON)
    room.rep([d("S1", 1, "writing")], ON)
    room.rep([d("S1", 1, "done")], ON)
    room.rep([d("S1", 1, "failed")], ON)
    assert [(r[2], r[3]) for r in room.rows("R4")] == [
        ("READBACK", "דיסק S1: קריאה חוזרת"), ("FILLED", "דיסק S1 השלים את מה שחסר לו"), ("DONE", "דיסק S1: נכתב"), ("FAILED", "דיסק S1: נכשל")]


def test_an_ordinary_drawer_that_was_never_late_or_returning_has_no_stages(room):
    room.rep([d("S1", 1, "verifying")], ON)
    room.rep([d("S1", 1, "done")], ON)
    assert room.rows() == []


def test_a_decision_is_recorded_with_its_outcome_words_and_an_r4_event_says_nothing_to_close(room):
    room.rep([d("S1", 1, rejoin=rj(30))], ON)
    room.rep([d("S1", 1)], ON)
    outcomes = {r["rule"]: r["outcome"] for r in memory.decisions(room.conn, limit=50)}
    assert "אירוע שנצפה: אין פעולה לסגור" in outcomes["R4"]
    assert "צל: נרשם בלבד, המוח לא ביצע פעולה" in outcomes["B2"]
    assert "אירוע שנצפה" not in outcomes["B2"] and "צל: נרשם בלבד" not in outcomes["R4"]


def test_the_same_verdict_with_other_evidence_is_not_said_again(room):
    room.rep([d("S1", 1, rejoin=rj(100))], ON)
    room.rep([d("S1", 1, rejoin=rj(90))], ON)
    assert [r[4][0] for r in room.rows("B4")] == ["missing=100"], "the same verdict again: one row"
    assert [r[4][0] for r in room.rows("B17", "B18")] == ["missing=100"]


# --- R5 -------------------------------------------------------------------------------------------------------------------------------


def r5_lines(caplog):
    return [json.loads(r.getMessage().removeprefix("brain ")) for r in caplog.records if '"R5"' in r.getMessage()]


def test_the_completion_is_said_once_per_quarter_of_the_partition(room, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        for missing in (1000, 900, 800, 700, 600, 500, 400, 300, 200, 100, 0):
            room.rep([d("S1", 1, rejoin=rj(missing, 1000))], ON)
    got = r5_lines(caplog)
    assert [(g["missing"], g["say"]) for g in got] == [
        (1000, "משלים מגירה (מספר לא ידוע): חסרות 1,000 חתיכות, 0% כבר עליה"), (700, "משלים מגירה (מספר לא ידוע): חסרות 700 חתיכות, 30% כבר עליה"),
        (500, "משלים מגירה (מספר לא ידוע): חסרות 500 חתיכות, 50% כבר עליה"), (200, "משלים מגירה (מספר לא ידוע): חסרות 200 חתיכות, 80% כבר עליה"),
        (0, "משלים מגירה (מספר לא ידוע): חסרות 0 חתיכות, 100% כבר עליה")]
    assert got[0]["rule"] == "R5" and got[0]["mac"] == MAC and got[0]["disk"] == "S1" and got[0]["chunks"] == 1000 and got[0]["mode"] == "shadow"


def test_a_log_line_is_raw_hebrew_with_the_wall_clock_time_in_utc(room, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        room.rep([d("S1", 1, rejoin=rj(30, 1000))], ON)
    text = next(r.getMessage() for r in caplog.records if '"R5"' in r.getMessage())
    assert text.startswith('brain {"at": "2023-11-14T22:13:20+00:00", "mode": "shadow", "rule": "R5"')
    assert text.endswith('"shadow": "מחושב ונרשם בלבד (צל)"}') and "\\u05" not in text


def test_a_drawer_without_a_chunk_total_is_said_complete_once_with_its_drawer_number(room, caplog):
    room.conn.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    room.conn.execute("INSERT INTO machines (mac, suffix, group_id, drawer_count, drawer_slots, added_at) VALUES (?, '01', 'g', 4, ?, 'now')",
                      (MAC, '["sata:2","sata:1","sata:3"]'))
    room.conn.commit()
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        room.rep([d("S1", 2, rejoin={"part": 3, "missing": 5})], ON)
        room.rep([d("S1", 2, rejoin={"part": 3, "missing": 4})], ON)
    got = r5_lines(caplog)
    assert [(g["say"], g["chunks"]) for g in got] == [("משלים מגירה 1: חסרות 5 חתיכות", None)], "port 2 is drawer 1 in this machine's map"


def test_a_default_map_numbers_the_drawer_by_port_and_a_port_outside_it_has_no_number(room, caplog):
    room.conn.execute("INSERT INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    room.conn.execute("INSERT INTO machines (mac, suffix, group_id, drawer_count, added_at) VALUES (?, '01', 'g', 2, 'now')", (MAC,))
    room.conn.commit()
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        room.rep([d("S1", 2, rejoin={"part": 3, "missing": 5})], ON)
        room.rep([d("S2", 7, rejoin={"part": 3, "missing": 5})], ON)
    assert [g["say"] for g in r5_lines(caplog)] == ["משלים מגירה 2: חסרות 5 חתיכות", "משלים מגירה (מספר לא ידוע): חסרות 5 חתיכות"]


def test_a_report_that_says_more_is_missing_than_the_partition_holds_is_not_progress_to_report(room, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        room.rep([d("S1", 1, rejoin=rj(1300, 1000))], ON)
    assert r5_lines(caplog) == []


# --- B21 ------------------------------------------------------------------------------------------------------------------------------


def test_a_lone_drawer_that_skipped_nothing_in_a_pass_is_not_a_bad_pass(room):
    room.ledger("S1", 10)
    room.rep([d("S1", 1, skipped=0)], {"partition": 3, "round": 1, "state": "sending"})
    room.rep([d("S1", 1, skipped=0)], {"partition": 3, "round": 2, "state": "sending"})
    assert room.rows("B21") == []


def test_a_pass_closes_when_the_engine_moves_even_to_a_pass_without_a_round_number(room):
    room.ledger("S1", 1000)
    room.rep([d("S1", 1, skipped=400)], {"partition": 3, "round": 1, "state": "sending"})
    room.rep([d("S1", 1, skipped=400)], {"partition": 3})
    assert room.rows("B21") == [("B21", "MISS_RATE", "STAY", "החסירה הרבה במעבר 1 מתוך 1: נשארת בשידור",
                                 ["bad_passes=1", "passes=1", "after=2"], "S1")]


def test_a_pass_whose_engine_partition_is_unread_closes_nothing(room):
    room.ledger("S1", 1000)
    room.rep([d("S1", 1, skipped=400)], {"partition": 3, "round": 1, "state": "sending"})
    room.rep([d("S1", 1, skipped=400)], {"round": 2, "state": "sending"})
    room.rep([d("S1", 1, skipped=400)], None)
    assert room.rows("B21") == []


def test_every_pass_is_counted_once_however_many_reports_it_took_and_two_bad_passes_send_the_drawer_to_http(room):
    room.ledger("S1", 1000)
    room.ledger("S2", 1000)
    for rnd in (1, 2, 3):
        for _ in range(2):
            room.rep([d("S1", 1, skipped=400), d("S2", 2, skipped=5)], {"partition": 3, "round": rnd, "state": "sending"})
    room.rep([d("S1", 1), d("S2", 2)], {"partition": 3, "round": 4, "state": "sending"})
    assert room.rows("B21") == [
        ("B21", "MISS_RATE", "STAY", "החסירה הרבה במעבר 1 מתוך 1: נשארת בשידור", ["bad_passes=1", "passes=1", "after=2"], "S1"),
        ("B21", "MISS_RATE", "HTTP", "החסירה הרבה ב-2 מעברים: את השאר שלה ב-HTTP, ולא במעבר מולטיקאסט נוסף",
         ["bad_passes=2", "passes=2", "after=2"], "S1")]
    assert room.w._sessions["ses_1"].bad == {"S1": [3, 3], "S2": [0, 3]}


def test_the_largest_skip_reported_in_a_pass_is_the_one_that_counts(room):
    room.ledger("S1", 1000)
    for skipped in (0, 400, 10):
        room.rep([d("S1", 1, skipped=skipped)], {"partition": 3, "round": 1, "state": "sending"})
    assert room.w._sessions["ses_1"].skipped == {(3, 1): {"S1": 400}}


# --- late disks: V15, B25, B1, B44 -----------------------------------------------------------------------------------------------------


def test_a_disk_that_appears_after_the_cloner_wrote_is_queued_and_judged_and_the_queue_reads_in_arrival_order(tmp_path):
    room = Room(tmp_path, line=True, queued=1)
    room.rep([d("S1", 1), d("S2", 2, "waiting")], None)
    room.rep([d("S1", 1), d("S2", 2, "waiting"), d("S3", 3, "waiting")], None)
    room.t[0] = 1007.25
    room.rep([d("S1", 1), d("S2", 2, "waiting"), d("S3", 3, "waiting"), d("S4", 2, "waiting")], None)
    assert room.rows("V15", "B25", "B44") == [
        ("V15", "QUEUE", "WAITING", "דיסק S3 נכנס בחריץ 3 וממתין להצטרף", [f"mac={MAC}", "port=3"], "S3"),
        ("B25", "SLOT_AT_POST", "UNDECIDED", "לא ידוע אם החריץ היה תפוס באתחול", ["port=3", "post_ports=unmeasured"], "S3"),
        ("B25", "SLOT_AT_POST", "UNDECIDED", "לא ידוע אם החריץ היה תפוס באתחול", ["port=3", "post_ports=unmeasured"], f"{MAC}/3"),   # #3185 (5): אותו פסק גם על החריץ
        ("V15", "QUEUE", "WAITING", "דיסק S4 נכנס בחריץ 2 וממתין להצטרף", [f"mac={MAC}", "port=2"], "S4"),
        ("B25", "SLOT_AT_POST", "UNDECIDED", "לא ידוע אם החריץ היה תפוס באתחול", ["port=2", "post_ports=unmeasured"], "S4"),
        ("B25", "SLOT_AT_POST", "UNDECIDED", "לא ידוע אם החריץ היה תפוס באתחול", ["port=2", "post_ports=unmeasured"], f"{MAC}/2"),
        ("B44", "ORDER", "ORDER", "2 ממתינים ו-1 שמות: לפי סדר ההגעה; בלי שם: S4", ["queue=S3,S4", "names_left=1"], "room_1")]
    assert room.w.queue("ses_1") == [{"serial": "S3", "mac": MAC, "waiting_s": 7.2}, {"serial": "S4", "mac": MAC, "waiting_s": 0.0}]


def test_the_queue_orders_by_arrival_then_cloner_then_serial_and_a_disk_that_starts_writing_leaves_it(room):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S9", 3, "waiting"), d("S3", 4, "waiting")], None)
    room.rep([d("W0", 1)], None, mac="aa:00:00:00:00:00")
    room.rep([d("W9", 1)], None, mac="zz:00:00:00:00:00")
    room.t[0] = 1010.0
    room.rep([d("W0", 1), d("Z1", 5, "waiting")], None, mac="aa:00:00:00:00:00")
    room.t[0] = 1020.0
    room.rep([d("W9", 1), d("A1", 6, "waiting")], None, mac="zz:00:00:00:00:00")
    assert [x["serial"] for x in room.w.queue("ses_1")] == ["S3", "S9", "Z1", "A1"]
    room.rep([d("S1", 1), d("S9", 3, "writing"), d("S3", 4, "waiting")], None)
    assert [x["serial"] for x in room.w.queue("ses_1")] == ["S3", "Z1", "A1"]


def test_without_a_production_line_the_queue_is_kept_but_no_order_is_decided(room):
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting"), d("S4", 4, "waiting")], None)
    assert [r[0] for r in room.rows()] == ["V15", "B25", "B25", "V15", "B25", "B25"]   # #3185 (5): כל B25 נרשם גם על החריץ


def test_a_line_with_one_waiting_disk_has_nothing_to_order_and_a_changed_queue_is_ordered_again(tmp_path):
    room = Room(tmp_path, line=True, queued=2)
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting")], None)
    assert room.rows("B44") == []
    room.rep([d("S1", 1), d("S3", 3, "waiting"), d("S4", 4, "waiting")], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting"), d("S4", 4, "waiting"), d("S5", 5, "waiting")], None)
    assert [(r[3], r[4]) for r in room.rows("B44")] == [
        ("2 ממתינים, שם לכל אחד: לפי סדר ההגעה", ["queue=S3,S4", "names_left=2"]),
        ("3 ממתינים ו-2 שמות: לפי סדר ההגעה; בלי שם: S5", ["queue=S3,S4,S5", "names_left=2"])]


def test_the_slot_was_occupied_or_empty_at_the_boot_only_when_the_server_saw_the_boot_before_any_write(tmp_path):
    room = Room(tmp_path)
    room.rep([d("S1", 1, "waiting"), d("S2", 2, "waiting")], None)
    room.rep([d("S1", 1, "writing"), d("S2", 2, "waiting")], None)
    room.rep([d("S1", 1, "writing"), d("S2", 2, "waiting"), d("S3", 3, "waiting")], None)
    reason = "חריץ 3 היה ריק באתחול: hot-plug בו לא מובטח (#3108)"
    # #3185 (5): אותו פסק נרשם פעמיים -- על הדיסק ועל החריץ (`slot/<mac>/<port>`), כדי שיישמר לתמיד
    assert room.rows("B25") == [("B25", "SLOT_AT_POST", "POST_EMPTY", reason, ["port=3", "post_ports=1,2"], "S3"),
                                ("B25", "SLOT_AT_POST", "POST_EMPTY", reason, ["port=3", "post_ports=1,2"], f"{MAC}/3")]


def test_a_boot_seen_after_a_disk_was_already_writing_is_not_a_boot_inventory(tmp_path):
    room = Room(tmp_path)
    room.rep([d("S1", 1, "writing"), d("S2", 2, "waiting")], None)
    room.rep([d("S1", 1, "writing"), d("S2", 2, "waiting"), d("S3", 3, "waiting")], None)
    assert room.rows("B25")[0][2] == "UNDECIDED"
    assert room.w._sessions["ses_1"].post == {(MAC, "B1"): None}


def test_an_agent_with_no_boot_id_has_no_boot_inventory_even_before_any_write(tmp_path):
    room = Room(tmp_path, boot=None)
    room.rep([d("S1", 1, "waiting")], None)
    assert room.w._sessions["ses_1"].post == {(MAC, None): None}


def test_a_new_boot_after_writing_started_is_not_an_inventory_either(tmp_path):
    room = Room(tmp_path)
    room.rep([d("S1", 1, "writing")], None)
    room.conn.execute("UPDATE net_devices SET boot_id = 'B2' WHERE mac = ?", (MAC,))
    room.conn.commit()
    room.rep([d("S1", 1, "waiting"), d("S3", 3, "waiting")], None)
    assert room.w._sessions["ses_1"].post[(MAC, "B2")] is None
    assert room.rows("B25")[0][2] == "UNDECIDED"


def test_a_boot_taken_before_anything_was_written_holds_the_ports_of_that_boot(tmp_path):
    room = Room(tmp_path)
    room.rep([d("S1", 1, "waiting")], None)
    assert room.w._sessions["ses_1"].post == {(MAC, "B1"): frozenset({1, 2})}


def test_a_late_disk_with_good_evidence_is_accepted_with_what_each_part_said(tmp_path):
    room = Room(tmp_path, line=True)
    room.smart("S3", "ok", "sdc", "2026-01-01")
    room.smart("S3", "unchecked", "sde", "2026-01-02")
    room.conn.execute("INSERT INTO prodline_disks (round_id, seq, name, serial, state, changed_at) VALUES ('room_1', 9, 'n', 'S3', 'writing', 'now')")
    room.conn.commit()
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting", write_preflight={"state": "slow"})], None)
    assert room.rows("B1") == [("B1", "ACCEPT_DISK", "ACCEPT", "הדיסק S3 מתקבל (איטי בבדיקת הכתיבה: מתקבל ומשלים אחר כך, #3295 ב')",
                                ["serial=S3", "smart=ok", "writecheck=slow", "other_round=False", "post=UNDECIDED", "actual=joined:writing"], "S3")]


def test_a_late_disk_in_an_empty_slot_is_accepted_with_the_hot_plug_note(tmp_path):
    room = Room(tmp_path, line=True)
    room.smart("S3", "ok")
    room.rep([d("S1", 1, "waiting")], None)
    room.rep([d("S1", 1, "writing")], None)
    room.rep([d("S1", 1, "writing"), d("S3", 3, "waiting", write_preflight={"state": "ok"})], None)
    assert room.rows("B1") == [("B1", "ACCEPT_DISK", "ACCEPT", "הדיסק S3 מתקבל (החריץ היה ריק באתחול: hot-plug לא מובטח, B25)",
                                ["serial=S3", "smart=ok", "writecheck=ok", "other_round=False", "post=POST_EMPTY", "actual=not_joined"], "S3")]


def test_a_late_disk_with_a_red_smart_a_failed_write_check_and_another_open_round_is_refused_for_all_three(tmp_path):
    room = Room(tmp_path, line=True)
    room.smart("S3", "fail")
    room.session("ses_o", [("aa:00:00:00:00:09", '[{"serial":"X3","note":"S3"}]'), ("aa:00:00:00:00:08", '[{"serial":"S3"}]')])
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting", write_preflight={"state": "failed"})], None)
    assert room.rows("B1") == [("B1", "ACCEPT_DISK", "REFUSE", "הדיסק S3 לא יתקבל: SMART אדום; נכשל בבדיקת הכתיבה; הדיסק כבר בסבב ses_o",
                                ["serial=S3", "smart=fail", "writecheck=failed", "other_round=ses_o", "post=UNDECIDED", "actual=not_joined"], "S3")]


@pytest.mark.parametrize("members,pre,other,text", [
    ([("aa:00:00:00:00:09", '[{"serial":"X3","note":"S3"}]')], "ok", "False", "לא הוכרע: לא נמדד SMART"),
    ([("aa:00:00:00:00:09", 'not json "S3"')], "bogus", "unmeasured", "לא הוכרע: לא נמדד SMART, סבב אחר, בדיקת הכתיבה"),
    ([("aa:00:00:00:00:09", '["S3junk", {"serial": "Q"}, {"serial": "S3"}]')], "ok", "ses_o", "הדיסק S3 לא יתקבל: הדיסק כבר בסבב ses_o"),
    ([("aa:00:00:00:00:09", '[{"serial": "S3"}]')], "unchecked", "ses_o", "הדיסק S3 לא יתקבל: הדיסק כבר בסבב ses_o")])
def test_the_other_round_of_a_disk_is_read_from_the_open_rounds_targets_and_a_damaged_row_is_unmeasured(tmp_path, members, pre, other, text):
    room = Room(tmp_path, line=True)
    room.session("ses_o", members)
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting", write_preflight={"state": pre})], None)
    [row] = room.rows("B1")
    assert row[3] == text and row[4][3] == f"other_round={other}"


def test_a_round_of_the_same_wave_or_a_closed_one_is_not_another_round(tmp_path):
    room = Room(tmp_path, line=True)
    room.session("ses_1", [("aa:00:00:00:00:09", '[{"serial":"S3"}]')])
    room.session("ses_c", [("aa:00:00:00:00:09", '[{"serial":"S3"}]')], state="closed")
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting")], None)
    assert room.rows("B1")[0][4][3] == "other_round=False"


def test_a_removed_drawer_is_a_safe_pull_only_when_it_was_detached_first(room):
    room.rep([d("S1", 1, detached=True)], None)
    room.rep([d("S1", 1, removed=True)], None)
    room.rep([d("S1", 1, removed=True)], None)
    room.rep([d("S2", 2, removed=True)], None)
    assert [(r[1], r[2], r[3], r[4]) for r in room.rows("B25") if r[1] == "PULL"] == [
        ("PULL", "SAFE", "חריץ 1: נותק בבטחה לפני שהוצא", ["port=1", "detached_before=True"]),
        ("PULL", "UNSAFE", "חריץ 2: הוצא בלי ניתוק בטוח לפניו", ["port=2", "detached_before=False"])]


# --- R4: the timeline ------------------------------------------------------------------------------------------------------------------


def _rec(conn, rnd, at, rule, verdict, serial="S1"):
    memory.record(conn, mode="shadow", rule=rule, action="A", verdict=verdict, reason=f"{rule} {verdict}", evidence=[], round_id=rnd,
                  entity=("disk", serial), at=at)


def _journal(conn, rnd, ts, detail):
    conn.execute("INSERT INTO journal (ts, user, event, detail, round_id) VALUES (?, 'x', 'prodline', ?, ?)", (ts, detail, rnd))
    conn.commit()


def test_the_timeline_of_a_disk_is_the_last_round_it_was_in_with_the_brain_and_the_line_merged_by_time(room):
    c = room.conn
    _rec(c, "rA", "2026-01-01T09:00:00+00:00", "V15", "OLD")
    _rec(c, "rB", "2026-01-01T10:00:00+00:00", "B1", "ACCEPT")
    _rec(c, "rB", "2026-01-01T10:00:00+00:00", "B25", "SAFE")
    _rec(c, "rB", "2026-01-01T11:00:00+00:00", "R4", "DONE")
    for ts, detail in (("2026-01-01T09:30:00+00:00", "queued serial=S1 extra"), ("2026-01-01T10:00:00+00:00", "serial=S1"),
                       ("2026-01-01T10:30:00+00:00", "a serial=S1"), ("2026-01-01T10:45:00+00:00", "a serial=S1 c"),
                       ("2026-01-01T10:50:00+00:00", "x serial=S2")):
        _journal(c, "rB", ts, detail)
    got = joinwatch.timeline(c, "S1")
    assert got["serial"] == "S1" and got["round_id"] == "rB"
    assert [(e["at"][11:16], e["source"], e["verdict"], e["text"]) for e in got["events"]] == [
        ("09:30", "prodline", "serial=S1", "queued serial=S1 extra"), ("10:00", "brain", "ACCEPT", "B1 ACCEPT"), ("10:00", "brain", "SAFE", "B25 SAFE"),
        ("10:00", "prodline", None, "serial=S1"), ("10:30", "prodline", "serial=S1", "a serial=S1"), ("10:45", "prodline", "serial=S1", "a serial=S1 c"),
        ("11:00", "brain", "DONE", "R4 DONE")]
    assert [e["rule"] for e in got["events"] if e["source"] == "brain"] == ["B1", "B25", "R4"]
    assert [e["action"] for e in got["events"] if e["source"] == "prodline"] == [None] * 4


def test_the_last_round_is_the_one_of_the_newest_row_and_an_explicit_round_is_read_as_given(room):
    c = room.conn
    _rec(c, "rA", "2026-01-01T09:00:00+00:00", "V15", "OLD1")
    _rec(c, "rA", "2026-01-01T09:30:00+00:00", "V15", "OLD2")
    _rec(c, "rB", "2026-01-01T11:00:00+00:00", "R4", "NEW")
    got = joinwatch.timeline(c, "S1")
    assert got["round_id"] == "rB" and [e["verdict"] for e in got["events"]] == ["NEW"]
    got = joinwatch.timeline(c, "S1", "rA")
    assert got["round_id"] == "rA" and [e["verdict"] for e in got["events"]] == ["OLD1", "OLD2"]
    assert joinwatch.timeline(c, "NOPE") == {"serial": "NOPE", "round_id": None, "events": []}


def test_a_timeline_reads_at_most_two_hundred_brain_rows(room):
    for i in range(205):
        _rec(room.conn, "rA", f"2026-01-01T09:{i // 60:02d}:{i % 60:02d}+00:00", "V15", f"V{i}")
    assert len(joinwatch.timeline(room.conn, "S1")["events"]) == 200


def test_an_unreadable_line_is_said_in_the_timeline_and_never_raises(room, caplog):
    _rec(room.conn, "rA", "2026-01-01T09:00:00+00:00", "V15", "X")

    class Broken:
        def __init__(self, inner):
            self.inner = inner

        def execute(self, sql, *a):
            if "FROM journal" in sql:
                raise RuntimeError("no journal")
            return self.inner.execute(sql, *a)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        got = joinwatch.timeline(Broken(room.conn), "S1")
    assert got["events"][0] == {"at": None, "source": "prodline", "rule": None, "action": None, "verdict": None, "text": "שורות פס הייצור לא נקראו"}
    assert any("the production-line rows of S1 could not be read" in r.getMessage() for r in caplog.records)
    assert [e["source"] for e in got["events"]] == ["prodline", "brain"], "an event with no time sorts first"


def test_a_cloner_missing_exactly_the_few_limit_is_not_counted_as_missing_a_lot(room):
    room.rep([d("S1", 1, rejoin=rj(64))], ON, mac=MAC)
    room.t[0] = 1010.0
    room.rep([d("S2", 1, rejoin=rj(100))], ON, mac=MAC2)
    assert [(r[2], r[4][2]) for r in room.rows("B4")] == [("STREAM_THEN_HTTP", "cloners_big=1")]


def test_a_late_disk_that_never_returned_to_a_rejoin_still_gets_its_stages(tmp_path):
    room = Room(tmp_path)
    room.rep([d("S1", 1)], None)
    room.rep([d("S1", 1), d("S3", 3, "waiting")], None)
    room.rep([d("S1", 1), d("S3", 3, "verifying")], None)
    room.rep([d("S1", 1), d("S3", 3, "done")], None)
    assert [(r[2], r[3], r[5]) for r in room.rows("R4")] == [("READBACK", "דיסק S3: קריאה חוזרת", "S3"), ("DONE", "דיסק S3: נכתב", "S3")]
    room.rep([d("S1", 1, "verifying")], None)
    assert [r[5] for r in room.rows("R4")] == ["S3", "S3"], "S1 is neither late nor returning: no stage"
