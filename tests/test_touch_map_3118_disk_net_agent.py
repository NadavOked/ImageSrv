"""#3118 (part of) -- disk and net touch points of the agent side, verified against main (08/12).

* B-DSK-60 (`agent/chunkcut.c`): an earlier cut's index that cannot be removed is said on stderr -- and the cut goes on, as before
  (the new index is renamed over it). ENOENT (a first cut) says nothing.
* B-DSK-56 (`agent/chunkcast.c`): a state file that cannot be OPENED is said (`could not be opened`); its failure to be written
  already was. The keeper thread ignores the return code, so the line is the only evidence.
* C-NET-03 (`installer/gui-bridge.sh`): the primary check says curl's exit code and how long the call took (`curl rc=N after N s`).
"""

from __future__ import annotations

import chunkcast_rig as C
import pytest

from native import requires_native
from test_chunkcast_2533 import cc, img   # noqa: F401  (fixtures: the chunk engine's binaries and a partclone image)
from test_chunkcut_2533 import STREAM, chunkcut, cut, needs_cut   # noqa: F401
from test_installer_gui_bridge import _machine, bridge


@needs_cut
def test_an_earlier_index_that_cannot_be_removed_is_said_not_silent(chunkcut, tmp_path):
    (tmp_path / "idx").mkdir()
    (tmp_path / "idx" / "keep").write_text("a folder where the index should be: unlink cannot remove it")
    _rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)
    assert "the earlier index" in err and "was not removed" in err, err


@needs_cut
def test_a_first_cut_has_no_earlier_index_and_says_nothing_about_it(chunkcut, tmp_path):
    rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)
    assert rc == 0, err
    assert "was not removed" not in err


@needs_cut
def test_the_summary_line_says_what_became_of_the_earlier_index(chunkcut, tmp_path):   # noqa: F811
    """#3124 (B-DSK-60): the unlink of an earlier cut's index is a value of the summary line, not only an error line when it fails."""
    rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)
    assert rc == 0, err
    assert err.splitlines()[-1].endswith("earlier index: none)"), err        # a first cut: there was nothing to remove
    rc, _out, err, _index = cut(chunkcut, STREAM, tmp_path)                  # the same index path again: the first cut's index is there
    assert rc == 0, err
    assert err.splitlines()[-1].endswith("earlier index: removed)"), err


@requires_native("gcc", "zstd", posix=True, why="chunkcast needs gcc, libzstd and zstd")
def test_a_state_file_that_cannot_be_opened_is_said(cc, img, tmp_path):   # noqa: F811
    disk = img.blank(tmp_path / "a.disk")
    state = tmp_path / "no-such-folder" / "state"             # its .tmp cannot be created: ENOENT on every write
    session, port = C.new_session(), C.free_port()
    run = C.recv(cc, img, [disk], f"127.0.0.1:{port}", session, state, tag=tmp_path / "recv")
    send = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp_path / "send")
    send.wait()
    run.wait()
    assert "could not be opened" in run.log(), run.log()


@pytest.mark.parametrize("curl_rc", ["7", "28"])
def test_the_primary_check_says_curls_exit_code_and_how_long_it_took(tmp_path, curl_rc):
    m = _machine(tmp_path)
    rc, out, err = bridge(m, "check-primary", {"primary_url": "192.168.68.250"}, FAKE_CURL_RC=curl_rc, FAKE_CURL_ERR="x")
    assert rc == 0 and out["ok"] == ["0"]                      # the answer to the screen is unchanged
    assert f"check-primary 192.168.68.250:7700 curl rc={curl_rc} after " in err and err.rstrip().endswith(" s"), err
    assert "after ? s" not in err                              # the clock was readable
