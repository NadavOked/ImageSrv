"""#5411: `priority.read_back` declares the sender "settled" only when `/proc/<pid>/comm` is the tool's own name.

`test_the_sender_the_kernel_runs_is_read_back_as_lowered` failed once in 3921 in the public gate (shard 8/8, 3.12, 12/12) with
`touch sender priority applied: ms=0 tool=sh nice=0 ionice=0/0 settled=true match=false`. The loop waited while `comm` was `nice`
or `ionice` and called anything else settled. Right after the fork, and before the first exec, `comm` is the PARENT's name
(`python3`): not `nice`, so "settled" at 0 ms, and the nice and the ioprio were read before anything had applied them. The server
would have written "not lowered" for a sender that was about to be lowered; the other way round (a "lowered" for a sender that was not)
cannot come from this, because `match=true` also needs nice == 10 and ionice == 2/7 from the read itself.

Reproduced with one variable: a real `nice ... ionice ... sh` chain forked by hand, the parent reading at once, the child exec-ing after
a delay (0 s and 0.3 s both gave `nice=0 ionice=0/0 settled=true match=false` on the old code). `subprocess.Popen` 1500 times in a row,
unloaded, never showed it (0 of 1500); the window is the time `Popen` can return before the child's `comm` is updated, so it depends on
the load of the runner.

The three offline tests drive `read_back` with a `comm` that goes through the parent's name first, exactly like the kernel; the last test
runs the real chain.
"""

import os
import shutil
import sys
import time

import pytest

from server.system import priority

PARENT = "python3"


class Kernel:
    """A `comm`, a nice and an ioprio that move together, one step per `comm` read: `stages` is what `comm` says in turn.
    The nice and the ioprio are applied only once `comm` says the chain has reached the tool (`applied_from`)."""

    def __init__(self, stages, applied_from):
        self.stages, self.applied_from, self.reads = list(stages), applied_from, 0

    def comm(self, pid):
        name = self.stages[min(self.reads, len(self.stages) - 1)]
        self.reads += 1
        return name

    def applied(self) -> bool:
        return self.reads - 1 >= self.applied_from

    def getpriority(self, which, pid):
        return priority.NICE if self.applied() else 0

    def syscall(self, *args):
        return (priority.IO_CLASS << 13 | priority.IO_LEVEL) if self.applied() else 0


@pytest.fixture()
def notes(monkeypatch):
    got = []
    monkeypatch.setattr(priority.touch, "note", lambda name, started, **fields: got.append((name, fields)))
    return got


def _applied_line(notes) -> dict:
    [fields] = [fields for name, fields in notes if name == "sender priority applied"]
    return fields


def _read(pid, tool, kernel, notes, **kw):
    priority.read_back(pid, tool, comm=kernel.comm, getpriority=kernel.getpriority, syscall=kernel.syscall,
                       machine="x86_64", **kw)
    return _applied_line(notes)


def test_the_parents_name_is_not_settled_the_sender_is_read_after_its_last_exec(notes):
    kernel = Kernel([PARENT, PARENT, "nice", "ionice", "chunkcast"], applied_from=4)
    line = _read(4242, "chunkcast", kernel, notes)
    assert line["settled"] == "true" and line["match"] == "true", line
    assert line["nice"] == priority.NICE and line["ionice"] == "2/7", line
    assert kernel.reads == 5                                   # it looked at every stage, and read the values after the last


def test_a_sender_that_never_becomes_the_tool_is_not_settled_and_not_true(notes):
    kernel = Kernel([PARENT], applied_from=0)                   # the values are right, the evidence that it is the tool is not
    line = _read(4242, "chunkcast", kernel, notes, wait_s=0.05)
    assert line["settled"] == "false" and line["match"] == "unknown", line


def test_the_tool_is_matched_by_the_name_the_kernel_keeps_fifteen_characters_of(notes):
    kernel = Kernel([PARENT, "a-very-long-too"], applied_from=1)           # comm of /opt/bin/a-very-long-tool-name
    line = _read(4242, "/opt/bin/a-very-long-tool-name", kernel, notes)
    assert line["settled"] == "true" and line["match"] == "true", line


linux_with_tools = pytest.mark.skipif(
    not (sys.platform.startswith("linux") and shutil.which("nice") and shutil.which("ionice")
         and os.uname().machine in priority._IOPRIO_GET),
    reason="the read-back is the Linux kernel's, under the real nice/ionice")


@linux_with_tools
def test_a_real_chain_that_has_not_exec_ed_yet_is_waited_for(notes):
    """The experiment of #5411 itself: fork by hand, exec the real `nice ... ionice ... sh` 0.3 s later, read back at once."""
    pid = os.fork()
    if pid == 0:                                               # the child
        try:
            time.sleep(0.3)
            os.execvp(priority.BACKGROUND_PREFIX[0], [*priority.BACKGROUND_PREFIX, "sh", "-c", "sleep 30", "stand-in"])
        finally:
            os._exit(127)
    try:
        priority.read_back(pid, "sh", wait_s=10)
        line = _applied_line(notes)
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    assert line["settled"] == "true" and line["match"] == "true", line
    assert line["nice"] == priority.NICE and line["ionice"] == "2/7", line
