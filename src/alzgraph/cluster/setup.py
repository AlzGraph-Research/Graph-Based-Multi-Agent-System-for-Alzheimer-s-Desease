"""Starting the cluster inside the web app (the Hugging Face Space).

    ALZGRAPH_CLUSTER=cloud     turn it on
    CLUSTER_TOKEN=...          shared secret of the node agents (required)
    CLUSTER_POLICY=rules       or "llm": the LLM brain through the free gateway
    CLUSTER_HOST=127.0.0.1     where the orchestrator API listens; Tailscale (userspace
    CLUSTER_PORT=8700          networking) forwards the tailnet's connections to it
    CLUSTER_CLOUD_SPEED=auto   the Space's own worker speed, measured like a laptop's
"""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from alzgraph.api.store import RunStore

from .cloud import CloudOrchestrator
from .executor import ClusterExecutor
from .policy import LLMPolicy, RulePolicy

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return os.environ.get("ALZGRAPH_CLUSTER", "").lower() == "cloud"


def make_policy():
    if os.environ.get("CLUSTER_POLICY", "rules").lower() == "llm":
        from alzgraph.agents.llm import llm_from_env
        llm = llm_from_env()
        if llm is not None:
            return LLMPolicy(llm)
        logger.warning("CLUSTER_POLICY=llm but no LLM is configured; using the rules")
    return RulePolicy()


def build(store: RunStore, data_root: Path) -> tuple[CloudOrchestrator, ClusterExecutor]:
    orch = CloudOrchestrator(policy=make_policy(), blob_dir=Path(data_root) / "cluster-jobs")
    executor = ClusterExecutor(orch, store)
    speed = os.environ.get("CLUSTER_CLOUD_SPEED") or "auto"
    if speed == "auto":
        from .node import estimate_speed
        speed = estimate_speed()
    orch.add_cloud_worker("cloud-space", executor.cloud_runner, slots=1, speed=float(speed),
                          labels=("collect",))
    return orch, executor


def serve(orch: CloudOrchestrator) -> threading.Thread:
    """Start the orchestrator's loop and its API (for the node agents) in the background."""
    import uvicorn

    from .transport import cloud_app, token_from_env
    token = token_from_env()
    if not token:
        raise RuntimeError("ALZGRAPH_CLUSTER=cloud needs CLUSTER_TOKEN (the node agents' "
                           "shared secret)")
    orch.start()
    config = uvicorn.Config(cloud_app(orch, token),
                            host=os.environ.get("CLUSTER_HOST", "127.0.0.1"),
                            port=int(os.environ.get("CLUSTER_PORT") or 8700),
                            log_level="warning")
    t = threading.Thread(target=uvicorn.Server(config).run, name="cluster-api", daemon=True)
    t.start()
    logger.info("cluster orchestrator listening on %s:%s (policy: %s)", config.host,
                config.port, orch.policy.name)
    return t
