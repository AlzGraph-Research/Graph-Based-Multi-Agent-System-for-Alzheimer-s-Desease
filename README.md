# AlzGraph: Graph-Based Multi-Agent System for Disease Pathway Discovery

AlzGraph is a web platform in which AI agents look for **new biological pathways for a
disease**. You give it a disease name. Four agents collect what public databases know about
it, an Orchestrator agent checks whether that data is good enough, and everything is merged
into one knowledge graph. Graph algorithms then rank genes and pathways that sit close to the
known disease genes but are not yet linked to the disease. Finally, a Hypothesis agent and a
Critic agent turn the strongest candidates into a report with citations. Alzheimer's disease
is preloaded, and any other disease known to Open Targets can be collected live.

> Group project for the **Graph Mining** course, M2 SIA, Université de Bourgogne.
> Project 3: *Agentic system that discovers new pathways for a disease*.

**Live demo: https://daffakautsar-alzgraph.hf.space** (Space page:
https://huggingface.co/spaces/daffakautsar/alzgraph). The Space sleeps after an hour without
visitors, so the first visit after that takes 1–3 minutes.

**New to the app?** Read the in-app guide,
**[About & how to use](https://daffakautsar-alzgraph.hf.space/guide)** (also linked at the
bottom of the sidebar once you are inside a disease). It explains what AlzGraph is, maps the
system to the project requirements, and shows how to study a new disease, explore one that is
already collected, fetch more data when it is not enough, read the data versions, and use the
results. You need only a web browser.

The first page is a public landing page: search for a disease to discover new pathways, or open
one of the **Diseases studied** cards.

![The AlzGraph landing page: a disease search and the diseases studied](docs/images/home.png)

---

## Contents

1. [What we want to build](#1-what-we-want-to-build)
2. [Where the data comes from](#2-where-the-data-comes-from)
3. [How the agents collect the data](#3-how-the-agents-collect-the-data)
4. [The Orchestrator: is the data good enough?](#4-the-orchestrator-is-the-data-good-enough)
5. [One knowledge graph](#5-one-knowledge-graph)
6. [Discovering new pathways](#6-discovering-new-pathways)
7. [Does it work? Evaluation](#7-does-it-work-evaluation)
8. [The report and the chat](#8-the-report-and-the-chat)
9. [The web app at a glance](#9-the-web-app-at-a-glance)
10. [Deliverables checklist](#10-deliverables-checklist-project-3)
11. [Run it yourself](#11-run-it-yourself)
12. [Tech stack, team and disclaimer](#12-tech-stack)

---

## 1. What we want to build

For many diseases the well-known genes are only part of the story. Our question is:
**which genes and pathways are close to the known disease genes in the network of biology,
but have not yet been linked to the disease?** Those are candidates for new disease
mechanisms that are worth testing.

To answer it, the system has to do five things, and each one is a step in the app:

```
                         disease name
                              │
                    ┌─────────▼──────────┐
                    │    Orchestrator    │◄── data-sufficiency gates
                    └─────────┬──────────┘    (one automatic fetch-more round)
      ┌──────────────┬────────┴─────┬──────────────────┐
      ▼              ▼              ▼                  ▼
 Open Targets      STRING        Pathways            PubMed            Collect
 disease–gene    protein–protein (Reactome + KEGG)  literature
      └──────────────┴────────┬─────┴──────────────────┘
                              ▼
            Merged knowledge graph (NetworkX)                          Knowledge graph
                              ▼
   candidate ranking (random walk with restart, shortest paths,       Discover
   Adamic-Adar) → quality gates → Orchestrator decision
   → Hypothesis ⇄ Critic
                              ▼
   cited report · hide-and-recover evaluation · Ask the agents        Reports
```

The results are **in-silico hypotheses**: ideas for researchers to test, not medical findings.

## 2. Where the data comes from

All data comes from five public biomedical databases, each queried through its own API.

| Source | What we use it for | Access | Licence |
|---|---|---|---|
| [Open Targets Platform](https://platform.opentargets.org) | Disease–gene associations (the known disease genes) | GraphQL API | CC0 |
| [STRING](https://string-db.org) | Protein–protein interactions | REST API | CC BY 4.0 |
| [Reactome](https://reactome.org) | Curated biological pathways | REST API | CC0 / CC BY 4.0 |
| [KEGG](https://www.kegg.jp) | Pathway maps | REST API | Free for academic use, no bulk redistribution |
| [PubMed](https://pubmed.ncbi.nlm.nih.gov) | Biomedical literature | NCBI E-utilities | Publishers' copyright; research use |

**KEGG licence.** KEGG data is fetched live by the Pathways agent and stored only in the
**private** Hugging Face dataset behind the app. It is never published in a GitHub release.
The public release snapshot (`data-alzheimer-2026-12-02`) holds Open Targets, STRING, Reactome
and PubMed data only. On first start, the app builds Alzheimer's version 1 from that release
and version 2, with KEGG, in the background.

## 3. How the agents collect the data

Each data source has its own agent with its own tool, and its own page in the app (sidebar
group **COLLECTED DATA**). Every page explains what the agent does, shows its results as figures and
tables, and lets you **ask that agent for more data**.

| Agent | What it does |
|---|---|
| **Open Targets** | Gets every gene associated with the disease, each with a score between 0 and 1. Genes at or above the seed threshold (0.5 by default) become the **seed genes**: the known disease genes the rest of the system starts from. |
| **STRING** | Places the seed genes in the protein–protein interaction network and adds their interaction partners. These interactions are the edges the ranking algorithms walk along. |
| **Pathways** | Finds the Reactome and KEGG pathways each gene belongs to. KEGG's "Human Diseases" maps (`hsa05xxx`) and its large overview maps are left out of the ranking. |
| **PubMed** | Counts how many papers mention each gene together with the disease, and keeps the most relevant papers of the top candidates as evidence for the hypotheses. The disease is searched for by its name, its most used synonyms and its MeSH heading: see [How the PubMed agent searches for a disease](#how-the-pubmed-agent-searches-for-a-disease). |

<table>
<tr>
<td><img src="docs/images/agent-opentargets.png" alt="Open Targets agent page"></td>
<td><img src="docs/images/agent-string.png" alt="STRING agent page"></td>
</tr>
<tr>
<td><img src="docs/images/agent-pathways.png" alt="Pathways agent page"></td>
<td><img src="docs/images/agent-pubmed.png" alt="PubMed agent page"></td>
</tr>
</table>

**Versions.** Every collection run is saved as a numbered, read-only version of the disease's
data. Asking an agent for more data (a lower seed threshold, more interaction partners, more
papers per gene, KEGG on or off) creates a new version. Only the steps whose settings changed
are re-run, and the rest is reused. A versions table in each report shows what changed between
versions and how the results moved. Users can also run a **targeted PubMed search** for one
gene from the PubMed page.

A new disease is collected while you watch: the progress of each agent is streamed live.
A run usually takes 5–25 minutes. One run happens at a time; the others wait in a visible
queue.

### How the PubMed agent searches for a disease

The PubMed agent looks for papers that mention a gene together with the disease. Searching for
the disease by its Open Targets name alone is not enough, because some of these names are
phrases that papers rarely use. Open Targets calls HIV "HIV infectious disease", but papers
write "HIV infection" or "human immunodeficiency virus". With the name alone, none of the top
ten candidates of the first HIV version had a paper, and raising the number of papers per gene
from 5 to 15 could not change that.

So the agent searches for the disease by several names at once, joined with `OR`:

1. **Its Open Targets name.**
2. **Its most used synonyms.** Open Targets lists the exact synonyms of each disease. The
   agent leaves out those that papers do not use: acronyms and index terms in capitals ("AD",
   "HIV INFECT"), inverted or qualified forms ("Infection, HIV", "... (disorder)", "[X]...",
   "... NOS") and acronym pairs ("AD - Alzheimer's disease"). It counts the papers for each
   remaining synonym (20 synonyms at most) and keeps the 6 found in the most papers. A synonym
   found in fewer than 20 papers is not used.
3. **Its MeSH heading.** MeSH is the vocabulary PubMed uses to index papers. The agent looks
   up the heading of each MeSH id that Open Targets gives for the disease (two at most).
   Searching for the heading (for HIV, "HIV Infections") also finds papers that are indexed
   under it but use none of the phrases above.

For HIV, the search becomes:

```text
"HIV infectious disease"[Title/Abstract]
OR "human immunodeficiency virus"[Title/Abstract]
OR "HIV infection"[Title/Abstract]
OR "HIV Infections"[Title/Abstract]
OR "Human immunodeficiency virus infection"[Title/Abstract]
OR "Human immunodeficiency virus disease"[Title/Abstract]
OR "HTLV-III Infection"[Title/Abstract]
OR "HIV Infections"[MeSH Terms]
```

Papers found in PubMed in December 2026:

| Disease (Open Targets name) | Name alone | Full search |
|---|---|---|
| HIV infectious disease | 15 | 398,894 |
| Alzheimer disease | 217,251 | 258,204 |
| Parkinson disease | 146,196 | 170,349 |

With the full search, 6 of those ten HIV candidates have papers. The literature gate needs 5.

**The same search everywhere.** The search is saved with each version in `pubmed_counts.json`:
`disease_query` holds the search and `disease_terms` the names and headings it uses. The
evidence papers, the Hypothesis and Critic agents and the targeted PubMed search all use it,
so every part of the app searches for the disease in the same way. Counts and evidence saved
for a gene are reused only if they were found with the same search. If Open Targets cannot be
reached, the disease is searched for by its name alone, as before. The code is in
`src/alzgraph/sources/pubmed.py`.

**Older versions.** Versions collected before the full search was added keep the name-only
search. To collect a disease again with the full search, ask the Pathways agent for more data
with **Re-fetch pathway data** on. The PubMed agent then runs again too. Asking only for more
papers per gene keeps the old counts.

## 4. The Orchestrator: is the data good enough?

Collecting data is not enough: the data must be good enough to rank on. After the four agents
finish, the **Orchestrator** runs four **data-sufficiency gates**:

| Gate | Question |
|---|---|
| Enough seeds | Are there enough known disease genes to start from? |
| PPI density | Are the seed genes connected enough in the interaction network? |
| Pathway coverage | Do enough genes belong to at least one pathway? |
| Literature coverage | Do enough genes have papers about them? |

If a gate fails, the Orchestrator (an LLM agent) decides which agent should fetch more data and
how. For example, it can ask STRING for more partners per seed, or lower the seed threshold. It
does this **once per run**, as an automatic fetch-more round. The new data becomes a new version
labelled "auto". The decision and its reason appear in the run's progress trace on the agent
pages, so you can always see why a new version appeared. When PubMed has fewer than 100 papers
about the disease itself, the literature gate suggests no agent, because more papers per gene
cannot help, and the Orchestrator keeps the data as it is.

## 5. One knowledge graph

The four agents' results are merged into one graph (sidebar group **EXPLORE → Knowledge graph**):

- **Nodes:** the disease, genes and pathways.
- **Edges:** disease–gene associations (Open Targets), protein–protein interactions (STRING)
  and gene–pathway membership (Reactome and KEGG).

Genes are coloured as seed genes (known), novel candidate genes or other genes. Search any gene
or pathway to see its neighbourhood, and click a node for its scores, pathways, shortest paths
to the seed genes, and papers.

![Knowledge graph page](docs/images/graph.png)

## 6. Discovering new pathways

This is the main problem: finding genes and pathways that are **near** the known disease genes
in the graph but **not yet linked** to the disease. You start it from the
landing page (pick a disease in the search) or with **Run a new discovery** in a disease's
sidebar. It is a short wizard: a new disease is first **collected** by the four agents (the
Collect step), then you set a **focus**, and then you **run** it and watch the agents work. When
the run ends, the report opens.

![Discover wizard](docs/images/discover.png)

**Step 1: rank candidates with graph algorithms.** Genes are scored by how close they are to the
seed genes:

- **Random walk with restart (RWR):** a random walker that keeps returning to the seed genes.
  Genes it visits often are close to the disease module. A degree-normalised variant reduces
  the advantage of highly connected "hub" genes.
- **Shortest paths:** how few interaction steps separate a gene from the seed genes.
- **Adamic-Adar link prediction:** how many neighbours a gene shares with the seed genes,
  weighting rare shared neighbours more.

Pathways are scored from the scores of their member genes.

- **Candidate genes** are genes that are not seeds and have a weak Open Targets score (below 0.3).
- **Candidate pathways** are marked *known* if they are already enriched in the seed genes
  (p < 0.05 with at least 2 seed members), and *new* otherwise.

**Step 2: focus and quality gates.** The user can focus the search with mechanism keywords
(for example "mitochondria"), choose the ranking method, exclude hub genes and set the number of
candidates. Two quality gates then check the candidate list:

- **Ranking sanity:** hubs must be only a small share of the list, and no known disease gene
  may leak in.
- **Evidence coverage:** at least half of the candidates must have literature to reason with.

If a gate fails, the Orchestrator chooses one action: accept, re-rank degree-normalised,
exclude hubs, fetch more literature, or answer with a caveat.

**Step 3: Hypothesis ⇄ Critic.** The **Hypothesis agent** writes a card for each top candidate
(at most 5). A card contains a mechanism chain, the graph evidence, claims from the literature,
and the remaining uncertainty. The **Critic agent** checks every claim against the papers it
cites. It accepts the card, asks for a revision or more evidence (up to 2 rounds), or drops it.
Only accepted cards are cited in the report.

<table>
<tr>
<td><img src="docs/images/report-candidates.png" alt="Candidate genes table in a report"></td>
<td><img src="docs/images/report-hypothesis.png" alt="A hypothesis card accepted by the Critic"></td>
</tr>
</table>

## 7. Does it work? Evaluation

We test the ranking with **hide-and-recover**:

1. Hide 20% of the known disease (seed) genes.
2. Rank the graph from the remaining seed genes.
3. Check whether the hidden genes, and the pathways enriched in them, come back near the top.
4. Repeat 20 times with different random splits.

- **Genes:** AUROC and recall@20 for the hidden genes, compared with a **degree** baseline
  (simply ranking the most connected genes first).
- **Pathways:** AUROC and precision@10 for the hidden disease–pathway links, compared with
  **enrichment** and **pathway size** baselines.

Results for Alzheimer's disease (version 2, with KEGG):

| Genes | AUROC | Recall@20 | | Pathways | AUROC | Precision@10 |
|---|---|---|---|---|---|---|
| degree (baseline) | 0.707 | 0.064 | | size (baseline) | 0.791 | 0.072 |
| RWR | 0.611 | 0.122 | | RWR mass | 0.786 | 0.044 |
| Adamic-Adar | 0.589 | 0.150 | | RWR sqrt | 0.756 | 0.072 |
| shortest paths | 0.550 | 0.108 | | enrichment (baseline) | 0.726 | 0.022 |
| RWR degree-normalised | 0.530 | 0.139 | | shortest paths mean | 0.612 | 0.000 |

**What this means.** The graph methods put about two to three times more hidden genes in their
top 20 than the degree baseline (recall@20). However, the baseline has a higher AUROC over the
whole ranking, which suggests a hub bias in the network. This is tracked in
[issue #6](../../issues/6). Every report contains this evaluation for its own disease and
version.

![Evaluation section of a report](docs/images/report-evaluation.png)

## 8. The report and the chat

**The report** (sidebar **Reports**, or the **Diseases studied** cards on the landing page) is written like a short
journal article, with these sections:

1. Abstract
2. Data
3. Knowledge graph
4. Evaluation
5. Candidate genes
6. Candidate pathways
7. Hypotheses
8. Limitations
9. References

Superscript citations and the reference list come **only from Critic-accepted cards**. Other
papers are labelled "retrieved literature (not reviewed by the Critic)". The report downloads as
**Markdown** or prints to a **PDF**.

![A discovery report](docs/images/report.png)

**Ask the agents** answers free-form questions about the genes, pathways and papers of a run.
The agents plan, query the knowledge graph and check every citation before answering.

![Ask the agents](docs/images/ask.png)

## 9. The web app at a glance

The app is organised around the disease. The landing page (`/`) is public: a disease search
and the **Diseases studied** cards. Picking a disease in the search opens its discovery; a card
opens its reports. Inside a disease, the sidebar shows:

| Part | Page | What it shows |
|---|---|---|
| Top | ← All diseases, disease name and id | Back to the landing page |
| | Data version | Picker for the disease's data versions |
| | Run a new discovery | Collect (only while collecting), Focus, then Run; the report opens |
| | Reports | Run overview stats and the list of discovery reports, each with the hide-and-recover evaluation and a table comparing the data versions |
| COLLECTED DATA | Open Targets | Disease–gene associations, with charts and a fetch-more panel |
| | STRING | Protein interactions around the seed genes |
| | Pathways (Reactome + KEGG) | Gene–pathway membership from both sources |
| | PubMed | Literature counts and evidence per gene |
| EXPLORE | Knowledge graph | The merged graph (Cytoscape.js), with a gene drawer |
| | Agent network | Live graph of the agents, the messages between them and, when the cluster is on, the compute resources |
| | Ask the agents | Free-form questions answered by the agents |
| Bottom | About & how to use | What AlzGraph is, how it meets the project requirements, and the how-to |

Status glyphs: ● done, ◐ running, ○ waiting, ✕ failed.

**Limits on the public demo.** The demo uses a separate OpenAI project with a hard budget
limit. On top of that:

- One job runs at a time; the others wait in a visible queue.
- 3 collection runs per UTC day (`APP_DAILY_RUNS`). The automatic fetch-more round uses its run's
  slot.
- 5 questions, discoveries or targeted searches per browser session (`APP_SESSION_LIMIT`).
- 20 questions, discoveries and targeted PubMed searches per UTC day, shared by all visitors
  (`APP_DAILY_LIMIT`).
- Each discovery is capped at 24 LLM calls, 20 tool calls and 5 cards. Each chat question is
  capped at 16 LLM calls and 20 tool calls.

The counters are kept in the run store, so a restart does not reset them.

## 10. Deliverables checklist (Project 3)

| Requirement | Where |
|---|---|
| Takes a disease name | Landing page disease search (any Open Targets disease); CLI `python -m alzgraph <disease>` |
| One agent per tool: disease–gene, protein interactions, pathways, literature | Sidebar group COLLECTED DATA, one page per agent; `src/alzgraph/sources/`, `src/alzgraph/pipeline/collect.py` |
| Orchestrated multi-agent system (LLM agents, LangGraph) | Orchestrator gates and fetch-more (`src/alzgraph/pipeline/`), Hypothesis and Critic agents (`src/alzgraph/agents/`, `src/alzgraph/discovery/`) |
| Merge the results into one graph | EXPLORE → Knowledge graph; `src/alzgraph/graph/build.py` |
| Rank candidates with shortest paths, random walks, link prediction | Run a new discovery (Focus, Run); `src/alzgraph/ranking/methods.py` |
| Explained report citing the evidence for each hypothesis | Reports (with evaluation); Markdown and PDF export; `src/alzgraph/discovery/report.py` |
| Hide known links and check they are found again | Evaluation section of every report; `src/alzgraph/ranking/evaluate.py` |
| Datasets: Open Targets, Reactome, KEGG, STRING, PubMed | All five, see [Where the data comes from](#2-where-the-data-comes-from) |
| Online platform reachable from a public URL | Hugging Face Space: https://daffakautsar-alzgraph.hf.space |
| Demo video: data → graph → analysis → results | To do; it follows the app from the landing page search to the report |
| Submission PDF (names, project, platform link, video link) | To do |

## 11. Run it yourself

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[api,dev]"
npm --prefix web install
cp .env.example .env          # then fill in the values
```

Commands use `.venv/Scripts/python` (on macOS/Linux use `.venv/bin/python`).

**Development.** The API runs on port 8000 (uvicorn, started by `python -m alzgraph.api`), and
Vite serves the frontend on http://localhost:5173 and proxies `/api` to the API:

```bash
PORT=8000 .venv/Scripts/python -m alzgraph.api
npm --prefix web run dev
```

**Production image.** This is the image the Hugging Face Space builds. It runs on
http://localhost:7860:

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
| `APP_SESSION_LIMIT` | `5` | Questions, discoveries and targeted PubMed searches per browser session. |
| `APP_DAILY_LIMIT` | `20` | Questions, discoveries and targeted PubMed searches per UTC day, for the whole app. |
| `APP_DAILY_RUNS` | `3` | Collection runs (new disease or fetch-more) per UTC day. |

### Optional: hybrid cloud + laptop cluster

With `ALZGRAPH_CLUSTER=cloud`, collections can run on the team's laptops while their owners
are asleep, joined to the Space by Tailscale, and the agents can use a free OpenAI-compatible
LLM gateway (Claude Code, Gemini CLI or a free Gemini key). It is off by default and the
public demo does not use it. See [docs/cluster.md](docs/cluster.md),
[deploy/hf-space-cluster/](deploy/hf-space-cluster/README.md) and
[deploy/node/](deploy/node/README.md).

### Command line (still supported)

```bash
.venv/Scripts/python -m alzgraph alzheimer --auto      # collect, rank and write reports/ (15-25 min)
.venv/Scripts/python -m alzgraph.snapshot export --disease-id MONDO_0004975 --out dist
.venv/Scripts/python -m alzgraph.agents ask "Which candidate genes relate to neuroinflammation?" \
    --snapshot dist/snapshot-MONDO_0004975-2026-12-02.zip --trace
```

- The first command caches raw data under `data/cache/` and writes the report, `graph.png` and
  `graph.html` to `reports/`. Flags: `--disease-id`, `--refresh`, `--skip-llm`, `--no-open`.
- The last command answers a question from a snapshot and prints one trace line per step.
- The snapshot can also be downloaded from the release `data-alzheimer-2026-12-02`.

### Tests

```bash
.venv/Scripts/python -m pytest -m "not regression and not network and not llm"   # offline suite
npm --prefix web run typecheck
npm --prefix web run test -- --run
npm --prefix web run build
```

`-m llm` runs the real-LLM tests (costs money) and `-m network` calls the live APIs. Any
explicit `-m` replaces the default filter, so add `and not llm` unless you mean to pay.

## 12. Tech stack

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
| Faisal Firdaus | |
| Muhammad Heru Redyanto | |
| Salahuddin Yusuf Zhafran Fajr | |

## Disclaimer

These are in-silico hypotheses from a knowledge graph, not clinical findings. This is an
academic project: the pathways it proposes are **computational hypotheses**, not validated
findings, and must not be used for medical decisions.
