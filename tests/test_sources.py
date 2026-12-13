from pathlib import Path

import pytest
import requests

from alzgraph.sources.opentargets import step_opentargets
from alzgraph.sources.pubmed import parse_articles, step_pubmed
from alzgraph.sources.reactome import step_reactome
from alzgraph.sources.string_db import norm_score, step_string

FIXTURES = Path(__file__).parent / "fixtures"


def test_norm_score():
    assert norm_score(700) == 0.7
    assert norm_score("0.4") == 0.4


def test_parse_articles():
    xml = (FIXTURES / "pubmed_article.xml").read_text(encoding="utf-8")
    assert parse_articles(xml) == [{
        "pmid": "123", "title": "Tau and α-synuclein",
        "journal": "Journal of Test Neurology", "year": "2019", "abstract": "A B"}]


@pytest.mark.regression
def test_cached_steps_do_not_hit_network(alz_cache, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(requests, "get", boom)
    monkeypatch.setattr(requests, "post", boom)
    work = alz_cache
    ot = step_opentargets("MONDO_0004975", work, False)
    st = step_string(ot, work, False)
    rc = step_reactome(st, work, False)
    pm = step_pubmed(ot, st, work, False)
    assert [d["source"] for d in (ot, st, rc, pm)] == ["opentargets", "string", "reactome", "pubmed"]


def test_fetch_evidence_uses_cache(tmp_path, monkeypatch):
    from alzgraph.io import write_json
    from alzgraph.sources.pubmed import fetch_evidence
    cached = {"P0": {"total_papers": 1, "papers": [{"pmid": "1", "title": "t", "abstract": "a"}]}}
    write_json(tmp_path / "pubmed_evidence.json", cached)

    def boom(*a, **k):
        raise AssertionError("network call attempted")
    monkeypatch.setattr(requests, "get", boom)
    monkeypatch.setattr(requests, "post", boom)
    assert fetch_evidence(["P0"], "Test disease", tmp_path) == cached


def test_step_string_uses_partners_setting(tmp_path, monkeypatch):
    from alzgraph.pipeline.settings import CollectSettings
    from alzgraph.sources import string_db
    ot = {"disease": {"id": "X", "name": "X"},
          "records": [{"symbol": f"G{i}", "gene_id": f"ENSG{i}", "score": 0.9} for i in range(3)]}
    calls = []

    def fake(method, params):
        calls.append((method, params))
        if method == "get_string_ids":
            return [{"queryItem": "G0", "stringId": "S0"}]
        return []
    monkeypatch.setattr(string_db, "string_post", fake)
    step_string(ot, tmp_path, True, CollectSettings(partners_per_seed=20, string_min_score=800))
    partners = [p for m, p in calls if m == "interaction_partners"][0]
    assert partners["limit"] == 20 and partners["required_score"] == 800


def test_step_pubmed_queries_only_uncached_genes(tmp_path, monkeypatch):
    from alzgraph.io import read_json, write_json
    from alzgraph.sources import pubmed
    ot = {"disease": {"id": "X", "name": "Test disease"}}
    st = {"nodes": [{"symbol": s, "gene_id": f"E{s}"} for s in ("A", "B", "C")]}
    write_json(tmp_path / "pubmed_counts_cache.json", {"disease_name": "Test disease", "genes": {
        "A": {"n_cooccurrence": 1, "n_gene_total": 2}, "B": {"n_cooccurrence": 3, "n_gene_total": 4}}})
    terms = []

    def fake(term, retmax=0, sort=None):
        terms.append(term)
        return {"count": "7"}
    monkeypatch.setattr(pubmed, "esearch", fake)
    out = step_pubmed(ot, st, tmp_path, False)
    assert [t for t in terms if '"C"' in t] and len([t for t in terms if '"C"' in t]) == 2
    assert not [t for t in terms if '"A"' in t or '"B"' in t]
    assert {r["symbol"]: r["n_cooccurrence"] for r in out["records"]} == {"A": 1, "B": 3, "C": 7}
    assert read_json(tmp_path / "pubmed_counts_cache.json")["genes"]["C"] == {
        "n_cooccurrence": 7, "n_gene_total": 7}
    assert not (tmp_path / "pubmed_counts_cache.json.tmp").exists()


def test_fetch_evidence_refetches_when_fewer_than_k(tmp_path, monkeypatch):
    from alzgraph.io import write_json
    from alzgraph.sources import pubmed
    write_json(tmp_path / "pubmed_evidence.json",
               {"G": {"total_papers": 9, "papers": [{"pmid": "1"}]}})
    seen = []

    def fake(term, retmax=0, sort=None):
        seen.append(retmax)
        return {"count": "9", "idlist": []}
    monkeypatch.setattr(pubmed, "esearch", fake)
    out = pubmed.fetch_evidence(["G"], "D", tmp_path, k=3)
    assert seen == [3] and out["G"]["papers"] == []


def _pubmed_cache_setup(tmp_path, monkeypatch, cache_disease):
    from alzgraph.io import write_json
    from alzgraph.sources import pubmed
    ot = {"disease": {"id": "X", "name": "Test disease"}}
    st = {"nodes": [{"symbol": s, "gene_id": f"E{s}"} for s in ("A", "B")]}
    write_json(tmp_path / "pubmed_counts_cache.json", {"disease_name": cache_disease, "genes": {
        s: {"n_cooccurrence": 1, "n_gene_total": 2} for s in ("A", "B")}})
    terms = []

    def fake(term, retmax=0, sort=None):
        terms.append(term)
        return {"count": "7"}
    monkeypatch.setattr(pubmed, "esearch", fake)
    return ot, st, terms


def test_step_pubmed_refresh_requeries_all_genes(tmp_path, monkeypatch):
    ot, st, terms = _pubmed_cache_setup(tmp_path, monkeypatch, "Test disease")
    out = step_pubmed(ot, st, tmp_path, True)
    assert len([t for t in terms if '"A"' in t or '"B"' in t]) == 4
    assert {r["n_cooccurrence"] for r in out["records"]} == {7}


def test_step_pubmed_ignores_cache_of_another_disease(tmp_path, monkeypatch):
    ot, st, terms = _pubmed_cache_setup(tmp_path, monkeypatch, "Other disease")
    step_pubmed(ot, st, tmp_path, False)
    assert len([t for t in terms if '"A"' in t or '"B"' in t]) == 4


@pytest.mark.parametrize("term,ok", [
    ("HIV infection", True), ("Alzheimer's disease", True), ("paralysis agitans", True),
    ("AD", False), ("HIV INFECT", False), ("Infection, HIV", False),
    ("Human immunodeficiency virus infection (disorder)", False),
    ("[X]Dementia in Alzheimer's disease", False), ("AD - Alzheimer's disease", False),
    ("Parkinson's disease NOS", False), ("Unspecified human immunodeficiency virus disease", False),
])
def test_usable_synonym(term, ok):
    from alzgraph.sources.pubmed import usable_synonym
    assert usable_synonym(term) is ok


def test_disease_query_of_the_name_alone_is_the_old_query():
    from alzgraph.sources.pubmed import build_disease_query, disease_part
    assert build_disease_query("Test disease") == disease_part("Test disease") \
        == '"Test disease"[Title/Abstract]'


def test_disease_query_ors_each_phrase_and_heading_once():
    from alzgraph.sources.pubmed import build_disease_query
    q = build_disease_query("HIV infectious disease", ["HIV infection", 'hiv  "infection"'],
                            ["HIV Infections", "HIV Infections"])
    assert q == ('"HIV infectious disease"[Title/Abstract] OR "HIV infection"[Title/Abstract]'
                 ' OR "HIV Infections"[MeSH Terms]')


def test_lookup_disease_terms_keeps_the_most_used_synonyms(monkeypatch):
    from alzgraph.sources import opentargets, pubmed
    monkeypatch.setattr(opentargets, "disease_synonyms", lambda efo_id: (
        ["HIV", "HIV infection", "Infection, HIV", "HIV Infections", "rare phrase",
         "human immunodeficiency virus", "HIV infectious disease"], ["D015658", "C000001"]))
    counts = {"HIV infection": 79718, "HIV Infections": 13504, "rare phrase": 3,
              "human immunodeficiency virus": 106892}
    counted = []

    def fake(term, retmax=0, sort=None):
        phrase = term.split('"')[1]
        counted.append(phrase)
        return {"count": str(counts[phrase])}
    monkeypatch.setattr(pubmed, "esearch", fake)
    monkeypatch.setattr(pubmed, "mesh_heading", {"D015658": "HIV Infections"}.get)
    synonyms, headings = pubmed.lookup_disease_terms(
        {"id": "MONDO_0005109", "name": "HIV infectious disease"})
    assert synonyms == ["human immunodeficiency virus", "HIV infection", "HIV Infections"]
    assert headings == ["HIV Infections"]
    assert sorted(counted) == sorted(counts)


def test_lookup_disease_terms_without_open_targets_keeps_the_name(monkeypatch):
    from alzgraph.sources import opentargets, pubmed

    def down(efo_id):
        raise ConnectionError("no route")
    monkeypatch.setattr(opentargets, "disease_synonyms", down)
    assert pubmed.lookup_disease_terms({"id": "X", "name": "Test disease"}) == ([], [])


def test_step_pubmed_searches_the_disease_by_its_synonyms(tmp_path, monkeypatch):
    from alzgraph.io import read_json
    from alzgraph.sources import pubmed
    monkeypatch.setattr(pubmed, "lookup_disease_terms",
                        lambda disease: (["HIV infection"], ["HIV Infections"]))
    terms = []

    def fake(term, retmax=0, sort=None):
        terms.append(term)
        return {"count": "7"}
    monkeypatch.setattr(pubmed, "esearch", fake)
    ot = {"disease": {"id": "MONDO_0005109", "name": "HIV infectious disease"}}
    st = {"nodes": [{"symbol": "UBE2I", "gene_id": "E1"}]}
    out = step_pubmed(ot, st, tmp_path, False)
    q = ('"HIV infectious disease"[Title/Abstract] OR "HIV infection"[Title/Abstract]'
         ' OR "HIV Infections"[MeSH Terms]')
    assert out["disease_query"] == q
    assert out["disease_terms"] == {"phrases": ["HIV infectious disease", "HIV infection"],
                                    "mesh_headings": ["HIV Infections"]}
    assert f'"UBE2I"[Title/Abstract] AND ({q})' in terms
    assert read_json(tmp_path / "pubmed_counts_cache.json")["query"] == q


def test_step_pubmed_requeries_genes_counted_with_another_disease_query(tmp_path, monkeypatch):
    from alzgraph.sources import pubmed
    ot, st, terms = _pubmed_cache_setup(tmp_path, monkeypatch, "Test disease")
    monkeypatch.setattr(pubmed, "lookup_disease_terms", lambda disease: (["test illness"], []))
    out = step_pubmed(ot, st, tmp_path, False)
    assert len([t for t in terms if '"A"' in t or '"B"' in t]) == 4
    assert {r["n_cooccurrence"] for r in out["records"]} == {7}


def test_fetch_evidence_searches_again_with_another_disease_query(tmp_path, monkeypatch):
    from alzgraph.io import write_json
    from alzgraph.sources import pubmed
    q = '"D"[Title/Abstract] OR "D illness"[Title/Abstract]'
    write_json(tmp_path / "pubmed_evidence.json", {
        "OLD": {"total_papers": 0, "papers": []},
        "SAME": {"total_papers": 1, "papers": [{"pmid": "1"}], "query": q}})
    terms = []

    def fake(term, retmax=0, sort=None):
        terms.append(term)
        return {"count": "0", "idlist": []}
    monkeypatch.setattr(pubmed, "esearch", fake)
    out = pubmed.fetch_evidence(["OLD", "SAME"], "D", tmp_path, k=3, disease_query=q)
    assert terms == [f'"OLD"[Title/Abstract] AND ({q})']
    assert out["OLD"]["query"] == q and out["SAME"]["papers"] == [{"pmid": "1"}]
