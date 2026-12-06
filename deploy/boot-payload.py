#!/usr/bin/env python3
"""Build/verify/install metadata for ImageSrv boot payloads.

The manifest is the trust anchor: on an ISO it is copied with the media; for
updates it lives in the signed release tag.  Payload files are never installed
unless every declared input and every sha256 matches.

The inputs are everything that build_initramfs.sh takes from the source tree
(agent/, native-gui/ and the build scripts), the kernel, the build lines and
the version string stamped into the initrd as /etc/imagesrv/agent-version --
the stations compare that one with the server's version and show "the initrd
is older than the server" when they differ, so it is an input like any file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

FILES = ("initrd.img", "initrd.img.gui", "vmlinuz")
#: #404: the iPXE of the one-time ISO boot. Optional in the manifest (``ipxe``): a release that carries it
#: declares the sha256 of all four files; the two binaries are what the server boots, the other two say which
#: sums and which build they are. Checked by ``ipxe`` below; never part of ``FILES`` (an old manifest has none).
IPXE_FILES = ("ipxe.efi", "ipxe.lkrn", "ipxe.sha256", "ipxe.build-info")
IPXE_BINARIES = IPXE_FILES[:2]
#: #2232: the memtest86+ of the memory test. Optional in the manifest (``memtest``) like ``ipxe``: a release that carries it
#: declares the sha256 of all three files; the two binaries are what the server boots, ``memtest.sha256`` (sha256sum format) is what
#: server/agent/memtest.py checks them against. Checked by ``memtest`` below; never part of ``FILES`` (an old manifest has none).
MEMTEST_FILES = ("memtest.efi", "memtest.bin", "memtest.sha256")
MEMTEST_BINARIES = MEMTEST_FILES[:2]
_SUM_LINE = re.compile(r"^([0-9a-f]{64}) [ *]([A-Za-z0-9._-]+)$")
INPUT_DIRS = ("agent", "native-gui", "installer")
INPUT_FILES = ("tools/build_initramfs.sh", "tools/boot-payload-build.sh",
               "tools/agent-lib-flatten.sh", "tools/initramfs-version.sh",
               "deploy/boot-payload.py",
               # #4295: the other files build_initramfs.sh reads; tests/test_boot_payload_inputs_4295.py compares the list to it
               "tools/initramfs-format.sh", "tools/license_manifest.py", "tools/nonfree-declared.txt",
               # #3056: --tools-all runs this helper for the tools selection; #4295: and the helper reads the catalog
               "tools/tools-selection-all.py", "server/tools_catalog.json")
#: #1076: the initrds whose agent CA sidecars (``<initrd>.ca.pem`` and
#: ``<initrd>.agent-name``, tools/build_initramfs.sh) say which CA is baked in.
INITRDS = ("initrd.img", "initrd.img.gui")
CA_SIDECAR, NAME_SIDECAR = ".ca.pem", ".agent-name"
VERSION_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._+-")


class Refused(Exception):
    """A manifest or input that cannot be used; the message names why."""


def fail(message: str, code: int = 2) -> None:
    print(message)
    raise SystemExit(code)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def flags(path: Path) -> list[str]:
    try:
        rows = [row.strip() for row in path.read_text(encoding="utf-8").splitlines()]
    except OSError as exc:
        fail(f"cannot read flags {path}: {exc}")
    rows = [row for row in rows if row and not row.startswith("#")]
    if not rows:
        fail(f"flags file {path} has no build lines")
    return rows


def normalized_flags(rows: list[str]) -> list[str]:
    result = []
    for row in rows:
        words = row.split()
        try:
            pos = words.index("--output")
            words[pos + 1] = Path(words[pos + 1]).name
        except (ValueError, IndexError):
            fail(f"build line has no usable --output: {row}")
        result.append(" ".join(words))
    return result


def git(source: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(["git", "-C", str(source), *args], capture_output=True,
                          stdin=subprocess.DEVNULL, check=False)


def stamped_version(source: Path, explicit: str = "") -> str:
    """The same string tools/initramfs-version.sh stamps into the initrd."""
    version = explicit
    why = "no version was given"
    if not version and (source / ".git").exists():
        out = git(source, "describe", "--tags", "--always")
        version = out.stdout.decode("utf-8", "replace").strip() if out.returncode == 0 else ""
        why = f"git describe exited {out.returncode}: {out.stderr.decode('utf-8', 'replace').strip()}"
    elif not version:
        manifest = Path(os.environ.get("IMAGESRV_ISO_MANIFEST", "/etc/imagesrv/iso-release.json"))
        why = f"{manifest} has no imagesrv_tag"
        try:
            tag = json.loads(manifest.read_text(encoding="utf-8")).get("imagesrv_tag")
            version = tag if isinstance(tag, str) else ""
        except (OSError, ValueError, AttributeError) as exc:
            version, why = "", f"{manifest} unreadable: {exc}"
    if not version or len(version) > 128 or not set(version) <= VERSION_CHARS:
        # C-FIL-06: "unknown" feeds the input hash and the initrd stamp -- said, on
        # stderr (stdout carries the status line the caller reads).
        print(f"boot-payload: version stamped as unknown -- {why if not version else 'not a version: ' + repr(version[:40])}",
              file=sys.stderr)
        return "unknown"
    return version


def input_files(source: Path) -> list[Path]:
    """Tracked files only when the tree is a git checkout: build artifacts
    (native-gui's binary and objects, made by `make -B` in the tree) are not
    inputs, and a fresh checkout of the same commit must hash the same."""
    fixed = [source / rel for rel in INPUT_FILES]
    missing = [str(p) for p in fixed if not p.is_file()]
    if missing:
        fail("input hash cannot be computed; missing " + ", ".join(missing))
    if (source / ".git").exists():
        out = git(source, "ls-files", "-z", "--", *INPUT_DIRS)
        if out.returncode != 0:
            fail(f"input hash cannot be computed; git ls-files failed in {source}: "
                 + out.stderr.decode("utf-8", "replace").strip())
        tree = [source / name for name in out.stdout.decode("utf-8").split("\0") if name]
    else:
        tree = [p for root in INPUT_DIRS if (source / root).is_dir()
                for p in (source / root).rglob("*") if p.is_file()]
    return fixed + sorted(tree)


def input_hash(source: Path, kernel: str, flag_rows: list[str], version: str) -> str:
    h = hashlib.sha256()
    h.update(("kernel\0" + kernel + "\0").encode())
    h.update(("version\0" + version + "\0").encode())
    for row in normalized_flags(flag_rows):
        h.update(("flag\0" + row + "\0").encode())
    for path in input_files(source):
        rel = path.relative_to(source).as_posix()
        h.update(("file\0" + rel + "\0").encode())
        h.update(path.read_bytes())
    return h.hexdigest()


def load_manifest(path: Path) -> dict:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused(f"manifest {path} is unreadable: {exc}") from exc
    required = {"kernel_version", "agent_version", "sha256", "source_commit", "flags", "input_hash"}
    if not isinstance(doc, dict) or not required <= set(doc):
        raise Refused(f"manifest {path} is missing required fields")
    if not isinstance(doc["sha256"], dict) or set(doc["sha256"]) != set(FILES) or not all(
            isinstance(doc["sha256"].get(name), str) and len(doc["sha256"][name]) == 64
            for name in FILES):
        raise Refused(f"manifest {path} does not declare exactly {', '.join(FILES)}")
    return doc


def verify_files(directory: Path, doc: dict) -> str | None:
    for name in FILES:
        path = directory / name
        if not path.is_file():
            return f"{path} is missing"
        try:
            actual = sha(path)
        except OSError as exc:
            return f"cannot hash {path}: {exc}"
        if actual != doc["sha256"][name]:
            return f"sha256 mismatch for {name}"
    return None


def baked_ca(payload: Path) -> str | None:
    """#1076: sha256 of the agent CA every initrd here was built with, or None
    for a generic payload (none has one). Some with and some without, or two
    different CAs, is not a payload anyone can vouch for."""
    found = set()
    for name in INITRDS:
        side = payload / (name + CA_SIDECAR)
        try:
            found.add(sha(side) if side.is_file() else None)
        except OSError as exc:
            raise Refused(f"cannot hash {side}: {exc}") from exc
    if len(found) != 1:
        raise Refused(f"the initrds in {payload} do not carry one and the same agent CA (#1076)")
    return found.pop()


def _baked_or_mixed(payload: Path) -> str | None:
    try:
        return baked_ca(payload)
    except Refused as exc:
        return f"refused: {exc}"     # never equal to a sha256 or to None: not current


def _created_ca(payload: Path) -> str | None:
    try:
        return baked_ca(payload)
    except Refused as exc:
        fail(str(exc))


def create(args: argparse.Namespace) -> None:
    payload = Path(args.payload_dir)
    rows = flags(Path(args.flags))
    version = stamped_version(Path(args.source), args.version or "")
    doc = {
        "kernel_version": args.kernel,
        "agent_version": version,
        "sha256": {name: sha(payload / name) for name in FILES},
        "source_commit": args.source_commit,
        "flags": normalized_flags(rows),
        "input_hash": input_hash(Path(args.source), args.kernel, rows, version),
        # #1076: None = generic (ISO/release, --no-agent-ca); else this server's CA.
        "agent_ca_sha256": _created_ca(payload),
    }
    # #2232: the memtest86+ beside the initrds is declared when it is there, whole. Some of the three, or a sums file that does
    # not describe the two binaries, is not a payload anyone can vouch for; none is an answer, unless the build demanded it.
    present = [n for n in MEMTEST_FILES if (payload / n).is_file() and (payload / n).stat().st_size > 0]
    if len(present) == len(MEMTEST_FILES):
        declared = {name: sha(payload / name) for name in MEMTEST_FILES}
        bad = _memtest_sums_say(payload, declared)
        if bad:
            fail(f"cannot declare the memtest86+: {bad}")
        doc["memtest"] = declared
    elif present:
        fail(f"cannot declare the memtest86+; only {', '.join(present)} of {', '.join(MEMTEST_FILES)} is whole in {payload}")
    elif args.require_memtest:
        fail(f"--require-memtest: {', '.join(MEMTEST_FILES)} are missing or empty in {payload}; no manifest was written")
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".new")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, out)
    print(f"manifest written: {out}")


def ipxe_declared(doc: dict) -> dict[str, str] | None:
    """The ``ipxe`` section of a manifest: None = this release declares no iPXE (an answer), Refused = it
    declares one that is not whole (a refusal; "could not tell" is never "none")."""
    if "ipxe" not in doc:
        return None
    declared = doc["ipxe"]
    if (not isinstance(declared, dict) or set(declared) != set(IPXE_FILES)
            or not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in declared.values())):
        raise Refused(f"the manifest's ipxe section does not declare exactly {', '.join(IPXE_FILES)}")
    return declared


def verify_ipxe(directory: Path, declared: dict[str, str], names: tuple[str, ...] = IPXE_FILES) -> str | None:
    for name in names:
        path = directory / name
        if not path.is_file():
            return f"{path} is missing"
        try:
            actual = sha(path)
        except OSError as exc:
            return f"cannot hash {path}: {exc}"
        if actual != declared[name]:
            return f"sha256 mismatch for {name}"
    return None


def ipxe_command(args: argparse.Namespace) -> None:
    """``ipxe --manifest M --dir D [--binaries-only]``: exit 0 = D holds exactly the iPXE the manifest declares,
    3 = the manifest declares none (nothing was checked), 2 = it declares one and D does not match it."""
    try:
        declared = ipxe_declared(load_manifest(Path(args.manifest)))
    except Refused as exc:
        fail(f"ipxe\trefused: {exc}")
    if declared is None:
        fail("none\tthis manifest declares no iPXE", 3)
    bad = verify_ipxe(Path(args.dir), declared, IPXE_BINARIES if args.binaries_only else IPXE_FILES)
    if bad:
        fail(f"ipxe\t{bad}")
    print("ipxe\tverified")


def ipxe_stamp(args: argparse.Namespace) -> None:
    """``ipxe-stamp --manifest M --dir D``: after the iPXE is built into the payload directory, declare it in the
    manifest (all four files must be there). The manifest is the trust anchor: the signed tag carries it."""
    manifest, directory = Path(args.manifest), Path(args.dir)
    try:
        doc = load_manifest(manifest)
        missing = [name for name in IPXE_FILES if not (directory / name).is_file() or (directory / name).stat().st_size == 0]
        if missing:
            fail(f"cannot declare the iPXE; missing or empty in {directory}: {', '.join(missing)}")
        doc["ipxe"] = {name: sha(directory / name) for name in IPXE_FILES}
    except (Refused, OSError) as exc:
        fail(f"cannot declare the iPXE: {exc}")
    tmp = manifest.with_name(manifest.name + ".new")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, manifest)
    print(f"ipxe declared in {manifest}")


def memtest_declared(doc: dict) -> dict[str, str] | None:
    """The ``memtest`` section of a manifest: None = this release declares no memtest86+ (an answer), Refused = it
    declares one that is not whole (a refusal; "could not tell" is never "none")."""
    if "memtest" not in doc:
        return None
    declared = doc["memtest"]
    if (not isinstance(declared, dict) or set(declared) != set(MEMTEST_FILES)
            or not all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in declared.values())):
        raise Refused(f"the manifest's memtest section does not declare exactly {', '.join(MEMTEST_FILES)}")
    return declared


def _memtest_sums_say(directory: Path, declared: dict[str, str]) -> str | None:
    """memtest.sha256 must say, for exactly the two binaries, the sums the manifest declares for them."""
    try:
        text = (directory / "memtest.sha256").read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError) as exc:
        return f"cannot read {directory / 'memtest.sha256'}: {exc}"
    said = {}
    for line in text.splitlines():
        if line.strip():
            match = _SUM_LINE.match(line.strip())
            if match is None:
                return "memtest.sha256 has a line that is not sha256sum format"
            said[match.group(2)] = match.group(1)
    if said != {name: declared[name] for name in MEMTEST_BINARIES}:
        return "memtest.sha256 does not say the sums of memtest.efi and memtest.bin that are declared"
    return None


def verify_memtest(directory: Path, declared: dict[str, str], names: tuple[str, ...] = MEMTEST_FILES) -> str | None:
    bad = verify_ipxe(directory, declared, names)
    return bad or (_memtest_sums_say(directory, declared) if "memtest.sha256" in names else None)


def memtest_command(args: argparse.Namespace) -> None:
    """``memtest --manifest M --dir D [--binaries-only]``: exit 0 = D holds exactly the memtest86+ the manifest declares,
    3 = the manifest declares none (nothing was checked), 2 = it declares one and D does not match it."""
    try:
        declared = memtest_declared(load_manifest(Path(args.manifest)))
    except Refused as exc:
        fail(f"memtest\trefused: {exc}")
    if declared is None:
        fail("none\tthis manifest declares no memtest86+", 3)
    bad = verify_memtest(Path(args.dir), declared, MEMTEST_BINARIES if args.binaries_only else MEMTEST_FILES)
    if bad:
        fail(f"memtest\t{bad}")
    print("memtest\tverified")


def install_verified(source: Path, target: Path, manifest: Path, doc: dict) -> None:
    target.mkdir(parents=True, exist_ok=True)
    # #1076: a prebuilt payload is generic. The sidecars of the initrds it
    # replaces go first: left beside it they would vouch for a CA it lacks.
    for name in INITRDS:
        for suffix in (CA_SIDECAR, NAME_SIDECAR):
            (target / (name + suffix)).unlink(missing_ok=True)
    staged: list[tuple[Path, Path]] = []
    try:
        for name in FILES:
            fd, raw = tempfile.mkstemp(prefix=name + ".", suffix=".new", dir=target)
            os.close(fd)
            temp = Path(raw)
            staged.append((temp, target / name))
            shutil.copyfile(source / name, temp)
            # false positive (CodeQL py/overly-permissive-file): קובצי אתחול ציבוריים שמוגשים למחשבים ב-TFTP/HTTP (#1788)
            os.chmod(temp, 0o644)
            if sha(temp) != doc["sha256"][name]:
                fail(f"copy verification failed for {name}")
        for temp, final in staged:
            os.replace(temp, final)
        shutil.copyfile(manifest, target / "boot-payload.json.new")
        os.replace(target / "boot-payload.json.new", target / "boot-payload.json")
    finally:
        for temp, _final in staged:
            temp.unlink(missing_ok=True)


def decide(args: argparse.Namespace) -> None:
    source = Path(args.source)
    target = Path(args.payload_dir)
    rows = flags(Path(args.flags))
    version = stamped_version(source)
    if version == "unknown":
        # "Could not tell which version this tree is" is not "the same version".
        fail("rebuild\tthe source version is unknown, so no prebuilt or current payload can be matched to it", 10)
    wanted_hash = input_hash(source, args.kernel, rows, version)
    # #1076: the CA this server bakes now (server.agent.tls ca); None = none.
    try:
        wanted_ca = sha(Path(args.agent_ca)) if args.agent_ca else None
    except OSError as exc:
        fail(f"cannot hash the agent CA {args.agent_ca}: {exc}")

    local_manifest = target / "boot-payload.json"
    if local_manifest.is_file():
        try:
            doc = load_manifest(local_manifest)
        except Refused:
            doc = None
        if (doc and doc["input_hash"] == wanted_hash and not verify_files(target, doc)
                and doc.get("agent_ca_sha256") == wanted_ca and _baked_or_mixed(target) == wanted_ca):
            print("current\tboot payload: inputs unchanged, current payload verified")
            return

    if args.current_only:
        fail("rebuild\tcurrent boot payload inputs changed or its hashes could not be verified", 10)

    manifest = Path(args.manifest) if args.manifest else None
    prebuilt = Path(args.prebuilt_dir) if args.prebuilt_dir else None
    if manifest is None or prebuilt is None:
        fail("rebuild\tprebuilt boot payload is not available", 10)
    try:
        doc = load_manifest(manifest)
    except Refused as exc:
        fail(f"rebuild\tprebuilt manifest is invalid: {exc}", 10)
    if doc["kernel_version"] != args.kernel:
        fail(f"rebuild\tprebuilt kernel {doc['kernel_version']} does not match installed kernel {args.kernel}", 10)
    if doc["agent_version"] != version:
        fail(f"rebuild\tprebuilt payload is stamped {doc['agent_version']}, this tree is {version}", 10)
    if doc["flags"] != normalized_flags(rows):
        fail("rebuild\tprebuilt flags do not match initrd.flags", 10)
    if doc["input_hash"] != wanted_hash:
        fail("rebuild\tprebuilt inputs do not match this source tree", 10)
    if doc.get("agent_ca_sha256") is not None:
        fail("rebuild\tprebuilt payload carries an agent CA; a prebuilt payload must be generic (#1076)", 10)
    if wanted_ca is not None:
        fail("rebuild\tthis server bakes its own agent CA into the initrd and the prebuilt payload "
             "is generic (#1076)", 10)
    bad = verify_files(prebuilt, doc)
    if bad:
        fail(f"rebuild\tprebuilt payload rejected: {bad}", 10)
    install_verified(prebuilt, target, manifest, doc)
    print("prebuilt\tboot payload: prebuilt verified and installed")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="command", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--source", required=True)
    common.add_argument("--kernel", required=True)
    common.add_argument("--flags", required=True)
    common.add_argument("--payload-dir", required=True)
    c = sub.add_parser("create", parents=[common])
    c.add_argument("--source-commit", required=True)
    c.add_argument("--output", required=True)
    c.add_argument("--version", help="the version passed to build_initramfs.sh --version, if any")
    c.add_argument("--require-memtest", action="store_true", help="#2232: no manifest unless the memtest86+ files are whole beside the initrds")
    d = sub.add_parser("decide", parents=[common])
    d.add_argument("--manifest")
    d.add_argument("--prebuilt-dir")
    d.add_argument("--current-only", action="store_true")
    d.add_argument("--agent-ca", help="#1076: the agent CA this server bakes (server.agent.tls ca)")
    i = sub.add_parser("ipxe", help="#404: verify a directory against the iPXE the manifest declares")
    i.add_argument("--manifest", required=True)
    i.add_argument("--dir", required=True)
    i.add_argument("--binaries-only", action="store_true", help="only ipxe.efi and ipxe.lkrn (what is installed already)")
    m = sub.add_parser("memtest", help="#2232: verify a directory against the memtest86+ the manifest declares")
    m.add_argument("--manifest", required=True)
    m.add_argument("--dir", required=True)
    m.add_argument("--binaries-only", action="store_true", help="only memtest.efi and memtest.bin")
    t = sub.add_parser("ipxe-stamp", help="#404: declare the iPXE built into a payload directory in its manifest")
    t.add_argument("--manifest", required=True)
    t.add_argument("--dir", required=True)
    return p


if __name__ == "__main__":
    ns = parser().parse_args()
    {"create": create, "decide": decide, "ipxe": ipxe_command, "memtest": memtest_command,
     "ipxe-stamp": ipxe_stamp}[ns.command](ns)
