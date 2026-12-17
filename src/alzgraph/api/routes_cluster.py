"""Read-only view of the compute cluster for the web UI (public: no addresses, no
payloads, no errors that could carry paths)."""
from fastapi import APIRouter, Request

PUBLIC_RESOURCE = ("id", "kind", "slots", "speed", "available", "window_left_s", "reason",
                   "running", "free_slots")
PUBLIC_JOB = ("id", "kind", "state", "resource", "attempts", "submitted_at", "started_at",
              "finished_at")


def public_view(snapshot: dict) -> dict:
    return {
        "enabled": True,
        "policy": snapshot["policy"],
        "resources": [{k: r.get(k) for k in PUBLIC_RESOURCE} for r in snapshot["resources"]],
        "jobs": [{**{k: j.get(k) for k in PUBLIC_JOB},
                  "disease_id": (j.get("payload") or {}).get("disease_id"),
                  "version": (j.get("payload") or {}).get("version")}
                 for j in snapshot["jobs"]],
        "trace": [{k: t.get(k) for k in ("seq", "ts", "from", "to", "type", "job")}
                  for t in snapshot["trace"]],
    }


def build_router() -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/cluster")
    def cluster(request: Request):
        orch = getattr(request.app.state, "cluster", None)
        if orch is None:
            return {"enabled": False, "policy": None, "resources": [], "jobs": [], "trace": []}
        return public_view(orch.snapshot())

    return r
