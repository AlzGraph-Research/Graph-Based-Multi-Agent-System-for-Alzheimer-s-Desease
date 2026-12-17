from fastapi.testclient import TestClient

from alzgraph.api.app import create_app
from alzgraph.cluster import bench
from alzgraph.cluster.cloud import CloudOrchestrator
from alzgraph.cluster.model import Job
from tests.api.conftest import cfg, snapshot_zip, store  # noqa: F401 - fixtures


def test_bench_runs_every_policy_on_the_same_days():
    results = bench.run(seeds=1, days=0.5, llm_mode="sim")
    assert set(results) == {"cloud-only", "rules-naive", "rules", "llm-sim"}
    submitted = {r[0].submitted for r in results.values()}
    assert len(submitted) == 1  # same seed: same job arrivals for every policy
    assert results["cloud-only"][0].physical_share == 0
    assert results["llm-sim"][0].policy_calls > 0
    text = bench.report(results, 1, 0.5)
    assert "| turnaround mean (min) |" in text


def test_cluster_route_is_public_but_redacted(cfg, store):
    c = TestClient(create_app(cfg, store))
    assert c.get("/api/cluster").json()["enabled"] is False
    orch = CloudOrchestrator()
    orch.heartbeat("laptop", {"available": True, "address": "100.64.0.7",
                              "window_left_s": 3600}, [])
    orch.submit(Job("collect", payload={"disease_id": "D", "version": 2, "secret": "x"}))
    body = TestClient(create_app(cfg, store, cluster=orch)).get("/api/cluster").json()
    assert body["enabled"] and body["resources"][0]["id"] == "laptop"
    assert "100.64.0.7" not in str(body) and "secret" not in str(body)
    assert body["jobs"][0]["disease_id"] == "D" and body["trace"]
