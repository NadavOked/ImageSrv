"""#5304 -- negative control for `agent/lib/postdeploy/bootclean.sh`, `bootlist.sh` and `bootentry.sh`: the mutants that
survived `test_bootlist_2231.py` and `test_bootentry.py`, each killed here.

bootclean / bootlist
* `[ -s result.json ]` -> `-e`: an empty result file prints a broken `"boot_clean_done":` fragment
  -> `test_an_empty_result_file_adds_nothing_to_the_hello`
* a `MAC(` entry with no `IPv4(` is a network entry (`||` -> `&&` in the kind awk)
  -> `test_a_mac_entry_without_ipv4_is_a_network_entry`
* a failed `efibootmgr -v` that printed a table is "unchecked" (`&&` -> `||`)
  -> `test_a_failed_efibootmgr_that_printed_a_table_is_unchecked`
* the cache: an empty file is not a cache (`-s` -> `-e`; and `&&` -> `||`, which an empty fresh file also shows)
  -> `test_an_empty_cache_is_rebuilt`; an old full one is not a cache either -> `test_an_old_cache_is_rebuilt`
  (a guard: no mutant of the file needed it)

bootentry
* the ESP row is found by its type guid alone or by its role alone (`||` -> `&&`)
  -> `test_the_esp_row_is_found_by_its_guid_or_by_its_role`
* a PARTUUID with fewer than five groups is not read (`*-*-*-*-` -> `*-*-*-`)
  -> `test_a_partuuid_that_is_not_five_groups_is_refused`
* the entry number is upper-cased (`tr 'a-f' 'A-F'` removed): BootNext reads back in capitals
  -> `test_an_entry_numbered_with_a_letter_is_found_and_made_boot_next`
* an empty `error` file is not an error to carry (`-s` -> `-e`)
  -> `test_an_empty_error_file_is_not_carried_into_the_new_error`
"""

from __future__ import annotations

import os
import subprocess
import time

import pytest
import test_bootentry as be
import test_bootorphans_2231 as bo
from test_agent import AGENT, BASH
from test_bootlist_2231 import Box as ListBox
from test_bootorphans_2231 import PXE


def run(box, command: str) -> str:
    out = subprocess.run([BASH, "-c", 'export PATH="/usr/bin:$PATH"; ' + box.script + command],
                         capture_output=True, text=True, encoding="utf-8", cwd=str(AGENT.parent),
                         stdin=subprocess.DEVNULL, check=False)
    assert out.returncode == 0, out.stderr
    return out.stdout


# --- bootclean / bootlist ----------------------------------------------------------------

def test_an_empty_result_file_adds_nothing_to_the_hello(tmp_path):
    box = ListBox(tmp_path)
    (box.run / "bootclean.result.json").write_text("")
    assert run(box, "bootclean_json") == ""


def test_a_mac_entry_without_ipv4_is_a_network_entry(tmp_path):
    mac_only = "Boot0007* LAN\tPciRoot(0x0)/Pci(0x1,0x0)/MAC(b42e99071ac4,1)"
    got = ListBox(tmp_path, nvram=(PXE, mac_only), order="0001,0007").listing()
    assert {e["num"]: e["kind"] for e in got["entries"]} == {"0001": "network", "0007": "network"}


def test_a_failed_efibootmgr_that_printed_a_table_is_unchecked(tmp_path, monkeypatch):
    monkeypatch.setattr(bo, "EFIBOOTMGR", bo.EFIBOOTMGR.replace('-v) cat "$FAKE_NVRAM"; exit 0 ;;',
                                                               '-v) cat "$FAKE_NVRAM"; exit 3 ;;'))
    got = ListBox(tmp_path).listing()
    assert got["state"] == "unchecked" and "entries" not in got, got


def test_an_empty_cache_is_rebuilt(tmp_path):
    box = ListBox(tmp_path)
    (box.run / "bootlist.cache").write_text("")
    assert box.listing()["state"] == "ok"


def test_an_old_cache_is_rebuilt(tmp_path):
    box = ListBox(tmp_path)
    cache = box.run / "bootlist.cache"
    cache.write_text(',"boot_entries":{"state":"stale"}')
    three_hours_ago = time.time() - 3 * 3600
    os.utime(cache, (three_hours_ago, three_hours_ago))
    assert box.listing()["state"] == "ok"


# --- bootentry ---------------------------------------------------------------------------

@pytest.mark.parametrize("esp_row", [
    f"1|C12A7328-F81F-11D2-BA4B-00A0C93EC93B|other|vfat|2048|104857600|p1|y|false|{be.ESP_UUID.upper()}|",
    f"1|00000000-0000-0000-0000-000000000000|esp|vfat|2048|104857600|p1|y|false|{be.ESP_UUID.upper()}|",
], ids=["guid-only", "role-only"])
def test_the_esp_row_is_found_by_its_guid_or_by_its_role(tmp_path, esp_row):
    result = be.Box(tmp_path, plan=(esp_row, be.WIN)).ensure()
    assert result["state"] == "created", result


def test_a_partuuid_that_is_not_five_groups_is_refused(tmp_path):
    box = be.Box(tmp_path, env="FAKE_PARTUUID=3a7f1c2e-9b4d-4e6f-8a10")
    result = box.ensure()
    assert result["state"] == "failed" and "PARTUUID" in result["error"], result


def test_an_entry_numbered_with_a_letter_is_found_and_made_boot_next(tmp_path):
    win_a = be.WINDOWS_OWN.replace("Boot0000", "Boot000A")
    box = be.Box(tmp_path, nvram=(be.PXE, win_a))
    assert box.ensure() == {"state": "present", "entry": "000A"}
    assert "BootNext: 000A" in box.nvram_lines()


def test_an_empty_error_file_is_not_carried_into_the_new_error(tmp_path):
    box = be.Box(tmp_path, env="FAKE_CREATE=drop")
    (box.run / "targets/sda/error").write_text("")
    assert box.ensure()["state"] == "failed"
    assert box.target_error().startswith("רשומת האתחול (Boot####) לא נוצרה"), box.target_error()

