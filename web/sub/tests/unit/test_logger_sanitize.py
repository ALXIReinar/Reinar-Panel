"""TDD-тест на задачу #11: маскирование b64_id в URL-пути при логировании в sub."""

from unittest.mock import MagicMock, patch

import pytest
from starlette.requests import Request

from web.sub.config_dir.logger_config import log_event, logger


def _make_request(path: str) -> Request:
    scope = {
        'type': 'http',
        'method': 'GET',
        'path': path,
        'headers': [],
        'client': ('127.0.0.1', 12345),
    }
    return Request(scope)


@pytest.mark.parametrize(
    ('raw_path', 'expected_path'),
    [
        ('/api/v1/public/sub/secretToken1234567890', '/api/v1/public/sub/<REDACTED>'),
        ('/api/v1/public/sub/secretToken1234567890/meta', '/api/v1/public/sub/<REDACTED>/meta'),
        ('/sub/anotherSecretToken999', '/sub/<REDACTED>'),
        ('/api/v1/tg-bot/users/get', '/api/v1/tg-bot/users/get'),
    ],
)
def test_log_event_redacts_b64_id_in_request_path(raw_path: str, expected_path: str):
    """#11: log_event не записывает реальный b64_id из request.url.path в поле extra['url']."""
    req = _make_request(raw_path)
    with patch.object(logger, 'log', MagicMock()) as mock_log:
        log_event('Тестовое событие', request=req)

    mock_log.assert_called_once()
    logged_url = mock_log.call_args.kwargs['extra']['url']
    assert logged_url == expected_path
    assert 'secretToken1234567890' not in logged_url
    assert 'anotherSecretToken999' not in logged_url
