# Web platform: agent pages, Discover and Report (design)

Date: 2026-12-04 · Branch: `feat/web-platform` · Status: reviewed, awaiting owner approval

## 1. Intent

The course (Graph Mining, M2 SIA, Project 3) asks for *"a multi-agent AI system that takes a
disease name, collects knowledge from biomedical databases and the literature, builds a graph
and proposes new candidate pathways"*, with *"an explained report that cites the evidence for
each hypothesis"* and an evaluation that hides known links and checks they are found again.
Deliverables: a public URL and a demo video showing data → graph → analysis → results.

The current Streamlit app has the data and analysis but spreads them over exploration pages.
It never produces the report the course asks for, it only knows Alzheimer's disease, and the
"one agent per data source" part exists only as fixed pipeline steps. The owner also finds
Streamlit too template-like to design freely.

This project replaces the Streamlit app with a custom web platform:

- one page per collector agent (what it collected, with charts and graphs, plus a way to ask it
  for more data),
- a merged knowledge-graph page,
- a **Discover new pathways** flow (disease → search focus → live agent run → report),
- a **Report** in an academic style, including the hide-and-recover evaluation,
- the existing agent chat.

Success: a reviewer opens one public URL, picks a disease, watches the agents work, and reads
a cited report. The demo video can follow the sidebar from top to bottom.

## 2. Goals, non-goals, anti-goals

Goals

- Cover every Project 3 requirement visibly: disease name in, one agent per source, merged
  graph, ranking with graph algorithms, cited report, hide-and-recover evaluation.
- Any disease Open Targets knows. Alzheimer's is preloaded and instant; other diseases run live
  with visible per-agent progress.
- On every disease, the focus options: mechanism keywords, ranking method, exclude hubs,
  number of candidates.
- "Fetch more" per collector agent, triggered by the user or by the Orchestrator when a
  data-sufficiency gate fails.
- Add KEGG as a pathway source next to Reactome (the course lists it; the README already claims it).
- Academic look: style "C" and sidebar "B" (section 5).

Non-goals

- User accounts or private workspaces. All finished runs are visible to all visitors.
- Server-side rendering or SEO.
- New ranking algorithms or GNNs. The existing methods and evaluation stay as they are.
- Rewriting the data pipeline's science (thresholds, scoring) beyond parameters that "fetch
  more" exposes.

Anti-goals (failure even if it works)

- A report with citations the Critic did not check, or PMIDs not in the evidence. The existing
  PMID verification must hold in the report as it does in the chat.
- Unbounded cost: a public visitor must not be able to burn the OpenAI budget or keep the
  server busy indefinitely.
- Losing finished runs when the Space restarts.
- Presenting hypotheses as findings. The in-silico disclaimer stays on every result page.

## 3. Constraints

- Deadline: as soon as possible, but the owner confirmed there is enough time. **Every feature
  in this document is in scope and must be built to full quality; nothing is to be cut.** The
  owner will discuss the result with a teammate afterwards.
- Build order (each phase deployable on its own): 1) new UI shell, the four agent pages, the
  knowledge graph, the Report with evaluation and the chat, for Alzheimer's; 2) any disease
  live, plus Discover with per-agent progress; 3) KEGG, fetch-more (user and Orchestrator) and
  versions; 4) PDF export, version comparison, then removing Streamlit.
- Free hosting. OpenAI demo project with a $5 hard limit (as today).
- Repo rules: commit every change in small `type(scope): message` commits, never push to `main`,
  no Claude co-author trailer (CLAUDE.md, CONTRIBUTING.md).
- The Streamlit app stays online until the new platform is live. Then the README, the live URL
  and the submission PDF switch to the new URL.
- KEGG terms: the REST API is free for academic use, but bulk redistribution is not allowed. So
  KEGG data is stored only in a **private** HF dataset repo and never published in a GitHub release.
- Existing offline test suite must keep passing. Paid (`llm`) and `network` tests stay opt-in.

## 4. Approaches considered

UI technology

| Option | Trade-off | Decision |
|---|---|---|
| Streamlit + custom CSS | Least work, but layout stays rigid and looks templated | Rejected by owner |
| Python UI framework (NiceGUI, Reflex, Dash) | More freedom, one language, still constrained | Not chosen |
| **Custom frontend + Python API** | Full design freedom, more work, needs JS/TS | **Chosen by owner** |

Hosting

| Option | Trade-off | Decision |
|---|---|---|
| **A. One Docker container on Hugging Face Spaces** (FastAPI + built frontend) | One URL, 2 vCPU / 16 GB RAM, long jobs fine; sleeps when idle (~1–2 min wake), ephemeral disk, so runs must persist elsewhere | **Chosen by owner** |
| B. Vercel frontend + Render backend | Fast frontend, but 512 MB RAM and idle shutdown break 15–25 min runs; two URLs, CORS | Rejected |
| C. Vercel frontend + HF Spaces backend | Two deployments and CORS for little gain, since all data comes from the backend | Rejected |

Disease scope (Discover)

| Option | Decision |
|---|---|
| **A. Any disease** (Alzheimer preloaded; others live), with B's focus options on every disease | **Chosen by owner** |
| B. Alzheimer only with focus options | Rejected: misses "takes a disease name" |

## 5. Decided by the owner

Visual style "C (hybrid)", used across the whole app

- Controls, navigation, forms, tables: sans-serif (Inter or system UI).
- Long-form text (report body, hypotheses, page introductions): serif (e.g. Source Serif 4 or
  Georgia).
- White pages, warm off-white panels (`#f7f6f2`, border `#e7e3da`), one dark-blue accent
  (`#1e4e8c`). Journal-style tables (top and bottom rules), numbered tables and figures with
  captions, superscript citation markers that link to the reference list.
- The Report has a sticky table of contents on the side.

Navigation "B": a left sidebar that follows the research workflow

```
AlzGraph
[ Alzheimer disease ▾ ]         ← disease/run selector
1 · COLLECT
   Open Targets   ●             ← per-agent status: ● done ◐ running ○ waiting ✕ failed
   STRING         ●
   Pathways (Reactome + KEGG) ●
   PubMed         ●
2 · GRAPH
   Knowledge graph
3 · DISCOVER
   New pathways
4 · RESULTS
   Reports & evaluation
   Ask the agents
```

Plus a Home page (what the system is, how to use it, pick a disease).

Page behaviour (agreed in the conversation)

- **Agent pages**: what the agent collected (counts, a chart, a table, and a small graph where
  it fits, such as STRING's network around seeds), and an *Ask this agent to fetch more* panel:

  | Agent | "Fetch more" parameters |
  |---|---|
  | Open Targets | seed score threshold (`SEED_MIN_SCORE`), max seeds (`MAX_SEEDS`) |
  | STRING | partners per seed (`PARTNERS_PER_SEED`: 10 → 20/30), min confidence (`STRING_MIN_SCORE`) |
  | Pathways | include KEGG on/off; retry failed Reactome genes |
  | PubMed | papers per candidate gene (`PAPERS_PER_GENE`); a targeted search for one gene |

  A fetch-more creates a **new version** of the run: downstream steps (merge, ranking,
  evaluation) are recomputed. Old versions are kept and can be compared in the Report.
- **Orchestrator-triggered fetch more**: after collection, deterministic data-sufficiency gates
  run (e.g. too few seeds, a sparse PPI network, many candidates without papers). If one fails,
  the Orchestrator LLM picks one fetch-more action, bounded to one automatic round per run.
  The decision appears in the run trace.
- **Discover**: three steps. (1) Disease: search Open Targets by name, pick a match, the same
  disambiguation as the CLI's `choose_disease`. (2) Focus: keywords, method (default: best by
  evaluation), exclude hubs, number of candidates. (3) Run: live progress per agent; if the
  disease already has a finished run, collection is skipped and only the focus step runs.
  Then Hypothesis + Critic write cards for the top candidates (**at most 5 per discovery**),
  and the result opens as a Report.
- **Report** sections: Abstract · 1 Data (per source) · 2 Knowledge graph (figure) ·
  3 Evaluation (hide-and-recover tables, gene and pathway level, with baselines) · 4 Candidate
  genes · 5 Candidate pathways (known vs new) · 6 Hypotheses (Critic-accepted cards with
  verified citations) · 7 Limitations · References. Downloadable as Markdown and as PDF (print
  stylesheet).
- **Ask the agents**: the existing chat, with the trace shown as a step timeline. It works on
  the selected disease's run.
- Agent prompts and the refusal rule stop being hard-coded to Alzheimer's. They take the
  disease name from the loaded run.

## 6. Architecture

```
Browser ──► HF Space (Docker, one URL)
              ├─ FastAPI (uvicorn)
              │    ├─ /api/...            JSON API (section 7)
              │    ├─ /api/.../events     Server-Sent Events for live progress
              │    └─ /                   built frontend (static files)
              ├─ Job worker              runs collection and discovery jobs one at a time (queue)
              ├─ Run store               local disk cache  ⇄  private HF dataset repo (persistent)
              └─ Python package alzgraph (sources, graph, ranking, agents), reused as is
```

Frontend: Vite + React + TypeScript, Tailwind CSS, shadcn/ui components, Cytoscape.js for
graphs, Recharts for charts, React Router. A static build is served by FastAPI.

Backend: FastAPI in a new `alzgraph.api` package. It reuses `alzgraph.app.queries`,
`alzgraph.app.chat` and `alzgraph.app.limits`, which have no Streamlit dependency. It replaces
`alzgraph.app.state` and `app/pages/`.

### Data model

- **Run** = one disease's collected and analysed dataset, versioned.
  `run_id = <disease_id>`, `version = 1, 2, ...`. Each version stores: settings (the
  fetch-more parameters), status per agent, log/trace events, and a **snapshot zip** in the
  existing format (`alzgraph.snapshot.export_snapshot`), extended with an optional `kegg.json`
  (snapshot `FORMAT` 2; format 1 still loads).
  A finished version is loaded with the existing `KnowledgeBase.from_snapshot`.
- **Discovery** = focus settings + the run version used + the agent result (cards, trace,
  cited PMIDs) + the report document (JSON with sections, so the frontend renders it and the
  Markdown export is generated from the same structure).
- Alzheimer's version 1 is seeded from the existing release snapshot
  (`data-alzheimer-2026-12-02`) and findings (`findings-alzheimer-2026-12-03`).

### Collection job (per run version)

Runs the existing steps in order. Each step is wrapped as a collector agent (Open Targets →
STRING → Pathways → PubMed), then merge, ranking and evaluation, then data-sufficiency gates,
an optional Orchestrator fetch-more round, and finally snapshot export and upload. Each step
emits progress events (`agent`, `status`, `message`, counts) to SSE. The existing caches under
`data/cache/<disease_id>/` are reused, so a fetch-more on STRING does not re-download Open Targets.

KEGG: two bulk REST calls (`list/hsa` for symbols, `link/pathway/hsa` for gene–pathway links)
plus `list/pathway/hsa` for names. KEGG pathways become `pathway` nodes with `source="kegg"`,
next to Reactome. Ranking and evaluation treat them like Reactome pathways.

### Limits (public deployment)

- One job at a time. Others wait in a visible queue.
- Collection runs (new disease or fetch-more): `APP_DAILY_RUNS` per UTC day for the whole app,
  default 3.
- Discoveries (LLM): each counts against the existing daily question limit and is capped by
  the per-question `Budget`. At most 5 cards per discovery.
- Chat: the existing 5-per-session and 20-per-day limits.
- Counters persist in the run store, so a Space restart does not reset them.

## 7. API sketch

```
GET  /api/diseases/search?q=alzheimer          Open Targets matches
GET  /api/runs                                 finished runs (disease, versions, counts)
POST /api/runs {disease_id}                    start collection (or return existing)
GET  /api/runs/{id}                            latest version: status, per-agent status, counts
GET  /api/runs/{id}/events                     SSE progress
POST /api/runs/{id}/fetch-more {agent, params} new version
GET  /api/runs/{id}/agents/{agent}             agent page data (tables, chart series, small graph)
GET  /api/runs/{id}/graph?center=&max_nodes=   subgraph as Cytoscape elements
GET  /api/runs/{id}/genes, /pathways, /genes/{g}, /pathways/{p}   (from queries.py)
GET  /api/runs/{id}/evaluation
POST /api/discoveries {run_id, version, focus}  start discovery
GET  /api/discoveries/{id}                     status and report document
GET  /api/discoveries/{id}/events              SSE progress
GET  /api/discoveries/{id}/report.md           Markdown export
POST /api/ask {run_id, question}               chat (existing handle_question)
GET  /api/health
```

## 8. Testing

- Backend: pytest with FastAPI `TestClient`. Jobs run against the existing fakes, the cached
  fixtures and the tiny findings file. Network and LLM stay behind the `network` and `llm`
  markers. The current suite keeps passing.
- Frontend: TypeScript type-check and production build. A few component tests (Vitest) for
  the report renderer and the citation links.
- One smoke test that starts the API with the built frontend and loads the main pages.

## 9. Deployment and switch-over

- `Dockerfile` (Python 3.11 + built frontend), HF Space secrets: `LLM_API_KEY`, `LLM_MODEL`,
  `HF_TOKEN` (write to the private dataset), `NCBI_API_KEY` and `NCBI_EMAIL` (faster PubMed),
  plus the limit settings.
- When the Space works: update the README (live URL, run instructions), remove `app/`,
  `alzgraph.app.state`, the Streamlit tests and the Streamlit dependency, and update the
  deliverables checklist.

## 10. Calls made during review (proposed by Claude, open to the owner's correction)

1. **Discovery is a fixed, deterministic flow**, not a question to `answer_question`.
   - **Flow:** `find_candidates` with the focus settings, then `ranking_sanity` and
     `evidence_coverage`, then on failure one Orchestrator `GateDecision` (as in the chat), then
     per target gene `write_card` and `critique` with the existing revision loop.
   - **Abstract:** written by one Orchestrator call. It may cite only PMIDs from accepted cards,
     and `strip_unverified_pmids` is applied.
   - **Limitations:** templated text (the existing `LIMITATIONS` list).
   - **Budget:** its own `Budget` of 24 LLM and 20 tool calls. It reuses the existing node
     functions where possible.
2. **Preloaded Alzheimer.**
   - Version 1 is the release snapshot, without KEGG, with the existing findings library
     attached.
   - At setup a collection job builds version 2 from the cached data with KEGG enabled. This
     costs CPU only, no LLM. Version 2 becomes the default.
   - One default discovery runs on it (empty keywords, best method, 5 cards, about $0.05). The
     Alzheimer Report therefore exists before any visitor arrives.
   - New diseases include KEGG by default.
3. **Known vs new pathway.**
   - Rule: the existing report rule. A pathway is "known" when it is enriched in seed genes
     (hypergeometric p < 0.05 and at least 2 seed members). Otherwise it is "new (weak
     support)".
   - KEGG maps from the *Human Diseases* category (`hsa05xxx`) are left out of pathway ranking
     and evaluation. They are disease maps that hold the seeds by construction, not mechanisms.
4. **Queues.**
   - Collection jobs run in a separate worker process, one at a time, with their own queue.
   - Discoveries and chat do not wait behind a collection. They share one LLM lock, so one LLM
     job runs at a time, as the chat does today.
5. **Version comparison.**
   - A small "Versions" table in Report section 1: per version, the settings changed, the
     node/edge/seed counts and the best AUROC.
   - It is served by `GET /api/runs/{id}/versions`.
   - The agent pages get a version picker.
6. **Citations.**
   - Superscript markers and the References list come only from Critic-accepted cards.
   - Other sections may list retrieved PubMed papers as "retrieved literature (not reviewed by
     the Critic)", with PMID links and no superscript.
7. **Auto fetch-more cost.** The Orchestrator call during collection is part of that run's
   `APP_DAILY_RUNS` slot, not the question limit.

## 11. Left to the builder

- Exact component structure, state management and styling tokens within section 5.
- Data-sufficiency gate thresholds (start from the existing gates and `MIN_SEEDS`).
- Job worker mechanics (thread or subprocess) and the SSE event format.
- Chart choices per agent page.
- How run-store sync to the HF dataset is batched.
