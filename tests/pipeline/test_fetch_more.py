import shutil
from dataclasses import fields

import pytest

from alzgraph.io import read_json
from alzgraph.pipeline import collect
from alzgraph.pipeline.settings import CollectSettings
from alzgraph.ranking import analyze as analyze_mod
from alzgraph.snapshot import load_snapshot

from tests.conftest import DID, tiny_kegg
from tests.pipeline.test_collect import _new, _run, calls, fake_steps, store  # noqa: F401

FROM_STRING = ["string", "pathways", "pubmed", "graph", "ranking", "evaluation", "evidence",
               "snapshot"]
FROM_PATHWAYS = FROM_STRING[1:]


@pytest.mark.parametrize("field,steps", [
    ("seed_min_score", FROM_STRING),
    ("max_seeds", FROM_STRING),
    ("partners_per_seed", FROM_STRING),
    ("string_min_score", FROM_STRING),
    ("include_kegg", FROM_PATHWAYS),
    ("refresh", FROM_PATHWAYS),
    ("papers_per_gene", ["evidence", "snapshot"]),
])
def test_rerun_plan_for_each_field(field, steps):
    assert collect.rerun_plan({field}) == steps


def test_rerun_plan_covers_every_setting_and_agent():
    table = {"seed_min_score", "max_seeds", "partners_per_seed", "string_min_score",
             "include_kegg", "papers_per_gene"}
    assert {f.name for f in fields(CollectSettings)} == table
    assert set().union(*collect.FETCH_MORE.values()) == table | {"refresh"}
    assert collect.FETCH_MORE == {
        "opentargets": {"seed_min_score", "max_seeds"},
        "string": {"partners_per_seed", "string_min_score"},
        "pathways": {"include_kegg", "refresh"},
        "pubmed": {"papers_per_gene"},
    }


def test_rerun_plan_combines_and_keeps_pipeline_order():
    assert collect.rerun_plan({"papers_per_gene", "include_kegg"}) == FROM_PATHWAYS
    assert collect.rerun_plan({"papers_per_gene", "max_seeds"}) == FROM_STRING
    assert collect.rerun_plan(set()) == []
    # an unknown change is not guessed at: everything reruns
    assert collect.rerun_plan({"something_new"}) == list(collect.STEPS)


def _child(store, parent, changed, **settings):
    s = {**parent.settings, **settings}
    return store.new_version(DID, "Test disease", s, parent=parent.version,
                             trigger="fetch_more", changed=changed)


def test_plan_steps_uses_changed(store):
    parent = _new(store)
    child = _child(store, parent, {"papers_per_gene": [5, 7]}, papers_per_gene=7)
    assert collect.plan_steps(child, parent) == {"evidence", "snapshot"}
    # no parent, or a parent but nothing recorded as changed: a full collection
    assert collect.plan_steps(parent, None) == set(collect.STEPS)
    same = _child(store, parent, {})
    assert collect.plan_steps(same, parent) == set(collect.STEPS)


def test_fetch_more_string_reuses_opentargets_file(store, fake_steps, calls):
    first, _ = _run(store, _new(store))
    child = _child(store, first, {"partners_per_seed": [10, 20]}, partners_per_seed=20)
    calls.clear()
    out, events = _run(store, child)
    assert out.status == "done", out.error
    assert "opentargets" not in calls
    assert calls["string"] == CollectSettings.from_dict(child.settings)
    assert {"pathways", "kegg", "pubmed", "evidence"} <= set(calls)
    raw1 = store.version_dir(DID, 1) / "raw"
    raw2 = store.version_dir(DID, 2) / "raw"
    assert read_json(raw2 / "opentargets.json") == read_json(raw1 / "opentargets.json")
    ot = next(e for e in events if e["type"] == "agent" and e["agent"] == "opentargets"
              and e["status"] == "done")
    assert "reused from v1" in ot["message"]
    assert not any(e["type"] == "agent" and e["agent"] == "opentargets"
                   and e["status"] == "running" for e in events)


def test_papers_per_gene_reruns_only_evidence_and_snapshot(store, fake_steps, calls,
                                                           monkeypatch):
    first, _ = _run(store, _new(store))
    parent_snap = load_snapshot(store.snapshot_path(DID, 1))
    child = _child(store, first, {"papers_per_gene": [5, 9]}, papers_per_gene=9)
    calls.clear()

    def no(*a, **k):
        raise AssertionError("must not rerun")

    monkeypatch.setattr(collect, "build_graph", no)
    monkeypatch.setattr(analyze_mod, "evaluate", no)
    out, events = _run(store, child)
    assert out.status == "done", out.error
    assert set(calls) == {"evidence"} and calls["evidence"][2] == 9
    snap = load_snapshot(store.snapshot_path(DID, 2))
    assert snap.analysis["summary"] == parent_snap.analysis["summary"]
    assert snap.analysis["top_genes"] == parent_snap.analysis["top_genes"]
    assert snap.manifest["counts"] == parent_snap.manifest["counts"]
    assert snap.sources == parent_snap.sources
    stages = {e["stage"]: e["message"] for e in events
              if e["type"] == "stage" and e["status"] == "done"}
    for s in ("graph", "ranking", "evaluation"):
        assert "reused from v1" in stages[s]
    assert "reused" not in stages["evidence"]


def test_include_kegg_change_reruns_from_pathways(store, fake_steps, calls):
    first, _ = _run(store, _new(store, include_kegg=False))
    child = _child(store, first, {"include_kegg": [False, True]}, include_kegg=True)
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert "opentargets" not in calls and "string" not in calls
    assert calls["pathways"] is False and calls["kegg"] is False
    assert load_snapshot(store.snapshot_path(DID, 2)).sources["kegg"] == tiny_kegg()


def test_parent_without_kegg_and_child_with_kegg_does_not_crash(store, fake_steps, calls):
    # the child keeps include_kegg on but only papers_per_gene is recorded as changed:
    # the parent has no KEGG file to reuse, so the pathways agent reruns instead
    first, _ = _run(store, _new(store, include_kegg=False))
    child = _child(store, first, {"papers_per_gene": [5, 6]}, include_kegg=True,
                   papers_per_gene=6)
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert "kegg" in calls and "opentargets" not in calls and "string" not in calls
    assert "kegg" in load_snapshot(store.snapshot_path(DID, 2)).sources


def test_refresh_refetches_pathways_ignoring_the_cache(store, fake_steps, calls):
    first, _ = _run(store, _new(store))
    child = _child(store, first, {"refresh": [False, True]})
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert calls["pathways"] is True and calls["kegg"] is True
    assert "opentargets" not in calls and "string" not in calls
    assert "refresh" not in out.settings


def test_reuse_falls_back_to_parent_snapshot_without_raw(store, fake_steps, calls):
    first, _ = _run(store, _new(store))
    shutil.rmtree(store.version_dir(DID, 1) / "raw")  # raw/ is not on the remote
    parent_sources = load_snapshot(store.snapshot_path(DID, 1)).sources
    child = _child(store, first, {"partners_per_seed": [10, 20]}, partners_per_seed=20)
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert "opentargets" not in calls
    raw2 = store.version_dir(DID, 2) / "raw"
    assert read_json(raw2 / "opentargets.json") == parent_sources["opentargets"]


def test_papers_only_reuses_everything_from_snapshot_without_raw(store, fake_steps, calls):
    first, _ = _run(store, _new(store))
    shutil.rmtree(store.version_dir(DID, 1) / "raw")
    parent = load_snapshot(store.snapshot_path(DID, 1))
    child = _child(store, first, {"papers_per_gene": [5, 8]}, papers_per_gene=8)
    calls.clear()
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert set(calls) == {"evidence"}
    snap = load_snapshot(store.snapshot_path(DID, 2))
    assert snap.sources == parent.sources
    raw2 = store.version_dir(DID, 2) / "raw"
    assert sorted(p.name for p in raw2.iterdir()) == sorted(
        ["opentargets.json", "string.json", "reactome.json", "kegg.json",
         "pubmed_counts.json"])


def test_user_added_papers_carry_forward_for_genes_still_in_the_graph(store, fake_steps):
    first, _ = _run(store, _new(store))
    paper = {"pmid": "900", "title": "added", "abstract": "x"}
    store.set_extra_evidence(DID, 1, {"P0": [paper], "GONE": [paper]})
    child = _child(store, first, {"papers_per_gene": [5, 6]}, papers_per_gene=6)
    out, _ = _run(store, child)
    assert out.status == "done", out.error
    assert store.extra_evidence(DID, 2) == {"P0": [paper]}
    assert "900" in [p["pmid"] for p in store.kb(DID, 2).evidence["P0"]["papers"]]
