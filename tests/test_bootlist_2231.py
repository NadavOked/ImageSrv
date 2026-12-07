"""#2231 -- the whole Boot#### table in the hello, and the console's approval reaching the machine.

``bootlist.sh`` prints the hello fragment ``boot_entries`` (every entry, dead or not);
``bootclean.sh`` takes ``boot_clean`` from the hello answer, runs it once per id, and reports
``boot_clean_done``. Same fake ``efibootmgr`` (a file as NVRAM) and fake ``blkid`` as
``test_bootorphans_2231.py``. What is asserted is the table afterwards, not an exit code.
"""

from __future__ import annotations

import json

import pytest

from native import requires_native
from test_agent import AGENT, BASH, posix
from test_bootorphans_2231 import (
    DEAD2, ESP, MBR, OLD, PXE, UBUNTU, USB, WIN, Box as _OrphanBox,
)

pytestmark = requires_native(("bash", BASH))


class Box(_OrphanBox):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.script += (f'. {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/postdeploy/bootlist.sh; '
                        f'. {posix(AGENT)}/lib/postdeploy/bootclean.sh; ')

    def listing(self) -> dict:
        import subprocess
        out = subprocess.run(
            [BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + self.script + "bootlist_json"],
            capture_output=True, text=True, encoding="utf-8", cwd=str(AGENT.parent), stdin=subprocess.DEVNULL)
        assert out.returncode == 0, out.stderr
        assert out.stdout.startswith(',"boot_entries":'), out.stdout
        return json.loads("{" + out.stdout[1:] + "}")["boot_entries"]

    def ask(self, request_id: str, nums: list, *, again: bool = False) -> dict:
        """The hello answer carries the request; returns boot_clean_done as the next hello would."""
        answer = self.tmp / "answer.json"
        answer.write_text(json.dumps({"boot_clean": {"id": request_id, "nums": nums}}), encoding="utf-8")
        assert self.call(f"bootclean_take {posix(answer)!r}") == 0
        return self.done()

    def done(self) -> dict:
        import subprocess
        out = subprocess.run(
            [BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + self.script + "bootclean_json"],
            capture_output=True, text=True, encoding="utf-8", cwd=str(AGENT.parent), stdin=subprocess.DEVNULL)
        assert out.returncode == 0, out.stderr
        return json.loads("{" + out.stdout[1:] + "}")["boot_clean_done"]


# --- the listing: every entry, with a verdict only on positive evidence -------


def test_the_listing_has_every_entry_the_order_and_which_are_dead(tmp_path):
    box = Box(tmp_path, nvram=(WIN, PXE, UBUNTU, USB, MBR, DEAD2), order="0001,0000,0003,0004")
    got = box.listing()
    assert got["state"] == "ok" and got["order"] == ["0001", "0000", "0003", "0004"]
    by = {e["num"]: e for e in got["entries"]}
    assert list(by) == ["0000", "0001", "0003", "0005", "0006", "0004"]       # all of them, in the table's order
    assert by["0003"] == {"num": "0003", "label": "ubuntu", "active": True, "kind": "disk", "partuuid": OLD, "dead": True}
    assert by["0004"]["dead"] is True
    assert by["0000"]["dead"] is False and by["0000"]["partuuid"] == ESP        # the live Windows entry, capitals and all
    assert by["0001"]["kind"] == "network" and by["0001"]["dead"] is False and by["0001"]["partuuid"] is None
    assert by["0005"]["kind"] == "usb" and by["0006"]["kind"] == "disk_mbr"
    assert box.deletes() == []                                                  # read only


def test_a_partition_that_could_not_be_read_makes_every_verdict_null_not_alive_and_not_dead(tmp_path):
    box = Box(tmp_path, uuids=(f"sda1 {ESP}", "sdb1 ERR"))
    got = box.listing()
    assert got["state"] == "ok" and "PARTUUID" in got["reason"]
    assert [e["dead"] for e in got["entries"]] == [None, None, None]
    assert [e["num"] for e in got["entries"]] == ["0000", "0001", "0003"]       # the table is still shown


def test_a_failed_efibootmgr_lists_nothing_and_says_so(tmp_path):
    got = Box(tmp_path, env="FAKE_V=fail").listing()
    assert got["state"] == "unchecked" and "rc=2" in got["reason"] and "entries" not in got


def test_no_efivars_is_skipped_by_name_and_efibootmgr_is_not_called(tmp_path):
    box = Box(tmp_path, efivars=False)
    assert box.listing() == {"state": "skipped", "reason": "no_efivars"}
    assert box.calls() == []


def test_the_listing_is_kept_for_a_while_and_a_scan_or_a_clean_drops_it(tmp_path):
    box = Box(tmp_path)
    box.listing()
    n = len(box.calls())
    box.listing()
    assert len(box.calls()) == n                                                # the cache answered
    box.call("bootorphans_scan")
    assert not (box.run / "bootlist.cache").exists()
    n = len(box.calls())
    box.listing()
    assert len(box.calls()) > n                                                 # a hello after a scan reads the table again


def test_the_listing_does_not_touch_the_files_of_a_scan(tmp_path):
    box = Box(tmp_path)
    box.scan()
    before = (box.run / "bootorphans.list").read_text()
    box.listing()
    assert (box.run / "bootorphans.list").read_text() == before and before.startswith("0003|")


# --- the approval: once per id, and only what is dead right now -----------------


def test_an_approved_dead_entry_is_deleted_and_the_outcome_goes_back_in_the_hello(tmp_path):
    box = Box(tmp_path)
    done = box.ask("bc_1", ["0003"])
    assert done == {"id": "bc_1", "state": "cleaned", "deleted": ["0003"], "revived": [], "reason": ""}
    table = box.table()
    assert not any(l.startswith("Boot0003") for l in table)
    assert "BootOrder: 0001,0000" in table and WIN in table and PXE in table   # PXE still first, nothing else moved
    assert box.deletes() == ["-B -b 0003"]
    assert [e["num"] for e in box.listing()["entries"]] == ["0000", "0001"]     # the next hello shows the new table


def test_an_entry_that_came_back_to_life_is_not_deleted(tmp_path):
    # the console asked for 0003 and 0000; 0000 is Windows on a disk that IS here now
    box = Box(tmp_path)
    done = box.ask("bc_2", ["0003", "0000"])
    assert done["state"] == "partial" and done["deleted"] == ["0003"] and done["revived"] == ["0000"]
    assert any(l.startswith("Boot0000") for l in box.table())
    assert box.deletes() == ["-B -b 0003"]


def test_when_none_is_dead_any_more_nothing_is_deleted(tmp_path):
    box = Box(tmp_path, nvram=(WIN, PXE), order="0001,0000")
    done = box.ask("bc_3", ["0000", "0001"])
    assert done["state"] == "none" and done["deleted"] == [] and done["revived"] == ["0000", "0001"]
    assert box.deletes() == []


def test_the_disk_returning_between_the_request_and_the_run_keeps_the_entry(tmp_path):
    # the console saw 0003 dead; by the time the agent looks, a partition carries its PARTUUID
    box = Box(tmp_path, uuids=(f"sda1 {ESP}", f"sdb1 {OLD}"))
    done = box.ask("bc_4", ["0003"])
    assert done["state"] == "none" and done["revived"] == ["0003"] and box.deletes() == []


def test_a_request_is_run_once_per_id_even_if_every_hello_carries_it(tmp_path):
    box = Box(tmp_path, nvram=(WIN, PXE, UBUNTU, DEAD2), order="0001,0000,0003,0004")
    box.ask("bc_5", ["0003"])
    box.ask("bc_5", ["0004"])                                                   # same id again: ignored, even with other numbers
    assert box.deletes() == ["-B -b 0003"]
    assert any(l.startswith("Boot0004") for l in box.table())
    box.ask("bc_6", ["0004"])                                                   # a new id is a new approval
    assert box.deletes() == ["-B -b 0003", "-B -b 0004"]


def test_a_scan_that_could_not_look_refuses_instead_of_deleting_anyway(tmp_path):
    box = Box(tmp_path, uuids=(f"sda1 {ESP}", "sdb1 ERR"))
    done = box.ask("bc_7", ["0003"])
    assert done["state"] == "refused" and "not checked" in done["reason"]
    assert box.deletes() == [] and any(l.startswith("Boot0003") for l in box.table())


@pytest.mark.parametrize("bad", [["*"], ["0003", "../x"], ["3"], ["0003;touch x"], []])
def test_a_malformed_list_is_refused_and_nothing_runs(tmp_path, bad):
    box = Box(tmp_path)
    done = box.ask("bc_8", bad)
    assert done["state"] == "refused" and done["deleted"] == []
    assert box.deletes() == [] and not (box.tmp / "x").exists()


def test_a_failed_delete_is_failed_with_its_reason_and_the_table_is_still_there(tmp_path):
    box = Box(tmp_path, env="FAKE_B=fail")
    done = box.ask("bc_9", ["0003"])
    assert done["state"] == "failed" and "rc=5" in done["reason"] and done["deleted"] == []
    assert any(l.startswith("Boot0003") for l in box.table())


def test_an_answer_without_a_request_does_nothing(tmp_path):
    box = Box(tmp_path)
    answer = box.tmp / "a.json"
    answer.write_text(json.dumps({"known": True}), encoding="utf-8")
    assert box.call(f"bootclean_take {posix(answer)!r}") == 0
    assert box.calls() == [] and not (box.run / "bootclean.result.json").exists()


# --- the wiring: the real build_hello and the real main loop -------------------

from test_agent import fake_machine, sh                       # noqa: E402,F401 -- fixture
from test_captured_stdout import stub                          # noqa: E402


def _real_hello(machine, tmp_path, *, result: str | None = None) -> dict:
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    table = tmp_path / "table"
    table.write_text(f"BootOrder: 0001,0003\n{PXE}\n{UBUNTU}\n", newline="\n")
    if result is not None:
        (machine["run"] / "bootclean.result.json").write_text(result, newline="\n")
    out = sh(
        stub(stubs / "efibootmgr", f'cat {posix(table)}') + stub(stubs / "blkid", "exit 2")
        + f'export PATH="$(cd {posix(stubs)!r} && pwd):$PATH" SYSROOT={posix(machine["sysroot"])!r} '
        f'DEVROOT={posix(machine["dev"])!r} RUN_DIR={posix(machine["run"])!r} IFACE=eth0 IP=10.44.12.187 '
        f'LOG_FILE={posix(machine["run"] / "agent.log")!r}; '
        f'. {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/hw/sysinfo.sh; . {posix(AGENT)}/lib/hw/diskinfo.sh; '
        f'. {posix(AGENT)}/lib/postdeploy/bootorphans.sh; . {posix(AGENT)}/lib/postdeploy/bootlist.sh; '
        f'. {posix(AGENT)}/lib/postdeploy/bootclean.sh; build_hello')
    return json.loads(out)


def test_the_real_hello_carries_the_table(fake_machine, tmp_path):
    hello = _real_hello(fake_machine, tmp_path)
    got = hello["boot_entries"]
    assert got["state"] == "ok" and got["order"] == ["0001", "0003"]
    assert [e["num"] for e in got["entries"]] == ["0001", "0003"]
    assert [e["dead"] for e in got["entries"]] == [None, None]      # no PARTUUID could be read here: unknown, not "dead"
    assert "boot_clean_done" not in hello                            # nothing was asked


def test_the_real_hello_carries_the_last_outcome_until_the_next_request(fake_machine, tmp_path):
    result = '{"id":"bc_1","state":"cleaned","deleted":["0003"],"revived":[],"reason":""}\n'
    assert _real_hello(fake_machine, tmp_path, result=result)["boot_clean_done"]["id"] == "bc_1"


def test_the_main_loop_hands_the_answer_to_bootclean_and_loads_both_libs():
    text = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    read_answer = text[text.index("read_answer() {"):text.index("build_console_screen() {")]
    assert 'bootclean_take "$RESP"' in read_answer
    assert '. "$LIB_DIR/bootlist.sh"' in text and '. "$LIB_DIR/bootclean.sh"' in text
