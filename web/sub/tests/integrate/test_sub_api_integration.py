"""
Integration тесты для GET /sub/{b64_id} - выдача подписки для VPN-клиента.

GET /sub/{b64_id}:
1. Проверяет валидность подписки через get_sub_links()
2. Группирует локации и передаёт их локальному исполнителю шаблонов
3. Формирует response с заголовками для VPN-клиента
4. Возвращает base64-encoded список ссылок

Критические SQL фильтры:
- ps.is_active = true (только активные подписки)
- u.is_deleted = false (только неудалённые пользователи)
- u.traffic_used_day_mb < sp.traffic_limit_day (в пределах лимита)
- ps.expire_date > now() (не истёкшие)
- np.user_visible = true (только видимые ноды)
"""

import pytest  # noqa: I001
import asyncio
import base64
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI

from web.sub.api.sub_api import router
from web.sub.data.postgres import PgSql


pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="session")
def test_app():
    """
    FastAPI приложение для тестирования sub_api (создаётся один раз на сессию).
    """
    app = FastAPI()
    app.include_router(router)
    return app


@pytest.fixture(scope="function")
async def test_client(test_app, db_pool, sub_api_seed, template_runtime):
    """
    HTTP клиент для тестирования API (создаётся для каждого теста).

    Setup:
    1. Устанавливает db_pool в app.state.pg_pool
    2. Создаёт httpx.AsyncClient с ASGITransport

    Teardown:
    1. Закрывает AsyncClient (автоматически через context manager)
    2. Очищает state
    """
    try:
        # Setup: устанавливаем db_pool
        test_app.state.pg_pool = db_pool
        test_app.state.template_client = template_runtime[1]
        # Создаём HTTP клиент
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        # Teardown: очищаем state
        if hasattr(test_app.state, 'pg_pool'):
            delattr(test_app.state, 'pg_pool')
        delattr(test_app.state, 'template_client')


@asynccontextmanager
async def use_subscription_template(db_pool, vnode_ids, script, libraries=None):
    async with db_pool.acquire() as conn:
        original = await conn.fetch('SELECT id, tmp_id FROM nodes_protocols WHERE id = ANY($1)', vnode_ids)
        template_id = await conn.fetchval(
            '''INSERT INTO proto_templates
                   (title, status, required_user_data_obj, constant_user_data_obj, sub_prepare_script, sub_required_libs)
               VALUES ($1, 1, $2, $3, $4, $5) RETURNING id''',
            'test-subscription-ipc',
            {'user_uuid': '{USER_UUID}'},
            {},
            script,
            libraries,
        )
        try:
            await conn.execute('UPDATE nodes_protocols SET tmp_id = $1 WHERE id = ANY($2)', template_id, vnode_ids)
            yield conn
        finally:
            await conn.executemany(
                'UPDATE nodes_protocols SET tmp_id = $1 WHERE id = $2',
                [(row['tmp_id'], row['id']) for row in original],
            )
            await conn.execute('DELETE FROM proto_templates WHERE id = $1', template_id)


@pytest.mark.parametrize('override', [None, '2001:db8::2', 'пример.рф', '192.0.2.1'])
async def test_vless_authority(test_client, db_pool, sub_api_seed, override):
    from urllib.parse import urlsplit

    vnode = sub_api_seed['vnode_id_10']
    async with db_pool.acquire() as conn:
        node = await conn.fetchval(
            'UPDATE nodes_protocols SET sub_node_address=$1 WHERE id=$2 RETURNING node_id', override, vnode
        )
        original = await conn.fetchval('SELECT ip FROM nodes WHERE id=$1', node)
        try:
            await conn.execute("UPDATE nodes SET ip='2001:db8::1' WHERE id=$1", node)
            response = await test_client.get(f"/api/v1/public/sub/{sub_api_seed['active_user']['b64_id']}")
            links = base64.b64decode(response.content).decode().splitlines()
            uri = next(
                urlsplit(link) for link in links if 'vnode11.test.com' not in link and link.startswith('vless://')
            )
            host = (override or '2001:db8::1').encode('idna').decode()
            assert uri.hostname == host
            assert uri.port == 443
            assert 'encryption=none' in uri.query
            assert uri.netloc.count('[') == uri.netloc.count(']') == int(':' in host)
        finally:
            await conn.execute('UPDATE nodes SET ip=$1 WHERE id=$2', original, node)
            await conn.execute("UPDATE nodes_protocols SET sub_node_address='vnode10.test.com' WHERE id=$1", vnode)


async def test_subscription_meta(test_client, sub_api_seed):
    path = "/api/v1/public/sub/"
    token = sub_api_seed["active_user"]["b64_id"]
    response = await test_client.get(f"{path}{token}/meta")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["status"] == "active"
    assert data["traffic"] == {
        "used_mb": 0,
        "limit_mb": None,
        "used_day_mb": 500,
        "limit_day_mb": 10240,
        "infinite": False,
    }
    assert data["available_formats"] == ["happ", "hiddify", "karing"]
    assert data["plan_title"] and data["tg_bot_link"] and data["expire_date"]
    assert "uuid" not in data and "user_id" not in data
    for key, status in [("limit_exceeded", "traffic_limited"), ("expired", "expired"), ("inactive", "inactive")]:
        token = sub_api_seed["invalid_users"][key]["b64_id"]
        result = await test_client.get(f"{path}{token}/meta")
        assert result.status_code == 200 and result.json()["status"] == status
        assert result.json()["available_formats"] == []
    deleted = sub_api_seed["invalid_users"]["deleted"]["b64_id"]
    for token in [deleted, "missing-token-123456"]:
        assert (await test_client.get(f"{path}{token}/meta")).status_code == 404


async def test_meta_matches_download_limits(test_client, sub_api_seed, db_pool):
    token = sub_api_seed["active_user"]["b64_id"]
    path = f"/api/v1/public/sub/{token}"
    await db_pool.execute("UPDATE user_subs SET used_mb_limit=0 WHERE b64_id=$1", token)
    assert (await test_client.get(path + "?format=conf")).status_code == 404
    assert (await test_client.get(path + "/meta")).json()["status"] == "traffic_limited"
    await db_pool.execute("UPDATE user_subs SET infinite_expire=true, infinite_traffic=true WHERE b64_id=$1", token)
    data = (await test_client.get(path + "/meta")).json()
    assert data["status"] == "active" and data["expire_date"] is None and data["traffic"]["infinite"]


async def test_meta_validates_uri_formats_with_normalize_url(test_client, sub_api_seed, db_pool):
    """/meta исключает URI-форматы, не прошедшие normalize_url, оставляя валидный conf и валидный IPv6 URI."""
    b64_id = sub_api_seed["active_user"]["b64_id"]
    vnode_ids = [sub_api_seed["vnode_id_10"], sub_api_seed["vnode_id_11"]]

    # 1. Битая URI-ссылка (незакрытая скобка IPv6) + валидный conf -> только conf
    broken_source = """
def prepare_sub(rows):
    return [{"config_link": {"default": "vless://uuid@[2001:db8::1:443#bad"}, "conf": "[Interface]\\nPrivateKey=x"} for _ in rows]
"""
    async with use_subscription_template(db_pool, vnode_ids, broken_source):
        meta = await test_client.get(f"/api/v1/public/sub/{b64_id}/meta")
    assert meta.status_code == 200
    assert meta.json()["available_formats"] == ["conf"]

    # 2. Валидный IPv6 URI (скобки добавляет сам sub_prepare_script) -> happ, hiddify, karing включаются
    valid_ipv6_source = """
def prepare_sub(rows):
    out = []
    for row in rows:
        addr = row["n_address"]
        if ":" in addr and not addr.startswith("["):
            addr = f"[{addr}]"
        out.append({"config_link": {"default": f"vless://uuid@{addr}:443?security=reality#ok"}})
    return out
"""
    async with use_subscription_template(db_pool, vnode_ids, valid_ipv6_source) as conn:
        await conn.execute(
            "UPDATE nodes_protocols SET sub_node_address = '2001:db8::1' WHERE id = ANY($1::int[])", vnode_ids
        )
        meta_ok = await test_client.get(f"/api/v1/public/sub/{b64_id}/meta")
    assert meta_ok.status_code == 200
    assert meta_ok.json()["available_formats"] == ["happ", "hiddify", "karing"]


class TestGetSubEndpoint:
    """Integration тесты для GET /sub/{b64_id}"""

    async def test_get_sub_batches_locations_with_the_same_template(self, test_client, sub_api_seed, db_pool):
        """Обе локации попадают в один вызов, ответ сохраняет порядок запроса к БД."""
        source = '''
def prepare_sub(rows):
    return [{'conf': str(len(rows)) + ':' + row['n_address']} for row in rows]
'''
        b64_id = sub_api_seed['active_user']['b64_id']
        vnode_ids = [sub_api_seed['vnode_id_10'], sub_api_seed['vnode_id_11']]
        async with use_subscription_template(db_pool, vnode_ids, source) as conn:
            _, locations = await PgSql(conn).sub.get_sub_links(b64_id)
            meta = await test_client.get(f'/api/v1/public/sub/{b64_id}/meta')
            assert meta.status_code == 200 and meta.json()["available_formats"] == ["conf"]
            response = await test_client.get(f'/api/v1/public/sub/{b64_id}?format=conf')
        assert response.status_code == 200
        assert response.json() == [
            {'sub_node_id': row['sub_node_id'], 'title': row['title'], 'config': f'2:{row["node_address"]}'}
            for row in locations
        ]

    async def test_get_sub_unserializable_location_keeps_neighbor(self, test_client, sub_api_seed, db_pool):
        """P2: несериализуемый результат одной локации не убирает из подписки соседнюю локацию."""
        source = '''
def prepare_sub(rows):
    out = []
    for row in rows:
        if row['n_address'] == 'vnode10.test.com':
            out.append({'conf': {1, 2}})
        else:
            out.append({'conf': 'ok:' + row['n_address']})
    return out
'''
        b64_id = sub_api_seed['active_user']['b64_id']
        vnode_ids = [sub_api_seed['vnode_id_10'], sub_api_seed['vnode_id_11']]
        async with use_subscription_template(db_pool, vnode_ids, source) as conn:
            _, locations = await PgSql(conn).sub.get_sub_links(b64_id)
            response = await test_client.get(f'/api/v1/public/sub/{b64_id}?format=conf')
        assert response.status_code == 200
        expected = [row for row in locations if row['node_address'] == 'vnode11.test.com']
        assert response.json() == [
            {'sub_node_id': row['sub_node_id'], 'title': row['title'], 'config': 'ok:vnode11.test.com'}
            for row in expected
        ]

    @pytest.mark.parametrize('phase', ['initialization', 'call'])
    async def test_get_sub_timeout_releases_worker_and_keeps_other_locations(
        self,
        test_client,
        sub_api_seed,
        db_pool,
        template_runtime,
        monkeypatch,
        phase,
    ):
        """Задержка на каждом этапе ограничена дедлайном и не мешает соседнему запросу."""
        delay = 'time.sleep(10)\n'
        source = 'import time\n'
        if phase == 'initialization':
            source += delay
        source += 'def prepare_sub(rows):\n'
        if phase == 'call':
            source += '    ' + delay
        source += '    return [{"config_link": {"default": "test://slow"}} for row in rows]\n'

        server, _ = template_runtime
        dispatched = asyncio.get_running_loop().create_future()
        for worker in server.workers:

            async def observe(request, payload, worker=worker, run=worker.run):
                if request['source'] == source and not dispatched.done():
                    dispatched.set_result(worker.process)
                return await run(request, payload)

            monkeypatch.setattr(worker, 'run', observe)

        vnode_id = sub_api_seed['vnode_id_10']
        path = f'/api/v1/public/sub/{sub_api_seed["active_user"]["b64_id"]}'
        async with use_subscription_template(db_pool, [vnode_id], source, 'time') as conn:
            slow = asyncio.create_task(test_client.get(path))
            try:
                worker_process = await asyncio.wait_for(dispatched, 4)
                assert worker_process is not None
                await conn.execute('UPDATE nodes_protocols SET user_visible = false WHERE id = $1', vnode_id)
                try:
                    neighbor = await asyncio.wait_for(test_client.get(path), 1.5)
                    assert not slow.done()
                finally:
                    await conn.execute('UPDATE nodes_protocols SET user_visible = true WHERE id = $1', vnode_id)
                response = await asyncio.wait_for(slow, 4)
                assert neighbor.status_code == response.status_code == 200
                assert base64.b64decode(response.content) == base64.b64decode(neighbor.content)
                assert b'vnode11.test.com' in base64.b64decode(response.content)
                await asyncio.wait_for(worker_process.wait(), 2)
                assert worker_process.returncode is not None
                assert server.pending == 0
            finally:
                if not slow.done():
                    slow.cancel()
                await asyncio.gather(slow, return_exceptions=True)
        recovered = await test_client.get(path)
        assert recovered.status_code == 200
        assert b'vnode10.test.com' in base64.b64decode(recovered.content)

    async def test_get_sub_selects_template_variant(self, test_client, sub_api_seed, db_pool):
        vnode_id = sub_api_seed['vnode_id_10']
        profile = '[Interface]\nAddress = 10.0.0.2/32\n\n[Peer]\nEndpoint = vpn.example:443\n'
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow('SELECT tmp_id, title FROM nodes_protocols WHERE id = $1', vnode_id)
            sub_node_id = await conn.fetchval(
                'SELECT id FROM vnodes_sub_plans WHERE sub_plan_id = $1 AND node_proto_id = $2',
                sub_api_seed['plan_id'],
                vnode_id,
            )
            template_id = await conn.fetchval(
                """
                INSERT INTO proto_templates
                    (title, status, required_user_data_obj, constant_user_data_obj, sub_prepare_script)
                VALUES ($1, 1, $2, $3, $4)
                RETURNING id
                """,
                'test-subscription-client-context',
                {'user_uuid': '{USER_UUID}'},
                {},
                (
                    'def prepare_sub(rows):\n'
                    '    return [{"config_link": {"default": "test://default", "karing": "test://karing", '
                    f'"hiddify": None}}, "conf": {profile!r}}} for _ in rows]\n'
                ),
            )
            try:
                await conn.execute('UPDATE nodes_protocols SET tmp_id = $1 WHERE id = $2', template_id, vnode_id)
                path = f"/api/v1/public/sub/{sub_api_seed['active_user']['b64_id']}"
                for query, user_agent, expected in [
                    ('', '  Karing/1.2.26 platform/ios  ', 'test://karing'),
                    ('', '', 'test://default'),
                    ('', 'Mozilla/5.0', 'test://default'),
                    ('?format=happ', 'Karing/1.2.26', 'test://default'),
                    ('?format=hiddify', 'Happ/1.0', None),
                ]:
                    response = await test_client.get(path + query, headers={'User-Agent': user_agent})
                    assert response.status_code == 200
                    links = base64.b64decode(response.content, validate=True).decode().splitlines()
                    assert [link for link in links if link.startswith('test://')] == ([expected] if expected else [])
                    assert any(link.startswith('vless://') for link in links)
                for query, user_agent in [
                    ('?format=conf', 'Happ/1.0'),
                    ('?format=amneziawg', 'Karing/1.2.26'),
                    ('', 'AmneziaWG/2.0'),
                ]:
                    response = await test_client.get(path + query, headers={'User-Agent': user_agent})
                    assert response.status_code == 200
                    assert response.json() == [{'sub_node_id': sub_node_id, 'title': node['title'], 'config': profile}]
                assert (await test_client.get(path + '?format=unknown')).status_code == 422
                await conn.execute(
                    'UPDATE proto_templates SET sub_prepare_script = $1 WHERE id = $2',
                    'def prepare_sub(*args):\n    return "test://legacy"\n',
                    template_id,
                )
                response = await test_client.get(path)
                assert response.status_code == 200
                assert b'test://legacy' not in base64.b64decode(response.content)
            finally:
                await conn.execute('UPDATE nodes_protocols SET tmp_id = $1 WHERE id = $2', node['tmp_id'], vnode_id)
                await conn.execute('DELETE FROM proto_templates WHERE id = $1', template_id)

    async def test_get_sub_omits_infinite_expiry_only_for_karing(self, test_client, sub_api_seed, db_pool):
        b64_id = sub_api_seed['active_user']['b64_id']
        async with db_pool.acquire() as conn:
            await conn.execute('UPDATE user_subs SET infinite_expire = true WHERE b64_id = $1', b64_id)

        path = f'/api/v1/public/sub/{b64_id}'
        happ = await test_client.get(path, headers={'User-Agent': 'Happ/1.0'})
        karing = await test_client.get(path, headers={'User-Agent': 'Karing/1.2.26 platform/ios sing-box'})
        default = await test_client.get(path, headers={'User-Agent': ''})

        assert happ.status_code == karing.status_code == default.status_code == 200
        assert happ.content == karing.content == default.content
        assert sub_api_seed['active_user']['uuid'] in base64.b64decode(karing.content, validate=True).decode()
        assert happ.headers['subscription-userinfo'] == 'upload=0; download=524288000; total=10737418240; expire=0'
        assert default.headers['subscription-userinfo'] == happ.headers['subscription-userinfo']
        assert karing.headers['subscription-userinfo'] == 'upload=0; download=524288000; total=10737418240'
        assert karing.headers['profile-title'] == happ.headers['profile-title']

    @pytest.mark.parametrize('archived', [False, True])
    async def test_get_sub_active_subscription(self, test_client, sub_api_seed, db_pool, archived):
        """
        Успешное получение подписки с активной подпиской.

        Проверяем:
        - Статус 200
        - Content-Type: text/plain
        - Response body в base64
        - Заголовки (Subscription-Userinfo, profile-title, etc.)
        - Ссылки содержат uuid пользователя
        """
        # Arrange
        b64_id = sub_api_seed['active_user']['b64_id']
        user_uuid = sub_api_seed['active_user']['uuid']
        if archived:
            await db_pool.execute(
                'UPDATE sub_plans SET is_deleted=true WHERE id IN (SELECT sub_plan_id FROM user_subs WHERE b64_id=$1)',
                b64_id,
            )
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{b64_id}")
        # Assert
        assert response.status_code == 200
        assert response.headers['content-type'] == 'text/plain; charset=utf-8'
        # Декодируем base64
        decoded = base64.b64decode(response.content).decode()
        # Проверяем что есть ссылки с UUID
        assert user_uuid in decoded
        assert "vless://" in decoded
        assert "vnode10.test.com" in decoded or "vnode11.test.com" in decoded  # Домены из фикстуры
        # Проверяем заголовки
        assert 'subscription-userinfo' in response.headers
        assert 'profile-title' in response.headers
        assert 'profile-update-interval' in response.headers
        # Проверяем Subscription-Userinfo формат
        userinfo = response.headers['subscription-userinfo']
        assert 'download=' in userinfo
        assert 'total=' in userinfo
        assert 'expire=' in userinfo

    async def test_get_sub_inactive_subscription_limit_exceeded(self, test_client, sub_api_seed):
        """
        Подписка деактивирована из-за превышения лимита трафика.

        Проверяем:
        - Статус 200 (но с error messages)
        - Response содержит fake vless-ссылки с сообщениями об ошибках
        """
        import urllib.parse

        # Arrange
        b64_id = sub_api_seed['invalid_users']['limit_exceeded']['b64_id']
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{b64_id}")
        # Assert
        assert response.status_code == 200
        # Декодируем base64
        decoded = base64.b64decode(response.content).decode()
        # Проверяем что это error messages
        assert "00000000-0000-0000-0000-000000000000" in decoded
        assert "127.0.0.1" in decoded
        # Декодируем URL для проверки текста
        decoded_unquoted = urllib.parse.unquote(decoded)
        # Проверяем что есть сообщение о лимите или продлении
        assert "лимит" in decoded_unquoted.lower() or "продл" in decoded_unquoted.lower()

    async def test_get_sub_inactive_subscription_expired(self, test_client, sub_api_seed):
        """Подписка истекла (expire_date < now())"""
        # Arrange
        b64_id = sub_api_seed['invalid_users']['expired']['b64_id']
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{b64_id}")
        # Assert
        assert response.status_code == 200
        decoded = base64.b64decode(response.content).decode()
        assert "00000000-0000-0000-0000-000000000000" in decoded

    async def test_get_sub_sql_filters_critical(self, test_client, sub_api_seed):
        """
        КРИТИЧЕСКИЙ ТЕСТ SQL ФИЛЬТРОВ: Проверяем что ссылки выдаются ТОЛЬКО валидным пользователям.

        Должны получить ссылки:
        - User A: активная подписка, в пределах лимита, не истёкшая ✅

        НЕ должны получить ссылки:
        - User B: превышен лимит трафика ❌
        - User C: подписка истекла ❌
        - User D: подписка неактивна ❌
        - User E: пользователь удалён ❌
        """
        # Act & Assert для каждого пользователя
        # User A - активный (должен получить ссылки)
        resp_a = await test_client.get(f"/api/v1/public/sub/{sub_api_seed['active_user']['b64_id']}")
        decoded_a = base64.b64decode(resp_a.content).decode()
        assert sub_api_seed['active_user']['uuid'] in decoded_a
        assert "00000000-0000-0000-0000-000000000000" not in decoded_a  # НЕ error message
        # User B - превышен лимит (НЕ должен получить ссылки)
        resp_b = await test_client.get(
            f"/api/v1/public/sub/{sub_api_seed['invalid_users']['limit_exceeded']['b64_id']}"
        )
        decoded_b = base64.b64decode(resp_b.content).decode()
        assert "00000000-0000-0000-0000-000000000000" in decoded_b  # Error message
        # User C - истёкшая подписка (НЕ должен получить ссылки)
        resp_c = await test_client.get(f"/api/v1/public/sub/{sub_api_seed['invalid_users']['expired']['b64_id']}")
        decoded_c = base64.b64decode(resp_c.content).decode()
        assert "00000000-0000-0000-0000-000000000000" in decoded_c
        # User D - неактивная подписка (НЕ должен получить ссылки)
        resp_d = await test_client.get(f"/api/v1/public/sub/{sub_api_seed['invalid_users']['inactive']['b64_id']}")
        decoded_d = base64.b64decode(resp_d.content).decode()
        assert "00000000-0000-0000-0000-000000000000" in decoded_d
        # User E - удалённый пользователь (НЕ должен получить ссылки)
        resp_e = await test_client.get(f"/api/v1/public/sub/{sub_api_seed['invalid_users']['deleted']['b64_id']}")
        decoded_e = base64.b64decode(resp_e.content).decode()
        assert "00000000-0000-0000-0000-000000000000" in decoded_e

    async def test_get_sub_response_headers(self, test_client, sub_api_seed):
        """
        Проверяем корректность заголовков ответа для VPN-клиента.

        Обязательные заголовки:
        - Subscription-Userinfo: использованный трафик и лимит в байтах
        - profile-title: название подписки
        - profile-update-interval: интервал обновления
        - profile-web-page-url: ссылка на бот
        - announce: base64-encoded описание
        """
        # Arrange
        b64_id = sub_api_seed['active_user']['b64_id']
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{b64_id}")
        # Assert
        headers = response.headers
        # 1. Subscription-Userinfo
        assert 'subscription-userinfo' in headers
        userinfo = headers['subscription-userinfo']
        assert 'upload=0' in userinfo
        assert 'download=' in userinfo
        assert 'total=' in userinfo
        assert 'expire=' in userinfo
        # Проверяем формат чисел
        parts = userinfo.split('; ')
        traffic = dict(part.split('=') for part in parts)
        assert traffic['download'] == '524288000'
        assert traffic['total'] == '10737418240'
        for part in parts:
            key, value = part.split('=')
            assert value.isdigit(), f"{key} должен быть числом"
        # 2. profile-title
        assert 'profile-title' in headers
        assert len(headers['profile-title']) > 0
        # 3. profile-update-interval
        assert 'profile-update-interval' in headers
        assert headers['profile-update-interval'].isdigit()
        # 4. profile-web-page-url
        assert 'profile-web-page-url' in headers
        assert headers['profile-web-page-url'].startswith('http')
        # 5. announce (base64-encoded)
        assert 'announce' in headers
        announce = headers['announce']
        assert announce.startswith('base64:')
        # Декодируем announce
        announce_decoded = base64.b64decode(announce.split('base64:')[1]).decode()
        assert len(announce_decoded) > 0

    async def test_get_sub_multiple_locations(self, test_client, sub_api_seed, db_pool):
        """
        Проверяем что подписка содержит несколько локаций (config_link).

        Пользователь должен получить по одной ссылке на каждую видимую ноду.
        """
        # Arrange
        b64_id = sub_api_seed['active_user']['b64_id']
        # Получаем количество видимых нод для плана (с учётом активности физ. ноды)
        async with db_pool.acquire() as conn:
            nodes_count = await conn.fetchval(
                """
                SELECT COUNT(DISTINCT vsp.node_proto_id)
                FROM vnodes_sub_plans vsp
                JOIN nodes_protocols np ON np.id = vsp.node_proto_id AND np.user_visible = true
                JOIN nodes n ON np.node_id = n.id AND n.is_active = true
                WHERE vsp.sub_plan_id = $1
            """,
                sub_api_seed['plan_id'],
            )
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{b64_id}")
        # Assert
        decoded = base64.b64decode(response.content).decode()
        links = [line for line in decoded.split('\n') if line.startswith('vless://')]
        # Должно быть столько же ссылок сколько видимых нод
        assert len(links) == nodes_count
        assert len(links) >= 2  # Минимум 2 ноды (vnode_id_10, vnode_id_11)
        profiles = await test_client.get(f"/api/v1/public/sub/{b64_id}?format=conf")
        assert profiles.status_code == 200
        assert profiles.json() == []

    async def test_get_sub_nonexistent_b64_id(self, test_client):
        """Запрос с несуществующим b64_id"""
        # Arrange
        fake_b64_id = "nonexistent-fake-id-12345"
        # Act
        response = await test_client.get(f"/api/v1/public/sub/{fake_b64_id}")
        # Assert
        assert response.status_code == 200
        decoded = base64.b64decode(response.content).decode()
        # Должны получить error messages
        assert "00000000-0000-0000-0000-000000000000" in decoded
        conf_response = await test_client.get(f"/api/v1/public/sub/{fake_b64_id}?format=conf")
        assert conf_response.status_code == 404
