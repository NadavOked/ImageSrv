"""#5414 (child of #5169) -- buildmenu.sh: the console session behind the build machine's GUI menu, run on its own against a stub `curl`.

`curl` here is a bash function: it writes down every argument it got (one per line), the stdin of the sign-in, copies a scripted body to `-o` and a scripted jar to
`-c`, prints a scripted HTTP code and exits with a scripted code. Everything else is the real code: `json_escape`, `awk` (the cookie check), `jq` (the saved theme
and view), `rm`, `printf`. `log` and `gui_error` write into `$T/log` and `$T/gui_error`. No network, and the password is looked for in every file the call leaves.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from server.core import ports
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq")

AGENT = Path(__file__).resolve().parent.parent / "agent"
TAB = "\t"
JAR_OK = f"# Netscape HTTP Cookie File\n#HttpOnly_srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}abc123\n"

STUBS = r'''
log() { printf '%s\n' "$*" >> "$T/log"; }
gui_error() { printf '%s | %s\n' "$1" "$2" >> "$T/gui_error"; return "$(cat "$T/gui_error.rc" 2>/dev/null || echo 0)"; }
curl() {
    _n=$(cat "$T/curl.n" 2>/dev/null || echo 0); _n=$((_n + 1)); echo "$_n" > "$T/curl.n"
    printf '%s\n' "$@" > "$T/curl.args.$_n"
    [ ! -e "$RUN_DIR/console.jar" ] || echo jar >> "$T/preseen"
    [ ! -e "$RUN_DIR/console_login.json" ] || echo json >> "$T/preseen"
    _o=; _c=; _d=
    while [ $# -gt 0 ]; do
        case "$1" in -o) _o=$2; shift ;; -c) _c=$2; shift ;; --data-binary) _d=$2; shift ;; esac
        shift
    done
    [ "$_d" != "@-" ] || cat > "$T/curl.stdin.$_n"
    [ -z "$_o" ] || [ ! -f "$T/curl.body" ] || cp "$T/curl.body" "$_o"
    [ -z "$_c" ] || [ ! -f "$T/curl.jar" ] || cp "$T/curl.jar" "$_c"
    printf '%s' "$(cat "$T/curl.code" 2>/dev/null)"
    return "$(cat "$T/curl.rc" 2>/dev/null || echo 0)"
}
'''


class Room:
    def __init__(self, tmp_path: Path, *, code: str = "200", rc: int = 0, jar: str | None = JAR_OK, body: str | None = '{"theme":"dark","view":"advanced"}'):
        self.t = tmp_path
        self.run = tmp_path / "run"
        self.run.mkdir()
        self.set(code=code, rc=rc, jar=jar, body=body)

    def set(self, *, code=None, rc=None, jar="keep", body="keep") -> None:
        if code is not None:
            (self.t / "curl.code").write_text(code, encoding="utf-8", newline="\n")
        if rc is not None:
            (self.t / "curl.rc").write_text(str(rc), encoding="utf-8", newline="\n")
        for name, value in (("curl.jar", jar), ("curl.body", body)):
            if value == "keep":
                continue
            if value is None:
                (self.t / name).unlink(missing_ok=True)
            else:
                (self.t / name).write_text(value, encoding="utf-8", newline="\n")

    def run_sh(self, body: str, extra: str = "") -> tuple[str, int]:
        env = (f"T={posix(self.t)!r}; RUN_DIR={posix(self.run)!r}; SERVER='http://srv:{ports.AGENT}'; HTTP_TIMEOUT=7; HTTP_RETRIES=2; "
               f"RECOVERY_USER='op'; RECOVERY_PASS='pw'; {extra} ")
        script = (env + f". {posix(AGENT)}/lib/core/common.sh; . {posix(AGENT)}/lib/core/jsonq.sh; . {posix(AGENT)}/lib/gui/buildmenu.sh; "
                  + STUBS + body + "; r=$?; printf '\\nrc=%s' $r")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
        out, _, rc = proc.stdout.rpartition("\nrc=")
        return out.rstrip("\n"), int(rc)

    def log(self) -> list[str]:
        f = self.t / "log"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []

    def args(self, n: int = 1) -> list[str]:
        return (self.t / f"curl.args.{n}").read_text(encoding="utf-8").splitlines()

    def curls(self) -> int:
        f = self.t / "curl.n"
        return int(f.read_text(encoding="utf-8")) if f.exists() else 0


def _after(args: list[str], flag: str) -> str:
    return args[args.index(flag) + 1]


# --- console_signin ---------------------------------------------------------------------------------------------------------------------------


def test_a_good_sign_in_keeps_the_jar_and_the_answer_and_says_nothing_to_the_log(tmp_path):
    r = Room(tmp_path)
    assert r.run_sh("console_signin") == ("", 0)
    assert (r.run / "console.jar").read_text(encoding="utf-8") == JAR_OK
    assert (r.run / "console_login.json").read_text(encoding="utf-8") == '{"theme":"dark","view":"advanced"}'
    assert r.log() == []


def test_the_sign_in_is_one_post_with_the_credentials_on_stdin_and_the_documented_flags(tmp_path):
    r = Room(tmp_path)
    r.run_sh("console_signin")
    a = r.args()
    assert r.curls() == 1
    assert a[:1] == ["-sS"] and a[-1] == f"http://srv:{ports.AGENT}/api/console/login"
    assert _after(a, "--max-time") == "7" and _after(a, "--retry") == "2"
    assert _after(a, "-c") == f"{posix(r.run)}/console.jar" and _after(a, "-o") == f"{posix(r.run)}/console_login.json"
    assert _after(a, "-w") == "%{http_code}" and _after(a, "-H") == "Content-Type: application/json" and _after(a, "--data-binary") == "@-"
    assert (tmp_path / "curl.stdin.1").read_text(encoding="utf-8") == '{"username":"op","password":"pw"}'


def test_the_credentials_are_json_escaped_and_the_password_never_becomes_a_file(tmp_path):
    r = Room(tmp_path)
    r.run_sh("console_signin", extra="RECOVERY_USER='a\"b'; RECOVERY_PASS='p\\w\"d secret9'; ")
    assert (tmp_path / "curl.stdin.1").read_text(encoding="utf-8") == '{"username":"a\\"b","password":"p\\\\w\\"d secret9"}'
    for f in list(r.run.rglob("*")) + [tmp_path / n for n in ("log", "curl.args.1")]:
        if f.is_file():
            assert "secret9" not in f.read_text(encoding="utf-8", errors="replace"), f


def test_a_sign_in_starts_by_dropping_the_jar_and_the_answer_of_the_one_before(tmp_path):
    r = Room(tmp_path)
    (r.run / "console.jar").write_text("old jar", encoding="utf-8")
    (r.run / "console_login.json").write_text('{"role":"old"}', encoding="utf-8")
    assert r.run_sh("console_signin") == ("", 0)
    assert not (tmp_path / "preseen").exists(), "curl found a stale file of the earlier session"
    assert (r.run / "console.jar").read_text(encoding="utf-8") == JAR_OK


def test_curl_that_fails_to_run_is_a_transport_failure_and_leaves_nothing(tmp_path):
    r = Room(tmp_path, code="000", rc=28)
    assert r.run_sh("console_signin") == ("", 1)
    assert r.log() == ["console sign-in: transport failed"]
    assert not (r.run / "console.jar").exists() and not (r.run / "console_login.json").exists(), "curl wrote both before it failed"


def test_a_401_is_refused_and_is_not_a_missing_server(tmp_path):
    r = Room(tmp_path, code="401")
    assert r.run_sh("console_signin") == ("", 1)
    assert r.log() == ["console sign-in: refused (http 401)"]
    assert not (r.run / "console.jar").exists() and not (r.run / "console_login.json").exists()


@pytest.mark.parametrize("code,said", [
    ("500", "no answer from the server (http 500)"),
    ("403", "this account may not do that"),
    ("409", "something is already open (a round, or a task)"),
    ("400", "the server rejected the request"),
    ("", "no answer from the server (http 000)"),
    ("000", "no answer from the server (http 000)"),
    ("201", "no answer from the server (http 201)"),
])
def test_any_code_but_200_and_401_is_refused_with_its_code_and_the_reason_in_the_log(tmp_path, code, said):
    r = Room(tmp_path, code=code)
    assert r.run_sh("console_signin") == ("", 1)
    shown = code or "000"
    assert r.log() == [f"console sign-in refused (http {shown})", f"Could not open a console session: {said}"]
    assert not (r.run / "console.jar").exists() and not (r.run / "console_login.json").exists()


@pytest.mark.parametrize("jar", [
    None,
    "# Netscape HTTP Cookie File\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}other_cookie{TAB}abc\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_sessionX{TAB}abc\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}Ximagesrv_session{TAB}abc\n",
    f"imagesrv_session{TAB}abc\n",
    "srv FALSE / FALSE 0 imagesrv_session abc\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}abc{TAB}imagesrv_session\n",
])
def test_a_200_without_a_session_cookie_is_not_a_session(tmp_path, jar):
    r = Room(tmp_path, jar=jar)
    assert r.run_sh("console_signin") == ("", 1)
    assert r.log() == ["console sign-in: 200 without a session cookie"]
    assert not (r.run / "console.jar").exists() and not (r.run / "console_login.json").exists()


@pytest.mark.parametrize("jar", [
    JAR_OK,
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}x\n",
    f"a{TAB}b{TAB}c{TAB}d{TAB}e{TAB}other{TAB}1\nsrv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}x\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}x{TAB}y\n",
    f"srv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}\nsrv{TAB}FALSE{TAB}/{TAB}FALSE{TAB}0{TAB}imagesrv_session{TAB}real\n",
])
def test_a_jar_with_a_non_empty_session_cookie_in_its_sixth_and_seventh_columns_is_a_session(tmp_path, jar):
    r = Room(tmp_path, jar=jar)
    assert r.run_sh("console_signin") == ("", 0)
    assert r.log() == []


def test_the_jar_path_is_console_jar_in_run_dir_unless_the_caller_set_one(tmp_path):
    r = Room(tmp_path)
    assert r.run_sh('echo "$CONSOLE_JAR $CONSOLE_COOKIE"')[0] == f"{posix(r.run)}/console.jar imagesrv_session"
    own = posix(tmp_path / "mine.jar")
    assert r.run_sh('echo "$CONSOLE_JAR"', extra=f"CONSOLE_JAR={own!r}; ")[0] == own


# --- console_get / console_post -------------------------------------------------------------------------------------------------------------


def test_console_get_asks_the_path_with_the_jar_and_prints_the_code(tmp_path):
    r = Room(tmp_path, code="204")
    out = r.run_sh('console_get "rooms/3" "$T/out.json"')
    assert out == ("204", 0)
    a = r.args()
    assert a[-1] == f"http://srv:{ports.AGENT}/api/console/rooms/3" and _after(a, "-b") == f"{posix(r.run)}/console.jar"
    assert _after(a, "-o") == f"{posix(tmp_path)}/out.json" and _after(a, "-w") == "%{http_code}"
    assert _after(a, "--max-time") == "7" and _after(a, "--retry") == "2" and "-X" not in a and "--data-binary" not in a
    assert (tmp_path / "out.json").read_text(encoding="utf-8") == '{"theme":"dark","view":"advanced"}'


def test_console_post_sends_the_body_file_as_json_and_prints_the_code(tmp_path):
    r = Room(tmp_path, code="201")
    (tmp_path / "in.json").write_text('{"a":1}', encoding="utf-8")
    out = r.run_sh('console_post "rooms/open" "$T/in.json" "$T/out.json"')
    assert out == ("201", 0)
    a = r.args()
    assert a[-1] == f"http://srv:{ports.AGENT}/api/console/rooms/open"
    assert _after(a, "--data-binary") == f"@{posix(tmp_path)}/in.json" and _after(a, "-H") == "Content-Type: application/json"
    assert _after(a, "-b") == f"{posix(r.run)}/console.jar" and _after(a, "-o") == f"{posix(tmp_path)}/out.json" and "-X" not in a
    assert _after(a, "--max-time") == "7" and _after(a, "--retry") == "2"


def test_console_get_and_post_return_the_failure_of_curl(tmp_path):
    r = Room(tmp_path, code="000", rc=7)
    assert r.run_sh('console_get x "$T/o"') == ("000", 7)
    assert r.run_sh('console_post x "$T/i" "$T/o"') == ("000", 7)


# --- the saved theme and view -----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("body,theme,view", [
    ('{"theme":"light","view":"advanced"}', "light", "advanced"),
    ('{"theme":"dark","view":"basic"}', "dark", "basic"),
    ('{"theme":"auto","view":"x"}', "auto", "basic"),
    ('{"theme":"LIGHT","view":"Advanced"}', "auto", "basic"),
    ('{"theme":null,"view":null}', "auto", "basic"),
    ('{"theme":["dark"],"view":["advanced"]}', "auto", "basic"),
    ('{"theme":true,"view":true}', "auto", "basic"),
    ("{}", "auto", "basic"),
    ("[]", "auto", "basic"),
    ("not json", "auto", "basic"),
])
def test_the_saved_theme_is_light_or_dark_as_saved_and_the_saved_view_is_advanced_or_basic(tmp_path, body, theme, view):
    r = Room(tmp_path)
    (r.run / "console_login.json").write_text(body, encoding="utf-8")
    assert r.run_sh("gui_saved_theme") == (theme, 0)
    assert r.run_sh("gui_saved_view") == (view, 0)


def test_without_the_login_answer_the_theme_is_auto_and_the_view_is_basic(tmp_path):
    r = Room(tmp_path)
    assert r.run_sh("gui_saved_theme") == ("auto", 0)
    assert r.run_sh("gui_saved_view") == ("basic", 0)


# --- gui_theme_save ---------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_a_saved_theme_is_one_put_with_the_session_and_nothing_is_said_on_200(tmp_path, theme):
    r = Room(tmp_path, code="200")
    assert r.run_sh(f"gui_theme_save {theme}") == ("", 0)
    assert (r.run / "gui-theme.json").read_text(encoding="utf-8") == '{"theme":"' + theme + '"}'
    a = r.args()
    assert r.curls() == 1 and a[-1] == f"http://srv:{ports.AGENT}/api/console/me/theme"
    assert _after(a, "-X") == "PUT" and _after(a, "-b") == f"{posix(r.run)}/console.jar"
    assert _after(a, "-o") == f"{posix(r.run)}/gui-theme-resp.json" and _after(a, "--data-binary") == f"@{posix(r.run)}/gui-theme.json"
    assert _after(a, "-w") == "%{http_code}" and _after(a, "--max-time") == "7" and _after(a, "--retry") == "2"
    assert r.log() == [] and not (tmp_path / "gui_error").exists()


@pytest.mark.parametrize("arg", ["auto", "", "Light", "light ", "x"])
def test_a_theme_that_is_not_light_or_dark_is_refused_before_anything_is_written_or_sent(tmp_path, arg):
    r = Room(tmp_path)
    assert r.run_sh(f"gui_theme_save {arg!r}") == ("", 1)
    assert r.curls() == 0 and not (r.run / "gui-theme.json").exists()


def test_gui_theme_save_with_no_argument_is_refused(tmp_path):
    r = Room(tmp_path)
    assert r.run_sh("gui_theme_save") == ("", 1)
    assert r.curls() == 0


@pytest.mark.parametrize("code,said", [
    ("401", "the console session expired"), ("403", "this account may not do that"), ("500", "no answer from the server (http 500)"),
    ("201", "no answer from the server (http 201)"),
])
def test_a_put_that_is_not_200_logs_the_reason_and_shows_the_error_with_the_code(tmp_path, code, said):
    r = Room(tmp_path, code=code)
    out = r.run_sh("gui_theme_save dark")
    assert out == ("", 0)
    assert r.log() == [f"Saving the theme: {said}"]
    assert (tmp_path / "gui_error").read_text(encoding="utf-8") == f"ערכת הנושא לא נשמרה (http {code}) | The theme was not saved (http {code})\n"


def test_curl_that_cannot_run_counts_as_code_000_and_the_return_is_that_of_gui_error(tmp_path):
    r = Room(tmp_path, code="200", rc=7)
    (tmp_path / "gui_error.rc").write_text("5", encoding="utf-8")
    assert r.run_sh("gui_theme_save light") == ("", 5), "a 200 printed by a curl that then failed is not a 200"
    assert (tmp_path / "gui_error").read_text(encoding="utf-8") == "ערכת הנושא לא נשמרה (http 000) | The theme was not saved (http 000)\n"
    assert r.log() == ["Saving the theme: no answer from the server (http 000)"]


def test_a_theme_file_that_cannot_be_written_fails_before_curl_runs(tmp_path):
    r = Room(tmp_path)
    (r.run / "gui-theme.json").mkdir()
    assert r.run_sh("gui_theme_save dark") == ("", 1)
    assert r.curls() == 0 and not (tmp_path / "gui_error").exists()


# --- console_say ------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("code,said", [
    ("401", "the console session expired"),
    ("403", "this account may not do that"),
    ("409", "something is already open (a round, or a task)"),
    ("400", "the server rejected the request"),
    ("200", "unexpected answer from the server"),
    ("404", "no answer from the server (http 404)"),
    ("000", "no answer from the server (http 000)"),
    ("", "no answer from the server (http 000)"),
])
def test_console_say_says_one_english_line_per_code(tmp_path, code, said):
    r = Room(tmp_path)
    assert r.run_sh(f"console_say {code!r} 'Doing it'") == ("", 0)
    assert r.log() == [f"Doing it: {said}"]
