from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import pytest

from web.api.nodes.handlers import push_reinit


@pytest.mark.asyncio
async def test_push_reinit_brackets_ipv6_host():
    """yarl.URL.build корректно обрамляет IPv6-адрес скобками в HTTP URL."""
    captured = {}

    class FakeSession:
        @asynccontextmanager
        async def post(self, url, **kwargs):
            captured['url'] = url
            resp = AsyncMock()
            resp.status = 200
            resp.json = AsyncMock(return_value={'registered': [1]})
            yield resp

    status, data = await push_reinit(FakeSession(), 'fd00::1', 8100, [1])
    assert status == 200
    assert data == {'registered': [1]}
    assert captured['url'] == 'http://[fd00::1]:8100/api/v1/server/node/reinit'
