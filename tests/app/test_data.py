import hashlib
from pathlib import Path

import pytest
import requests

from alzgraph.app import data
from alzgraph.app.data import DownloadError, fetch_pinned

BODY = b"abc"
SHA = hashlib.sha256(BODY).hexdigest()


class FakeResp:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self.body), 2):
            yield self.body[i:i + 2]


def _get(body):
    return lambda url, **kw: FakeResp(body)


def _boom(url, **kw):
    raise AssertionError("get must not be called")


def test_fetch_pinned_downloads_and_verifies(tmp_path):
    dest = tmp_path / "a.bin"
    assert fetch_pinned("u", SHA, dest, get=_get(BODY)) == dest
    assert dest.read_bytes() == BODY


def test_fetch_pinned_reuses_valid_cached_file(tmp_path):
    dest = tmp_path / "a.bin"
    fetch_pinned("u", SHA, dest, get=_get(BODY))
    assert fetch_pinned("u", SHA, dest, get=_boom) == dest


def test_fetch_pinned_sha_mismatch(tmp_path):
    dest = tmp_path / "a.bin"
    with pytest.raises(DownloadError):
        fetch_pinned("u", SHA, dest, get=_get(b"xyz"))
    assert not dest.exists()
    assert not list(tmp_path.glob("*.part"))


def test_fetch_pinned_too_large(tmp_path):
    dest = tmp_path / "a.bin"
    with pytest.raises(DownloadError):
        fetch_pinned("u", SHA, dest, max_bytes=2, get=_get(BODY))
    assert not dest.exists()
    assert not list(tmp_path.glob("*.part"))


def test_fetch_pinned_failure_leaves_no_file(tmp_path):
    dest = tmp_path / "a.bin"

    def bad(url, **kw):
        raise requests.ConnectionError("down")

    with pytest.raises(DownloadError):
        fetch_pinned("u", SHA, dest, get=bad)
    assert not dest.exists()
    assert not (tmp_path / "a.bin.part").exists()


def test_fetch_pinned_replaces_corrupt_cache(tmp_path):
    dest = tmp_path / "a.bin"
    dest.write_bytes(b"corrupt")
    fetch_pinned("u", SHA, dest, get=_get(BODY))
    assert dest.read_bytes() == BODY


def test_snapshot_path_env_override(monkeypatch, tmp_path):
    monkeypatch.setenv("ALZGRAPH_SNAPSHOT", str(tmp_path / "s.zip"))
    assert data.snapshot_path() == tmp_path / "s.zip"


def test_findings_path_none_without_pin(monkeypatch):
    monkeypatch.setattr(data, "FINDINGS_SHA256", None)
    monkeypatch.setattr(data, "FINDINGS_URL", None)
    monkeypatch.delenv("ALZGRAPH_FINDINGS", raising=False)
    assert data.findings_path() is None


def test_findings_match_snapshot():
    class F:
        snapshot_sha256 = "abc"

    assert data.findings_match_snapshot(F(), "abc") is True
    assert data.findings_match_snapshot(F(), "def") is False


def test_findings_pin_matches_local_release_file():
    local = Path(__file__).resolve().parents[2] / "dist" / Path(data.FINDINGS_URL).name
    if not local.exists():
        pytest.skip(f"local findings file not found at {local}")
    assert data.sha256_file(local) == data.FINDINGS_SHA256
