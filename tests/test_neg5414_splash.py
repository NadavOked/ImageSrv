"""#5414 (child of #5169) -- splash.sh: the last-resort static screen painted straight onto the framebuffer, run on a "framebuffer" that is a temp file.

`splash_draw` centres a prebuilt raw XRGB8888 block on a frame of the framebuffer's own size and stride, filled with the block's corner pixel, and returns 0 only
when the whole frame was written. Here the framebuffer is a file, the sysfs (`virtual_size`, `stride`, `bits_per_pixel`, the vtconsole bind files) is a tree built in a
temp dir, and the block is a few bytes written by the test: the expected frame is built in Python, byte for byte, and compared with what the function wrote.
Every refusal is asked for its exact log line, exit code, and that the framebuffer was not touched. `dd`, `head` and `/dev/full` are used for the failures that a
real machine gives and a temp file does not. Nothing here touches a real device.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from native import requires_native
from test_agent import BASH, posix

pytestmark = requires_native(("bash", BASH))

AGENT = Path(__file__).resolve().parent.parent / "agent"
FB_BYTES = b"FB-UNTOUCHED"


class Screen:
    """One room: a framebuffer file, a sysfs, a splash dir. Pixels are 4 bytes; the block's pixel (x, y) is bytes([x + 1, y + 1, 7, 255])."""

    def __init__(self, tmp_path: Path, *, w=8, h=4, stride=None, bpp="32", block=(4, 2), vtcons=()):
        self.t = tmp_path
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.run = tmp_path / "run"
        self.run.mkdir()
        self.splash = tmp_path / "splash"
        self.splash.mkdir()
        self.sysroot = tmp_path / "root"
        self.fb = tmp_path / "fb0"
        self.fb.write_bytes(FB_BYTES)
        self.w, self.h = w, h
        self.stride = w * 4 if stride is None else stride
        self.bw, self.bh = block
        gfx = self.sysroot / "sys" / "class" / "graphics" / "fb0"
        gfx.mkdir(parents=True)
        self.gfx = gfx
        (gfx / "virtual_size").write_text(f"{w},{h}\n", encoding="utf-8")
        (gfx / "stride").write_text(f"{self.stride}\n", encoding="utf-8")
        (gfx / "bits_per_pixel").write_text(f"{bpp}\n", encoding="utf-8")
        self.raw = self.splash / f"splash-{self.bw}x{self.bh}.raw"
        self.raw.write_bytes(self.block_bytes())
        for name, text in vtcons:
            d = self.sysroot / "sys" / "class" / "vtconsole" / name
            d.mkdir(parents=True)
            (d / "name").write_text(text + "\n", encoding="utf-8")
            (d / "bind").write_text("1\n", encoding="utf-8")

    def block_bytes(self) -> bytes:
        return b"".join(bytes([x + 1, y + 1, 7, 255]) for y in range(self.bh) for x in range(self.bw))

    def expected(self) -> bytes:
        """The frame by the rules in the header of splash.sh: background = the block's first pixel, block centred, stride padding is background too."""
        total = self.stride * self.h
        bg = self.block_bytes()[:4]
        frame = bytearray((bg * (total // 4 + 1))[:total])     # the background pixel repeated over the whole buffer, not per row
        x0 = (self.w - self.bw) // 2 * 4
        y0 = (self.h - self.bh) // 2
        for r in range(self.bh):
            at = (y0 + r) * self.stride + x0
            frame[at : at + self.bw * 4] = self.block_bytes()[r * self.bw * 4 : (r + 1) * self.bw * 4]
        return bytes(frame)

    def draw(self, *, fb=None, pre: str = "") -> tuple[int, list[str]]:
        fbp = posix(self.fb) if fb is None else fb
        script = (f"RUN_DIR={posix(self.run)!r}; SYSROOT={posix(self.sysroot)!r}; FB_DEV={fbp!r}; SPLASH_DIR={posix(self.splash)!r}; "
                  "log() { printf '%s\\n' \"$*\" >> \"$RUN_DIR/log\"; }; "
                  f". {posix(AGENT)}/lib/gui/splash.sh; SPLASH_DIR={posix(self.splash)!r}; {pre} splash_draw; echo rc=$?")
        proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=120, check=False)
        rc = int(proc.stdout.splitlines()[-1].removeprefix("rc="))
        return rc, self.log()

    def log(self) -> list[str]:
        f = self.run / "log"
        return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


# --- the picture --------------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("kw", [
    {},                                                    # padded: 8x4, stride 32 = w*4 exactly
    {"stride": 40},                                        # a padded stride: 2 background pixels at every row's end
    {"stride": 34},                                        # a stride that is not even a whole pixel more
    {"w": 9, "h": 5},                                      # odd leftovers: the block sits at floor((9-4)/2) and floor((5-2)/2)
    {"w": 4, "h": 2},                                      # the block is the whole screen: no background at all
    {"w": 4, "h": 3, "block": (4, 2)},                     # only the rows are centred
    {"w": 6, "h": 2, "block": (4, 2)},                     # only the columns are centred
    {"w": 16, "h": 9, "stride": 64 + 12, "block": (5, 3)},
    {"w": 33, "h": 20, "block": (7, 5)},                   # a frame longer than the doubling steps reach at once
])
def test_the_frame_is_the_block_centred_on_the_background_at_the_framebuffers_stride(tmp_path, kw):
    s = Screen(tmp_path, **kw)
    assert s.draw() == (0, [f"splash: the static screen is up ({s.w}x{s.h})"])
    assert s.fb.read_bytes() == s.expected()
    assert len(s.fb.read_bytes()) == s.stride * s.h


def test_a_good_draw_leaves_splash_on_and_no_frame_files_and_logs_after_splash_on_exists(tmp_path):
    s = Screen(tmp_path)
    pre = 'log() { [ -e "$RUN_DIR/splash.on" ] && echo on >> "$RUN_DIR/order" || echo off >> "$RUN_DIR/order"; printf "%s\\n" "$*" >> "$RUN_DIR/log"; }; '
    assert s.draw(pre=pre)[0] == 0
    assert (s.run / "splash.on").is_file() and (s.run / "splash.on").stat().st_size == 0
    assert (s.run / "order").read_text(encoding="utf-8") == "on\n", "splash.on is written before the log line, so log() keeps the line off the screen"
    assert not (s.run / "splash.frame").exists() and not (s.run / "splash.frame.part").exists()


def test_the_first_prebuilt_screen_by_name_is_the_one_drawn(tmp_path):
    s = Screen(tmp_path, block=(4, 2))
    other = s.splash / "splash-2x2.raw"
    other.write_bytes(bytes(range(16)))
    assert s.draw()[0] == 0
    assert s.fb.read_bytes() != s.expected(), "splash-2x2.raw sorts before splash-4x2.raw and is the one the glob gives"
    s2 = Screen(tmp_path / "b", block=(2, 2))
    assert s2.draw()[0] == 0 and s2.fb.read_bytes() == s2.expected()


# --- the refusals: 1, the reason in the journal, and the framebuffer left as it was -------------------------------------------------------------------


def _refused(s: Screen, reason: str, *, frame_gone: bool = True, **kw) -> None:
    (s.run / "log").unlink(missing_ok=True)
    rc, log = s.draw(**kw)
    assert (rc, log) == (1, [reason])
    assert s.fb.read_bytes() == FB_BYTES, "a refused draw writes nothing to the framebuffer"
    assert not (s.run / "splash.on").exists()
    if frame_gone:
        assert not (s.run / "splash.frame").exists()


def test_a_framebuffer_that_is_not_there_or_not_writable_is_refused(tmp_path):
    s = Screen(tmp_path)
    missing = posix(tmp_path / "nofb")
    _refused(s, f"splash: no framebuffer at {missing}", fb=missing)
    if os.name == "posix" and os.geteuid() != 0:
        s.fb.chmod(0o444)
        _refused(s, f"splash: no framebuffer at {posix(s.fb)}")
        s.fb.chmod(0o644)


def test_no_prebuilt_screen_is_refused(tmp_path):
    s = Screen(tmp_path)
    s.raw.unlink()
    _refused(s, f"splash: no prebuilt screen in {posix(s.splash)}")
    (s.splash / "splash-4x2.raw.bak").write_bytes(b"x")
    (s.splash / "splash-4.raw").write_bytes(b"x")
    (s.splash / "other-4x2.raw").write_bytes(b"x")
    _refused(s, f"splash: no prebuilt screen in {posix(s.splash)}")


@pytest.mark.parametrize("missing", ["virtual_size", "stride", "bits_per_pixel"])
def test_a_mode_file_that_cannot_be_read_is_refused(tmp_path, missing):
    s = Screen(tmp_path)
    (s.gfx / missing).unlink()
    _refused(s, f"splash: cannot read the mode of {posix(s.fb)}")


@pytest.mark.parametrize("missing", ["virtual_size", "stride", "bits_per_pixel"])
def test_a_mode_file_that_is_empty_is_refused_as_unreadable(tmp_path, missing):
    s = Screen(tmp_path)
    (s.gfx / missing).write_text("", encoding="utf-8")
    _refused(s, f"splash: cannot read the mode of {posix(s.fb)}")


@pytest.mark.parametrize("size,stride,shown", [
    ("800", "3200", "4 x 2 on 800 x , stride 3200"),            # no height
    ("a,4", "32", "4 x 2 on a x 4, stride 32"),
    ("8,b", "32", "4 x 2 on 8 x b, stride 32"),
    ("8,4", "x", "4 x 2 on 8 x 4, stride x"),
    ("8,4", "-32", "4 x 2 on 8 x 4, stride -32"),
    ("8, 4", "32", "4 x 2 on 8 x  4, stride 32"),                # IFS is only the comma: the space stays in the height
    ("8,4,2", "32", "4 x 2 on 8 x 4,2, stride 32"),
])
def test_sizes_that_are_not_plain_numbers_are_refused(tmp_path, size, stride, shown):
    s = Screen(tmp_path)
    (s.gfx / "virtual_size").write_text(size + "\n", encoding="utf-8")
    (s.gfx / "stride").write_text(stride + "\n", encoding="utf-8")
    _refused(s, f"splash: unreadable sizes ({shown})")


def test_a_block_name_that_has_no_numbers_is_refused_as_unreadable(tmp_path):
    s = Screen(tmp_path)
    s.raw.rename(s.splash / "splash-axb.raw")
    _refused(s, "splash: unreadable sizes (a x b on 8 x 4, stride 32)")


@pytest.mark.parametrize("bpp", ["16", "24", "8", "64", "", "x", "320", "032"])
def test_only_32_bits_per_pixel_is_drawn(tmp_path, bpp):
    s = Screen(tmp_path, bpp=bpp)
    _refused(s, f"splash: {bpp}bpp framebuffer, only 32 is drawn")


@pytest.mark.parametrize("w,h,stride,block,shown", [
    (3, 4, 12, (4, 2), "4x2 does not fit 3x4"),
    (8, 1, 32, (4, 2), "4x2 does not fit 8x1"),
    (8, 4, 28, (4, 2), "4x2 does not fit 8x4"),             # stride below w*4
    (8, 4, 31, (4, 2), "4x2 does not fit 8x4"),
])
def test_a_block_larger_than_the_screen_or_a_stride_below_the_width_is_refused(tmp_path, w, h, stride, block, shown):
    s = Screen(tmp_path, w=w, h=h, stride=stride, block=block)
    _refused(s, f"splash: {shown}")


@pytest.mark.parametrize("w,h,stride,block", [(4, 2, 16, (4, 2)), (4, 3, 16, (4, 2)), (5, 2, 20, (4, 2)), (8, 4, 32, (8, 4))])
def test_a_block_exactly_as_large_as_the_screen_is_drawn(tmp_path, w, h, stride, block):
    s = Screen(tmp_path, w=w, h=h, stride=stride, block=block)
    assert s.draw()[0] == 0 and s.fb.read_bytes() == s.expected()


@pytest.mark.parametrize("delta", [-1, 1, -4, 4])
def test_a_raw_file_whose_size_is_not_width_times_height_times_four_is_refused(tmp_path, delta):
    s = Screen(tmp_path)
    data = s.raw.read_bytes()
    s.raw.write_bytes(data[:delta] if delta < 0 else data + b"\0" * delta)
    _refused(s, f"splash: {posix(s.raw)} is not 4x2")


def test_a_raw_file_that_is_empty_is_refused(tmp_path):
    s = Screen(tmp_path)
    s.raw.write_bytes(b"")
    _refused(s, f"splash: {posix(s.raw)} is not 4x2")


# --- the failures a real machine gives and a temp file does not --------------------------------------------------------------------------------


def test_a_head_that_cannot_run_cannot_build_the_frame(tmp_path):
    s = Screen(tmp_path)
    # #5424: the frame file this path opens is removed, like on every other refusal (depends on PR #5448)
    _refused(s, "splash: cannot build the frame", pre="head() { return 1; }; ")


def test_a_head_that_fails_while_the_frame_doubles_removes_the_frame_and_says_so(tmp_path):
    s = Screen(tmp_path)
    pre = 'head() { if [ -e "$RUN_DIR/head.once" ]; then return 1; fi; : > "$RUN_DIR/head.once"; command head "$@"; }; '
    _refused(s, "splash: cannot build the frame", pre=pre)
    assert not (s.run / "splash.frame.part").exists()


def test_a_dd_that_fails_on_a_row_removes_the_frame_and_names_the_row(tmp_path):
    s = Screen(tmp_path)
    pre = 'dd() { _k=$(cat "$RUN_DIR/dd.n" 2>/dev/null || echo 0); echo $((_k + 1)) > "$RUN_DIR/dd.n"; [ "$_k" -ne 1 ] || return 1; command dd "$@"; }; '
    _refused(s, "splash: cannot place row 1", pre=pre)


def test_a_frame_that_is_not_the_total_size_is_refused_and_removed(tmp_path):
    s = Screen(tmp_path)
    pre = 'dd() { command dd "$@" 2>/dev/null; _k=$(cat "$RUN_DIR/dd.n" 2>/dev/null || echo 0); echo $((_k + 1)) > "$RUN_DIR/dd.n"; [ "$_k" -ne 1 ] || printf XX >> "$RUN_DIR/splash.frame"; return 0; }; '
    _refused(s, f"splash: the frame is not {s.stride * s.h} bytes", pre=pre)


@pytest.mark.skipif(not Path("/dev/full").exists(), reason="/dev/full is a Linux device")
def test_a_framebuffer_that_cannot_take_the_write_removes_the_frame_and_is_refused(tmp_path):
    s = Screen(tmp_path)
    (s.sysroot / "sys" / "class" / "graphics" / "full").mkdir()
    for n in ("virtual_size", "stride", "bits_per_pixel"):
        (s.sysroot / "sys" / "class" / "graphics" / "full" / n).write_bytes((s.gfx / n).read_bytes())
    rc, log = s.draw(fb="/dev/full")
    assert (rc, log) == (1, ["splash: writing /dev/full failed"])
    assert not (s.run / "splash.on").exists() and not (s.run / "splash.frame").exists()


# --- the kernel console: unbound from the framebuffer before the picture goes up --------------------------------------------------------------


def test_a_console_bound_to_the_frame_buffer_is_unbound_and_the_others_are_left(tmp_path):
    s = Screen(tmp_path, vtcons=[("vtcon0", "(S) dummy device"), ("vtcon1", "(M) frame buffer device"), ("vtcon2", "(M) frame buffer device 2"), ("vtcon3", "Frame Buffer"), ("vtcon4", "(M) frame device")])
    assert s.draw() == (0, ["splash: the static screen is up (8x4)"])
    bind = {n: (s.sysroot / "sys" / "class" / "vtconsole" / n / "bind").read_text(encoding="utf-8") for n in ("vtcon0", "vtcon1", "vtcon2", "vtcon3", "vtcon4")}
    assert bind == {"vtcon0": "1\n", "vtcon1": "0\n", "vtcon2": "0\n", "vtcon3": "1\n", "vtcon4": "1\n"}


def test_a_console_whose_name_cannot_be_read_is_skipped(tmp_path):
    s = Screen(tmp_path, vtcons=[("vtcon1", "frame buffer")])
    (s.sysroot / "sys" / "class" / "vtconsole" / "vtcon1" / "name").unlink()
    assert s.draw() == (0, ["splash: the static screen is up (8x4)"])
    assert (s.sysroot / "sys" / "class" / "vtconsole" / "vtcon1" / "bind").read_text(encoding="utf-8") == "1\n"


def test_a_console_that_cannot_be_unbound_is_said_but_the_picture_still_goes_up(tmp_path):
    s = Screen(tmp_path, vtcons=[("vtcon1", "frame buffer")])
    bind = s.sysroot / "sys" / "class" / "vtconsole" / "vtcon1" / "bind"
    bind.unlink()
    bind.mkdir()
    rc, log = s.draw()
    assert rc == 0 and log == ["splash: the text console stays bound -- it may draw over the screen", "splash: the static screen is up (8x4)"]
    assert s.fb.read_bytes() == s.expected()


def test_the_console_is_unbound_before_the_picture_is_written(tmp_path):
    s = Screen(tmp_path, vtcons=[("vtcon1", "frame buffer")])
    pre = f'cat() {{ [ "$(command cat "{posix(s.sysroot)}/sys/class/vtconsole/vtcon1/bind")" = 0 ] && echo unbound >> "$RUN_DIR/order" || echo bound >> "$RUN_DIR/order"; command cat "$@"; }}; '
    assert s.draw(pre=pre)[0] == 0
    assert (s.run / "order").read_text(encoding="utf-8").splitlines()[-1] == "unbound"


def test_no_vtconsole_at_all_is_no_problem(tmp_path):
    s = Screen(tmp_path)
    assert s.draw()[0] == 0 and s.fb.read_bytes() == s.expected()


# --- the defaults ------------------------------------------------------------------------------------------------------------------------------


def test_the_framebuffer_is_dev_fb0_when_fb_dev_is_not_set_and_nothing_is_written_when_there_is_no_screen_to_draw(tmp_path):
    """SPLASH_DIR is an empty dir here: whether this machine has a /dev/fb0 or not, the call stops before it writes anything."""
    s = Screen(tmp_path)
    s.raw.unlink()
    script = (f"RUN_DIR={posix(s.run)!r}; SYSROOT={posix(s.sysroot)!r}; SPLASH_DIR={posix(s.splash)!r}; log() {{ echo \"$*\" >> \"$RUN_DIR/log\"; }}; "
              f". {posix(AGENT)}/lib/gui/splash.sh; unset FB_DEV; splash_draw; echo rc=$?")
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.strip() == "rc=1"
    assert s.log() in (["splash: no framebuffer at /dev/fb0"], [f"splash: no prebuilt screen in {posix(s.splash)}"]), s.log()


def test_the_splash_dir_default_is_usr_share_imagesrv(tmp_path):
    script = f". {posix(AGENT)}/lib/gui/splash.sh; echo \"$SPLASH_DIR\"; SPLASH_DIR=/x; . {posix(AGENT)}/lib/gui/splash.sh; echo \"$SPLASH_DIR\""
    proc = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert proc.stdout.splitlines() == ["/usr/share/imagesrv", "/x"]
