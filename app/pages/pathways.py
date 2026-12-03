import streamlit as st

from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app import state
from alzgraph.app.queries import PATHWAY_METHODS
from alzgraph.app.render import md_escape, reactome_url

state.kb_or_stop()

st.title("Pathways")
st.caption("Reactome pathways ranked by a graph method, with enrichment p and q values. "
           + IN_SILICO_LINE)

c1, c2 = st.columns([1, 2])
method = c1.selectbox("Method", PATHWAY_METHODS)
kw_text = c2.text_input("Keywords (comma-separated)", placeholder="e.g. amyloid, cholesterol")

res = state.pathway_table(method, state.keywords(kw_text))
rows = res["rows"]
if not rows:
    st.info(md_escape(res["empty_reason"] or "no pathways"))
    st.stop()

st.dataframe(rows, hide_index=True)
st.download_button("Download CSV", state.to_csv(rows), file_name=f"pathways-{method}.csv",
                   mime="text/csv")

names = {r["pathway_id"]: r["name"] for r in rows}
pid = st.selectbox("Pathway detail", list(names), index=0,
                   format_func=lambda p: f"{names[p]} ({p})")
d = state.pathway_detail(pid) if pid else None
if d is None:
    st.stop()

st.subheader(md_escape(d["name"]))
url = reactome_url(d["id"])
st.markdown(f"[{md_escape(d['id'])} on reactome.org]({url})" if url else md_escape(d["id"]))
st.caption(f"{d['size']} member genes, {len(d['seeds'])} seed genes, "
           f"{len(d['novel'])} candidates. p = {d['p_value']:.3g}, q = {d['q_value']:.3g}.")

st.markdown("**Scores per method**")
st.dataframe([{"method": m, "score": s} for m, s in d["scores"].items()], hide_index=True)

st.markdown("**Seed genes**")
st.markdown(md_escape(", ".join(d["seeds"])) if d["seeds"] else "None")

st.markdown("**Candidate genes**")
if d["novel"]:
    st.dataframe(d["novel"], hide_index=True)
else:
    st.markdown("None")

st.markdown("**Member graph**")
st.caption("Red: seed genes. Blue: candidates. Green: the pathway.")
state.show_graph(d["id"], 40)
