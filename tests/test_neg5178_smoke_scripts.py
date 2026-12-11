"""#5178 (child #5268): negative control for native-gui/smoke/hebrew_bidi.c, native-gui/tools/run-smoke.sh and native-gui/tools/measure-size.sh.

* hebrew_bidi.c is the smoke test itself: it is built and run, and what has to hold is that it passes, that it ran every check
  it has (a check deleted from the program is a check nobody runs), and that "the face is IBM Plex Sans Hebrew" is really
  required unless --any-font is given.
* run-smoke.sh is run in a scratch tree with a fake Makefile and a fake binary that records its arguments and exits with a
  code the test chooses: what is passed on, what the exit status is, what is said when it passed and when it did not.
* measure-size.sh is run in a scratch tree with a real (tiny) executable, the real ldd/cpio/zstd, and a scratch font directory
  (the script's own `fontdir=` line is pointed at it -- that line is asserted to be there, so changing it is caught): what goes
  into the measured image, the order of the listing, the numbers printed, which missing thing stops it and says so.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from native import requires_native

REPO = Path(__file__).resolve().parent.parent
GUI = REPO / "native-gui"
CC = shutil.which("cc") or shutil.which("gcc")
PKG = shutil.which("pkg-config")
SH = shutil.which("sh")
MAKE = shutil.which("make")
FC_LIST = shutil.which("fc-list")

HEBREW_HINT = "rendered hebrew-bidi.png -- to the eye: שלום at the far right, 'Office 2024' to its left, '12' at the far left"


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", stdin=subprocess.DEVNULL, **kw)


# ------------------------------------------------------------------ hebrew_bidi.c

smoke_native = requires_native(("cc", CC), ("pkg-config", PKG), posix=True, why="hebrew_bidi.c is built with pango, fribidi and harfbuzz")


@pytest.fixture(scope="module")
def bidi(tmp_path_factory):
    work = tmp_path_factory.mktemp("bidi")
    flags = run([PKG, "--cflags", "--libs", "pangocairo", "fribidi", "harfbuzz"])
    assert flags.returncode == 0, flags.stderr
    built = run([CC, "-std=c11", "-D_GNU_SOURCE", "-w", "-o", str(work / "smoke"), str(GUI / "smoke" / "hebrew_bidi.c"), *flags.stdout.split()])
    assert built.returncode == 0, built.stderr[-2000:]
    return work


def plex_installed():
    if not FC_LIST:
        return False
    return "IBM Plex Sans Hebrew" in run([FC_LIST, ":", "family"]).stdout


@smoke_native
def test_the_smoke_passes_with_any_font_and_runs_every_one_of_its_checks(bidi):
    p = run([str(bidi / "smoke"), str(bidi / "out.png"), "--any-font"])
    assert p.returncode == 0, p.stdout[-1500:]
    assert re.search(r"^PASS: 0 failure\(s\)$", p.stdout, re.M)
    ok = [line for line in p.stdout.splitlines() if line.startswith("ok  ")]
    assert not [line for line in p.stdout.splitlines() if line.startswith("FAIL")]
    # per line: the fribidi levels, "runs >= 3" and "no tofu" = 3 x 3; line A: paragraph direction, "Office" LTR, three positions,
    # three orders inside a run, the width = 9; line B: the order, two inside a run, the MAC LTR = 4; line C: the order and two
    # inside a run = 3; the PNG = 1.  The face check is not made under --any-font.
    assert len(ok) == 9 + 9 + 4 + 3 + 1, len(ok)
    assert (bidi / "out.png").stat().st_size > 1000, "the picture is written"


@smoke_native
def test_without_any_font_the_face_must_be_ibm_plex_and_the_exit_code_says_so(bidi):
    p = run([str(bidi / "smoke"), str(bidi / "plex.png")])
    if plex_installed():
        assert p.returncode == 0, p.stdout[-1500:]
        assert len([ln for ln in p.stdout.splitlines() if ln.startswith("ok  ") and "every run shaped with" in ln]) == 3
    else:
        assert p.returncode == 1, "a box without the face fails the plain run"
        assert len([ln for ln in p.stdout.splitlines() if ln.startswith("FAIL") and "every run shaped with" in ln]) == 3
        assert re.search(r"^FAIL: 3 failure\(s\)$", p.stdout, re.M)


@smoke_native
def test_the_program_prints_the_visual_order_it_checked(bidi):
    p = run([str(bidi / "smoke"), str(bidi / "out2.png"), "--any-font"])
    assert p.stdout.splitlines()[0].startswith("pango ")
    assert "A: שלום Office 2024 — כיתה 12" in p.stdout and "B: הכונן /dev/sda" in p.stdout and "C: משדר: Office 2024" in p.stdout
    assert p.stdout.count("fribidi_log2vis: levels") == 3
    assert "info " in p.stdout and "run(s) not in \"IBM Plex Sans Hebrew\" (--any-font: allowed)" in p.stdout


def read_png(path):
    """(width, height, rows of RGB tuples) of an 8-bit RGB / RGBA PNG, by hand (zlib + the five row filters)."""
    import struct
    import zlib
    data = Path(path).read_bytes()
    assert data[:8] == bytes([0x89]) + b"PNG" + bytes([13, 10, 26, 10])
    pos, idat, ihdr = 8, b"", None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    w, h, depth, ctype = ihdr[:4]
    assert depth == 8 and ctype in (2, 6), ihdr
    bpp = 3 if ctype == 2 else 4
    raw, stride, rows, prev = zlib.decompress(idat), w * bpp, [], bytearray(w * bpp)
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        rows.append([tuple(line[x * bpp:x * bpp + 3]) for x in range(w)])
        prev = line
    return w, h, rows


@smoke_native
def test_the_picture_is_900_by_200_white_with_dark_ink_on_the_three_lines_and_nothing_between(bidi):
    p = run([str(bidi / "smoke"), str(bidi / "pic.png"), "--any-font"])
    assert p.returncode == 0
    w, h, rows = read_png(bidi / "pic.png")
    assert (w, h) == (900, 200)
    assert rows[0][0] == (255, 255, 255) and rows[h - 1][w - 1] == (255, 255, 255) and rows[100][450] == (255, 255, 255)
    ink = lambda y0, y1: [px for y in range(y0, y1) for px in rows[y] if px != (255, 255, 255)]
    for lo, hi in ((24, 64), (104, 144), (154, 194)):
        band = ink(lo, hi)
        assert len(band) > 300, (lo, hi, len(band))
        darkest = min(band, key=sum)
        assert all(abs(c - t) <= 6 for c, t in zip(darkest, (20, 33, 43))), darkest      # rgb(.08, .13, .17)
    assert ink(0, 24) == [] and ink(68, 100) == [] and ink(148, 152) == [] and ink(196, 200) == [], "the lines are where they were put"


@smoke_native
def test_an_output_path_that_cannot_be_written_is_a_failure(bidi):
    p = run([str(bidi / "smoke"), str(bidi / "no-such-dir" / "x.png"), "--any-font"])
    assert p.returncode == 1 and re.search(r"^FAIL wrote .*no-such-dir", p.stdout, re.M)


# ------------------------------------------------------------------ run-smoke.sh

script_native = requires_native(("sh", SH), ("make", MAKE), posix=True, why="the scripts are run with sh and make")

TAB = chr(9)
# the fake binary records its arguments and exits with $SMOKE_RC; PHONY so that every run builds it again
FAKE_MAKEFILE = "\n".join([
    ".PHONY: hebrew-bidi-smoke",
    "hebrew-bidi-smoke:",
    TAB + "touch made",
    TAB + r"""printf '#!/bin/sh\necho "$$@" > args.txt\nexit $${SMOKE_RC:-0}\n' > hebrew-bidi-smoke""",
    TAB + "chmod +x hebrew-bidi-smoke",
    "",
])


@pytest.fixture
def smoke_tree(tmp_path):
    proj = tmp_path / "proj"
    (proj / "tools").mkdir(parents=True)
    shutil.copy(GUI / "tools" / "run-smoke.sh", proj / "tools" / "run-smoke.sh")
    (proj / "Makefile").write_text(FAKE_MAKEFILE, encoding="utf-8", newline="\n")
    return proj


def run_smoke(proj, *args, rc=0, cwd=None, makefile=None):
    if makefile is not None:
        (proj / "Makefile").write_text(makefile, encoding="utf-8", newline="\n")
    env = {**os.environ, "SMOKE_RC": str(rc)}
    return run([SH, str(proj / "tools" / "run-smoke.sh"), *args], cwd=cwd or proj.parent, env=env)


def passed_args(proj):
    return (proj / "args.txt").read_text(encoding="utf-8").split()


@script_native
def test_run_smoke_builds_the_target_and_runs_it_with_the_default_picture_name(smoke_tree):
    p = run_smoke(smoke_tree)
    assert p.returncode == 0, p.stderr
    assert (smoke_tree / "made").exists()
    assert passed_args(smoke_tree) == ["hebrew-bidi.png"]
    assert p.stdout.splitlines()[-1] == HEBREW_HINT


@script_native
def test_run_smoke_passes_the_picture_name_and_the_font_flag_on_in_either_order(smoke_tree):
    run_smoke(smoke_tree, "shot.png")
    assert passed_args(smoke_tree) == ["shot.png"]
    p = run_smoke(smoke_tree, "--any-font")
    assert passed_args(smoke_tree) == ["hebrew-bidi.png", "--any-font"]
    assert p.stdout.splitlines()[-1] == HEBREW_HINT
    run_smoke(smoke_tree, "shot.png", "--any-font")
    assert passed_args(smoke_tree) == ["shot.png", "--any-font"]
    p = run_smoke(smoke_tree, "--any-font", "other.png")
    assert passed_args(smoke_tree) == ["other.png", "--any-font"]
    assert p.stdout.splitlines()[-1] == HEBREW_HINT.replace("hebrew-bidi.png", "other.png")


@script_native
def test_run_smoke_exits_with_the_smokes_own_status_and_says_nothing_of_success_then(smoke_tree):
    for code in (1, 3):
        p = run_smoke(smoke_tree, rc=code)
        assert p.returncode == code
        assert "rendered" not in p.stdout


@script_native
def test_run_smoke_stops_when_the_build_fails_and_does_not_run_an_old_binary(smoke_tree):
    run_smoke(smoke_tree)
    (smoke_tree / "args.txt").unlink()
    p = run_smoke(smoke_tree, makefile="\n".join([".PHONY: hebrew-bidi-smoke", "hebrew-bidi-smoke:", TAB + "false", ""]))
    assert p.returncode != 0
    assert not (smoke_tree / "args.txt").exists(), "the binary left by the earlier run is not run after a failed build"
    assert "rendered" not in p.stdout


@script_native
def test_run_smoke_works_from_any_directory_and_leaves_the_picture_beside_the_tree(smoke_tree, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    p = run_smoke(smoke_tree, cwd=elsewhere)
    assert p.returncode == 0 and (smoke_tree / "args.txt").exists() and not (elsewhere / "args.txt").exists()


# ------------------------------------------------------------------ measure-size.sh

size_native = requires_native(("sh", SH), ("cc", CC), ("ldd", shutil.which("ldd")), ("cpio", shutil.which("cpio")), ("zstd", shutil.which("zstd")),
                              ("find", shutil.which("find")), posix=True, why="measure-size.sh packs a cpio and compresses it")

FACES = ("IBMPlexSansHebrew-Regular", "IBMPlexSansHebrew-Medium", "IBMPlexSansHebrew-SemiBold", "IBMPlexSansHebrew-Bold", "IBMPlexMono-Regular", "IBMPlexMono-Medium")
REAL_FONTDIR = "/usr/share/fonts/truetype/ibm-plex"


@pytest.fixture(scope="module")
def stub_binary(tmp_path_factory):
    work = tmp_path_factory.mktemp("stubgui")
    (work / "m.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    built = run([CC, "-o", str(work / "imagesrv-station-gui"), str(work / "m.c")])
    assert built.returncode == 0, built.stderr
    return work / "imagesrv-station-gui"


def measure_tree(tmp_path, stub_binary, faces=FACES, with_binary=True):
    proj = tmp_path / "proj"
    (proj / "tools").mkdir(parents=True)
    fonts = tmp_path / "fonts" / "ibm-plex"
    fonts.mkdir(parents=True)
    text = (GUI / "tools" / "measure-size.sh").read_text(encoding="utf-8")
    assert text.count("fontdir=" + REAL_FONTDIR + "\n") == 1, "the font directory the script measures is /usr/share/fonts/truetype/ibm-plex"
    (proj / "tools" / "measure-size.sh").write_text(text.replace("fontdir=" + REAL_FONTDIR + "\n", f"fontdir={fonts}\n"), encoding="utf-8", newline="\n")
    (proj / "fonts.conf").write_text("<fontconfig/>\n" * 10, encoding="utf-8")
    if with_binary:
        shutil.copy(stub_binary, proj / "imagesrv-station-gui")
    for i, face in enumerate(faces):
        (fonts / f"{face}.ttf").write_bytes(b"F" * (1000 * (i + 1)))
    return proj, fonts


def measure(proj, tmp_path, **env):
    tmpdir = tmp_path / "tmp"
    tmpdir.mkdir(exist_ok=True)
    return run([SH, str(proj / "tools" / "measure-size.sh")], env={**os.environ, "TMPDIR": str(tmpdir), **env}), tmpdir


@size_native
def test_measure_size_needs_the_binary_built_first(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary, with_binary=False)
    p, tmpdir = measure(proj, tmp_path)
    assert p.returncode == 1 and p.stderr.strip() == "build first: make" and p.stdout == ""
    assert list(tmpdir.iterdir()) == [], "nothing was created before the check"


@size_native
def test_measure_size_lists_what_goes_into_the_image_smallest_first_and_prints_the_compressed_size(tmp_path, stub_binary):
    proj, fonts = measure_tree(tmp_path, stub_binary)
    p, tmpdir = measure(proj, tmp_path)
    assert p.returncode == 0, p.stderr
    out = p.stdout.splitlines()
    sections = [i for i, line in enumerate(out) if line.startswith("== ")]
    assert [out[i] for i in sections] == ["== files (largest last)", "== uncompressed total", "== compressed (cpio newc + zstd -19, as the initramfs)"]
    files = [re.match(r"\s*(\d+) kB  (/.*)$", line) for line in out[sections[0] + 1:sections[1]]]
    assert all(files), out
    sizes = [int(m[1]) for m in files]
    paths = [m[2] for m in files]
    assert sizes == sorted(sizes), "largest last"
    assert "/usr/bin/imagesrv-station-gui" in paths and "/etc/imagesrv/fonts.conf" in paths
    assert any(re.search(r"/libc\.so", x) for x in paths), "the libraries ldd resolves go in too"
    for face in FACES:
        assert f"{fonts}/{face}.ttf" in paths, face
    assert not any("/fonts.conf" in x and not x.startswith("/etc/imagesrv/") for x in paths)
    total = int(re.fullmatch(r"(\d+) kB", out[sections[1] + 1])[1])
    assert total >= sum(sizes) - len(sizes) and total >= 21, "the total is the sum of the six faces (1..6 kB each) and the rest"
    m = re.fullmatch(r"(\d+) bytes \((\d+) kB\) over the network per machine", out[sections[2] + 1])
    assert m and int(m[1]) > 0 and int(m[2]) == int(m[1]) // 1024, out[-1]
    assert len(out) == sections[2] + 2, "nothing after the size line"
    assert list(tmpdir.iterdir()) == [], "the scratch tree and the archives are removed at the end"


@size_native
def test_measure_size_copies_only_the_six_faces_the_page_loads(tmp_path, stub_binary):
    proj, fonts = measure_tree(tmp_path, stub_binary)
    (fonts / "SomethingElse-Regular.ttf").write_bytes(b"X" * 5000)
    (fonts / "IBMPlexSansHebrew-Regular.otf").write_bytes(b"X" * 5000)
    (fonts / "sub").mkdir()
    (fonts / "sub" / "IBMPlexMono-Bold.ttf").write_bytes(b"X" * 5000)
    p, _ = measure(proj, tmp_path)
    assert p.returncode == 0, p.stderr
    assert "SomethingElse" not in p.stdout and ".otf" not in p.stdout and "IBMPlexMono-Bold" not in p.stdout
    assert p.stdout.count(".ttf") == 6


@size_native
@pytest.mark.parametrize("face", FACES)
def test_a_face_that_is_not_found_stops_the_measurement_and_names_it(tmp_path, stub_binary, face):
    proj, fonts = measure_tree(tmp_path, stub_binary, faces=[f for f in FACES if f != face])
    p, tmpdir = measure(proj, tmp_path)
    assert p.returncode == 1
    assert p.stderr.strip() == f"face not found under {fonts}: {face}.ttf"
    assert "== compressed" not in p.stdout
    assert list(tmpdir.iterdir()) == [], "a stopped measurement cleans up too"


@size_native
def test_a_missing_font_directory_stops_the_measurement_and_says_what_to_install(tmp_path, stub_binary):
    proj, fonts = measure_tree(tmp_path, stub_binary)
    shutil.rmtree(fonts)
    p, _ = measure(proj, tmp_path)
    assert p.returncode == 1 and p.stderr.strip() == f"{fonts} not found: install fonts-ibm-plex (contrib)"
    assert "== compressed" not in p.stdout


@size_native
def test_a_compressed_size_of_zero_is_a_failed_measurement_not_a_number(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary)
    fake = tmp_path / "bin"
    fake.mkdir()
    zstd = fake / "zstd"
    zstd.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do [ "$1" = "-o" ] && : > "$2"; shift; done\nexit 0\n', encoding="utf-8", newline="\n")
    zstd.chmod(zstd.stat().st_mode | stat.S_IEXEC)
    p, _ = measure(proj, tmp_path, PATH=f"{fake}{os.pathsep}{os.environ['PATH']}")
    assert p.returncode == 1 and p.stderr.strip().splitlines()[-1] == "compressed size is 0 -- the measurement itself failed"
    assert "over the network" not in p.stdout


def stub_tool(tmp_path, name, body):
    fake = tmp_path / "bin"
    fake.mkdir(exist_ok=True)
    tool = fake / name
    tool.write_text("#!/bin/sh\n" + body, encoding="utf-8", newline="\n")
    tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    return f"{fake}{os.pathsep}{os.environ['PATH']}"


@size_native
def test_a_file_that_is_not_executable_is_not_a_built_binary(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary)
    (proj / "imagesrv-station-gui").chmod(0o644)
    p, _ = measure(proj, tmp_path)
    assert p.returncode == 1 and p.stderr.strip() == "build first: make"


@size_native
def test_a_step_that_fails_stops_the_script_before_it_prints_a_size(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary)
    (proj / "fonts.conf").unlink()
    p, tmpdir = measure(proj, tmp_path)
    assert p.returncode != 0 and "== compressed" not in p.stdout and "over the network" not in p.stdout
    assert list(tmpdir.iterdir()) == []


@size_native
def test_a_library_ldd_cannot_find_is_left_out_quietly_and_the_real_ones_are_listed(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary)
    path = stub_tool(tmp_path, "ldd", 'ldd_real=$(command -v -p ldd 2>/dev/null || echo /usr/bin/ldd)\n"$ldd_real" "$@"\nprintf "\tlibmissing.so.9 => not found\n"\n')
    p, _ = measure(proj, tmp_path, PATH=path)
    noise = [ln for ln in p.stderr.splitlines() if not re.fullmatch(r"\d+ blocks?", ln)]   # cpio reports its block count there
    assert p.returncode == 0 and noise == [], p.stderr
    assert "libmissing" not in p.stdout
    libc = [m for m in (re.match(r"\s*(\d+) kB  (/.*libc\.so.*)$", ln) for ln in p.stdout.splitlines()) if m]
    assert libc and all(int(m[1]) > 100 for m in libc), "the real libraries are listed with their size"


@size_native
def test_a_face_found_twice_is_taken_once_and_a_face_name_in_other_case_is_still_found(tmp_path, stub_binary):
    proj, fonts = measure_tree(tmp_path, stub_binary)
    (fonts / "sub").mkdir()
    (fonts / "sub" / "IBMPlexMono-Regular.ttf").write_bytes(b"G" * 3000)
    (fonts / "IBMPlexMono-Medium.ttf").rename(fonts / "ibmplexmono-medium.TTF")
    p, _ = measure(proj, tmp_path)
    assert p.returncode == 0, p.stderr
    listed = [ln for ln in p.stdout.splitlines() if ln.rstrip().endswith((".ttf", ".TTF"))]
    assert len(listed) == 6 and any(ln.endswith("ibmplexmono-medium.TTF") for ln in listed), listed


@size_native
def test_the_image_is_compressed_like_the_initramfs_with_zstd_19_quiet_forced(tmp_path, stub_binary):
    proj, _ = measure_tree(tmp_path, stub_binary)
    log = tmp_path / "zstd-args.txt"
    real = shutil.which("zstd")
    path = stub_tool(tmp_path, "zstd", f'echo "$@" > {log}\nexec {real} "$@"\n')
    p, _ = measure(proj, tmp_path, PATH=path)
    assert p.returncode == 0, p.stderr
    args = log.read_text(encoding="utf-8").split()
    assert args[:3] == ["-19", "-q", "-f"] and args[3].endswith(".cpio") and args[4] == "-o" and args[5].endswith(".cpio.zst"), args
