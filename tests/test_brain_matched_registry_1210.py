"""#3321 (10/12): the registry of match definitions written where the old code's value is in hand (`oldmatch.AT_SITE`).

**Negative control:** put the K-REPAIR pair back into `oldmatch.PAIRS` (the `independent=False` pair on `client_failed`) -- `evalpolicy.independent`
says False again and the journal fills `matched` by construction; and drop a name from `AT_SITE` -- the registry test fails on the missing rule.
`oldmatch.AT_SITE` is a new symbol, so the control mutates it instead of removing the module (`ImportError` is not a control).
"""

from __future__ import annotations

import importlib

import pytest

from server.brain import evalpolicy, forecast, memory, oldmatch as M
from server import db


def _resolve(where: str):
    module, name = where.split(".")
    return getattr(importlib.import_module(f"server.brain.{module}"), name)


# getattr: on the code without the registry (the negative control) collection must still succeed, so the
# tests below fail on the value (AttributeError at run time) and not as an error collecting the file.
@pytest.mark.parametrize("rule,action,where",
                         [(r, a, w) for r, actions in getattr(M, "AT_SITE", {}).items() for a, w in actions.items()])
def test_every_definition_in_the_registry_is_a_real_function(rule, action, where):
    assert callable(_resolve(where)), f"{rule}/{action}: {where} is not a function"


def test_the_registry_does_not_overlap_the_questions_or_the_journal_pairs():
    assert not (set(M.AT_SITE) & set(M.QUESTIONS)), "a rule with a definition is also a question"
    assert not (set(M.AT_SITE) & {p.rule for p in M.PAIRS}), "a rule decided at its site also has a journal pair (two sources fill the same row)"


def test_a_blocked_rule_has_no_definition_and_says_what_is_missing():
    assert not (set(M.BLOCKED) & set(M.AT_SITE))
    assert all(text.strip() for text in M.BLOCKED.values())
    assert set(M.BLOCKED) == {"B22"}   # #5103: K-WAIT, K-FILL and B3669c are defined now (the agent reports what it applied)


def test_an_undefined_action_belongs_to_a_defined_rule():
    for rule, action in M.UNDEFINED_ACTIONS:
        assert rule in M.AT_SITE and action not in M.AT_SITE[rule], (rule, action)


def test_k_repair_is_independent_now_and_the_journal_does_not_write_its_match():
    """The K-REPAIR pair (`client_failed`) was written by the engine that also produces the verdict: agreement by construction."""
    assert evalpolicy.independent("K-REPAIR") is True
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "EXHAUSTED", {"client_failed"}) is None
    assert M.judge("K-REPAIR", "REPAIR_PLAN", "PLAN", set()) is None


@pytest.mark.parametrize("rule", sorted(getattr(M, "AT_SITE", {})))
def test_no_rule_decided_at_its_site_is_judged_by_the_journal_table(rule):
    for action in M.AT_SITE[rule]:
        for verdict in ("PLAN", "EXHAUSTED", "ACCEPT", "CLOSE", "LOST", "OK", "NET_GAP"):
            assert M.judge(rule, action, verdict, {"client_failed", "chunk_net_gap", "client_lost", "chunk_disk_slow"}) is None


def test_the_journal_settle_leaves_a_registered_row_alone(tmp_path):
    """`oldmatch.settle` must not fill what the site decides: K-REPAIR EXHAUSTED stays NULL, and a site's own value is not overwritten."""
    conn = db.connect(tmp_path / "imagesrv.db")
    sid = "ses_reg"
    mine = memory.record(conn, mode="shadow", rule="K-REPAIR", action="REPAIR_PLAN", verdict="EXHAUSTED", reason="x", round_id=sid,
                         entity=("round", sid))
    site = memory.record(conn, mode="shadow", rule="K1", action="LIVENESS", verdict="LOST", reason="x", round_id=sid,
                         entity=("round", sid), matched=False)
    db.journal(conn, "client_failed", "x", round_id=sid)
    db.journal(conn, "client_lost", "x", round_id=sid)
    db.journal(conn, "send_done", "x", round_id=sid)
    M.settle(conn, sid)
    got = {r["id"]: r["matched"] for r in conn.execute("SELECT id, matched FROM brain_decisions")}
    assert got[mine] is None
    assert got[site] == 0


def test_b43_is_a_recorded_rule_with_a_readme_row():
    assert "B43" in forecast.PREDICTS and "B43" in M.AT_SITE
