"""Интеграционные тесты RecordDict с реальным asyncpg.Record из тестовой БД (sub)."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from web.sub.anything import RecordDict
from web.sub.api.tg_routing import tg_router


def test_bot_record_response_shapes():
    """Профиль остаётся плоским объектом, подписки и тарифы — массивами записей."""
    app = FastAPI()
    app.include_router(tg_router)
    spec = app.openapi()
    for path, field in [("users/get", None), ("users/subs/all", "user_subs"), ("sub_plans/all", "sub_plans")]:
        operation = spec["paths"][f"/api/v1/tg-bot/{path}"]["get"]
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        if field is None:
            assert {item.get("type") for item in schema.get("anyOf", [])} == {"object", "null"}
        else:
            assert "$ref" in schema
            model = spec["components"]["schemas"][schema["$ref"].split("/")[-1]]
            items = model["properties"][field]
            assert items["type"] == "array"
            assert items["items"]["type"] == "object"


class _SubDbResponse(BaseModel):
    success: bool = True
    row: RecordDict
    missing: RecordDict | None = None
    rows: list[RecordDict]


@pytest.mark.asyncio
async def test_validates_real_asyncpg_records_from_postgres(db_pool):
    """Ловит поломку J1 в sub: реальный asyncpg.Record должен валидироваться в dict."""
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT 42 AS id, 'sub_demo' AS name, NULL::text AS note")
        rows = await conn.fetch("SELECT n AS id, 'loc_' || n AS label FROM generate_series(1, 2) AS n")

    model = _SubDbResponse(row=row, missing=None, rows=rows)
    assert type(model.row) is dict
    assert model.row == {'id': 42, 'name': 'sub_demo', 'note': None}
    assert model.missing is None
    assert model.rows == [{'id': 1, 'label': 'loc_1'}, {'id': 2, 'label': 'loc_2'}]


@pytest.mark.asyncio
async def test_fastapi_response_model_serializes_asyncpg_record(db_pool):
    """Ловит отказ FastAPI response_model в sub при возврате asyncpg.Record напрямую из эндпоинта."""
    app = FastAPI()

    @app.get('/probe', response_model=_SubDbResponse)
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
