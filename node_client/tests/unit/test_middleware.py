"""
Unit тесты для OnlyAdminAccessMiddleware (#6: отказ от 127.0.0.1/10.0.0.1 + X-Node-Secret).
"""

from unittest.mock import patch

import pytest

from node_client.api.middleware import OnlyAdminAccessMiddleware


class MockASGIApp:
    def __init__(self):
        self.called = False
        self.scope = None
        self.receive = None
        self.send = None

    async def __call__(self, scope, receive, send):
        self.called = True
        self.scope = scope
        self.receive = receive
        self.send = send


def create_http_scope(client_ip: str | None, headers: list[tuple[bytes, bytes]] | None = None) -> dict:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/test",
        "headers": headers or [],
    }
    scope["client"] = (client_ip, 12345) if client_ip is not None else None
    return scope


def create_websocket_scope(client_ip: str | None) -> dict:
    scope = {"type": "websocket", "path": "/ws"}
    if client_ip is not None:
        scope["client"] = (client_ip, 12345)
    return scope


async def mock_receive():
    return {"type": "http.request", "body": b""}


class MockSend:
    def __init__(self):
        self.calls = []

    async def __call__(self, message):
        self.calls.append(message)


def _configure_env(mock_env, *, admin_ip="10.10.10.50", secret="super-secret-token", allow_localhost=False):
    mock_env.admin_panel_private_ip = admin_ip
    mock_env.node_client_secret = secret
    mock_env.allow_localhost_access = allow_localhost


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_localhost_127_0_0_1_by_default(mock_env):
    """В prod-режиме 127.0.0.1 заблокирован даже с валидным секретом (защита от LPE)."""
    _configure_env(mock_env, allow_localhost=False)
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("127.0.0.1", headers=[(b"x-node-secret", b"super-secret-token")])
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is False
    assert send.calls[0]["status"] == 403


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_allows_localhost_only_when_explicit_flag_enabled(mock_env):
    """Локальный доступ с 127.0.0.1 разрешается только при ALLOW_LOCALHOST_ACCESS=true."""
    _configure_env(mock_env, allow_localhost=True)
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("127.0.0.1", headers=[(b"x-node-secret", b"super-secret-token")])
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is True


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_hardcoded_10_0_0_1_when_not_admin_ip(mock_env):
    """Захардкоженный 10.0.0.1 больше не в allowlist, если admin_panel_private_ip другой."""
    _configure_env(mock_env, admin_ip="10.10.10.50", allow_localhost=False)
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("10.0.0.1", headers=[(b"x-node-secret", b"super-secret-token")])
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is False
    assert send.calls[0]["status"] == 403


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_allows_admin_panel_private_ip_with_valid_secret(mock_env):
    """IP админки + корректный X-Node-Secret проходят."""
    _configure_env(mock_env, admin_ip="10.10.10.50", secret="secret-123")
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("10.10.10.50", headers=[(b"x-node-secret", b"secret-123")])
    await middleware(scope, mock_receive, MockSend())
    assert app.called is True
    assert app.scope == scope


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_admin_ip_without_secret_header(mock_env):
    """Без заголовка X-Node-Secret запрос с IP админки отклоняется (403)."""
    _configure_env(mock_env, admin_ip="10.10.10.50", secret="secret-123")
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("10.10.10.50")
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is False
    assert send.calls[0]["status"] == 403


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_admin_ip_with_wrong_secret(mock_env):
    """Неверный X-Node-Secret отклоняется (403)."""
    _configure_env(mock_env, admin_ip="10.10.10.50", secret="secret-123")
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("10.10.10.50", headers=[(b"x-node-secret", b"wrong-secret")])
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is False
    assert send.calls[0]["status"] == 403


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_in_prod_when_secret_not_configured(mock_env):
    """Fail-closed: если NODE_CLIENT_SECRET не задан в prod (allow_localhost=False), доступ запрещён."""
    _configure_env(mock_env, admin_ip="10.10.10.50", secret=None, allow_localhost=False)
    app = MockASGIApp()
    middleware = OnlyAdminAccessMiddleware(app)
    scope = create_http_scope("10.10.10.50")
    send = MockSend()
    await middleware(scope, mock_receive, send)
    assert app.called is False
    assert send.calls[0]["status"] == 403


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_blocks_external_and_empty_ips(mock_env):
    """Внешний IP, None и пустая строка отклоняются с 403 JSONResponse."""
    _configure_env(mock_env)
    for bad_ip in ("8.8.8.8", "192.168.1.100", None, ""):
        app = MockASGIApp()
        middleware = OnlyAdminAccessMiddleware(app)
        scope = create_http_scope(bad_ip, headers=[(b"x-node-secret", b"super-secret-token")])
        send = MockSend()
        await middleware(scope, mock_receive, send)
        assert app.called is False
        assert send.calls[0]["status"] == 403
        headers = dict(send.calls[0].get("headers", []))
        assert b"application/json" in headers.get(b"content-type", b"")


@pytest.mark.asyncio
@patch('node_client.api.middleware.env')
async def test_allows_non_http_scopes(mock_env):
    """Lifespan и websocket пропускаются без HTTP-проверки."""
    _configure_env(mock_env)
    for scope in ({"type": "lifespan"}, create_websocket_scope("8.8.8.8")):
        app = MockASGIApp()
        middleware = OnlyAdminAccessMiddleware(app)
        await middleware(scope, mock_receive, MockSend())
        assert app.called is True
