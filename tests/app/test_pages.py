"""Smoke tests for the Streamlit pages (AppTest, tiny snapshot, no LLM)."""
import json
from pathlib import Path

import pytest

streamlit = pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

from alzgraph.snapshot import export_snapshot  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
APP = str(ROOT / "app" / "streamlit_app.py")
FINDINGS = ROOT / "tests" / "data" / "findings-tiny.json"


@pytest.fixture
def app_env(tiny_work, tmp_path, monkeypatch):
    snap = export_snapshot(tiny_work, tmp_path / "snap")
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(snap))
    monkeypatch.setenv("ALZGRAPH_FINDINGS", str(FINDINGS))
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    streamlit.cache_resource.clear()
    streamlit.cache_data.clear()
    yield
    streamlit.cache_resource.clear()
    streamlit.cache_data.clear()


TITLES = {"overview": "AlzGraph research workbench", "candidates": "Candidate genes",
          "pathways": "Pathways", "findings": "Agent findings", "ask": "Ask the agents"}


def _open(page: str, check_title: bool = True) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    at.switch_page(f"pages/{page}.py")
    at.run()
    if check_title:
        assert [t.value for t in at.title] == [TITLES[page]]
    return at


def _text(at: AppTest) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [e.value for e in at.info] + [e.value for e in at.warning] + [e.value for e in at.error]
    return "\n".join(str(p) for p in parts)


HOME_TITLE = "AlzGraph: an agentic research workbench for Alzheimer's disease"


def test_home_is_default_and_needs_no_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(tmp_path / "missing.zip"))
    monkeypatch.setenv("ALZGRAPH_FINDINGS", str(tmp_path / "missing.json"))
    streamlit.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    assert not at.error
    assert [t.value for t in at.title] == [HOME_TITLE]
    text = _text(at)
    for heading in ("How to use it", "How the knowledge graph was built", "Key terms"):
        assert heading in [h.value for h in at.subheader] or heading in text
    links = [el.proto.page for el in at.get("page_link")]
    assert links == ["overview", "candidates", "pathways", "findings", "ask"]


def test_overview_page_renders(app_env):
    at = _open("overview")
    assert not at.exception
    assert "Test disease" in "\n".join(m.value for m in at.markdown)


def test_candidates_page_renders(app_env):
    at = _open("candidates")
    assert not at.exception
    assert len(at.dataframe) >= 1


def test_pathways_page_renders(app_env):
    at = _open("pathways")
    assert not at.exception


def test_findings_page_shows_fixture_card(app_env):
    at = _open("findings")
    assert not at.exception
    assert "P0" in _text(at)


def test_ask_page_unconfigured(app_env):
    at = _open("ask")
    assert not at.exception
    assert "not configured" in _text(at)


def test_bad_snapshot_shows_error(app_env, tmp_path, monkeypatch):
    bad = tmp_path / "bad.zip"
    bad.write_text("not a zip", encoding="utf-8")
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(bad))
    at = _open("overview", check_title=False)
    assert not at.exception
    assert len(at.error) >= 1


HOSTILE = "<script>x</script> [c](http://evil.com) http://evil.com"


def test_candidates_page_neutralises_hostile_evidence(tiny_work, tmp_path, monkeypatch):
    ev = tiny_work / "pubmed_evidence.json"
    d = json.loads(ev.read_text(encoding="utf-8"))
    paper = d["P0"]["papers"][0]
    paper["title"] = HOSTILE
    paper["abstract"] = HOSTILE
    ev.write_text(json.dumps(d), encoding="utf-8")
    snap = export_snapshot(tiny_work, tmp_path / "snap")
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(snap))
    monkeypatch.setenv("ALZGRAPH_FINDINGS", str(FINDINGS))
    streamlit.cache_resource.clear()
    streamlit.cache_data.clear()
    at = _open("candidates")
    at.selectbox[-1].select("P0").run()
    assert not at.exception
    values = [m.value for m in at.markdown]
    assert any("evil" in v for v in values)
    for v in values:
        assert "](http://evil.com)" not in v
        assert "http://evil.com" not in v
        assert r"http\:\/\/evil" not in v
        assert "<script>" not in v
    streamlit.cache_resource.clear()
    streamlit.cache_data.clear()
