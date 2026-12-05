---
title: AlzGraph
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# AlzGraph web platform

A multi-agent research platform over disease knowledge graphs (Open Targets, STRING,
Reactome + KEGG, PubMed). Results are in-silico hypotheses, not medical advice.

This file is the README of the Hugging Face Space. The front matter above tells Hugging Face
to build the repository's `Dockerfile` and route traffic to port 7860.

## How the Space works

- On start, the app pulls the private dataset `ALZGRAPH_HF_DATASET` into its data root. If the
  pull fails it logs the error and starts with whatever is local.
- If the Alzheimer run is missing, it downloads the pinned release snapshot and findings,
  checks their SHA-256 and seeds version 1.
- Every write (run versions, discoveries, counters) is queued and pushed to the dataset as one
  commit every 10 seconds at most, and once more on shutdown. Push errors are logged and
  retried; they never fail a request.
- The dataset is created **private**. It holds KEGG data, which must never be made public.
  If the dataset exists but is not private, the app refuses to push to it and logs an error.
- Create the dataset as **private before the first start**. If the startup pull fails, the app
  reseeds locally and its later pushes can overwrite the remote copies of those files.

## Secrets

Add these under the Space's **Settings → Variables and secrets** (as secrets):

| Name | Purpose |
|---|---|
| `LLM_API_KEY` | OpenAI-compatible API key. Without it, chat and discovery show "not configured". |
| `LLM_MODEL` | Model name, e.g. `gpt-4.1-mini`. |
| `HF_TOKEN` | Write token for the dataset below. |
| `ALZGRAPH_HF_DATASET` | Dataset repo id that stores runs, e.g. `<org>/alzgraph-data` (private). |
| `NCBI_API_KEY` | NCBI E-utilities key for PubMed collection. |
| `NCBI_EMAIL` | Contact e-mail NCBI asks for. |
| `APP_SESSION_LIMIT` | Optional. Questions, discoveries and targeted PubMed searches per browser session (default 5). |
| `APP_DAILY_LIMIT` | Optional. Questions, discoveries and targeted PubMed searches per UTC day, shared (default 20). |
| `APP_DAILY_RUNS` | Optional. Collection runs per UTC day (default 3). |

Without `HF_TOKEN` or `ALZGRAPH_HF_DATASET` the app runs with a local store only, which a
Space loses on every restart.

## Push to the Space

The owner creates the Space (SDK: Docker) and the private dataset, and adds the secrets.
Hugging Face reads the front matter from the root `README.md`, so the pushed tree must use
this file as its README. Do that on a local copy of the branch so the GitHub README stays as it
is:

```bash
git remote add space https://huggingface.co/spaces/<org>/<space>
git switch -c space-deploy feat/web-platform
cp deploy/hf-space/README.md README.md
git commit -am "chore(app): use the Space README"
git push space space-deploy:main --force
git switch feat/web-platform && git branch -D space-deploy
```

`git push space feat/web-platform:main` works directly once the branch's root README is this
file.

After the build finishes, open each page: the Alzheimer run, the four agent pages, the
knowledge graph, reports & evaluation and Ask the agents.
