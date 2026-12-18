"""Benchmark: should the main orchestrator's brain be fixed rules, or an LLM (Claude via
Claude Code, Gemini via the Gemini CLI / free key)?

Every policy runs on the same simulated days (same seeds: same devices, owners, job
arrivals and run times) through the real orchestrator code:

- `cloud-only`: baseline, the Hugging Face Space alone (no laptops).
- `rules-naive`: rules that ignore how long a sleep window still lasts.
- `rules`: the default rule-based load balancer.
- `llm-sim`: an LLM brain whose behaviour is SIMULATED (see `SimulatedLLM`): it is a
  stand-in until the real run, not evidence about Claude or Gemini.
- `llm`: the real LLM brain through the free gateway (`--llm gateway`), when available.

    python -m alzgraph.cluster bench --seeds 5 --days 3
    python -m alzgraph.cluster bench --llm gateway --seeds 1 --days 0.25   # real LLM
"""
from __future__ import annotations

import json
import logging
import math
import random
import statistics
from dataclasses import asdict, dataclass, replace

from .policy import CloudOnlyPolicy, LLMPolicy, PlacementDecision, RulePolicy
from .sim import DEFAULT_DEVICES, DeviceSpec, Result, Workload, simulate

logging.getLogger("alzgraph.cluster.policy").setLevel(logging.ERROR)


def scenario(name: str) -> list[DeviceSpec]:
    """`calm`: owners sleep through most nights. `restless`: they wake 5x as often and
    laptops drop off the network twice as often (more preemptions)."""
    if name == "calm":
        return DEFAULT_DEVICES
    if name == "restless":
        return [replace(d, wake_per_hour=d.wake_per_hour * 5,
                        drop_per_hour=d.drop_per_hour * 2) for d in DEFAULT_DEVICES]
    raise ValueError(f"unknown scenario {name!r}")


@dataclass
class SimulatedLLM:
    """A stand-in for an LLM brain, with ASSUMED behaviour (tune or replace with real
    runs): it picks the fastest usable resource and keeps a smaller safety margin than
    the rules; it sometimes ignores the sleep-window length (`p_ignore_window`), sometimes
    answers with an invalid placement (`p_invalid`), sometimes fails (`p_fail`: timeout,
    usage limit), and each call takes a lognormal `latency_median_s` (Claude Code / Gemini
    CLI start-up plus generation)."""
    seed: int = 0
    p_ignore_window: float = 0.10
    p_invalid: float = 0.03
    p_fail: float = 0.02
    margin: float = 1.1
    latency_median_s: float = 8.0
    latency_sigma: float = 0.5
    simulated_latency_s: float | None = None

    def __post_init__(self):
        self.rng = random.Random(self.seed)

    def structured(self, role, system, user, schema):
        self.simulated_latency_s = self.latency_median_s * self.rng.lognormvariate(
            0, self.latency_sigma)
        if self.rng.random() < self.p_fail:
            raise TimeoutError("simulated LLM call failure")
        state = json.loads(user)
        free = {r["resource_id"]: r["free_slots"] for r in state["resources"]}
        res = {r["resource_id"]: r for r in state["resources"]}
        out = []
        for j in state["queued_jobs"]:
            ok = []
            for r in res.values():
                if free[r["resource_id"]] <= 0 or j["kind"] not in r["labels"] \
                        or not r["available"]:
                    continue
                wl = r["window_left_s"]
                ignore = self.rng.random() < self.p_ignore_window
                if r["kind"] == "physical" and wl is not None and not ignore \
                        and wl < j["est_s"] / r["speed"] * self.margin:
                    continue
                ok.append(r)
            if not ok:
                continue
            pick = max(ok, key=lambda r: (r["speed"], self.rng.random()))
            free[pick["resource_id"]] -= 1
            out.append({"job_id": j["job_id"], "resource_id": pick["resource_id"]})
        if self.rng.random() < self.p_invalid:
            out.append({"job_id": "job-that-does-not-exist", "resource_id": "laptop-z"})
        return PlacementDecision.model_validate({"assignments": out,
                                                 "reason": "fastest usable resource"})


FIELDS = ["completed", "turnaround_mean_min", "turnaround_p95_min", "wait_mean_min",
          "rank_turnaround_mean_min", "preemptions", "wasted_min", "physical_share",
          "cloud_busy_share", "policy_calls", "invalid", "fallbacks", "decision_latency_s"]
LABELS = {"completed": "jobs done", "turnaround_mean_min": "turnaround mean (min)",
          "turnaround_p95_min": "turnaround p95 (min)", "wait_mean_min": "wait mean (min)",
          "rank_turnaround_mean_min": "ranking jobs turnaround (min)",
          "preemptions": "jobs stopped on a device", "wasted_min": "work lost (min)",
          "physical_share": "work done on laptops", "cloud_busy_share": "cloud worker busy",
          "policy_calls": "brain calls", "invalid": "invalid placements",
          "fallbacks": "fallbacks to rules", "decision_latency_s": "decision latency (s)"}


def policies(llm_mode: str, seed: int):
    out = [CloudOnlyPolicy(), RulePolicy(window_aware=False, name="rules-naive"), RulePolicy()]
    if llm_mode in ("sim", "both"):
        out.append(LLMPolicy(SimulatedLLM(seed=seed), name="llm-sim"))
    if llm_mode in ("gateway", "both"):
        from alzgraph.agents.llm import llm_from_env
        llm = llm_from_env()
        if llm is None:
            raise SystemExit("--llm gateway needs LLM_BASE_URL (the gateway), LLM_API_KEY "
                             "(its token) and LLM_MODEL (auto, claude or gemini)")
        out.append(LLMPolicy(llm, name=f"llm ({llm.model})", min_interval_s=60.0))
    return out


def run(seeds: int = 5, days: float = 3.0, llm_mode: str = "sim",
        scenario_name: str = "calm") -> dict[str, list[Result]]:
    results: dict[str, list[Result]] = {}
    devices = scenario(scenario_name)
    for seed in range(seeds):
        for p in policies(llm_mode, seed):
            r = simulate(p, seed=seed, devices=devices, workload=Workload(days=days))
            results.setdefault(r.policy, []).append(r)
    return results


def _fmt(field: str, xs: list[float]) -> str:
    xs = [x for x in xs if not (isinstance(x, float) and math.isnan(x))]
    if not xs:
        return "n/a"
    m = statistics.fmean(xs)
    sd = statistics.stdev(xs) if len(xs) > 1 else 0.0
    if field in ("physical_share", "cloud_busy_share"):
        return f"{100 * m:.0f}% ± {100 * sd:.0f}"
    if field in ("completed", "preemptions", "policy_calls", "invalid", "fallbacks"):
        return f"{m:.1f} ± {sd:.1f}"
    return f"{m:.1f} ± {sd:.1f}"


def report(results: dict[str, list[Result]], seeds: int, days: float,
           scenario_name: str = "calm") -> str:
    names = list(results)
    lines = [f"Scenario `{scenario_name}`: simulated {days:g} day(s) × {seeds} seed(s); "
             f"mean ± sd over seeds.", "",
             "| metric | " + " | ".join(names) + " |",
             "|---|" + "---|" * len(names)]
    for f in FIELDS:
        lines.append(f"| {LABELS[f]} | " + " | ".join(
            _fmt(f, [getattr(r, f) for r in results[n]]) for n in names) + " |")
    return "\n".join(lines)


def to_json(results: dict[str, list[Result]]) -> str:
    return json.dumps({k: [asdict(r) for r in v] for k, v in results.items()}, indent=1)
