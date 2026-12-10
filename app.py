"""FastAPI application factory for the web platform."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .config import ApiConfig
from .jobs import Jobs
from .limits import Limits
from .routes_ask import Sessions
from .routes_ask import build_router as ask_router
from .routes_cluster import build_router as cluster_router
from .routes_collect import build_router as collect_router
from .routes_discover import build_router as discover_router
from .routes_runs import build_router as runs_router
from .store import RunStore
from .worker import CollectionQueue


def _spa(app: FastAPI, static: Path) -> None:
    root = static.resolve()
    index = root / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            return FileResponse(target)
        return FileResponse(index)


def _default_llm_factory():
    from alzgraph.agents.llm import llm_from_env
    return llm_from_env()


@asynccontextmanager
async def _lifespan(app: FastAPI):
    """Run the collection queue while the server runs; stop its worker on shutdown."""
    app.state.collect.start()
    try:
        yield
    finally:
        app.state.collect.close()


def create_app(config: ApiConfig, store: RunStore | None = None, llm_factory=None,
               jobs=None, collect_queue: CollectionQueue | None = None,
               cluster=None, cluster_executor=None) -> FastAPI:
    """`cluster` / `cluster_executor`: the compute cluster's orchestrator and the executor
    the collection queue hands its collections to (`alzgraph.cluster`), if it is on."""
    app = FastAPI(title="alzgraph", lifespan=_lifespan)
    app.state.config = config
    app.state.store = store if store is not None else RunStore(config.data_root)
    app.state.llm_factory = llm_factory if llm_factory is not None else _default_llm_factory
    app.state.limits = Limits(app.state.store, config)
    app.state.sessions = Sessions()
    app.state.jobs = jobs if jobs is not None else Jobs(
        app.state.store, app.state.limits, app.state.llm_factory)
    app.state.cluster = cluster
    app.state.collect = collect_queue if collect_queue is not None else CollectionQueue(
        app.state.store, app.state.limits, llm_factory=app.state.llm_factory,
        cluster=cluster_executor)
    app.include_router(runs_router())
    app.include_router(ask_router())
    app.include_router(discover_router())
    app.include_router(collect_router())
    app.include_router(cluster_router())
    if config.static_dir is not None and (Path(config.static_dir) / "index.html").exists():
        _spa(app, Path(config.static_dir))
    return app
