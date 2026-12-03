"""#4515 -- a disk with a damaged GPT header on one side no longer floods the agent's log.

Cloner 1, drawer 3 (sdc), 01/12: `sgdisk -p` and every `sgdisk -i N` printed the same twelve-line warning block, and one
local-clone scan wrote 44 of them. ``agent/lib/hw/sgdiskq.sh`` shadows ``sgdisk`` for the reads (-p, -i): ONE log line per
disk per scan with the reason, a mark file ``$LC/inv/<dev>.gpt`` (which side is damaged), and everything else exactly
as the binary gave it -- stdout, the return code, and any stderr line that is not part of that block (principle 5: the
warning is condensed, never swallowed).

**Negative control:** ``agent/lib/hw/sgdiskq.sh`` is a new file, so it is mutated, not reverted: the once-check made
always true (a line per call), the pass-through of other stderr lines removed, the return code replaced by 0.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from agentlib import agent_sources
from test_cloner_gui import AGENT, BASH
from test_local_clone_agent import run

pytestmark = pytest.mark.skipif(not BASH or not shutil.which("bash"), reason="needs bash")

BLOCK = """Caution: invalid main GPT header, but valid backup; regenerating main header
from backup!

Warning: Invalid CRC on main header data; loaded backup partition table.
Warning! Main and backup partition tables differ! Use the 'c' and 'e' options
on the recovery & transformation menu to examine the two tables.

Warning! Main partition table CRC mismatch! Loaded backup partition table
instead of main partition table!

Warning! One or more CRCs don't match. You should repair the disk!
Main header: ERROR
Backup header: OK
Main partition table: ERROR
Backup partition table: OK

Invalid partition data!
"""

FAKE = r"""#!/bin/bash
case "$1" in
  -p) printf '%s\n' 'Disk /dev/sdc: 41943040 sectors' 'Number  Start (sector)    End (sector)  Size       Code  Name' \
        '   1            2048         2099199   1024.0 MiB  EF00  EFI' '   2         2099200        41940991   19.0 GiB    0700  Data' ;;
  -i) printf '%s\n' 'Partition GUID code: C12A7328-F81F-11D2-BA4B-00A0C93EC93B (EFI system partition)' \
        'Partition unique GUID: 11111111-2222-3333-4444-555555555555' 'First sector: 2048 (at 1024.0 KiB)' \
        'Partition size: 2097152 sectors (1024.0 MiB)' ;;
  *) echo "wrote $*" ;;
esac
[ -z "$FAKE_BLOCK" ] || cat "$FAKE_BLOCK" >&2
[ -z "$FAKE_ERR" ] || echo "$FAKE_ERR" >&2
exit "${FAKE_RC:-0}"
"""


@pytest.fixture
def box(tmp_path: Path) -> Path:
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin" / "sgdisk"
    fake.write_text(FAKE, encoding="utf-8", newline="\n")
    fake.chmod(0o755)
    (tmp_path / "block.txt").write_text(BLOCK, encoding="utf-8", newline="\n")
    return tmp_path


def _go(box: Path, script: str, **env: str):
    # DEVROOT is the test's own directory, never the host's /dev (test_tests_never_touch_host_dev)
    pre = (f'export PATH="{box.as_posix()}/bin":"$PATH" LOG_FILE="$RUN_DIR/agent.log" DEVROOT="{box.as_posix()}/dev" LC="$RUN_DIR/lc" '
           f'FAKE_BLOCK="{box.as_posix()}/block.txt"; mkdir -p "$LC/inv" "$DEVROOT"; ' + agent_sources("sgdiskq"))
    out = run(box, pre + script, **env)
    log = box / "run" / "agent.log"
    return out, (log.read_text(encoding="utf-8") if log.exists() else "")


def _damaged_lines(log: str) -> list[str]:
    return [ln for ln in log.splitlines() if "GPT header is damaged" in ln]


def test_a_scan_of_one_damaged_disk_says_it_once(box):
    """lc_parts on sdc: one -p and two -i per partition = five sgdisk calls, five blocks before. Now one line."""
    out, log = _go(box, 'lc_parts sdc "$RUN_DIR/sdc.parts"; echo "rc=$?"')
    assert "rc=0" in out.stdout, (out.stdout, out.stderr)
    assert len(_damaged_lines(log)) == 1, log
    line = _damaged_lines(log)[0]
    assert "sdc:" in line and "main GPT header is damaged" in line and "invalid main GPT header, but valid backup" in line, line
    assert "Invalid CRC on main header data" in line and "Invalid partition data" in line, line   # the reason, not just "damaged"
    assert "CRCs don't match" not in log and "recovery & transformation" not in log, log        # the block itself is not repeated
    assert (box / "run" / "lc" / "inv" / "sdc.gpt").read_text().strip() == "main"                # the mark: not folded into "fine"
    assert (box / "run" / "sdc.parts").read_text().count("\n") == 2                              # and the table WAS read


def test_stdout_and_the_return_code_are_the_tools_own(box):
    out, log = _go(box, 'x=$(sgdisk -p /dev/sdc 2>> "$LOG_FILE"); echo "rc=$?"; printf "%s\\n" "$x" | grep -c "EFI"', FAKE_RC="3")
    assert "rc=3" in out.stdout and out.stdout.strip().endswith("1"), out.stdout
    assert len(_damaged_lines(log)) == 1


def test_each_disk_gets_its_own_line_and_a_new_scan_says_it_again(box):
    script = ('sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null; sgdisk -p /dev/sdd 2>> "$LOG_FILE" >/dev/null; sgdisk -i 1 /dev/sdc 2>> "$LOG_FILE" >/dev/null; '
              'rm -f "$LC/inv/"*; sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null')
    out, log = _go(box, script)
    assert [ln.split("]")[1].split(":")[0].strip() for ln in _damaged_lines(log)] == ["sdc", "sdd", "sdc"], log


def test_a_real_error_next_to_the_block_is_kept_as_it_was(box):
    out, log = _go(box, 'sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null; sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null',
                   FAKE_ERR="Problem opening /dev/sdc for reading!", FAKE_RC="4")
    assert log.count("Problem opening /dev/sdc for reading!") == 2, log      # the tool's own error, every time
    assert len(_damaged_lines(log)) == 1


def test_a_clean_disk_and_a_write_are_untouched(box):
    script = ('sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null; sgdisk -n 1:0:0 /dev/sdc 2>> "$LOG_FILE" >/dev/null; '
              'FAKE_BLOCK= sgdisk -p /dev/sde 2>> "$LOG_FILE" >/dev/null; echo "marks: $(ls "$LC/inv")"')
    out, log = _go(box, script)
    assert "marks: sdc.gpt" in out.stdout, out.stdout                         # sde is clean: no mark
    assert log.count("recovery & transformation") == 1, log                   # the -n call keeps its whole block: only reads are condensed


def test_the_backup_side_is_named_as_the_backup(box):
    (box / "block.txt").write_text("Caution: invalid backup GPT header, but valid main header; regenerating backup header\nfrom main header!\n",
                                   encoding="utf-8", newline="\n")
    out, log = _go(box, 'sgdisk -p /dev/sdc 2>> "$LOG_FILE" >/dev/null')
    assert "the backup GPT header is damaged" in log, log
    assert (box / "run" / "lc" / "inv" / "sdc.gpt").read_text().strip() == "backup"
    assert "from main header!" not in log


def test_both_agents_chains_load_it_before_anything_reads_a_table():
    main = (AGENT / "imagesrv-agent").read_text(encoding="utf-8")
    bridge = (AGENT / "lib" / "gui" / "guibridge.sh").read_text(encoding="utf-8")
    for name, text in (("imagesrv-agent", main), ("guibridge.sh", bridge)):
        assert '. "$LIB_DIR/sgdiskq.sh"' in text, name
        assert text.index('. "$LIB_DIR/sgdiskq.sh"') < text.index('. "$LIB_DIR/lcinv.sh"'), name
