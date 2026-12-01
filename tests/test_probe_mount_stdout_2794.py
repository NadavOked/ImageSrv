"""#2794 -- a warning that `mount` writes to stdout must not end up in the number.

`_used_bytes` (agent/lib/capture/manifest.sh) is called inside `$(...)`
(capturesink.sh, hibernation.sh). util-linux `mount` writes the btrfs
`nologreplay` warning to **stdout**; `_probe_mount` redirected only stderr, so
the warning was swallowed into the captured value. busybox `mount` (the
initramfs) does not do it, which is why it was invisible in production.

The real `_used_bytes` runs; only the leaves `mount`, `df` and `umount` are
stood in. Negative control: manifest.sh back to main -- the first test fails on
the warning line that precedes the number, the second on the one before `null`.
"""

from __future__ import annotations

from pathlib import Path

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix, sh

pytestmark = requires_native(("bash", BASH))

DF = "printf 'Filesystem 1K-blocks Used Available Use%% Mounted\n/dev/x 100 40 60 40%% /m\n'"


def used_bytes(tmp_path: Path, mount_body: str) -> str:
    run = tmp_path / "run"
    run.mkdir(parents=True, exist_ok=True)
    lib = posix(flat_lib())
    return sh(
        f"export RUN_DIR={posix(run)!r} IMAGESRV_TEST=1; "   # common.sh sets LOG_FILE=$RUN_DIR/agent.log
        f". {lib}/common.sh; . {lib}/manifest.sh; "
        f"mount() {{ {mount_body}; }}; df() {{ {DF}; }}; umount() {{ return 0; }}; "
        "_used_bytes /dev/sda3 btrfs")


def test_a_stdout_warning_of_a_successful_mount_is_not_part_of_the_number(tmp_path):
    out = used_bytes(tmp_path, "echo 'mount: warning: nologreplay is set'; return 0")
    assert out.strip() == str(40 * 1024), out


def test_a_stdout_warning_of_a_failed_mount_leaves_exactly_null(tmp_path):
    out = used_bytes(tmp_path, "echo 'mount: wrong fs type'; return 32")
    assert out.strip().splitlines()[-1] == "null" and "wrong fs type" not in out, out


def test_the_warning_is_kept_in_the_log_not_dropped(tmp_path):
    used_bytes(tmp_path, "echo 'mount: warning: nologreplay is set'; return 0")
    assert "nologreplay" in (tmp_path / "run" / "agent.log").read_text(encoding="utf-8")
