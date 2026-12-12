"""#5317 -- negative control for `server/core/machine_names.py` and `server/core/atomicfile.py`: the mutants that
survived the existing tests, each killed here.

* machine_names: the refusal text (empty vs. what was typed), `is_number_text` (ASCII digits only, edges trimmed),
  `number_of` / `label` for a name that is not the numbered form of the role (not text, other role, `0`, `100`, a leading
  zero), `match` by number / display name / technical name (a bool is not the number 1, an old name never matches a
  number), and the order of `numbered_roles`.
* atomicfile: `fsync_file` opens read-only on POSIX and syncs; the bytes are flushed before the fsync; the temporary file
  is next to the target, named after it, ends in `.tmp` and is gone after any failure (also `KeyboardInterrupt`); the
  encoding is honoured; a new file is 0644, an existing one keeps its mode unless `mode=` says otherwise; a symlink is
  resolved and stays a symlink.

Equivalent, and not tested (read from the code; each mutant ran and survived):
* `machine_names.number_of`: `int(...)` -> `int(...) + 0`.
* `machine_names.label`: dropping `or role is None` -- `number_of` returns a number only for a known role.
* `machine_names.match`: dropping `number is not None and` before `number == token` / `number == int(t)` -- the token is
  a real number there, so `None == token` is `False` anyway.
* `machine_names.match`: dropping the technical name from the tuple -- for a numbered machine the technical name *is*
  the suffix, and `t == suffix` already answers.
"""

from __future__ import annotations

import os

import pytest

from server.core import atomicfile, machine_names


@pytest.mark.parametrize("text", ["", "   ", None, 5])
def test_the_refusal_says_empty_for_nothing(text):
    assert machine_names.refusal(text) == f"המספר ריק — {machine_names.RULE}"


@pytest.mark.parametrize("text, shown", [("abc", "abc"), (" 100 ", "100"), ("0", "0")])
def test_the_refusal_names_what_was_typed(text, shown):
    assert machine_names.refusal(text) == f"המספר '{shown}' אינו תקין — {machine_names.RULE}"


@pytest.mark.parametrize("text, expected", [("5", True), (" 5 ", True), ("100", True), ("", False), ("٣", False), ("3.5", False), ("a", False), (5, False)])
def test_a_number_attempt_is_ascii_digits_with_the_edges_trimmed(text, expected):
    assert machine_names.is_number_text(text) is expected


def test_a_valid_number_has_no_refusal():
    assert machine_names.refusal("7") is None and machine_names.refusal(" 07 ") is None


@pytest.mark.parametrize("role, suffix", [("cloner", None), ("cloner", 3), ("cloner", b"cloner-3"), (None, "cloner-3"),
                                          ("class", "cloner-3"), ("cloner", "build-3"), ("build", "cloner-3"),
                                          ("cloner", "cloner-0"), ("cloner", "cloner-100"), ("cloner", "cloner-03")])
def test_a_name_that_is_not_the_numbered_form_of_the_role_has_no_number(role, suffix):
    assert machine_names.number_of(role, suffix) is None


def test_the_number_is_read_for_its_own_role_only():
    assert machine_names.number_of("cloner", "cloner-12") == 12 and machine_names.number_of("build", "build-1") == 1


@pytest.mark.parametrize("role, suffix, shown", [("cloner", None, ""), (None, None, ""), (None, "x-1", "x-1"), (None, "cloner-3", "cloner-3"),
                                                 ("cloner", 5, ""), ("cloner", "old-name", "old-name")])
def test_a_label_without_a_number_is_the_suffix_as_it_is_or_empty(role, suffix, shown):
    assert machine_names.label(role, suffix) == shown


@pytest.mark.parametrize("token, expected", [(3, True), (4, False), ("3", True), ("03", True), ("4", False), ("משכפל-3", True),
                                             ("cloner-3", True), ("cloner-4", False), (" cloner-3 ", True), ("build-3", False),
                                             ("", False), ("  ", False), (True, False), (False, False), (None, False), (3.0, False),
                                             ("٣", False), ("בנייה-3", False)])
def test_a_numbered_machine_matches_by_number_display_or_technical_name(token, expected):
    assert machine_names.match("cloner", token, "cloner-3") is expected


def test_a_boolean_is_not_the_number_one():
    """`True == 1` in Python: machine number 1 must not answer to `True`."""
    assert machine_names.match("cloner", True, "cloner-1") is False
    assert machine_names.match("cloner", 1, "cloner-1") is True


@pytest.mark.parametrize("token, expected", [(3, False), ("3", False), ("old-name", True), ("cloner-3", False), ("other", False),
                                             ("משכפל-3", False)])
def test_an_old_name_matches_only_by_itself_never_by_number(token, expected):
    assert machine_names.match("cloner", token, "old-name") is expected


def test_a_numbered_role_list_is_the_two_roles_in_order():
    assert machine_names.numbered_roles() == ("cloner", "build")


@pytest.mark.skipif(os.name == "nt", reason="the directory/file flags differ on Windows")
def test_a_file_is_synced_through_a_read_only_descriptor_on_posix(tmp_path, monkeypatch):
    target = tmp_path / "f"
    target.write_text("x")
    seen = []
    real_open = os.open
    monkeypatch.setattr(atomicfile.os, "open", lambda p, flags, *a: seen.append(flags) or real_open(p, flags, *a))
    atomicfile.fsync_file(target)
    assert seen == [os.O_RDONLY]


def test_fsync_file_syncs_the_file(tmp_path, monkeypatch):
    target = tmp_path / "f"
    target.write_text("x")
    synced = []
    monkeypatch.setattr(atomicfile.os, "fsync", synced.append)
    atomicfile.fsync_file(target)
    assert len(synced) == 1


def _spy_on_replace(monkeypatch, exc):
    """Make `os.replace` record its source and raise `exc`, as a write that dies at the last step."""
    seen = []

    def boom(src, dst):
        seen.append((src, dst))
        raise exc

    monkeypatch.setattr(atomicfile.os, "replace", boom)
    return seen


def test_the_temporary_file_is_next_to_the_target_named_after_it_and_ends_in_tmp(tmp_path, monkeypatch):
    target = tmp_path / "conf.txt"
    seen = _spy_on_replace(monkeypatch, OSError("full"))
    with pytest.raises(OSError):
        atomicfile.write_atomic(target, "x")
    (src, _dst), = seen
    assert os.path.dirname(src) == str(tmp_path)
    assert os.path.basename(src).startswith(".conf.txt.") and src.endswith(".tmp")
    assert [p.name for p in tmp_path.iterdir()] == []        # and it is gone after the failure


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), SystemExit(1), OSError("x")])
def test_a_write_that_is_interrupted_in_any_way_leaves_the_old_file_and_no_temporary(tmp_path, monkeypatch, exc):
    target = tmp_path / "conf.txt"
    target.write_text("old")
    _spy_on_replace(monkeypatch, exc)
    with pytest.raises(type(exc)):
        atomicfile.write_atomic(target, "new")
    assert target.read_text() == "old" and [p.name for p in tmp_path.iterdir()] == ["conf.txt"]


def test_the_bytes_are_flushed_before_the_fsync(tmp_path, monkeypatch):
    sizes = []
    real_fsync = os.fsync

    def spy(fd):
        sizes.append(os.fstat(fd).st_size)
        real_fsync(fd)

    monkeypatch.setattr(atomicfile.os, "fsync", spy)
    atomicfile.write_atomic(tmp_path / "f", b"0123456789")
    assert sizes[0] == 10


def test_text_is_written_in_the_asked_encoding(tmp_path):
    atomicfile.write_atomic(tmp_path / "f", "\u00e9", encoding="latin-1")
    assert (tmp_path / "f").read_bytes() == b"\xe9"
    atomicfile.write_atomic(tmp_path / "g", "\u00e9")
    assert (tmp_path / "g").read_bytes() == "\u00e9".encode()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits")
def test_a_new_file_is_0644_and_an_existing_one_keeps_its_mode_unless_told(tmp_path):
    new = tmp_path / "new"
    atomicfile.write_atomic(new, "x")
    assert new.stat().st_mode & 0o777 == 0o644
    old = tmp_path / "old"
    old.write_text("x")
    old.chmod(0o640)
    atomicfile.write_atomic(old, "y")
    assert old.stat().st_mode & 0o777 == 0o640
    atomicfile.write_atomic(old, "z", mode=0o600)
    assert old.stat().st_mode & 0o777 == 0o600


@pytest.mark.skipif(os.name == "nt", reason="symlinks")
def test_a_symlink_is_resolved_and_stays_a_symlink(tmp_path):
    real = tmp_path / "real.conf"
    real.write_text("old")
    link = tmp_path / "link.conf"
    link.symlink_to(real)
    atomicfile.write_atomic(link, "new")
    assert link.is_symlink() and real.read_text() == "new"
