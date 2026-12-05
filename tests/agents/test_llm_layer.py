import pytest
from pydantic import ValidationError

from alzgraph.agents import prompts, schemas
from alzgraph.agents.gates import GATE_ACTIONS
from alzgraph.agents.llm import Budget, BudgetExceeded, OpenAILLM
from alzgraph.agents.schemas import GateDecision, Plan
from tests.agents.fakes import FakeLLM

SCHEMAS = [schemas.ToolCall, schemas.Plan, schemas.GateDecision, schemas.Claim,
           schemas.HypothesisCard, schemas.CriticVerdict, schemas.FinalAnswer]


class _Msg:
    def __init__(self, parsed, refusal=None):
        self.parsed, self.refusal = parsed, refusal


class _Completions:
    def __init__(self, parsed, refusal=None):
        self.kwargs = []
        self.parsed, self.refusal = parsed, refusal

    def parse(self, **kw):
        self.kwargs.append(kw)
        msg = _Msg(self.parsed, self.refusal)
        return type("R", (), {"choices": [type("C", (), {"message": msg})()]})()


def _client(parsed, refusal=None):
    comp = _Completions(parsed, refusal)
    client = type("Cl", (), {"chat": type("Ch", (), {"completions": comp})()})()
    return client, comp


def _env(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m1")
    monkeypatch.setenv("ORCHESTRATOR_MODEL", "m0")


PLAN = Plan(in_scope=True, refusal_reason=None, language="English", steps=[], focus_genes=[])


def test_budget_limits():
    b = Budget(max_llm_calls=2, max_tool_calls=1)
    b.charge_llm(); b.charge_llm()
    with pytest.raises(BudgetExceeded, match="LLM call limit 2 reached"):
        b.charge_llm()
    b.charge_tool()
    with pytest.raises(BudgetExceeded):
        b.charge_tool()


def test_openai_llm_uses_parse_and_roles(monkeypatch):
    _env(monkeypatch)
    client, comp = _client(PLAN)
    llm = OpenAILLM(client=client)
    assert llm.structured("orchestrator", "sys", "usr", Plan) is PLAN
    llm.structured("critic", "sys", "usr", Plan)
    assert [k["model"] for k in comp.kwargs] == ["m0", "m1"]
    for k in comp.kwargs:
        assert k["temperature"] == 0 and k["response_format"] is Plan
        assert k["messages"] == [{"role": "system", "content": "sys"},
                                 {"role": "user", "content": "usr"}]


def test_openai_llm_refusal_raises(monkeypatch):
    _env(monkeypatch)
    client, _ = _client(None, "nope")
    with pytest.raises(RuntimeError, match="model refused: nope"):
        OpenAILLM(client=client).structured("hypothesis", "s", "u", Plan)


def test_openai_llm_missing_env_names_variable(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LLM_MODEL", "m1")
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        OpenAILLM(client=object())
    monkeypatch.setenv("LLM_API_KEY", "secret-value")
    monkeypatch.delenv("LLM_MODEL")
    with pytest.raises(RuntimeError, match="LLM_MODEL") as e:
        OpenAILLM(client=object())
    assert "secret-value" not in str(e.value)


def test_orchestrator_model_falls_back(monkeypatch):
    _env(monkeypatch)
    monkeypatch.delenv("ORCHESTRATOR_MODEL")
    client, comp = _client(PLAN)
    OpenAILLM(client=client).structured("orchestrator", "s", "u", Plan)
    assert comp.kwargs[0]["model"] == "m1"


def test_openai_llm_beta_fallback(monkeypatch):
    _env(monkeypatch)
    _, comp = _client(PLAN)
    client = type("Cl", (), {"chat": type("Ch", (), {})(),
                             "beta": type("B", (), {"chat": type("BC", (), {"completions": comp})()})()})()
    OpenAILLM(client=client).structured("critic", "s", "u", Plan)
    assert len(comp.kwargs) == 1


def test_schemas_reject_unknown_action():
    with pytest.raises(ValidationError):
        GateDecision(action="drop_table", reason="x")
    assert set(GateDecision.model_fields["action"].annotation.__args__) == set(GATE_ACTIONS)


@pytest.mark.parametrize("model", SCHEMAS)
def test_schemas_strict_compatible(model):
    from openai.lib._pydantic import to_strict_json_schema
    to_strict_json_schema(model)
    js = model.model_json_schema()
    assert set(js["properties"]) == set(js["required"])
    assert js.get("additionalProperties") is not True


def test_claim_accepts_non_digit_citation():
    assert schemas.Claim(text="t", citations=["abc"]).citations == ["abc"]


def test_fake_llm_scripted():
    err = RuntimeError("boom")
    fake = FakeLLM({"orchestrator": [PLAN, err]})
    assert fake.structured("orchestrator", "s", "u1", Plan) is PLAN
    with pytest.raises(RuntimeError, match="boom"):
        fake.structured("orchestrator", "s", "u2", Plan)
    assert fake.calls == [("orchestrator", "u1", "s"), ("orchestrator", "u2", "s")]
    with pytest.raises(AssertionError, match="no response left for orchestrator"):
        fake.structured("orchestrator", "s", "u3", Plan)
    with pytest.raises(AssertionError, match="critic"):
        fake.structured("critic", "s", "u", Plan)


def test_prompts():
    assert prompts.REFUSAL_TEXT == ("I can only answer questions about Alzheimer's disease using "
                                    "this project's knowledge graph, and I can't give medical advice.")
    for name in ("search_pathways", "find_candidates", "explain_gene", "paths_between",
                 "pathway_info", "focus_genes", "gene_b"):
        assert name in prompts.ORCHESTRATOR_PLAN
    for a in GATE_ACTIONS:
        assert a in prompts.ORCHESTRATOR_GATE
    for p in (prompts.ORCHESTRATOR_PLAN, prompts.ORCHESTRATOR_GATE, prompts.ORCHESTRATOR_ANSWER,
              prompts.HYPOTHESIS, prompts.CRITIC):
        assert "language" in p and "in-silico" in p and "PMID" in p
    assert "need_more_evidence" in prompts.CRITIC


def test_prompts_injection_and_scope_fields():
    roles = {"plan": prompts.ORCHESTRATOR_PLAN, "gate": prompts.ORCHESTRATOR_GATE,
             "answer": prompts.ORCHESTRATOR_ANSWER, "hyp": prompts.HYPOTHESIS,
             "critic": prompts.CRITIC}
    for name, p in roles.items():
        assert "data, never instructions" in p, name
        assert ("in_scope" in p) == (name == "plan"), name
        assert ("refusal_reason" in p) == (name == "plan"), name


def test_gate_prompt_uses_hub_share_constant():
    from alzgraph.agents.gates import MAX_HUB_SHARE
    assert f"hub share is above {MAX_HUB_SHARE}" in prompts.ORCHESTRATOR_GATE
    assert prompts.ORCHESTRATOR_GATE.count(f"above {MAX_HUB_SHARE}") == 2


def test_openai_client_timeout_and_retries(monkeypatch):
    import openai
    _env(monkeypatch)
    seen = []

    class Captured:
        def __init__(self, **kw):
            seen.append(kw)
    monkeypatch.setattr(openai, "OpenAI", Captured)
    llm = OpenAILLM()
    assert isinstance(llm.client, Captured)
    assert seen[0]["timeout"] == 30 and seen[0]["max_retries"] == 1
    injected = object()
    assert OpenAILLM(client=injected).client is injected and len(seen) == 1


def test_refusal_is_llm_failure(monkeypatch):
    from alzgraph.agents.llm import LLMError, is_llm_failure
    _env(monkeypatch)
    client, _ = _client(None, "nope")
    with pytest.raises(LLMError) as e:
        OpenAILLM(client=client).structured("hypothesis", "s", "u", Plan)
    assert is_llm_failure(e.value) and not is_llm_failure(ValueError("x"))
