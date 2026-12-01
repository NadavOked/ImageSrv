"""#4295 -- every file `tools/build_initramfs.sh` reads from the code tree is in `INPUT_FILES`.

`input_hash` (deploy/boot-payload.py) is the payload's fingerprint: the same inputs allow skipping a
rebuild. A file the builder reads that is not listed can change the initrd without changing the hash.
The list is compared to what the builder really references (`"$SCRIPT_DIR/<file>"`: sourced, run by
python3/bash, or passed as an argument), so a new reader that is not registered fails here and not in the field.

Not covered by this list (the Issue's own scope): `server/tools_catalog.json` and
`tools/tools-selection-all.py` arrive with PR #4290 (`--tools-all`); when it merges, this test names the
script until it is registered, and the catalog it reads goes in with it.

Negative control: see the PR body.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILDER = ROOT / "tools" / "build_initramfs.sh"


def _payload_module():
    spec = importlib.util.spec_from_file_location("boot_payload_4295", ROOT / "deploy" / "boot-payload.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _builder_reads() -> set[str]:
    """`tools/<file>` for every `$SCRIPT_DIR/<file>` the builder names outside comments."""
    found: set[str] = set()
    for line in BUILDER.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("#"):
            continue
        # a file name (`..` is a directory step, handled by INPUT_DIRS), not a path into another tree
        found.update("tools/" + name for name in re.findall(r'\$\{?SCRIPT_DIR\}?/([A-Za-z0-9_][A-Za-z0-9_.-]*)', line))
    return found


def test_the_scan_sees_the_files_the_builder_is_known_to_read():
    """Guard (passes in both states): an empty scan would make the next test vacuous."""
    reads = _builder_reads()
    assert {"tools/initramfs-version.sh", "tools/agent-lib-flatten.sh", "tools/initramfs-format.sh",
            "tools/license_manifest.py", "tools/nonfree-declared.txt"} <= reads, sorted(reads)


def test_every_file_the_builder_reads_is_an_input_of_the_payload_hash():
    missing = sorted(_builder_reads() - set(_payload_module().INPUT_FILES))
    assert not missing, f"build_initramfs.sh reads these but INPUT_FILES does not list them: {missing}"


def test_every_listed_input_exists_in_the_tree():
    absent = [p for p in _payload_module().INPUT_FILES if not (ROOT / p).is_file()]
    assert not absent, absent
