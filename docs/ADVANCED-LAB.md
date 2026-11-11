##### Measured gateway and worker recovery {#advanced-lab-32}

Read `backend/traffic_lab.py` and `backend/verify_traffic_lab.py`. The lab separates approved route registration from actual HTTP MCP forwarding to two independent worker containers. All identities and routes are synthetic fixtures.

```sh
docker compose -f compose.lab.yaml build gateway
docker compose -f compose.lab.yaml up -d --wait worker-a worker-b gateway
docker compose -f compose.lab.yaml run --rm verify
docker compose -f compose.lab.yaml stop worker-a
docker compose -f compose.lab.yaml run --rm verify
docker compose -f compose.lab.yaml up -d --wait worker-a
docker compose -f compose.lab.yaml stop
```

Each verification sends 64 actual requests at concurrency 8, rejects unapproved routing and unauthorized registration, and checks quota enforcement. Compare the returned worker set before and after stopping worker-a. Health-based selection should leave worker-b serving traffic.

Observed baseline: both workers, 64 forwarded requests, p95 80.883 ms. Observed single-worker run: worker-b, 64 forwarded requests, p95 221.549 ms. Each report counted one deliberately rejected quota request among 65 measured requests. These are local samples, not stable capacity estimates; reproduce them on your machine rather than treating latency values as thresholds.

Use this experiment when revisiting the control plane, routing, observability, and resilience discussions in Chapters 30-34. Registration success is not data-plane success; metrics must reflect actual forwarded work. In-memory quotas and route state are not distributed enforcement. Stateless worker recovery does not prove database recovery, regional failover, or an RTO/RPO objective.