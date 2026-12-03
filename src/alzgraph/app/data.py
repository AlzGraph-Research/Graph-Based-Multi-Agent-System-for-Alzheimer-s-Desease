"""Pinned, checksummed data downloads for the research app."""
import hashlib
import os
from pathlib import Path

import requests

SNAPSHOT_URL = ("https://github.com/AlzGraph-Research/Graph-Based-Multi-Agent-System-for-"
                "Alzheimer-s-Desease/releases/download/data-alzheimer-2026-12-02/"
                "snapshot-MONDO_0004975-2026-12-02.zip")
SNAPSHOT_SHA256 = "0e2dacd6bf21ff426eb352572ada2c6c591d6a6c36ef7869fb2ae297d7d671e5"
FINDINGS_URL: str | None = ("https://github.com/AlzGraph-Research/Graph-Based-Multi-Agent-System-for-"
                            "Alzheimer-s-Desease/releases/download/findings-alzheimer-2026-12-03/"
                            "findings-MONDO_0004975-2026-12-03.json")
FINDINGS_SHA256: str | None = "1ec83b638f50fd0dc2f472e9d837e755b8f02fe6910a12d93b470861d75235de"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024


class DownloadError(Exception):
    pass


def cache_dir() -> Path:
    d = Path(os.environ.get("ALZGRAPH_APP_CACHE") or Path.home() / ".cache" / "alzgraph")
    d.mkdir(parents=True, exist_ok=True)
    return d


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch_pinned(url: str, sha256: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES,
                 get=requests.get) -> Path:
    dest = Path(dest)
    if dest.exists():
        if sha256_file(dest) == sha256:
            return dest
        dest.unlink()
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    try:
        h = hashlib.sha256()
        total = 0
        with get(url, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    total += len(chunk)
                    if total > max_bytes:
                        raise DownloadError(f"download exceeds the {max_bytes} byte limit")
                    h.update(chunk)
                    f.write(chunk)
        if h.hexdigest() != sha256:
            raise DownloadError("downloaded file does not match its pinned sha256")
        os.replace(part, dest)
    except DownloadError:
        part.unlink(missing_ok=True)
        raise
    except Exception as e:
        part.unlink(missing_ok=True)
        raise DownloadError(f"download failed: {type(e).__name__}") from None
    return dest


def snapshot_path() -> Path:
    override = os.environ.get("ALZGRAPH_SNAPSHOT")
    if override:
        return Path(override)
    return fetch_pinned(SNAPSHOT_URL, SNAPSHOT_SHA256,
                        cache_dir() / SNAPSHOT_URL.rsplit("/", 1)[-1])


def findings_match_snapshot(findings, expected_sha: str) -> bool:
    return getattr(findings, "snapshot_sha256", None) == expected_sha


def findings_path() -> Path | None:
    override = os.environ.get("ALZGRAPH_FINDINGS")
    if override:
        return Path(override)
    if FINDINGS_SHA256 is None or FINDINGS_URL is None:
        return None
    return fetch_pinned(FINDINGS_URL, FINDINGS_SHA256,
                        cache_dir() / FINDINGS_URL.rsplit("/", 1)[-1])
