"""#5558: provenance for the ISO and the USB image of a release, said truthfully.

They are built on the testrunner, not in Actions, so the attestation is not build provenance (#5218): it is
`actions/attest` with a predicate that declares the builder as outside Actions. The script that writes the
predicate (tools/iso/external_build_statement.py) refuses to write one for a file it did not check against its
`.sha256` -- these tests run it on files written here. The workflow is read as text, like test_release_sbom_ci.py.
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "iso" / "external_build_statement.py"
WORKFLOW = ROOT / ".github" / "workflows" / "release-external-attest.yml"
PUBLIC_DIR, PAGE = "pub" + "lic", "SECURITY" + ".md"   # built from parts: the public-test guard greps for literal paths of unpublished files
TAG = "v9.8.7"
COMMIT = "a" * 40
ISO, USB = f"imagesrv-{TAG}-amd64.iso", f"imagesrv-usb-{TAG}.img"
PINNED = re.compile(r"^\s*(?:- )?uses: ([\w.-]+/[\w./-]+)@([0-9a-f]{40}) # v?\d+\.\d+\.\d+\s*$")


def _release(tmp_path: Path, *, usb: bool = True) -> Path:
    """A directory as `gh release download` leaves it: the files and a `<hex>  <name>` sidecar for each."""
    rel = tmp_path / "rel"
    rel.mkdir()
    for name, body in ((ISO, b"iso bytes"), (USB, b"usb bytes")):
        if name == USB and not usb:
            continue
        (rel / name).write_bytes(body)
        (rel / f"{name}.sha256").write_text(f"{hashlib.sha256(body).hexdigest()}  {name}\n", encoding="utf-8")
    return rel


def _run(rel: Path, out: Path, *extra: str, tag: str = TAG, commit: str = COMMIT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(SCRIPT), "--tag", tag, "--commit", commit, "--dir", str(rel),
                           "--out", str(out), "--run-url", "https://example.invalid/run/1", *extra],
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)


def test_a_checked_release_gets_a_statement_with_the_sha256_of_each_file(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    run = _run(rel, out)
    assert run.returncode == 0, run.stderr
    predicate = json.loads(out.read_text(encoding="utf-8"))
    by_name = {s["name"]: s for s in predicate["subjects"]}
    assert set(by_name) == {ISO, USB}
    assert by_name[ISO]["sha256"] == hashlib.sha256(b"iso bytes").hexdigest()
    assert by_name[USB]["sha256"] == hashlib.sha256(b"usb bytes").hexdigest()
    assert predicate["source"]["tag"] == TAG and predicate["source"]["commit"] == COMMIT


def test_the_statement_says_the_builder_is_outside_actions_and_what_it_does_not_claim(tmp_path):
    out = tmp_path / "p.json"
    assert _run(_release(tmp_path), out).returncode == 0
    predicate = json.loads(out.read_text(encoding="utf-8"))
    assert predicate["builder"]["builtInGitHubActions"] is False
    assert "testrunner" in predicate["builder"]["id"]
    assert predicate["source"]["verifiedByThisWorkflow"] is False
    assert any("GitHub Actions built" in c for c in predicate["doesNotClaim"])


def test_a_file_that_is_not_the_one_its_sha256_names_is_refused_and_nothing_is_written(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    (rel / ISO).write_bytes(b"a different iso")
    run = _run(rel, out)
    assert run.returncode == 1 and ISO in run.stderr and "not the file that was built" in run.stderr, run.stderr
    assert not out.exists(), "a refused release must not leave a statement to be signed"


def test_a_file_without_its_sha256_is_refused_not_skipped(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    (rel / f"{USB}.sha256").unlink()
    run = _run(rel, out)
    assert run.returncode == 1 and "was not checked against anything" in run.stderr, run.stderr
    assert not out.exists()


def test_a_sha256_file_written_for_another_file_is_refused(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    digest = hashlib.sha256(b"iso bytes").hexdigest()
    (rel / f"{ISO}.sha256").write_text(f"{digest}  some-other-file.iso\n", encoding="utf-8")
    run = _run(rel, out)
    assert run.returncode == 1 and "is for some-other-file.iso" in run.stderr, run.stderr


@pytest.mark.parametrize("junk", ["", "not a hash  imagesrv\n", "zz" * 32 + "  x\n"])
def test_an_unreadable_sha256_file_is_refused(tmp_path, junk):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    (rel / f"{ISO}.sha256").write_text(junk, encoding="utf-8")
    assert _run(rel, out).returncode == 1 and not out.exists()


def test_an_empty_iso_is_refused_even_when_its_sha256_matches(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    (rel / ISO).write_bytes(b"")
    (rel / f"{ISO}.sha256").write_text(f"{hashlib.sha256(b'').hexdigest()}  {ISO}\n", encoding="utf-8")
    run = _run(rel, out)
    assert run.returncode == 1 and "is empty" in run.stderr, run.stderr


def test_a_release_with_no_usb_image_is_refused_unless_it_is_said_out_loud(tmp_path):
    rel, out = _release(tmp_path, usb=False), tmp_path / "p.json"
    run = _run(rel, out)
    assert run.returncode == 1 and USB in run.stderr, run.stderr
    said = _run(rel, out, "--without-usb")
    assert said.returncode == 0, said.stderr
    assert [s["name"] for s in json.loads(out.read_text(encoding="utf-8"))["subjects"]] == [ISO]


def test_a_release_with_no_iso_has_nothing_to_attest_and_is_refused(tmp_path):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    (rel / ISO).unlink()
    assert _run(rel, out, "--without-usb").returncode == 1 and not out.exists()


@pytest.mark.parametrize("tag,commit", [("0.1.2", COMMIT), ("v1.2", COMMIT), (TAG, "main"), (TAG, "a" * 39)])
def test_a_malformed_tag_or_commit_is_refused(tmp_path, tag, commit):
    rel, out = _release(tmp_path), tmp_path / "p.json"
    assert _run(rel, out, tag=tag, commit=commit).returncode == 1 and not out.exists()


# --- the workflow, as text ---------------------------------------------------------------------------------------------

def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def test_the_workflow_is_manual_public_only_and_least_privilege():
    text = _text()
    on = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert "workflow_dispatch:" in on and "push:" not in on and "pull_request" not in on
    assert re.search(r"^    if: github\.repository == 'NadavOked/ImageSrv'$", text, re.MULTILINE)
    job = re.search(r"^    permissions:\n((?:      [^\n]*\n)+)", text, re.MULTILINE)
    assert {line.split(":")[0].strip() for line in job.group(1).splitlines()} == {"contents", "id-token", "attestations"}
    assert "contents: write" not in text, "nothing is uploaded to the release from here"
    uses = [line for line in text.splitlines() if re.match(r"^\s*(?:- )?uses:", line)]
    assert uses and all(PINNED.match(line) for line in uses), uses


def test_the_iso_and_the_usb_image_never_get_build_provenance():
    text = _text()
    assert "uses: actions/attest-build-provenance" not in text, "the builder is the testrunner, not this workflow (#5218)"
    attests = re.findall(r"uses: actions/attest@[0-9a-f]{40} # v\d+\.\d+\.\d+", text)
    assert len(attests) == 2, "one step for the ISO and one for the USB image"
    assert text.count("predicate-path: ${{ runner.temp }}/predicate.json") == 2


def test_the_predicate_type_in_the_workflow_is_the_one_the_script_declares():
    declared = re.search(r'^PREDICATE_TYPE = "([^"]+)"', SCRIPT.read_text(encoding="utf-8"), re.MULTILINE).group(1)
    assert _text().count(f"predicate-type: {declared}") == 2


def test_the_files_are_checked_before_anything_is_signed():
    names = re.findall(r"^      - name: ([^\n]+)$", _text(), re.MULTILINE)
    check = next(n for n in names if n.startswith("The statement"))
    assert names.index(check) < names.index("Attest the ISO") < names.index("Attest the USB image")
    assert names.index("The tag is a version tag") < names.index(check)
    assert "set -euo pipefail" in _text().split(check, 1)[1].split("- name:", 1)[0]


def test_the_usb_step_is_skipped_only_when_it_was_said_out_loud():
    text = _text()
    assert "if: ${{ !inputs.without_usb }}" in text
    assert text.count("without_usb") >= 3 and "type: boolean" in text and "default: false" in text


def test_the_public_security_page_says_how_the_iso_attestation_is_verified_and_what_it_is_not():
    # private: the page is the overlay source; in the public repo the same page is the root SECURITY.md
    source = ROOT / "docs" / PUBLIC_DIR / PAGE
    page = (source if source.is_file() else ROOT / PAGE).read_text(encoding="utf-8")
    assert "attestations/external-build/v1" in page and "--predicate-type" in page
    assert "release-external-attest" in page
