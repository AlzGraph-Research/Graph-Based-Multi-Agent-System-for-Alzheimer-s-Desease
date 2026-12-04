"""Input and output models of the discovery flow."""
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from alzgraph.agents.schemas import HypothesisCard

MAX_KEYWORDS, MAX_KEYWORD_CHARS = 10, 60


class Focus(BaseModel):
    keywords: list[Annotated[str, StringConstraints(max_length=MAX_KEYWORD_CHARS)]] = Field(
        [], max_length=MAX_KEYWORDS)
    method: str | None = None  # None = kb.A.best_gene
    exclude_hubs: bool = False
    n_candidates: int = Field(10, ge=1, le=25)
    n_cards: int = Field(5, ge=0, le=5)


class DiscoveryResult(BaseModel):
    candidates: dict  # find_candidates output after any gate action
    gate_reports: list[dict]
    decision: dict | None  # {"action", "reason"} or None
    cards: list[HypothesisCard]  # Critic-accepted only, in candidate order
    dropped: list[dict]  # {"gene", "problems"}
    abstract: str  # PMIDs stripped to accepted-card citations
    cited_pmids: list[str]
    trace: list[dict]  # TraceEvent as dict
    stopped_by_budget: bool
    error: str | None
    # live-search papers by pmid: {pmid, title, year, journal, genes}; no abstracts
    papers: dict[str, dict] = {}
