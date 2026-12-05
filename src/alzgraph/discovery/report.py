"""The explained report: a structured document (rendered by the web UI) and its Markdown export.

Superscript citations and the References list come only from Critic-accepted cards. Other
papers are shown as "retrieved literature (not reviewed by the Critic)" without numbers.
"""
import math
import re

from pydantic import BaseModel

from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.agents.kb import KnowledgeBase
from alzgraph.agents.writers import find_pmids
from alzgraph.api.serialize import clean, cytoscape
from alzgraph.api.store import VersionMeta
from alzgraph.app import queries
from alzgraph.config import NOVEL_BELOW
from alzgraph.discovery.schemas import DiscoveryResult, Focus
from alzgraph.report.markdown import LIMITATION_ITEMS, md_table, pathway_status
from alzgraph.sources.kegg import without_any_pathway

LITERATURE_LABEL = "retrieved literature (not reviewed by the Critic)"
FIGURE_NODES = 60
PATHWAY_ROWS = 10
GENE_BASELINES = {"degree"}
PATHWAY_BASELINES = {"enrichment", "size"}


class Section(BaseModel):
    id: str
    number: str | None
    title: str
    blocks: list[dict]


class ReportDoc(BaseModel):
    title: str
    disease_id: str
    disease_name: str
    version: int
    focus: Focus
    generated_at: str
    in_silico: str
    sections: list[Section]


def version_rows(versions: list[VersionMeta]) -> list[dict]:
    """One row per version: the report's Versions table shows some of the columns, the
    versions endpoint all of them."""
    rows = []
    for v in versions:
        c = v.counts or {}
        rows.append({"version": v.version, "trigger": v.trigger,
                     "changed": ", ".join(f"{k}={old}→{new}"
                                          for k, (old, new) in sorted(v.changed.items())),
                     "nodes": c.get("nodes"), "edges": c.get("edges"), "seeds": c.get("seeds"),
                     "changes": {k: list(v) for k, v in v.changed.items()},
                     "best_auroc": v.best_auroc, "status": v.status, "counts": v.counts,
                     "created_at": v.created_at})
    return rows


def _fmt(mean, std) -> str:
    if mean is None or (isinstance(mean, float) and math.isnan(mean)):
        return "n/a"
    return f"{mean:.3f} ± {(std or 0.0):.3f}"


def _para(text: str, cites: list[str] | None = None) -> dict:
    return {"type": "paragraph", "text": text, "cites": cites or []}


class _Counter:
    def __init__(self):
        self.table = 0
        self.figure = 0

    def next_table(self) -> int:
        self.table += 1
        return self.table

    def next_figure(self) -> int:
        self.figure += 1
        return self.figure


def _paper_index(kb: KnowledgeBase) -> dict[str, dict]:
    index: dict[str, dict] = {}
    for ev in kb.evidence.values():
        for p in ev.get("papers", []):
            if p.get("pmid"):
                index.setdefault(str(p["pmid"]), p)
    return index


def _card_pmids(card) -> list[str]:
    out: list[str] = []
    for c in card.claims:
        for p in c.citations:
            if str(p) not in out:
                out.append(str(p))
    return out


def _reference_numbers(result: DiscoveryResult) -> tuple[dict[str, int], list[str]]:
    """Numbers in order of first citation: abstract text first, then cards. Returns also the
    abstract's own cites (PMIDs in its text that an accepted card cites)."""
    numberable = {p for card in result.cards for p in _card_pmids(card)}
    abstract_cites = [p for p in find_pmids(result.abstract) if p in numberable]
    order = list(abstract_cites)
    for card in result.cards:
        order += [p for p in _card_pmids(card) if p not in order]
    return {p: i for i, p in enumerate(order, 1)}, abstract_cites


def _data_section(kb, version, versions, sources, counter) -> Section:
    ov = queries.overview(kb)
    c = ov["counts"]
    src = sources or {}
    ot, st, rc, pm = (src.get(k) or {} for k in ("opentargets", "string", "reactome",
                                                   "pubmed_counts"))
    threshold = version.settings.get("seed_min_score")
    ot_txt = (f"Open Targets: {len(ot['records'])} genes retrieved out of "
              f"{ot.get('total_associations')} associations. " if ot.get("records") is not None
              else "Open Targets: ")
    ot_txt += f"{c['seeds']} seed genes entered the network" + (
        f" (association score at least {threshold})." if threshold is not None else ".")
    st_txt = (f"STRING: {c['genes']} genes with {c['ppi_edges']} interactions after filtering"
              + (f" ({len(st['nodes'])} nodes and {len(st['records'])} records retrieved)."
                 if st.get("nodes") is not None else "."))
    # split the ranked pathways (c["pathways"]) by source, so the parts add up to that count
    by_source: dict[str, int] = {}
    for pid in kb.A.members:
        s = kb.G.nodes[pid].get("source", "reactome") if pid in kb.G else "reactome"
        by_source[s] = by_source.get(s, 0) + 1
    pw_txt = f"Pathways: {c['pathways']} pathways with member genes in the network" + (
        " (" + ", ".join(f"{n} {s}" for s, n in sorted(by_source.items())) + ")."
        if by_source else ".")
    if rc.get("genes_without_pathways") is not None:
        pw_txt += f" {len(without_any_pathway(rc, src.get('kegg')))} genes had no pathway."
    pm_txt = (f"PubMed: {c['papers']} papers for {c['genes_with_papers']} genes"
              + (f"; {pm['n_disease_papers']} papers about the disease overall."
                 if pm.get("n_disease_papers") is not None else "."))
    rows = [[r["version"], r["trigger"], r["changed"] or "-", r["nodes"], r["edges"], r["seeds"],
             "n/a" if r["best_auroc"] is None else f"{r['best_auroc']:.3f}"]
            for r in version_rows(versions)]
    table = {"type": "table", "number": counter.next_table(),
             "caption": "Versions of this disease's data and what changed between them.",
             "columns": ["Version", "Trigger", "Changed settings", "Nodes", "Edges", "Seeds",
                         "Best AUROC"],
             "rows": rows}
    return Section(id="data", number="1", title="Data",
                   blocks=[_para(ot_txt), _para(st_txt), _para(pw_txt), _para(pm_txt), table])


def _graph_section(kb, result, counter) -> Section:
    cands = result.candidates.get("candidates") or []
    if cands:
        center = cands[0]["gene"]
        why = f"the top candidate {center}"
    else:
        center = max(kb.A.seeds, key=lambda g: (kb.A.H.degree(g), g))
        why = f"the best-connected seed gene {center}, as there are no candidates"
    g = queries.subgraph(kb, center, FIGURE_NODES)
    caption = (f"Knowledge-graph neighbourhood of {why} (at most {FIGURE_NODES} nodes): "
               "seed genes, candidate genes and pathways.")
    intro = (f"The knowledge graph links {len(kb.A.seeds)} seed genes, their STRING partners and "
             f"{len(kb.A.members)} pathways. Figure {counter.figure + 1} shows the "
             f"neighbourhood of {center}.")
    return Section(id="graph", number="2", title="Knowledge graph", blocks=[
        _para(intro),
        {"type": "figure", "number": counter.next_figure(), "caption": caption,
         "graph": cytoscape(g)}])


def _eval_rows(rows, baselines, other_key) -> list[list]:
    return [[f"{r['method']} (baseline)" if r["method"] in baselines else r["method"],
             _fmt(r["auroc"], r["auroc_std"]), _fmt(r.get(other_key), r.get(other_key + "_std"))]
            for r in rows]


def _evaluation_section(kb, counter) -> Section:
    info = kb.A.summary.get("info", {})
    if "note" in info:
        return Section(id="evaluation", number="3", title="Evaluation",
                       blocks=[{"type": "note", "text": info["note"]}])
    intro = (f"Hidden-link recovery over {info.get('repeats', '?')} random splits"
             + (f", {int(info['hide_fraction'] * 100)}% of the {info.get('seeds')} seed genes "
                "hidden each time." if info.get("hide_fraction") is not None else ".")
             + " Values are mean ± standard deviation; baselines are marked. AUROC near 0.5 "
             "means no better than random.")
    gene = {"type": "table", "number": counter.next_table(),
            "caption": "Gene-level recovery of hidden seed genes.",
            "columns": ["Method", "AUROC", "Recall@20"],
            "rows": _eval_rows(queries.gene_evaluation(kb), GENE_BASELINES, "recall20")}
    pw = {"type": "table", "number": counter.next_table(),
          "caption": "Pathway-level recovery of pathways enriched among hidden genes.",
          "columns": ["Method", "AUROC", "Precision@10"],
          "rows": _eval_rows(queries.pathway_evaluation(kb), PATHWAY_BASELINES, "prec10")}
    return Section(id="evaluation", number="3", title="Evaluation", blocks=[_para(intro), gene, pw])


def _candidates_section(result, focus, counter) -> Section:
    cand = result.candidates
    cands = cand.get("candidates") or []
    if not cands:
        return Section(id="candidates", number="4", title="Candidate genes", blocks=[
            {"type": "note", "text": "No candidate genes. " + (cand.get("empty_reason") or "")}])
    intro = (f"Non-seed genes with an Open Targets score below {NOVEL_BELOW}, ranked by "
             f"{cand.get('method')}" + (f", filtered by: {', '.join(focus.keywords)}"
                                        if focus.keywords else "") + ".")
    table = {"type": "table", "number": counter.next_table(),
             "caption": "Candidate genes ranked by the selected method.",
             "columns": ["Rank", "Gene", "Name", "Score", "Rank (deg-norm)", "STRING degree",
                         "OT score", "PubMed co-mentions", "Hub"],
             "rows": [[i, c["gene"], c.get("name") or "-", f"{c['score']:.5f}",
                       c.get("rank_degnorm"), c.get("string_degree"),
                       f"{c['ot_score']:.2f}", c.get("pubmed_comentions"),
                       "yes" if c.get("is_hub") else "no"] for i, c in enumerate(cands, 1)]}
    return Section(id="candidates", number="4", title="Candidate genes",
                   blocks=[_para(intro), table])


def _pathways_section(kb, result, counter) -> Section:
    A = kb.A
    rows = queries.pathway_table(kb, A.best_pw)["rows"]
    matched = {p["id"] for p in result.candidates.get("matched_pathways") or []}
    if matched:
        rows = [r for r in rows if r["pathway_id"] in matched]
    cand_genes = [c["gene"] for c in result.candidates.get("candidates") or []]
    out = []
    for i, r in enumerate(rows[:PATHWAY_ROWS], 1):
        pid = r["pathway_id"]
        out.append([i, pid, r["name"], kb.G.nodes[pid].get("source", "reactome"), r["size"],
                    f"{r['p_value']:.2e}", pathway_status(r["p_value"], r["n_seeds"]),
                    ", ".join(g for g in cand_genes if g in A.members[pid]) or "-"])
    intro = (f"Pathways ranked by {A.best_pw}" + (" among those matching the focus" if matched
                                                   else "") + ". A pathway is known if its "
             "members are enriched in seed genes (p < 0.05, at least 2 seeds), otherwise new "
             "(weak support).")
    if not out:
        return Section(id="pathways", number="5", title="Candidate pathways",
                       blocks=[{"type": "note", "text": "No pathways to report."}])
    table = {"type": "table", "number": counter.next_table(),
             "caption": f"Top pathways by {A.best_pw}.",
             "columns": ["Rank", "ID", "Name", "Source", "Genes", "p", "Status",
                         "Candidate genes"], "rows": out}
    return Section(id="pathways", number="5", title="Candidate pathways",
                   blocks=[_para(intro), table])


def _hypotheses_section(kb, result, numbers) -> Section:
    blocks: list[dict] = []
    if not result.cards:
        text = "No hypothesis passed the Critic."
        reason = result.candidates.get("empty_reason")
        if reason:
            text += f" {reason}."
        if result.error:
            text += f" The discovery reported: {result.error}"
        blocks.append({"type": "note", "text": text})
    for card in result.cards:
        pmids = _card_pmids(card)
        blocks.append({"type": "card", "card": card.model_dump(),
                       "ref_numbers": {p: numbers[p] for p in pmids}})
        pool = {str(p["pmid"]): p for p in (kb.evidence.get(card.gene) or {}).get("papers", [])
                if p.get("pmid")}
        pool.update({k: p for k, p in result.papers.items() if card.gene in p.get("genes", [])})
        extra = [{"pmid": k, "title": p.get("title"), "year": p.get("year"),
                  "journal": p.get("journal")} for k, p in pool.items() if k not in pmids]
        if extra:
            blocks.append({"type": "literature", "papers": extra, "label": LITERATURE_LABEL})
    if result.dropped:
        blocks.append({"type": "note", "text": "Not accepted by the Critic: " + "; ".join(
            f"{d['gene']} ({', '.join(d.get('problems') or []) or 'no reason given'})"
            for d in result.dropped)})
    return Section(id="hypotheses", number="6", title="Hypotheses", blocks=blocks)


def build_report(kb: KnowledgeBase, result: DiscoveryResult, focus: Focus, version: VersionMeta,
                 versions: list[VersionMeta], sources: dict | None = None) -> ReportDoc:
    numbers, abstract_cites = _reference_numbers(result)
    papers = {**_paper_index(kb), **result.papers}
    counter = _Counter()
    items = []
    for pmid, n in numbers.items():
        p = papers.get(pmid) or {}
        items.append({"n": n, "pmid": pmid, "title": p.get("title") or f"PMID {pmid}",
                      "year": p.get("year"), "journal": p.get("journal")})
    sections = [
        Section(id="abstract", number=None, title="Abstract",
                blocks=[_para(result.abstract, abstract_cites)]),
        _data_section(kb, version, versions, sources, counter),
        _graph_section(kb, result, counter),
        _evaluation_section(kb, counter),
        _candidates_section(result, focus, counter),
        _pathways_section(kb, result, counter),
        _hypotheses_section(kb, result, numbers),
        Section(id="limitations", number="7", title="Limitations",
                blocks=[{"type": "note", "text": IN_SILICO_LINE}]
                + [_para(t) for t in LIMITATION_ITEMS]),
        Section(id="references", number=None, title="References",
                blocks=[{"type": "references", "items": items}]),
    ]
    for s in sections:
        s.blocks = clean(s.blocks)
    return ReportDoc(title=f"Candidate mechanisms for {version.disease_name}",
                     disease_id=version.disease_id, disease_name=version.disease_name,
                     version=version.version, focus=focus,
                     generated_at=version.finished_at or version.created_at,
                     in_silico=IN_SILICO_LINE, sections=sections)


# Inline PMID mentions, as the web's citeSegments (web/src/components/report/citations.ts)
# finds them: "PMID: 1", "(PMID 1)", "PMIDs: 1, 2" (optionally in brackets), or bare 7-8
# digit numbers in brackets: "(12345678)", "[1234567, 7654321]".
_MENTION = re.compile(
    r"([(\[]\s*)?(\bPMIDs?\s*:?\s*)(\d+(?:\s*[,;]\s*\d+)*)(\s*[)\]])?"
    r"|([(\[])\s*(\d{7,8}(?:\s*[,;]\s*\d{7,8})*)\s*([)\]])", re.IGNORECASE)


def _sup(ns) -> str:
    """One superscript group of reference numbers, linked to the References."""
    return "<sup>" + ",".join(f"[{n}](#ref-{n})" for n in sorted(set(ns))) + "</sup>"


def cite_markdown(text: str, numbers: dict[str, int], cites: list[str] | None = None) -> str:
    """`text` with each mention of a numbered PMID replaced in place by its superscript (its
    brackets and the space before it removed); PMIDs without a number stay as text. Then
    `cites` that were not mentioned are appended as one group, so no citation shows twice.
    The same rules as the web report's citeSegments."""
    out: list[str] = []
    shown: set[str] = set()
    at = 0
    for m in _MENTION.finditer(text):
        prefixed = m.group(3) is not None
        nums = re.findall(r"\d+", m.group(3) if prefixed else m.group(6))
        numbered = [n for n in nums if n in numbers]
        if not numbered:
            continue  # left in place as text
        open_ = (m.group(1) or "") if prefixed else m.group(5)
        close = (m.group(4) or "") if prefixed else m.group(7)
        wrapped = open_ != "" and close != ""
        before = text[at:m.start()]
        if wrapped or not open_:
            before = before.rstrip()
        out.append(before)
        if not wrapped:
            out.append(open_)  # a lone opening bracket belongs to the surrounding text
        out.append(_sup(numbers[n] for n in numbered))
        shown.update(numbered)
        rest = [n for n in nums if n not in numbers]
        if rest:
            label = m.group(2) if prefixed else ""
            out.append(f" {open_.strip() if wrapped else ''}{label}{', '.join(rest)}"
                       f"{close.strip() if wrapped else ''}")
        if not wrapped:
            out.append(close)
        at = m.end()
    out.append(text[at:])
    extra = [numbers[c] for c in cites or [] if c not in shown and c in numbers]
    if extra:
        out.append(_sup(extra))
    return "".join(out)


def _cell(c) -> str:
    return "-" if c is None else str(c).replace("|", "\\|").replace("\n", " ")


def _block_md(b: dict, numbers: dict[str, int], bullets: bool) -> list[str]:
    t = b["type"]
    if t == "paragraph":
        line = cite_markdown(b["text"], numbers, b["cites"])
        return [("- " + line) if bullets else line, ""]
    if t == "note":
        return [f"> {b['text']}", ""]
    if t == "table":
        return [f"**Table {b['number']}.** {b['caption']}", "",
                md_table([_cell(c) for c in b["columns"]],
                         [[_cell(c) for c in r] for r in b["rows"]]), ""]
    if t == "figure":
        g = b["graph"]
        return [f"**Figure {b['number']}.** {b['caption']} "
                f"_(interactive in the web app: {len(g['nodes'])} nodes, "
                f"{len(g['edges'])} edges)_", ""]
    if t == "card":
        c = b["card"]
        pm_num = {k: int(v) for k, v in b["ref_numbers"].items()}
        out = [f"### {c['gene']}", "", f"**Chain:** {' → '.join(c['chain'])}", "",
               cite_markdown(c["rationale"], pm_num), ""]
        if c["graph_evidence"]:
            out += ["**Graph evidence:**"] + [f"- {e}" for e in c["graph_evidence"]] + [""]
        if c["claims"]:
            out += ["**Claims:**"] + [f"- {cite_markdown(cl['text'], pm_num, cl['citations'])}"
                                      for cl in c["claims"]] + [""]
        return out + [f"**Uncertainty:** {c['uncertainty']}", ""]
    if t == "literature":
        return [f"_{b['label']}_:"] + [f"- PMID {p['pmid']} ({p.get('year') or 'n.d.'}) "
                                        f"{p.get('title') or ''}" for p in b["papers"]] + [""]
    if t == "references":
        return [f'<a id="ref-{i["n"]}"></a>**{i["n"]}.** {i["title"]}'
                + (f" {i['journal']}." if i.get("journal") else "")
                + (f" ({i['year']})." if i.get("year") else "") + f" PMID: {i['pmid']}" + "  "
                for i in b["items"]] + [""]
    return []


def report_markdown(doc: ReportDoc) -> str:
    numbers = {i["pmid"]: i["n"] for s in doc.sections if s.id == "references"
               for b in s.blocks for i in b["items"]}
    L = [f"# {doc.title}",
         f"_Generated {doc.generated_at[:10]} | disease ID {doc.disease_id} | version "
         f"{doc.version}_", "", f"_{doc.in_silico}_", ""]
    for s in doc.sections:
        L += [f"## {s.number}. {s.title}" if s.number else f"## {s.title}", ""]
        for b in s.blocks:
            L += _block_md(b, numbers, bullets=s.id == "limitations")
    return "\n".join(L).rstrip() + "\n"
