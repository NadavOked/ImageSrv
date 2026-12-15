"""#5156: negative control for agent/lib/capture/ -- each test here fails on a
value when its mutation (see the PR body) is applied to the production file.

hibernation.sh, buildcapture.sh, capturesink.sh, captureview.sh, directchunk.sh,
directserve.sh. Tools are shell stubs; what is asserted is the output, the exit
code, the calls and the files written, never "ran without an error".
"""
import pytest

from agentlib import TOUCH_FALLBACK
from test_agent import AGENT, posix, sh
from test_timeouts import make_stubs

CAPTURE = f"{posix(AGENT)}/lib/capture"
HIB = f". {CAPTURE}/hibernation.sh; "


# --- hibernation.sh ------------------------------------------------------------------

def test_a_missing_probe_tool_is_named_not_reported_as_a_probe_rc(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    out = sh(TOUCH_FALLBACK + HIB + f"PATH={posix(empty)!r}; "
             'capture_ntfs_hibernation_reason /dev/fake /mnt/x; echo "rc=$?"')
    assert "הכלי ntfs-3g.probe חסר" in out, out
    assert "rc=127" not in out and out.strip().endswith("rc=2"), out


@pytest.mark.parametrize("fs", ["BitLocker", "bitlocker"])
def test_a_partition_the_manifest_calls_bitlocker_is_encrypted_without_reading_it(tmp_path, fs):
    called = tmp_path / "dd.called"
    run = tmp_path / "run"
    run.mkdir()
    script = (
        make_stubs(tmp_path / "stubs", {"dd": f"#!/bin/sh\necho x > {posix(called)}\nexit 1\n"})
        + f'RUN_DIR={posix(run)!r}; LOG_FILE={posix(run / "agent.log")!r}; '
        + TOUCH_FALLBACK + HIB + f"bitlocker_state 1 {fs} /dev/fake"
    )
    assert sh(script).strip() == "encrypted"
    assert not called.exists()


# --- buildcapture.sh -----------------------------------------------------------------

def _build(tmp_path, body, code="200", resp="{}"):
    """buildcapture.sh with the console and the GUI as stubs: every post is
    recorded (path and body), the server answers `code` and `resp`."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "resp.json").write_text(resp, encoding="utf-8")
    pre = (
        f"RUN_DIR={posix(run)!r}; MAC=AA:BB; "
        'json_escape() { printf "%s" "$1"; }; '
        'json_get() { jq -r "$2" "$1"; }; '
        'log() { echo "$*" >> "$RUN_DIR/log"; }; '
        'gui_error() { printf "%s|%s\n" "$1" "$2" >> "$RUN_DIR/gui_error"; }; '
        'console_say() { printf "%s|%s\n" "$1" "$2" >> "$RUN_DIR/say"; }; '
        'console_post() { echo "$1" >> "$RUN_DIR/posts"; cp "$2" "$RUN_DIR/last_body"; '
        f'cp {posix(tmp_path / "resp.json")} "$3"; printf %s {code}; }}; '
    )
    out = sh(pre + f". {CAPTURE}/buildcapture.sh; " + body + '; echo "rc=$?"').strip()

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


def test_a_folder_with_no_name_is_not_posted(tmp_path):
    out, read = _build(tmp_path, 'build_new_folder ""')
    assert out == "rc=1"
    assert read("posts") == []


def test_a_refused_folder_stops_the_capture_and_shows_the_servers_words(tmp_path):
    out, read = _build(tmp_path, 'build_new_folder "קבוצה"', code="403",
                       resp='{"detail":"השם אסור"}')
    assert out == "rc=1"
    assert read("say") == ["403|Could not create the folder"]
    assert read("gui_error") == ["השם אסור|The folder was not created (http 403)"]


def test_a_created_folder_prints_its_name(tmp_path):
    out, read = _build(tmp_path, 'build_new_folder "קבוצה"')
    assert out == "קבוצה\nrc=0"
    assert read("posts") == ["folders"]


def test_a_refused_capture_says_so_on_the_console_and_the_screen(tmp_path):
    out, read = _build(tmp_path, 'build_capture_post n sda f d', code="409",
                       resp='{"detail":"הדיסק תפוס"}')
    assert out == "rc=1"
    assert read("say") == ["409|The capture was not created"]
    assert read("gui_error") == ["הדיסק תפוס|The capture was not created (http 409)"]


@pytest.mark.parametrize("resp", ['{}', '{"id":null}', '{"id":""}'])
def test_a_200_without_a_task_id_is_not_an_order(tmp_path, resp):
    out, read = _build(tmp_path, 'build_capture_post n sda f d', resp=resp)
    assert out == "rc=1"
    assert read("log") == ["capture order: 200 without an id"]


def test_an_ordered_capture_sends_the_whole_request_and_names_the_task(tmp_path):
    out, read = _build(tmp_path, 'build_capture_post n sda f d', resp='{"id":"t7"}')
    assert out == "rc=0"
    assert read("last_body") == ['{"mac":"AA:BB","name":"n","disk":"sda","folder":"f","description":"d"}']
    assert read("log") == ["capture ordered from the build machine: t7 folder=f name=n"]


@pytest.mark.parametrize("resp,screen", [
    ('{"detail":[{"msg":"x"}]}', "הבקשה נדחתה (http 422)"),     # a 422 list is not shown as JSON
    ('{"detail":"השם ארוך מדי"}', "השם ארוך מדי"),
    ('not json', "הבקשה נדחתה (http 422)"),
])
def test_the_refusal_line_is_the_servers_text_or_a_plain_refusal(tmp_path, resp, screen):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "r.json").write_text(resp, encoding="utf-8")
    out, read = _build(tmp_path, 'build_say_refusal 422 "$RUN_DIR/r.json" why')
    assert out == "rc=0"
    assert read("gui_error") == [f"{screen}|why (http 422)"]


# --- capturesink.sh ------------------------------------------------------------------

def _sink(tmp_path, body, pre=""):
    """capturesink.sh with every outside call a recorded shell function."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    stubs = (
        f"RUN_DIR={posix(run)!r}; LOG_FILE=$RUN_DIR/agent.log; SERVER=http://srv; HTTP_STALL_TIMEOUT=7; "
        'log() { echo "$*" >> "$RUN_DIR/log"; }; '
        '_http_arm() { :; }; _hf=; _http_say() { echo "say $*" >> "$RUN_DIR/calls"; }; '
        'curl() { echo "curl $*" >> "$RUN_DIR/calls"; return "${CURL_RC:-0}"; }; '
        'capture_lvm_abort() { echo "lvm_abort $*" >> "$RUN_DIR/calls"; }; '
        'target_set() { echo "target_set $*" >> "$RUN_DIR/calls"; }; '
    )
    out = sh(stubs + pre + f". {CAPTURE}/capturesink.sh; " + body + '; echo "rc=$?"').strip()

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


def test_a_failed_capture_with_a_failed_restore_says_both(tmp_path):
    pre = ('mkdir -p "$RUN_DIR/targets/sda"; echo "restore broke" > "$RUN_DIR/targets/sda/error"; '
           'shrink_restore_source() { return 1; }; ')
    out, read = _sink(tmp_path, '_capture_failed sda "read failed" source_ntfs', pre)
    assert out == "rc=0"
    assert read("calls") == ["lvm_abort sda", "target_set sda failed read failed | restore broke"]
    assert read("capture.reason") == ["source_ntfs"]
    assert read("state") == ["failed"]


def test_a_failed_capture_with_a_good_restore_keeps_its_own_reason(tmp_path):
    out, read = _sink(tmp_path, '_capture_failed sda "read failed"', 'shrink_restore_source() { return 0; }; ')
    assert read("calls") == ["lvm_abort sda", "target_set sda failed read failed"]
    assert read("capture.reason") == ["source_disk"]


def test_discard_reads_the_stream_through_the_head_keeper_and_uploads_nothing(tmp_path):
    pre = ('CAPTURE_SINK=discard; direct_head_keep() { echo "keep $1 $2" >> "$RUN_DIR/calls"; }; ')
    out, read = _sink(tmp_path, "capture_sink fifo t1 p1.zst", pre)
    assert out == "rc=0"
    assert read("calls") == ["keep fifo p1.zst"]


def test_discard_without_a_head_keeper_just_drains_the_stream(tmp_path):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "fifo").write_text("data", encoding="utf-8")
    out, read = _sink(tmp_path, 'CAPTURE_SINK=discard; capture_sink "$RUN_DIR/fifo" t1 p1.zst')
    assert out == "rc=0"
    assert read("calls") == []


def test_a_partition_the_server_already_holds_is_drained_not_uploaded(tmp_path):
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "resume.have").write_text("p1.zst abc\n", encoding="utf-8")
    (tmp_path / "run" / "fifo").write_text("data", encoding="utf-8")
    out, read = _sink(tmp_path, 'capture_sink "$RUN_DIR/fifo" t1 p1.zst; echo "---"; capture_sink "$RUN_DIR/fifo" t1 p2.zst')
    assert out.splitlines() == ["---", "rc=0"]
    calls = read("calls")
    assert [c.split(" -T ")[1] for c in calls if c.startswith("curl")] == [
        f"{posix(tmp_path / 'run')}/fifo http://srv/api/v1/capture/t1/files/p2.zst"]


def test_the_upload_returns_the_curl_exit_code_and_reports_it(tmp_path):
    out, read = _sink(tmp_path, "capture_sink fifo t1 p1.zst", "CURL_RC=22; ")
    assert out == "rc=22"
    assert read("calls")[-1] == "say B-NET-19 22"


def _index_files(tmp_path, xxh, b3):
    (tmp_path / "idx").write_text("index", encoding="utf-8")
    (tmp_path / "idx.xxh64").write_text(xxh + "\n", encoding="utf-8")
    (tmp_path / "idx.b3").write_text("b3list", encoding="utf-8")
    return (f'cd {posix(tmp_path)}; chunkcast() {{ cat > /dev/null; printf %s {b3}; }}; ')


H16 = "0123456789abcdef"
H64 = "ab" * 32


@pytest.mark.parametrize("xxh,b3,want", [
    (H16, H64, f',"index_xxh64":"{H16}","chunk_b3":"{H64}"'),
    (H16, H64[:-1], f',"index_xxh64":"{H16}"'),          # 63 digits: not said
    (H16[:-1], H64, ""),                                 # 15 digits: not a hash
    (H16 + "0", H64, ""),                                # 17 digits
    ("0123456789abcdeg", H64, ""),                       # not hex
])
def test_the_index_hashes_are_said_only_when_they_are_whole(tmp_path, xxh, b3, want):
    pre = _index_files(tmp_path, xxh, b3)
    out, _ = _sink(tmp_path, "capture_index_json idx", pre)
    assert out == f"{want}rc=0"


def _preflight(tmp_path, reply, sink="upload"):
    (tmp_path / "run").mkdir(exist_ok=True)
    (tmp_path / "parts").write_text("1|GUID|u|2048|1000\n", encoding="utf-8")
    pre = (
        f"CAPTURE_SINK={sink}; "
        'partition_node() { echo "/dev/$1$2"; }; capture_fs_of() { echo ext4; }; '
        '_partition_role() { echo data; }; partclone_for_fs() { echo partclone.extfs; }; '
        '_used_bytes() { echo 4096; }; cd_used() { :; }; '
        'json_get() { jq -r "$2" "$1"; }; '
        f'http_post_json() {{ echo "post $1" >> "$RUN_DIR/calls"; cat {posix(tmp_path / "reply")}; }}; '
    )
    (tmp_path / "reply").write_text(reply, encoding="utf-8")
    return pre


@pytest.mark.parametrize("reply,rc,error", [
    ('{"status":"ok","reason":"room"}', 0, "לא נבדק: מקום פנוי בשרת — בדיקת הקליטה לא התקבלה"),
    ('{"status":"ok"}', 1, "לא נבדק: מקום פנוי בשרת — בדיקת הקליטה לא התקבלה"),     # no reason: not a verdict
    ('{"status":"refused","reason":"full"}', 1, "full"),
    ('{"status":"unchecked","reason":"nobody knows"}', 1, "nobody knows"),
    ('{"status":"weird","reason":"x"}', 1, "לא נבדק: מקום פנוי בשרת — בדיקת הקליטה לא התקבלה"),
])
def test_the_space_verdict_needs_a_status_and_a_reason(tmp_path, reply, rc, error):
    pre = _preflight(tmp_path, reply)
    out, read = _sink(tmp_path, 'capture_space_preflight t1 sda "$PWD/parts" 512; _r=$?; echo "$CAPTURE_SPACE_ERROR"; echo "r=$_r"',
                      pre + f"cd {posix(tmp_path)}; ")
    assert out.splitlines()[:2] == [error, f"r={rc}"]


def test_a_warning_is_kept_logged_and_set_on_the_target_and_the_capture_goes_on(tmp_path):
    pre = _preflight(tmp_path, '{"status":"warning","reason":"tight"}')
    out, read = _sink(tmp_path, 'capture_space_preflight t1 sda "$PWD/parts" 512; _r=$?; echo "$CAPTURE_SPACE_WARNING"; echo "r=$_r"',
                      pre + f"cd {posix(tmp_path)}; ")
    assert out.splitlines()[:2] == ["tight", "r=0"]
    assert read("log") == ["tight"]
    assert "target_set sda waiting tight" in read("calls")


def test_the_space_question_is_not_asked_when_nothing_is_uploaded(tmp_path):
    pre = _preflight(tmp_path, '{"status":"refused","reason":"full"}', sink="discard")
    out, read = _sink(tmp_path, 'capture_space_preflight t1 sda "$PWD/parts" 512', pre + f"cd {posix(tmp_path)}; ")
    assert out == "rc=0"
    assert read("calls") == []


# --- captureview.sh ------------------------------------------------------------------

def _view(tmp_path, body, pre="", post=""):
    run = tmp_path / "run"
    (run / "targets" / "sda").mkdir(parents=True, exist_ok=True)
    stubs = (
        f"RUN_DIR={posix(run)!r}; DEVROOT={posix(tmp_path / 'dev')!r}; "
        'LC_NTFS_UNHIB=U; LC_NTFS_UNHIB_LOGFILE=L; '
        'log() { echo "$*" >> "$RUN_DIR/log"; }; '
        'capture_bitlocker_note() { return 0; }; '
        'ntfs_state() { echo "${NTFS_STATE:-clean}"; }; '
    )
    out = sh(stubs + pre + f". {CAPTURE}/captureview.sh; " + post + body + '; echo "rc=$?"').rstrip(chr(10))

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


@pytest.mark.parametrize("state,gate_rc,reason,want", [
    ("hibernated", "1", "", ("0", "שערי המקור לא רצו (capturegate.sh) — לא נקלט", "source_ntfs", ["2"])),   # hibernation alone goes on to a view
    ("hibernated", "2", "", ("1", "שערי המקור לא רצו (capturegate.sh) — לא נקלט", "source_disk", [])),
    ("hibernated", "0", "refused", ("1", "refused", "source_disk", [])),
    ("hibernated", "0", "", ("0", "", "source_disk", [])),
    ("dirty", "1", "x", ("1", "x", "source_ntfs", [])),               # dirty is a refusal, never a view
    ("clean", "1", "x", ("1", "x", "source_ntfs", [])),
    ("unchecked:no tool", "1", "", ("1", "מחיצה 2: לא הצלחנו לבדוק אם Windows בה כובה עד הסוף (no tool)", "source_disk", [])),
])
def test_only_a_positive_hibernation_goes_on_to_a_view(tmp_path, state, gate_rc, reason, want):
    out, read = _view(tmp_path, f'NTFS_STATE="{state}"; capture_ntfs_gate sda 2 /dev/n {gate_rc} "{reason}"; _r=$?; '
                      'echo "$CAPTURE_NTFS_ERROR"; echo "$CAPTURE_NTFS_CODE"; echo "r=$_r"')
    lines = out.splitlines()[:-1]
    assert (lines[-1], chr(10).join(lines[:-2]), lines[-2], read("capture.unhib")) == (f"r={want[0]}", want[1], want[2], want[3])


def _prepare(tmp_path, *, shrink_rc="0", unhib="2\n", src_unhib=False):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "capture.unhib").write_text(unhib, encoding="utf-8")
    if src_unhib:
        (run / "src_unhib").write_text("unhibernated\n", encoding="utf-8")
    (run / "shrink.plan").write_text("old plan\n", encoding="utf-8")
    pre = f'shrink_before_capture() {{ echo "shrink $*" >> "$RUN_DIR/calls"; return {shrink_rc}; }}; '
    post = 'capture_snap() { echo "snap $*" >> "$RUN_DIR/calls"; return 7; }; '   # after the file: it defines its own
    return _view(tmp_path, 'capture_prepare_views sda parts nodes', pre, post)


def test_views_are_prepared_after_the_shrink_and_the_snap_result_is_the_result(tmp_path):
    out, read = _prepare(tmp_path)
    assert out == "rc=7"
    assert read("calls") == ["shrink sda parts nodes", "snap sda parts"]
    assert read("shrink.plan") == []                       # emptied: full-size views


def test_a_failed_shrink_prepares_no_view(tmp_path):
    out, read = _prepare(tmp_path, shrink_rc="3")
    assert out == "rc=1"
    assert read("calls") == ["shrink sda parts nodes"]


@pytest.mark.parametrize("kwargs", [{"unhib": ""}, {"src_unhib": True}])
def test_nothing_hibernated_or_a_view_already_made_prepares_nothing(tmp_path, kwargs):
    out, read = _prepare(tmp_path, **kwargs)
    assert out == "rc=0"
    assert read("calls") == ["shrink sda parts nodes"]
    assert read("shrink.plan") == ["old plan"]


def _snap(tmp_path, *, plan="", lc_rc="0", write_unhib=True, node_ok=True):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "dev" / "mapper").mkdir(parents=True, exist_ok=True)
    (tmp_path / "dev" / "mapper" / "lc-src-2").write_text("", encoding="utf-8")
    (run / "capture.unhib").write_text("2\n", encoding="utf-8")
    (run / "shrink.plan").write_text(plan, encoding="utf-8")
    (tmp_path / "parts").write_text("1|G1|u1|34|100\n2|G2|u2|2048|1000\n", encoding="utf-8")
    pre = (
        'lc_snap_shrink() { cp "$LC_SNAP_RUN/shrink.plan" "$RUN_DIR/seen.plan"; echo "-- snapped" >> "$LC_SNAP_RUN/parts.txt"; '
        + ('echo unhibernated > "$LC_SNAP_RUN/src_unhib"; ' if write_unhib else "")
        + 'mkdir -p "$LC_SNAP_RUN/snap"; '
        + ('echo "$DEVROOT/mapper/lc-src-2" > "$LC_SNAP_RUN/snap/2.node"; ' if node_ok else "")
        + f'LC_ERROR=boom; LC_SNAP_WHY=why; return {lc_rc}; }}; _snap_valid() {{ return 0; }}; '
    )
    out, read = _view(tmp_path, f'capture_snap sda {posix(tmp_path / "parts")}; _r=$?; echo "$SHRINK_ERROR"; echo "r=$_r"', pre)
    return out.splitlines()[:-1], read, tmp_path / "parts"


def test_a_hibernated_partition_is_planned_at_its_full_size(tmp_path):
    out, read, parts = _snap(tmp_path)
    assert out == ["", "r=0"]
    assert read("seen.plan") == ["2|G2|u2|2048|1000|512000|512000"]       # 1000 sectors of 512
    assert read("src_unhib") == ["unhibernated"]
    assert parts.read_text(encoding="utf-8").splitlines()[-1] == "-- snapped"


def test_a_partition_already_in_the_shrink_plan_keeps_its_planned_line(tmp_path):
    out, read, _ = _snap(tmp_path, plan="2|G2|u2|2048|1000|256000|512000\n")
    assert out == ["", "r=0"]
    assert read("seen.plan") == ["2|G2|u2|2048|1000|256000|512000"]


def test_a_failed_snap_says_the_snaps_own_error(tmp_path):
    out, read, _ = _snap(tmp_path, lc_rc="1", write_unhib=False)
    assert out == ["boom", "r=1"]


def test_a_snap_that_left_no_unhibernation_flag_is_not_taken(tmp_path):
    out, read, _ = _snap(tmp_path, write_unhib=False, node_ok=False)
    assert out == ["לא הצלחנו לרשום שההשהיה בוטלה בעותק — המקור לא נכתב", "r=1"]
    assert read("src_unhib") == []


def test_the_unhibernation_note_is_worded_by_how_the_drop_ended_and_said_once(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    out, read = _view(tmp_path, 'echo unhibernated > "$RUN_DIR/src_unhib"; capture_unhib_note sda; capture_unhib_note sda; '
                      'echo unhibernated_logfile > "$RUN_DIR/src_unhib"; capture_unhib_note sda')
    assert out == "rc=0"
    assert read("targets/sda/error") == ["U · L"]
    assert read("log") == ["WARNING: sda: done, orange -- U", "WARNING: sda: done, orange -- L"]


def test_no_unhibernation_means_no_note_and_no_json(tmp_path):
    out, read = _view(tmp_path, 'capture_unhib_note sda; echo "[$(capture_unhib_json)]"; '
                      'echo unhibernated_logfile > "$RUN_DIR/src_unhib"; echo "[$(capture_unhib_json)]"')
    assert out.splitlines() == ["[]", '[,"src_unhib":"unhibernated_logfile"]', "rc=0"]
    assert read("targets/sda/error") == []


def test_inconsistent_ntfs_partitions_are_named_in_the_target_note_once(tmp_path):
    out, read = _view(tmp_path, 'capture_ntfs_note sda; printf "2\\n3\\n" > "$RUN_DIR/shrink.dirty"; '
                      'capture_ntfs_note sda; capture_ntfs_note sda')
    assert out == "rc=0"
    assert read("targets/sda/error") == [
        "מחיצה 2, 3: NTFS לא נסגר כראוי (לא עקבי) — לא כווץ; Windows יריץ chkdsk באתחול הראשון"]
    assert len(read("log")) == 1


# --- directserve.sh ------------------------------------------------------------------

def _serve(tmp_path, body, pre="", server="http://10.1.2.3", resp=None, plan=None):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "resp.json").write_text(
        resp or '{"task":{"direct":{"chunk":{"serve_ports":{"1":7001,"2":7002},"serve_token":"tok"}}}}', encoding="utf-8")
    (run / "direct.plan").write_text(plan or "1|g|r|ntfs|s|1000|f1|x\n2|g|r|ext4|s|2000|f2|x\n", encoding="utf-8")
    stubs = (
        f"RUN_DIR={posix(run)!r}; LOG_FILE=$RUN_DIR/agent.log; SERVER={server}; CAPTURE_LEVEL=3; "
        f"RESP={posix(tmp_path / 'resp.json')}; WAIT_STREAM_STALL_S=2; WAIT_TIMED_OUT=124; "
        'log() { echo "$*" >> "$RUN_DIR/log"; }; json_get() { jq -r "$2" "$1"; }; '
        'lc_src_node() { echo "/dev/$1$2"; }; _direct_chunk_beat() { sleep 30; }; '
    )
    out = sh(stubs + pre + f". {CAPTURE}/directserve.sh; " + body + '; echo "rc=$?"').rstrip(chr(10))

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


SERVE_STUB = 'chunkcast() { echo "$*" >> "$RUN_DIR/served"; }; '


def test_a_frame_server_is_started_per_partition_on_the_servers_port(tmp_path):
    run = tmp_path / "run"
    (run).mkdir()
    (run / "idx.1").write_text("1 2 partclone 4\n", encoding="utf-8")
    out, read = _serve(tmp_path, "direct_serve_start sda; wait", SERVE_STUB)
    assert out == "rc=0"
    tok = f"{posix(run)}/dserve.token"
    assert sorted(read("served")) == [
        f"serve --listen 0.0.0.0:7001 --token-file {tok} --allow 10.1.2.3 --index {posix(run)}/idx.1 "
        f"--device /dev/sda1 --head {posix(run)}/idx.1.head --level 3",
        f"serve --listen 0.0.0.0:7002 --token-file {tok} --allow 10.1.2.3 --index {posix(run)}/idx.2 "
        "--device /dev/sda2 --level 3",
    ]
    assert len(read("dserve.pids")) == 2
    assert read("dserve.token") == ["tok"]


def test_a_server_that_is_not_a_number_is_not_an_allow_list_entry(tmp_path):
    out, read = _serve(tmp_path, "direct_serve_start sda; wait", SERVE_STUB, server="http://srv.example",
                       plan="1|g|r|ntfs|s|1000|f1|x\n")
    assert out == "rc=0"
    assert "--allow" not in read("served")[0]


def test_a_partition_without_a_file_or_with_port_zero_gets_no_frame_server(tmp_path):
    resp = '{"task":{"direct":{"chunk":{"serve_ports":{"1":7001,"2":0,"3":7003},"serve_token":"tok"}}}}'
    plan = "1|g|r|ntfs|s|1000||x\n2|g|r|ext4|s|2000|f2|x\n3|g|r|ext4|s|3000|f3|x\n"
    out, read = _serve(tmp_path, "direct_serve_start sda; wait", SERVE_STUB, resp=resp, plan=plan)
    assert out == "rc=0"
    assert [c.split()[2] for c in read("served")] == ["0.0.0.0:7003"]
    assert read("log") == ["direct: the server named no port for partition 2 -- its single chunks are not served over HTTP"]


@pytest.mark.parametrize("resp,why", [
    ('{"task":{"direct":{"chunk":{"serve_token":"tok"}}}}', "direct: the server named no frame-server ports -- single chunks are not served over HTTP"),
    ('{"task":{"direct":{"chunk":{"serve_ports":{"1":7001}}}}}', "direct: the server sent no token for the frame servers -- single chunks are not served over HTTP"),
])
def test_no_ports_or_no_token_means_no_frame_server_and_it_is_said(tmp_path, resp, why):
    out, read = _serve(tmp_path, "direct_serve_start sda; wait", SERVE_STUB, resp=resp)
    assert out == "rc=0"
    assert read("served") == []
    assert read("log") == [why]


def test_a_frame_server_that_ignores_sigterm_is_killed_and_it_is_said(tmp_path):
    pre = ('mkdir -p "$RUN_DIR"; sh -c \'trap "" TERM; sleep 60\' & _stubborn=$!; echo "$_stubborn" > "$RUN_DIR/dserve.pids"; sleep 0.5; ')
    poll = ('direct_serve_stop; for _i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do '
            'kill -0 "$_stubborn" 2>/dev/null || break; sleep 0.3; done; '   # a killed child is a zombie until it is reaped
            'kill -0 "$_stubborn" 2>/dev/null && { echo alive; kill -9 "$_stubborn"; } || echo gone')
    out, read = _serve(tmp_path, poll, pre)
    assert out.splitlines() == ["gone", "rc=0"]
    assert read("log")[0].startswith("direct: a frame server (pid ") and read("log")[0].endswith(" did not stop at SIGTERM -- killed")
    assert read("dserve.pids") == []


def _targeted(tmp_path, chunkcast_body, *, idx="1 2 other 4\n", head=False, stall=2):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    if idx is not None:
        (run / "idx.2").write_text(idx, encoding="utf-8")
    if head:
        (run / "idx.2.head").write_text("head", encoding="utf-8")
    pre = (f'chunkcast() {{ echo "$*" >> "$RUN_DIR/served"; {chunkcast_body}; }}; WAIT_STREAM_STALL_S={stall}; '
           '_dp_w="$RUN_DIR/w"; _dp_pass=1; _dp_seq=5; _dp_to=T; _dp_key=K; _dp_kbps=100; _dp_wkbps=50; _dp_list=L; ')
    return _serve(tmp_path, "direct_chunk_targeted t1 2 /dev/sda2", pre)


def test_a_repair_without_the_index_reads_nothing_and_says_so(tmp_path):
    out, read = _targeted(tmp_path, "exit 0", idx=None)
    assert out == "rc=1"
    assert read("served") == []
    assert read("log") == ["partition 2: read 1's index or head frame is not here -- the repair reads the whole partition"]


def test_a_partclone_index_without_its_head_frame_is_not_enough(tmp_path):
    out, read = _targeted(tmp_path, "exit 0", idx="1 2 partclone 4\n")
    assert out == "rc=1"
    assert read("served") == []


def test_a_repair_that_said_done_went_out_with_the_head_frame(tmp_path):
    out, read = _targeted(tmp_path, 'echo "done 4"', idx="1 2 partclone 4\n", head=True)
    assert out == "rc=0"
    run = posix(tmp_path / "run")
    assert read("served") == [
        f"send --device /dev/sda2 --head {run}/idx.2.head --level 3 --to T --session K --part 2 --pass 1 "
        f"--index {run}/idx.2 --kbps 100 --write-kbps 50 --chunks-file L"]


def test_exit_zero_without_a_done_line_is_not_a_sent_repair(tmp_path):
    out, read = _targeted(tmp_path, "echo sent 1")
    assert out == "rc=1"
    assert read("log")[-1] == "partition 2: the targeted repair did not go out (chunkcast rc=0) -- reading the whole partition instead"


def test_a_repair_that_goes_quiet_is_stopped_at_the_stall_ceiling(tmp_path):
    out, read = _targeted(tmp_path, "sleep 8; echo done 1", stall=2)
    assert out == "rc=1"
    assert read("log")[-1].startswith("partition 2: the targeted repair did not go out (chunkcast rc=143)")


def test_a_repair_that_ignores_sigterm_is_killed_outright(tmp_path):
    out, read = _targeted(tmp_path, 'trap "" TERM; echo $$ > "$RUN_DIR/stubborn.pid"; sleep 40', stall=1)
    try:
        assert out == "rc=1"
        assert read("log")[-1].startswith("partition 2: the targeted repair did not go out (chunkcast rc=137)"), read("log")
    finally:
        pid = (read("stubborn.pid") or [""])[0]
        if pid:
            sh(f"kill -9 {pid} 2>/dev/null; true")


# --- directchunk.sh ------------------------------------------------------------------

def _dc(tmp_path, body, pre="", post="", resp="{}"):
    """directchunk.sh with the server, the hello and the failure report as stubs."""
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (tmp_path / "resp.json").write_text(resp, encoding="utf-8")
    stubs = (
        f"RUN_DIR={posix(run)!r}; LOG_FILE=$RUN_DIR/agent.log; SERVER=http://s; RESP={posix(tmp_path / 'resp.json')}; "
        'log() { echo "$*" >> "$RUN_DIR/log"; }; json_get() { jq -r "$2" "$1"; }; '
        '_direct_failed() { echo "failed $*" >> "$RUN_DIR/calls"; }; send_hello() { return 0; }; '
    )
    out = sh(stubs + pre + f". {CAPTURE}/directchunk.sh; " + post + body + '; echo "rc=$?"').rstrip(chr(10))

    def read(name):
        path = run / name
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    return out, read


PUT_STUB = '_direct_put() { echo "put $1 $2 $3" >> "$RUN_DIR/calls"; return "${PUT_RC:-0}"; }; '
RUN = "$RUN_DIR"


def _offer(tmp_path, *, engine="chunk", task="t1", plan="1|g|r|ntfs|s|100|f1|sha\n", idx=None, head_bytes=16):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    for name, text in (idx or {"1": "1 2 other 4\n"}).items():
        (run / f"idx.{name}").write_text(text, encoding="utf-8")
    (run / "dhead.f2").write_bytes(b"h" * head_bytes)
    (tmp_path / "plan.txt").write_text(plan, encoding="utf-8")
    plan_stub = f'manifest_plan() {{ cat {posix(tmp_path / "plan.txt")}; }}; '
    resp = f'{{"task":{{"id":"{task}","direct":{{"engine":"{engine}"}}}}}}'
    return _dc(tmp_path, "direct_chunk_offer t1 sda manifest.json",
               plan_stub, PUT_STUB, resp=resp), run


def test_a_task_the_server_did_not_give_to_the_chunk_engine_is_refused_by_name(tmp_path):
    (out, read), _ = _offer(tmp_path, engine="udp")
    assert out == "rc=1"
    assert read("calls") == ["failed sda השרת לא הציע את מנוע החתיכות להפצה הישירה -- לא נשלח דבר"]


def test_a_task_that_is_not_ours_offers_nothing_and_is_not_a_failure(tmp_path):
    (out, read), _ = _offer(tmp_path, task="other")
    assert out == "rc=0"
    assert read("calls") == []


def test_every_index_and_blake3_list_goes_to_the_server(tmp_path):
    (out, read), run = _offer(tmp_path)
    assert out == "rc=0"
    base = f"{posix(run)}/idx.1"
    assert read("calls") == [f"put http://s/api/v1/direct/t1/index/1 {base} text/plain",
                             f"put http://s/api/v1/direct/t1/b3/1 {base}.b3 application/octet-stream"]


def test_a_partclone_partition_sends_its_head_frame_and_keeps_a_copy(tmp_path):
    (out, read), run = _offer(tmp_path, plan="2|g|r|ext4|s|100|f2|sha\n", idx={"2": "1 2 partclone 4 5 8\n"})
    assert out == "rc=0"
    assert read("calls")[-1] == f"put http://s/api/v1/direct/t1/head/2 {posix(run)}/dhead.put application/octet-stream"
    assert (run / "idx.2.head").read_bytes() == b"h" * 8                  # the first 8 bytes of the kept stream
    assert not list(run.glob("dhead.*"))


@pytest.mark.parametrize("hz,kept", [("0", 16), ("x", 16), ("8", 4)])
def test_a_head_frame_that_was_not_kept_whole_fails_the_offer_by_name(tmp_path, hz, kept):
    (out, read), run = _offer(tmp_path, plan="2|g|r|ext4|s|100|f2|sha\n", idx={"2": f"1 2 partclone 4 5 {hz}\n"},
                              head_bytes=kept)
    shown = "0" if hz in ("0", "x") else hz
    assert out == "rc=1"
    assert read("calls")[-1].startswith(f"failed sda מחיצה 2: מפת המחיצה ({shown} בתים)")
    assert not any(c.startswith("put http://s/api/v1/direct/t1/head") for c in read("calls"))


def _beat(tmp_path, tell_rc, told, *, rounds=2):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    post = (f'_direct_chunk_tell() {{ echo tell >> "$RUN_DIR/calls"; echo {told!r} > "$RUN_DIR/dchunk.beat.told"; '
            f'[ "$(wc -l < "$RUN_DIR/calls")" -lt {rounds} ] || : > "$RUN_DIR/ended"; return {tell_rc}; }}; '
            'DIRECT_CHUNK_BEAT_S=0; ')
    return _dc(tmp_path, '_direct_chunk_beat t1 5 "$RUN_DIR/ended"', post=post)


@pytest.mark.parametrize("tell_rc,told,aborted", [
    (0, '{"stale":true}', True),       # the server no longer waits for the pass
    (22, '{}', True),                  # the server answered and refused
    (7, '{"stale":false}', False),     # the server did not answer at all: the pass goes on
    (0, '{"ok":true}', False),
])
def test_the_beat_stops_the_read_only_when_the_server_no_longer_waits(tmp_path, tell_rc, told, aborted):
    out, read = _beat(tmp_path, tell_rc, told)
    assert out == "rc=0"
    assert (len(read("dchunk.abort") or ["x"]) > 0 and (tmp_path / "run" / "dchunk.abort").exists()) == aborted
    assert len(read("calls")) == (1 if aborted else 2)               # an aborted beat tells once; the others until the pass ended


def _order(tmp_path, order, plan="1|g|r|ntfs|s|100|f1|sha\n", pass_stubs=""):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "o.json").write_text(order, encoding="utf-8")
    return _dc(tmp_path, f'direct_chunk_pass t1 sda 1 ntfs sha "$RUN_DIR/o.json"; echo "why=$DCHUNK_WHY"', pass_stubs)


@pytest.mark.parametrize("field", ["seq", "pass", "kbps", "write_kbps", "port"])
@pytest.mark.parametrize("bad", ["0", "", "x"])
def test_an_order_with_a_zero_or_unreadable_number_is_refused_before_anything_runs(tmp_path, field, bad):
    order = {"seq": 3, "pass": 1, "key": "K", "group": "g", "port": 9, "kbps": 10, "write_kbps": 5}
    order[field] = bad
    import json
    out, read = _order(tmp_path, json.dumps(order))
    assert out.splitlines() == ["why=ההזמנה מהשרת אינה קריאה", "rc=0"]


def test_a_repair_the_server_stopped_waiting_for_does_not_fall_back_to_the_whole_partition(tmp_path):
    pre = ('curl() { printf "1\\n"; }; lc_src_node() { echo /dev/n; }; partclone_for_fs() { echo pc; }; '
           'capture_pcl_flags() { :; }; mkfifo() { return 0; }; '
           'direct_chunk_targeted() { : > "$RUN_DIR/dchunk.abort"; return 1; }; ')
    order = '{"seq":3,"pass":2,"key":"K","group":"g","port":9,"kbps":10,"write_kbps":5,"chunks":true}'
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "o.json").write_text(order, encoding="utf-8")
    out, read = _dc(tmp_path, 'direct_chunk_pass t1 sda 1 ntfs sha "$RUN_DIR/o.json"; _r=$?; echo "why=$DCHUNK_WHY"; echo "r=$_r"',
                    pre, 'HTTP_TIMEOUT=1; HTTP_RETRIES=0; ')
    assert out.splitlines()[:2] == ["why=השרת כבר אינו מחכה למעבר הזה — הגל נסגר", "r=1"]
    assert not (run / "dchunk.abort").exists()


def _do_order(tmp_path, plan):
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    (run / "dchunk.order").write_text('{"seq":4,"part":1}', encoding="utf-8")
    (run / "direct.plan").write_text(plan, encoding="utf-8")
    post = ('direct_chunk_pass() { echo "pass $*" >> "$RUN_DIR/calls"; return "${PASS_RC:-0}"; }; '
            '_direct_chunk_tell() { echo "tell $*" >> "$RUN_DIR/calls"; return 0; }; ')
    return _dc(tmp_path, "_direct_chunk_order t1 sda", post=post)


def test_an_order_names_a_partition_that_has_a_file_in_the_manifest(tmp_path):
    out, read = _do_order(tmp_path, "1|g|r|ntfs|s|100||sha\n")
    assert out == "rc=1"
    assert read("calls") == [
        "tell t1 4 failed 1 ההזמנה מהשרת נוקבת במחיצה שאינה במניפסט",
        "failed sda מחיצה 1: ההזמנה מהשרת נוקבת במחיצה שאינה במניפסט"]


def test_an_order_that_went_out_is_told_done_with_the_partitions_own_values(tmp_path):
    out, read = _do_order(tmp_path, "1|g|r|ntfs|s|100|f1|sha1\n")
    assert out == "rc=0"
    assert read("calls") == [f"pass t1 sda 1 ntfs sha1 {posix(tmp_path / 'run')}/dchunk.order", "tell t1 4 done 0 "]


def _loop(tmp_path, hellos, *, miss_max=3):
    """`hellos`: one entry per send_hello call -- a response (dict) or None for 'no answer'."""
    import json
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    tokens = []
    for n, hello in enumerate(hellos):
        if hello is None:
            tokens.append("fail")
        else:
            (tmp_path / f"hello{n}.json").write_text(json.dumps({"task": hello}), encoding="utf-8")
            tokens.append(str(n))
    post = (
        f'_direct_miss_max() {{ echo {miss_max}; }}; DIRECT_POLL_S=0; HELLOS="{" ".join(tokens)}"; _hn=0; '
        'send_hello() { _hn=$((_hn + 1)); set -- $HELLOS; _t=${!_hn}; [ -n "$_t" ] || exit 99; '
        f'[ "$_t" != fail ] || return 1; cp {posix(tmp_path)}/hello$_t.json "$RESP"; }}; '
        '_direct_chunk_order() { echo "order $_cr_seq" >> "$RUN_DIR/calls"; return 0; }; '
    )
    return _dc(tmp_path, "_direct_chunk_loop t1 sda; echo \"loop=$?\"", post=post)


RUNNING = {"id": "t1", "direct": {"session_state": "running", "chunk": {}}}


def _with(**chunk):
    return {"id": "t1", "direct": {"session_state": "running", "chunk": chunk}}


def test_a_hello_that_answers_for_another_task_ends_the_send_by_name(tmp_path):
    out, read = _loop(tmp_path, [{"id": "other"}])
    assert out.splitlines() == ["loop=1", "rc=0"]
    assert read("calls") == ["failed sda השרת סגר את משימת ההפצה הישירה באמצע"]


@pytest.mark.parametrize("chunk,why", [({"error": "boom"}, "boom"), ({}, "הגל נסגר")])
def test_a_round_that_closed_before_the_server_said_done_is_a_failure_with_its_reason(tmp_path, chunk, why):
    out, read = _loop(tmp_path, [{"id": "t1", "direct": {"session_state": "closed", "chunk": chunk}}])
    assert out.splitlines() == ["loop=1", "rc=0"]
    assert read("calls") == [f"failed sda השרת עצר את ההפצה הישירה: {why}"]


def test_a_round_that_closed_after_the_server_said_done_is_a_success(tmp_path):
    hello = {"id": "t1", "direct": {"session_state": "closed", "chunk": {"done": True}}}
    out, read = _loop(tmp_path, [hello])
    assert out.splitlines() == ["loop=0", "rc=0"]
    assert read("log") == ["direct chunk: the server says every partition is whole -- single chunks are served until the round closes",
                           "direct chunk send complete: the round closed"]


def test_an_order_is_carried_out_once_and_only_when_it_is_newer(tmp_path):
    out, read = _loop(tmp_path, [_with(order={"seq": 0}), _with(order={"seq": 2}), _with(order={"seq": 2}),
                                 _with(order={"seq": 1}), {"id": "other"}])
    assert out.splitlines() == ["loop=1", "rc=0"]
    assert read("calls") == ["order 2", "failed sda השרת סגר את משימת ההפצה הישירה באמצע"]


def test_the_loop_gives_up_after_the_ceiling_of_unanswered_hellos(tmp_path):
    out, read = _loop(tmp_path, [None, None, None])
    assert out.splitlines() == ["loop=1", "rc=0"]
    assert read("calls") == ["failed sda השרת לא ענה באמצע ההפצה הישירה"]


def test_an_answered_hello_resets_the_count_of_missed_ones(tmp_path):
    out, read = _loop(tmp_path, [None, None, RUNNING, None, None, {"id": "other"}])
    assert out.splitlines() == ["loop=1", "rc=0"]
    assert read("calls") == ["failed sda השרת סגר את משימת ההפצה הישירה באמצע"]
