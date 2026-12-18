import json

import pytest

from alzgraph.agents import graph as graph_mod
from alzgraph.agents import run as run_mod
from alzgraph.agents import tools as tools_mod
from alzgraph.agents.gates import GateReport
from alzgraph.agents.graph import (INTERNAL_ERROR_TEXT, SORRY_TEXT, STOP_LINE, answer_question,
                                   plan_question)
from alzgraph.agents.llm import Budget
from alzgraph.agents.prompts import for_disease

REFUSAL_TEXT = for_disease("Test disease").refusal
from alzgraph.agents.schemas import (Claim, CriticVerdict, FinalAnswer, GateDecision,
                                     HypothesisCard, Plan, ToolCall)
from tests.agents.fakes import FakeLLM

TOP3 = ["P3", "P4", "P5"]  # top 3 candidates of the tiny fixture


def _step(tool, **kw):
    base = dict(keywords=None, gene=None, gene_b=None, pathway_id=None, exclude_hubs=None)
    return ToolCall(tool=tool, **{**base, **kw})


def _plan(steps=None, focus=None, in_scope=True):
    return Plan(in_scope=in_scope, refusal_reason=None if in_scope else "off topic",
                language="English", steps=steps if steps is not None else [_step("find_candidates")],
                focus_genes=focus or [])


def _card(gene="X", claims=None):
    return HypothesisCard(gene=gene, chain=["S0", gene], rationale=f"why {gene}",
                          graph_evidence=["g"], claims=claims or [], uncertainty="u")


def _verdict(v="accept", problems=None, query=None):
    return CriticVerdict(gene="X", verdict=v, problems=problems or [], literature_query=query)


def _final(text="answer text", pmids=None):
    return FinalAnswer(answer=text, cited_pmids=pmids or [])


def _pass(name):
    return lambda kb, cands: GateReport(name, True, {}, [], "ok")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    calls = []

    def fake_search(gene, topic, disease_name, k=5, disease_query=None):
        calls.append((gene, topic, k))
        return [{"pmid": f"9{len(calls)}", "year": "2021", "title": "extra",
                 "abstract": "extra abstract"}]
    monkeypatch.setattr(graph_mod, "search_literature", fake_search)
    return calls


@pytest.fixture
def gates_pass(monkeypatch):
    monkeypatch.setattr(graph_mod, "ranking_sanity", _pass("ranking_sanity"))
    monkeypatch.setattr(graph_mod, "evidence_coverage", _pass("evidence_coverage"))


def _first_steps(trace):
    out = []
    for ev in trace:
        if not out or out[-1] != ev.step:
            out.append(ev.step)
    seen, order = set(), []
    for s in out:
        if s not in seen:
            seen.add(s)
            order.append(s)
    return order


def test_happy_path_trace_order(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final()],
                    "hypothesis": [_card(), _card(), _card()],
                    "critic": [_verdict()] * 3})
    budget = Budget()
    result = answer_question("Which genes?", tiny_kb, fake, budget)
    assert result.error is None and not result.stopped_by_budget
    assert _first_steps(result.trace) == ["plan", "run_tools", "gate", "hypothesize",
                                          "critique", "compose", "finish"]
    assert len(result.cards) == 3
    assert [c.gene for c in result.cards] == TOP3
    assert result.answer == "answer text" and result.language == "English"
    assert budget.llm_calls == 8 == len(fake.calls)
    kinds = {ev.kind for ev in result.trace}
    assert {"llm", "tool", "gate", "verdict"} <= kinds
    json.dumps([ev.detail for ev in result.trace])  # JSON-serialisable
    assert all(isinstance(ev.ms, int) for ev in result.trace)


def test_out_of_scope_skips_tools(tiny_kb):
    fake = FakeLLM({"orchestrator": [_plan(in_scope=False)]})
    result = answer_question("Best pizza?", tiny_kb, fake)
    assert result.answer == REFUSAL_TEXT
    assert not [ev for ev in result.trace if ev.kind == "tool"]
    assert len(fake.calls) == 1 and result.cards == [] and result.cited_pmids == []
    assert result.trace[-1].step == "finish"


def test_gate_failure_triggers_decision(tiny_kb, monkeypatch):
    real_fc = tools_mod.find_candidates

    def hubby(kb, keywords=None, method=None, exclude_hubs=False, k=10):
        res = real_fc(kb, keywords, method=method, exclude_hubs=exclude_hubs, k=k)
        for c in res["candidates"]:
            c["is_hub"] = True
        return res
    monkeypatch.setitem(tools_mod.TOOLS, "find_candidates", hubby)
    monkeypatch.setattr(graph_mod, "ranking_sanity",
                        lambda kb, c: GateReport("ranking_sanity", False, {}, [], "bad"))
    monkeypatch.setattr(graph_mod, "evidence_coverage", _pass("evidence_coverage"))
    fake = FakeLLM({"orchestrator": [_plan(), GateDecision(action="exclude_hubs", reason="hubs"),
                                     _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.error is None
    decisions = [ev for ev in result.trace if ev.kind == "decision"]
    assert len(decisions) == 1 and decisions[0].step == "decide"
    assert decisions[0].detail["action"] == "exclude_hubs"
    assert decisions[0].detail["n_hubs"] == 0 and decisions[0].detail["candidates"]
    assert _first_steps(result.trace)[:5] == ["plan", "run_tools", "gate", "decide",
                                              "hypothesize"]
    assert len(result.cards) == 3


def test_revision_loop_capped(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final("composed")],
                    "hypothesis": [_card()] * 9,
                    "critic": [_verdict("revise", ["claim is overstated"])] * 9})
    result = answer_question("Which genes?", tiny_kb, fake, Budget(max_llm_calls=50))
    assert result.error is None and not result.stopped_by_budget
    hyp_users = [u for role, u, _ in fake.calls if role == "hypothesis"]
    for g in TOP3:
        assert sum(f"Gene: {g}\n" in u for u in hyp_users) == 3
    assert sum("claim is overstated" in u for u in hyp_users) == 6
    assert result.cards == []
    assert result.answer == "composed"
    dropped = [ev for ev in result.trace if ev.kind == "error" and "dropped_card" in ev.detail]
    assert sorted(ev.detail["dropped_card"] for ev in dropped) == TOP3


def test_need_more_evidence_fetches_literature(tiny_kb, gates_pass, no_network):
    fake = FakeLLM({"orchestrator": [_plan(steps=[], focus=["p0"]), _final()],
                    "hypothesis": [_card(), _card()],
                    "critic": [_verdict("need_more_evidence", ["missing"], "tau"),
                               _verdict()]})
    result = answer_question("Tell me about P0", tiny_kb, fake)
    assert result.error is None
    assert no_network == [("P0", "tau", 5)]
    second = [u for role, u, _ in fake.calls if role == "hypothesis"][1]
    assert "extra abstract" in second and "missing" in second
    assert [c.gene for c in result.cards] == ["P0"]


def test_unknown_focus_gene_dropped(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(steps=[], focus=["NOPE", "P0"]), _final()],
                    "hypothesis": [_card()], "critic": [_verdict()]})
    result = answer_question("NOPE and P0?", tiny_kb, fake)
    assert result.error is None
    assert any(ev.kind == "error" and ev.detail == {"dropped_gene": "NOPE"}
               for ev in result.trace)
    assert [c.gene for c in result.cards] == ["P0"]


def test_no_targets_goes_to_compose(tiny_kb):
    fake = FakeLLM({"orchestrator": [_plan(steps=[_step("explain_gene", gene="P0")]),
                                     _final("explained")]})
    result = answer_question("Explain P0", tiny_kb, fake)
    assert result.error is None and result.answer == "explained"
    steps = _first_steps(result.trace)
    assert "hypothesize" not in steps and "critique" not in steps
    assert "explain_gene" in [u for r, u, _ in fake.calls if r == "orchestrator"][1]


def test_step_with_missing_args_is_skipped(tiny_kb):
    fake = FakeLLM({"orchestrator": [_plan(steps=[_step("explain_gene")]), _final()]})
    result = answer_question("Explain", tiny_kb, fake)
    assert result.error is None
    assert any(ev.step == "run_tools" and ev.kind == "error" for ev in result.trace)
    assert not [ev for ev in result.trace if ev.kind == "tool"]


def test_budget_stop(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    budget = Budget(max_llm_calls=3)
    result = answer_question("Which genes?", tiny_kb, fake, budget)
    assert result.stopped_by_budget is True
    assert result.answer.endswith(STOP_LINE)
    assert budget.llm_calls == 3 == len(fake.calls)
    assert any(ev.kind == "budget" and ev.step == "hypothesize" for ev in result.trace)
    assert result.trace[-1].step == "finish"


def test_budget_stop_keeps_accepted_cards(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake, Budget(max_llm_calls=5))
    assert result.stopped_by_budget is True
    assert [c.gene for c in result.cards] == ["P3"]
    assert result.answer == f"P3: why X\n\n{graph_mod.IN_SILICO_LINE}\n{STOP_LINE}"


def test_llm_error_becomes_answer(tiny_kb):
    fake = FakeLLM({"orchestrator": [RuntimeError("rate limit")]})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.error == "RuntimeError: rate limit"
    assert result.answer == SORRY_TEXT
    assert any(ev.kind == "error" and ev.step == "plan" for ev in result.trace)
    assert result.trace[-1].step == "finish" and result.language == "English"


def test_compose_strips_unverified_pmids(tiny_kb):
    fake = FakeLLM({"orchestrator": [
        _plan(steps=[], focus=["P0"]),
        _final("P0 may matter (PMID:1) [PMID:12345] [network:0.3].", ["1", "12345"])],
        "hypothesis": [_card(claims=[Claim(text="a", citations=["1"])])],
        "critic": [_verdict()]})
    result = answer_question("P0?", tiny_kb, fake)
    assert result.error is None
    assert result.cited_pmids == ["1"]
    assert "12345" not in result.answer and "network:0.3" not in result.answer
    assert "PMID:1" in result.answer
    errs = [ev for ev in result.trace if ev.kind == "error" and ev.step == "compose"]
    assert errs and "12345" in json.dumps(errs[0].detail)


def test_plan_question_truncates_steps():
    fake = FakeLLM({"orchestrator": [_plan(steps=[_step("search_pathways", keywords=["a"])] * 6)]})
    budget = Budget()
    plan = plan_question("q", fake, budget)
    assert len(plan.steps) == 4 and budget.llm_calls == 1


def test_cli_runs_with_fake(tiny_kb, monkeypatch, capsys, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final("cli answer")],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    monkeypatch.setattr(run_mod, "load_kb", lambda path=None: tiny_kb)
    monkeypatch.setattr(run_mod, "OpenAILLM", lambda: fake)
    code = run_mod.main(["ask", "Which genes?", "--trace"])
    out = capsys.readouterr().out
    assert code == 0
    assert "cli answer" in out and "PMIDs:" in out and "finish" in out


def test_cli_missing_snapshot_exits_2(monkeypatch, capsys, tmp_path):
    code = run_mod.main(["ask", "q", "--snapshot", str(tmp_path / "missing.zip")])
    assert code == 2
    assert "Snapshot not found" in capsys.readouterr().err


def test_focus_gene_outside_ppi_gets_card(tiny_kb, gates_pass):
    assert "Q0" in tiny_kb.G and "Q0" not in tiny_kb.A.H
    fake = FakeLLM({"orchestrator": [_plan(steps=[], focus=["Q0"]), _final()],
                    "hypothesis": [_card(claims=[Claim(text="a", citations=["2"])])],
                    "critic": [_verdict()]})
    result = answer_question("Why Q0?", tiny_kb, fake)
    assert result.error is None and result.answer == "answer text"
    assert [c.gene for c in result.cards] == ["Q0"]
    hyp_user = [u for r, u, _ in fake.calls if r == "hypothesis"][0]
    assert "R-HSA-1" in hyp_user and "Q0 in AD." in hyp_user
    systems = {r: s for r, _, s in fake.calls}
    assert "Test disease" in systems["hypothesis"] and "Test disease" in systems["critic"]
    assert "Alzheimer" not in systems["hypothesis"] + systems["critic"]


def test_internal_error_has_own_text(tiny_kb, monkeypatch):
    def boom(kb, cands):
        raise ValueError("bad gate")
    monkeypatch.setattr(graph_mod, "ranking_sanity", boom)
    fake = FakeLLM({"orchestrator": [_plan()]})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.answer == INTERNAL_ERROR_TEXT
    assert result.error and "bad gate" in result.error
    assert any(ev.kind == "error" and ev.step == "gate" for ev in result.trace)


def test_compose_allows_only_claim_cited_pmids(tiny_kb, gates_pass, no_network):
    # the live search adds PMID 91 to P0's packet, but no accepted claim cites it
    fake = FakeLLM({"orchestrator": [
        _plan(steps=[], focus=["P0"]),
        _final("P0 (PMID:1) and more (PMID 91).", ["1", "91"])],
        "hypothesis": [_card(claims=[Claim(text="a", citations=["1"])])] * 2,
        "critic": [_verdict("need_more_evidence", ["missing"], "tau"), _verdict()]})
    result = answer_question("P0?", tiny_kb, fake)
    assert result.error is None and no_network
    assert result.cited_pmids == ["1"]
    assert "PMID:1" in result.answer and "91" not in result.answer


@pytest.mark.parametrize("question, expected", [
    ("", graph_mod.EMPTY_QUESTION_TEXT),
    ("   \n\t", graph_mod.EMPTY_QUESTION_TEXT),
    ("x" * (graph_mod.MAX_QUESTION_CHARS + 1), graph_mod.LONG_QUESTION_TEXT),
])
def test_question_guard_makes_no_llm_calls(tiny_kb, question, expected):
    fake = FakeLLM({})
    budget = Budget()
    result = answer_question(question, tiny_kb, fake, budget)
    assert result.answer == expected
    assert fake.calls == [] and budget.llm_calls == 0
    assert result.trace and result.trace[0].step == "guard"
    assert graph_mod.LONG_QUESTION_TEXT == \
        "Please ask a shorter question (at most 2000 characters)."
    assert graph_mod.EMPTY_QUESTION_TEXT == "Please type a question."


def test_question_at_limit_is_answered(tiny_kb):
    fake = FakeLLM({"orchestrator": [_plan(in_scope=False)]})
    result = answer_question("x" * graph_mod.MAX_QUESTION_CHARS, tiny_kb, fake)
    assert result.answer == REFUSAL_TEXT and len(fake.calls) == 1


def test_focus_genes_capped(tiny_kb, gates_pass):
    focus = ["P0", "P1", "P2", "P3", "P4"]
    fake = FakeLLM({"orchestrator": [_plan(steps=[], focus=focus), _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Five genes?", tiny_kb, fake)
    assert result.error is None
    assert [c.gene for c in result.cards] == ["P0", "P1", "P2"]
    dropped = [ev.detail for ev in result.trace if ev.detail.get("reason") == "limit"]
    assert dropped == [{"dropped_gene": "P3", "reason": "limit"},
                       {"dropped_gene": "P4", "reason": "limit"}]
    from alzgraph.agents.prompts import ORCHESTRATOR_PLAN
    assert "at most 3 focus_genes" in ORCHESTRATOR_PLAN


def test_compose_sees_candidates_after_decision(tiny_kb, monkeypatch):
    monkeypatch.setattr(graph_mod, "ranking_sanity",
                        lambda kb, c: GateReport("ranking_sanity", False, {}, [], "bad"))
    monkeypatch.setattr(graph_mod, "evidence_coverage", _pass("evidence_coverage"))
    fake = FakeLLM({"orchestrator": [_plan(), GateDecision(action="exclude_hubs", reason="hubs"),
                                     _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.error is None
    compose_user = [u for r, u, _ in fake.calls if r == "orchestrator"][-1]
    assert "Candidates after gate decision" in compose_user
    after = [ev for ev in result.trace if ev.kind == "decision"][0].detail["candidates"]
    section = compose_user.split("Candidates after gate decision")[1]
    assert all(g in section for g in after)


def test_no_paper_target_fetches_literature_once(tiny_kb, gates_pass, no_network):
    # P3, P4, P5 have no evidence papers in the tiny fixture
    fake = FakeLLM({"orchestrator": [_plan(), _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    budget = Budget()
    result = answer_question("Which genes?", tiny_kb, fake, budget)
    assert result.error is None
    assert sorted(no_network) == [(g, None, graph_mod.FETCH_K) for g in TOP3]
    assert budget.tool_calls == 1 + 3
    hyp = [u for r, u, _ in fake.calls if r == "hypothesis"]
    assert all("extra abstract" in u for u in hyp)
    fetches = [ev.detail for ev in result.trace
               if ev.kind == "tool" and ev.detail.get("tool") == "search_literature"]
    assert len(fetches) == 3 and all(f["reason"] == "no_papers" for f in fetches)


def test_target_with_papers_does_not_fetch(tiny_kb, gates_pass, no_network):
    fake = FakeLLM({"orchestrator": [_plan(steps=[], focus=["P0"]), _final()],
                    "hypothesis": [_card()], "critic": [_verdict()]})
    result = answer_question("P0?", tiny_kb, fake)
    assert result.error is None and no_network == []


def test_fetch_more_literature_decision(tiny_kb, monkeypatch, no_network):
    monkeypatch.setattr(graph_mod, "ranking_sanity", _pass("ranking_sanity"))
    monkeypatch.setattr(graph_mod, "evidence_coverage",
                        lambda kb, c: GateReport("evidence_coverage", False, {}, [], "thin"))
    fake = FakeLLM({"orchestrator": [_plan(),
                                     GateDecision(action="fetch_more_literature", reason="thin"),
                                     _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.error is None
    dec = [ev for ev in result.trace if ev.kind == "decision"]
    assert dec[0].detail["action"] == "fetch_more_literature"
    # one fetch per target from the decision, none repeated by the no-paper fetch
    assert sorted(no_network) == [(g, None, graph_mod.FETCH_K) for g in TOP3]
    assert all("extra abstract" in u for r, u, _ in fake.calls if r == "hypothesis")
    assert len(result.cards) == 3


def test_budget_stop_has_in_silico_line(tiny_kb, gates_pass):
    fake = FakeLLM({"orchestrator": [_plan(), _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake, Budget(max_llm_calls=3))
    assert result.stopped_by_budget
    assert result.answer.endswith(f"{graph_mod.IN_SILICO_LINE}\n{STOP_LINE}")
    assert graph_mod.IN_SILICO_LINE == ("These are in-silico hypotheses from a knowledge graph, "
                                        "not clinical findings.")


def test_error_text_is_short_and_redacted(tiny_kb):
    key = "sk-proj-ABCdef_123-456789"
    fake = FakeLLM({"orchestrator": [RuntimeError(f"bad key {key} " + "x" * 300)]})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.answer == SORRY_TEXT
    assert result.error.startswith("RuntimeError: bad key sk-*** ")
    assert len(result.error) <= len("RuntimeError: ") + 120
    blob = json.dumps([ev.detail for ev in result.trace]) + result.error
    assert "ABCdef" not in blob
    errs = [ev.detail["error"] for ev in result.trace if ev.kind == "error"]
    assert errs == [result.error]


def test_summary_for_explain_gene(tiny_kb):
    res = tools_mod.explain_gene(tiny_kb, "P0")
    s = graph_mod._summary(res)
    assert s["gene"] == "P0" and s["role"] == res["role"] and s["rank"] == res["rank"]
    assert "n_pathways" not in s


def test_real_gates_on_tiny_kb(tiny_kb):
    # no gate monkeypatching: tiny candidates mostly lack papers, so evidence coverage fails
    fake = FakeLLM({"orchestrator": [_plan(),
                                     GateDecision(action="answer_with_caveat", reason="thin"),
                                     _final("caveated")],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake)
    assert result.error is None and result.answer == "caveated"
    gates = {ev.detail["name"]: ev.detail for ev in result.trace if ev.kind == "gate"}
    assert set(gates) == {"ranking_sanity", "evidence_coverage"}
    assert gates["evidence_coverage"]["passed"] is False
    assert gates["evidence_coverage"]["metrics"]["n_candidates"] == len(tiny_kb.A.novel) == 8
    assert "hub_share" in gates["ranking_sanity"]["metrics"]
    dec = [ev.detail for ev in result.trace if ev.kind == "decision"]
    assert [d["action"] for d in dec] == ["answer_with_caveat"]
    assert [c.gene for c in result.cards] == TOP3


def test_cli_corrupt_snapshot_exits_2(monkeypatch, capsys, tmp_path):
    bad = tmp_path / "bad.zip"
    bad.write_bytes(b"not a zip file")
    code = run_mod.main(["ask", "q", "--snapshot", str(bad)])
    assert code == 2
    err = capsys.readouterr().err
    assert "not a valid zip" in err and "Traceback" not in err


def test_decide_error_is_redacted(tiny_kb, monkeypatch):
    monkeypatch.setattr(graph_mod, "ranking_sanity",
                        lambda kb, c: GateReport("ranking_sanity", False, {}, [], "bad"))
    monkeypatch.setattr(graph_mod, "evidence_coverage", _pass("evidence_coverage"))
    monkeypatch.setattr(graph_mod, "apply_action",
                        lambda kb, action, prev, kw: {"error": "sk-abcdefghijk " + "x" * 300})
    fake = FakeLLM({"orchestrator": [_plan(),
                                     GateDecision(action="exclude_hubs", reason="hubs"),
                                     _final()],
                    "hypothesis": [_card()] * 3, "critic": [_verdict()] * 3})
    result = answer_question("Which genes?", tiny_kb, fake)
    errs = [ev.detail["error"] for ev in result.trace
            if ev.step == "decide" and ev.kind == "error"]
    assert len(errs) == 1
    assert "sk-***" in errs[0] and "abcdefghijk" not in errs[0] and len(errs[0]) <= 120


def test_focus_genes_skip_gate_decision(tiny_kb, monkeypatch):
    monkeypatch.setattr(graph_mod, "ranking_sanity",
                        lambda kb, c: GateReport("ranking_sanity", False, {}, [], "bad"))
    monkeypatch.setattr(graph_mod, "evidence_coverage",
                        lambda kb, c: GateReport("evidence_coverage", False, {}, [], "thin"))
    fake = FakeLLM({"orchestrator": [_plan(focus=["S0"]), _final()],
                    "hypothesis": [_card()], "critic": [_verdict()]})
    result = answer_question("Tell me about S0", tiny_kb, fake)
    assert result.error is None
    steps = _first_steps(result.trace)
    assert "gate" in steps and "decide" not in steps
    assert [r for r, _, _ in fake.calls].count("orchestrator") == 2


def test_language_override_forces_answer_language(tiny_kb):
    indo = _plan(in_scope=False).model_copy(update={"language": "Indonesian"})
    follow = answer_question("Gen apa?", tiny_kb, FakeLLM({"orchestrator": [indo]}))
    forced = answer_question("Gen apa?", tiny_kb, FakeLLM({"orchestrator": [indo]}),
                             language="English")
    assert follow.language == "Indonesian"
    assert forced.language == "English"
