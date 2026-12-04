"""#3125 (part of) -- two disk touch points that were not measured: what the host runs on a VM's disk, and the image delete.

* A-DSK-11 / A-DSK-15: every tool the host runs on the VM disk copy (`losetup`, `ntfsresize -n`, `ntfsfix -d` ...) goes
  through `vmdisk.Host.run`. It now leaves ONE ``touch vm tool`` line with the duration and the exit code, or the
  exception that ended it -- and the line names the tool only, never its arguments (paths, uid).
* A-DSK-25: `ImageLibrary.delete` is the biggest delete the server does. It says how many bytes and files went, how
  long it took, and that the folder is gone (read back, not assumed from the absence of an exception).
"""

from __future__ import annotations

import copy
import logging
import os
import sys

import pytest

from conftest import MANIFEST_256, write_image

pytest.importorskip("fastapi")

from server.library.images import ImageLibrary
from server.vm import vmdisk

TOUCH = "imagesrv.touch"


def lines(caplog, name: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == TOUCH and r.getMessage().startswith(f"touch {name}:")]


def one(caplog, name: str) -> str:
    got = lines(caplog, name)
    assert len(got) == 1, f"expected exactly one 'touch {name}:' line, got {got}"
    return got[0]


@pytest.fixture()
def seen(caplog):
    with caplog.at_level(logging.INFO, logger=TOUCH):
        yield caplog


def test_a_host_tool_says_its_name_its_exit_code_and_how_long(seen):
    done = vmdisk.Host().run([sys.executable, "-c", "import sys; sys.exit(3)"])
    assert done.returncode == 3                                   # the answer is still the caller's
    line = one(seen, "vm tool")
    tool = os.path.basename(sys.executable)
    assert f"tool={tool} rc=3" in line and "ms=" in line and "ms=unknown" not in line, line
    assert "-c" not in line and "sys.exit" not in line, line      # the name only, not the arguments


def test_a_host_tool_that_could_not_start_is_said_and_still_raised(seen):
    with pytest.raises(FileNotFoundError):
        vmdisk.Host().run(["no-such-tool-3125", "--secret-argument"])
    line = one(seen, "vm tool")
    assert "tool=no-such-tool-3125" in line and "failed=FileNotFoundError" in line and "rc=" not in line, line
    assert "secret-argument" not in line, line


def test_a_tool_run_as_the_vm_user_is_named_by_the_tool_not_by_setpriv(seen):
    wrapped = vmdisk.as_user(vmdisk.VmUser(uid=1234, gid=5678), ["/usr/sbin/no-such-ntfsresize-3125", "-n", "/dev/loop3p2"])
    try:
        vmdisk.Host().run(wrapped)            # no setpriv here (raises) or setpriv that is refused (rc != 0): both end in a line
    except OSError:
        pass
    line = one(seen, "vm tool")
    assert "tool=no-such-ntfsresize-3125" in line and "setpriv" not in line and "/dev/loop3p2" not in line, line


def _library(tmp_path) -> tuple[ImageLibrary, str]:
    manifest = copy.deepcopy(MANIFEST_256)
    write_image(tmp_path, manifest)
    return ImageLibrary(tmp_path), manifest["id"]


def test_an_image_delete_says_bytes_files_and_that_the_folder_is_gone(seen, tmp_path):
    library, image_id = _library(tmp_path)
    folder = tmp_path / image_id
    files = [p for p in folder.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files)
    assert library.delete(image_id) is True
    assert not folder.exists()
    line = one(seen, "image delete")
    assert f"bytes={size} files={len(files)} removed=true" in line and "ms=" in line, line


def test_an_image_delete_that_failed_is_said_and_still_raised(seen, tmp_path, monkeypatch):
    library, image_id = _library(tmp_path)

    def broken(_path, *a, **kw):
        raise PermissionError("read-only disk")
    monkeypatch.setattr("server.library.images.shutil.rmtree", broken)
    with pytest.raises(PermissionError):
        library.delete(image_id)
    line = one(seen, "image delete")
    assert "failed=PermissionError" in line and "bytes=" in line, line


def test_an_image_delete_that_left_the_folder_says_removed_false(seen, tmp_path, monkeypatch):
    library, image_id = _library(tmp_path)
    monkeypatch.setattr("server.library.images.shutil.rmtree", lambda _path, *a, **kw: None)
    library.delete(image_id)
    line = one(seen, "image delete")
    assert "removed=false" in line, line
