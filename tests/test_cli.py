import shutil

import pytest
import requests

from alzgraph.cli import main


@pytest.mark.regression
def test_cli_offline_run(alz_cache, tmp_path, monkeypatch):
    calls = []

    def no_network(*a, **k):
        # fetch_evidence swallows exceptions, so raising alone would not fail the test
        calls.append((a, k))
        raise AssertionError("network used")

    cache_root = tmp_path / "cache"
    reports = tmp_path / "reports"
    shutil.copytree(alz_cache, cache_root / "MONDO_0004975")
    before = {p.name: p.stat().st_mtime_ns for p in alz_cache.glob("*.json")}

    monkeypatch.setattr(requests, "get", no_network)
    monkeypatch.setattr(requests, "post", no_network)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: None)
    monkeypatch.setenv("ALZGRAPH_DATA_DIR", str(cache_root))
    monkeypatch.setenv("ALZGRAPH_REPORT_DIR", str(reports))
    assert main(["--disease-id", "MONDO_0004975", "--skip-llm", "--no-open"]) == 0

    assert calls == []
    after = {p.name: p.stat().st_mtime_ns for p in alz_cache.glob("*.json")}
    assert after == before
    (out,) = list(reports.glob("*_MONDO_0004975"))
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "## Candidate genes" in report
    assert "| 1 | PRKACA |" in report
    assert (out / "graph.png").exists()
