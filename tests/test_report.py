import networkx as nx

from alzgraph.evidence.llm import llm_settings_ok
from alzgraph.report.markdown import write_report


def test_llm_settings_ok():
    assert llm_settings_ok({"LLM_API_KEY": "k", "LLM_MODEL": "m"}, skip=False)
    assert not llm_settings_ok({"LLM_API_KEY": "k"}, skip=False)
    assert not llm_settings_ok({"LLM_MODEL": "m"}, skip=False)
    assert not llm_settings_ok({"LLM_API_KEY": "k", "LLM_MODEL": "m"}, skip=True)
    assert llm_settings_ok({"LLM_API_KEY": "k", "LLM_MODEL": "m", "LLM_BASE_URL": "http://x"},
                           skip=False)


def test_report_marks_unknown_pmid(tmp_path):
    G = nx.Graph()
    G.graph.update(disease_name="Test disease", disease_id="X_1")
    G.add_node("GENE1", name="Gene one")
    H = nx.Graph()
    H.add_node("GENE1")
    ot = {"records": [], "total_associations": 0}
    summary = {"info": {"note": "skipped"}}
    packet = {"gene": "GENE1", "name": "Gene one",
              "network": {"score": 0.1, "string_degree": 0},
              "pubmed": {"cooccurrence_with_disease": 1, "papers": [
                  {"pmid": "111", "year": "2020", "title": "T", "abstract": ""}]}}
    path = tmp_path / "report.md"
    write_report(path, G, H, ot, set(), summary, "rwr", "rwr_sqrt", ["GENE1"], [], {}, {},
                 {"rwr": {"GENE1": 0.1}}, {"GENE1": 1}, ["Cites [PMID:999]."], [packet], {})
    assert "WARNING: cited PMIDs not in the evidence packet: ['999']" in path.read_text(
        encoding="utf-8")
