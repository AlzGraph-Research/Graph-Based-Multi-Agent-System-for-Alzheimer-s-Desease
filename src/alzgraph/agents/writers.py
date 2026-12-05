"""Hypothesis writer and Critic steps, with deterministic citation checks."""
import json
import re

from alzgraph.agents.prompts import for_disease
from alzgraph.agents.schemas import CriticVerdict, HypothesisCard

_BRACKET = re.compile(r"\[(?!PMID:\d+\])[^\]]*\]")
_SCORE = re.compile(r"string score|network score|node degree|degree centrality|string degree|ppi degree",
                    re.IGNORECASE)

# PMID mentions in free text: "PMID:1", "PMID: 1", "PMID 1", "PMIDs: 1, 2 and 3" ...
_PMID_PREFIXED = re.compile(r"\bPMIDs?\s*:?\s*(\d+(?:\s*[,;]\s*\d+)*)",
                            re.IGNORECASE)
# ... and bare 7-8 digit numbers in brackets or parentheses: "(12345678)", "[1234567, 7654321]"
_PMID_BARE = re.compile(r"(?<=[\[(])\s*(\d{7,8}(?:\s*[,;]\s*\d{7,8})*)\s*(?=[\])])")
# brackets that look like citations; ordinary bracketed text such as [Ca2+] is left alone
_CITE_BRACKET = re.compile(r"\[\s*(?:\d+(?:\s*[,;]\s*\d+)*|network:[^\]]*|score[^\]]*)\s*\]",
                           re.IGNORECASE)
_EMPTY_BRACKET = re.compile(r"(?<!\S)[(\[](?:[\s,;]|see|cf\.)*[)\]]", re.IGNORECASE)
_NUM = re.compile(r"\d+")


def find_pmids(text: str) -> list[str]:
    """Every PMID mentioned in text (prefixed or bracketed bare 7-8 digit numbers), in order."""
    hits = [(m.start(), m.group(1)) for m in _PMID_PREFIXED.finditer(text or "")]
    hits += [(m.start(), m.group(1)) for m in _PMID_BARE.finditer(text or "")]
    out: list[str] = []
    for _, group in sorted(hits):
        out += [n for n in _NUM.findall(group) if n not in out]
    return out


def strip_unverified_pmids(text: str, allowed) -> tuple[str, list[str]]:
    """Remove PMID mentions not in `allowed` and citation-like brackets; keep allowed mentions.

    Returns the cleaned text and the removed pieces.
    """
    allowed = {str(a) for a in allowed}
    removed: list[str] = []

    def keep_allowed(m):
        nums = _NUM.findall(m.group(1))
        kept = [n for n in nums if n in allowed]
        if len(kept) == len(nums):
            return m.group(0)
        removed.extend(n for n in nums if n not in allowed)
        if not kept:
            return ""
        prefix = m.group(0)[:m.start(1) - m.start(0)]
        return prefix + ", ".join(kept)

    text = _PMID_PREFIXED.sub(keep_allowed, text or "")
    text = _PMID_BARE.sub(keep_allowed, text)

    def drop_bracket(m):
        nums = _NUM.findall(m.group(0))
        if m.group(0)[1:].lstrip()[:1].isdigit() and all(n in allowed for n in nums):
            return m.group(0)
        removed.append(m.group(0))
        return ""

    text = _CITE_BRACKET.sub(drop_bracket, text)
    text = _EMPTY_BRACKET.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([.,;:!?])", r"\1", text)
    return text.strip(), removed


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
        for pmid in find_pmids(text):
            if pmid not in allowed:
                problems.append(f"{name} mentions PMID {pmid}, which is not in the evidence packet")
    return problems


def write_card(llm, budget, kb, gene, packet, language, feedback=()) -> HypothesisCard:
    user = (f"Language: {language}\nGene: {gene}\n"
            f"Evidence packet:\n{json.dumps(packet, ensure_ascii=False, indent=1)}")
    if feedback:
        user += "\n\nFix these problems from review:\n" + "\n".join(f"- {f}" for f in feedback)
    budget.charge_llm()
    card = llm.structured("hypothesis", for_disease(kb.disease_name).hypothesis, user, HypothesisCard)
    if card.gene != gene:
        card = card.model_copy(update={"gene": gene})
    return card


def critique(llm, budget, card, packet, disease: str) -> CriticVerdict:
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
    verdict = llm.structured("critic", for_disease(disease).critic, user, CriticVerdict)
    if verdict.gene != card.gene:
        verdict = verdict.model_copy(update={"gene": card.gene})
    return verdict
