---
title: AlzGraph Cluster
colorFrom: blue
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# AlzGraph with the hybrid cloud + laptop cluster

The AlzGraph web app with the cluster turned on (`ALZGRAPH_CLUSTER=cloud`). This Space:

1. joins your Tailscale network in **userspace-networking mode** (a Space has no root and
   no TUN device, so this is the only mode that works there);
2. runs **the orchestrator** (127.0.0.1:8700), the one that decides where each collection
   runs: on this Space, or on a laptop whose owner is asleep. It is reachable from your
   tailnet only, never from the public internet;
3. runs **the free LLM gateway** (127.0.0.1:8800) that the agents use instead of a paid
   API: Claude Code on your subscription and/or the Gemini CLI / a free Gemini key.

Everything is free: the Space (CPU basic), Tailscale's Personal plan, the Gemini free
tier. Claude Code uses the Claude Pro/Max plan you already have; no API is billed.

Full guide: `docs/cluster.md` in the GitHub repository.

## Secrets (Settings → Variables and secrets)

| Name | Purpose |
|---|---|
| `TS_AUTHKEY` | Tailscale auth key: **reusable + ephemeral**, tagged `tag:alzgraph-cloud` (admin console → Settings → Keys). |
| `CLUSTER_TOKEN` | Long random string; every laptop's node agent sends it. `python -c "import secrets; print(secrets.token_hex(32))"` |
| `CLAUDE_CODE_OAUTH_TOKEN` | Optional. From `claude setup-token` on your own computer (your Claude subscription). |
| `GEMINI_API_KEY` | Optional. A **free** AI Studio key (from a Google Cloud project with no billing). |
| `CLUSTER_POLICY` | Optional: `rules` (default) or `llm`. See the benchmark in docs/cluster.md before choosing `llm`. |
| `GATEWAY_UPSTREAMS` | Optional: other gateways on your tailnet, e.g. `http://my-laptop:8800/v1`. |
| plus the usual app secrets | `HF_TOKEN`, `ALZGRAPH_HF_DATASET`, `NCBI_API_KEY`, `NCBI_EMAIL`, ... (see deploy/hf-space/README.md) |

**Claude subscription terms.** A personal Claude plan is for your own use. If this Space
is public and its chat/discovery features are open to visitors, do not give it
`CLAUDE_CODE_OAUTH_TOKEN`: use only the Gemini backends there, and keep Claude Code for a
private Space or for gateways on your own laptops that only your runs use.

## Push to the Space

As for the main Space (deploy/hf-space/README.md), but the pushed tree must have this
README as its root `README.md` and this Dockerfile as its root `Dockerfile`:

```bash
git switch -c cluster-space-deploy
cp deploy/hf-space-cluster/README.md README.md
cp deploy/hf-space-cluster/Dockerfile Dockerfile
git commit -am "chore(cluster): Space files"
git push cluster-space cluster-space-deploy:main --force
git switch - && git branch -D cluster-space-deploy
```
