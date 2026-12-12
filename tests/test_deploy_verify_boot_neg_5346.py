"""#5346 -- negative control for `deploy/verify-boot-payload.sh`.

`test_boot_payload_gate.py` runs the gate for real against a real HTTP server and pins the five main
answers (empty directory, nine bytes, wrong directory, dead server, good files) and one GUI case.  A
mutation run showed the rest was free: the options and their errors, every boundary of the two size
floors, the three ways a server can fail to answer for the graphical initrd, what the output lines
say, that one measurement is both printed and judged, the wait for a server that is still coming up,
and the footer that tells the operator what to run.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from native import requires_native
from test_boot_payload_gate import BASH, REPO, SCRIPT

from server.system.health import BOOT_ASSETS, MIN_ASSET_BYTES

GUI = "initrd.img.gui"
GUI_MIN = 30 << 20
BOOT_FLOOR = MIN_ASSET_BYTES

pytestmark = requires_native("bash", "python3", why="the gate is a bash script that runs python3")


class Served:
    """A boot server that can lie about one file at a time and counts what it was asked."""

    def __init__(self, root: Path, overrides: dict[str, tuple] | None = None):
        self.root, self.overrides, self.requests = root, overrides or {}, []
        served = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                raw = self.requestline.split(" ")[1]            # `self.path` folds a leading "//" (Python 3.12+)
                served.requests.append(raw)
                name = raw.rsplit("/", 1)[-1]
                how = served.overrides.get(name)
                path = served.root / name
                if how and how[0] == "slow":
                    time.sleep(how[1])
                    how = None
                if how and how[0] == "drop":
                    self.close_connection = True
                    self.wfile.close()
                    return
                if how and how[0] == "404":
                    body, status, length = b"Not Found", 404, 9
                elif how and how[0] == "declare":
                    body, status, length = b"", 200, how[1]
                elif how and how[0] == "nolength":
                    body, status, length = b"x" * 16, 200, None
                elif raw.startswith("/boot/") and path.is_file():
                    body, status, length = b"", 200, path.stat().st_size
                else:
                    body, status, length = b"Not Found", 404, 9
                self.send_response(status)
                if length is not None:
                    self.send_header("Content-Length", str(length))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def asked(self, name: str) -> int:
        return sum(path.rsplit("/", 1)[-1] == name for path in self.requests)


@contextmanager
def boot_server(root: Path, overrides: dict[str, tuple] | None = None):
    server = Served(root, overrides)
    try:
        yield server
    finally:
        server.close()


def sized(directory: Path, name: str, size: int) -> None:
    with open(directory / name, "wb") as handle:
        handle.truncate(size)


def boot(tmp_path: Path, size: int = BOOT_FLOOR, gui: int | None = None) -> Path:
    directory = tmp_path / "boot"
    directory.mkdir(exist_ok=True)
    for name in BOOT_ASSETS:
        sized(directory, name, size)
    if gui is not None:
        sized(directory, GUI, gui)
    return directory


def gate(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    base_env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # Not the repo: the gate must find `server` by itself.  The directory above the boot directory is empty.
    cwd = Path(args[args.index("--http-root") + 1]).parent if "--http-root" in args[:-1] else None
    return subprocess.run([BASH, str(SCRIPT), *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=180, check=False, env=env or base_env, cwd=cwd)


def run(directory: Path, url: str, *extra: str, env: dict | None = None) -> subprocess.CompletedProcess:
    return gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url", url, "--wait", "0", *extra],
                env=env)


# ---- the options --------------------------------------------------------------------

@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_prints_every_option_and_exits_0_without_a_server_url(flag):
    done = gate([flag])
    assert done.returncode == 0 and done.stderr == ""
    for option in ("--server-url", "--http-root", "--app-dir", "--wait", "-h, --help"):
        assert option in done.stdout, option
    assert "/srv/imagesrv/boot" in done.stdout and "30" in done.stdout
    assert "יציאה 0 = תחנה יכולה לעלות. כל דבר אחר = לא, והסיבה נאמרת בשמה." in done.stdout


def test_help_wins_even_after_other_options_and_stops_there():
    done = gate(["--wait", "5", "--help", "--bogus"])
    assert done.returncode == 0 and "--server-url" in done.stdout and done.stderr == ""


def test_an_unknown_option_is_refused_by_name_with_exit_2():
    done = gate(["--server-url", "http://x", "--bogus"])
    assert (done.returncode, done.stdout) == (2, "")
    assert done.stderr == "unknown option: --bogus  (try --help)\n"


def test_a_positional_word_is_an_unknown_option_too():
    done = gate(["http://127.0.0.1:1"])
    assert done.returncode == 2 and "unknown option: http://127.0.0.1:1" in done.stderr


def test_no_server_url_is_refused_before_anything_is_checked_exit_2():
    done = gate(["--http-root", "/nonexistent", "--wait", "0"])
    assert (done.returncode, done.stdout) == (2, "")
    assert "חסר --server-url" in done.stderr and "תחנה יכולה לעלות" not in done.stderr


@pytest.mark.parametrize("flag", ["--http-root", "--server-url", "--app-dir", "--wait"])
def test_an_option_with_no_value_is_an_error_not_an_empty_value(flag):
    env = {**os.environ, "LC_ALL": "C", "PYTHONIOENCODING": "utf-8"}
    done = gate(["--server-url", "http://x", flag] if flag != "--server-url" else [flag], env=env)
    assert done.returncode != 0 and done.stdout == ""
    assert "parameter null or not set" in done.stderr, done.stderr


def test_an_empty_server_url_is_not_a_server_url():
    done = gate(["--server-url", ""])
    assert done.returncode != 0 and "תחנה יכולה לעלות" not in done.stdout


def test_a_wait_that_is_not_a_number_fails_the_gate_it_is_not_ignored(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        done = gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url", server.url, "--wait", "soon"])
    assert done.returncode != 0 and "תחנה יכולה לעלות" not in done.stdout


# ---- what it says -------------------------------------------------------------------

LINE = re.compile(r"^  (?P<name>[\w.]+): דיסק=(?P<disk>\d+) · HTTP=(?P<http>\d+) · מוגש=(?P<served>\d+) · ms=\d+$")


def test_each_file_gets_one_line_with_disk_status_declared_size_and_milliseconds(tmp_path):
    directory = boot(tmp_path, BOOT_FLOOR + 5, gui=GUI_MIN + 7)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 0, done.stderr
    lines = [LINE.match(line) for line in done.stdout.splitlines()[:-1]]
    assert all(lines), done.stdout
    assert [(m["name"], m["disk"], m["http"], m["served"]) for m in lines] == [
        ("vmlinuz", str(BOOT_FLOOR + 5), "200", str(BOOT_FLOOR + 5)),
        ("initrd.img", str(BOOT_FLOOR + 5), "200", str(BOOT_FLOOR + 5)),
        (GUI, str(GUI_MIN + 7), "200", str(GUI_MIN + 7)),
    ]
    assert done.stdout.splitlines()[-1] == f"תחנה יכולה לעלות דרך {server.url}."
    assert done.stderr == ""


def test_the_success_line_repeats_the_address_exactly_as_it_was_given(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        done = run(directory, server.url + "/")
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == f"תחנה יכולה לעלות דרך {server.url}/."
    assert not [p for p in server.requests if "//" in p], server.requests


def test_a_file_that_is_not_on_disk_says_so_in_the_line_and_the_server_404_in_the_other(tmp_path):
    directory = boot(tmp_path)
    (directory / "initrd.img").unlink()
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert "  initrd.img: דיסק=אין · HTTP=404 · מוגש=לא הוצהר · ms=" in done.stdout
    assert "  vmlinuz: דיסק=" in done.stdout and "· HTTP=200" in done.stdout
    assert f"  - initrd.img: אינו קיים ב-{directory}\n" in done.stderr
    assert "vmlinuz: אינו קיים" not in done.stderr


def test_a_server_that_did_not_answer_prints_the_two_words_for_it(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        dead = server.url
    done = run(directory, dead)
    assert done.returncode == 1
    assert "· HTTP=לא ענה · מוגש=לא הוצהר" in done.stdout
    assert done.stderr.count("הבדיקה עצמה לא רצה") == 2


def test_every_probe_is_measured_once_what_is_printed_is_what_was_judged(tmp_path):
    directory = boot(tmp_path, gui=GUI_MIN)
    with boot_server(directory) as server:
        done = run(directory, server.url)                                  # --wait 0: no waiting round
    assert done.returncode == 0, done.stderr
    assert server.requests == ["/boot/vmlinuz", "/boot/initrd.img", "/boot/initrd.img.gui"]


def test_the_wait_asks_for_the_kernel_first_and_that_answer_is_not_the_one_judged(tmp_path):
    directory = boot(tmp_path, gui=GUI_MIN)
    with boot_server(directory) as server:
        done = run(directory, server.url, "--wait", "5")      # a later --wait wins over the helper's 0
    assert done.returncode == 0, done.stderr
    assert server.requests == ["/boot/vmlinuz", "/boot/vmlinuz", "/boot/initrd.img", "/boot/initrd.img.gui"]


def test_the_failure_footer_tells_the_operator_what_to_run_with_this_servers_values(tmp_path):
    directory = boot(tmp_path, size=10)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 1 and "תחנה יכולה לעלות" not in done.stdout
    for needle in ("[x] אף תחנה לא תוכל לעלות דרך השרת הזה.", "linux-image-amd64", "tools/build_initramfs.sh",
                   "--with-gui", f"--output {directory}/initrd.img\n", f"--output {directory}/initrd.img.gui\n",
                   f"cp \"/boot/vmlinuz-$KVER\" {directory}/vmlinuz", "deploy/verify-boot-payload.sh",
                   f"--server-url {server.url} --http-root {directory}", "docs/guides/server-install.md"):
        assert needle in done.stderr, needle


def test_every_problem_is_a_dash_line_on_stderr_before_the_footer(tmp_path):
    directory = boot(tmp_path, size=10)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    problems = [line for line in done.stderr.splitlines() if line.startswith("  - ")]
    assert len(problems) == 4, done.stderr                       # two on the disk floor, two on the served floor
    assert done.stderr.index(problems[-1]) < done.stderr.index("[x] אף תחנה")
    assert f"  - vmlinuz: 10 בייטים בלבד על הדיסק, מתחת ל-{BOOT_FLOOR} — אינו קובץ אתחול" in problems
    assert "  - initrd.img: 10 בייטים בלבד — אינו קובץ אתחול" in problems


@pytest.mark.skipif(os.name == "nt", reason="the C locale and the bash gate are POSIX")
def test_a_machine_whose_locale_cannot_print_hebrew_still_gets_the_real_answer(tmp_path):
    """`sudo` often arrives with LC_ALL=C; a print that raises is an exit code that looks like a refusal."""
    directory = boot(tmp_path)
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONIOENCODING", "PYTHONUTF8", "LANG", "LC_CTYPE")}
    env |= {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}
    with boot_server(directory) as server:
        ok = run(directory, server.url, env=env)
        sized(directory, "vmlinuz", 5)
        bad = run(directory, server.url, env=env)
    assert ok.returncode == 0, ok.stderr
    assert "\\u05d3\\u05d9\\u05e1\\u05e7" in ok.stdout and "Traceback" not in ok.stderr
    assert bad.returncode == 1 and "Traceback" not in bad.stderr and "\\u05d1\\u05d9\\u05d9\\u05d8\\u05d9\\u05dd" in bad.stderr


# ---- the two size floors, to the byte -----------------------------------------------------

def test_exactly_the_floor_on_disk_and_served_is_a_kernel(tmp_path):
    directory = boot(tmp_path, BOOT_FLOOR)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 0, done.stderr


def test_one_byte_under_the_floor_is_not_a_kernel_on_disk_and_not_served(tmp_path):
    directory = boot(tmp_path, BOOT_FLOOR - 1)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    for name in BOOT_ASSETS:
        assert f"  - {name}: {BOOT_FLOOR - 1} בייטים בלבד על הדיסק, מתחת ל-{BOOT_FLOOR} — אינו קובץ אתחול\n" in done.stderr
        assert f"  - {name}: {BOOT_FLOOR - 1} בייטים בלבד — אינו קובץ אתחול\n" in done.stderr


def test_a_small_file_on_disk_is_refused_even_when_the_server_serves_a_big_one(tmp_path):
    directory = boot(tmp_path, BOOT_FLOOR)
    sized(directory, "vmlinuz", 100)
    with boot_server(directory, {"vmlinuz": ("declare", BOOT_FLOOR + 1)}) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert f"  - vmlinuz: 100 בייטים בלבד על הדיסק, מתחת ל-{BOOT_FLOOR} — אינו קובץ אתחול\n" in done.stderr
    assert done.stderr.count("  - ") == 1


def test_a_big_file_on_disk_is_refused_when_the_server_serves_a_small_one(tmp_path):
    directory = boot(tmp_path, BOOT_FLOOR)
    with boot_server(directory, {"initrd.img": ("declare", 100)}) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert done.stderr.count("  - ") == 1 and "  - initrd.img: 100 בייטים בלבד — אינו קובץ אתחול\n" in done.stderr


@pytest.mark.parametrize(("override", "problem"), [
    (("404",), "initrd.img: 404 מ-/boot"),
    (("nolength",), "initrd.img: 200 בלי גודל מוצהר — הבדיקה לא רצה"),
    (("drop",), "initrd.img: הבדיקה עצמה לא רצה (השרת לא ענה)"),
])
def test_a_file_the_server_does_not_serve_properly_is_named_with_why(tmp_path, override, problem):
    directory = boot(tmp_path)
    with boot_server(directory, {"initrd.img": override}) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert f"  - {problem}\n" in done.stderr and done.stderr.count("  - ") == 1


# ---- the graphical initrd -------------------------------------------------------------------

def test_exactly_the_graphical_floor_on_disk_and_served_passes(tmp_path):
    directory = boot(tmp_path, gui=GUI_MIN)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 0, done.stderr
    assert f"  {GUI}: דיסק={GUI_MIN} · HTTP=200 · מוגש={GUI_MIN} · ms=" in done.stdout


def test_one_byte_under_the_graphical_floor_fails_on_disk_and_as_served(tmp_path):
    directory = boot(tmp_path, gui=GUI_MIN - 1)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert f"  - {GUI}: {GUI_MIN - 1} בייטים בלבד על הדיסק, מתחת ל-{GUI_MIN} — אינו initramfs גרפי\n" in done.stderr
    assert f"  - {GUI}: {GUI_MIN - 1} בייטים בלבד הוגשו, מתחת ל-{GUI_MIN} — אינו initramfs גרפי\n" in done.stderr
    assert done.stderr.count("  - ") == 2


@pytest.mark.parametrize(("override", "problem"), [
    (("404",), f"{GUI}: 404 מ-/boot"),
    (("nolength",), f"{GUI}: 200 בלי גודל מוצהר — הבדיקה לא רצה"),
    (("drop",), f"{GUI}: הבדיקה עצמה לא רצה (השרת לא ענה)"),
    (("declare", GUI_MIN - 1), f"{GUI}: {GUI_MIN - 1} בייטים בלבד הוגשו, מתחת ל-{GUI_MIN} — אינו initramfs גרפי"),
])
def test_a_graphical_initrd_the_server_does_not_serve_properly_fails_the_gate_and_says_why(tmp_path, override, problem):
    directory = boot(tmp_path, gui=GUI_MIN + 1)
    with boot_server(directory, {GUI: override}) as server:
        done = run(directory, server.url)
    assert done.returncode == 1, done.stdout
    assert done.stderr.count("  - ") == 1 and f"  - {problem}\n" in done.stderr
    assert "תחנה יכולה לעלות" not in done.stdout


def test_a_graphical_initrd_that_is_not_a_file_is_taken_as_absent(tmp_path):
    directory = boot(tmp_path)
    (directory / GUI).mkdir()
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 0 and f"  {GUI}: absent (server built without --with-gui)\n" in done.stdout
    assert server.asked(GUI) == 0


def test_an_absent_graphical_initrd_is_not_asked_of_the_server(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 0 and server.asked(GUI) == 0


# ---- waiting for a server that has only just been started -----------------------------------------

def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.mark.parametrize("wait", [["--wait", "30"], []], ids=["wait-30", "default-wait"])
def test_a_server_that_comes_up_during_the_wait_is_found_and_the_gate_passes(tmp_path, wait):
    directory = boot(tmp_path)
    port = _free_port()
    started: list[ThreadingHTTPServer] = []

    def late():
        time.sleep(2.0)

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = directory / self.path.rsplit("/", 1)[-1]
                self.send_response(200 if path.is_file() else 404)
                self.send_header("Content-Length", str(path.stat().st_size if path.is_file() else 0))
                self.end_headers()

            def log_message(self, *args):
                pass

        httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        started.append(httpd)
        httpd.serve_forever()

    threading.Thread(target=late, daemon=True).start()
    try:
        begun = time.monotonic()
        done = gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url",
                     f"http://127.0.0.1:{port}", *wait])
        elapsed = time.monotonic() - begun
    finally:
        for httpd in started:
            httpd.shutdown()
            httpd.server_close()
    assert done.returncode == 0, done.stdout + done.stderr
    assert 1.5 < elapsed < 25, elapsed


def test_a_server_that_answers_404_has_answered_and_is_not_waited_for(tmp_path):
    directory = tmp_path / "boot"
    directory.mkdir()
    with boot_server(directory) as server:
        begun = time.monotonic()
        done = gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url", server.url, "--wait", "60"])
        elapsed = time.monotonic() - begun
    assert done.returncode == 1 and elapsed < 20, elapsed
    assert server.asked("vmlinuz") == 2, server.requests


def test_a_server_that_is_already_up_is_not_waited_for(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        begun = time.monotonic()
        done = gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url", server.url, "--wait", "60"])
        elapsed = time.monotonic() - begun
    assert done.returncode == 0 and elapsed < 20, elapsed


def test_a_server_that_never_comes_up_is_waited_for_about_as_long_as_asked_and_then_fails(tmp_path):
    directory = boot(tmp_path)
    dead = f"http://127.0.0.1:{_free_port()}"
    begun = time.monotonic()
    done = gate(["--app-dir", str(REPO), "--http-root", str(directory), "--server-url", dead, "--wait", "3"])
    elapsed = time.monotonic() - begun
    assert done.returncode == 1 and done.stderr.count("הבדיקה עצמה לא רצה") == 2
    assert elapsed >= 3, elapsed


def test_a_wait_of_zero_does_not_wait(tmp_path):
    directory = boot(tmp_path)
    dead = f"http://127.0.0.1:{_free_port()}"
    begun = time.monotonic()
    done = run(directory, dead)
    assert done.returncode == 1 and time.monotonic() - begun < 20


def test_help_says_the_default_wait_is_thirty_seconds():
    assert "ברירת מחדל 30" in gate(["--help"]).stdout


# ---- defaults, the measured time, the dead server, a directory in a file's place -------------------

@pytest.mark.skipif(os.name == "nt", reason="MSYS rewrites a /srv path before python sees it")
def test_without_a_root_the_gate_looks_in_the_servers_own_boot_directory(tmp_path):
    if Path("/srv/imagesrv/boot").exists():
        pytest.skip("this machine is a boot server")
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        done = gate(["--app-dir", str(REPO), "--server-url", server.url, "--wait", "0"])
    assert done.returncode == 1
    assert "  - vmlinuz: אינו קיים ב-/srv/imagesrv/boot\n" in done.stderr
    assert "--http-root /srv/imagesrv/boot" in done.stderr


def test_without_an_app_dir_the_code_is_the_one_above_the_script(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory) as server:
        done = gate(["--http-root", str(directory), "--server-url", server.url, "--wait", "0"])
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_slow_answer_is_printed_with_the_milliseconds_it_took(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory, {"initrd.img": ("slow", 0.5)}) as server:
        done = run(directory, server.url)
    assert done.returncode == 0, done.stderr
    found = (re.search(r"(?P<name>[\w.]+): דיסק.* ms=(?P<ms>\d+)", ln) for ln in done.stdout.splitlines())
    ms = {m["name"]: int(m["ms"]) for m in found if m}
    assert 450 <= ms["initrd.img"] < 5000, ms
    assert ms["vmlinuz"] < 450, ms


def test_a_server_that_is_up_but_never_answers_is_asked_about_once_a_second_not_in_a_tight_loop(tmp_path):
    directory = boot(tmp_path)
    with boot_server(directory, {"vmlinuz": ("drop",)}) as server:
        done = run(directory, server.url, "--wait", "3")
    assert done.returncode == 1
    assert 3 <= server.asked("vmlinuz") <= 8, server.requests


def test_a_directory_where_the_kernel_should_be_is_not_a_kernel_on_disk(tmp_path):
    directory = boot(tmp_path)
    (directory / "vmlinuz").unlink()
    (directory / "vmlinuz").mkdir()
    with boot_server(directory) as server:
        done = run(directory, server.url)
    assert done.returncode == 1
    assert f"  - vmlinuz: אינו קיים ב-{directory}\n" in done.stderr
    assert "  vmlinuz: דיסק=אין" in done.stdout


def test_the_code_is_the_one_in_app_dir_not_one_that_happens_to_be_in_the_current_directory(tmp_path):
    directory = boot(tmp_path)
    decoy = tmp_path / "server" / "system"
    decoy.mkdir(parents=True)
    (tmp_path / "server" / "__init__.py").write_text("", encoding="utf-8")
    (decoy / "__init__.py").write_text("", encoding="utf-8")
    (decoy / "health.py").write_text("raise SystemExit('the wrong server package was imported')\n", encoding="utf-8")
    with boot_server(directory) as server:
        done = run(directory, server.url)                   # run from `tmp_path`, where the decoy is
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_dead_server_costs_the_wait_that_was_asked_for_and_not_twice_that(tmp_path):
    directory = boot(tmp_path)
    dead = f"http://127.0.0.1:{_free_port()}"
    begun = time.monotonic()
    run(directory, dead)                                     # --wait 0: what starting up costs on this machine
    startup = time.monotonic() - begun
    begun = time.monotonic()
    run(directory, dead, "--wait", "3")
    waited = time.monotonic() - begun - startup
    assert 2.0 <= waited <= 4.8, (waited, startup)
