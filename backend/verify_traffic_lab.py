import argparse
import asyncio
import json

import httpx


async def verify(expected_workers):
    async with httpx.AsyncClient(base_url="http://gateway:8320", timeout=15) as client:
        admin = {"X-Lab-Admin": "public-local-admin-only"}
        assert (await client.put("/control/routes", json={"approved": True, "quota": 100})).status_code == 403
        await client.put("/control/routes", headers=admin, json={"approved": False, "quota": 100})
        assert (await client.post("/mcp", json={})).status_code == 503
        await client.put("/control/routes", headers=admin, json={"approved": True, "quota": 64})
        semaphore = asyncio.Semaphore(8)

        async def invoke(number):
            async with semaphore:
                response = await client.post("/mcp", headers={"Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2026-07-28", "MCP-Method": "tools/call", "MCP-Name": "quote"},
                    json={"jsonrpc": "2.0", "id": number, "method": "tools/call", "params": {
                        "name": "quote", "arguments": {"units": 3}, "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        "io.modelcontextprotocol/clientCapabilities": {}}}})
                assert response.status_code == 200, response.text[:200]
                result = response.json()["result"]["structuredContent"]
                assert result["cost"] == 30 and result["committed"] is False
                return result["worker"]

        workers = set(await asyncio.gather(*(invoke(number) for number in range(64))))
        assert len(workers) == expected_workers, workers
        assert (await client.post("/mcp", json={})).status_code == 429
        metrics = (await client.get("/metrics")).json()
        assert metrics["forwarded"] == 64 and metrics["requests"] == 65 and metrics["errors"] == 1
        assert metrics["latency_samples"] == 65 and metrics["p95_ms"] > 0
        return {"workers": sorted(workers), "actual_http_mcp_requests": 64, "concurrency": 8,
                "unapproved_route": "rejected", "unauthorized_registration": "rejected", "quota": "enforced", "metrics": metrics}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2)
    arguments = parser.parse_args()
    print(json.dumps(asyncio.run(verify(arguments.workers)), indent=2))