import json

import pytest

from test_chunksend_2533 import ALL, SID, rig, wait_for  # noqa: F401 -- pytest fixture

from server import db
from server.brain import fecrule


def report(mask):
    return dict(k=32, chunks=1, packets=40, longest=mask.bit_count(), lost=mask.bit_count(),
                groups=int(bool(mask)), masks=[[0, 0, mask]] if mask else [])


@pytest.mark.parametrize("a,b,shared,private,method,count,timing", [
    (0, 0, 0, 0, "none", 0, "on-demand"),
    (1, 2, 0, 2, "xor", 1, "on-demand"),
    (1, 1, 1, 0, "xor", 2, "proactive"),
    (3, 2, 1, 1, "reed-solomon", 4, "proactive"),
])
def test_wave_records_identity_intersection_and_the_hypothetical_policy(
        tmp_path, a, b, shared, private, method, count, timing):
    evidence = fecrule.partition([report(a), report(b)], [40 * 1440])
    assert (evidence["shared"], evidence["private"]) == (shared, private)
    conn = db.connect(tmp_path / "db")
    fecrule.record(conn, "wave", {3: evidence})
    row = conn.execute("SELECT * FROM brain_decisions WHERE rule='K-FEC'").fetchone()
    assert (row["mode"], row["outcome"], row["round_id"]) == ("shadow", "n/a: shadow", "wave")
    decision, = json.loads(row["evidence_json"])
    assert decision == dict(method=method, packets=count, timing=timing, partitions={"3": evidence})


@pytest.mark.parametrize("other", [None, {}, dict(report(1), chunks=0), dict(report(1), groups=129),
                                   dict(report(1), masks=[[0, 1, 1 << 8]])])
def test_missing_or_partial_evidence_is_unknown(other):
    evidence = fecrule.partition([report(1), other], [40 * 1440])
    assert "shared" not in evidence and evidence["measured"] == 1
    assert fecrule.judge([evidence]) == dict(method="unmeasured", packets=None, timing=None)


# #3514 (01/12, metal): on the wave where the loss was real the partition with most of it came back `measured=0` -- the
# agent keeps the first LOSS_DETAIL (128) lossy groups and only counts the rest (`groups` > rows), and the rule read a cut
# report as no report. What the rows and the counts do prove -- how deep the loss is AT LEAST -- is now said.
BIG = [40 * 1440] * 200                                   # 200 chunks of 40 packets: 8000 packets, 400 source groups


def cut(lost, groups=200, depth=2):
    """A receiver whose report was cut at 128 rows: every row `depth` lost packets, `groups` lossy groups in all."""
    rows = [[i, 0, (1 << depth) - 1] for i in range(128)]
    return dict(k=32, chunks=200, packets=8000, longest=depth, lost=lost, groups=groups, masks=rows)


def test_a_report_cut_at_128_rows_still_proves_how_deep_the_loss_is():
    evidence = fecrule.partition([cut(400), cut(400)], BIG)
    assert (evidence["measured"], evidence.get("truncated"), evidence.get("depth_at_least")) == (0, 2, 2)
    assert "peak" not in evidence and "shared" not in evidence       # never invented: the rest of the loss is not known
    assert fecrule.judge([evidence]) == dict(method="reed-solomon", packets=None, timing=None, depth_at_least=2)


def test_the_mean_of_all_groups_bounds_the_depth_even_when_every_row_sent_is_shallow():
    # 128 rows of one lost packet each, but 400 lost packets in 200 groups: some group has two or more
    evidence = fecrule.partition([cut(400, depth=1)], BIG)
    assert evidence.get("depth_at_least") == 2
    assert fecrule.judge([evidence])["method"] == "reed-solomon"


def test_a_cut_report_that_shows_one_lost_packet_per_group_does_not_prove_xor_is_enough():
    # lost == groups: the mean is 1, and the 72 groups never sent could each be deeper -- unknown, not "xor"
    evidence = fecrule.partition([cut(200, depth=1)], BIG)
    assert evidence.get("depth_at_least") == 1
    assert fecrule.judge([evidence]) == dict(method="unmeasured", packets=None, timing=None)


@pytest.mark.parametrize("report", [
    cut(100),                                             # fewer lost packets than lossy groups
    cut(200 * 33),                                        # more than K per group
    cut(255),                                             # less than the rows themselves hold (128 x 2 = 256)
    dict(cut(400), masks=cut(400)["masks"][:127]),        # not cut at 128: a report with rows missing is not a cut one
    dict(cut(400), groups=128),                           # 128 rows for 128 groups is a whole report, and it adds up to 256
    dict(cut(400), longest=0),                            # a loss with no run
])
def test_a_cut_report_that_does_not_add_up_is_not_believed(report):
    evidence = fecrule.partition([report], BIG)
    assert (evidence["measured"], evidence.get("depth_at_least"), evidence.get("truncated")) == (0, None, None)
    assert fecrule.judge([evidence]) == dict(method="unmeasured", packets=None, timing=None)


def test_a_wave_with_one_small_xor_partition_and_one_cut_partition_is_reed_solomon_with_no_packet_count(tmp_path):
    small = fecrule.partition([report(1), report(1)], [40 * 1440])
    big = fecrule.partition([cut(400)], BIG)
    conn = db.connect(tmp_path / "db")
    fecrule.record(conn, "wave", {1: small, 3: big})
    row = conn.execute("SELECT * FROM brain_decisions WHERE rule='K-FEC'").fetchone()
    assert row["verdict"] == "reed-solomon"
    decision, = json.loads(row["evidence_json"])
    assert (decision["packets"], decision["timing"], decision["depth_at_least"]) == (None, None, 2)
    assert decision["partitions"]["3"]["depth_at_least"] == 2 and "peak" not in decision["partitions"]["3"]


def test_normal_wave_records_one_shadow_row_without_enabling_the_sender(rig, tmp_path):
    # #3870: the rig's 1 s start_timeout is for the tests of a wave nobody joins. Here it counted `db.connect` (a whole
    # schema) and the three tells under a loaded host, and the wave failed "no machine settled within 1 seconds" before
    # anything this test checks (1120-052839-argus-r44d2-bt4-9828, testrunner2). The wait ends as soon as all three listen.
    conn = db.connect(tmp_path / "brain.db")
    engine = rig.make(start_timeout=60)
    engine.brain_conn = conn
    for mac in rig.members:
        rig.tell(mac, 1, "listening", {mac.upper(): []})
    assert wait_for(lambda: len(rig.runner.commands) == 1, 60)
    for mac in rig.members:
        shape = dict(report(1), packets=10, chunks=10)
        engine.report(SID, mac, {"part": 3, "pass": 1, "state": "ended", "loss_shape": shape,
                                 "targets": [{"serial": mac.upper(), "durable": [{"part": 3, "ranges": ALL}]}]})
    query = "SELECT * FROM brain_decisions WHERE round_id=? AND rule='K-FEC'"
    assert wait_for(lambda: conn.execute(query, (SID,)).fetchone() is not None, 60)
    row, = conn.execute(query, (SID,)).fetchall()
    decision, = json.loads(row["evidence_json"])
    assert (decision["method"], decision["timing"], decision["packets"]) == ("xor", "proactive", 10)
    assert all("--fec" not in command for command in rig.runner.commands)
