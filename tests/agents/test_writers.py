import pytest

from alzgraph.agents.evidence import packet_for, search_literature
from alzgraph.agents.llm import Budget
from alzgraph.agents.schemas import Claim, CriticVerdict, HypothesisCard
from alzgraph.agents.writers import check_citations, critique, write_card
from tests.agents.fakes import FakeLLM


def _card(claims, **kw):
    base = dict(gene="P0", chain=["S0", "P0"], rationale="r", graph_evidence=["g"],
                claims=claims, uncertainty="u")
    return HypothesisCard(**{**base, **kw})


@pytest.fixture
def packet(tiny_kb):
    return packet_for(tiny_kb, "P0", extra_papers=[
        {"pmid": 2, "year": "2020", "title": "t2", "abstract": "abs2"},
        {"pmid": "1", "year": "2019", "title": "dup", "abstract": "dup"}])


def test_packet_for_dedups_and_has_pmids(packet):
    assert packet["pmids"] == ["1", "2"]
    assert [p["pmid"] for p in packet["pubmed"]["papers"]] == ["1", "2"]
    assert packet["pubmed"]["papers"][1]["abstract"] == "abs2"


def test_check_citations_catches_fakes(packet):
    card = _card([Claim(text="a", citations=["0"]),
                  Claim(text="b", citations=["99999999"]),
                  Claim(text="c [network:0.003042]", citations=["1"]),
                  Claim(text="STRING score 0.99", citations=["1"])])
    problems = check_citations(card, packet)
    assert len(problems) == 4
    assert len(set(problems)) == 4


def test_check_citations_clean(packet):
    card = _card([Claim(text="a", citations=["1"]), Claim(text="b", citations=["1", "2"])])
    assert check_citations(card, packet) == []


def test_check_citations_other_cases(packet):
    card = _card([Claim(text="no cites", citations=[]),
                  Claim(text="x", citations=["abc"])], rationale="see [0]")
    assert len(check_citations(card, packet)) == 3


def test_critique_short_circuits_without_llm(packet):
    fake = FakeLLM({})
    budget = Budget()
    v = critique(fake, budget, _card([Claim(text="a", citations=["0"])]), packet)
    assert v.verdict == "revise" and v.problems
    assert fake.calls == [] and budget.llm_calls == 0


def test_critique_calls_llm_when_clean(packet):
    fake = FakeLLM({"critic": [CriticVerdict(gene="OTHER", verdict="accept", problems=[],
                                             literature_query=None)]})
    budget = Budget()
    v = critique(fake, budget, _card([Claim(text="a", citations=["2"])]), packet)
    assert v.verdict == "accept" and budget.llm_calls == 1 and v.gene == "P0"
    assert "abs2" in fake.calls[0][1]


def test_write_card_includes_feedback(tiny_kb, packet):
    fake = FakeLLM({"hypothesis": [_card([Claim(text="a", citations=["1"])], gene="WRONG")]})
    budget = Budget()
    card = write_card(fake, budget, tiny_kb, "P0", packet, "English",
                      feedback=["fix one", "fix two"])
    user = fake.calls[0][1]
    assert "fix one" in user and "fix two" in user and "Language: English" in user
    assert card.gene == "P0" and budget.llm_calls == 1


@pytest.mark.network
def test_search_literature_live():
    papers = search_literature("SRC", None, "Alzheimer disease", k=2)
    assert len(papers) <= 2
    assert all(p["pmid"].isdigit() for p in papers)


def test_degree_in_plain_prose_is_ok(packet):
    card = _card([Claim(text="The degree of tau phosphorylation rises", citations=["1"])])
    assert check_citations(card, packet) == []


def test_search_literature_sanitises_query(monkeypatch):
    from alzgraph.agents import evidence
    terms = []

    def fake(term, retmax=0, sort=None):
        terms.append(term)
        return {"idlist": []}

    monkeypatch.setattr(evidence, "esearch", fake)
    assert search_literature('S"RC', 'tau") OR ("cancer', "Alzheimer disease") == []
    t = terms[0]
    assert t.count("(") == t.count(")") and t.count('"') == 4
    assert search_literature('"()"', None, "x") == [] and len(terms) == 1


def test_packet_for_gene_outside_ppi(tiny_kb):
    assert "Q0" in tiny_kb.G and "Q0" not in tiny_kb.A.H
    p = packet_for(tiny_kb, "Q0")
    assert p["network"]["score"] is None
    assert p["network"]["string_degree"] == 0
    assert p["network"]["known_disease_gene_neighbors"] == []
    assert [pw["id"] for pw in p["pathways"]] == ["R-HSA-1"]
    assert p["pmids"] == ["2"]


def test_build_packet_unchanged_for_ppi_gene(tiny_kb):
    p = packet_for(tiny_kb, "P0")
    assert p["network"]["score"] == round(tiny_kb.A.gs[tiny_kb.A.best_gene]["P0"], 6)
    assert p["network"]["string_degree"] == tiny_kb.A.H.degree("P0")
    assert len(p["network"]["known_disease_gene_neighbors"]) == 2
    assert [pw["id"] for pw in p["pathways"]] == sorted(tiny_kb.A.gene_to_pw["P0"])
