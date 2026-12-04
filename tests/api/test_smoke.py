"""Smoke test of the deployed app: the startup path (seed + app) serves every page type."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from alzgraph.agents.findings import FINDINGS_FORMAT, Findings
from alzgraph.app import data

SID = {"X-Session-Id": "3f2b8c1e-0000-4000-8000-000000000001"}


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.setenv("ALZGRAPH_APP_CACHE", str(tmp_path / "cache"))


@pytest.fixture
def fake_fetch(snapshot_zip, tmp_path):
    findings = tmp_path / "findings.json"
    findings.write_text(Findings(
        format=FINDINGS_FORMAT, disease_id="MONDO_TEST", snapshot=snapshot_zip.name,
        snapshot_sha256="x", model="m", created_at="2026-12-04T00:00:00+00:00", commit="c",
        entries=[]).model_dump_json(), encoding="utf-8")
    calls = []

    def fetch(url, sha256, dest):
        calls.append((url, sha256))
        return {data.SNAPSHOT_URL: snapshot_zip, data.FINDINGS_URL: findings}[url]

    fetch.calls = calls
    return fetch


@pytest.fixture
def smoke_client(cfg, tmp_path, fake_fetch):
    from alzgraph.api.__main__ import build_app
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    app, remote = build_app(replace(cfg, data_root=tmp_path / "fresh", static_dir=static),
                            fetch=fake_fetch)
    assert remote is None
    return TestClient(app)


@pytest.mark.parametrize("path", [
    "/api/health", "/api/runs", "/api/runs/MONDO_TEST/v/1/agents/string", "/graph",
    "/api/limits"])
def test_smoke_pages_return_200(smoke_client, path):
    assert smoke_client.get(path, headers=SID).status_code == 200


def test_smoke_seeds_findings_and_spa(smoke_client, fake_fetch, tmp_path):
    assert [u for u, _ in fake_fetch.calls] == [data.SNAPSHOT_URL, data.FINDINGS_URL]
    assert [s for _, s in fake_fetch.calls] == [data.SNAPSHOT_SHA256, data.FINDINGS_SHA256]
    assert (tmp_path / "fresh/runs/MONDO_TEST/v1/findings.json").exists()
    assert "spa" in smoke_client.get("/graph").text


def test_seed_failure_still_starts(cfg, tmp_path, caplog):
    from alzgraph.api.__main__ import build_app

    def broken(url, sha256, dest):
        raise data.DownloadError("offline")

    app, _ = build_app(replace(cfg, data_root=tmp_path / "empty"), fetch=broken)
    c = TestClient(app)
    assert c.get("/api/health").status_code == 200
    assert c.get("/api/runs").json() == []
    assert "seeding failed" in caplog.text


def test_ensure_seeded_skips_download_when_present(store, fake_fetch):
    from alzgraph.api.seed import ALZHEIMER_ID, ensure_seeded
    store.save(replace(store.get("MONDO_TEST", 1), disease_id=ALZHEIMER_ID))
    assert ensure_seeded(store, fetch=fake_fetch).disease_id == ALZHEIMER_ID
    assert fake_fetch.calls == []


def test_no_remote_without_hf_config(cfg, caplog):
    import logging

    from alzgraph.api.__main__ import make_remote
    caplog.set_level(logging.INFO)
    assert make_remote(cfg) is None
    assert make_remote(replace(cfg, hf_dataset="org/ds")) is None
    assert "local store only" in caplog.text
