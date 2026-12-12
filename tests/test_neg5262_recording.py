"""#5262 -- בקרה שלילית ל-`server/brain/recording.py`: הקובץ שנכתב (קידוד, סדר מפתחות, תיקיות), ערכי ההחזרה, הניקוי,
מספרי השורות בדוח השוני, ומה ש-`rerun` מסנן. הטסטים הקיימים עוברים דרך `veto.check` ובודקים שהסימולציה ריקה.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from server.brain import decide as brain
from server.brain import partition, recording
from server.brain.observe import Proposal, build

NOW = 1_800_000_000.0
CFG = brain.Config(suspect_s=30, lost_s=180, stalled_s=180, ceiling_s=1800)
W = "W-5262"


def _iso(age):
    return datetime.fromtimestamp(NOW - age, UTC).isoformat(timespec="seconds")


def _snap(age=2, unknown=(), proposals=()):
    members = [{"mac": "cl2", "state": "writing", "updated_at": _iso(age), "targets_json": None}]
    return build(now=NOW, round_id=W, members=members, engine=[("cl2", "ended", 790, "chunk-pass p3 pass 2")],
                 served=[], part=4, unknown=unknown, proposals=proposals)


def _write(rec, snap=None, *, round_id=W, kind="K6", decisions=None, **kw):
    snap = snap or _snap()
    if decisions is None:
        decisions = [partition.decide(snap, CFG, members=["cl2"], held_s=0)]
    return rec.write(round_id, kind=kind, snap=snap, cfg=CFG, decisions=decisions, members=["cl2"], **kw)


def _lines(rec, round_id=W):
    return rec.path(round_id).read_text(encoding="utf-8").splitlines()


# --- מה נכתב ------------------------------------------------------------------------------------------------------


def test_keep_is_two_hundred_files():
    assert recording.KEEP == 200 and recording.Recorder("x").keep == 200


def test_the_line_is_utf8_hebrew_unescaped_and_its_keys_are_sorted(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    assert _write(rec, _snap(unknown=("חוש-שלא-נקרא",))) is True
    [line] = _lines(rec)
    assert "חוש-שלא-נקרא" in line and "\\u05" not in line
    entry = json.loads(line)
    assert list(entry) == sorted(entry)
    assert list(entry["snapshot"]) == sorted(entry["snapshot"])


def test_a_missing_directory_is_created_with_its_parents(tmp_path):
    rec = recording.Recorder(tmp_path / "a" / "b" / "waves")
    assert _write(rec) is True
    assert rec.path(W).is_file()


def test_a_write_that_failed_says_false_and_logs_instead_of_raising(tmp_path, caplog):
    blocker = tmp_path / "blocker"
    blocker.write_text("a file where the directory should be", encoding="utf-8")
    rec = recording.Recorder(blocker / "waves")
    with caplog.at_level("ERROR", logger="imagesrv.brain"):
        assert _write(rec) is False
    assert any("was not written" in r.getMessage() for r in caplog.records)


def test_two_writes_to_one_wave_are_two_lines_and_the_ids_keep_only_integers(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec, ids=(7, "x", None, 9))
    _write(rec)
    first, second = (json.loads(x) for x in _lines(rec))
    assert first["ids"] == [7, 9] and second["ids"] == []
    assert first["members"] == ["cl2"] and first["v"] == recording.VERSION


# --- הניקוי -------------------------------------------------------------------------------------------------------


def test_a_file_that_vanished_in_the_meantime_is_not_an_error_for_the_cleaner():
    calls = []

    class Gone:
        name = "a.jsonl"

        def stat(self):
            return SimpleNamespace(st_mtime=1.0)

        def unlink(self, **kw):
            calls.append(kw)

    rec = recording.Recorder("x", keep=0)
    rec.root = SimpleNamespace(glob=lambda pattern: [Gone()])
    rec._prune()
    assert calls == [{"missing_ok": True}]


def test_the_cleaner_keeps_the_newest_and_removes_the_oldest(tmp_path):
    import os
    rec = recording.Recorder(tmp_path / "waves", keep=2)
    for n, name in enumerate(("a", "b", "c")):
        _write(rec, round_id=name)
        os.utime(rec.path(name), (1000 + n, 1000 + n))
    _write(rec, round_id="d")
    assert sorted(p.name for p in rec.root.glob("*.jsonl")) == ["c.jsonl", "d.jsonl"]


# --- החיבור ---------------------------------------------------------------------------------------------------------


def test_no_recorder_on_the_connection_is_false_and_a_recorder_gives_its_own_answer(tmp_path):
    conn = SimpleNamespace()
    snap = _snap()
    kw = {"kind": "K6", "snap": snap, "cfg": CFG, "decisions": []}
    assert recording.write(conn, W, **kw) is False
    recording.attach(conn, recording.Recorder(tmp_path / "waves"))
    assert recording.write(conn, W, **kw) is True


# --- הקריאה והסימולציה --------------------------------------------------------------------------------------------


def test_the_error_names_the_line_number_counting_the_blank_ones(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec)
    first = _lines(rec)[0]
    bad = json.loads(first)
    bad["snapshot"]["now"] += 1
    rec.path(W).write_text(first + "\n\n" + json.dumps(bad) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\.jsonl:3:"):
        recording.load(rec.path(W))


def test_a_clean_recording_replays_to_nothing_and_a_blank_line_between_entries_is_skipped(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec)
    _write(rec)
    first, second = _lines(rec)
    rec.path(W).write_text(first + "\n\n" + second + "\n", encoding="utf-8")
    assert len(recording.load(rec.path(W))) == 2
    assert recording.replay(rec.path(W)) == []


def _tamper(rec, entry_no, edit):
    lines = _lines(rec)
    e = json.loads(lines[entry_no])
    edit(e)
    lines[entry_no] = json.dumps(e, ensure_ascii=False)
    rec.path(W).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_diff_says_which_entry_changed_counting_from_one(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec)
    _write(rec)
    _tamper(rec, 1, lambda e: e["decisions"][0].update(verdict="PROCEED"))
    [(n, was, now)] = recording.replay(rec.path(W))
    assert n == 2 and was["verdict"] == "PROCEED" and now["verdict"] != "PROCEED"
    _tamper(rec, 0, lambda e: e["decisions"][0].update(verdict="PROCEED"))
    assert [d[0] for d in recording.replay(rec.path(W))] == [1, 2]


def test_a_decision_recorded_that_is_not_made_today_is_a_difference_with_nothing_now(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec)
    _tamper(rec, 0, lambda e: e["decisions"].append(dict(e["decisions"][0], verdict="PROCEED")))
    [(n, was, now)] = recording.replay(rec.path(W))
    assert (n, was["verdict"], now) == (1, "PROCEED", {})


def test_a_decision_made_today_that_was_not_recorded_is_a_difference_with_nothing_then(tmp_path):
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec)
    _tamper(rec, 0, lambda e: e["decisions"].clear())
    [(n, was, now)] = recording.replay(rec.path(W))
    assert n == 1 and was == {} and now["rule"] == "K6"


def test_a_k1_entry_is_rerun_as_k1_only_and_a_k6_entry_as_the_partition_rule(tmp_path):
    snap = _snap(age=400, proposals=(Proposal("FAIL_WAVE", "D16", ("cl2",), "t"),))
    every = brain.decide(snap, CFG)
    assert {d.rule for d in every} - {"K1"}, "the fixture must make rules other than K1 decide"
    rec = recording.Recorder(tmp_path / "waves")
    _write(rec, snap, kind="K1", decisions=[d for d in every if d.rule == "K1"])
    [entry] = recording.load(rec.path(W))
    again = recording.rerun(entry)
    assert again and {d["rule"] for d in again} == {"K1"}
    assert recording.replay(rec.path(W)) == []
    _write(rec, snap, round_id="W2")
    [k6] = recording.load(rec.path("W2"))
    assert [d["rule"] for d in recording.rerun(k6)] == ["K6"]
