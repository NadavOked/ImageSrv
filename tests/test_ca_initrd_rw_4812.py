"""#4812: ``--ca-initrd`` writes ``ca.img`` under ``/srv/imagesrv/boot``, so the server's unit must let it.

``imagesrv-server.service`` runs under ``ProtectSystem=strict``: a path outside ``ReadWritePaths`` is read-only, and
the write fails with "Read-only file system" -- on an installed server only, never in a test. The unit listed the
images directory and ``/srv/tftp`` but not the boot directory, so on LabRoot ``ca.img`` could never be written
(``sync`` answered ``failed: ...`` and, for a stale file, could not remove it either).

The test does not grep for the path. It *runs* the code that writes (``ca_initrd.write`` and the removal in ``sync``)
under a recorder, takes every path they touch, moves it from the temporary boot directory to the real default of
``--boot-dir`` (read from the parser, not typed here), and asks the unit's ``ReadWritePaths`` whether each is covered.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from server import cli_args
from server.agent import ca_initrd, tls

REPO = Path(__file__).resolve().parents[1]
UNIT = REPO / "deploy" / "imagesrv-server.service"


def _unit_lines() -> list[str]:
    return UNIT.read_text(encoding="utf-8").splitlines()


def unit_rw() -> list[str]:
    line = next(l for l in _unit_lines() if l.startswith("ReadWritePaths="))
    return [p.lstrip("-") for p in line.split("=", 1)[1].split()]


def covered(path: str) -> bool:
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in unit_rw())


def default_boot_dir() -> str:
    return cli_args.build_parser().get_default("boot_dir")


@pytest.fixture
def touched(tmp_path, monkeypatch):
    """Every path ``ca_initrd`` writes, replaces or removes, as it would be under the default boot directory."""
    boot = tmp_path / "boot"
    boot.mkdir()
    seen: list[str] = []
    real_replace, real_write, real_unlink = os.replace, Path.write_bytes, Path.unlink

    def note(*paths) -> None:
        """Only what lands in the boot directory (the CA's own files under the data dir are not under test)."""
        for p in paths:
            if Path(p).parent == boot:
                seen.append((Path(default_boot_dir()) / Path(p).name).as_posix())

    monkeypatch.setattr(ca_initrd.os, "replace", lambda a, b: (note(a, b), real_replace(a, b))[1])
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: (note(self), real_write(self, data))[1])
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (note(self), real_unlink(self, *a, **k))[1])
    return boot, seen


def test_the_unit_does_not_move_the_boot_dir_away_from_the_default():
    """The check below reads the default of ``--boot-dir``; an ``ExecStart`` that passes another would make it moot."""
    text = "\n".join(l for l in _unit_lines() if not l.lstrip().startswith("#"))
    assert "--boot-dir" not in text, "the unit passes --boot-dir itself: the default no longer says where ca.img goes"
    assert default_boot_dir() == "/srv/imagesrv/boot"


def test_every_path_the_ca_img_writer_touches_is_writable_under_the_unit(touched, tmp_path):
    boot, seen = touched
    ca_pem = tls.ensure_ca(tmp_path / "data")[0]
    ca_initrd.write(boot, ca_pem)                                         # the temp file and the replace
    other = tls.ensure_ca(tmp_path / "other")[0]
    ca_initrd.sync(boot, other, publish=False)                            # a stale file is removed
    assert seen, "the recorder saw no write: the test would pass on anything"
    assert any(p.endswith("/ca.img") for p in seen) and any(".ca.img.tmp" in p for p in seen)
    missing = sorted({p for p in seen if not covered(p)})
    assert not missing, f"read-only under ProtectSystem=strict (not in ReadWritePaths): {missing}"


def test_the_boot_dir_entry_is_optional_and_does_not_open_more_than_the_boot_dir():
    """``-`` so a server whose boot directory does not exist yet still starts; and not ``/srv`` or ``/srv/imagesrv``."""
    line = next(l for l in _unit_lines() if l.startswith("ReadWritePaths="))
    assert "-/srv/imagesrv/boot" in line.split()
    assert "/srv/imagesrv" not in unit_rw() and "/srv" not in unit_rw()
    assert not covered("/srv/imagesrv/other")


def test_a_failed_write_is_said_with_the_reason_and_never_raises(tmp_path, monkeypatch):
    """Principle 5: a read-only boot dir is a line saying so (the journal), not silence and not ``current``."""
    ca_pem = tls.ensure_ca(tmp_path / "data")[0]
    boot = tmp_path / "boot"
    boot.mkdir()

    def refuse(self, data):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(Path, "write_bytes", refuse)
    line = ca_initrd.startup(tmp_path / "data", boot, publish=True)
    assert line.startswith("ca.img (publish): was missing, failed:") and "Read-only file system" in line
    assert not (boot / "ca.img").exists()
