"""#5149: what the tests of `server/vm/shell.py` and `server/vm/vmupdate_api.py` did not pin.

A mutation run (see the PR) left five mutants alive in these two files: the owner check of
`fresh_user_dir`, its `fchown`, the one-file rule of `lib_path`, and the body checks of
`PUT /network` and `POST /start`. Each test below fails on exactly one of them, and none needs root.
"""

from __future__ import annotations

import os

import pytest

pytest.importorskip("fastapi")

from server.vm import shell  # noqa: E402

posix_only = pytest.mark.skipif(os.name == "nt", reason="chown and uid are POSIX")

BASE = "/api/console/vmupdate"


@posix_only
def test_a_parent_that_another_user_owns_is_refused(tmp_path, monkeypatch):
    """The parent must be root's own (the euid of the process). A directory somebody else owns
    is a directory somebody else can swap under the chown, so no child is handed out of it."""
    parent = tmp_path / "run"
    parent.mkdir(mode=0o700)
    parent.chmod(0o700)
    monkeypatch.setattr(shell.os, "geteuid", lambda: os.getuid() + 1)
    with pytest.raises(PermissionError):
        shell.fresh_user_dir(parent, os.getuid(), os.getgid())
    assert list(parent.iterdir()) == []


@posix_only
def test_the_child_is_handed_to_the_user_and_group_asked_for(tmp_path, monkeypatch):
    """The existing test passes the caller's own uid, so a missing chown is invisible there."""
    parent = tmp_path / "run"
    calls: list[tuple[int, int]] = []
    monkeypatch.setattr(shell.os, "fchown", lambda fd, uid, gid: calls.append((uid, gid)))
    child = shell.fresh_user_dir(parent, 4242, 4343)
    assert calls == [(4242, 4343)]
    assert child.parent == parent


def test_lib_path_refuses_a_name_found_twice_and_a_name_not_found(tmp_path, monkeypatch):
    """One file or an error: two `common.sh` would load whichever the walk met first."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "x.sh").write_text("")
    monkeypatch.setattr(shell, "AGENT_LIB", tmp_path)
    assert shell.lib_path("x.sh") == tmp_path / "a" / "x.sh"
    (tmp_path / "b" / "x.sh").write_text("")
    with pytest.raises(RuntimeError, match="found 2"):
        shell.lib_path("x.sh")
    with pytest.raises(RuntimeError, match="found 0"):
        shell.lib_path("missing.sh")


@pytest.mark.parametrize("body", [{}, {"interface": "eth0", "extra": 1}, {"nic": "eth0"}])
def test_put_network_wants_exactly_the_interface_key(server, body):
    resp = server["admin"].put(BASE + "/network", json=body)
    assert resp.status_code == 400
    assert resp.json()["code"] == "vm_nic_invalid"


@pytest.mark.parametrize("body", [{}, {"image_id": ""}, {"image_id": 7}, {"image_id": None}])
def test_start_wants_an_image_id_string(server, body):
    resp = server["admin"].post(BASE + "/start", json=body)
    assert resp.status_code == 400
    assert resp.json()["code"] == "image"
