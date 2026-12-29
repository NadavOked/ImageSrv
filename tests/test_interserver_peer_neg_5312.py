"""#5312 -- negative control for `server/interserver/peer_grants.py`, `peer_route.py` and `peer_safe.py`.

The existing tests of these three files sit behind pyOpenSSL (mTLS between servers), so a mutant is measured against
what runs without it. Everything here runs without it: the grant book with an injected clock, `defang` /
`carries_defanged` as functions, and `deliver` with fake nodes and clients (the wire is the one thing replaced).

What each block pins, and the mutant it was written for:

* grants: a hash / key / transfer id with trailing characters is refused (`fullmatch` -> `match`); a hash that is
  not text is a named refusal and not a `TypeError` (`hashed or ""`); a grant that expired is gone at exactly its
  deadline (`<=` -> `<`) and does not count against the limit or against a re-registration (`issue` sweeps first);
  `revoke` removes only its transfer and says how many; a token, or a caller key, that is not text is a named
  refusal; `issue` answers the start window; a token is `pg_` + 64 hex; `book_of` makes one book per server.
* safe: every one of the six characters is replaced by its twin; keys too; a float is kept; an unknown object is
  `None`; `carries_defanged` finds a twin in a value, a key, a list, nested, and says `None` for anything else.
* route: routing off is silence; every reason an image cannot go server to server is named in the journal and the
  primary sends it; the wire carries what B needs and no more; every failure is a journal line, the grant is revoked
  however it ended, and B's connection is reopened exactly when its answer was lost.

Equivalent, and not tested:
* `grantee_spki.lower()` in `issue` -> without `.lower()`: `valid_spki` has already refused anything but lower-case hex.
* `START_TTL_S`, `TRANSFER_TTL_S`, `MAX_GRANTS`, `PEER_MIN_RATE`, ... as numbers: each is marked "source: estimate" in
  the file; a test that pins an estimate pins nothing the operator decided. The tests use the constants, not their value.
* `defang`: `value is None or isinstance(value, (int, float))` -- `None` reaches the final `return None` anyway, and
  `bool` is an `int` (`or` -> `and` on the `bool` / `None` pair changes nothing).
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from server.interserver import peer_grants, peer_pull, peer_route, peer_safe, storage_client
from server.interserver.peer_grants import GrantBook, GrantRefused, token_hash

# --- the grant book ------------------------------------------------------------------------------------------------

HASHED, SPKI, TID, IMAGE = "0" * 64, "b" * 64, "a" * 32, "img_1"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make() -> tuple[GrantBook, Clock]:
    clock = Clock()
    return GrantBook(clock), clock


def issue(book: GrantBook, hashed=HASHED, transfer=TID, spki=SPKI) -> float:
    return book.issue(hashed=hashed, image_id=IMAGE, transfer_id=transfer, grantee_spki=spki)


def authorize(book: GrantBook, token="pg_t", peer=SPKI, image=IMAGE, name="p1.zst"):
    return book.authorize(token, peer_spki=peer, image_id=image, filename=name)


def refusal(call) -> str:
    with pytest.raises(GrantRefused) as caught:
        call()
    return caught.value.code


def test_issue_answers_the_start_window():
    book, _ = make()
    assert issue(book) == peer_grants.START_TTL_S


@pytest.mark.parametrize("kind", ["hash", "spki", "transfer"])
def test_a_value_with_trailing_characters_is_refused(kind):
    book, _ = make()
    kwargs = {"hash": {"hashed": HASHED + "z"}, "spki": {"spki": SPKI + "z"}, "transfer": {"transfer": TID + "z"}}[kind]
    assert refusal(lambda: issue(book, **kwargs)) == "peer_grant_bad_request"


@pytest.mark.parametrize("check, value", [(peer_grants.valid_spki, SPKI + "z"), (peer_grants.valid_spki, None),
                                          (peer_grants.valid_spki, 5), (peer_grants.valid_transfer_id, TID + "z"),
                                          (peer_grants.valid_transfer_id, None)])
def test_the_validators_say_no_to_anything_but_the_exact_shape(check, value):
    assert check(value) is False
    assert peer_grants.valid_spki(SPKI) is True and peer_grants.valid_transfer_id(TID) is True


def test_a_hash_that_is_not_text_is_a_named_refusal():
    book, _ = make()
    assert refusal(lambda: issue(book, hashed=None)) == "peer_grant_bad_request"


def test_a_token_that_is_not_text_is_unknown_and_a_caller_without_a_key_is_the_wrong_peer():
    book, _ = make()
    issue(book, hashed=token_hash("pg_t"))
    assert refusal(lambda: authorize(book, token=None)) == "peer_grant_unknown"
    assert refusal(lambda: authorize(book, peer=None)) == "peer_grant_wrong_peer"
    assert refusal(lambda: authorize(book, peer="")) == "peer_grant_wrong_peer"


def test_a_grant_is_gone_at_exactly_its_deadline_and_alive_a_moment_before():
    book, clock = make()
    issue(book, hashed=token_hash("pg_t"))
    clock.now += peer_grants.START_TTL_S - 0.5
    assert authorize(book).served == {"p1.zst"}
    book2, clock2 = make()
    issue(book2, hashed=token_hash("pg_t"))
    clock2.now += peer_grants.START_TTL_S
    assert refusal(lambda: authorize(book2)) == "peer_grant_unknown"


def test_expired_grants_do_not_count_against_the_limit_or_a_re_registration(monkeypatch):
    monkeypatch.setattr(peer_grants, "MAX_GRANTS", 2)
    book, clock = make()
    issue(book, hashed="1" * 64)
    issue(book, hashed="2" * 64)
    assert refusal(lambda: issue(book, hashed="3" * 64)) == "peer_grant_full"
    clock.now += peer_grants.START_TTL_S + 1
    issue(book, hashed="3" * 64)              # the two old ones are swept first
    issue(book, hashed="1" * 64)              # and an expired hash may be registered again


def test_revoke_removes_only_its_transfer_and_says_how_many():
    book, _ = make()
    issue(book, hashed=token_hash("pg_a"), transfer=TID)
    issue(book, hashed=token_hash("pg_b"), transfer=TID)
    issue(book, hashed=token_hash("pg_c"), transfer="c" * 32)
    assert book.revoke(TID) == 2
    assert refusal(lambda: authorize(book, token="pg_a")) == "peer_grant_unknown"
    assert authorize(book, token="pg_c").transfer_id == "c" * 32
    assert book.revoke(TID) == 0


def test_the_first_read_opens_the_transfer_window_and_a_file_is_served_once():
    book, clock = make()
    issue(book, hashed=token_hash("pg_t"))
    grant = authorize(book)
    assert grant.started is True and grant.deadline == clock.now + peer_grants.TRANSFER_TTL_S
    clock.now += peer_grants.START_TTL_S + 1   # past the start window, inside the transfer window
    assert authorize(book, name="p2.zst").served == {"p1.zst", "p2.zst"}
    assert refusal(lambda: authorize(book)) == "peer_grant_file_served"


def test_a_caller_key_in_capitals_is_the_same_key():
    book, _ = make()
    issue(book, hashed=token_hash("pg_t"))
    assert authorize(book, peer=SPKI.upper()).grantee_spki == SPKI


def test_a_token_is_pg_and_64_hex_and_never_the_same_twice():
    first, second = peer_grants.new_token(), peer_grants.new_token()
    assert re.fullmatch(r"pg_[0-9a-f]{64}", first) and first != second


def test_one_book_per_server():
    one, other = SimpleNamespace(), SimpleNamespace()
    book = peer_grants.book_of(one)
    assert isinstance(book, GrantBook) and peer_grants.book_of(one) is book
    assert peer_grants.book_of(other) is not book


# --- peer_safe -----------------------------------------------------------------------------------------------------

TWINS = {"<": "‹", ">": "›", '"': "”", "'": "’", "`": "ˋ", "&": "＆"}


@pytest.mark.parametrize("char, twin", list(TWINS.items()))
def test_every_html_character_is_replaced_by_its_twin_in_values_and_keys(char, twin):
    assert peer_safe.defang(f"a{char}b") == f"a{twin}b"
    assert peer_safe.defang({f"k{char}": [f"v{char}"]}) == {f"k{twin}": [f"v{twin}"]}


def test_defang_keeps_numbers_and_booleans_and_turns_an_unknown_object_into_none():
    assert peer_safe.defang([1, 2.5, True, False, None]) == [1, 2.5, True, False, None]
    assert peer_safe.defang(3.25) == 3.25
    assert peer_safe.defang({"k": object()}) == {"k": None}
    assert peer_safe.defang({1: "x"}) == {"1": "x"}     # a key is text, like in JSON


def test_defang_does_not_touch_its_input():
    value = {"a": ["<b>"]}
    peer_safe.defang(value)
    assert value == {"a": ["<b>"]}


@pytest.mark.parametrize("value, hit", [
    ("a‹b", "a‹b"), (["ok", "x＆y"], "x＆y"), ({"k": "v’"}, "v’"), ({"k‹": "v"}, "k‹"),
    ({"a": {"b": ["deep ˋ"]}}, "deep ˋ"), (["first ›", "second ”"], "first ›"), ({1: "clean"}, None),
    ("plain", None), (["plain", {"k": "v"}], None), (5, None), (None, None), (2.5, None),
])
def test_carries_defanged_finds_the_first_twin_or_says_none(value, hit):
    assert peer_safe.carries_defanged(value) == hit


def test_every_twin_is_recognised():
    for twin in TWINS.values():
        assert peer_safe.carries_defanged(f"x{twin}") == f"x{twin}"
    assert set(TWINS.values()) == set(peer_safe.DEFANGED_CHARS)


# --- peer_route ----------------------------------------------------------------------------------------------------

DEST_SPKI = "d" * 64
SRC_SPKI = "e" * 64


class Client:
    """A node's client: records what was sent, answers from a script (an Exception in the script is raised)."""

    def __init__(self, script: dict | None = None, name: str = "client") -> None:
        self.name, self.script, self.sent = name, script or {}, []
        self.closed = self.opened = 0
        self.open_error: Exception | None = None
        self.present: object = True

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send_answer(self, method, path, token, body=None, **kw):
        self.sent.append({"method": method, "path": path, "token": token, "body": body, "kw": kw})
        answer = self.script.get(path, (200, {"ok": True}))
        if isinstance(answer, Exception):
            raise answer
        return answer

    def get_json(self, path, token):
        self.sent.append({"path": path, "token": token})
        return {"present": self.present}

    def close(self):
        self.closed += 1

    def open(self):
        self.opened += 1
        if self.open_error:
            raise self.open_error


class World:
    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.events: list[tuple[str, str]] = []
        self.enabled = True
        self.chosen = {"source": "src", "tried": []}
        self.nodes = {"src": {"id": "src", "label": "Source A", "base_url": "https://a:7712", "pinned_spki": SRC_SPKI,
                              "credential_ref": "c"}}
        self.source = Client(name="source")
        self.dest = Client({"/pull-from-peer": (200, {"ok": True, "id": IMAGE, "bytes": 1000})}, name="dest")
        self.fail_node_client: Exception | None = None
        (tmp_path / "p1.zst").write_bytes(b"x" * 1000)
        self.manifest = {"id": IMAGE, "_dir": str(tmp_path), "name": "Lab", "_secret": "no",
                         "partitions": [{"file": "p1.zst", "sha256": "a" * 64}, {"file": None}]}
        self.row = {"image_id": IMAGE, "location_id": "loc1"}
        self.dest_row = {"id": "dst", "label": "Dest B", "pinned_spki": DEST_SPKI}
        monkeypatch.setattr(peer_route, "journal", lambda conn, event, detail="", user="", **kw: self.events.append((event, detail)))
        monkeypatch.setattr(peer_route.source_routing, "enabled", lambda conn: self.enabled)
        monkeypatch.setattr(peer_route.source_routing, "choose_source", self._choose)
        monkeypatch.setattr(peer_route.storage_nodes, "node_row", lambda conn, node_id: self.nodes.get(node_id))
        monkeypatch.setattr(peer_route.storage_nodes, "node_client", self._node_client)
        self.ctx = SimpleNamespace(conn=object())

    def _choose(self, conn, node_id, has_image):
        self.asked_for = node_id
        return self.chosen

    def _node_client(self, conn, data_dir, node):
        if self.fail_node_client:
            raise self.fail_node_client
        return self.source, "parent-token"

    def deliver(self):
        return peer_route.deliver(self.ctx, "data", TID, self.row, self.dest_row, self.manifest, self.dest, "dest-token")

    def fallbacks(self) -> list[tuple[str, str]]:
        return [(d.split(":")[1].strip(), d) for e, d in self.events if e == "storage_transfer_peer_fallback"]

    def paths(self, client: Client) -> list[str]:
        return [s["path"] for s in client.sent]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def test_routing_off_is_silence(world):
    world.enabled = False
    assert world.deliver() is None
    assert world.events == [] and world.source.sent == [] and world.dest.sent == []


def test_a_delivery_from_a_secondary_returns_what_b_said_and_what_the_primary_measured(world):
    got = world.deliver()
    assert got["bytes"] == 1000 and got["planned"] == 1000 and isinstance(got["seconds"], float) and got["seconds"] >= 0
    assert world.asked_for == "dst"
    assert world.events[0] == ("storage_transfer_peer_source", f"{TID} {IMAGE}: Source A -> Dest B")
    assert world.fallbacks() == []


def test_a_grant_is_registered_on_a_for_b_then_b_is_told_then_the_grant_is_revoked(world):
    world.deliver()
    assert world.paths(world.source) == ["/pull-grants", "/pull-grants/revoke"]
    grant, revoke = world.source.sent
    assert grant["method"] == "POST" and grant["token"] == "parent-token"
    assert grant["body"]["image_id"] == IMAGE and grant["body"]["transfer_id"] == TID
    assert grant["body"]["grantee_spki"] == DEST_SPKI
    assert revoke["body"] == {"transfer_id": TID}
    command = world.dest.sent[0]
    assert command["path"] == "/pull-from-peer" and command["token"] == "dest-token"
    body = command["body"]
    assert grant["body"]["token_hash"] == token_hash(body["token"]) and body["token"] != grant["body"]["token_hash"]
    assert body["token"].startswith(peer_grants.PREFIX)
    assert body["source"] == {"url": "https://a:7712", "spki": SRC_SPKI}
    assert (body["image_id"], body["transfer_id"], body["location_id"]) == (IMAGE, TID, "loc1")
    assert body["total_bytes"] == 1000
    assert body["manifest"] == {"id": IMAGE, "name": "Lab", "partitions": world.manifest["partitions"]}   # no `_` keys


def test_the_seconds_are_what_the_primary_clock_measured_around_b(world, monkeypatch):
    ticks = iter([100.0, 107.25])
    monkeypatch.setattr(peer_route, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    assert world.deliver()["seconds"] == 7.25


def test_the_bytes_of_every_file_are_summed(world, tmp_path):
    (tmp_path / "p2.zst").write_bytes(b"y" * 500)
    world.manifest["partitions"].append({"file": "p2.zst", "sha256": "c" * 64})
    got = world.deliver()
    assert got["planned"] == 1500 and world.dest.sent[0]["body"]["total_bytes"] == 1500


def test_b_gets_a_deadline_sized_to_the_image_and_capped_at_the_transfer_window(world, monkeypatch):
    world.deliver()
    body = world.dest.sent[0]["body"]
    assert body["deadline_seconds"] == peer_route.PEER_MIN_DEADLINE_S      # a small image: the floor
    assert world.dest.sent[0]["kw"]["timeout"] == body["deadline_seconds"] + peer_route.PEER_SLACK_S
    monkeypatch.setattr(peer_route, "PEER_MIN_RATE", 1)                    # 1000 bytes at 1 B/s
    monkeypatch.setattr(peer_route, "PEER_VERIFY_RATE", 1)
    world.dest.sent.clear()
    world.deliver()
    assert world.dest.sent[0]["body"]["deadline_seconds"] == 1000
    assert world.dest.sent[0]["kw"]["timeout"] == 1000 + 1000              # the verify pass is longer than the slack
    monkeypatch.setattr(peer_grants, "TRANSFER_TTL_S", 500.0)
    world.dest.sent.clear()
    world.deliver()
    assert world.dest.sent[0]["body"]["deadline_seconds"] == 500


@pytest.mark.parametrize("said, expected", [(1000, 1000), (True, None), ("1000", None), (None, None)])
def test_b_bytes_are_kept_only_as_a_real_count(world, said, expected):
    world.dest.script["/pull-from-peer"] = (200, {"ok": True, "id": IMAGE, "bytes": said})
    assert world.deliver()["bytes"] == expected


@pytest.mark.parametrize("update", [{"file": "db.bin"}, {}], ids=["named", "empty-but-present"])
def test_a_manifest_that_has_a_uefi_db_update_goes_from_the_primary_by_name(world, update):
    world.manifest["db_update"] = update
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_unsupported" and "עדכון UEFI db" in detail and detail.endswith("— מועבר מהראשי")
    assert world.source.sent == [] and world.dest.sent == []


@pytest.mark.parametrize("partitions, why", [
    ([{"file": None}], "אין קבצי מחיצה"),
    ([{"file": "p1.zst"}], "בלי sha256 תקין"),
    ([{"file": "p1.zst", "sha256": "a" * 64}, {"file": "p2.zst", "sha256": "short"}], "בלי sha256 תקין"),
    ([{"file": "p1.zst", "sha256": "A" * 64}], "בלי sha256 תקין"),
])
def test_an_image_whose_files_b_cannot_check_is_not_delegated(world, partitions, why):
    world.manifest["partitions"] = partitions
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_unsupported" and why in detail


def test_a_file_missing_in_the_primary_library_is_a_named_fallback_and_the_grant_is_revoked(world, tmp_path):
    (tmp_path / "p1.zst").unlink()
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_local_file" and "p1.zst" in detail
    assert world.paths(world.source) == ["/pull-grants", "/pull-grants/revoke"]
    assert world.dest.sent == []


@pytest.mark.parametrize("tried, said", [
    ([{"stop": "src", "answer": "no"}], "Source A: אין לו את האימג'"),
    ([{"stop": "src", "answer": "unknown"}], "Source A: לא ענה"),
    ([{"stop": "gone", "answer": "no"}], "gone: אין לו את האימג'"),
])
def test_when_no_secondary_has_the_image_the_primary_says_who_was_asked(world, tried, said):
    world.chosen = {"source": peer_route.source_routing.PRIMARY, "tried": tried}
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_no_source" and said in detail
    assert world.source.sent == [] and world.dest.sent == []


def test_when_the_primary_is_chosen_and_nobody_was_asked_there_is_no_line(world):
    world.chosen = {"source": peer_route.source_routing.PRIMARY, "tried": []}
    assert world.deliver() is None
    assert world.events == []


def test_a_source_that_was_deleted_meanwhile_is_a_named_fallback(world):
    world.chosen = {"source": "deleted", "tried": []}
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_no_source" and "נמחק" in detail
    assert world.source.sent == []


def test_a_grant_that_a_refuses_says_its_code_and_stops_before_b(world):
    world.source.script["/pull-grants"] = (403, {"ok": False, "code": "peer_grant_full", "detail": "full"})
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_grant_full" and "(403)" in detail and "Source A" in detail and "full" in detail
    assert world.dest.sent == [] and "/pull-grants/revoke" in world.paths(world.source)


@pytest.mark.parametrize("answer", [(200, {"ok": False}), (200, {}), (500, {"ok": True})])
def test_a_grant_answer_that_is_not_a_clear_yes_is_a_refusal(world, answer):
    world.source.script["/pull-grants"] = answer
    assert world.deliver() is None
    assert world.fallbacks()[0][0] == "peer_grant_refused"
    assert world.dest.sent == []


@pytest.mark.parametrize("error", [storage_client.InterserverClientError("boom"), OSError("boom")], ids=["client", "os"])
def test_a_source_that_does_not_answer_is_unreachable_and_b_is_not_reopened(world, error):
    world.source.script["/pull-grants"] = error
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_unreachable" and "Source A" in detail and "לא ענה" in detail
    assert world.dest.sent == [] and world.dest.closed == world.dest.opened == 0


@pytest.mark.parametrize("answer", [(500, {"ok": True, "id": IMAGE}), (200, {"ok": False, "id": IMAGE}),
                                    (200, {"ok": True, "id": "other"}), (200, {"ok": True})])
def test_b_that_did_not_take_exactly_this_image_is_a_fallback_and_is_not_reopened(world, answer):
    world.dest.script["/pull-from-peer"] = answer
    assert world.deliver() is None
    assert world.fallbacks()[0][0] == "peer_pull_failed"
    assert world.dest.closed == world.dest.opened == 0
    assert world.paths(world.source)[-1] == "/pull-grants/revoke"


def test_b_that_refuses_with_a_code_keeps_it(world):
    world.dest.script["/pull-from-peer"] = (409, {"ok": False, "code": "peer_pull_have", "detail": "already"})
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_pull_have" and "(409)" in detail and "already" in detail


def test_b_that_does_not_answer_is_reopened_and_the_transfer_is_sent_from_the_primary(world):
    world.dest.script["/pull-from-peer"] = OSError("timed out")
    assert world.deliver() is None
    assert world.fallbacks()[0][0] == "peer_unreachable" and "שרת היעד" in world.fallbacks()[0][1]
    assert (world.dest.closed, world.dest.opened) == (1, 1)


def test_a_b_that_cannot_be_reopened_loses_the_transfer_by_name_without_a_secret(world):
    world.dest.script["/pull-from-peer"] = OSError("timed out")
    world.dest.open_error = OSError("refused Authorization: Bearer topsecret1234")
    with pytest.raises(RuntimeError) as lost:
        world.deliver()
    assert "החיבור לשרת היעד אבד" in str(lost.value) and "topsecret1234" not in str(lost.value)


def test_an_unexpected_crash_is_a_named_fallback_and_b_is_reopened(world):
    world.dest.script["/pull-from-peer"] = KeyError("boom")
    assert world.deliver() is None
    [(code, detail)] = world.fallbacks()
    assert code == "peer_internal" and "KeyError" in detail
    assert (world.dest.closed, world.dest.opened) == (1, 1)
    assert world.paths(world.source)[-1] == "/pull-grants/revoke"


def test_a_secret_in_an_error_never_reaches_the_journal(world, caplog):
    world.source.script["/pull-grants"] = OSError("Authorization: Bearer topsecret1234 " + "f" * 40)
    world.deliver()
    text = " ".join(detail for _, detail in world.events)
    assert "topsecret1234" not in text and "f" * 40 not in text and "הפרטים ביומן השרת" in text
    assert "topsecret1234" not in caplog.text and "f" * 40 not in caplog.text and "[redacted]" in caplog.text


def test_the_server_log_of_a_pull_that_failed_hides_a_secret(caplog):
    peer_pull._local("img_1", "failed", OSError("Authorization: Bearer topsecret1234"))
    assert "topsecret1234" not in caplog.text and "[redacted]" in caplog.text


def test_a_revoke_that_fails_does_not_change_the_outcome(world, caplog):
    world.source.script["/pull-grants/revoke"] = OSError("down")
    assert world.deliver()["bytes"] == 1000
    assert "revoking grant of" in caplog.text and "OSError" in caplog.text


def test_a_node_whose_client_cannot_be_made_is_still_a_fallback_and_never_a_crash(world):
    world.fail_node_client = RuntimeError("no credential")
    assert world.deliver() is None
    assert world.fallbacks()[0][0] == "peer_internal"


@pytest.mark.parametrize("present, expected", [(True, True), (False, False), ("yes", None), (1, None), (None, None)])
def test_the_asker_answers_only_a_clear_true_or_false(world, present, expected):
    world.source.present = present
    ask = peer_route._asker(world.ctx.conn, "data", IMAGE)
    assert ask("src") is expected
    assert world.source.sent[-1]["path"] == f"/images/{IMAGE}"


def test_the_asker_does_not_guess_for_a_stop_that_is_not_registered(world):
    assert peer_route._asker(world.ctx.conn, "data", IMAGE)("nobody") is None
