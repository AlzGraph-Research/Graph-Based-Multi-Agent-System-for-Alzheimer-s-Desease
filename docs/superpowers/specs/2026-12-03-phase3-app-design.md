# Design: Phase 3 — research app and public deploy

_Date: 2026-12-03 · Status: approved · Parent spec: [2026-12-02-agentic-integration-design.md](2026-12-02-agentic-integration-design.md) (§7, phase 3)_

## 1. Intent

The project is an **agentic system that helps researchers discover new pathways and candidate
genes for a disease**, with Alzheimer (MONDO_0004975) as the first and only disease for now.
Phase 2 built the agents (Orchestrator, Hypothesis, Critic) and a CLI. Phase 3 puts them in a
**public web app** for the course demo.

The app is a **research workbench, not just a chatbot**:
- researchers browse the data themselves: candidates, pathways, scores, evidence, graph;
- the agents' results, meaning hypothesis cards the Critic accepted, are shown in the app as a
  library, as well as in live chat answers.

## 2. Goals, non-goals, anti-goals

**Goals**
- A public URL where a visitor can:
  1. see what data the system uses and how well the ranking methods do;
  2. browse and filter novel candidate genes and pathways, open a gene or pathway, see its
     graph neighbourhood, paths to known Alzheimer genes and PubMed evidence, and export tables;
  3. read a library of Critic-accepted hypothesis cards made offline by the agents;
  4. ask the agents a free-form question and see answer, cards and trace.
- Cost per visitor and per day is capped (open access with limits, user choice "option 1").
- Same numbers in the app, the report and the demo video: everything comes from the frozen snapshot
  release plus one findings file.

**Non-goals**
- Saving visitors' live chat results for others (approach B; later, with phase 4's database).
- Running Mode 1 (data build) from the app, other diseases, login or admin role.
- Fixing the ranking science (#6). The app states it honestly instead.

**Anti-goals**
- Any untrusted text (PubMed abstracts, LLM output, data names) rendered as HTML/Markdown that can
  inject links, scripts or layout. (#29, M9)
- An unbounded bill: a visitor or a script spending the OpenAI key without limit.
- A hypothesis shown as a finding: every card and answer carries the in-silico disclaimer.
- Showing the teammate's old `hypotheses.json` as verified; it was never checked by the Critic.
- Loading a downloaded file that is not the pinned release asset. (#11)

## 3. Constraints

- Host: **Streamlit Community Cloud** (builder's call from the parent spec, confirmed in
  conversation): free, deploys from the public GitHub repo, secrets in its UI, ephemeral disk,
  one process that may restart or sleep at any time.
- Secrets on the host: `LLM_API_KEY`, `LLM_MODEL` (and optional `NCBI_API_KEY`). `NCBI_EMAIL` is
  optional; the app never asks for or shows an email.
- The app only **reads**: the snapshot zip and the findings file are downloaded from GitHub
  Releases at start-up and checked against sha256 values pinned in code.
- Existing agent API is reused unchanged in behaviour:
  `answer_question(question, kb, llm, budget) -> AgentResult` (answer, language, cards, trace,
  cited_pmids, stopped_by_budget, error) and the deterministic tools in `agents/tools.py`.
- Phase 4 swaps storage to Neo4j; app pages must call tools / KB functions, not reach into
  NetworkX internals directly, so the swap does not touch the UI.
- Git: issue → branch → PR → squash merge, merged by Daffa; no Claude co-author.

## 4. Approaches (chosen: A)

| | Approach | Trade-off |
|---|---|---|
| **A** | **Explorer pages + live chat; agent findings computed offline and published with the snapshot** | **Meets the research-workbench goal, cheap, reproducible, no database. Live chat results last only for the browser session (downloadable).** |
| B | A + live chat results saved to an external database as a growing library | Library grows, but needs a hosted DB and moderation of public writes; fits phase 4 |
| C | Chat only, with tables and graphs inside answers | Researchers cannot browse without asking; does not meet the goal |

Access options considered: open with limits (**chosen**), access code, bring-your-own-key.

## 5. Design

### 5.1 Pages

Streamlit multipage app, entry `app/streamlit_app.py`.

1. **Overview**
   - Disease, snapshot date, sources with counts (seed genes, STRING partners, pathways, papers).
   - Evaluation table per method (gene AUROC, recall@20; pathway AUROC, precision@10).
   - A plain note that simple baselines currently match or beat the graph methods (#6).
   - Short "how it works" diagram (Mode 1 build → snapshot → agents) and the in-silico disclaimer.
2. **Candidate genes**
   - Table of novel (non-seed) genes for a chosen method (rwr, rwr_degnorm, sp, aa).
   - Columns: rank, score, degree, hub flag, co-mention papers, top pathways.
   - Filter by keyword/topic (same matching as `search_pathways` / `find_candidates`), hide hubs,
     CSV download.
   - Selecting a gene opens the gene detail view (`explain_gene`):
     - scores per method;
     - pathways it belongs to;
     - shortest paths to seed genes (`paths_between`);
     - PubMed evidence list (PMID, title, year, link to pubmed.ncbi.nlm.nih.gov);
     - neighbourhood graph;
     - the Critic-accepted card for that gene from the findings library, if any.
3. **Pathways**
   - Ranked pathways for a chosen method (rwr_mass, rwr_sqrt, sp_mean, aa_mean), with enrichment
     p/q values and CSV download.
   - Pathway detail (`pathway_info`):
     - members, split into seed and novel candidates;
     - link to reactome.org;
     - a small member graph.
4. **Agent findings**
   - The offline library of Critic-accepted hypothesis cards: gene, chain, rationale, graph
     evidence, claims with PMIDs, uncertainty.
   - Grouped by the question or candidate that produced them, with the model name and date.
   - Filter by gene or pathway keyword; download as JSON or Markdown.
5. **Ask the agents**
   - Chat input → `answer_question`.
   - Shows the answer, accepted cards, and a collapsible trace panel (plan, tool calls, gate
     reports, decisions, verdicts, timings).
   - Shows remaining questions for this session and for today.
   - Result download (JSON or Markdown) for the session.
   - Example questions as buttons.

### 5.2 Offline agent findings (Mode 2 batch)

- New CLI command: `python -m alzgraph.agents findings --out dist/findings-<date>.json`.
- It runs `answer_question` over a fixed question set:
  - the sample questions;
  - "why is <gene> a candidate" for the top-N novel genes (N=10 default) of the best method.
- It writes a JSON with metadata (snapshot id, model, date, code commit) and per question:
  answer, accepted cards, cited PMIDs and trace.
- It is run locally by the team with the real key (paid, run deliberately) and uploaded as a
  second asset on a GitHub release.
- Only Critic-accepted cards are stored; the existing pipeline guarantees that.
- The teammate's `hypotheses.json` is not shown in the findings library. If shown anywhere, it is
  labelled "unverified (pipeline v1)".

### 5.3 Data loading and hardening (#11)

- On start-up the app downloads the snapshot zip and the findings JSON from pinned release URLs.
  Both are cached with `st.cache_resource` so it happens once per process.
- Each file's sha256 is checked against a constant in code. On a mismatch the app shows an
  error page and stops.
- `load_snapshot` raises `SnapshotError` for bad zip, bad JSON and a missing manifest key. It
  also refuses any zip entry over a size cap (zip-bomb guard).
- Local runs can point at local files via env (`ALZGRAPH_SNAPSHOT`, `ALZGRAPH_FINDINGS`) and skip
  the download.

### 5.4 Cost limits (option 1)

- Per browser session: at most **5** agent questions (`st.session_state`).
- Per process per day (UTC): at most **20** agent questions. This is an in-memory counter in a
  `st.cache_resource` object with a lock, and it resets at UTC midnight. A restart also resets it;
  that is accepted, and the owner should also set a monthly hard limit in the OpenAI dashboard
  (documented in the README).
- Concurrency: one agent run at a time per process (a lock); others see "busy, try again".
- When a limit is hit, the chat input is disabled with a clear message. Explorer and Findings
  pages stay usable.
- Existing per-question budget (16 LLM calls, 20 tool calls) and 2000-char question cap stay.
- Limits come from constants overridable by env/secrets (`APP_SESSION_LIMIT`, `APP_DAILY_LIMIT`).
- Missing `LLM_API_KEY` means the chat page says "agent chat is not configured" and everything
  else works.

### 5.5 Safe rendering (#29 M9)

- All untrusted text is shown in a way that cannot inject markup:
  - plain text elements or Markdown-escaped strings;
  - table cells as data, not HTML;
  - graph labels escaped before going into the graph HTML.
- No `unsafe_allow_html` on untrusted content.
- External links are built by the app from validated IDs only: PMID digits, `R-HSA-\d+`, Ensembl
  IDs. They are never taken from text.

### 5.6 Graph view

- Interactive neighbourhood graph of a gene or pathway with pyvis (already a dependency),
  embedded through `streamlit.components.v1.html`. Nodes are capped (e.g. 60) so pages stay fast.
- Node colour by type: seed, novel candidate, pathway.

### 5.7 Code layout

- `app/streamlit_app.py` plus `app/pages/*.py`: UI only.
- `src/alzgraph/app/` (testable without Streamlit):
  - `data.py`: download, sha256 pin, load KB and findings;
  - `views.py`: table/dataframe builders for genes, pathways, evaluation;
  - `limits.py`: session and daily counters;
  - `render.py`: escaping, link builders, card and trace to Markdown or JSON;
  - `graphviz.py`: subgraph to pyvis HTML.
- `requirements.txt` at the repo root for Streamlit Cloud (`-e .` plus `streamlit`). Streamlit is
  added to `pyproject.toml` as an optional `app` extra.

### 5.8 Phase 2 follow-ups folded in (#29)

These are fixed in this phase because the public app exposes them:
- M9 escaping (§5.5);
- PMID `and <number>` over-match;
- empty-bracket tidy;
- `decide_node` trace error text;
- M6 wasted plan call (if cheap);
- `resolve_gene` scan.

M7 (critic not shown graph data) stays open unless it is cheap.

## 6. Tests and done criteria

- Unit tests, offline, for `src/alzgraph/app/`:
  - views on `tiny_kb`;
  - limits: session, daily, UTC rollover, lock;
  - render: escaping of `<script>`, Markdown links and brackets; link builders reject bad IDs;
  - data: sha256 mismatch, bad zip, oversize entry → `SnapshotError`.
- Findings command tested with `FakeLLM` on `tiny_kb`.
- App smoke test with Streamlit's `AppTest` for each page against `tiny_kb` and a fake LLM.
- Paid checks stay opt-in (`-m llm`).
- **Done when:** the public URL loads all five pages, the findings library shows the published
  cards, and the sample questions get answers within limits. The URL goes in the README.

## 7. Left to the builder

- Exact layout and widgets, table columns beyond those listed, colours.
- Node caps; top-N for findings.
- Exact example questions, and the order of tasks in the plan.

## 8. Answers after the builder check

- **Query layer.** The Phase 2 tools are agent-shaped: capped, best-method only, with no
  subgraph. A new `src/alzgraph/app/queries.py` therefore gives the pages full ranked tables per
  method, full pathway members, enrichment p/q values and a capped subgraph. Only this module
  reads `kb.G` and `kb.A`, so it is the one place phase 4 swaps. `agents/tools.py` is not changed
  for the app. *(builder's call)*
- **Pins and order.**
  - Each sha256 pin covers the whole downloaded file (zip or JSON). The manifest's per-file
    hashes only catch corruption.
  - The order is: merge the code, run the findings command, upload it, commit the findings pin
    in a small PR, then deploy.
  - There is no unpinned fallback. With no findings pin, the Findings page says "no findings
    published yet", and the rest of the app works.
  - Dev and tests use a fixture findings file. *(builder's call)*
- **Findings release.**
  - The real findings come from one paid run, which needs the owner's go-ahead. That run is the
    plan's last checkpoint before deploy.
  - Findings are published on a new tag `findings-alzheimer-<date>`, as asset
    `findings-MONDO_0004975-<date>.json`. *(builder's call)*
- **Overview numbers.**
  - `analysis.summary` already holds gene AUROC, recall@20, pathway AUROC and precision@10 per
    method, including the `degree` baseline.
  - The counts come from the manifest (nodes, edges, seeds, pathways) and from the graph and
    evidence data (papers).
  - No re-export is needed, so the snapshot stays frozen.
- **What counts against the limits.**
  - Every question that reaches the agent counts, including refused, budget-stopped and
    failed ones, and example-question buttons too.
  - A question that is too long, or that arrives while another one is running, does not count.
  - Streamlit Cloud does not give the app a reliable client IP. The per-session limit is
    therefore a courtesy that a page refresh resets. The real bill guards are the daily limit
    and the OpenAI hard limit.
- **Card key.** `HypothesisCard.gene` already exists, and the gene detail view matches on it.
- **#29 M6/M7** are optional, decided by the builder.

## 9. Rulings made while drafting (for review)

- Hosting is Streamlit Community Cloud (parent spec left it open).
- Limits are 5 per session and 20 per day (lowered from 100 after the final review), in memory, plus an OpenAI dashboard hard limit.
- Findings are a separate release asset, so prompts or model can be re-run without
  re-freezing the data.
- The teammate's unverified hypotheses are not shown in the findings library.

## 10. Decisions after review

- The paid findings run is part of the plan, as its last checkpoint. The owner confirms again
  right before it runs.
- The owner accepts that the per-session limit is a courtesy. The bill guards are the 20-per-day
  limit and an OpenAI monthly hard limit of **$5**, which the README tells the owner to set.
