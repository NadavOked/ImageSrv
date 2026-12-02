"""כיסוי tools/security-recheck.py (#1975): כל מסלול של "נבדק", "לא נבדק" ו"נמצא".

`apt-cache`, `apt-get` ו-`gh` הם סקריפטים על ה-PATH שעונים מקבצים (מה שנבדק כאן הוא איך הכלי קורא את מה
שהם מחזירים, ושקוד יציאה או פלט שלא נקרא הוא יציאה 2 ולא טבלה ריקה). git הוא git אמיתי על ריפו זמני עם תג.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "security-recheck.py"
_spec = importlib.util.spec_from_file_location("security_recheck_cov_under_test", SCRIPT)
sr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sr)

pytestmark = pytest.mark.skipif(sys.platform == "win32" or shutil.which("git") is None,
                                reason="needs git and sh stand-ins for apt-cache/apt-get/gh")


def _exe(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """apt-cache / apt-get / gh answering from files in FAKE; each has <name>.out, .err and .rc."""
    bindir, data = tmp_path / "bin", tmp_path / "fake"
    bindir.mkdir()
    data.mkdir()
    for name in ("apt-cache", "apt-get", "gh"):
        _exe(bindir, name, f'cat "$FAKE/{name}.out" 2>/dev/null; cat "$FAKE/{name}.err" >&2 2>/dev/null; '
                           f'exit "$(cat "$FAKE/{name}.rc" 2>/dev/null || echo 0)"\n')
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("FAKE", str(data))

    def put(name, out="", rc=0, err=""):
        (data / f"{name}.out").write_text(out, encoding="utf-8")
        (data / f"{name}.rc").write_text(str(rc), encoding="utf-8")
        (data / f"{name}.err").write_text(err, encoding="utf-8")
    return put


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


def _tagged_repo(tmp_path, files, tag="v1.0.0", origin=None):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "r")
    _git(repo, "tag", tag)
    if origin:
        _git(repo, "remote", "add", "origin", origin)
    return str(repo)


PACKAGES = "# --- [installer] x ---\ndnsmasq\n# --- [toolbox] y ---\nnwipe\n"
REQS = "pyopenssl==24.0.0\nfastapi==0.115.10\n"
VENDOR_README = "Copied from Debian package `novnc` 1:1.6.0-2\n"
FILES = {"tools/iso/packages.txt": PACKAGES, "server/requirements.txt": REQS,
         "server/static/index.html": "<script src=\"app.js\"></script>\n<script src=\"https://cdn.example/x.js\"></script>\n",
         "server/static/app.js": "import x from './x.js'\nimport y from \"//cdn.example/y.js\";\n",
         "server/static/readme.txt": "ignored: not a web file\n",
         "server/static/vendor/novnc/README.md": VENDOR_README,
         "server/static/vendor/novnc/core/rfb.js": "// x\n"}

SHOW = ("Package: dnsmasq\nVersion: 2.90-4\nSource: dnsmasq\n\n"
        "Package: nwipe\nVersion: 0.37-1+b1\nSource: nwipe (0.37-1)\n\n"
        "Package: grub-efi-amd64-signed\nVersion: 1+2.12\nSource: grub-efi-amd64-signed\n"
        "Built-Using: grub2 (= 2.12-9), other (= 1)\n\n"
        "Package: shim-signed\nVersion: 1.5\nSource: shim-signed\n\n"
        "Package: python3-fastapi\nVersion: 0.115.11-1\n\n"
        "Package: python3-openssl\nVersion: 24.0.0-2\n")
INST = ("Inst dnsmasq (2.90-4 Debian:13 [amd64])\nInst nwipe (0.37-1+b1 Debian:13 [amd64])\n"
        "Inst grub-efi-amd64-signed (1+2.12 Debian:13 [amd64])\nInst shim-signed (1.5 Debian:13 [amd64])\n"
        "Inst python3-fastapi (0.115.11-1 Debian:13 [amd64])\nInst python3-openssl (24.0.0-2 Debian:13 [amd64])\n")


# ---- _split / version_cmp edge ------------------------------------------------------------------------------------------

def test_a_version_without_a_revision_or_epoch_still_compares():
    assert sr._split("1.2") == (0, "1.2", "0")
    assert sr._split("2:1.2-3-4") == (2, "1.2-3", "4")
    assert sr.version_cmp("1:1.0", "2:0.1") < 0                      # the epoch outranks everything after it
    assert sr.version_cmp("1.0-1", "1.0-1") == 0


@pytest.mark.parametrize("older, newer", [
    ("1.0a", "1.0b"), ("1.0", "1.0+1"), ("1.9", "1.10"), ("1.0-1", "1.0-2"), ("1.0~~", "1.0~"), ("1.0a", "1.0+"),
    ("2.0", "2.0.1"),
])
def test_version_order_letters_punctuation_and_numeric_runs(older, newer):
    assert sr.version_cmp(older, newer) < 0 < sr.version_cmp(newer, older)


def test_origin_repo_without_a_github_origin_is_unchecked_not_a_guess(tmp_path):
    repo = _tagged_repo(tmp_path, {"a.txt": "x\n"})
    with pytest.raises(sr.Unchecked, match="no origin remote"):
        sr.origin_repo(repo)
    _git(repo, "remote", "add", "origin", "https://example.org/x/y.git")
    with pytest.raises(sr.Unchecked, match="not a github.com URL"):
        sr.origin_repo(repo)
    _git(repo, "remote", "set-url", "origin", "https://github.com/o/r.git/")
    assert sr.origin_repo(repo) == "o/r"


# ---- git inputs --------------------------------------------------------------------------------------------------------

def test_git_show_names_what_it_could_not_read(tmp_path):
    repo = _tagged_repo(tmp_path, {"a.txt": "x\n"})
    assert sr.git_show(repo, "v1.0.0", "a.txt") == "x\n"
    with pytest.raises(sr.Unchecked, match="git show v1.0.0:nope"):
        sr.git_show(repo, "v1.0.0", "nope")


def test_package_groups_of_an_empty_list_is_unchecked():
    with pytest.raises(sr.Unchecked, match="lists no packages"):
        sr.package_groups("# only a comment\n\n")


def test_vendor_sources_reads_the_debian_package_and_refuses_an_unnamed_tree(tmp_path):
    repo = _tagged_repo(tmp_path, FILES)
    assert sr.vendor_sources(repo, "v1.0.0") == {"novnc": "1:1.6.0-2"}
    bad = tmp_path / "bad"
    bad.mkdir()
    repo2 = _tagged_repo(bad, {**FILES, "server/static/vendor/novnc/README.md": "no package line\n"})
    with pytest.raises(sr.Unchecked, match="does not name the Debian package"):
        sr.vendor_sources(repo2, "v1.0.0")
    with pytest.raises(sr.Unchecked, match="git ls-tree"):
        sr.vendor_sources(repo, "no-such-tag")


def test_console_rows_find_external_script_style_and_import_lines_by_number(tmp_path):
    repo = _tagged_repo(tmp_path, FILES)
    rows = sr.console_rows(repo, "v1.0.0")
    assert [(r[2], r[3]) for r in rows] == [("server/static/app.js", "2"), ("server/static/index.html", "2")]
    assert all(r[0] == "console" and r[5] == "external script/style" for r in rows)
    other = tmp_path / "o"
    other.mkdir()
    empty = _tagged_repo(other, {"a.txt": "x\n"})
    with pytest.raises(sr.Unchecked, match="empty"):
        sr.console_rows(empty, "v1.0.0")


# ---- apt ----------------------------------------------------------------------------------------------------------------

def test_apt_cache_failing_is_unchecked_with_its_stderr(fake):
    fake("apt-cache", rc=100, err="E: no lists")
    with pytest.raises(sr.Unchecked, match="apt-cache show: E: no lists"):
        sr.apt("show", "x")


def test_closure_is_what_the_resolver_would_install_and_a_missing_package_is_unchecked(fake):
    fake("apt-get", out=INST)
    assert sr.closure(["dnsmasq", "nwipe"]) >= {"dnsmasq", "nwipe", "shim-signed"}
    with pytest.raises(sr.Unchecked, match="apt would not install: ghost"):
        sr.closure(["dnsmasq", "ghost"])
    fake("apt-get", rc=100, err="E: unable to locate")
    with pytest.raises(sr.Unchecked, match="apt-get -s install: E: unable"):
        sr.closure(["dnsmasq"])


def test_sources_maps_binary_to_source_and_unwraps_a_signed_wrapper(fake):
    fake("apt-cache", out=SHOW)
    got = sr.sources({"dnsmasq", "nwipe", "grub-efi-amd64-signed", "shim-signed", "python3-fastapi"})
    assert got["dnsmasq"] == ("dnsmasq", "2.90-4")
    assert got["nwipe"] == ("nwipe", "0.37-1")                         # "Source: name (version)" wins over the binary's
    assert got["grub-efi-amd64-signed"] == ("grub2", "2.12-9")         # the unsigned build it carries
    assert got["shim-signed"] is None                                 # no Built-Using: a metapackage, its dependency carries it
    assert got["python3-fastapi"] == ("python3-fastapi", "0.115.11-1")


def test_sources_for_a_binary_apt_does_not_know_is_unchecked(fake):
    fake("apt-cache", out="Package: dnsmasq\nVersion: 1\n\n")
    with pytest.raises(sr.Unchecked, match="no version for: ghost"):
        sr.sources({"dnsmasq", "ghost"})


def test_apt_version_is_empty_when_apt_names_no_version(fake):
    fake("apt-cache", out="Package: x\n")
    assert sr.apt_version("x") == ""
    fake("apt-cache", out="Package: x\nVersion: 3.4-1\n")
    assert sr.apt_version("x") == "3.4-1"


def test_apt_lists_age_reads_the_newest_security_release_date(monkeypatch):
    names = ["trixie-security_InRelease", "other_InRelease", "x_trixie-security_InRelease", "Packages"]
    monkeypatch.setattr(sr.os, "listdir", lambda _p: names)
    dates = {"trixie-security_InRelease": "Date: Mon, 01 Dec 2026 00:00:00 UTC\n",
             "x_trixie-security_InRelease": "garbage without a date\n"}

    class Fh:
        def __init__(self, text):
            self.text = text

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, _n):
            return self.text

    monkeypatch.setattr(sr, "open", lambda path, **kw: Fh(dates[os.path.basename(path)]), raising=False)
    monkeypatch.setattr(sr.time, "time", lambda: sr.email.utils.parsedate_to_datetime("Tue, 02 Dec 2026 12:00:00 UTC").timestamp())
    assert sr.apt_lists_age_days() == pytest.approx(1.5)


def test_apt_lists_without_a_security_release_are_unchecked(monkeypatch):
    monkeypatch.setattr(sr.os, "listdir", lambda _p: ["Packages", "main_InRelease"])
    with pytest.raises(sr.Unchecked, match="no trixie-security InRelease"):
        sr.apt_lists_age_days()


# ---- the tracker ------------------------------------------------------------------------------------------------------------

def test_load_tracker_reads_a_local_file_and_names_a_bad_one(tmp_path):
    good = tmp_path / "t.json"
    good.write_text(json.dumps({"openssl": {}}), encoding="utf-8")
    assert sr.load_tracker(str(good)) == {"openssl": {}}
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(sr.Unchecked, match="security tracker"):
        sr.load_tracker(str(bad))
    with pytest.raises(sr.Unchecked, match="security tracker"):
        sr.load_tracker(str(tmp_path / "missing.json"))


def test_load_tracker_downloads_when_no_file_is_given(monkeypatch):
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b'{"openssl": {"CVE-1": {}}}'

    seen = {}
    monkeypatch.setattr(sr.urllib.request, "urlopen", lambda url, timeout: seen.update(url=url, timeout=timeout) or Resp())
    assert sr.load_tracker(None) == {"openssl": {"CVE-1": {}}}
    assert seen["url"] == sr.TRACKER_URL

    def down(url, timeout):
        raise OSError("network is unreachable")
    monkeypatch.setattr(sr.urllib.request, "urlopen", down)
    with pytest.raises(sr.Unchecked, match="network is unreachable"):
        sr.load_tracker(None)


def test_debian_rows_skips_a_release_it_has_no_entry_for_and_a_fixed_cve_with_no_version():
    tracker = {"src": {
        "CVE-NO-TRIXIE": {"releases": {"bookworm": {"status": "open"}}},
        "CVE-FIXED-NO-VERSION": {"releases": {"trixie": {"status": "resolved"}}},
        "CVE-UNKNOWN": {"releases": {"trixie": {"urgency": "low"}}},
        "CVE-FIXED-OLDER": {"releases": {"trixie": {"status": "resolved", "fixed_version": "0.9-1"}}},
        "CVE-NOISE": {"releases": {"trixie": {"status": "open", "urgency": "unimportant"}}},
    }}
    rows, unimportant = sr.debian_rows(tracker, {"src": ("1.0", {"g"})})
    assert [r[4] for r in rows] == ["CVE-UNKNOWN"] and rows[0][5] == "?" and unimportant == 1
    assert rows[0][8] == "https://security-tracker.debian.org/tracker/CVE-UNKNOWN"


def test_pin_rows_flag_a_pin_that_is_not_the_version_debian_ships(fake):
    fake("apt-cache", out="Package: python3-ghost\nVersion: 9.9-1\n")
    debver = {"python3-openssl": ("pyopenssl", "24.0.0-2"), "python3-fastapi": ("fastapi", "0.115.12-1+deb13u1")}
    rows = sr.pin_rows("pyopenssl==24.0.0\nfastapi==0.115.11\nghost==1.0\n# c\n", debver)
    by = {r[2]: r for r in rows}
    assert set(by) == {"fastapi", "ghost"}                             # pyopenssl maps to python3-openssl and matches
    assert "pin 0.115.11 != Debian python3-fastapi 0.115.12-1+deb13u1" in by["fastapi"][5]
    assert "python3-ghost 9.9-1" in by["ghost"][5]
    fake("apt-cache", out="Package: python3-ghost\n")                  # apt knows no version at all
    assert "missing" in sr.pin_rows("ghost==1.0\n", {})[0][5]


# ---- Dependabot -------------------------------------------------------------------------------------------------------------

def test_dependabot_rows_are_not_checked_unless_asked_and_unless_gh_is_there(monkeypatch):
    assert "--dependabot not given" in sr.dependabot_rows(False, "")[0][5]
    monkeypatch.setattr(sr.shutil, "which", lambda name: None)
    assert "gh not installed" in sr.dependabot_rows(True, "o/r")[0][5]


def test_dependabot_rows_read_the_open_alerts_gh_prints(fake):
    fake("gh", out="7\thigh\tcryptography\tserver/requirements.txt\tCVE-2026-1\n9\tlow\th11\tx.txt\tGHSA-abc\n")
    rows = sr.dependabot_rows(True, "o/r")
    assert rows[0] == ["dependabot", "alert #7", "cryptography", "server/requirements.txt", "CVE-2026-1", "open", "high", "", ""]
    assert rows[1][1:5] == ["alert #9", "h11", "x.txt", "GHSA-abc"]
    fake("gh", rc=1, err="HTTP 403")
    with pytest.raises(sr.Unchecked, match="gh api dependabot: HTTP 403"):
        sr.dependabot_rows(True, "o/r")


# ---- main -------------------------------------------------------------------------------------------------------------------

def _run_main(argv, capsys):
    rc = sr.main(argv)
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_main_dependabot_only_prints_the_table_for_the_origin_of_the_checkout(tmp_path, fake, capsys):
    repo = _tagged_repo(tmp_path, {"a.txt": "x\n"}, origin="https://github.com/o/r.git")
    fake("gh", out="1\thigh\tpkg\tm.txt\tCVE-9\n")
    rc, out, _err = _run_main(["--dependabot-only", "--repo", repo], capsys)
    lines = out.splitlines()
    assert rc == 0 and lines[0].startswith("kind\tgroups") and "alert #1" in lines[1]


def test_main_without_a_tag_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as ex:
        sr.main([])
    assert ex.value.code == 2


def _full(tmp_path, fake, monkeypatch, tracker=None, files=None):
    repo = _tagged_repo(tmp_path, files or FILES)
    fake("apt-get", out=INST)
    fake("apt-cache", out=SHOW)
    monkeypatch.setattr(sr, "apt_lists_age_days", lambda: 0.5)
    path = tmp_path / "tracker.json"
    path.write_text(json.dumps(tracker if tracker is not None else {
        "openssl": {},
        "dnsmasq": {"CVE-D-1": {"releases": {"trixie": {"status": "open", "urgency": "medium"}}}},
        "novnc": {"CVE-N-1": {"releases": {"trixie": {"status": "open", "urgency": "low", "nodsa": "x"}}}},
        "grub2": {"CVE-G-1": {"releases": {"trixie": {"status": "open", "urgency": "unimportant"}}}}}), encoding="utf-8")
    return repo, str(path)


def test_main_full_run_prints_findings_pins_console_and_the_summary(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch)
    rc, out, err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker], capsys)
    assert rc == 0
    rows = [line.split("\t") for line in out.splitlines()]
    assert rows[0][0] == "kind" and rows[0][-1] == "new"
    kinds = {r[0] for r in rows[1:]}
    assert {"debian", "pin", "console", "dependabot"} <= kinds
    deb = {r[4]: r for r in rows if r[0] == "debian"}
    assert set(deb) == {"CVE-D-1", "CVE-N-1"} and "console-vendor" in deb["CVE-N-1"][1]
    assert [r[2] for r in rows if r[0] == "pin"] == ["fastapi"]              # pyopenssl's pin matches Debian's, fastapi's does not
    assert "unimportant-not-shown=1" in err and "tag=v1.0.0" in err


def test_main_marks_a_row_that_the_baseline_did_not_have_as_new(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch)
    baseline = tmp_path / "prev.tsv"
    # the previous run knew CVE-D-1 of dnsmasq (columns: component=2, cve=4); a short line is ignored
    baseline.write_text("debian\tinstaller\tdnsmasq\t2.90-4\tCVE-D-1\topen\n\nshort\tline\n", encoding="utf-8")
    rc, out, _err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker, "--baseline", str(baseline)], capsys)
    assert rc == 0
    new = {line.split("\t")[4]: line.split("\t")[-1] for line in out.splitlines()[1:] if line.startswith("debian")}
    assert new == {"CVE-D-1": "", "CVE-N-1": "NEW"}


def test_main_with_dependabot_asks_gh_for_the_origin_repo(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch)
    _git(repo, "remote", "add", "origin", "git@github.com:o/r.git")
    fake("gh", out="3\tmoderate\tpkg\treq.txt\tCVE-3\n")
    rc, out, _err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker, "--dependabot"], capsys)
    assert rc == 0 and "alert #3" in out


def test_main_apt_lists_too_old_is_unchecked(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch)
    monkeypatch.setattr(sr, "apt_lists_age_days", lambda: 9.0)
    rc, out, err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker], capsys)
    assert rc == 2 and out == "" and "9.0 days old" in err


def test_main_a_tracker_that_is_not_the_tracker_format_is_unchecked(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch, tracker={"something": "else"})
    rc, out, err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker], capsys)
    assert rc == 2 and out == "" and "no 'openssl' entry" in err


def test_main_a_binary_with_no_source_is_skipped_but_one_apt_cannot_resolve_stops_the_run(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch)
    fake("apt-get", rc=100, err="E: boom")
    rc, out, err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker], capsys)
    assert rc == 2 and out == "" and "apt-get -s install: E: boom" in err


def test_main_picks_the_oldest_version_when_two_binaries_share_a_source(tmp_path, fake, monkeypatch, capsys):
    repo, tracker = _full(tmp_path, fake, monkeypatch, tracker={
        "openssl": {}, "libx": {"CVE-X": {"releases": {"trixie": {"status": "resolved", "fixed_version": "2.0-1", "urgency": "low"}}}}})
    fake("apt-get", out="Inst dnsmasq (1 x)\nInst nwipe (1 x)\nInst liba (1.0 x)\nInst libb (3.0 x)\nInst libc (2.5 x)\n")
    fake("apt-cache", out="Package: dnsmasq\nVersion: 1\n\nPackage: nwipe\nVersion: 1\n\n"
                          "Package: liba\nVersion: 3.0-1\nSource: libx\n\nPackage: libb\nVersion: 1.0-1\nSource: libx\n\n"
                          "Package: libc\nVersion: 2.5-1\nSource: libx\n\n")
    rc, out, _err = _run_main(["--repo", repo, "--tag", "v1.0.0", "--tracker", tracker], capsys)
    deb = [line.split("\t") for line in out.splitlines() if line.startswith("debian")]
    assert rc == 0 and [(r[2], r[3], r[4]) for r in deb] == [("libx", "1.0-1", "CVE-X")]     # the oldest of 3.0, 1.0 and 2.5 decides


def test_main_without_apt_tools_names_what_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(sr.shutil, "which", lambda name: None)
    rc, _out, err = _run_main(["--tag", "v1.0.0"], capsys)
    assert rc == 2 and "apt-cache/apt-get not found" in err


def test_dependabot_only_without_gh_is_unchecked(monkeypatch, capsys):
    monkeypatch.setattr(sr.shutil, "which", lambda name: None)
    rc, _out, err = _run_main(["--dependabot-only"], capsys)
    assert rc == 2 and "gh not found" in err


def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["security-recheck.py", "--dependabot-only", "--repo", "."])
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
