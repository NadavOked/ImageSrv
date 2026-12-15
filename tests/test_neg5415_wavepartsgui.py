"""#5415 (child of #5169) -- wavepartsgui.sh: the cloner screen's partitions strip (#4645) and the capture's strip, run on their own.

`gui_wave_parts` reads the manifest and the drawers' files (`targets/<dev>/state`, `stream_total`, `stream.<part>`) and prints `wave_part=` records and `drawer_part=` records;
`gui_capture_parts` turns the server's partition table (`$GUI_DIR/station.json`) into the same records. Both are asked the exact lines on a tree this file builds in a temp dir:
every state of a drawer, every shape of the manifest, the swap rules, the slowest-drawer rule, and every table that is not in shape (nothing is said). The only stub is
`_lc_part_label` (lcgui.sh's words), and the existing tests (`test_wave_parts_4645`, `test_capture_parts_4645`) reach these functions through the native screen.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH), "jq", "awk")

AGENT = Path(__file__).resolve().parent.parent / "agent"
LABELS = "_lc_part_label() { echo \"L:$1\"; }; "

ESP = {"index": 1, "role": "esp", "fs": "vfat", "used_bytes": 100, "size_bytes": 200, "file": "p1", "readback_bytes": 1000}
WIN = {"index": 2, "role": "windows", "fs": "ntfs", "used_bytes": 5000, "size_bytes": 9000, "file": "p2", "readback_bytes": 4000}
SWAP = {"index": 3, "role": "swap", "fs": "swap", "size_bytes": 500}


def _tree(tmp_path: Path, partitions, drawers: dict | None = None, *, manifest: str | None = None) -> Path:
    run = tmp_path / "run"
    run.mkdir(parents=True, exist_ok=True)
    if manifest is not None:
        (run / "manifest.json").write_text(manifest, encoding="utf-8", newline="\n")
    elif partitions is not None:
        (run / "manifest.json").write_text(json.dumps({"partitions": partitions}), encoding="utf-8", newline="\n")
    for dev, spec in (drawers or {}).items():
        d = run / "targets" / dev
        d.mkdir(parents=True, exist_ok=True)
        if spec.get("state") is not None:
            (d / "state").write_text(spec["state"] + "\n", encoding="utf-8", newline="\n")
        if spec.get("total") is not None:
            (d / "stream_total").write_text(spec["total"], encoding="utf-8", newline="\n")
        for idx, value in (spec.get("streams") or {}).items():
            (d / f"stream.{idx}").write_text(f"{value}\n", encoding="utf-8", newline="\n")
    return run


def _wave(run: Path, pre: str = LABELS) -> tuple[list[str], int]:
    script = f"RUN_DIR={posix(run)!r}; . {posix(AGENT)}/lib/gui/wavepartsgui.sh; {pre}gui_wave_parts; r=$?; printf '\\nrc=%s' $r"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out, _, rc = proc.stdout.rpartition("\nrc=")
    return out.splitlines(), int(rc)


def W(state="writing", total="1", **streams):
    return {"state": state, "total": total, "streams": {k.removeprefix("s"): v for k, v in streams.items()}}


# --- the slowest writing drawer is the strip ------------------------------------------------------------------------------------------------------


def test_the_strip_is_the_slowest_writing_drawers_and_each_drawer_says_where_it_is(tmp_path):
    run = _tree(tmp_path, [ESP, WIN, SWAP], {"sda": W(s1=1000, s2=1500), "sdb": W(s1=1000, s2=700)})
    assert _wave(run) == ([
        "wave_part=1|L:esp|vfat|100|200|done|1000|1000",
        "wave_part=2|L:windows|ntfs|5000|9000|copy|700|4000",
        "wave_part=3|L:swap|swap|0|500|wait|0|",
        "drawer_part=sda|2",
        "drawer_part=sdb|2",
    ], 0)


def test_a_drawer_that_is_ahead_is_never_the_one_the_strip_follows(tmp_path):
    run = _tree(tmp_path, [ESP, WIN], {"sda": W(s1=1000, s2=3999), "sdb": W(s1=300, s2=0)})
    lines, rc = _wave(run)
    assert rc == 0 and lines == [
        "wave_part=1|L:esp|vfat|100|200|copy|300|1000",
        "wave_part=2|L:windows|ntfs|5000|9000|wait|0|4000",
        "drawer_part=sdb|1",
        "drawer_part=sda|2",
    ], "sdb is behind on partition 1, sda on partition 2: each is named once, at the first partition it has not finished, in partition order"


def test_a_partition_is_done_only_when_every_writing_drawer_holds_it_to_the_last_byte(tmp_path):
    for second, state in ((1000, "done"), (999, "copy")):
        run = _tree(tmp_path / str(second), [ESP, WIN], {"sda": W(s1=1000), "sdb": W(s1=second)})
        got = _wave(run)[0]
        assert got[0] == (f"wave_part=1|L:esp|vfat|100|200|{state}|{1000 if state == 'done' else 999}|1000")


def test_a_drawer_that_holds_every_partition_says_no_drawer_part(tmp_path):
    run = _tree(tmp_path, [ESP, WIN], {"sda": W(s1=1000, s2=4000), "sdb": W(s1=1000, s2=4001)})
    lines, rc = _wave(run)
    assert rc == 0 and lines == ["wave_part=1|L:esp|vfat|100|200|done|1000|1000", "wave_part=2|L:windows|ntfs|5000|9000|done|4000|4000"]


def test_a_drawer_is_named_once_at_its_first_unfinished_partition_only(tmp_path):
    run = _tree(tmp_path, [ESP, WIN], {"sda": W(s1=5, s2=5)})
    assert _wave(run)[0][-1:] == ["drawer_part=sda|1"] and sum(x.startswith("drawer_part=") for x in _wave(run)[0]) == 1


def test_one_writing_drawer_alone_is_its_own_strip_and_in_never_goes_past_the_total(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W(s1=999)})
    assert _wave(run)[0][0] == "wave_part=1|L:esp|vfat|100|200|copy|999|1000"
    run = _tree(tmp_path / "b", [ESP], {"sda": W(s1=1000)})
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|done|1000|1000"]


# --- which drawers count ------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["waiting", "failed", "skipped", "cancelled", "pulled", "", "WRITING"])
def test_a_drawer_that_is_not_writing_verifying_or_done_does_not_hold_the_strip_back_and_does_not_hold_it_up(tmp_path, state):
    run = _tree(tmp_path, [ESP], {"sda": W(s1=500), "sdz": {"state": state, "total": None}})
    got = _wave(run)[0]
    assert got == ["wave_part=1|L:esp|vfat|100|200|copy|500|1000", "drawer_part=sda|1"]


@pytest.mark.parametrize("state", ["verifying", "done"])
def test_verifying_and_done_drawers_hold_every_partition_when_nobody_writes(tmp_path, state):
    run = _tree(tmp_path, [ESP, WIN, SWAP], {"sda": {"state": state}})
    assert _wave(run) == ([
        "wave_part=1|L:esp|vfat|100|200|done|1000|1000",
        "wave_part=2|L:windows|ntfs|5000|9000|done|4000|4000",
        "wave_part=3|L:swap|swap|0|500|done|0|",
    ], 0)


def test_with_nobody_writing_and_nobody_done_every_streamed_partition_waits(tmp_path):
    run = _tree(tmp_path, [ESP, WIN, SWAP], {"sda": {"state": "waiting"}, "sdb": {"state": "failed"}})
    assert _wave(run) == ([
        "wave_part=1|L:esp|vfat|100|200|wait|0|1000",
        "wave_part=2|L:windows|ntfs|5000|9000|wait|0|4000",
        "wave_part=3|L:swap|swap|0|500|wait|0|",
    ], 0)


def test_a_drawer_with_no_state_file_or_an_unreadable_one_counts_for_nothing(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W(s1=500), "sdb": {"state": None}})
    (run / "targets" / "sdc").mkdir()
    (run / "targets" / "sdc" / "state").mkdir()          # not a file anyone can read a line from
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|copy|500|1000", "drawer_part=sda|1"]


def test_a_plain_file_in_targets_is_not_a_drawer(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W(s1=500)})
    (run / "targets" / "stray").write_text("writing\n", encoding="utf-8")
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|copy|500|1000", "drawer_part=sda|1"]


def test_a_writing_drawer_amid_done_ones_makes_the_strip_live_and_the_done_ones_do_not_count_in_it(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W(s1=10), "sdb": {"state": "done"}, "sdc": {"state": "verifying"}})
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|copy|10|1000", "drawer_part=sda|1"]


@pytest.mark.parametrize("total", [None, ""])
def test_a_writing_drawer_that_does_not_measure_the_stream_makes_the_whole_strip_unsaid(tmp_path, total):
    run = _tree(tmp_path, [ESP, WIN], {"sda": W(s1=1000), "sdb": W(total=total, s1=5), "sdc": {"state": "done"}})
    assert _wave(run) == ([], 0)


def test_a_stream_total_file_with_any_byte_in_it_is_a_measure(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W(total="x", s1=5)})
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|copy|5|1000", "drawer_part=sda|1"]


# --- the stream files ---------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["", "abc", "12x", "-5", "1.5", " ", "x12"])
def test_a_stream_file_that_is_not_digits_counts_as_zero(tmp_path, value):
    run = _tree(tmp_path, [ESP], {"sda": W()})
    (run / "targets" / "sda" / "stream.1").write_text(value + "\n", encoding="utf-8")
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|copy|0|1000", "drawer_part=sda|1"]


def test_a_missing_stream_file_counts_as_zero_and_a_digit_string_counts_as_its_value(tmp_path):
    run = _tree(tmp_path, [ESP, WIN], {"sda": W(s2=7)})
    assert _wave(run)[0] == [
        "wave_part=1|L:esp|vfat|100|200|copy|0|1000",
        "wave_part=2|L:windows|ntfs|5000|9000|wait|0|4000",
        "drawer_part=sda|1",
    ]


def test_a_stream_file_is_the_first_line_only(tmp_path):
    run = _tree(tmp_path, [ESP], {"sda": W()})
    (run / "targets" / "sda" / "stream.1").write_text("300\n999999\n", encoding="utf-8")
    assert _wave(run)[0][0] == "wave_part=1|L:esp|vfat|100|200|copy|300|1000"


# --- the swap and the partitions without a stream -------------------------------------------------------------------------------------------------


def test_a_swap_is_done_when_the_stream_is_past_it_and_waits_before(tmp_path):
    swap_first = {"index": 1, "role": "swap", "fs": "swap", "size_bytes": 500}
    p2 = dict(ESP, index=2)
    for stream, state in ((0, "wait"), (1, "done"), (5, "done")):
        run = _tree(tmp_path / f"s{stream}", [swap_first, p2], {"sda": W(s2=stream)})
        assert _wave(run)[0][0] == f"wave_part=1|L:swap|swap|0|500|{state}|0|"


def test_a_swap_before_a_partition_nobody_has_started_waits_when_no_drawer_writes(tmp_path):
    swap_first = {"index": 1, "role": "swap", "fs": "swap", "size_bytes": 500}
    run = _tree(tmp_path, [swap_first, dict(ESP, index=2)], {})
    assert _wave(run)[0] == ["wave_part=1|L:swap|swap|0|500|wait|0|", "wave_part=2|L:esp|vfat|100|200|wait|0|1000"]


def test_a_swap_after_the_last_streamed_partition_is_done_only_when_the_wave_holds_all_of_them(tmp_path):
    for value, state in ((999, "wait"), (1000, "done")):
        run = _tree(tmp_path / str(value), [ESP, SWAP], {"sda": W(s1=value)})
        assert _wave(run)[0][1] == f"wave_part=3|L:swap|swap|0|500|{state}|0|"


def test_a_swap_between_partitions_follows_the_one_after_it(tmp_path):
    parts = [ESP, {"index": 2, "role": "swap", "fs": "swap", "size_bytes": 5}, dict(WIN, index=3)]
    run = _tree(tmp_path, parts, {"sda": W(s1=1000, s3=0)})
    assert _wave(run)[0][:3] == [
        "wave_part=1|L:esp|vfat|100|200|done|1000|1000",
        "wave_part=2|L:swap|swap|0|5|wait|0|",
        "wave_part=3|L:windows|ntfs|5000|9000|copy|0|4000",
    ]
    run = _tree(tmp_path / "b", parts, {"sda": W(s1=1000, s3=1)})
    assert _wave(run)[0][1] == "wave_part=2|L:swap|swap|0|5|done|0|"


def test_a_manifest_with_no_streamed_partition_at_all_says_wait_for_every_partition_while_a_drawer_writes(tmp_path):
    run = _tree(tmp_path, [SWAP, dict(SWAP, index=4)], {"sda": W()})
    assert _wave(run)[0] == ["wave_part=3|L:swap|swap|0|500|wait|0|", "wave_part=4|L:swap|swap|0|500|wait|0|"]


@pytest.mark.parametrize("extra", [{}, {"file": ""}, {"readback_bytes": None}, {"readback_bytes": "4000"}, {"readback_bytes": True}, {"file": None}])
def test_a_partition_with_no_file_or_a_non_numeric_readback_is_not_streamed(tmp_path, extra):
    part = {"index": 1, "role": "windows", "fs": "ntfs", "used_bytes": 7, "size_bytes": 9, "file": "p1", "readback_bytes": 4000, **extra}
    if "file" not in extra and not extra:
        part.pop("file")
    run = _tree(tmp_path, [part], {"sda": W()})
    assert _wave(run)[0] == ["wave_part=1|L:windows|ntfs|7|9|wait|0|"]


def test_a_streamed_partition_of_zero_bytes_is_done_at_once(tmp_path):
    part = dict(ESP, readback_bytes=0)
    run = _tree(tmp_path, [part], {"sda": W()})
    assert _wave(run)[0] == ["wave_part=1|L:esp|vfat|100|200|done|0|0"]


# --- the numbers of a record -------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("part,line", [
    ({"index": 1, "role": "windows", "fs": "ntfs", "used_bytes": 5, "size_bytes": 9}, "wave_part=1|L:windows|ntfs|5|9|wait|0|"),
    ({"index": 1, "role": "windows", "fs": "ntfs", "used_bytes": 0, "size_bytes": 9}, "wave_part=1|L:windows|ntfs|0|9|wait|0|"),
    ({"index": 1, "role": "windows", "fs": "ntfs", "used_bytes": None, "size_bytes": 9}, "wave_part=1|L:windows|ntfs|-1|9|wait|0|"),
    ({"index": 1, "role": "windows", "fs": "ntfs", "size_bytes": 9}, "wave_part=1|L:windows|ntfs|-1|9|wait|0|"),
    ({"index": 1, "role": "swap", "fs": "swap", "used_bytes": 77, "size_bytes": 9}, "wave_part=1|L:swap|swap|0|9|wait|0|"),
    ({"index": 1, "role": "data", "fs": "swap", "used_bytes": 77, "size_bytes": 9}, "wave_part=1|L:data|swap|0|9|wait|0|"),
    ({"index": 1, "fs": "ext4", "used_bytes": 5}, "wave_part=1|L:|ext4|5|0|wait|0|"),
    ({"index": 1, "role": "windows", "used_bytes": 5, "size_bytes": 9}, "wave_part=1|L:windows||5|9|wait|0|"),
    ({"index": 1, "role": None, "fs": None, "used_bytes": 5, "size_bytes": None}, "wave_part=1|L:||5|0|wait|0|"),
    ({"index": 12, "role": "msr", "fs": "", "used_bytes": 5, "size_bytes": 9}, "wave_part=12|L:msr||5|9|wait|0|"),
])
def test_the_used_and_size_fields_follow_the_manifest_with_minus_one_for_unmeasured_zero_for_swap_and_zero_for_no_size(tmp_path, part, line):
    run = _tree(tmp_path, [part], {"sda": {"state": "done"}})
    assert _wave(run) == ([line], 0)


def test_the_labels_come_from_lc_part_label_with_the_role_and_the_word_for_data_when_it_fails(tmp_path):
    run = _tree(tmp_path, [ESP, WIN], {"sda": {"state": "done"}})
    assert [x.split("|")[1] for x in _wave(run)[0]] == ["L:esp", "L:windows"]
    assert [x.split("|")[1] for x in _wave(run, "_lc_part_label() { return 1; }; ")[0]] == ["נתונים", "נתונים"]
    assert [x.split("|")[1] for x in _wave(run, "")[0]] == ["נתונים", "נתונים"], "no lcgui.sh loaded at all"
    assert [x.split("|")[1] for x in _wave(run, "_lc_part_label() { echo half; return 1; }; ")[0]] == ["נתונים", "נתונים"]


def test_a_partition_with_no_role_asks_for_the_empty_role(tmp_path):
    part = {"index": 1, "fs": "ntfs", "used_bytes": 5, "size_bytes": 9, "file": "p", "readback_bytes": 3}
    run = _tree(tmp_path, [part], {"sda": {"state": "done"}})
    assert _wave(run)[0][0].startswith("wave_part=1|L:|ntfs|5|9|done|3|3")


# --- nothing to say -----------------------------------------------------------------------------------------------------------------------------


def test_no_manifest_says_nothing(tmp_path):
    run = _tree(tmp_path, None, {"sda": W(s1=1)})
    assert _wave(run) == ([], 0)


@pytest.mark.parametrize("manifest", ["", "not json", "{}", '{"partitions":[]}', '{"partitions":null}', '{"partitions":{}}', "[]", '{"partitions":5}'])
def test_a_manifest_with_no_usable_partitions_says_nothing_and_succeeds(tmp_path, manifest):
    run = _tree(tmp_path, None, {"sda": W(s1=1)}, manifest=manifest)
    assert _wave(run) == ([], 0)


@pytest.mark.parametrize("index", ["x", "-1", 1.5, None])
def test_one_partition_whose_index_is_not_a_whole_number_makes_the_whole_strip_unsaid(tmp_path, index):
    parts = [ESP, dict(WIN, index=index)]
    run = _tree(tmp_path, parts, {"sda": W(s1=1)})
    assert _wave(run) == ([], 0)


def test_an_index_of_zero_is_a_partition(tmp_path):
    run = _tree(tmp_path, [dict(ESP, index=0)], {"sda": {"state": "done"}})
    assert _wave(run)[0] == ["wave_part=0|L:esp|vfat|100|200|done|1000|1000"]


def test_the_partitions_are_said_in_the_order_of_the_manifest_not_by_index(tmp_path):
    run = _tree(tmp_path, [dict(WIN, index=7), dict(ESP, index=2)], {"sda": {"state": "done"}})
    assert [x.split("|")[0] for x in _wave(run)[0]] == ["wave_part=7", "wave_part=2"]


# --- gui_capture_parts --------------------------------------------------------------------------------------------------------------------------


def P(index, role, fs, state, size, used=None, done=None):
    return {"index": index, "role": role, "fs": fs, "state": state, "size_bytes": size, "used_bytes": used, "done_bytes": done}


def _capture(tmp_path: Path, doc, *, raw: str | None = None, name: str = "station.json") -> tuple[list[str], int]:
    gui = tmp_path / "gui"
    gui.mkdir(parents=True, exist_ok=True)
    if raw is not None:
        (gui / name).write_text(raw, encoding="utf-8", newline="\n")
    elif doc is not None:
        (gui / name).write_text(json.dumps(doc), encoding="utf-8", newline="\n")
    script = f"GUI_DIR={posix(gui)!r}; . {posix(AGENT)}/lib/gui/wavepartsgui.sh; gui_capture_parts; r=$?; printf '\\nrc=%s' $r"
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    out, _, rc = proc.stdout.rpartition("\nrc=")
    return out.splitlines(), int(rc)


def _station(parts) -> dict:
    return {"task": {"estimate": {"partitions": parts}}}


def test_a_running_capture_is_one_record_per_partition_with_the_reading_one_as_copy(tmp_path):
    parts = [P(1, "esp", "vfat", "done", 200, 100, 100), P(2, "windows", "ntfs", "reading", 9000, 5000, 1200), P(3, "recovery", "ntfs", "waiting", 800, 300, 0),
             P(4, "swap", "swap", "waiting", 500, None, None)]
    assert _capture(tmp_path, _station(parts)) == ([
        "wave_part=1|EFI|vfat|100|200|done|100|100",
        "wave_part=2|Windows|ntfs|5000|9000|copy|1200|5000",
        "wave_part=3|Recovery|ntfs|300|800|wait|0|300",
        "wave_part=4|swap|swap|0|500|wait|0|",
    ], 0)


def test_the_swap_is_done_once_every_other_partition_is(tmp_path):
    done = [P(1, "esp", "vfat", "done", 200, 100, 100), P(2, "windows", "ntfs", "done", 900, 500, 500)]
    assert _capture(tmp_path, _station(done + [P(3, "swap", "swap", "waiting", 50)]))[0][-1] == "wave_part=3|swap|swap|0|50|done|0|"
    not_yet = [P(1, "esp", "vfat", "done", 200, 100, 100), P(2, "windows", "ntfs", "reading", 900, 500, 20)]
    assert _capture(tmp_path / "b", _station(not_yet + [P(3, "swap", "swap", "waiting", 50)]))[0][-1] == "wave_part=3|swap|swap|0|50|wait|0|"


def test_a_role_swap_is_a_swap_whatever_its_fs(tmp_path):
    parts = [P(1, "esp", "vfat", "reading", 200, 100, 40), P(2, "swap", "ntfs", "waiting", 500, 77, None)]
    assert _capture(tmp_path, _station(parts))[0][1] == "wave_part=2|swap|ntfs|0|500|wait|0|"
    parts[0] = P(1, "esp", "vfat", "done", 200, 100, 100)
    assert _capture(tmp_path / "b", _station(parts))[0][1] == "wave_part=2|swap|ntfs|0|500|done|0|"


def test_a_table_of_swaps_only_has_every_swap_done_and_a_fs_swap_is_a_swap_whatever_its_role(tmp_path):
    only = [P(1, "swap", "swap", "waiting", 50), P(2, "swap", "swap", "reading", 60)]
    assert _capture(tmp_path, _station(only))[0] == ["wave_part=1|swap|swap|0|50|done|0|", "wave_part=2|swap|swap|0|60|done|0|"]
    odd = [P(1, "windows", "ntfs", "done", 10, 5, 5), P(2, "data", "swap", "waiting", 70, 33)]
    got = _capture(tmp_path / "b", _station(odd))[0]
    assert got[1] == "wave_part=2|נתונים|swap|0|70|wait|0|", "swap by fs: used 33 is not said; it is not 'the swap after the rest', since the rest by role includes it"


@pytest.mark.parametrize("role,label", [("esp", "EFI"), ("msr", "MSR"), ("windows", "Windows"), ("recovery", "Recovery"), ("linux", "Linux"), ("swap", "swap"),
                                         ("data", "נתונים"), ("", "נתונים"), ("ESP", "נתונים"), ("Windows", "נתונים")])
def test_the_role_gets_its_word_and_anything_else_gets_the_word_for_data(tmp_path, role, label):
    fs = "swap" if role == "swap" else "x"
    got = _capture(tmp_path, _station([P(1, role, fs, "waiting", 10, 4)]))[0]
    assert got == [f"wave_part=1|{label}|{fs}|{0 if role == 'swap' else 4}|10|{'done' if role == 'swap' else 'wait'}|0|{'' if role == 'swap' else 4}"]


@pytest.mark.parametrize("state,out", [("waiting", "wait"), ("shrinking", "wait"), ("reading", "copy"), ("done", "done")])
def test_the_servers_state_becomes_wait_copy_or_done(tmp_path, state, out):
    got = _capture(tmp_path, _station([P(1, "windows", "ntfs", state, 100, 50, 20)]))[0]
    assert got[0].split("|")[5] == out


def test_in_is_the_used_bytes_of_a_done_partition_and_the_done_bytes_of_the_others(tmp_path):
    got = _capture(tmp_path, _station([P(1, "windows", "ntfs", "done", 100, 50, 20), P(2, "linux", "ext4", "reading", 100, 50, 20), P(3, "msr", "x", "waiting", 100, 50, None)]))[0]
    assert [x.split("|")[6] for x in got] == ["50", "20", "0"]


def test_a_done_partition_with_no_used_bytes_says_its_done_bytes_and_a_total_of_nothing(tmp_path):
    got = _capture(tmp_path, _station([P(1, "windows", "ntfs", "done", 100, None, 33)]))[0]
    assert got == ["wave_part=1|Windows|ntfs|-1|100|done|33|"]


@pytest.mark.parametrize("bad", [
    [],
    "x", 5, {"a": 1},
    [5], ["x"], [[1]], [None],
    [P(1.5, "esp", "vfat", "done", 10, 5, 5)],
    [P(-1, "esp", "vfat", "done", 10, 5, 5)],
    [P("1", "esp", "vfat", "done", 10, 5, 5)],
    [P(None, "esp", "vfat", "done", 10, 5, 5)],
    [P(1, "esp", "vfat", "stopped", 10, 5, 5)],
    [P(1, "esp", "vfat", "DONE", 10, 5, 5)],
    [P(1, "esp", "vfat", None, 10, 5, 5)],
    [P(1, "esp", "vfat", "done", -1, 5, 5)],
    [P(1, "esp", "vfat", "done", 1.5, 5, 5)],
    [P(1, "esp", "vfat", "done", None, 5, 5)],
    [P(1, "esp", "vfat", "done", "10", 5, 5)],
    [P(1, "esp", "vfat", "done", 10, -1, 5)],
    [P(1, "esp", "vfat", "done", 10, 1.5, 5)],
    [P(1, "esp", "vfat", "done", 10, "5", 5)],
    [P(1, "esp", "vfat", "done", 10, 5, -1)],
    [P(1, "esp", "vfat", "done", 10, 5, 0.5)],
    [P(1, "esp", "vfat", "done", 10, 5, "5")],
    [P(1, None, "vfat", "done", 10, 5, 5)],
    [P(1, 5, "vfat", "done", 10, 5, 5)],
    [P(1, "esp", None, "done", 10, 5, 5)],
    [P(1, "esp", 5, "done", 10, 5, 5)],
    [P(1, "esp", "vfat", "done", 10, 5, 5), P(2, "esp", "vfat", "gone", 10, 5, 5)],
])
def test_a_table_that_is_not_in_shape_leaves_the_strip_unsaid_even_when_one_row_is_good(tmp_path, bad):
    assert _capture(tmp_path, _station(bad)) == ([], 0)


@pytest.mark.parametrize("missing", ["index", "role", "fs", "state", "size_bytes"])
def test_a_row_missing_a_required_field_makes_the_whole_table_unsaid(tmp_path, missing):
    row = P(1, "esp", "vfat", "done", 10, 5, 5)
    del row[missing]
    assert _capture(tmp_path, _station([row]))[0] == []


@pytest.mark.parametrize("field", ["used_bytes", "done_bytes"])
def test_used_and_done_bytes_may_be_missing_or_null_or_zero(tmp_path, field):
    for variant in ("missing", None, 0):
        row = P(1, "esp", "vfat", "reading", 10, 5, 3)
        if variant == "missing":
            del row[field]
        else:
            row[field] = variant
        assert len(_capture(tmp_path / f"{field}{variant}", _station([row]))[0]) == 1


@pytest.mark.parametrize("doc", [{}, {"task": None}, {"task": {}}, {"task": {"estimate": None}}, {"task": {"estimate": {}}}, {"task": {"estimate": {"partitions": None}}}, [], "x", 5])
def test_a_station_file_with_no_table_or_a_document_of_another_shape_says_nothing(tmp_path, doc):
    assert _capture(tmp_path, doc)[0] == []


def test_no_station_file_or_an_empty_one_says_nothing_and_succeeds(tmp_path):
    assert _capture(tmp_path, None) == ([], 0)
    assert _capture(tmp_path / "b", None, raw="") == ([], 0)


def test_a_station_file_that_is_not_json_says_nothing_and_fails(tmp_path):
    out, rc = _capture(tmp_path, None, raw="{broken")
    assert out == [] and rc != 0


def test_the_order_of_the_table_is_kept(tmp_path):
    got = _capture(tmp_path, _station([P(9, "linux", "ext4", "waiting", 5, 5), P(2, "esp", "vfat", "waiting", 5, 5)]))[0]
    assert [x.split("|")[0] for x in got] == ["wave_part=9", "wave_part=2"]


def test_no_gui_dir_set_is_no_station_file(tmp_path):
    script = f". {posix(AGENT)}/lib/gui/wavepartsgui.sh; unset GUI_DIR; gui_capture_parts; echo \"rc=$?\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.strip() == "rc=0"
