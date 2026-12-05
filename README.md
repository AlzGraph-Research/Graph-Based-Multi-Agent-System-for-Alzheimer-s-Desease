# Graph-Based Multi-Agent System for Alzheimer's Disease

A multi-agent AI system that **discovers candidate biological pathways for a disease**.
You give it a disease name. Four collector agents gather disease–gene associations (Open
Targets), protein interactions (STRING), known pathways (Reactome + KEGG) and literature
(PubMed). The results are merged into one knowledge graph, and graph algorithms rank candidate
genes and pathways that are not yet linked to the disease. Hypothesis and Critic agents then
write an explained report, and every citation in it was checked by the Critic. Alzheimer's
disease is preloaded. Any other disease that Open Targets knows can be collected live.

> Group project for the **Graph Mining** course, M2 SIA, Université de Bourgogne.
> Project 3: *Agentic system that discovers new pathways for a disease*.

**Live demo: https://daffakautsar-alzgraph.hf.space** (Space page: https://huggingface.co/spaces/daffakautsar/alzgraph). The Space sleeps after an hour without visitors; the first visit then takes 1–3 minutes to wake it.

---

## How it works

```
                         disease name
                              │
                    ┌─────────▼──────────┐
                    │    Orchestrator    │◄── data-sufficiency gates
                    └─────────┬──────────┘    (one automatic fetch-more round)
      ┌──────────────┬────────┴─────┬──────────────────┐
      ▼              ▼              ▼                  ▼
 Open Targets      STRING        Pathways            PubMed
 disease–gene    protein–protein (Reactome + KEGG)  literature
      └──────────────┴────────┬─────┴──────────────────┘
                              ▼
            Merged knowledge graph (NetworkX)
       ranking · hide-and-recover evaluation · snapshot
                              ▼
   DISCOVER  candidate ranking (random walk with restart,
             shortest paths, Adamic-Adar) → quality gates
             → Orchestrator decision → Hypothesis ⇄ Critic
                              ▼
   REPORT    cited only from Critic-accepted hypothesis cards
```

1. **Collect.** Each collector agent has its own tool and data source: Open Targets
   (disease–gene associations), STRING (protein interactions), Pathways (Reactome and KEGG) and
   PubMed (literature). Every run is saved as a numbered version.
2. **Check the data.** After collection, the Orchestrator runs four data-sufficiency gates:
   enough seed genes, interaction density, pathway coverage and literature coverage. If a gate
   fails, it can ask the matching agent for more data once per run (one automatic fetch-more
   round, which creates a new version). Users can also ask any agent for more data from its page.
3. **Build and rank.** The results are merged into one graph (disease, gene and pathway nodes;
   disease–gene, protein–protein and gene–pathway edges). Genes are scored with random walk
   with restart (plain and degree-normalised), shortest paths and Adamic-Adar link prediction;
   pathways are scored from those gene scores. KEGG "Human Diseases" maps (`hsa05xxx`) are
   excluded from ranking and evaluation.
4. **Discover.** The user picks a focus: mechanism keywords, ranking method, exclude hubs,
   number of candidates. Two quality gates check the candidate list (ranking sanity, evidence
   coverage). If one fails, the Orchestrator picks an action: accept, re-rank degree-normalised,
   exclude hubs, fetch more literature, or answer with a caveat. The Hypothesis agent writes a
   card for each candidate (at most 5); the Critic accepts it, asks for a revision or more
   evidence (up to 2 revisions), or drops it.
5. **Report.** An academic report: data, knowledge graph, evaluation, candidate genes,
   candidate pathways, hypotheses, limitations and references. Superscript citations and the
   References list come only from Critic-accepted cards. Other papers are labelled "retrieved
   literature (not reviewed by the Critic)". The report downloads as Markdown or prints to PDF.

## The web app

The left sidebar follows the research workflow, top to bottom, under a disease and version
selector:

| Group | Page | What it shows |
|---|---|---|
| 1 · COLLECT | Open Targets | Disease–gene associations, with charts and a fetch-more panel |
| | STRING | Protein interactions around the seed genes |
| | Pathways (Reactome + KEGG) | Gene–pathway membership from both sources |
| | PubMed | Literature counts and evidence per gene |
| 2 · GRAPH | Knowledge graph | The merged graph (Cytoscape.js), with a gene drawer |
| 3 · DISCOVER | New pathways | Focus form and the live agent run (candidates, gates, decision, cards) |
| 4 · RESULTS | Reports & evaluation | The discovery reports, each with the hide-and-recover evaluation and a table comparing the data versions |
| | Ask the agents | Free-form questions answered by the Orchestrator, Hypothesis and Critic agents |

Status glyphs: ● done, ◐ running, ○ waiting, ✕ failed. The home page searches Open Targets for
any disease; a new one is collected by the four agents while you watch.

## Evaluation

Hide-and-recover: 20% of the known disease (seed) genes are hidden, the graph is ranked from
the remaining ones, and we check whether the hidden genes and their pathways come back. This
is repeated 20 times with different random splits.

- **Genes:** AUROC and recall@20 for the hidden genes.
- **Pathways:** the pathways enriched in the hidden genes (p < 0.05 and at least 2 hidden
  genes) are the hidden disease–pathway links; we report AUROC and precision@10.

Each method is compared with a degree baseline (genes) and with enrichment and pathway size
(pathways). The results are in the Evaluation section of every report.

## Data sources

| Source | What we use it for | Access | Licence |
|---|---|---|---|
| [Open Targets Platform](https://platform.opentargets.org) | Disease–target associations | GraphQL API | CC0 |
| [STRING](https://string-db.org) | Protein–protein interactions | REST API | CC BY 4.0 |
| [Reactome](https://reactome.org) | Curated biological pathways | REST API | CC0 / CC BY 4.0 |
| [KEGG](https://www.kegg.jp) | Pathway maps | REST API | Free for academic use, no bulk redistribution |
| [PubMed](https://pubmed.ncbi.nlm.nih.gov) | Biomedical literature | NCBI E-utilities | Publishers' copyright; research use |

**KEGG** data is fetched live by the Pathways agent and stored only in the **private** Hugging
Face dataset that backs the app. It is never published in a GitHub release: the public release
snapshot (`data-alzheimer-2026-12-02`) holds Open Targets, STRING, Reactome and PubMed data only.
On first start the app seeds Alzheimer's version 1 from that release and builds version 2 with
KEGG in the background.

## Run locally

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[api,dev]"
npm --prefix web install
cp .env.example .env          # then fill in the values
```

Commands use `.venv/Scripts/python` (on macOS/Linux use `.venv/bin/python`).

Development: the API (uvicorn, started by `python -m alzgraph.api`) on port 8000, and Vite on
http://localhost:5173, which proxies `/api` to it:

```bash
PORT=8000 .venv/Scripts/python -m alzgraph.api
npm --prefix web run dev
```

Production image (the same one the Hugging Face Space builds), on http://localhost:7860:

```bash
docker build -t alzgraph-web . && docker run -p 7860:7860 --env-file .env alzgraph-web
```

Deploying to a Hugging Face Space: see [deploy/hf-space/README.md](deploy/hf-space/README.md).

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `7860` | Port the server listens on (`0.0.0.0`). |
| `ALZGRAPH_DATA_ROOT` | `data/platform` | Run store directory. |
| `ALZGRAPH_STATIC_DIR` | `web/dist` | Built frontend to serve (skipped if missing). |
| `ALZGRAPH_APP_CACHE` | `~/.cache/alzgraph` | Download cache for the pinned seed files. |
| `ALZGRAPH_SNAPSHOT`, `ALZGRAPH_FINDINGS` | unset | Local seed files instead of the pinned release downloads. |
| `LLM_API_KEY`, `LLM_MODEL` | unset | Discovery and chat; without a key they show "not configured". |
| `LLM_BASE_URL` | OpenAI | Any OpenAI-compatible endpoint. |
| `ORCHESTRATOR_MODEL` | `LLM_MODEL` | Optional separate model for the Orchestrator. |
| `NCBI_API_KEY`, `NCBI_EMAIL` | unset | PubMed E-utilities. |
| `HF_TOKEN`, `ALZGRAPH_HF_DATASET` | unset | Sync the run store with a private HF dataset; unset means local only. |
| `APP_SESSION_LIMIT` | `5` | Chat questions per browser session. |
| `APP_DAILY_LIMIT` | `20` | Chat questions and discoveries per UTC day, for the whole app. |
| `APP_DAILY_RUNS` | `3` | Collection runs (new disease or fetch-more) per UTC day. |

### Limits

The public demo uses a separate OpenAI project with a hard budget limit, and:

- one job at a time; others wait in a visible queue;
- `APP_DAILY_RUNS` (3) collection runs per UTC day; the automatic fetch-more round counts in
  its run's slot;
- `APP_SESSION_LIMIT` (5) questions per session and `APP_DAILY_LIMIT` (20) questions and
  discoveries per UTC day;
- each discovery is capped at 24 LLM calls and 20 tool calls, with at most 5 cards; each chat
  question at 16 LLM calls and 20 tool calls.

Counters are kept in the run store, so a restart does not reset them.

## Command line (still supported)

```bash
.venv/Scripts/python -m alzgraph alzheimer --auto      # collect, rank and write reports/ (15-25 min)
.venv/Scripts/python -m alzgraph.snapshot export --disease-id MONDO_0004975 --out dist
.venv/Scripts/python -m alzgraph.agents ask "Which candidate genes relate to neuroinflammation?" \
    --snapshot dist/snapshot-MONDO_0004975-2026-12-02.zip --trace
```

The first command caches raw data under `data/cache/` and writes the report, `graph.png` and
`graph.html` to `reports/` (flags: `--disease-id`, `--refresh`, `--skip-llm`, `--no-open`).
The last one answers a question from a snapshot and prints one trace line per step. The
snapshot can also be downloaded from the release `data-alzheimer-2026-12-02`.

## Tests

```bash
.venv/Scripts/python -m pytest -m "not regression and not network and not llm"   # offline suite
npm --prefix web run typecheck
npm --prefix web run test -- --run
npm --prefix web run build
```

`-m llm` runs the real-LLM tests (costs money) and `-m network` calls the live APIs. Any
explicit `-m` replaces the default filter, so add `and not llm` unless you mean to pay.

## Deliverables checklist (Project 3)

| Requirement | Where |
|---|---|
| Takes a disease name | Home page disease search (any Open Targets disease); CLI `python -m alzgraph <disease>` |
| One agent per tool: disease–gene, protein interactions, pathways, literature | Sidebar 1 · COLLECT, one page per agent; `src/alzgraph/sources/`, `src/alzgraph/pipeline/collect.py` |
| Orchestrated multi-agent system (LLM agents, LangGraph) | Orchestrator gates and fetch-more (`src/alzgraph/pipeline/`), Hypothesis and Critic agents (`src/alzgraph/agents/`, `src/alzgraph/discovery/`) |
| Merge the results into one graph | 2 · GRAPH → Knowledge graph; `src/alzgraph/graph/build.py` |
| Rank candidates with shortest paths, random walks, link prediction | 3 · DISCOVER → New pathways; `src/alzgraph/ranking/methods.py` |
| Explained report citing the evidence for each hypothesis | 4 · RESULTS → Reports & evaluation; Markdown and PDF export; `src/alzgraph/discovery/report.py` |
| Hide known links and check they are found again | Evaluation section of every report; `src/alzgraph/ranking/evaluate.py` |
| Datasets: Open Targets, Reactome, KEGG, STRING, PubMed | All five, see [Data sources](#data-sources) |
| Online platform reachable from a public URL | Hugging Face Space: https://daffakautsar-alzgraph.hf.space |
| Demo video: data → graph → analysis → results | To do; it follows the sidebar from top to bottom |
| Submission PDF (names, project, platform link, video link) | To do |

## Tech stack

- **Backend:** Python, FastAPI, Server-Sent Events, NetworkX, LangGraph, OpenAI-compatible LLM
  (e.g. `gpt-4.1-mini`, set with `LLM_MODEL`)
- **Frontend:** Vite, React, TypeScript, Tailwind CSS, Cytoscape.js, Recharts
- **Hosting:** Docker on Hugging Face Spaces; runs stored in a private Hugging Face dataset

The data pipeline is based on work by @Heroheru.

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before your first commit. It explains the branch
workflow, commit messages and how pull requests are reviewed.

## Team

| Name | Role |
|---|---|
| Daffa Kautsar | |
| Salahuddin Yusuf Zhafran Fajr | Orchestrator Development |
| | |

## Disclaimer

These are in-silico hypotheses from a knowledge graph, not clinical findings. This is an
academic project: the pathways it proposes are **computational hypotheses**, not validated
findings, and must not be used for medical decisions.
