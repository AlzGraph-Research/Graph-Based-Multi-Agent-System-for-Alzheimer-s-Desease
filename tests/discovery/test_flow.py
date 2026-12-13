import pytest

from alzgraph.agents.gates import GateReport
from alzgraph.agents.llm import Budget
from alzgraph.agents.schemas import Abstract, Claim, CriticVerdict, HypothesisCard
from alzgraph.discovery import flow as flow_mod
from alzgraph.discovery.flow import discover
from alzgraph.discovery.schemas import Focus
from tests.agents.fakes import FakeLLM

TOP3 = ["P3", "P4", "P5"]  # top candidates of the tiny fixture
PAPER = {"pmid": "1", "year": "2021", "title": "t", "abstract": "abstract one"}


def _pass(name):
    return lambda kb, cands: GateReport(name, True, {}, [], "ok")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(flow_mod, "search_literature", lambda *a, **k: [])
    monkeypatch.setattr(flow_mod, "ranking_sanity", _pass("ranking_sanity"))
    monkeypatch.setattr(flow_mod, "evidence_coverage", _pass("evidence_coverage"))


def _card(gene="X", cite=False):
    claims = [Claim(text="supported", citations=["1"])] if cite else []
    return HypothesisCard(gene=gene, chain=["S0", gene], rationale=f"why {gene}",
                          graph_evidence=["g"], claims=claims, uncertainty="u")


def _verdict(v="accept", problems=None, query=None):
    return CriticVerdict(gene="X", verdict=v, problems=problems or [], literature_query=query)


def test_discover_accepts_cards_and_cites_only_accepted(tiny_kb, monkeypatch):
    monkeypatch.setattr(flow_mod, "search_literature", lambda *a, **k: [PAPER])
    fake = FakeLLM({
        "hypothesis": [_card(cite=True)] * 2,
        "critic": [_verdict()] * 2,
        "orchestrator": [Abstract(text="Finding (PMID: 1) and a forged one (PMID: 99999999).",
                                  cited_pmids=["1", "99999999"])]})
    r = discover(tiny_kb, fake, Focus(n_candidates=3, n_cards=2))
    assert r.error is None and not r.stopped_by_budget
    assert [c.gene for c in r.cards] == TOP3[:2]
    assert r.cited_pmids == ["1"]
    assert "99999999" not in r.abstract and "1" in r.abstract


def test_discover_respects_focus_method_and_k(tiny_kb):
    fake = FakeLLM({"orchestrator": [Abstract(text="ok", cited_pmids=[])]})
    r = discover(tiny_kb, fake, Focus(method="sp", n_candidates=3, n_cards=0))
    assert r.candidates["method"] == "sp"
    assert len(r.candidates["candidates"]) == 3
    assert len(fake.calls) == 1


def test_discover_no_match_gives_empty_report(tiny_kb):
    fake = FakeLLM({})
    r = discover(tiny_kb, fake, Focus(keywords=["zzz"]))
    assert r.cards == [] and "zzz" in r.abstract and len(fake.calls) == 0


def test_discover_unknown_method_errors_without_llm(tiny_kb):
    fake = FakeLLM({})
    r = discover(tiny_kb, fake, Focus(method="nope"))
    assert r.error and r.abstract == f"The discovery could not run: {r.error}"
    assert len(fake.calls) == 0


def test_discover_budget_stop(tiny_kb):
    fake = FakeLLM({"hypothesis": [_card()], "critic": [_verdict()]})
    r = discover(tiny_kb, fake, Focus(n_cards=1), budget=Budget(max_llm_calls=1))
    assert r.stopped_by_budget is True and r.error is None


def test_discover_drops_card_after_two_revisions(tiny_kb):
    fake = FakeLLM({"hypothesis": [_card()] * 3,
                    "critic": [_verdict("revise", ["claim is overstated"])] * 3,
                    "orchestrator": [Abstract(text="none accepted", cited_pmids=[])]})
    r = discover(tiny_kb, fake, Focus(n_candidates=3, n_cards=1))
    assert r.cards == []
    assert r.dropped == [{"gene": "P3", "problems": ["claim is overstated"]}]
    assert sum(role == "hypothesis" for role, _, _ in fake.calls) == 3


def test_discover_need_more_evidence_searches_once(tiny_kb, monkeypatch):
    seen = []
    monkeypatch.setattr(flow_mod, "search_literature",
                        lambda g, topic, d, k=5, disease_query=None:
                        seen.append((g, topic, k)) or [])
    fake = FakeLLM({"hypothesis": [_card()] * 2,
                    "critic": [_verdict("need_more_evidence", ["missing"], "tau"), _verdict()],
                    "orchestrator": [Abstract(text="ok", cited_pmids=[])]})
    r = discover(tiny_kb, fake, Focus(n_candidates=3, n_cards=1))
    assert [c.gene for c in r.cards] == ["P3"]
    assert seen == [("P3", None, 3), ("P3", "tau", 5)]
    assert "missing" in [u for role, u, _ in fake.calls if role == "hypothesis"][1]


def test_discover_emits_steps_in_order_and_survives_bad_emit(tiny_kb):
    events = []

    def emit(e):
        events.append(e)
        raise RuntimeError("listener broke")
    fake = FakeLLM({"hypothesis": [_card()], "critic": [_verdict()],
                    "orchestrator": [Abstract(text="ok", cited_pmids=[])]})
    r = discover(tiny_kb, fake, Focus(n_candidates=3, n_cards=1), emit=emit)
    assert r.error is None
    assert list(dict.fromkeys(e["step"] for e in events)) == [
        "candidates", "gates", "hypotheses", "abstract"]
    assert {e["status"] for e in events} == {"running", "done"}


def test_discover_keeps_live_paper_details(tiny_kb, monkeypatch):
    live = {"pmid": "555", "year": "2022", "title": "Live paper", "journal": "J Live",
            "abstract": "long abstract"}
    monkeypatch.setattr(flow_mod, "search_literature", lambda *a, **k: [live])
    fake = FakeLLM({"hypothesis": [HypothesisCard(
                        gene="P3", chain=["S0", "P3"], rationale="r", graph_evidence=["g"],
                        claims=[Claim(text="c", citations=["555"])], uncertainty="u")],
                    "critic": [_verdict()],
                    "orchestrator": [Abstract(text="ok (PMID: 555)", cited_pmids=["555"])]})
    r = discover(tiny_kb, fake, Focus(n_candidates=3, n_cards=1))
    assert [c.gene for c in r.cards] == ["P3"]
    assert r.papers["555"] == {"pmid": "555", "title": "Live paper", "year": "2022",
                               "journal": "J Live", "genes": ["P3"]}


# -- the Orchestrator's gate decision keeps the user's focus ---------------------------------
HUBS = {"P3", "P5"}


def _decide_setup(monkeypatch, hubs=HUBS):
    """Gates fail (so the Orchestrator decides) and `hubs` are STRING hubs."""
    from alzgraph.agents import tools as tools_mod
    fail = lambda kb, cands: GateReport("ranking_sanity", False, {}, [], "fail")  # noqa: E731
    monkeypatch.setattr(flow_mod, "ranking_sanity", fail)
    monkeypatch.setattr(tools_mod, "_hub_threshold", lambda kb: 100)
    monkeypatch.setattr(tools_mod, "_degree", lambda kb, g: 1000 if g in hubs else 1)


def _decision_llm(action):
    from alzgraph.agents.schemas import GateDecision
    return FakeLLM({"orchestrator": [GateDecision(action=action, reason="r"),
                                     Abstract(text="ok", cited_pmids=[])]})


@pytest.mark.parametrize("action", ["accept", "rerank_degree_normalised", "exclude_hubs",
                                    "fetch_more_literature", "answer_with_caveat"])
@pytest.mark.parametrize("exclude_hubs", [False, True])
def test_decision_respects_focus(tiny_kb, monkeypatch, action, exclude_hubs):
    _decide_setup(monkeypatch)
    n = 5  # tiny_kb has 8 novel candidates, 6 of them no hubs: always enough
    r = discover(tiny_kb, _decision_llm(action),
                 Focus(n_candidates=n, n_cards=0, exclude_hubs=exclude_hubs))
    assert r.error is None and r.decision == {"action": action, "reason": "r"}
    genes = [c["gene"] for c in r.candidates["candidates"]]
    assert len(genes) == n
    if exclude_hubs or action == "exclude_hubs":
        assert not HUBS & set(genes)
    if action == "rerank_degree_normalised":
        assert r.candidates["method"] == "rwr_degnorm"


@pytest.mark.parametrize("action", ["rerank_degree_normalised", "exclude_hubs"])
def test_decision_asks_for_all_requested_candidates(tiny_kb, monkeypatch, action):
    from alzgraph.agents import gates as gates_mod
    _decide_setup(monkeypatch)
    seen = []
    real = gates_mod.find_candidates
    monkeypatch.setattr(gates_mod, "find_candidates",
                        lambda *a, **k: seen.append(k) or real(*a, **k))
    r = discover(tiny_kb, _decision_llm(action), Focus(n_candidates=25, n_cards=0))
    assert seen and seen[0]["k"] == 25
    # all there are (fewer than asked): 8, or 6 once the 2 hubs are left out
    assert len(r.candidates["candidates"]) == (6 if action == "exclude_hubs" else 8)


def test_decision_that_empties_the_candidates_still_finishes(tiny_kb, monkeypatch):
    _decide_setup(monkeypatch, hubs={f"P{i}" for i in range(8)})
    r = discover(tiny_kb, _decision_llm("exclude_hubs"), Focus(n_candidates=5, n_cards=2))
    assert r.error is None and not r.stopped_by_budget
    assert r.candidates["candidates"] == [] and r.cards == []
