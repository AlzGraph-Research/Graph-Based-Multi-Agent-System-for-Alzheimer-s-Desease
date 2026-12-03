import pytest

from alzgraph.api.store import RunStore, seed_alzheimer
from alzgraph.snapshot import export_snapshot


@pytest.fixture
def snapshot_zip(tiny_work, tmp_path):
    return export_snapshot(tiny_work, tmp_path / "dist")


@pytest.fixture
def store(tmp_path, snapshot_zip):
    s = RunStore(tmp_path / "store")
    seed_alzheimer(s, snapshot_zip, None)
    return s


@pytest.fixture
def cfg(tmp_path):
    from alzgraph.api.config import ApiConfig
    return ApiConfig(data_root=tmp_path / "store", static_dir=None, session_limit=5,
                     daily_limit=20, daily_runs=3, hf_dataset=None, hf_token=None)


@pytest.fixture
def client(cfg, store):
    from fastapi.testclient import TestClient

    from alzgraph.api.app import create_app
    return TestClient(create_app(cfg, store))
