import pytest
import requests

from alzgraph.cli import main


@pytest.mark.regression
def test_cli_offline_run(alz_cache, tmp_path, monkeypatch):
    def no_network(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(requests, "get", no_network)
    monkeypatch.setattr(requests, "post", no_network)
    monkeypatch.setattr("webbrowser.open", lambda *a, **k: None)
    monkeypatch.setenv("ALZGRAPH_DATA_DIR", str(alz_cache.parent))
    monkeypatch.setenv("ALZGRAPH_REPORT_DIR", str(tmp_path))
    assert main(["--disease-id", "MONDO_0004975", "--skip-llm", "--no-open"]) == 0
    (out,) = list(tmp_path.glob("*_MONDO_0004975"))
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "## Candidate genes" in report
    assert "| 1 | PRKACA |" in report
    assert (out / "graph.png").exists()
