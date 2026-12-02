# Phase 1 — Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bring Heroheru's single-script pipeline into this repo as the `alzgraph` package (Mode 1 tools), prove it gives the same Alzheimer results, and publish a frozen data snapshot, all through Issues → branches → PRs.

**Architecture:** The script is first imported verbatim (one co-authored commit) and pinned by a regression test against the teammate's own Alzheimer results. It is then split into `src/alzgraph/` modules along its existing step functions, with the regression test staying green at every step. Finally a snapshot exporter writes the graph (node-link JSON) and analysis results into a zip with a checksummed manifest, published as a GitHub Release asset.

**Tech Stack:** Python ≥3.11 (local: 3.14), requests, numpy, networkx, scipy, matplotlib, python-dotenv, openai, pyvis, pytest; `gh` CLI.

**Spec:** `docs/superpowers/specs/2026-12-02-agentic-integration-design.md` (§5.0, §5.2, §5.3, §6, §7 phase 1)

## Global Constraints

- Commits are authored by Daffa only. **No `Co-Authored-By: Claude` trailer and no "Generated with Claude Code" line** anywhere: commits, PR bodies, squash-merge messages.
- The import commit (Task 3) and its squash-merge carry exactly: `Co-authored-by: Heroheru <102658046+Heroheru@users.noreply.github.com>`
- Commit format: `<type>(<scope>): <what you did>`, imperative. Scopes: `agents`, `graph`, `ranking`, `eval`, `app`, `data`, `docs` (plus `tools`, `repo` used here).
- No direct pushes to `main`. Every task: issue → branch → PR (template filled, `Closes #n`) → `gh pr merge --squash --delete-branch` by Daffa. Pass `--subject`/`--body` explicitly so the squash message is controlled.
- Never commit: `.env`, API keys, source data, `graph.pkl`, snapshot zips, `reports/` output.
- Mode 1 uses no LLM except the optional hypothesis step it already has; `--skip-llm` must keep working.
- LLM settings: `LLM_API_KEY`, `LLM_MODEL` required, `LLM_BASE_URL` optional (OpenAI default).
- Teammate repo (read-only source): `D:/dev/03_collaboration_projects/Disease_Gene_Pathway_Discovery_Pipeline` — referred to below as `$FRIEND`.
- Shell: Git Bash. venv python: `.venv/Scripts/python`.

## Review Focus

1. **Python hash randomisation** — set iteration order (`seeds`, pathway member sets) can differ per process; a user re-running the CLI expects the same top-10 genes. Pinned by `test_top_genes_stable_across_hash_seeds` (Task 4b).
2. **Running from a different working directory** — the teammate's `../data` silently wrote outside the repo. A user expects data under `ALZGRAPH_DATA_DIR` or `./data/cache`. Pinned by `test_paths_follow_env` (Task 4a).
3. **Cached step re-run offline** — with a complete cache, steps 1–4 must not touch the network. Pinned by `test_cached_steps_do_not_hit_network` (Task 4a).
4. **Corrupted or edited snapshot** — loading must fail loudly, not give silently wrong answers to the app. Pinned by `test_load_rejects_tampered_file` (Task 5).
5. **Non-ASCII text on Windows** (default cp1252) — abstracts contain `’`, `α`, `β`. Every file read/write passes `encoding="utf-8"`. Pinned by `test_snapshot_roundtrip_keeps_unicode` (Task 5).

---

### Task 1: GitHub setup — design PR, labels, milestone, issues

**Files:** none in the repo besides the already committed design doc and this plan.

**Interfaces:**
- Produces: issue numbers `#HYG` (Task 2), `#IMP` (Task 3), `#MOD` (Task 4), `#SNAP` (Task 5); record them at the top of this plan when created.

- [ ] **Step 1: Commit this plan on `docs/agentic-integration-design`, push, open PR**

```bash
git add docs/superpowers/plans/2026-12-02-phase1-integration.md
git commit -m "docs(plan): add phase 1 integration plan"
git push -u origin docs/agentic-integration-design
gh pr create --base main --title "docs(design): agentic integration design and phase 1 plan" --body-file <(printf '## What does this PR do?\n\nAdds the approved design for integrating the pathway pipeline and the agent layer, and the phase 1 plan.\n\n## Type\n\n- [x] Docs\n\n## How was it tested?\n\nDocs only.\n')
```

- [ ] **Step 2: Squash-merge it**

`gh pr merge --squash --delete-branch --subject "docs(design): add agentic integration design and phase 1 plan" --body ""` then `git switch main && git pull`.

- [ ] **Step 3: Create labels** `agents graph ranking eval app data docs` (`gh label create <name> --color <hex>`; `docs` may already exist as `documentation` — create `docs` anyway, as CONTRIBUTING names it).

- [ ] **Step 4: Create milestones** "Phase 1 — Integration", "Phase 2 — Agents", "Phase 3 — App + deploy", "Phase 4 — Neo4j", "Phase 5 — More data" (`gh api repos/{owner}/{repo}/milestones -f title=...`).

- [ ] **Step 5: Create Phase 1 issues** (milestone Phase 1, assignee `ZeeetOne`), one per Task 2–5, title = task title, body = the task's goal line + "Done when" from the spec table.

- [ ] **Step 6: Create two Phase 2 issues** for known weaknesses found in review:
  - "Graph methods lose to baselines (degree AUROC 0.707 > RWR 0.611; size 0.820 > rwr_mass 0.785)" — labels `ranking`, `eval`.
  - "Citation check misses non-PMID citations like `[0]`, `[network:0.003042]`" — label `agents` (to be solved by the Critic).

- [ ] **Step 7: Verify** `gh issue list --milestone "Phase 1 — Integration"` shows 4 issues.

---

### Task 2: Repo hygiene and Python project skeleton

**Files:**
- Modify: `.gitignore`
- Create: `.env.example`, `pyproject.toml`, `src/alzgraph/__init__.py`, `tests/__init__.py` (empty), `tests/test_smoke.py`
- Move: `PD_multi_agent_pipeline.canvas`, `PD_team_plan_CRISP-DM.canvas` → `docs/drafts/`

**Interfaces:**
- Produces: installable package `alzgraph` (`pip install -e ".[dev]"`), pytest markers `regression`, `network`.

- [ ] **Step 1: Branch** `git switch -c chore/repo-hygiene`

- [ ] **Step 2: `.gitignore`** — keep existing rules; replace `data/raw/` + `data/cache/` with `data/` ; add `reports/`, `dist/`, `.DS_Store` (already), `*.zip`.

- [ ] **Step 3: `.env.example`** with exactly these keys and comments: `LLM_API_KEY=`, `LLM_MODEL=`, `# LLM_BASE_URL=  (optional, defaults to OpenAI)`, `NCBI_EMAIL=`, `NCBI_API_KEY=`, `# ALZGRAPH_DATA_DIR=data/cache`, `# ALZGRAPH_REPORT_DIR=reports`.

- [ ] **Step 4: `pyproject.toml`** — setuptools, `src` layout, name `alzgraph`, `requires-python = ">=3.11"`, dependencies `requests>=2.32`, `numpy>=2.0`, `networkx>=3.4`, `scipy>=1.14`, `matplotlib>=3.9`, `python-dotenv>=1.0`, `openai>=1.0`, `pyvis>=0.3`; extra `dev = ["pytest>=8"]`; pytest config `testpaths=["tests"]`, markers `regression: needs cached Alzheimer data`, `network: calls live APIs`, `addopts = "-m 'not network'"`.

- [ ] **Step 5: Failing smoke test** `tests/test_smoke.py::test_package_imports` — `import alzgraph; assert alzgraph.__version__ == "0.1.0"`.

- [ ] **Step 6: Install and run** `python -m venv .venv && .venv/Scripts/python -m pip install -e ".[dev]" && .venv/Scripts/python -m pytest` → FAIL (no `__version__`). Add `__version__ = "0.1.0"` to `src/alzgraph/__init__.py`. Re-run → PASS.

- [ ] **Step 7: Move canvases** `git mv PD_*.canvas docs/drafts/`; check `git check-ignore .env` prints `.env`.

- [ ] **Step 8: Commits** (two): `chore(repo): add python project skeleton, env example and ignore rules`; `docs(drafts): move Parkinson canvases to docs/drafts`.

- [ ] **Step 9: PR + squash-merge** (`Closes #HYG`), subject `chore(repo): add project skeleton and tidy repo root`.

---

### Task 3: Import the teammate's pipeline verbatim + regression baseline

**Files:**
- Create: `legacy/pipeline.py` (byte-identical copy of `$FRIEND/Code/pipeline.py`), `legacy/README.md` (3 lines: origin repo URL + commit `0cc0497`, "removed after Task 4"), `tests/fixtures/expected_MONDO_0004975.json`, `tests/conftest.py`, `tests/test_regression.py`
- Local only (ignored): `data/cache/MONDO_0004975/` ← copy of `$FRIEND/data/MONDO_0004975/*.json`

**Interfaces:**
- Produces: fixture `alz_cache` (path to `data/cache/MONDO_0004975`, skips the test if `opentargets.json` is missing); `tests/fixtures/expected_MONDO_0004975.json` with keys `evaluation` (= the teammate's `evaluation.json` content), `best_gene` = `"rwr"`, `best_pw` = `"rwr_mass"`, `top_genes` = `["PRKACA","SRC","DLG4","PRKACB","AKT1","MYC","TNF","CTNNB1","BCL2","SNCA"]`, `top_pathways` = `["R-HSA-6798695","R-HSA-611105","R-HSA-6799198","R-HSA-977225","R-HSA-69231","R-HSA-9609736","R-HSA-3928665","R-HSA-2559582","R-HSA-4420097","R-HSA-5673001"]`; helper `run_legacy_analysis(cache_dir) -> dict` with the same keys.

- [ ] **Step 1: Branch** `git switch -c feat/import-pipeline`

- [ ] **Step 2: Import commit** — copy `pipeline.py` and write `legacy/README.md`, then:

```bash
git add legacy/
git commit -m "feat(tools): import disease-pathway pipeline from Heroheru's repo" -m "Source: https://github.com/Heroheru/Disease_Gene_Pathway_Discovery_Pipeline (0cc0497), Code/pipeline.py unchanged." -m "Co-authored-by: Heroheru <102658046+Heroheru@users.noreply.github.com>"
```

Verify: `git log -1 --format=%B` ends with that single trailer.

- [ ] **Step 3: Copy cache + write expected fixture** (values above; `evaluation` copied from `$FRIEND/data/MONDO_0004975/evaluation.json`, read with `encoding="utf-8"`).

- [ ] **Step 4: Write `test_legacy_reproduces_teammate_results`** (`@pytest.mark.regression`): `run_legacy_analysis(alz_cache)` loads `legacy/pipeline.py` via `importlib.util.spec_from_file_location`, reads the 4 cached JSONs, and replays `main()` lines 939–966 (`build_graph` → `ppi_graph` → seeds → `pathway_members` → `known_nonseed` → `evaluate` → `best_method` ×2 → `gene_scores` → `pathway_scores` → `novel` → `top_genes`, `top_pw`). Assertions:

```python
assert got["best_gene"] == exp["best_gene"] and got["best_pw"] == exp["best_pw"]
assert got["top_genes"] == exp["top_genes"]
assert got["top_pathways"] == exp["top_pathways"]
for metric, methods in exp["evaluation"].items():
    if metric == "info": continue
    for m, s in methods.items():
        assert got["evaluation"][metric][m]["mean"] == pytest.approx(s["mean"], abs=1e-9)
```

- [ ] **Step 5: Run** `.venv/Scripts/python -m pytest -m regression -v` → PASS. If it fails, stop: the cache and the report disagree; report it rather than adjusting expected values.

- [ ] **Step 6: Commit** `test(eval): pin teammate's Alzheimer results as regression baseline`

- [ ] **Step 7: PR + squash-merge** (`Closes #IMP`) with `--subject "feat(tools): import disease-pathway pipeline from Heroheru's repo"` and `--body "Co-authored-by: Heroheru <102658046+Heroheru@users.noreply.github.com>"`. Verify on main: `git log -1 --format=%B` contains that trailer and no Claude trailer.

---

### Task 4: Split the pipeline into `alzgraph` modules

One issue (`#MOD`), one branch `refactor/split-pipeline`, three reviewable commits groups (4a, 4b, 4c), one PR. Function bodies move unchanged unless a step says otherwise; names and signatures stay the teammate's.

#### 4a: config + sources

**Files:**
- Create: `src/alzgraph/config.py`, `src/alzgraph/io.py`, `src/alzgraph/sources/__init__.py`, `opentargets.py`, `string_db.py`, `reactome.py`, `pubmed.py`
- Test: `tests/test_config.py`, `tests/test_sources.py`, `tests/fixtures/pubmed_article.xml`

**Interfaces:**
- Produces: `config` constants (lines 39–89 unchanged values) plus `data_dir() -> Path` (env `ALZGRAPH_DATA_DIR`, default `Path("data/cache")`) and `report_dir() -> Path` (env `ALZGRAPH_REPORT_DIR`, default `Path("reports")`); `io.read_json`, `io.write_json`, `io.now_utc`, `io.log`; `opentargets.ot_gql`, `choose_disease(name, auto) -> (id, name)`, `step_opentargets(efo_id, work, refresh) -> dict`; `string_db.norm_score`, `step_string(ot, work, refresh) -> dict`; `reactome.step_reactome(st, work, refresh) -> dict`; `pubmed.eutils`, `esearch`, `disease_part`, `step_pubmed(ot, st, work, refresh) -> dict`, `parse_articles(xml_text) -> list[dict]`, `fetch_evidence(genes, disease_name, work) -> dict`.

- [ ] **Step 1: Failing tests**
  - `test_paths_follow_env(monkeypatch, tmp_path)`: set both env vars → `data_dir() == tmp_path/"d"`, `report_dir() == tmp_path/"r"`; unset → `Path("data/cache")`, `Path("reports")`.
  - `test_norm_score`: `norm_score(700) == 0.7`, `norm_score("0.4") == 0.4`.
  - `test_parse_articles`: fixture XML with PMID `123`, title `Tau and α-synuclein`, two `AbstractText` parts `A` and `B`, `MedlineDate` `2019 Jan-Feb` → `[{"pmid": "123", "title": "Tau and α-synuclein", "journal": <fixture value>, "year": "2019", "abstract": "A B"}]`.
  - `test_cached_steps_do_not_hit_network(alz_cache, monkeypatch)`: monkeypatch `requests.get`/`requests.post` to raise; `step_opentargets`, `step_string`, `step_reactome`, `step_pubmed` with `refresh=False` all return dicts whose `"source"` is `opentargets`, `string`, `reactome`, `pubmed`.
- [ ] **Step 2: Run** → FAIL (modules missing).
- [ ] **Step 3: Move code** lines 38–89 → `config.py`, 93–109 → `io.py`; 116–199 → `opentargets.py`; 202–273 → `string_db.py`; 276–342 → `reactome.py`; 345–403 + 616–651 → `pubmed.py`. Replace `DATA_ROOT`/`REPORT_ROOT` with `data_dir()`/`report_dir()`; `load_dotenv()` moves into `config.py`.
- [ ] **Step 4: Run** `pytest -v` → PASS.
- [ ] **Step 5: Commit** `refactor(data): move config and source steps into alzgraph package`

#### 4b: graph + ranking + evaluation

**Files:**
- Create: `src/alzgraph/graph/__init__.py`, `graph/build.py`, `src/alzgraph/ranking/__init__.py`, `ranking/methods.py`, `ranking/evaluate.py`, `ranking/analyze.py`
- Test: `tests/test_ranking.py`; Modify: `tests/test_regression.py`

**Interfaces:**
- Produces: `build.build_graph(ot, st, rc, pm) -> nx.Graph`, `ppi_graph(G)`, `pathway_members(G, universe) -> dict[str, set[str]]`, `ot_score(G, n) -> float`; `methods.rwr`, `adamic_adar`, `gene_scores(H, visible) -> dict[str, dict]`, `enrichment(members, universe, hits) -> dict[str, tuple[float,int]]`, `pathway_scores(members, gs, hits, universe)`; `evaluate.auroc`, `top_k`, `stat`, `evaluate(H, members, seeds, known_nonseed) -> dict`, `best_method`;
  `analyze.analyze(G: nx.Graph) -> Analysis` where `Analysis` is a dataclass with fields `H, seeds, universe, members, known_nonseed, summary, best_gene, best_pw, gs, ps, enr, novel, top_genes, rank_dn, top_pw, gene_to_pw` (exactly `main()` lines 942–971; raises `ValueError("No seed genes ...")` instead of `sys.exit`).

- [ ] **Step 1: Failing tests** on a fixture graph `H` with unit-weight edges A–C, B–C, B–D, D–E and seeds `{A, B}`:
  - `test_rwr_is_a_distribution`: `sum(rwr(H, {"A","B"}).values()) == approx(1.0)`; `p["C"] > p["E"]`.
  - `test_adamic_adar_by_hand`: `aa["C"] == approx(1/log(2) + 1/log(3))`, `aa["D"] == approx(1/log(3))`, `"E" not in aa`.
  - `test_auroc`: `{x:3,y:2,z:1}` with positives `{x}` → 1.0, `{z}` → 0.0; `{x:1,y:1}`, `{x}` → 0.5; no positives → `nan`.
  - `test_enrichment`: universe 10 genes, pathway `{g1,g2,g3}`, hits `{g1,g2}` → `(approx(3/45), 2)`; pathway without hits → `(1.0, 0)`.
  - `test_top_genes_stable_across_hash_seeds` (`regression`): run `python -c` calling `analyze` on the cache under `PYTHONHASHSEED=1` and `=2` via `subprocess`; both print the same `top_genes` and `top_pw`.
  - Switch `test_regression.py` to a second test `test_package_reproduces_teammate_results` calling `analyze(build_graph(...))` with the same assertions as Task 3.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Move code** lines 112–113, 406–480 → `graph/build.py`; 483–551 → `ranking/methods.py`; 554–612 → `ranking/evaluate.py`; write `analyze()` from lines 942–971.
- [ ] **Step 4: Run** `pytest -v -m "regression or not regression"` → all PASS, including both regression tests.
- [ ] **Step 5: Commit** `refactor(ranking): move graph, ranking and evaluation into alzgraph package`

#### 4c: evidence, report, CLI; remove legacy

**Files:**
- Create: `src/alzgraph/evidence/__init__.py`, `evidence/packets.py`, `evidence/llm.py`, `src/alzgraph/report/__init__.py`, `report/markdown.py`, `report/plots.py`, `src/alzgraph/cli.py`, `src/alzgraph/__main__.py`
- Delete: `legacy/`, `run_legacy_analysis` and `test_legacy_reproduces_teammate_results`
- Modify: `README.md` (sections "Setup" and "Build the data (Mode 1)")
- Test: `tests/test_cli.py`, `tests/test_report.py`

**Interfaces:**
- Produces: `packets.build_packet(...)` (unchanged signature); `llm.llm_settings_ok(env: Mapping[str,str], skip: bool) -> bool`, `llm.make_client() -> OpenAI`, `llm.write_hypothesis(client, disease_name, packet, max_retries=6)`; `markdown.write_report(path, G, H, ot, seeds, summary, best_gene, best_pw, top_genes, top_pw, members, enr, gs, rank_dn, texts, packets, gene_to_pw)` (the unused `run` parameter removed); `plots.build_subgraph`, `draw_png`, `write_html`; `cli.main(argv: list[str] | None = None) -> int`, run as `python -m alzgraph`.
- CLI flags: the teammate's (`disease`, `--auto`, `--refresh`, `--skip-llm`, `--no-open`) plus `--disease-id ID` which skips the search: the name comes from `opentargets.json` in the cache if present, otherwise from Open Targets.

- [ ] **Step 1: Failing tests**
  - `test_llm_settings_ok`: `{"LLM_API_KEY":"k","LLM_MODEL":"m"}` → True; missing model → False; `skip=True` → False; `LLM_BASE_URL` absent is fine.
  - `test_cli_offline_run(alz_cache, tmp_path, monkeypatch)` (`regression`): network patched to raise, `ALZGRAPH_REPORT_DIR=tmp_path`; `main(["--disease-id","MONDO_0004975","--skip-llm","--no-open"]) == 0`; `report.md` exists and contains `"## Candidate genes"` and `"| 1 | PRKACA |"`; `graph.png` exists.
  - `test_report_marks_unknown_pmid`: `write_report` with one packet whose text cites `PMID:999` not in its papers → file contains `"WARNING: cited PMIDs not in the evidence packet: ['999']"`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Move code** lines 654–659 + 683–705 → `llm.py` (client: `OpenAI(api_key=..., base_url=os.environ.get("LLM_BASE_URL") or None)`), 661–680 → `packets.py`, 708–819 → `plots.py`, 823–908 → `markdown.py`, 912–1015 → `cli.py` using `analyze()`.
- [ ] **Step 4: Run** `pytest -v -m "regression or not regression"` → PASS. Delete `legacy/` and the legacy test; re-run → PASS.
- [ ] **Step 5: README** — replace the "Project status" placeholder with: setup (`python -m venv .venv`, `pip install -e ".[dev]"`, copy `.env.example` to `.env`), build data (`python -m alzgraph alzheimer --auto`, ~15–25 min, cache under `data/cache/`), tests (`pytest`, `pytest -m regression` needs the cache), and a credit line: "The data pipeline is based on work by @Heroheru."
- [ ] **Step 6: Commit** `refactor(tools): move evidence, report and CLI into alzgraph package` and `docs(readme): add setup and data build instructions`
- [ ] **Step 7: PR + squash-merge** (`Closes #MOD`), subject `refactor(tools): split pipeline into alzgraph package`.

---

### Task 5: Frozen data snapshot + release

**Files:**
- Create: `src/alzgraph/snapshot.py`
- Test: `tests/test_snapshot.py`
- Modify: `README.md` (section "Data snapshot")

**Interfaces:**
- Consumes: `build_graph`, `analyze`, `io.read_json`.
- Produces (used by phase 2/3):
  - `class SnapshotError(Exception)`
  - `export_snapshot(work: Path, out_dir: Path) -> Path` → writes `out_dir/snapshot-<disease_id>-<YYYY-MM-DD of opentargets retrieved_at>.zip` containing `manifest.json`, `graph.json` (`nx.node_link_data(G, edges="edges")`), `analysis.json` (`summary`, `best_gene`, `best_pw`, `top_genes`, `top_pw`, `rank_dn`, `gene_scores` = `gs` for all 5 methods, `pathway_scores` = `ps` for all 6, `enrichment` = `enr`), `pubmed_evidence.json`, `hypotheses.json` (each only if present in `work`), and the 4 source JSONs.
  - `manifest.json`: `{"format": 1, "disease_id", "disease_name", "retrieved_at", "created_at", "files": {name: sha256}, "counts": {"nodes", "edges", "seeds", "pathways"}}`
  - `@dataclass Snapshot: manifest: dict, graph: nx.Graph, analysis: dict, evidence: dict, hypotheses: dict`
  - `load_snapshot(path: Path) -> Snapshot` — verifies every sha256 and `format == 1`, else `SnapshotError` naming the file.
  - CLI: `python -m alzgraph.snapshot export --disease-id MONDO_0004975 [--out dist]`.

- [ ] **Step 1: Branch** `git switch -c feat/data-snapshot`
- [ ] **Step 2: Failing tests** (use a small synthetic `work` dir built by a fixture from tiny opentargets/string/reactome/pubmed JSONs with ≥10 seeds so `evaluate` runs; one abstract contains `’ α β`):
  - `test_snapshot_roundtrip`: export then load → same node and edge counts, `G.nodes[g]["ot_score"]` equal, edge `channel_scores` dict equal, `analysis["top_genes"]` equal to `analyze(G).top_genes`.
  - `test_snapshot_roundtrip_keeps_unicode`: the abstract text survives byte-for-byte.
  - `test_load_rejects_tampered_file`: rewrite `analysis.json` inside the zip → `SnapshotError` with `"analysis.json"` in the message.
  - `test_load_rejects_unknown_format`: manifest `format: 2` → `SnapshotError`.
- [ ] **Step 3: Run** → FAIL. **Step 4:** implement `snapshot.py`; all reads/writes `encoding="utf-8"`. **Step 5:** `pytest -v` → PASS.
- [ ] **Step 6: Build the real snapshot** `python -m alzgraph.snapshot export --disease-id MONDO_0004975` → `dist/snapshot-MONDO_0004975-2026-12-02.zip`; `load_snapshot` on it prints counts matching the cache (670 STRING nodes, 1203 pathways).
- [ ] **Step 7: README "Data snapshot"** — what it is, release tag, how to load (`load_snapshot`), data sources and their licences (Open Targets, STRING, Reactome, PubMed abstracts), frozen date 2026-12-02.
- [ ] **Step 8: Commit** `feat(data): add snapshot export and checksummed loader` + `docs(readme): document the data snapshot`
- [ ] **Step 9: PR + squash-merge** (`Closes #SNAP`), subject `feat(data): add frozen data snapshot export and loader`.
- [ ] **Step 10: Release** (after merge, on `main`): `gh release create data-alzheimer-2026-12-02 dist/snapshot-MONDO_0004975-2026-12-02.zip --title "Alzheimer data snapshot 2026-12-02" --notes "<sources, counts, sha256 of the zip>"`. Verify the asset URL downloads and `load_snapshot` accepts it.
- [ ] **Step 11: Close milestone** "Phase 1 — Integration".
