"""#5001, the agent's half: a partition the server already keeps is read and compressed as always, but not sent.

`capture_resume_load` asks the server (by the task's own MAC and disk serial) what it keeps; `capture_sink` sends the
stream of such a file nowhere; `capture_resume_adopt` asks the server to take its own copy, and says no (1, with the
reason) unless the server answers `adopted: true`. An answer that did not come is not an adoption (principle 5).
`curl` is a shell function here that answers from a file and records the URL it was given.
"""

from __future__ import annotations

from pathlib import Path

import shutil

from native import requires_native
from test_agent import BASH, posix, sh
from agentlib import flat_lib

pytestmark = requires_native(("bash", BASH), ("jq", shutil.which("jq")))

LIB = flat_lib()
SHA = "a" * 64


def _run(tmp_path: Path, body: str, reply: str | None, rc: int = 0) -> str:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "reply.json").write_text(reply or "", encoding="utf-8")
    return sh(f'''export RUN_DIR={posix(run)!r} LOG_FILE={posix(run)}/log SERVER=http://s HTTP_TIMEOUT=5 TASK_TOKEN=t
log() {{ :; }}; . {posix(LIB)}/jsonq.sh; . {posix(LIB)}/capturesink.sh
curl() {{ _p=""; for a in "$@"; do case "$a" in http://*) echo "$a" >> {posix(run)}/urls;; esac; [ "$_p" != -T ] || cat "$a" > /dev/null; _p="$a"; done; cat {posix(tmp_path)}/reply.json; return {rc}; }}
{body}''')


def test_load_writes_what_the_server_keeps(tmp_path):
    _run(tmp_path, 'capture_resume_load tsk_1', f'{{"have": ["p1.esp.pcl.zst {SHA}"]}}')
    assert (tmp_path / "run" / "resume.have").read_text().strip() == f"p1.esp.pcl.zst {SHA}"
    assert "/api/v1/capture/tsk_1/resume" in (tmp_path / "run" / "urls").read_text()


def test_load_with_no_answer_means_nothing_is_kept(tmp_path):
    out = _run(tmp_path, 'capture_resume_load tsk_1; echo rc=$?; [ -e "$RUN_DIR/resume.have" ] && echo FILE; true', None, rc=22)
    assert "rc=0" in out and "FILE" not in out, "an older server or a cable: upload everything, as before"


def test_a_direct_send_never_asks(tmp_path):
    _run(tmp_path, 'CAPTURE_SINK=discard capture_resume_load tsk_1', f'{{"have": ["p1.esp.pcl.zst {SHA}"]}}')
    assert not (tmp_path / "run" / "urls").exists()


def test_the_sink_sends_nothing_for_a_kept_partition_and_everything_for_the_rest(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "resume.have").write_text(f"p1.esp.pcl.zst {SHA}\n", encoding="utf-8")
    out = _run(tmp_path, '''mkfifo "$RUN_DIR/f1"; printf data > "$RUN_DIR/f1" & capture_sink "$RUN_DIR/f1" tsk_1 p1.esp.pcl.zst; echo kept=$?
mkfifo "$RUN_DIR/f3"; printf data > "$RUN_DIR/f3" & capture_sink "$RUN_DIR/f3" tsk_1 p3.windows.pcl.zst; echo other=$?''', "{}")
    urls = (run / "urls").read_text().split()
    assert urls == ["http://s/api/v1/capture/tsk_1/files/p3.windows.pcl.zst"], urls   # only p3 reached curl
    assert "kept=0" in out and "other=0" in out


def test_adopt_says_yes_only_when_the_server_took_its_own_copy(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "resume.have").write_text(f"p1.esp.pcl.zst {SHA}\n", encoding="utf-8")
    out = _run(tmp_path, 'capture_resume_adopt tsk_1 p1.esp.pcl.zst ' + SHA + '; echo rc=$?', '{"adopted": true, "bytes": 5}')
    assert "rc=0" in out
    assert f"/resume/p1.esp.pcl.zst?sha256={SHA}" in (run / "urls").read_text()


def test_adopt_refused_by_the_server_fails_with_the_reason(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "resume.have").write_text(f"p1.esp.pcl.zst {SHA}\n", encoding="utf-8")
    out = _run(tmp_path, 'capture_resume_adopt tsk_1 p1.esp.pcl.zst ' + SHA + '; echo rc=$?; echo "$CAPTURE_RESUME_ERROR"',
               '{"adopted": false}')
    assert "rc=1" in out and "אינה זהה" in out


def test_adopt_with_no_answer_is_not_an_adoption(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "resume.have").write_text(f"p1.esp.pcl.zst {SHA}\n", encoding="utf-8")
    out = _run(tmp_path, 'capture_resume_adopt tsk_1 p1.esp.pcl.zst ' + SHA + '; echo rc=$?', None, rc=22)
    assert "rc=1" in out


def test_adopt_of_a_file_the_server_does_not_keep_is_a_plain_upload(tmp_path):
    run = tmp_path / "run"; run.mkdir()
    (run / "resume.have").write_text(f"p1.esp.pcl.zst {SHA}\n", encoding="utf-8")
    out = _run(tmp_path, 'capture_resume_adopt tsk_1 p3.windows.pcl.zst ' + SHA + '; echo rc=$?', None)
    assert "rc=0" in out and not (run / "urls").exists()


def test_capture_disk_calls_both_ends():
    root = Path(__file__).resolve().parents[1]
    text = (root / "agent/lib/capture/capture.sh").read_text(encoding="utf-8") + (root / "agent/lib/capture/capturepart.sh").read_text(encoding="utf-8")   # #2527
    assert 'capture_resume_load "$_task"' in text and 'capture_resume_adopt "$_task" "$_file" "$_sha"' in text
