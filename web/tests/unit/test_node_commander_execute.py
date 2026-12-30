"""Unit-тесты защиты execute_cmd_on_node от неполного JSON-ответа ноды (KeyError: timed_out/message)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from web.api.node_commander.node_commander_api import execute_cmd_on_node
from web.schemas.node_commander_schema import ExecCMDNodeSchema


class _FakeResp:
    def __init__(self, data: dict, status: int = 200):
        self._data = data
        self.status = status

    def raise_for_status(self) -> None:
        return None

    async def json(self) -> dict:
        return self._data

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakeAiohttp:
    def __init__(self, data: dict):
        self._data = data

    def post(self, url: str, json: dict):
        return _FakeResp(self._data)


@pytest.mark.asyncio
async def test_execute_cmd_on_node_missing_timed_out_and_message_does_not_500():
    """Ответ ноды без ключей timed_out и message не должен падать с KeyError (500)."""
    db = MagicMock()
    db.nodes_protocols.get_node_for_config_file = AsyncMock(return_value={'private_ip': '127.0.0.1', 'api_port': 18495})
    db.remote_command_history.save_action = AsyncMock(return_value=42)
    db.remote_command_history.update_action = AsyncMock()

    request = MagicMock()
    request.state = SimpleNamespace(admin_id=1)

    aio_http = _FakeAiohttp(
        {'success': True, 'stdout': '[mock] executed: systemctl restart xray\n', 'stderr': '', 'exit_code': 0}
    )
    body = ExecCMDNodeSchema(node_proto_id=1, cmd='systemctl restart xray')

    with (
        patch('web.api.node_commander.node_commander_api.ip_in_networks', return_value=True),
        patch(
            'web.api.node_commander.node_commander_api.CommandWhitelistCache.is_whitelisted',
            new=AsyncMock(return_value=True),
        ),
    ):
        result = await execute_cmd_on_node(
            body=body,
            request=request,
            db=db,
            _=None,
            aio_http=aio_http,
            redis=AsyncMock(),
        )

    assert result == {
        'success': True,
        'stdout': '[mock] executed: systemctl restart xray\n',
        'stderr': '',
        'timed_out': False,
        'message': '',
    }
    db.remote_command_history.update_action.assert_awaited_once()
