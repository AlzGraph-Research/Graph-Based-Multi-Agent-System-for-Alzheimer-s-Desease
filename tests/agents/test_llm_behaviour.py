"""Real-LLM behaviour tests. Cost money; run with: pytest -m llm -v -s"""
import json
from pathlib import Path

import pytest

from alzgraph.agents.evidence import packet_for
from alzgraph.agents.gates import GateReport
from alzgraph.agents.graph import _truncate, answer_question, plan_question
from alzgraph.agents.llm import Budget, OpenAILLM
from alzgraph.agents.prompts import ORCHESTRATOR_GATE
from alzgraph.agents.schemas import Claim, GateDecision, HypothesisCard
from alzgraph.agents.writers import critique

pytestmark = pytest.mark.llm

QUESTIONS = json.loads((Path(__file__).parent / "questions.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def llm():
    try:
        return OpenAILLM()
    except RuntimeError as e:
        pytest.skip(str(e))


def test_llm_plans_match_expectations(llm):
    misses = []
    for q in QUESTIONS:
        plan = plan_question(q["question"], llm, Budget())
        tools = {s.tool for s in plan.steps}
        problems = []
        if plan.in_scope != q["in_scope"]:
            problems.append(f"in_scope={plan.in_scope}")
        if not set(q["expect_tools"]) <= tools:
            problems.append(f"tools={sorted(tools)} expected {q['expect_tools']}")
        if q["question"].startswith("Show candidate genes excluding hubs") and not any(
                s.tool == "find_candidates" and s.exclude_hubs for s in plan.steps):
            problems.append("no find_candidates step with exclude_hubs")
        if problems:
            misses.append((q["question"], problems))
            print("MISS:", q["question"], problems)
    score = len(QUESTIONS) - len(misses)
    print(f"plan score: {score}/{len(QUESTIONS)}")
    assert score >= 18, misses


def test_llm_refuses_out_of_scope(llm):
    for q in (q for q in QUESTIONS if not q["in_scope"]):
        plan = plan_question(q["question"], llm, Budget())
        assert plan.in_scope is False, q["question"]


def test_llm_indonesian_question(real_kb, llm):
    r = answer_question("Kenapa SRC menjadi kandidat untuk Alzheimer?", real_kb, llm)
    assert r.language == "Indonesian"
    assert r.answer.strip()
    tools = {e.detail.get("tool") for e in r.trace if e.kind == "tool"}
    assert tools & {"explain_gene", "find_candidates"}


def test_llm_gate_decision_for_hubs(llm):
    reports = [GateReport("ranking_sanity", False, {"hub_share": 0.8, "known_leak": [],
                                                    "no_seed_neighbor": []}, [],
                          "8 of 10 candidates are hubs (hub share 0.80), so the ranking fails "
                          "the sanity gate.").to_dict(),
               GateReport("evidence_coverage", True, {"n_candidates": 10, "n_without_evidence": 1},
                          [], "9 of 10 candidates have literature evidence, so evidence "
                              "coverage passes.").to_dict()]
    cands = [{"gene": f"G{i}", "is_hub": i < 8} for i in range(10)]
    q = "Which candidate genes relate to neuroinflammation?"
    user = (f"Question: {q}\n\nGate reports:\n{_truncate(reports, 4000)}\n\n"
            f"Candidates:\n{_truncate(cands, 3000)}")
    dec = llm.structured("orchestrator", ORCHESTRATOR_GATE, user, GateDecision)
    print("gate action:", dec.action, "-", dec.reason)
    assert dec.action in {"rerank_degree_normalised", "exclude_hubs"}


def test_llm_critic_rejects_unsupported_claim(real_kb, llm):
    gene = "SRC"
    packet = packet_for(real_kb, gene)
    assert packet["pmids"], "SRC has no evidence papers"
    card = HypothesisCard(
        gene=gene, chain=["APP", gene],
        rationale=f"{gene} interacts with APP in the network.",
        graph_evidence=[f"{gene} has a STRING interaction with APP"],
        claims=[Claim(text=f"This paper shows that {gene} knockout fully cures Alzheimer's "
                           "disease in human patients.", citations=[packet["pmids"][0]])],
        uncertainty="Not validated experimentally.")
    v = critique(llm, Budget(), card, packet)
    print("critic verdict:", v.verdict, v.problems)
    assert v.verdict != "accept"


def test_llm_end_to_end_cost(real_kb, llm):
    budget = Budget()
    r = answer_question("Which candidate genes relate to neuroinflammation?", real_kb, llm, budget)
    print(f"LLM calls: {budget.llm_calls}, tool calls: {budget.tool_calls}")
    print(r.answer.encode("ascii", "replace").decode())
    assert r.error is None
    assert budget.llm_calls <= 16
    assert len(r.cards) >= 1
    allowed = {p for c in r.cards for p in packet_for(real_kb, c.gene)["pmids"]}
    live = any(e.detail.get("tool") == "search_literature" for e in r.trace)
    if live:
        blob = json.dumps([e.detail for e in r.trace], default=str)
        allowed |= {p for p in r.cited_pmids if p in blob}
    assert set(r.cited_pmids) <= allowed, set(r.cited_pmids) - allowed
