import streamlit as st

from alzgraph.agents.findings import FindingsError
from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app import state
from alzgraph.app.data import DownloadError
from alzgraph.app.queries import GENE_METHODS
from alzgraph.app.render import card_markdown, md_escape, opentargets_url, pubmed_url

state.kb_or_stop()

st.title("Candidate genes")
st.caption("Novel (non-seed) genes ranked by a graph method. " + IN_SILICO_LINE)

c1, c2, c3 = st.columns([1, 2, 1])
method = c1.selectbox("Method", GENE_METHODS)
kw_text = c2.text_input("Pathway keywords (comma-separated)", placeholder="e.g. synapse, lipid")
hide_hubs = c3.toggle("Hide hub genes")

res = state.gene_table(method, state.keywords(kw_text), hide_hubs)
rows = res["rows"]
if res["matched_pathways"]:
    names = ", ".join(p["name"] for p in res["matched_pathways"][:10])
    more = len(res["matched_pathways"]) - 10
    st.caption(f"Matched pathways: {md_escape(names)}" + (f" and {more} more" if more > 0 else ""))

if not rows:
    st.info(md_escape(res["empty_reason"] or "no candidates"))
    st.stop()

st.dataframe(rows, hide_index=True)
st.download_button("Download CSV", state.to_csv(rows), file_name=f"candidates-{method}.csv",
                   mime="text/csv")

gene = st.selectbox("Gene detail", [r["gene"] for r in rows], index=0)
d = state.gene_detail(gene) if gene else None
if d is None:
    st.stop()

st.subheader(md_escape(d["gene"]))
info = [f"Degree {d['degree']}", "hub" if d["hub"] else None,
        "seed gene" if d["is_seed"] else "candidate"]
st.caption(md_escape(", ".join(x for x in info if x)))
ot = opentargets_url(d["gene_id"])
if ot:
    st.markdown(f"[Open Targets]({ot})")

st.markdown("**Scores per method**")
st.dataframe([{"method": m, **v} for m, v in d["scores"].items()], hide_index=True)

if d["pathways"]:
    st.markdown("**Pathways**")
    st.dataframe(d["pathways"], hide_index=True)

if d["seed_paths"]:
    st.markdown("**Shortest paths to seed genes**")
    st.markdown("\n".join("- " + " → ".join(md_escape(n) for n in p) for p in d["seed_paths"]))

st.markdown("**Neighbourhood graph**")
st.caption("Red: seed genes. Blue: candidates. Green: pathways.")
state.show_graph(d["gene"], 60)

st.markdown(f"**PubMed evidence** ({len(d['papers'])} papers)")
for p in d["papers"]:
    url = pubmed_url(p["pmid"])
    ref = f"[PMID {p['pmid']}]({url})" if url else md_escape(p["pmid"])
    year = f" ({md_escape(p['year'])})" if p.get("year") else ""
    st.markdown(f"- {ref}: {md_escape(p['title'])}{year}")
    if p.get("abstract"):
        with st.expander(f"Abstract, PMID {md_escape(p['pmid'])}"):
            st.markdown(md_escape(p["abstract"]))

try:
    findings = state.get_findings()
except (FindingsError, DownloadError, FileNotFoundError):
    findings = None
    st.caption("Agent findings are unavailable right now.")
cards = [c for e in (findings.entries if findings else []) for c in e.cards
         if c.gene.strip().upper() == d["gene"].upper()]
if cards:
    st.markdown("**Agent findings for this gene**")
    for c in cards:
        st.markdown(card_markdown(c.model_dump()))
