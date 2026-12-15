"""#5389 -- negative control for `server/library/usedbackfill.py`.

Filling `used_bytes` of an old image from the partclone header at the head of each stream (#1494).
`test_old_image_used_bytes_1494.py` walks the main roads.  A mutation run showed what was still free: which
header field is read from which offset (`usedblocks`, not the super-block count), what the CRC covers (the first
106 bytes, no final XOR), each reason to refuse a header, the exact problem texts, the order in which `derive`
decides what to skip, the bounded and cleaned-up read (`read_head`), what `backfill` writes, reports and
survives, and the dry run's lines and exit codes.
"""

from __future__ import annotations

import json
import logging
import os
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from typing import ClassVar

import pytest
from conftest import MANIFEST_256, write_image

from server.library import usedbackfill
from server.library.images import ImageLibrary
from server.library.usedbackfill import (
    HEADER_SIZE,
    SOURCE,
    backfill,
    captured_raw,
    derive,
    main,
    parse_header,
    read_head,
)

BODY = struct.Struct("<15sx14s4sH16sQQQQI18x")
REPO = Path(__file__).resolve().parent.parent


def crc_of(body: bytes) -> int:
    return zlib.crc32(body) ^ 0xFFFFFFFF


def raw_header(*, magic=b"partclone-image", ptc=b"0.3.27", version=b"0002", endian=0xC0DE, fs=b"NTFS",
               device=1000 * 4096, total=1000, sb_used=11, used=22, bs=4096, tail=b"", crc=None) -> bytes:
    body = bytearray(BODY.pack(magic, ptc, version, endian, fs, device, total, sb_used, used, bs))
    if tail:
        body[88:88 + len(tail)] = tail
    assert len(body) == HEADER_SIZE - 4
    return bytes(body) + struct.pack("<I", crc_of(bytes(body)) if crc is None else crc)


# ---- parse_header --------------------------------------------------------------------------------------------

def test_the_constants():
    assert HEADER_SIZE == 110 and SOURCE == "partclone_header"
    assert BODY.size == HEADER_SIZE - 4


def test_every_field_comes_from_its_own_offset():
    got = parse_header(raw_header(fs=b"EXT4", device=7_000_000, total=900, sb_used=33, used=44, bs=512))
    assert got == {"fs": "EXT4", "device_size": 7_000_000, "total_blocks": 900, "used_blocks": 44, "block_size": 512}
    assert list(got) == ["fs", "device_size", "total_blocks", "used_blocks", "block_size"]


def test_the_used_blocks_are_the_bitmap_count_and_not_the_super_block_count():
    assert parse_header(raw_header(sb_used=999, used=5, total=1000))["used_blocks"] == 5
    assert parse_header(raw_header(sb_used=1, used=5, total=1000))["used_blocks"] == 5


@pytest.mark.parametrize("raw", [None, "x" * 110, 110, b"", b"\0" * 109, [1] * 110, memoryview(raw_header())])
def test_anything_that_is_not_whole_bytes_is_no_header(raw):
    assert parse_header(raw) is None


def test_exactly_the_header_size_is_enough_and_a_longer_stream_is_read_from_its_start():
    good = raw_header()
    assert parse_header(good[:HEADER_SIZE])["used_blocks"] == 22
    assert parse_header(good[:HEADER_SIZE - 1]) is None
    assert parse_header(good + b"\xff" * 5000)["used_blocks"] == 22
    assert parse_header(bytearray(good))["used_blocks"] == 22


@pytest.mark.parametrize("change", [{"magic": b"partclone-imagX"}, {"version": b"0001"}, {"version": b"0003"},
                                    {"endian": 0xDEC0}, {"endian": 0}])
def test_a_wrong_magic_version_or_endianness_is_refused_even_with_a_right_crc(change):
    assert parse_header(raw_header(**change)) is None


def test_the_crc_is_zlibs_without_the_final_inversion_over_the_first_106_bytes():
    body = raw_header()[:106]
    assert parse_header(body + struct.pack("<I", zlib.crc32(body) ^ 0xFFFFFFFF)) is not None
    assert parse_header(body + struct.pack("<I", zlib.crc32(body))) is None
    assert parse_header(body + struct.pack("<I", 0)) is None
    assert parse_header(body + struct.pack("<I", (zlib.crc32(body) ^ 0xFFFFFFFF) ^ 1)) is None


@pytest.mark.parametrize("at", [16, 29, 88, 100, 105])
def test_a_byte_that_nothing_reads_still_breaks_the_crc(at):
    # offsets 16-29: ptc_version; 88-105: image options.  Neither is read, both are covered.
    good = bytearray(raw_header())
    good[at] ^= 0x01
    assert parse_header(bytes(good)) is None
    fixed = bytes(good[:106]) + struct.pack("<I", crc_of(bytes(good[:106])))
    assert parse_header(fixed) is not None


def test_the_crc_covers_106_bytes_and_not_a_byte_less_or_more():
    good = bytearray(raw_header())
    short = struct.pack("<I", crc_of(bytes(good[:105])))
    assert parse_header(bytes(good[:106]) + short) is None
    longer = struct.pack("<I", crc_of(bytes(good[:107])))
    assert parse_header(bytes(good[:106]) + longer) is None


def test_a_zero_block_size_or_more_used_than_total_is_refused_and_the_edges_are_fine():
    assert parse_header(raw_header(bs=0)) is None
    assert parse_header(raw_header(bs=1))["block_size"] == 1
    assert parse_header(raw_header(total=10, used=11)) is None
    assert parse_header(raw_header(total=10, used=10))["used_blocks"] == 10
    assert parse_header(raw_header(total=10, used=0))["used_blocks"] == 0
    assert parse_header(raw_header(total=0, used=0))["total_blocks"] == 0


def test_the_file_system_name_ends_at_the_first_nul_and_a_full_field_is_whole():
    assert parse_header(raw_header(fs=b"NTFS\0junk\0"))["fs"] == "NTFS"
    assert parse_header(raw_header(fs=b"ABCDEFGHIJKLMNOP"))["fs"] == "ABCDEFGHIJKLMNOP"
    assert parse_header(raw_header(fs=b"\0NTFS"))["fs"] == ""
    assert parse_header(raw_header(fs=b"NT\xffFS"))["fs"] == "NT�FS"


# ---- captured_raw ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("fs", ["ntfs", "vfat", "fat", "fat32", "fat16", "ext4", "ext3", "ext2", "btrfs", "xfs"])
def test_the_file_systems_partclone_writes_have_a_header(fs):
    assert captured_raw({"fs": fs}) is False


@pytest.mark.parametrize("part", [{"fs": ""}, {"fs": None}, {}, {"fs": "swap"}, {"fs": "exfat"}, {"fs": "NTFS"}])
def test_anything_else_is_a_dd_capture_with_no_header(part):
    assert captured_raw(part) is True


# ---- read_head ------------------------------------------------------------------------------------------------------------

class FakeOut:
    def __init__(self, chunks, boom=False):
        self.chunks, self.asked, self.closed, self.boom = list(chunks), [], False, boom

    def read(self, n):
        self.asked.append(n)
        if len(self.asked) > 200:      # a read loop that never ends fails here, not by hanging the run
            raise AssertionError("the read loop did not stop")
        if self.boom:
            raise RuntimeError("read failed")
        if not self.chunks:
            return b""
        chunk = self.chunks.pop(0)
        if len(chunk) > n:
            self.chunks.insert(0, chunk[n:])
        return chunk[:n]

    def close(self):
        self.closed = True


class FakeProc:
    def __init__(self, out):
        self.stdout, self.events = out, []

    def kill(self):
        self.events.append("kill")

    def wait(self):
        self.events.append("wait")


class FakeTimer:
    made: ClassVar[list] = []

    def __init__(self, interval, function):
        self.interval, self.function, self.started, self.cancelled = interval, function, False, False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True


@pytest.fixture()
def spy(monkeypatch):
    FakeTimer.made = []
    calls = []
    holder = {}

    def popen(args, **kwargs):
        calls.append((args, kwargs))
        return holder["proc"]

    monkeypatch.setattr(usedbackfill.subprocess, "Popen", popen)
    monkeypatch.setattr(usedbackfill.threading, "Timer", FakeTimer)
    return calls, holder


def test_the_decompressor_is_started_the_way_the_agent_reads_a_stream(spy, tmp_path):
    calls, holder = spy
    holder["proc"] = FakeProc(FakeOut([b"x" * 110]))
    assert read_head(tmp_path / "p.zst") == b"x" * 110
    (args, kwargs), = calls
    assert args == ["zstd", "-dc", "--", str(tmp_path / "p.zst")]
    assert kwargs == {"stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL}


def test_a_given_command_is_used_and_the_path_is_the_last_argument(spy, tmp_path):
    calls, holder = spy
    holder["proc"] = FakeProc(FakeOut([b"x" * 110]))
    read_head(tmp_path / "p", cmd=("my-zstd", "-q"))
    assert calls[0][0] == ["my-zstd", "-q", str(tmp_path / "p")]


def test_it_asks_for_what_is_missing_and_stops_at_exactly_110(spy, tmp_path):
    _calls, holder = spy
    out = FakeOut([b"a" * 7, b"b" * 100, b"c" * 50])
    holder["proc"] = FakeProc(out)
    data = read_head(tmp_path / "p")
    assert data == b"a" * 7 + b"b" * 100 + b"c" * 3
    assert out.asked == [110, 103, 3]


def test_an_empty_read_ends_it_with_what_there_is_and_nothing_is_none(spy, tmp_path):
    _calls, holder = spy
    holder["proc"] = FakeProc(FakeOut([b"ab"]))
    assert read_head(tmp_path / "p") == b"ab"
    holder["proc"] = FakeProc(FakeOut([]))
    assert read_head(tmp_path / "p") == b""


def test_the_process_is_killed_closed_and_waited_for_and_the_timer_cancelled(spy, tmp_path):
    _calls, holder = spy
    out = FakeOut([b"x" * 110])
    holder["proc"] = FakeProc(out)
    read_head(tmp_path / "p")
    assert holder["proc"].events == ["kill", "wait"] and out.closed is True
    timer, = FakeTimer.made
    assert timer.started and timer.cancelled and timer.interval == 30.0
    assert timer.function == holder["proc"].kill


def test_the_timeout_is_the_one_given(spy, tmp_path):
    _calls, holder = spy
    holder["proc"] = FakeProc(FakeOut([b"x" * 110]))
    read_head(tmp_path / "p", timeout=2.5)
    assert FakeTimer.made[0].interval == 2.5


def test_a_read_that_fails_still_cleans_up_and_the_error_is_not_swallowed(spy, tmp_path):
    _calls, holder = spy
    out = FakeOut([], boom=True)
    holder["proc"] = FakeProc(out)
    with pytest.raises(RuntimeError, match="read failed"):
        read_head(tmp_path / "p")
    assert holder["proc"].events == ["kill", "wait"] and out.closed is True and FakeTimer.made[0].cancelled


def test_a_decompressor_that_cannot_start_is_none_and_the_log_names_it(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="imagesrv.usedbackfill"):
        assert read_head(tmp_path / "p", cmd=(str(tmp_path / "no-such-zstd"), "-dc")) is None
    assert f"cannot run {tmp_path / 'no-such-zstd'}: " in caplog.text


def test_a_command_that_hangs_is_killed_by_the_timeout_and_what_it_wrote_is_returned(tmp_path):
    script = "import sys,time;sys.stdout.buffer.write(b'x'*10);sys.stdout.flush();time.sleep(60)"
    assert read_head(tmp_path / "p", cmd=(sys.executable, "-c", script), timeout=1) == b"x" * 10


def test_the_real_path_reaches_the_command(tmp_path):
    script = "import sys;sys.stdout.buffer.write(sys.argv[-1].encode().ljust(110, b'-')[:110])"
    got = read_head(tmp_path / "stream", cmd=(sys.executable, "-c", script))
    assert got.startswith(str(tmp_path / "stream").encode()[:100]) and len(got) == 110


# ---- derive -----------------------------------------------------------------------------------------------------------------

WIN_SIZE = 254803968000


def part(index=3, fs="ntfs", file="p3.win.pcl.zst", size=WIN_SIZE, used=None, **more):
    return {"index": index, "role": "windows", "fs": fs, "file": file, "size_bytes": size, "used_bytes": used, **more}


def manifest_in(folder: Path, *parts, **more) -> dict:
    for p in parts:
        if isinstance(p, dict) and isinstance(p.get("file"), str) and p["file"] not in ("", "null") \
                and "/" not in p["file"]:
            (folder / p["file"]).write_bytes(b"stream")
    return {"id": "img_000001", "_dir": str(folder), "partitions": list(parts), **more}


def never(path):
    pytest.fail(f"read called on {path}")


def head(used=20, bs=4096, total=1000):
    return raw_header(used=used, bs=bs, total=total)


@pytest.mark.parametrize("extra", [{"_dir": ""}, {"_dir": None}, {"_available": False}])
def test_an_image_with_no_folder_or_not_reachable_is_not_read(tmp_path, extra):
    manifest = {**manifest_in(tmp_path, part()), **extra}
    assert derive(manifest, read=never) == ({}, [])


def test_no_folder_key_at_all_is_not_read(tmp_path):
    manifest = manifest_in(tmp_path, part())
    del manifest["_dir"]
    assert derive(manifest, read=never) == ({}, [])


def test_a_manifest_with_no_availability_flag_is_read(tmp_path):
    manifest = manifest_in(tmp_path, part())
    assert "_available" not in manifest
    assert derive(manifest, read=lambda p: head(used=2)) == ({3: 2 * 4096}, [])


@pytest.mark.parametrize("partitions", [None, [], "x", {}])
def test_no_usable_partitions_gives_nothing(tmp_path, partitions):
    assert derive({"_dir": str(tmp_path), "partitions": partitions}, read=never) == ({}, [])


def test_what_is_not_a_partition_row_is_skipped_and_the_scan_goes_on(tmp_path):
    manifest = manifest_in(tmp_path, "junk", None, 7, part())
    assert derive(manifest, read=lambda p: head(used=1)) == ({3: 4096}, [])


@pytest.mark.parametrize("used", [0, 1, 123456])
def test_a_measured_partition_is_never_read_not_even_when_it_is_zero(tmp_path, used):
    assert derive(manifest_in(tmp_path, part(used=used)), read=never) == ({}, [])


@pytest.mark.parametrize("name", [None, "", "  ", "null", " null ", 5])
def test_a_partition_with_no_stream_file_is_skipped(tmp_path, name):
    manifest = {"_dir": str(tmp_path), "partitions": [part(file=name)]}
    assert derive(manifest, read=never) == ({}, [])


@pytest.mark.parametrize("fs", ["", None, "swap", "exfat"])
def test_a_dd_capture_is_skipped_without_a_problem(tmp_path, fs):
    assert derive(manifest_in(tmp_path, part(fs=fs)), read=never) == ({}, [])


def test_the_file_is_read_through_the_guard_in_the_images_folder(tmp_path):
    seen = []
    manifest = manifest_in(tmp_path, part())

    def read(path):
        seen.append(path)
        return head(used=1)

    derive(manifest, read=read)
    assert seen == [(tmp_path / "p3.win.pcl.zst").resolve()] or seen == [tmp_path / "p3.win.pcl.zst"]


@pytest.mark.parametrize("name", ["missing.pcl.zst", "../x.pcl.zst", "a/b.pcl.zst", ".", ".."])
def test_a_missing_or_unsafe_file_is_reported_by_index_and_never_read(tmp_path, name):
    manifest = {"_dir": str(tmp_path), "partitions": [part(index=4, file=name)]}
    assert derive(manifest, read=never) == ({}, ["p4: file missing or unsafe"])


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_symlink_is_not_followed(tmp_path):
    (tmp_path / "real").write_bytes(head())
    (tmp_path / "p3.win.pcl.zst").symlink_to(tmp_path / "real")
    manifest = {"_dir": str(tmp_path), "partitions": [part()]}
    assert derive(manifest, read=never) == ({}, ["p3: file missing or unsafe"])


def test_a_reader_that_returns_none_is_could_not_run_zstd(tmp_path):
    manifest = manifest_in(tmp_path, part(index=5))
    assert derive(manifest, read=lambda p: None) == ({}, ["p5: could not run zstd"])


@pytest.mark.parametrize("raw", [b"", b"\0" * 110, raw_header()[:109], raw_header(magic=b"nope" * 3 + b"xyz")])
def test_a_reader_that_returns_no_valid_header_is_reported(tmp_path, raw):
    manifest = manifest_in(tmp_path, part(index=5))
    assert derive(manifest, read=lambda p: raw) == ({}, ["p5: no valid partclone v2 header"])


def test_the_value_is_used_blocks_times_block_size_keyed_by_the_partition_index(tmp_path):
    manifest = manifest_in(tmp_path, part(index=2, file="a"), part(index=9, file="b"))
    heads = {"a": head(used=3, bs=512), "b": head(used=7, bs=4096)}
    got = derive(manifest, read=lambda p: heads[Path(p).name])
    assert got == ({2: 1536, 9: 28672}, [])


def test_the_value_may_equal_the_partition_but_not_exceed_it(tmp_path):
    manifest = manifest_in(tmp_path, part(size=4096 * 20))
    assert derive(manifest, read=lambda p: head(used=20)) == ({3: 4096 * 20}, [])
    values, problems = derive(manifest, read=lambda p: head(used=21))
    assert values == {} and problems == [f"p3: header says {4096 * 21} bytes used, more than the partition ({4096 * 20})"]


@pytest.mark.parametrize("size", [None, "100", True, 1.5, -1, [], 0])
def test_a_partition_with_no_known_size_is_not_trusted_and_says_so(tmp_path, size):
    manifest = manifest_in(tmp_path, part(size=size))
    values, problems = derive(manifest, read=lambda p: head(used=1))
    shown = None if size in (None, "100", True, 1.5, -1, []) else size
    assert values == {} and len(problems) == 1 and problems[0].startswith("p3: header says 4096 bytes used")
    assert problems[0].endswith(f"more than the partition ({shown})")


def test_the_size_key_missing_altogether_is_the_same(tmp_path):
    row = part()
    del row["size_bytes"]
    values, problems = derive(manifest_in(tmp_path, row), read=lambda p: head(used=1))
    assert values == {} and problems == ["p3: header says 4096 bytes used, more than the partition (None)"]


def test_one_bad_partition_does_not_hide_the_next(tmp_path):
    manifest = manifest_in(tmp_path, part(index=1, file="a"), part(index=2, file="b"), part(index=3, file="c"))
    heads = {"a": None, "b": head(used=1), "c": b"x"}
    values, problems = derive(manifest, read=lambda p: heads[Path(p).name])
    assert values == {2: 4096} and problems == ["p1: could not run zstd", "p3: no valid partclone v2 header"]


# ---- backfill -------------------------------------------------------------------------------------------------------------------

def old_image(image_id="img_5790e4") -> dict:
    esp, win = MANIFEST_256["partitions"]
    return {**MANIFEST_256, "id": image_id, "partitions": [esp, {**win, "used_bytes": None}]}


def good_reader(used=20):
    return lambda path: head(used=used, total=10**9)


def on_disk(root, image_id):
    return json.loads((root / image_id / "manifest.json").read_text(encoding="utf-8"))


def test_a_pass_writes_the_value_and_the_source_and_reports_each_image_to_the_callback(tmp_path):
    write_image(tmp_path, old_image())
    reported = []
    results = backfill(ImageLibrary(tmp_path), read=good_reader(20), report=reported.append)
    assert results == [{"image_id": "img_5790e4", "written": {3: 20 * 4096}, "problems": []}] == reported
    assert on_disk(tmp_path, "img_5790e4")["partitions"][1]["used_bytes_source"] == "partclone_header"


def test_an_image_with_nothing_to_do_is_not_in_the_results_and_not_reported(tmp_path):
    done = old_image("img_aaaaaa")
    done["partitions"] = [{**p, "used_bytes": p.get("used_bytes") or 5} for p in done["partitions"]]
    write_image(tmp_path, done)
    reported = []
    assert backfill(ImageLibrary(tmp_path), read=never, report=reported.append) == [] and reported == []


def test_without_a_callback_the_results_are_still_returned(tmp_path):
    write_image(tmp_path, old_image())
    assert len(backfill(ImageLibrary(tmp_path), read=good_reader())) == 1


def test_what_the_library_did_not_write_is_not_claimed_and_the_pass_says_so(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    lib = ImageLibrary(tmp_path)
    monkeypatch.setattr(lib, "record_used_bytes", lambda *a: [])
    result, = backfill(lib, read=good_reader())
    assert result == {"image_id": "img_5790e4", "written": {}, "problems": ["manifest not updated"]}


def test_only_the_indexes_the_library_reports_are_in_written(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    lib = ImageLibrary(tmp_path)
    found = lib.scan()["img_5790e4"]
    two = [dict(p) for p in found["partitions"]]
    two[0]["used_bytes"] = None
    found = {**found, "partitions": two}
    monkeypatch.setattr(lib, "scan", lambda: {"img_5790e4": found})
    monkeypatch.setattr(lib, "record_used_bytes", lambda image_id, values, source: [3])
    result, = backfill(lib, read=good_reader())
    assert result["written"] == {3: 20 * 4096} and 1 not in result["written"]


def test_the_library_is_asked_with_the_image_the_values_and_the_source(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    lib = ImageLibrary(tmp_path)
    asked = []
    monkeypatch.setattr(lib, "record_used_bytes", lambda *a: asked.append(a) or [3])
    backfill(lib, read=good_reader(2))
    assert asked == [("img_5790e4", {3: 2 * 4096}, "partclone_header")]


def test_an_image_with_problems_and_no_values_is_reported_and_nothing_is_written(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    lib = ImageLibrary(tmp_path)
    monkeypatch.setattr(lib, "record_used_bytes", lambda *a: pytest.fail("nothing to write"))
    result, = backfill(lib, read=lambda p: None)
    assert result == {"image_id": "img_5790e4", "written": {}, "problems": ["p3: could not run zstd"]}


@pytest.mark.parametrize("error", [OSError("disk gone"), ValueError("bad manifest")])
def test_a_failure_of_one_image_is_its_report_and_the_next_image_is_still_done(tmp_path, monkeypatch, error):
    write_image(tmp_path, old_image("img_aaaaaa"))
    write_image(tmp_path, old_image("img_bbbbbb"))
    lib = ImageLibrary(tmp_path)
    real = derive

    def flaky(manifest, *, read):
        if manifest["id"] == "img_aaaaaa":
            raise error
        return real(manifest, read=read)

    monkeypatch.setattr(usedbackfill, "derive", flaky)
    first, second = backfill(lib, read=good_reader())
    assert first == {"image_id": "img_aaaaaa", "written": {}, "problems": [f"{type(error).__name__}: {error}"]}
    assert second["image_id"] == "img_bbbbbb" and second["written"] == {3: 20 * 4096}


def test_a_failure_that_is_neither_os_nor_value_error_is_not_swallowed(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    monkeypatch.setattr(usedbackfill, "derive", lambda manifest, *, read: (_ for _ in ()).throw(KeyError("x")))
    with pytest.raises(KeyError):
        backfill(ImageLibrary(tmp_path), read=good_reader())


def test_a_failure_after_values_were_derived_leaves_no_values_in_the_report(tmp_path, monkeypatch):
    write_image(tmp_path, old_image())
    lib = ImageLibrary(tmp_path)

    def boom(*a):
        raise OSError("write failed")

    monkeypatch.setattr(lib, "record_used_bytes", boom)
    result, = backfill(lib, read=good_reader())
    assert result == {"image_id": "img_5790e4", "written": {}, "problems": ["OSError: write failed"]}


# ---- main (the dry run) ------------------------------------------------------------------------------------------------------------

def folder_with(tmp_path, parts, files):
    folder = tmp_path / "img_dry"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({"partitions": parts}), encoding="utf-8")
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return folder


@pytest.fixture()
def head_of_file(monkeypatch):
    monkeypatch.setattr(usedbackfill, "read_head", lambda path: Path(path).read_bytes()[:110])


@pytest.mark.parametrize("argv", [[], ["a", "b"]])
def test_the_wrong_number_of_arguments_is_usage_and_two(capsys, argv):
    assert main(argv) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "usage: python -m server.library.usedbackfill <image_dir>\n"


def test_no_argument_list_reads_the_command_line(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["usedbackfill", "one", "two"])
    assert main() == 2 and "usage:" in capsys.readouterr().err


@pytest.mark.parametrize("content", [None, "{not json", ""])
def test_an_unreadable_manifest_is_two_and_the_reason_is_on_stderr(tmp_path, capsys, content):
    folder = tmp_path / "img_dry"
    folder.mkdir()
    if content is not None:
        (folder / "manifest.json").write_text(content, encoding="utf-8")
    assert main([str(folder)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.startswith("cannot read manifest: ")


def test_a_manifest_with_no_partitions_prints_nothing_and_is_fine(tmp_path, capsys):
    folder = folder_with(tmp_path, [], {})
    assert main([str(folder)]) == 0 and capsys.readouterr().out == ""
    (folder / "manifest.json").write_text("{}", encoding="utf-8")
    assert main([str(folder)]) == 0


def test_each_line_says_what_the_header_says_and_what_the_manifest_has(tmp_path, capsys, head_of_file):
    parts = [part(index=1, file="a.zst", size=1000, used=None), part(index=2, file="b.zst", size=2000, used=0),
             part(index=3, file="c.zst", size=3000, used=77)]
    files = {"a.zst": raw_header(fs=b"EXT4", used=5, total=9, bs=512), "b.zst": raw_header(used=1, total=9),
             "c.zst": raw_header(used=2, total=9)}
    folder = folder_with(tmp_path, parts, files)
    assert main([str(folder)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "p1 a.zst fs=EXT4 block_size=512 used_blocks=5 total_blocks=9 used_bytes=2560 manifest_used_bytes=null size_bytes=1000",
        "p2 b.zst fs=NTFS block_size=4096 used_blocks=1 total_blocks=9 used_bytes=4096 manifest_used_bytes=0 size_bytes=2000",
        "p3 c.zst fs=NTFS block_size=4096 used_blocks=2 total_blocks=9 used_bytes=8192 manifest_used_bytes=77 size_bytes=3000",
    ]


def test_rows_with_no_stream_file_and_rows_that_are_not_rows_are_skipped(tmp_path, capsys, head_of_file):
    parts = ["junk", None, part(index=1, file=None), part(index=2, file=""), part(index=3, file="null"),
             part(index=4, file="d.zst")]
    folder = folder_with(tmp_path, parts, {"d.zst": raw_header()})
    assert main([str(folder)]) == 0
    assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == ["p4"]


def test_a_raw_capture_is_named_and_is_not_a_failure(tmp_path, capsys, head_of_file):
    folder = folder_with(tmp_path, [part(index=2, fs="", file="m.zst")], {"m.zst": b"\0" * 110})
    assert main([str(folder)]) == 0
    assert capsys.readouterr().out == "p2 m.zst RAW DD CAPTURE (no partclone header)\n"


@pytest.mark.parametrize("name, data", [("missing.zst", None), ("bad.zst", b"garbage"), ("../x.zst", None)])
def test_a_file_with_no_valid_header_is_named_and_makes_the_run_fail_but_the_rest_is_printed(
        tmp_path, capsys, head_of_file, name, data):
    parts = [part(index=1, file=name), part(index=2, file="ok.zst")]
    files = {"ok.zst": raw_header()}
    if data is not None:
        files[name] = data
    folder = folder_with(tmp_path, parts, files)
    assert main([str(folder)]) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == f"p1 {name} NO VALID HEADER" and lines[1].startswith("p2 ok.zst fs=NTFS")


def test_the_dry_run_writes_nothing(tmp_path, head_of_file):
    folder = folder_with(tmp_path, [part(index=1, file="a.zst")], {"a.zst": raw_header()})
    before = sorted((p.name, p.read_bytes()) for p in folder.iterdir())
    main([str(folder)])
    assert sorted((p.name, p.read_bytes()) for p in folder.iterdir()) == before


def test_run_as_a_module_it_exits_with_the_code_of_main(tmp_path):
    done = subprocess.run([sys.executable, "-m", "server.library.usedbackfill"], cwd=REPO, check=False,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert done.returncode == 2 and "usage: python -m server.library.usedbackfill <image_dir>" in done.stderr


def test_a_stream_that_stops_one_byte_short_is_asked_for_that_byte(spy, tmp_path):
    _calls, holder = spy
    out = FakeOut([b"a" * 109, b"b" * 5])
    holder["proc"] = FakeProc(out)
    assert read_head(tmp_path / "p") == b"a" * 109 + b"b"
    assert out.asked == [110, 1]


def test_a_decompressor_that_is_there_but_cannot_be_run_is_none_too(tmp_path, caplog):
    # a folder in place of the program: the OS refuses with PermissionError, not FileNotFoundError
    with caplog.at_level(logging.WARNING, logger="imagesrv.usedbackfill"):
        assert read_head(tmp_path / "p", cmd=(str(tmp_path),)) is None
    assert "cannot run" in caplog.text
