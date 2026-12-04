from alzgraph.agents import prompts


def test_for_disease_replaces_every_alzheimer_mention():
    p = prompts.for_disease("Parkinson disease", "MONDO_0005180")
    for text in (p.plan, p.gate, p.answer, p.hypothesis, p.critic, p.refusal):
        assert "Alzheimer" not in text and "MONDO_0004975" not in text
        assert "{disease" not in text
    assert "Parkinson disease" in p.plan and "Parkinson disease" in p.refusal
    assert "MONDO_0005180" in p.plan


def test_alzheimer_constants_unchanged():
    assert prompts.REFUSAL_TEXT == prompts.for_disease("Alzheimer's disease").refusal
    assert prompts.ORCHESTRATOR_PLAN == prompts.for_disease("Alzheimer's disease").plan
    assert "MONDO_0004975" in prompts.ORCHESTRATOR_PLAN


def test_refusal_uses_kb_disease(tiny_kb):  # tiny_kb disease name is "Test disease"
    from alzgraph.agents.graph import answer_question
    from alzgraph.agents.schemas import Plan
    from tests.agents.fakes import FakeLLM
    fake = FakeLLM({"orchestrator": [Plan(in_scope=False, refusal_reason="x", language="English",
                                          steps=[], focus_genes=[])]})
    r = answer_question("Tell me about diabetes", tiny_kb, fake)
    assert r.answer == prompts.for_disease("Test disease").refusal


def test_plan_prompt_names_both_pathway_sources():
    plan = prompts.ORCHESTRATOR_PLAN
    assert "Reactome or KEGG pathways" in plan
    assert "R-HSA-" in plan and "hsa04010" in plan
