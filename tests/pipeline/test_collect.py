import shutil
import zipfile

import pytest

from alzgraph.api.store import AGENTS, RunStore
from alzgraph.io import read_json, write_json
from alzgraph.pipeline import collect
from alzgraph.pipeline.collect import collect_version
from alzgraph.pipeline.settings import CollectSettings
from alzgraph.snapshot import load_snapshot

from tests.conftest import DID, tiny_kegg

SOURCE_FILES = ["opentargets.json", "string.json", "reactome.json", "kegg.json",
                "pubmed_counts.json"]


@pytest.fixture
def calls():
    return {}


@pytest.fixture
def fake_steps(monkeypatch, tiny_work, calls):
    """Replace the network steps by copies of the tiny_work files (and record the calls)."""
    def _copy(name, work):
        shutil.copyfile(tiny_work / name, work / name)
        return read_json(work / name)

    def ot(efo_id, work, refresh):
        calls["opentargets"] = (efo_id, refresh)
        return _copy("opentargets.json", work)

    def st(ot_data, work, refresh, settings=None):
        calls["string"] = settings
        return _copy("string.json", work)

    def rc(st_data, work, refresh):
        calls["pathways"] = refresh
        return _copy("reactome.json", work)

    def kg(st_data, work, refresh):
        calls["kegg"] = refresh
        write_json(work / "kegg.json", tiny_kegg())
        return tiny_kegg()

    def pm(ot_data, st_data, work, refresh):
        calls["pubmed"] = refresh
        return _copy("pubmed_counts.json", work)

    def ev(genes, disease_name, work, k=5, disease_query=None):
        calls["evidence"] = (list(genes), disease_name, k)
        data = read_json(tiny_work / "pubmed_evidence.json")
        write_json(work / "pubmed_evidence.json", data)
        return data

    for name, fn in [("step_opentargets", ot), ("step_string", st), ("step_reactome", rc),
                     ("step_kegg", kg), ("step_pubmed", pm), ("fetch_evidence", ev)]:
        monkeypatch.setattr(collect, name, fn)


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "store")


def _new(store, **settings):
    return store.new_version(DID, "Test disease", CollectSettings(**settings).to_dict(),
                             parent=None, trigger="user")


def _run(store, meta):
    events = []
    out = collect_version(store, DID, meta.version, events.append)
    return out, events


def test_collect_tiny_run_done_with_counts(store, fake_steps, calls):
    meta = _new(store, papers_per_gene=7, partners_per_seed=20)
    out, events = _run(store, meta)

    assert out.status == "done", out.error
    assert out.error is None and out.finished_at
    assert out.agents == {a: "done" for a in AGENTS}
    assert out.counts["seeds"] == 12 and out.counts["pathways"] == 4
    assert out.counts["nodes"] > 0 and out.counts["edges"] > 0
    assert store.get(DID, meta.version).to_dict() == out.to_dict()

    snap = load_snapshot(store.snapshot_path(DID, meta.version))
    assert snap.manifest["counts"] == out.counts
    assert "P0" in snap.evidence
    raw = store.version_dir(DID, meta.version) / "raw"
    assert sorted(p.name for p in raw.iterdir()) == sorted(SOURCE_FILES)

    # settings reach the steps; evidence is fetched for the top candidates
    assert calls["string"] == CollectSettings(papers_per_gene=7, partners_per_seed=20)
    genes, disease_name, k = calls["evidence"]
    assert k == 7 and disease_name == "Test disease"
    assert genes == snap.analysis["top_genes"]

    agent_done = {e["agent"]: e for e in events
                  if e["type"] == "agent" and e["status"] == "done"}
    assert agent_done["opentargets"]["counts"]["associations"] == 12
    assert agent_done["opentargets"]["counts"]["seeds"] == 12
    assert agent_done["string"]["counts"] == {"nodes": 21, "edges": 34, "seeds": 12,
                                              "partners": 9}
    assert agent_done["pathways"]["counts"] == {
        "reactome_pathways": 2, "reactome_memberships": 14, "kegg_pathways": 2,
        "kegg_memberships": 6, "kegg_disease_maps_excluded": 1,
        "kegg_overview_maps_excluded": 1, "genes_without_pathways": 0}
    assert "KEGG" in agent_done["pathways"]["message"]
    assert snap.sources["kegg"] == tiny_kegg()
    assert agent_done["pubmed"]["counts"]["with_comentions"] == 21
    assert all(isinstance(e["message"], str) and e["message"] for e in agent_done.values())

    gates = [e for e in events if e["type"] == "gate"]
    assert [g["name"] for g in gates] == ["enough_seeds", "ppi_density", "pathway_coverage",
                                          "literature_coverage"]
    assert out.gates == [{k: v for k, v in g.items() if k != "type"} for g in gates]
    assert events[-1] == {"type": "finished", "status": "done", "error": None}


def test_collect_emits_agents_in_order(store, fake_steps):
    _, events = _run(store, _new(store))
    running = [e["agent"] for e in events if e["type"] == "agent" and e["status"] == "running"]
    assert running == list(AGENTS)
    stages = [(e["stage"], e["status"]) for e in events if e["type"] == "stage"]
    order = ["graph", "ranking", "evaluation", "evidence", "snapshot"]
    assert stages == [(s, st) for s in order for st in ("running", "done")]
    for e in events:
        if e["type"] == "agent":
            assert set(e) == {"type", "agent", "status", "message", "counts"}
        if e["type"] == "stage":
            assert set(e) == {"type", "stage", "status", "message"}


def test_collect_fails_readably_without_seeds(store, fake_steps, monkeypatch, calls):
    def empty_ot(efo_id, work, refresh):
        data = {"source": "opentargets", "retrieved_at": "2026-12-02T08:00:00+00:00",
                "disease": {"id": DID, "name": "Test disease"}, "total_associations": 0,
                "records": []}
        write_json(work / "opentargets.json", data)
        return data

    monkeypatch.setattr(collect, "step_opentargets", empty_ot)
    meta = _new(store)
    out, events = _run(store, meta)

    assert out.status == "failed"
    assert "seed" in out.error.lower()
    assert out.error.startswith("ValueError: ")
    assert "Traceback" not in out.error
    assert out.agents["opentargets"] == "failed"
    assert out.agents["string"] == "queued"
    assert "string" not in calls
    assert store.get(DID, meta.version).status == "failed"
    assert not store.snapshot_path(DID, meta.version).exists()
    failed = [e for e in events if e["type"] == "agent" and e["status"] == "failed"]
    assert [e["agent"] for e in failed] == ["opentargets"]
    assert events[-1] == {"type": "finished", "status": "failed", "error": out.error}


def test_collect_error_is_truncated(store, fake_steps, monkeypatch):
    def boom(st_data, work, refresh):
        raise RuntimeError("x" * 500)

    monkeypatch.setattr(collect, "step_reactome", boom)
    out, events = _run(store, _new(store))
    assert out.status == "failed"
    assert out.error == "RuntimeError: " + "x" * 200
    assert out.agents == {"opentargets": "done", "string": "done", "pathways": "failed",
                          "pubmed": "queued"}


def test_collect_stage_failure_fails_the_stage(store, fake_steps, monkeypatch):
    def broken(G):
        raise ValueError("no seed genes in the network")

    monkeypatch.setattr(collect, "analyze", broken)
    out, events = _run(store, _new(store))
    assert out.status == "failed" and out.agents == {a: "done" for a in AGENTS}
    assert {"type": "stage", "stage": "ranking", "status": "failed",
            "message": out.error} in events


def test_emit_errors_do_not_break_the_run(store, fake_steps):
    def bad_emit(event):
        raise OSError("disk full")

    meta = _new(store)
    out = collect_version(store, DID, meta.version, bad_emit)
    assert out.status == "done"


def test_snapshot_is_written_before_meta_is_saved_done(store, fake_steps, monkeypatch):
    seen = []
    real_save = store.save

    def save(m):
        if m.status == "done":
            vdir = store.version_dir(m.disease_id, m.version)
            seen.append((vdir / "snapshot.zip").exists() and (vdir / "raw").is_dir())
        real_save(m)

    monkeypatch.setattr(store, "save", save)
    _run(store, _new(store))
    assert seen == [True]
    with zipfile.ZipFile(store.snapshot_path(DID, 1)) as z:
        assert "manifest.json" in z.namelist()


def test_rerun_planned_source_files_are_rebuilt(store, fake_steps, tiny_work):
    # a stale opentargets.json in the shared work dir must not be reused when the step reruns
    work = store.work_dir(DID)
    write_json(work / "opentargets.json", {"stale": True})
    out, _ = _run(store, _new(store))
    assert out.status == "done"
    assert read_json(work / "opentargets.json") == read_json(tiny_work / "opentargets.json")


def test_plan_steps_runs_everything_for_now(store):
    meta = _new(store)
    assert collect.plan_steps(meta, None) == set(collect.STEPS)


def test_unplanned_agent_reuses_parent_raw_file(store, fake_steps, monkeypatch, calls):
    first, _ = _run(store, _new(store))
    child = store.new_version(DID, "Test disease", first.settings, parent=first.version,
                              trigger="fetch_more")
    monkeypatch.setattr(collect, "plan_steps",
                        lambda meta, parent: set(collect.STEPS) - {"opentargets"})
    calls.clear()
    out, events = _run(store, child)
    assert out.status == "done"
    assert "opentargets" not in calls and "string" in calls
    done = next(e for e in events if e["type"] == "agent" and e["agent"] == "opentargets")
    assert done["status"] == "done" and "v1" in done["message"]


def test_done_version_is_immutable(store, fake_steps):
    meta = _new(store)
    _run(store, meta)
    before = store.snapshot_path(DID, meta.version).read_bytes()
    with pytest.raises(ValueError, match="done"):
        collect_version(store, DID, meta.version, lambda e: None)
    assert store.snapshot_path(DID, meta.version).read_bytes() == before
    assert store.get(DID, meta.version).status == "done"


def test_failed_version_retry_resets_and_discards_old_outputs(store, fake_steps, monkeypatch):
    meta = _new(store)
    vdir = store.version_dir(DID, meta.version)
    (vdir / "raw").mkdir(parents=True)
    (vdir / "raw" / "opentargets.json").write_text("{}", encoding="utf-8")
    store.snapshot_path(DID, meta.version).write_bytes(b"old")
    meta.status, meta.error, meta.finished_at = "failed", "old error", "2026-01-01"
    meta.counts, meta.best_auroc, meta.gates = {"nodes": 1}, 0.9, [{"name": "x"}]
    store.save(meta)

    real_reactome = collect.step_reactome

    def boom(st_data, work, refresh):
        raise RuntimeError("reactome down")

    monkeypatch.setattr(collect, "step_reactome", boom)
    out, events = _run(store, meta)
    assert out.status == "failed" and out.error == "RuntimeError: reactome down"
    assert out.counts is None and out.best_auroc is None and out.gates == []
    assert not store.snapshot_path(DID, meta.version).exists()
    assert not (vdir / "raw").exists()

    monkeypatch.setattr(collect, "step_reactome", real_reactome)
    retried, _ = _run(store, store.get(DID, meta.version))
    assert retried.status == "done" and retried.error is None


def test_snapshot_holds_only_this_versions_evidence(store, fake_steps, monkeypatch, calls):
    work = store.work_dir(DID)
    write_json(work / "hypotheses.json", {"OLD": {"text": "stale"}})
    papers = [{"pmid": str(i), "title": "t", "abstract": "a"} for i in range(4)]

    def ev(genes, disease_name, work, k=5, disease_query=None):
        calls["evidence"] = (list(genes), disease_name, k)
        data = {"P0": {"total_papers": 4, "papers": papers},
                "STRAY": {"total_papers": 1, "papers": papers[:1]}}
        write_json(work / "pubmed_evidence.json", data)
        return data

    monkeypatch.setattr(collect, "fetch_evidence", ev)
    out, _ = _run(store, _new(store, papers_per_gene=2))
    assert out.status == "done"
    snap = load_snapshot(store.snapshot_path(DID, out.version))
    assert set(snap.evidence) == {"P0"}
    assert [p["pmid"] for p in snap.evidence["P0"]["papers"]] == ["0", "1"]
    assert snap.hypotheses == {}


def test_gate_error_fails_the_evidence_stage(store, fake_steps, monkeypatch):
    def broken(sources, G, A):
        raise KeyError("papers")

    monkeypatch.setattr(collect, "sufficiency", broken)
    out, events = _run(store, _new(store))
    assert out.status == "failed"
    assert {"type": "stage", "stage": "evidence", "status": "failed",
            "message": out.error} in events


def test_step_left_out_without_parent_fails_clearly(store, fake_steps, monkeypatch, calls):
    monkeypatch.setattr(collect, "plan_steps",
                        lambda meta, parent: set(collect.STEPS) - {"opentargets"})
    out, _ = _run(store, _new(store))
    assert out.status == "failed"
    assert "no parent" in out.error and "opentargets" in out.error
    assert calls == {}


def test_collect_without_kegg_leaves_it_out(store, fake_steps, calls):
    work = store.work_dir(DID)
    write_json(work / "kegg.json", tiny_kegg())  # stale file from an earlier version
    out, events = _run(store, _new(store, include_kegg=False))
    assert out.status == "done", out.error
    assert "kegg" not in calls and out.counts["pathways"] == 2
    snap = load_snapshot(store.snapshot_path(DID, out.version))
    assert "kegg" not in snap.sources
    raw = store.version_dir(DID, out.version) / "raw"
    assert "kegg.json" not in {p.name for p in raw.iterdir()}
    done = next(e for e in events if e["type"] == "agent" and e["agent"] == "pathways"
                and e["status"] == "done")
    assert done["counts"] == {"reactome_pathways": 2, "reactome_memberships": 14,
                              "genes_without_pathways": 0}


def test_kegg_failure_fails_the_pathways_agent(store, fake_steps, monkeypatch):
    def down(st_data, work, refresh):
        raise RuntimeError("KEGG request failed: https://rest.kegg.jp/list/hsa (no route)")

    monkeypatch.setattr(collect, "step_kegg", down)
    out, _ = _run(store, _new(store))
    assert out.status == "failed" and "KEGG" in out.error
    assert out.agents["pathways"] == "failed" and out.agents["pubmed"] == "queued"


def test_unplanned_pathways_agent_reuses_parent_kegg(store, fake_steps, monkeypatch, calls):
    first, _ = _run(store, _new(store))
    child = store.new_version(DID, "Test disease", first.settings, parent=first.version,
                              trigger="fetch_more")
    monkeypatch.setattr(collect, "plan_steps",
                        lambda meta, parent: set(collect.STEPS) - {"pathways"})
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert "pathways" not in calls and "kegg" not in calls
    snap = load_snapshot(store.snapshot_path(DID, out.version))
    assert snap.sources["kegg"] == tiny_kegg()


def test_collect_error_hides_url_query_strings_and_keys(store, fake_steps, monkeypatch):
    import requests

    def boom(st_data, work, refresh):
        raise requests.HTTPError(
            "429 Client Error: Too Many Requests for url: https://eutils.ncbi.nlm.nih.gov/"
            "entrez/eutils/esearch.fcgi?db=pubmed&term=APOE&email=x@y.org&api_key=secret123")

    monkeypatch.setattr(collect, "step_reactome", boom)
    out, events = _run(store, _new(store))
    assert out.status == "failed"
    assert out.error == ("HTTPError: 429 Client Error: Too Many Requests for url: "
                         "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi")
    for text in [out.error, *(str(e) for e in events)]:
        assert "secret123" not in text and "email=" not in text


def test_error_text_redacts_keys():
    assert "sk-abcdefghijkl" not in collect._error(RuntimeError("bad key sk-abcdefghijkl"))


def test_evidence_searches_the_disease_like_the_pubmed_agent(store, fake_steps, tiny_work,
                                                             monkeypatch):
    q = '"Test disease"[Title/Abstract] OR "test illness"[Title/Abstract]'
    queries = []

    def pm(ot_data, st_data, work, refresh):
        data = {**read_json(tiny_work / "pubmed_counts.json"), "disease_query": q}
        write_json(work / "pubmed_counts.json", data)
        return data

    def ev(genes, disease_name, work, k=5, disease_query=None):
        queries.append(disease_query)
        data = read_json(tiny_work / "pubmed_evidence.json")
        write_json(work / "pubmed_evidence.json", data)
        return data

    monkeypatch.setattr(collect, "step_pubmed", pm)
    monkeypatch.setattr(collect, "fetch_evidence", ev)
    out, _ = _run(store, _new(store))
    assert out.status == "done", out.error
    assert queries == [q]
