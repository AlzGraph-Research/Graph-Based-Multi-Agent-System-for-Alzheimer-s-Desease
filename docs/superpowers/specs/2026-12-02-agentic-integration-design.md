# Design: integrate the pathway pipeline and build the agent layer

_Date: 2026-12-02 · Status: approved_

## 1. Intent

The course project (Graph Mining, Project 3) asks for an **agentic system that discovers
new pathways for a disease**, reachable at a public URL for the demo.

A teammate (`Heroheru`) already wrote a working, non-agentic pipeline in
[Heroheru/Disease_Gene_Pathway_Discovery_Pipeline](https://github.com/Heroheru/Disease_Gene_Pathway_Discovery_Pipeline):
one script, `Code/pipeline.py` (~1000 lines), that goes
Open Targets → STRING → Reactome → PubMed → NetworkX graph → ranking (RWR, shortest path,
Adamic-Adar) → hidden-gene evaluation → LLM hypotheses → `report.md` + graph figures.
It has been run for Alzheimer disease (MONDO_0004975).

This work brings that code into this repo as a set of reusable **tools**, and builds a small
**agent layer** on top so that a user can ask free-form questions about Alzheimer and get
cited, checked answers.

## 2. Goals, non-goals, anti-goals

**Goals**
- The teammate's pipeline lives in this repo, split into modules, with the same results on the
  same data.
- A user types a free-form question about Alzheimer (e.g. "Which candidate genes relate to
  neuroinflammation?", "Why is SRC a candidate? Show the path", "Which pathways connect APOE
  and TREM2?") and gets an answer built from the graph, with citations that were checked.
- Agent decisions are visible (a trace per question) and their behaviour is tested.
- LLM cost stays low and bounded per question.
- All work goes through GitHub Issues → branch → PR → squash merge, as in CONTRIBUTING.md.

**Non-goals (for now)**
- Other diseases in the public app. The CLI keeps supporting any disease locally; the app is
  Alzheimer-only until it works well.
- Running the full 15–25 minute data pipeline from the public app.
- Neo4j, more data sources (KEGG) and more data in the first two phases (they come later, see §7).
- Rewriting the ranking science. Known weaknesses (baselines beat graph methods, hub bias) get
  their own issues; they are not fixed during the move.

**Anti-goals (a failure even if it runs)**
- A citation in an answer that the Critic did not verify against the paper text.
- An answer presented as a finding instead of an in-silico hypothesis.
- A question that triggers unbounded LLM calls or re-downloads data.
- Secrets or large data committed to git.

## 3. Constraints

- Public demo, free hosting (Streamlit Community Cloud or Hugging Face Spaces): no database
  server, ephemeral disk, secrets via the platform.
- PubMed and Reactome rate limits: the full pipeline takes ~15–25 min per disease.
- LLM provider: **OpenAI**. The code keeps the teammate's OpenAI-compatible settings
  (`LLM_API_KEY`, `LLM_MODEL`, optional `LLM_BASE_URL`), so the provider stays swappable.
  The Orchestrator may use a cheaper model than Hypothesis/Critic (separate env variables).
- Commits are authored by the human only; no Claude co-author trailers.
- Python 3.11+ (the teammate used 3.11).

## 4. Approaches considered

| | Approach | LLM calls / run | Trade-off |
|---|---|---|---|
| A | Fixed pipeline; LLM only writes (Hypothesis) and checks (Critic) | ~20–30 | Cheapest and fully reproducible, but no agent makes a real decision; weak for an "agentic" project |
| **B** | **3 LLM agents (Orchestrator, Hypothesis, Critic) over deterministic tools** | **~30–50** | **Real, visible decisions at bounded cost; slightly less reproducible (mitigated by caching and a decision log)** |
| C | Free-form supervisor with 4–5 LLM agents (e.g. CrewAI) | 100+ | Most "agentic", but costly, unpredictable and hard to evaluate |

The 10-agent design in `PD_multi_agent_pipeline.canvas` is a draft reference only; it was
judged too many agents and too costly. **B was chosen.** A single agent with all tools was
also dropped: it contradicts the multi-agent framing and is hard to evaluate.

## 5. Architecture

### 5.0 Two modes: building data vs answering questions

The system has two separate modes. Only the second one is agentic.

```
 ┌── MODE 1: BUILD DATA (offline, team) ─────┐     ┌── MODE 2: ANSWER (online, public) ─────┐
 │  CLI: python -m alzgraph.cli alzheimer    │     │  user: "why is SRC a candidate?"       │
 │  OpenTargets → STRING → Reactome → PubMed │     │     ▼                                  │
 │  → graph → ranking → evaluation           │     │  Orchestrator (LLM) picks tools        │
 │  deterministic, NO LLM                    │     │  → Hypothesis ⇄ Critic                 │
 │  15–25 min, run occasionally              │     │  → answer + citations in seconds       │
 └──────────────┬────────────────────────────┘     └──────────────▲─────────────────────────┘
                └───────► SNAPSHOT (frozen graph) ────────────────┘
                          read-only for the app
```

- **Mode 1** is the teammate's pipeline. Fetching data needs no decisions (the sources and
  their order never change), so it uses no LLM; failed API calls are retried in code. It is run
  by the team on their own machines (later possibly a GitHub Actions job) and produces the
  snapshot (§5.2).
- **Mode 2** is the agent system. The public app **only reads** the snapshot: it never
  downloads source data and never writes. There is one Orchestrator, and it belongs to Mode 2.
- **No admin role or login in the app.** The split between the modes is by process, not by
  user role: only people with repo access and API keys can run Mode 1, and every app visitor
  can only ask questions. An admin role becomes necessary only if the app later gets a button
  that triggers Mode 1 (e.g. "add a disease", "refresh data"), because that spends API quota
  and 15–25 minutes; that is part of phase 5.
- In phase 4 the snapshot moves into Neo4j. Its role stays the same: Mode 1 writes it,
  Mode 2 reads it.

### 5.1 Mode 2 flow

```
 user question (Streamlit chat)
        │
        ▼
 ┌──────────────── Orchestrator (LLM, cheap model) ────────────────┐
 │ 1. intent → plan: pick tools from a fixed list                   │
 │ 2. reads Gate reports → picks an action from a fixed menu        │
 └───────┬───────────────────────────────────────────────▲─────────┘
         │ tool calls                                    │ structured reports
 ┌───────▼───────────── Tool layer (deterministic) ──────┴─────────┐
 │ query tools: find_candidates · explain_gene · paths_between ·    │
 │              pathway_info · search_literature                    │
 │ Gates: ranking sanity · evidence coverage                        │
 │ built on: graph snapshot (NetworkX) + ranking + evaluation       │
 └───────┬─────────────────────────────────────────────────────────┘
         │ top-k candidates + graph paths + abstracts
 ┌───────▼────────┐  revise (max 2)  ┌──────────────────────────────┐
 │ Hypothesis (LLM)│ ◄──────────────► │ Critic (LLM + PubMed tool)   │
 └────────────────┘                  └──────────────┬───────────────┘
                                                    │ verified only
                                          answer + trace + citations
```

Orchestration is a **LangGraph** state graph: deterministic nodes for tools and gates,
LLM nodes for the three agents, conditional edges for the Gate and Critic loops.

### 5.2 Tool layer (from the teammate's pipeline)

Package `src/alzgraph/`, split along the existing step functions:

| Module | From `pipeline.py` |
|---|---|
| `config.py` | constants block (thresholds, RWR restart, eval settings) |
| `sources/opentargets.py`, `string_db.py`, `reactome.py`, `pubmed.py` | `step_opentargets`, `step_string`, `step_reactome`, `step_pubmed`, `eutils`, `esearch`, `fetch_evidence` |
| `graph/build.py` | `build_graph`, `ppi_graph`, `pathway_members` |
| `ranking/methods.py` | `rwr`, `adamic_adar`, `gene_scores`, `enrichment`, `pathway_scores` |
| `ranking/evaluate.py` | `evaluate`, `auroc`, `top_k`, `best_method` |
| `evidence/packets.py` | `build_packet` |
| `report/` | `write_report`, `draw_png`, `write_html`, `build_subgraph` |
| `cli.py` | `main()`: keeps the teammate's CLI (any disease, `--auto`, `--refresh`, `--skip-llm`) |

Fixes made during the move (behaviour-preserving): data paths relative to the repo root
instead of `../data`; `pyvis` added to requirements; `.env.example` instead of `.env`.

### 5.3 Data snapshot

- The Alzheimer data is built once locally with the CLI and **frozen** (date recorded), so the
  app, the report and the demo video show the same numbers.
- The snapshot (~11 MB: source JSONs + graph + rankings + evaluation) is published as a
  **GitHub Release asset**, not committed. The app downloads it at start-up.
- `graph.pkl` is replaced by a portable format (node-link JSON) because pickles break across
  library versions and are unsafe to load from a download.

### 5.4 Agents

All agent outputs are **structured** (JSON schema / Pydantic), never free text parsed with regex.

**Orchestrator**
- *Intent → plan.* Maps the question to a short plan over the query tools, e.g.
  "neuroinflammation candidates" → `find_candidates(topic="neuroinflammation")` →
  Hypothesis/Critic for the top results. Out-of-scope questions (other diseases, medical
  advice) get a fixed refusal message.
- *Gate decisions.* Reads a Gate report and picks one action from a menu:
  `accept`, `rerank_degree_normalised`, `exclude_hubs`, `fetch_more_literature`,
  `answer_with_caveat`. Free-form actions are not allowed.
- Budget guard: at most N LLM calls and N tool calls per question (configurable); when hit,
  it answers with what it has and says so.

**Hypothesis agent**: writes a hypothesis card per candidate: proposed chain
(gene → pathway → Alzheimer mechanism), rationale, graph evidence, citations (PMIDs from the
evidence packet only), uncertainty.

**Critic agent**: for each card: every claim has a citation; every cited PMID is in the packet
and the abstract supports the claim; no network score is presented as a paper. Verdict:
`accept` / `revise` (back to Hypothesis, max 2 rounds) / `need_more_evidence` (Orchestrator
calls `search_literature`). Rejected cards are dropped, never shown. This replaces the
current regex PMID check, which lets `[0]` and `[network:…]` through.

**Gates (deterministic, no LLM)**
- *Ranking sanity:* share of hub genes in the top-k (degree above a percentile), known genes
  leaking into the "novel" list, candidates without a supporting path.
- *Evidence coverage:* candidates with zero co-mention papers.

**Topic focus** (e.g. "neuroinflammation"): the topic is matched to Reactome pathways by
name; the Orchestrator may refine the match from the list of pathway names it is shown.
Candidates are then restricted to genes in those pathways and ranked with the selected method.

### 5.5 Tests: "the agents work well"

1. **Unit tests** for tools on a small fixture graph, no network access.
2. **Regression test**: the modular code reproduces the teammate's Alzheimer evaluation table
   and top-10 genes from the same cached data.
3. **Agent behaviour tests**, each a scenario with an expected outcome:
   - Orchestrator: ~20 sample questions → expected tool plan; out-of-scope → refusal;
     Gate report "8/10 hubs" → `rerank_degree_normalised` or `exclude_hubs`.
   - Critic: a card with a fabricated PMID, a `[0]` citation, or a score cited as a paper →
     `revise`/reject.
   - Budget: a loop-inducing scenario stops at the limit.

   Run with a **mocked LLM** in CI, and opt-in (`pytest -m llm`) against the real model.
4. **Trace**: every question logs the plan, tool calls, gate reports, decisions and verdicts;
   the app shows it in an expandable panel.

## 6. GitHub workflow

- One **milestone** per phase, one **Issue** per task, labels from CONTRIBUTING
  (`agents`, `graph`, `ranking`, `eval`, `app`, `data`, `docs`) created first.
- Branch per issue (`feat/…`, `chore/…`), PR with the template and `Closes #n`, squash merge,
  branch deleted. No direct pushes to `main`.
- **Review and merge, for now:** Daffa reviews and merges the PRs without a second reviewer. This departs from
  CONTRIBUTING.md's "at least one teammate approves"; `main` therefore gets no branch-protection
  rule that requires an approval (it would block self-merge). Revisit when teammates join the
  coding work, and update CONTRIBUTING.md then.
- The commit that imports the teammate's code is authored by Daffa with
  `Co-authored-by: Heroheru <102658046+Heroheru@users.noreply.github.com>`.
  No Claude co-author trailers anywhere.

## 7. Phases

| Phase | Content | Done when |
|---|---|---|
| 1. Integration | repo hygiene (gitignore, `.env.example`, labels, canvases → `docs/drafts/`); import pipeline; split into modules; regression test; frozen snapshot release | regression test passes; snapshot downloadable |
| 2. Agents | query tools; Gates; Orchestrator, Hypothesis, Critic in LangGraph; behaviour tests; trace | behaviour tests pass with mocked and real LLM |
| 3. App + deploy | Streamlit chat + graph view + trace panel; public deploy | public URL answers the sample questions |
| 4. Neo4j | graph stored in Neo4j (AuraDB Free); `paths_between` etc. backed by Cypher; NetworkX still runs the algorithms | same answers as phase 3 |
| 5. More data | KEGG; larger seed/partner settings; other diseases in the app | decided after phase 3 |

The app comes before Neo4j so a working demo exists early; the tool interfaces hide the
storage backend, so Neo4j swaps in without changing the agents.

## 8. Left to the builder

Exact module boundaries, the Pydantic schemas, prompt wording, budget limits, hub percentile,
the sample-question set, fixture graph contents, and the hosting platform choice in phase 3.

## 9. Decisions after review

- LLM provider: OpenAI (exact models left to the builder, set through env variables).
- The Parkinson canvases move to `docs/drafts/` as part of phase 1 repo hygiene.
- PRs are reviewed and merged by Daffa alone for now (§6).
