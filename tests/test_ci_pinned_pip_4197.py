"""#4197: no `pip install` in a workflow without hashes (OpenSSF Scorecard, Pinned-Dependencies 4).

The Actions were already pinned to a sha (58 of 58 at 91bafe4). What kept the score down were `pip install`
lines that resolve whatever PyPI serves that day. Now every workflow installs from a file that
`.github/ci-requirements/compile.sh` built with `pip-compile --generate-hashes`, with
`pip install --require-hashes -r`, and `pip` itself comes from `ci-pip.txt`, not from `--upgrade`.

What this file keeps:
1. no workflow line installs from PyPI without hashes, except what `UNHASHED` lists (and why; empty now);
2. every file a workflow names exists, and every requirement in it has at least one sha256;
3. the lock agrees with its input: every `==` pin in a `ci-*.in` (and in `server/requirements.txt`, which they
   include) is the version the `.txt` locks. A bumped server pin without a recompile is red here, not on the runner.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
LOCKS = REPO / ".github" / "ci-requirements"

#: still installed by version only (no hash file yet). New entries here are a decision, with the reason.
#: Empty since the second slice: ruff and semgrep have `ci-ruff.txt` and `ci-semgrep.txt` (compiled on Python 3.13, the
#: version their jobs run).
UNHASHED: dict[tuple[str, str], str] = {}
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


def test_the_version_a_workflow_names_is_the_version_its_lock_pins():
    """`RUFF_VERSION` and `SEMGREP_VERSION` stay in the workflows (the summary and the log read them); the install is
    the lock, so the two must say the same: a bump of one alone is red here, not a run that installs the other."""
    for wf, var, lock in (("lint.yml", "RUFF_VERSION", "ci-ruff"), ("semgrep.yml", "SEMGREP_VERSION", "ci-semgrep")):
        named = re.search(rf'^\s*{var}:\s*"([^"]+)"', (WORKFLOWS / wf).read_text(encoding="utf-8"), re.M)
        assert named, f"{wf}: {var} not found"
        pinned = _requirements(LOCKS / f"{lock}.in")[lock.removeprefix("ci-")]
        assert named[1] == pinned == _locked(LOCKS / f"{lock}.txt")[lock.removeprefix("ci-")], (wf, named[1], pinned)


# --- npm: the one `npm install typescript@$v` of the tsc pin was Scorecard alert 1321 ("npmCommand not pinned by hash") --

TSC_DIR = REPO / ".github" / "typecheck" / "tsc"
NPM = re.compile(r"\bnpm (install|i|add|exec|x)\b|\bnpx\b")
INTEGRITY = re.compile(r"^sha512-[A-Za-z0-9+/]{86}==$")


def _tsc_version() -> str:
    m = re.search(r'^TSC_VERSION = "(.*)"$', (REPO / ".github" / "typecheck" / "ts_gate.py").read_text(encoding="utf-8"), re.M)
    assert m, "ts_gate.py has no TSC_VERSION line"
    return m[1]


def test_no_workflow_runs_an_npm_command_that_names_a_package_instead_of_a_lock():
    bad = []
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        for n, line in enumerate(wf.read_text(encoding="utf-8").splitlines(), 1):
            if NPM.search(line) and not line.lstrip().startswith("#"):
                bad.append(f"{wf.name}:{n}: {line.strip()}")
    assert not bad, "npm install/exec/npx in a workflow (use `npm ci` from a package-lock.json):\n" + "\n".join(bad)


def test_the_tsc_lock_pins_the_version_the_gate_is_for_with_an_integrity_hash():
    """One source for the version (`TSC_VERSION` in ts_gate.py); the package.json and the lock must say the same, or the
    step installs a tsc the baseline is not for, and the console type gate says CANNOT VERIFY on the public runner."""
    want = _tsc_version()
    manifest = json.loads((TSC_DIR / "package.json").read_text(encoding="utf-8"))
    assert manifest["dependencies"] == {"typescript": want}, manifest
    lock = json.loads((TSC_DIR / "package-lock.json").read_text(encoding="utf-8"))
    pkgs = lock["packages"]
    assert set(pkgs) == {"", "node_modules/typescript"}, f"the lock holds more than tsc: {sorted(pkgs)}"
    ts = pkgs["node_modules/typescript"]
    assert ts["version"] == want, (ts["version"], want)
    assert INTEGRITY.match(ts["integrity"]), f"typescript has no sha512 integrity in the lock: {ts.get('integrity')!r}"
    assert ts["resolved"].startswith("https://registry.npmjs.org/typescript/-/typescript-"), ts["resolved"]
