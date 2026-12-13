"""Data-sufficiency gates: is a collected version rich enough, and which agent could add more?"""
from statistics import median

from alzgraph.agents.gates import GateReport
from alzgraph.sources.pubmed import MIN_DISEASE_PAPERS

MIN_SEEDS = 10
MIN_MEDIAN_DEGREE = 2
MIN_PATHWAY_COVERAGE = 0.6
MIN_LITERATURE_COVERAGE = 0.5
TOP_CANDIDATES = 10


def _verdict(passed: bool) -> str:
    return "passes" if passed else "fails"


def enough_seeds(A) -> GateReport:
    n = len(A.seeds)
    passed = n >= MIN_SEEDS
    msg = (f"{n} seed genes are in the interaction network (at least {MIN_SEEDS} needed), "
           f"so the seed gate {_verdict(passed)}.")
    return GateReport("enough_seeds", passed,
                      {"seeds": n, "min": MIN_SEEDS, "suggest": "opentargets"}, [], msg)


def ppi_density(A) -> GateReport:
    """Median PPI degree of the candidate (non-seed) genes."""
    degrees = [A.H.degree(n) for n in A.H.nodes if n not in A.seeds]
    med = float(median(degrees)) if degrees else 0.0
    passed = med >= MIN_MEDIAN_DEGREE
    msg = (f"The {len(degrees)} candidate genes have a median of {med:g} interactions "
           f"(at least {MIN_MEDIAN_DEGREE} needed), so the density gate {_verdict(passed)}.")
    return GateReport("ppi_density", passed,
                      {"median_degree": med, "n_candidates": len(degrees),
                       "min": MIN_MEDIAN_DEGREE, "suggest": "string"}, [], msg)


def pathway_coverage(A) -> GateReport:
    """Share of network genes in a ranked pathway of any source (Reactome or KEGG)."""
    genes = set(A.H.nodes)
    covered = genes & {g for members in A.members.values() for g in members}
    share = len(covered) / len(genes) if genes else 0.0
    passed = share >= MIN_PATHWAY_COVERAGE
    msg = (f"{len(covered)} of {len(genes)} network genes ({share:.0%}) are in a pathway "
           f"(at least {MIN_PATHWAY_COVERAGE:.0%} needed), so the pathway gate "
           f"{_verdict(passed)}.")
    return GateReport("pathway_coverage", passed,
                      {"coverage": share, "covered": len(covered), "genes": len(genes),
                       "min": MIN_PATHWAY_COVERAGE, "suggest": "pathways"}, [], msg)


def literature_coverage(evidence: dict, A, disease_papers: int | None = None) -> GateReport:
    top = list(A.top_genes)[:TOP_CANDIDATES]
    flagged = [g for g in top if not (evidence.get(g) or {}).get("papers")]
    with_papers = len(top) - len(flagged)
    share = with_papers / len(top) if top else 1.0
    passed = share >= MIN_LITERATURE_COVERAGE
    thin = disease_papers is not None and disease_papers < MIN_DISEASE_PAPERS
    msg = (f"{with_papers} of the top {len(top)} candidates have evidence papers "
           f"(at least {MIN_LITERATURE_COVERAGE:.0%} needed), so the literature gate "
           f"{_verdict(passed)}." if top else
           "There are no candidates to check for literature, so the literature gate passes.")
    if thin and not passed:
        msg += (f" Only {disease_papers} PubMed papers match the disease search at all, so "
                f"more papers per gene cannot help.")
    return GateReport("literature_coverage", passed,
                      {"coverage": share, "with_papers": with_papers, "candidates": len(top),
                       "min": MIN_LITERATURE_COVERAGE, "disease_papers": disease_papers,
                       "suggest": None if thin else "pubmed"}, flagged, msg)


def sufficiency(sources: dict, G, A) -> list[GateReport]:
    """The four data-sufficiency gates. `sources` holds the source JSON by snapshot name
    (opentargets, string, reactome, kegg when included, pubmed_counts,
    pubmed_evidence); G is kept in the
    signature for gates that read the merged graph."""
    return [enough_seeds(A), ppi_density(A), pathway_coverage(A),
            literature_coverage(sources.get("pubmed_evidence") or {}, A,
                                (sources.get("pubmed_counts") or {}).get("n_disease_papers"))]
