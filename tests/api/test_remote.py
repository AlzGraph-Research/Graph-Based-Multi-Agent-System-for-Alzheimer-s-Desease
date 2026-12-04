"""HFDatasetRemote against a fake HfApi (no network)."""
import logging
from types import SimpleNamespace

import pytest

from alzgraph.api.remote import HFDatasetRemote
from alzgraph.api.store import RunStore


class FakeApi:
    def __init__(self, fail=False, private=True):
        self.fail = fail
        self.private = private
        self.repos = []
        self.commits = []

    def repo_info(self, repo_id, repo_type=None):
        assert repo_type == "dataset"
        return SimpleNamespace(private=self.private)

    def create_repo(self, repo_id, **kw):
        self.repos.append((repo_id, kw))

    def create_commit(self, repo_id, operations, **kw):
        if self.fail:
            raise RuntimeError("hub down")
        self.commits.append((repo_id, sorted(op.path_in_repo for op in operations), kw))


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "root"
    (r / "runs" / "D" / "v1").mkdir(parents=True)
    for name in ("a.json", "b.json", "runs/D/v1/meta.json"):
        (r / name).write_text("{}", encoding="utf-8")
    return r


def _remote(api, root, downloads=None):
    def download(**kw):
        (downloads if downloads is not None else []).append(kw)
    rem = HFDatasetRemote("org/ds", "tok", api=api, interval=3600, download=download)
    rem.pull(root)
    return rem


def test_pull_downloads_dataset_snapshot_into_root(root):
    calls = []
    rem = _remote(FakeApi(), root, calls)
    assert calls == [{"repo_id": "org/ds", "repo_type": "dataset", "local_dir": str(root),
                      "token": "tok"}]
    rem.close()


def test_pull_failure_is_logged_not_raised(root, caplog):
    def download(**kw):
        raise RuntimeError("no such repo")
    rem = HFDatasetRemote("org/ds", "tok", api=FakeApi(), interval=3600, download=download)
    with caplog.at_level(logging.WARNING):
        rem.pull(root)
    assert "pull failed" in caplog.text
    rem.close()


def test_several_pushes_make_one_private_commit_on_close(root):
    api = FakeApi()
    rem = _remote(api, root)
    rem.push([root / "a.json"])
    rem.push([root / "b.json", root / "runs/D/v1/meta.json"])
    rem.push([root / "a.json"])
    assert api.commits == []
    rem.close()
    assert len(api.commits) == 1
    repo_id, paths, kw = api.commits[0]
    assert repo_id == "org/ds" and kw["repo_type"] == "dataset"
    assert paths == ["a.json", "b.json", "runs/D/v1/meta.json"]


def test_dataset_is_created_private(root):
    api = FakeApi()
    rem = _remote(api, root)
    rem.push([root / "a.json"])
    rem.close()
    assert api.repos and all(kw["private"] is True and kw["repo_type"] == "dataset"
                             and kw["exist_ok"] is True for _, kw in api.repos)


def test_background_flush_batches(root):
    api = FakeApi()
    rem = HFDatasetRemote("org/ds", "tok", api=api, interval=0.05, download=lambda **kw: None)
    rem.pull(root)
    rem.push([root / "a.json"])
    rem.push([root / "b.json"])
    import time
    deadline = time.time() + 5
    while not api.commits and time.time() < deadline:
        time.sleep(0.02)
    rem.close()
    assert api.commits and api.commits[0][1] == ["a.json", "b.json"]


def test_push_failure_is_swallowed_and_retried(root, caplog):
    api = FakeApi(fail=True)
    rem = _remote(api, root)
    rem.push([root / "a.json"])
    with caplog.at_level(logging.WARNING):
        rem.flush()
    assert "push failed" in caplog.text and api.commits == []
    api.fail = False
    rem.close()
    assert api.commits[0][1] == ["a.json"]


def test_close_is_idempotent_and_push_after_close_is_ignored(root):
    api = FakeApi()
    rem = _remote(api, root)
    rem.close()
    rem.close()
    rem.push([root / "a.json"])
    assert api.commits == []


def test_store_writes_go_through_the_remote(tmp_path):
    api = FakeApi()
    rem = HFDatasetRemote("org/ds", "tok", api=api, interval=3600, download=lambda **kw: None)
    store = RunStore(tmp_path / "s", remote=rem)
    store.incr("runs", "2026-12-04")
    store.incr("runs", "2026-12-04")
    rem.close()
    assert [c[1] for c in api.commits] == [["counters.json"]]


def test_public_dataset_is_refused(root, caplog):
    api = FakeApi(private=False)
    rem = _remote(api, root)
    rem.push([root / "a.json"])
    with caplog.at_level(logging.ERROR):
        rem.flush()
        rem.flush()
    assert api.commits == []
    assert caplog.text.count("not private") == 1
    api.private = True
    rem.close()
    assert api.commits[0][1] == ["a.json"]


def test_flush_before_pull_keeps_pending(root):
    api = FakeApi()
    rem = HFDatasetRemote("org/ds", "tok", api=api, interval=3600, download=lambda **kw: None)
    rem.push([root / "a.json"])
    rem.flush()
    rem.pull(root)
    rem.close()
    assert api.commits[0][1] == ["a.json"]


def test_unreadable_file_is_retried(root):
    api = FakeApi()
    rem = _remote(api, root)
    missing = root / "later.json"
    rem.push([missing, root / "a.json"])
    rem.flush()
    assert api.commits[0][1] == ["a.json"]
    missing.write_text("{}", encoding="utf-8")
    rem.close()
    assert api.commits[1][1] == ["later.json"]


def test_background_thread_survives_a_crashing_flush(root, monkeypatch):
    import time
    api = FakeApi()
    rem = HFDatasetRemote("org/ds", "tok", api=api, interval=0.02, download=lambda **kw: None)
    rem.pull(root)
    real, crashes = rem.flush, []

    def flaky():
        if len(crashes) < 2:
            crashes.append(1)
            raise RuntimeError("boom")
        real()
    monkeypatch.setattr(rem, "flush", flaky)
    rem.push([root / "a.json"])
    deadline = time.time() + 5
    while not api.commits and time.time() < deadline:
        time.sleep(0.02)
    assert rem._thread.is_alive() and api.commits
    monkeypatch.undo()
    rem.close()
