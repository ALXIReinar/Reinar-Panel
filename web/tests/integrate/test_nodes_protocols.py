"""
Интеграционные тесты для API виртуальных нод (nodes_protocols.py)
Тестируют CRUD операции с виртуальными нодами (протоколы на физических серверах)
"""

import httpx
import pytest

from template_runner.client import TemplateClient
from template_runner.server import TemplateServer
from web.tests.conftest import FakeAiohttpSession


@pytest.fixture
def client_peer():
    return '10.0.0.100'


@pytest.fixture
async def yaml_template_runner(client, tmp_path):
    runner = TemplateServer(workers=1, queue_limit=1, permitted=frozenset({"yaml", "secrets"}), max_deadline=3)
    path = tmp_path / "template.sock"
    template_client = TemplateClient(path)
    listener = None
    try:
        listener = await runner.start(path)
        client.app.state.template_runner = template_client
        yield
    finally:
        if listener is not None:
            listener.close()
            del client.app.state.template_runner
        await template_client.aclose()
        await runner.aclose()
        if listener is not None:
            await listener.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize('peer', ['10.0.0.101', '10.0.0.199'])
async def test_foreign_agent_denied(client, virtual_node_seed, db_pool, peer, monkeypatch):
    from unittest.mock import AsyncMock

    seed = virtual_node_seed
    render = AsyncMock(return_value='changed')
    monkeypatch.setattr('web.api.nodes.nodes_protocols.generate_config_link_from_raw_content', render)
    vnode = seed['vnode_id_2']
    await db_pool.execute("UPDATE nodes_protocols SET config_link='original' WHERE id=$1", vnode)
    transport = httpx.ASGITransport(app=client.app, client=(peer, 5555))
    base = '/api/v1/server/nodes/'
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as agent:
        startup = await agent.post(base + 'Test Physical Node 1/startup', json={'node_proto_ids': []})
        register = await agent.post(
            base + 'protocols/register',
            json={
                'node_id': seed['node_id_1'],
                'proto_id': seed['tmp_id'],
                'title': 'Unknown Agent',
                'proto_port': 8445,
            },
        )
        confirm = await agent.post(
            base + 'protocols/confirm',
            json={'node_proto_id': vnode, 'status': 2, 'title': 'Changed', 'config_content': '{}'},
        )
        assert [r.status_code for r in (startup, register, confirm)] == [404, 404, 404]
        render.assert_not_awaited()
        assert not client.app.state.cmd_center_aiohttp.calls
        row = await db_pool.fetchrow('SELECT reg_status, config_link FROM nodes_protocols WHERE id=$1', vnode)
        assert tuple(row) == (1, 'original')
        assert not await db_pool.fetchval("SELECT id FROM nodes_protocols WHERE title='Unknown Agent'")


@pytest.mark.asyncio
async def test_owner_changes_while_confirm_waits(client, virtual_node_seed, db_pool):
    import asyncio

    seed = virtual_node_seed
    vnode = seed['vnode_id_2']
    async with db_pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute('UPDATE nodes_protocols SET node_id=$2 WHERE id=$1', vnode, seed['node_id_2'])
            confirm = asyncio.create_task(
                client.post(
                    '/api/v1/server/nodes/protocols/confirm',
                    json={'node_proto_id': vnode, 'status': 2, 'config_content': '{}'},
                )
            )
            for _ in range(300):
                if await conn.fetchval(
                    'SELECT EXISTS(SELECT 1 FROM pg_stat_activity WHERE pg_backend_pid()=ANY(pg_blocking_pids(pid)))'
                ):
                    break
                await asyncio.sleep(0.01)
            else:
                pytest.fail('Запрос не дождался блокировки строки')
        assert (await confirm).status_code == 404
        assert await conn.fetchval('SELECT reg_status FROM nodes_protocols WHERE id=$1', vnode) == 1
        assert not client.app.state.cmd_center_aiohttp.calls


@pytest.mark.asyncio
async def test_second_agent_owns_only_its_config(client, virtual_node_seed, db_pool):
    seed = virtual_node_seed
    transport = httpx.ASGITransport(app=client.app, client=('10.0.0.101', 5555))
    base = '/api/v1/server/nodes/'
    await db_pool.execute('UPDATE nodes SET is_active=true WHERE id=$1', seed['node_id_2'])
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as agent:
        response = await agent.post(
            base + 'protocols/register',
            json={
                'node_id': seed['node_id_2'],
                'proto_id': seed['tmp_id'],
                'title': 'Second Agent',
                'proto_port': 9443,
                'config_path': '/tmp/second.json',
            },
        )
        assert response.status_code == 200
        own = response.json()['node_proto_id']
        foreign = seed['vnode_id_1']
        assert (
            await agent.post(base + 'protocols/confirm', json={'node_proto_id': own, 'status': 2})
        ).status_code == 200
        response = await agent.post(base + 'Test Physical Node 2/startup', json={'node_proto_ids': [own, foreign]})
        assert [n['node_proto_id'] for n in response.json()['nodes']] == [own]
        assert response.json()['missing'] == [foreign]


class TestGlobalNodeProtocols:
    url = "/api/v1/private/nodes/protocols/all"

    @pytest.mark.asyncio
    async def test_agent_rejects_template_without_disclosing_config(self, client, virtual_node_seed, db_pool):
        await db_pool.execute(
            "UPDATE proto_templates SET url_tmp='scheme://{{ 1+2 }}' WHERE id=$1", virtual_node_seed['tmp_id']
        )
        client.app.state.cmd_center_aiohttp = FakeAiohttpSession({'message': 'секрет конфига'}, status=422)
        await db_pool.execute(
            "UPDATE nodes_protocols SET config_link='before' WHERE id=$1", virtual_node_seed['vnode_id_1']
        )
        result = await client.put(
            '/api/v1/private/cmd_center/config_file/write',
            json={'node_proto_id': virtual_node_seed['vnode_id_1'], 'file_content': '{}'},
        )
        assert result.status_code == 422
        assert len(client.app.state.cmd_center_aiohttp.calls) == 1
        assert 'секрет' not in result.text
        assert 'шаблон' in result.text
        assert (
            await db_pool.fetchval(
                'SELECT config_link FROM nodes_protocols WHERE id=$1', virtual_node_seed['vnode_id_1']
            )
            == 'before'
        )

    @pytest.mark.asyncio
    async def test_global_list_without_config_secrets(self, client, db_pool, virtual_node_seed):
        seed = virtual_node_seed
        await db_pool.execute("UPDATE nodes_protocols SET config_link = 'secret' WHERE id = $1", seed["vnode_id_1"])
        response = await client.get(self.url)
        assert response.status_code == 200
        rows = response.json()["protocols"]
        assert [row["node_proto_id"] for row in rows] == [seed["vnode_id_1"], seed["vnode_id_2"], seed["vnode_id_3"]]
        assert rows[0] == {
            "node_proto_id": seed["vnode_id_1"],
            "node_id": seed["node_id_1"],
            "node_title": "Test Physical Node 1",
            "node_ip": "192.168.1.100",
            "node_private_ip": "10.0.0.100",
            "api_port": 8100,
            "node_is_active": True,
            "country_code": None,
            "tmp_id": seed["tmp_id"],
            "template_title": "test-TestProtocol-1",
            "core_id": 1,
            "core_title": "Xray",
            "title": "VNode1 With Ports",
            "proto_port": 8443,
            "metrics_port": 9090,
            "reg_status": 2,
            "user_visible": True,
            "is_verified": False,
            "verified_at": None,
            "has_config_link": True,
        }
        assert rows[1]["has_config_link"] is False
        assert rows[1]["proto_port"] is None
        assert rows[2]["node_is_active"] is False

    @pytest.mark.asyncio
    async def test_filters(self, client, virtual_node_seed, proto_template_seed):
        seed = virtual_node_seed
        first, second, third = seed["vnode_id_1"], seed["vnode_id_2"], seed["vnode_id_3"]
        for params, expected in [
            ({"node_id": seed["node_id_1"]}, [first, second]),
            ({"tmp_id": proto_template_seed["tmp_id_2"]}, []),
            ({"reg_status": 1}, [second]),
            ({"user_visible": False}, [second, third]),
            ({"is_active": False}, [third]),
            ({"is_active": True, "user_visible": False, "tmp_id": seed["tmp_id"]}, [second]),
        ]:
            response = await client.get(self.url, params=params)
            assert response.status_code == 200
            assert [row["node_proto_id"] for row in response.json()["protocols"]] == expected, params


class TestGetNodeProtocols:
    """Тесты для GET /api/v1/private/nodes/{node_id}/protocols"""

    @pytest.mark.asyncio
    async def test_get_node_protocols_empty(self, client, physical_node_seed):
        """Получение пустого списка (нет виртуальных нод на физической ноде)"""
        # У node_id_3 нет виртуальных нод
        node_id = physical_node_seed['node_id_3']
        response = await client.get(f"/api/v1/private/nodes/{node_id}/vnodes", params={"limit": 10, "offset": 0})

        assert response.status_code == 200
        data = response.json()
        assert "protocols" in data
        assert len(data["protocols"]) == 0

    @pytest.mark.asyncio
    async def test_get_node_protocols_with_data(self, client, virtual_node_seed):
        """Получение списка виртуальных нод на физической ноде"""
        node_id = virtual_node_seed['node_id_1']
        response = await client.get(f"/api/v1/private/nodes/{node_id}/vnodes", params={"limit": 10, "offset": 0})

        assert response.status_code == 200
        data = response.json()
        assert "protocols" in data
        assert len(data["protocols"]) == 2  # vnode1 и vnode2 на node_id_1

        # Проверяем структуру данных
        protocol = data["protocols"][0]
        assert {"reg_status", "template_title", "config_link", "config_path"} <= protocol.keys()
        assert "node_proto_id" in protocol
        assert "tmp_id" in protocol
        assert "title" in protocol
        assert "sub_node_address" in protocol

    @pytest.mark.asyncio
    async def test_get_node_protocols_pagination(self, client, virtual_node_seed):
        """Пагинация списка виртуальных нод"""
        node_id = virtual_node_seed['node_id_1']
        # Получаем первую виртуальную ноду
        response1 = await client.get(f"/api/v1/private/nodes/{node_id}/vnodes", params={"limit": 1, "offset": 0})
        assert response1.status_code == 200
        data1 = response1.json()
        assert len(data1["protocols"]) == 1

        # Получаем вторую виртуальную ноду
        response2 = await client.get(f"/api/v1/private/nodes/{node_id}/vnodes", params={"limit": 1, "offset": 1})
        assert response2.status_code == 200
        data2 = response2.json()
        assert len(data2["protocols"]) == 1

        # Проверяем что это разные ноды
        assert data1["protocols"][0]["title"] != data2["protocols"][0]["title"]


class TestGetVirtualNodeById:
    """Тесты для GET /api/v1/private/nodes/protocols/{np_id}"""

    @pytest.mark.asyncio
    async def test_get_vnode_success(self, client, virtual_node_seed):
        """Успешное получение виртуальной ноды по ID"""
        vnode_id = virtual_node_seed["vnode_id_1"]
        response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")

        assert response.status_code == 200
        data = response.json()
        assert "node_protocol" in data
        vnode = data["node_protocol"]
        assert {
            "tmp_id",
            "template_title",
            "reg_status",
            "metrics_command",
            "service_name",
            "updated_at",
        } <= vnode.keys()
        assert vnode["node_proto_id"] == vnode_id
        assert vnode["title"] == "VNode1 With Ports"
        assert vnode["sub_node_address"] == "vnode1.example.com"
        assert vnode["metrics_port"] == 9090
        assert vnode["proto_port"] == 8443
        assert vnode["config_path"] == "/etc/test-proto/config1.json"

    @pytest.mark.asyncio
    async def test_invalid_numeric_metrics_command(self, client, virtual_node_seed):
        url = f"/api/v1/private/nodes/protocols/{virtual_node_seed['vnode_id_1']}"
        transport = httpx.ASGITransport(app=client.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            assert (await http.put(url, json={"metrics_command": 1.0})).status_code == 422

    @pytest.mark.asyncio
    async def test_vnode_metrics_command(self, client, virtual_node_seed):
        url = f"/api/v1/private/nodes/protocols/{virtual_node_seed['vnode_id_1']}"
        for value, expected in [("metrics", "metrics"), (0, "metrics"), (None, None)]:
            assert (await client.put(url, json={"metrics_command": value})).status_code == 200
            assert (await client.get(url)).json()["node_protocol"].get("metrics_command") == expected

    @pytest.mark.asyncio
    async def test_vnode_without_template(self, client, db_pool, virtual_node_seed):
        vnode_id = virtual_node_seed["vnode_id_1"]
        await db_pool.execute("UPDATE nodes_protocols SET tmp_id = NULL WHERE id = $1", vnode_id)
        detail = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        assert detail.status_code == 200
        assert detail.json()["node_protocol"]["template_title"] is None
        node_id = virtual_node_seed["node_id_1"]
        response = await client.get(f"/api/v1/private/nodes/{node_id}/vnodes?limit=10")
        vnode = next(item for item in response.json()["protocols"] if item["node_proto_id"] == vnode_id)
        assert vnode["tmp_id"] is None

    @pytest.mark.asyncio
    async def test_get_vnode_not_found(self, client, db_seed):
        """Виртуальная нода не найдена (404)"""
        response = await client.get("/api/v1/private/nodes/protocols/9999")

        assert response.status_code == 404
        data = response.json()
        assert "не найдена" in data["detail"]["message"]


class TestUpdateVirtualNode:
    """Тесты для PUT /api/v1/private/nodes/protocols/update"""

    @pytest.mark.asyncio
    async def test_update_vnode_full(self, client, virtual_node_seed):
        """Полное обновление всех полей виртуальной ноды"""
        vnode_id = virtual_node_seed["vnode_id_2"]

        response = await client.put(
            f"/api/v1/private/nodes/protocols/{vnode_id}",
            json={
                "config_path": "/etc/updated-proto/new-config.json",
                "title": "Fully Updated Virtual Node",
                "metrics_port": 9091,
                "proto_port": 8444,
                "sub_node_address": "updated-vnode.example.com",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Виртуальная нода обновлена"

        # Проверяем что данные обновились в БД
        get_response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        updated_vnode = get_response.json()["node_protocol"]
        assert updated_vnode["config_path"] == "/etc/updated-proto/new-config.json"
        assert updated_vnode["title"] == "Fully Updated Virtual Node"
        assert updated_vnode["metrics_port"] == 9091
        assert updated_vnode["proto_port"] == 8444
        assert updated_vnode["sub_node_address"] == "updated-vnode.example.com"

    @pytest.mark.asyncio
    async def test_update_vnode_partial(self, client, virtual_node_seed):
        """Частичное обновление (только title и sub_node_address)"""
        vnode_id = virtual_node_seed["vnode_id_1"]

        response = await client.put(
            f"/api/v1/private/nodes/protocols/{vnode_id}",
            json={"title": "Partially Updated Title", "sub_node_address": "new-address.example.com"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что только указанные поля изменились
        get_response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        updated_vnode = get_response.json()["node_protocol"]
        assert updated_vnode["title"] == "Partially Updated Title"
        assert updated_vnode["sub_node_address"] == "new-address.example.com"
        # Старые значения сохранились
        assert updated_vnode["metrics_port"] == 9090
        assert updated_vnode["proto_port"] == 8443
        assert updated_vnode["config_path"] == "/etc/test-proto/config1.json"

    @pytest.mark.asyncio
    async def test_update_vnode_config_path(self, client, virtual_node_seed):
        """Обновление config_path (бизнес-кейс: изменение конфигурации)"""
        vnode_id = virtual_node_seed["vnode_id_1"]

        response = await client.put(
            f"/api/v1/private/nodes/protocols/{vnode_id}", json={"config_path": "/etc/new-path/config.json"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что путь обновился
        get_response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        updated_vnode = get_response.json()["node_protocol"]
        assert updated_vnode["config_path"] == "/etc/new-path/config.json"

    @pytest.mark.asyncio
    async def test_update_vnode_set_metrics_port(self, client, virtual_node_seed):
        """Установка metrics_port (бизнес-кейс: контроль уникальности портов)"""
        vnode_id = virtual_node_seed["vnode_id_2"]  # У этой ноды нет портов

        response = await client.put(f"/api/v1/private/nodes/protocols/{vnode_id}", json={"metrics_port": 9092})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что порт установлен
        get_response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        updated_vnode = get_response.json()["node_protocol"]
        assert updated_vnode["metrics_port"] == 9092

    @pytest.mark.asyncio
    async def test_update_vnode_set_proto_port(self, client, virtual_node_seed):
        """Установка proto_port (бизнес-кейс: контроль уникальности портов)"""
        vnode_id = virtual_node_seed["vnode_id_2"]  # У этой ноды нет портов

        response = await client.put(f"/api/v1/private/nodes/protocols/{vnode_id}", json={"proto_port": 8445})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что порт установлен
        get_response = await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")
        updated_vnode = get_response.json()["node_protocol"]
        assert updated_vnode["proto_port"] == 8445

    @pytest.mark.asyncio
    async def test_update_vnode_metrics_port_conflict(self, client, virtual_node_seed):
        """Две видимые виртуальные ноды на одном сервере не могут занять один metrics_port."""
        vnode_id = virtual_node_seed["vnode_id_2"]
        url = f"/api/v1/private/nodes/protocols/{vnode_id}"

        visibility = await client.put(url, json={"user_visible": True})
        assert visibility.status_code == 200
        response = await client.put(url, json={"metrics_port": 9090})

        assert response.status_code == 409
        data = response.json()
        assert data["detail"]["success"] is False
        assert "Конфликт портов" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_update_vnode_proto_port_conflict(self, client, virtual_node_seed):
        """Две видимые виртуальные ноды на одном сервере не могут занять один proto_port."""
        vnode_id = virtual_node_seed["vnode_id_2"]
        url = f"/api/v1/private/nodes/protocols/{vnode_id}"

        visibility = await client.put(url, json={"user_visible": True})
        assert visibility.status_code == 200
        response = await client.put(url, json={"proto_port": 8443})

        assert response.status_code == 409
        data = response.json()
        assert data["detail"]["success"] is False
        assert "Конфликт портов" in data["detail"]["message"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("port_field", "port"), [("metrics_port", 9090), ("proto_port", 8443)])
    async def test_show_vnode_with_conflicting_port(self, client, virtual_node_seed, port_field, port):
        """Скрытая нода сохраняет занятый порт, а попытка показать её возвращает 409."""
        vnode_id = virtual_node_seed["vnode_id_2"]
        url = f"/api/v1/private/nodes/protocols/{vnode_id}"

        update = await client.put(url, json={port_field: port})
        assert update.status_code == 200

        visibility = await client.put(url, json={"user_visible": True})
        assert visibility.status_code == 409
        assert "Конфликт портов" in visibility.json()["detail"]["message"]

        get_response = await client.get(url)
        assert get_response.status_code == 200
        vnode = get_response.json()["node_protocol"]
        assert vnode[port_field] == port
        assert vnode["user_visible"] is False

    @pytest.mark.asyncio
    async def test_update_vnode_not_found(self, client, db_seed):
        """Обновление несуществующей виртуальной ноды (404)"""
        response = await client.put("/api/v1/private/nodes/protocols/9919", json={"title": "Non-Existent Node"})

        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["success"] is False
        assert "не найдена" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_update_vnode_no_fields(self, client, virtual_node_seed):
        """Обновление без полей (пустой body)"""
        vnode_id = virtual_node_seed["vnode_id_1"]

        response = await client.put(f"/api/v1/private/nodes/protocols/{vnode_id}", json={})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "Нет полей для обновления" in data["message"]


class TestDeleteVirtualNode:
    """Тесты для DELETE /api/v1/private/nodes/protocols/{np_id}"""

    @pytest.mark.asyncio
    async def test_delete_vnode_success(self, client, virtual_node_seed, db_pool):
        """Успешное удаление виртуальной ноды"""
        vnode_id = virtual_node_seed["vnode_id_3"]

        response = await client.delete(f"/api/v1/private/nodes/protocols/{vnode_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Виртуальная нода удалена"

        # Проверяем что нода действительно удалена из БД
        async with db_pool.acquire() as conn:
            vnode_exists = await conn.fetchval("SELECT EXISTS(SELECT 1 FROM nodes_protocols WHERE id = $1)", vnode_id)
            assert vnode_exists is False


class TestRegisterVirtualNode:
    """Тесты для POST /api/v1/server/nodes/protocols/register"""

    @pytest.mark.asyncio
    async def test_register_vnode_success_full_params(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Успешная регистрация виртуальной ноды со всеми параметрами"""
        # Используем tmp_id напрямую из фикстуры (protocols таблица удалена)
        tmp_id = proto_template_seed["tmp_id"]
        node_id = physical_node_seed["node_id_1"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": node_id,
                "title": "Full Params Virtual Node Test",
                "metrics_port": 9095,
                "proto_port": 8450,
                "config_path": "/etc/vpn/config-test.json",
                "constant_node_data_obj": {"key": "value", "nested": {"data": 123}},
                "sub_node_address": "test-vnode.example.com",
                "metrics_command": "custom-metrics-cmd",
                "reload_core_command": "custom-reload-cmd",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Виртуальная нода поставлена на регистрацию"
        assert "node_proto_id" in data
        assert "title" in data
        assert data["title"] == "Full Params Virtual Node Test"

        # Проверяем что запись создалась в БД с правильными данными
        node_proto_id = data["node_proto_id"]
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode is not None
            assert vnode["node_id"] == node_id
            assert vnode["tmp_id"] == tmp_id
            assert vnode["metrics_port"] == 9095
            assert vnode["proto_port"] == 8450
            assert vnode["config_path"] == "/etc/vpn/config-test.json"
            assert vnode["constant_node_data_obj"] == {"key": "value", "nested": {"data": 123}}
            assert vnode["sub_node_address"] == "test-vnode.example.com"
            assert vnode["metrics_command"] == "custom-metrics-cmd"
            assert vnode["reload_core_command"] == "custom-reload-cmd"
            assert vnode["reg_status"] == 1  # pending по умолчанию

    @pytest.mark.asyncio
    async def test_register_vnode_success_minimal_params(
        self, client, physical_node_seed, proto_template_seed, db_pool
    ):
        """Успешная регистрация с минимальными обязательными параметрами"""
        # Используем tmp_id напрямую из фикстуры
        tmp_id = proto_template_seed["tmp_id"]
        node_id = physical_node_seed["node_id_1"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": node_id,
                "title": "Minimal Node",
                "proto_port": 8451,
                "config_path": "/etc/vpn/minimal.json",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "node_proto_id" in data

        # Проверяем дефолтные значения в БД
        node_proto_id = data["node_proto_id"]
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["metrics_port"] is None
            assert vnode["constant_node_data_obj"] == {}  # Дефолт пустой объект
            assert vnode["sub_node_address"] is None
            assert vnode["metrics_command"] is None
            assert vnode["reload_core_command"] is None
            assert vnode["reg_status"] == 1

    @pytest.mark.asyncio
    async def test_register_vnode_with_optional_commands(
        self, client, physical_node_seed, proto_template_seed, db_pool
    ):
        """Регистрация с кастомными командами метрик и перезагрузки"""
        tmp_id = proto_template_seed["tmp_id"]
        node_id = physical_node_seed["node_id_1"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": node_id,
                "title": "Node with Commands",
                "proto_port": 8452,
                "config_path": "/etc/vpn/commands.json",
                "metrics_command": "docker exec xray-metrics curl localhost:9999/stats",
                "reload_core_command": "systemctl reload xray-custom",
            },
        )

        assert response.status_code == 200
        data = response.json()
        node_proto_id = data["node_proto_id"]

        # Проверяем команды сохранились
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["metrics_command"] == "docker exec xray-metrics curl localhost:9999/stats"
            assert vnode["reload_core_command"] == "systemctl reload xray-custom"

    @pytest.mark.asyncio
    async def test_register_vnode_constant_node_data_default(
        self, client, physical_node_seed, proto_template_seed, db_pool
    ):
        """Проверка что constant_node_data_obj по умолчанию устанавливается как {}"""

        tmp_id = proto_template_seed["tmp_id"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": physical_node_seed["node_id_1"],
                "title": "Default Data Node",
                "proto_port": 8453,
                "config_path": "/etc/vpn/default.json",
                "constant_node_data_obj": None,  # Явно передаём None
            },
        )

        assert response.status_code == 200
        node_proto_id = response.json()["node_proto_id"]

        # Проверяем что в БД сохранился пустой объект
        async with db_pool.acquire() as conn:
            constant_data = await conn.fetchval(
                "SELECT constant_node_data_obj FROM nodes_protocols WHERE id = $1", node_proto_id
            )
            assert constant_data == {}

    @pytest.mark.asyncio
    async def test_register_vnode_invalid_proto_id(self, client, physical_node_seed):
        """Регистрация с несуществующим proto_id (404)"""
        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": 32000,  # Несуществующий протокол (в диапазоне smallint)
                "node_id": physical_node_seed["node_id_1"],
                "title": "Invalid Proto",
                "proto_port": 8454,
                "config_path": "/etc/vpn/invalid.json",
            },
        )

        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["success"] is False
        assert "не найдены" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_register_vnode_invalid_node_id(self, client, proto_template_seed, db_pool):
        """Регистрация с несуществующим node_id (404)"""
        tmp_id = proto_template_seed["tmp_id"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": 32000,  # Несуществующая физическая нода (в диапазоне smallint)
                "title": "Invalid Node",
                "proto_port": 8455,
                "config_path": "/etc/vpn/invalid-node.json",
            },
        )

        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["success"] is False
        assert "не найдены" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_register_vnode_check_db_status_pending(
        self, client, physical_node_seed, proto_template_seed, db_pool
    ):
        """Проверка что reg_status устанавливается в 1 (pending) по умолчанию"""
        tmp_id = proto_template_seed["tmp_id"]

        response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": tmp_id,  # API принимает proto_id как alias для tmp_id
                "node_id": physical_node_seed["node_id_1"],
                "title": "Status Pending Node",
                "proto_port": 8456,
                "config_path": "/etc/vpn/status.json",
            },
        )

        assert response.status_code == 200
        node_proto_id = response.json()["node_proto_id"]

        # Проверяем статус в БД
        async with db_pool.acquire() as conn:
            reg_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert reg_status == 1  # pending


class TestConfirmVirtualNode:
    """Тесты для POST /api/v1/server/nodes/protocols/confirm"""

    @pytest.mark.asyncio
    async def test_confirm_vnode_success_status(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Успешное подтверждение со статусом success (2)"""
        # Создаём виртуальную ноду в статусе pending
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Pending Node",
                8460,
                "/tmp/pending.json",
            )

        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,  # success
                "title": "Confirmed Success Node",
                "config_path": "/etc/vpn/confirmed.json",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Виртуальная нода сменила статус регистрации"

        # Проверяем обновление в БД
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["reg_status"] == 2  # success
            assert vnode["title"] == "Confirmed Success Node"
            assert vnode["config_path"] == "/etc/vpn/confirmed.json"

    @pytest.mark.asyncio
    async def test_confirm_vnode_failed_status(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Подтверждение со статусом failed (3)"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Pending Failed Node",
                8461,
                "/tmp/pending-fail.json",
            )

        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 3,  # failed
                "title": "Failed Registration Node",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем статус failed в БД
        async with db_pool.acquire() as conn:
            reg_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert reg_status == 3  # failed

    @pytest.mark.asyncio
    async def test_confirm_vnode_string_status(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Поддержка строковых статусов: "success" → 2, "failed" → 3"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "String Status Node",
                8462,
                "/tmp/string-status.json",
            )

        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": "success",  # Строковый статус
            },
        )

        assert response.status_code == 200

        # Проверяем что строка преобразовалась в int
        async with db_pool.acquire() as conn:
            reg_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert reg_status == 2

    @pytest.mark.asyncio
    async def test_confirm_vnode_update_params(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Обновление параметров при подтверждении (config_path, commands)"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Update Params Node",
                8463,
                "/tmp/old-config.json",
            )

        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,
                "config_path": "/etc/vpn/new-config.json",
                "reload_core_command": "systemctl reload vpn-core",
                "metrics_command": "curl localhost:9999/metrics",
                "constant_node_data_obj": {"updated": True, "version": 2},
            },
        )

        assert response.status_code == 200

        # Проверяем обновлённые параметры
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["config_path"] == "/etc/vpn/new-config.json"
            assert vnode["reload_core_command"] == "systemctl reload vpn-core"
            assert vnode["metrics_command"] == "curl localhost:9999/metrics"
            assert vnode["constant_node_data_obj"] == {"updated": True, "version": 2}

    @pytest.mark.asyncio
    async def test_confirm_vnode_partial_update(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Частичное обновление - только status и title"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status, metrics_command)
                VALUES ($1, $2, $3, $4, $5, 1, $6)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Old Title",
                8464,
                "/etc/vpn/partial.json",
                "old-metrics-cmd",
            )

        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,
                "title": "Updated Title Only",
                # Не передаём config_path, metrics_command и другие поля
            },
        )

        assert response.status_code == 200

        # Проверяем что обновились только указанные поля
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["reg_status"] == 2
            assert vnode["title"] == "Updated Title Only"
            # Старые значения сохранились
            assert vnode["config_path"] == "/etc/vpn/partial.json"
            assert vnode["metrics_command"] == "old-metrics-cmd"

    @pytest.mark.asyncio
    async def test_confirm_vnode_not_found(self, client, db_seed):
        """Подтверждение несуществующей виртуальной ноды (404)"""
        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": 32000,  # Несуществующая нода (в диапазоне int)
                "status": 2,
            },
        )

        assert response.status_code == 404
        data = response.json()
        assert data["detail"]["success"] is False
        assert "нода не найдена" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_confirm_vnode_updates_reg_status(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Проверка что reg_status корректно обновляется в БД"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Status Update Node",
                8465,
                "/tmp/status-update.json",
            )

            # Проверяем начальный статус
            initial_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert initial_status == 1  # pending

        # Подтверждаем со статусом success
        response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,
            },
        )

        assert response.status_code == 200

        # Проверяем что статус обновился
        async with db_pool.acquire() as conn:
            updated_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert updated_status == 2  # success


class TestRegisterConfirmFlow:
    """Интеграционные тесты полного цикла register → confirm"""

    @pytest.mark.asyncio
    async def test_full_registration_flow_success(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Полный цикл: register → confirm success → проверка БД"""

        # Шаг 1: Регистрация
        register_response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": proto_template_seed["tmp_id"],
                "node_id": physical_node_seed["node_id_1"],
                "title": "Full Flow Node",
                "proto_port": 8470,
                "config_path": "/tmp/flow.json",
                "constant_node_data_obj": {"flow": "test"},
            },
        )

        assert register_response.status_code == 200
        register_data = register_response.json()
        node_proto_id = register_data["node_proto_id"]

        # Проверяем статус pending после регистрации
        async with db_pool.acquire() as conn:
            reg_status = await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert reg_status == 1  # pending

        # Шаг 2: Подтверждение
        confirm_response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,  # success
                "title": "Full Flow Confirmed",
                "config_path": "/etc/vpn/flow-confirmed.json",
                "constant_node_data_obj": {"flow": "confirmed", "ready": True},
            },
        )

        assert confirm_response.status_code == 200

        # Шаг 3: Финальная проверка БД
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["reg_status"] == 2  # success
            assert vnode["title"] == "Full Flow Confirmed"
            assert vnode["config_path"] == "/etc/vpn/flow-confirmed.json"
            assert vnode["constant_node_data_obj"] == {"flow": "confirmed", "ready": True}

    @pytest.mark.asyncio
    async def test_full_registration_flow_failed(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Полный цикл с неудачной регистрацией: register → confirm failed → проверка БД"""
        # Регистрация
        register_response = await client.post(
            "/api/v1/server/nodes/protocols/register",
            json={
                "proto_id": proto_template_seed["tmp_id"],
                "node_id": physical_node_seed["node_id_1"],
                "title": "Failed Flow Node",
                "proto_port": 8471,
                "config_path": "/tmp/failed-flow.json",
            },
        )

        assert register_response.status_code == 200
        node_proto_id = register_response.json()["node_proto_id"]

        # Подтверждение с failed статусом
        confirm_response = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": "failed",  # Строковый статус
                "title": "Failed Registration",
            },
        )

        assert confirm_response.status_code == 200

        # Проверяем failed статус в БД
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["reg_status"] == 3  # failed
            assert vnode["title"] == "Failed Registration"

    @pytest.mark.asyncio
    async def test_confirm_idempotency(self, client, physical_node_seed, proto_template_seed, db_pool):
        """Повторное подтверждение одной и той же ноды (идемпотентность)"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Idempotent Node",
                8472,
                "/tmp/idempotent.json",
            )

        # Первое подтверждение
        first_confirm = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,
                "title": "Confirmed Once",
            },
        )
        assert first_confirm.status_code == 200

        # Второе подтверждение той же ноды
        second_confirm = await client.post(
            "/api/v1/server/nodes/protocols/confirm",
            json={
                "node_proto_id": node_proto_id,
                "status": 2,
                "title": "Confirmed Twice",
            },
        )
        assert second_confirm.status_code == 200

        # Проверяем что обновление прошло успешно
        async with db_pool.acquire() as conn:
            vnode = await conn.fetchrow("SELECT * FROM nodes_protocols WHERE id = $1", node_proto_id)
            assert vnode["reg_status"] == 2
            assert vnode["title"] == "Confirmed Twice"  # Обновилось при повторном вызове


class TestConfirmReinitPush:
    """После confirm со status=2 админка просит нод-клиент реинициализировать ноду (требования 4.8, 4.9)"""

    CONFIRM_URL = "/api/v1/server/nodes/protocols/confirm"
    REINIT_PATH = "/api/v1/server/node/reinit"

    async def test_rejected_expression_preserves_link(self, client, virtual_node_seed, db_pool):
        seed = virtual_node_seed
        vnode = seed['vnode_id_2']
        await db_pool.execute("UPDATE nodes_protocols SET config_link='old' WHERE id=$1", vnode)
        await db_pool.execute(
            "UPDATE proto_templates SET url_tmp='scheme://{{ 3 + 4 }}', config2json_script=NULL WHERE id=$1",
            seed['tmp_id'],
        )
        response = await client.post(
            self.CONFIRM_URL, json={'node_proto_id': vnode, 'status': 2, 'config_content': '{}'}
        )
        assert response.status_code == 422
        row = await db_pool.fetchrow('SELECT reg_status, config_link FROM nodes_protocols WHERE id=$1', vnode)
        assert tuple(row) == (1, 'old')
        assert not client.app.state.cmd_center_aiohttp.calls

    async def test_invalid_hysteria_config_keeps_registration_pending(
        self, client, physical_node_seed, db_pool, yaml_template_runner
    ):
        """Ошибка YAML не меняет статус и не запускает reinit, корректный повтор завершает регистрацию."""
        async with db_pool.acquire() as conn:
            vnode_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                SELECT $1, id, 'Hysteria test', 8443, '/tmp/hysteria.yaml', 1
                FROM proto_templates WHERE title = 'hysteria-hy2-tls'
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
            )
        session = FakeAiohttpSession()
        client.app.state.cmd_center_aiohttp = session
        body = {"node_proto_id": vnode_id, "status": "success", "config_content": "listen: ["}

        invalid = await client.post(self.CONFIRM_URL, json=body)

        assert invalid.status_code == 422
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT reg_status, config_link FROM nodes_protocols WHERE id = $1", vnode_id)
        assert row["reg_status"] == 1
        assert not row["config_link"]
        assert session.calls == []

        body["config_content"] = "listen: :8443\nauth:\n  type: userpass\n  userpass: {}\n"
        valid = await client.post(self.CONFIRM_URL, json=body)

        assert valid.status_code == 200
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow("SELECT reg_status, config_link FROM nodes_protocols WHERE id = $1", vnode_id)
        assert row["reg_status"] == 2
        assert row["config_link"].startswith("hysteria2://{user_uuid}@")
        assert len(session.calls) == 1

    @staticmethod
    async def _pending_vnode(db_pool, physical_node_seed, proto_template_seed) -> tuple[int, str]:
        """Создаёт ноду в статусе pending; возвращает её id и ожидаемый адрес реинициализации"""
        async with db_pool.acquire() as conn:
            node_proto_id = await conn.fetchval(
                """
                INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path, reg_status)
                VALUES ($1, $2, $3, $4, $5, 1)
                RETURNING id
                """,
                physical_node_seed["node_id_1"],
                proto_template_seed["tmp_id"],
                "Reinit Push Node",
                8470,
                "/tmp/reinit-push.json",
            )
            node = await conn.fetchrow(
                "SELECT private_ip, api_port FROM nodes WHERE id = $1", physical_node_seed["node_id_1"]
            )
        return node_proto_id, f"http://{node['private_ip']}:{node['api_port']}{TestConfirmReinitPush.REINIT_PATH}"

    @pytest.mark.asyncio
    async def test_confirm_success_pushes_reinit(self, client, physical_node_seed, proto_template_seed, db_pool):
        """status=2 → один POST на reinit нод-клиента этой физической ноды с [node_proto_id]"""
        node_proto_id, reinit_url = await self._pending_vnode(db_pool, physical_node_seed, proto_template_seed)
        session = FakeAiohttpSession()
        client.app.state.cmd_center_aiohttp = session

        response = await client.post(self.CONFIRM_URL, json={"node_proto_id": node_proto_id, "status": 2})

        assert response.status_code == 200
        reinit_calls = [c for c in session.calls if c[1].endswith(self.REINIT_PATH)]
        assert reinit_calls == [("POST", reinit_url, {"node_proto_ids": [node_proto_id]})]

    @pytest.mark.asyncio
    async def test_confirm_failed_status_does_not_push(self, client, physical_node_seed, proto_template_seed, db_pool):
        """status=3 (ошибка регистрации) → нод-клиент не трогаем"""
        node_proto_id, _ = await self._pending_vnode(db_pool, physical_node_seed, proto_template_seed)
        session = FakeAiohttpSession()
        client.app.state.cmd_center_aiohttp = session

        response = await client.post(self.CONFIRM_URL, json={"node_proto_id": node_proto_id, "status": 3})

        assert response.status_code == 200
        assert not [c for c in session.calls if c[1].endswith(self.REINIT_PATH)]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "session",
        [FakeAiohttpSession(raise_error=True), FakeAiohttpSession(status=500)],
        ids=["нод-клиент недоступен", "нод-клиент ответил 500"],
    )
    async def test_confirm_succeeds_when_push_fails(
        self, client, physical_node_seed, proto_template_seed, db_pool, session
    ):
        """Ошибка push не отменяет подтверждение и не возвращает ошибку скрипту установки"""
        node_proto_id, _ = await self._pending_vnode(db_pool, physical_node_seed, proto_template_seed)
        client.app.state.cmd_center_aiohttp = session

        response = await client.post(self.CONFIRM_URL, json={"node_proto_id": node_proto_id, "status": 2})

        assert response.status_code == 200
        assert response.json()["success"] is True
        async with db_pool.acquire() as conn:
            assert await conn.fetchval("SELECT reg_status FROM nodes_protocols WHERE id = $1", node_proto_id) == 2
