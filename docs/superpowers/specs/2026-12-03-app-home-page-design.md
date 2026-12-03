# App Home page: design

Issue: #41. Size: small change.

## Intent

New visitors to https://alzgraph.streamlit.app land on Overview and see metrics and
tables with no explanation of what the app is for or how to use it. The owner wants a
Home page that explains what the app is and how to use it, for a course project audience
(researchers, lecturers, classmates).

## Goals

- A Home page is the default page and the first item in the sidebar.
- It says what AlzGraph is, what it is not, how to use each page (with links), how the
  knowledge graph was built, and the key terms.
- It loads instantly: it reads no snapshot or findings.
- All text is English.

## Non-goals

- No explanation of the agent internals on Home (owner's decision: only "How the
  knowledge graph was built").
- No first-visit pop-up, no data on Home.

## Approaches

- **New Home page as the default (picked).** Visitors meet the explanation before any
  data, and it can always be reopened from the sidebar.
- Intro text above Overview: visitors still face the data first.
- First-visit dialog: easy to dismiss and hard to find again.

## Design

`app/pages/home.py`, registered first in `st.navigation` with `default=True`
(`url_path="home"`); Overview loses `default=True`. Sections:

1. Title "AlzGraph: an agentic research workbench for Alzheimer's disease" and one
   paragraph on what it does.
2. "What you can do here" and "What this is not" side by side (in-silico leads, not
   validated, not medical advice; baselines currently match the graph methods).
3. "How to use it": five numbered steps, each with an `st.page_link` to Overview,
   Candidate genes, Pathways, Agent findings and Ask the agents (with the 5 per session
   and 20 per day limits, read from `alzgraph.app.limits`).
4. "How the knowledge graph was built": seed genes from Open Targets, interaction partners
   from STRING (candidate genes), pathways from Reactome, papers from PubMed, ranking and
   held-out evaluation, frozen snapshot. Numbers come from `alzgraph.config`.
5. "Key terms": seed gene, candidate gene, pathway, hypothesis card, Critic-accepted,
   AUROC, snapshot.
6. Link to the GitHub repository.

The "How it works" section moves off Overview. A page test checks that Home renders by
default without a snapshot and links to the five pages.

## Builder's calls

Exact wording; limits shown from the env-aware `limits_from_env()`.
