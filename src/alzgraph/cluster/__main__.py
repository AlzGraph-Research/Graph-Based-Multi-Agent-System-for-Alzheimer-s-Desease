"""Command line for the cluster pieces.

    python -m alzgraph.cluster node      # on every laptop: the node agent
    python -m alzgraph.cluster gateway   # the free LLM gateway (Claude Code / Gemini)
    python -m alzgraph.cluster bench     # rules vs LLM brain benchmark
    python -m alzgraph.cluster speed     # this device's speed vs the reference machine

The orchestrator itself runs inside the web app (`ALZGRAPH_CLUSTER=cloud`, see
docs/cluster.md); `python -m alzgraph.cluster orchestrator` runs it alone for testing.
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
from pathlib import Path


def _node(a) -> None:
    from .idle import IdlePolicy, SleepSchedule
    from .node import NodeAgent, estimate_speed
    from .transport import HttpCloud, token_from_env
    if not a.orchestrator:
        sys.exit("give --orchestrator (or CLUSTER_ORCHESTRATOR), e.g. "
                 "http://alzgraph-cloud:8700")
    policy = IdlePolicy(SleepSchedule.parse(a.sleep, a.tz), min_idle_s=a.min_idle * 60,
                        return_idle_s=a.return_idle, headless_is_idle=not a.need_input_reader)
    speed = estimate_speed() if a.speed == "auto" else float(a.speed)
    agent = NodeAgent(a.id, HttpCloud(a.orchestrator, token_from_env()), policy,
                      slots=a.slots, speed=speed, labels=tuple(a.labels.split(",")),
                      workdir=Path(a.workdir) if a.workdir else None)
    print(f"node {a.id}: speed {speed}, sleep window '{a.sleep}', idle >= {a.min_idle} min; "
          f"now: {policy.check().reason}", flush=True)
    try:
        agent.run(a.every)
    except KeyboardInterrupt:
        agent.stop()


def _gateway(a) -> None:
    import uvicorn

    from .gateway import build_app, pool_from_env
    pool = pool_from_env()
    if not pool.backends:
        sys.exit("no free LLM backend found: install and sign in to Claude Code (`claude`) "
                 "or the Gemini CLI (`gemini`), or set a free GEMINI_API_KEY")
    print("backends:", ", ".join(b.name for b in pool.backends), flush=True)
    uvicorn.run(build_app(pool, os.environ.get("GATEWAY_TOKEN")), host=a.host, port=a.port)


def _orchestrator(a) -> None:
    import uvicorn

    from .cloud import CloudOrchestrator
    from .transport import cloud_app, token_from_env
    orch = CloudOrchestrator(blob_dir=Path(a.blob_dir))
    orch.start()
    uvicorn.run(cloud_app(orch, token_from_env()), host=a.host, port=a.port)


def _bench(a) -> None:
    from . import bench
    results = bench.run(a.seeds, a.days, a.llm, a.scenario)
    text = bench.report(results, a.seeds, a.days, a.scenario)
    print(text)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
        Path(a.out).with_suffix(".json").write_text(bench.to_json(results), encoding="utf-8")


def _speed(a) -> None:
    from .node import estimate_speed
    print(estimate_speed())


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="python -m alzgraph.cluster")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("node", help="run the node agent on this device")
    n.add_argument("--orchestrator", default=os.environ.get("CLUSTER_ORCHESTRATOR"))
    n.add_argument("--id", default=os.environ.get("CLUSTER_NODE_ID") or socket.gethostname())
    n.add_argument("--sleep", default=os.environ.get("CLUSTER_SLEEP", "23:00-07:00"),
                   help="sleep windows, ';'-separated, e.g. '23:00-07:00; sat-sun 13:00-15:00'")
    n.add_argument("--tz", default=os.environ.get("CLUSTER_TZ"))
    n.add_argument("--min-idle", type=float, default=10, help="minutes without input")
    n.add_argument("--return-idle", type=float, default=60,
                   help="seconds: input more recent than this while lending = owner is back")
    n.add_argument("--need-input-reader", action="store_true",
                   help="never lend when the input idle time cannot be read")
    n.add_argument("--slots", type=int, default=1)
    n.add_argument("--speed", default="auto")
    n.add_argument("--labels", default="collect")
    n.add_argument("--workdir")
    n.add_argument("--every", type=float, default=5.0)
    n.set_defaults(fn=_node)

    g = sub.add_parser("gateway", help="run the free OpenAI-compatible LLM gateway")
    g.add_argument("--host", default="127.0.0.1")
    g.add_argument("--port", type=int, default=8800)
    g.set_defaults(fn=_gateway)

    o = sub.add_parser("orchestrator", help="run the orchestrator alone (testing)")
    o.add_argument("--host", default="127.0.0.1")
    o.add_argument("--port", type=int, default=8700)
    o.add_argument("--blob-dir", default="./cluster-jobs")
    o.set_defaults(fn=_orchestrator)

    b = sub.add_parser("bench", help="rules vs LLM orchestrator benchmark")
    b.add_argument("--seeds", type=int, default=5)
    b.add_argument("--days", type=float, default=3.0)
    b.add_argument("--llm", choices=["none", "sim", "gateway", "both"], default="sim")
    b.add_argument("--scenario", choices=["calm", "restless"], default="calm")
    b.add_argument("--out")
    b.set_defaults(fn=_bench)

    s = sub.add_parser("speed", help="print this device's speed vs the reference machine")
    s.set_defaults(fn=_speed)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
