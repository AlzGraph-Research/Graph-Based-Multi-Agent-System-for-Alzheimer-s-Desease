"""Home: what the workbench is and how to use it. Reads no data, so it loads instantly."""
import streamlit as st

from alzgraph import config
from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app.limits import limits_from_env

REPO_URL = "https://github.com/AlzGraph-Research/Graph-Based-Multi-Agent-System-for-Alzheimer-s-Desease"

session_limit, daily_limit = limits_from_env()

st.title("AlzGraph: an agentic research workbench for Alzheimer's disease")
st.markdown(
    "AlzGraph helps researchers look for **genes and biological pathways that may be "
    "involved in Alzheimer's disease but are not yet strongly linked to it**. It joins "
    "public biomedical databases into one knowledge graph, ranks new candidates with graph "
    "mining, and lets AI agents turn those rankings into hypotheses backed by PubMed papers.")

can, cannot = st.columns(2)
with can:
    st.subheader("What you can do here")
    st.markdown(
        "- Browse ranked **candidate genes** and the evidence behind each one.\n"
        "- See which **pathways** the known and candidate genes point to.\n"
        "- Read **hypothesis cards** the agents have already written.\n"
        "- **Ask your own question** and watch the agents work it out.")
with cannot:
    st.subheader("What this is not")
    st.markdown(
        "- Not validated results: every lead is computed (in silico) and needs lab work.\n"
        "- Not medical advice.\n"
        "- Not a final answer: simple baselines currently rank genes about as well as the "
        "graph methods, so treat rankings as leads to investigate.")

st.subheader("How to use it")
st.markdown("Follow the pages in the sidebar from top to bottom:")
st.page_link("pages/overview.py", label="1. Overview",
             help="Start here for the size of the data and how well the rankings work.")
st.caption("What is in the knowledge graph, and how well each ranking method recovers known "
           "Alzheimer's genes.")
st.page_link("pages/candidates.py", label="2. Candidate genes")
st.caption("New genes ranked by how close they sit to known Alzheimer's genes. Pick a gene "
           "to see its interactions, pathways and papers.")
st.page_link("pages/pathways.py", label="3. Pathways")
st.caption("Reactome pathways ranked by how strongly the graph links them to the disease.")
st.page_link("pages/findings.py", label="4. Agent findings")
st.caption("Hypothesis cards written by the agents in advance for sample questions and top "
           "candidates. Free to browse.")
st.page_link("pages/ask.py", label="5. Ask the agents")
st.caption(f"Ask a question in plain English, for example \"Which pathways link APOE to "
           f"inflammation?\". An answer takes about a minute. Each visitor can ask "
           f"{session_limit} questions, and the whole site allows {daily_limit} per day.")

st.subheader("How the knowledge graph was built")
st.markdown("The data was collected once, offline, and every page reads the same frozen copy.")
st.markdown(
    f"1. **Known Alzheimer's genes (seed genes).** Genes with an Open Targets association "
    f"score of at least {config.SEED_MIN_SCORE} (between {config.MIN_SEEDS} and "
    f"{config.MAX_SEEDS} genes).\n"
    f"2. **Candidate genes.** Up to {config.PARTNERS_PER_SEED} interaction partners per "
    f"seed from STRING, keeping only high-confidence interactions (score at least "
    f"{config.STRING_MIN_SCORE / 1000:g}). Partners with an Open Targets score below "
    f"{config.NOVEL_BELOW} are the new candidates.\n"
    f"3. **Pathways.** Every gene is linked to its Reactome pathways; pathways with fewer "
    f"than {config.MIN_PATHWAY_GENES} genes in the graph are dropped.\n"
    f"4. **Papers.** Up to {config.PAPERS_PER_GENE} PubMed papers are attached to each "
    f"candidate gene as evidence.\n"
    f"5. **Ranking.** Graph methods (random walk with restart, shortest paths and "
    f"Adamic-Adar) score every candidate gene and pathway, next to a simple degree "
    f"baseline.\n"
    f"6. **Evaluation.** {config.HIDE_FRAC:.0%} of the seed genes are hidden and each method "
    f"is checked on whether it finds them again, repeated {config.N_REPEATS} times.\n"
    f"7. **Snapshot.** The graph, rankings and evidence are frozen into one checksummed "
    f"file, so every result in this app can be reproduced.")
st.caption("Sources: Open Targets Platform, STRING, Reactome and PubMed.")

st.subheader("Key terms")
st.markdown(
    "- **Seed gene:** a gene already strongly associated with Alzheimer's disease in "
    "Open Targets.\n"
    "- **Candidate gene:** a gene that interacts with seed genes but is not yet strongly "
    "linked to the disease; the leads this app is about.\n"
    "- **Pathway:** a curated chain of biological reactions from Reactome.\n"
    "- **Hypothesis card:** a short, testable claim written by the agents, with the "
    "PubMed papers that support it.\n"
    "- **Critic-accepted:** a card whose citations were checked by the Critic agent "
    "against the papers in the snapshot.\n"
    "- **AUROC:** how well a ranking puts hidden known genes above other genes "
    "(0.5 is chance, 1.0 is perfect).\n"
    "- **Snapshot:** the frozen, versioned copy of all data the app reads.")

st.markdown(f"Source code and documentation: [GitHub repository]({REPO_URL})")
st.caption(f"{IN_SILICO_LINE} Research use only; not medical advice.")
