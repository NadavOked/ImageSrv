"""כיסוי tools/verify-release-tag.py (#1277) בתוך התהליך.

`tests/test_release_signing_1277.py` מריץ את המאמת כתהליך-בן מול חתימות של `git tag -s`, ושם הראיה שהוא מסכים עם git.
תהליך-בן אינו נמדד בכיסוי, ולכן כאן אותן הכרעות בקריאה ישירה: חתימות SSHSIG אמיתיות שנחתמות במפתחות
`cryptography` (ed25519 ו-RSA) ונבנות בייט-בייט, כל חיתוך וכל זיוף בנפרד, ותג אמיתי ב-git למסלול `main`.
"""

from __future__ import annotations

import base64
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "verify-release-tag.py"
_spec = importlib.util.spec_from_file_location("verify_release_tag_under_test", SCRIPT)
vt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vt)

PAYLOAD = b"object 0123456789012345678901234567890123456789\ntype commit\ntag v1.0.0\ntagger t <t@t> 1 +0000\n\nImageSrv v1.0.0\n"


def pack(value: bytes) -> bytes:
    return len(value).to_bytes(4, "big") + value


def pubblob(public_key) -> bytes:
    line = public_key.public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    return base64.b64decode(line.split()[1])


@pytest.fixture(scope="module")
def ed():
    return ed25519.Ed25519PrivateKey.generate()


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def sshsig(payload, key, *, namespace=b"git", reserved=b"", hash_alg=b"sha512", sig_type=None, magic=b"SSHSIG",
           version=1, pub=None, trailing=b"", tamper=False) -> bytes:
    """The SSHSIG blob (PROTOCOL.sshsig) for `payload`, built by hand."""
    digest = vt.HASHES.get(hash_alg, vt.hashlib.sha512)(payload).digest()
    signed = b"SSHSIG" + pack(namespace) + pack(reserved) + pack(hash_alg) + pack(digest)
    if isinstance(key, ed25519.Ed25519PrivateKey):
        raw, kind = key.sign(signed), b"ssh-ed25519"
    else:
        raw, kind = key.sign(signed, padding.PKCS1v15(), hashes.SHA512()), b"rsa-sha2-512"
    if tamper:
        raw = bytes([raw[0] ^ 1]) + raw[1:]
    signature = pack(sig_type or kind) + pack(raw)
    return (magic + version.to_bytes(4, "big") + pack(pub or pubblob(key.public_key())) + pack(namespace)
            + pack(reserved) + pack(hash_alg) + pack(signature) + trailing)


def armored(blob: bytes) -> bytes:
    body = base64.b64encode(blob)
    lines = [body[i:i + 70] for i in range(0, len(body), 70)]
    return b"-----BEGIN SSH SIGNATURE-----\n" + b"\n".join(lines) + b"\n-----END SSH SIGNATURE-----\n"


def signers_for(key, principal="rel"):
    return [(principal, pubblob(key.public_key()))]


# ---- fingerprint ---------------------------------------------------------------------------------------------------

def test_fingerprint_is_the_openssh_sha256_without_padding(ed):
    fp = vt.fingerprint(pubblob(ed.public_key()))
    assert fp.startswith("SHA256:") and "=" not in fp and len(fp) == len("SHA256:") + 43


# ---- load_signers --------------------------------------------------------------------------------------------------

def _signers_file(tmp_path, text):
    path = tmp_path / "signers"
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_load_signers_accepts_the_namespaces_option_and_plain_lines_and_skips_comments(tmp_path, ed):
    b64 = base64.b64encode(pubblob(ed.public_key())).decode()
    path = _signers_file(tmp_path, f'# c\n\nrel namespaces="git" ssh-ed25519 {b64} comment\nplain ssh-ed25519 {b64}\n')
    assert vt.load_signers(path) == [("rel", pubblob(ed.public_key())), ("plain", pubblob(ed.public_key()))]


@pytest.mark.parametrize("line, why", [
    ("rel cert-authority ssh-ed25519 AAAA", "אפשרות לא נתמכת"),
    ("rel ssh-ed25519", "שורה אינה"),
    ("rel", "שורה אינה"),
    ("rel ssh-ed25519 !!notbase64!!", "אינו base64"),
    ("rel ssh-dss AAAA", "אפשרות לא נתמכת"),
])
def test_load_signers_refuses_a_line_it_does_not_understand_as_unchecked(tmp_path, line, why):
    with pytest.raises(vt.Unchecked, match=why):
        vt.load_signers(_signers_file(tmp_path, line + "\n"))


def test_load_signers_with_no_key_or_no_file_is_unchecked(tmp_path):
    with pytest.raises(vt.Unchecked, match="אין אף מפתח"):
        vt.load_signers(_signers_file(tmp_path, "# nothing\n"))
    with pytest.raises(vt.Unchecked, match="לא נקרא"):
        vt.load_signers(str(tmp_path / "missing"))


# ---- split_signature ------------------------------------------------------------------------------------------------

def test_split_signature_returns_the_payload_and_the_decoded_blob(ed):
    blob = sshsig(PAYLOAD, ed)
    payload, got = vt.split_signature(PAYLOAD + armored(blob))
    assert payload == PAYLOAD and got == blob


def test_split_signature_takes_the_last_marker_as_git_does(ed):
    blob = sshsig(PAYLOAD, ed)
    early = b"-----BEGIN PGP SIGNATURE-----\nxx\n-----END PGP SIGNATURE-----\n"
    payload, got = vt.split_signature(PAYLOAD + early + armored(blob))
    assert got == blob and payload.endswith(early)


@pytest.mark.parametrize("raw, why", [
    (PAYLOAD, "אין בו חתימה"),
    (PAYLOAD + b"-----BEGIN PGP SIGNATURE-----\nxx\n-----END PGP SIGNATURE-----\n", "אינה חתימת SSH"),
    (PAYLOAD + b"-----BEGIN SSH SIGNATURE-----\nQUJD\n", "בלי שורת סיום"),
    (PAYLOAD + b"-----BEGIN SSH SIGNATURE-----\nQUJD\n-----END SSH SIGNATURE-----\nextra\n", "אחרי סוף החתימה"),
    (PAYLOAD + b"-----BEGIN SSH SIGNATURE-----\n!!!\n-----END SSH SIGNATURE-----\n", "אינו base64"),
])
def test_split_signature_refuses_a_malformed_signature_as_unsigned(raw, why):
    with pytest.raises(vt.Unsigned, match=why):
        vt.split_signature(raw)


# ---- verify -----------------------------------------------------------------------------------------------------------

def test_verify_ed25519_names_the_principal_and_the_key(ed):
    got = vt.verify(PAYLOAD, sshsig(PAYLOAD, ed), signers_for(ed))
    assert got == f"rel {vt.fingerprint(pubblob(ed.public_key()))}"


def test_verify_rsa_with_sha2_512_and_with_sha2_256(rsa_key):
    assert vt.verify(PAYLOAD, sshsig(PAYLOAD, rsa_key), signers_for(rsa_key)).startswith("rel SHA256:")
    # rsa-sha2-256 is allowed too: sign over the sha256 digest, name the 256 signature type
    signed = b"SSHSIG" + pack(b"git") + pack(b"") + pack(b"sha256") + pack(vt.hashlib.sha256(PAYLOAD).digest())
    raw = rsa_key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    blob = (b"SSHSIG" + (1).to_bytes(4, "big") + pack(pubblob(rsa_key.public_key())) + pack(b"git") + pack(b"")
            + pack(b"sha256") + pack(pack(b"rsa-sha2-256") + pack(raw)))
    assert vt.verify(PAYLOAD, blob, signers_for(rsa_key)).startswith("rel ")


@pytest.mark.parametrize("kwargs, why", [
    (dict(magic=b"NOTSIG"), "SSHSIG גרסה 1"),
    (dict(version=2), "SSHSIG גרסה 1"),
    (dict(trailing=b"x"), "בייטים מיותרים"),
    (dict(namespace=b"file"), "namespace"),
    (dict(hash_alg=b"md5"), "hash לא נתמך"),
    (dict(tamper=True), "אינה תקפה"),
    (dict(sig_type=b"rsa-sha2-512"), "אינו תואם"),
])
def test_verify_refuses_every_forgery_as_unsigned_and_says_why(ed, kwargs, why):
    with pytest.raises(vt.Unsigned, match=why):
        vt.verify(PAYLOAD, sshsig(PAYLOAD, ed, **kwargs), signers_for(ed))


def test_verify_refuses_a_key_that_is_not_in_the_signers_and_names_it(ed, rsa_key):
    with pytest.raises(vt.Unsigned, match="SHA256:"):
        vt.verify(PAYLOAD, sshsig(PAYLOAD, ed), signers_for(rsa_key))


def test_verify_a_truncated_blob_is_unsigned_not_a_crash(ed):
    blob = sshsig(PAYLOAD, ed)
    with pytest.raises(vt.Unsigned, match="קטועה"):
        vt.verify(PAYLOAD, blob[:14], signers_for(ed))                     # the length field says more than is there
    with pytest.raises(vt.Unsigned, match="קטועה"):
        vt.verify(PAYLOAD, blob[:12], signers_for(ed))                     # not even a length field


def test_verify_without_the_cryptography_package_is_unchecked(ed, monkeypatch):
    monkeypatch.setitem(sys.modules, "cryptography.exceptions", None)
    with pytest.raises(vt.Unchecked, match="python3-cryptography"):
        vt.verify(PAYLOAD, sshsig(PAYLOAD, ed), signers_for(ed))


# ---- git: _git / read_tag / check / main ------------------------------------------------------------------------------

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(repo, *args, input=None):
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          capture_output=True, stdin=None if input is not None else subprocess.DEVNULL,
                          input=input, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q")
    (path / "a.txt").write_text("a\n", encoding="utf-8")
    _git(path, "add", "a.txt")
    _git(path, "commit", "-qm", "release")
    return path


def _signed_tag(repo, tag, key, message="ImageSrv"):
    """A tag object signed the way git signs one: the unsigned tag body, then the armored SSHSIG over it."""
    _git(repo, "tag", "-a", "-m", message, tag)
    body = _git(repo, "cat-file", "tag", tag)
    obj = body + armored(sshsig(body, key))
    _git(repo, "update-ref", f"refs/tags/{tag}",
         _git(repo, "hash-object", "-t", "tag", "-w", "--stdin", input=obj).decode().strip())


@needs_git
def test_check_and_main_pass_for_a_tag_signed_by_a_listed_key(repo, ed, tmp_path, capsys):
    _signed_tag(repo, "v1.0.0", ed)
    b64 = base64.b64encode(pubblob(ed.public_key())).decode()
    signers = _signers_file(tmp_path, f'rel namespaces="git" ssh-ed25519 {b64}\n')
    assert vt.check(str(repo), "v1.0.0", signers).startswith("rel SHA256:")
    assert vt.main([str(repo), "v1.0.0", signers]) == 0
    assert capsys.readouterr().out.startswith("signed: rel SHA256:")


@needs_git
def test_main_exit_codes_one_for_unsigned_and_two_for_not_checked(repo, ed, tmp_path, capsys):
    b64 = base64.b64encode(pubblob(ed.public_key())).decode()
    signers = _signers_file(tmp_path, f"rel ssh-ed25519 {b64}\n")
    _git(repo, "tag", "-a", "-m", "plain", "v1.0.0")
    assert vt.main([str(repo), "v1.0.0", signers]) == 1
    assert capsys.readouterr().err.startswith("unsigned:")
    _git(repo, "tag", "light")
    assert vt.main([str(repo), "light", signers]) == 1
    assert "תג קל" in capsys.readouterr().err
    assert vt.main([str(repo), "nope", signers]) == 2
    assert capsys.readouterr().err.startswith("unchecked:")


@needs_git
def test_a_signed_tag_object_published_under_another_name_is_refused(repo, ed, tmp_path):
    _signed_tag(repo, "v1.0.0", ed)
    _git(repo, "update-ref", "refs/tags/v9.9.9", _git(repo, "rev-parse", "refs/tags/v1.0.0").decode().strip())
    b64 = base64.b64encode(pubblob(ed.public_key())).decode()
    signers = _signers_file(tmp_path, f"rel ssh-ed25519 {b64}\n")
    with pytest.raises(vt.Unsigned, match="שאינו תואם"):
        vt.check(str(repo), "v9.9.9", signers)


def test_main_usage_is_exit_two(capsys):
    assert vt.main(["only-one"]) == 2
    assert "usage:" in capsys.readouterr().err


def test_main_a_bug_in_the_verifier_is_not_a_pass(monkeypatch, capsys):
    def boom(*_a):
        raise RuntimeError("bug")
    monkeypatch.setattr(vt, "check", boom)
    assert vt.main(["r", "t", "s"]) == 2
    assert "המאמת נכשל: RuntimeError: bug" in capsys.readouterr().err


def test_git_that_cannot_run_is_unchecked(monkeypatch):
    def nope(*_a, **_k):
        raise OSError("no git")
    monkeypatch.setattr(vt.subprocess, "run", nope)
    with pytest.raises(vt.Unchecked, match="git לא רץ"):
        vt.read_tag("r", "t")


@needs_git
def test_a_tag_whose_object_cannot_be_read_is_unchecked(repo, monkeypatch):
    _git(repo, "tag", "-a", "-m", "m", "v1.0.0")
    real = vt._git

    def flaky(r, *args):
        if args[0] == "cat-file" and args[1] == "tag":
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: bad object")
        return real(r, *args)

    monkeypatch.setattr(vt, "_git", flaky)
    with pytest.raises(vt.Unchecked, match="cat-file tag"):
        vt.read_tag(str(repo), "v1.0.0")


def test_running_the_file_as_a_script_exits_with_the_mains_code(monkeypatch):
    import runpy
    monkeypatch.setattr(sys, "argv", ["verify-release-tag.py"])
    with pytest.raises(SystemExit) as ex:
        runpy.run_path(str(SCRIPT), run_name="__main__")
    assert ex.value.code == 2
