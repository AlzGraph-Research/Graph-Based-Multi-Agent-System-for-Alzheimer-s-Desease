# Hybrid cloud + laptop cluster for AlzGraph

This document describes how AlzGraph can run its heavy work on a mix of a cloud machine
(the Hugging Face Space) and the team's own laptops, joined by Tailscale. It also
describes how the agents can reach Claude and Gemini for free, and which "brain" the
orchestrator should use, with a benchmark.

Code: `src/alzgraph/cluster/`. Deployment: `deploy/hf-space-cluster/` (the Space) and
`deploy/node/` (the laptops). Tests: `tests/cluster/`.

## 1. What AlzGraph does, and where its work goes

AlzGraph looks for new biological pathways for a disease. Four data agents (Open
Targets, STRING, Pathways = Reactome + KEGG, PubMed) collect public data. An LLM
Orchestrator checks the data with four sufficiency gates and may trigger one automatic
fetch-more round. The data becomes one NetworkX knowledge graph. Graph methods (random
walk with restart, shortest paths, Adamic-Adar) rank candidate genes and pathways, and a
hide-and-recover evaluation scores the methods. A Hypothesis agent and a Critic agent
then write the cited report, and the chat answers questions over it.

The work is of two kinds:

| Work | Where it ran | Cost profile |
|---|---|---|
| **Collection** (`pipeline/collect.py`: 4 agents, graph build, ranking, evaluation, snapshot) | one worker process on the Space, **one run at a time**, 5–25 min | CPU for the graph steps, plus many public-API calls; the free Space has 2 shared vCPUs |
| **LLM calls** (Orchestrator gates, Hypothesis, Critic, chat) | an OpenAI-compatible API (`agents/llm.py`) | short structured-output calls, paid per token |

So the cluster does two things. It moves collections to faster machines when they are
idle (the load balancer), and it gives the LLM calls a free backend (the gateway).

## 2. Architecture

```
                         your tailnet (Tailscale, WireGuard)
 ┌──────────────────────────────────────────────────────────────────────────────┐
 │  Hugging Face Space (Tailscale userspace networking, inbound only)           │
 │  ┌────────────────────┐   ┌──────────────────────────┐   ┌────────────────┐  │
 │  │ AlzGraph web app   │──▶│ ORCHESTRATOR (the one)   │   │ free LLM       │  │
 │  │ collection queue   │   │ rules / LLM brain        │   │ gateway        │  │
 │  │ :7860 (public)     │◀──│ 127.0.0.1:8700 (tailnet) │   │ 127.0.0.1:8800 │  │
 │  └────────────────────┘   │ cloud worker slot        │   │ Claude Code,   │  │
 │                           └──────────▲───────────────┘   │ Gemini CLI/key │  │
 │                                      │                   └────────────────┘  │
 └──────────────────────────────────────┼───────────────────────────────────────┘
          heartbeat every 5 s (pull):   │  state, progress, results ▲ placements
       ┌────────────────┬───────────────┴───┬──────────────────┐
  ┌────┴─────┐     ┌────┴─────┐        ┌────┴─────┐       ┌────┴─────┐
  │ laptop A │     │ laptop B │        │ lab PC   │       │ laptop C │   node agents
  │ asleep ✓ │     │ in use ✗ │        │ asleep ✓ │       │ offline  │
  └──────────┘     └──────────┘        └──────────┘       └──────────┘
```

- **One orchestrator, in the cloud** (`cloud.py`). It sees every resource and makes every
  placement: the Space's own worker slot, each laptop, and optionally other always-on
  workers on the tailnet (e.g. a second free Space).
- **A node agent on every laptop** (`node.py`). It talks straight to the orchestrator.
  There is no second orchestrator on the physical side.
- **Pull-only communication.** Node agents call the orchestrator; the orchestrator never
  opens a connection into the tailnet. That is exactly what a Space allows: it has no
  root and no TUN device, so Tailscale runs in userspace-networking mode, where inbound
  tailnet connections are forwarded to 127.0.0.1.
- **Security.** The orchestrator and the gateway listen on 127.0.0.1, so they are
  reachable only through the tailnet. Every call also carries the shared
  `CLUSTER_TOKEN`. The public `/api/cluster` view used by the web UI shows device names
  and states, never addresses or payloads.

### A collection's life

1. The web app's collection queue (`api/worker.py`) hands the version to the cluster
   executor (`executor.py`). The executor packs a **payload**: the queued version's meta
   plus, for a fetch-more, the parent version's files (`bundle.py`).
2. The orchestrator places the job. On the Space's slot, it runs the original local
   process path. On a laptop, the job is delivered in the laptop's next heartbeat.
3. The laptop unpacks the payload into a scratch store and runs the real
   `collect_version` in a child process. Every 2 s it relays new events and meta changes;
   the executor writes them into the store, so the web app's live progress view works
   unchanged. The `finished` event is held back until the result is in.
4. At the end the laptop uploads the **result**: the version's files, plus any automatic
   follow-up version the Orchestrator created. The executor imports them, meta last.
5. **Preemption.** If the owner comes back or the window ends, the laptop stops the job
   at once and reports it. A laptop that stops sending heartbeats for 45 s, or forgets a
   job (after a reboot), loses the job too. Relayed follow-up versions are removed, a
   note is added to the run ("Stopped on laptop-1: owner is back. Placing it again."),
   and the job is placed again, at most 4 attempts.

## 3. "Only while the user is asleep"

`idle.py` decides when a laptop may be lent. Both conditions must hold:

1. **Sleep window.** Local time is inside one of the device's windows, e.g.
   `23:30-07:00; sat-sun 13:00-15:00`. Days are the days a window starts on, and
   windows over midnight work.
2. **Really idle.** No keyboard or mouse input for 10 minutes. The idle time comes from
   the OS: `xprintidle` (X11), GNOME Mutter (Wayland), `loginctl`, `ioreg` (macOS) or
   `GetLastInputInfo` (Windows). The laptop must also not be busy with something else
   (load average).

While a job runs, any input in the last 60 s means the owner is back, and the job stops
immediately. Jobs run at the lowest CPU and IO priority. The orchestrator also gets
`window_left_s` from each laptop and **does not start a job the window cannot hold**.
The rules require 1.3× the expected run time on that device.

## 4. The orchestrator's brain: rules or an LLM?

Two policies implement the same interface (`policy.py`):

- **`rules`**: an earliest-expected-finish load balancer. Jobs go in priority order
  (interactive ranking first), then oldest first. Each job goes to the usable resource
  with the smallest expected run time (estimate / speed, plus a load penalty), with a
  small preference for the free laptops. A laptop is used only if its window is long
  enough.
- **`llm`**: Claude or Gemini (through the free gateway) gets the queue and the
  resources as JSON and returns placements. Every answer is checked: unknown ids,
  overfilled slots and window violations are dropped and counted, and a failed call
  falls back to the rules. The LLM is asked at most every 15 s.

### Benchmark

`bench.py` runs every policy through the **real orchestrator code** on the **same
simulated days**: same seeds, so the same devices, owners, job arrivals and run times
(`sim.py`).

The simulation has:

- **Devices:** the Space (always on) plus four devices with different speeds and sleep
  windows.
- **Owners:** they sometimes wake up at night. One laptop sometimes drops off the
  network.
- **Jobs:** about 1.5 collections and 4 ranking jobs an hour during the day, fewer at
  night.

Two scenarios:

- **`calm`**: owners mostly sleep through the night.
- **`restless`**: owners wake 5× as often, and laptops drop off the network 2× as often.

It compares four policies:

- **cloud-only**: the Space alone.
- **rules-naive**: the rules without the window check.
- **rules**: the default rule-based load balancer.
- **llm-sim**: a **simulated** LLM brain (`SimulatedLLM`).

The simulated LLM's behaviour is an **assumption**, not a measurement:

- it picks the fastest machine, with a slightly smaller safety margin than the rules;
- 10% of the time it ignores the window length;
- 3% of its answers contain an invalid placement;
- 2% of its calls fail;
- each call takes about 8–9 s, the start-up and generation time of a CLI call.

Run the real LLM once you have the gateway (§5):

```bash
LLM_BASE_URL=http://127.0.0.1:8800/v1 LLM_API_KEY=$GATEWAY_TOKEN LLM_MODEL=auto \
  python -m alzgraph.cluster bench --llm gateway --seeds 1 --days 0.25
```

That call uses the real model at most once a minute, a few hundred calls for 6 simulated
hours, so expect it to use part of your Claude or Gemini daily allowance.

**Calm**: 3 simulated days × 5 seeds, mean ± sd:

| metric | cloud-only | rules-naive | rules | llm-sim |
|---|---|---|---|---|
| turnaround mean (min) | 39.3 ± 7.2 | 27.1 ± 3.7 | **26.8 ± 3.5** | 27.6 ± 3.5 |
| turnaround p95 (min) | 165.0 ± 44.2 | 115.6 ± 29.4 | **114.9 ± 29.0** | 119.5 ± 26.7 |
| ranking jobs turnaround (min) | 17.4 ± 1.8 | 14.1 ± 1.2 | **13.8 ± 1.3** | 14.3 ± 1.1 |
| jobs stopped on a device | 0 | 1.6 ± 0.9 | 1.0 ± 1.0 | 1.2 ± 1.1 |
| work lost (min) | 0 | 13.9 ± 5.5 | 8.0 ± 12.7 | 9.8 ± 11.8 |
| work done on laptops | 0% | 33% | 33% | 33% |
| cloud worker busy | 65% | 44% | 44% | 44% |
| brain calls / 3 days | 0 | 0 | 0 | 281 ± 8 |
| invalid placements | 0 | 0 | 0 | 12.6 ± 4.0 |
| decision latency (s) | 0 | 0 | 0 | 9.1 |

**Restless**:

| metric | cloud-only | rules-naive | rules | llm-sim |
|---|---|---|---|---|
| turnaround mean (min) | 39.3 ± 7.2 | 29.3 ± 2.4 | 29.3 ± 2.9 | 29.9 ± 3.4 |
| turnaround p95 (min) | 165.0 ± 44.2 | 129.8 ± 19.3 | **126.1 ± 19.1** | 128.5 ± 19.9 |
| jobs stopped on a device | 0 | 5.0 ± 3.4 | **4.4 ± 2.6** | 5.2 ± 1.9 |
| work lost (min) | 0 | 30.1 ± 26.4 | **25.0 ± 21.7** | 29.6 ± 18.7 |
| work done on laptops | 0% | 29% | 29% | 29% |

Full tables: `docs/cluster-bench/`. Reproduce:

```bash
python -m alzgraph.cluster bench --seeds 5 --days 3 --scenario calm
python -m alzgraph.cluster bench --seeds 5 --days 3 --scenario restless
```

### Findings

1. **Lending sleeping laptops is the big win**, whatever the brain:
   - mean turnaround drops by about 30% (39 → 27 min);
   - p95 drops from 165 to 115 min;
   - the Space's worker is busy 44% of the time instead of 65%;
   - laptops do about a third of the work.
2. **Window awareness matters when owners are restless.** Checking the remaining window
   cut the work lost to preemption by about 15–40% (30 → 25 min restless, 14 → 8 min
   calm). The spread is large, so this is a trend, not a precise number.
3. **An LLM brain does not beat the rules here, and it costs a lot more:**
   - its quality was at best equal;
   - every decision waits about 9 s for a CLI call;
   - it makes about 280 calls in 3 days, which spends a Claude subscription's usage
     limits or a free Gemini daily quota;
   - it produces invalid placements that must be filtered out.

   Placement here is a small, fully specified optimization (who is free, how fast, how
   long the window lasts). A few lines of rules solve it exactly; an LLM adds latency and
   variance and nothing it could exploit. The result for a real Claude or Gemini still
   needs the real run above. The simulated LLM tells you what the harness measures, not
   how a real model behaves.

**Recommendation:**

- **Host the orchestrator on the Hugging Face Space, with the rules** (`CLUSTER_POLICY=rules`,
  the default).
- **Keep the free LLM capacity for the research agents** (gates, hypotheses, critic,
  chat), where language understanding is the point.
- `CLUSTER_POLICY=llm` exists for experiments. It always falls back to the rules, so it
  cannot stall the cluster.

## 5. Free LLM access: the gateway

`gateway.py` is a small OpenAI-compatible server, the "makeshift API". The app's
existing `OpenAILLM` uses it unchanged:

```bash
LLM_BASE_URL=http://127.0.0.1:8800/v1  LLM_API_KEY=$GATEWAY_TOKEN  LLM_MODEL=auto  LLM_TIMEOUT_S=240
```

Its backends, all free:

| Backend | How | Sign-in |
|---|---|---|
| `claude-code` | `claude -p --output-format json --json-schema … --tools ""` (Claude Code headless mode; no tools, no session saved, no MCP) | your Claude Pro/Max plan: `claude` login, or `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN` are removed from its environment, so it can never bill the API. |
| `gemini-cli` | `gemini -p - --output-format json` (the official Gemini CLI) | free with a personal Google login. Vertex AI settings are removed from its environment. |
| `gemini-api` | Gemini API with JSON-schema output | a **free** AI Studio key (`GEMINI_API_KEY`, from a project without billing) |
| `upstream` | another gateway on the tailnet (`GATEWAY_UPSTREAMS`) | e.g. a laptop where Claude Code is signed in |

The gateway sends each request to the backend with the fewest requests in flight. It
retries invalid JSON once, then fails over to the next backend. A backend that hits a
usage limit cools down for 10 minutes. You can set daily caps:
`CLAUDE_CODE_DAILY_CAP`, `GEMINI_CLI_DAILY_CAP`, `GEMINI_API_DAILY_CAP`.
`LLM_MODEL=claude` or `gemini` pins one family. Check its state with
`curl http://127.0.0.1:8800/health`.

**Why not drive the Gemini website with a browser?** Automating gemini.google.com breaks
Google's terms of service and breaks whenever the page changes. The Gemini CLI and the
free AI Studio key are the free, supported routes to the same models.

**Rules to respect:**

- **Claude subscription.** A personal Claude plan is for your own use. Do not let a
  *public* demo serve visitors through your Claude Code login. Give the public Space only
  the Gemini backends, and use Claude Code for your own research runs: a private Space,
  or a gateway on your laptop.
- **Gemini free tier.** Google may use prompts sent on the free tier to improve its
  products. AlzGraph's prompts hold public database facts, never patient data.

## 6. Setting it up

Everything below is free:

- **Hugging Face:** CPU-basic Space.
- **Tailscale:** Personal plan, up to 3 users and 100 devices.
- **Gemini:** free tier.
- **Claude:** your existing plan.

1. **Tailnet.** Create one (or use yours). Add the tag and access rules in the admin
   console (Access controls):

   ```jsonc
   {
     "tagOwners": {"tag:alzgraph-cloud": ["autogroup:admin"]},
     "grants": [
       // laptops reach the orchestrator (8700) and the gateway (8800) on the Space
       {"src": ["autogroup:member"], "dst": ["tag:alzgraph-cloud"], "ip": ["tcp:8700", "tcp:8800"]},
       // the Space may reach gateways on laptops (only if you use GATEWAY_UPSTREAMS)
       {"src": ["tag:alzgraph-cloud"], "dst": ["autogroup:member"], "ip": ["tcp:8800"]}
     ]
   }
   ```

   Create an auth key: reusable, ephemeral, tagged `tag:alzgraph-cloud`.
2. **The Space.** Create a Docker Space and push `deploy/hf-space-cluster/` to it (its
   README has the steps). Add the secrets: `TS_AUTHKEY`, `CLUSTER_TOKEN`, plus
   `GEMINI_API_KEY` and/or `CLAUDE_CODE_OAUTH_TOKEN`. The Space joins the tailnet as
   `alzgraph-cloud`.
3. **Each laptop.** Follow `deploy/node/README.md`: Tailscale, `pip install
   "alzgraph[cluster]"`, set your sleep window, run the node agent at log-on.
4. **Watch it.** The web UI's agent graph (`/agents`) shows the agents and the cluster
   live. The JSON is at `/api/cluster`.

## 7. Limits and open points

- **Still one collection at a time.** The app's collection queue stays serial (the
  public demo allows 3 runs a day). The cluster decides *where* each run executes, a
  faster sleeping laptop or the Space, and the orchestrator itself runs jobs in
  parallel. Several lanes in the queue is a follow-up.
- **Collections are partly network-bound.** A faster laptop speeds up the graph,
  ranking and evaluation steps, not the public APIs' response times. The speed figure
  comes from a ranking-like workload, measured the same way on the Space and on each
  laptop.
- **Not yet run on real infrastructure.** No real Space, tailnet or laptop has been
  tried. The Space image and the Tailscale userspace inbound forwarding are written
  from the documentation and were not built here, and the Claude Code / Gemini CLI
  output formats are parsed defensively. Try one laptop and one collection first.
- **The LLM-brain numbers are simulated** until you run `bench --llm gateway` (§4).
- **KEGG data** in a parent version travels to your own laptops inside your private
  tailnet and is deleted after the job. It is never published.
