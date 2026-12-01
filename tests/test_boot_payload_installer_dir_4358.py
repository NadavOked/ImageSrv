"""#4358 -- the directories the initrd builder packs are inputs of the payload hash.

`tools/build_initramfs.sh --installer` packs `installer/` into the initrd, but
`INPUT_DIRS` in `deploy/boot-payload.py` listed only `agent` and `native-gui`:
a change under `installer/` left `input_hash` as it was, and a build that skips
when the input "did not change" would keep an initrd with an old installer.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILDER = REPO / "tools" / "build_initramfs.sh"
_spec = importlib.util.spec_from_file_location("boot_payload_4358", REPO / "deploy" / "boot-payload.py")
payload = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(payload)

# `$AGENT_DIR/../x` and `$SCRIPT_DIR/../x`: a sibling directory of agent/ or tools/.
SIBLING = re.compile(r'\$(?:AGENT_DIR|SCRIPT_DIR)/\.\./([A-Za-z0-9_-]+)')


def _code_lines() -> list[str]:
    return [ln for ln in BUILDER.read_text(encoding="utf-8").splitlines()
            if not ln.lstrip().startswith("#")]


def test_every_directory_the_builder_reads_is_an_input_of_the_payload_hash() -> None:
    read = {m.group(1) for ln in _code_lines() for m in SIBLING.finditer(ln)}
    assert read, "the builder no longer names a sibling directory: this test lost its subject"
    missing = sorted(read - set(payload.INPUT_DIRS) - {"agent"})
    assert not missing, f"the builder reads {missing} but INPUT_DIRS={payload.INPUT_DIRS} does not hash them"


def test_a_change_under_installer_changes_the_input_hash(tmp_path: Path) -> None:
    for rel in payload.INPUT_FILES:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x", encoding="utf-8")
    inst = tmp_path / "installer"
    inst.mkdir()
    (inst / "imagesrv-install").write_text("one", encoding="utf-8")
    before = payload.input_hash(tmp_path, "6.12", [], "1.0")
    (inst / "imagesrv-install").write_text("two", encoding="utf-8")
    assert payload.input_hash(tmp_path, "6.12", [], "1.0") != before
