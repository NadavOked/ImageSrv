"""#5453 (child of #5173) -- hello.sh: `clock_from_server` (#1447) and `hello_post`, the one place the agent's hello is sent and its outcome recorded.

Real functions in bash with the real `json_get` (jq). `curl` is a function that writes the `-o` file from `FAKE_BODY`, prints `FAKE_CODE` (the `-w` output) and returns `FAKE_RC`; `date` is a function
(`date +%s` is `FAKE_NOW`; `date -s` is recorded and returns `FAKE_SETRC`); `log`, `die_local`, `tls_clock_note` record. Everything else is a temp dir.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"


class Hello:
    def __init__(self, tmp_path: Path):
        self.t = tmp_path
        self.run_dir = tmp_path / "run"
        self.run_dir.mkdir(parents=True)
        self.out = tmp_path / "resp.json"
        self.req = tmp_path / "req.json"
        self.req.write_text('{"a":1}', encoding="utf-8")

    def sh(self, body: str, *, now: str = "1000", code: str = "200", rc: str = "0", resp: str | None = '{"now": 1000}', setrc: str = "0", pre: str = "", before: str = "") -> tuple[str, int]:
        t = posix(self.t)
        script = (
            f"RUN_DIR={posix(self.run_dir)!r}; LOG_FILE={t}/agent.log; HTTP_TIMEOUT=7; HTTP_RETRIES=3; TLS_NAME=srv.example; "
            f"{before} FAKE_NOW={now!r}; FAKE_CODE={code!r}; FAKE_RC={rc!r}; FAKE_SETRC={setrc!r}; "
            f"log() {{ printf '%s\\n' \"$*\" >> {t}/log; }}; die_local() {{ printf '%s\\n' \"$*\" >> {t}/die; exit 97; }}; tls_clock_note() {{ printf ' [clock-note]'; }}; "
            f"date() {{ if [ \"$1\" = -s ]; then echo \"$2\" >> {t}/date-s; return \"$FAKE_SETRC\"; fi; echo \"$FAKE_NOW\"; }}; "
            "curl() { echo \"$*\" > " + t + "/curl-args; while [ $# -gt 0 ]; do [ \"$1\" = -o ] && { shift; _o=$1; }; shift; done; "
            + ("printf '%s' " + repr(resp) + ' > "$_o"; ' if resp is not None else "")
            + 'printf "%s" "$FAKE_CODE"; return "$FAKE_RC"; }; '
            f". {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/core/hello.sh; {pre} {body}; echo \"|rc=$?\""
        )
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        return proc.stdout.rpartition("|rc=")[0], int(proc.stdout.rpartition("|rc=")[2] or proc.returncode)

    def log(self) -> list[str]:
        f = self.t / "log"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def file(self, name: str) -> str | None:
        f = self.t / name
        return f.read_text(encoding="utf-8") if f.exists() else None

    def state(self) -> str | None:
        f = self.run_dir / "hello.state"
        return f.read_text(encoding="utf-8") if f.exists() else None

    def clock_ok(self) -> bool:
        return (self.run_dir / "clock.ok").exists()


def _reply(h: Hello, text: str) -> str:
    p = h.t / "reply.json"
    p.write_text(text, encoding="utf-8")
    return posix(p)


# --- clock_from_server --------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("server", ["1000", "1001", "1002", "999", "998"])
def test_a_clock_within_the_slack_is_left_alone_and_marked_ok(tmp_path, server):
    h = Hello(tmp_path)
    _, rc = h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": " + server + "}")}', now="1000")
    assert rc == 0 and h.clock_ok() and h.file("date-s") is None and h.log() == []


@pytest.mark.parametrize(("server", "off"), [("997", 3), ("1003", -3), ("500", 500), ("5000", -4000)])
def test_a_clock_past_the_slack_is_set_from_the_server_and_logged_with_the_offset(tmp_path, server, off):
    h = Hello(tmp_path)
    (h.t / "agent.log").write_text("a\nb\nc\n", encoding="utf-8")
    _, rc = h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": " + server + "}")}', now="1000")
    assert rc == 0 and h.clock_ok()
    assert h.file("date-s") == f"@{server}\n"
    assert h.log() == [f"clock: set from the server, was {off}s off (local 1000, server {server}); the 3 lines before this are stamped rtc"]


def test_the_slack_set_in_the_environment_before_the_file_is_loaded_is_kept(tmp_path):
    h = Hello(tmp_path)
    h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": 990}")}', now="1000", before="CLOCK_SLACK_S=10;")
    assert h.file("date-s") is None and h.clock_ok()


def test_the_slack_can_be_set_and_defaults_to_two_seconds(tmp_path):
    h = Hello(tmp_path)
    out, _ = h.sh('echo "$CLOCK_SLACK_S"')
    assert out.strip() == "2"
    h2 = Hello(tmp_path / "x")
    _, _ = h2.sh(f'CLOCK_SLACK_S=10; clock_from_server {_reply(h2, "{" + chr(34) + "now" + chr(34) + ": 990}")}', now="1000")
    assert h2.file("date-s") is None and h2.clock_ok()


def test_a_clock_that_cannot_be_set_is_logged_and_not_marked_ok_and_the_function_still_returns_zero(tmp_path):
    h = Hello(tmp_path)
    _, rc = h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": 500}")}', now="1000", setrc="1")
    assert rc == 0 and not h.clock_ok()
    assert h.log() == ["clock: date -s failed; the clock stays 500s off the server"]


def test_a_reply_without_now_is_logged_and_the_clock_stays(tmp_path):
    h = Hello(tmp_path)
    _, rc = h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "ok" + chr(34) + ": true}")}')
    assert rc == 0 and not h.clock_ok() and h.file("date-s") is None
    assert h.log() == ["clock: the hello answer has no server time; clock not set"]


@pytest.mark.parametrize("now", ['"abc"', '"12.5"', '"-5"', '"1e3"', '""', "12.5", "-5"])
def test_a_server_time_that_is_not_a_plain_number_is_logged_and_the_clock_stays(tmp_path, now):
    h = Hello(tmp_path)
    _, rc = h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": " + now + "}")}')
    assert rc == 0 and not h.clock_ok() and h.file("date-s") is None
    assert len(h.log()) == 1 and h.log()[0].startswith("clock: server time '") and h.log()[0].endswith("' is not a number; clock not set")


def test_a_server_time_quoted_as_a_digit_string_is_taken(tmp_path):
    h = Hello(tmp_path)
    h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": " + chr(34) + "500" + chr(34) + "}")}', now="1000")
    assert h.file("date-s") == "@500\n"


def test_a_local_clock_that_cannot_be_read_is_logged_and_nothing_is_set(tmp_path):
    h = Hello(tmp_path)
    _, rc = h.sh(f'date() {{ return 1; }}; clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": 500}")}')
    assert rc == 0 and not h.clock_ok()
    assert h.log() == ["clock: cannot read the local clock; not set"]


def test_a_missing_reply_file_is_the_missing_now_case(tmp_path):
    h = Hello(tmp_path)
    h.sh(f"clock_from_server {posix(tmp_path)}/nowhere.json")
    assert h.log() == ["clock: the hello answer has no server time; clock not set"]


def test_the_lines_before_the_correction_are_counted_and_an_absent_log_counts_as_zero(tmp_path):
    h = Hello(tmp_path)
    h.sh(f'clock_from_server {_reply(h, "{" + chr(34) + "now" + chr(34) + ": 500}")}', now="1000")
    assert h.log()[0].endswith("the 0 lines before this are stamped rtc")


# --- hello_post ---------------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_good_hello_publishes_the_reply_and_stamps_time_and_code(tmp_path):
    h = Hello(tmp_path)
    out, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}")
    assert rc == 0
    assert h.out.read_text(encoding="utf-8") == '{"now": 1000}' and not Path(f"{h.out}.next").exists()
    assert h.state() == "1000|200\n"
    assert not (h.run_dir / "hello.state.next").exists()


def test_the_request_is_posted_as_json_from_the_file_with_the_timeout_and_retries(tmp_path):
    h = Hello(tmp_path)
    h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}")
    args = h.file("curl-args").split()
    assert args[:2] == ["-sS", "-f"]
    assert ["--max-time", "7"] == args[args.index("--max-time"):args.index("--max-time") + 2]
    assert ["--retry", "3"] == args[args.index("--retry"):args.index("--retry") + 2]
    assert f"@{posix(h.req)}" in args and args[args.index("--data-binary") + 1] == f"@{posix(h.req)}"
    assert " -H Content-Type: application/json --data-binary " in h.file("curl-args") and args[-1] == "http://srv/hello"
    assert args[args.index("-o") + 1] == f"{posix(h.out)}.next" and "%{http_code}" in args


def test_a_failed_hello_keeps_the_previous_reply_removes_the_partial_one_and_returns_curls_rc(tmp_path):
    h = Hello(tmp_path)
    h.out.write_text("OLD", encoding="utf-8")
    out, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc="22", code="500", resp="partial")
    assert rc == 22
    assert h.out.read_text(encoding="utf-8") == "OLD" and not Path(f"{h.out}.next").exists()
    assert h.state() == "1000|500\n"


@pytest.mark.parametrize("code", ["000", "", "abc", "20x", "-1"])
def test_a_code_that_is_not_an_http_status_is_recorded_blank_never_as_a_number(tmp_path, code):
    h = Hello(tmp_path)
    _, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc="7", code=code, resp=None)
    assert rc == 7 and h.state() == "1000|\n"


@pytest.mark.parametrize("code", ["200", "404", "503", "101", "499", "599"])
def test_a_numeric_code_is_recorded_as_it_is(tmp_path, code):
    h = Hello(tmp_path)
    h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc="22", code=code, resp=None)
    assert h.state() == f"1000|{code}\n"


@pytest.mark.parametrize("curl_rc", ["60", "77"])
def test_a_tls_failure_ends_the_agent_with_the_name_the_rc_and_the_clock_note(tmp_path, curl_rc):
    h = Hello(tmp_path)
    _, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc=curl_rc, code="000", resp=None)
    assert rc == 97
    assert h.file("die") == f"TLS: אימות תעודת השרת נכשל עבור srv.example (curl {curl_rc}) [clock-note]\n"
    assert h.state() is None, "it died before stamping"


@pytest.mark.parametrize("curl_rc", ["6", "7", "22", "28", "35", "59", "61", "76"])
def test_other_curl_failures_do_not_die(tmp_path, curl_rc):
    h = Hello(tmp_path)
    _, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc=curl_rc, code="000", resp=None)
    assert rc == int(curl_rc) and h.file("die") is None


def test_the_clock_is_corrected_from_a_good_reply_before_the_state_is_stamped(tmp_path):
    h = Hello(tmp_path)
    out, rc = h.sh(
        f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", now="1000", resp='{"now": 500}',
        pre=f'date() {{ if [ "$1" = -s ]; then echo "$2" >> {posix(tmp_path)}/date-s; FAKE_NOW=${{2#@}}; return 0; fi; echo "$FAKE_NOW"; }};',
    )
    assert rc == 0 and h.file("date-s") == "@500\n"
    assert h.state() == "500|200\n", "stamped with the corrected time"


def test_a_failed_hello_never_touches_the_clock_even_if_a_partial_reply_has_a_time(tmp_path):
    h = Hello(tmp_path)
    h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}", rc="22", code="500", resp='{"now": 5}')
    assert h.file("date-s") is None and h.log() == []


def test_the_state_file_is_written_through_a_next_file_and_a_failed_stamp_fails_the_call(tmp_path):
    h = Hello(tmp_path)
    shutil_dir = h.run_dir / "hello.state.next"
    shutil_dir.mkdir()                            # `printf > dir` fails
    _, rc = h.sh(f"hello_post http://srv/hello {posix(h.req)} {posix(h.out)}")
    assert rc == 1 and not h.out.exists(), "the reply is not published when the state could not be written"


def test_a_failed_publish_of_the_state_fails_the_call_and_does_not_publish_the_reply(tmp_path):
    h = Hello(tmp_path)
    (h.run_dir / "hello.state").mkdir()           # `mv file onto a directory` moves INTO it: use a stub instead
    (h.run_dir / "hello.state").rmdir()
    _, rc = h.sh(f"mv() {{ return 1; }}; hello_post http://srv/hello {posix(h.req)} {posix(h.out)}")
    assert rc == 1 and not h.out.exists()


def test_a_failed_publish_of_the_reply_is_the_return_value(tmp_path):
    h = Hello(tmp_path)
    _, rc = h.sh(f'mv() {{ case "$1" in *.state.next) command mv "$@" ;; *) return 5 ;; esac; }}; hello_post http://srv/hello {posix(h.req)} {posix(h.out)}')
    assert rc == 5 and h.state() == "1000|200\n"


def test_a_state_that_cannot_be_published_fails_the_call_even_when_the_reply_could_be(tmp_path):
    h = Hello(tmp_path)
    _, rc = h.sh(f'mv() {{ case "$2" in */hello.state) return 1 ;; *) command mv "$@" ;; esac; }}; hello_post http://srv/hello {posix(h.req)} {posix(h.out)}')
    assert rc == 1 and not h.out.exists()
