import pytest
import requests

from alzgraph.graph.build import build_graph, pathway_members
from alzgraph.io import read_json
from alzgraph.ranking.analyze import analyze
from alzgraph.sources import kegg
from alzgraph.sources.kegg import step_kegg

from tests.conftest import SEEDS, tiny_kegg

# current KEGG REST lines have 4 columns; the older 2-column form is parsed too (hsa:5663)
LIST_HSA = "\n".join([
    "hsa:351\tCDS\t21:complement(25880550..26171128)\tAPP, AAA, ABETA, ABPP, AD1; "
    "amyloid beta precursor protein",
    "hsa:4137\tCDS\t17:45894382..46028334\tMAPT, DDPAC, FTDP-17, PPP1R103, TAU, tau; "
    "microtubule associated protein tau",
    "hsa:5663\tPSEN1, AD3, FAD, PS1, S182; presenilin 1",
    "hsa:2932\tCDS\t3:complement(119821321..120094447)\tGSK3B; glycogen synthase kinase 3 beta",
    "hsa:9999\tCDS\t1:1..2\tNOTNET; a gene outside the network",
]) + "\n"
LINK = "\n".join([
    "hsa:351\tpath:hsa04010", "hsa:351\tpath:hsa05010",
    "hsa:4137\tpath:hsa04010", "hsa:4137\tpath:hsa05010",
    "hsa:5663\tpath:hsa05010", "hsa:5663\tpath:hsa04330",
    "hsa:2932\tpath:hsa04010", "hsa:2932\tpath:hsa00010",
    "hsa:9999\tpath:hsa03010",
    "hsa:351\tpath:hsa01100", "hsa:2932\tpath:hsa01100", "hsa:2932\tpath:hsa01200",
]) + "\n"
LIST_PATHWAY = "\n".join([
    "hsa00010\tGlycolysis / Gluconeogenesis - Homo sapiens (human)",
    "hsa01100\tMetabolic pathways - Homo sapiens (human)",
    "hsa01200\tCarbon metabolism - Homo sapiens (human)",
    "hsa03010\tRibosome - Homo sapiens (human)",
    "hsa04010\tMAPK signaling pathway - Homo sapiens (human)",
    "path:hsa04330\tNotch signaling pathway - Homo sapiens (human)",
    "hsa05010\tAlzheimer disease - Homo sapiens (human)",
    "hsa05012\tParkinson disease - Homo sapiens (human)",
]) + "\n"
RESPONSES = {"/list/hsa": LIST_HSA, "/link/pathway/hsa": LINK, "/list/pathway/hsa": LIST_PATHWAY}

# the network: PPP1R103 is a MAPT alias that STRING happens to use
ST = {"disease": {"id": "X", "name": "X"},
      "nodes": [{"symbol": s, "gene_id": None} for s in ("APP", "PPP1R103", "PSEN1", "GSK3B")]}


class _Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


@pytest.fixture
def fake_kegg(monkeypatch):
    calls = []

    def get(url, *a, **k):
        calls.append(url)
        path = url.removeprefix(kegg.KEGG_API)
        return _Resp(RESPONSES[path])
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(kegg.time, "sleep", lambda s: None)
    return calls


def test_kegg_parses_symbols_and_names(tmp_path, fake_kegg):
    out = step_kegg(ST, tmp_path, False)
    assert out["source"] == "kegg" and out["disease"] == ST["disease"] and out["retrieved_at"]
    assert sorted(fake_kegg) == sorted(kegg.KEGG_API + p for p in RESPONSES)
    pws = {p["pathway_id"]: p for p in out["pathways"]}
    assert set(pws) == {"hsa04010", "hsa04330", "hsa00010"}
    assert pws["hsa04010"]["name"] == "MAPK signaling pathway"
    assert pws["hsa04330"]["name"] == "Notch signaling pathway"
    assert pws["hsa00010"]["category"] == "metabolism"
    assert pws["hsa04010"]["n_genes"] == 3
    recs = {(r["symbol"], r["pathway_id"]) for r in out["records"]}
    assert recs == {("APP", "hsa04010"), ("PPP1R103", "hsa04010"), ("GSK3B", "hsa04010"),
                    ("PSEN1", "hsa04330"), ("GSK3B", "hsa00010")}
    assert read_json(tmp_path / "kegg.json") == out


def test_kegg_excludes_human_disease_maps(tmp_path, fake_kegg):
    out = step_kegg(ST, tmp_path, False)
    assert out["excluded"] == ["hsa01100", "hsa01200", "hsa05010", "hsa05012"]
    assert "hsa05010" not in {p["pathway_id"] for p in out["pathways"]}
    assert "hsa05010" not in {r["pathway_id"] for r in out["records"]}


def test_kegg_caches_responses_and_refresh_refetches(tmp_path, fake_kegg):
    first = step_kegg(ST, tmp_path, False)
    (tmp_path / "kegg.json").unlink()  # a rerun rebuilds the output from the cached responses
    assert step_kegg(ST, tmp_path, False)["records"] == first["records"]
    assert len(fake_kegg) == 3
    step_kegg(ST, tmp_path, True)
    assert len(fake_kegg) == 6


def test_kegg_failure_raises_readably(tmp_path, monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError("no route")
    monkeypatch.setattr(requests, "get", down)
    monkeypatch.setattr(kegg.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="KEGG"):
        step_kegg(ST, tmp_path, False)
    assert not (tmp_path / "kegg.json").exists()


def test_kegg_http_error_raises_readably(tmp_path, monkeypatch):
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp("", 503))
    monkeypatch.setattr(kegg.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="503"):
        step_kegg(ST, tmp_path, False)


def _sources(tiny_work):
    return [read_json(tiny_work / f"{n}.json")
            for n in ("opentargets", "string", "reactome", "pubmed_counts")]


def test_build_graph_marks_pathway_source(tiny_work):
    G = build_graph(*_sources(tiny_work), kegg=tiny_kegg())
    assert G.nodes["R-HSA-1"]["source"] == "reactome"
    assert G.nodes["hsa04010"]["source"] == "kegg"
    assert G.nodes["hsa04010"]["node_type"] == "pathway"
    assert G.nodes["hsa04010"]["name"] == "KEGG hsa04010"
    assert "hsa05010" not in G
    assert G.edges["S10", "hsa04010"] == {"edge_type": "gene_pathway", "source": "kegg",
                                          "weight": 1.0}
    assert G.edges["S0", "R-HSA-1"]["source"] == "reactome"
    assert "hsa04010" not in build_graph(*_sources(tiny_work))


def test_kegg_pathways_flow_through_enrichment(tiny_work):
    G = build_graph(*_sources(tiny_work), kegg=tiny_kegg())
    A = analyze(G)
    assert pathway_members(G, A.universe)["hsa04010"] == {*SEEDS[10:12], "P3", "P4"}
    assert "hsa04010" in A.enr and "hsa04010" in A.ps[A.best_pw]
    assert "hsa04020" not in A.members  # fewer than MIN_PATHWAY_GENES network genes


def test_kegg_excludes_global_and_overview_maps(tmp_path, fake_kegg):
    out = step_kegg(ST, tmp_path, False)
    kept = {p["pathway_id"] for p in out["pathways"]} | {r["pathway_id"] for r in out["records"]}
    assert not kept & {"hsa01100", "hsa01200"}
    assert {"hsa01100", "hsa01200"} <= set(out["excluded"])
    assert "hsa00010" in kept  # an ordinary metabolism map stays


@pytest.mark.parametrize("status", [429, 503])
def test_kegg_retries_rate_limits_and_unavailable(tmp_path, fake_kegg, monkeypatch, status):
    answers = {}
    real = requests.get

    def flaky(url, *a, **k):
        if url not in answers:
            answers[url] = True
            return _Resp("", status)
        return real(url, *a, **k)
    monkeypatch.setattr(requests, "get", flaky)
    assert step_kegg(ST, tmp_path, False)["records"]


def test_kegg_other_4xx_fails_without_retry(tmp_path, monkeypatch):
    calls = []

    def nope(url, *a, **k):
        calls.append(url)
        return _Resp("", 404)
    monkeypatch.setattr(requests, "get", nope)
    monkeypatch.setattr(kegg.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="404"):
        step_kegg(ST, tmp_path, False)
    assert len(calls) == 1


def test_kegg_empty_response_is_an_error_and_not_cached(tmp_path, fake_kegg, monkeypatch):
    monkeypatch.setitem(RESPONSES, "/link/pathway/hsa", "  \n")
    with pytest.raises(RuntimeError, match="empty"):
        step_kegg(ST, tmp_path, False)
    assert not (tmp_path / "kegg_cache.json").exists()
    assert not (tmp_path / "kegg.json").exists()
