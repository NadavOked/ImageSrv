"""#5345 -- negative control for `deploy/ipxe-release.sh`.

`test_ipxe_release_404.py` runs the script against the real `boot-payload.py` and the real installer and
pins the whole path (a newer signed iPXE replaces the old one, a mismatching file is refused, the work
directory is not left).  Here the two helpers and the network are stubs that can answer every way the real
ones can, so each branch of the script is held on its own: the four answers of the manifest check, the
origin parsing, the exact `curl` command line, the order of the four files, what a failed download, a
refused verification and a failed install each say and do, and the old source archive.
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

import pytest
from native import requires_native
from test_installer_1131 import BASH, REPO, fake_tool, posix, run_bash

pytestmark = requires_native(("bash", BASH), why="ipxe-release.sh is bash")

RELEASE_SH = REPO / "deploy" / "ipxe-release.sh"
NAMES = ("ipxe.efi", "ipxe.lkrn", "ipxe.sha256", "ipxe.build-info")
USAGE = "usage: ipxe-release.sh <tag> <repo-dir> <http-root>"
HEAD = "iPXE מה-Release: "

#: the stand-in for `python3 -I deploy/boot-payload.py ipxe ...`: the first call (`--binaries-only`) is the
#: "what the tag declares and what is in the http root" check, the second is the check of the download
PY = r'''
case " $* " in
  *" --binaries-only "*) [ -z "$FAKE_CUR_OUT" ] || printf '%b\n' "$FAKE_CUR_OUT"; exit "${FAKE_CUR_RC:-2}" ;;
  *) [ -z "$FAKE_VER_OUT" ] || printf '%b\n' "$FAKE_VER_OUT"; exit "${FAKE_VER_RC:-0}" ;;
esac'''

#: copies a file named like the URL into -o, or fails the way curl does
CURL = r'''
out=""; url=""
while [ $# -gt 0 ]; do case "$1" in -o) out="$2"; shift 2 ;; -*) shift ;; *) url="$1"; shift ;; esac; done
case "$url" in *"/${FAKE_CURL_FAIL_ON:-nothing-fails}") [ -z "$FAKE_CURL_MSG" ] || echo "$FAKE_CURL_MSG" >&2; exit "${FAKE_CURL_RC:-22}" ;; esac
printf 'bytes of %s' "${url##*/}" > "$out"'''

#: tools/ipxe-install.sh of the fake tree: shows what it was given, says what the test wants, exits as told
INSTALL = r'''#!/usr/bin/env bash
printf 'install-sh %s\n' "$*" >> "$FAKE_LOG"
ls "$1" | tr '\n' ' ' > "$FAKE_SEEN"
[ -z "$FAKE_INST_OUT" ] || printf '%b\n' "$FAKE_INST_OUT"
exit "${FAKE_INST_RC:-0}"
'''


class Rel:
    def __init__(self, tmp_path: Path, *, manifest: bool = True):
        self.tmp = tmp_path
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        fake_tool(self.bin, "pystub", PY)
        fake_tool(self.bin, "curl", CURL)
        fake_tool(self.bin, "mycurl", CURL)
        fake_tool(self.bin, "git", 'if [ -n "$FAKE_GIT_FAIL" ]; then echo "$FAKE_GIT_FAIL" >&2; exit 128; fi; echo "${FAKE_ORIGIN}"')
        self.repo = tmp_path / "tree"
        (self.repo / "deploy").mkdir(parents=True)
        (self.repo / "tools").mkdir()
        if manifest:
            (self.repo / "deploy" / "boot-payload.json").write_text("{}", encoding="utf-8")
        script = self.repo / "tools" / "ipxe-install.sh"
        script.write_text(INSTALL, encoding="utf-8", newline="\n")
        script.chmod(script.stat().st_mode | stat.S_IEXEC)
        self.root = tmp_path / "boot"
        self.root.mkdir()
        self.data = tmp_path / "data"
        self.seen = tmp_path / "seen"
        self.url = "file:///assets"

    @property
    def work(self) -> Path:
        return self.data / "ipxe-release"

    def run(self, tag: str = "v1", **env: str) -> tuple[int, list[str]]:
        base = {"IMAGESRV_DATA_DIR": posix(self.data), "IMAGESRV_PYTHON": "pystub", "IMAGESRV_IPXE_URL": self.url,
                "FAKE_SEEN": posix(self.seen), "FAKE_CUR_RC": "2", "FAKE_CUR_OUT": "", **env}
        self.done = run_bash(f'bash "{posix(RELEASE_SH)}" {tag} "{posix(self.repo)}" "{posix(self.root)}"',
                             self.tmp, self.bin, env=base)
        return self.done.returncode, self.done.stdout.splitlines()

    def log(self) -> list[str]:
        return (self.tmp / "calls.log").read_text(encoding="utf-8").splitlines()

    def calls(self, tool: str) -> list[str]:
        return [c.split(" ", 1)[1] for c in self.log() if c.split(" ", 1)[0] == tool]


@pytest.fixture()
def rel(tmp_path: Path) -> Rel:
    return Rel(tmp_path)


# ---- the call ------------------------------------------------------------------------------

@pytest.mark.parametrize("args", ["", "v1", 'v1 "$REPO"'])
def test_a_missing_argument_is_usage_and_nothing_runs(rel, args):
    rel.done = run_bash(f'REPO="{posix(rel.repo)}"; bash "{posix(RELEASE_SH)}" {args}', rel.tmp, rel.bin)
    assert rel.done.returncode != 0 and USAGE in rel.done.stderr
    assert rel.log() == []


def test_a_tree_without_a_manifest_declares_no_ipxe_and_nothing_is_run(tmp_path):
    rel = Rel(tmp_path, manifest=False)
    code, lines = rel.run()
    assert code == 3
    assert lines == [f"{HEAD}אין {posix(rel.repo)}/deploy/boot-payload.json בגרסה v1: אין iPXE להתקין"]
    assert rel.log() == []


# ---- what the manifest check answers -----------------------------------------------------------

def test_the_first_check_is_the_binaries_in_the_http_root_against_the_manifest_with_the_isolated_python(rel):
    rel.run(FAKE_CUR_RC="0")
    first = rel.calls("pystub")[0]
    assert first == (f"-I {posix(rel.repo)}/deploy/boot-payload.py ipxe --manifest {posix(rel.repo)}/deploy/boot-payload.json"
                     f" --dir {posix(rel.root)} --binaries-only")


def test_already_what_the_tag_declares_is_exit_0_and_nothing_is_downloaded(rel):
    code, lines = rel.run(FAKE_CUR_RC="0")
    assert code == 0 and lines == [f"{HEAD}ב-{posix(rel.root)} כבר ה-iPXE שהגרסה v1 מצהירה עליו"]
    assert len(rel.calls("pystub")) == 1 and not rel.calls("curl") and not rel.calls("install-sh")


def test_a_tag_that_declares_none_is_exit_3_and_nothing_is_downloaded(rel):
    code, lines = rel.run(FAKE_CUR_RC="3")
    assert code == 3 and lines == [f"{HEAD}הגרסה v1 אינה נושאת iPXE"]
    assert len(rel.calls("pystub")) == 1 and not rel.calls("curl")


@pytest.mark.parametrize("rc", ["1", "4", "127"])
def test_a_check_that_did_not_run_is_a_refusal_with_its_code_and_only_its_last_line(rel, rc):
    code, lines = rel.run(FAKE_CUR_RC=rc, FAKE_CUR_OUT="first line\\nthe reason")
    assert code == 1
    assert lines == [f"{HEAD}בדיקת ה-iPXE מול ה-manifest לא רצה (קוד {rc}): the reason"]
    assert not rel.calls("curl")


def test_a_manifest_whose_ipxe_section_is_not_whole_is_refused_with_the_reason_and_nothing_is_downloaded(rel):
    code, lines = rel.run(FAKE_CUR_RC="2", FAKE_CUR_OUT="ipxe\\trefused: ipxe.efi is not a sha256")
    assert code == 1
    assert lines == [f"{HEAD}ה-manifest של v1 מצהיר על iPXE לא שלם: ipxe.efi is not a sha256"]
    assert not rel.calls("curl")


def test_a_mismatch_is_a_reason_to_download_and_a_refused_that_is_not_at_the_start_is_not_a_refusal(rel):
    code, _ = rel.run(FAKE_CUR_RC="2", FAKE_CUR_OUT="sha256 mismatch for ipxe.efi\\nipxe\\trefused: later")
    assert code == 0
    assert len(rel.calls("curl")) == 4


# ---- where it downloads from, and how ------------------------------------------------------------

def test_the_four_files_are_downloaded_in_order_with_the_exact_command_line(rel):
    rel.run()
    flags = ("-fsSL --proto =https,file --proto-redir =https --connect-timeout 20 --speed-limit 10240 "
             "--speed-time 60 --max-time 300 --max-filesize 67108864")
    assert rel.calls("curl") == [f"{flags} -o {posix(rel.work)}/{name} file:///assets/{name}" for name in NAMES]


def test_a_trailing_slash_on_the_url_is_dropped(rel):
    rel.url = "file:///assets/"
    rel.run()
    assert all("assets//" not in call for call in rel.calls("curl")) and len(rel.calls("curl")) == 4


def test_the_download_ceiling_and_the_curl_are_the_ones_the_environment_names(rel):
    rel.run(IMAGESRV_IPXE_DL_TIMEOUT="45", IMAGESRV_CURL="mycurl")
    assert not rel.calls("curl") and len(rel.calls("mycurl")) == 4
    assert all("--max-time 45 " in call for call in rel.calls("mycurl"))


@pytest.mark.parametrize("origin", ["https://github.com/Acme/Image-Srv.git", "https://github.com/Acme/Image-Srv",
                                    "https://github.com/Acme/Image.Srv_2.git/", "https://github.com/a-b/c.d"])
def test_with_no_url_given_the_release_of_the_tag_is_read_from_origin(tmp_path, origin):
    rel = Rel(tmp_path)
    rel.run(tag="v7.1", IMAGESRV_IPXE_URL="", FAKE_ORIGIN=origin)
    expected = origin.rstrip("/").removesuffix(".git") + "/releases/download/v7.1"
    assert rel.calls("git") == [f"-C {posix(rel.repo)} remote get-url origin"]
    assert [c.rsplit(" ", 1)[1] for c in rel.calls("curl")] == [f"{expected}/{name}" for name in NAMES]


@pytest.mark.parametrize("origin", ["http://github.com/Acme/Srv", "git@github.com:Acme/Srv.git", "https://gitlab.com/Acme/Srv",
                                    "https://github.com/Acme", "https://github.com/Acme/Srv/extra", "https://github.com.evil.io/A/B",
                                    "https://evilgithub.com/A/B", "ssh://github.com/A/B", "https://github.com/A B/C"])
def test_an_origin_that_is_not_a_github_repo_is_refused_by_name_and_nothing_is_downloaded(tmp_path, origin):
    rel = Rel(tmp_path)
    code, lines = rel.run(IMAGESRV_IPXE_URL="", FAKE_ORIGIN=origin)
    assert code == 1 and not rel.calls("curl")
    assert lines == [f"{HEAD}המקור {origin.rstrip('/').removesuffix('.git')} אינו ריפו ב-github: לא ידוע מאיפה להוריד את ה-iPXE"]


def test_an_origin_that_could_not_be_read_is_a_refusal_with_gits_own_words(tmp_path):
    rel = Rel(tmp_path)
    code, lines = rel.run(IMAGESRV_IPXE_URL="", FAKE_GIT_FAIL="fatal: No such remote 'origin'")
    assert code == 1 and not rel.calls("curl")
    assert lines == [f"{HEAD}לא נקראה כתובת המקור של הגרסאות (git remote): fatal: No such remote 'origin'"]


# ---- the work directory ----------------------------------------------------------------------------

def test_the_work_directory_is_made_empty_before_the_download_and_removed_after(rel):
    rel.work.mkdir(parents=True)
    (rel.work / "ipxe.efi.stale").write_text("from an earlier run", encoding="utf-8")
    code, _ = rel.run()
    assert code == 0
    assert rel.seen.read_text(encoding="utf-8").split() == sorted(NAMES)
    assert not rel.work.exists()


def test_a_work_directory_that_cannot_be_made_is_a_refusal_before_any_download(rel):
    rel.data.write_text("a file where the data directory should be", encoding="utf-8")
    code, lines = rel.run()
    assert code == 1 and not rel.calls("curl")
    assert lines == [f"{HEAD}לא נוצרה תיקיית העבודה {posix(rel.work)}"]


# ---- a download that failed ----------------------------------------------------------------------------

@pytest.mark.parametrize("index", range(4))
def test_a_failed_download_names_the_file_and_the_source_stops_the_rest_and_cleans_up(rel, index):
    name = NAMES[index]
    code, lines = rel.run(FAKE_CURL_FAIL_ON=name, FAKE_CURL_MSG="curl: (22) The requested URL returned error: 404")
    assert code == 1
    assert lines == [f"{HEAD}הורדת {name} מ-file:///assets נכשלה: curl: (22) The requested URL returned error: 404"]
    assert len(rel.calls("curl")) == index + 1
    assert len(rel.calls("pystub")) == 1 and not rel.calls("install-sh")
    assert not rel.work.exists()


def test_a_download_that_failed_without_a_word_says_curl_gave_no_reason(rel):
    _, lines = rel.run(FAKE_CURL_FAIL_ON="ipxe.efi")
    assert lines == [f"{HEAD}הורדת ipxe.efi מ-file:///assets נכשלה: curl לא מסר סיבה"]


# ---- a verification that refused --------------------------------------------------------------------------

def test_the_downloaded_files_are_checked_against_the_manifest_in_the_work_directory_not_binaries_only(rel):
    rel.run()
    second = rel.calls("pystub")[1]
    assert second == (f"-I {posix(rel.repo)}/deploy/boot-payload.py ipxe --manifest "
                      f"{posix(rel.repo)}/deploy/boot-payload.json --dir {posix(rel.work)}")


def test_files_that_do_not_match_are_rejected_with_the_last_line_of_the_checker_and_nothing_is_installed(rel):
    code, lines = rel.run(FAKE_VER_RC="2", FAKE_VER_OUT="ipxe.sha256 ok\\nsha256 mismatch for ipxe.lkrn")
    assert code == 1
    assert lines == [f"{HEAD}הקבצים שהורדו אינם תואמים ל-manifest החתום של v1 (sha256 mismatch for ipxe.lkrn): נדחו, לא הותקן דבר"]
    assert not rel.calls("install-sh") and not rel.work.exists()


def test_any_code_but_zero_from_the_checker_is_a_rejection(rel):
    code, lines = rel.run(FAKE_VER_RC="1", FAKE_VER_OUT="boom")
    assert code == 1 and "נדחו, לא הותקן דבר" in lines[0] and not rel.calls("install-sh")


# ---- the install ----------------------------------------------------------------------------------------

def test_the_installer_is_given_the_work_directory_and_the_http_root_and_run_with_bash(rel):
    rel.run()
    assert rel.calls("install-sh") == [f"{posix(rel.work)} {posix(rel.root)}"]


def test_an_installer_that_failed_is_a_refusal_with_its_code_and_last_line(rel):
    code, lines = rel.run(FAKE_INST_RC="9", FAKE_INST_OUT="copying\\nreadback differs for ipxe.efi")
    assert code == 1
    assert lines == [f"{HEAD}ההתקנה ל-{posix(rel.root)} נכשלה (קוד 9): readback differs for ipxe.efi"]
    assert not rel.work.exists()


def test_a_good_install_says_so_with_the_tag_and_what_the_installer_said_on_one_line(rel):
    code, lines = rel.run(FAKE_INST_OUT="ipxe.efi ok\\nipxe.lkrn ok")
    assert code == 0 and len(lines) == 1
    assert lines[0].startswith("iPXE מה-Release הותקן (גרסה v1): ")
    assert lines[0].split(": ", 1)[1].split() == ["ipxe.efi", "ok", "ipxe.lkrn", "ok"]
    assert not rel.work.exists()


# ---- the old source archive ---------------------------------------------------------------------------------

def _tarball(rel: Rel, sha_in_build_info: str | None, content: bytes = b"old source") -> Path:
    tar = rel.root / "ipxe-source.tar.xz"
    tar.write_bytes(content)
    lines = ["ipxe_tag=v2.0.0", "boot_port=7711"] + ([f"source_sha256={sha_in_build_info}"] if sha_in_build_info else [])
    (rel.root / "ipxe.build-info").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return tar


def test_a_source_archive_that_is_not_the_one_build_info_names_is_removed(rel):
    tar = _tarball(rel, "0" * 64)
    code, _ = rel.run()
    assert code == 0 and not tar.exists()


def test_a_source_archive_that_is_the_one_build_info_names_is_kept(rel):
    tar = _tarball(rel, hashlib.sha256(b"new source").hexdigest(), b"new source")
    code, _ = rel.run()
    assert code == 0 and tar.read_bytes() == b"new source"


def test_a_source_archive_with_no_sha_in_build_info_is_not_taken_for_its_source_and_is_removed(rel):
    tar = _tarball(rel, None)
    code, _ = rel.run()
    assert code == 0 and not tar.exists()


def test_a_build_info_that_names_the_sha_twice_is_read_by_its_first_line(rel):
    tar = _tarball(rel, hashlib.sha256(b"new source").hexdigest(), b"new source")
    with open(rel.root / "ipxe.build-info", "a", encoding="utf-8", newline="\n") as handle:
        handle.write("source_sha256=" + "0" * 64 + "\n")
    code, _ = rel.run()
    assert code == 0 and tar.exists()


def test_with_no_source_archive_there_is_nothing_to_remove_and_the_install_is_not_refused(rel):
    (rel.root / "ipxe.build-info").write_text("source_sha256=" + "0" * 64 + "\n", encoding="utf-8")
    code, lines = rel.run()
    assert code == 0 and "הותקן" in lines[0]


@pytest.mark.skipif(os.name == "nt", reason="a directory cannot be removed by rm -f on this platform's bash the same way")
def test_a_stale_source_archive_that_cannot_be_removed_fails_the_install_in_name(rel):
    tar = rel.root / "ipxe-source.tar.xz"
    tar.mkdir()
    (tar / "inside").write_text("x", encoding="utf-8")
    (rel.root / "ipxe.build-info").write_text("source_sha256=" + "0" * 64 + "\n", encoding="utf-8")
    code, lines = rel.run()
    assert code == 1
    assert lines == [f"{HEAD}הותקן, אבל ארכיון המקור הישן ב-{posix(rel.root)} לא הוסר"]


# ---- what the first mutation run left free ---------------------------------------------------------------------------

def test_a_manifest_that_is_a_directory_is_no_manifest(tmp_path):
    rel = Rel(tmp_path, manifest=False)
    (rel.repo / "deploy" / "boot-payload.json").mkdir()
    code, lines = rel.run()
    assert code == 3 and "אין iPXE להתקין" in lines[-1] and rel.log() == []


def test_the_word_refused_without_its_colon_is_not_a_refusal(rel):
    code, _ = rel.run(FAKE_CUR_RC="2", FAKE_CUR_OUT="ipxe\\trefusedly")
    assert code == 0 and len(rel.calls("curl")) == 4


def test_with_no_python_named_the_isolated_python3_on_the_path_is_the_one_used(rel):
    fake_tool(rel.bin, "python3", PY)
    code, _ = rel.run(IMAGESRV_PYTHON="")
    assert code == 0
    assert len(rel.calls("python3")) == 2 and all(" -I " in f" {c} " for c in rel.calls("python3"))


def test_only_a_line_that_starts_with_source_sha256_names_the_source(rel):
    tar = _tarball(rel, hashlib.sha256(b"new source").hexdigest(), b"new source")
    text = (rel.root / "ipxe.build-info").read_text(encoding="utf-8")
    (rel.root / "ipxe.build-info").write_text("old_source_sha256=" + "0" * 64 + "\n" + text, encoding="utf-8", newline="\n")
    code, _ = rel.run()
    assert code == 0 and tar.read_bytes() == b"new source"
