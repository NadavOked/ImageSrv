"""#5451 (child of #5173) -- streamid.sh: `session_stream`, the check that the manifest a restore is verified against is the session's own image's, by id, before the first byte.

The real function and the real `json_get` (jq) run in bash on temp manifests: the id is equal -> 0 and nothing said; anything else -> 1 with STREAM_REFUSAL naming both ids and
saying nothing was written. STREAM_REFUSAL is reset at every call.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"


def _check(tmp_path: Path, session_id: str, manifest: str | None, pre: str = "") -> tuple[int, str]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    m = tmp_path / "manifest.json"
    if manifest is not None:
        m.write_text(manifest, encoding="utf-8", newline="\n")
    script = (f". {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/streamid.sh; {pre} session_stream {session_id!r} {posix(m)!r} /dev/null; "
              "echo \"rc=$?\"; printf '%s' \"$STREAM_REFUSAL\"")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    head, _, refusal = proc.stdout.partition("\n")
    return int(head.removeprefix("rc=")), refusal


def test_the_manifest_of_the_sessions_own_image_is_accepted_and_says_nothing(tmp_path):
    assert _check(tmp_path, "img-7", '{"id":"img-7","partitions":[]}') == (0, "")


def test_another_images_manifest_is_refused_naming_both_ids(tmp_path):
    rc, why = _check(tmp_path, "img-7", '{"id":"img-8"}')
    assert rc == 1
    assert why == "restore: manifest is not of the session's image (img-8, not img-7) -- nothing was written"


@pytest.mark.parametrize("manifest", ['{"name":"x"}', "{}", "not json", '{"id":null}', "[]"])
def test_a_manifest_without_a_readable_id_is_refused_as_null(tmp_path, manifest):
    rc, why = _check(tmp_path, "img-7", manifest)
    assert rc == 1 and why == "restore: manifest is not of the session's image (null, not img-7) -- nothing was written"


def test_an_empty_manifest_file_is_refused(tmp_path):
    assert _check(tmp_path, "img-7", "")[0] == 1


def test_a_missing_manifest_file_is_refused(tmp_path):
    rc, why = _check(tmp_path, "img-7", None)
    assert rc == 1 and "(null, not img-7)" in why


def test_an_id_that_differs_only_by_case_or_by_a_suffix_is_refused(tmp_path):
    assert _check(tmp_path / "a", "img-7", '{"id":"IMG-7"}')[0] == 1
    assert _check(tmp_path / "b", "img-7", '{"id":"img-7 "}')[0] == 1
    assert _check(tmp_path / "c", "img-7", '{"id":"img-77"}')[0] == 1


def test_an_empty_session_id_never_matches_a_manifest_with_an_id(tmp_path):
    rc, why = _check(tmp_path, "", '{"id":"img-7"}')
    assert rc == 1 and why == "restore: manifest is not of the session's image (img-7, not ) -- nothing was written"


def test_a_numeric_id_is_compared_as_text(tmp_path):
    assert _check(tmp_path, "42", '{"id":42}') == (0, "")


def test_an_earlier_refusal_is_forgotten_by_a_good_call(tmp_path):
    rc, why = _check(tmp_path, "img-7", '{"id":"img-7"}', pre='STREAM_REFUSAL="old";')
    assert (rc, why) == (0, "")


def test_nothing_else_is_printed(tmp_path):
    m = tmp_path / "manifest.json"
    m.write_text('{"id":"a"}', encoding="utf-8")
    script = f". {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/streamid.sh; session_stream b {posix(m)} /dev/null"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert (proc.stdout, proc.stderr, proc.returncode) == ("", "", 1)
