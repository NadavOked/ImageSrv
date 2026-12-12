"""#5162 -- negative control for `agent/lib/localclone/lcsize.sh`: the mutants that survived
`test_lc_exact_size_1443.py` and `test_lc_run_total_1662.py`, each killed here.

* the `Block size` rule fires on every line (`&&` -> `||`), so a `: N Byte` line elsewhere stands in for a missing block size
  -> `test_a_byte_count_on_another_line_is_not_the_block_size`
* the ceiling loop runs one more look than the ceiling says (`-lt` -> `-le`)
  -> `test_the_wait_for_partclone_looks_exactly_ceiling_times_ten_ticks`
* the last read after partclone ended is skipped (`||` -> `&&`, or `-n` -> `-z`): partclone printed its two lines and
  ended between two looks  -> `test_lines_printed_just_before_partclone_ended_are_still_read`
* an empty partition table file counts as a table (`-s` -> `-f`): the copy would be "0 bytes"
  -> `test_an_empty_table_is_not_measured_and_not_zero`

Equivalent, and NOT tested: `[ "$_lz_x" -lt 0 ] || _lz_t=...` -> `-le 0` -- a partition of 0 bytes adds 0 either way.
"""

from __future__ import annotations

import pytest
from test_lc_exact_size_1443 import (
    FS_OF,
    PCL_LOG,
    SHOW,
    _ash,
    needs_busybox,
    posix,
)


@needs_busybox
def test_a_byte_count_on_another_line_is_not_the_block_size(tmp_path):
    log = PCL_LOG.replace("Block size:   4096 Byte\n", "Buffer: 64 Byte\n")      # no block size line, but a line that looks like one
    (tmp_path / "pcl.log").write_text(log, encoding="utf-8", newline="")
    out, _ = _ash(tmp_path, f'lc_pcl_bytes "{posix(tmp_path / "pcl.log")}"; echo "rc=$?"')
    assert out.stdout.splitlines() == ["rc=1"], (out.stdout, out.stderr)


@needs_busybox
def test_the_wait_for_partclone_looks_exactly_ceiling_times_ten_ticks(tmp_path):
    stub = '#!/bin/sh\nexec sleep 30\n'
    body = ('watchdog_beat() { echo b >> "$RUN_DIR/beats"; }\n'
            '_lc_pcl_measure /dev/x ntfs "$LC/measure/x" > /dev/null; echo "rc=$?"\n'
            'echo "beats=$(grep -c . "$RUN_DIR/beats")"\n')
    out, _ = _ash(tmp_path, body, {"partclone.ntfs": stub}, LC_SIZE_MAX_S="1")
    lines = out.stdout.splitlines()
    assert "rc=1" in lines and "beats=10" in lines, (out.stdout, out.stderr)


@needs_busybox
@pytest.mark.parametrize("fs", ["ntfs"])
def test_lines_printed_just_before_partclone_ended_are_still_read(tmp_path, fs):
    # the first look finds nothing (and takes long enough for partclone to end), the look after the end finds the lines
    body = ('lc_pcl_bytes() { _c=$(cat "$RUN_DIR/c" 2>/dev/null || echo 0); echo $((_c + 1)) > "$RUN_DIR/c"\n'
            '    [ "$_c" -ge 1 ] || { sleep 1; return 1; }; echo 4096; }\n'
            f'_lz_got=$(_lc_pcl_measure /dev/x {fs} "$LC/measure/x"); echo "rc=$? got=$_lz_got"\n')
    out, _ = _ash(tmp_path, body, {"partclone.ntfs": "#!/bin/sh\nexit 0\n"})
    assert "rc=0 got=4096" in out.stdout.splitlines(), (out.stdout, out.stderr)


@needs_busybox
def test_an_empty_table_is_not_measured_and_not_zero(tmp_path):
    out, _ = _ash(tmp_path, FS_OF + ': > "$LC/inv/sdc.parts"' + chr(10) + SHOW)
    got = dict(line.split("=", 1) for line in out.stdout.splitlines() if "=" in line)
    assert got["rc"] == "0", (out.stdout, out.stderr)
    assert got["copy"] == "-1|לא הצלחנו לקרוא את טבלת המחיצות של המקור", out.stdout
