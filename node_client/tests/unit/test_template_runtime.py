import asyncio
import json
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path

import grpc
import pytest

from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer
from node_client.api.sandbox.core_api import call_core_api
from node_client.api.sandbox.script_runner import TemplateScript
from template_runner.client import TemplateClient
from template_runner.protocol import TemplateError
from template_runner.server import TemplateServer


@asynccontextmanager
async def runtime(path):
    permitted = frozenset({"time", "socket", "xtlsapi", "google", "grpc"})
    server = TemplateServer(workers=2, queue_limit=2, permitted=permitted, max_deadline=5)
    client = TemplateClient(path)
    listener = None
    try:
        listener = await server.start(path)
        yield server, client
    finally:
        if listener is not None:
            listener.close()
        await client.aclose()
        await server.aclose()
        if listener is not None:
            await listener.wait_closed()


@pytest.mark.asyncio
async def test_write_buffer_passes_all_users_to_batch_extractor(tmp_path):
    path = tmp_path / "config.json"
    source = """
def transform(users):
    return [{'name': user['user_uuid'], 'size': len(users)} for user in users]
"""
    path.write_text('{"users": []}', encoding="utf-8")
    async with runtime(tmp_path / "runner.sock") as (_, client):
        buffer = ConfigWriteBuffer(runner=client)
        buffer.node_metadata[1] = await buffer.compile_node(
            {
                "node_proto_id": 1,
                "filepath": str(path),
                "user_injectors": [{"flatten_array_cursor": "users", "extractor_script": source}],
            }
        )
        buffer.buffer_storage[1] = {"a": {"user_uuid": "a"}, "b": {"user_uuid": "b"}}
        await buffer._write_node_to_disk(1)
        _, content = await buffer._read_config(str(path), True)
        assert await buffer.read_config_json(1, content) == {
            "users": [{"name": "a", "size": 2}, {"name": "b", "size": 2}]
        }


@pytest.mark.asyncio
async def test_synchronous_core_script_uses_registered_port_through_relay(tmp_path):
    async def reply(reader, writer):
        try:
            assert await reader.readexactly(4) == b"ping"
            writer.write(b"pong")
            await writer.drain()
        finally:
            writer.close()

    source = """
def get_metrics(host, port, parameters):
    with socket.create_connection((host, port), 1) as stream:
        stream.sendall(b'ping')
        return stream.recv(4).decode()
"""
    core = await asyncio.start_server(reply, host="127.0.0.1", port=0)
    async with core, runtime(tmp_path / "runner.sock") as (_, client):
        port = core.sockets[0].getsockname()[1]
        script = TemplateScript(client, source, "get_metrics", "socket", 2, core_port=port)
        await script.validate()
        assert await call_core_api(script, "127.0.0.1", port) == "pong"
        with pytest.raises(TemplateError, match="core_port_not_registered"):
            await call_core_api(script, "127.0.0.1", 1 if port != 1 else 2)


@pytest.fixture
def seed_by_title():
    path = Path(__file__).resolve().parents[3] / "web/db/seed_data.json"
    return {row["title"]: row for row in json.loads(path.read_text(encoding="utf-8"))["proto_templates"]}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("title", "module"),
    [
        ("xray-vless-reality-tcp", "xtlsapi.xray_api.app.stats.command.command_pb2"),
        ("singbox-vless-reality-tcp", "xtlsapi.singbox_api.stats_pb2"),
    ],
)
async def test_seed_grpc_metrics_crosses_relay(tmp_path, seed_by_title, title, module):
    pb = import_module(module)
    rpc = import_module(f"{module}_grpc")
    template = seed_by_title[title]
    name = "user>>>example>>>traffic>>>uplink"

    class Stats(rpc.StatsServiceServicer):
        async def QueryStats(self, request, context):
            return pb.QueryStatsResponse(stat=[pb.Stat(name=name, value=42)])

    core = grpc.aio.server()
    rpc.add_StatsServiceServicer_to_server(Stats(), core)
    port = core.add_insecure_port("127.0.0.1:0")
    await core.start()
    try:
        async with runtime(tmp_path / "runner.sock") as (_, client):
            script = TemplateScript(
                client,
                template["api_metrics_script"],
                "get_metrics",
                template["proto_python_lib"],
                3,
                core_port=port,
            )
            await script.validate()
            assert await call_core_api(script, "127.0.0.1", port) == [{"name": name, "value": 42}]
    finally:
        await core.stop(grace=None)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_assignment", ["local_state['x'] = float('inf')", "local_state['x'] = (1, 2)"])
async def test_parse_metrics_preserves_local_state_on_invalid_state_value(tmp_path, bad_assignment):
    """Недопустимое значение в local_state отклоняется с invalid_value и не перезаписывает сохранённое состояние."""
    source = f"def parse_metrics(raw, users, local_state):\n    {bad_assignment}\n    return [], []\n"
    saved_state = {"counters": {"41": 1024}}
    async with runtime(tmp_path / "runner.sock") as (_, client):
        script = TemplateScript(client, source, "parse_metrics", None, 2)
        with pytest.raises(TemplateError, match="invalid_value"):
            await script.parse_metrics("", {}, saved_state)
    assert saved_state == {"counters": {"41": 1024}}
