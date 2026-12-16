#!/usr/bin/env python3
"""#2949 -- the source of every GPL/LGPL package on the ISO, to attach to the Release.

THIRD_PARTY_NOTICES.md (section 3, Nadav 11/11) says the corresponding source is attached
to the same Release as the ISO. This is the step that makes it true: it reads
`imagesrv-iso.json` (`pool_debs`), keeps the packages whose own `copyright` file mentions
the GPL or LGPL -- and the packages whose copyright it could not read, because unknown is
not "not GPL" (principle 5) -- maps each to its Debian source package and version, and
downloads them with `apt-get source --download-only` into one directory. A version that has left the
Debian archive is fetched, the same version, from snapshot.debian.org at the manifest's `pool_date`
(#4977); `SOURCES.txt` says per line which of the two it came from.

    gpl-sources.py --manifest imagesrv-iso.json --tree ISO_TREE --out DIR [--plan-only]

It runs on Debian 13 with deb-src lines and network (a release builder), not on a dev
workstation. Exit 0 only when every planned source package has its `.dsc` and every
downloaded file is non-empty; the list in `SOURCES.txt` is checked against the plan.
The 2 GB per-asset limit of GitHub is measured by the first real run (printed total).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

GPL = re.compile(r"\b(?:L?GPL|General Public License)\b", re.I)
BINNMU = re.compile(r"\+b\d+$")
POOL_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
SNAPSHOT = "http://snapshot.debian.org/archive/{archive}/{stamp}/"
# (archive, suite, the word in SOURCES.txt): a security update lives only under debian-security (#4977, measured 14/12)
SNAPSHOT_ARCHIVES = (("debian", "trixie", "snapshot"), ("debian-security", "trixie-security", "snapshot-security"))


def source_of(package: str, version: str, source_field: str) -> tuple[str, str]:
    """`Source: name (version)` when the binary was built from another name/version."""
    if not source_field:
        return package, BINNMU.sub("", version)
    match = re.fullmatch(r"(\S+)(?:\s+\(([^)]+)\))?", source_field.strip())
    if not match:
        raise ValueError(f"unreadable Source field {source_field!r} for {package}")
    return match.group(1), match.group(2) or BINNMU.sub("", version)


def read_deb(path: Path, package: str) -> tuple[str, str | None]:
    """(Source field, copyright text or None when it could not be read)."""
    source = subprocess.run(["dpkg-deb", "-f", str(path), "Source"], capture_output=True, text=True, check=True).stdout.strip()
    proc = subprocess.Popen(["dpkg-deb", "--fsys-tarfile", str(path)], stdout=subprocess.PIPE)
    text = None
    try:
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tar:
            for member in tar:
                if member.name.lstrip("./") == f"usr/share/doc/{package}/copyright" and member.isfile():
                    text = tar.extractfile(member).read().decode("utf-8", "replace")
                    break
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()
    return source, text


def plan(manifest: dict, reader) -> dict:
    """{(source, version): [binary packages]} plus the packages whose copyright was not read."""
    wanted: dict[tuple[str, str], list[str]] = {}
    unread: list[str] = []
    for deb in manifest["pool_debs"]:
        source_field, copyright_text = reader(deb)
        if copyright_text is None:
            unread.append(deb["package"])
        elif not GPL.search(copyright_text):
            continue
        wanted.setdefault(source_of(deb["package"], deb["version"], source_field), []).append(deb["package"])
    return {"sources": wanted, "unread": sorted(unread)}


def snapshot_stamp(pool_date) -> str | None:
    """`2026-09-30` -> `20260930T235959Z` (snapshot serves the newest capture at or before it); None when unreadable."""
    match = POOL_DATE.fullmatch(str(pool_date or "").strip())
    return "".join(match.groups()) + "T235959Z" if match else None


def _snapshot(name: str, version: str, out: Path, stamp: str, run, state: dict, archive: str, suite: str) -> int:
    """#4977: the same `name=version` from one snapshot.debian.org archive, through a private apt state
    (one per archive; the host's apt is untouched).
    `--only-source`: `name` is a source name, so apt must not swap in the source of a binary with that name."""
    if archive not in state:
        tmp = tempfile.TemporaryDirectory(prefix="gpl-snapshot-")
        root = Path(tmp.name)
        (root / "lists" / "partial").mkdir(parents=True)
        (root / "none").mkdir()
        (root / "sources.list").write_text(f"deb-src {SNAPSHOT.format(archive=archive, stamp=stamp)} {suite} main\n", encoding="utf-8")
        opts = ["-o", f"Dir::Etc::sourcelist={root / 'sources.list'}", "-o", f"Dir::Etc::sourceparts={root / 'none'}",
                "-o", f"Dir::State::lists={root / 'lists'}", "-o", f"Dir::Cache={root / 'cache'}",
                "-o", "Acquire::Check-Valid-Until=false"]
        state[archive] = {"tmp": tmp, "opts": opts, "update": run(["apt-get", *opts, "update"], cwd=out).returncode}
    one = state[archive]
    if one["update"] != 0:
        return one["update"]
    return run(["apt-get", *one["opts"], "--only-source", "source", "--download-only", f"{name}={version}"], cwd=out).returncode


def fetch(sources, out: Path, run=subprocess.run, pool_date: str = "") -> dict:
    """{(name, version): "archive" | "snapshot" | "snapshot-security"}. A version missing from the Debian archive is
    tried, the same version, from snapshot.debian.org at `pool_date`: `archive/debian`, then `archive/debian-security`
    (a security update is only in the second). Missing from all is a failure that names them (principle 5).
    `--only-source` (#4875): `name` is already a *source* name from the Source field. Without it apt first
    looks for a *binary* called `name` and swaps in that binary's source -- on Debian 13 binary `fuse` comes
    from source `fuse3`, so `fuse=2.9.9-9` became "version 2.9.9-9 of fuse3" and failed."""
    out.mkdir(parents=True, exist_ok=True)
    origin: dict = {}
    state: dict = {}
    stamp = snapshot_stamp(pool_date)
    try:
        for (name, version) in sorted(sources):
            done = run(["apt-get", "--only-source", "source", "--download-only", f"{name}={version}"], cwd=out)
            if done.returncode == 0:
                origin[(name, version)] = "archive"
                continue
            if stamp is None:
                raise SystemExit(f"gpl-sources: apt-get source {name}={version} failed (rc {done.returncode}); "
                                 f"snapshot.debian.org not tried, pool_date {pool_date!r} is not YYYY-MM-DD")
            codes = []
            for archive, suite, label in SNAPSHOT_ARCHIVES:
                rc = _snapshot(name, version, out, stamp, run, state, archive, suite)
                if rc == 0:
                    origin[(name, version)] = label
                    break
                codes.append(f"{archive} rc {rc}")
            else:
                raise SystemExit(f"gpl-sources: {name}={version} is in neither the archive (rc {done.returncode}) "
                                 f"nor snapshot.debian.org at {stamp} ({', '.join(codes)})")
    finally:
        for one in state.values():
            one["tmp"].cleanup()
    return origin


def source_lines(sources: dict, origin: dict | None = None) -> list[str]:
    """One line per source package for SOURCES.txt; `origin` (after a download) adds where each one came from."""
    return [f"{name} {version}: {' '.join(sorted(bins))}" + (f" [source={origin[(name, version)]}]" if origin else "")
            for (name, version), bins in sorted(sources.items())]


def verify(sources, out: Path) -> list[str]:
    """What is wrong with the download: a source with no .dsc, or an empty file."""
    problems = []
    for (name, _version) in sorted(sources):
        if not list(out.glob(f"{name}_*.dsc")):
            problems.append(f"{name}: no .dsc in {out}")
    problems += [f"{p.name}: empty file" for p in out.iterdir() if p.is_file() and p.stat().st_size == 0]
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--tree", required=True, type=Path, help="the directory the manifest's pool_debs paths are relative to")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--plan-only", action="store_true")
    args = ap.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not manifest.get("pool_debs"):
        print("gpl-sources: pool_debs is empty -- nothing was checked", file=sys.stderr)
        return 2
    result = plan(manifest, lambda deb: read_deb(args.tree / deb["path"], deb["package"]))
    sources = result["sources"]
    lines = source_lines(sources)
    print(f"gpl-sources: {len(sources)} source packages for {sum(map(len, sources.values()))} binaries; "
          f"{len(result['unread'])} with an unreadable copyright (included)")
    if args.plan_only:
        print("\n".join(lines))
        return 0
    lines = source_lines(sources, fetch(sources, args.out, pool_date=manifest.get("pool_date", "")))
    problems = verify(sources, args.out)
    (args.out / "SOURCES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    total = sum(p.stat().st_size for p in args.out.iterdir() if p.is_file())
    print(f"gpl-sources: downloaded {total} bytes into {args.out}")
    for problem in problems:
        print(f"gpl-sources: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
