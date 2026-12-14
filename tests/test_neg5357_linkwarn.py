"""#5357 -- בקרה שלילית ל-`server/brain/linkwarn.py` (#3064/#3277/#3041, K3): אזהרת הקישור האיטי וה-ETA החזוי לפני שהגל יוצא. ההחלטה הטהורה (`judge`,
`_slows`, `eta_s`, `duration_he`, `text_he`) נבדקת על מילונים שנבנים כאן, עם המספרים והמחרוזות המדויקים, והרישום (`attach`, `started`, `finished`)
מול SQLite אמיתי, כשרק קריאת מהירות הכרטיס והיכולת הנלמדת מוחלפות בתשובה קבועה. הטסט הקיים (`test_link_verdict_3663`) מחזיק את החוזה מול ה-hello."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from server import db
from server.brain import linkwarn as W
from server.brain import memory, veto

MAC_A, MAC_B, MAC_C = "aa:00:00:00:00:0a", "aa:00:00:00:00:0b", "aa:00:00:00:00:0c"
NAMES = {MAC_A: "A", MAC_B: "B", MAC_C: "C"}
GB = 10 ** 9


def card(mbps, source="reported"):
    return {"speed_mbps": mbps, "source": source, "why": None}


@pytest.fixture()
def conn(tmp_path):
    veto.forget()
    c = db.connect(tmp_path / "link.db")
    yield c
    veto.forget()


# --- the numbers -------------------------------------------------------------------------------------------------------------------------


def test_the_constants_are_the_decided_ones():
    assert (W.RULE, W.ACTION, W.WARN, W.EXCLUDE) == ("K3", "LINK_SLOW", "WARN", "EXCLUDE")
    assert (W.BYTES_PER_S_PER_MBPS, W.MIN_ADDED_S, W.SLOW_MBPS, W.MEASURED) == (72_700, 60, 100, ("reported", "manual"))


def test_the_predicted_time_is_the_bytes_over_the_measured_rate_of_the_link():
    assert W.eta_s(10 * GB, 100) == 1376
    assert W.eta_s(727_000_000, 10) == 1000
    assert W.eta_s(100_000, 1) == 1
    assert W.eta_s(1, 1) == 0, "tiny is zero seconds, not unknown"


@pytest.mark.parametrize("size,mbps", [(0, 100), (-5, 100), (True, 100), (1.5e9, 100), ("100", 100), (None, 100), (10 * GB, 0), (10 * GB, -1)])
def test_an_unknown_size_or_link_has_no_prediction(size, mbps):
    assert W.eta_s(size, mbps) is None


@pytest.mark.parametrize("seconds,text", [
    (None, "לא ידוע"), (0, "1 דק'"), (29, "1 דק'"), (90, "2 דק'"), (3540, "59 דק'"), (3570, "1:00 שעות"), (3600, "1:00 שעות"),
    (3660, "1:01 שעות"), (11400, "3:10 שעות"), (36000, "10:00 שעות")])
def test_a_duration_is_rounded_to_whole_minutes_and_shown_as_hours_from_sixty(seconds, text):
    assert W.duration_he(seconds) == text


# --- judge: the card -----------------------------------------------------------------------------------------------------------------------


def test_a_finding_is_frozen():
    f = W.Finding(MAC_A, "A", 100, 1, "WARN")
    with pytest.raises(AttributeError):
        f.mbps = 5
    assert (f.faster, f.learned, f.adds_s, f.rate_bps) == ((), False, None, None)


def test_a_slow_measured_card_warns_with_its_eta_and_a_card_at_the_limit_still_does():
    got = W.judge({MAC_A: card(100)}, NAMES, 10 * GB)
    assert got == [W.Finding(MAC_A, "A", 100, 1376, "WARN", (), False)]
    assert W.judge({MAC_A: card(101)}, NAMES, 10 * GB) == []


def test_a_slow_card_with_a_faster_one_in_the_wave_is_excluded_in_shadow_and_names_the_faster_ones_sorted():
    links = {MAC_A: card(100), MAC_B: card(1000, "manual"), MAC_C: card(100), "zz": card(2500)}
    got = W.judge(links, {**NAMES, "zz": "Z"}, 10 * GB)
    assert [(f.mac, f.verdict, f.faster) for f in got] == [(MAC_A, "EXCLUDE", ("B", "Z")), (MAC_C, "EXCLUDE", ("B", "Z"))]


def test_a_wave_of_equally_slow_machines_only_warns_and_the_order_is_by_mac():
    got = W.judge({MAC_C: card(100), MAC_A: card(100)}, NAMES, 10 * GB)
    assert [(f.mac, f.verdict) for f in got] == [(MAC_A, "WARN"), (MAC_C, "WARN")]


def test_an_assumed_card_neither_warns_nor_counts_as_a_fast_one():
    links = {MAC_A: card(100), MAC_B: card(1000, "assumed")}
    assert [(f.mac, f.verdict, f.faster) for f in W.judge(links, NAMES, 10 * GB)] == [(MAC_A, "WARN", ())]
    assert W.judge({MAC_A: card(100, "assumed")}, NAMES, 10 * GB) == []


@pytest.mark.parametrize("speed", ["100", 100.0, None])
def test_a_card_speed_that_is_not_an_integer_is_not_measured(speed):
    assert W.judge({MAC_A: {"speed_mbps": speed, "source": "reported"}}, NAMES, 10 * GB) == []


def test_an_unknown_name_is_the_mac_and_an_unknown_size_is_an_unknown_eta():
    got = W.judge({MAC_A: card(100), MAC_B: card(1000)}, {}, None)
    assert got == [W.Finding(MAC_A, MAC_A, 100, None, "EXCLUDE", (MAC_B,), False)]


# --- judge: the learned capability --------------------------------------------------------------------------------------------------------


def test_a_learned_capability_below_the_card_replaces_it_as_an_equivalent_link():
    got = W.judge({MAC_A: card(1000)}, NAMES, 10 * GB, {MAC_A: 90_000_000})
    assert got == [W.Finding(MAC_A, "A", 100, 1376, "WARN", (), True)]
    assert W.judge({MAC_A: card(1000)}, NAMES, 10 * GB, {MAC_A: 900_000_000}) == [], "equal to the card: the card"


def test_a_learned_capability_makes_an_assumed_card_measured_and_the_card_wins_when_it_is_lower():
    got = W.judge({MAC_A: card(1000, "assumed")}, NAMES, 10 * GB, {MAC_A: 45_000_000})
    assert got == [W.Finding(MAC_A, "A", 50, 2751, "WARN", (), True)]
    low = W.judge({MAC_A: card(50)}, NAMES, 10 * GB, {MAC_A: 450_000_000})
    assert low == [W.Finding(MAC_A, "A", 50, 2751, "WARN", (), False)], "the card is lower: the card, not learned"


@pytest.mark.parametrize("learned", [0, -5, 1.5, None])
def test_a_learned_value_that_is_not_a_positive_integer_is_ignored(learned):
    assert W.judge({MAC_A: card(1000)}, NAMES, 10 * GB, {MAC_A: learned} if learned is not None else None) == []


def test_a_learned_capability_of_one_bit_is_a_real_value_and_one_equal_to_the_card_is_the_card():
    assert [(f.mbps, f.learned) for f in W.judge({MAC_A: card(1000)}, NAMES, 10 * GB, {MAC_A: 1})] == [(1, True)]
    assert [(f.mbps, f.learned) for f in W.judge({MAC_A: card(100)}, NAMES, 10 * GB, {MAC_A: 90_000_000})] == [(100, False)], "equal: the card"


def test_a_tiny_learned_capability_is_one_megabit_at_least():
    got = W.judge({MAC_A: card(1000)}, NAMES, 10 * GB, {MAC_A: 100})
    assert [(f.mbps, f.learned) for f in got] == [(1, True)]


# --- _slows: a learned slow machine that is not slow by its card ---------------------------------------------------------------------------


def slows(**kw):
    links = kw.pop("links", {MAC_A: card(1000), MAC_B: card(1000)})
    return W.judge(links, NAMES, kw.pop("size", 10 * GB), kw.pop("learned", {MAC_A: 400_000_000}))


def test_a_machine_whose_learned_rate_slows_the_round_is_warned_with_what_it_adds():
    [f] = slows()
    assert f == W.Finding(MAC_A, "A", 444, 310, "WARN", ("B",), True, 111, 400_000_000)
    assert W.text_he(f) == ("היכולת שהמוח למד שהמשכפל מקבל בלי אובדן נמוכה משל האחרים בגל: הוא יאט את הסבב ל-~50MB/s "
                            "ויוסיף לו כ-2 דק', ETA חזוי 5 דק' -- לבדוק כבל רשת, כרטיס ועומס מעבד")


def test_the_added_time_must_reach_a_minute_and_exactly_a_minute_counts():
    assert [f.adds_s for f in slows(size=5_400_000_000)] == [60]
    assert slows(size=5_399_999_999) == []
    assert slows(size=1 * GB) == []


@pytest.mark.parametrize("kw", [
    {"size": None}, {"size": 0}, {"size": True}, {"size": "10"},
    {"links": {MAC_A: card(1000)}},
    {"learned": {}}, {"learned": {MAC_A: 0}}, {"learned": {MAC_A: -1}}, {"learned": {MAC_A: 1.5e8}},
    {"learned": {MAC_A: 900_000_000}}, {"learned": {MAC_A: 950_000_000}},
    {"learned": {MAC_B: 400_000_000, MAC_A: 400_000_000}}])
def test_no_slow_warning_without_a_size_two_machines_a_slower_rate_than_everyone_else(kw):
    assert slows(**kw) == []


def test_a_card_of_zero_or_one_megabit_is_a_real_rate_for_the_comparison_only_when_it_is_positive():
    links = {MAC_A: card(0), MAC_B: card(1000), MAC_C: card(1000)}
    got = slows(links=links, learned={MAC_C: 400_000_000})
    assert [(f.mac, f.adds_s) for f in got if f.mac == MAC_C] == [(MAC_C, 111)], "a card read as 0 does not become the slowest rate"
    links = {MAC_A: card(1), MAC_B: card(1000), MAC_C: card(1000)}
    assert [f.mac for f in slows(links=links, learned={MAC_C: 400_000_000})] == [MAC_A], "one megabit is a rate: C is not slower than it"


def test_a_learned_value_of_zero_or_one_bit_is_what_it_is_for_the_other_machines_rate():
    links = {MAC_B: card(1000), MAC_C: card(1000)}
    assert [f.mac for f in slows(links=links, learned={MAC_B: 0, MAC_C: 400_000_000})] == [MAC_C], "zero is no learned value: B runs at its card"
    got = slows(links=links, learned={MAC_B: 1, MAC_C: 400_000_000})
    assert [f.mac for f in got] == [MAC_B], "one bit per second is B's rate: C is not slower than it"


def test_a_learned_value_of_zero_does_not_make_a_machine_with_a_lower_card_a_slowdown():
    links = {MAC_A: card(500), MAC_B: card(1000)}
    assert slows(links=links, learned={MAC_A: 0}) == []


def test_the_added_time_is_against_the_slowest_of_the_others():
    links = {MAC_A: card(1000), MAC_B: card(1000), MAC_C: card(1000)}
    got = slows(links=links, learned={MAC_A: 400_000_000, MAC_C: 600_000_000})
    assert [(f.mac, f.adds_s) for f in got] == [(MAC_A, 67)], "200s against 133s, not against 89s"


def test_a_machine_whose_card_is_one_megabit_assumed_but_learned_high_is_a_one_megabit_slowdown():
    links = {MAC_A: {"speed_mbps": 1, "source": "assumed", "why": "x"}, MAC_B: card(1000)}
    [f] = slows(links=links, learned={MAC_A: 800_000_000})
    assert f == W.Finding(MAC_A, "A", 1, 137552, "WARN", ("B",), True, 88800, 900_000)


def test_a_machine_already_flagged_by_its_card_is_not_warned_twice():
    got = slows(links={MAC_A: card(100), MAC_B: card(1000)}, learned={MAC_A: 45_000_000})
    assert [(f.mac, f.adds_s) for f in got] == [(MAC_A, None)]


def test_the_faster_machines_are_named_and_the_card_rate_is_the_other_bound():
    links = {MAC_A: card(1000), MAC_B: card(1000), MAC_C: card(1000)}
    [f] = slows(links=links, learned={MAC_A: 400_000_000, MAC_C: 600_000_000})
    assert f.mac == MAC_A and f.faster == ("B", "C") and f.rate_bps == 400_000_000
    assert [x.mac for x in slows(links=links, learned={MAC_A: 400_000_000, MAC_C: 600_000_000})] == [MAC_A], "C is not slower than the slowest other"


# --- the text -----------------------------------------------------------------------------------------------------------------------------


def test_the_text_of_a_card_warning_and_of_a_learned_one():
    assert W.text_he(W.Finding(MAC_A, "A", 100, 11400, "WARN")) == (
        "כרטיס הרשת של המשכפל מקושר ב-100Mb/s: הגל כולו ירוץ בקצב שלו, ETA חזוי 3:10 שעות -- לבדוק כבל רשת ופורט בסוויץ'")
    assert W.text_he(W.Finding(MAC_A, "A", 50, None, "WARN", (), True)) == (
        "היכולת שהמוח למד שהמשכפל מקבל בלי אובדן שקולה לקישור של 50Mb/s: הגל כולו ירוץ בקצב שלו, ETA חזוי לא ידוע -- לבדוק כבל רשת, כרטיס ועומס מעבד")


def test_the_slower_than_the_others_text_needs_both_numbers():
    only_adds = W.Finding(MAC_A, "A", 50, 600, "WARN", (), True, adds_s=120, rate_bps=None)
    assert "יאט את הסבב" not in W.text_he(only_adds) and "שקולה לקישור של 50Mb/s" in W.text_he(only_adds)
    only_rate = W.Finding(MAC_A, "A", 50, 600, "WARN", (), False, adds_s=None, rate_bps=400_000_000)
    assert "יאט את הסבב" not in W.text_he(only_rate) and W.text_he(only_rate).startswith("כרטיס הרשת של המשכפל מקושר ב-50Mb/s")


# --- the image size -------------------------------------------------------------------------------------------------------------------------


def test_the_size_of_a_build_disk_is_in_the_live_manifest_and_a_library_image_is_looked_up():
    build = {"id": "r", "source_kind": "build_disk", "live_manifest_json": '{"total_compressed_bytes": 5000}', "image_id": "i"}
    assert W.image_bytes(build, lambda i: 7) == 5000
    lib = {"id": "r", "source_kind": "library", "live_manifest_json": '{"total_compressed_bytes": 5000}', "image_id": "i1"}
    assert W.image_bytes(lib, lambda i: 7000 if i == "i1" else 1) == 7000
    assert W.image_bytes(lib, None) is None


@pytest.mark.parametrize("value", [0, -1, True, "7", None, 1.5])
def test_a_size_that_is_not_a_positive_integer_is_unknown(value):
    lib = {"id": "r", "source_kind": "library", "live_manifest_json": None, "image_id": "i"}
    assert W.image_bytes(lib, lambda i: value) is None
    build = {"id": "r", "source_kind": "build_disk", "live_manifest_json": json.dumps({"total_compressed_bytes": value}), "image_id": "i"}
    assert W.image_bytes(build, None) is None


def test_a_size_of_one_byte_is_a_size():
    lib = {"id": "r", "source_kind": "library", "live_manifest_json": None, "image_id": "i"}
    assert W.image_bytes(lib, lambda i: 1) == 1


def test_an_empty_manifest_or_a_failing_lookup_is_unknown_and_said(caplog):
    assert W.image_bytes({"id": "r", "source_kind": "build_disk", "live_manifest_json": None, "image_id": "i"}, None) is None

    def boom(i):
        raise RuntimeError("no library")
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert W.image_bytes({"id": "r9", "source_kind": "library", "live_manifest_json": None, "image_id": "i"}, boom) is None
    assert any(r.getMessage() == "brain: the image size of r9 was not read" for r in caplog.records)


# --- attach / started / finished: the record ---------------------------------------------------------------------------------------------------


@pytest.fixture()
def links(monkeypatch):
    table = {MAC_A: card(100), MAC_B: card(1000), MAC_C: card(1000, "assumed")}
    monkeypatch.setattr(W.nic_speed, "view", lambda conn, mac: table[mac])
    monkeypatch.setattr(W.capability, "learned", lambda conn, mac: None)
    return table


def test_a_slow_machine_on_the_screen_gets_the_warning_with_its_text_and_the_others_get_nothing(conn, links):
    machines = [{"mac": MAC_A, "display_name": "Slow", "name": "x"}, {"mac": MAC_B, "name": "Fast"}, {"mac": MAC_C}]
    W.attach(conn, machines, 10 * GB)
    assert machines[0]["nic_warn"] == {"mbps": 100, "eta_s": 1376, "text_he": W.text_he(W.Finding(MAC_A, "Slow", 100, 1376, "EXCLUDE", ("Fast",)))}
    assert "nic_warn" not in machines[1] and "nic_warn" not in machines[2]
    assert machines[0]["nic_warn"]["text_he"].startswith("כרטיס הרשת של המשכפל מקושר ב-100Mb/s: הגל כולו ירוץ בקצב שלו, ETA חזוי 23 דק'")


def test_the_name_of_a_machine_is_its_display_name_then_its_name_then_the_mac(conn, links):
    machines = [{"mac": MAC_A, "name": "By name"}, {"mac": MAC_B, "display_name": "", "name": ""}]
    W.attach(conn, machines, 10 * GB)
    assert "nic_warn" in machines[0] and "nic_warn" not in machines[1]


def test_with_the_brain_off_nothing_is_attached_or_recorded(conn, links):
    db.set_setting(conn, veto.SETTING, "off")
    machines = [{"mac": MAC_A, "name": "A"}]
    W.attach(conn, machines, 10 * GB)
    W.started(conn, "w1", [MAC_A, MAC_B], NAMES, 10 * GB)
    assert "nic_warn" not in machines[0] and memory.decisions(conn, rule="K3", limit=10) == []


def test_a_failure_to_read_the_links_is_a_log_line_and_never_reaches_the_screen_or_the_wave(conn, monkeypatch, caplog):
    def boom(conn_, mac):
        raise RuntimeError("no nic table")
    monkeypatch.setattr(W.nic_speed, "view", boom)
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        W.attach(conn, [{"mac": MAC_A, "name": "A"}], GB)
        W.started(conn, "w1", [MAC_A], NAMES, GB)
    messages = [r.getMessage() for r in caplog.records]
    assert "brain: the link warning was not computed" in messages and "brain: the link decision of w1 was not recorded" in messages


def test_a_wave_that_starts_records_each_slow_machine_once_with_the_forecast(conn, links):
    W.started(conn, "w1", [MAC_A, MAC_B, MAC_C], NAMES, 10 * GB)
    W.started(conn, "w1", [MAC_A, MAC_B, MAC_C], NAMES, 10 * GB)
    [row] = memory.decisions(conn, rule="K3", limit=10)
    assert (row["verdict"], row["action"], row["entity_key"], row["round_id"], row["mode"]) == ("EXCLUDE", "LINK_SLOW", MAC_A, "w1", "shadow")
    assert row["evidence"] == ["nic=100Mb/s", "eta_s=1376", "bytes=10000000000", "threshold=100Mb/s", "faster=B"]
    assert row["reason"] == ("A: כרטיס הרשת של המשכפל מקושר ב-100Mb/s: הגל כולו ירוץ בקצב שלו, ETA חזוי 23 דק' -- לבדוק כבל רשת ופורט בסוויץ'. "
                             "צל: היה מוציא את A מהשידור (מהירים ממנו: B) -- שום דבר לא זז")
    assert (row["predicted"], row["unit"]) == (1376, "s")
    W.started(conn, "w2", [MAC_A], NAMES, 10 * GB)
    assert len(memory.decisions(conn, rule="K3", limit=10)) == 2, "another wave is another decision"


def test_the_log_line_of_a_decision_is_readable_hebrew_and_carries_the_evidence(conn, links, caplog):
    with caplog.at_level(logging.INFO, logger="imagesrv.brain"):
        W.started(conn, "w1", [MAC_A, MAC_B], NAMES, 10 * GB)
    [line] = [r.getMessage() for r in caplog.records if r.getMessage().startswith("brain {")]
    assert 'היה מוציא את A מהשידור' in line and "\\u05" not in line
    assert '"evidence": ["nic=100Mb/s", "eta_s=1376", "bytes=10000000000", "threshold=100Mb/s", "faster=B"]' in line
    assert '"round": "w1"' in line and f'"mac": "{MAC_A}"' in line and '"machine": "A"' in line


def test_a_machine_that_is_only_warned_says_the_wave_leaves_as_it_is(conn, links):
    W.started(conn, "w1", [MAC_A], NAMES, None)
    [row] = memory.decisions(conn, rule="K3", limit=10)
    assert row["verdict"] == "WARN" and row["reason"].endswith("אזהרה בלבד: הגל יוצא כמו שהוא") and row["predicted"] is None
    assert row["evidence"] == ["nic=100Mb/s", "eta_s=None", "bytes=None", "threshold=100Mb/s"]


def test_a_learned_slowdown_is_recorded_with_what_it_adds(conn, monkeypatch):
    monkeypatch.setattr(W.nic_speed, "view", lambda conn_, mac: card(1000))
    monkeypatch.setattr(W.capability, "learned", lambda conn_, mac: 400_000_000 if mac == MAC_A else None)
    W.started(conn, "w1", [MAC_A, MAC_B], NAMES, 10 * GB)
    [row] = memory.decisions(conn, rule="K3", limit=10)
    assert row["evidence"] == ["learned=444Mb/s", "eta_s=310", "bytes=10000000000", "threshold=100Mb/s", "adds_s=111", "faster=B"]


def _wave(conn, wave_id, state="running"):
    conn.execute("INSERT OR IGNORE INTO groups (id, label, role) VALUES ('g', 'g', 'classroom')")
    conn.execute("INSERT INTO sessions (id, group_id, image_id, prefix, expected_clients, wait_seconds, state, opened_by, created_at, last_join_at,"
                 " kind) VALUES (?, 'g', 'img', 'p', 1, 1, ?, 'x', 'now', 0, 'multicast')", (wave_id, state))
    conn.commit()


def test_the_end_of_a_wave_closes_each_open_decision_with_the_actual_time_against_the_forecast(conn, links):
    W.started(conn, "w1", [MAC_A], NAMES, 10 * GB)
    began = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    W.finished(conn, "w1", began.isoformat(), began + timedelta(seconds=1500))
    [row] = memory.decisions(conn, rule="K3", limit=10)
    assert row["outcome"] == "ETA חזוי 23 דק', בפועל 25 דק' (בפועל/חזוי 1.09)"
    assert (row["actual"], row["matched"], row["outcome_state"]) == (1500, 1, "closed")
    W.finished(conn, "w1", began.isoformat(), began + timedelta(seconds=9000))
    assert memory.decisions(conn, rule="K3", limit=10)[0]["actual"] == 1500, "a closed decision is not overwritten"


def test_a_wave_that_failed_or_whose_start_is_unknown_has_no_measured_time(conn, links):
    began = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    W.started(conn, "w1", [MAC_A], NAMES, 10 * GB)
    _wave(conn, "w1", "failed")
    W.finished(conn, "w1", began.isoformat(), began + timedelta(seconds=1500))
    [row] = memory.decisions(conn, rule="K3", limit=10)
    assert row["outcome"] == "ETA חזוי 23 דק', בפועל לא נמדד (הגל נכשל)" and row["actual"] is None and row["matched"] is None
    W.started(conn, "w2", [MAC_A], NAMES, 10 * GB)
    W.finished(conn, "w2", None, began)
    got = [r for r in memory.decisions(conn, rule="K3", limit=10) if r["round_id"] == "w2"]
    assert got[0]["outcome"] == "ETA חזוי 23 דק', בפועל לא נמדד" and got[0]["actual"] is None
    W.started(conn, "w3", [MAC_A], NAMES, 10 * GB)
    W.finished(conn, "w3", "not a time", began)
    W.started(conn, "w4", [MAC_A], NAMES, 10 * GB)
    W.finished(conn, "w4", "2026-01-01T10:00:00", began)
    assert [r["actual"] for r in memory.decisions(conn, rule="K3", limit=10) if r["round_id"] in ("w3", "w4")] == [None, None], "no time zone: not measured"


def test_a_forecast_that_is_not_a_clean_number_is_unknown_and_the_decision_is_still_closed(conn, links):
    began = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    for wave, evidence in (("e1", ["eta_s=abc"]), ("e2", ["eta_s=1=2"]), ("e3", [])):
        memory.record(conn, mode="shadow", rule="K3", action="LINK_SLOW", verdict="WARN", reason="old", evidence=evidence, round_id=wave,
                      entity=("network", MAC_A))
        W.finished(conn, wave, began.isoformat(), began + timedelta(seconds=600))
        [row] = memory.decisions(conn, rule="K3", round_id=wave, limit=5)
        assert row["outcome"] == "ETA חזוי לא ידוע, בפועל 10 דק'", wave
        assert row["matched"] is None


def test_a_wave_with_no_open_decision_and_a_forecast_row_from_before_the_column_still_resolve(conn, links):
    W.finished(conn, "nothing", "2026-01-01T10:00:00+00:00")
    memory.record(conn, mode="shadow", rule="K3", action="LINK_SLOW", verdict="WARN", reason="old", evidence=["eta_s=600"], round_id="old",
                  entity=("network", MAC_A))
    began = datetime(2026, 1, 1, 10, 0, 0, tzinfo=UTC)
    W.finished(conn, "old", began.isoformat(), began + timedelta(seconds=600))
    [row] = memory.decisions(conn, rule="K3", round_id="old", limit=5)
    assert row["outcome"] == "ETA חזוי 10 דק', בפועל 10 דק' (בפועל/חזוי 1.00)" and row["matched"] == 1
