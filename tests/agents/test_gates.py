import json

import pytest

from alzgraph.agents.gates import (GATE_ACTIONS, GateReport, apply_action,
                                   evidence_coverage, ranking_sanity)
from alzgraph.agents.tools import find_candidates


def _cand(gene, hub=False, comentions=1):
    return {"gene": gene, "is_hub": hub, "pubmed_comentions": comentions}


def test_ranking_sanity_flags_hubs(tiny_kb):
    cands = [_cand(f"X{i}", hub=i < 8) for i in range(10)]
    r = ranking_sanity(tiny_kb, cands)
    assert r.passed is False and r.metrics["hub_share"] == 0.8
    assert "0.8" in r.message or "80%" in r.message
    assert {"X0", "X7"} <= set(r.flagged)


def test_ranking_sanity_flags_known_leak(tiny_kb):
    seed = sorted(tiny_kb.A.seeds)[0]
    r = ranking_sanity(tiny_kb, [_cand(seed), _cand("P0")])
    assert r.passed is False and seed in r.metrics["known_leak"]
    assert seed in r.flagged
    json.dumps(r.to_dict())


def test_ranking_sanity_empty_and_clean(tiny_kb):
    r = ranking_sanity(tiny_kb, [])
    assert r.passed is True and r.metrics["hub_share"] == 0.0
    assert "no candidates" in r.message.lower()
    assert ranking_sanity(tiny_kb, find_candidates(tiny_kb)["candidates"]).to_dict()["name"]


def test_evidence_coverage(tiny_kb):
    r = evidence_coverage(tiny_kb, [_cand("P0"), _cand("P1")])
    assert r.flagged == ["P1"] and r.passed is True
    r = evidence_coverage(tiny_kb, [_cand("P0", comentions=0), _cand("P1", comentions=None)])
    assert r.passed is False and r.flagged == ["P0", "P1"]


def test_exclude_hubs_action_lowers_hub_share(tiny_kb):
    prev = find_candidates(tiny_kb)
    out = apply_action(tiny_kb, "exclude_hubs", prev, None)
    assert ranking_sanity(tiny_kb, out["candidates"]).metrics["hub_share"] == 0.0
    assert out["method"] == prev["method"]


def test_rerank_and_passthrough_actions(tiny_kb):
    prev = find_candidates(tiny_kb)
    assert apply_action(tiny_kb, "rerank_degree_normalised", prev, None)["method"] == "rwr_degnorm"
    for a in ("accept", "fetch_more_literature", "answer_with_caveat"):
        assert apply_action(tiny_kb, a, prev, None) is prev
    assert GATE_ACTIONS == ("accept", "rerank_degree_normalised", "exclude_hubs",
                            "fetch_more_literature", "answer_with_caveat")


def test_unknown_action_rejected(tiny_kb):
    with pytest.raises(ValueError, match="unknown gate action: delete_everything"):
        apply_action(tiny_kb, "delete_everything", {}, None)


@pytest.mark.regression
def test_real_kb_gate_runs(real_kb):
    r = ranking_sanity(real_kb, find_candidates(real_kb)["candidates"])
    assert isinstance(r, GateReport)
