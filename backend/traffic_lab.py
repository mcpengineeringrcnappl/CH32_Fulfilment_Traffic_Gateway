"""Local HTTP MCP data plane with an explicit, separate registration endpoint."""

import os
import time
from collections import deque
from typing import Annotated, Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import JSONResponse

BACKENDS = ("http://worker-a:8321", "http://worker-b:8321")


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool
    quota: int = Field(ge=1, le=1000)


class Preview(BaseModel):
    worker: str
    units: int
    cost: int
    committed: bool = False


def worker_app():
    server = MCPServer("fulfilment-worker", version="1.0.0")

    @server.tool(structured_output=True)
    def quote(units: Annotated[int, Field(ge=1, le=100)]) -> Preview:
        """Return a synthetic fulfilment quote, without reserving inventory."""
        return Preview(worker=os.environ["WORKER"], units=units, cost=units * 10)

    @server.custom_route("/health", methods=["GET"])
    async def health(request):
        return JSONResponse({"ready": True})

    return server.streamable_http_app(json_response=True, stateless_http=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
            allowed_hosts=["worker-a:8321", "worker-b:8321", "127.0.0.1:8321"], allowed_origins=[]))


def gateway_app():
    application = FastAPI()
    route = None
    revision = 0
    measurements = {"requests": 0, "errors": 0, "forwarded": 0}
    durations = deque(maxlen=1000)

    @application.get("/health")
    def health():
        return {"ready": True}

    @application.put("/control/routes")
    async def register(value: Route, request: Request):
        nonlocal route, revision
        if request.headers.get("X-Lab-Admin") != "public-local-admin-only":
            raise HTTPException(403, "Registration requires the separate training administrator")
        route = value
        revision += 1
        measurements.update(requests=0, errors=0, forwarded=0)
        durations.clear()
        return {"revision": revision, "approved": value.approved, "backends": len(BACKENDS)}

    @application.get("/metrics")
    def metrics():
        ordered = sorted(durations)
        return {**measurements, "revision": revision, "latency_samples": len(ordered),
                "p95_ms": ordered[max(0, (95 * len(ordered) + 99) // 100 - 1)] if ordered else None}

    @application.post("/mcp")
    async def forward(request: Request):
        started = time.perf_counter()
        sequence = measurements["requests"]
        measurements["requests"] += 1
        try:
            if route is None or not route.approved:
                raise HTTPException(503, "No approved route")
            if sequence >= route.quota:
                raise HTTPException(429, "Training route quota exhausted")
            body = await request.body()
            if len(body) > 16384:
                raise HTTPException(413, "Training message bound exceeded")
            headers = {name: request.headers[name] for name in ("Accept", "Content-Type", "MCP-Protocol-Version", "MCP-Method", "MCP-Name") if name in request.headers}
            async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                healthy = []
                for backend in BACKENDS:
                    try:
                        if (await client.get(backend + "/health")).status_code == 200:
                            healthy.append(backend)
                    except httpx.TransportError:
                        pass
                if not healthy:
                    raise HTTPException(503, "No healthy backend")
                response = await client.post(healthy[sequence % len(healthy)] + "/mcp", headers=headers, content=body)
                measurements["forwarded"] += 1
                if response.status_code >= 400:
                    measurements["errors"] += 1
                return Response(response.content, status_code=response.status_code, media_type="application/json")
        except httpx.TransportError as error:
            measurements["errors"] += 1
            raise HTTPException(502, "Backend outcome unavailable; no automatic write replay") from error
        except HTTPException:
            measurements["errors"] += 1
            raise
        finally:
            durations.append(round((time.perf_counter() - started) * 1000, 3))

    return application


app = worker_app() if os.environ.get("WORKER") else gateway_app()