"""#5438 -- negative control for `agent/lib/hw/fwimage.sh` and `identify.sh`: the mutants that survived
`test_fwimage_2080_agent.py`, `test_identify_drawer_1966.py` and the two B-NET-26 / B-DSK-50 tests of
`test_touch_map_wave2_agent.py`, each killed here.

fwimage.sh
* a mode with no controller carries no `sata_driver`, and a controller carries the driver (`&&` -> `||` and `-n` -> `-z`
  on the test of `ss_sata_driver`) -> `test_the_fragment_names_a_driver_only_for_a_controller_that_was_found`
* nothing to say means no cache file; an unreadable BIOS version, a cached fragment and a fresh one all say rc 0
  -> `test_nothing_to_say_leaves_no_cache_and_every_path_says_rc_0`
* the toast of a failed "זה מכוון" is shown up to and including `FW_FAIL_SHOW_S` seconds (`-gt` -> `-ge`)
  -> `test_the_toast_is_shown_for_exactly_the_seconds_asked`
* a file that cannot be written for the post is a failure and posts nothing (`return 1` -> `return 0`)
  -> `test_an_accept_that_cannot_write_its_body_is_a_failure_and_posts_nothing`
* a failed `jq` leaves no half answer next to the kept one (`||` -> `&&`) -> `test_an_accept_with_an_answer_that_is_not_json_leaves_no_half_file`

identify.sh
* the machine's own state `writing`, and a local copy that is busy, stop the read; a copy that is not busy does not
  (`return 0` -> `return 1`, `&&` -> `||`) -> `test_the_machine_writing_or_a_busy_copy_stops_the_read`
* the size line: 16 MiB is readable, 15 is not, and the refusal says rc 1 (`-ge 16` -> `-gt`, `-ge 17`, `-ge 15`,
  `return 1` -> `return 0`) -> `test_a_disk_of_exactly_16_mib_is_read_and_one_of_15_is_refused`
* no seconds, no read (`-lt` -> `-le` on the clock; the clock is the test's) -> `test_no_seconds_means_no_read`
* a stop marker ends the read with rc 0 and reads nothing; a read that failed says rc 1
  -> `test_a_stop_marker_ends_the_read_with_rc_0`, `test_a_read_that_failed_says_rc_1`
* the offset wraps at the end of the disk and the MiB of the log are the reads made times 16 (`-le` -> `-lt`, `+ 1` -> `+ 2`)
  -> `test_the_offset_wraps_when_the_next_chunk_would_pass_the_end_and_the_log_counts_the_mib`
* the watcher: a non-cloner starts none and says rc 0; one that lives is not started twice and the second call says rc 0; one
  that ended is started again; a stop with nothing to stop says rc 0
  -> `test_the_watcher_*`

Equivalent, and not tested (6 of 76), each with its reason:
* `fw_sata_mode`, `[ -r class ]` -> `[ -e class ]` (`fwimag002`) and `|| continue` -> `|| :` on that line (`fwimag003`): a class
  file that does not read makes the `read` below fail, and that line has the same `continue`.
* `fw_sata_mode`, `read ... || continue` -> `|| :` (`fwimag005`) and `*) continue` -> `*) :` (`fwimag006`): the class kept
  from the earlier device is a mode that was already seen (or none at all), and the list of seen modes is a set.
* `identify_watch`, `identify_disk "$_id_req" || :` -> `&& :` (`identi028`): the loop goes on in both forms, and no `set -e` is on.
* `identify_watch_stop`, `wait_pid ... || :` -> `&& :` (`identi039`): the next statement sets the pid and the function ends
  with that rc either way.
"""

from __future__ import annotations

import json
from pathlib import Path

from native import requires_native
from test_agent import AGENT, BASH, fake_machine, posix, sh  # noqa: F401 -- fixture
from test_fwimage_2080_agent import PRE, _accept, _answer, _bios, _env, _pci_device
from test_identify_drawer_1966 import _calls
from test_identify_drawer_1966 import _env as id_env
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH))


# --- fwimage.sh -------------------------------------------------------------------------------------------------------


def _fragment_with(m, defs: str) -> dict:
    return json.loads(sh(_env(m) + PRE + defs + 'printf "{\\"x\\":0%s}" "$(firmware_json)"'))


def test_the_fragment_names_a_driver_only_for_a_controller_that_was_found(fake_machine):  # noqa: F811
    _bios(fake_machine)
    defs = "ss_sata_driver() { printf ata_piix; }; "
    assert _fragment_with(fake_machine, defs) == {"x": 0, "bios": {"version": "786H1 v01.13", "date": "03/01/2012",
                                                                   "vendor": "Hewlett-Packard"}}, "no controller: no mode, no driver"
    (fake_machine["run"] / "fwimage.hello").unlink()
    _pci_device(fake_machine["sysroot"], "0000:00:1f.2", "0x8086", "0x1c02", "0x010185")
    got = _fragment_with(fake_machine, defs)
    assert (got["sata_mode"], got["sata_driver"]) == ("ide", "ata_piix")


def test_nothing_to_say_leaves_no_cache_and_every_path_says_rc_0(fake_machine):  # noqa: F811
    run = fake_machine["run"]
    out = sh(_env(fake_machine) + PRE + 'fw_bios_json; echo "bios=$?"; firmware_json; echo "first=$?"; '
             '[ -e "$RUN_DIR/fwimage.hello" ] && echo CACHED || echo NOCACHE')
    assert out.split() == ["bios=0", "first=0", "NOCACHE"], "no BIOS version and no controller: nothing, and nothing kept"
    _bios(fake_machine)
    out = sh(_env(fake_machine) + PRE + 'firmware_json > /dev/null; echo "fresh=$?"; firmware_json > /dev/null; echo "cached=$?"')
    assert out.split() == ["fresh=0", "cached=0"] and (run / "fwimage.hello").read_text().startswith(',"bios"')


def test_the_toast_is_shown_for_exactly_the_seconds_asked(fake_machine):  # noqa: F811
    (fake_machine["run"] / "fw.failed").write_text("1000\n")
    for now, shown in ((1004, True), (1005, False)):
        out = sh(_env(fake_machine) + PRE + f"date() {{ echo {now}; }}; fw_warn_record")
        assert ("toast=" in out) is shown, (now, out)


def test_an_accept_that_cannot_write_its_body_is_a_failure_and_posts_nothing(fake_machine):  # noqa: F811
    _answer(fake_machine, {"fw_warning": {"changes": ["x"], "count": 1}})
    (fake_machine["run"] / "fw_accept.json").mkdir()
    assert _accept(fake_machine, "200") == "rc=1"
    assert not (fake_machine["run"] / "posted").exists()
    assert "fw_warning" in json.loads((fake_machine["run"] / "response.json").read_text()), "the warning stays"


def test_an_accept_with_an_answer_that_is_not_json_leaves_no_half_file(fake_machine):  # noqa: F811
    (fake_machine["run"] / "response.json").write_text("{not json")
    assert _accept(fake_machine, "200") == "rc=0"
    assert sorted(p.name for p in fake_machine["run"].iterdir() if p.name.startswith("response")) == ["response.json"]
    assert (fake_machine["run"] / "response.json").read_text() == "{not json"


# --- identify.sh ------------------------------------------------------------------------------------------------------


def _set_size(tmp_path: Path, mib: int) -> None:
    (tmp_path / "root/sys/block/sda/size").write_text(f"{mib * 2048}\n", encoding="utf-8")


def _clock(tmp_path: Path, start: int = 1000) -> str:
    """A `date` function that reads the test's clock, so that a loop bounded by whole seconds is deterministic."""
    (tmp_path / "now").write_text(f"{start}\n", encoding="utf-8")
    return f"date() {{ cat {posix(tmp_path / 'now')}; }}; "


def _ticking_dd(tmp_path: Path, stop_after: int) -> str:
    """dd body: counts the reads and moves the clock to 1001 at the `stop_after`-th."""
    cnt, now = posix(tmp_path / "cnt"), posix(tmp_path / "now")
    return f'n=$(cat {cnt} 2>/dev/null || echo 0); n=$((n + 1)); echo $n > {cnt}; [ $n -lt {stop_after} ] || echo 1001 > {now}'


def test_the_machine_writing_or_a_busy_copy_stops_the_read(tmp_path):
    out = run_sh(id_env(tmp_path) + 'IDENTIFY_SECONDS=30; mkdir -p "$RUN_DIR"; echo writing > "$RUN_DIR/state"; '
                 'identify_disk sda; echo "machine=$?"', timeout=20)
    assert out.strip().endswith("machine=1") and _calls(tmp_path) == [], "the machine writes: no read at all"
    for busy, want in ((0, "rc=1"), (1, "rc=0")):
        (tmp_path / "dd.calls").unlink(missing_ok=True)
        (tmp_path / "now").write_text("1000\n")
        out = run_sh(id_env(tmp_path, _ticking_dd(tmp_path, 1)) + _clock(tmp_path) + f"lc_copy_busy() {{ return {busy}; }}; "
                     'rm -f "$RUN_DIR/state"; IDENTIFY_SECONDS=1; identify_disk sda; echo "rc=$?"', timeout=20)
        assert out.strip().endswith(want), (busy, out)
        assert (_calls(tmp_path) == []) is (busy == 0), (busy, _calls(tmp_path))


def test_a_disk_of_exactly_16_mib_is_read_and_one_of_15_is_refused(tmp_path):
    for mib, want, reads in ((16, "rc=0", True), (15, "rc=1", False)):
        (tmp_path / "dd.calls").unlink(missing_ok=True)
        env = id_env(tmp_path, _ticking_dd(tmp_path, 1))
        _set_size(tmp_path, mib)
        (tmp_path / "cnt").unlink(missing_ok=True)
        out = run_sh(env + _clock(tmp_path) + 'IDENTIFY_SECONDS=1; identify_disk sda; echo "rc=$?"', timeout=20)
        assert out.strip().endswith(want), (mib, out)
        assert bool(_calls(tmp_path)) is reads, (mib, _calls(tmp_path))


def test_no_seconds_means_no_read(tmp_path):
    env = id_env(tmp_path, _ticking_dd(tmp_path, 1))
    out = run_sh(env + _clock(tmp_path) + 'IDENTIFY_SECONDS=0; identify_disk sda; echo "rc=$?"', timeout=20)
    assert out.strip().endswith("rc=0") and _calls(tmp_path) == []


def test_a_stop_marker_ends_the_read_with_rc_0(tmp_path):
    out = run_sh(id_env(tmp_path) + 'IDENTIFY_SECONDS=30; : > "$RUN_DIR/identify.stop"; identify_disk sda; echo "rc=$?"', timeout=20)
    assert out.strip().endswith("rc=0") and _calls(tmp_path) == []


def test_a_read_that_failed_says_rc_1(tmp_path):
    out = run_sh(id_env(tmp_path, "exit 1") + 'IDENTIFY_SECONDS=30; identify_disk sda; echo "rc=$?"', timeout=20)
    assert out.strip().endswith("rc=1") and len(_calls(tmp_path)) == 1


def test_the_offset_wraps_when_the_next_chunk_would_pass_the_end_and_the_log_counts_the_mib(tmp_path):
    env = id_env(tmp_path, _ticking_dd(tmp_path, 4))
    _set_size(tmp_path, 48)
    touch = posix(tmp_path / "touch.log")
    run_sh(env + _clock(tmp_path) + f'touch_begin() {{ :; }}; touch_end() {{ echo "$*" >> {touch}; }}; '
           'IDENTIFY_SECONDS=1; identify_disk sda', timeout=20)
    assert [int(c.rsplit("=", 1)[1]) for c in _calls(tmp_path)] == [0, 16, 32, 0], "the third chunk ends exactly at the end: it fits"
    assert (tmp_path / "touch.log").read_text(encoding="utf-8").strip() == "B-DSK-50 0 sda mib=64", "four reads of 16 MiB"


def test_the_watcher_of_a_machine_that_is_not_a_cloner_is_never_started(tmp_path):
    out = run_sh(id_env(tmp_path) + f"identify_watch() {{ echo started >> {posix(tmp_path / 'started')}; }}; "
                 'D_ROLE=build; identify_watch_start; echo "rc=$?"; wait', timeout=20)
    assert out.strip().endswith("rc=0") and not (tmp_path / "started").exists()


def test_the_watcher_that_lives_is_not_started_twice_and_the_one_that_ended_is_started_again(tmp_path):
    started = posix(tmp_path / "started")
    live = run_sh(id_env(tmp_path) + f'identify_watch() {{ echo started >> {started}; while [ ! -e "$RUN_DIR/identify.stop" ]; do sleep 0.1; done; }}; '
                  'identify_watch_start; r1=$?; identify_watch_start; r2=$?; identify_watch_stop; echo "rc=$r1,$r2"', timeout=30)
    assert live.strip().endswith("rc=0,0")
    assert (tmp_path / "started").read_text().split() == ["started"], "one watcher for the two calls"
    (tmp_path / "started").unlink()
    run_sh(id_env(tmp_path) + f"identify_watch() {{ echo started >> {started}; }}; "
           "identify_watch_start; wait; identify_watch_start; wait", timeout=30)
    assert (tmp_path / "started").read_text().split() == ["started", "started"], "the first one ended: a new one"


def test_a_stop_with_no_watcher_says_rc_0(tmp_path):
    out = run_sh(id_env(tmp_path) + 'identify_watch_stop; echo "rc=$?"', timeout=20)
    assert out.strip().endswith("rc=0")
