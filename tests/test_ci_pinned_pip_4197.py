"""#4197: no `pip install` in a workflow without hashes (OpenSSF Scorecard, Pinned-Dependencies 4).

The Actions were already pinned to a sha (58 of 58 at 91bafe4). What kept the score down were `pip install`
lines that resolve whatever PyPI serves that day. Now every workflow installs from a file that
`.github/ci-requirements/compile.sh` built with `pip-compile --generate-hashes`, with
`pip install --require-hashes -r`, and `pip` itself comes from `ci-pip.txt`, not from `--upgrade`.

What this file keeps:
1. no workflow line installs from PyPI without hashes, except the two tools listed in `UNHASHED` (and why);
2. every file a workflow names exists, and every requirement in it has at least one sha256;
3. the lock agrees with its input: every `==` pin in a `ci-*.in` (and in `server/requirements.txt`, which they
   include) is the version the `.txt` locks. A bumped server pin without a recompile is red here, not on the runner.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
LOCKS = REPO / ".github" / "ci-requirements"

#: still installed by version only (no hash file yet). New entries here are a decision, with the reason.
UNHASHED = {
    ("lint.yml", 'pip install "ruff==${RUFF_VERSION}"'): "ruff: a single wheel per platform, to move to a hashed file next (#4197)",
    ("semgrep.yml", 'python -m pip install --quiet "semgrep==${SEMGREP_VERSION}"'):
        "semgrep: a large tree with platform wheels, to move to a hashed file next (#4197)",
}
INSTALL = re.compile(r"\bpip install\b")
HASHED = re.compile(r"pip install --require-hashes -r (\.github/ci-requirements/ci-[a-z]+\.txt)\s*$")
HASH = re.compile(r"--hash=sha256:[0-9a-f]{64}\b")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _install_lines():
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        for n, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
            if INSTALL.search(line) and not line.lstrip().startswith("#"):
                yield wf.name, n, line.strip().removeprefix("- run: ")


def _requirements(path: Path) -> dict[str, str | None]:
    """name -> pinned version (None when the file does not pin it), following `-r`."""
    out: dict[str, str | None] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-r "):
            out.update(_requirements((path.parent / line[3:].strip()).resolve()))
            continue
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:==\s*([^\s;\\]+))?", line)
        assert m, f"{path.name}: cannot read {raw!r}"
        out[_norm(m[1])] = m[2]
    return out


def _locked(txt: Path) -> dict[str, str]:
    """name -> version of every requirement in a pip-compile file; each must carry a sha256."""
    text = txt.read_text(encoding="utf-8").replace("\\\n", " ")
    locked: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)(?:\s*;[^-]*)?\s+(--hash=.*)$", line)
        assert m, f"{txt.name}: a requirement without a hash, or a line that is not one: {raw[:80]!r}"
        assert HASH.search(m[3]), f"{txt.name}: {m[1]} has no sha256"
        locked[_norm(m[1])] = m[2]
    return locked


def test_no_workflow_installs_from_pypi_without_hashes():
    bad = []
    for wf, n, line in _install_lines():
        if HASHED.search(line) or (wf, line) in UNHASHED:
            continue
        bad.append(f"{wf}:{n}: {line}")
    assert not bad, "pip install without --require-hashes -r .github/ci-requirements/*.txt:\n" + "\n".join(bad)


def test_pip_itself_is_never_upgraded_to_whatever_is_latest():
    bad = [f"{wf}:{n}" for wf, n, line in _install_lines() if "--upgrade pip" in line]
    assert not bad, f"`pip install --upgrade pip` is unpinned, use ci-pip.txt: {bad}"


def test_every_file_a_workflow_installs_from_exists_and_every_requirement_has_a_hash():
    names = {m[1] for _wf, _n, line in _install_lines() if (m := HASHED.search(line))}
    assert {"ci-pip", "ci-tests"} <= {Path(n).stem for n in names}, names
    for rel in sorted(names):
        path = REPO / rel
        assert path.is_file(), f"{rel} is named by a workflow and does not exist"
        assert _locked(path), f"{rel}: no requirements"


def test_the_lock_agrees_with_its_input_files():
    seen = 0
    for src in sorted(LOCKS.glob("ci-*.in")):
        locked = _locked(src.with_suffix(".txt"))
        for name, version in _requirements(src).items():
            assert name in locked, f"{src.name}: {name} is not locked in {src.stem}.txt (run compile.sh)"
            if version is not None:
                assert locked[name] == version, (
                    f"{src.stem}.txt locks {name}=={locked[name]}, but the input says =={version} (run compile.sh)")
                seen += 1
    assert seen >= 20, f"only {seen} pins compared -- the input files did not parse"
