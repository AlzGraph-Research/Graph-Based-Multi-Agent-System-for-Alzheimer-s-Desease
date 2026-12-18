"""Command line entry point: disease name -> report.md + graph visualisation."""
import argparse
import os
import pickle
import re
import sys
import time
import webbrowser

from alzgraph.config import data_dir, report_dir
from alzgraph.evidence.llm import llm_settings_ok, make_client, write_hypothesis
from alzgraph.evidence.packets import build_packet
from alzgraph.graph.build import build_graph
from alzgraph.io import log, read_json, write_json
from alzgraph.ranking.analyze import analyze
from alzgraph.report.markdown import write_report
from alzgraph.report.plots import build_subgraph, draw_png, write_html
from alzgraph.sources import opentargets
from alzgraph.sources.opentargets import choose_disease, step_opentargets
from alzgraph.sources.pubmed import fetch_evidence, step_pubmed
from alzgraph.sources.reactome import step_reactome
from alzgraph.sources.string_db import step_string


def main(argv=None):
    ap = argparse.ArgumentParser(prog="alzgraph",
                                 description="Disease name -> report.md + graph visualisation")
    ap.add_argument("disease", nargs="*", help="disease name (asked interactively if omitted)")
    ap.add_argument("--disease-id", metavar="ID",
                    help="Open Targets disease ID (e.g. MONDO_0004975); skips the name search")
    ap.add_argument("--auto", action="store_true", help="pick the first search hit without asking")
    ap.add_argument("--refresh", action="store_true", help="ignore cached data and re-download")
    ap.add_argument("--skip-llm", action="store_true", help="do not write LLM hypotheses")
    ap.add_argument("--no-open", action="store_true", help="do not open the results when done")
    args = ap.parse_args(argv)

    if args.disease_id:
        efo_id = args.disease_id
        cached = data_dir() / efo_id / "opentargets.json"
        disease_name = (read_json(cached)["disease"]["name"] if cached.exists()
                        else opentargets.disease_name(efo_id))
    else:
        name = " ".join(args.disease).strip() or input("Disease name: ").strip()
        if not name:
            sys.exit("No disease name given.")
        efo_id, disease_name = choose_disease(name, args.auto)

    work = data_dir() / efo_id
    slug = re.sub(r"[^a-z0-9]+", "-", disease_name.lower()).strip("-")
    out_dir = report_dir() / f"{slug}_{efo_id}"
    work.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    ot = step_opentargets(efo_id, work, args.refresh)
    st = step_string(ot, work, args.refresh)
    rc = step_reactome(st, work, args.refresh)
    pm = step_pubmed(ot, st, work, args.refresh)

    log("[5/7] Building the graph ...")
    G = build_graph(ot, st, rc, pm)
    with open(work / "graph.pkl", "wb") as f:
        pickle.dump(G, f)

    log("[6/7] Ranking and evaluating (this takes a few minutes) ...")
    try:
        a = analyze(G)
    except ValueError as e:
        print(e)
        return 1
    H, seeds, summary = a.H, a.seeds, a.summary
    log(f"      graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges | "
        f"PPI: {H.number_of_nodes()} genes, {H.number_of_edges()} edges | seeds {len(seeds)}")
    write_json(work / "evaluation.json", summary)
    log(f"      best gene method: {a.best_gene} | best pathway method: {a.best_pw}")
    log(f"      novel genes: {len(a.novel)} | top candidates: {', '.join(a.top_genes)}")
    top_genes, top_pw, gs = a.top_genes, a.top_pw, a.gs

    evidence = (fetch_evidence(top_genes, disease_name, work,
                               disease_query=pm.get("disease_query")) if top_genes else {})
    packets = [build_packet(G, H, g, gs[a.best_gene], a.gene_to_pw, set(top_pw), seeds,
                            evidence.get(g, {}).get("papers", []),
                            evidence.get(g, {}).get("total_papers", 0)) for g in top_genes]

    texts = [None] * len(top_genes)
    llm_ok = llm_settings_ok(os.environ, args.skip_llm)
    if llm_ok and top_genes:
        client = make_client()
        hyp_path = work / "hypotheses.json"
        cache = read_json(hyp_path) if (hyp_path.exists() and not args.refresh) else {}
        for i, pk in enumerate(packets):
            g = pk["gene"]
            if g not in cache:
                log(f"      hypothesis {i + 1}/{len(packets)}: {g}")
                res = write_hypothesis(client, disease_name, pk)
                if res:
                    cache[g] = res
                    write_json(hyp_path, cache)
            texts[i] = cache.get(g)
    elif not args.skip_llm:
        log("      LLM settings missing in .env -> hypotheses skipped")

    log("[7/7] Writing report and drawing the graph ...")
    report_path = out_dir / "report.md"
    write_report(report_path, G, H, ot, seeds, summary, a.best_gene, a.best_pw, top_genes, top_pw,
                 a.members, a.enr, gs, a.rank_dn, texts, packets, a.gene_to_pw)

    png_path, html_path = out_dir / "graph.png", None
    if top_genes:
        S = build_subgraph(G, H, gs[a.best_gene], seeds, top_genes, top_pw, a.members)
        draw_png(S, png_path, f"Top {len(top_genes)} candidates for {disease_name}")
        html_path = write_html(S, out_dir / "graph.html")
    else:
        log("      no novel candidate genes -> graph not drawn (try raising NOVEL_BELOW)")

    log(f"\nDone in {(time.time() - t0) / 60:.1f} min. Results in: {out_dir.resolve()}")
    log(f"  {report_path.name}" + (f", {png_path.name}" if top_genes else "")
        + (f", {html_path.name}" if html_path else ""))
    if not args.no_open and top_genes:
        webbrowser.open("file://" + str((html_path or png_path).resolve()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
