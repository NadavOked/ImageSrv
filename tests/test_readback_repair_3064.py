"""#3064 (B30), the agent's side -- a drawer whose read-back failed is verified, not wiped, when the brain says so.

The brain (server/brain/completing.py, K5 ``VERIFY_REPAIR``) answers the report that carried ``readback_failed_chunks``
with ``verify: {"<serial>": {"verdict": "REPAIR", "partitions": {"<P>": [K, ...]}}}`` -- in enforce, with
``brain_verify_repair`` on (off by default). What is pinned here (agent/lib/restore/rbrepair.sh, called by readback.sh):

  * no word (shadow, off), a word for another serial, no answer at all, or a word that is not EXACTLY the chunks the agent
    named: the drawer fails by the same words it always did, and nothing is fetched;
  * a word that is believed: only those chunks are asked for (the ranges of the answer), into a private state file that holds
    the drawer's every other chunk; the fetch's own state line is the evidence, not an exit code;
  * the repaired partition is read back IN FULL (not a sample, which could miss the chunks) and judged chunk by chunk;
  * then the disk is judged again as the first time: verified/sampled = the drawer goes on, with a ``note``; anything else
    = failed by that read's words, with the repair named, and the chunks it names now are the report's;
  * one try a disk.

The stand-ins are test_readback_agent_1805.py's, plus a ``_chunk_fetch`` (it has its own tests with a real chunkcast): it
records its arguments and the private state it was given, and -- unless a test says the fetch failed -- completes the
drawer's state line and swaps the disk's read-back lines for the good ones (``fixed.rbx.<node>`` / ``fixed.rbs.<node>``).

**Negative control:** readback.sh as on main (the ``failed|`` branch fails the drawer, rbrepair.sh not called): the
believed-word tests fail on a drawer that is ``failed`` and on a fetch that never happened; the tests of "not believed" pass
there too, as they must -- they pin what did not change.
"""

from __future__ import annotations

import json

import pytest

from agentlib import flat_lib
from native import requires_native
from test_agent import BASH, posix
from test_readback_agent_1805 import FAIL, SHAPE, box_for, chunk_hex, disk_lines, log_of, manifest, prelude
from test_timeouts import run_sh

pytestmark = requires_native(("bash", BASH), "jq", why="the manifest and the brain's answer are read with jq, as on the machine")

CH = 4194304


def _word(serial: str, parts: dict, *, verdict: str = "REPAIR") -> dict:
    return {"ok": True, "verify": {serial: {"verdict": verdict, "partitions": parts}}}


FETCH = r'''
_chunk_fetch() {   # the stand-in: $1 server $2 image $3 file $4 index $5 pass $6 disks $7.. nodes
    b7=${7##*/}
    # #5340: ONE append for the four lines. The drawers run side by side (`readback_drawers`) and the other drawer's
    # `readback` stand-in appends to this same log; four separate appends let its line land between ours, and the
    # test reads these four as one block (`calls[i + 1..3]`).
    printf '%s\n' "fetch $1 $2 $3 $4 [$5] $6 $b7" "ranges $(tr -d '\n ' < "$CHUNK_ANSWER")" \
        "state $(tail -n +2 "$CHUNK_STATE" | sed "s|$7|$b7|" | tr '\n' ';')" "cwd $CHUNK_DIR" >> "$BOX/calls"
    [ ! -f "$BOX/fetch.fail" ] || return 1
    t=$(awk 'NR == 1 { print $9 }' "$CHUNK_IDX")
    [ -f "$BOX/fetch.partial" ] || awk -v n="$7" -v t="$t" 'NR == 1 { print; next } $1 == n { print n, "ok", t, "0-" t - 1; next } { print }' "$CHUNK_STATE" > "$CHUNK_STATE.new" && mv "$CHUNK_STATE.new" "$CHUNK_STATE"
    for f in "$BOX"/fixed.*."$b7"; do [ -f "$f" ] || continue; b=${f##*/}; cp "$f" "$BOX/${b#fixed.}"; done
    return 0
}
_pl_heard() { [ ! -f "$BOX/reply.none" ] && PL_REPLY=$(cat "$BOX/reply.json") && [ -n "$PL_REPLY" ]; }
target_bound_serial() { echo "SER-$1"; }
'''


def _setup(box, *, reply, index=True, bad=None, fixed=None, full=False, flags=()):
    """The round's leftovers a repair reads: restore.plan, the chunk dir of partition 3, the brain's answer."""
    run = box / "run"
    (run / "restore.plan").write_text("3|g|windows|ntfs|s|sz|p3.windows.pcl.zst|sha|e|ug|uuid|attrs\n", newline="\n")
    cd = run / "chunk"
    cd.mkdir(parents=True, exist_ok=True)
    if index:
        (cd / "p3.idx").write_text("chunkcast-idx 1 raw 0 0 0 0 0 5\n" + "".join(f"0 1 {k}\n" for k in range(5)), newline="\n")
        (cd / "p3.args").write_text("--index x --index-xxh64 y --raw", newline="\n")
        (cd / "p3.state").write_text("chunkcast-state 1 y 3 5\n/dev/sdb3 ok 5 0-4\n/dev/sdc3 ok 5 0-4\n", newline="\n")
    (box / "reply.json").write_text(json.dumps(reply), newline="\n")
    for node, picks_bad in (bad or {}).items():
        part = int(node[-1])
        for kind, picks in (("rbx", None), ("rbs", sorted({0, SHAPE[part][0] // 2, SHAPE[part][0] - 1} | set(picks_bad)))):
            lines = []
            for line in disk_lines(part, picks=picks).splitlines():
                f = line.split()
                lines.append(f"c {f[1]} {chunk_hex(part, int(f[1]), 'x')}" if f[0] == "c" and int(f[1]) in picks_bad else line)
            (box / f"{kind}.{node}").write_text("\n".join(lines) + "\n", newline="\n")
            if fixed is None or node in fixed:
                (box / f"fixed.{kind}.{node}").write_text(disk_lines(part, picks=picks), newline="\n")
    for f in flags:
        (box / f).write_text("", newline="\n")


def _go(box, mode="sample", env=""):
    (box / "m.json").write_text(json.dumps(manifest(mode)), encoding="utf-8", newline="\n")
    lib = posix(flat_lib())
    script = (
        prelude(box)
        + f". {lib}/datareport.sh\n. {lib}/rbchunks.sh\n. {lib}/rbrepair.sh\n"
        + FETCH + 'CHUNK_DIR="$RUN_DIR/chunk"\n' + env + "\n"
        + f'RB_SERVER=http://s RB_IMAGE=img_x readback_drawers {posix(box / "m.json")!r} sdb sdc; echo "RC $?"\n'
        + 'for d in sdb sdc; do t=$RUN_DIR/targets/$d; echo "T $d|$(cat "$t/state")|$(cat "$t/error" 2>/dev/null)|$(cat "$t/readback" 2>/dev/null)'
          '|$(cat "$t/note" 2>/dev/null)|$(cat "$t/rb_chunks" 2>/dev/null | tr "\\n" ";")"; done\n'
    )
    out = run_sh(script, timeout=170)
    res: dict = {"raw": out, "t": {}, "calls": (box / "calls").read_text(encoding="utf-8").splitlines()}
    for line in out.splitlines():
        if line.startswith("T "):
            d, state, error, rb, note, chunks = line[2:].split("|", 5)
            res["t"][d] = {"state": state, "error": error, "readback": rb, "note": note, "chunks": chunks}
    return res


def _fetches(res):
    return [c for c in res["calls"] if c.startswith("fetch ")]


WORD = _word("SER-sdb", {"3": [2, 4]})
FIRST = f"מחיצה 3: {FAIL} (חתיכה 2 של \u20664MiB\u2069 מתוך 5)"


def _sample_box(tmp_path, reply, **kw):
    box = box_for(tmp_path)
    _setup(box, reply=reply, bad={"sdb3": [2, 4]}, **kw)
    return box


# --- the word is believed ------------------------------------------------------------------------------------------------


def test_a_believed_word_fetches_only_the_named_chunks_reads_the_partition_in_full_and_the_drawer_goes_on(tmp_path):
    box = _sample_box(tmp_path, WORD)
    res = _go(box)
    sdb = res["t"]["sdb"]
    assert (sdb["state"], sdb["error"], sdb["readback"]) == ("verifying", "", "sampled"), res["raw"]
    assert "2 חתיכות נכתבו מחדש ותוקנו" in sdb["note"] and "מומלץ לבדוק את הדיסק" in sdb["note"], sdb
    assert res["t"]["sdc"]["readback"] == "sampled", "the other drawer is not touched by it"
    f = _fetches(res)
    assert f == ["fetch http://s img_x p3.windows.pcl.zst 3 [] sdb sdb3"], res["calls"]   # the plan's file, partition 3, no pass: the server is not told
    i = res["calls"].index(f[0])
    assert res["calls"][i + 1] == 'ranges {"ranges":[[2,2],[4,4]]}', res["calls"]            # exactly the named chunks
    assert res["calls"][i + 2] == "state sdb3 ok 3 0-1,3-3;", res["calls"]   # the drawer's every other chunk
    assert "/run/readback/sdb.rv/c3" in res["calls"][i + 3], "a private dir: the round's state files are not touched"
    assert "readback sdb3 -x" in res["calls"][i:], "the repaired partition is read in FULL (no -s): a sample could miss the chunks"
    assert "(B30)" in log_of(box) and "2 chunk(s) were fetched again" in log_of(box)


def test_the_round_state_of_the_partition_is_not_touched(tmp_path):
    box = _sample_box(tmp_path, WORD)
    before = (box / "run" / "chunk" / "p3.state").read_text()
    _go(box)
    assert (box / "run" / "chunk" / "p3.state").read_text() == before


def test_full_mode_fetches_the_images_list_for_the_comparison_and_goes_on(tmp_path):
    box = box_for(tmp_path)
    _setup(box, reply=_word("SER-sdb", {"3": [1, 3]}), bad={"sdb3": [1, 3]})
    res = _go(box, "full")
    assert (res["t"]["sdb"]["state"], res["t"]["sdb"]["readback"]) == ("verifying", "verified"), res["raw"]
    assert [c for c in res["calls"] if c.startswith("get ")].count("get img_x/readback/3") == 2, res["calls"]   # once to name the chunks, once to compare the repaired partition
    assert "2 חתיכות נכתבו מחדש" in res["t"]["sdb"]["note"]


# --- the word is not believed: the drawer fails as it always did ---------------------------------------------------------


@pytest.mark.parametrize("reply,why", [
    ({"ok": True}, "no verify word for this drawer"),                                      # shadow, or off
    (_word("SER-sdc", {"3": [2, 4]}), "no verify word for this drawer"),                   # another serial's
    (_word("SER-sdb", {"3": [2, 4]}, verdict="NONE"), "no verify word for this drawer"),   # not REPAIR
    (_word("SER-sdb", {"3": [2]}), "not the list this agent named"),                       # drops one
    (_word("SER-sdb", {"3": [2, 4, 5]}), "not the list this agent named"),                 # adds one
    (_word("SER-sdb", {"3": [2, 3]}), "not the list this agent named"),                    # another one
    (_word("SER-sdb", {"2": [2, 4]}), "not the list this agent named"),                    # another partition
    (_word("SER-sdb", {"3": [2, 4.5]}), "not the list this agent named"),                  # garbled
    (_word("SER-sdb", {"3": [2, "4"]}), "not the list this agent named"),
], ids=["shadow", "other-serial", "verdict", "drops", "adds", "other-chunk", "other-part", "float", "string"])
def test_a_word_that_is_not_exactly_what_the_agent_named_is_not_followed(tmp_path, reply, why):
    box = _sample_box(tmp_path, reply)
    res = _go(box)
    sdb = res["t"]["sdb"]
    assert (sdb["state"], sdb["error"]) == ("failed", FIRST), res["raw"]   # the words of today, not one more
    assert _fetches(res) == [], res["calls"]
    assert why in log_of(box), log_of(box)
    assert sdb["chunks"] == "3 2;3 4;", "the list is still the report's"


def test_no_answer_at_all_fails_as_before_after_the_ceiling(tmp_path):
    box = _sample_box(tmp_path, WORD, flags=("reply.none",))
    res = _go(box, env="RB_VERIFY_WAIT_S=1")
    assert (res["t"]["sdb"]["state"], res["t"]["sdb"]["error"]) == ("failed", FIRST), res["raw"]
    assert _fetches(res) == [] and "did not answer the list of chunks in 1s" in log_of(box)


def test_a_round_without_the_index_here_is_not_repaired_and_says_why(tmp_path):
    box = box_for(tmp_path)
    _setup(box, reply=WORD, bad={"sdb3": [2, 4]}, index=False)
    res = _go(box)
    assert res["t"]["sdb"]["state"] == "failed", res["raw"]
    assert res["t"]["sdb"]["error"] == f"{FIRST} — מחיצה 3: האינדקס שלה לא נמצא אצל הסוכן", res["t"]["sdb"]
    assert _fetches(res) == []


def test_a_fetch_whose_state_does_not_say_the_drawer_is_whole_is_not_a_repair(tmp_path):
    box = _sample_box(tmp_path, WORD, flags=("fetch.partial",))
    res = _go(box)
    assert res["t"]["sdb"]["error"] == f"{FIRST} — מחיצה 3: אחרי ההורדה לא כל החתיכות על הדיסק (לפי מצב chunkcast)", res["raw"]
    assert not [c for c in res["calls"] if c == "readback sdb3 -x"], "nothing is read back as proof of a fetch that did not complete"


def test_a_fetch_that_failed_leaves_its_state_incomplete_and_is_not_a_repair(tmp_path):
    box = _sample_box(tmp_path, WORD, flags=("fetch.fail",))
    res = _go(box)
    assert res["t"]["sdb"]["state"] == "failed", res["raw"]
    assert "לא כל החתיכות על הדיסק" in res["t"]["sdb"]["error"]


def test_a_partition_that_still_differs_after_the_fetch_fails_the_drawer_by_the_first_words_and_names_it(tmp_path):
    box = _sample_box(tmp_path, WORD, fixed=())   # the fetch completes its state, the disk does not change
    res = _go(box)
    assert res["t"]["sdb"]["state"] == "failed", res["raw"]
    assert res["t"]["sdb"]["error"] == f"{FIRST} — מחיצה 3: אחרי ההורדה החתיכות עדיין לא תואמות לרשימת האימג'", res["t"]["sdb"]
    assert res["t"]["sdb"]["note"] == "", "a drawer that failed carries no 'repaired' note"


def test_a_second_failure_after_the_repair_is_final_and_its_chunks_are_the_reports(tmp_path):
    box = box_for(tmp_path)
    # partition 1 is the first to fail, and the word is for it; partition 3 is bad too and was never read (the read stops at the first)
    _setup(box, reply=_word("SER-sdb", {"1": [0]}), bad={"sdb1": [0], "sdb3": [2]}, fixed={"sdb1"})
    (box / "run" / "chunk" / "p1.idx").write_text("chunkcast-idx 1 raw 0 0 0 0 0 1\n0 1 0\n", newline="\n")
    (box / "run" / "chunk" / "p1.args").write_text("--index x --raw", newline="\n")
    (box / "run" / "chunk" / "p1.state").write_text("chunkcast-state 1 y 1 1\n/dev/sdb1 ok 1 0-0\n", newline="\n")
    (box / "run" / "restore.plan").write_text("1|g|esp|vfat|s|sz|p1.esp.pcl.zst|sha|e|ug|uuid|attrs\n3|g|windows|ntfs|s|sz|p3.windows.pcl.zst|sha|e|ug|uuid|attrs\n", newline="\n")
    res = _go(box)
    sdb = res["t"]["sdb"]
    assert sdb["state"] == "failed", res["raw"]
    assert sdb["error"].startswith(f"מחיצה 3: {FAIL}") and sdb["error"].endswith("הורדו מחדש 1 חתיכות ועדיין נכשל"), sdb
    assert sdb["chunks"] == "3 2;", "what the report names now is what the last read-back found"
    assert len(_fetches(res)) == 1, "one try a disk"


def test_the_drawer_that_passed_is_never_waited_for(tmp_path):
    box = _sample_box(tmp_path, WORD)
    res = _go(box)
    assert res["t"]["sdc"]["note"] == "" and res["t"]["sdc"]["chunks"] == "", res["raw"]   # [] is sent, no file: nothing for the brain to answer
    assert not [c for c in res["calls"] if "sdc3" in c and c.startswith("fetch")]
