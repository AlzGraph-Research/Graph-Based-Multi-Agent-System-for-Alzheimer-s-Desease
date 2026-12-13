import json

import pytest
from fastapi.testclient import TestClient

from alzgraph.api import routes_collect
from alzgraph.api.app import create_app
from alzgraph.api.store import SEED_SETTINGS
from alzgraph.api.worker import CollectionQueue, ProcessMode
from alzgraph.pipeline.settings import CollectSettings
from tests.conftest import DID
from tests.pipeline.test_collect import calls, fake_steps  # noqa: F401 - fixtures

URL = f"/api/runs/{DID}/fetch-more"
SID = {"X-Session-Id": "3f2b8c1e-0000-4000-8000-000000000002"}
LIMIT_TEXT = "Today's run limit for the public demo is reached. Try again after 00:00 UTC."


@pytest.fixture
def app(cfg, store):
    queue = CollectionQueue(store, None, mode=ProcessMode.INLINE)
    app = create_app(cfg, store, collect_queue=queue)
    queue.limits = app.state.limits
    return app


@pytest.fixture
def c(app):
    return TestClient(app)


# -- new versions -------------------------------------------------------------------------
def test_fetch_more_new_version_has_changed_diff(app, c, fake_steps, calls):
    before = app.state.limits.runs.remaining()
    default = CollectSettings()
    r = c.post(URL, json={"agent": "string", "params": {"partners_per_seed": 25}})
    assert r.status_code == 202, r.text
    meta = r.json()
    assert meta["version"] == 2 and meta["status"] == "queued"
    assert meta["trigger"] == "fetch_more" and meta["parent"] == 1
    assert meta["changed"] == {"partners_per_seed": [default.partners_per_seed, 25]}
    assert meta["settings"] == {**SEED_SETTINGS, "partners_per_seed": 25}
    assert app.state.limits.runs.remaining() == before - 1

    # the queued version runs, reuses Open Targets from v1 (only its snapshot is there)
    out = app.state.collect.run_next()
    assert out.status == "done", out.error
    assert "opentargets" not in calls and "string" in calls
    assert app.state.store.default_version(DID).version == 2


def test_fetch_more_rejects_foreign_param(app, c):
    r = c.post(URL, json={"agent": "string", "params": {"max_seeds": 100}})
    assert r.status_code == 400
    assert "max_seeds" in r.json()["detail"]
    assert len(app.state.store.versions(DID)) == 1


@pytest.mark.parametrize("body", [
    {"agent": "chembl", "params": {}},
    {"agent": "string", "params": {"partners_per_seed": 1000}},
    {"agent": "string", "params": {"partners_per_seed": "many"}},
    {"agent": "pathways", "params": {"include_kegg": "yes"}},
    {"agent": "pathways", "params": {"refresh": 1}},
    {"agent": "pubmed", "params": {}},                       # nothing would change
    {"agent": "opentargets", "params": {"max_seeds": CollectSettings().max_seeds}},
    {"agent": "pathways", "params": {"refresh": False}},
    {"agent": "string", "params": {}, "gene": "P0"},          # a gene is pubmed-only
    {"agent": "pubmed", "params": {"papers_per_gene": 9}, "gene": "P0"},
])
def test_fetch_more_invalid_requests_are_400(app, c, body):
    before = app.state.limits.runs.remaining()
    r = c.post(URL, json=body, headers=SID)
    assert r.status_code == 400, r.text
    assert isinstance(r.json()["detail"], str)
    assert app.state.limits.runs.remaining() == before
    assert len(app.state.store.versions(DID)) == 1


def test_fetch_more_refresh_is_recorded_as_changed(app, c):
    r = c.post(URL, json={"agent": "pathways", "params": {"refresh": True}})
    assert r.status_code == 202
    assert r.json()["changed"] == {"refresh": [False, True]}
    assert "refresh" not in r.json()["settings"]


def test_fetch_more_unknown_disease_404(c):
    r = c.post("/api/runs/MONDO_NOPE/fetch-more",
               json={"agent": "string", "params": {"partners_per_seed": 25}})
    assert r.status_code == 404


def test_fetch_more_while_another_version_is_active_409(app, c):
    body = {"agent": "string", "params": {"partners_per_seed": 25}}
    assert c.post(URL, json=body).status_code == 202
    before = app.state.limits.runs.remaining()
    r = c.post(URL, json={"agent": "pubmed", "params": {"papers_per_gene": 9}})
    assert r.status_code == 409
    assert "v2" in r.json()["detail"]
    assert app.state.limits.runs.remaining() == before
    assert len(app.state.store.versions(DID)) == 2


def test_fetch_more_without_done_version_409(app, c):
    store = app.state.store
    meta = store.new_version("MONDO_0007739", "Huntington disease", {}, None, "user")
    meta.status = "failed"
    store.save(meta)
    r = c.post("/api/runs/MONDO_0007739/fetch-more",
               json={"agent": "string", "params": {"partners_per_seed": 25}})
    assert r.status_code == 409


def test_fetch_more_daily_run_limit_429(app, c):
    for _ in range(3):
        assert app.state.limits.runs.take()
    r = c.post(URL, json={"agent": "string", "params": {"partners_per_seed": 25}})
    assert r.status_code == 429 and r.json() == {"detail": LIMIT_TEXT}
    assert len(app.state.store.versions(DID)) == 1


# -- targeted PubMed search ---------------------------------------------------------------
PAPERS = [{"pmid": "1", "title": "already in v1", "abstract": "a"},
          {"pmid": "101", "title": "new one", "abstract": "b"},
          {"pmid": "102", "title": "new two", "abstract": "c"}]


@pytest.fixture
def searched(monkeypatch):
    seen = []

    def fake(gene, topic, disease_name, k=5, strict=False, disease_query=None):
        seen.append((gene, topic, disease_name, k, strict))
        return [dict(p) for p in PAPERS]

    monkeypatch.setattr(routes_collect, "search_literature", fake)
    return seen


def _target(c, gene="P0", headers=SID):
    return c.post(URL, json={"agent": "pubmed", "params": {}, "gene": gene}, headers=headers)


def test_targeted_pubmed_adds_papers_without_new_version(app, c, searched):
    store, limits = app.state.store, app.state.limits
    kb_before = store.kb(DID, 1)  # cached before the search
    assert [p["pmid"] for p in kb_before.evidence["P0"]["papers"]] == ["1"]
    vdir = store.version_dir(DID, 1)
    snapshot = store.snapshot_path(DID, 1).read_bytes()
    meta = (vdir / "meta.json").read_bytes()
    questions, runs = limits.questions.remaining(), limits.runs.remaining()

    r = _target(c)
    assert r.status_code == 200 and r.json() == {"added": 2}
    assert searched[0][0] == "P0" and searched[0][2] == "Test disease" and searched[0][4]

    # the done version is untouched; the additions live next to it
    assert len(store.versions(DID)) == 1
    assert store.snapshot_path(DID, 1).read_bytes() == snapshot
    assert (vdir / "meta.json").read_bytes() == meta
    extra = json.loads((vdir / "evidence_extra.json").read_text(encoding="utf-8"))
    assert [p["pmid"] for p in extra["P0"]] == ["101", "102"]
    assert [p["pmid"] for p in store.kb(DID, 1).evidence["P0"]["papers"]] == ["1", "101", "102"]

    assert limits.questions.remaining() == questions - 1
    assert limits.runs.remaining() == runs

    # the same papers again add nothing
    assert _target(c).json() == {"added": 0}
    extra = json.loads((vdir / "evidence_extra.json").read_text(encoding="utf-8"))
    assert [p["pmid"] for p in extra["P0"]] == ["101", "102"]


def test_targeted_pubmed_for_gene_without_evidence(app, c, searched):
    assert _target(c, gene="S3").json() == {"added": 3}
    ev = app.state.store.kb(DID, 1).evidence["S3"]
    assert [p["pmid"] for p in ev["papers"]] == ["1", "101", "102"]


def test_targeted_pubmed_extras_are_pushed(app, c, searched):
    pushed = []

    class Remote:
        def pull(self, root):
            pass

        def push(self, paths):
            pushed.extend(paths)

    app.state.store.remote = Remote()
    _target(c)
    assert app.state.store.version_dir(DID, 1) / "evidence_extra.json" in pushed


def test_targeted_pubmed_unknown_gene_400(app, c, searched):
    q = app.state.limits.questions.remaining()
    for gene in ("NOT_A_GENE", "R-HSA-1", DID, ""):
        assert _target(c, gene=gene).status_code == 400
    assert searched == [] and app.state.limits.questions.remaining() == q


def test_targeted_pubmed_needs_session_id(c, searched):
    r = _target(c, headers={})
    assert r.status_code == 400 and r.json() == {"detail": "missing session id"}


def test_targeted_pubmed_session_and_daily_limits(app, c, searched, cfg):
    statuses = [_target(c).json() for _ in range(cfg.session_limit + 1)]
    assert all("added" in s for s in statuses[:-1])
    assert statuses[-1] == {"status": "session", "result": None,
                            "message": f"You have used this session's {cfg.session_limit} "
                                       f"questions."}
    while app.state.limits.questions.take():
        pass
    other = {"X-Session-Id": "3f2b8c1e-0000-4000-8000-000000000003"}
    assert _target(c, headers=other).json() == {
        "status": "daily", "result": None,
        "message": "Today's question limit for the public demo is reached. "
                   "Try again after 00:00 UTC."}


def test_targeted_pubmed_network_error_502(app, c, monkeypatch):
    def down(gene, topic, disease_name, k=5, strict=False, disease_query=None):
        raise ConnectionError("no route to eutils")

    monkeypatch.setattr(routes_collect, "search_literature", down)
    r = _target(c)
    assert r.status_code == 502
    assert "PubMed" in r.json()["detail"] and "eutils" not in r.json()["detail"]
    assert not (app.state.store.version_dir(DID, 1) / "evidence_extra.json").exists()


# -- fix round 1 --------------------------------------------------------------------------
def test_targeted_papers_carry_forward_to_a_fetch_more_version(app, c, searched, fake_steps):
    store = app.state.store
    assert _target(c).json() == {"added": 2}
    assert c.post(URL, json={"agent": "pubmed",
                             "params": {"papers_per_gene": 9}}).status_code == 202
    out = app.state.collect.run_next()
    assert out.status == "done", out.error
    assert store.default_version(DID).version == 2
    pmids = [p["pmid"] for p in store.kb(DID, 2).evidence["P0"]["papers"]]
    assert "101" in pmids and "102" in pmids
    assert store.extra_evidence(DID, 2) == store.extra_evidence(DID, 1)


def test_targeted_pubmed_502_spends_no_question(app, c, monkeypatch):
    def down(gene, topic, disease_name, k=5, strict=False, disease_query=None):
        raise ConnectionError("no route")

    monkeypatch.setattr(routes_collect, "search_literature", down)
    q = app.state.limits.questions.remaining()
    assert _target(c).status_code == 502
    assert app.state.limits.questions.remaining() == q
    assert app.state.limits.gate.session_remaining(app.state.sessions.get(SID["X-Session-Id"])) \
        == app.state.limits.gate.session_limit


def test_targeted_pubmed_daily_slot_gone_meanwhile(app, c, monkeypatch):
    limits = app.state.limits

    def racing(gene, topic, disease_name, k=5, strict=False, disease_query=None):
        while limits.questions.take():  # other requests use the last slots meanwhile
            pass
        return [dict(p) for p in PAPERS]

    monkeypatch.setattr(routes_collect, "search_literature", racing)
    assert _target(c).json()["status"] == "daily"
    assert not (app.state.store.version_dir(DID, 1) / "evidence_extra.json").exists()


def test_targeted_pubmed_gene_with_enough_papers_400(app, c, searched, monkeypatch):
    monkeypatch.setattr(routes_collect, "TARGETED_MAX", 1)  # P0 already has 1 paper
    q = app.state.limits.questions.remaining()
    r = _target(c)
    assert r.status_code == 400 and "P0" in r.json()["detail"]
    assert searched == [] and app.state.limits.questions.remaining() == q


def test_targeted_pubmed_unreadable_extras_are_not_overwritten(app, c, searched):
    path = app.state.store.version_dir(DID, 1) / "evidence_extra.json"
    path.write_text("{not json", encoding="utf-8")
    q = app.state.limits.questions.remaining()
    r = _target(c)
    assert r.status_code == 503 and "papers" in r.json()["detail"]
    assert path.read_text(encoding="utf-8") == "{not json"
    assert searched == [] and app.state.limits.questions.remaining() == q
    # the version still loads, without the unreadable additions
    assert [p["pmid"] for p in app.state.store.kb(DID, 1).evidence["P0"]["papers"]] == ["1"]


def test_foreign_param_is_400_even_while_a_run_is_active(app, c):
    assert c.post(URL, json={"agent": "string",
                             "params": {"partners_per_seed": 25}}).status_code == 202
    r = c.post(URL, json={"agent": "string", "params": {"max_seeds": 100}})
    assert r.status_code == 400


def test_settings_schema_lists_each_agents_fields_ranges_and_reruns(c):
    r = c.get("/api/settings/schema")
    assert r.status_code == 200
    body = r.json()
    assert body["fetch_more"] == {"opentargets": ["max_seeds", "seed_min_score"],
                                  "string": ["partners_per_seed", "string_min_score"],
                                  "pathways": ["include_kegg", "refresh"],
                                  "pubmed": ["papers_per_gene"]}
    assert body["ranges"]["partners_per_seed"] == {"min": 5, "max": 50, "type": "int"}
    assert body["ranges"]["seed_min_score"]["type"] == "float"
    assert body["defaults"] == CollectSettings().to_dict()
    assert body["reruns"]["string"][:3] == ["string", "pathways", "pubmed"]
    assert body["reruns"]["pubmed"] == ["evidence", "snapshot"]
