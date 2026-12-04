"""Deterministic quality gates over candidate lists, and the fixed gate actions."""
from dataclasses import asdict, dataclass, field

from alzgraph.agents.kb import KnowledgeBase
from alzgraph.agents.tools import find_candidates
from alzgraph.config import NOVEL_BELOW
from alzgraph.graph.build import ot_score

GATE_ACTIONS: tuple[str, ...] = ("accept", "rerank_degree_normalised", "exclude_hubs",
                                 "fetch_more_literature", "answer_with_caveat")
MAX_HUB_SHARE = 0.5


@dataclass
class GateReport:
    name: str
    passed: bool
    metrics: dict = field(default_factory=dict)
    flagged: list[str] = field(default_factory=list)
    message: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _has_seed_neighbor(kb: KnowledgeBase, gene: str) -> bool:
    return gene in kb.A.H and any(n in kb.A.seeds for n in kb.A.H[gene])


def ranking_sanity(kb: KnowledgeBase, candidates: list[dict]) -> GateReport:
    if not candidates:
        return GateReport("ranking_sanity", True,
                          {"hub_share": 0.0, "known_leak": [], "no_seed_neighbor": []}, [],
                          "There are no candidates to check.")
    genes = [c["gene"] for c in candidates]
    hubs = [c["gene"] for c in candidates if c.get("is_hub")]
    hub_share = len(hubs) / len(candidates)
    leak = [g for g in genes if g in kb.A.seeds
            or (g in kb.G and ot_score(kb.G, g) >= NOVEL_BELOW)]
    no_nbr = [g for g in genes if not _has_seed_neighbor(kb, g)]
    flagged = [g for g in genes if g in set(hubs) | set(leak) | set(no_nbr)]
    passed = hub_share <= MAX_HUB_SHARE and not leak
    msg = (f"{len(hubs)} of {len(candidates)} candidates are hubs (hub share {hub_share:.2f}), "
           f"{len(leak)} are known associations and {len(no_nbr)} have no seed neighbour, "
           f"so the ranking {'passes' if passed else 'fails'} the sanity gate.")
    return GateReport("ranking_sanity", passed,
                      {"hub_share": float(hub_share), "known_leak": leak,
                       "no_seed_neighbor": no_nbr}, flagged, msg)


def evidence_coverage(kb: KnowledgeBase, candidates: list[dict]) -> GateReport:
    flagged = [c["gene"] for c in candidates
               if not (c.get("pubmed_comentions")
                       and kb.evidence.get(c["gene"], {}).get("papers"))]
    passed = len(flagged) <= len(candidates) // 2
    msg = (f"{len(candidates) - len(flagged)} of {len(candidates)} candidates have literature "
           f"evidence, so evidence coverage {'passes' if passed else 'fails'}.")
    return GateReport("evidence_coverage", passed,
                      {"n_candidates": len(candidates), "n_without_evidence": len(flagged)},
                      flagged, msg)


def apply_action(kb: KnowledgeBase, action: str, previous: dict,
                 keywords: list[str] | None, exclude_hubs: bool = False, k: int = 10) -> dict:
    """The candidates after a gate action. `exclude_hubs` and `k` carry the caller's focus,
    so a rerank keeps hubs out when the user asked for that and both re-rankings return as
    many candidates as were asked for."""
    if action == "rerank_degree_normalised":
        return find_candidates(kb, keywords, method="rwr_degnorm", exclude_hubs=exclude_hubs,
                               k=k)
    if action == "exclude_hubs":
        return find_candidates(kb, keywords, method=previous.get("method"), exclude_hubs=True,
                               k=k)
    if action in GATE_ACTIONS:
        return previous
    raise ValueError(f"unknown gate action: {action}")
