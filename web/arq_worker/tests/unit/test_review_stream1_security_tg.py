"""TDD-тесты Stream 1: tg_sub_sender (ретраи, таймаут, санитизация токена), X-Node-Secret и логирование."""

from unittest.mock import AsyncMock

import aiohttp
import pytest
from arq import Retry

from web.arq_worker import arq_config
from web.arq_worker.config import env
from web.arq_worker.funcs.action_on_user_core_proto import action_on_core_proto_by_sub_plan
from web.arq_worker.funcs.tg_sub_sender import send_sub_link_tg_user
from web.arq_worker.tests.conftest import FakeAiohttpSession

pytestmark = pytest.mark.asyncio


class _RecordingResponse:
    def __init__(self, status: int = 200, json_data: dict | None = None):
        self.status = status
        self._json = json_data or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise aiohttp.ClientResponseError(
                request_info=None, history=(), status=self.status, message=f'HTTP {self.status}'
            )

    async def json(self):
        return self._json

    def release(self):
        pass


class _RecordingSession:
    def __init__(self, status: int = 200, json_data: dict | None = None, exc: Exception | None = None):
        self.status = status
        self.json_data = json_data or {}
        self.exc = exc
        self.calls: list[dict] = []

    def post(self, url, **kwargs):
        self.calls.append({'method': 'POST', 'url': url, 'kwargs': kwargs})
        if self.exc is not None:
            raise self.exc
        return _RecordingResponse(self.status, self.json_data)

    def put(self, url, **kwargs):
        self.calls.append({'method': 'PUT', 'url': url, 'kwargs': kwargs})
        if self.exc is not None:
            raise self.exc
        return _RecordingResponse(self.status, self.json_data)


async def test_tg_sender_missing_user_returns_false_without_http(mock_arq_ctx, db_pool, db_seed):
    """Если пользователь/подписка не найдены — WARNING и выход без HTTP-запроса."""
    sess = _RecordingSession(status=200)
    mock_arq_ctx['tg_http'] = sess
    res = await send_sub_link_tg_user(mock_arq_ctx, 999999, 999999)
    assert res['success'] is False
    assert 'не найдены' in res['message']
    assert sess.calls == []


@pytest.mark.parametrize('status', [400, 403])
async def test_tg_sender_400_403_no_retry(mock_arq_ctx, db_pool, db_seed, tg_routing_seed, status):
    """При 400/403 (бот заблокирован) не бросает Retry и возвращает success=False."""
    sess = _RecordingSession(status=status)
    mock_arq_ctx['tg_http'] = sess
    res = await send_sub_link_tg_user(
        mock_arq_ctx,
        tg_routing_seed['user_with_subs']['user_id'],
        tg_routing_seed['user_with_subs']['sub_id'],
    )
    assert res['success'] is False
    assert res['status_code'] == status
    timeout = sess.calls[0]['kwargs'].get('timeout')
    assert isinstance(timeout, aiohttp.ClientTimeout) and timeout.total == 10


@pytest.mark.parametrize('status', [429, 502])
async def test_tg_sender_429_5xx_raises_retry_with_backoff(mock_arq_ctx, db_pool, db_seed, tg_routing_seed, status):
    """При 429/5xx бросает arq.Retry с экспоненциальным backoff, после исчерпания — success=False."""
    sess = _RecordingSession(status=status)
    mock_arq_ctx['tg_http'] = sess
    uid = tg_routing_seed['user_with_subs']['user_id']
    sub_id = tg_routing_seed['user_with_subs']['sub_id']

    mock_arq_ctx['job_try'] = 1
    with pytest.raises(Retry) as exc_info:
        await send_sub_link_tg_user(mock_arq_ctx, uid, sub_id)
    assert exc_info.value.defer_score == 10_000

    mock_arq_ctx['job_try'] = 5
    res = await send_sub_link_tg_user(mock_arq_ctx, uid, sub_id)
    assert res['success'] is False


async def test_tg_sender_sanitizes_bot_token_in_error_logs(
    mock_arq_ctx, db_pool, db_seed, tg_routing_seed, monkeypatch
):
    """Токен Telegram Bot API никогда не попадает в логи при сетевой ошибке."""
    import web.arq_worker.funcs.tg_sub_sender as tg_mod

    secret_token = '123456:SUPER_SECRET_BOT_TOKEN_XYZ'
    monkeypatch.setattr(env, 'tg_bot_token', secret_token)
    logged: list[str] = []
    monkeypatch.setattr(tg_mod, 'log_event', lambda msg, **kwargs: logged.append(msg))
    sess = _RecordingSession(
        exc=aiohttp.ClientConnectionError(f'Cannot connect to https://api.telegram.org/bot{secret_token}/sendMessage')
    )
    mock_arq_ctx['tg_http'] = sess
    mock_arq_ctx['job_try'] = 1

    with pytest.raises(Retry):
        await send_sub_link_tg_user(
            mock_arq_ctx,
            tg_routing_seed['user_with_subs']['user_id'],
            tg_routing_seed['user_with_subs']['sub_id'],
        )
    joined = '\n'.join(logged)
    assert secret_token not in joined
    assert '/bot<REDACTED>/' in joined


async def test_startup_creates_separate_node_and_tg_sessions_with_secret_isolation(monkeypatch):
    """startup задаёт X-Node-Secret только в сессии нод (aio_http), а tg_http остаётся без секрета."""
    monkeypatch.setattr(arq_config, 'create_pool', AsyncMock(return_value=AsyncMock()))
    monkeypatch.setattr(arq_config, 'create_arq_pool', AsyncMock(return_value=AsyncMock()))

    monkeypatch.setattr(env, 'node_client_secret', 'shared-node-secret-42')
    ctx: dict = {}
    await arq_config.startup(ctx)
    try:
        assert ctx['aio_http'].headers.get('X-Node-Secret') == 'shared-node-secret-42'
        assert 'X-Node-Secret' not in ctx['tg_http'].headers
        assert ctx['aio_http'] is not ctx['tg_http']
    finally:
        await arq_config.shutdown(ctx)
    assert ctx['aio_http'].closed
    assert ctx['tg_http'].closed

    monkeypatch.setattr(env, 'node_client_secret', '')
    ctx_empty: dict = {}
    await arq_config.startup(ctx_empty)
    try:
        assert 'X-Node-Secret' not in ctx_empty['aio_http'].headers
        assert 'X-Node-Secret' not in ctx_empty['tg_http'].headers
    finally:
        await arq_config.shutdown(ctx_empty)


async def test_action_on_core_proto_does_not_log_node_values_secrets(arq_ctx, db_pool, arq_test_seed, monkeypatch):
    """action_on_core_proto_by_sub_plan не логирует node.values() и секреты constant_node_data_obj на INFO."""
    import web.arq_worker.funcs.action_on_user_core_proto as act_mod

    logged: list[str] = []
    monkeypatch.setattr(act_mod, 'log_event', lambda msg, **kwargs: logged.append(msg))
    vnode_id = arq_test_seed['vnode_id_10']
    async with db_pool.acquire() as conn:
        ev = await conn.fetchval(
            "INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id) VALUES ('u-log-1', 8010, 1, $1) RETURNING id",
            vnode_id,
        )
    arq_ctx['aio_http'] = FakeAiohttpSession(status=200)
    arq_ctx['arq_redis'] = AsyncMock()
    await action_on_core_proto_by_sub_plan(
        arq_ctx,
        'u-log-1',
        8010,
        [
            {
                'node_proto_id': vnode_id,
                'event_id': ev,
                'private_ip': '10.0.0.10',
                'api_port': 8100,
                'metrics_port': 9090,
                'required_user_data_obj': {'id': '{{user_uuid}}'},
                'constant_user_data_obj': {},
                'constant_node_data_obj': {'reality_private_key': 'ULTRA_SECRET_NODE_VAL_999'},
                'bulk_add_script_custom_params': {},
                'bulk_delete_script_custom_params': {},
            }
        ],
        'add',
    )
    assert logged
    assert 'ULTRA_SECRET_NODE_VAL_999' not in '\n'.join(logged)
