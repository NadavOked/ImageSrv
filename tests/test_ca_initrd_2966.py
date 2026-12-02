"""#2966 -- the agent CA as a second initrd, loaded by GRUB beside the generic one.

What is checked: (1) the bytes of ``ca.img`` -- parsed back as a gzip'd newc cpio,
two files, the name derived from the CA, deterministic; (2) the GRUB file -- one
``initrd A B`` command with the CA, and the old line byte-for-byte without it, the
kernel line untouched (principle 2); (3) the serving side -- ``ca_initrd_path`` is
a positive check on a real, non-empty file, and a scoped menu keeps it.
"""

from __future__ import annotations

import gzip

import pytest

from boot.grub_menu import GrubConfig, render
from boot.http import ca_initrd_path, config_for_scope
from server.agent import ca_initrd, tls

HOST = "10.44.12.10:7712"
BASE = f"http://{HOST}"
PLAIN = f"initrd (http,{HOST})/boot/initrd.img"
WITH_CA = f"{PLAIN} (http,{HOST})/boot/ca.img"
ANSWER = {"schema": 1, "known": True, "role": "classroom", "task": None, "session": None,
          "allowed_images": ["img_7f3a91"], "ui": {"language": "he", "require_login": False}}


@pytest.fixture
def ca_pem(tmp_path):
    pem, _key = tls.ensure_ca(tmp_path)
    return pem


def parse_newc(blob: bytes) -> dict[str, bytes]:
    """A small newc reader, so the test does not trust the writer's own idea of the format."""
    out, pos = {}, 0
    while True:
        assert blob[pos:pos + 6] == b"070701", "not a newc archive"
        f = [int(blob[pos + 6 + 8 * i:pos + 14 + 8 * i], 16) for i in range(13)]
        size, namesize = f[6], f[11]
        pos += 110
        name = blob[pos:pos + namesize - 1].decode("ascii")
        pos += namesize + (-(110 + namesize) % 4)
        if name == "TRAILER!!!":
            return out
        out[name] = blob[pos:pos + size]
        pos += size + (-size % 4)


def test_the_image_holds_exactly_the_ca_and_its_derived_name(ca_pem):
    files = parse_newc(gzip.decompress(ca_initrd.build(ca_pem)))
    assert files["etc/imagesrv/agent-ca.pem"] == ca_pem
    assert files["etc/imagesrv/agent-name"] == tls.server_name(ca_pem).encode() + b"\n"
    assert sorted(files) == ["etc", "etc/imagesrv", "etc/imagesrv/agent-ca.pem",
                             "etc/imagesrv/agent-name"]


def test_the_bytes_are_a_pure_function_of_the_ca(ca_pem):
    assert ca_initrd.build(ca_pem) == ca_initrd.build(ca_pem)


@pytest.mark.parametrize("bad", [b"", b"not a certificate", b"-----BEGIN CERTIFICATE-----\ngarbage\n"])
def test_anything_but_one_real_certificate_is_refused(bad):
    with pytest.raises(Exception):  # noqa: B017,PT011 -- AgentTLSError or the parser's own
        ca_initrd.build(bad)


def test_two_certificates_are_refused(ca_pem):
    with pytest.raises(tls.AgentTLSError):
        ca_initrd.build(ca_pem + ca_pem)


def test_write_is_atomic_and_matches_build(tmp_path, ca_pem):
    boot = tmp_path / "boot"; boot.mkdir()
    target = ca_initrd.write(boot, ca_pem)
    assert target.read_bytes() == ca_initrd.build(ca_pem)
    assert [p.name for p in boot.iterdir()] == ["ca.img"]


def test_grub_loads_the_ca_beside_the_initrd_in_one_command():
    text = render(ANSWER, GrubConfig(server_base=BASE, ca_initrd_path="/boot/ca.img"))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith("if initrd ")]
    assert lines == [f"if {WITH_CA}"] or [ln.removesuffix("; then") for ln in lines] == [f"if {WITH_CA}"]
    assert "ca.img" not in next(ln for ln in text.splitlines() if ln.strip().startswith(("linux ", "if linux ")))


def test_without_it_the_file_is_the_old_one_byte_for_byte():
    old = render(ANSWER, GrubConfig(server_base=BASE))
    assert "ca.img" not in old
    assert render(ANSWER, GrubConfig(server_base=BASE, ca_initrd_path=None)) == old


def test_the_menu_stays_ascii_and_the_kernel_line_is_the_same_with_it():
    plain = render(ANSWER, GrubConfig(server_base=BASE))
    with_ca = render(ANSWER, GrubConfig(server_base=BASE, ca_initrd_path="/boot/ca.img"))
    with_ca.encode("ascii")
    pick = lambda t: [ln for ln in t.splitlines() if "linux (http" in ln]  # noqa: E731
    assert pick(plain) == pick(with_ca) and pick(plain)


@pytest.mark.parametrize("bad", ["boot/ca.img", "/boot/ca img", "/boot/ca.img;reboot", "/boot/c$a.img", "/boot/\u05d0"])
def test_a_path_that_is_not_plain_is_refused_up_front(bad):
    with pytest.raises(ValueError):
        GrubConfig(server_base=BASE, ca_initrd_path=bad)


def test_ca_initrd_path_is_a_positive_check_on_a_real_file(tmp_path):
    assert ca_initrd_path(None) is None
    assert ca_initrd_path(tmp_path) is None                      # no file
    (tmp_path / "ca.img").write_bytes(b"")
    assert ca_initrd_path(tmp_path) is None                      # empty is not a CA
    (tmp_path / "ca.img").write_bytes(b"x")
    assert ca_initrd_path(tmp_path) == "/boot/ca.img"
    assert ca_initrd_path(tmp_path / "missing-dir") is None


def test_a_menu_scoped_to_the_connection_keeps_the_second_initrd():
    cfg = GrubConfig(server_base=BASE, ca_initrd_path="/boot/ca.img")
    scoped = config_for_scope({"server": ("10.55.0.5", 7712)}, cfg)
    assert scoped.server_base != cfg.server_base and scoped.ca_initrd_path == "/boot/ca.img"
