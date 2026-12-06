"""#3127: safe_poweroff, arm_wol and finish_and_stop live in poweroff.sh, and common.sh still brings them in.

Everything that loads common.sh alone -- monitor.c's `. /usr/lib/imagesrv/common.sh && safe_poweroff`, and
the tests that source it by path -- must still find them. A split that only moved the text would pass
every other test that also sources poweroff.sh, so this one sources common.sh and nothing else.
"""

import shlex
import subprocess

from native import requires_native
from test_agent import AGENT, BASH, posix

pytestmark = requires_native(("bash", BASH))
FUNCS = ("arm_wol", "safe_poweroff", "finish_and_stop")


def _declared_after(script_head: str) -> str:
    probe = "; ".join(f"type {f} >/dev/null 2>&1 && echo {f}=yes || echo {f}=no" for f in FUNCS)
    proc = subprocess.run(
        [BASH, "-c", f'export PATH="/usr/bin:$PATH"; unset LIB_DIR; {script_head}; {probe}'],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    return proc.stdout


def test_common_alone_defines_the_power_functions():
    out = _declared_after(f". {shlex.quote(posix(AGENT / 'lib/core/common.sh'))}")
    assert out.split() == [f"{f}=yes" for f in FUNCS], out


def test_the_functions_are_not_in_common_sh_itself():
    text = (AGENT / "lib/core/common.sh").read_text(encoding="utf-8")
    assert "safe_poweroff()" not in text and "arm_wol()" not in text
    assert "safe_poweroff()" in (AGENT / "lib/core/poweroff.sh").read_text(encoding="utf-8")


def test_a_flat_lib_dir_is_used_first(tmp_path):
    (tmp_path / "poweroff.sh").write_text("arm_wol() { :; }; safe_poweroff() { :; }; finish_and_stop() { :; }\nFLAT=1\n")
    proc = subprocess.run(
        [BASH, "-c", f'export PATH="/usr/bin:$PATH"; LIB_DIR={shlex.quote(posix(tmp_path))}; '
                     f'. {shlex.quote(posix(AGENT / "lib/core/common.sh"))}; echo FLAT=$FLAT'],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
    assert proc.stdout.strip() == "FLAT=1", proc.stdout + proc.stderr
