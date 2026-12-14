#!/usr/bin/env python3
"""Build and sign one UKI (kernel + initrd + cmdline as a single PE image) for the distribution network (#2442).

Slice 1 of #2442 (Nadav 23/11: UKI for the distribution network goes into v1): the BUILD and its proof, nothing on the
boot path yet. Secure Boot checks the signature of a UKI as a whole, so the initrd and the cmdline -- which it never
checks as separate files (docs/architecture/security-model.md, "שרשרת האתחול") -- ride inside the signed image.

- The cmdline is baked in, so it carries only what boot/grub_menu.py `_kernel_cmdline` may carry: where the server is,
  the mode, kernel parameters. Never role, task, session, image (principle 2). One UKI per server and per mode.
- The private key is read from where the operator keeps it. A key inside this repository is refused.
- `ukify` builds and signs; `sbverify` then checks the result against the certificate. An output that was not
  verified positively does not stay: a missing file, a non-zero exit or a failed verify all end in "no UKI".
- `<output>.json` records the sha256 of every input, of the image and of the certificate -- never the key.
- `--ca-initrd` (#4635) puts the server's `ca.img` (#2966) in as a second initrd, exactly as GRUB loads it beside the
  initrd on the kernel path, and records `ca_sha256`. The server offers a UKI only when that record names the `ca.img`
  it serves now (`boot/uki.py`), so a machine booted from the UKI trusts the same anchor as one booted from the kernel.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
#: The keys `agent/` reads from the kernel line plus the kernel's own parameters (`_kernel_cmdline`, #2491).
ALLOWED_KEYS = frozenset({"ip", "imagesrv.server", "imagesrv.mode", "imagesrv.monitor", "console", "quiet",
                          "loglevel", "thermal.psv"})
MODES = frozenset({"recovery", "installer", "usbclone"})
_SAFE = re.compile(r"[A-Za-z0-9._:/=,+@-]+")


class Refused(Exception):
    """An input that must not be built from; the message says why."""


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check_cmdline(cmdline: str) -> str:
    """The cmdline as it will be baked in, or `Refused`. Anything outside `ALLOWED_KEYS` is task detail or an unknown knob."""
    words = cmdline.split()
    if not words:
        raise Refused("the cmdline is empty")
    for word in words:
        if not _SAFE.fullmatch(word):
            raise Refused(f"cmdline word {word[:40]!r} has characters outside ASCII letters, digits and ._:/=,+@-")
        key, _, value = word.partition("=")
        if key not in ALLOWED_KEYS:
            raise Refused(f"cmdline key {key!r} is not one the agent reads from the kernel line (principle 2)")
        if key == "imagesrv.mode" and value not in MODES:
            raise Refused(f"imagesrv.mode={value!r}: not one of {', '.join(sorted(MODES))}")
        if key == "imagesrv.server" and not value.startswith("https://"):
            raise Refused("imagesrv.server must be an https:// address (#3580)")
    if not any(w.startswith("imagesrv.server=") for w in words):
        raise Refused("the cmdline has no imagesrv.server: a UKI that does not know its server boots to nothing")
    return " ".join(words)


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=False)


def build(*, kernel: Path, initrd: Path, cmdline: str, key: Path, cert: Path, output: Path,
          ukify: str = "ukify", sbverify: str = "sbverify", stub: Path | None = None,
          ca_initrd: Path | None = None) -> dict:
    cmdline = check_cmdline(cmdline)
    inputs = [("kernel", kernel), ("initrd", initrd), ("key", key), ("cert", cert)]
    if ca_initrd is not None:
        inputs.append(("ca-initrd", ca_initrd))
    for label, path in inputs:
        if not path.is_file() or path.stat().st_size == 0:
            raise Refused(f"{label} {path} is missing or empty")
    try:
        key.resolve().relative_to(REPO)
    except ValueError:
        pass
    else:
        raise Refused(f"the private key {key} is inside the repository: keys never go there")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".new")
    tmp.unlink(missing_ok=True)
    argv = [*shlex.split(ukify), "build", f"--linux={kernel}", f"--initrd={initrd}",
            *([f"--initrd={ca_initrd}"] if ca_initrd is not None else []), f"--cmdline={cmdline}",
            f"--secureboot-private-key={key}", f"--secureboot-certificate={cert}", f"--output={tmp}"]
    if stub is not None:
        argv.append(f"--stub={stub}")
    try:
        built = _run(argv)
        if built.returncode != 0:
            raise Refused(f"{ukify} exited {built.returncode}: {built.stderr.strip()[:300]}")
        if not tmp.is_file() or tmp.stat().st_size == 0:
            raise Refused(f"{ukify} exited 0 but wrote no image: that is not a build")
        checked = _run([*shlex.split(sbverify), "--cert", str(cert), str(tmp)])
        if checked.returncode != 0:
            raise Refused(f"{sbverify} exited {checked.returncode}: the image is not signed by this certificate: "
                          f"{checked.stderr.strip()[:300]}")
    except (Refused, OSError):
        tmp.unlink(missing_ok=True)
        raise
    record = {"cmdline": cmdline, "kernel_sha256": sha(kernel), "initrd_sha256": sha(initrd),
              "cert_sha256": sha(cert), "uki_sha256": sha(tmp), "verified_with": "sbverify --cert"}
    if ca_initrd is not None:
        record["ca_sha256"] = sha(ca_initrd)
    os.replace(tmp, output)
    meta = output.with_name(output.name + ".json")
    meta.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return record


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--kernel", required=True, type=Path)
    p.add_argument("--initrd", required=True, type=Path)
    p.add_argument("--cmdline", required=True)
    p.add_argument("--key", required=True, type=Path, help="private key PEM, kept outside the repository")
    p.add_argument("--cert", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    p.add_argument("--stub", type=Path)
    p.add_argument("--ca-initrd", type=Path, help="the server's ca.img, as the second initrd (#4635)")
    p.add_argument("--ukify", default="ukify")
    p.add_argument("--sbverify", default="sbverify")
    a = p.parse_args(argv)
    try:
        record = build(kernel=a.kernel, initrd=a.initrd, cmdline=a.cmdline, key=a.key, cert=a.cert,
                       output=a.output, ukify=a.ukify, sbverify=a.sbverify, stub=a.stub,
                       ca_initrd=a.ca_initrd)
    except (Refused, OSError) as exc:
        print(f"uki-build: refused: {exc}", file=sys.stderr)
        return 1
    print(f"uki-build: {a.output} sha256={record['uki_sha256']} verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
