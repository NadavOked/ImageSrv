#!/usr/bin/env python3
"""external_build_statement.py -- the predicate of the attestation on a release's ISO and USB image (#5558).

    python3 -I tools/iso/external_build_statement.py --tag vX.Y.Z --commit SHA --dir DIR --out predicate.json
        [--run-url URL] [--without-usb]

Why not build provenance: the ISO and the USB image are built on a private machine (the testrunner), not in GitHub
Actions. `actions/attest-build-provenance` would name the workflow as their builder, which is false (#5218).
This writes a statement that is true instead: these files, with these sha256, were attached to the release of this tag,
the workflow checked each against its `.sha256` before attesting, and the builder is declared as outside Actions.
`.github/workflows/release-external-attest.yml` hands the file to `actions/attest` with a custom predicate type, so the
signature (Sigstore, GitHub's own attestation store) is on the sha256 at publish time and says honestly who built it.

What it does NOT claim, and says so inside the predicate: that Actions built the files, that the build can be
reproduced, or that the tag's source was verified to be what went into them (the tag and commit are the builder's
declaration; the ISO's own version string is the only link, and it is checked by the install test, not here).

Principle 5: a file that is missing, empty, unreadable or without a matching `.sha256` is a refusal, never "nothing to
attest". Exit: 0 written · 1 refused (named) · 2 could not read.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

PREDICATE_TYPE = "https://github.com/NadavOked/ImageSrv/attestations/external-build/v1"
BUILDER = "imagesrv testrunner (a private machine; not GitHub Actions)"
TAG = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def expected_names(tag: str, with_usb: bool) -> list[str]:
    names = [f"imagesrv-{tag}-amd64.iso"]
    if with_usb:
        names.append(f"imagesrv-usb-{tag}.img")
    return names


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Refused(Exception):
    pass


def check_asset(directory: Path, name: str) -> dict:
    """One asset: it exists, it is not empty, and its `.sha256` (`<hex>  <name>`) equals what is computed now."""
    asset, side = directory / name, directory / f"{name}.sha256"
    if not asset.is_file():
        raise Refused(f"{name} is not in {directory}: the release has no such file, nothing to attest")
    if asset.stat().st_size == 0:
        raise Refused(f"{name} is empty")
    if not side.is_file():
        raise Refused(f"{name}.sha256 is missing: without it the file was not checked against anything")
    fields = side.read_text(encoding="utf-8", errors="replace").split()
    if not fields or not HEX64.match(fields[0].lower()):
        raise Refused(f"{name}.sha256 does not start with a sha256")
    if len(fields) > 1 and Path(fields[1].lstrip("*")).name != name:
        raise Refused(f"{name}.sha256 is for {fields[1]}, not for {name}")
    actual = sha256_of(asset)
    if actual != fields[0].lower():
        raise Refused(f"{name} is {actual[:12]}..., its .sha256 says {fields[0][:12]}...: not the file that was built")
    return {"name": name, "sha256": actual, "bytes": asset.stat().st_size}


def statement(tag: str, commit: str, subjects: list[dict], run_url: str) -> dict:
    return {
        "builder": {"id": BUILDER, "builtInGitHubActions": False},
        "source": {"repository": "NadavOked/ImageSrv", "tag": tag, "commit": commit,
                   "declaredByBuilder": True, "verifiedByThisWorkflow": False},
        "subjects": subjects,
        "checks": ["each file's sha256 equals its .sha256 file in the release, at attestation time"],
        "attestedBy": run_url or "",
        "doesNotClaim": ["that GitHub Actions built these files", "that the build is reproducible",
                         "that the tag's source is what went into the files"],
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--dir", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--run-url", default="")
    parser.add_argument("--without-usb", action="store_true", help="a release that carries no USB image, said out loud")
    args = parser.parse_args(argv)
    if not TAG.match(args.tag):
        print(f"external-build-statement: '{args.tag}' is not vX.Y.Z", file=sys.stderr)
        return 1
    if not COMMIT.match(args.commit):
        print(f"external-build-statement: '{args.commit}' is not a 40-hex commit", file=sys.stderr)
        return 1
    try:
        subjects = [check_asset(args.dir, n) for n in expected_names(args.tag, not args.without_usb)]
    except Refused as exc:
        print(f"external-build-statement: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"external-build-statement: could not read: {exc}", file=sys.stderr)
        return 2
    args.out.write_text(json.dumps(statement(args.tag, args.commit, subjects, args.run_url), indent=2) + "\n",
                        encoding="utf-8")
    for s in subjects:
        print(f"external-build-statement: {s['name']} sha256 {s['sha256'][:12]}... ({s['bytes']} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
