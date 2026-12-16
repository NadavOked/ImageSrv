"""#5436 -- negative control for `agent/lib/hw/netreport.sh`, `diskuevent.sh` and `disklabels.sh`: the mutants that
survived `test_netreport_2234.py`, `test_touch_map_3127_remaining.py` and `test_disk_set_labels_1857.py`, each killed here.

* a server URL with no host is not a "host and port" (`[ -n "$_h" ] || return 1` -> `return 0`)
  -> `test_a_server_url_with_no_host_is_not_checked`
* a host of digits and dots that is not four numbers is a NAME, so it is looked up (`*) return 1` -> `return 0`
  in `_nr_is_ipv4`) -> `test_a_host_of_digits_that_is_not_an_address_is_looked_up`
* a resolv.conf that exists but cannot be read is "not checked", not "no servers" (`-r` -> `-e`; only a
  non-root user can tell them apart, so the report runs as 65534 in `unshare -U --map-user=65534`, whoever
  runs pytest; a missing `unshare` is a named failure under IMAGESRV_REQUIRE_NATIVE=1) -> `test_an_unreadable_resolv_conf_is_not_checked`
* a machine that is not a cloner leaves the starter with rc 0 and starts nothing (`return 0` -> `return 1`)
  -> `test_a_machine_that_is_not_a_cloner_starts_no_listener`
* a live listener is not started twice and the second call says rc 0; a dead one is started again
  (`&&` -> `||`, `-n` -> `-z`, `return 0` -> `return 1`) -> `test_the_listener_runs_once_and_is_started_again_when_it_ended`
* an unreadable hello answer makes `disk_labels_refresh` return 1 and leaves no half-file
  (`return 1` -> `return 0`) -> `test_a_refresh_that_could_not_read_the_answer_says_so_and_leaves_no_half_file`
* a disk with no serial draws no record, even when the answer has an entry with an empty key
  (`|| continue` -> `|| :`) -> `test_a_disk_with_no_serial_never_picks_up_the_entry_with_an_empty_key`

Equivalent, not tested (1 of 43): `_nr_dhcp`, `[ -r "$_f" ]` -> `[ -e "$_f" ]`. A probe file that exists and cannot
be read passes the guard, then `sed ... 2>/dev/null | head` reads nothing, `_sid` is empty and the next line prints
the same `null`.
"""

from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import test_netreport_2234
from native import requires_native
from test_agent import AGENT, BASH, fake_machine, posix, sh  # noqa: F401 -- fixture
from test_cloner_gui import sh as sh_cp
from test_netreport_2234 import _report
from test_timeouts import run_sh

BASH_ONLY = requires_native(("bash", BASH))
JQ = requires_native(("bash", BASH), "jq", why="disklabels.sh reads the hello answer with jq")


def _userns_as_nobody() -> bool:
    """`unshare -U --map-user=65534` works here: the test then reads as 65534 whoever runs pytest (root included)."""
    if not shutil.which("unshare"):
        return False
    return subprocess.run(["unshare", "-U", "--map-user=65534", "true"], stdin=subprocess.DEVNULL,
                          capture_output=True, check=False).returncode == 0


AS_NOBODY = requires_native(("bash", BASH), ("unshare -U --map-user=65534", _userns_as_nobody()),
                            why="root reads a file whose mode is 000; as 65534 nobody does")


# --- netreport.sh -----------------------------------------------------------------------------------------------------


@BASH_ONLY
def test_a_server_url_with_no_host_is_not_checked(fake_machine, tmp_path):  # noqa: F811
    r = _report(fake_machine, tmp_path, server="http://:7712")
    assert r["tcp"] is None, r


@BASH_ONLY
def test_a_host_of_digits_that_is_not_an_address_is_looked_up(fake_machine, tmp_path):  # noqa: F811
    """"10.1" is made of digits and dots and is not an IPv4 address: it is a name, so DNS is asked."""
    for nslookup, want in (("exit 0", True), ("exit 1", False)):
        r = _report(fake_machine, tmp_path, server="http://10.1:7712", nslookup=nslookup)
        assert r["dns"] == {"servers": ["10.44.0.2"], "resolves": want}, r


@AS_NOBODY
def test_an_unreadable_resolv_conf_is_not_checked(fake_machine, tmp_path, monkeypatch):  # noqa: F811
    """The whole report runs as 65534 in a user namespace, so a file with mode 000 is unreadable for root too."""
    monkeypatch.setattr(test_netreport_2234, "sh", lambda script: sh(
        f"unshare -U --map-user=65534 {posix(Path(BASH))} -c {shlex.quote(script)}"))
    resolv = fake_machine["sysroot"] / "etc/resolv.conf"
    resolv.parent.mkdir(exist_ok=True)
    resolv.write_text("nameserver 10.44.0.2\n")
    resolv.chmod(0)
    try:
        r = _report(fake_machine, tmp_path, resolv=None)
    finally:
        resolv.chmod(0o600)
    assert r["dns"] is None, r


# --- diskuevent.sh ----------------------------------------------------------------------------------------------------


def _uevent(tmp_path: Path, role: str, body: str) -> str:
    return run_sh(f"export RUN_DIR={posix(tmp_path)!r} GUI_DIR={posix(tmp_path)!r} D_ROLE={role} "
                  f"LIB_DIR={posix(AGENT)}/lib/core; . {posix(AGENT)}/lib/core/common.sh; "
                  f". {posix(AGENT)}/lib/hw/diskuevent.sh; {body}")


@BASH_ONLY
def test_a_machine_that_is_not_a_cloner_starts_no_listener(tmp_path):
    out = _uevent(tmp_path, "build", f"imagesrv-uevent() {{ echo ran >> {posix(tmp_path)}/started; }}; "
                                     "disk_uevent_start; echo rc=$?; wait")
    assert out.strip() == "rc=0", out
    assert not (tmp_path / "started").exists()


@BASH_ONLY
def test_the_listener_runs_once_and_is_started_again_when_it_ended(tmp_path):
    t = posix(tmp_path)
    out = _uevent(tmp_path, "cloner",
                  f"imagesrv-uevent() {{ echo start >> {t}/started; while [ ! -f {t}/stop ]; do sleep 0.1; done; }}; "
                  "disk_uevent_start; r1=$?; disk_uevent_start; r2=$?; "
                  f": > {t}/stop; wait; rm -f {t}/stop; "      # the listener ended: the next call starts a new one
                  f"disk_uevent_start; r3=$?; : > {t}/stop; wait; echo rc=$r1,$r2,$r3")
    assert out.strip().splitlines()[-1] == "rc=0,0,0", out
    assert out.count("the helper started") == 2 and out.count("is gone -- starting it again") == 1, out   # #3118: a restart is a line
    assert (tmp_path / "started").read_text().split() == ["start", "start"], \
        "one listener for the two calls while it lived, and one more after it ended"


# --- disklabels.sh ----------------------------------------------------------------------------------------------------


@JQ
def test_a_refresh_that_could_not_read_the_answer_says_so_and_leaves_no_half_file(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    answers = {"good": json.dumps({"disk_labels": {"S7": {"text": "a"}}}), "broken": "{broken",
               "nofield": json.dumps({"schema": 1})}
    steps = []
    for name, body in answers.items():
        f = tmp_path / f"{name}.json"
        f.write_text(body, encoding="utf-8", newline="\n")
        steps.append(f'cp {posix(f)!r} "$RUN_DIR/response.json"; disk_labels_refresh; echo {name}=$?')
    out = sh_cp(f'export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/hw/disklabels.sh; ' + "; ".join(steps))
    assert out.returncode == 0, out.stderr
    assert re.findall(r"(\w+)=(\d+)", out.stdout) == [("good", "0"), ("broken", "1"), ("nofield", "1")], out.stdout
    assert sorted(p.name for p in run.iterdir()) == ["disk_labels", "response.json"], "no `.next` half-file left"


@JQ
def test_a_disk_with_no_serial_never_picks_up_the_entry_with_an_empty_key(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "response.json").write_text(json.dumps({"disk_labels": {"": {"text": "wrong"}, "S7": {"text": "right"}}}),
                                       encoding="utf-8")
    out = sh_cp(f'export RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/hw/disklabels.sh; disk_serial() {{ case "$1" in sda) echo S7;; esac; }}; '
                'disk_labels_refresh; disk_label_records "sda sdb"')
    assert out.returncode == 0, out.stderr
    assert out.stdout.splitlines() == ["cdisk_label=sda|right"], out.stdout
