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
from node_client.template_runtime.client import TemplateClient
from node_client.template_runtime.execution import execute
from node_client.template_runtime.protocol import TemplateError
from node_client.template_runtime.server import TemplateServer


@pytest.mark.asyncio
async def test_native_extractor_receives_many_users_once():
    source = """
def transform(user):
    raise ValueError("single user")

async def transform_batch(users):
    count = len(users)
    return [{'name': user['uuid'], 'count': count} for user in users]
"""
    result = await execute(
        source, "transform", [[{"uuid": "a"}, {"uuid": "b"}]], batch=True, libraries=None, permitted=frozenset()
    )
    assert result == [{"name": "a", "count": 2}, {"name": "b", "count": 2}]


@pytest.mark.asyncio
async def test_legacy_subscription_keeps_other_locations_when_one_fails():
    source = """
def prepare_sub(user_obj, config_link, n_address, n_title):
    if not config_link:
        raise ValueError("missing link")
    return config_link + '#' + n_title
"""
    records = [
        {"user_obj": {}, "config_link": "", "n_address": "localhost", "n_title": "one"},
        {"user_obj": {}, "config_link": "scheme://second", "n_address": "localhost", "n_title": "two"},
    ]
    result = await execute(source, "prepare_sub", [records], batch=True, libraries=None, permitted=frozenset())
    assert result == [None, "scheme://second#two"]


@pytest.mark.asyncio
async def test_template_declaring_dependency_does_not_grant_permission():
    source = """
def transform(user):
    return str(decimal.Decimal(user['value']))
"""
    assert (
        await execute(source, "transform", [{"value": 42}], libraries="decimal", permitted=frozenset({"decimal"}))
        == "42"
    )
    with pytest.raises(TemplateError, match="dependency_denied"):
        await execute(source, "transform", [{"value": 42}], libraries="decimal", permitted=frozenset())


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
async def test_socket_runs_batch_and_reuses_source(tmp_path):
    source = "def transform_batch(users):\n    return [len(users)] * len(users)\n"
    async with runtime(tmp_path / "runner.sock") as (server, client):
        for users, expected in [([{}, {}], [2, 2]), ([{}, {}, {}], [3, 3, 3])]:
            assert await client.run(source, "transform", [users], batch=True, deadline_seconds=2) == expected
        assert list(server.sources.values()) == [source]


@pytest.mark.asyncio
async def test_timeout_reaps_worker_while_other_slot_serves_requests(tmp_path, monkeypatch):
    source = "def transform(value):\n    return value + 1\n"
    hanging = "import time\ntime.sleep(5)\ndef transform(value):\n    return value\n"
    async with runtime(tmp_path / "runner.sock") as (server, client):
        timed_out_worker = server.workers[0].process
        assert timed_out_worker is not None
        dispatched = asyncio.Event()
        run_worker = server.workers[0].run

        async def observe_dispatch(request, payload):
            dispatched.set()
            return await run_worker(request, payload)

        monkeypatch.setattr(server.workers[0], "run", observe_dispatch)
        slow = asyncio.create_task(client.run(hanging, "transform", [0], libraries="time", deadline_seconds=0.25))
        try:
            await asyncio.wait_for(dispatched.wait(), 2)
            assert server.pending == 1
            assert await client.run(source, "transform", [41], deadline_seconds=1) == 42
            assert not slow.done()
            with pytest.raises(TemplateError, match="timeout"):
                await slow
            await asyncio.wait_for(timed_out_worker.wait(), 2)
            assert timed_out_worker.returncode is not None
            assert await client.run(source, "transform", [99], deadline_seconds=2) == 100
        finally:
            if not slow.done():
                slow.cancel()
                await asyncio.gather(slow, return_exceptions=True)


@pytest.mark.asyncio
async def test_write_buffer_passes_all_users_to_native_extractor(tmp_path):
    path = tmp_path / "config.json"
    source = """
def transform_batch(users):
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


@pytest.mark.asyncio
async def test_worker_allows_threads_and_rejects_new_processes(tmp_path):
    source = """
async def transform(value):
    result = await asyncio.to_thread(int, value)
    try:
        await asyncio.create_subprocess_exec('/bin/true')
    except Exception:
        return result
    return None
"""
    async with runtime(tmp_path / "runner.sock") as (_, client):
        assert await client.run(source, "transform", ["42"], deadline_seconds=2) == 42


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
