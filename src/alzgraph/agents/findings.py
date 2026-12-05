"""Offline Mode 2 batch: run the agents over a fixed question set and store a findings library."""
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from alzgraph.agents.graph import AgentResult, answer_question
from alzgraph.agents.llm import Budget
from alzgraph.agents.schemas import HypothesisCard

FINDINGS_FORMAT = 1

SAMPLE_QUESTIONS = (
    "Which candidate genes relate to neuroinflammation?",
    "Which candidate genes relate to synapse function?",
    "Which candidate genes relate to mitochondria?",
    "Which pathways connect APOE and TREM2?",
    "Which novel candidates are involved in amyloid or tau processing?",
    "Which candidate genes relate to lipid metabolism or cholesterol transport?",
)
CANDIDATE_TEMPLATE = ("Why is {gene} a candidate gene for {disease}? "
                      "Show the graph path and the evidence.")


class FindingsError(Exception):
    pass


class FindingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    kind: str
    question: str
    gene: str | None
    answer: str
    language: str
    cards: list[HypothesisCard]
    cited_pmids: list[str]
    stopped_by_budget: bool
    error: str | None
    trace: list[dict]


class Findings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: int
    disease_id: str
    snapshot: str
    snapshot_sha256: str
    model: str
    created_at: str
    commit: str
    entries: list[FindingEntry]


def result_to_dict(result: AgentResult) -> dict:
    return {
        "answer": result.answer,
        "language": result.language,
        "cards": [c.model_dump() for c in result.cards],
        "cited_pmids": list(result.cited_pmids),
        "stopped_by_budget": result.stopped_by_budget,
        "error": result.error,
        "trace": [{"step": e.step, "kind": e.kind,
                   "detail": json.loads(json.dumps(e.detail, default=str)), "ms": e.ms}
                  for e in result.trace],
    }


def default_questions(kb, top_n: int = 10) -> list[dict]:
    items = [{"id": f"q{i:02d}", "kind": "question", "question": q, "gene": None}
             for i, q in enumerate(SAMPLE_QUESTIONS, 1)]
    for i, gene in enumerate(list(kb.A.top_genes)[:top_n], 1):
        items.append({"id": f"c{i:02d}", "kind": "candidate", "gene": gene,
                      "question": CANDIDATE_TEMPLATE.format(gene=gene,
                                                                  disease=kb.disease_name)})
    return items


def run_findings(kb, llm, questions, *, snapshot_name: str, snapshot_sha256: str, model: str,
                 commit: str, now: str, on_entry=None) -> dict:
    """Run every question; `on_entry(doc)` is called with the partial document after each one."""
    entries = []
    doc = {"format": FINDINGS_FORMAT, "disease_id": kb.disease_id, "snapshot": snapshot_name,
           "snapshot_sha256": snapshot_sha256, "model": model, "created_at": now,
           "commit": commit, "entries": entries}
    for item in questions:
        result = answer_question(item["question"], kb, llm, budget=Budget(),
                                 language="English")
        entries.append({**item, **result_to_dict(result)})
        if on_entry is not None:
            on_entry(doc)
    return doc


def load_findings(path) -> Findings:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise FindingsError(f"cannot read findings file: {e}") from e
    if not isinstance(data, dict) or data.get("format") != FINDINGS_FORMAT:
        raise FindingsError(f"unsupported findings format (expected {FINDINGS_FORMAT})")
    try:
        return Findings.model_validate(data)
    except ValidationError as e:
        raise FindingsError(f"invalid findings file: {e}") from e
