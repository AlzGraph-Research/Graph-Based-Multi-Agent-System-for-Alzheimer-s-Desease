"""The Orchestrator's automatic fetch-more round after a collection whose data gates fail."""
from openai.lib._pydantic import to_strict_json_schema

from alzgraph.agents.schemas import CollectDecision
from alzgraph.pipeline import collect
from alzgraph.pipeline.collect import collect_version
from alzgraph.pipeline.settings import CollectSettings

from tests.agents.fakes import FakeLLM
from tests.conftest import DID
from tests.pipeline.test_collect import _new, calls, fake_steps, store  # noqa: F401


def _decide(action="fetch_more", agent="string", params=None, reason="too few interactions"):
    return CollectDecision(action=action, agent=agent,
                           params={"partners_per_seed": 20} if params is None else params,
                           reason=reason)


def _run(store, meta, llm=None):
    events = []
    out = collect_version(store, DID, meta.version, events.append, llm=llm)
    return out, events


def _of(events, kind):
    return [e for e in events if e["type"] == kind]


def test_auto_round_creates_child_version_once(store, fake_steps, calls):
    llm = FakeLLM({"orchestrator": [_decide(), _decide(params={"partners_per_seed": 30})]})
    parent, events = _run(store, _new(store), llm)

    assert parent.status == "done", parent.error
    assert not all(g["passed"] for g in parent.gates)  # the tiny data fails a gate
    versions = store.versions(DID)
    assert [v.version for v in versions] == [1, 2]
    child = versions[1]
    assert child.status == "done", child.error
    assert child.trigger == "auto" and child.parent == 1
    assert child.settings == {**CollectSettings().to_dict(), "partners_per_seed": 20}
    assert child.changed == {"partners_per_seed": [CollectSettings().partners_per_seed, 20]}
    assert store.get(DID, 1).status == "done"
    assert store.default_version(DID).version == 2
    assert not all(g["passed"] for g in child.gates)  # its gates fail too ...
    assert len(llm.calls) == 1                        # ... but there is no second round

    role, user, system = llm.calls[0]
    assert role == "orchestrator" and system == collect.for_disease("Test disease").collect
    assert "enough_seeds" in user and "partners_per_seed" in user

    # the decision and the child are in the parent's trace, before its `finished` event
    decision, = _of(events, "decision")
    assert decision == {"type": "decision", "accepted": True, "action": "fetch_more",
                        "agent": "string", "params": {"partners_per_seed": 20},
                        "reason": "too few interactions"}
    assert _of(events, "child") == [{"type": "child", "version": 2}]
    assert events[-1]["type"] == "finished" and events[-1]["status"] == "done"
    # the child has its own trace, which says the automatic round was used
    child_events = store.events(DID, 2)
    assert child_events[-1]["type"] == "finished"
    assert any(e["type"] == "note" for e in child_events)
    assert not _of(child_events, "decision")


def test_auto_round_ignores_invalid_params(store, fake_steps):
    # papers_per_gene belongs to the pubmed agent, not to string
    llm = FakeLLM({"orchestrator": [_decide(params={"papers_per_gene": 9})]})
    parent, events = _run(store, _new(store), llm)

    assert parent.status == "done"
    assert [v.version for v in store.versions(DID)] == [1]
    decision, = _of(events, "decision")
    assert decision["accepted"] is False and "papers_per_gene" in decision["reason"]
    assert not _of(events, "child")


def test_auto_round_ignores_out_of_range_and_noop_params(store, fake_steps):
    for params in ({"partners_per_seed": 500},
                   {"partners_per_seed": CollectSettings().partners_per_seed}, {}):
        llm = FakeLLM({"orchestrator": [_decide(params=params)]})
        meta = _new(store)
        parent, events = _run(store, meta, llm)
        assert parent.status == "done"
        decision, = _of(events, "decision")
        assert decision["accepted"] is False, params
    assert all(v.trigger == "user" for v in store.versions(DID))


def test_accept_makes_no_child(store, fake_steps):
    llm = FakeLLM({"orchestrator": [_decide(action="accept", agent=None, params={},
                                            reason="good enough")]})
    parent, events = _run(store, _new(store), llm)
    assert parent.status == "done"
    assert [v.version for v in store.versions(DID)] == [1]
    decision, = _of(events, "decision")
    assert decision["accepted"] is True and decision["action"] == "accept"
    assert not _of(events, "child")


def test_llm_failure_never_fails_the_parent(store, fake_steps):
    llm = FakeLLM({"orchestrator": [TimeoutError("the model took too long")]})
    parent, events = _run(store, _new(store), llm)
    assert parent.status == "done"
    assert [v.version for v in store.versions(DID)] == [1]
    decision, = _of(events, "decision")
    assert decision["accepted"] is False and "TimeoutError" in decision["reason"]


def test_failed_child_leaves_the_parent_default(store, fake_steps, monkeypatch):
    llm = FakeLLM({"orchestrator": [_decide()]})
    real = collect.step_string

    def boom(*a, **kw):
        if store.get(DID, 2) is not None:
            raise RuntimeError("STRING is down")
        return real(*a, **kw)
    monkeypatch.setattr(collect, "step_string", boom)
    parent, _ = _run(store, _new(store), llm)
    assert parent.status == "done"
    assert store.get(DID, 2).status == "failed"
    assert store.default_version(DID).version == 1


def test_no_llm_no_auto_round(store, fake_steps):
    parent, events = _run(store, _new(store))
    assert parent.status == "done"
    assert [v.version for v in store.versions(DID)] == [1]
    assert not _of(events, "decision")
    note, = _of(events, "note")
    assert "no language model" in note["message"].lower()


def test_collect_prompt_is_disease_generic_and_lists_the_ranges():
    prompt = collect.for_disease("Parkinson disease").collect
    assert "Parkinson disease" in prompt and "Alzheimer" not in prompt
    assert "partners_per_seed: int from 5 to 50" in prompt
    assert "seed_min_score: float from 0.05 to 1.0" in prompt
    assert all(gate in prompt for gate in ("enough_seeds", "ppi_density", "pathway_coverage",
                                           "literature_coverage"))


def test_collect_decision_schema_is_strict_compatible():
    schema = to_strict_json_schema(CollectDecision)
    params = schema["properties"]["params"]
    assert params["additionalProperties"] is False
    assert set(params["properties"]) == set().union(*collect.FETCH_MORE.values())
    assert CollectDecision.model_validate_json(
        '{"action": "fetch_more", "agent": "pathways", "reason": "r", "params": '
        '{"seed_min_score": null, "max_seeds": null, "partners_per_seed": null, '
        '"string_min_score": null, "include_kegg": true, "refresh": null, '
        '"papers_per_gene": null}}').params == {"include_kegg": True}


def test_echoed_current_values_are_dropped(store, fake_steps):
    # the model also repeats papers_per_gene (a pubmed field) at its current value
    llm = FakeLLM({"orchestrator": [_decide(params={
        "partners_per_seed": 20, "papers_per_gene": CollectSettings().papers_per_gene,
        "refresh": False})]})
    _run(store, _new(store), llm)
    child = store.get(DID, 2)
    assert child.trigger == "auto"
    assert child.changed == {"partners_per_seed": [CollectSettings().partners_per_seed, 20]}


def test_llm_errors_are_redacted_in_log_and_trace(store, fake_steps, monkeypatch, caplog):
    monkeypatch.setenv("LLM_API_KEY", "plainsecretvalue42")
    llm = FakeLLM({"orchestrator": [RuntimeError(
        "auth failed for plainsecretvalue42, sk-proj-abcdef123456 and Bearer abc.def-ghi")]})
    _, events = _run(store, _new(store), llm)
    decision, = _of(events, "decision")
    text = decision["reason"] + caplog.text
    assert "RuntimeError" in decision["reason"] and "auth failed" in caplog.text
    for secret in ("plainsecretvalue42", "sk-proj-abcdef123456", "abc.def-ghi"):
        assert secret not in text
