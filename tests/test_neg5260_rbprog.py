"""#5260 (child of #5179) -- rbprog.sh: the read-back's progress bar flags and the bytes it has to read.

The existing tests (test_readback_progress_2046, test_readback_agent_1805, test_lc_lanes_2032) run it inside a whole read-back. This
file runs the three functions alone and asks for the exact flags, the file the bar is written to, and the sum of bytes with
each of its edges. Mutation survivors of the existing tests are the reason this file exists: each test below fails on a value
when the line it names is neutralised (negative control: see the PR body).
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from agentlib import agent_sources
from native import requires_native
from test_agent import BASH, posix

pytestmark = [requires_native(("bash", BASH), "jq", "awk"), pytest.mark.filterwarnings("ignore")]

LIBS = agent_sources("rbprog")
STUBS = 'partclone_for_fs() { case "$1" in raw|unknown) echo partclone.dd ;; *) echo "partclone.$1" ;; esac; }\n'


def _sh(tmp_path: Path, body: str, env: str = "") -> str:
    run = tmp_path / "run"
    run.mkdir(exist_ok=True)
    script = f"export RUN_DIR={posix(run)!r}; {env} " + LIBS + STUBS + body
    return subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False).stdout


# --- rb_pflags -------------------------------------------------------------------------------------------------------

FLAGS = 'rb_pflags /dev/sdb; echo "rc=$? pf=[$RB_PF] file=[$RB_PFILE]"'


def test_a_known_total_and_a_drawer_directory_give_the_bar_flags_and_the_file_the_bar_is_written_to(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    out = _sh(tmp_path, FLAGS, env="RB_TOTAL=900; RB_BASE=40;")
    assert out.strip() == f"rc=0 pf=[-p 9 40 900] file=[{posix(tmp_path)}/run/targets/sdb/rb_prog]", out
    assert (tmp_path / "run" / "targets" / "sdb" / "rb_prog").exists()


def test_no_base_is_a_base_of_zero(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    assert "pf=[-p 9 0 900]" in _sh(tmp_path, FLAGS, env="RB_TOTAL=900;")


@pytest.mark.parametrize("total", ["", "0", "abc", "12x", "-5", "1.5"])
def test_a_total_that_is_not_a_positive_number_is_no_bar_at_all(tmp_path, total):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    out = _sh(tmp_path, FLAGS, env=f"RB_TOTAL={total!r};")
    assert out.strip() == "rc=0 pf=[] file=[/dev/null]", out


def test_no_total_at_all_is_no_bar(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    assert _sh(tmp_path, FLAGS).strip() == "rc=0 pf=[] file=[/dev/null]"


def test_a_drawer_with_no_directory_has_no_bar_and_the_flags_of_an_earlier_call_are_forgotten(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    out = _sh(tmp_path, 'rb_pflags /dev/sdb; rb_pflags /dev/sdc; echo "rc=$? pf=[$RB_PF] file=[$RB_PFILE]"', env="RB_TOTAL=900;")
    assert out.strip() == "rc=0 pf=[] file=[/dev/null]", out


def test_a_bar_file_that_cannot_be_opened_is_no_bar(tmp_path):
    (tmp_path / "run" / "targets" / "sdb" / "rb_prog").mkdir(parents=True)      # a directory cannot be opened for writing
    out = _sh(tmp_path, FLAGS, env="RB_TOTAL=900;")
    assert out.strip() == "rc=0 pf=[] file=[/dev/null]", out


def test_the_drawer_is_named_by_the_last_part_of_the_path_and_a_bare_name_works_too(tmp_path):
    (tmp_path / "run" / "targets" / "sdb").mkdir(parents=True)
    out = _sh(tmp_path, 'rb_pflags sdb; echo "pf=[$RB_PF]"', env="RB_TOTAL=7;")
    assert out.strip() == "pf=[-p 9 0 7]", out


# --- rb_list_bytes -----------------------------------------------------------------------------------------------------

def _bytes(tmp_path: Path, text: str | None) -> str:
    if text is not None:
        (tmp_path / "list").write_text(text, encoding="utf-8", newline="\n")
    return _sh(tmp_path, f"rb_list_bytes {posix(tmp_path / 'list')}").strip()


def test_the_bytes_are_the_sixth_field_of_every_line_that_is_not_none(tmp_path):
    assert _bytes(tmp_path, "1|ntfs|ok|x|y|100\n2|ext4|ok|x|y|250\n") == "350"


def test_a_line_whose_third_field_is_none_does_not_count(tmp_path):
    assert _bytes(tmp_path, "1|ntfs|none|x|y|100\n2|ext4|ok|x|y|250\n") == "250"


def test_a_third_field_that_only_starts_with_none_counts(tmp_path):
    assert _bytes(tmp_path, "1|ntfs|nonex|x|y|100\n") == "100"


@pytest.mark.parametrize("sixth", ["", "abc", "12x", "-5", "1.5", " 7"])
def test_a_sixth_field_that_is_not_digits_does_not_count(tmp_path, sixth):
    assert _bytes(tmp_path, f"1|ntfs|ok|x|y|{sixth}\n2|ext4|ok|x|y|9\n") == "9"


def test_a_line_with_five_fields_has_no_bytes(tmp_path):
    assert _bytes(tmp_path, "1|ntfs|ok|x|y\n") == "0"


def test_an_empty_list_is_zero_and_so_is_a_list_that_is_not_there(tmp_path):
    assert _bytes(tmp_path, "") == "0"
    assert _sh(tmp_path, f"rb_list_bytes {posix(tmp_path / 'nope')}; echo \"rc=$?\"").split() == ["0", "rc=0"]


def test_the_sum_does_not_round_a_big_number(tmp_path):
    assert _bytes(tmp_path, "1|a|ok|x|y|4000000000\n2|a|ok|x|y|4000000000\n") == "8000000000"


# --- rb_lc_bytes ------------------------------------------------------------------------------------------------------

MANIFEST = {
    "partitions": [{"index": 1, "used_bytes": 700, "size_bytes": 1000}, {"index": 2, "size_bytes": 2000}, {"index": 3, "used_bytes": 0, "size_bytes": 50}],
    "lvm": {"volumes": [{"index": 9, "used_bytes": 33, "size_bytes": 300}]},
}


def _lc(tmp_path: Path, rows: str, manifest=MANIFEST) -> str:
    (tmp_path / "m.json").write_text(json.dumps(manifest), encoding="utf-8")
    (tmp_path / "rows").write_text(rows, encoding="utf-8", newline="\n")
    return _sh(tmp_path, f"rb_lc_bytes {posix(tmp_path / 'm.json')} {posix(tmp_path / 'rows')}").strip()


def test_a_whole_disk_copy_counts_the_size_the_row_says_and_never_looks_in_the_manifest(tmp_path):
    assert _lc(tmp_path, "1|raw|123\n2|unknown|7\n") == "130"


def test_a_filesystem_aware_copy_counts_the_used_bytes_of_its_partition_in_the_manifest(tmp_path):
    assert _lc(tmp_path, "1|ntfs|99999\n") == "700"


def test_a_partition_with_no_used_bytes_counts_its_size(tmp_path):
    assert _lc(tmp_path, "2|ext4|99999\n") == "2000"


def test_used_bytes_of_zero_is_zero_and_not_the_size(tmp_path):
    assert _lc(tmp_path, "3|ext4|99999\n") == "0"


def test_a_volume_of_the_lvm_is_found_like_a_partition(tmp_path):
    assert _lc(tmp_path, "9|ext4|99999\n") == "33"


def test_the_index_is_a_number_and_not_a_prefix_of_one(tmp_path):
    assert _lc(tmp_path, "10|ext4|5\n") == "0"


def test_a_partition_that_is_not_in_the_manifest_counts_nothing_and_the_others_still_do(tmp_path):
    assert _lc(tmp_path, "7|ext4|5\n1|ntfs|5\n") == "700"


def test_a_manifest_that_cannot_be_read_counts_nothing_for_aware_rows_and_the_sizes_of_raw_ones(tmp_path):
    (tmp_path / "rows").write_text("1|ntfs|5\n2|raw|40\n", encoding="utf-8", newline="\n")
    (tmp_path / "m.json").write_text("not json")
    assert _sh(tmp_path, f"rb_lc_bytes {posix(tmp_path / 'm.json')} {posix(tmp_path / 'rows')}").strip() == "40"


@pytest.mark.parametrize("size", ["x", "-4", "1.5", ""])
def test_a_size_that_is_not_digits_counts_zero(tmp_path, size):
    assert _lc(tmp_path, f"4|raw|{size}\n5|raw|6\n") == "6"


def test_no_rows_is_a_sum_of_zero(tmp_path):
    assert _lc(tmp_path, "") == "0"


def test_a_manifest_value_that_is_not_digits_counts_zero(tmp_path):
    bad = {"partitions": [{"index": 1, "used_bytes": "many", "size_bytes": 5}], "lvm": {}}
    assert _lc(tmp_path, "1|ntfs|5\n", manifest=bad) == "0"
