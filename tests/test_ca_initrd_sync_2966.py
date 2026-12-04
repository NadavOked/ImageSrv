"""#2966, second slice -- who writes ``ca.img`` and how a stale one is told.

The writer is the server at every start (``ca_initrd.startup``, called from ``server/main.py``): the first start is the
install, a replaced CA is the next start. A stale file is never left where GRUB serves it. What is pinned:
``check`` answers by comparing the bytes with a rebuild (``current`` only on equality; ``unreadable`` is not
``current``); ``sync`` in shadow writes nothing new but removes a stale file; with ``publish`` it writes atomically;
a failing write never raises and never leaves a stale file; and ``main.py`` really calls it, with the flag off by default.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from server.agent import ca_initrd, tls

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def ca_pem(tmp_path):
    return tls.ensure_ca(tmp_path / "data")[0]


@pytest.fixture
def other_ca(tmp_path):
    return tls.ensure_ca(tmp_path / "other")[0]


@pytest.fixture
def boot(tmp_path):
    d = tmp_path / "boot"
    d.mkdir()
    return d


def test_check_tells_the_four_states(boot, ca_pem, other_ca):
    assert ca_initrd.check(boot, ca_pem) == "missing"
    ca_initrd.write(boot, ca_pem)
    assert ca_initrd.check(boot, ca_pem) == "current"
    assert ca_initrd.check(boot, other_ca) == "stale"            # the CA was replaced
    (boot / "ca.img").unlink()
    (boot / "ca.img").mkdir()                                    # cannot be read as a file
    assert ca_initrd.check(boot, ca_pem) == "unreadable"         # "could not check" is not "current"


def test_a_truncated_file_is_stale_not_current(boot, ca_pem):
    ca_initrd.write(boot, ca_pem)
    blob = (boot / "ca.img").read_bytes()
    (boot / "ca.img").write_bytes(blob[:-3])
    assert ca_initrd.check(boot, ca_pem) == "stale"


def test_shadow_writes_nothing_when_the_file_is_missing(boot, ca_pem):
    assert ca_initrd.sync(boot, ca_pem, publish=False) == ("missing", "would write")
    assert list(boot.iterdir()) == []


def test_shadow_removes_a_stale_file_so_grub_never_serves_the_wrong_ca(boot, ca_pem, other_ca):
    ca_initrd.write(boot, other_ca)
    assert ca_initrd.sync(boot, ca_pem, publish=False) == ("stale", "removed")
    assert not (boot / "ca.img").exists()


def test_shadow_keeps_a_current_file(boot, ca_pem):
    ca_initrd.write(boot, ca_pem)
    assert ca_initrd.sync(boot, ca_pem, publish=False) == ("current", "kept")
    assert ca_initrd.check(boot, ca_pem) == "current"


def test_publish_writes_a_missing_file_and_rewrites_a_stale_one(boot, ca_pem, other_ca):
    assert ca_initrd.sync(boot, ca_pem, publish=True) == ("missing", "written")
    assert ca_initrd.check(boot, ca_pem) == "current"
    assert ca_initrd.sync(boot, other_ca, publish=True) == ("stale", "written")        # the CA was replaced
    assert ca_initrd.check(boot, other_ca) == "current"
    assert ca_initrd.sync(boot, other_ca, publish=True) == ("current", "kept")
    assert [p.name for p in boot.iterdir()] == ["ca.img"]                              # no temp file left behind


def test_a_failed_write_does_not_raise_and_removes_the_stale_file(boot, ca_pem, other_ca, monkeypatch):
    ca_initrd.write(boot, other_ca)

    def boom(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(ca_initrd, "write", boom)
    state, action = ca_initrd.sync(boot, ca_pem, publish=True)
    assert state == "stale" and action.startswith("failed: disk full")
    assert not (boot / "ca.img").exists()                    # the old boot, not a wrong CA


def test_a_failed_write_with_nothing_there_is_only_a_line(boot, ca_pem, monkeypatch):
    monkeypatch.setattr(ca_initrd, "write", lambda *_a, **_k: (_ for _ in ()).throw(OSError("read-only")))
    assert ca_initrd.sync(boot, ca_pem, publish=True) == ("missing", "failed: read-only")


def test_startup_is_one_line_and_never_raises(tmp_path, boot):
    line = ca_initrd.startup(tmp_path / "d", boot, publish=True)
    assert line == "ca.img (publish): was missing, written"
    assert ca_initrd.startup(tmp_path / "d", boot, publish=False) == "ca.img (shadow): was current, kept"
    bad = ca_initrd.startup(tmp_path / "d", tmp_path / "no-such-dir", publish=True)
    assert bad.startswith("ca.img (publish): was missing, failed:")



def test_main_calls_it_at_start_and_the_flag_is_off_by_default():
    text = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
    assert re.search(r"ca_initrd\.startup\(args\.data_dir, args\.boot_dir, publish=args\.ca_initrd\)", text)
    cli = (ROOT / "server" / "cli_args.py").read_text(encoding="utf-8")   # the parser moved out of main.py (#2594)
    assert re.search(r'add_argument\("--ca-initrd", action="store_true"', cli)
