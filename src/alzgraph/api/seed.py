"""Seed an empty store with the pinned Alzheimer release snapshot and findings."""
from alzgraph.app import data

from .store import RunStore, VersionMeta, seed_alzheimer

ALZHEIMER_ID = "MONDO_0004975"


def _name(url: str) -> str:
    return url.rsplit("/", 1)[-1]


def ensure_seeded(store: RunStore, fetch=data.fetch_pinned) -> VersionMeta:
    """Return the Alzheimer v1, downloading (checksummed) and seeding it if it is missing."""
    existing = store.get(ALZHEIMER_ID, 1)
    if existing is not None:
        return existing
    cache = data.cache_dir()
    snapshot = fetch(data.SNAPSHOT_URL, data.SNAPSHOT_SHA256, cache / _name(data.SNAPSHOT_URL))
    findings = None
    if data.FINDINGS_URL is not None and data.FINDINGS_SHA256 is not None:
        findings = fetch(data.FINDINGS_URL, data.FINDINGS_SHA256,
                         cache / _name(data.FINDINGS_URL))
    return seed_alzheimer(store, snapshot, findings)
