import json
from pathlib import Path

import numpy as np
import pytest

from alzgraph.agents import findings as F
from alzgraph.agents.graph import AgentResult, TraceEvent
from alzgraph.agents.run import main
from alzgraph.agents.schemas import Claim, HypothesisCard
from alzgraph.snapshot import export_snapshot

FIXTURE = Path(__file__).resolve().parents[1] / "data" / "findings-tiny.json"


def test_default_questions_ids_and_kinds(tiny_kb):
    items = F.default_questions(tiny_kb, top_n=2)
    assert [i["id"] for i in items] == ["q01", "q02", "q03", "q04", "q05", "q06", "c01", "c02"]
    assert all(i["kind"] == "question" and i["gene"] is None for i in items[:6])
    assert all(i["kind"] == "candidate" and i["gene"] for i in items[6:])
    assert items[0]["question"] == F.SAMPLE_QUESTIONS[0]


def test_run_findings_with_fake_llm(tiny_kb, monkeypatch):
    card = HypothesisCard(gene="P0", chain=["S0", "P0"], rationale="r", graph_evidence=["e"],
                          claims=[Claim(text="t", citations=["1"])], uncertainty="u")
    ev = TraceEvent(step="gate", kind="tool", detail={"x": np.float64(1.5), "s": {1}}, ms=3)
    results = iter([
        AgentResult(answer="a", language="English", cards=[card], trace=[ev], cited_pmids=["1"],
                    stopped_by_budget=False, error=None),
        AgentResult(answer="refused", language="English", cards=[], trace=[], cited_pmids=[],
                    stopped_by_budget=False, error=None),
    ])
    monkeypatch.setattr(F, "answer_question", lambda q, kb, llm, budget=None, language=None: next(results))
    qs = F.default_questions(tiny_kb, top_n=0)[:2]
    doc = F.run_findings(tiny_kb, object(), qs, snapshot_name="s.zip", snapshot_sha256="0" * 64,
                         model="m", commit="abc", now="2026-12-03T00:00:00+00:00")
    assert doc["format"] == 1 and len(doc["entries"]) == 2
    assert isinstance(doc["entries"][0]["cards"][0], dict)
    assert doc["entries"][0]["id"] == "q01"
    json.dumps(doc)
    F.Findings.model_validate(doc)


def test_load_findings_fixture():
    f = F.load_findings(FIXTURE)
    assert f.entries[0].cards[0].gene == "P0"


def test_load_findings_rejects_bad_format_and_json(tmp_path):
    bad = json.loads(FIXTURE.read_text(encoding="utf-8"))
    bad["format"] = 2
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(F.FindingsError):
        F.load_findings(p)
    p.write_text("not json", encoding="utf-8")
    with pytest.raises(F.FindingsError):
        F.load_findings(p)


def test_cli_findings_requires_yes(tiny_work, tmp_path, capsys):
    zip_path = export_snapshot(tiny_work, tmp_path / "kb")
    out = tmp_path / "f.json"
    rc = main(["findings", "--out", str(out), "--snapshot", str(zip_path)])
    assert rc == 1
    assert not out.exists()
    assert "--yes" in capsys.readouterr().out


def test_run_findings_calls_on_entry_per_question(tiny_kb, monkeypatch):
    res = AgentResult(answer="a", language="English", cards=[], trace=[], cited_pmids=[],
                      stopped_by_budget=False, error=None)
    monkeypatch.setattr(F, "answer_question", lambda q, kb, llm, budget=None, language=None: res)
    qs = F.default_questions(tiny_kb, top_n=0)[:3]
    seen = []
    F.run_findings(tiny_kb, object(), qs, snapshot_name="s.zip", snapshot_sha256="0" * 64,
                   model="m", commit="abc", now="t", on_entry=lambda d: seen.append(len(d["entries"])))
    assert seen == [1, 2, 3]
