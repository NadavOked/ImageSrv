"""#5262 -- בקרה שלילית ל-`server/brain/nicbus.py` (K-NICBUS): לקובץ לא היה טסט כלל. `decide` נקרא ישירות עם חיבור SQLite אמיתי."""

from __future__ import annotations

import json
import logging

import pytest
from server import db
from server.brain import memory, nicbus
from server.learn.netloss import SCAN

MAC = "aa:bb:cc:dd:ee:01"
MBPS = 1_000_000


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "nicbus.db")
    c.execute("PRAGMA foreign_keys = OFF")
    yield c
    c.close()


def _wave(conn, wave, *, abandoned=0, chunks=1000, bps=100 * MBPS, mac=MAC, **chunk_extra):
    chunk = {"ended": "send_done", "teaches": True, "chunks": chunks, "sent_bps": bps, **chunk_extra}
    drops = {mac: {"abandoned": abandoned}}
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream, drops) VALUES (?, 'x', '2026-01-01T00:00:00+00:00', ?, ?)",
                 (wave, json.dumps({"chunk": chunk}), json.dumps(drops)))
    conn.commit()


PCI = {"bus": "pci"}
LINK = {"speed_mbps": 1000}


def _rows(conn):
    return memory.decisions(conn, kind="machine", key=MAC, rule="K-NICBUS", limit=50)


# --- the verdict ------------------------------------------------------------------------------------------------


def test_a_bus_that_is_not_a_dict_says_nothing_and_writes_nothing(conn):
    assert nicbus.decide(conn, MAC, None, LINK) == {}
    assert nicbus.decide(conn, MAC, "pci", LINK) == {}
    assert _rows(conn) == []


def test_a_pcie_card_has_no_bus_problem_and_the_banner_is_none(conn):
    got = nicbus.decide(conn, MAC, {"bus": "pcie", "current_link_speed": 8.0}, LINK)
    assert got == {"bus_banner": "NONE", "ceiling_mbps": None}
    [row] = _rows(conn)
    assert row["verdict"] == "NONE" and row["reason"] == "אפיק כרטיס הרשת pcie" and row["outcome"] == "n/a: shadow"
    assert row["evidence"] == ["bus=pcie", "link_mbps=1000", "ceiling_mbps=None"]


def test_an_unknown_bus_is_not_measured_and_is_not_a_pcie(conn):
    assert nicbus.decide(conn, MAC, {"bus": "usb"}, LINK) == {"bus_banner": "NOT_MEASURED", "ceiling_mbps": None}
    assert _rows(conn)[0]["evidence"] == ["bus=unknown", "link_mbps=1000", "ceiling_mbps=None"]


def test_a_pci_card_with_no_wave_to_compare_is_not_measured(conn):
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NOT_MEASURED"


@pytest.mark.parametrize("link", [None, {}, {"speed_mbps": 0}, {"speed_mbps": -5}, {"speed_mbps": 400_001}, {"speed_mbps": True},
                                  {"speed_mbps": 1000.0}, {"speed_mbps": "1000"}, "x"])
def test_a_link_speed_that_is_not_a_sane_integer_is_not_measured_even_with_losses(conn, link):
    _wave(conn, "W1", abandoned=9)
    got = nicbus.decide(conn, MAC, PCI, link)
    assert got == {"bus_banner": "NOT_MEASURED", "ceiling_mbps": None}
    assert _rows(conn)[0]["evidence"][1] == "link_mbps=None"


def test_the_largest_sane_link_speed_is_kept(conn):
    _wave(conn, "W1", abandoned=9, bps=100 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, {"speed_mbps": 400_000})["bus_banner"] == "SHOW"
    assert _rows(conn)[0]["evidence"][1] == "link_mbps=400000"


def test_waves_with_no_loss_at_all_are_none_and_a_wave_with_loss_is_show(conn):
    _wave(conn, "W1", abandoned=0)
    assert nicbus.decide(conn, MAC, PCI, LINK) == {"bus_banner": "NONE", "ceiling_mbps": None}
    _wave(conn, "W2", abandoned=3)
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "SHOW"


# --- the ceiling ----------------------------------------------------------------------------------------------------


def test_a_faster_rate_that_loses_more_makes_the_slower_one_the_ceiling(conn):
    _wave(conn, "W1", abandoned=0, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=50, bps=800 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK) == {"bus_banner": "SHOW", "ceiling_mbps": 100.0}
    assert _rows(conn)[0]["evidence"][-1] == "ceiling_mbps=100.0"


def test_the_ceiling_is_the_fastest_of_the_equally_good_rates(conn):
    _wave(conn, "W1", abandoned=5, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=5, bps=200 * MBPS)
    _wave(conn, "W3", abandoned=20, bps=300 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 200.0


def test_a_faster_rate_that_loses_no_more_is_no_ceiling(conn):
    _wave(conn, "W1", abandoned=5, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=5, bps=200 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK) == {"bus_banner": "SHOW", "ceiling_mbps": None}


def test_a_faster_rate_that_loses_less_is_no_ceiling(conn):
    _wave(conn, "W1", abandoned=50, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=5, bps=200 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] is None


def test_the_loss_of_waves_at_the_same_rate_is_added_up_before_it_is_compared(conn):
    _wave(conn, "W1", abandoned=0, chunks=1000, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=10, chunks=1000, bps=100 * MBPS)         # together 10 / 2000 = 0.005
    _wave(conn, "W3", abandoned=8, chunks=1000, bps=200 * MBPS)          # 0.008: worse than the slower
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 100.0


def test_a_rate_above_the_link_or_with_no_chunks_is_not_compared_but_the_loss_still_shows(conn):
    _wave(conn, "W1", abandoned=7, bps=2000 * MBPS)                         # above 1000 Mbit/s: not a rate of this link
    _wave(conn, "W2", abandoned=7, chunks=0, bps=100 * MBPS)
    _wave(conn, "W3", abandoned=7, chunks=True, bps=100 * MBPS)
    _wave(conn, "W4", abandoned=7, bps=0)
    got = nicbus.decide(conn, MAC, PCI, LINK)
    assert got == {"bus_banner": "SHOW", "ceiling_mbps": None}


def test_a_rate_exactly_at_the_link_speed_is_compared(conn):
    _wave(conn, "W1", abandoned=0, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=50, bps=1000 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 100.0


# --- the samples ----------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("extra", [{"ended": "aborted"}, {"teaches": False}, {"teaches": 1}, {"skip": "held"}],
                         ids=["not-send-done", "does-not-teach", "teaches-not-true", "skipped"])
def test_a_wave_that_is_not_the_buss_doing_is_not_a_sample(conn, extra):
    _wave(conn, "W1", abandoned=9, **extra)
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NOT_MEASURED"


@pytest.mark.parametrize("abandoned", [True, -1, 1.5, "3", None])
def test_a_loss_that_is_not_a_count_is_not_a_sample(conn, abandoned):
    _wave(conn, "W1", abandoned=abandoned)
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NOT_MEASURED"


def test_a_loss_of_zero_is_a_sample(conn):
    _wave(conn, "W1", abandoned=0)
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NONE"


def test_another_machines_loss_and_a_broken_row_are_not_this_machines_sample(conn):
    _wave(conn, "W1", abandoned=9, mac="aa:bb:cc:dd:ee:99")
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream, drops) VALUES ('W2', 'x', 't', 'not json', 'not json')")
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream, drops) VALUES ('W3', 'x', 't', NULL, NULL)")
    conn.execute("INSERT INTO wave_rates (session_id, decision, at, stream, drops) VALUES ('W4', 'x', 't', '[1]', '[2]')")
    conn.commit()
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NOT_MEASURED"


def test_only_the_newest_fifty_waves_are_read_and_a_pcie_card_reads_none(conn):
    for n in range(SCAN + 1):
        _wave(conn, f"W{n:03d}", abandoned=9 if n == 0 else 0)             # the loss is in the oldest wave, number 51 back
    assert nicbus.decide(conn, MAC, PCI, LINK)["bus_banner"] == "NONE"
    assert len(_rows(conn)[0]["evidence"]) == 2 + SCAN + 1


def test_each_wave_is_named_in_the_evidence_with_what_it_showed(conn):
    _wave(conn, "W1", abandoned=2, chunks=500, bps=100 * MBPS)
    nicbus.decide(conn, MAC, PCI, LINK)
    assert _rows(conn)[0]["evidence"] == ["bus=pci", "link_mbps=1000", "W1: abandoned=2, chunks=500, sent_bps=100000000", "ceiling_mbps=None"]


# --- the memory -----------------------------------------------------------------------------------------------------------


def test_the_same_evidence_is_written_once_and_a_change_is_written_again(conn):
    _wave(conn, "W1", abandoned=2)
    for _ in range(3):
        nicbus.decide(conn, MAC, PCI, LINK)
    assert len(_rows(conn)) == 1
    _wave(conn, "W2", abandoned=0)
    nicbus.decide(conn, MAC, PCI, LINK)
    assert len(_rows(conn)) == 2
    row = _rows(conn)[0]
    assert (row["mode"], row["action"], row["rule"], row["entity_kind"], row["entity_key"]) == ("shadow", "BUS_BANNER", "K-NICBUS", "machine", MAC)


def test_a_failure_is_an_empty_answer_and_a_log_line(conn, caplog):
    with caplog.at_level(logging.ERROR, logger="imagesrv.brain"):
        assert nicbus.decide(None, MAC, PCI, LINK) == {}
    assert any("K-NICBUS failed" in r.getMessage() for r in caplog.records)


# --- the boundaries of what is compared (#5262: found by the mutation run) ----------------------------------------------------------


def test_a_one_megabit_link_is_a_link_and_is_compared(conn):
    _wave(conn, "W1", abandoned=0, bps=100_000)
    _wave(conn, "W2", abandoned=50, bps=900_000)
    assert nicbus.decide(conn, MAC, PCI, {"speed_mbps": 1}) == {"bus_banner": "SHOW", "ceiling_mbps": 0.1}


def test_a_wave_of_one_chunk_is_compared(conn):
    _wave(conn, "W1", abandoned=0, chunks=1, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=50, chunks=1000, bps=800 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 100.0


@pytest.mark.parametrize("chunks,bps", [(None, 100 * MBPS), ("1000", 100 * MBPS), (1000, None), (1000, 100.0 * MBPS), (1000, "100"),
                                        (1000, 0), (0, 0)])
def test_a_wave_whose_chunks_or_rate_are_not_whole_numbers_still_counts_as_a_loss_but_is_not_compared(conn, chunks, bps):
    _wave(conn, "W1", abandoned=0, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=3, chunks=chunks, bps=bps)
    _wave(conn, "W3", abandoned=50, bps=800 * MBPS)
    got = nicbus.decide(conn, MAC, PCI, LINK)
    assert got["bus_banner"] == "SHOW"
    assert got["ceiling_mbps"] == 100.0, "the compared waves are W1 and W3 only"


def test_a_zero_rate_is_no_rate_to_compare(conn):
    _wave(conn, "W1", abandoned=0, bps=0)
    _wave(conn, "W2", abandoned=5, bps=100 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK) == {"bus_banner": "SHOW", "ceiling_mbps": None}


def test_a_rate_of_one_byte_per_second_is_a_rate(conn):
    _wave(conn, "W1", abandoned=0, bps=1)
    _wave(conn, "W2", abandoned=5, bps=100 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 1e-06


def test_the_first_wave_of_a_rate_starts_from_zero_losses_and_zero_chunks(conn):
    _wave(conn, "W1", abandoned=5, chunks=1000, bps=100 * MBPS)          # 0.005
    _wave(conn, "W2", abandoned=11, chunks=2000, bps=200 * MBPS)         # 0.0055: worse, so 100 is the ceiling
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] == 100.0


def test_equal_loss_ratios_at_two_rates_are_no_ceiling(conn):
    _wave(conn, "W1", abandoned=5, chunks=1000, bps=100 * MBPS)
    _wave(conn, "W2", abandoned=10, chunks=2000, bps=200 * MBPS)
    assert nicbus.decide(conn, MAC, PCI, LINK)["ceiling_mbps"] is None
