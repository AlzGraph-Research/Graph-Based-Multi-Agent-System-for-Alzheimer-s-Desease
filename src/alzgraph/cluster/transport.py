"""HTTP between the node agents and the cloud orchestrator, inside the tailnet.

    laptop (node agent) ──heartbeat / payload / result──▶ cloud orchestrator (HF Space)

Every call carries `Authorization: Bearer $CLUSTER_TOKEN` (one shared secret per cluster),
on top of Tailscale's own device authentication and ACLs.

The orchestrator's API listens on 127.0.0.1 inside the Space; Tailscale in
userspace-networking mode forwards the tailnet's inbound connections to it, so it is never
reachable from the public internet (the Space's public port serves only the web app).
"""
from __future__ import annotations

import hmac
import os

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from .cloud import CloudOrchestrator


def _auth(token: str | None):
    def check(request: Request) -> None:
        if not token:
            return
        got = request.headers.get("authorization", "")
        if not hmac.compare_digest(got.encode(), f"Bearer {token}".encode()):
            raise HTTPException(401, "bad cluster token")
    return check


def cloud_router(orch: CloudOrchestrator, token: str | None) -> APIRouter:
    r = APIRouter(prefix="/v1", dependencies=[Depends(_auth(token))])

    @r.post("/nodes/{node_id}/heartbeat")
    def heartbeat(node_id: str, body: dict):
        return orch.heartbeat(node_id, body.get("state", {}), body.get("reports", []))

    @r.get("/jobs/{job_id}/payload")
    def payload(job_id: str):
        if job_id not in orch.jobs:
            raise HTTPException(404, "no such job")
        path = orch.payload_path(job_id)
        if not path.exists():
            raise HTTPException(404, "job has no payload")
        return FileResponse(path, media_type="application/gzip")

    @r.put("/jobs/{job_id}/result")
    async def result(job_id: str, request: Request):
        try:
            orch.put_result(job_id, await request.body())
        except ValueError as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @r.get("/state")
    def state():
        return orch.snapshot()

    return r


def cloud_app(orch: CloudOrchestrator, token: str | None) -> FastAPI:
    app = FastAPI(title="alzgraph cluster orchestrator")
    app.include_router(cloud_router(orch, token))
    return app


class HttpCloud:
    """A node agent's link to the cloud orchestrator. `proxy` is only needed where the
    tailnet is reached through a userspace Tailscale proxy."""

    def __init__(self, base_url: str, token: str | None = None, proxy: str | None = None,
                 timeout: float = 30.0):
        import httpx
        headers = {"authorization": f"Bearer {token}"} if token else {}
        self.client = httpx.Client(base_url=base_url.rstrip("/"), headers=headers,
                                   timeout=timeout, proxy=proxy)

    def heartbeat(self, node_id: str, state: dict, reports: list[dict]) -> dict:
        resp = self.client.post(f"/v1/nodes/{node_id}/heartbeat",
                                json={"state": state, "reports": reports})
        resp.raise_for_status()
        return resp.json()

    def payload(self, job_id: str) -> bytes:
        resp = self.client.get(f"/v1/jobs/{job_id}/payload", timeout=300)
        resp.raise_for_status()
        return resp.content

    def put_result(self, job_id: str, data: bytes) -> None:
        self.client.put(f"/v1/jobs/{job_id}/result", content=data,
                        timeout=300).raise_for_status()


def token_from_env() -> str | None:
    return os.environ.get("CLUSTER_TOKEN") or None
