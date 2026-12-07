import asyncio
from contextlib import asynccontextmanager

import pytest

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
    server = TemplateServer(workers=2, queue_limit=2, permitted=frozenset({"time"}), max_deadline=5)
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

        async def observe_dispatch(request):
            dispatched.set()
            return await run_worker(request)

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
