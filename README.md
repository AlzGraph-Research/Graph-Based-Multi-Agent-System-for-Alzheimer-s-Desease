# Graph-Based Multi-Agent System for Alzheimer's Disease

An agentic AI system that **discovers candidate biological pathways for Alzheimer's disease**.
Several specialised agents collect knowledge from biomedical databases and the literature,
merge it into a single knowledge graph, and rank new candidate pathways (genes, proteins,
mechanisms) using graph mining. The result is an explained report that cites the evidence
behind each hypothesis.

> Group project for the **Graph Mining** course, M2 SIA, Université de Bourgogne.
> Project 3: *Agentic system that discovers new pathways for a disease*.

**Live app: https://alzgraph.streamlit.app**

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
- **Agents:** LangGraph (Orchestrator, Hypothesis and Critic agents over deterministic tools)
- **LLM provider:** OpenAI (`gpt-4.1-mini` by default, set with `LLM_MODEL`)
- **Interface:** Streamlit, hosted on Streamlit Community Cloud

## Deliverables

- [x] Online platform reachable from a public URL: https://alzgraph.streamlit.app
- [ ] Demo video showing the full pipeline: data → graph → analysis → results
- [ ] Submission PDF (names, project number and title, platform link, video link)

## Project status

The data pipeline (Open Targets, STRING, Reactome, PubMed, graph ranking, evaluation and
report) runs as the `alzgraph` package. The agent layer answers free-form Alzheimer
questions from the data snapshot; see "Ask questions (Mode 2)" below. The public web app
is live at https://alzgraph.streamlit.app; see "Web app" below.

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

## Ask questions (Mode 2)

Three agents (Orchestrator, Hypothesis, Critic) answer questions about Alzheimer's disease
from the data snapshot. Mode 2 only reads the snapshot; the one network exception is the
optional live PubMed search for extra papers.

Setup:

- Get the snapshot: download `snapshot-MONDO_0004975-2026-12-02.zip` from the release
  `data-alzheimer-2026-12-02`, or create it with the export command above.
- Fill `LLM_API_KEY` and `LLM_MODEL` (for example `gpt-4.1-mini`) in `.env`.

```bash
.venv/Scripts/python -m alzgraph.agents ask "Which candidate genes relate to neuroinflammation?"     --snapshot dist/snapshot-MONDO_0004975-2026-12-02.zip --trace
```

`--trace` prints one line per step after the answer: time, step, kind and details. Sample
(long lines shortened):

```text
  1286 ms  plan        llm      {"call": "plan", "in_scope": true, "n_steps": 1, ...}
     6 ms  run_tools   tool     {"tool": "find_candidates", "args": {"keywords": ["neuroinflamm", ...]}, ...}
     0 ms  gate        gate     {"name": "ranking_sanity", "passed": false, "metrics": {"hub_share": 1.0, ...}}
     0 ms  gate        gate     {"name": "evidence_coverage", "passed": true, ...}
   820 ms  decide      llm      {"call": "gate_decision"}
     0 ms  decide      decision {"action": "exclude_hubs", "reason": "All candidate genes are hubs ...}
  1623 ms  hypothesize llm      {"call": "write_card BCL2L1"}
   979 ms  critique    verdict  {"gene": "BCL2L1", "verdict": "accept", "problems": [], ...}
  1408 ms  compose     llm      {"call": "final_answer"}
     0 ms  finish      budget   {"llm_calls": 9, "tool_calls": 2, "stop": null}
```

The trace shows the plan, each tool call, the quality gates and the action chosen when a gate
fails, each hypothesis card with the Critic's verdict, and the final call count. On the CLI the answer
follows the question's language; the web app always answers in English. Questions outside
Alzheimer's disease get a fixed refusal.

Cost: at most 16 LLM calls and 20 tool calls per question. A typical question uses 9-12 LLM
calls. Answers stop early with a note when the limit is reached.

Tests:

```bash
.venv/Scripts/python -m pytest -m llm -v -s       # real LLM behaviour tests, costs money
.venv/Scripts/python -m pytest -m network         # live PubMed search
```

Answers are in-silico hypotheses from a knowledge graph. They are not findings and not medical
advice.

## Web platform

A FastAPI backend (`alzgraph.api`) with a React frontend (`web/`): browse a disease's
collection runs agent by agent, explore the knowledge graph, run discoveries of new pathways,
read reports and evaluation, and ask the agents. Runs are versioned in a file store that can
sync to a private Hugging Face dataset. On first start the app seeds the pinned Alzheimer
snapshot and findings.

### Run locally

Development (Vite on http://localhost:5173 proxies `/api` to port 8000):

```bash
PORT=8000 .venv/Scripts/python -m alzgraph.api   # needs: pip install -e ".[api]"
npm --prefix web run dev
```

Or the production image on http://localhost:7860:

```bash
docker build -t alzgraph-web . && docker run -p 7860:7860 alzgraph-web
```

| Variable | Default | Purpose |
|---|---|---|
| `PORT` | `7860` | Port the server listens on (`0.0.0.0`). |
| `ALZGRAPH_DATA_ROOT` | `data/platform` | Run store directory. |
| `ALZGRAPH_STATIC_DIR` | `web/dist` | Built frontend to serve (skipped if missing). |
| `ALZGRAPH_APP_CACHE` | `~/.cache/alzgraph` | Download cache for the pinned seed files. |
| `LLM_API_KEY`, `LLM_MODEL` | unset | Chat and discovery; without a key they show "not configured". |
| `NCBI_API_KEY`, `NCBI_EMAIL` | unset | PubMed collection. |
| `HF_TOKEN`, `ALZGRAPH_HF_DATASET` | unset | Sync the store with a private HF dataset; unset means local only. |
| `APP_SESSION_LIMIT`, `APP_DAILY_LIMIT`, `APP_DAILY_RUNS` | `5`, `20`, `3` | Usage limits. |

Deploying to a Hugging Face Space: see [deploy/hf-space/README.md](deploy/hf-space/README.md).

## Web app (Phase 3)

A Streamlit research workbench over the data snapshot, with six pages: Home (what the app is
and how to use it), Overview, Candidate genes, Pathways, Agent findings and Ask the agents. The app only reads the snapshot and the
findings library; it never rebuilds data.

Live app: https://alzgraph.streamlit.app

### Run locally

```bash
.venv/Scripts/python -m pip install -e ".[app,dev]"
.venv/Scripts/python -m streamlit run app/streamlit_app.py
```

- Without `ALZGRAPH_SNAPSHOT` the app downloads the pinned snapshot from the release
  `data-alzheimer-2026-12-02`, checks its SHA-256 and caches it under `~/.cache/alzgraph`.
  To use a local file instead, set `ALZGRAPH_SNAPSHOT=dist/snapshot-MONDO_0004975-2026-12-02.zip`.
- `ALZGRAPH_FINDINGS` points to a local findings JSON; otherwise the pinned findings release is
  used (release `findings-alzheimer-2026-12-03`).
- The chat reads `LLM_API_KEY` and `LLM_MODEL`. Locally they come from `.env`, so every chat
  question costs money. Set `LLM_API_KEY=` (empty) to browse without the chat.

### Deploy (Streamlit Community Cloud)

1. In OpenAI, create a separate project for the demo, set its budget to a **$5 hard limit**,
   and create an API key in that project only. The demo never uses a personal key.
2. On share.streamlit.io, create an app from this repository: branch `main`, main file
   `app/streamlit_app.py`, Python 3.11 or newer. Dependencies come from `requirements.txt`
   (`.[app]`).
3. In the app's **Secrets**, add root-level values (Streamlit exposes them as environment
   variables):

   ```toml
   LLM_API_KEY = "..."
   LLM_MODEL = "gpt-4.1-mini"
   # optional:
   # APP_SESSION_LIMIT = "5"
   # APP_DAILY_LIMIT = "20"
   ```

4. Deploy and open each page once.

If the repository belongs to a GitHub organization with OAuth app access restrictions,
an organization owner must first approve the Streamlit app (GitHub: Settings →
Applications → Authorized OAuth Apps → Streamlit → Grant).

Without `LLM_API_KEY` the app still works; the chat shows "Agent chat is not configured on this
deployment."

### Cost limits

- 5 questions per browser session (`APP_SESSION_LIMIT`) and 20 per UTC day for the whole
  app (`APP_DAILY_LIMIT`); the day resets at 00:00 UTC.
- Every question that reaches the agents counts, including refused, budget-stopped and failed
  ones. Empty or too-long questions do not count.
- One question runs at a time; others get "Another question is being answered."
- Each question is capped at 16 LLM calls and 20 tool calls. The $5 hard limit in OpenAI is
  the final safety net.
- Pick `APP_DAILY_LIMIT` so that (monthly budget ÷ 30 ÷ cost per question) ≥ daily limit; at about $0.03 per question a $5 budget supports about 5 questions/day sustained, so the default of 20/day keeps abuse to about $0.60 a day.

## Tests

```bash
.venv/Scripts/python -m pytest -m "not regression and not network and not llm"   # fast run
.venv/Scripts/python -m pytest                       # offline suite: unit + regression tests;
                                                     # regression tests skip if
                                                     # data/cache/MONDO_0004975 is missing;
                                                     # network and llm tests are deselected
```

Any explicit `-m` replaces the default filter, so always add `and not llm` unless you mean to call the paid model.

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
