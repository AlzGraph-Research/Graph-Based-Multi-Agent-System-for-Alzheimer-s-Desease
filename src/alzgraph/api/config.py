"""Environment-driven configuration for the web API."""
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ApiConfig:
    data_root: Path
    static_dir: Path | None
    session_limit: int
    daily_limit: int
    daily_runs: int
    hf_dataset: str | None
    hf_token: str | None

    @classmethod
    def from_env(cls) -> "ApiConfig":
        env = os.environ.get
        static = Path(env("ALZGRAPH_STATIC_DIR") or "web/dist")
        return cls(
            data_root=Path(env("ALZGRAPH_DATA_ROOT") or "data/platform"),
            static_dir=static if static.is_dir() else None,
            session_limit=int(env("APP_SESSION_LIMIT") or 5),
            daily_limit=int(env("APP_DAILY_LIMIT") or 20),
            daily_runs=int(env("APP_DAILY_RUNS") or 3),
            hf_dataset=env("ALZGRAPH_HF_DATASET") or None,
            hf_token=env("HF_TOKEN") or None)
