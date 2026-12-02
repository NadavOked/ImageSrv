"""#4295 -- every file `tools/build_initramfs.sh` reads from the code tree is in `INPUT_FILES`.

`input_hash` (deploy/boot-payload.py) is the payload's fingerprint: the same inputs allow skipping a
rebuild. A file the builder reads that is not listed can change the initrd without changing the hash.
The list is compared to what the builder really references (`"$SCRIPT_DIR/<file>"`: sourced, run by
python3/bash, or passed as an argument), so a new reader that is not registered fails here and not in the field.

Also covered (second slice): the files that a helper the builder runs reads from `server/` -- today the
catalog `tools/tools-selection-all.py` names (`--tools-all`, #3056). A change to the catalog changes the toolbox
the initrd packs, so it must change the hash.

Negative control: see the PR body.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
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


def _helper_reads_in_server() -> set[str]:
    """`server/<file>` for every `... / "server" / "<file>"` that an INPUT_FILES helper script builds."""
    found: set[str] = set()
    for rel in _payload_module().INPUT_FILES:
        if rel.startswith("tools/") and rel.endswith(".py"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            found.update("server/" + name for name in re.findall(r'"server"\s*/\s*"([A-Za-z0-9_][A-Za-z0-9_.-]*)"', text))
    return found


def test_the_helper_scan_sees_the_catalog_tools_selection_all_reads():
    """Guard (passes in both states): an empty scan would make the next test vacuous."""
    assert "server/tools_catalog.json" in _helper_reads_in_server()


def test_every_file_a_listed_helper_reads_from_server_is_an_input_of_the_payload_hash():
    missing = sorted(_helper_reads_in_server() - set(_payload_module().INPUT_FILES))
    assert not missing, f"a helper in INPUT_FILES reads these but INPUT_FILES does not list them: {missing}"


def test_a_change_of_the_catalog_changes_the_payload_hash(tmp_path):
    module = _payload_module()
    for rel in module.INPUT_FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    (tmp_path / "agent").mkdir()
    (tmp_path / "agent" / "init").write_text("agent\n", encoding="utf-8")
    before = module.input_hash(tmp_path, "6.1", [], "v0.0.0")
    catalog = tmp_path / "server" / "tools_catalog.json"
    catalog.write_text(catalog.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert module.input_hash(tmp_path, "6.1", [], "v0.0.0") != before
