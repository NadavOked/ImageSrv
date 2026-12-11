"""#2038 -- the export reads a chunk wave, not only the udpcast one.

LabRoot 06/12 (`lab/metal-0612/runs/2038`): the tool exited 0 over 100 waves and `sent_gb`, `stream_mb_s` and `loss_blocks` were
empty in all of them. The tool read `stream["sent_bytes"]`, `["stream_bps"]` and `["loss_blocks"]`, the keys of the old sender;
the chunk engine writes `stream["chunk"]` (`chunk_rate.sample_of`: `stream_zbytes`, `sent_bps`, `lost_chunks`, `chunks`), and
nothing in the CSV said which engine a row came from. The `stream` below is the one LabRoot wrote for `ses_28423487` (numbers
kept, the machine and the drive named as the database names them -- and the export must not carry either).
"""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

from test_export_measurements_2038 import MAC, SERIAL, make_db

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("export_measurements_chunk_under_test", REPO / "tools" / "export-measurements.py")
em = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(em)

CHUNK_STREAM = {"chunk": {
    "asked_bps": 476_000_000, "sent_bps": 461_947_977, "achieved_bps": 411_937_983, "loss_permille": 108.25892857142857,
    "lost_chunks": 194, "chunks": 1792, "first_pass_s": 130.17, "bytes": 7_516_192_768, "cloners": 1,
    "stream_zbytes": 7_516_389_888, "drives": {MAC: {SERIAL: 6_702_673_572}},
    "goodput": {MAC: {"bps": 411_937_984, "drives": 1}}, "ended": "send_done"}}


def _export(tmp_path, stream):
    path = make_db(tmp_path / "imagesrv.db")
    import sqlite3
    conn = sqlite3.connect(path)
    conn.execute("UPDATE wave_rates SET stream = ?", (json.dumps(stream),))
    conn.commit()
    conn.close()
    out = tmp_path / "m.csv"
    assert em.main(["--db", str(path), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    return list(csv.DictReader(out.open(encoding="utf-8"))), text


def test_a_chunk_wave_fills_volume_rate_and_loss_and_says_which_engine(tmp_path):
    [row], text = _export(tmp_path, CHUNK_STREAM)
    assert row["engine"] == "chunk"
    assert row["sent_gb"] == "7.52"                      # stream_zbytes: what the sender put on the wire in the first passes
    assert row["stream_mb_s"] == "57.7"                  # sent_bps is bits per second; the column is megabytes
    assert (row["chunks"], row["lost_chunks"]) == ("1792", "194")
    assert row["loss_blocks"] == ""                      # a chunk is not a block of the old sender: not "0", not the same column
    assert row["ended"] == "send_done"
    assert MAC not in text and SERIAL not in text         # `chunk.drives` names both; the export reads neither


def test_the_old_sender_keeps_its_columns_and_is_named(tmp_path):
    [row], _ = _export(tmp_path, {"sent_bytes": 19_500_000_000, "loss_blocks": 3, "stream_bps": 70_200_000, "ended": "send_done"})
    assert row["engine"] == "udpcast"
    assert (row["sent_gb"], row["stream_mb_s"], row["loss_blocks"]) == ("19.5", "70.2", "3")
    assert (row["chunks"], row["lost_chunks"]) == ("", "")


def test_a_wave_with_nothing_recorded_has_no_engine_and_empty_numbers(tmp_path):
    [row], _ = _export(tmp_path, {})
    assert row["engine"] == "" and (row["sent_gb"], row["stream_mb_s"], row["chunks"], row["lost_chunks"]) == ("", "", "", "")


def test_a_chunk_count_that_is_not_a_count_is_not_exported(tmp_path):
    bad = {"chunk": {**CHUNK_STREAM["chunk"], "lost_chunks": -4, "chunks": True, "sent_bps": "fast", "stream_zbytes": None}}
    [row], _ = _export(tmp_path, bad)
    assert row["engine"] == "chunk"
    assert (row["lost_chunks"], row["chunks"], row["stream_mb_s"], row["sent_gb"]) == ("", "", "", "")


def test_a_chunk_wave_fills_the_drawer_rate_and_the_packet_loss_without_the_drive_memory(tmp_path):
    """LabRoot 06/12: `drive_mb_s_*` was empty in 87 of 100 waves (no `drive_rates` row). The drawer's take of the first passes
    is in the stream itself: `chunk.drives` over `first_pass_s`. Two drawers on one machine, one on another."""
    stream = {"chunk": {**CHUNK_STREAM["chunk"], "first_pass_s": 100.0, "packets": 9000, "lost_packets": 12,
                        "drives": {MAC: {SERIAL: 4_000_000_000, SERIAL + "2": 6_000_000_000}, "02:00:00:00:00:99": {"S3": 5_000_000_000}}}}
    [row], text = _export(tmp_path, stream)
    assert (row["first_pass_s"], row["packets"], row["lost_packets"]) == ("100.0", "9000", "12")
    assert (row["drawer_pass_mb_s_min"], row["drawer_pass_mb_s_median"], row["drawer_pass_mb_s_max"]) == ("40.0", "50.0", "60.0")
    assert MAC not in text and SERIAL not in text and "S3" not in text


def test_a_wave_without_a_measured_first_pass_has_empty_drawer_rates_not_zero(tmp_path):
    [row], _ = _export(tmp_path, {"chunk": {**CHUNK_STREAM["chunk"], "first_pass_s": None}})
    assert (row["drawer_pass_mb_s_min"], row["drawer_pass_mb_s_median"], row["drawer_pass_mb_s_max"], row["first_pass_s"]) == ("", "", "", "")
    other = tmp_path / "b"
    other.mkdir()
    [row], _ = _export(other, {"chunk": {**CHUNK_STREAM["chunk"], "drives": "x", "packets": -1}})
    assert (row["drawer_pass_mb_s_median"], row["packets"], row["lost_packets"]) == ("", "", "")
