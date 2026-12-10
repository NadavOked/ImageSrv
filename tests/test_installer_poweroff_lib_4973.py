"""#4973: the installer run from the repo loads poweroff.sh with common.sh.

`installer/imagesrv-install` sources `$AGENT_LIB_DIR/common.sh`, and common.sh looked for
`poweroff.sh` in `$LIB_DIR`, `/usr/lib/imagesrv` and `$BASH_SOURCE` only. The installer sets
none of the first and the last is empty under dash, so every run from the repo started with
"common.sh: poweroff.sh not found -- safe_poweroff is undefined" on stderr (noise that #4968 took
for a root cause). In the live ISO the libs sit flat in /usr/lib/imagesrv, so there it was found.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from agentlib import flat_lib
from test_installer_engine import LINUX_ONLY, SH, _command_shims, _machine, _run

MISSING = "poweroff.sh not found"


def _precondition() -> None:
    # The installed dir is the second place common.sh looks; on a host that has it the
    # test would pass without the fix, so it says so instead of proving nothing.
    assert not Path("/usr/lib/imagesrv/poweroff.sh").exists(), "this host has /usr/lib/imagesrv/poweroff.sh"


@LINUX_ONLY
def test_the_installer_from_the_repo_does_not_say_poweroff_sh_is_missing(tmp_path):
    _precondition()
    box = _machine(tmp_path)
    box["env"].pop("LIB_DIR", None)
    box["env"].pop("AGENT_LIB_DIR", None)   # the engine flattens agent/lib itself, as a person running it would
    _command_shims(tmp_path, box["env"])
    got = _run(box, None, "--inventory")
    assert got.returncode == 0, got.stderr
    assert MISSING not in got.stderr, got.stderr


@LINUX_ONLY
def test_common_sh_from_agent_lib_dir_defines_safe_poweroff(tmp_path):
    _precondition()
    script = 'unset LIB_DIR; AGENT_LIB_DIR=$1; . "$AGENT_LIB_DIR/common.sh"; command -v safe_poweroff'
    got = subprocess.run([SH, "-c", script, "sh", flat_lib().as_posix()], text=True, capture_output=True,
                         env={"PATH": "/usr/bin:/bin", "RUN_DIR": str(tmp_path)},
                         stdin=subprocess.DEVNULL, timeout=30)
    assert got.stdout.strip() == "safe_poweroff", got.stdout + got.stderr
    assert MISSING not in got.stderr, got.stderr
