"""Structured-output schemas (OpenAI strict mode: all fields required, optionals are `X | None`)."""
from dataclasses import fields
from typing import Annotated, Literal

from pydantic import BaseModel, WithJsonSchema, field_validator

from alzgraph.pipeline.settings import REFRESH, CollectSettings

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


_JSON_TYPE = {bool: "boolean", int: "integer", float: "number"}
# every field a fetch-more may change: the collection settings, plus REFRESH (pathways)
_PARAM_TYPES = {**{f.name: _JSON_TYPE[f.type] for f in fields(CollectSettings)},
                REFRESH: "boolean"}
# Strict mode allows no free-form object, so the model sees every field as nullable and sets
# only the ones it changes; the nulls are dropped when the answer is read.
_PARAMS_SCHEMA = {
    "type": "object",
    "properties": {k: {"anyOf": [{"type": t}, {"type": "null"}]}
                   for k, t in _PARAM_TYPES.items()},
    "required": list(_PARAM_TYPES),
    "additionalProperties": False,
}


class CollectDecision(BaseModel):
    """The Orchestrator's choice after a collection whose data gates fail."""
    action: Literal["accept", "fetch_more"]
    agent: Literal["opentargets", "string", "pathways", "pubmed"] | None
    params: Annotated[dict[str, float | int | bool], WithJsonSchema(_PARAMS_SCHEMA)]
    reason: str

    @field_validator("params", mode="before")
    @classmethod
    def _drop_nulls(cls, v):
        return {k: x for k, x in v.items() if x is not None} if isinstance(v, dict) else v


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
