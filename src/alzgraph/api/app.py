"""FastAPI application factory for the web platform."""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .config import ApiConfig
from .routes_runs import build_router as runs_router
from .store import RunStore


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


def create_app(config: ApiConfig, store: RunStore | None = None, llm_factory=None,
               jobs=None) -> FastAPI:
    app = FastAPI(title="alzgraph")
    app.state.config = config
    app.state.store = store if store is not None else RunStore(config.data_root)
    app.state.llm_factory = llm_factory
    app.state.jobs = jobs
    app.include_router(runs_router())
    if config.static_dir is not None and (Path(config.static_dir) / "index.html").exists():
        _spa(app, Path(config.static_dir))
    return app
