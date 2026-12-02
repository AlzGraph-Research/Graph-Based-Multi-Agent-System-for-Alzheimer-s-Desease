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
