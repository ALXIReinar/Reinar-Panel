"""Интеграционные тесты RecordDict с реальным asyncpg.Record из тестовой БД (web)."""

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from web.utils.anything import RecordDict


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
