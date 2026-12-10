# Disease-first navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the web app start from a disease search, and put every other page inside one disease at `/disease/<id>/…`.

**Architecture:** `RunProvider` stays at the root but reads the disease from the path (`useMatch('/disease/:diseaseId/*')`) and the version from `?v=`. Two layouts: `PublicShell` (landing, guide; no sidebar) and `DiseaseShell` (the disease's sidebar). Old URLs are redirected by small components. No backend change.

**Tech Stack:** React 19, react-router 8, Tailwind 4, Vitest + Testing Library, oxlint. Run every command from `web/`.

**Spec:** `docs/superpowers/specs/2026-12-10-disease-first-navigation-design.md`

## Global Constraints

- All site text in English.
- No backend/API change; only `web/` and docs change.
- Commits: `<type>(web): <imperative>` per `CONTRIBUTING.md`, one per task at least; never a `Co-Authored-By: Claude` trailer or "Generated with Claude Code" line.
- Branch `feat/disease-first-navigation`; the PR into `main` says `Closes #49`.
- Keep the existing theme (`theme.css`: Inter, Source Serif 4, `--az-*` colours, journal tables); visual work uses the frontend-design skill (Task 7).
- Disease ids always go through `encodeURIComponent` in paths.
- Version stays in `?v=<n>`; no `?d=` anywhere after this work.

## Review Focus

1. A disease id in the URL that `/runs` does not know (typo, stale link) → the shell shows "This disease has not been studied yet" with a link to `/`, and no per-run API call is made. Test: Task 3.
2. A `?v=` that is not a version of the disease → the existing unknown-version notice (`runProblem`), not a crash. Test: Task 1.
3. A studied disease whose versions all failed or are still collecting (`default_version === null`) → its landing card opens `/disease/<id>/discover` (progress / failure), not an empty Reports page. Test: Task 2.
4. A report opened under the wrong disease path (`/disease/A/reports/<id of B>`) → replaced by `/disease/B/reports/<id>?v=<its version>`. Test: Task 5.
5. Ids with characters that need encoding (e.g. `Orphanet 123/x`) round-trip through `diseasePath` and `useMatch`. Test: Task 1.

---

## File map

| File | Responsibility |
|---|---|
| `src/lib/paths.ts` (new) | `diseasePath`, `useDiseaseLink` |
| `src/state/run.tsx` | disease from path, version from `?v=`, `setRun` navigates |
| `src/layout/PublicShell.tsx` (new) | header (AlzGraph, About & how to use), footer, `<Outlet/>` |
| `src/layout/Shell.tsx` → `src/layout/DiseaseShell.tsx` | sidebar + content; unknown-disease notice |
| `src/layout/Sidebar.tsx`, `src/layout/nav.ts` | the disease menu |
| `src/pages/Landing.tsx` (new) replaces `src/pages/Home.tsx` | search + studied diseases |
| `src/routes/legacy.tsx` (new) | redirects for old URLs |
| `src/routes.tsx` | the route table of the spec §6 |
| `src/pages/Discover.tsx` | steps Collect? → Focus → Run, disease from route |
| `src/pages/Reports.tsx`, `src/pages/Report.tsx` | overview stats; disease-scoped links; wrong-disease redirect |
| `src/pages/Guide.tsx` | About AlzGraph + Table 1; text for the new navigation |

---

### Task 1: Paths and run state from the URL path

**Files:**
- Create: `src/lib/paths.ts`, `src/lib/paths.test.ts`
- Modify: `src/state/run.tsx` (`select`, `RunProvider`, `setRun`)
- Test: `src/state/run.test.tsx`

**Interfaces:**
- Produces:
  - `diseasePath(diseaseId: string, sub?: string, version?: number | null): string` → `/disease/${encodeURIComponent(id)}/${sub}` (`sub` default `'reports'`; no trailing slash when `sub` is `''`), plus `?v=<n>` when `version` is a number.
  - `useDiseaseLink(): (sub: string) => { pathname: string; search: string }` — uses `useRun().diseaseId` and the current `?v=`; for use in `<Link to>`. Throws nothing; returns `{ pathname: '/', search: '' }` when no disease is selected.
  - `RunState` unchanged in shape. `diseaseId` is `null` outside `/disease/*` (no more "first run" default). `setRun(d, v, opts)`: same disease → sets `?v=` (keeps `replace`); other disease → `navigate(diseasePath(d, 'reports', v), { replace })`.

- [ ] **Step 1: Write the failing tests**

`src/lib/paths.test.ts`:
```ts
expect(diseasePath('MONDO_0004975')).toBe('/disease/MONDO_0004975/reports')
expect(diseasePath('MONDO_0004975', 'data/string', 2)).toBe('/disease/MONDO_0004975/data/string?v=2')
expect(diseasePath('Orphanet 123/x', 'graph')).toBe('/disease/Orphanet%20123%2Fx/graph')
```
`src/state/run.test.tsx` — replace the three `?d=` tests with:
```ts
it('selects nothing outside a disease', ...)            // renderAt('/') → 'null|null|-'
it('reads the disease from the path and ?v=', ...)      // '/disease/D2/graph?v=1' → 'D2|1|Disease two'
it('uses the default version without ?v=', ...)        // '/disease/D1/graph' → 'D1|2|Disease one'
it('keeps an unknown ?v= with no meta', ...)            // '/disease/D1/graph?v=9' → 'D1|9|-'
it('decodes an encoded disease id', ...)                // runs gain 'Orphanet 123/x'; '/disease/Orphanet%20123%2Fx/reports' → id matches
```
Update the existing event-stream tests in that file to use `/disease/D1/...?v=3` URLs instead of `?d=D1&v=3`.

- [ ] **Step 2: Run** `npx vitest run src/lib/paths.test.ts src/state/run.test.tsx` — expect FAIL (no `paths.ts`; `?d=` still read).

- [ ] **Step 3: Implement** `paths.ts`, then in `run.tsx` replace `params.get('d')` with `useMatch('/disease/:diseaseId/*')?.params.diseaseId ?? null` (react-router decodes it), change `select` so `d === null` returns `{ diseaseId: null, version: null, meta: null }`, and give `setRun` the two branches above (`useNavigate`). Update the doc comment above `RunProvider`.

- [ ] **Step 4: Run** the same command — expect PASS. Then `npm run typecheck` — expect errors only in files later tasks rewrite (Home, Sidebar); note them, do not fix here.

- [ ] **Step 5: Commit** `refactor(web): read the selected disease from the URL path`

---

### Task 2: Landing page

**Files:**
- Create: `src/pages/Landing.tsx`, `src/pages/Landing.test.tsx`, `src/layout/PublicShell.tsx`

**Interfaces:**
- Consumes: `diseasePath` (Task 1); `DiseaseSearch` (`onPick(d: PickedDisease)`, `autoFocus`); `useRun().runs`, `refresh`; `api.post<VersionMeta>('/runs', { disease_id, disease_name })` as `Discover.tsx` `DiseaseStep.pick` does today (move that logic here, including the 429 → info notice and other errors → error notice).
- Produces: `export function Landing()`, `export function PublicShell()` (header: "AlzGraph" link to `/`, "About & how to use →" link to `/guide`; footer with `IN_SILICO_LINE`; `<Outlet/>`).

Copy (exact): eyebrow `GRAPH-BASED MULTI-AGENT DISCOVERY`; h1 `Discover new pathways for a disease`; lead `Agents collect what public databases know about a disease, merge it into a knowledge graph, and propose candidate pathways with cited evidence.`; hint under the search `Picking a disease opens its discovery. A new disease is first collected by the four agents (5–25 minutes).`; section h2 `Diseases studied`. Cards show name, id, latest version, status word (`● ready`, `◐ collecting`, `✕ failed`), collected date, and `Open reports →` or `See progress →`.

- [ ] **Step 1: Write the failing tests** (`MemoryRouter` + `Routes` with a catch-all `<Route path="/disease/*" element={<Probe/>}/>` that prints the location, and `RunContext.Provider`):
  - `picking a ready disease opens its Focus step` → location `/disease/D1/discover?v=2`.
  - `picking a new disease starts its collection, then opens discover` → `fetch` POST `/api/runs` with the body; `refresh` called; location `/disease/NEW/discover?v=1`.
  - `shows the run limit message under the search` → POST answers 429 with `{ detail: 'Daily limit…' }`; text visible; location unchanged.
  - `a studied card opens the disease's reports` → click "Disease one" → `/disease/D1/reports`.
  - `a disease without a finished version opens its progress` → runs entry with `default_version: null`, latest version running → `/disease/D3/discover?v=1`.
  - `hides "Diseases studied" when nothing is studied` → `runs: []`.
- [ ] **Step 2: Run** `npx vitest run src/pages/Landing.test.tsx` — FAIL.
- [ ] **Step 3: Implement** `Landing` and `PublicShell` with plain Tailwind in the current style (Task 7 polishes). Search is `autoFocus`.
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(web): add the disease search landing page`

---

### Task 3: Disease shell, sidebar, routes and redirects

**Files:**
- Rename/modify: `src/layout/Shell.tsx` → `src/layout/DiseaseShell.tsx`
- Modify: `src/layout/Sidebar.tsx`, `src/layout/nav.ts`, `src/layout/Sidebar.test.tsx`, `src/routes.tsx`, `src/pages/Placeholder.tsx`
- Create: `src/routes/legacy.tsx`, `src/routes/legacy.test.tsx`
- Modify links: `src/pages/Report.tsx:47`, `src/pages/Reports.tsx:39,77`, `src/pages/Discover.tsx:325,333`, `src/pages/Guide.tsx:60` → `useDiseaseLink()` (Guide: plain paths, it is public now)
- Modify tests: `AgentPage.test.tsx`, `Report.test.tsx`, `Discover.test.tsx`, `FetchMorePanel.test.tsx` route paths to `/disease/:diseaseId/…`

**Interfaces:**
- Consumes: `useDiseaseLink`, `diseasePath`, `useRun`.
- Produces:
  - `NAV: NavGroup[]` in `nav.ts`, each item `{ sub: string; label: string; agent?: AgentName }` with `sub` relative to the disease: `reports`; group `COLLECTED DATA`: `data/opentargets` Open Targets, `data/string` STRING, `data/pathways` Pathways (Reactome + KEGG), `data/pubmed` PubMed; group `EXPLORE`: `graph` Knowledge graph, `ask` Ask the agents. `navEntry(pathname)` keeps working on the sub-path after `/disease/<id>/`.
  - Route table exactly as spec §6; `AgentPage` param stays `agent` (`data/:agent`).
  - `LegacyRedirect` (for `/collect/:agent`, `/graph`, `/reports`, `/ask`, `/discover`): with `?d=X` → `<Navigate replace to={diseasePath(X, sub, v)}/>`, else → `/`. `LegacyReportRedirect` (`/reports/:discoveryId`): fetch `/discoveries/<id>`, then navigate to `diseasePath(doc.disease_id, 'reports/' + id, doc.version)`; on error → `/`.

Sidebar content, top to bottom: `← All diseases` (link `/`), label `DISEASE`, disease name (serif), id, `VersionPicker`, primary button-link `Run a new discovery` (→ `discover`), the `NAV` groups with agent status glyphs (as today), and at the bottom `About & how to use` (→ `/guide`). Remove `DiseaseSelector`. `DiseaseShell` shows, instead of `<Outlet/>`, a notice `This disease has not been studied yet.` + link `Search for it →` (`/`) when `!loading && runs` does not contain `diseaseId`.

- [ ] **Step 1: Write the failing tests**
  - `Sidebar.test.tsx`: rewrite the workflow-groups test to the new groups and labels; links carry the disease (`Open Targets` href `/disease/EFO_0000249/data/opentargets?v=2`); `← All diseases` href `/`; `Run a new discovery` href ends `/discover?v=2`; keep the glyph tests.
  - `legacy.test.tsx`: `/collect/string?d=D1&v=2` → `/disease/D1/data/string?v=2`; `/graph?d=D1` → `/disease/D1/graph`; `/reports` (no d) → `/`; `/reports/abc` with fetch returning `{ disease_id: 'D2', version: 1 }` → `/disease/D2/reports/abc?v=1`.
  - `DiseaseShell` (in `Sidebar.test.tsx` or its own test): `/disease/NOPE/reports` with runs `[D1]` shows "This disease has not been studied yet." and no `fetch` call other than `/runs`.
- [ ] **Step 2: Run** `npx vitest run src/layout src/routes` — FAIL.
- [ ] **Step 3: Implement** the shell, sidebar, `nav.ts`, `legacy.tsx`, `routes.tsx` (`PublicShell` for `/`, `/guide`; `DiseaseShell` for `/disease/:diseaseId/*`; `/disease/:diseaseId` index → `<Navigate to="reports" replace/>`; `RunProvider` wraps both). Swap the page links to `useDiseaseLink()`. Update page tests' `Route path`s and `initialEntries`.
- [ ] **Step 4: Run** `npx vitest run` and `npm run typecheck` — PASS except `Home.tsx` (unrouted; deleted in Task 6) and Discover step-1 tests (rewritten in Task 4); list any other failure and fix it.
- [ ] **Step 5: Commit** `feat(web): scope pages to a disease with its own sidebar`

---

### Task 4: Discover inside a disease

**Files:**
- Modify: `src/pages/Discover.tsx`, `src/pages/Discover.test.tsx`

**Interfaces:**
- Consumes: `useRun()` (`meta`, `live`), `useDiseaseLink`, `CollectStep` (existing, unchanged).
- Produces: `Discover` with steps `collect` (only when `meta.status` is `queued`/`running`/`failed`), `focus`, `run`. Step labels: `STEP n OF m · COLLECT|FOCUS|RUN` (m = 3 with collect, else 2). Headings: Collect `Collecting the data`, Focus `What should the agents look for?`, Run `The agents are working`. `PageHeader` eyebrow `DISCOVER`, title `Discover new pathways`. Remove `DiseaseStep`, `choose`, `seenRun/chosen` logic. Focus step's `← Back` becomes `Cancel` → `reports`. `RunStep` navigates to `reports/<id>` via `useDiseaseLink`.

- [ ] **Step 1: Write the failing tests** — replace the `Discover step 1: any disease` block with:
  - `opens on Focus for a collected disease` (`/disease/MONDO_0004975/discover?v=1`, done meta) → heading `What should the agents look for?`, `STEP 1 OF 2 · FOCUS`.
  - `follows a collecting disease, then opens Focus` (running meta; emit `finished` done) → `STEP 1 OF 3 · COLLECT` then Focus heading.
  - `a failed collection stays on Collect with its error` (failed meta) → no Focus heading.
  - Keep the existing focus/run tests; update their routes and expect navigation to `/disease/MONDO_0004975/reports/<id>?v=1`.
- [ ] **Step 2: Run** `npx vitest run src/pages/Discover.test.tsx` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(web): start Discover from the chosen disease`

---

### Task 5: Reports overview and report under its disease

**Files:**
- Modify: `src/pages/Reports.tsx`, `src/pages/Report.tsx`, `src/pages/Report.test.tsx`
- Create: `src/pages/Reports.test.tsx`

**Interfaces:**
- Consumes: `useApi<VersionDetail>('/runs/<id>/v/<n>')` and the `StatRow` items + "Data retrieved … Best methods …" caption exactly as `Home.tsx` renders them today (move that block); `runProblem(run)` for notices.
- Produces: `Reports` page header eyebrow `REPORTS`, title `Reports`, the overview block above the existing table. `Report`: when `data.disease_id !== route diseaseId`, `<Navigate replace to={diseasePath(data.disease_id, 'reports/' + id, data.version)}/>`; `useSelectReportRun` keeps setting the version (same disease → `?v=`).

- [ ] **Step 1: Write the failing tests**
  - `Reports.test.tsx`: `shows the run overview above the reports` (fetch `/runs/D1/v/2` returns an overview with `counts.genes: 1240`) → text `Genes in the graph` and `1,240`; report link href `/disease/D1/reports/<id>?v=2`.
  - `Report.test.tsx`: `moves a report opened under another disease to its own` → route `/disease/D1/reports/aaa`, doc `disease_id: 'D2', version: 1` → location `/disease/D2/reports/aaa?v=1`. Update the two `selects … sidebar` tests: they now expect `?v=` changes only.
- [ ] **Step 2: Run** `npx vitest run src/pages/Reports.test.tsx src/pages/Report.test.tsx` — FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — PASS.
- [ ] **Step 5: Commit** `feat(web): show the run overview on a disease's reports`

---

### Task 6: About & how to use; remove Home

**Files:**
- Modify: `src/pages/Guide.tsx`, `src/pages/Guide.test.tsx`
- Delete: `src/pages/Home.tsx`

**Interfaces:**
- Consumes: the `STEPS` table and the two intro paragraphs from `Home.tsx` (move; update the "Pages" column to plain text, since those pages now need a disease).
- Produces: `/guide` with eyebrow `ABOUT & HOW TO USE`, first section h2 `About AlzGraph` (the paragraphs + Table 1 `The system mapped to the project requirements.`), then the existing guide sections. Every sentence that mentions "the sidebar" selector or `1 · COLLECT`-style groups is rewritten for: search on the first page → Focus; studied diseases → Reports / Collected data / Knowledge graph / Ask the agents; data versions in the disease's sidebar.

- [ ] **Step 1: Write the failing tests** — `Guide.test.tsx`: `opens with About AlzGraph and Table 1` (heading + caption text); `never refers to the old sidebar groups` (`queryByText(/1 · COLLECT|choose a disease .* in the sidebar/i)` is null). Keep the existing three tests.
- [ ] **Step 2: Run** `npx vitest run src/pages/Guide.test.tsx` — FAIL.
- [ ] **Step 3: Implement;** delete `Home.tsx`; `grep -r "Home" src` finds nothing routed.
- [ ] **Step 4: Run** `npx vitest run && npm run typecheck && npm run lint` — all PASS.
- [ ] **Step 5: Commit** `docs(web): move the project overview into About & how to use`

---

### Task 7: Visual pass, browser check, PR

**Files:** `src/pages/Landing.tsx`, `src/layout/PublicShell.tsx`, `src/layout/Sidebar.tsx`, `src/layout/DiseaseShell.tsx` (styling only)

- [ ] **Step 1:** Invoke the frontend-design skill; polish the landing (search as the hero, studied-disease cards), the public header and the disease sidebar to match the approved prototype (https://claude.ai/artifact/PEiYq8zVy8KQFcyCSqbQ28) within `theme.css`. Touch targets ≥ 44 px on the landing; layout works at 390 px width (sidebar stacks above content).
- [ ] **Step 2:** `npx vitest run && npm run typecheck && npm run lint && npm run build` — all PASS.
- [ ] **Step 3:** Run the app (`npm run dev` with the API running) and check in the browser: landing → search a studied disease → Focus; studied card → Reports with stats; sidebar links; a new-disease search shows Collect (stop before it costs a real collection if the API limit applies); `/collect/string?d=<id>` and `/reports/<id>` redirect; an unknown `/disease/NOPE/reports` notice.
- [ ] **Step 4: Commit** `style(web): polish the landing page and disease sidebar`
- [ ] **Step 5:** `git push -u origin feat/disease-first-navigation`; `gh pr create` titled `feat(web): disease-first navigation`, body: summary, screenshots if taken, test commands run, `Closes #49`.
