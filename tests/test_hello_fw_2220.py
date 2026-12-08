"""#2220 (פרוסה 1): `server/net/hello_fw.HelloSet` -- רענון הקבוצה הדינמית של מחשבים שעשו hello, בלי nft אמיתי.

הפקודה נבנית כרשימה (לא מחרוזת shell); MAC לא קנוני מסורב לפני כל פקודה; רענון נעשה לכל היותר פעם בשליש ה-timeout;
**כשל ב-nft אינו "רועננה"** (ניסיון חוזר בדיווח הבא); `forget` אחרי טעינה מחדש של חומת האש מכריח רענון.

**בקרה שלילית:** הקובץ חדש, ולכן מוטציה במקום החזרה (ראו גוף ה-PR).

**רענון שמרענן בפועל (07/12):** `nft add element` על כניסה קיימת אינו מרענן את ה-timeout בגרעין (נמדד, ראו `server/net/hello_fw.py`), ולכן
`touch` שולח `destroy` + `add` בטרנזקציה אחת. `FakeNft` מדמה את הסמנטיקה שנמדדה ובודק את ה-expiry שנשאר בגרעין, לא את הפקודה; הטסט
האחרון רץ מול `nft` אמיתי בתוך netns מבודד, ונדלג כשאין `nft`, הרשאות root או `os.unshare` (בשרת הבדיקות אין `nft`).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time

import pytest
from native import DECLARED_PREFIX

from server.net import hello_fw

MAC = "aa:bb:cc:00:11:22"


class Run:
    def __init__(self, rc=0, exc=None):
        self.calls, self.inputs, self.rc, self.exc = [], [], rc, exc

    def __call__(self, argv, **kw):
        self.calls.append(argv)
        self.inputs.append(kw.get("input"))
        if self.exc:
            raise self.exc
        return subprocess.CompletedProcess(argv, self.rc, "", "Error: No such file or directory" if self.rc else "")


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def make(run=None, clock=None, timeout_s=600):
    return hello_fw.HelloSet(timeout_s=timeout_s, run=run or Run(), clock=clock or Clock())


def test_a_touch_destroys_and_adds_the_mac_in_one_nft_transaction_with_the_timeout():
    run = Run()
    assert make(run).touch(MAC) is None
    assert run.calls == [["nft", "-f", "-"]]            # an argv list, never a shell string
    assert run.inputs == [f"destroy element inet imagesrv hello_macs {{ {MAC} }}\n"
                          f"add element inet imagesrv hello_macs {{ {MAC} timeout 600s }}\n"]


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


class FakeNft:
    """The kernel's set as measured on nft 1.1.3 (07/12): `add` of an existing element keeps its expiry, `destroy` removes it
    (no error when it is absent), a script is one transaction. Understands both the `nft add element ...` argv and `nft -f -`."""

    LINE = re.compile(r"^(add|destroy) element inet imagesrv hello_macs \{ (\S+)(?: timeout (\d+)s)? \}$")

    def __init__(self, clock):
        self.clock, self.expiry = clock, {}

    def __call__(self, argv, **kw):
        lines = (kw.get("input") or "").splitlines() if argv[:3] == ["nft", "-f", "-"] else [" ".join(argv[1:])]
        staged = dict(self.expiry)
        for line in filter(str.strip, lines):
            m = self.LINE.match(line)
            if not m:
                return subprocess.CompletedProcess(argv, 1, "", f"Error: cannot parse {line!r}")
            verb, mac, timeout = m.group(1), m.group(2), m.group(3)
            if verb == "destroy":
                staged.pop(mac, None)
            elif mac not in staged or staged[mac] <= self.clock():      # an expired element is gone
                staged[mac] = self.clock() + int(timeout)
        self.expiry = staged
        return subprocess.CompletedProcess(argv, 0, "", "")


def test_a_refresh_extends_the_entry_in_the_kernel_not_only_in_our_books():
    clock = Clock()
    nft = FakeNft(clock)
    s = make(nft, clock)
    assert s.touch(MAC) is None
    assert nft.expiry[MAC] == 1000 + 600
    clock.now += 201                     # past a third of the timeout: the refresh really runs
    assert s.touch(MAC) is None
    assert nft.expiry[MAC] == 1201 + 600           # the entry now lives a full timeout from the refresh


def test_a_touch_after_the_entry_expired_adds_it_again():
    clock = Clock()
    nft = FakeNft(clock)
    s = make(nft, clock)
    s.touch(MAC)
    clock.now += 700                     # the entry expired at 1600; the next report arrives at 1700
    assert s.touch(MAC) is None
    assert nft.expiry[MAC] == 1700 + 600


def _real_nft_in_a_netns() -> bool:
    return bool(shutil.which("nft")) and hasattr(os, "unshare") and getattr(os, "geteuid", lambda: 1)() == 0


@pytest.mark.skipif(not _real_nft_in_a_netns(), reason=f"{DECLARED_PREFIX}: needs nft, root and os.unshare (the test box has no nft; run in WSL)")
def test_against_the_real_nft_a_refresh_extends_the_timeout():
    """The measurement itself: a private network namespace, the real set, the real `touch`. Without the refresh the entry would
    still have ~27 s left after the 3 s wait; with it, a full 30 (nft reports whole seconds)."""
    result: dict = {}

    def work() -> None:
        try:
            os.unshare(os.CLONE_NEWNET)                      # this thread only, children inherit it
            subprocess.run(["nft", "-f", "-"], check=True, text=True, capture_output=True,
                           input="add table inet imagesrv\nadd set inet imagesrv hello_macs { type ether_addr; flags timeout; }\n")
            s = hello_fw.HelloSet(timeout_s=30)
            assert s.touch(MAC) is None
            time.sleep(3)
            s.forget()                                       # a hello long after: the one-third interval does not hold it back
            assert s.touch(MAC) is None
            listing = subprocess.run(["nft", "-j", "list", "set", "inet", "imagesrv", "hello_macs"], check=True, text=True,
                                     capture_output=True, stdin=subprocess.DEVNULL).stdout
            elems = json.loads(listing)["nftables"][1]["set"]["elem"]
            result["left"] = [e["elem"]["expires"] for e in elems if e["elem"]["val"] == MAC]
        except BaseException as exc:                         # noqa: BLE001 -- handed to the test thread
            result["error"] = exc

    t = threading.Thread(target=work)
    t.start()
    t.join(60)
    assert "error" not in result, result.get("error")
    assert result["left"] and result["left"][0] >= 29, result
