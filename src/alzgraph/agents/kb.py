"""Read-only knowledge base for the agents, loaded from the frozen data snapshot."""
import os
from dataclasses import dataclass
from pathlib import Path

import networkx as nx

from alzgraph.ranking.analyze import Analysis, analyze
from alzgraph.snapshot import Snapshot, SnapshotError, load_snapshot

DEFAULT_SNAPSHOT = Path("dist/snapshot-MONDO_0004975-2026-12-02.zip")


@dataclass(frozen=True)
class KnowledgeBase:
    G: nx.Graph
    A: Analysis
    evidence: dict
    hypotheses: dict
    disease_id: str
    disease_name: str
    retrieved_at: str = ""
    disease_query: str = ""

    @classmethod
    def from_snapshot(cls, snap: Snapshot) -> "KnowledgeBase":
        A = analyze(snap.graph, summary=snap.analysis["summary"])
        for key, got in (("top_genes", A.top_genes), ("top_pw", A.top_pw)):
            if list(got) != list(snap.analysis[key]):
                raise SnapshotError(f"analysis drift: recomputed {key} differs from the snapshot")
        pubmed = snap.sources.get("pubmed_counts") or {}
        return cls(G=snap.graph, A=A, evidence=snap.evidence, hypotheses=snap.hypotheses,
                   disease_id=snap.manifest["disease_id"],
                   disease_name=snap.manifest["disease_name"],
                   retrieved_at=snap.manifest.get("retrieved_at", ""),
                   disease_query=pubmed.get("disease_query") or "")


def load_kb(path: Path | None = None) -> KnowledgeBase:
    path = Path(path or os.environ.get("ALZGRAPH_SNAPSHOT") or DEFAULT_SNAPSHOT)
    if not path.exists():
        raise FileNotFoundError(
            f"Snapshot not found: {path}. Create it with "
            "`python -m alzgraph.snapshot export --disease-id MONDO_0004975`, or download "
            "release `data-alzheimer-2026-12-02`.")
    return KnowledgeBase.from_snapshot(load_snapshot(path))
