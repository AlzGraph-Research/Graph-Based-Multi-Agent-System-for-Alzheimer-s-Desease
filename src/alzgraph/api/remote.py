"""Sync the run store with a private Hugging Face dataset.

Pushes are queued and sent as one commit per flush (every `interval` seconds and on close),
so a discovery makes a few commits rather than one per file. Hub errors are logged, never
raised into request handlers. The dataset is always private: it holds KEGG data.
"""
import logging
import threading
from pathlib import Path

log = logging.getLogger(__name__)
FLUSH_INTERVAL = 10.0


class HFDatasetRemote:
    def __init__(self, repo_id: str, token: str, *, api=None, interval: float = FLUSH_INTERVAL,
                 download=None):
        if api is None:
            from huggingface_hub import HfApi
            api = HfApi(token=token)
        if download is None:
            from huggingface_hub import snapshot_download as download
        self.repo_id, self.token = repo_id, token
        self._api, self._download, self._interval = api, download, interval
        self._root: Path | None = None
        self._pending: set[Path] = set()
        self._lock = threading.Lock()
        self._flush_lock = threading.Lock()
        self._repo_ready = False
        self._refusal_logged = False
        self._stop = threading.Event()
        self._closed = False
        self._thread = threading.Thread(target=self._loop, name="hf-dataset-push", daemon=True)
        self._thread.start()

    # -- Remote protocol ----------------------------------------------------------
    def pull(self, root: Path) -> None:
        self._root = Path(root)
        try:
            self._download(repo_id=self.repo_id, repo_type="dataset",
                           local_dir=str(self._root), token=self.token)
        except Exception as e:
            log.warning("HF dataset pull failed (%s: %s); starting from the local store",
                        type(e).__name__, e)

    def push(self, paths: list[Path]) -> None:
        with self._lock:
            if self._closed:
                return
            self._pending.update(Path(p) for p in paths)

    # -- flushing -----------------------------------------------------------------
    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            try:
                self.flush()
            except Exception:
                log.exception("HF dataset flush crashed; will retry")

    def _requeue(self, paths) -> None:
        with self._lock:
            self._pending.update(paths)

    def _ensure_private_repo(self) -> bool:
        """Create the dataset private if missing; refuse to sync to a non-private one."""
        if self._repo_ready:
            return True
        self._api.create_repo(self.repo_id, repo_type="dataset", private=True, exist_ok=True)
        if self._api.repo_info(self.repo_id, repo_type="dataset").private is not True:
            if not self._refusal_logged:
                log.error("HF dataset %s is not private; refusing to push (it holds KEGG "
                          "data). Make it private to enable sync.", self.repo_id)
                self._refusal_logged = True
            return False
        self._repo_ready = True
        return True

    def flush(self) -> None:
        from huggingface_hub import CommitOperationAdd
        with self._flush_lock:
            if self._root is None:
                return
            with self._lock:
                batch, self._pending = self._pending, set()
            if not batch:
                return
            try:
                if not self._ensure_private_repo():
                    self._requeue(batch)
                    return
            except Exception as e:
                log.warning("HF dataset check failed (%s: %s); will retry", type(e).__name__, e)
                self._requeue(batch)
                return
            ops, sent = [], []
            for p in sorted(batch):
                try:
                    rel = p.resolve().relative_to(self._root.resolve()).as_posix()
                except ValueError:
                    log.warning("HF dataset push skips %s (outside the store root)", p)
                    continue
                try:
                    ops.append(CommitOperationAdd(path_in_repo=rel,
                                                  path_or_fileobj=p.read_bytes()))
                    sent.append(p)
                except OSError as e:
                    log.warning("HF dataset push cannot read %s (%s); will retry", p,
                                type(e).__name__)
                    self._requeue([p])
            if not ops:
                return
            try:
                self._api.create_commit(self.repo_id, ops, repo_type="dataset",
                                        commit_message=f"Update {len(ops)} file(s)")
            except Exception as e:
                log.warning("HF dataset push failed (%s: %s); will retry", type(e).__name__, e)
                self._requeue(sent)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self._stop.set()
        self._thread.join(timeout=self._interval + 30)
        self.flush()
