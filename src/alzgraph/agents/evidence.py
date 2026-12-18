"""Evidence packets for the agents, and the one live-network tool (PubMed literature search)."""
import logging
import re

from alzgraph.evidence.packets import build_packet
from alzgraph.sources.pubmed import disease_part, esearch, eutils, parse_articles

log = logging.getLogger(__name__)


def packet_for(kb, gene: str, extra_papers=()) -> dict:
    """Evidence packet for one gene: kb papers first, then extras, de-duplicated by pmid."""
    papers, seen = [], set()
    kb_papers = (kb.evidence.get(gene) or {}).get("papers", [])
    for p in [*kb_papers, *extra_papers]:
        pmid = str(p.get("pmid"))
        if pmid in seen or not p.get("pmid"):
            continue
        seen.add(pmid)
        papers.append({**p, "pmid": pmid, "year": p.get("year"), "title": p.get("title"),
                       "abstract": p.get("abstract")})
    A, G = kb.A, kb.G
    if gene in A.H:
        score, gene_to_pw = {gene: A.gs[A.best_gene].get(gene, 0.0)}, A.gene_to_pw
    else:  # in the graph but not in the PPI network: no score, pathways straight from G
        score = {}
        gene_to_pw = {gene: {n for n in G[gene] if G.nodes[n].get("node_type") == "pathway"}}
    n_total = G.nodes[gene].get("n_gene_total") or 0
    packet = build_packet(G, A.H, gene, score, gene_to_pw, A.top_pw, A.seeds, papers, n_total)
    packet["pmids"] = [p["pmid"] for p in papers]
    return packet


def _clean(text) -> str:
    return " ".join(re.sub(r'["()\[\]]', " ", text or "").split())


def search_literature(gene: str, topic: str | None, disease_name: str, k: int = 5,
                      strict: bool = False, disease_query: str | None = None) -> list[dict]:
    """Live PubMed search; returns [] (and logs) on any failure, or with `strict` raises it
    (a user-requested search reports an outage instead of finding nothing)."""
    gene, topic = _clean(gene), _clean(topic)
    if not gene:
        return []
    term = f'"{gene}"[Title/Abstract] AND ({disease_query or disease_part(disease_name)})'
    if topic:
        term += f" AND ({topic})"
    try:
        res = esearch(term, retmax=k, sort="relevance")
        if not res["idlist"]:
            return []
        xml = eutils("efetch.fcgi", {"db": "pubmed", "id": ",".join(res["idlist"]),
                                     "rettype": "abstract", "retmode": "xml"}).text
        return [{**p, "pmid": str(p["pmid"])} for p in parse_articles(xml) if p.get("pmid")][:k]
    except Exception as e:
        log.warning("literature search failed for %s: %s", gene, str(e)[:120])
        if strict:
            raise
        return []
