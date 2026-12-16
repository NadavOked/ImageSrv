"""#5343 -- negative control for `deploy/timesync-swap.sh` (#1773, #1814): systemd-timesyncd <- chrony on a server that is updated.

The script runs for real with a real python, `zcat` and `timeout`; apt-get, dpkg-query, systemctl, chronyc, timedatectl and
systemd-analyze are stubs on PATH (the `Box` of `test_timesync_swap_1773.py`, with richer stubs). The existing file pins the main
paths; these pin what a mutant can still change: every refusal before anything is touched (exit 1 and its reason), how the
time source is read (DB over `NTP=`, sections, comments, several lines, a reset), the exact apt command lines and what is shown
of their output, the way back (every step that can fail has its own words, exit 2 vs 3), the wait for the sync (exact length,
a sync that arrives in time), the final evidence, and the one line the operator reads.
"""

from __future__ import annotations

import gzip
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_installer_1131 import fake_tool, posix
from test_security_pool_1411 import POSIX
from test_timesync_swap_1773 import CHRONY, ROOT, SWAP, SYSTEMD, Box

from server.system import timesync

pytestmark = [POSIX, pytest.mark.skipif(os.name == "nt", reason="the script is bash with GNU tools on a POSIX host")]
OPTS = "-o Dir::Cache=/x"          # what Box.run passes after the two directories
FE = "env DEBIAN_FRONTEND=noninteractive"
CONF = "-o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold"


class Clock(Box):
    """The Box with stubs that can be told to fail at every step."""

    def _tools(self) -> None:
        state, stopped = posix(self.state), posix(self.tmp / "chrony.stopped")
        fake_tool(self.bindir, "dpkg-query", f'''
for last; do :; done
if [ -n "${{FAKE_SYSTEMD_RC+x}}" ] && [ "$last" = systemd ]; then printf '%s' "${{FAKE_SYSTEMD_STATUS:-}}"; exit "$FAKE_SYSTEMD_RC"; fi
if [ -n "${{FAKE_DPKG_TS_RC:-}}" ] && [ "$last" = systemd-timesyncd ]; then exit "$FAKE_DPKG_TS_RC"; fi
if [ -n "${{FAKE_CHRONY_STATUS:-}}" ] && [ "$last" = chrony ]; then printf '%s' "$FAKE_CHRONY_STATUS"; exit 0; fi
v=$(awk -v p="$last" '$1 == p {{print $2}}' "{state}")
[ -n "$v" ] || exit 1
printf 'install ok installed %s' "$v"''')
        fake_tool(self.bindir, "apt-get", f'''
echo "env|${{DEBIAN_FRONTEND:-}}" >> "$FAKE_LOG"
noise() {{ i=0; while [ "$i" -lt "$1" ]; do i=$((i+1)); echo "noise$i"; done; }}
case " $* " in
  *" -s "*) [ -z "${{FAKE_SIM_RC:-}}" ] || {{ printf 'E: simulation broke\\n\\n'; exit "$FAKE_SIM_RC"; }}
            printf '%s\\n' "${{FAKE_SIM_REMV-Remv systemd-timesyncd [{SYSTEMD}]}}"
            echo "Inst chrony ({CHRONY} Debian:13.1/stable [amd64])"; exit 0 ;;
  *" install chrony "*) noise "${{FAKE_NOISE:-0}}"
            [ "${{FAKE_APT_CHRONY_RC:-0}}" = 0 ] || {{ printf 'E: dpkg failed\\n\\n'; exit "$FAKE_APT_CHRONY_RC"; }}
            [ -z "${{FAKE_CHRONY_NOOP:-}}" ] || exit 0
            if [ -n "${{FAKE_KEEP_TS:-}}" ]; then cp "{state}" "{state}.n"; else awk '$1 != "systemd-timesyncd"' "{state}" > "{state}.n"; fi
            echo "chrony {CHRONY}" >> "{state}.n" ;;
  *" install systemd-timesyncd="*) noise "${{FAKE_NOISE_TS:-0}}"
            [ "${{FAKE_APT_TS_RC:-0}}" = 0 ] || {{ printf 'E: Unable to locate\\n\\n'; exit "$FAKE_APT_TS_RC"; }}
            [ -z "${{FAKE_TS_NOOP:-}}" ] || exit 0
            awk '$1 != "chrony"' "{state}" > "{state}.n"; echo "systemd-timesyncd {SYSTEMD}" >> "{state}.n" ;;
  *) echo "unexpected apt-get $*" >&2; exit 64 ;;
esac
mv "{state}.n" "{state}"''')
        fake_tool(self.bindir, "systemctl", f'''
case "$*" in
  "is-enabled chrony") echo "${{FAKE_ENABLED:-enabled}}" ;;
  "stop chrony") touch "{stopped}" ;;
  "enable systemd-timesyncd") [ -z "${{FAKE_ENABLE_RC:-}}" ] || {{ echo "enable broke"; exit "$FAKE_ENABLE_RC"; }} ;;
  "restart systemd-timesyncd") [ -z "${{FAKE_RESTART_RC:-}}" ] || {{ echo "restart broke"; exit "$FAKE_RESTART_RC"; }} ;;
  "is-active --quiet chrony")
      [ -z "${{FAKE_CHRONY_STUCK:-}}" ] || exit 0
      if [ -n "${{FAKE_CHRONY_ACTIVE:-}}" ]; then [ ! -e "{stopped}" ]; else grep -q "^chrony " "{state}"; fi ;;
  "is-active --quiet systemd-timesyncd")
      [ -z "${{FAKE_TS_ACTIVE:-}}" ] || exit 0
      [ -z "${{FAKE_TS_INACTIVE:-}}" ] || exit 1
      grep -q "^systemd-timesyncd " "{state}" ;;
esac''')
        fake_tool(self.bindir, "chronyc", '''
n=$(grep -c '^chronyc .*tracking' "$FAKE_LOG")
unsynced=
[ -z "${FAKE_UNSYNCED:-}" ] || unsynced=1
[ -z "${FAKE_SYNC_AFTER:-}" ] || [ "$n" -gt "$FAKE_SYNC_AFTER" ] || unsynced=1
case "$*" in
  *tracking*) [ -n "$unsynced" ] && leap="Not synchronised" || leap=Normal
              [ -n "${FAKE_NO_OFFSET:-}" ] || printf 'System time : 0.000100 seconds fast of NTP time\\n'
              printf 'Reference ID : 0A000005\\nLeap status : %s\\n' "$leap" ;;
  *sources*) [ -n "$unsynced" ] && m='^?' || m='^*'
             printf 'MS Name/IP address\\n%s 10.0.0.5 2 6 377 10 -10us[ -20us] +/- 1ms\\n' "$m" ;;
esac''')
        fake_tool(self.bindir, "timedatectl", '[ "${FAKE_WAS_SYNCED-yes}" != FAIL ] || exit 1; echo "${FAKE_WAS_SYNCED-yes}"')
        fake_tool(self.bindir, "systemd-analyze", f'[ -z "${{FAKE_ANALYZE_RC:-}}" ] || {{ printf "boom\\n\\n"; exit "$FAKE_ANALYZE_RC"; }}\n'
                                                  f'cat "{posix(self.tmp / "timesyncd.conf")}"')
        fake_tool(self.bindir, "timeout", 'shift 2; exec "$@"')
        fake_tool(self.bindir, "pywrap", '''
if [ $# -eq 5 ] && [ -n "${FAKE_PLAN_GARBAGE:-}" ]; then echo "$FAKE_PLAN_GARBAGE"; exit 0; fi
if [ $# -ge 6 ]; then printf '%s|%s|%s\\n' "${@: -3}"; else printf '%s|%s\\n' "${@: -2}"; fi >> "$FAKE_LOG.py"
exec "$REAL_PY" "$@"''')

    def conf(self, text: str) -> None:
        (self.tmp / "timesyncd.conf").write_text(text, encoding="utf-8", newline="\n")

    def go(self, **env: str):
        return self.run(REAL_PY=sys.executable, IMAGESRV_PYTHON=posix(self.bindir / "pywrap"), **env)

    def lines(self, done) -> list[str]:
        return done.stdout.splitlines()

    def real_apt(self) -> list[str]:
        return [c for c in self.apt() if " -s " not in c]

    def journal(self) -> list[tuple[str, str, str]]:
        from server.db import connect
        conn = connect(self.data / "imagesrv.db")
        return [tuple(r) for r in conn.execute("SELECT event, detail, user FROM journal ORDER BY id").fetchall()]


def fresh(tmp_path: Path, name: str, bindir: Path, **kw) -> Clock:
    """A second, independent server in a sub-directory (its stubs go to the same bindir; they read only their own box)."""
    sub = tmp_path / name
    sub.mkdir()
    return Clock(sub, bindir, **kw)


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def refused(box: Clock, done, *words: str) -> None:
    """exit 1, the reason is the last line, and nothing was installed or removed."""
    assert done.returncode == 1, done.stdout + done.stderr
    last = done.stdout.splitlines()[-1]
    assert last.startswith("החלפת השעון ל-chrony לא התחילה — לא שונה דבר: "), last
    for word in words:
        assert word in last, (word, last)
    assert not box.real_apt() and "chrony" not in box.installed() and "systemd-timesyncd" in box.installed()


# --- before anything is touched ---------------------------------------------------------------------------------------

def test_an_index_that_cannot_be_read_or_is_empty_is_refused(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    next((box.pool / "dists" / "trixie" / "main" / "binary-amd64").glob("Packages.gz")).unlink()
    refused(box, box.go(), "אינדקס המאגר לא נקרא")
    empty = fresh(tmp_path, "empty", bindir)
    next((empty.pool / "dists" / "trixie" / "main" / "binary-amd64").glob("Packages.gz")).write_bytes(gzip.compress(b""))
    refused(empty, empty.go(), "אינדקס המאגר לא נקרא")


def test_chrony_must_be_in_the_pool_by_its_exact_name(tmp_path, bindir):
    box = Clock(tmp_path, bindir, pool={"chrony-data": CHRONY, "chronyd": CHRONY, "systemd-timesyncd": SYSTEMD})
    refused(box, box.go(), "chrony אינו במאגר החתום")


@pytest.mark.parametrize("status, rc, words", [
    ("install ok installed ", 0, "גרסת systemd המותקנת לא נקראה: "),
    ("deinstall ok config-files 257", 0, "deinstall ok config-files 257"),
    ("", 1, "אין פלט"),
    ("dpkg-query: no packages found", 1, "dpkg-query: no packages found"),
])
def test_an_installed_systemd_that_cannot_be_read_is_refused_with_what_dpkg_said(tmp_path, bindir, status, rc, words):
    box = Clock(tmp_path, bindir)
    refused(box, box.go(FAKE_SYSTEMD_RC=str(rc), FAKE_SYSTEMD_STATUS=status), "גרסת systemd המותקנת לא נקראה", words)


@pytest.mark.parametrize("other", [SYSTEMD + "1", "1" + SYSTEMD, "257.8-1"])
def test_the_way_back_must_be_at_the_installed_systemd_version_exactly(tmp_path, bindir, other):
    box = Clock(tmp_path, bindir, pool={"chrony": CHRONY, "systemd-timesyncd": other})
    refused(box, box.go(), f"systemd-timesyncd {SYSTEMD} (הגרסה של systemd המותקן) אינה במאגר החתום — אין דרך חזרה")


def test_the_simulation_failing_is_refused_with_its_last_line(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_SIM_RC="100")
    assert done.returncode == 1 and done.stdout.splitlines()[-1].endswith("apt-get -s install chrony נכשל: E: simulation broke")
    assert not box.real_apt()


def test_the_simulation_is_asked_with_the_options_and_a_non_interactive_frontend(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    box.go(FAKE_SIM_RC="100")
    assert box.apt() == [f"apt-get {OPTS} -s --no-install-recommends install chrony"]
    text = (tmp_path / "calls.log").read_text(encoding="utf-8")
    assert "env|noninteractive\n" in text


@pytest.mark.parametrize("remv, shown", [
    ("Remv systemd-timesyncd [1]\nRemv ifenslave [2]", "ifenslave systemd-timesyncd"),
    ("Remv systemd-timesyncd [1]\nRemv systemd-timesyncd-extra [2]", "systemd-timesyncd systemd-timesyncd-extra"),
    ("Remv libsystemd-timesyncd0 [1]", "libsystemd-timesyncd0"),
    ("", "כלום"),
    ("Purg systemd-timesyncd [1]", "כלום"),
])
def test_only_the_removal_of_exactly_systemd_timesyncd_is_allowed(tmp_path, bindir, remv, shown):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_SIM_REMV=remv)
    refused(box, done, f"apt רוצה להסיר '{shown}' — מותרת רק systemd-timesyncd")


def test_a_timesyncd_configuration_that_cannot_be_read_is_refused_with_the_tools_last_line(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    refused(box, box.go(FAKE_ANALYZE_RC="1"),
            "ההגדרה של systemd-timesyncd לא נקראה (systemd-analyze cat-config): boom")


def test_a_plan_that_is_not_one_of_the_three_sources_is_refused_whole(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    for garbage in ("garbage", "dbx" + chr(9) + "10.0.0.5", "xdb" + chr(9) + "10.0.0.5", "Auto" + chr(9)):
        refused(box, box.go(FAKE_PLAN_GARBAGE=garbage), f"מקור השעה לא נקרא: {garbage}")


def test_a_missing_db_is_refused_by_name(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    (box.data / "imagesrv.db").unlink()
    for extra in box.data.glob("imagesrv.db*"):
        extra.unlink()
    done = box.go(IMAGESRV_DATA_DIR=posix(box.data / "empty"))
    refused(box, done, "מקור השעה לא נקרא: ה-DB ", "imagesrv.db אינו קיים")


def test_an_invalid_ntp_in_the_db_or_in_timesyncd_is_refused_in_its_own_words(tmp_path, bindir):
    from server.db import connect, set_setting
    box = Clock(tmp_path, bindir)
    set_setting(connect(box.data / "imagesrv.db"), timesync.SETTING, "bad_host!")
    refused(box, box.go(), "מקור השעה לא נקרא: ההגדרה ntp_servers ב-DB: כתובת שרת זמן לא תקינה: bad_host!")
    other = fresh(tmp_path, "t", bindir, ntp="NTP=bad_host!")
    refused(other, other.go(), "מקור השעה לא נקרא: NTP= של systemd-timesyncd: כתובת שרת זמן לא תקינה: bad_host!")


# --- the time source ---------------------------------------------------------------------------------------------------

def source_line(box: Clock, done) -> str:
    assert done.returncode == 0, done.stdout + done.stderr
    return next(ln for ln in box.lines(done) if ln.startswith("שעון: מחליף"))


@pytest.mark.parametrize("conf, want", [
    ("[Time]\nNTP=10.0.0.5\nNTP=10.0.0.6\n", "10.0.0.5 10.0.0.6"),
    ("[Time]\nNTP=10.0.0.5\nNTP=\nNTP=10.0.0.7\n", "10.0.0.7"),
    ("[Other]\nNTP=9.9.9.9\n[Time]\nNTP=10.0.0.5\n[More]\nNTP=9.9.9.8\n", "10.0.0.5"),
    ("NTP=9.9.9.9\n[Time]\n#NTP=9.9.9.8\n;NTP=9.9.9.7\n   \n  NTP=10.0.0.5  \n", "10.0.0.5"),
    ("[Time]\nNTP=a.example b.example\nFallbackNTP=9.9.9.9\nNTP=c.example\n", "a.example b.example c.example"),
])
def test_how_the_timesyncd_source_is_read_and_carried_to_chrony(tmp_path, bindir, conf, want):
    box = Clock(tmp_path, bindir)
    box.conf(conf)
    done = box.go()
    assert source_line(box, done) == f"שעון: מחליף את systemd-timesyncd ב-chrony (מקור: {want}; מסונכרן לפני: yes)"
    assert (box.etc / "conf.d" / "imagesrv-server.conf").exists(), "the server's own chrony file is written too (port 0)"
    assert box.setting() == want
    client = (box.etc / "conf.d" / "imagesrv.conf").read_text(encoding="utf-8")
    assert [ln for ln in client.splitlines() if ln.startswith("server ")] == [f"server {h} iburst" for h in want.split()]
    assert box.journal() == [("timesync_migrated", f"שרת הזמן של systemd-timesyncd עבר ל-chrony: {want}", "server-upgrade")]


@pytest.mark.parametrize("conf", ["[Time]\n#NTP=\n", "[Time]\nNTP=10.0.0.5\nNTP=\n", "[Other]\nNTP=10.0.0.5\n", "[Time]\nFallbackNTP=10.0.0.5\n"])
def test_no_time_server_means_automatic_and_nothing_is_saved(tmp_path, bindir, conf):
    box = Clock(tmp_path, bindir)
    box.conf(conf)
    done = box.go()
    assert source_line(box, done) == "שעון: מחליף את systemd-timesyncd ב-chrony (מקור: אוטומטי, שרתי Debian; מסונכרן לפני: yes)"
    assert box.setting() is None and box.journal() == []
    assert not [ln for ln in (box.etc / "conf.d" / "imagesrv.conf").read_text(encoding="utf-8").splitlines() if ln.startswith("server ")]


def test_a_db_setting_is_not_written_again_nor_journalled(tmp_path, bindir):
    box = Clock(tmp_path, bindir, ntp="NTP=10.9.9.9", db_value="10.0.0.5 10.0.0.6")
    done = box.go()
    assert "(מקור: 10.0.0.5 10.0.0.6;" in source_line(box, done) and box.journal() == []
    assert box.setting() == "10.0.0.5 10.0.0.6"


@pytest.mark.parametrize("was, shown", [("no", "no"), ("yes", "yes"), ("FAIL", "לא נקרא (נחשב כן)"), ("", "לא נקרא (נחשב כן)"), ("maybe", "לא נקרא (נחשב כן)")])   # #3118 (C-SYS-21): unknown is said as unknown, and still counts as yes
def test_unknown_is_taken_as_synchronised_before_the_strict_way(tmp_path, bindir, was, shown):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_WAS_SYNCED=was, FAKE_SYNC_AFTER="0")
    assert any(f"מסונכרן לפני: {shown})" in ln for ln in box.lines(done)), done.stdout


# --- the apt command lines and what is shown of them --------------------------------------------------------------------

def test_the_install_and_the_way_back_are_called_exactly_and_the_timeout_is_the_default(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_UNSYNCED="1")
    assert done.returncode == 2
    assert box.apt() == [f"apt-get {OPTS} -s --no-install-recommends install chrony",
                         f"apt-get {OPTS} -y -q --no-install-recommends {CONF} install chrony",
                         f"apt-get {OPTS} -y -q --no-install-recommends {CONF} install systemd-timesyncd={SYSTEMD}"]
    rows = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert [r for r in rows if r.startswith("timeout ")] == [f"timeout --kill-after=30 1200 {FE} apt-get {a[len('apt-get '):]}" for a in box.apt()]
    assert rows.count("env|noninteractive") == 3


def sync_calls(box: Clock) -> list[str]:
    return [r for r in (box.tmp / "calls.log.py").read_text(encoding="utf-8").splitlines() if r.count("|") == 2
            and not r.startswith(posix(ROOT) + "|" + posix(box.data))]


def test_the_apt_timeout_and_the_wait_come_from_the_environment(tmp_path, bindir):
    box = Clock(tmp_path, bindir, ntp="NTP=10.0.0.5")
    done = box.go(IMAGESRV_SECURITY_TIMEOUT="77", IMAGESRV_CLOCK_WAIT="55")
    assert done.returncode == 0, done.stdout
    rows = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert {r.split()[2] for r in rows if r.startswith("timeout ")} == {"77"}
    assert sync_calls(box) == [f"{posix(ROOT)}|10.0.0.5|55"]


def test_the_defaults_are_an_apt_timeout_of_1200_and_a_wait_of_60(tmp_path, bindir):
    box = Clock(tmp_path, bindir, ntp="NTP=10.0.0.5")
    done = box.go(IMAGESRV_SECURITY_TIMEOUT="", IMAGESRV_CLOCK_WAIT="")
    assert done.returncode == 0, done.stdout
    rows = (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines()
    assert {r.split()[2] for r in rows if r.startswith("timeout ")} == {"1200"}
    assert sync_calls(box) == [f"{posix(ROOT)}|10.0.0.5|60"]


def test_the_last_ten_lines_of_what_apt_printed_are_shown(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_NOISE="14")
    assert done.returncode == 0
    shown = [ln for ln in box.lines(done) if ln.startswith("noise")]
    assert shown == [f"noise{i}" for i in range(5, 15)]


def test_a_failed_install_names_the_code_and_the_last_line_and_goes_back_in_the_open(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_APT_CHRONY_RC="100", FAKE_NOISE="12")
    assert done.returncode == 2
    lines = box.lines(done)
    why = "apt-get install chrony נכשל (קוד 100): E: dpkg failed"
    assert [ln for ln in lines if ln.startswith("noise")] == [f"noise{i}" for i in range(4, 13)], "the last ten lines of apt, E: line included"
    assert f"שעון: {why} — חוזר ל-systemd-timesyncd" in lines
    assert lines[-1] == f"החלפת השעון ל-chrony נכשלה: {why} — חזר ל-systemd-timesyncd"
    assert "systemd-timesyncd" in box.installed() and "chrony" not in box.installed()


@pytest.mark.parametrize("status", ["install ok half-configured 4.6.1-3", "install ok unpacked 4.6.1-3", "install ok installed", "hold ok installed 4.6.1-3"])
def test_only_a_full_installed_status_with_a_version_counts_as_chrony_installed(tmp_path, bindir, status):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_CHRONY_STATUS=status)
    assert done.returncode == 2
    assert done.stdout.splitlines()[-1] == "החלפת השעון ל-chrony נכשלה: apt-get יצא 0, אבל chrony אינה מותקנת — חזר ל-systemd-timesyncd"


def test_apt_that_exits_0_without_chrony_goes_back(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_CHRONY_NOOP="1")
    assert done.returncode == 2
    assert done.stdout.splitlines()[-1] == "החלפת השעון ל-chrony נכשלה: apt-get יצא 0, אבל chrony אינה מותקנת — חזר ל-systemd-timesyncd"


@pytest.mark.parametrize("env, words", [
    ({"FAKE_KEEP_TS": "1"}, "systemd-timesyncd עדיין מותקנת אחרי ההחלפה (או שלא נבדק: 0)"),
    ({"FAKE_DPKG_TS_RC": "3"}, "systemd-timesyncd עדיין מותקנת אחרי ההחלפה (או שלא נבדק: 2)"),
])
def test_timesyncd_left_behind_or_not_checkable_is_a_failed_swap(tmp_path, bindir, env, words):
    box = Clock(tmp_path, bindir)
    done = box.go(**env)
    assert done.returncode in (2, 3), done.stdout
    assert f"החלפת השעון ל-chrony נכשלה: {words} — " in done.stdout.splitlines()[-1]


# --- the way back -----------------------------------------------------------------------------------------------------

BACK = "החלפת השעון ל-chrony נכשלה: chrony אינו enabled — לא יעלה באתחול"


def test_a_way_back_that_fails_in_apt_says_the_code_and_the_last_line(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_UNSYNCED="1", FAKE_APT_TS_RC="100", FAKE_NOISE_TS="12")
    assert done.returncode == 3
    assert [ln for ln in box.lines(done) if ln.startswith("noise")] == [f"noise{i}" for i in range(4, 13)]
    why = "chrony לא הסתנכרן תוך 1 ש' (systemd-timesyncd היה מסונכרן)"
    assert done.stdout.splitlines()[-1] == (
        f"החלפת השעון ל-chrony נכשלה: {why} — וגם החזרה ל-systemd-timesyncd נכשלה: "
        "apt-get install systemd-timesyncd נכשל (קוד 100): E: Unable to locate. השרת בלי שעון מנוהל")


@pytest.mark.parametrize("env, broke", [
    ({"FAKE_TS_NOOP": "1"}, "systemd-timesyncd אינה מותקנת אחרי apt-get"),
    ({"FAKE_ENABLE_RC": "1"}, "systemd-timesyncd לא הופעלה: enable broke"),
    ({"FAKE_RESTART_RC": "1"}, "systemd-timesyncd לא הופעלה: restart broke"),
    ({"FAKE_TS_INACTIVE": "1"}, "systemd-timesyncd אינה active"),
    ({"FAKE_CHRONY_STUCK": "1"}, "chrony עדיין רץ ליד systemd-timesyncd"),
])
def test_every_step_of_the_way_back_that_fails_has_its_own_words(tmp_path, bindir, env, broke):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_UNSYNCED="1", **env)
    assert done.returncode == 3, done.stdout
    assert done.stdout.splitlines()[-1].endswith(f"וגם החזרה ל-systemd-timesyncd נכשלה: {broke}. השרת בלי שעון מנוהל")


def test_chrony_that_is_still_running_after_the_way_back_is_stopped_and_that_is_enough(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_UNSYNCED="1", FAKE_CHRONY_ACTIVE="1")
    assert done.returncode == 2 and (tmp_path / "chrony.stopped").exists()
    assert done.stdout.splitlines()[-1].endswith("חזר ל-systemd-timesyncd")


# --- waiting for the clock ----------------------------------------------------------------------------------------------

def test_the_wait_is_as_long_as_asked_and_asks_once_a_second(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    began = time.monotonic()
    done = box.go(FAKE_UNSYNCED="1", IMAGESRV_CLOCK_WAIT="3")
    took = time.monotonic() - began
    assert done.returncode == 2 and "chrony לא הסתנכרן תוך 3 ש' (systemd-timesyncd היה מסונכרן)" in done.stdout
    assert took >= 3
    asked = [r for r in (tmp_path / "calls.log").read_text(encoding="utf-8").splitlines() if r.startswith("chronyc") and "tracking" in r]
    assert 3 <= len(asked) <= 12, f"one look a second, not a spin: {len(asked)}"


def test_a_clock_that_syncs_inside_the_wait_is_a_success(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_SYNC_AFTER="3", IMAGESRV_CLOCK_WAIT="30")
    assert done.returncode == 0, done.stdout
    assert done.stdout.splitlines()[-1].startswith("שעון: chrony במקום systemd-timesyncd · מקור 10.0.0.5 · מסונכרן: True · סטייה ")
    assert "chrony" in box.installed()


def test_the_one_line_the_operator_reads(tmp_path, bindir):
    box = Clock(tmp_path, bindir, ntp="NTP=10.0.0.5")
    done = box.go()
    assert done.returncode == 0, done.stdout
    assert done.stdout.splitlines()[-1] == "שעון: chrony במקום systemd-timesyncd · מקור 10.0.0.5 · מסונכרן: True · סטייה +0.100 ms"


def test_an_unknown_offset_and_no_source_are_dashes_in_the_warning_case(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    done = box.go(FAKE_UNSYNCED="1", FAKE_WAS_SYNCED="no", FAKE_NO_OFFSET="1")
    assert done.returncode == 0, done.stdout
    lines = box.lines(done)
    warning = ("אזהרה: השעון אינו מסונכרן — chrony לא הסתנכרן תוך 1 ש', וגם systemd-timesyncd לא היה מסונכרן לפני המעבר "
               "(שרת זמן נגיש? הגדרות ← כללי ← מקור השעה)")
    assert [ln for ln in lines if ln.startswith("אזהרה: ")] == [warning]
    assert lines[-1] == "שעון: chrony במקום systemd-timesyncd · מקור - · מסונכרן: False · סטייה -"


def test_a_configuration_chrony_cannot_take_goes_back(tmp_path, bindir):
    box = Clock(tmp_path, bindir)
    stuck = tmp_path / "etc-is-a-file"
    stuck.write_text("x", encoding="utf-8")
    done = box.go(IMAGESRV_CHRONY_ETC=posix(stuck))
    assert done.returncode == 2
    assert "ההגדרה של chrony לא הוחלה: " in done.stdout.splitlines()[-1]


# --- the evidence at the end ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("env, why", [
    ({"FAKE_ENABLED": "disabled"}, "chrony אינו enabled — לא יעלה באתחול"),
    ({"FAKE_ENABLED": "enabled-runtime"}, "chrony אינו enabled — לא יעלה באתחול"),
    ({"FAKE_ENABLED": "static"}, "chrony אינו enabled — לא יעלה באתחול"),
    ({"FAKE_TS_ACTIVE": "1"}, "systemd-timesyncd עדיין active"),
])
def test_the_final_evidence_is_enabled_and_the_old_clock_stopped(tmp_path, bindir, env, why):
    box = Clock(tmp_path, bindir, ntp="NTP=10.0.0.5")
    done = box.go(**env)
    assert done.returncode in (2, 3), done.stdout
    assert f"החלפת השעון ל-chrony נכשלה: {why} — " in done.stdout.splitlines()[-1]
    assert box.setting() is None, "nothing is saved for a swap that was rolled back"


def test_both_directories_are_required():
    for args in ([], ["only-one"]):
        got = subprocess.run(["bash", str(SWAP), *args], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL,
                             timeout=60, check=False)
        assert got.returncode != 0 and "usage: timesync-swap.sh <repo-dir> <pool-dir> [apt-option ...]" in got.stderr
