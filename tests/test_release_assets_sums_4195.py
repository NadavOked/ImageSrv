"""#4195 -- `release-assets.sh --sums` signs SHA256SUMS over the ISO and USB it has just uploaded.

`release-sums.sh` (test_release_sums_4195.py) already builds and signs SHA256SUMS from what a Release holds. The
step that uploads the ISO and USB (`release-assets.sh`, step 13 of sharsheret-shichrur) did not call it, so a
Release got its signature only if somebody remembered a second command. With `--sums` the signature is part of
step 13: it runs after the upload is verified, the key is checked before anything is uploaded, and a failure of
the signing is a failure of the run.

Real signatures (a throwaway key from `ssh-keygen`); `gh` is a fake bash script that keeps each repo in a
directory, like in test_dev_tools_release_assets.py. The two scripts are copied into a temporary tree next to a
`deploy/release-signers` that lists the throwaway key, which is where release-sums.sh looks for it.

Negative control: see the PR body.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from native import requires_native

ROOT = Path(__file__).resolve().parent.parent
TAG = "v0.9.1"
ISO, USB = f"imagesrv-{TAG}-amd64.iso", f"imagesrv-usb-{TAG}.img"
BOOT = {"initrd.img": b"initrd" * 500, "vmlinuz": b"kernel" * 300}

pytestmark = requires_native("ssh-keygen", "bash", "sha256sum", why="חתימות SSH אמיתיות")

FAKE_GH = r"""#!/usr/bin/env bash
set -eu
st=$FAKE_GH_STATE
[ "$1 $2" = "release view" ] || [ "$1 $2" = "release upload" ] || [ "$1 $2" = "release download" ] || { echo "fake gh: $*" >&2; exit 9; }
op=$2; tag=$3; shift 3
repo=""; pat=""; dir=""; files=()
while [ $# -gt 0 ]; do
  case "$1" in
    --repo) repo=$2; shift 2 ;; --json|--jq) shift 2 ;; --clobber) shift ;;
    -p) pat=$2; shift 2 ;; -D) dir=$2; shift 2 ;; *) files+=("$1"); shift ;;
  esac
done
d="$st/${repo//\//_}"
[ -d "$d" ] || { echo "release not found" >&2; exit 1; }
echo "$op $repo ${files[*]##*/}" >> "$st/log"
case "$op" in
  view)
    for f in "$d"/*; do
      [ -f "$f" ] || continue
      printf '%s\t%s\tsha256:%s\n' "${f##*/}" "$(stat -c %s "$f")" "$(sha256sum "$f" | cut -d' ' -f1)"
    done ;;
  upload) for f in "${files[@]}"; do cp "$f" "$d/"; done ;;
  download) mkdir -p "$dir"; cp "$d/$pat" "$dir/" ;;
esac
"""


def _run(cmd, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", stdin=subprocess.DEVNULL, timeout=120, **kw)


def make_key(tmp: Path, name: str) -> Path:
    key = tmp / name
    done = _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", key.as_posix()])
    assert done.returncode == 0, done.stderr
    return key


class Box:
    def __init__(self, tmp: Path, listed: bool = True):
        self.tmp = tmp
        tools = tmp / "tree" / "tools" / "git"
        tools.mkdir(parents=True)
        for name in ("release-assets.sh", "release-sums.sh"):
            shutil.copy(ROOT / "tools" / "git" / name, tools / name)
        self.tool = tools / "release-assets.sh"
        self.key = make_key(tmp, "release")
        listed_key = self.key if listed else make_key(tmp, "stranger")
        kind, b64 = listed_key.with_suffix(".pub").read_text(encoding="utf-8").split()[:2]
        (tmp / "tree" / "deploy").mkdir()
        (tmp / "tree" / "deploy" / "release-signers").write_text(
            f'imagectl-release namespaces="git" {kind} {b64} imagectl-release\n', encoding="utf-8", newline="\n")
        self.state = tmp / "gh"
        for repo in ("o_private", "o_public"):
            (self.state / repo).mkdir(parents=True)
            for name, data in BOOT.items():
                (self.state / repo / name).write_bytes(data)
        bin_ = tmp / "bin"
        bin_.mkdir()
        (bin_ / "gh").write_text(FAKE_GH, encoding="utf-8", newline="\n")
        (bin_ / "gh").chmod(0o755)
        self.files = tmp / "rel"
        self.files.mkdir()
        self.payload = {ISO: b"iso-bytes" * 1000, USB: b"usb-bytes" * 700}
        for name, data in self.payload.items():
            (self.files / name).write_bytes(data)
        self.log = tmp / "install.log"
        self.log.write_text(f"install-test: PASS: state=done (/work/iso/out/{ISO})\n", encoding="utf-8", newline="\n")
        sep = ";" if os.name == "nt" else ":"
        self.env = {**os.environ, "PATH": bin_.as_posix() + sep + os.environ["PATH"], "FAKE_GH_STATE": self.state.as_posix()}
        self.env.pop("IMAGESRV_RELEASE_KEY", None)

    def run(self, *extra: str, key: bool = True, **env: str) -> subprocess.CompletedProcess:
        args = ["bash", self.tool.as_posix(), "--tag", TAG, "--iso", (self.files / ISO).as_posix(),
                "--usb", (self.files / USB).as_posix(), "--install-log", self.log.as_posix(),
                "--repo", "o/private", "--repo", "o/public", "--download-dir", (self.tmp / "dl").as_posix(), *extra]
        if key:
            env.setdefault("IMAGESRV_RELEASE_KEY", self.key.as_posix())
        return _run(args, env={**self.env, **env})

    def names(self, repo: str = "o_public") -> list[str]:
        return sorted(p.name for p in (self.state / repo).iterdir())

    def calls(self) -> str:
        log = self.state / "log"
        return log.read_text(encoding="utf-8") if log.exists() else ""


@pytest.fixture()
def box(tmp_path):
    return Box(tmp_path)


def test_sums_signs_a_list_that_includes_the_iso_and_the_usb_in_both_repos(box):
    p = box.run("--sums")
    assert p.returncode == 0, p.stderr + p.stdout
    expected = {*BOOT, ISO, ISO + ".sha256", USB, USB + ".sha256"}
    kind, b64 = box.key.with_suffix(".pub").read_text(encoding="utf-8").split()[:2]
    allowed = box.tmp / "allowed"
    allowed.write_text(f"imagectl-release {kind} {b64}\n", encoding="utf-8", newline="\n")
    for repo in ("o_private", "o_public"):
        held = box.names(repo)
        assert {"SHA256SUMS", "SHA256SUMS.sig"} <= set(held), held
        raw = (box.state / repo / "SHA256SUMS").read_bytes()      # bytes: no newline translation on Windows
        listed = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in raw.decode("utf-8").splitlines()}
        assert set(listed) == expected, (sorted(listed), sorted(expected))
        for name in expected:
            assert listed[name] == hashlib.sha256((box.state / repo / name).read_bytes()).hexdigest(), name
        # the signature is the one a user checks with the command of SECURITY.md
        good = subprocess.run(
            ["ssh-keygen", "-Y", "verify", "-f", allowed.as_posix(), "-I", "imagectl-release", "-n", "file",
             "-s", (box.state / repo / "SHA256SUMS.sig").as_posix()],
            input=raw, capture_output=True, timeout=60)
        out = good.stdout.decode("utf-8") + good.stderr.decode("utf-8", "replace")
        assert good.returncode == 0 and out.startswith("Good"), out


def test_without_the_flag_no_signature_is_made(box):
    """Guard (passes in both states): step 13 as it was uploads only the ISO and the USB."""
    p = box.run()
    assert p.returncode == 0, p.stderr
    assert box.names() == sorted([*BOOT, ISO, ISO + ".sha256", USB, USB + ".sha256"]), box.names()


def test_sums_without_a_key_stops_before_anything_is_uploaded(box):
    p = box.run("--sums", key=False)
    assert p.returncode == 2 and "IMAGESRV_RELEASE_KEY" in p.stderr, p.stderr
    assert ISO not in box.names() and "upload" not in box.calls(), box.calls()


def test_a_signing_that_fails_fails_the_run_after_a_verified_upload(tmp_path):
    stranger = Box(tmp_path, listed=False)                # the key in use is not in deploy/release-signers
    p = stranger.run("--sums")
    assert p.returncode == 1, p.stdout + p.stderr
    assert "release-sums.sh נכשל" in p.stderr and "אינו רשום" in p.stderr, p.stderr
    assert ISO in stranger.names() and "SHA256SUMS" not in stranger.names(), stranger.names()


def test_dry_run_with_sums_uploads_and_signs_nothing(box):
    p = box.run("--sums", "--dry-run")
    assert p.returncode == 0, p.stderr
    assert "release-sums.sh" in p.stdout, p.stdout
    assert box.names() == sorted(BOOT), box.names()
