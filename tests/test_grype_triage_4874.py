"""#4874 (v0.105.1: 90 Critical, 872 High): the grype report groups the Critical/High findings that
have a fix by package and says where grype found them, so the triage is a table and not 233 CVE rows.

The shapes are the ones in the v0.93.0 scan (lab/iso-scan-1113): curl as a `binary` under /live-initrd,
anyio as `python` from server/requirements.txt, a `linux-kernel`, and a real `deb`.
"""

import json
import subprocess
import sys
from pathlib import Path

REPORT = Path(__file__).resolve().parent.parent / "tools" / "iso" / "grype_report.py"


def _m(sev, vid, name, ver, typ, path, fixed=("9.9",)):
    art = {"name": name, "version": ver, "type": typ}
    if path is not None:
        art["locations"] = [{"path": path}]
    return {"vulnerability": {"id": vid, "severity": sev, "fix": {"versions": list(fixed), "state": "fixed" if fixed else "not-fixed"}},
            "artifact": art}


def _run(tmp_path, matches):
    p = tmp_path / "g.json"
    p.write_text(json.dumps({"matches": matches, "descriptor": {"db": {"built": "2026-12-07"}}}))
    return subprocess.run([sys.executable, "-I", str(REPORT), str(p)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=60)


def _row(out, name):
    rows = [ln for ln in out.splitlines() if ln.startswith("| ") and f"| {name} |" in ln and ln.count("|") == 6]
    assert len(rows) == 1, (name, out)
    return [c.strip() for c in rows[0].strip("|").split("|")]


def test_each_finding_is_classed_by_where_grype_found_it(tmp_path):
    run = _run(tmp_path, [
        _m("Critical", "CVE-1", "curl", "8.14.1", "binary", "/live-initrd/usr/bin/curl"),
        _m("Critical", "CVE-2", "curl", "8.14.1", "binary", "/live-initrd/usr/bin/curl"),
        _m("High", "CVE-3", "curl", "8.14.1", "binary", "/live-initrd/usr/bin/curl"),
        _m("Critical", "GHSA-1", "anyio", "4.8.0", "python", "/iso/imagesrv-src/server/requirements.txt"),
        _m("High", "CVE-4", "linux-kernel", "6.12.116", "linux-kernel", "/iso/live/vmlinuz"),
        _m("High", "CVE-5", "libxml2", "2.12.7", "deb", "/iso/pool/main/libx/libxml2.deb"),
        _m("High", "CVE-6", "mystery", "1", "UnknownPackage", None),
    ])
    assert run.returncode == 0, run.stdout
    assert _row(run.stdout, "curl") == ["initrd-binary", "curl", "8.14.1", "2", "1"]
    assert _row(run.stdout, "anyio") == ["pin", "anyio", "4.8.0", "1", "0"]
    assert _row(run.stdout, "linux-kernel")[0] == "kernel-cpe"
    assert _row(run.stdout, "libxml2") == ["deb", "libxml2", "2.12.7", "0", "1"]
    # no location in the JSON = "unclassified", never claimed as unreachable or misidentified
    assert _row(run.stdout, "mystery")[0] == "unclassified"
    assert "**initrd-binary** (3 findings)" in run.stdout


def test_packages_without_a_fix_or_below_high_are_not_in_the_package_table(tmp_path):
    run = _run(tmp_path, [
        _m("Critical", "CVE-1", "zlib", "1", "deb", "/p", fixed=()),
        _m("Low", "CVE-2", "bash", "5", "deb", "/p"),
    ])
    assert run.returncode == 0, run.stdout
    assert "By package" not in run.stdout
    assert "Critical and High with a fixed version: 0" in run.stdout
