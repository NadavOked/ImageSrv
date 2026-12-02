"""#2220 (פרוסה 1): `server/net/hello_fw.HelloSet` -- רענון הקבוצה הדינמית של מחשבים שעשו hello, בלי nft אמיתי.

הפקודה נבנית כרשימה (לא מחרוזת shell); MAC לא קנוני מסורב לפני כל פקודה; רענון נעשה לכל היותר פעם בשליש ה-timeout;
**כשל ב-nft אינו "רועננה"** (ניסיון חוזר בדיווח הבא); `forget` אחרי טעינה מחדש של חומת האש מכריח רענון.

**בקרה שלילית:** הקובץ חדש, ולכן מוטציה במקום החזרה (ראו גוף ה-PR).
"""

from __future__ import annotations

import subprocess

import pytest

from server.net import hello_fw

MAC = "aa:bb:cc:00:11:22"


class Run:
    def __init__(self, rc=0, exc=None):
        self.calls, self.rc, self.exc = [], rc, exc

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(argv, self.rc, "", "Error: No such file or directory" if self.rc else "")


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def make(run=None, clock=None, timeout_s=600):
    return hello_fw.HelloSet(timeout_s=timeout_s, run=run or Run(), clock=clock or Clock())


def test_a_touch_adds_the_mac_with_the_timeout_as_an_argv_list():
    run = Run()
    assert make(run).touch(MAC) is None
    assert run.calls == [["nft", "add", "element", "inet", "imagesrv", "hello_macs", "{", MAC, "timeout", "600s", "}"]]


def test_a_second_touch_inside_a_third_of_the_timeout_does_not_run_nft_again():
    run, clock = Run(), Clock()
    s = make(run, clock)
    s.touch(MAC)
    clock.now += 199
    assert s.touch(MAC) is None and len(run.calls) == 1
    clock.now += 2                       # 201 s > 600/3
    assert s.touch(MAC) is None and len(run.calls) == 2


def test_each_mac_has_its_own_refresh_clock():
    run = Run()
    s = make(run)
    s.touch(MAC)
    s.touch("aa:bb:cc:00:11:23")
    assert len(run.calls) == 2


@pytest.mark.parametrize("bad", ["", "AA:BB:CC:00:11:22", "aa:bb:cc:00:11", "aa:bb:cc:00:11:22 } ; flush ruleset", None, 5])
def test_a_non_canonical_mac_is_refused_before_nft_runs(bad):
    run = Run()
    assert make(run).touch(bad)
    assert run.calls == []


def test_a_failing_nft_is_reported_and_is_not_counted_as_refreshed():
    run = Run(rc=1)
    s = make(run)
    reason = s.touch(MAC)
    assert reason and "rc=1" in reason and "hello_macs" in reason
    run.rc = 0
    assert s.touch(MAC) is None and len(run.calls) == 2          # the retry is not swallowed by the refresh interval


@pytest.mark.parametrize("exc", [OSError("no nft"), subprocess.TimeoutExpired("nft", 10)])
def test_nft_that_cannot_run_is_reported_and_never_raises(exc):
    s = make(Run(exc=exc))
    assert s.touch(MAC)
    assert MAC not in s._touched


def test_forget_forces_the_next_touch_to_reach_nft():
    run = Run()
    s = make(run)
    s.touch(MAC)
    s.forget()                           # the firewall was reloaded: `flush ruleset` emptied the set
    s.touch(MAC)
    assert len(run.calls) == 2


def test_a_timeout_too_short_to_refresh_is_refused():
    with pytest.raises(ValueError):
        hello_fw.HelloSet(timeout_s=2)
