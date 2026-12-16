"""#5450 (child of #5173) -- tls.sh: `tls_config` (the agent's trust in the server: CA file, the name it was baked with, the address, the curlrc) and `tls_clock_note`.

The real functions run in bash on temp files; nothing is sent anywhere. `tls_config` is a chain of refusals, each with the reason it names in TLS_WHY (the text the
screens show), so every refusal is asked for its exact reason and for what it left behind. The name is `imagesrv-agent-` + 16 lowercase hex digits; the address is
`https://<ipv4>:<port>`; the answer is SERVER pointing at the NAME (not the IP), a curlrc with the CA, the `connect-to` that maps name to IP, and `proto-redir`.
`tls_clock_note` is asked with a stubbed `date`: the note exists only when a clock reading is a number before 2000-01-01.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"
NAME = "imagesrv-agent-0123456789abcdef"
WHY_TRUST = "TLS: פרטי האמון של השרת חסרים או פגומים ב-initrd"
WHY_ADDR = "TLS: כתובת שרת ההפצה אינה תקינה"
WHY_CONF = "TLS: לא ניתן להגדיר את אימות תעודת השרת"
VARS = ("TLS_WHY", "TLS_CA", "TLS_NAME", "TLS_IP", "TLS_CONNECT", "CURL_HOME", "SERVER", "CURL_CA_BUNDLE", "SSL_CERT_DIR")


class Box:
    def __init__(self, tmp_path: Path, *, name: str | None = NAME + "\n", ca: str | None = "CA\n", server: str = "https://10.0.0.5:4443"):
        self.t = tmp_path
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.run = tmp_path / "run"
        self.run.mkdir()
        self.ca, self.namef = tmp_path / "ca.pem", tmp_path / "agent-name"
        if ca is not None:
            self.ca.write_text(ca, encoding="utf-8", newline="\n")
        if name is not None:
            self.namef.write_text(name, encoding="utf-8", newline="\n")
        self.server = server

    def config(self, *, run: str | None = None, pre: str = "") -> tuple[int, dict[str, str], set[str]]:
        """-> (rc, the variables, the names that were exported to a child process)"""
        prints = "; ".join(f'printf "%s=%s\\n" {v} "${{{v}-<unset>}}"' for v in VARS)
        script = (f"RUN_DIR={run or posix(self.run)!r}; SERVER_CA_FILE={posix(self.ca)!r}; AGENT_NAME_FILE={posix(self.namef)!r}; IMAGESRV_SERVER={self.server!r}; {pre} "
                  f". {posix(AGENT)}/lib/core/tls.sh; tls_config; echo \"rc=$?\"; {prints}; echo ---; env")
        proc = subprocess.run([BASH, "--norc", "--noprofile", "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False,
                              env={"PATH": "/usr/bin:/bin"})
        head, _, env = proc.stdout.partition("---\n")
        lines = head.splitlines()
        got = dict(ln.split("=", 1) for ln in lines[1:])
        return int(lines[0].removeprefix("rc=")), got, {ln.split("=", 1)[0] for ln in env.splitlines() if "=" in ln}


def _refused(box: Box, why: str, **kw) -> dict[str, str]:
    rc, got, _ = box.config(**kw)
    assert rc == 1
    assert got["TLS_WHY"] == why
    assert not (box.run / "agent-tls" / ".curlrc").exists(), "a refused configuration writes no curlrc"
    assert got["SERVER"] == "<unset>"
    return got


# --- the answer ---------------------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_good_setup_points_the_server_at_the_baked_name_and_connects_to_the_address(tmp_path):
    b = Box(tmp_path)
    rc, got, exported = b.config()
    home = posix(b.run) + "/agent-tls"
    assert rc == 0
    assert got == {"TLS_WHY": WHY_CONF, "TLS_CA": posix(b.ca), "TLS_NAME": NAME, "TLS_IP": "10.0.0.5", "TLS_CONNECT": f"{NAME}:4443:10.0.0.5:4443",
                   "CURL_HOME": home, "SERVER": f"https://{NAME}:4443", "CURL_CA_BUNDLE": posix(b.ca), "SSL_CERT_DIR": home}
    assert {"SERVER", "TLS_IP", "CURL_HOME", "TLS_CA", "TLS_CONNECT", "CURL_CA_BUNDLE", "SSL_CERT_DIR"} <= exported, "the curl children and the kiosk's shells must see them"


def test_the_curlrc_trusts_that_ca_only_connects_name_to_ip_and_stays_on_https(tmp_path):
    b = Box(tmp_path)
    assert b.config()[0] == 0
    rc_file = b.run / "agent-tls" / ".curlrc"
    assert rc_file.read_text(encoding="utf-8") == (f'cacert = "{posix(b.ca)}"\ncapath = "{posix(b.run)}/agent-tls"\nconnect-to = "{NAME}:4443:10.0.0.5:4443"\nproto-redir = "=https"\n')
    assert [p.name for p in (b.run / "agent-tls").iterdir()] == [".curlrc"], "the per-process temp file is moved, not left"


def test_a_second_call_replaces_the_curlrc_for_the_new_address(tmp_path):
    b = Box(tmp_path)
    assert b.config()[0] == 0
    b.server = "https://10.0.0.9:9443"
    rc, got, _ = b.config()
    assert rc == 0 and got["SERVER"] == f"https://{NAME}:9443"
    assert f'connect-to = "{NAME}:9443:10.0.0.9:9443"' in (b.run / "agent-tls" / ".curlrc").read_text(encoding="utf-8")


@pytest.mark.parametrize("port", ["1", "443", "65535", "1080", "10443", "9", "90", "2000"])
def test_the_ports_at_and_inside_the_range_are_accepted(tmp_path, port):
    b = Box(tmp_path, server=f"https://192.168.1.2:{port}")
    rc, got, _ = b.config()
    assert rc == 0 and got["SERVER"] == f"https://{NAME}:{port}" and got["TLS_CONNECT"] == f"{NAME}:{port}:192.168.1.2:{port}"


# --- the trust files ----------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_missing_or_empty_ca_file_is_refused_with_the_trust_reason(tmp_path):
    for i, ca in enumerate((None, "")):
        _refused(Box(tmp_path / str(i), ca=ca), WHY_TRUST)


def test_a_missing_name_file_is_refused_with_the_trust_reason(tmp_path):
    _refused(Box(tmp_path, name=None), WHY_TRUST)


@pytest.mark.parametrize("name", [
    "other-agent-0123456789abcdef\n",       # the prefix
    "imagesrv-agent-0123456789abcde\n",     # 15 digits
    "imagesrv-agent-0123456789abcdef0\n",   # 17 digits
    "imagesrv-agent-0123456789abcdeF\n",    # upper case is not what the server bakes
    "imagesrv-agent-0123456789abcdeg\n",    # not hex
    "imagesrv-agent-0123456789abcd-f\n",
    "imagesrv-agent-\n",
    " imagesrv-agent-0123456789abcdef\n",   # leading blanks are not trimmed
    "\n",
])
def test_a_name_that_is_not_the_baked_shape_is_refused_with_the_trust_reason(tmp_path, name):
    _refused(Box(tmp_path, name=name), WHY_TRUST)


# --- the address --------------------------------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("server", [
    "http://10.0.0.5:4443",       # not https
    "10.0.0.5:4443",              # no scheme
    "",
    "https://10.0.0.5",           # no port
    "https://:4443",              # no address
    "https://10.0.0.5:",          # no port digits
    "https://host.example:4443",  # a name, not the PXE address
    "https://10.0.0.5:84x3",
    "https://10.0.0.5:0",
    "https://10.0.0.5:65536",
    "https://10.0.0.5:-1",
])
def test_an_address_that_is_not_https_ipv4_and_a_port_is_refused_with_the_address_reason(tmp_path, server):
    got = _refused(Box(tmp_path, server=server), WHY_ADDR)
    assert got["CURL_HOME"] == "<unset>", "nothing is configured for an address that was refused"


def test_the_address_checks_come_after_the_trust_checks(tmp_path):
    _refused(Box(tmp_path, ca=None, server="http://x"), WHY_TRUST)


# --- the files it writes ------------------------------------------------------------------------------------------------------------------------------------------------


def test_a_run_dir_that_cannot_hold_the_curl_home_is_refused_with_the_config_reason(tmp_path):
    b = Box(tmp_path)
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    rc, got, _ = b.config(run=posix(blocker))
    assert rc == 1 and got["TLS_WHY"] == WHY_CONF and got["SERVER"] == "<unset>"


def test_a_stale_name_from_an_earlier_call_does_not_stand_in_for_a_missing_ca(tmp_path):
    b = Box(tmp_path, ca=None)
    rc, got, _ = b.config(pre=f"TLS_NAME={NAME};")
    assert rc == 1 and got["TLS_WHY"] == WHY_TRUST and got["SERVER"] == "<unset>"


def test_a_mv_that_fails_leaves_no_configuration_and_says_so(tmp_path):
    b = Box(tmp_path)
    rc, got, _ = b.config(pre="mv() { return 1; };")
    assert rc == 1 and got["TLS_WHY"] == WHY_CONF and got["SERVER"] == "<unset>" and got["CURL_CA_BUNDLE"] == "<unset>"
    assert not (b.run / "agent-tls" / ".curlrc").exists()


def test_a_mkdir_that_fails_is_a_refusal_even_when_the_directory_is_already_there(tmp_path):
    b = Box(tmp_path)
    (b.run / "agent-tls").mkdir()
    rc, got, _ = b.config(pre="mkdir() { return 1; };")
    assert rc == 1 and got["TLS_WHY"] == WHY_CONF and got["SERVER"] == "<unset>"


# --- tls_clock_note -----------------------------------------------------------------------------------------------------------------------------------------------------


def _note(date_body: str) -> tuple[str, int]:
    script = f"date() {{ {date_body}; }}; . {posix(AGENT)}/lib/core/tls.sh; tls_clock_note; echo \"|rc=$?\""
    proc = subprocess.run([BASH, "--norc", "--noprofile", "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False,
                          env={"PATH": "/usr/bin:/bin"})
    out, _, rc = proc.stdout.rpartition("|rc=")
    return out, int(rc)


def _fake_date(epoch: str, day: str = "1970-01-01") -> str:
    return f'case "$*" in "+%s") printf "%s\\n" {epoch!r} ;; "-u +%Y-%m-%d") printf "%s\\n" {day!r} ;; *) return 1 ;; esac'


def test_a_clock_before_2000_gets_the_note_with_the_machines_own_date():
    out, rc = _note(_fake_date("946684799", "1999-12-31"))
    assert rc == 0
    assert out == " -- שעון המכונה (1999-12-31) לפני 2000-01-01, תחילת התעודה: לא חושדים בשרת, יש לתקן את שעון ה-BIOS"


@pytest.mark.parametrize("epoch", ["946684800", "946684801", "1780000000"])
def test_a_clock_from_2000_on_has_no_note(epoch):
    assert _note(_fake_date(epoch)) == ("", 0)


@pytest.mark.parametrize("epoch", ["0", "1"])
def test_a_clock_at_the_epoch_gets_the_note(epoch):
    out, rc = _note(_fake_date(epoch))
    assert rc == 0 and out.startswith(" -- שעון המכונה (1970-01-01)")


@pytest.mark.parametrize("reading", ["", "abc", "12x", "-5"])
def test_a_reading_that_is_not_a_number_says_nothing_and_does_not_fail(reading):
    assert _note(f"printf '%s\\n' {reading!r}") == ("", 0)


def test_a_date_that_cannot_run_says_nothing_and_does_not_fail():
    assert _note("return 1") == ("", 0)
