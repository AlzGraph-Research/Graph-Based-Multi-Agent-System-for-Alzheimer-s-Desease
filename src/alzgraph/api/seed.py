"""Seed an empty store with the pinned Alzheimer release snapshot and findings, then (in the
background) Alzheimer v2 with KEGG pathways and one default discovery on it.

Every step is idempotent: a restart adds nothing that is already there. A failed v2 (KEGG
needs the network) leaves v1 the default and is retried in place once per start.
"""
import dataclasses
import logging

from alzgraph.app import data
from alzgraph.discovery.schemas import Focus
from alzgraph.pipeline.settings import CollectSettings

from .store import SEED_SETTINGS, RunStore, VersionMeta, seed_alzheimer

logger = logging.getLogger(__name__)

ALZHEIMER_ID = "MONDO_0004975"
# a default discovery that failed this often is not retried at the next start
MAX_DEFAULT_FAILURES = 2


def _name(url: str) -> str:
    return url.rsplit("/", 1)[-1]


def ensure_seeded(store: RunStore, fetch=data.fetch_pinned, queue=None,
                  jobs=None) -> VersionMeta:
    """Return the Alzheimer v1, downloading (checksummed) and seeding it if it is missing.

    With `queue` (a CollectionQueue), also queue the KEGG v2 as a seed job; with `jobs`,
    start the default discovery on v2 once it is done. Neither blocks: both run in the
    background (synchronously only with an INLINE queue driven by the caller and run_sync
    jobs, in tests)."""
    v1 = store.get(ALZHEIMER_ID, 1)
    if v1 is None:
        cache = data.cache_dir()
        snapshot = fetch(data.SNAPSHOT_URL, data.SNAPSHOT_SHA256,
                         cache / _name(data.SNAPSHOT_URL))
        findings = None
        if data.FINDINGS_URL is not None and data.FINDINGS_SHA256 is not None:
            findings = fetch(data.FINDINGS_URL, data.FINDINGS_SHA256,
                             cache / _name(data.FINDINGS_URL))
        v1 = seed_alzheimer(store, snapshot, findings)
    v1 = backfill_v1_settings(store, v1.disease_id)
    if queue is not None:
        seed_kegg_version(store, v1, queue, jobs)
    return v1


def backfill_v1_settings(store: RunStore, disease_id: str) -> VersionMeta:
    """A v1 seeded before settings were recorded has settings {} (which would read as the
    defaults, KEGG included): record the release's settings. Metadata only: the snapshot is
    never touched."""
    v1 = store.get(disease_id, 1)
    if v1 is not None and v1.trigger == "seed" and not v1.settings:
        v1 = dataclasses.replace(v1, settings=dict(SEED_SETTINGS))
        store.save(v1, push=False)
        store.push_meta(disease_id, 1)  # the snapshot is unchanged: never pushed again
        logger.info("recorded the release settings of %s v1", disease_id)
    return v1


def _seed_versions(store: RunStore, disease_id: str) -> list[VersionMeta]:
    return [m for m in store.versions(disease_id) if m.trigger == "seed" and m.parent == 1]


def seed_kegg_version(store: RunStore, v1: VersionMeta, queue, jobs=None) -> None:
    """Queue the KEGG v2 (trigger "seed", parent 1) built on v1's sources, retry it in place
    when it failed, or, when it is done, make sure it has its default discovery."""
    did = v1.disease_id
    before = CollectSettings.from_dict(v1.settings)
    if before.include_kegg:
        return  # v1 already has KEGG
    seeds = _seed_versions(store, did)
    current = seeds[-1] if seeds else None
    then = (lambda meta: seed_discovery(store, jobs, meta)) if jobs is not None else None
    if current is not None and current.status == "done":
        if then is not None:
            then(current)
        return
    if current is not None and current.status != "failed":
        return  # still queued or running

    def make() -> VersionMeta:
        if current is not None:
            logger.info("retrying the KEGG seed version %s v%s", did, current.version)
            return store.requeue(did, current.version)
        after = dataclasses.replace(before, include_kegg=True)
        return store.new_version(did, v1.disease_name, after.to_dict(), 1, "seed",
                                 changed=before.diff(after))

    meta = queue.enqueue_seed(did, make, then)
    if meta is None:
        logger.info("%s has an active version; the KEGG seed version waits for the next "
                    "start", did)
    else:
        logger.info("queued the KEGG seed version %s v%s (no run slot taken)",
                    did, meta.version)


def seed_discovery(store: RunStore, jobs, meta: VersionMeta) -> None:
    """Start one default discovery (`Focus()`) on a done seed version that has none yet (a
    failed one is retried, up to MAX_DEFAULT_FAILURES failures). It runs outside the public
    limits."""
    if meta.status != "done":
        logger.warning("the KEGG seed version %s v%s failed (%s); v%s stays the default",
                       meta.disease_id, meta.version, meta.error, meta.parent)
        return
    if jobs.has_discovery(meta.disease_id, meta.version):
        return
    failed = jobs.failed_default_discoveries(meta.disease_id, meta.version)
    if failed >= MAX_DEFAULT_FAILURES:
        logger.warning("the default discovery on %s v%s failed %s times; it is not started "
                       "again", meta.disease_id, meta.version, failed)
        return
    if jobs.start_unmetered(meta.disease_id, meta.version, Focus()):
        logger.info("started the default discovery on %s v%s (startup seed, outside the "
                    "public limits)", meta.disease_id, meta.version)
    else:
        logger.info("no LLM is configured: %s v%s gets no default discovery",
                    meta.disease_id, meta.version)
