"""#4999 (S2, S3, S5, S7 מביקורת 'פעולה חוסמת בלי שעון', ילד של #4641): ארבעת החשודים הוכחו בקוד חי, וכל אחד תוקן.

הביקורת (`lab/ledger/engine-unbounded-blocking-audit-1202.md`) סימנה אותם "חשודים": הנתיב קיים בקוד, אבל לא הוכח
שדיסק או כרטיס תקוע מגיע אליו. כאן כל אחד מהם **מופעל** על התהליך האמיתי (`chunkcast`), ו-"הדיסק" או "הכרטיס" הוא
`LD_PRELOAD` שמחליף קריאת מערכת אחת, **לקובץ אחד בלבד** (כמו `test_chunkcast_drain_clock_4638.py`).

* S2 -- `pread` מדיסק המקור של `--device` נעשה בקריאה אחת של 4MiB בלי `cc_keepalive`: מקלט שקיבל חבילה אחרונה
  לפני שנייה אחת ממתין למה שהשולח קורא. עכשיו הקריאה בפרוסות, ובין פרוסה לפרוסה ה-ANNOUNCE ממשיך.
* S3 -- לולאת `sendmmsg` על `ENOBUFS` בלי תקרה: שולח שהכרטיס שלו לא מתרוקן לא יוצא לעולם. עכשיו `--stall-s` בלי
  חבילה אחת = `send` יוצא 1 ואומר למה. (`_wait_pass` בשרת ממתין לתהליך הזה בלי timeout, וזה נכון: מעבר מלא של
  תמונה גדולה נמשך שעות, ולכן התקרה היא של השולח, שרואה אם משהו זז.)
* S5 -- `serve` עם `--until-s`: ה-`pread` של `cs_frame` בלי שעון תפס את הפורט אחרי הסיום. עכשיו `alarm` של סיום+2.
* S7 -- מאגר ה-buffers היה `ntg * qcap + nver + 1`, בלי החתיכה שהכותב מחזיק ביד: שני דיסקים שנעצרו בחתיכות שונות
  החזיקו את כולו, והתהליכון שמחכה לו הוא זה שבודק את השעונים (`cc_watch`), כך ששום דיסק לא נכשל.
"""

from __future__ import annotations

import socket
import subprocess
import threading
import time
from pathlib import Path

import pytest

import chunkcast_rig as C
from native import requires_native
from test_chunkcast_stdin_3161 import PART, TOKEN, TOKEN_HEADER, _device_args, chunkcut, cut_disk  # noqa: F401

pytestmark = requires_native("gcc", "zstd", posix=True, why="chunkcast צריך gcc, libzstd ו-zstd")

FAULTS = r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

static int named(int fd, const char *var)
{
    char link[64], path[4096], *want = getenv(var);
    ssize_t len;
    if (!want) return 0;
    snprintf(link, sizeof link, "/proc/self/fd/%d", fd);
    len = readlink(link, path, sizeof path - 1);
    if (len <= 0) return 0;
    path[len] = 0;
    return !strcmp(path, want);
}

static void nap_ns(unsigned long long ns)
{
    struct timespec t = { (time_t)(ns / 1000000000ULL), (long)(ns % 1000000000ULL) };
    while (nanosleep(&t, &t) && errno == EINTR) {}
}

/* a disk that answers, slowly: `CHUNK_TEST_PREAD_US_PER_MIB` microseconds for each MiB asked of the file */
static ssize_t slow_pread(const char *sym, int fd, void *buf, size_t n, off_t off)
{
    static ssize_t (*real)(int, void *, size_t, off_t);
    if (!real) real = dlsym(RTLD_NEXT, sym);
    if (named(fd, "CHUNK_TEST_PREAD_SLOW"))
        nap_ns((unsigned long long)n * strtoull(getenv("CHUNK_TEST_PREAD_US_PER_MIB"), NULL, 10) * 1000ULL / (1 << 20));
    return real(fd, buf, n, off);
}
ssize_t pread(int fd, void *buf, size_t n, off_t off) { return slow_pread("pread", fd, buf, n, off); }
ssize_t pread64(int fd, void *buf, size_t n, off_t off) { return slow_pread("pread64", fd, buf, n, off); }

/* a card whose queue never empties */
int sendmmsg(int fd, struct mmsghdr *v, unsigned int n, int flags)
{
    static int (*real)(int, struct mmsghdr *, unsigned int, int);
    if (!real) real = dlsym(RTLD_NEXT, "sendmmsg");
    if (getenv("CHUNK_TEST_ENOBUFS")) { errno = ENOBUFS; return -1; }
    return real(fd, v, n, flags);
}

/* a drive that never returns from a write: the file in HANGS from the first one, the file in HANGS_AFTER after N */
ssize_t pwrite(int fd, const void *buf, size_t n, off_t off)
{
    static ssize_t (*real)(int, const void *, size_t, off_t);
    static int calls;
    if (!real) real = dlsym(RTLD_NEXT, "pwrite");
    if (named(fd, "CHUNK_TEST_PWRITE_HANGS")) for (;;) sleep(3600);
    if (named(fd, "CHUNK_TEST_PWRITE_HANGS_AFTER") && __atomic_add_fetch(&calls, 1, __ATOMIC_SEQ_CST) > atoi(getenv("CHUNK_TEST_PWRITE_N")))
        for (;;) sleep(3600);
    return real(fd, buf, n, off);
}
"""


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("block4999-bin"))


@pytest.fixture(scope="module")
def faults(tmp_path_factory):
    root = tmp_path_factory.mktemp("faults4999")
    src, so = root / "faults.c", root / "faults.so"
    src.write_text(FAULTS, encoding="ascii")
    built = subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", str(so), str(src),
                            "-ldl"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    assert built.returncode == 0, built.stderr
    return so


def _reap(run: C.Run) -> None:
    if run.process.poll() is None:
        run.process.kill()
    run.process.wait(10)


def _send_device_cmd(cc: Path, img: C.Image, disk: Path, addr: str, tag: Path, *extra: str) -> list[str]:
    listed = tag.with_suffix(".chunks")
    listed.write_text("1-1\n", encoding="ascii")
    return [str(cc / "chunkcast"), "send", "--to", addr, "--session", C.new_session(), "--part", str(PART),
            "--pass", "2", *_device_args(img, disk), "--chunks-file", str(listed), "--kbps", "80000",
            "--write-kbps", "800000", "--lead-ms", "200", "--tail-ms", "500", *extra]


# ---- S2 ------------------------------------------------------------------------------------------------------------

def test_a_slow_device_read_does_not_silence_the_stream_for_the_whole_chunk(cc, chunkcut, faults, tmp_path):  # noqa: F811
    """S2: הדיסק עונה בשנייה ל-MiB, וחתיכה היא 4MiB. לפני התיקון: קריאה אחת, 4 שניות בלי חבילה אחת (ה-`stall-s` של
    כל מקלט רץ בינתיים). עכשיו קריאה בפרוסות של 256KiB, וה-ANNOUNCE יוצא בכל שנייה. נמדד: המרווח הארוך ביותר בין
    שתי חבילות שהגיעו לשקע של המקלט."""
    img, disk = cut_disk(tmp_path / "cut", cc, chunkcut, "raw")
    sink = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sink.bind(("127.0.0.1", 0))
    sink.settimeout(0.2)
    stamps: list[float] = []
    stop = threading.Event()

    def listen() -> None:
        while not stop.is_set():
            try:
                sink.recvfrom(65536)
            except OSError:
                continue
            stamps.append(time.monotonic())

    thread = threading.Thread(target=listen, daemon=True)
    thread.start()
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_PREAD_SLOW": str(disk), "CHUNK_TEST_PREAD_US_PER_MIB": "1000000"}
    sent = C._spawn(_send_device_cmd(cc, img, disk, f"127.0.0.1:{sink.getsockname()[1]}", tmp_path / "send"),
                    tmp_path / "send", env=env)
    try:
        assert sent.wait(40) == 0, sent.log()
    finally:
        _reap(sent)
        stop.set()
        thread.join(5)
        sink.close()
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    assert len(stamps) > 5 and gaps, stamps
    assert max(gaps) < 2.2, f"a silence of {max(gaps):.1f}s on the wire while the device was read"


# ---- S3 ------------------------------------------------------------------------------------------------------------

def test_a_send_whose_socket_takes_nothing_gives_the_pass_up_at_the_ceiling(cc, faults, tmp_path):
    """S3: `sendmmsg` על `ENOBUFS` בלי תקרה. כאן הוא מחזיר ENOBUFS תמיד, ו-`--stall-s 2` הוא התקרה: `send` יוצא 1 ואומר
    למה, תוך שניות. לפני התיקון הלולאה לא נגמרה והבדיקה נפלה על 'still running'."""
    img = C.build(tmp_path / "img", cc / "fanout", noisy=(0,))
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_ENOBUFS": "1"}
    sent = C._spawn([str(cc / "chunkcast"), "send", "--to", f"127.0.0.1:{C.free_port()}", "--session", C.new_session(),
                     "--part", "3", "--pass", "1", "--index", str(img.idx), "--file", str(img.file), "--kbps", "80000",
                     "--write-kbps", "800000", "--lead-ms", "200", "--tail-ms", "500", "--stall-s", "2"],
                    tmp_path / "send", env=env)
    try:
        began = time.monotonic()
        rc = sent.wait(25)
        took = time.monotonic() - began
    finally:
        _reap(sent)
    assert rc == 1 and took < 15, (rc, took, sent.log())
    assert "took no packet for 2s" in sent.err.read_text(), sent.log()


def test_a_socket_that_takes_packets_again_resets_the_clock(cc, tmp_path):
    """הצד השני של התקרה: שליחה רגילה, בלי תקלה, עם `--stall-s 1`, מסתיימת 0. הלולאה לא נחתכת כשהכרטיס עובד."""
    img = C.build(tmp_path / "img", cc / "fanout", noisy=(0, 2))
    port, session = C.free_port(), C.new_session()
    state = tmp_path / "state"
    target = img.blank(tmp_path / "a.disk")
    r = C.recv(cc, img, [target], f"127.0.0.1:{port}", session, state, tag=tmp_path / "recv")
    s = C.send(cc, img, f"127.0.0.1:{port}", session, tag=tmp_path / "send", extra=("--stall-s", "1"))
    try:
        assert s.wait() == 0, s.log()
        assert r.wait() == 0, r.log()
    finally:
        _reap(s)
        _reap(r)


# ---- S5 ------------------------------------------------------------------------------------------------------------

def test_a_frame_server_inside_a_stuck_read_still_ends_at_its_until(cc, chunkcut, faults, tmp_path):  # noqa: F811
    """S5: `--until-s` נבדק בין חתיכות, וה-`pread` של `cs_frame` בלי שעון. כאן הדיסק עונה ב-100 שניות ל-MiB, ובקשה
    אחת תופסת את השרת בקריאה. `--until-s 2`: השרת יוצא (0) תוך שניות. לפני התיקון הוא נשאר תקוע בקריאה."""
    img, disk = cut_disk(tmp_path / "cut", cc, chunkcut, "raw")
    token_file = tmp_path / "serve.token"
    token_file.write_text(TOKEN + "\n", encoding="ascii")
    port = C.free_port()
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_PREAD_SLOW": str(disk), "CHUNK_TEST_PREAD_US_PER_MIB": "100000000"}
    server = C._spawn([str(cc / "chunkcast"), "serve", "--listen", f"127.0.0.1:{port}", "--token-file", str(token_file),
                       *_device_args(img, disk), "--until-s", "2", "--read-mibs", "100", "--allow", "127.0.0.1"],
                      tmp_path / "serve", env=env)
    try:
        server.wait_for("serving")
        first, last = img.offsets[1], img.offsets[1] + img.zlens[1] - 1

        def ask() -> None:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=20) as link:
                    link.sendall(f"GET / HTTP/1.1\r\nHost: x\r\nRange: bytes={first}-{last}\r\n"
                                 f"{TOKEN_HEADER}: {TOKEN}\r\n\r\n".encode())
                    link.recv(1)
            except OSError:
                pass

        asker = threading.Thread(target=ask, daemon=True)
        asker.start()
        began = time.monotonic()
        rc = server.wait(20)
        took = time.monotonic() - began
    finally:
        _reap(server)
    assert rc == 0 and took < 12, (rc, took, server.log())


# ---- S7 ------------------------------------------------------------------------------------------------------------

def test_two_drives_that_stop_at_different_chunks_do_not_starve_the_buffers_before_either_is_failed(cc, faults, tmp_path):
    """S7: A לא חוזר מהכתיבה הראשונה, B נעצר אחרי 12 כתיבות. A מחזיק את החתיכות 0-8 (אחת בכתיבה ו-8 בתור), B את
    12-20, ולמאגר (`ntg * qcap + nver + 1` = 18) לא נשאר buffer לחתיכה 21. התהליכון הראשי של apply הוא זה שבודק את
    השעונים, והוא ממתין למאגר: אף דיסק לא נכשל והתהליך לא נגמר. עכשיו הכותב שביד נספר, ושני הדיסקים נכשלים בשמם
    (`CHUNKCAST_WRITE_STALL_MS=3000`) והתהליך יוצא 5 (`no-target`)."""
    img = C.build(tmp_path / "img", cc / "fanout", kind="raw", noisy=(), chunks=22)
    assert img.n == 22
    a, b = img.blank(tmp_path / "a.disk"), img.blank(tmp_path / "b.disk")
    env = {**C.ENV, "LD_PRELOAD": str(faults), "CHUNK_TEST_PWRITE_HANGS": str(a), "CHUNK_TEST_PWRITE_HANGS_AFTER": str(b),
           "CHUNK_TEST_PWRITE_N": "12", "CHUNKCAST_WRITE_STALL_MS": "3000"}
    state = tmp_path / "state"
    run = C.apply(cc, img, [a, b], state, 0, img.n, b"".join(img.frame(k) for k in range(img.n)), tag=tmp_path / "apply",
                  env=env, seconds=60)
    try:
        assert run.process.returncode == 5, run.log()
    finally:
        _reap(run)
    got = C.state_of(state)
    for disk in (a, b):
        assert got[str(disk)]["alive"] is False and "not waited for" in got[str(disk)]["reason"], got[str(disk)]
