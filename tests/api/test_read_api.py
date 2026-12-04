import pytest

from alzgraph.api.store import AGENTS

BASE = "/api/runs/MONDO_TEST/v/1"


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_runs_lists_seeded_disease(client):
    runs = client.get("/api/runs").json()
    assert [r["disease_id"] for r in runs] == ["MONDO_TEST"]
    assert runs[0]["default_version"] == 1
    d = client.get("/api/runs/MONDO_TEST").json()
    assert d["default_version"] == 1 and d["versions"][0]["version"] == 1


def test_version_detail_has_overview_counts(client):
    d = client.get(BASE).json()
    assert d["status"] == "done"
    assert d["overview"]["counts"]["seeds"] == 12


@pytest.mark.parametrize("agent", AGENTS)
def test_agent_page_each_agent_has_summary_and_table(client, agent):
    r = client.get(f"{BASE}/agents/{agent}")
    assert r.status_code == 200
    d = r.json()
    assert d["summary"] and all({"label", "value"} <= set(s) for s in d["summary"])
    assert d["table"]


def test_agent_page_specifics(client):
    ot = client.get(f"{BASE}/agents/opentargets").json()
    assert sum(b["count"] for b in ot["chart"]["series"]) == 12
    assert len(ot["chart"]["series"]) == 20
    assert {s["label"]: s["value"] for s in ot["summary"]}["Seed threshold"] == 0.5
    st = client.get(f"{BASE}/agents/string").json()
    ids = {n["data"]["id"] for n in st["graph"]["nodes"]}
    assert all(e["data"]["source"] in ids and e["data"]["target"] in ids
               for e in st["graph"]["edges"])
    pw = client.get(f"{BASE}/agents/pathways").json()
    assert {r["source"] for r in pw["table"]} == {"reactome"}
    pm = client.get(f"{BASE}/agents/pubmed").json()
    assert pm["papers"] and pm["chart"]["type"] == "bar"


def test_unknown_agent_404(client):
    assert client.get(f"{BASE}/agents/nope").status_code == 404


def test_graph_returns_cytoscape_elements(client):
    d = client.get(f"{BASE}/graph?max_nodes=30").json()
    ids = {n["data"]["id"] for n in d["nodes"]}
    assert ids and d["edges"]
    assert all(e["data"]["source"] in ids and e["data"]["target"] in ids for e in d["edges"])


def test_gene_and_pathway_routes(client):
    genes = client.get(f"{BASE}/genes?method=rwr").json()
    assert "rows" in genes
    assert client.get(f"{BASE}/genes?method=bogus").status_code == 400
    assert client.get(f"{BASE}/genes/S1").json()["gene"] == "S1"
    pws = client.get(f"{BASE}/pathways").json()
    assert pws["rows"]
    pid = pws["rows"][0]["pathway_id"]
    assert client.get(f"{BASE}/pathways/{pid}").json()["id"] == pid
    assert client.get(f"{BASE}/pathways/R-HSA-nope").status_code == 404


def test_gene_detail_404_for_unknown_gene(client):
    assert client.get(f"{BASE}/genes/NOPE").status_code == 404


def test_evaluation_has_gene_and_pathway_rows(client):
    d = client.get(f"{BASE}/evaluation").json()
    # the tiny fixture has too few pathways for a pathway AUROC, so that list may be empty
    assert d["genes"] and {"method", "auroc", "recall20"} <= set(d["genes"][0])
    assert isinstance(d["pathways"], list) and "info" in d


def test_unknown_version_404_and_not_done_409(client, store):
    assert client.get("/api/runs/MONDO_TEST/v/9").status_code == 404
    assert client.get("/api/runs/NOPE").status_code == 404
    store.new_version("MONDO_TEST", "Test disease", {}, 1, "user")
    r = client.get("/api/runs/MONDO_TEST/v/2/graph")
    assert r.status_code == 409 and r.json() == {"detail": "version is queued"}
    assert client.get("/api/runs/MONDO_TEST/v/2").status_code == 200


@pytest.mark.parametrize("path", [
    "/api/runs/..%2F..%2Fx", "/api/runs/../v/1", "/api/runs/..", "/api/runs/..%2F..%2Fx/v/1",
    "/api/runs/%2e%2e/v/1", "/api/runs/a%00b/v/1", "/api/runs/%2e%2e%5c%2e%2e/v/1",
    "/api/runs/./v/1", "/api/runs/C:x/v/1", "/api/runs/MONDO_TEST%0A/v/1"])
def test_traversal_is_404(client, path):
    assert client.get(path).status_code == 404


def test_spa_fallback_serves_index(cfg, store, tmp_path):
    from dataclasses import replace

    from fastapi.testclient import TestClient

    from alzgraph.api.app import create_app
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>spa</html>", encoding="utf-8")
    c = TestClient(create_app(replace(cfg, static_dir=static), store))
    assert "spa" in c.get("/discover").text
    assert "spa" in c.get("/").text
    r = c.get("/api/nope")
    assert r.status_code == 404 and "detail" in r.json()


@pytest.mark.parametrize("did,ok", [
    ("MONDO_0004975", True), ("EFO_0000249", True), ("Orphanet_399", True), ("a-b", True),
    (".", False), ("a.b", False), ("C:x", False), ("_x", False), ("-x", False),
    ("x\n", False), ("a" * 64, True), ("a" * 65, False)])
def test_disease_id_rule(did, ok):
    from alzgraph.api.routes_runs import valid_disease_id
    assert valid_disease_id(did) is ok
