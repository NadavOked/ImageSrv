"""#2220 (פרוסה 2): מחשב בנייה שאין לו hello פעיל נחסם בחומת האש של רשת ההפצה (הכרעת נדב 01/12).

מחולל חומת האש: כלל החסימה (`@build_macs` ולא `@hello_macs`) יושב **לפני** קבלת המולטיקאסט של `known_macs`, ואינו נוגע ב-DHCP,
TFTP, /boot והסוכן (הדרך חזרה). `server/net/build_fw`: הקובץ והטעינה, בלי nft אמיתי.
"""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pytest

from server.net import build_fw
from test_nftables_rules import BASH, GEN, needs_bash

MAC = "aa:bb:cc:00:11:22"
BLOCK = "ether saddr @build_macs ether saddr != @hello_macs"


def gen(*args: str) -> list[str]:
    out = subprocess.run([BASH, str(GEN), *args], capture_output=True, text=True, encoding="utf-8",
                         stdin=subprocess.DEVNULL, check=True).stdout
    return [ln.strip() for ln in out.replace("\r\n", "\n").split("\n")]


def block_rules(lines: list[str]) -> list[int]:
    return [i for i, ln in enumerate(lines) if BLOCK in ln]


@needs_bash
def test_default_mode_blocks_a_build_machine_without_hello_before_the_known_macs_accept() -> None:
    lines = gen("--deploy-if", "eth-deploy", "--servers-if", "eth-srv")
    blocks = block_rules(lines)
    assert len(blocks) == 2 and lines[blocks[1]].endswith("drop") and "log prefix" in lines[blocks[0]]
    accept = next(i for i, ln in enumerate(lines) if "@known_macs accept" in ln)
    assert blocks[1] < accept, "the block must come before the accept, or a registered build machine is accepted first"


@needs_bash
def test_the_way_back_stays_open_the_block_never_touches_dhcp_tftp_boot_or_agent() -> None:
    lines = gen("--deploy-if", "eth-deploy", "--servers-if", "eth-srv")
    assert all("dport 7713-7714" in lines[i] for i in block_rules(lines))   # פורט-הפצה-מכוון
    for port in ("67", "69", "7711", "7712"):
        assert any(f"dport {port} accept" in ln and "@" not in ln for ln in lines)


@needs_bash
def test_per_nic_multicast_service_gets_the_same_block() -> None:
    lines = gen("--per-nic", "--service", "ens34:multicast,netboot")
    blocks = block_rules(lines)
    assert len(blocks) == 2
    assert blocks[1] < next(i for i, ln in enumerate(lines) if "@known_macs accept" in ln)


@needs_bash
def test_both_sets_are_declared_and_hello_macs_has_a_timeout() -> None:
    text = "\n".join(gen("--deploy-if", "eth-deploy", "--servers-if", "eth-srv"))
    assert "set build_macs {" in text
    hello = text[text.index("set hello_macs {"):]
    assert "flags timeout" in hello.split("}")[0]


def test_render_flushes_then_adds_each_mac() -> None:
    assert build_fw.render([MAC, "aa:bb:cc:00:11:23"]) == (
        "# ImageSrv -- build machines on the deploy NIC (Nadav 01/12, #2220).\n"
        "# Generated from the machines table: the next add/edit/delete rewrites it.\n"
        "flush set inet imagesrv build_macs\n"
        f"add element inet imagesrv build_macs {{ {MAC}, aa:bb:cc:00:11:23 }}\n")


def test_no_build_machine_is_a_valid_empty_set() -> None:
    assert "add element" not in build_fw.render([])


@pytest.mark.parametrize("bad", ["AA:BB:CC:00:11:22", "aa:bb:cc:00:11", MAC + " } ; flush ruleset"])
def test_a_non_canonical_mac_is_refused_and_nothing_is_written(tmp_path, bad) -> None:
    calls: list = []
    reason = build_fw.apply([bad], tmp_path / "b.nft", run=lambda *a, **k: calls.append(a))
    assert reason and calls == [] and not (tmp_path / "b.nft").exists()


def test_apply_writes_the_file_and_loads_it_with_nft(tmp_path) -> None:
    calls: list = []

    def run(argv, **kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 0, "", "")

    path = tmp_path / "nft.d" / "build-macs.nft"
    assert build_fw.apply([MAC], path, run=run) is None
    assert calls == [["nft", "-f", str(path)]] and MAC in path.read_text(encoding="utf-8")


def test_a_failing_nft_is_returned_as_a_reason_not_as_success(tmp_path) -> None:
    run = lambda argv, **kw: subprocess.CompletedProcess(argv, 1, "", "Error: No such file or directory")  # noqa: E731
    reason = build_fw.apply([MAC], tmp_path / "b.nft", run=run)
    assert reason and "rc=1" in reason and "build_macs" in reason


def test_nft_that_cannot_run_is_a_reason_and_never_raises(tmp_path) -> None:
    def run(argv, **kw):
        raise OSError("no nft")

    assert build_fw.apply([MAC], tmp_path / "b.nft", run=run)


def test_build_macs_are_only_the_machines_of_a_build_group() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("CREATE TABLE groups (id TEXT, role TEXT); CREATE TABLE machines (mac TEXT, group_id TEXT);"
                       "INSERT INTO groups VALUES ('g1','build'),('g2','classroom'),('g3','cloner');"
                       "INSERT INTO machines VALUES ('aa:bb:cc:00:11:23','g1'),('aa:bb:cc:00:11:22','g1'),"
                       "('aa:bb:cc:00:11:24','g2'),('aa:bb:cc:00:11:25','g3');")
    assert build_fw.build_macs(conn) == ["aa:bb:cc:00:11:22", "aa:bb:cc:00:11:23"]
