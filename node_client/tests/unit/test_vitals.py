"""Unit-тесты эндпоинтов виталов и Prometheus-метрик на node_client (B-06)."""

import httpx
import pytest
from fastapi import FastAPI

from node_client.api.proto_core.write_behind_caching_file import get_proto_cores_buffer
from node_client.api.router import main_router


class _StubBuffer:
    def __init__(self):
        self.node_meta = {10: {}, 11: {}}
        self.buffer_storage = {
            10: {"u1": {}, "u2": {}},
            11: {"u2": {}, "u3": {}},
        }


@pytest.mark.asyncio
async def test_node_vitals_and_prometheus_endpoints():
    app = FastAPI()
    app.include_router(main_router)
    app.dependency_overrides[get_proto_cores_buffer] = lambda: _StubBuffer()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r = await client.get("/api/v1/server/node/vitals")
        assert r.status_code == 200
        data = r.json()
        assert data["success"] is True
        assert 0.0 <= data["cpu_pct"] <= 100.0
        assert 0.0 <= data["ram_pct"] <= 100.0
        assert data["uptime_sec"] >= 0
        assert data["online_peers"] == 3
        assert data["vnodes_count"] == 2

        prom = await client.get("/api/v1/server/node/metrics/prometheus")
        assert prom.status_code == 200
        assert "reinar_node_online_peers 3" in prom.text
        assert "reinar_node_vnodes_count 2" in prom.text
