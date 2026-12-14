"""#5303 -- negative control for `agent/lib/postdeploy/bootcadb.sh`: the mutants that survived
`test_bootcadb.py` and `test_dbupdate_86.py`, each killed here. The db is built as the real one is: the 4-byte
attributes, then signature lists (16-byte type guid, list size, header size, signature size, the signatures).

* an empty list (size exactly 28) is refused (`-ge 28` -> `-gt`, `data -le end` -> `-lt`)
  -> `test_an_empty_list_is_skipped_and_the_next_one_is_read`
* a list with a signature size of 16 or less passes (`&&` -> `||`, or the failure turned into success)
  -> `test_a_list_whose_signature_size_is_too_small_is_not_read`
* a header bigger than its list passes (`return 1` -> `return 0` after the `-le` check)
  -> `test_a_header_bigger_than_its_list_is_not_read`
* an efivars folder with no SecureBoot variable is named as such (`||` -> `&&`)
  -> `test_efivars_without_a_secure_boot_variable_says_so`

Equivalent, and NOT tested: `[ "$#" -eq 4 ] || return 1` in `_bc_u32` -> `return 0` (a partial read gives
the missing bytes as 0, and every field read that way fails the next bound check anyway), and `wc -c ... || return 1`
-> `return 0` (an empty size is refused by the `case` on the next line).
"""

from __future__ import annotations

import struct

import pytest
from test_bootcadb import X509_GUID, efi_signature_list, run_preflight

CA = "Microsoft UEFI CA 2023"
OTHER_GUID = bytes([0x11]) * 16


def esl(guid: bytes, size: int, head: int, sig: int, body: bytes = b"") -> bytes:
    return guid + struct.pack("<III", size, head, sig) + body


def test_an_empty_list_is_skipped_and_the_next_one_is_read(tmp_path):
    db = b"\x07\0\0\0" + esl(X509_GUID, 28, 0, 17) + efi_signature_list(CA)[4:]
    rc, result = run_preflight(tmp_path, sb=1, db=db)
    assert rc == 0 and result["state"] == "ok" and CA in result["reason"], result


@pytest.mark.parametrize("after", [b"", efi_signature_list(CA)[4:]], ids=["alone", "then-the-ca"])
def test_a_list_whose_signature_size_is_too_small_is_not_read(tmp_path, after):
    rc, result = run_preflight(tmp_path, sb=1, db=b"\0\0\0" + esl(OTHER_GUID, 28, 0, 16) + after)
    assert rc == 0 and result["state"] == "unchecked" and "לפענח" in result["reason"], result


def test_a_header_bigger_than_its_list_is_not_read(tmp_path):
    rc, result = run_preflight(tmp_path, sb=1, db=b"\x07\0\0\0" + esl(X509_GUID, 28, 8, 17))
    assert rc == 0 and result["state"] == "unchecked" and "לפענח" in result["reason"], result


def test_efivars_without_a_secure_boot_variable_says_so(tmp_path):
    rc, result = run_preflight(tmp_path, sb=None, db=efi_signature_list(CA))
    assert rc == 0 and result["state"] == "unchecked" and "efivars" in result["reason"], result
