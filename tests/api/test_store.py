from alzgraph.api.store import SEED_SETTINGS, RunStore, seed_alzheimer
from alzgraph.snapshot import load_snapshot
from tests.conftest import DID


def test_seed_creates_done_v1(store):
    v = store.default_version(DID)
    assert v.version == 1 and v.status == "done"
    assert v.trigger == "seed" and set(v.agents.values()) == {"done"}
    assert v.counts["nodes"] > 0 and v.settings == SEED_SETTINGS
    assert v.settings["include_kegg"] is False  # the release was built without KEGG


def test_seed_is_idempotent(store, snapshot_zip):
    seed_alzheimer(store, snapshot_zip, None)
    assert len(store.versions(DID)) == 1


def test_new_version_increments_and_is_active(store):
    v2 = store.new_version(DID, "Test disease", {"a": 1}, 1, "user")
    assert v2.version == 2 and v2.status == "queued"
    assert store.active(DID).version == 2
    assert store.default_version(DID).version == 1


def test_events_resume_after_seq(store):
    store.new_version(DID, "Test disease", {}, 1, "user")
    for i in range(3):
        assert store.append_event(DID, 2, {"i": i}) == i + 1
    assert [e["seq"] for e in store.events(DID, 2, after=1)] == [2, 3]


def test_store_marks_interrupted_on_open(store):
    v2 = store.new_version(DID, "Test disease", {}, 1, "user")
    v2.status = "running"
    store.save(v2)
    store.save_discovery({"id": "d1", "disease_id": DID, "status": "running"})
    again = RunStore(store.root)
    got = again.get(DID, 2)
    assert got.status == "failed" and "interrupted" in got.error
    assert again.discovery("d1")["status"] == "failed"


def test_kb_loads_and_caches(store):
    assert store.kb(DID, 1) is store.kb(DID, 1)


def test_kb_cache_keeps_at_most_four(store, snapshot_zip):
    import shutil
    for n in range(2, 7):
        m = store.new_version(DID, "Test disease", {}, 1, "user")
        shutil.copy(snapshot_zip, store.snapshot_path(DID, n))
    first = store.kb(DID, 1)
    for n in range(2, 7):
        store.kb(DID, n)
    assert store.kb(DID, 1) is not first


def test_snapshot_exposes_sources(snapshot_zip):
    snap = load_snapshot(snapshot_zip)
    assert snap.sources["opentargets"]["disease"]["id"] == DID
    assert set(snap.sources) == {"opentargets", "string", "reactome", "pubmed_counts"}


def test_discoveries_and_counters(store):
    store.save_discovery({"id": "a", "disease_id": DID, "created_at": "2026-01-01", "big": [1]})
    store.save_discovery({"id": "b", "disease_id": "X", "created_at": "2026-01-02", "big": [1]})
    assert [d["id"] for d in store.discoveries()] == ["b", "a"]
    assert [d["id"] for d in store.discoveries(DID)] == ["a"]
    assert "big" not in store.discoveries()[0]
    assert store.discoveries()[0]["n_cards"] == 0
    store.save_discovery({"id": "c", "disease_id": DID, "created_at": "2026-01-03",
                          "focus": {"n_cards": 2}, "result": {"cards": [{}, {}]}})
    top = store.discoveries()[0]
    assert top["n_cards"] == 2 and top["focus"] == {"n_cards": 2}
    assert store.counter("runs", "2026-01-01") == 0
    assert store.incr("runs", "2026-01-01") == 1 and store.incr("runs", "2026-01-01") == 2


def test_remote_push_after_writes(tmp_path, snapshot_zip):
    class R:
        def __init__(self): self.pushed = []
        def pull(self, root): pass
        def push(self, paths): self.pushed.append(list(paths))
    r = R()
    s = RunStore(tmp_path / "s2", remote=r)
    seed_alzheimer(s, snapshot_zip, None)
    s.incr("runs", "d")
    assert len(r.pushed) >= 2
    flat = [p.name for batch in r.pushed for p in batch]
    assert flat.index("snapshot.zip") < flat.index("meta.json")


def test_events_skip_a_partly_written_last_line(store):
    store.new_version(DID, "Test disease", {}, 1, "user")
    store.append_event(DID, 2, {"i": 0})
    path = store.version_dir(DID, 2) / "events.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write('{"i": 1, "se')  # another process is still writing this line
    assert [e["seq"] for e in store.events(DID, 2)] == [1]


def test_store_without_sweep_keeps_live_versions(store):
    v2 = store.new_version(DID, "Test disease", {}, 1, "user")
    v2.status = "running"
    store.save(v2)
    assert RunStore(store.root, sweep=False).get(DID, 2).status == "running"


def test_append_after_a_partial_tail_starts_clean(store):
    store.new_version(DID, "Test disease", {}, 1, "user")
    store.append_event(DID, 2, {"i": 0})
    path = store.version_dir(DID, 2) / "events.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write('{"i": 1, "se')  # a writer died mid-line
    assert store.append_event(DID, 2, {"i": 2}) == 2
    assert [(e["i"], e["seq"]) for e in store.events(DID, 2)] == [(0, 1), (2, 2)]


def test_events_skip_an_undecodable_line(store):
    store.new_version(DID, "Test disease", {}, 1, "user")
    store.append_event(DID, 2, {"i": 0})
    path = store.version_dir(DID, 2) / "events.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write("not json\n")
    store.append_event(DID, 2, {"i": 1})
    assert [e["i"] for e in store.events(DID, 2)] == [0, 1]


def test_new_version_records_changes_as_old_new_pairs(store):
    v2 = store.new_version(DID, "Test disease", {"max_seeds": 100}, 1, "user")
    assert v2.changed == {"max_seeds": [SEED_SETTINGS["max_seeds"], 100]}
    v3 = store.new_version(DID, "Test disease", {"max_seeds": 100}, None, "user")
    assert v3.changed == {}


def test_interrupted_discovery_gets_a_finished_event(store):
    from alzgraph.api.store import INTERRUPTED
    store.save_discovery({"id": "d2", "disease_id": DID, "status": "running", "events": [
        {"type": "step", "step": "candidates", "status": "running", "seq": 1}]})
    doc = RunStore(store.root).discovery("d2")
    assert doc["events"][-1] == {"type": "finished", "status": "failed", "error": INTERRUPTED,
                                 "seq": 2}


def test_interrupted_version_fails_its_unfinished_agents(store):
    v2 = store.new_version(DID, "Test disease", {}, 1, "user")
    v2.status = "running"
    v2.agents = {"opentargets": "done", "string": "running", "pathways": "queued",
                 "pubmed": "queued"}
    store.save(v2)
    got = RunStore(store.root).get(DID, 2)
    assert got.agents == {"opentargets": "done", "string": "failed", "pathways": "failed",
                          "pubmed": "failed"}
