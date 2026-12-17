from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from bot.core.api.aiohttp_conn import SubServiceConn


@pytest.mark.asyncio
async def test_sub_service_conn_get_payment_link_contract():
    """SubServiceConn.sub_plans.api_get_payment_link отправляет корректный POST на /api/v1/tg-bot/robokassa/get_pay_link."""
    captured = {}

    class FakeSession:
        @asynccontextmanager
        async def request(self, method, url, **kwargs):
            captured['method'] = method
            captured['url'] = url
            captured['json'] = kwargs.get('json')
            resp = AsyncMock()
            resp.status = 200
            resp.json = AsyncMock(return_value={'success': True, 'payment_url': 'https://pay.example/?Shp_user_id=7'})
            yield resp

    ok, url = await SubServiceConn(FakeSession()).sub_plans.api_get_payment_link(
        tg_id=700001, sub_plan_id=10, offer_id=20, description='Тест'
    )
    assert ok is True
    assert url == 'https://pay.example/?Shp_user_id=7'
    assert captured['method'] == 'POST'
    assert captured['url'].endswith('/api/v1/tg-bot/robokassa/get_pay_link')
    assert captured['json'] == {
        'tg_id': 700001,
        'sub_plan_id': 10,
        'offer_id': 20,
        'description': 'Тест',
    }
