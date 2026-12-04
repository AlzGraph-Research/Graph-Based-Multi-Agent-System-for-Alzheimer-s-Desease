"""Structured-output schemas (OpenAI strict mode: all fields required, optionals are `X | None`)."""
from typing import Literal

from pydantic import BaseModel

ToolName = Literal["search_pathways", "find_candidates", "explain_gene", "paths_between",
                   "pathway_info"]


class ToolCall(BaseModel):
    tool: ToolName
    keywords: list[str] | None
    gene: str | None
    gene_b: str | None
    pathway_id: str | None
    exclude_hubs: bool | None


class Plan(BaseModel):
    in_scope: bool
    refusal_reason: str | None
    language: str
    steps: list[ToolCall]
    focus_genes: list[str]


class GateDecision(BaseModel):
    action: Literal["accept", "rerank_degree_normalised", "exclude_hubs",
                    "fetch_more_literature", "answer_with_caveat"]
    reason: str


class Claim(BaseModel):
    text: str
    citations: list[str]  # PMID strings; validated deterministically by the Critic step


class HypothesisCard(BaseModel):
    gene: str
    chain: list[str]
    rationale: str
    graph_evidence: list[str]
    claims: list[Claim]
    uncertainty: str


class CriticVerdict(BaseModel):
    gene: str
    verdict: Literal["accept", "revise", "need_more_evidence"]
    problems: list[str]
    literature_query: str | None


class FinalAnswer(BaseModel):
    answer: str
    cited_pmids: list[str]


class Abstract(BaseModel):
    text: str
    cited_pmids: list[str]
