"""#5346 -- negative control for `deploy/apt-repo-consistent.py`.

`test_apt_repo_consistent.py` pins the main path (two of four packages on disk, the repo left whole,
a second run finds nothing, one unreadable index).  A mutation run showed the rest was free: the
exit code and text of every "not checked" answer, the totals, which Release lines are rewritten and
which are left alone, the stale signatures, and the Release that is never read when nothing changed.
"""

from __future__ import annotations

import gzip
import hashlib
import subprocess
import sys
from pathlib import Path

import pytest
from test_apt_repo_consistent import (
    ON_DISK,
    SCRIPT,
    STANZAS,
    _release,
    assert_consistent,
    listed,
    make_repo,
    run,
)

PKG = Path("dists", "trixie", "main", "binary-amd64", "Packages.gz")


def _index(repo: Path, suite: str = "trixie", comp: str = "main", arch: str = "amd64") -> Path:
    return repo / "dists" / suite / comp / f"binary-{arch}" / "Packages.gz"


def _stanza(name: str, filename: str | None) -> str:
    return f"Package: {name}\nVersion: 1\n" + (f"Filename: {filename}\n" if filename is not None else "") + "Size: 3"


def _put(repo: Path, stanzas: list[str], suite="trixie", comp="main", arch="amd64", files=()) -> Path:
    for name in files:
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_bytes(b"deb")
    index = _index(repo, suite, comp, arch)
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_bytes(gzip.compress(("\n\n".join(stanzas) + "\n").encode(), mtime=0))
    return index


def _bare_release(repo: Path, *suites: str) -> None:
    for suite in suites:
        (repo / "dists" / suite / "Release").write_text("Suite: stable\n", encoding="utf-8")


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _names(repo: Path) -> list[str]:
    text = gzip.decompress(_index(repo).read_bytes()).decode()
    return sorted(line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("Package: "))


def _release_lines(repo: Path, suite: str = "trixie") -> list[str]:
    return (repo / "dists" / suite / "Release").read_text(encoding="utf-8").splitlines()


# ---- every "not checked" answer is exit 1 and says so --------------------------------

@pytest.mark.parametrize("extra", [[], ["a", "b"]])
def test_a_wrong_number_of_arguments_is_usage_and_exit_1(extra):
    done = subprocess.run([sys.executable, str(SCRIPT), *extra], capture_output=True, text=True, encoding="utf-8",
                          stdin=subprocess.DEVNULL, timeout=60, check=False)
    assert (done.returncode, done.stdout) == (1, "usage: apt-repo-consistent.py <repo-dir>\n"), done.stderr


def test_a_repo_without_dists_is_not_checked_and_the_path_is_named(tmp_path):
    done = run(tmp_path)
    assert done.returncode == 1
    assert done.stdout == f"apt-repo: אין {tmp_path}/dists — המאגר המקומי לא נבדק\n"


def test_dists_with_only_a_file_in_it_has_no_suite_and_is_not_checked(tmp_path):
    (tmp_path / "dists").mkdir()
    (tmp_path / "dists" / "trixie").write_text("not a suite", encoding="utf-8")
    done = run(tmp_path)
    assert done.returncode == 1
    assert done.stdout == f"apt-repo: אין {tmp_path}/dists — המאגר המקומי לא נבדק\n"


def test_a_suite_without_any_package_index_is_not_checked(tmp_path):
    (tmp_path / "dists" / "trixie" / "main").mkdir(parents=True)
    _bare_release(tmp_path, "trixie")
    done = run(tmp_path)
    assert done.returncode == 1 and done.stdout == f"apt-repo: אין אינדקס חבילות ב-{tmp_path}/dists — המאגר המקומי לא נבדק\n"


@pytest.mark.parametrize("body", [b"\n\n\n", b""])
def test_an_index_with_no_record_at_all_is_not_called_consistent(tmp_path, body):
    index = _put(tmp_path, [])
    index.write_bytes(gzip.compress(body, mtime=0))
    done = run(tmp_path)
    assert done.returncode == 1 and "אין אינדקס חבילות" in done.stdout
    assert "עקבי" not in done.stdout


@pytest.mark.parametrize("data", [gzip.compress(b"Package: x\nFilename: a\n", mtime=0)[:-12], b"\x1f\x8b"])
def test_a_cut_off_index_is_not_checked_and_names_the_file(tmp_path, data):
    repo = make_repo(tmp_path / "repo")
    (repo / PKG).write_bytes(data)
    done = run(repo)
    assert done.returncode == 1
    assert done.stdout.startswith(f"apt-repo: {repo / PKG} לא נקרא (")
    assert done.stdout.rstrip().endswith(") — המאגר המקומי לא נבדק")


def test_an_index_that_is_not_utf8_text_is_not_checked(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / PKG).write_bytes(gzip.compress(b"Package: x\nFilename: \xff\xfe\n", mtime=0))
    done = run(repo)
    assert done.returncode == 1 and "לא נקרא" in done.stdout


def test_an_index_that_is_a_directory_is_not_checked(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / PKG).unlink()
    (repo / PKG).mkdir()
    done = run(repo)
    assert done.returncode == 1 and "לא נקרא" in done.stdout


def test_a_bad_index_stops_the_run_before_any_later_one_is_touched(tmp_path):
    repo = make_repo(tmp_path / "repo")
    later = _put(repo, [_stanza("ghost", "pool/ghost.deb")], arch="arm64")
    (repo / PKG).write_bytes(b"not gzip")
    before = later.read_bytes()
    assert run(repo).returncode == 1
    assert later.read_bytes() == before


# ---- what is kept, what is dropped, what is written ---------------------------------------

def test_the_totals_are_summed_over_every_index_and_every_suite(tmp_path):
    _put(tmp_path, [_stanza("a", "pool/a.deb"), _stanza("b", "pool/b.deb"), _stanza("c", "pool/c.deb")],
         files=["pool/a.deb"])
    _put(tmp_path, [_stanza("d", "pool/d.deb"), _stanza("e", "pool/e.deb")], arch="arm64", files=["pool/d.deb"])
    _put(tmp_path, [_stanza("f", "pool/f.deb"), _stanza("g", "pool/g.deb")], suite="bookworm", comp="contrib",
         files=["pool/f.deb", "pool/g.deb"])
    _bare_release(tmp_path, "trixie", "bookworm")
    done = run(tmp_path)
    assert done.returncode == 0, done.stdout
    assert done.stdout.splitlines()[-1] == "apt-repo: עקבי — 4 חבילות, לכולן קובץ במאגר (3 רשומות בלי קובץ הוסרו)"


def test_each_changed_index_is_reported_with_its_suite_its_path_and_its_own_count(tmp_path):
    _put(tmp_path, [_stanza("a", "pool/a.deb"), _stanza("b", "pool/b.deb"), _stanza("c", "pool/c.deb")],
         files=["pool/a.deb"])
    _put(tmp_path, [_stanza("d", "pool/d.deb"), _stanza("e", "pool/e.deb")], suite="bookworm", comp="contrib",
         arch="i386")
    _bare_release(tmp_path, "trixie", "bookworm")
    lines = run(tmp_path).stdout.splitlines()
    assert lines[0] == "apt-repo: 2 רשומות בלי קובץ הוסרו מ-bookworm/contrib/binary-i386/Packages.gz"
    assert lines[1] == "apt-repo: 2 רשומות בלי קובץ הוסרו מ-trixie/main/binary-amd64/Packages.gz"
    assert len(lines) == 3


def test_an_index_with_nothing_to_drop_is_not_reported_and_not_rewritten(tmp_path):
    index = _put(tmp_path, [_stanza("a", "pool/a.deb")], files=["pool/a.deb"])
    _bare_release(tmp_path, "trixie")
    before = _snapshot(tmp_path)
    done = run(tmp_path)
    assert done.stdout == "apt-repo: עקבי — 1 חבילות, לכולן קובץ במאגר\n"
    assert _snapshot(tmp_path) == before and index.exists()


def test_a_repo_where_every_record_lost_its_file_is_consistent_with_an_empty_index(tmp_path):
    repo = make_repo(tmp_path / "repo", on_disk=())
    done = run(repo)
    assert done.returncode == 0, done.stdout
    assert done.stdout.splitlines()[-1] == "apt-repo: עקבי — 0 חבילות, לכולן קובץ במאגר (4 רשומות בלי קובץ הוסרו)"
    assert gzip.decompress((repo / PKG).read_bytes()) == b""
    assert listed(repo) == {}
    assert_consistent(repo)


def test_the_kept_records_are_written_whole_in_their_order_with_one_blank_line_between(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert run(repo).returncode == 0
    expected = "\n\n".join(_stanza(name, STANZAS[name]) for name in STANZAS if name in ON_DISK) + "\n"
    assert gzip.decompress((repo / PKG).read_bytes()).decode() == expected


def test_the_new_index_is_the_same_bytes_every_time_no_timestamp(tmp_path):
    one, two = make_repo(tmp_path / "one"), make_repo(tmp_path / "two")
    run(one)
    run(two)
    assert (one / PKG).read_bytes() == (two / PKG).read_bytes()
    assert (one / PKG).read_bytes()[4:8] == b"\0\0\0\0"                 # the gzip mtime field


def test_no_temporary_file_is_left_behind(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert run(repo).returncode == 0
    assert not [p for p in repo.rglob("*") if p.name.endswith(".tmp")]


def test_a_record_without_a_filename_is_dropped_it_cannot_be_installed(tmp_path):
    _put(tmp_path, [_stanza("a", "pool/a.deb"), _stanza("nameless", None)], files=["pool/a.deb"])
    _bare_release(tmp_path, "trixie")
    done = run(tmp_path)
    assert done.returncode == 0 and "1 רשומות בלי קובץ הוסרו" in done.stdout
    assert _names(tmp_path) == ["a"]


def test_a_filename_that_is_a_directory_is_not_a_file_and_is_dropped(tmp_path):
    _put(tmp_path, [_stanza("a", "pool/a.deb"), _stanza("dir", "pool/dir")], files=["pool/a.deb"])
    (tmp_path / "pool" / "dir").mkdir()
    _bare_release(tmp_path, "trixie")
    assert run(tmp_path).returncode == 0
    assert _names(tmp_path) == ["a"]


def test_a_filename_with_spaces_around_it_is_read_as_the_file(tmp_path):
    index = _put(tmp_path, [], files=["pool/a.deb"])
    index.write_bytes(gzip.compress(b"Package: a\nFilename:    pool/a.deb   \nSize: 3\n", mtime=0))
    _bare_release(tmp_path, "trixie")
    done = run(tmp_path)
    assert done.returncode == 0 and "הוסרו" not in done.stdout


def test_extra_blank_lines_between_records_and_at_the_ends_are_tolerated(tmp_path):
    index = _put(tmp_path, [], files=["pool/a.deb", "pool/b.deb"])
    text = "\n\nPackage: a\nFilename: pool/a.deb\n\n\n\nPackage: b\nFilename: pool/b.deb\n\n\n"
    index.write_bytes(gzip.compress(text.encode(), mtime=0))
    before = index.read_bytes()
    done = run(tmp_path)
    assert done.returncode == 0 and done.stdout.splitlines()[-1].startswith("apt-repo: עקבי — 2 חבילות")
    assert index.read_bytes() == before


def test_a_file_that_is_not_in_the_dists_binary_layout_is_not_taken_for_an_index(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "dists" / "trixie" / "Packages.gz").write_bytes(b"not gzip at all")
    other = repo / "dists" / "trixie" / "main" / "source" / "Packages.gz"
    other.parent.mkdir()
    other.write_bytes(b"not gzip either")
    assert run(repo).returncode == 0


def test_a_plain_file_in_dists_next_to_the_suites_is_not_a_suite(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "dists" / "README").write_text("x", encoding="utf-8")
    assert run(repo).returncode == 0


# ---- Release: which lines are rewritten, which are not ------------------------------------

def _sections(repo: Path) -> dict[str, dict[str, tuple[str, int]]]:
    out: dict[str, dict[str, tuple[str, int]]] = {}
    algo = None
    for line in _release_lines(repo):
        if not line.startswith(" "):
            algo = line[:-1] if line.endswith(":") else None
            if algo:
                out[algo] = {}
        elif algo:
            digest, size, name = line.split()
            out[algo][name] = (digest, int(size))
    return out


def test_a_changed_index_gets_its_hash_and_size_rewritten_in_every_hash_section(tmp_path):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    stale = "".join(f" {'0' * 40} {1:16d} main/binary-amd64/{n}\n" for n in ("Packages.gz", "Packages", "Release"))
    (suite / "Release").write_text((suite / "Release").read_text(encoding="utf-8") + "SHA1:\n" + stale
                                   + "SHA512:\n" + stale.replace("0" * 40, "0" * 128), encoding="utf-8")
    assert run(repo).returncode == 0
    gz = (repo / PKG).read_bytes()
    plain = gzip.decompress(gz)
    release = (suite / "main" / "binary-amd64" / "Release").read_bytes()
    sections = _sections(repo)
    assert set(sections) == {"MD5Sum", "SHA256", "SHA1", "SHA512"}
    for title, algo in (("MD5Sum", "md5"), ("SHA256", "sha256"), ("SHA1", "sha1"), ("SHA512", "sha512")):
        got = sections[title]
        assert got["main/binary-amd64/Packages.gz"] == (hashlib.new(algo, gz).hexdigest(), len(gz)), title
        assert got["main/binary-amd64/Packages"] == (hashlib.new(algo, plain).hexdigest(), len(plain)), title
    # the file that did not change keeps whatever the Release said about it, true or not
    assert sections["SHA1"]["main/binary-amd64/Release"] == ("0" * 40, 1)
    assert sections["SHA512"]["main/binary-amd64/Release"] == ("0" * 128, 1)
    assert sections["SHA256"]["main/binary-amd64/Release"] == (hashlib.sha256(release).hexdigest(), len(release))


def test_a_rewritten_line_keeps_its_shape_one_space_digest_size_in_sixteen_columns_name(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert run(repo).returncode == 0
    gz = (repo / PKG).read_bytes()
    want = f" {hashlib.sha256(gz).hexdigest()} {len(gz):16d} main/binary-amd64/Packages.gz"
    assert want in _release_lines(repo)


def test_lines_for_files_that_did_not_change_are_left_as_they_were(tmp_path):
    repo = make_repo(tmp_path / "repo")
    before = _release_lines(repo)
    assert run(repo).returncode == 0
    after = _release_lines(repo)
    assert len(after) == len(before)
    changed = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    assert changed and all(" main/binary-amd64/Packages" in before[i] for i in changed)
    keep = [i for i in range(len(before)) if i not in changed]
    assert any(before[i].endswith("main/binary-amd64/Release") for i in keep)


def test_a_section_that_is_not_a_hash_list_is_not_rewritten_even_if_it_names_the_file(tmp_path):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    marker = " keep-this-line-as-is-1 2 main/binary-amd64/Packages.gz"
    (suite / "Release").write_text(
        (suite / "Release").read_text(encoding="utf-8") + "Notes:\n" + marker + "\n", encoding="utf-8")
    assert run(repo).returncode == 0
    assert marker in _release_lines(repo)


def test_a_header_line_before_any_section_is_kept(tmp_path):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    text = (suite / "Release").read_text(encoding="utf-8")
    (suite / "Release").write_text("Date: Sat, 01 Jan 2026 10:00:00 UTC\n" + text, encoding="utf-8")
    assert run(repo).returncode == 0
    assert _release_lines(repo)[0] == "Date: Sat, 01 Jan 2026 10:00:00 UTC"


def test_a_malformed_hash_line_in_a_hash_section_is_kept_untouched(tmp_path):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    odd = [" onlytwo main/binary-amd64/Packages.gz", " a b main/binary-amd64/Packages.gz extra"]
    (suite / "Release").write_text(
        (suite / "Release").read_text(encoding="utf-8") + "SHA256:\n" + "\n".join(odd) + "\n", encoding="utf-8")
    assert run(repo).returncode == 0
    out = _release_lines(repo)
    assert all(line in out for line in odd)
    gz = (repo / PKG).read_bytes()
    assert f" {hashlib.sha256(gz).hexdigest()} {len(gz):16d} main/binary-amd64/Packages.gz" in out


def test_the_release_ends_with_exactly_one_newline_and_has_no_blank_line_added(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert run(repo).returncode == 0
    text = (repo / "dists" / "trixie" / "Release").read_text(encoding="utf-8")
    assert text.endswith("\n") and not text.endswith("\n\n") and "\n\n" not in text


def test_the_signatures_of_a_changed_release_are_removed_they_would_now_be_wrong(tmp_path):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    (suite / "Release.gpg").write_bytes(b"sig")
    (suite / "InRelease").write_bytes(b"signed")
    assert run(repo).returncode == 0
    assert not (suite / "Release.gpg").exists() and not (suite / "InRelease").exists()


def test_a_changed_release_that_had_no_signature_files_is_not_an_error(tmp_path):
    repo = make_repo(tmp_path / "repo")
    assert run(repo).returncode == 0


def test_the_signatures_of_a_suite_that_did_not_change_are_kept(tmp_path):
    repo = make_repo(tmp_path / "repo", on_disk=tuple(STANZAS))
    suite = repo / "dists" / "trixie"
    (suite / "Release.gpg").write_bytes(b"sig")
    (suite / "InRelease").write_bytes(b"signed")
    before = _snapshot(repo)
    assert run(repo).returncode == 0
    assert _snapshot(repo) == before


def test_only_the_suite_that_changed_has_its_release_and_signatures_touched(tmp_path):
    repo = make_repo(tmp_path / "repo")
    _put(repo, [_stanza("z", "pool/main/imagesrv/z_1_all.deb")], suite="bookworm",
         files=["pool/main/imagesrv/z_1_all.deb"])
    _release(repo / "dists" / "bookworm")
    (repo / "dists" / "bookworm" / "InRelease").write_bytes(b"signed")
    other = _snapshot(repo / "dists" / "bookworm")
    assert run(repo).returncode == 0
    assert _snapshot(repo / "dists" / "bookworm") == other
    assert_consistent(repo)


def test_a_suite_that_changed_but_has_no_release_to_rewrite_is_not_called_consistent(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "dists" / "trixie" / "Release").unlink()
    done = run(repo)
    assert done.returncode == 1
    assert "Release לא נכתב מחדש" in done.stdout and "trixie" in done.stdout
    assert "עקבי" not in done.stdout


def test_a_release_that_cannot_be_read_for_any_reason_is_not_called_consistent(tmp_path):
    repo = make_repo(tmp_path / "repo")
    release = repo / "dists" / "trixie" / "Release"
    release.unlink()
    release.mkdir()
    done = run(repo)
    assert done.returncode == 1 and "Release לא נכתב מחדש" in done.stdout and "עקבי" not in done.stdout


def test_a_suite_that_did_not_change_never_has_its_release_read(tmp_path):
    repo = make_repo(tmp_path / "repo", on_disk=tuple(STANZAS))
    (repo / "dists" / "trixie" / "Release").unlink()
    done = run(repo)
    assert done.returncode == 0, done.stdout


# ---- found by the second round of mutations ---------------------------------------------------

def test_only_a_line_that_starts_with_filename_names_the_file(tmp_path):
    index = _put(tmp_path, [], files=["pool/a.deb"])
    text = ("Package: a\nDescription: the line below is\n the Filename: pool/ghost.deb of nothing\n"
            "Filename: pool/a.deb\n\nPackage: gone\nFilename: pool/gone.deb\n")
    index.write_bytes(gzip.compress(text.encode(), mtime=0))
    _bare_release(tmp_path, "trixie")
    assert run(tmp_path).returncode == 0
    assert _names(tmp_path) == ["a"]


def test_a_rewritten_index_is_clean_whatever_blank_lines_the_old_one_had(tmp_path):
    index = _put(tmp_path, [], files=["pool/a.deb", "pool/b.deb"])
    text = ("\n\nPackage: a\nFilename: pool/a.deb\n\n\n\nPackage: gone\nFilename: pool/gone.deb\n\n\n"
            "Package: b\nFilename: pool/b.deb\n\n\n")
    index.write_bytes(gzip.compress(text.encode(), mtime=0))
    _bare_release(tmp_path, "trixie")
    assert run(tmp_path).returncode == 0
    want = "Package: a\nFilename: pool/a.deb\n\nPackage: b\nFilename: pool/b.deb\n"
    assert gzip.decompress(index.read_bytes()).decode() == want


def test_an_index_is_replaced_whole_or_not_at_all(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / PKG).with_name("Packages.gz.tmp").mkdir()               # the place the new bytes are written first
    before = _snapshot(repo)
    done = run(repo)
    assert done.returncode == 1 and "לא נקרא" in done.stdout
    assert _snapshot(repo) == before


def test_a_release_is_replaced_whole_or_not_at_all(tmp_path):
    repo = make_repo(tmp_path / "repo")
    (repo / "dists" / "trixie" / "Release.tmp").mkdir()
    done = run(repo)
    assert done.returncode == 1 and "Release לא נכתב מחדש" in done.stdout
    assert (repo / "dists" / "trixie" / "Release").read_text(encoding="utf-8").startswith("Origin: Debian")


@pytest.mark.parametrize("header", ["SHA1: written-on-the-same-line", "SHA512x", "MD5Sum  "])
def test_only_a_line_that_is_exactly_a_hash_title_opens_a_hash_section(tmp_path, header):
    repo = make_repo(tmp_path / "repo")
    suite = repo / "dists" / "trixie"
    marker = " keep-this-line-as-is-1 2 main/binary-amd64/Packages.gz"
    (suite / "Release").write_text(
        (suite / "Release").read_text(encoding="utf-8") + header + "\n" + marker + "\n", encoding="utf-8")
    assert run(repo).returncode == 0
    assert marker in _release_lines(repo)
