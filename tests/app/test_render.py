import json

from alzgraph.agents.graph import IN_SILICO_LINE
from alzgraph.app.render import (
    card_markdown,
    md_escape,
    opentargets_url,
    pubmed_url,
    reactome_url,
    result_markdown,
    trace_rows,
)


def test_md_escape_examples():
    assert md_escape("[x](http://e.vil)") == r"\[x\]\(http" + "⁠" + r"\:\/\/e\.vil\)"
    assert md_escape("<script>") == r"\<script\>"
    assert md_escape("a_b*c$") == r"a\_b\*c\$"
    assert md_escape(None) == ""


def test_md_escape_breaks_autolinks():
    wj = "⁠"
    a = md_escape("see http://x.y and HTTPS://x.y")
    assert "http" + wj + r"\:" in a and "HTTPS" + wj + r"\:" in a
    assert r"http\:" not in a.lower()
    assert "www" + wj + r"\." in md_escape("www.x.y")
    assert wj + r"\@" in md_escape("mail a@b.cd")


def test_link_builders_reject_bad_ids():
    assert pubmed_url("123") == "https://pubmed.ncbi.nlm.nih.gov/123/"
    assert pubmed_url("123)](http://x") is None
    assert pubmed_url("") is None
    assert reactome_url("R-HSA-1x") is None
    assert reactome_url("R-HSA-12") == "https://reactome.org/content/detail/R-HSA-12"
    assert opentargets_url("ENSG00000130203").endswith("ENSG00000130203")
    assert opentargets_url("ENSG1") is None


def _card():
    return {
        "gene": "APOE",
        "chain": ["APOE", "LDLR"],
        "rationale": "see [click](http://evil) <script>",
        "graph_evidence": ["edge a_b"],
        "claims": [{"text": "claim *x*", "citations": ["12345678", "1)](http://evil"]}],
        "uncertainty": "high",
    }


def test_card_markdown_neutralises_injection():
    out = card_markdown(_card())
    assert "https://pubmed.ncbi.nlm.nih.gov/12345678/" in out
    assert "](http://evil)" not in out
    assert "http://evil" not in out.replace(r"http\:\/\/evil", "")
    assert "pubmed.ncbi.nlm.nih.gov/1)" not in out
    assert out.count("](https://pubmed") == 1
    assert IN_SILICO_LINE in out


def test_result_markdown_has_question_answer_and_pmids():
    result = {
        "answer": "Answer *here*",
        "language": "en",
        "cards": [_card()],
        "trace": [],
        "cited_pmids": ["12345678"],
        "stopped_by_budget": False,
        "error": None,
    }
    out = result_markdown("What about [q]?", result)
    assert r"What about \[q\]\?" in out
    assert r"Answer \*here\*" in out
    assert "APOE" in out
    assert "https://pubmed.ncbi.nlm.nih.gov/12345678/" in out
    assert IN_SILICO_LINE in out


def test_trace_rows_truncates_detail():
    rows = trace_rows([{"step": 1, "kind": "tool", "detail": {"x": "y" * 1000}, "ms": 5}])
    assert set(rows[0]) == {"ms", "step", "kind", "detail"}
    assert len(rows[0]["detail"]) <= 300
    short = trace_rows([{"step": 2, "kind": "k", "detail": {"a": 1}, "ms": 1}])
    assert json.loads(short[0]["detail"]) == {"a": 1}
