"""#4782 -- `tools/build_initramfs.sh`: `_hit=$(find ... | head -1)` under `set -euo pipefail` ended a build with exit 141 and no message.

`head -1` leaves after the first line while `find` still has matches to write; `find` gets SIGPIPE, the pipeline is 141
under `pipefail`, and the plain assignment makes `set -e` end the script. It needs more than one match (a module name that
matches in two trees, or `x.ko*` matching two files) and output past the pipe buffer, so the same tree passed or failed by
timing. Same mechanism as #4763's `_tcti=$(ldconfig -p | awk ...)`.

The test runs the three real `_hit=$(find "$MODSRC" -name "$_mod.ko*" ...)` lines of the script, each on its own under
`set -euo pipefail`, against a tree with thousands of matches. Not covered: a whole build (needs root, a kernel and apt),
and whether any module of `REQUIRED_MODULES` matches more than once in LabRoot's kernel tree (the Issue says that is not known).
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
LINES = [ln.strip() for ln in BUILDER.read_text(encoding="utf-8").splitlines() if '_hit=$(find "$MODSRC"' in ln]
DIRS = 3000      # x.ko in each: ~100 bytes of path per match, 300KB, well past a 64KB pipe


class FindPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="initramfs4782-"))
        cls.modsrc = cls.tmp / "kernel"
        for i in range(DIRS):
            d = cls.modsrc / f"drivers{i:05d}_{'a' * 80}"
            d.mkdir(parents=True)
            (d / "x.ko").write_bytes(b"")

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, True)

    def run_line(self, line: str, mod: str) -> subprocess.CompletedProcess:
        snippet = self.tmp / "snippet.sh"
        snippet.write_bytes(f'set -euo pipefail\nMODSRC={self.modsrc.as_posix()}\n_mod={mod}\n{line}\n'
                            'echo "HIT=$_hit"\n'.encode())
        return subprocess.run([BASH, str(snippet)], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)

    def test_the_script_has_the_three_lookups(self):
        self.assertIsNotNone(BASH, "bash is required: these tests do not skip")
        self.assertEqual(len(LINES), 3, LINES)

    def test_a_module_with_thousands_of_matches_is_found_and_the_build_goes_on(self):
        self.assertIsNotNone(BASH)
        for n, line in enumerate(LINES):
            with self.subTest(line=n):
                r = self.run_line(line, "x")
                self.assertEqual(r.returncode, 0, f"rc={r.returncode} {r.stdout[:200]}{r.stderr[:200]}")
                hit = r.stdout.strip().removeprefix("HIT=")
                self.assertTrue(hit.startswith(self.modsrc.as_posix()) and hit.endswith("/x.ko"), hit)

    def test_a_module_that_is_not_there_is_still_an_empty_answer_and_not_a_stop(self):
        """Control: "no match" keeps its meaning (the caller collects it into `_missing` and stops by name)."""
        self.assertIsNotNone(BASH)
        for n, line in enumerate(LINES):
            with self.subTest(line=n):
                r = self.run_line(line, "absent")
                self.assertEqual(r.returncode, 0, f"rc={r.returncode} {r.stderr[:200]}")
                self.assertEqual(r.stdout.strip(), "HIT=")


if __name__ == "__main__":
    unittest.main()
