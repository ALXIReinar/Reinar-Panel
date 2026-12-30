"""Интеграционные тесты RecordDict с реальным asyncpg.Record из тестовой БД (web)."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from web.utils.anything import RecordDict


def test_record_responses_describe_objects_and_lists(test_app):
    """В OpenAPI не должны исчезнуть данные или перепутаться запись и массив."""
    spec = test_app.openapi()
    schemas = spec["components"]["schemas"]

    def resolve(schema):
        return schemas[schema["$ref"].split("/")[-1]] if "$ref" in schema else schema

    for path, methods in spec["paths"].items():
        if path.startswith(("/api/v1/private/", "/api/v1/public/")):
            for method, operation in methods.items():
                for status, response in operation["responses"].items():
                    if status.startswith("2"):
                        assert resolve(response["content"]["application/json"]["schema"]).get("properties"), (
                            method,
                            path,
                        )
    endpoints = {
        ("post", "admins/seances"): {"seances": "array"},
        ("get", "admins/profile"): {"admin_info": "object"},
        ("get", "nodes/all"): {"nodes": "array"},
        ("get", "nodes/{node_id}"): {"node": "object"},
        ("get", "nodes/{node_id}/vnodes"): {"protocols": "array"},
        ("get", "nodes/protocols/{np_id}"): {"node_protocol": "object"},
        ("get", "templates/all"): {"templates": "array"},
        ("get", "templates/{tmp_id}"): {"template": "object"},
        ("get", "subscriptions/plans/all"): {"plans": "array"},
        ("get", "subscriptions/plans/{plan_id}"): {"plan": "object"},
        ("get", "users/all"): {"users": "array"},
        ("get", "users/{user_id}"): {"user": "object", "subscriptions": "array"},
        ("post", "users/bulk/add"): {"users": "array"},
        ("get", "cmd_center/history/all"): {"records": "array"},
    }
    for (method, path), expected in endpoints.items():
        operation = spec["paths"][f"/api/v1/private/{path}"][method]
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert "$ref" in schema, path
        fields = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]["properties"]
        for name, kind in expected.items():
            field = resolve(fields[name])
            assert field["type"] == kind, path
            if kind == "array":
                field = resolve(field["items"])
            assert field.get("properties"), path


@pytest.mark.asyncio
async def test_profile_returns_only_public_admin_fields(client):
    transport = httpx.ASGITransport(app=client.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/api/v1/private/admins/profile")
    assert response.status_code == 200
    info = response.json()["admin_info"]
    assert set(info) == {"login", "date_register"}
    assert info["login"] == "test_admin"


@pytest.mark.asyncio
async def test_missing_admin_profile_returns_404(client, monkeypatch):
    monkeypatch.setattr(client.app.state, "default_admin_id", -1)
    response = await client.get("/api/v1/private/admins/profile")
    assert response.status_code == 404


class _DbResponse(BaseModel):
    success: bool = True
    row: RecordDict
    missing: RecordDict | None = None
    rows: list[RecordDict]


@pytest.mark.asyncio
async def test_validates_real_asyncpg_records_from_postgres(db_pool):
    """Ловит поломку J1: реальный asyncpg.Record (не Mapping и не dict) должен валидироваться в dict."""
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT 42 AS id, 'demo' AS name, NULL::text AS note")
        rows = await conn.fetch("SELECT n AS id, 'row_' || n AS label FROM generate_series(1, 2) AS n")

    model = _DbResponse(row=row, missing=None, rows=rows)
    assert type(model.row) is dict
    assert model.row == {'id': 42, 'name': 'demo', 'note': None}
    assert model.missing is None
    assert model.rows == [{'id': 1, 'label': 'row_1'}, {'id': 2, 'label': 'row_2'}]


@pytest.mark.asyncio
async def test_fastapi_response_model_serializes_asyncpg_record(db_pool):
    """Ловит отказ FastAPI response_model при возврате asyncpg.Record напрямую из эндпоинта."""
    app = FastAPI()

    @app.get('/probe', response_model=_DbResponse)
    async def _probe():
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT 10 AS id, 'ok' AS status")
            rows = await conn.fetch("SELECT 11 AS id UNION ALL SELECT 12 AS id")
        return {'success': True, 'row': row, 'rows': rows}

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as client:
        response = await client.get('/probe')

    assert response.status_code == 200
    assert response.json() == {
        'success': True,
        'row': {'id': 10, 'status': 'ok'},
        'missing': None,
        'rows': [{'id': 11}, {'id': 12}],
    }
