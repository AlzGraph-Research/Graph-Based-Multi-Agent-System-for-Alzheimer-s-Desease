"""Evidence packet handed to the LLM for one candidate gene."""

def build_packet(G, H, gene, score, gene_to_pw, top_pw, seeds, papers, n_total):
    neighbors = sorted(((nb, H[gene][nb]["weight"]) for nb in H[gene] if nb in seeds),
                       key=lambda x: x[1], reverse=True)[:5]
    return {
        "gene": gene, "name": G.nodes[gene].get("name"),
        "network": {
            "score": round(score[gene], 6), "string_degree": H.degree(gene),
            "known_disease_gene_neighbors": [
                {"gene": nb, "string_score": round(w, 3),
                 "channels": {k: round(v, 2) for k, v in G.edges[gene, nb]["channel_scores"].items() if v > 0}}
                for nb, w in neighbors]},
        "pathways": [{"id": pw, "name": G.nodes[pw]["name"], "in_top_ranked_pathways": pw in top_pw}
                     for pw in sorted(gene_to_pw.get(gene, []))[:8]],
        "pubmed": {
            "cooccurrence_with_disease": G.nodes[gene].get("n_cooccurrence"),
            "papers_total_for_gene": G.nodes[gene].get("n_gene_total"),
            "papers_found": n_total,
            "papers": [{"pmid": p["pmid"], "year": p["year"], "title": p["title"],
                        "abstract": (p["abstract"] or "")[:700]} for p in papers]},
    }
