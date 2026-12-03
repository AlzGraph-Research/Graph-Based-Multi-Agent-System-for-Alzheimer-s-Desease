import streamlit as st

from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app.queries import gene_evaluation, overview, pathway_evaluation
from alzgraph.app.render import md_escape
from alzgraph.app.state import kb_or_stop

kb = kb_or_stop()
ov = overview(kb)
c = ov["counts"]

st.title("AlzGraph research workbench")
st.markdown(f"**Disease:** {md_escape(ov['disease_name'])} ({md_escape(ov['disease_id'])})  \n"
            f"**Snapshot retrieved:** {md_escape(ov['retrieved_at'] or 'unknown')}")

cols = st.columns(4)
cols[0].metric("Seed genes (Open Targets)", c["seeds"])
cols[1].metric("Candidate genes (STRING partners)", c["novel"])
cols[2].metric("Reactome pathways", c["pathways"])
cols[3].metric("PubMed papers", c["papers"])
st.caption(f"{c['genes']} genes in total, {c['ppi_edges']} protein interactions, "
           f"{c['genes_with_papers']} genes with paper evidence.")

st.info("Note: simple baselines (degree) currently match or beat the graph methods; "
        "treat rankings as leads, not results.")

st.subheader("Gene ranking evaluation")
st.caption(f"AUROC and recall@20 for recovering held-out seed genes. "
           f"Best method: {md_escape(ov['best_gene'])}.")
st.dataframe(gene_evaluation(kb), hide_index=True)

st.subheader("Pathway ranking evaluation")
st.caption(f"AUROC and precision@10 for disease pathways. Best method: {md_escape(ov['best_pw'])}.")
st.dataframe(pathway_evaluation(kb), hide_index=True)

st.subheader("How it works")
st.markdown(
    "1. **Mode 1 build:** Open Targets, STRING, Reactome and PubMed data are fetched and "
    "turned into a gene, pathway and paper graph.\n"
    "2. **Snapshot:** the graph, rankings and evidence are frozen into one checksummed file.\n"
    "3. **Agents:** a planner, tools over the snapshot and a critic answer questions and "
    "write hypothesis cards with PubMed citations.")
st.caption(IN_SILICO_LINE)
