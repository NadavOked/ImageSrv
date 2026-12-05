"""#4638 + #4641 (F1, F2, F3): ה-drain של מקלט החתיכות אינו נחסם על דיסק.

`ended` הוא דיווח של **המחשב**, והשרת מחכה לו 330 שניות. לפני התיקון התהליכון הראשי של המקלט עצמו
היה זה שנתקע: ב-`fsync` האחרון (F1), ב-`pthread_join` של ה-flusher כשהכותב כבר איפס את השעון המשותף (F2),
ובתקרה של 180 שניות **לכל דיסק** בזה אחר זה (F3). מגירה אחת איטית הפילה את `ended` של כל המחשב.

המקלט והשולח הם התהליכים האמיתיים. "הדיסק" הוא קובץ, ו-`LD_PRELOAD` מחליף את `fsync`, ‏`fdatasync` ו-`pwrite`
**לקובץ אחד בלבד**: השכנה שלו אינה מושפעת, וזה בדיוק מה שנבדק.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

import chunkcast_rig as C
from native import requires_native

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")

DISK_FAULTS = """
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <unistd.h>
#include <stdio.h>

/* does fd name the file in `var`? (a comma list) */
static int named(int fd, const char *var)
{
    char link[64], path[4096], *list = getenv(var), *p, *e;
    ssize_t len;
    size_t n;
    if (!list) return 0;
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    len = readlink(link, path, sizeof path - 1);
    if (len <= 0) return 0;
    path[len] = 0;
    for (p = list; *p; p = e + (*e == ',')) {
        e = strchr(p, ',');
        if (!e) e = p + strlen(p);
        n = (size_t)(e - p);
        if (n == (size_t)len && !strncmp(p, path, n)) return 1;
    }
    return 0;
}

int fsync(int fd)
{
    static int (*real)(int);
    if (!real) real = dlsym(RTLD_NEXT, "fsync");
    if (named(fd, "CHUNK_TEST_FSYNC_HANGS")) for (;;) sleep(3600);
    return real(fd);
}

int fdatasync(int fd)
{
    static int (*real)(int);
    if (!real) real = dlsym(RTLD_NEXT, "fdatasync");
    if (named(fd, "CHUNK_TEST_FDATASYNC_HANGS")) for (;;) sleep(3600);
    return real(fd);
}

ssize_t pwrite(int fd, const void *buf, size_t n, off_t off)
{
    static ssize_t (*real)(int, const void *, size_t, off_t);
    if (!real) real = dlsym(RTLD_NEXT, "pwrite");
    if (named(fd, "CHUNK_TEST_SLOW")) usleep((useconds_t)atoi(getenv("CHUNK_TEST_SLOW_MS")) * 1000);
    return real(fd, buf, n, off);
}
"""


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("chunkcast-bin"))


@pytest.fixture(scope="module")
def faults(tmp_path_factory):
    root = tmp_path_factory.mktemp("faults")
    src, so = root / "faults.c", root / "faults.so"
    src.write_text(DISK_FAULTS, encoding="ascii")
    built = subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", str(so), str(src),
                            "-ldl"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    return so


def _pass(cc, img, tmp_path, targets, env, *, extra=()):
    """One receiver, one sender on loopback. Returns (receiver, seconds from the sender's end to the receiver's)."""
    session, port, state = C.new_session(), C.free_port(), tmp_path / "state"
    r = C.recv(cc, img, targets, f"127.0.0.1:{port}", session, state, tag=tmp_path / "recv", env=env, extra=extra)
    s = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp_path / "send")
    assert s.wait() == 0, s.log()
    sent = time.monotonic()
    rc = r.wait(60)
    return r, rc, time.monotonic() - sent, state


def test_a_last_fsync_that_never_returns_fails_that_drive_alone_and_the_receiver_still_ends(cc, faults, tmp_path):
    """F1: ה-fsync האחרון רץ בתהליכון הראשי של ה-drain, בלי שעון. כאן ה-flush התקופתי כבוי (`--sync-ms` ענק),
    כך ש-fsync האחרון הוא ה-flush היחיד של המגירה התקועה. היא נכשלת בשמה אחרי התקרה, השכנה שלה עמידה בשלמותה,
    והמקלט כותב את הפסק ויוצא -- כלומר `ended` של המחשב מדווח."""
    img = C.build(tmp_path / "img", cc / "fanout", noisy=(0, 2))
    good, stuck = img.blank(tmp_path / "good.disk"), img.blank(tmp_path / "stuck.disk")
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_FSYNC_HANGS": str(stuck), "CHUNKCAST_WRITE_STALL_MS": "3000"}
    r, rc, _took, state = _pass(cc, img, tmp_path, [good, stuck], env, extra=("--sync-ms", "600000"))
    assert rc == 0, r.log()
    got = C.state_of(state)
    assert got[str(good)] == {"alive": True, "durable": set(range(img.n)), "reason": ""}
    assert got[str(stuck)]["alive"] is False and "not waited for" in got[str(stuck)]["reason"], got[str(stuck)]
    assert "pass complete" in r.out.read_text(), r.log()
    assert good.read_bytes() == img.expected()


def test_a_flush_that_never_returns_is_not_hidden_by_the_writer_finishing_a_fast_write(cc, faults, tmp_path):
    """F2: `busy_ms` היה שדה אחד לכותב ול-flusher. כותב ש"סיים" כתיבה מהירה איפס אותו בזמן ש-fdatasync של
    ה-flusher עוד היה תקוע, וה-drain יצא מהלולאה ונתקע על `pthread_join(flusher)` לנצח. עכשיו לכל תהליכון
    שעון משלו, והמגירה התקועה נכשלת בשמה."""
    img = C.build(tmp_path / "img", cc / "fanout", noisy=(0, 2))
    good, stuck = img.blank(tmp_path / "good.disk"), img.blank(tmp_path / "stuck.disk")
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_FDATASYNC_HANGS": str(stuck), "CHUNKCAST_WRITE_STALL_MS": "3000"}
    r, rc, _took, state = _pass(cc, img, tmp_path, [good, stuck], env)
    assert rc == 0, r.log()
    got = C.state_of(state)
    assert got[str(good)] == {"alive": True, "durable": set(range(img.n)), "reason": ""}
    assert got[str(stuck)]["alive"] is False and "not waited for" in got[str(stuck)]["reason"], got[str(stuck)]
    assert good.read_bytes() == img.expected()


def test_two_slow_drives_share_one_drain_ceiling_not_one_each(cc, faults, tmp_path):
    """F3: תקרת ה-drain (`stall + grace`) חושבה מחדש לכל יעד בזה אחר זה: שני דיסקים איטיים = פעמיים התקרה, ו-`ended`
    מגיע אחרי שהשרת ויתר. כאן כל כתיבה אורכת 3 שניות (פחות מ-stall, ולכן אף כתיבה אינה "תקועה"), ו-6 החתיכות
    דורשות 18 שניות לכל דיסק. התקרה היא 5+2 שניות **לשניהם יחד**: ה-drain נגמר תוך ~7 שניות, לא ~14."""
    raw = C.build(tmp_path / "img", cc / "fanout", kind="raw", noisy=(), chunks=6, name="p2.msr.pcl.zst")
    a, b = raw.blank(tmp_path / "a.disk"), raw.blank(tmp_path / "b.disk")
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_SLOW": f"{a},{b}", "CHUNK_TEST_SLOW_MS": "3000",
           "CHUNKCAST_WRITE_STALL_MS": "5000", "CHUNKCAST_DRAIN_GRACE_MS": "2000"}
    r, rc, took, state = _pass(cc, raw, tmp_path, [a, b], env)
    assert rc == 5, r.log()                     # no target is left: both were failed by name
    got = C.state_of(state)
    assert all(not got[str(t)]["alive"] and "not waited for" in got[str(t)]["reason"] for t in (a, b)), got
    assert took < 10, f"the drain took {took:.1f}s after the sender: one ceiling a drive, in turn (7s for both, 14s in turn)"
