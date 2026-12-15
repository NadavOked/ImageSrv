"""#5172 (wave 2 of #2215), part B: `server/system/steadyclock.py`, `community_models.py`, `grub_password.py`.

A one-line mutation scan of each file against the tests that already mention it left survivors; every one is a
**boundary or an injection point** the tests walk past:

* `steadyclock`: the drift that is still absorbed (exactly `JUMP_SECONDS`) against the first one that is a jump,
  and the two injection points `_wall()` / `_mono()` themselves (every test replaces them, so nothing read the real ones).
* `community_models`: each limit of the file schema at the value that is still taken and at the first one that is not
  (`generated` 40 characters, `median_mbps`/`servers`/`samples` 1, the byte cap, the 20,000-model cap), `lookup` of a
  value that is not a model text, and the whole `status()` dictionary.

**Negative control:** see the PR body (`--mutate-base`: the production files are not changed in this PR).
"""

from __future__ import annotations

import json
import os
import re
import stat
import time

import pytest

from server import db
from server.system import community_models as cm
from server.system import grub_password, model_share, steadyclock

# --- steadyclock ---------------------------------------------------------------------------------------------

WALL0, MONO0 = 1_800_000_000.0, 5_000.0


@pytest.fixture
def clock(monkeypatch):
    state = {"wall": WALL0, "mono": MONO0}
    monkeypatch.setattr(steadyclock, "_wall", lambda: state["wall"])
    monkeypatch.setattr(steadyclock, "_mono", lambda: state["mono"])
    monkeypatch.setattr(steadyclock, "_anchor", (WALL0, MONO0))
    return state


@pytest.mark.parametrize("drift", [60, -60])
def test_a_drift_of_exactly_the_jump_limit_is_still_a_drift_and_is_absorbed(clock, drift):
    clock["mono"] += 10
    clock["wall"] += 10 + drift
    assert steadyclock.now() == clock["wall"]
    assert steadyclock.skew() == 0


@pytest.mark.parametrize("drift", [61, -61])
def test_a_drift_one_second_past_the_limit_is_a_jump_and_is_not_followed(clock, drift):
    clock["mono"] += 10
    clock["wall"] += 10 + drift
    assert steadyclock.now() == WALL0 + 10
    assert steadyclock.skew() == drift


def test_the_wall_injection_point_reads_the_real_wall_clock():
    before = time.time()
    seen = steadyclock._wall()
    assert before <= seen <= time.time()


def test_the_monotonic_injection_points_read_the_real_monotonic_clock():
    before = time.monotonic()
    seen_private, seen_public = steadyclock._mono(), steadyclock.mono()
    after = time.monotonic()
    assert before <= seen_private <= seen_public <= after


def test_mono_is_the_injected_monotonic(clock):
    clock["mono"] = 123.5
    assert steadyclock.mono() == 123.5


# --- community_models: every limit at the last value taken and the first one refused ---------------------------

MODEL = "WDC WDS240G2G0A"


def _doc(*disks, **over):
    doc = {"schema": 1, "generated": "2026-12-01T03:00:00Z",
           "disks": list(disks) or [{"model": MODEL, "median_mbps": 410, "servers": 5, "samples": 31}]}
    doc.update(over)
    return json.dumps(doc, ensure_ascii=False).encode()


def _disk(**over):
    return {**{"model": MODEL, "median_mbps": 410, "servers": 5, "samples": 31}, **over}


def test_a_generated_of_40_characters_is_taken_and_41_is_not():
    stamp = "2026-12-01T03:00:00." + "1" * 19 + "Z"
    assert len(stamp) == 40
    assert cm.parse(_doc(generated=stamp))["generated"] == stamp
    with pytest.raises(cm.CommunityFileError, match="generated חייב להיות תאריך ושעה בטקסט"):
        cm.parse(_doc(generated=stamp[:-1] + "1Z"))


@pytest.mark.parametrize("servers, samples", [(1, 1), (1, 5), (2, 2)])
def test_a_count_of_one_is_taken(servers, samples):
    rows = cm.parse(_doc(_disk(median_mbps=1, servers=servers, samples=samples)))["disks"]
    assert rows == [{"model": MODEL, "median_mbps": 1, "servers": servers, "samples": samples}]


@pytest.mark.parametrize("over", [{"median_mbps": 0}, {"servers": 0}, {"samples": 0}])
def test_a_count_of_zero_is_refused(over):
    with pytest.raises(cm.CommunityFileError):
        cm.parse(_doc(_disk(**over)))


def test_a_file_of_exactly_the_byte_cap_is_taken_and_one_byte_more_is_not():
    raw = _doc()
    exact = raw + b" " * (cm.MAX_BYTES - len(raw))
    assert len(exact) == cm.MAX_BYTES
    assert cm.parse(exact)["disks"][0]["model"] == MODEL
    with pytest.raises(cm.CommunityFileError, match="גדול מדי"):
        cm.parse(exact + b" ")


def test_exactly_the_model_cap_is_taken_and_one_model_more_is_not(monkeypatch):
    # 20,000 models do not fit in `MAX_BYTES` (about 60 bytes each), so the cap on the list is checked on its own.
    monkeypatch.setattr(cm, "MAX_BYTES", 10_000_000)
    disks = [_disk(model=f"MODEL-{i:05d}") for i in range(cm.MAX_DISKS + 1)]
    assert len(cm.parse(_doc(*disks[:cm.MAX_DISKS]))["disks"]) == cm.MAX_DISKS
    with pytest.raises(cm.CommunityFileError, match="עד 20000 דגמים"):
        cm.parse(_doc(*disks))


# --- community_models: lookup and status -----------------------------------------------------------------------

@pytest.fixture
def conn(tmp_path):
    return db.connect(tmp_path / "community.db")


def _insert(conn, model):
    conn.execute("INSERT INTO community_models (model, median_mbps, servers, samples, generated, loaded_at, via)"
                 " VALUES (?, 410, 5, 31, '2026-12-01T03:00:00Z', 't', 'console')", (model,))
    conn.commit()


def test_lookup_answers_only_for_a_model_text_that_is_there(conn):
    _insert(conn, "5")
    _insert(conn, "")
    assert cm.lookup(conn, "5") == {"model": "5", "median_mbps": 410, "servers": 5, "samples": 31,
                                    "generated": "2026-12-01T03:00:00Z"}
    assert cm.lookup(conn, 5) is None          # sqlite would match the number 5 to the text '5'
    assert cm.lookup(conn, "") is None
    assert cm.lookup(conn, None) is None
    assert cm.lookup(conn, "6") is None


def test_status_of_an_empty_server_names_every_field(conn):
    assert cm.status(conn) == {
        "enabled": False, "url": cm.URL, "repo": model_share.REPO,
        "loaded": {"models": 0, "generated": None, "loaded_at": None, "via": None},
        "last_pull": None}


def test_status_names_what_is_loaded_and_how_the_last_pull_ended(conn):
    conn.execute("INSERT INTO settings (key, value) VALUES (?, 'true')", (cm.SETTING,))
    conn.commit()
    _insert(conn, MODEL)
    db.journal(conn, "community_pull_ok", "first", "")
    db.journal(conn, "community_pull_failed", "no network", "")
    last = conn.execute("SELECT ts FROM journal WHERE event = 'community_pull_failed'").fetchone()["ts"]
    assert cm.status(conn) == {
        "enabled": True, "url": cm.URL, "repo": model_share.REPO,
        "loaded": {"models": 1, "generated": "2026-12-01T03:00:00Z", "loaded_at": "t", "via": "console"},
        "last_pull": {"at": last, "ok": False, "detail": "no network"}}



# --- grub_password: what a technician can type, what is read back, what is never created -------------------------

def test_a_new_password_is_four_groups_of_five_from_the_typable_alphabet():
    for _ in range(20):
        password = grub_password.new_password()
        assert re.fullmatch(r"[a-hjkmnp-z2-9]{5}(-[a-hjkmnp-z2-9]{5}){3}", password), password
    assert set(grub_password._ALPHABET).isdisjoint("0o1liOIL") and len(set(grub_password._ALPHABET)) == 31


@pytest.mark.parametrize("text", ["!", "~", "!~a9-Z", "abcde-fghjk-mnpqr-stuvw"])
def test_read_takes_every_printable_ascii_character_but_the_space(tmp_path, text):
    path = tmp_path / "pw"
    path.write_text(text + "\n", encoding="ascii", newline="\n")
    assert grub_password.read(path) == text


@pytest.mark.parametrize("raw", [b"\n", b"   \n", b"two words\n", b"a b\n", b"tab\tinside\n", b"del\x7f\n",
                                 b"ct\x1frl\n", "café\n".encode("utf-8")])
def test_read_refuses_what_cannot_be_typed_on_a_grub_keyboard(tmp_path, raw):
    path = tmp_path / "pw"
    path.write_bytes(raw)
    with pytest.raises(ValueError):          # UnicodeDecodeError is a ValueError
        grub_password.read(path)


def test_read_never_creates_the_file(tmp_path):
    path = tmp_path / "dir" / "pw"
    with pytest.raises(FileNotFoundError):
        grub_password.read(path)
    assert not path.exists() and not path.parent.exists()


def test_load_or_create_writes_the_password_and_a_newline_once_and_says_it_was_created(tmp_path):
    path = tmp_path / "etc" / "imagesrv" / "grub-password"
    password, created = grub_password.load_or_create(path)
    assert created is True
    assert path.read_bytes() == password.encode("ascii") + b"\n"
    assert re.fullmatch(r"([a-z0-9]{5}-){3}[a-z0-9]{5}", password)
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert grub_password.load_or_create(path) == (password, False)


def test_load_or_create_refuses_a_file_it_just_wrote_if_it_reads_back_unusable(tmp_path, monkeypatch):
    path = tmp_path / "pw"
    monkeypatch.setattr(grub_password, "new_password", lambda: "has space")
    with pytest.raises(ValueError, match="does not hold a password GRUB can take"):
        grub_password.load_or_create(path)


def test_ensure_hands_back_the_hash_of_the_password_it_read(tmp_path, monkeypatch):
    path = tmp_path / "pw"
    path.write_bytes(b"abcde-fghjk\n")
    monkeypatch.setattr(grub_password, "pbkdf2_hash", lambda password: f"HASH<{password}>")
    assert grub_password.ensure(path) == ("HASH<abcde-fghjk>", False, None)


def test_ensure_on_an_unusable_file_returns_no_hash_and_names_the_file_and_the_consequence(tmp_path):
    path = tmp_path / "pw"
    path.write_bytes(b"two words\n")
    value, created, error = grub_password.ensure(path)
    assert (value, created) == ("", False)
    assert str(path) in error and "the boot menus stay locked" in error and "#2437" in error
