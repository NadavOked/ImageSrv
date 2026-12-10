"""#3534: the feedback's decrease (x0.8 on every 100 ms decision that sees a bad receiver) as an opt-in, damped one.

`CHUNKCAST_FB_DEC_GAP_MS` is the least time between two decreases; unset, the sender is today's, decision for decision.
Like test_chunkcast_feedback.py: the real sender, and a receiver that is synthetic TRF1 reports. The assertions are about the
ORDER of the sender's decisions, never about how many fit in a time.
"""
from __future__ import annotations

import socket
import struct
import threading
import time

import pytest

import chunkcast_rig as C
from native import requires_native

pytestmark = requires_native("gcc", "zstd", posix=True, why="real chunkcast UDP")
REPORT = struct.Struct(">IBBHQIIQQQQ")
START, MIN, MAX = 400_000, 100_000, 800_000
KNOB = "CHUNKCAST_FB_DEC_GAP_MS"
# #5122: the sender's own run is paced by its disk and its CPU, so how long it lasts is the machine's (6.8 s here, 16 s on the
# loaded Testrunner: 7 decreases and the floor, with ~6 s of its stalls forgiven in the `sendstats` line). Nothing below counts
# what fits in that time; the wait for the end is only a ceiling, above any slow run and below a hang.
RUN_CEILING_S = 240


@pytest.fixture(scope="module")
def cc(tmp_path_factory):
    return C.build_binaries(tmp_path_factory.mktemp("gap-bin"))


@pytest.fixture(scope="module")
def img(cc, tmp_path_factory):
    return C.build(tmp_path_factory.mktemp("gap-img"), cc / "fanout", kind="raw", chunks=48, noisy=())


def sender(cc, img, tmp_path, backlog, gap, *, expect=0):
    """One sender against a receiver that says `backlog` (always over FB_HIGH) every 25 ms."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    control, session = C.free_port(), C.new_session()
    stop = threading.Event()

    def feed():
        packet = REPORT.pack(0x54524631, 1, 0, 3, int(session, 16), 1, 0, 1, 0, backlog, 0)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            while not stop.wait(0.025):
                sock.sendto(packet, ("127.0.0.1", control))

    thread = threading.Thread(target=feed)
    thread.start()
    # #5122: when the test first saw each decision line (the sender flushes one per decision). The gap is a time, and the test
    # needs the time between two decisions, not only their order: a sender that stalled for longer than the gap is allowed
    # a decrease at its next decision, with no damped one in between.
    stamps: list[tuple[float, str]] = []
    out_file = tmp_path / "send.out"

    def watch():
        seen = 0
        while True:
            over = stop_watch.is_set()                        # one more pass after the sender ended: the lines it left
            lines = (out_file.read_text(errors="replace") if out_file.exists() else "").split(chr(10))[:-1]
            now = time.monotonic()
            stamps.extend((now, x.split()[2]) for x in lines[seen:] if x.startswith("rate "))
            seen = len(lines)
            if over:
                return
            time.sleep(0.02)

    stop_watch = threading.Event()
    watcher = threading.Thread(target=watch)
    watcher.start()
    env = {k: v for k, v in C.ENV.items() if k != KNOB}
    if gap is not None:
        env[KNOB] = gap
    run = C._spawn([str(cc / "chunkcast"), "send", "--to", f"127.0.0.1:{C.free_port()}", "--session", session,
                    "--part", "3", "--pass", "1", "--index", str(img.idx), "--file", str(img.file), "--kbps", "80000",
                    "--write-kbps", str(START), "--lead-ms", "0", "--tail-ms", "0", "--control-port", str(control),
                    "--rate-min", str(MIN), "--rate-max", str(MAX)], tmp_path / "send", env)
    try:
        assert run.wait(RUN_CEILING_S) == expect, run.log()
        stop_watch.set()
        watcher.join(5)
        run.stamps = stamps
        return run
    finally:
        stop.set()
        stop_watch.set()
        thread.join(2)
        watcher.join(5)
        if run.process.poll() is None:
            run.process.kill()
            run.process.wait()


def decisions(run):
    return [(int(x.split()[1]), x.split()[2]) for x in run.out.read_text().splitlines() if x.startswith("rate ")]


def lowered(reason):
    return reason in ("decrease", "retract")


def adjacent_decreases(run):
    seq = [reason for _, reason in decisions(run)]
    return sum(1 for a, b in zip(seq, seq[1:]) if lowered(a) and lowered(b))


def test_today_a_receiver_that_stays_bad_is_lowered_on_every_decision(cc, img, tmp_path):
    """The control of the next test: without the knob, decisions in a row lower the rate (x0.8 each) down to the minimum."""
    run = sender(cc, img, tmp_path, 8 * C.CH, None)
    assert adjacent_decreases(run) >= 3, run.log()
    assert min(rate for rate, _ in decisions(run)) == MIN, run.log()
    # #3556 added a `fb_damped=<n>` counter to the stats line: the knob line and the decision reason are what must be absent
    assert not any(l.startswith("fb_damp ") for l in run.out.read_text().splitlines()), run.log()
    assert "damped" not in [reason for _, reason in decisions(run)], run.log()


def too_close_decreases(run, gap_ms):
    """Two decisions in a row that both lowered the rate, less than most of the gap apart. In order alone a decrease right after
    a decrease is also what a sender that stalled for longer than the gap does at its next decision (#5122: the loaded Testrunner
    stalled it for seconds), and that is allowed -- so the pair is judged by the time between them, as the test saw it. A sender
    that ignores the gap decides every 100 ms; the margin is the time between the two lines being seen, not the sender's own."""
    return sum(1 for (t0, a), (t1, b) in zip(run.stamps, run.stamps[1:])
               if lowered(a) and lowered(b) and (t1 - t0) * 1000 < gap_ms * 0.8)


def test_with_a_gap_a_decrease_is_never_followed_by_another_at_once_and_the_rate_never_rises(cc, img, tmp_path):
    run = sender(cc, img, tmp_path, 8 * C.CH, "1500")
    seq = decisions(run)
    assert [reason for _, reason in seq] == [reason for _, reason in run.stamps], run.log()   # the stamps are these decisions
    assert "fb_damp gap_ms=1500" in run.out.read_text().splitlines(), run.log()
    # #5122: the first three decreases and what came between them. How many more fit before the sender ends is the machine's
    # time, not the knob's: on a slow disk the run went on to a 7th decrease, which is the floor (x0.8 each) -- and the old
    # `min(rates) > MIN` over the whole run failed on that. The rate after the k-th decrease is START x 0.8^k, exactly.
    ends = [n for n, (_, reason) in enumerate(seq) if reason == "decrease"]
    assert len(ends) >= 3, run.log()
    seq = seq[:ends[2] + 1]
    reasons = [reason for _, reason in seq]
    assert too_close_decreases(run, 1500) == 0, run.log()
    assert reasons.count("decrease") == 3 and "damped" in reasons, run.log()      # lowered again, but not at once
    assert "increase" not in reasons, run.log()                                   # damped is not a healthy decision either
    rates = [rate for rate, _ in seq]
    assert all(a >= b for a, b in zip(rates, rates[1:])), run.log()
    assert [rate for rate, reason in seq if reason == "decrease"] == [320_000, 256_000, 204_800], run.log()   # damped did not lower it too
    assert all(rate == before for (rate, reason), before in zip(seq[1:], rates) if reason == "damped"), run.log()


@pytest.mark.parametrize("gap", ["0", "10001", "abc", ""])
def test_a_gap_that_is_not_a_number_of_milliseconds_is_refused_not_ignored(cc, img, tmp_path, gap):
    run = sender(cc, img, tmp_path, 0, gap, expect=2)
    assert "nothing is started" in run.log() and not decisions(run), run.log()
