# Graph-Based Multi-Agent System for Alzheimer's Disease

An agentic AI system that **discovers candidate biological pathways for Alzheimer's disease**.
Several specialised agents collect knowledge from biomedical databases and the literature,
merge it into a single knowledge graph, and rank new candidate pathways (genes, proteins,
mechanisms) using graph mining. The result is an explained report that cites the evidence
behind each hypothesis.

> Group project for the **Graph Mining** course, M2 SIA, Université de Bourgogne.
> Project 3: *Agentic system that discovers new pathways for a disease*.

---

## How it works

```
                 "Alzheimer's disease"
                          │
                ┌─────────▼─────────┐
                │    Orchestrator   │
                └─────────┬─────────┘
     ┌──────────────┬─────┴───────┬──────────────┐
     ▼              ▼             ▼              ▼
 Disease–gene    Protein       Pathway       Literature
    agent      interaction      agent          agent
(Open Targets)  agent (STRING) (Reactome/KEGG)  (PubMed)
     └──────────────┴─────┬───────┴──────────────┘
                          ▼
              Merged knowledge graph (NetworkX)
                          ▼
   Ranking: shortest paths · random walks · link prediction
                          ▼
          Explained report with cited evidence
```

1. **Collect.** Each agent has its own tool and data source.
2. **Merge.** Results are combined into one heterogeneous graph
   (disease, gene/protein, pathway, publication nodes).
3. **Rank.** Graph algorithms score candidate disease–pathway links that are not yet known.
4. **Explain.** An LLM writes a report for each hypothesis, citing the supporting
   graph paths and papers.
5. **Evaluate.** Known Alzheimer's–pathway links are hidden, and we measure whether the
   system finds them again (e.g. Hits@k, MRR, AUC).

## Data sources

| Source | What we use it for | Access |
|---|---|---|
| [Open Targets Platform](https://platform.opentargets.org) | Disease–target associations | GraphQL API |
| [STRING](https://string-db.org) | Protein–protein interactions | REST API |
| [Reactome](https://reactome.org) | Curated biological pathways | REST API |
| [KEGG](https://www.kegg.jp) | Pathway maps | REST API |
| [PubMed](https://pubmed.ncbi.nlm.nih.gov) | Biomedical literature | NCBI E-utilities |

## Tech stack

- **Language:** Python
- **Graph:** NetworkX
- **Agents:** LangGraph, CrewAI or smolagents *(to be decided)*
- **LLM provider:** *to be decided*
- **Interface:** Streamlit (planned), hosted on Streamlit Community Cloud or Hugging Face Spaces

## Deliverables

- [ ] Online platform reachable from a public URL
- [ ] Demo video showing the full pipeline: data → graph → analysis → results
- [ ] Submission PDF (names, project number and title, platform link, video link)

## Project status

The data pipeline (Open Targets, STRING, Reactome, PubMed, graph ranking, evaluation and
report) runs as the `alzgraph` package. The agent layer is still to come.

The data pipeline is based on work by @Heroheru.

## Setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"
cp .env.example .env          # then fill in the values
```

Commands below use `.venv/Scripts/python` so no activation is needed (on macOS/Linux use
`.venv/bin/python`). To activate instead: `source .venv/Scripts/activate` (Git Bash),
`.venv\Scripts\Activate.ps1` (PowerShell) or `source .venv/bin/activate` (macOS/Linux).

`LLM_API_KEY` and `LLM_MODEL` are only needed for the hypothesis texts
(`LLM_BASE_URL` is optional and defaults to OpenAI).

## Build the data (Mode 1)

```bash
.venv/Scripts/python -m alzgraph alzheimer --auto
```

This downloads and ranks everything and takes about 15-25 minutes the first time. Raw data
is cached under `data/cache/`; the report, `graph.png` and `graph.html` go to `reports/`.
Useful flags: `--disease-id MONDO_0004975`, `--refresh`, `--skip-llm`, `--no-open`.

## Data snapshot

A frozen, checksummed copy of the Alzheimer data (graph, rankings, evaluation, PubMed
evidence and the four raw source files) so the app can run without re-downloading anything.
It is a single zip with a `manifest.json` holding the SHA-256 of every file.

- Frozen on: 2026-12-02
- Release tag: `data-alzheimer-2026-12-02` (asset `snapshot-MONDO_0004975-2026-12-02.zip`)

Create it from the local cache:

```bash
.venv/Scripts/python -m alzgraph.snapshot export --disease-id MONDO_0004975 --out dist
```

Load it (read-only, nothing is extracted to disk; a bad checksum raises `SnapshotError`):

```python
from pathlib import Path
from alzgraph.snapshot import load_snapshot

snap = load_snapshot(Path("dist/snapshot-MONDO_0004975-2026-12-02.zip"))
snap.manifest["counts"]       # nodes, edges, seeds, pathways
snap.graph                    # networkx graph
snap.analysis["top_genes"]    # ranked candidate genes
```

The same file can be downloaded from the release `data-alzheimer-2026-12-02`.

Sources and licences:

- Open Targets: CC0
- STRING: CC BY 4.0
- Reactome: CC0 / CC BY 4.0
- PubMed abstracts: copyright of their publishers; included for research use

## Tests

```bash
.venv/Scripts/python -m pytest -m "not regression"   # fast run
.venv/Scripts/python -m pytest                       # everything; regression tests skip
                                                     # if data/cache/MONDO_0004975 is missing
```

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before your first commit. It explains the branch
workflow, commit messages and how pull requests are reviewed.

## Team

| Name | Role |
|---|---|
| Daffa Kautsar | |
| | |
| | |

## Disclaimer

This is an academic project. The pathways it proposes are **computational hypotheses**,
not validated findings, and must not be used for medical decisions.
