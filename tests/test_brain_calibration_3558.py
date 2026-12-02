"""#3558: the SERVER_PRESSURE and NIC_DROPS thresholds, calibrated against the waves LabRoot recorded (shadow only).

Before: `DISK_PSI_FULL` 0.05 made 250 of 250 B58 verdicts SERVER_PRESSURE (median peak 0.42), and "above 0" made 172 of 287 B59 rows
NIC_DROPS (median 345 frames of about 12M, 0.01 per mille). Every number and its source is in `sendlimit.py` / `rxlimit.py` and in the
catalog (`T-B58-DISK-PSI-FULL`, `T-B58-DISK-UTIL`, `T-B59-NIC-DROPS-MIN`, source `estimate`).

**Negative control:** with the base `sendlimit.py`/`rxlimit.py`/`catalog.toml` the two ordinary-wave tests and the below-threshold test fail.
"""
from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from server.brain import rxlimit, sendlimit

REPO = Path(__file__).resolve().parent.parent
CATALOG = {i["id"]: i for i in tomllib.loads((REPO / "server/brain/catalog.toml").read_text(encoding="utf-8"))["item"]}
CALM = {"server_cpu": 0.05, "chunkcast_cpu": 0.11, "psi_cpu_some": 0.002, "psi_mem_some": 0.001, "psi_mem_full": 0.001,
        "disk_util": 0.67, "disk_psi_full": 0.1, "sent_mbps": 500.0}
LEDGER = {f"mac{i}": {"mbps": 220.0, "idle": False, "chunks": 100, "seconds": 400.0} for i in range(3)}


def _wave(**peaks):
    return {"peaks": {**CALM, **peaks}, "nic_tx_dropped": 0, "windows": 20, "windows_dropped": 0, "ledger": LEDGER, "passes": {}}


@pytest.mark.parametrize("item_id, module, name", [
    ("T-B58-DISK-PSI-FULL", sendlimit, "DISK_PSI_FULL"),
    ("T-B58-DISK-UTIL", sendlimit, "DISK_UTIL"),
    ("T-B59-NIC-DROPS-MIN", rxlimit, "NIC_DROPS_MIN"),
])
def test_the_catalog_holds_the_value_the_code_has_and_says_it_is_an_estimate(item_id, module, name):
    item = CATALOG.get(item_id)
    assert item is not None, f"{item_id} is not in the catalog"
    assert item["symbol"] == name and item["file"].endswith(f"{module.__name__.rsplit('.', 1)[-1]}.py")
    assert float(item["value"]) == float(getattr(module, name)), f"{name}: catalog {item['value']}, code {getattr(module, name)}"
    assert item["source"] == "estimate" and item["layer"] == "thresholds"


def test_an_ordinary_wave_with_a_busy_library_disk_is_not_server_pressure():
    # the median wave of 01/12: the disk waited 42% of the window -- the old 0.05 called it pressure
    verdict, reason, _ = sendlimit.diagnose(_wave(disk_psi_full=0.42))
    assert verdict == "NO_LIMIT_SEEN", reason


@pytest.mark.parametrize("psi, verdict", [(0.59, "NO_LIMIT_SEEN"), (0.60, "SERVER_PRESSURE")])
def test_the_disk_psi_threshold_is_the_knee(psi, verdict):
    assert sendlimit.diagnose(_wave(disk_psi_full=psi))[0] == verdict


def _nic(missed, no_buffer=0.0):
    return rxlimit.diagnose({"rcvbuf": 0, "inerrors": 0, "abandoned": 0, "rcvbuf_bytes": 33554432, "pass_word": "complete"},
                            {"cpu_busy_min_core": 40.0, "rx_missed": float(missed), "rx_no_buffer": float(no_buffer),
                             "disk_util_max": 30.0}, None, None)


def test_a_few_hundred_card_drops_in_a_wave_of_millions_of_frames_are_evidence_not_a_verdict():
    verdict, reason, evidence = _nic(missed=299)
    assert verdict != "NIC_DROPS" and "NIC_DROPS" not in reason, reason
    assert "rx_missed=299" in evidence, "below the threshold the count is still shown"
    assert f"nic_drops_min={rxlimit.NIC_DROPS_MIN}" in evidence


@pytest.mark.parametrize("missed, no_buffer", [(300, 0), (0, 300), (200, 100)])
def test_the_sum_at_the_threshold_is_nic_drops(missed, no_buffer):
    verdict, reason, _ = _nic(missed, no_buffer)
    assert verdict == "NIC_DROPS" and f"rx_missed={missed}" in reason
