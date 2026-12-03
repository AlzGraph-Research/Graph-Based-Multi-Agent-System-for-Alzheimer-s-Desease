# Web Platform Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Streamlit app with a custom web platform (FastAPI + React) that collects
data for any disease with one agent per source, builds and ranks the knowledge graph, runs a
focused discovery with Hypothesis/Critic agents, and presents an academic, cited Report with
the hide-and-recover evaluation.

**Architecture:** One Docker container on Hugging Face Spaces. FastAPI (`alzgraph.api`) serves
a JSON API, Server-Sent Events and the built Vite/React frontend (`web/`). Collection jobs run
in a separate worker process, one at a time. Discoveries and chat run in threads behind one
LLM lock. Finished runs, discoveries and counters live in a run store on local disk, mirrored
to a private HF dataset repo. The existing `alzgraph` package (sources, graph, ranking, agents,
snapshot) is reused and extended, not rewritten.

**Tech Stack:**
- Backend: Python ≥ 3.11, FastAPI, uvicorn, sse-starlette, huggingface_hub, NetworkX, LangGraph,
  OpenAI, pytest + httpx `TestClient`.
- Frontend: Node 24, Vite, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, React Router,
  Cytoscape.js, Recharts, Vitest + Testing Library.

**Spec:** `docs/superpowers/specs/2026-12-04-web-platform-design.md`. Read it before any task.

## Global Constraints

- Branch `feat/web-platform`. Commit after every task step that says so, with format
  `<type>(<scope>): <imperative message>`. Scopes: `agents`, `graph`, `ranking`, `eval`, `app`,
  `data`, `docs`, plus `api` and `web` for this plan. **Never** add a `Co-Authored-By: Claude`
  trailer or a "Generated with Claude Code" line.
- Every feature in the spec is in scope at full quality. Nothing is cut.
- Visual style "C": sans-serif UI (Inter, then system-ui); serif long text ("Source Serif 4",
  then Georgia); background `#ffffff`, panel `#f7f6f2`, border `#e7e3da`, accent `#1e4e8c`,
  text `#1d1d1d`; journal tables (1.5px top and bottom rule, 1px header rule); numbered
  "Table N." / "Figure N." captions; superscript citations.
- Navigation "B": the left sidebar groups `1 · COLLECT` (Open Targets, STRING,
  Pathways (Reactome + KEGG), PubMed), `2 · GRAPH` (Knowledge graph), `3 · DISCOVER`
  (New pathways) and `4 · RESULTS` (Reports & evaluation, Ask the agents), plus a disease/run
  selector at the top. Status glyphs: ● done, ◐ running, ○ waiting, ✕ failed.
- The in-silico line (`IN_SILICO_LINE` in `alzgraph.agents.graph`) appears on every result page
  and in every report.
- Superscript citations and the References list come **only** from Critic-accepted cards. Other
  papers are labelled "retrieved literature (not reviewed by the Critic)" and get no superscript.
- Limits:
  - At most 5 cards per discovery.
  - Discovery `Budget(max_llm_calls=24, max_tool_calls=20)`.
  - `APP_DAILY_RUNS` default 3 (collection runs per UTC day).
  - Chat keeps `APP_SESSION_LIMIT` 5 and `APP_DAILY_LIMIT` 20.
  - Discoveries also count against `APP_DAILY_LIMIT`.
  - One automatic Orchestrator fetch-more round per run, counted in that run's slot.
- KEGG data is never published in a GitHub release. It lives only in the private HF dataset.
- KEGG `hsa05xxx` (Human Diseases) maps are excluded from pathway ranking and evaluation.
- Pathway "known" rule: enrichment p < 0.05 **and** ≥ 2 seed members. Otherwise "new (weak support)".
- Offline test suite stays green:

  ```
  .venv/Scripts/python -m pytest -m "not regression and not network and not llm"
  ```

  Paid (`llm`) and `network` tests stay opt-in.
- Frontend checks:

  ```
  npm --prefix web run typecheck
  npm --prefix web run test -- --run
  npm --prefix web run build
  ```

## Review Focus

1. **Disease too thin to analyse.**
   - Cases: no Open Targets hits, or fewer than 10 seeds.
   - Expected: the run ends `failed` with a readable reason, or `done` with the evaluation note
     "Too few seed genes…", and the Report shows that note instead of empty tables.
   - Tests: Task 14 (`test_collect_fails_readably_without_seeds`) and Task 6
     (`test_report_shows_evaluation_note`).
2. **Space restarts mid-job.**
   - Expected: no version stays `running` forever. On startup, unfinished versions and
     discoveries become `failed` with reason "interrupted by a server restart", and the daily
     counters survive.
   - Tests: Task 2 (`test_store_marks_interrupted_on_open`) and Task 4
     (`test_counters_survive_reopen`).
3. **No `LLM_API_KEY`.**
   - Expected: browsing, collection and reports work. Discover and Ask answer "unconfigured"
     with the existing message, and nothing crashes.
   - Tests: Task 4 (`test_ask_unconfigured`) and Task 7 (`test_discovery_unconfigured`).
4. **Same disease requested twice at once.**
   - Expected: the second request returns the queued or running version, not a second job.
   - Test: Task 15 (`test_post_run_is_idempotent_while_active`).
5. **Focus keywords that match no pathway.**
   - Expected: the discovery finishes `done` with the candidates' `empty_reason`, no cards, and
     a valid Report whose Hypotheses section says why it is empty.
   - Test: Task 6 (`test_discover_no_match_gives_empty_report`).

---

# Phase 1: platform for the preloaded Alzheimer run

### Task 1: Make the agents disease-generic

**Files:**
- Modify: `src/alzgraph/agents/prompts.py`, `src/alzgraph/agents/graph.py:15-16,132,217,269,391`, `src/alzgraph/agents/writers.py:5,100-130`, `src/alzgraph/agents/findings.py:21,70-76`
- Test: `tests/agents/test_llm_layer.py`, `tests/agents/test_graph.py`, `tests/agents/test_prompts_disease.py` (new)

**Interfaces:**
- Produces:
  - `prompts.for_disease(disease: str) -> Prompts`. `Prompts` is a frozen dataclass with fields
    `plan`, `gate`, `answer`, `hypothesis`, `critic` and `refusal`.
  - `writers.write_card(llm, budget, kb, gene, packet, language, feedback=())`: unchanged
    signature, but it uses `for_disease(kb.disease_name).hypothesis`.
  - `writers.critique(llm, budget, card, packet, disease: str)`.
  - `findings.CANDIDATE_TEMPLATE` gains a `{disease}` field.
- The module constants `ORCHESTRATOR_PLAN`, `ORCHESTRATOR_GATE`, `ORCHESTRATOR_ANSWER`,
  `HYPOTHESIS`, `CRITIC` and `REFUSAL_TEXT` stay, equal to `for_disease("Alzheimer's disease")`,
  so existing callers and tests keep working.

- [ ] **Step 1: Write failing tests** in `tests/agents/test_prompts_disease.py`

```python
from alzgraph.agents import prompts

def test_for_disease_replaces_every_alzheimer_mention():
    p = prompts.for_disease("Parkinson disease")
    for text in (p.plan, p.gate, p.answer, p.hypothesis, p.critic, p.refusal):
        assert "Alzheimer" not in text
    assert "Parkinson disease" in p.plan and "Parkinson disease" in p.refusal

def test_alzheimer_constants_unchanged():
    assert prompts.REFUSAL_TEXT == prompts.for_disease("Alzheimer's disease").refusal
    assert prompts.ORCHESTRATOR_PLAN == prompts.for_disease("Alzheimer's disease").plan

def test_refusal_uses_kb_disease(tiny_kb):  # tiny_kb disease name is "Test disease"
    from alzgraph.agents.graph import answer_question
    from alzgraph.agents.schemas import Plan
    from tests.agents.fakes import FakeLLM
    fake = FakeLLM({"orchestrator": [Plan(in_scope=False, refusal_reason="x", language="English",
                                          steps=[], focus_genes=[])]})
    r = answer_question("Tell me about diabetes", tiny_kb, fake)
    assert r.answer == prompts.for_disease("Test disease").refusal
```

Add one assertion to the existing graph test that checks hypothesis prompts: the system prompt
passed to the `hypothesis` and `critic` roles contains `"Test disease"`. Record the `system`
argument in `FakeLLM.calls` as a third tuple item, and update the existing unpacking sites.

- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/agents -q`. Expected: the new tests fail.
- [ ] **Step 3: Implement.**
  - Write the prompt templates with a `{disease}` placeholder and use `str.replace("{disease}",
    disease)`, not `format`, because the prompts contain literal braces.
  - In `graph.py`, build `P = for_disease(kb.disease_name)` once in `_build` and in
    `plan_question`; `plan_question` gains a `disease: str` parameter.
  - Update `default_questions` so it formats the template with `disease=kb.disease_name`.
- [ ] **Step 4: Run** the full offline suite. Expected: PASS (187 + new).
- [ ] **Step 5: Commit** `refactor(agents): take the disease name from the knowledge base`

### Task 2: Run store

**Files:**
- Create: `src/alzgraph/api/__init__.py`, `src/alzgraph/api/store.py`
- Modify: `src/alzgraph/snapshot.py` (expose raw sources), `pyproject.toml` (new `api` extra)
- Test: `tests/api/__init__.py`, `tests/api/conftest.py`, `tests/api/test_store.py`

**Interfaces:**
- Consumes: `export_snapshot`, `load_snapshot`, `KnowledgeBase.from_snapshot`.
- Produces:
  - `Snapshot` gains `sources: dict[str, dict]`: the raw `opentargets`, `string`, `reactome`,
    `pubmed_counts` and optional `kegg` JSON, keyed without `.json`. Snapshots without these
    files load with `{}`.
  - In `store.py`:

```python
AGENTS = ("opentargets", "string", "pathways", "pubmed")
Status = Literal["queued", "running", "done", "failed"]

@dataclass
class VersionMeta:
    disease_id: str; disease_name: str; version: int; status: Status
    agents: dict[str, Status]          # one entry per AGENTS name
    settings: dict                     # CollectSettings.to_dict() (Task 13); {} for seeded v1
    parent: int | None; changed: dict  # settings that differ from parent
    trigger: Literal["seed", "user", "fetch_more", "auto"]
    created_at: str; finished_at: str | None
    counts: dict | None                # manifest["counts"] once done
    best_auroc: float | None; error: str | None
    def to_dict(self) -> dict: ...
    @classmethod
    def from_dict(cls, d: dict) -> "VersionMeta": ...

class RunStore:
    def __init__(self, root: Path, remote: "Remote | None" = None): ...
    def runs(self) -> list[dict]           # [{disease_id, disease_name, default_version, versions:[VersionMeta.to_dict()]}]
    def versions(self, disease_id: str) -> list[VersionMeta]
    def get(self, disease_id: str, version: int) -> VersionMeta | None
    def default_version(self, disease_id: str) -> VersionMeta | None   # newest done; else None
    def active(self, disease_id: str) -> VersionMeta | None            # queued or running
    def new_version(self, disease_id: str, disease_name: str, settings: dict,
                    parent: int | None, trigger: str) -> VersionMeta   # status "queued", all agents "queued"
    def save(self, meta: VersionMeta) -> None
    def version_dir(self, disease_id: str, version: int) -> Path       # root/runs/<id>/v<n>
    def work_dir(self, disease_id: str) -> Path                        # root/runs/<id>/work (shared caches)
    def snapshot_path(self, disease_id: str, version: int) -> Path     # version_dir/snapshot.zip
    def append_event(self, disease_id: str, version: int, event: dict) -> int   # returns 1-based seq
    def events(self, disease_id: str, version: int, after: int = 0) -> list[dict]  # each has "seq"
    def kb(self, disease_id: str, version: int) -> KnowledgeBase       # cached, at most 4 in memory
    def findings(self, disease_id: str, version: int) -> Findings | None   # version_dir/findings.json
    def save_discovery(self, doc: dict) -> None                        # root/discoveries/<id>.json
    def discovery(self, discovery_id: str) -> dict | None
    def discoveries(self, disease_id: str | None = None) -> list[dict] # newest first, summary fields only
    def counter(self, name: str, day: str) -> int
    def incr(self, name: str, day: str) -> int                         # root/counters.json, locked

def seed_alzheimer(store: RunStore, snapshot_zip: Path, findings_json: Path | None) -> VersionMeta
```

  - `seed_alzheimer` copies the zip to v1 (`trigger="seed"`, `status="done"`, all agents `done`,
    `counts` and `best_auroc` from the snapshot) and copies the findings. It is idempotent: when
    v1 exists it returns it.
  - `Remote` protocol: `pull(root: Path) -> None` and `push(paths: list[Path]) -> None`. The
    store calls `push` after every `save`, `save_discovery`, `incr` and finished snapshot write.
    It defaults to `None`, meaning no sync. The HF implementation is in Task 12.
  - Opening a store marks every `queued`/`running` version and discovery as `failed` with
    `error="interrupted by a server restart"`.
  - Writes are atomic (write to temp, then `os.replace`), and a `threading.Lock` covers each
    JSON file.

- [ ] **Step 1: Write failing tests** in `tests/api/test_store.py`. Use `tiny_work` to build a
  snapshot, then `seed_alzheimer(store, zip, None)`.
  - `test_seed_creates_done_v1`: `store.default_version(DID).version == 1` and `.status == "done"`.
  - `test_seed_is_idempotent`: a second call keeps the version count at 1.
  - `test_new_version_increments_and_is_active`: v2 is `queued` and `store.active(DID).version == 2`.
  - `test_events_resume_after_seq`: append 3 events; `[e["seq"] for e in store.events(DID, 2, after=1)] == [2, 3]`.
  - `test_store_marks_interrupted_on_open`: set v2 `running`, reopen `RunStore(root)`; v2 is
    `failed` and its `error` contains "interrupted".
  - `test_kb_loads_and_caches`: `store.kb(DID, 1) is store.kb(DID, 1)`.
  - `test_snapshot_exposes_sources`: `load_snapshot(zip).sources["opentargets"]["disease"]["id"] == DID`.
- [ ] **Step 2: Run** `.venv/Scripts/python -m pytest tests/api -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement.**
  - Add the `api` extra: `fastapi>=0.115`, `uvicorn[standard]>=0.32`, `sse-starlette>=2.1`,
    `huggingface_hub>=0.26`, `httpx>=0.27`.
  - Add `httpx` to `dev`.
  - Install with `.venv/Scripts/python -m pip install -e ".[api,dev]"`.
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add a versioned run store with Alzheimer seeding`

### Task 3: Read API (runs, agent pages, graph, genes, pathways, evaluation)

**Files:**
- Create: `src/alzgraph/api/app.py`, `src/alzgraph/api/config.py`, `src/alzgraph/api/serialize.py`, `src/alzgraph/api/routes_runs.py`
- Test: `tests/api/test_read_api.py`, `tests/api/test_serialize.py`

**Interfaces:**
- Consumes: `RunStore` (Task 2) and `alzgraph.app.queries` (`overview`, `gene_evaluation`,
  `pathway_evaluation`, `gene_table`, `pathway_table`, `gene_detail`, `pathway_detail`, `subgraph`).
- Produces:
  - `config.ApiConfig`: a dataclass built by `ApiConfig.from_env()` with fields
    - `data_root: Path` (`ALZGRAPH_DATA_ROOT`, default `data/platform`)
    - `static_dir: Path | None`
    - `session_limit`, `daily_limit`, `daily_runs` (`APP_DAILY_RUNS`, default 3)
    - `hf_dataset: str | None` (`ALZGRAPH_HF_DATASET`) and `hf_token: str | None` (`HF_TOKEN`)
  - `app.create_app(config: ApiConfig, store: RunStore | None = None, llm_factory=None, jobs=None) -> FastAPI`.
    It mounts `static_dir` at `/` with an SPA fallback to `index.html` for non-`/api` paths.
  - `serialize.cytoscape(g: nx.Graph) -> dict`. It returns
    `{"nodes": [{"data": {"id", "label", "kind"}}], "edges": [{"data": {"id", "source", "target", "kind", "weight"}}]}`,
    where `kind` is one of `seed`, `novel`, `gene`, `pathway`, `disease`.
  - `serialize.agent_page(kb, sources: dict, agent: str) -> dict`, with keys `summary` (counts
    as label/value pairs), `table` (rows) and `chart` (`{type, series}`). Content per agent:

    | Agent | Summary | Table | Chart | Extra |
    |---|---|---|---|---|
    | `opentargets` | total associations, retrieved, seeds, seed threshold | top 50 genes by score with datasource scores | score histogram, 20 bins | — |
    | `string` | nodes, edges, seeds mapped, partners | top 50 genes by degree | — | `graph`: cytoscape of seeds plus their direct partners, at most 80 nodes |
    | `pathways` | pathways by source, genes without pathways | top 50 pathways by size, with `source` column | — | — |
    | `pubmed` | disease papers, genes with co-mentions, genes with evidence | per gene `n_cooccurrence` and `n_gene_total` | top 30 co-mention bars | `papers`: retrieved evidence list |
  - Routes (all JSON, `404` with `{"detail": ...}` for an unknown disease, version, gene or pathway):

```
GET /api/health                              {"ok": true}
GET /api/runs                                store.runs()
GET /api/runs/{did}                          {"default_version", "versions": [...]}
GET /api/runs/{did}/v/{n}                    VersionMeta.to_dict() + {"overview": queries.overview(kb)} when done
GET /api/runs/{did}/v/{n}/agents/{agent}     serialize.agent_page
GET /api/runs/{did}/v/{n}/graph?center=&max_nodes=60   serialize.cytoscape(queries.subgraph(...)); default center = top candidate
GET /api/runs/{did}/v/{n}/genes?method=&keywords=&exclude_hubs=   queries.gene_table
GET /api/runs/{did}/v/{n}/genes/{gene}       queries.gene_detail
GET /api/runs/{did}/v/{n}/pathways?method=&keywords=   queries.pathway_table
GET /api/runs/{did}/v/{n}/pathways/{pid}     queries.pathway_detail
GET /api/runs/{did}/v/{n}/evaluation         {"genes": gene_evaluation, "pathways": pathway_evaluation, "info": summary["info"]}
```

- [ ] **Step 1: Write failing tests.** Use a `client` fixture in `tests/api/conftest.py`:
  `TestClient(create_app(cfg, store))` with the tiny seeded store.
  - `test_runs_lists_seeded_disease`
  - `test_version_detail_has_overview_counts`
  - `test_agent_page_each_agent_has_summary_and_table`: parametrised over `AGENTS`.
  - `test_unknown_agent_404`
  - `test_graph_returns_cytoscape_elements`: every edge's source and target is a node id.
  - `test_gene_detail_404_for_unknown_gene`
  - `test_evaluation_has_gene_and_pathway_rows`
  - `test_spa_fallback_serves_index`: with a temporary `static_dir` holding `index.html`,
    `GET /discover` returns it, while `GET /api/nope` returns 404 JSON.
  - `test_cytoscape_kinds`: a seed gets `seed`, a novel gene gets `novel`, a pathway gets `pathway`.
- [ ] **Step 2: Run** `pytest tests/api -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Run synchronous queries in FastAPI's thread pool (plain `def`
  routes). `NaN` becomes `null` (reuse `snapshot._jsonable`).
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): serve runs, agent pages, graph and rankings as JSON`

### Task 4: Persistent limits and the chat endpoint

**Files:**
- Create: `src/alzgraph/api/limits.py`, `src/alzgraph/api/routes_ask.py`
- Modify: `src/alzgraph/app/limits.py` (let `DailyCounter` take a pluggable backend)
- Test: `tests/api/test_limits_api.py`, `tests/api/test_ask.py`

**Interfaces:**
- Consumes: `RunStore.counter` and `RunStore.incr`, `alzgraph.app.chat.handle_question`, and
  `AgentGate`.
- Produces:
  - `api.limits.StoreDailyCounter(store, name: str, limit: int, clock=...)`: the same
    `remaining()` and `take()` as `DailyCounter`, persisted under `name` for the UTC day.
  - `api.limits.Limits(store, config)` with attributes:
    - `questions: StoreDailyCounter` (name `"questions"`, `daily_limit`), shared by chat and discovery
    - `runs: StoreDailyCounter` (name `"runs"`, `daily_runs`)
    - `llm_lock: threading.Lock`, the single LLM job lock
    - `gate: AgentGate`, built on `questions` with `session_limit` and using `llm_lock` as its
      run lock
  - Sessions: the client sends `X-Session-Id` (a UUID from localStorage). The server keeps
    `dict[session_id, dict]` in memory. Per-session counts may reset on restart; daily counts
    must not.
  - `POST /api/ask {"disease_id", "version", "question"}` returns `handle_question`'s dict.
    `GET /api/limits` returns `{"session_remaining", "questions_remaining", "runs_remaining"}`.
  - `llm_factory()` returns an `LLM` or `None` (when `LLM_API_KEY` is unset).

- [ ] **Step 1: Write failing tests.**
  - `test_counters_survive_reopen`: take 2, reopen the store; `remaining() == limit - 2`.
  - `test_counter_rolls_over_at_utc_midnight`: injected clock.
  - `test_ask_unconfigured`: with `llm_factory=lambda: None`, status is `"unconfigured"`.
  - `test_ask_ok_with_fake_llm`: a `FakeLLM` scripted refusal gives status `ok`, and the answer
    equals the run's disease refusal.
  - `test_ask_session_limit`: the 6th call with the same `X-Session-Id` gives status `session`.
  - `test_ask_busy_when_llm_lock_held`: hold `limits.llm_lock`; status is `busy`.
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** Give `AgentGate.__init__` an optional `lock` parameter (default:
  a new Lock), so the API can share `llm_lock`.
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add persistent cost limits and the chat endpoint`

### Task 5: Discovery flow

**Files:**
- Create: `src/alzgraph/discovery/__init__.py`, `src/alzgraph/discovery/flow.py`, `src/alzgraph/discovery/schemas.py`
- Modify: `src/alzgraph/agents/prompts.py` (add `abstract` to `Prompts`), `src/alzgraph/agents/schemas.py` (add `Abstract`)
- Test: `tests/discovery/__init__.py`, `tests/discovery/test_flow.py`

**Interfaces:**
- Consumes: `find_candidates`, `ranking_sanity`, `evidence_coverage`, `apply_action`,
  `write_card`, `critique`, `packet_for`, `search_literature`, `strip_unverified_pmids`,
  `for_disease`, `Budget`, and `TraceEvent`/`_Ctx` style tracing from `agents/graph.py` (reuse
  `TraceEvent`; do not import private helpers, copy the 3-line timing helper).
- Produces (`discovery/schemas.py`):

```python
class Focus(BaseModel):
    keywords: list[str] = []
    method: str | None = None        # None = kb.A.best_gene
    exclude_hubs: bool = False
    n_candidates: int = Field(10, ge=1, le=25)
    n_cards: int = Field(5, ge=0, le=5)

class Abstract(BaseModel):           # in agents/schemas.py
    text: str
    cited_pmids: list[str]

class DiscoveryResult(BaseModel):
    candidates: dict                 # find_candidates output after any gate action
    gate_reports: list[dict]
    decision: dict | None            # {"action", "reason"} or None
    cards: list[HypothesisCard]      # Critic-accepted only, in candidate order
    dropped: list[dict]              # {"gene", "problems"}
    abstract: str                    # PMIDs stripped to accepted-card citations
    cited_pmids: list[str]
    trace: list[dict]                # TraceEvent as dict
    stopped_by_budget: bool
    error: str | None
```

  - `flow.discover(kb, llm, focus: Focus, emit: Callable[[dict], None] = lambda e: None, budget: Budget | None = None) -> DiscoveryResult`.
    It never raises for LLM, budget or tool errors, same as `answer_question`. The default
    budget is `Budget(max_llm_calls=24, max_tool_calls=20)`.
  - Steps, each emitting `{"step", "status": "running"|"done", "detail"}`:
    1. `candidates`: `find_candidates(kb, focus.keywords, focus.method, focus.exclude_hubs, k=focus.n_candidates)`.
    2. `gates`: `ranking_sanity` and `evidence_coverage`.
    3. `decide`: only when a gate failed. One orchestrator `GateDecision` call with
       `for_disease(...).gate`, then `apply_action`.
    4. `hypotheses`: for the first `n_cards` candidates, run `write_card` → `critique` with at
       most 2 revisions. A `need_more_evidence` verdict triggers one `search_literature`.
       Targets with no papers get one `search_literature` first, as in the chat.
    5. `abstract`: one orchestrator call with `Prompts.abstract`. Its input is the focus, the
       candidates and the accepted cards. Its output goes through `strip_unverified_pmids`,
       limited to the PMIDs cited in accepted cards.
  - With an empty candidate list, skip steps 2 to 5 and write the templated abstract: "No
    candidate matched the focus: {empty_reason}." That costs zero LLM calls.

- [ ] **Step 1: Write failing tests** with `FakeLLM` and `tiny_kb`. Patch `search_literature`
  to return `[]` via monkeypatch.
  - `test_discover_accepts_cards_and_cites_only_accepted`: script 2 cards and 2 accepts, plus an
    abstract citing PMID "1" and a forged "99999999". Expect
    `[c.gene for c in r.cards] == [first two candidates]` and
    `r.cited_pmids == ["1"]`, and `"99999999" not in r.abstract`.
  - `test_discover_respects_focus_method_and_k`: `Focus(method="sp", n_candidates=3, n_cards=0)`
    gives `r.candidates["method"] == "sp"`, 3 candidates, and an LLM call count of 1 (abstract
    only).
  - `test_discover_no_match_gives_empty_report`: keywords `["zzz"]` give `r.cards == []`,
    `"zzz" in r.abstract`, and `len(fake.calls) == 0`.
  - `test_discover_budget_stop`: `Budget(max_llm_calls=1)` gives `r.stopped_by_budget is True`
    and no exception.
  - `test_discover_drops_card_after_two_revisions`: the dropped entry holds the problems.
  - `test_discover_emits_steps_in_order`: the step names, in first-seen order, are
    `["candidates", "gates", "hypotheses", "abstract"]` when the gates pass.
- [ ] **Step 2: Run** `pytest tests/discovery -q`. Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(agents): add the focus-driven discovery flow`

### Task 6: Report document and Markdown export

**Files:**
- Create: `src/alzgraph/discovery/report.py`
- Modify: `src/alzgraph/report/markdown.py` (move `LIMITATIONS` and the pathway-status rule into
  shared helpers that both writers use)
- Test: `tests/discovery/test_report.py`

**Interfaces:**
- Consumes: `KnowledgeBase`, `DiscoveryResult`, `VersionMeta` list, `queries.*`, `serialize.cytoscape`.
- Produces:

```python
class Section(BaseModel):
    id: str                 # "abstract","data","graph","evaluation","candidates","pathways","hypotheses","limitations","references"
    number: str | None      # "1".."7"; None for abstract and references
    title: str
    blocks: list[dict]      # typed blocks below

# block types (dict with "type"):
#  {"type":"paragraph","text": str, "cites": list[str]}        cites → superscript numbers
#  {"type":"table","number": int,"caption": str,"columns": list[str],"rows": list[list]}
#  {"type":"figure","number": int,"caption": str,"graph": cytoscape dict}
#  {"type":"note","text": str}
#  {"type":"card","card": HypothesisCard dict,"ref_numbers": dict[pmid,int]}
#  {"type":"literature","papers": list[{pmid,title,year,journal}], "label": "retrieved literature (not reviewed by the Critic)"}
#  {"type":"references","items": list[{n:int,pmid,title,year,journal}]}

class ReportDoc(BaseModel):
    title: str              # "Candidate mechanisms for {disease_name}"
    disease_id: str; disease_name: str; version: int
    focus: Focus; generated_at: str; in_silico: str   # IN_SILICO_LINE
    sections: list[Section]

def pathway_status(p_value: float, k: int) -> str   # "known" if p<0.05 and k>=2 else "new (weak support)"
def build_report(kb, result: DiscoveryResult, focus: Focus, version: VersionMeta,
                 versions: list[VersionMeta]) -> ReportDoc
def report_markdown(doc: ReportDoc) -> str
```

  - Section order and numbering are fixed: Abstract, 1 Data, 2 Knowledge graph, 3 Evaluation,
    4 Candidate genes, 5 Candidate pathways, 6 Hypotheses, 7 Limitations, References.
  - **1 Data** holds one paragraph per agent with counts, plus the **Versions** table
    ("Table 1"). Columns: version, trigger, changed settings, nodes, edges, seeds, best AUROC.
  - **3 Evaluation** holds the gene and pathway tables with mean ± std and the baselines marked.
    If `summary["info"]` has `note`, it holds a `note` block instead of tables.
  - **5 Candidate pathways** has columns: rank, id, name, source, genes, p, status, candidate
    genes.
  - Reference numbers are assigned in order of first citation across abstract and cards. PMIDs
    not in any accepted card never get a number.

- [ ] **Step 1: Write failing tests.**
  - `test_report_sections_in_order`: section ids equal the list above.
  - `test_reference_numbers_only_from_accepted_cards`: a forged PMID in a non-card place has no
    number. Every `cites` in paragraphs ⊆ card citations.
  - `test_report_shows_evaluation_note`: with a kb whose summary info has `note`, the evaluation
    section holds exactly one `note` block.
  - `test_pathway_status_rule`: `pathway_status(0.01, 2) == "known"`,
    `pathway_status(0.01, 1) == "new (weak support)"` and `pathway_status(0.2, 5) == "new (weak support)"`.
  - `test_markdown_has_numbered_headings_and_reference_list`: the output contains `## 3. Evaluation`
    and `## References`, plus `[^1]`-style or `<sup>1</sup>` markers matching the references.
  - `test_empty_hypotheses_section_explains`: a result with no cards gives a hypotheses section
    with a `note` that includes `candidates["empty_reason"]` when present.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the offline suite. Expected: PASS (including the old `tests/test_report.py`).
- [ ] **Step 5: Commit** `feat(eval): build the cited report document and its Markdown export`

### Task 7: Discovery jobs and endpoints with live events

**Files:**
- Create: `src/alzgraph/api/jobs.py`, `src/alzgraph/api/routes_discover.py`, `src/alzgraph/api/sse.py`
- Test: `tests/api/test_discover_api.py`, `tests/api/test_sse.py`

**Interfaces:**
- Consumes: `discover`, `build_report`, `report_markdown`, `RunStore`, `Limits`.
- Produces:
  - `jobs.Jobs(store, limits, llm_factory)` with
    `start_discovery(disease_id: str, version: int, focus: Focus, session: dict) -> dict`.
    - Returns `{"status": "accepted", "discovery_id"}`, or a refusal dict using the chat's
      statuses and messages (`unconfigured`, `session`, `daily`, `busy`).
    - Takes `limits.llm_lock` non-blocking and runs `discover` in a daemon thread.
    - Saves the discovery document with `status` (`running`, then `done`/`failed`), `focus`,
      `result` (`DiscoveryResult` dict), `report` (`ReportDoc` dict) and `events` (list with
      `seq`).
  - `jobs.run_sync` (for tests): a flag that runs the thread body inline.
  - `sse.event_stream(fetch: Callable[[int], list[dict]], is_finished: Callable[[], bool], last_id: int, poll_s: float = 0.5)`.
    It yields `{"id": seq, "event": e["type"], "data": json}` and ends after the final event.
    It honours the `Last-Event-ID` header.
  - Routes:

```
POST /api/discoveries {"disease_id","version","focus": Focus}   → 202 {"discovery_id"} | 200 refusal {"status","message"}
GET  /api/discoveries?disease_id=                                → list (id, disease, version, focus, status, created_at, n_cards)
GET  /api/discoveries/{id}                                       → full document
GET  /api/discoveries/{id}/events                                → SSE
GET  /api/discoveries/{id}/report.md                             → text/markdown attachment "report-{disease_id}-{id}.md"
```

- [ ] **Step 1: Write failing tests** (`run_sync=True`, `FakeLLM`).
  - `test_discovery_unconfigured`: status is `unconfigured` and no discovery is saved.
  - `test_discovery_end_to_end_saves_report`: POST, then GET gives `status == "done"`, with
    `report.sections[0].id == "abstract"`.
  - `test_discovery_counts_against_question_limit`: `limits.questions.remaining()` drops by 1.
  - `test_report_md_download`: content-type `text/markdown` and the body starts with `# Candidate mechanisms for`.
  - `test_sse_resumes_from_last_event_id`: with stored events 1–3 and `Last-Event-ID: 1`, the
    stream yields ids `[2, 3]` and closes.
  - `test_discovery_failed_records_error`: an LLM that raises `RuntimeError` gives status `done`
    with `result.error` set and a report still built. `discover` never raises, so `failed` is
    reserved for the store-level interruption.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** with `sse_starlette.EventSourceResponse`.
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): run discoveries as jobs with live progress and report download`

### Task 8: Frontend scaffold, theme and sidebar shell

**Files:**
- Create: `web/` (Vite React-TS template, Tailwind 4, shadcn/ui init), `web/src/theme.css`,
  `web/src/api/client.ts`, `web/src/api/types.ts`, `web/src/api/sse.ts`, `web/src/layout/Shell.tsx`,
  `web/src/layout/Sidebar.tsx`, `web/src/state/run.tsx`, `web/src/main.tsx`, `web/src/routes.tsx`
- Modify: `.gitignore` (`web/node_modules`, `web/dist`)
- Test: `web/src/layout/Sidebar.test.tsx`, `web/src/api/sse.test.ts`

**Interfaces:**
- Consumes: the Task 3, 4 and 7 routes.
- Produces:
  - `api/types.ts`: TypeScript types mirroring `VersionMeta`, `ReportDoc` (with block union),
    `DiscoveryResult`, `Focus`, `AgentPage` and `Cytoscape`.
  - `client.ts`: `api.get<T>(path)`, `api.post<T>(path, body)`. Base `/api`. Sends `X-Session-Id`
    from `localStorage["alzgraph.session"]`, creating it with `crypto.randomUUID()`. Non-2xx
    throws `ApiError {status, detail}`.
  - `sse.ts`: `useEventStream(url: string | null): {events: Ev[], done: boolean, error: string | null}`.
    Built on `EventSource`; deduplicates by `id`.
  - `state/run.tsx`: `RunProvider` and `useRun(): {diseaseId, version, meta, setRun(diseaseId, version)}`.
    The selection lives in the URL query `?d=<id>&v=<n>`; the default is the first run's
    default version.
  - Routes: `/` Home, `/collect/:agent` (`opentargets|string|pathways|pubmed`), `/graph`,
    `/discover`, `/reports`, `/reports/:discoveryId`, `/ask`.
  - `Sidebar` renders the four groups exactly as in Global Constraints, the run selector, and a
    status glyph per agent from `meta.agents`.
  - `theme.css` defines CSS variables for the palette and the two font stacks, plus utility
    classes `.prose-serif`, `.journal-table` and `.caption`. Load the Inter and Source Serif 4
    fonts with `@fontsource` packages, not a CDN.
  - `vite.config.ts` proxies `/api` to `http://127.0.0.1:8000` in dev.
  - `package.json` scripts: `dev`, `build`, `typecheck` (`tsc -b --noEmit`), `test` (`vitest`).

- [ ] **Step 1: Scaffold** with `npm create vite@latest web -- --template react-ts`, then add
  Tailwind 4 (`@tailwindcss/vite`), shadcn/ui (`npx shadcn@latest init`), `react-router`,
  `cytoscape`, `recharts`, `@fontsource/inter`, `@fontsource/source-serif-4`, and the dev
  dependencies `vitest`, `@testing-library/react`, `jsdom`.
- [ ] **Step 2: Write failing tests.**
  - `Sidebar.test.tsx`: renders "1 · COLLECT", "2 · GRAPH", "3 · DISCOVER" and "4 · RESULTS",
    and the label "Pathways (Reactome + KEGG)". An agent with status `running` shows "◐".
  - `sse.test.ts`: with a mocked `EventSource` emitting ids 1, 1, 2, `events.length === 2`.
- [ ] **Step 3: Run** `npm --prefix web run test -- --run`. Expected: FAIL.
- [ ] **Step 4: Implement** the shell: sidebar 260px, panel background, content max-width 960px.
- [ ] **Step 5: Run** typecheck, test and build. Expected: all PASS. With `uvicorn` running
  `create_app` and `static_dir=web/dist`, the shell loads at `http://127.0.0.1:8000/`.
- [ ] **Step 6: Commit** `feat(web): scaffold the React app with the academic theme and sidebar`

### Task 9: Home, agent pages and knowledge graph pages

**Files:**
- Create: `web/src/pages/Home.tsx`, `web/src/pages/AgentPage.tsx`, `web/src/pages/GraphPage.tsx`,
  `web/src/components/CytoGraph.tsx`, `web/src/components/JournalTable.tsx`, `web/src/components/StatRow.tsx`,
  `web/src/components/GeneDrawer.tsx`
- Test: `web/src/components/JournalTable.test.tsx`, `web/src/pages/AgentPage.test.tsx`

**Interfaces:**
- Consumes: `GET .../agents/{agent}`, `.../graph`, `.../genes/{g}`, `.../pathways/{p}` and `useRun`.
- Produces:
  - `<CytoGraph elements onSelect(nodeId)>`: layout `cose`. Node colours: seed `#b4442f`,
    novel `#1e4e8c`, pathway `#5b8a3c`, disease `#6b4fa0`, other `#9aa5b1`.
  - `<JournalTable number caption columns rows>`: renders the "Table N." caption below the table.
  - `<GeneDrawer gene|pathway>`: a side panel with scores, pathways, shortest seed paths,
    papers (labelled "retrieved literature (not reviewed by the Critic)") and Open Targets /
    Reactome / PubMed links.
  - `AgentPage` layout: serif intro ("What this agent does"), `StatRow`, the chart (Recharts), a
    `JournalTable`, and the STRING mini graph. It leaves a placeholder `<FetchMorePanel>` slot,
    which Task 20 fills.
  - `GraphPage`: a search box (gene or pathway), the max-nodes slider (20–150, default 60) and a
    legend. Clicking a node opens the `GeneDrawer`.
  - `Home`: a serif explanation of the system mapped to the course requirements (collect →
    graph → discover → report), the run selector, and a "Start a discovery" button.
- [ ] **Step 1: Write failing tests.**
  - `JournalTable` renders the caption "Table 2. Hidden-gene recovery." and the column headers.
  - `AgentPage` with a mocked API for `string` renders the summary labels and a graph container.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** typecheck, test
  and build. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add the home, agent and knowledge graph pages`

### Task 10: Discover wizard, live progress, Report and Reports index

**Files:**
- Create: `web/src/pages/Discover.tsx`, `web/src/pages/Report.tsx`, `web/src/pages/Reports.tsx`,
  `web/src/components/report/Blocks.tsx`, `web/src/components/report/Toc.tsx`,
  `web/src/components/ProgressTimeline.tsx`, `web/src/print.css`
- Test: `web/src/components/report/Blocks.test.tsx`, `web/src/pages/Discover.test.tsx`

**Interfaces:**
- Consumes: `POST /api/discoveries`, `GET /api/discoveries[/{id}]`, the events stream,
  `report.md`, and `ReportDoc` types.
- Produces:
  - Discover has 3 steps with the "STEP n OF 3" label:
    1. Disease: in this phase, choose an existing run. Task 16 adds search.
    2. Focus: keyword chips, method select (`rwr`, `rwr_degnorm`, `sp`, `aa`, with "best by
       evaluation" as the default), exclude hubs, candidates (1–25, default 10) and cards
       (0–5, default 5).
    3. Run: `ProgressTimeline` from the SSE events. On `done` it navigates to `/reports/:id`.
  - A refusal status shows its message inline and does not navigate.
  - `Blocks` renders each block type from Task 6:
    - `paragraph` uses `.prose-serif`, with `cites` as `<sup><a href="#ref-n">n</a></sup>`.
    - `card` shows the gene heading, chain, rationale and claims with superscripts, then the
      uncertainty in italics.
    - `literature` carries its label.
  - `Report` uses a two-column layout: a sticky `Toc` built from the sections, and the article
    (title, focus line, in-silico line). A "Download Markdown" button links to `report.md`.
  - `Reports` lists discoveries for the selected disease (date, focus summary, number of cards).
    The newest discovery for the default version is labelled "Default report".
- [ ] **Step 1: Write failing tests.**
  - `Blocks.test`: a paragraph with `cites=["123"]` and a ref map `{123: 1}` renders a link
    `#ref-1` with text "1".
  - `Discover.test`: when the mocked POST returns `{"status": "daily", "message": "Today's…"}`,
    the message is visible and the URL is unchanged.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** typecheck, test
  and build. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add the discover wizard, live progress and the report pages`

### Task 11: Ask the agents page

**Files:**
- Create: `web/src/pages/Ask.tsx`, `web/src/components/TraceTimeline.tsx`
- Test: `web/src/components/TraceTimeline.test.tsx`

**Interfaces:**
- Consumes: `POST /api/ask` and `GET /api/limits`.
- Produces:
  - The chat shows the remaining questions, the answer (serif) with PMID links, and the
    accepted cards via `Blocks`'s card renderer.
  - `TraceTimeline` groups trace events by `step`, showing the kind as an icon label, the ms and
    the collapsed detail JSON. `gate` events show passed/failed, and `decision` events show the
    action and reason.
- [ ] **Step 1: Write the failing test.** Given trace events plan → run_tools → gate(failed) →
  decide, the timeline shows 4 rows, and the gate row has the text "failed".
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** typecheck, test
  and build. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add the ask-the-agents page with the trace timeline`

### Task 12: Deployment (Docker, HF dataset sync, seeding, smoke test)

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `src/alzgraph/api/remote.py`, `src/alzgraph/api/__main__.py`,
  `src/alzgraph/api/seed.py`, `deploy/hf-space/README.md`, `tests/api/test_smoke.py`
- Modify: `README.md` (new "Web platform" section; keep the Streamlit section until Task 22)

**Interfaces:**
- Produces:
  - `remote.HFDatasetRemote(repo_id: str, token: str)` implements `Remote`.
    - `pull` uses `snapshot_download(repo_type="dataset")` into root.
    - `push` uses `HfApi.upload_file`, batched with a debounced background flush every 10 s
      and on shutdown.
    - The dataset is created private if missing (`create_repo(private=True, exist_ok=True)`).
  - `python -m alzgraph.api` starts uvicorn on `0.0.0.0:${PORT:-7860}`. At startup it runs
    `remote.pull`, then `seed.ensure_seeded(store)`.
  - `seed.ensure_seeded(store)` downloads the pinned release snapshot and findings (reuse
    `alzgraph.app.data.fetch_pinned` with the existing SHA-256 constants), then calls
    `seed_alzheimer`. Task 20 extends it with the KEGG v2 and the default discovery.
  - Dockerfile: multi-stage. Stage `node:24-slim` runs `npm ci && npm run build` in `web/`.
    Stage `python:3.12-slim` runs `pip install ".[api]"`, copies `web/dist` to `/app/static`,
    sets `ALZGRAPH_STATIC=/app/static` and `PORT=7860`, uses a non-root user (`uid 1000`, as
    HF requires) and runs `CMD python -m alzgraph.api`.
  - `deploy/hf-space/README.md`: Space front matter (`sdk: docker`, `app_port: 7860`), the
    secrets list (`LLM_API_KEY`, `LLM_MODEL`, `HF_TOKEN`, `ALZGRAPH_HF_DATASET`, `NCBI_API_KEY`,
    `NCBI_EMAIL`, `APP_*`) and the push steps (`git push space feat/web-platform:main` with this
    README as the Space README).
- [ ] **Step 1: Write the failing test** `test_smoke.py`. It builds the app with a tmp store
  seeded from `tiny_work` and a fake `static_dir`, then requests `/api/health`, `/api/runs`,
  one agent page, `/graph` (SPA) and `/api/limits`. All return 200.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Verify locally.**
  - Run `docker build -t alzgraph-web .`, then
    `docker run -p 7860:7860 -e ALZGRAPH_DATA_ROOT=/tmp/data alzgraph-web`.
  - Open `http://localhost:7860`. The Alzheimer run, the agent pages, the graph, the evaluation
    and chat ("unconfigured" without a key) all work.
- [ ] **Step 5: Run** the offline suite. Expected: PASS.
- [ ] **Step 6: Commit** `chore(app): add Docker image, HF dataset sync and startup seeding`
- [ ] **Step 7: Deploy to the HF Space.** This is outward-facing, so **ask the owner before
  pushing**. They create the Space and the dataset and add the secrets. Then push and open each
  page.

# Phase 2: any disease, live

### Task 13: Collection settings and parameterised source steps

**Files:**
- Create: `src/alzgraph/pipeline/__init__.py`, `src/alzgraph/pipeline/settings.py`
- Modify: `src/alzgraph/sources/string_db.py`, `src/alzgraph/sources/pubmed.py`, `src/alzgraph/cli.py`
- Test: `tests/pipeline/__init__.py`, `tests/pipeline/test_settings.py`, `tests/test_sources.py`

**Interfaces:**
- Produces:

```python
@dataclass(frozen=True)
class CollectSettings:
    seed_min_score: float = SEED_MIN_SCORE      # 0.5
    max_seeds: int = MAX_SEEDS                  # 300
    partners_per_seed: int = PARTNERS_PER_SEED  # 10
    string_min_score: int = STRING_MIN_SCORE    # 700
    include_kegg: bool = True
    papers_per_gene: int = PAPERS_PER_GENE      # 5
    def to_dict(self) -> dict: ...
    @classmethod
    def from_dict(cls, d: dict) -> "CollectSettings"   # unknown keys → ValueError
    def diff(self, other: "CollectSettings") -> dict   # {field: [old, new]}
    def validate(self) -> None   # ranges: seed_min_score 0.05–1.0, max_seeds 30–600,
                                 # partners 5–50, string_min_score 400–950, papers 1–20 → ValueError
```

  - `step_string(ot, work, refresh, settings: CollectSettings | None = None)` uses the settings'
    values (defaults are unchanged, so the CLI behaves as today).
  - `step_pubmed(ot, st, work, refresh)` caches per gene in `work/pubmed_counts_cache.json`
    (`symbol → {n_cooccurrence, n_gene_total}`) and queries only uncached genes.
    `pubmed_counts.json` is still written as before.
  - `fetch_evidence(genes, disease_name, work, k: int = PAPERS_PER_GENE)`. When a stored gene
    has fewer than `k` papers and `total_papers > len(papers)`, it refetches.
  - The Reactome step already caches per gene. No change.
- [ ] **Step 1: Write failing tests.**
  - `test_settings_roundtrip_and_diff`
  - `test_settings_validate_rejects_out_of_range`
  - `test_step_string_uses_partners_setting`: monkeypatch `string_post` and assert
    `limit == 20` when `partners_per_seed=20`.
  - `test_step_pubmed_queries_only_uncached_genes`: with the cache prefilled for all but one
    gene, `esearch` is called 2 times.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the offline suite.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(data): make collection settings per run and cache PubMed counts per gene`

### Task 14: Collection pipeline with agent events and data-sufficiency gates

**Files:**
- Create: `src/alzgraph/pipeline/collect.py`, `src/alzgraph/pipeline/gates.py`
- Test: `tests/pipeline/test_collect.py`, `tests/pipeline/test_gates.py`

**Interfaces:**
- Consumes: the source steps (Task 13), `build_graph`, `analyze`, `fetch_evidence`,
  `export_snapshot`, `RunStore` and `CollectSettings`.
- Produces:
  - `collect_version(store: RunStore, disease_id: str, version: int, emit: Callable[[dict], None]) -> VersionMeta`.
    - It reads `meta.settings` and works in `store.work_dir(disease_id)`.
    - A step reruns only when its inputs changed (see Task 18). With no parent it reruns all.
    - Each agent emits `{"type": "agent", "agent", "status", "message", "counts"}` and updates
      `meta.agents[agent]`.
    - Merge, ranking and evaluation emit `{"type": "stage", "stage": "graph"|"ranking"|"evaluation"|"evidence"|"snapshot", "status", "message"}`.
    - The last event is `{"type": "finished", "status": "done"|"failed", "error"}`.
    - The snapshot is written to `store.snapshot_path`. `counts`, `best_auroc` and
      `status="done"` are saved, and the version dir gets `raw/` copies of the four source files
      so a later fetch-more can reuse them.
    - Any exception sets `status="failed"` with `error = f"{type(e).__name__}: {msg[:200]}"`, and
      the agent that was running becomes `failed`.
  - `pipeline.gates.sufficiency(sources: dict, G, A) -> list[GateReport]` (reuse `GateReport`):
    - `enough_seeds`: `len(A.seeds) >= 10`; on failure suggests `opentargets`.
    - `ppi_density`: median candidate degree ≥ 2; on failure suggests `string`.
    - `pathway_coverage`: ≥ 60% of PPI genes in some pathway; on failure suggests `pathways`.
    - `literature_coverage`: ≥ 50% of the top 10 candidates have evidence papers; on failure
      suggests `pubmed`.
    - Each report's `metrics` includes `"suggest": agent`. Gate results are emitted as
      `{"type": "gate", ...}`.
- [ ] **Step 1: Write failing tests.** Monkeypatch the four network steps to return the
  `tiny_work` files.
  - `test_collect_tiny_run_done_with_counts`
  - `test_collect_emits_agents_in_order`: the first `running` events are `opentargets`,
    `string`, `pathways`, `pubmed`.
  - `test_collect_fails_readably_without_seeds`: an Open Targets step with empty records gives
    status `failed`, and the error contains "seed".
  - `test_sufficiency_flags_low_seed_count`
  - `test_gates_pass_on_tiny_kb`: `ppi_density` passes.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the offline suite.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(data): add the per-agent collection pipeline with sufficiency gates`

### Task 15: Collection worker process and run endpoints

**Files:**
- Create: `src/alzgraph/api/worker.py`, `src/alzgraph/api/routes_collect.py`
- Modify: `src/alzgraph/api/jobs.py`, `src/alzgraph/sources/opentargets.py`
- Test: `tests/api/test_collect_api.py`

**Interfaces:**
- Produces:
  - `opentargets.search_diseases(q: str, size: int = 8) -> list[dict]`: `{id, name, description}`.
    `choose_disease` now uses it.
  - `worker.CollectionQueue(store, limits, start_method="spawn")`:
    - `submit(disease_id, disease_name, settings: CollectSettings, parent: int | None, trigger) -> VersionMeta`
      is idempotent. While `store.active(disease_id)` exists, it returns that version.
    - A single consumer thread pops queued versions FIFO and runs `collect_version` in a
      `multiprocessing` child process (events reach the store through files, so the API reads
      them).
    - `queue_position(disease_id, version) -> int`.
  - Routes:

```
GET  /api/diseases/search?q=      → search_diseases (q ≥ 2 chars; 400 otherwise)
POST /api/runs {"disease_id","disease_name"}   → 202 VersionMeta (new v1 with defaults) | 200 existing done/active | 429 {"detail": "Today's run limit…"}
GET  /api/runs/{did}/v/{n}/events            → SSE of store.events (closes after "finished")
GET  /api/queue                               → [{disease_id, version, position, status}]
```

  - `runs` counts at submit time, only when a new version is created.
- [ ] **Step 1: Write failing tests** with an inline (no-process) queue mode `ProcessMode.INLINE`
  and monkeypatched steps.
  - `test_post_run_is_idempotent_while_active`: two POSTs give the same version, and
    `runs` drops by 1.
  - `test_post_run_existing_done_returns_200`
  - `test_post_run_daily_limit_429`
  - `test_run_events_stream_ends_with_finished`
  - `test_search_rejects_short_query`
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** the offline suite. Expected: PASS.
- [ ] **Step 5: Verify manually.** With `network`, run a small real disease (for example
  "Huntington disease") through the local API. It finishes `done`, and the API stays
  responsive during the run (`/api/health` < 200 ms).
- [ ] **Step 6: Commit** `feat(api): run collections in a worker process with a visible queue`

### Task 16: Frontend: disease search, live run progress, sidebar status

**Files:**
- Create: `web/src/components/DiseaseSearch.tsx`, `web/src/components/RunProgress.tsx`
- Modify: `web/src/pages/Discover.tsx`, `web/src/pages/Home.tsx`, `web/src/layout/Sidebar.tsx`, `web/src/state/run.tsx`
- Test: `web/src/components/DiseaseSearch.test.tsx`, `web/src/components/RunProgress.test.tsx`

**Interfaces:**
- Produces:
  - `<DiseaseSearch onPick({id,name})>`: debounced at 300 ms, lists name, id and description,
    and marks already-collected diseases with "ready".
  - Discover step 1 has two paths:
    - **Ready disease:** go to step 2.
    - **New disease:** POST `/api/runs`, then show `RunProgress` (per-agent rows with glyphs,
      message and counts, plus stage rows, queue position, and "about 15–25 minutes for a new
      disease"). On `finished` with `done`, go to step 2. On `failed`, show the error.
  - The sidebar glyphs update live while the selected run is active (subscribe to its events).
- [ ] **Step 1: Write failing tests.**
  - `DiseaseSearch` shows a "ready" badge for a returned id present in `/api/runs`.
  - `RunProgress` given events (opentargets running → done, string running) shows "●" for Open
    Targets and "◐" for STRING.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** typecheck, test
  and build. Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): search any disease and follow the agents live`

# Phase 3: KEGG, fetch more, versions

### Task 17: KEGG pathway source

**Files:**
- Create: `src/alzgraph/sources/kegg.py`
- Modify: `src/alzgraph/graph/build.py`, `src/alzgraph/snapshot.py` (`FORMAT = 2`, accept 1 and 2; `OPTIONAL += ["kegg"]`), `src/alzgraph/graph/build.py:pathway_members`, `src/alzgraph/pipeline/collect.py` (pathways agent runs Reactome then KEGG when `include_kegg`)
- Test: `tests/test_kegg.py`, `tests/test_snapshot.py`

**Interfaces:**
- Produces:
  - `kegg.step_kegg(st, work, refresh) -> dict`:
    - Output: `{"source": "kegg", "retrieved_at", "disease", "pathways": [{pathway_id: "hsa04010", name, category}], "records": [{symbol, pathway_id}], "excluded": [ids]}`.
    - It uses 3 GET calls: `https://rest.kegg.jp/list/hsa`, `/link/pathway/hsa` and
      `/list/pathway/hsa`.
    - Symbols are parsed from `list/hsa` lines: second column up to the first `;`, then split on
      `, `.
    - Names lose the `" - Homo sapiens (human)"` suffix.
    - `hsa05xxx` ids go to `excluded` and never into `pathways`/`records`.
  - `build_graph(ot, st, rc, pm, kegg: dict | None = None)` adds KEGG pathway nodes with
    `source="kegg"` and edges `edge_type="gene_pathway", source="kegg"`. Reactome nodes get
    `source="reactome"`.
  - Snapshots of format 1 still load, and the existing release snapshot loads unchanged.
- [ ] **Step 1: Write failing tests** with fixture text responses (monkeypatched `requests.get`).
  - `test_kegg_parses_symbols_and_names`
  - `test_kegg_excludes_human_disease_maps`: `hsa05010` lands in `excluded` and is absent from
    `records`.
  - `test_build_graph_marks_pathway_source`
  - `test_snapshot_format1_still_loads`: the existing `tiny` path patched to write format 1.
  - `test_snapshot_roundtrip_with_kegg`: `sources["kegg"]` is present.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.**
- [ ] **Step 4: Run** the offline suite and the regression tests on the real snapshot. Expected:
  PASS.
- [ ] **Step 5: Commit** `feat(data): add KEGG pathways next to Reactome`

### Task 18: User fetch-more creates a new version that reuses unchanged steps

**Files:**
- Modify: `src/alzgraph/pipeline/collect.py`, `src/alzgraph/api/routes_collect.py`
- Test: `tests/pipeline/test_fetch_more.py`, `tests/api/test_fetch_more_api.py`

**Interfaces:**
- Produces:
  - `collect.FETCH_MORE: dict[str, set[str]]` maps each agent to the settings fields it may
    change:
    - `opentargets`: `{seed_min_score, max_seeds}`
    - `string`: `{partners_per_seed, string_min_score}`
    - `pathways`: `{include_kegg}` (plus the retry flag)
    - `pubmed`: `{papers_per_gene}`
    - `pubmed` targeted search: a separate action that appends papers for one gene.
  - `collect.rerun_plan(changed: set[str]) -> list[str]` gives the ordered steps to rerun. The
    pipeline order is `opentargets → string → pathways → pubmed_counts → graph → ranking →
    evaluation → evidence → snapshot`. A change to seeds or STRING reruns from `string`
    onward; `include_kegg` reruns from `pathways`; `papers_per_gene` reruns only `evidence`
    and `snapshot`. Earlier steps copy `raw/` files from the parent version.
  - Route: `POST /api/runs/{did}/fetch-more {"agent", "params": {...}, "gene"?: str}`.
    - Validation: params must be ⊆ `FETCH_MORE[agent]`, and `CollectSettings.validate` must
      pass. Otherwise 400.
    - It counts as a run and returns 202 with the new `VersionMeta` (`trigger="fetch_more"`,
      `parent` = the default version, `changed` = the diff).
    - A targeted PubMed search (`agent="pubmed", "gene"`) does not create a version. It appends
      to the default version's evidence through `search_literature` and returns
      `{"added": n}`. It counts against `questions`, not `runs`.
- [ ] **Step 1: Write failing tests.**
  - `test_rerun_plan_for_each_field`: table-driven over every field.
  - `test_fetch_more_string_reuses_opentargets_file`: the Open Targets step mock is not called.
  - `test_fetch_more_rejects_foreign_param`: `agent="string", params={"max_seeds": 100}` → 400.
  - `test_fetch_more_new_version_has_changed_diff`
  - `test_targeted_pubmed_adds_papers_without_new_version`
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the offline suite.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(data): let users ask an agent to fetch more as a new run version`

### Task 19: Orchestrator-triggered fetch more

**Files:**
- Modify: `src/alzgraph/pipeline/collect.py`, `src/alzgraph/agents/schemas.py` (add `CollectDecision`), `src/alzgraph/agents/prompts.py` (add `collect` to `Prompts`)
- Test: `tests/pipeline/test_auto_fetch_more.py`

**Interfaces:**
- Produces:
  - `CollectDecision(BaseModel)`: `action: Literal["accept", "fetch_more"]`,
    `agent: Literal["opentargets","string","pathways","pubmed"] | None`, `params: dict[str, float | int | bool]`
    and `reason: str`.
  - `collect_version(..., llm: LLM | None = None)`. After the first pass, if any sufficiency
    gate failed and `llm` is set and `meta.trigger != "auto"`, it makes one orchestrator call
    with `Prompts.collect`. The input is the gate reports, the current settings and
    `FETCH_MORE`.
    - On a valid `fetch_more` (params ⊆ the allowed fields and `validate` passes), the result is
      a child version with `trigger="auto"`, run immediately in the same job.
    - The parent stays `done` and the child becomes the default.
    - An invalid decision is traced as `{"type": "decision", "accepted": false, "reason"}` and
      ignored.
    - It emits `{"type": "decision", "action", "agent", "params", "reason"}`.
  - No LLM (unconfigured) means no automatic round, and a `note` event says so.
- [ ] **Step 1: Write failing tests.**
  - `test_auto_round_creates_child_version_once`: the gates fail on tiny, and the fake decides
    `string` with `partners_per_seed: 20`. Expect 2 versions, the child with `trigger == "auto"`,
    and exactly 1 LLM call even though the child's gates also fail.
  - `test_auto_round_ignores_invalid_params`
  - `test_no_llm_no_auto_round`
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the offline suite.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(agents): let the Orchestrator ask a collector agent for more data`

### Task 20: Frontend fetch-more panels, version picker, and Alzheimer v2 seeding

**Files:**
- Create: `web/src/components/FetchMorePanel.tsx`, `web/src/components/VersionPicker.tsx`
- Modify: `web/src/pages/AgentPage.tsx`, `web/src/layout/Sidebar.tsx`, `src/alzgraph/api/seed.py`
- Test: `web/src/components/FetchMorePanel.test.tsx`, `tests/api/test_seed.py`

**Interfaces:**
- Produces:
  - `FetchMorePanel agent`: controls exactly matching `FETCH_MORE[agent]`, with the ranges from
    `CollectSettings.validate` and the current values prefilled.
    - Submitting starts a version and shows `RunProgress`.
    - The PubMed panel also has "Search papers for one gene".
    - A 429 shows the run-limit message.
  - `VersionPicker`: versions with trigger, changed settings and status. Picking one sets `v` in
    the URL.
  - `seed.ensure_seeded(store, llm_factory)` now also:
    1. creates Alzheimer v2 from the cached v1 raw files with `include_kegg=True` (`trigger="seed"`,
       `parent=1`). No LLM call; CPU only.
    2. when an LLM is configured and no discovery exists for v2, runs one default discovery
       (`Focus()`) and saves it. This bypasses the public limits and is logged.
  - Both steps are idempotent.
- [ ] **Step 1: Write failing tests.**
  - `FetchMorePanel` for `string` renders exactly the 2 inputs, "Partners per seed" and
    "Minimum confidence".
  - `test_seed_creates_kegg_v2_and_default_discovery`: monkeypatched KEGG step and fake LLM give
    a v2 `done` with `settings["include_kegg"] is True` and exactly one discovery for v2. A
    second call adds nothing.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** both suites.
  Expected: PASS.
- [ ] **Step 5: Commit** `feat(web): add fetch-more panels and version picker, seed Alzheimer with KEGG`

# Phase 4: PDF, version comparison, switch-over

### Task 21: Version comparison endpoint and PDF export

**Files:**
- Modify: `src/alzgraph/api/routes_runs.py`, `web/src/pages/Report.tsx`, `web/src/print.css`
- Test: `tests/api/test_versions.py`, `web/src/pages/Report.test.tsx`

**Interfaces:**
- Produces:
  - `GET /api/runs/{did}/versions` returns rows `{version, trigger, changed, status, counts, best_auroc, created_at}`.
    The report's Versions table (Task 6) uses the same row builder:
    `serialize.version_rows(versions) -> list[dict]`.
  - The Report gets a "Download PDF" button that calls `window.print()`.
  - `print.css` hides the sidebar, TOC and buttons and uses an A4 page with 20 mm margins. It
    sets serif body text, avoids breaking inside tables, figures and cards, prints link URLs
    for references, and adds a footer with the in-silico line.
  - Cytoscape figures are rendered to PNG (`cy.png()`) before print so they appear in the PDF.
- [ ] **Step 1: Write failing tests.**
  - `test_versions_rows_match_report_table`
  - `Report.test`: clicking "Download PDF" calls a mocked `window.print`.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** both suites.
  Expected: PASS.
- [ ] **Step 5: Manual check.** Print the Alzheimer default report to PDF in Chrome. Expected:
  no sidebar, a readable figure, and the references list on the last pages.
- [ ] **Step 6: Commit** `feat(web): add version comparison and print-ready PDF export`

### Task 22: Remove Streamlit and switch documentation

**Files:**
- Delete: `app/`, `.streamlit/`, `src/alzgraph/app/state.py`, `tests/app/test_pages.py`, and
  `src/alzgraph/app/graphview.py` with its test (Cytoscape replaces pyvis)
- Modify: `pyproject.toml` (drop `streamlit` from `dev` and `app`; `app` extra becomes an alias
  of `api`; drop `pyvis` if unused), `requirements.txt` (`.[api]`), `README.md`
- Test: the full offline suite and the frontend checks

- [ ] **Step 1: Delete** the files and run `grep -rn "streamlit\|pyvis" src tests app web/src`.
  Expected: no matches, except README history if any.
- [ ] **Step 2: Run** the offline suite and the frontend checks. Expected: PASS.
- [ ] **Step 3: Update the README.**
  - Add the live URL (the HF Space URL, once the owner confirms it).
  - Update "How it works" so it shows the 4 collector agents with the Orchestrator, then
    Discover, then Report.
  - Update the data sources: KEGG is real now.
  - Correct the evaluation metrics (AUROC, recall@20, precision@10).
  - Replace the old run instructions with the "Web platform" section, and add a deliverables
    checklist.
- [ ] **Step 4: Commit** `refactor(app): replace the Streamlit app with the web platform` and
  `docs(readme): describe the web platform and its live URL`
- [ ] **Step 5: Final verification.** Deploy (ask the owner first), open every page on the
  public URL, run one new disease end to end, and download the report as Markdown and PDF.
