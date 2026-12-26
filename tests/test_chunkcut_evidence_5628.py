"""#5628 (side finding of #3124): an earlier cut's evidence files (`<index>.xxh64`, `<index>.b3`) that cannot be removed are said,
by name and with the error, as the earlier index already is -- principle 5: a failed removal is not silence."""

from __future__ import annotations

import pytest
from test_chunkcut_2533 import STREAM, chunkcut, cut, needs_cut  # noqa: F401


@needs_cut
@pytest.mark.parametrize("suffix", [".xxh64", ".b3"])
def test_an_earlier_evidence_file_that_cannot_be_removed_is_said_with_its_name(chunkcut, tmp_path, suffix):   # noqa: F811
    held = tmp_path / ("idx" + suffix)
    held.mkdir()
    (held / "keep").write_text("a folder where the evidence file should be: unlink cannot remove it")
    _rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)
    assert f"the earlier evidence file {held} was not removed" in err, err
    other = ".b3" if suffix == ".xxh64" else ".xxh64"
    assert "idx" + other not in err.split("the earlier evidence file")[-1].split("\n")[0], err   # only the one that stayed is named


@needs_cut
def test_evidence_files_that_were_removed_or_never_there_say_nothing(chunkcut, tmp_path):   # noqa: F811
    rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)                  # a first cut: nothing to remove
    assert rc == 0 and "evidence file" not in err, err
    rc, _out, err, index = cut(chunkcut, STREAM, tmp_path)                   # the same path again: all three are there and go
    assert rc == 0 and "evidence file" not in err, err
    assert index.with_name("idx.xxh64").exists() and index.with_name("idx.b3").exists()   # and the new cut wrote its own
