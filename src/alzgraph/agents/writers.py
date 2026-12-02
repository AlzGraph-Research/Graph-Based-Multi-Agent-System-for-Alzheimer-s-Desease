"""Hypothesis writer and Critic steps, with deterministic citation checks."""
import json
import re

from alzgraph.agents.prompts import CRITIC, HYPOTHESIS
from alzgraph.agents.schemas import CriticVerdict, HypothesisCard

_BRACKET = re.compile(r"\[(?!PMID:\d+\])[^\]]*\]")
_SCORE = re.compile(r"string score|network score|node degree|degree centrality|string degree|ppi degree",
                    re.IGNORECASE)


def _text_fields(card: HypothesisCard):
    for i, t in enumerate(card.chain):
        yield f"chain[{i}]", t
    yield "rationale", card.rationale
    for i, t in enumerate(card.graph_evidence):
        yield f"graph_evidence[{i}]", t
    for i, c in enumerate(card.claims):
        yield f"claim {i + 1} text", c.text
    yield "uncertainty", card.uncertainty


def check_citations(card: HypothesisCard, packet: dict) -> list[str]:
    allowed = {str(p) for p in packet["pmids"]}
    problems = []
    for i, c in enumerate(card.claims, 1):
        if not c.citations:
            problems.append(f"claim {i} has no citations")
        for cit in c.citations:
            if not cit.isdigit():
                problems.append(f"claim {i} citation {cit!r} is not a bare PMID")
            elif cit not in allowed:
                problems.append(f"claim {i} cites PMID {cit}, which is not in the evidence packet")
        if c.citations and _SCORE.search(c.text):
            problems.append(f"claim {i} cites a paper for a graph score/degree; "
                            "scores are not literature")
    for name, text in _text_fields(card):
        for m in _BRACKET.findall(text):
            problems.append(f"{name} contains bracket citation {m}; use claims[].citations")
    return problems


def write_card(llm, budget, kb, gene, packet, language, feedback=()) -> HypothesisCard:
    user = (f"Language: {language}\nGene: {gene}\n"
            f"Evidence packet:\n{json.dumps(packet, ensure_ascii=False, indent=1)}")
    if feedback:
        user += "\n\nFix these problems from review:\n" + "\n".join(f"- {f}" for f in feedback)
    budget.charge_llm()
    card = llm.structured("hypothesis", HYPOTHESIS, user, HypothesisCard)
    if card.gene != gene:
        card = card.model_copy(update={"gene": gene})
    return card


def critique(llm, budget, card, packet) -> CriticVerdict:
    problems = check_citations(card, packet)
    if problems:
        return CriticVerdict(gene=card.gene, verdict="revise", problems=problems,
                             literature_query=None)
    by_pmid = {str(p["pmid"]): p for p in packet["pubmed"]["papers"]}
    cited = sorted({c for cl in card.claims for c in cl.citations})
    sources = "\n\n".join(f"PMID {c}: {by_pmid[c].get('title')}\n{by_pmid[c].get('abstract') or ''}"
                          for c in cited if c in by_pmid)
    user = (f"Card:\n{card.model_dump_json(indent=1)}\n\nCited abstracts:\n{sources}")
    budget.charge_llm()
    verdict = llm.structured("critic", CRITIC, user, CriticVerdict)
    if verdict.gene != card.gene:
        verdict = verdict.model_copy(update={"gene": card.gene})
    return verdict
