# Disease-first navigation (design)

Issue: #49 · Branch: `feat/disease-first-navigation`

## 1. Intent

The project's topic is *an agentic system that discovers new pathways for a disease*. Today a
visitor lands on an explanation page next to a workflow sidebar (1 · Collect, 2 · Graph,
3 · Discover, 4 · Results), so the first things they see are data sources and course
requirements, not the thing the system does. The disease search that starts a discovery is
hidden in step 1 of the Discover wizard.

The redesign puts the disease first:

- The first screen is a search: "discover new pathways for a disease".
- Below it, the diseases already studied, so a returning user can open one without searching.
- Inside a disease, every page belongs to that disease, and the navigation says so.

## 2. Goals, non-goals, anti-goals

**Goals**

- A new visitor understands within one screen that they should search for a disease.
- Typing a disease leads straight to choosing a discovery focus (the Focus step).
- Picking a studied disease leads to its workspace: reports, the data the agents collected,
  the knowledge graph, Ask the agents, and a way to run a new discovery.
- Navigation stays easy: the user always sees which disease they are in and can get back to
  all diseases in one click.

**Non-goals**

- No backend or API changes. Everything needed (`/runs`, `/diseases/search`, `/discoveries`,
  per-run endpoints) already exists.
- No change to how discoveries, collections, reports or the agents work.
- No change to the visual language (fonts, colours, journal tables) beyond what the new
  layout needs.

**Anti-goals** (a failure even if it works)

- A page that shows data without making clear which disease it belongs to.
- Old shared links (`/reports/<id>`, `/collect/<agent>?d=…`) that now land on a 404.
- A landing page crowded again with explanation text and tables.

## 3. Constraints

- Frontend: React + react-router + Tailwind in `web/`, tests with Vitest. The FastAPI server
  already falls back to `index.html` for any path (`src/alzgraph/api/app.py` `_spa`), so new
  deep links work without server changes.
- All site text is in **English**.
- Work tracked on GitHub: issue #49, branch `feat/disease-first-navigation`, a PR that closes
  #49, small commits in the `CONTRIBUTING.md` format, no Claude co-author trailer.
- The visual work uses the frontend-design skill, within the existing theme (`theme.css`).

## 4. Approaches considered

The selected disease lives today in the query string (`?d=<disease>&v=<version>`, read by
`RunProvider` in `web/src/state/run.tsx`).

- **A. Keep the current URLs.** `/` becomes the landing page without a sidebar; other pages
  stay at `/reports`, `/graph`, `/collect/…` with `?d=`. Small change, old links keep
  working. But `/reports` without `?d=` still exists, so the app must guess a disease: the
  confusion the redesign is meant to remove.
- **B. The disease is part of the path** (`/disease/<id>/reports`, …). Every page belongs to
  one disease, the sidebar is always that disease's menu, and a shared link always opens the
  right disease. More work: run state, links and tests change; old links need redirects.

**Picked: B** (owner's choice), because the point of the redesign is that the user is
*inside* a disease, and B makes that true in the URL and the navigation.

## 5. Decided by the owner

- Landing page = search + list of studied diseases; **no sidebar** on it.
- Searching and choosing a disease → the **Focus** step of Discover for it.
- Choosing a disease from the studied list → that disease's workspace, opening on its
  **reports**, with a menu for the **data the agents collected**.
- Inside a disease, a sidebar with that disease's menu.
- The Home explanation and Table 1 (system mapped to the Project 3 requirements) move to the
  **How to use / About** page; the landing page links to it.
- URL approach B. English text. Branch, issue and PR on GitHub.

## 6. The design

### Routes

| Path | Page | Layout |
|---|---|---|
| `/` | Landing: search + studied diseases | no sidebar |
| `/guide` | About & How to use (adds the old Home text and Table 1) | no sidebar |
| `/disease/:diseaseId` | redirects to `/disease/:diseaseId/reports` | — |
| `/disease/:diseaseId/discover` | Discover wizard for this disease | disease sidebar |
| `/disease/:diseaseId/reports` | Overview stats + list of reports | disease sidebar |
| `/disease/:diseaseId/reports/:discoveryId` | One report | disease sidebar |
| `/disease/:diseaseId/data/:agent` | Data one agent collected (`opentargets`, `string`, `pathways`, `pubmed`) | disease sidebar |
| `/disease/:diseaseId/graph` | Knowledge graph | disease sidebar |
| `/disease/:diseaseId/ask` | Ask the agents | disease sidebar |

The data version stays in the query string: `?v=<n>`; without it the disease's default
(latest finished) version is used, as today.

**Redirects for old links:**

- `/collect/:agent?d=X&v=N` → `/disease/X/data/:agent?v=N`
- `/graph`, `/reports`, `/ask`, `/discover` with `?d=X` → the same page under `/disease/X/…`
- `/reports/:discoveryId` → fetch the discovery, then `/disease/<its disease>/reports/:discoveryId?v=<its version>`
- Any of these without `?d=` → `/`

### Landing page (`/`)

```
AlzGraph                                         About & how to use

        Discover new pathways for a disease
        [ 🔍  Search a disease, e.g. Parkinson disease        ]
        Agents collect what public databases know, build a knowledge
        graph, and propose candidate pathways with cited evidence.

        Diseases studied
        ┌──────────────────────────────┐ ┌──────────────────────────────┐
        │ Alzheimer disease            │ │ Parkinson disease            │
        │ MONDO_0004975 · v2 · ● ready │ │ MONDO_0005180 · ◐ collecting │
        └──────────────────────────────┘ └──────────────────────────────┘
```

- The search is the existing `DiseaseSearch` (Open Targets search, "ready"/"collecting"
  badges), focused on load.
- Picking a search result:
  - studied and ready → `/disease/<id>/discover` (opens on Focus, reuses the collected data);
  - collecting → `/disease/<id>/discover` (shows the live collection, then Focus);
  - new → `POST /runs` to start the collection, then `/disease/<id>/discover`.
  - A 429 or error from `POST /runs` is shown under the search, as today.
- A card in "Diseases studied" → `/disease/<id>/reports`; a disease with no finished version
  yet → `/disease/<id>/discover` (its collection progress).
- Cards show what `/runs` already returns: name, id, latest version, status, collected date.
  The section is hidden when no disease is studied yet.
- A short in-silico line at the bottom, as on every page today.

### Disease workspace (`/disease/:diseaseId/…`)

```
← All diseases                │  Alzheimer disease
                              │  REPORTS
ALZHEIMER DISEASE             │  …page content…
MONDO_0004975                 │
DATA VERSION  [v2 · latest ▾] │
                              │
[ Run a new discovery ]       │
Reports                       │
Collected data                │
   Open Targets       ●       │
   STRING             ●       │
   Pathways           ●       │
   PubMed             ●       │
Knowledge graph               │
Ask the agents                │
                              │
About & how to use            │
```

- "← All diseases" returns to `/`.
- The disease name heads the sidebar; the old DISEASE dropdown is removed (switching disease
  is done from the landing page).
- The existing `VersionPicker` stays, sets `?v=`.
- "Run a new discovery" is a button (primary) → `/disease/<id>/discover`.
- Agent rows keep their live status glyphs.
- `/disease/<id>/reports` shows the run overview stats (genes, seeds, novel candidates,
  pathways, interactions, papers; best methods) above the report list, since Home no longer
  shows them.
- An unknown disease id (not in `/runs`) shows a notice — "This disease has not been studied
  yet" — with a link back to the search.

### Discover wizard

The disease is now chosen before the wizard, so its "Which disease?" step is removed. Steps:

1. **Collect** (only shown while the disease's selected version is queued/running/failed):
   the existing live progress; it moves on to Focus when the collection finishes.
2. **Focus** — unchanged.
3. **Run** — unchanged; at the end it links to the new report under
   `/disease/<id>/reports/<discoveryId>`.

### State

`RunProvider` takes the disease id from the path (`:diseaseId`) instead of `?d=`, and the
version from `?v=`. On the landing and guide pages there is no selected disease. `setRun`
keeps working for version changes; every internal link is built from the current disease
(a small helper, e.g. `diseasePath(id, sub)`, so links are not hand-written in each page).

### Content moves

- Home's explanation paragraphs and Table 1 → the top of `/guide`, under an "About AlzGraph"
  heading. The "Collected runs" table is dropped: the landing page's studied diseases and the
  sidebar's version picker replace it.
- `/guide` text that describes the old sidebar is rewritten for the new navigation.
- `Home.tsx` is replaced by the landing page.

## 7. Testing

- Update the existing Vitest tests (Sidebar, Discover, Report, AgentPage, Guide) to the new
  routes and layout.
- New tests: landing (search pick → discover route; studied card → reports route; empty
  state), disease sidebar (links carry the disease, "All diseases" link, unknown disease
  notice), each old-link redirect.
- `npm run build` and lint pass; the app is checked in the browser on the landing page, a
  studied disease, a new disease collection, and a report link.

## 8. Calls made by Claude (open to the owner's correction)

- `/disease/<id>` opens on **Reports**, and the run's overview stats sit above the report list.
- Typing a studied disease in the search still goes to Focus (typing means "discover"),
  reusing its collected data; no new collection.
- The DISEASE dropdown leaves the sidebar; switching disease goes through "All diseases".
- The "Collected runs" table is dropped rather than moved.
- Studied-disease cards show only what `/runs` returns (no report count), to avoid API changes.
- Route names: `/disease/<id>/data/<agent>` for the agents' data, `/guide` kept as the
  About & how to use page.

## 9. Left to the builder

- Exact visual styling of the landing page and cards (frontend-design skill, existing theme).
- Component structure (e.g. a `DiseaseShell` layout next to a bare `PublicShell`).
- How redirects are implemented (loader vs. small redirect components).
- Splitting the work into commits.
