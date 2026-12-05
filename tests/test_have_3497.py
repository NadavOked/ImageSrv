"""#3497 / #3568, slice 2 (shadow): `targets[].have` -- what a drawer says it holds now.

Two layers. The agent's shell (`have_json`, run by the real shell): a snapshot of `durable.<part>`, cumulative and never
cut -- more than `HAVE_MAX_RANGES` ranges or a damaged line sends nothing for that partition ("no information", not "holds
nothing"), and a drawer with nothing durable carries no field. The server (`server/brain/havebook.py`): the contract of
the field, a malformed one refused whole and by name with the earlier snapshot kept, memory bounded, and the real progress
route taking the field without it failing the report. Nothing reads it yet, so there is no behaviour to compare.
"""

from __future__ import annotations

import json
import subprocess

import pytest

from server.brain import havebook as hb

try:                                                      # the agent's half needs the project's own bash (see test_agent.py)
    from test_agent import BASH, posix, REPO
except Exception:                                         # noqa: BLE001 -- a bare checkout without the helper
    BASH = None
from test_server_room import room_server                  # noqa: F401,E402 -- a fixture


# --- the agent's shell ---------------------------------------------------------------------------------------------


def have(tmp_path, durable: dict, env: str = "") -> str:
    """The `have_json` of drawer sda, with `durable` = {part: [lines]} written to its ledger directory."""
    ledger = tmp_path / "run" / "targets" / "sda" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    for part, lines in durable.items():
        (ledger / f"durable.{part}").write_text("".join(line + "\n" for line in lines), encoding="ascii", newline="\n")
    script = f'{env} export RUN_DIR={posix(tmp_path / "run")!r}; . agent/lib/restore/chunkledger.sh; have_json sda'
    done = subprocess.run([BASH, "-c", script], capture_output=True, text=True, encoding="utf-8", cwd=str(REPO),
                          stdin=subprocess.DEVNULL)
    assert done.stderr == "", done.stderr
    return done.stdout


needs_bash = pytest.mark.skipif(BASH is None, reason="תחנת פיתוח בלבד: no bash for the agent's shell")


@needs_bash
def test_have_is_the_whole_durable_set_as_closed_ranges(tmp_path):
    out = have(tmp_path, {3: ["0-8811", "8815-9000"], 1: ["5-5"]})
    parsed = hb.parse(json.loads("{" + out[1:] + "}")["have"])
    assert parsed == {3: ((0, 8811), (8815, 9000)), 1: ((5, 5),)}


@needs_bash
def test_a_drawer_with_nothing_durable_carries_no_field(tmp_path):
    assert have(tmp_path, {}) == "" and have(tmp_path, {3: []}) == ""


@needs_bash
def test_more_ranges_than_the_cap_send_nothing_for_that_partition_not_a_cut_list(tmp_path):
    many = [f"{2 * k}-{2 * k}" for k in range(5)]
    assert hb.parse(json.loads("{" + have(tmp_path, {3: many}, "HAVE_MAX_RANGES=5;")[1:] + "}")["have"])[3][-1] == (8, 8)
    assert have(tmp_path, {3: many}, "HAVE_MAX_RANGES=4;") == "", "one over the cap: nothing, never the first four"
    one_bad = have(tmp_path, {3: many, 4: ["1-2"]}, "HAVE_MAX_RANGES=4;")
    assert list(hb.parse(json.loads("{" + one_bad[1:] + "}")["have"])) == [4], "the other partition is still said"


@needs_bash
@pytest.mark.parametrize("line", ["5", "a-b", "9-3", "1-2-3", "-4"])
def test_a_damaged_line_sends_nothing_for_that_partition(tmp_path, line):
    assert have(tmp_path, {3: ["0-1", line]}) == ""


@needs_bash
def test_the_progress_report_carries_it_beside_durable():
    text = (REPO / "agent" / "lib" / "core" / "progress.sh").read_text(encoding="utf-8")
    assert 'have_json "$_dev"' in text and text.index("ledger_json") < text.index("have_json")


# --- the server ----------------------------------------------------------------------------------------------------


def body(*targets):
    return {"session_id": "ses_1", "mac": "aa:bb:cc:00:00:01", "targets": list(targets)}


def test_parse_takes_what_the_contract_says():
    assert hb.parse([{"part": 3, "ranges": [[0, 8811], [8815, 9000]]}]) == {3: ((0, 8811), (8815, 9000))}


@pytest.mark.parametrize("value, why", [
    ("0-5", "not a list"),
    ([{"ranges": [[0, 1]]}], "no partition number"),
    ([{"part": True, "ranges": [[0, 1]]}], "no partition number"),
    ([{"part": -1, "ranges": [[0, 1]]}], "no partition number"),
    ([{"part": 3, "ranges": [[0, 1]]}, {"part": 3, "ranges": [[2, 3]]}], "twice"),
    ([{"part": 3, "ranges": []}], "ranges is not a list"),
    ([{"part": 3, "ranges": "0-5"}], "ranges is not a list"),
    ([{"part": 3, "ranges": [[0, 1]] * 129}], "ranges is not a list"),
    ([{"part": 3, "ranges": [[0, 1, 2]]}], r"not \[first, last\]"),
    ([{"part": 3, "ranges": [[0, "1"]]}], r"not \[first, last\]"),
    ([{"part": 3, "ranges": [[5, 3]]}], "outside"),
    ([{"part": 3, "ranges": [[-1, 3]]}], "outside"),
    ([{"part": 3, "ranges": [[0, 5], [3, 9]]}], "not after"),
    ([{"part": 3, "ranges": [[7, 9], [0, 5]]}], "not after"),
])
def test_what_is_not_the_contract_is_refused_by_name(value, why):
    with pytest.raises(hb.HaveProblem, match=why):
        hb.parse(value)


def test_the_newest_report_replaces_the_snapshot_it_is_not_a_union():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 3, "ranges": [[0, 9]]}]}), now=10.0)
    book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 3, "ranges": [[4, 6]]}]}), now=12.0)
    assert book.get("ses_1", "m1", "sda", 3, now=13.0) == (((4, 6),), 1.0)


def test_a_refused_field_is_named_and_the_earlier_snapshot_is_kept():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 3, "ranges": [[0, 9]]}]}), now=1.0)
    bad = book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 3, "ranges": [[9, 0]]}]}), now=2.0)
    assert len(bad) == 1 and bad[0].startswith("sda:") and "outside" in bad[0]
    assert book.get("ses_1", "m1", "sda", 3, now=2.0) == (((0, 9),), 1.0)


def test_one_bad_target_does_not_cost_the_good_one():
    book = hb.HaveBook()
    problems = book.note("ses_1", "m1", body({"dev": "sda", "have": "nope"},
                                              {"dev": "sdb", "have": [{"part": 1, "ranges": [[2, 3]]}]}), now=1.0)
    assert len(problems) == 1 and book.get("ses_1", "m1", "sdb", 1, now=1.0) is not None
    assert book.get("ses_1", "m1", "sda", 1, now=1.0) is None


def test_no_word_is_none_never_an_empty_holding():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "bytes_written": 5}), now=1.0)         # a report without the field
    assert book.get("ses_1", "m1", "sda", 3, now=1.0) is None
    book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 3, "ranges": [[0, 9]]}]}), now=1.0)
    assert book.get("ses_1", "m1", "sda", 3, now=100.0, max_age_s=6) is None, "too old to be a word about now"
    assert book.get("ses_1", "m1", "sda", 3, now=100.0) is not None


def test_a_report_without_a_round_or_a_machine_is_not_kept():
    book = hb.HaveBook()
    target = {"dev": "sda", "have": [{"part": 3, "ranges": [[0, 9]]}]}
    assert book.note(None, "m1", body(target)) == [] and book.note("ses_1", None, body(target)) == []
    assert book._rows == {}


def test_the_book_is_bounded_and_drops_the_oldest(monkeypatch):
    monkeypatch.setattr(hb, "MAX_ROWS", 3)
    book = hb.HaveBook()
    for k in range(5):
        book.note("ses_1", "m1", body({"dev": f"sd{k}", "have": [{"part": 0, "ranges": [[0, 1]]}]}), now=float(k))
    assert sorted(key[2] for key in book._rows) == ["sd2", "sd3", "sd4"]


def test_a_finished_round_is_forgotten():
    book = hb.HaveBook()
    book.note("ses_1", "m1", body({"dev": "sda", "have": [{"part": 0, "ranges": [[0, 1]]}]}), now=1.0)
    book.note("ses_2", "m1", body({"dev": "sda", "have": [{"part": 0, "ranges": [[0, 1]]}]}), now=1.0)
    assert book.drop_round("ses_1") == 1 and book.get("ses_1", "m1", "sda", 0, now=1.0) is None
    assert book.get("ses_2", "m1", "sda", 0, now=1.0) is not None


def test_a_malformed_body_never_raises():
    book = hb.HaveBook()
    assert book.note("ses_1", "m1", {"targets": "x"}) == [] and book.note("ses_1", "m1", {}) == []
    assert book.note("ses_1", "m1", {"targets": [1, None]}) == []
    assert len(book.note("ses_1", "m1", {"targets": [{"have": []}]})) == 1, "a have with no dev is refused by name"


def test_the_progress_route_keeps_the_field_and_a_bad_one_does_not_fail_the_report(room_server):
    from test_chunk_delta_2533 import PART, _wave                          # noqa: PLC0415 -- the same room, the same wave
    from test_server_room import CLONER1                                  # noqa: PLC0415
    ctx, wave = room_server["ctx"], _wave(room_server)

    def progress(have):
        target = {"dev": "sda", "bytes_written": 10, "bytes_total": 100, "state": "writing", "have": have}
        return room_server["anon"].post("/api/v1/agent/progress", json={
            "session_id": wave, "mac": CLONER1, "state": "writing", "targets": [target]})

    answer = progress([{"part": PART, "ranges": [[0, 9], [20, 29]]}])
    assert answer.status_code == 200 and answer.json()["ok"] is True
    assert ctx.havebook.get(wave, CLONER1, "sda", PART)[0] == ((0, 9), (20, 29))
    bad = progress([{"part": PART, "ranges": [[9, 0]]}])
    assert bad.status_code == 200 and bad.json()["ok"] is True, "a snapshot nobody reads yet never fails the report"
    assert ctx.havebook.get(wave, CLONER1, "sda", PART)[0] == ((0, 9), (20, 29)), "the earlier word is kept"
