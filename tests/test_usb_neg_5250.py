"""#5250: a survivor of the negative control of #5151.

`server/usbstick/knowledge.py` `smart_version`: the zero byte between the two tables.
(`usbsurvey.sh` `_sv_ids`, the NGUID line, is in test_usb_survey_neg_5250.py: it needs bash.)
"""

from __future__ import annotations

import hashlib

import pytest

from server.usbstick import knowledge


def test_the_version_is_the_hash_of_both_tables_with_a_zero_byte_between_them():
    assert knowledge.smart_version(b"smart-table", b"hw-table") == \
        hashlib.sha256(b"smart-table\0hw-table").hexdigest()[:12]


@pytest.mark.parametrize("a,b", [((b"ab", b"c"), (b"a", b"bc")), ((b"", b"abc"), (b"abc", b"")),
                                 ((b"smart", b"hw"), (b"hw", b"smart"))])
def test_two_pairs_of_tables_that_concatenate_alike_are_two_versions(a, b):
    """Without the separator the version names the bytes and not the two files: moving a byte
    from one table to the other would leave the stick believing it holds the current tables."""
    assert knowledge.smart_version(*a) != knowledge.smart_version(*b)
