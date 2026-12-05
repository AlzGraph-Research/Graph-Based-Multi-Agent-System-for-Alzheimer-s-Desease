from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.agents.schemas import Claim, HypothesisCard
from alzgraph.api.store import VersionMeta
from alzgraph.app import queries
from alzgraph.discovery.report import build_report, report_markdown, version_rows
from alzgraph.discovery.schemas import DiscoveryResult, Focus
from alzgraph.report.markdown import pathway_status

ORDER = ["abstract", "data", "graph", "evaluation", "candidates", "pathways", "hypotheses",
         "limitations", "references"]


def _meta(version=1, trigger="seed", changed=None, counts=None, auroc=0.8):
    return VersionMeta(
        disease_id="MONDO_TEST", disease_name="Test disease", version=version, status="done",
        agents={}, settings={}, parent=None if version == 1 else version - 1,
        changed=changed or {}, trigger=trigger, created_at="2026-12-04T00:00:00+00:00",
        finished_at="2026-12-04T00:01:00+00:00",
        counts=counts or {"nodes": 30, "edges": 60, "seeds": 12, "pathways": 2}, best_auroc=auroc)


def _card(gene, pmids):
    return HypothesisCard(gene=gene, chain=["S0", gene], rationale=f"why {gene}",
                          graph_evidence=["g"], uncertainty="u",
                          claims=[Claim(text=f"claim {p}", citations=[p]) for p in pmids])


def _result(tiny_kb, cards, abstract="Finding (PMID: 2) and forged (PMID: 77777777).",
            cands=None):
    cands = cands if cands is not None else queries.gene_table(tiny_kb)["rows"][:3]
    candidates = {"method": "rwr", "matched_pathways": [], "empty_reason": None if cands else
                  "no pathway matched: zzz",
                  "candidates": [{"gene": r["gene"], "name": None, "score": r["score"],
                                  "rank_degnorm": 1, "string_degree": r["degree"],
                                  "ot_score": 0.0, "pubmed_comentions": 3,
                                  "is_hub": r["hub"]} for r in cands]}
    return DiscoveryResult(candidates=candidates, gate_reports=[], decision=None, cards=cards,
                           dropped=[], abstract=abstract, cited_pmids=[], trace=[],
                           stopped_by_budget=False, error=None)


def _build(kb, cards=None, **kw):
    cards = [_card("P0", ["1"]), _card("Q0", ["2"])] if cards is None else cards
    res = _result(kb, cards, **kw)
    return build_report(kb, res, Focus(), _meta(), [_meta(), _meta(2, "user", {"k": [0, 1]})])


def _sec(doc, sid):
    return next(s for s in doc.sections if s.id == sid)


def test_report_sections_in_order(tiny_kb):
    doc = _build(tiny_kb)
    assert [s.id for s in doc.sections] == ORDER
    assert [s.number for s in doc.sections] == [None, "1", "2", "3", "4", "5", "6", "7", None]
    assert doc.title == "Candidate mechanisms for Test disease"
    assert doc.in_silico == IN_SILICO_LINE
    assert any(b["type"] == "figure" for b in _sec(doc, "graph").blocks)
    assert any(b["type"] == "table" for b in _sec(doc, "data").blocks)


def test_reference_numbers_only_from_accepted_cards(tiny_kb):
    doc = _build(tiny_kb)
    refs = _sec(doc, "references").blocks[0]["items"]
    assert [(r["n"], r["pmid"]) for r in refs] == [(1, "2"), (2, "1")]  # abstract cites 2 first
    assert refs[0]["title"] == "lone"
    all_cites = set()
    for s in doc.sections:
        for b in s.blocks:
            if b["type"] == "paragraph":
                all_cites |= set(b["cites"])
    assert all_cites <= {"1", "2"} and "77777777" not in all_cites
    abstract = _sec(doc, "abstract").blocks[0]
    assert abstract["cites"] == ["2"]
    card_blocks = [b for s in doc.sections for b in s.blocks if b["type"] == "card"]
    assert card_blocks[0]["ref_numbers"] == {"1": 2}


def test_uncovered_pmid_is_listed_with_placeholder_title(tiny_kb):
    doc = _build(tiny_kb, cards=[_card("P0", ["424242"])], abstract="x")
    item = _sec(doc, "references").blocks[0]["items"][0]
    assert item["title"] == "PMID 424242" and item["n"] == 1


def test_report_shows_evaluation_note(tiny_kb):
    object.__setattr__(tiny_kb.A, "summary", {"info": {"note": "too few seeds"}})
    doc = _build(tiny_kb)
    blocks = _sec(doc, "evaluation").blocks
    assert [b["type"] for b in blocks] == ["note"]


def test_evaluation_tables_mark_baselines(tiny_kb):
    summ = {"info": {"repeats": 2}, "gene_auroc": {"rwr": {"mean": 0.9, "std": 0.1, "n": 2},
                                                   "degree": {"mean": 0.5, "std": 0.0, "n": 2}},
            "gene_recall20": {"rwr": {"mean": 0.3, "std": 0.1}},
            "pw_auroc": {"rwr_mass": {"mean": 0.7, "std": 0.2, "n": 2},
                         "size": {"mean": 0.4, "std": 0.1, "n": 2}},
            "pw_prec10": {}}
    object.__setattr__(tiny_kb.A, "summary", summ)
    tables = [b for b in _sec(_build(tiny_kb), "evaluation").blocks if b["type"] == "table"]
    assert len(tables) == 2
    rows = {r[0]: r for r in tables[0]["rows"]}
    assert rows["degree (baseline)"][1] == "0.500 ± 0.000"
    assert "0.900 ± 0.100" in rows["rwr"]


def test_pathway_status_rule():
    assert pathway_status(0.01, 2) == "known"
    assert pathway_status(0.01, 1) == "new (weak support)"
    assert pathway_status(0.2, 5) == "new (weak support)"


def test_pathways_table_columns(tiny_kb):
    t = next(b for b in _sec(_build(tiny_kb), "pathways").blocks if b["type"] == "table")
    assert t["columns"] == ["Rank", "ID", "Name", "Source", "Genes", "p", "Status",
                            "Candidate genes"]
    assert t["rows"] and t["rows"][0][6] in ("known", "new (weak support)")


def test_markdown_has_numbered_headings_and_reference_list(tiny_kb):
    md = report_markdown(_build(tiny_kb))
    for h in ("## Abstract", "## 1. Data", "## 3. Evaluation", "## 7. Limitations",
              "## References"):
        assert h in md
    assert IN_SILICO_LINE in md
    assert "<sup>[1](#ref-1)</sup>" in md
    assert '<a id="ref-1"></a>' in md and '<a id="ref-2"></a>' in md
    assert "Table 1." in md and "Figure 1." in md
    assert "forged" in md and "<sup>[3]" not in md


def test_empty_hypotheses_section_explains(tiny_kb):
    doc = _build(tiny_kb, cards=[], cands=[], abstract="Nothing found.")
    blocks = _sec(doc, "hypotheses").blocks
    notes = [b for b in blocks if b["type"] == "note"]
    assert len(notes) == 1 and "no pathway matched: zzz" in notes[0]["text"]
    assert not any(b["type"] == "card" for b in blocks)
    assert _sec(doc, "references").blocks[0]["items"] == []
    assert IN_SILICO_LINE in report_markdown(doc)


def test_version_rows():
    rows = version_rows([_meta(), _meta(2, "fetch_more", {"seed_min_score": [0.3, 0.5],
                                                          "refresh": [False, True]},
                                        auroc=None)])
    assert rows[1] == {"version": 2, "trigger": "fetch_more",
                       "changed": "refresh=False→True, seed_min_score=0.3→0.5",
                       "nodes": 30, "edges": 60, "seeds": 12, "best_auroc": None,
                       "changes": {"seed_min_score": [0.3, 0.5], "refresh": [False, True]},
                       "status": "done", "created_at": "2026-12-04T00:00:00+00:00",
                       "counts": {"nodes": 30, "edges": 60, "seeds": 12, "pathways": 2}}


def test_references_use_live_search_papers(tiny_kb):
    res = _result(tiny_kb, [_card("P3", ["555", "556"])], abstract="x (PMID: 555)")
    res.papers = {"555": {"pmid": "555", "title": "Live paper", "year": "2022",
                          "journal": "J Live", "genes": ["P3"]},
                  "557": {"pmid": "557", "title": "Uncited", "year": "2020", "journal": None,
                          "genes": ["P3"]}}
    doc = build_report(tiny_kb, res, Focus(), _meta(), [_meta()])
    items = _sec(doc, "references").blocks[0]["items"]
    assert items[0] == {"n": 1, "pmid": "555", "title": "Live paper", "year": "2022",
                        "journal": "J Live"}
    assert items[1]["title"] == "PMID 556"
    lit = next(b for b in _sec(doc, "hypotheses").blocks if b["type"] == "literature")
    assert [p["pmid"] for p in lit["papers"]] == ["557"]


# -- inline citations: the same as the web's citeSegments (components/report/citations.ts) --
REFS = {"11111111": 1, "22222222": 2}


def _s(*ns):
    return "<sup>" + ",".join(f"[{n}](#ref-{n})" for n in ns) + "</sup>"


def test_cite_markdown_replaces_numbered_mentions_in_place():
    from alzgraph.discovery.report import cite_markdown
    assert cite_markdown("X (PMIDs: 11111111, 22222222) and Y [11111111].", REFS) == \
        f"X{_s(1, 2)} and Y{_s(1)}."


def test_cite_markdown_keeps_unnumbered_numbers_as_text():
    from alzgraph.discovery.report import cite_markdown
    assert cite_markdown("X (PMID: 11111111, 3).", REFS) == f"X{_s(1)} (PMID: 3)."
    assert cite_markdown("Calcium [Ca2+] rises (PMID 5).", REFS) == \
        "Calcium [Ca2+] rises (PMID 5)."


def test_cite_markdown_appends_only_cites_not_mentioned():
    from alzgraph.discovery.report import cite_markdown
    assert cite_markdown("X (PMID: 11111111).", REFS, ["11111111", "22222222", "404"]) == \
        f"X{_s(1)}.{_s(2)}"


def test_markdown_never_shows_a_numbered_pmid_twice(tiny_kb):
    md = report_markdown(_build(tiny_kb, abstract="Finding (PMID: 2) and forged (PMID: 77777777)."))
    abstract = md.split("## Abstract", 1)[1].split("## 1.", 1)[0]
    assert "(PMID: 2)" not in abstract and "Finding<sup>[1](#ref-1)</sup> and" in abstract
    assert "(PMID: 77777777)" in abstract
    assert "claim 1<sup>" in md and "claim 1 (PMID" not in md


def test_data_section_pathway_sources_add_up_to_the_ranked_count(tiny_kb):
    import re
    # a retrieved pathway the ranking dropped (no member gene in the network) must not be counted
    tiny_kb.G.add_node("hsa99999", node_type="pathway", source="kegg", name="Dropped")
    doc = _build(tiny_kb)
    text = " ".join(b.get("text", "") for b in _sec(doc, "data").blocks
                    if isinstance(b.get("text"), str))
    m = re.search(r"Pathways: (\d+) pathways with member genes in the network \(([^)]*)\)", text)
    assert m, text
    parts = [int(n) for n in re.findall(r"(\d+) (?:kegg|reactome)", m.group(2))]
    assert sum(parts) == int(m.group(1)) == len(tiny_kb.A.members)
