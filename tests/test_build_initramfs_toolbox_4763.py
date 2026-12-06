"""#4763 -- `tools/build_initramfs.sh`: two ways a LabRoot deploy ended without a word or with one binary at a time.

* `--skip-apt` with a toolbox binary missing on the builder (`photorec`, package testdisk) stopped the build only
  at `copy_bin`, after the compiles, as "missing binary: photorec", one binary per run. It is now said first, for
  every missing binary, with its package.
* `_tcti=$(ldconfig -p | awk '...{print $NF; exit}')` under `set -o pipefail`: awk leaves at the first match while
  ldconfig is still writing, ldconfig dies of SIGPIPE, the assignment is 141 and `set -e` ends the build with no
  message (04/12: the log ended on "compiling netwatch...", exit 141, then 1 on the same tree).

The first test runs the real script up to the check, with a PATH that holds only what it needs before then.
The second runs the real `_tcti=` line of the script under `set -euo pipefail` with an `ldconfig` that keeps writing
after the match. Not covered: a whole build (needs root, a kernel and apt).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools/build_initramfs.sh"
BASH = shutil.which("bash")
# what build_initramfs.sh runs before the --skip-apt check, with a selection file
NEEDED = ("dirname", "uname", "tr", "sed", "grep", "wc", "cat", "mkdir", "rm")


def _w(p: Path, text: str) -> None:
    p.write_bytes(text.replace("\r\n", "\n").encode())
    p.chmod(0o755)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.assertIsNotNone(BASH, "bash is required: these tests do not skip")
        self.tmp = Path(tempfile.mkdtemp(prefix="initramfs4763-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()


class SkipAptToolbox(Base):
    def setUp(self) -> None:
        super().setUp()
        for n in NEEDED:
            real = shutil.which(n)
            self.assertIsNotNone(real, n)
            (self.bin / n).symlink_to(real)
        _w(self.bin / "id", "#!/bin/bash\necho 0\n")   # the script wants root; nothing below it is reached
        self.sel = self.tmp / "sel.json"
        self.sel.write_text('{"schema": 1, "build": ["photorec", "scalpel"], "student": []}')

    def build(self, *args: str) -> subprocess.CompletedProcess:
        env = {"PATH": str(self.bin), "TMPDIR": str(self.tmp)}
        return subprocess.run([BASH, str(BUILDER), "--skip-apt", "--tools-selection", str(self.sel),
                               "--output", str(self.tmp / "o.cpio"), "--kernel-version", "0", *args],
                              env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)

    def test_missing_toolbox_binaries_are_named_with_their_packages_before_anything_is_built(self):
        r = self.build()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("photorec(testdisk)", r.stderr)
        self.assertIn("scalpel(scalpel)", r.stderr)         # all of them, not the first
        self.assertIn("--skip-apt", r.stderr)
        self.assertNotIn("compiling", r.stdout)

    def test_a_binary_that_is_there_is_not_named(self):
        _w(self.bin / "photorec", "#!/bin/bash\n")
        r = self.build()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("scalpel(scalpel)", r.stderr)
        self.assertNotIn("photorec(", r.stderr)

    def test_with_every_binary_present_the_check_stays_quiet(self):
        _w(self.bin / "photorec", "#!/bin/bash\n")
        _w(self.bin / "scalpel", "#!/bin/bash\n")
        r = self.build()                                    # fails later (no mktemp/gcc on this PATH): not here
        self.assertNotIn("toolbox binaries are not on the builder", r.stderr)


class TctiPipeline(Base):
    def tcti_line(self) -> str:
        for ln in BUILDER.read_text(encoding="utf-8").splitlines():
            if "_tcti=$(ldconfig -p" in ln:
                return ln.strip()
        self.fail("the _tcti= line is gone from build_initramfs.sh")

    def test_ldconfig_still_writing_after_the_match_is_not_a_build_failure(self):
        _w(self.bin / "ldconfig",
           "#!/bin/bash\n"
           "echo '\tlibtss2-tcti-device.so.0 (libc6,x86-64) => /usr/lib/x86_64-linux-gnu/libtss2-tcti-device.so.0'\n"
           "sleep 0.3\n"
           "for i in $(seq 1 20000); do echo \"libfoo$i.so => /x/libfoo$i.so\"; done\n")
        snippet = self.tmp / "snippet.sh"
        snippet.write_bytes(("set -euo pipefail\n" + self.tcti_line() + '\necho "TCTI=$_tcti"\n').encode())
        env = {"PATH": f"{self.bin}:/usr/bin:/bin"}
        r = subprocess.run([BASH, str(snippet)], env=env, capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, timeout=60)
        self.assertEqual(r.returncode, 0, f"rc={r.returncode} {r.stdout}{r.stderr}")
        self.assertEqual(r.stdout.strip(), "TCTI=/usr/lib/x86_64-linux-gnu/libtss2-tcti-device.so.0")


if __name__ == "__main__":
    unittest.main()
