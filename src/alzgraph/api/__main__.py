"""Start the web platform: `python -m alzgraph.api` serves on 0.0.0.0:${PORT:-7860}."""
import atexit
import logging
import os

from alzgraph.app import data

from .app import create_app
from .config import ApiConfig
from .seed import ensure_seeded
from .store import RunStore

log = logging.getLogger("alzgraph.api")


def make_remote(config: ApiConfig):
    if not (config.hf_dataset and config.hf_token):
        log.info("HF_TOKEN or ALZGRAPH_HF_DATASET not set; using the local store only")
        return None
    from .remote import HFDatasetRemote
    return HFDatasetRemote(config.hf_dataset, config.hf_token)


def build_app(config: ApiConfig, fetch=data.fetch_pinned):
    """Pull the dataset (inside RunStore), build the app and seed if needed. The KEGG v2
    and its default discovery are queued here and run in the background once the server
    starts."""
    remote = make_remote(config)
    if remote is not None:
        atexit.register(remote.close)
    store = RunStore(config.data_root, remote=remote)
    app = create_app(config, store)
    try:
        ensure_seeded(store, fetch=fetch, queue=app.state.collect, jobs=app.state.jobs)
    except Exception as e:
        log.warning("seeding failed (%s: %s); starting without the Alzheimer run",
                    type(e).__name__, e)
    return app, remote


def main() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app, remote = build_app(ApiConfig.from_env())
    try:
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT") or 7860))
    finally:
        if remote is not None:
            remote.close()


if __name__ == "__main__":
    main()
