from pathlib import Path

from alzgraph.config import data_dir, report_dir


def test_paths_follow_env(monkeypatch, tmp_path):
    monkeypatch.setenv("ALZGRAPH_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("ALZGRAPH_REPORT_DIR", str(tmp_path / "r"))
    assert data_dir() == tmp_path / "d"
    assert report_dir() == tmp_path / "r"
    monkeypatch.delenv("ALZGRAPH_DATA_DIR")
    monkeypatch.delenv("ALZGRAPH_REPORT_DIR")
    assert data_dir() == Path("data/cache")
    assert report_dir() == Path("reports")
