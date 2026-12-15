"""#5142: a number of the chunk index with more than 4300 digits is refused by name (`IndexProblem`), not with the
`ValueError` of Python's string-to-int limit, which no caller of `parse_index` catches.

The build machine uploads the index (`LiveStore.put_index`); a field of 4301 digits used to leave it through
`int()` as a `ValueError`, i.e. a 500 where the answer is "not a format-2 chunk index". The limit is on the input
itself, so it holds whatever the process says about `sys.set_int_max_str_digits`.
"""

from __future__ import annotations

import sys

import pytest

from server.library import chunkformat as cf
from server.rounds import directchunk

IMAGE = "live_0123abcd"
BIG = "9" * 4301


def index_text(*, head=None, offset="0", length="100", file_z="100") -> str:
    """A one-chunk raw index (a raw partition has no head), with one field replaceable."""
    fields = {"head_bytes": "0", "head_zbytes": "0", "data_bytes": str(cf.CHUNK_BYTES), "chunks": "1", "file_zbytes": file_z}
    fields.update(head or {})
    top = (f"{cf.INDEX_MAGIC} {cf.IMAGE_FORMAT} raw {cf.CHUNK_BYTES} {fields['head_bytes']} {fields['head_zbytes']} -"
           f" {fields['data_bytes']} {fields['chunks']} {fields['file_zbytes']}\n")
    return top + f"{offset} {length} 0123456789abcdef\n"


# (what the message must name, the text with that field 4301 digits long)
CASES = {
    "head_bytes": index_text(head={"head_bytes": BIG}),
    "head_zbytes": index_text(head={"head_zbytes": BIG}),
    "data_bytes": index_text(head={"data_bytes": BIG}),
    "chunks": index_text(head={"chunks": BIG}),
    "file_zbytes": index_text(head={"file_zbytes": BIG}),
    "chunk 0 offset": index_text(offset=BIG),
    "chunk 0 length": index_text(length=BIG),
}


def test_the_plain_index_these_cases_are_built_from_is_accepted():
    index = cf.parse_index(index_text())
    assert (index.chunks, index.file_zbytes, index.rows[0][1]) == (1, 100, 100)


@pytest.mark.parametrize("what", list(CASES))
def test_a_field_of_4301_digits_is_an_index_problem_that_names_the_field(what):
    with pytest.raises(cf.IndexProblem) as err:
        cf.parse_index(CASES[what])
    assert what in str(err.value) and "4301 digits" in str(err.value)
    assert BIG not in str(err.value)


@pytest.mark.parametrize("what", list(CASES))
def test_the_upload_of_such_an_index_is_refused_in_words_and_stores_nothing(tmp_path, what):
    store = directchunk.LiveStore(tmp_path)
    got = store.put_index(IMAGE, 0, CASES[what].encode("ascii"))
    assert got is not None and got.startswith("partition 0: not a format-2 chunk index (")
    assert what in got and BIG not in got
    assert not store.part_path(IMAGE, 0).exists() and store.index(IMAGE, 0) is None


def test_the_limit_is_the_inputs_and_not_a_setting_of_the_process():
    before = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)       # no limit in the process: the index must still refuse
    try:
        with pytest.raises(cf.IndexProblem):
            cf.parse_index(CASES["chunk 0 offset"])
    finally:
        sys.set_int_max_str_digits(before)


def test_the_limit_is_twenty_digits_so_every_number_of_a_real_index_still_passes():
    assert cf.MAX_NUMBER_DIGITS == 20
    assert cf._number("9" * 20, "x") == int("9" * 20)
    with pytest.raises(cf.IndexProblem):
        cf._number("9" * 21, "x")
    assert cf._number("0", "x") == 0
    assert cf.parse_index(index_text(length=str(10**12), file_z=str(10**12))).file_zbytes == 10**12   # a terabyte of frames


def test_what_was_refused_before_is_still_refused_the_same_way():
    for bad in ("01", "-1", "1.5", "١٢", "", " 1"):
        with pytest.raises(cf.IndexProblem, match="plain decimal"):
            cf._number(bad, "x")
