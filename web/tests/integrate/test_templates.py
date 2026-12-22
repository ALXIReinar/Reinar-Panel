"""
Интеграционные тесты для эндпоинтов работы с шаблонами протоколов (/private/templates).
Тестирует CRUD операции для шаблонов конфиг-ссылок.
"""

import asyncio
import subprocess
import sys

import pytest
from httpx import AsyncClient


def test_templates_api_import_does_not_load_sub_service():
    script = "import sys; import web.api.templates.templates_api; assert 'web.sub.config_dir.config' not in sys.modules"
    subprocess.run([sys.executable, "-c", script], check=True)


# ==================== GET /private/templates/all ====================


@pytest.mark.asyncio
async def test_get_all_templates_multiple(client: AsyncClient, proto_template_seed):
    """Получение списка с несколькими шаблонами (включая seed_data)"""
    # proto_template_seed создаёт 2 тестовых шаблона, но в БД также есть seed_data шаблоны
    response = await client.get("/api/v1/private/templates/all")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "templates" in data
    # Должно быть минимум 2 шаблона (наши тестовые) + seed_data
    assert len(data["templates"]) >= 2

    # Проверяем структуру данных первого шаблона
    first_tmp = data["templates"][0]
    assert "id" in first_tmp
    assert "title" in first_tmp
    assert "url_tmp" in first_tmp
    assert "status" in first_tmp
    assert "is_accepted" in first_tmp
    assert "proto_python_lib" in first_tmp
    assert "check_status" in first_tmp


@pytest.mark.asyncio
async def test_template_commands(client, proto_template_seed):
    url = f"/api/v1/private/templates/{proto_template_seed['tmp_id']}"
    commands = [{"title": "Status", "command": "systemctl status xray"}]
    assert (await client.put(url, json={"cli_cmds": commands})).status_code == 200
    assert (await client.get(url)).json()["template"]["cli_cmds"] == {"commands": commands}


@pytest.mark.asyncio
async def test_template_null_and_description(client, proto_template_seed):
    url = f"/api/v1/private/templates/{proto_template_seed['tmp_id']}"
    body = {"sub_prepare_script": None, "description": "Пример", "is_accepted": False}
    assert (await client.put(url, json=body)).status_code == 200
    template = (await client.get(url)).json()["template"]
    assert {key: template[key] for key in body} == body
    assert "check_status" in template


@pytest.mark.asyncio
async def test_empty_template_injectors(client, proto_template_seed):
    url = f"/api/v1/private/templates/{proto_template_seed['tmp_id']}/user_injectors"
    assert (await client.put(url, json={"user_injectors": []})).status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method, suffix, body",
    [
        ("PUT", "", {"title": "Изменён"}),
        ("PUT", "/user_injectors", {"user_injectors": []}),
        ("DELETE", "", None),
    ],
)
async def test_system_template_read_only(client, proto_template_seed, db_pool, method, suffix, body):
    tmp_id = proto_template_seed["tmp_id"]
    await db_pool.execute("UPDATE proto_templates SET status = 1 WHERE id = $1", tmp_id)
    response = await client.request(method, f"/api/v1/private/templates/{tmp_id}{suffix}", json=body)
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_get_all_templates_pagination(client: AsyncClient, db_seed, db_pool):
    """Проверка cursor-based пагинации (last_id, asc/desc)"""
    # Создаём 5 шаблонов
    async with db_pool.acquire() as conn:
        tmp_ids = []
        for i in range(5):
            tmp_id = await conn.fetchval(
                "INSERT INTO proto_templates (title, status) VALUES ($1, $2) RETURNING id", f"Template_{i}", 1
            )
            tmp_ids.append(tmp_id)

    # Запрос с limit=2, desc (по умолчанию)
    response = await client.get("/api/v1/private/templates/all?limit=2")
    assert response.status_code == 200
    data = response.json()
    assert len(data["templates"]) == 2
    # DESC: получаем последние 2 (с наибольшими ID)
    first_id = data["templates"][0]["id"]

    # Запрос со следующей страницей (last_id)
    response = await client.get(f"/api/v1/private/templates/all?limit=2&last_id={first_id}")
    assert response.status_code == 200
    data = response.json()
    assert len(data["templates"]) <= 2
    # Все ID должны быть меньше first_id (т.к. sort_by=desc)
    for tmp in data["templates"]:
        assert tmp["id"] < first_id

    # Запрос с asc сортировкой
    response = await client.get("/api/v1/private/templates/all?limit=2&sort_by=asc")
    assert response.status_code == 200
    data = response.json()
    assert len(data["templates"]) == 2
    # ASC: получаем первые 2 (с наименьшими ID)
    assert data["templates"][0]["id"] < data["templates"][1]["id"]


@pytest.mark.asyncio
async def test_get_all_templates_limit_boundary(client: AsyncClient, db_seed, db_pool):
    """Граничный случай: limit=100 (максимум)"""
    # Создаём 50 тестовых шаблонов (в БД уже есть ~24 seed_data шаблона)
    async with db_pool.acquire() as conn:
        for i in range(50):
            await conn.execute(
                "INSERT INTO proto_templates (title, status) VALUES ($1, $2)", f"test-LimitBoundary-{i:02d}", 1
            )

    # Запрос с максимальным limit
    response = await client.get("/api/v1/private/templates/all?limit=100")
    assert response.status_code == 200
    data = response.json()
    # Должно быть 50 наших + seed_data (всего ~74), но ограничено лимитом 100
    assert len(data["templates"]) >= 50
    assert len(data["templates"]) <= 100


# ==================== GET /private/templates/by_id ====================


@pytest.mark.asyncio
async def test_get_template_by_id_full(client: AsyncClient, proto_template_seed):
    """Успешное получение полных данных шаблона"""
    tmp_id = proto_template_seed["tmp_id"]

    # Получаем полные данные
    response = await client.get(f"/api/v1/private/templates/{tmp_id}?so=false")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "template" in data

    # API возвращает template напрямую
    template = data["template"]
    assert template["id"] == tmp_id
    assert template["title"] == "test-TestProtocol-1"
    assert "url_tmp" in template
    # reload_core_command был удалён из proto_templates (теперь только в nodes_protocols)


@pytest.mark.asyncio
async def test_get_template_by_id_spec_only(client: AsyncClient, proto_template_seed):
    """Облегчённая версия (spec_only=true) - базовые данные шаблона"""
    tmp_id = proto_template_seed["tmp_id"]

    # Получаем базовые данные (spec_only больше не имеет специального поведения)
    response = await client.get(f"/api/v1/private/templates/{tmp_id}?so=true")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "template" in data
    template = data["template"]
    assert template["id"] == tmp_id


@pytest.mark.asyncio
async def test_get_template_by_id_not_found(client: AsyncClient, db_seed):
    """Несуществующий tmp_id возвращает 404"""
    response = await client.get("/api/v1/private/templates/9999?so=false")

    assert response.status_code == 404
    data = response.json()
    assert "detail" in data
    assert data["detail"] == "Шаблон не найден"


# ==================== POST /private/templates/add ====================


@pytest.mark.asyncio
async def test_add_template_success(client: AsyncClient, db_seed):
    """Успешное создание шаблона"""
    response = await client.post("/api/v1/private/templates/create", json={"title": "New Template", "core_id": 1})

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "template_id" in data
    assert data["template_id"] is not None
    assert data["message"] == "Шаблон создан"


@pytest.mark.asyncio
async def test_add_template_duplicate_title(client: AsyncClient, proto_template_seed):
    """Попытка создать дубликат title (409 Conflict)"""
    # Пытаемся создать шаблон с существующим title
    response = await client.post(
        "/api/v1/private/templates/create",
        json={"title": "test-TestProtocol-1", "core_id": 1},  # Исправлено название из фикстуры
    )

    assert response.status_code == 409
    data = response.json()
    assert data["detail"]["success"] is False
    assert "уже существует" in data["detail"]["message"]


# ==================== PUT /private/templates/update ====================


@pytest.mark.asyncio
async def test_update_template_success(client: AsyncClient, proto_template_seed, db_pool):
    """Успешное обновление базовых полей шаблона"""
    tmp_id = proto_template_seed["tmp_id"]
    # Изменение данных пользователя перепроверяет действующий prepare_sub, поэтому скрипт фикстуры заменяем совместимым.
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET sub_prepare_script = $2 WHERE id = $1",
            tmp_id,
            "def prepare_sub(rows):\n    return [{'conf': 'profile'} for row in rows]\n",
        )

    update_data = {
        # НЕ обновляем title - оставляем как есть, чтобы шаблон не попал под очистку
        "url_tmp": "vless://{user_uuid}@{{node___address}}:{{inbounds___0___port}}?encryption=none#{{node___title}}",
        "proto_python_lib": "grpcio-updated",
        "required_user_data_obj": {"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}", "updated": "true"},
        "constant_user_data_obj": {"protocol": "vless", "encryption": "none", "updated": "true"},
    }

    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json=update_data)

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["message"] == "Шаблон обновлён"

    # Проверяем, что данные действительно обновились в БД
    async with db_pool.acquire() as conn:
        template = await conn.fetchrow(
            """
            SELECT url_tmp, proto_python_lib, 
                   required_user_data_obj, constant_user_data_obj 
            FROM proto_templates WHERE id = $1
            """,  # noqa: W291
            tmp_id,
        )
        assert template is not None
        assert "{{node___address}}" in template["url_tmp"]
        assert "{{node___title}}" in template["url_tmp"]
        assert template["proto_python_lib"] == "grpcio-updated"
        assert template["required_user_data_obj"]["updated"] == "true"
        assert template["constant_user_data_obj"]["updated"] == "true"


@pytest.mark.asyncio
async def test_update_template_not_found(client: AsyncClient, db_seed):
    """Обновление несуществующего шаблона возвращает 404"""
    response = await client.put("/api/v1/private/templates/9999", json={"title": "NonExistent"})

    assert response.status_code == 404
    data = response.json()
    assert data["detail"]["success"] is False
    assert data["detail"]["message"] == "Шаблон не найден"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes",
    [
        {"required_user_data_obj": {"user_uuid": "{USER_UUID}"}},
        {"required_user_data_obj": {"user_uuid": "{USER_SUB_ID}", "user_sub_id": "{USER_UUID}"}},
        {"constant_user_data_obj": {"user_uuid": "overridden"}},
        {"constant_user_data_obj": {"user_sub_id": "42"}},
    ],
)
async def test_update_template_rejects_invalid_user_identifiers(client, proto_template_seed, changes):
    response = await client.put(f"/api/v1/private/templates/{proto_template_seed['tmp_id']}", json=changes)

    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ["xray-vless-reality-tcp", "amneziawg-awg-ipv4"])
async def test_copy_seed_url(client, db_pool, db_seed, title):
    """Копия сохраняет оба уровня подстановки для URI и выдачи только .conf."""
    base = "/api/v1/private/templates"
    source = await db_pool.fetchval("SELECT id FROM proto_templates WHERE title = $1 AND status = 1", title)
    template = (await client.get(f"{base}/{source}")).json()["template"]
    url = template["url_tmp"]
    assert "{n_address}" in url and "{n_title}" in url and "{{" in url
    created = await client.post(f"{base}/create", json={"title": f"copy-{title}", "core_id": template["core_id"]})
    assert created.status_code == 200
    target = f"{base}/{created.json()['template_id']}"
    assert (await client.put(target, json={"url_tmp": url})).status_code == 200
    assert (await client.get(target)).json()["template"]["url_tmp"] == url


# ==================== DELETE /private/templates/delete ====================


@pytest.mark.asyncio
async def test_delete_template_success(client: AsyncClient, db_seed, db_pool):
    """Успешное удаление шаблона"""
    # Создаём шаблон для удаления
    async with db_pool.acquire() as conn:
        tmp_id = await conn.fetchval(
            "INSERT INTO proto_templates (title, status) VALUES ($1, $2) RETURNING id", "ToDelete", 2
        )

    # Удаляем шаблон
    response = await client.delete(f"/api/v1/private/templates/{tmp_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["message"] == "Шаблон удалён"

    # Проверяем, что шаблон действительно удалён
    get_response = await client.get(f"/api/v1/private/templates/{tmp_id}?so=false")
    assert get_response.status_code == 404


@pytest.mark.asyncio
async def test_delete_template_not_found(client: AsyncClient, db_seed):
    """Удаление несуществующего шаблона возвращает 404"""
    response = await client.delete("/api/v1/private/templates/9999")

    assert response.status_code == 404
    data = response.json()
    assert data["detail"]["success"] is False
    assert data["detail"]["message"] == "Шаблон не найден"


@pytest.mark.asyncio
async def test_delete_template_used_by_protocol(client: AsyncClient, proto_template_seed, physical_node_seed, db_pool):
    """Удаление шаблона, используемого виртуальной нодой (409 Conflict)"""
    tmp_id = proto_template_seed["tmp_id"]

    # Создаём виртуальную ноду, использующую этот шаблон (через tmp_id)
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO nodes_protocols (node_id, tmp_id, title, proto_port, config_path)
            VALUES ($1, $2, $3, $4, $5)
            """,
            physical_node_seed["node_id_1"],
            tmp_id,
            "Test VNode Using Template",
            8888,
            "/tmp/test.json",
        )

    # Пытаемся удалить используемый шаблон
    response = await client.delete(f"/api/v1/private/templates/{tmp_id}")

    assert response.status_code == 409
    data = response.json()
    assert data["detail"]["success"] is False
    assert "используется" in data["detail"]["message"]


# ==================== PUT /private/templates/{tmp_id}/user_injectors ====================


@pytest.mark.asyncio
async def test_update_user_injectors_success(client: AsyncClient, proto_template_seed, db_pool):
    """Успешное обновление user_injectors шаблона"""
    tmp_id = proto_template_seed["tmp_id"]

    # Данные для user_injectors с валидным пакетным extractor_script (def transform(users) -> list)
    injectors_data = {
        "user_injectors": [
            {
                "flatten_array_cursor": "inbounds___0___settings___clients",
                "extractor_script": "def transform(users):\n    return [{'id': u['user_uuid']} for u in users]",
                "libs": None,  # Может быть None
            },
            {
                "flatten_array_cursor": "inbounds___0___settings___users",
                "extractor_script": "def transform(users):\n    return [hashlib.sha256(u['user_uuid'].encode()).hexdigest() for u in users]",
                "libs": "hashlib",  # Строка
            },
            {
                "flatten_array_cursor": "inbounds___1___settings___auth",
                "extractor_script": "def transform(users):\n    return [base64.b64encode(u['user_sub_id'].encode()).decode() for u in users]",
                "libs": ["json", "base64"],  # Список строк
            },
        ]
    }

    response = await client.put(f"/api/v1/private/templates/{tmp_id}/user_injectors", json=injectors_data)

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["message"] == "Инжекторы обновлены"

    # Проверяем что инжекторы действительно сохранились в templates_users_extractors
    async with db_pool.acquire() as conn:
        injectors = await conn.fetch(
            "SELECT flatten_array_cursor, extractor_script, libs FROM templates_users_extractors WHERE tmp_id = $1 ORDER BY id",
            tmp_id,
        )
        assert len(injectors) == 3
        assert injectors[0]["flatten_array_cursor"] == "inbounds___0___settings___clients"
        assert "def transform(" in injectors[0]["extractor_script"]
        assert injectors[0]["libs"] is None
        assert injectors[1]["flatten_array_cursor"] == "inbounds___0___settings___users"
        assert "def transform(" in injectors[1]["extractor_script"]
        assert injectors[1]["libs"] == "hashlib"
        assert injectors[2]["flatten_array_cursor"] == "inbounds___1___settings___auth"
        assert "def transform(" in injectors[2]["extractor_script"]
        assert injectors[2]["libs"] == "json,base64"  # Список преобразуется в строку через запятую


@pytest.mark.asyncio
async def test_update_user_injectors_replaces_existing(client: AsyncClient, proto_template_seed, db_pool):
    """Обновление user_injectors заменяет существующие (удаляет старые и вставляет новые)"""
    tmp_id = proto_template_seed["tmp_id"]

    # Создаём начальные инжекторы с валидным extractor_script
    async with db_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) VALUES ($1, $2, $3), ($1, $4, $5)",
            tmp_id,
            "old_cursor_1",
            "def transform(user_obj):\n    return user_obj['old1']",
            "old_cursor_2",
            "def transform(user_obj):\n    return user_obj['old2']",
        )

    # Обновляем инжекторы (должны заменить старые)
    new_injectors = {
        "user_injectors": [
            {
                "flatten_array_cursor": "new_cursor",
                "extractor_script": "def transform(users):\n    return [{'new_field': u['user_uuid']} for u in users]",
                "libs": ["json"],  # Список строк
            }
        ]
    }

    response = await client.put(f"/api/v1/private/templates/{tmp_id}/user_injectors", json=new_injectors)

    assert response.status_code == 200

    # Проверяем что старые удалены, новые вставлены
    async with db_pool.acquire() as conn:
        injectors = await conn.fetch(
            "SELECT flatten_array_cursor, extractor_script, libs FROM templates_users_extractors WHERE tmp_id = $1",
            tmp_id,
        )
        assert len(injectors) == 1
        assert injectors[0]["flatten_array_cursor"] == "new_cursor"
        assert "def transform(" in injectors[0]["extractor_script"]
        assert "new_field" in injectors[0]["extractor_script"]
        assert injectors[0]["libs"] == "json"


@pytest.mark.asyncio
async def test_update_user_injectors_empty_list(client: AsyncClient, proto_template_seed, db_pool):
    """Передача пустого списка удаляет все существующие инжекторы"""
    tmp_id = proto_template_seed["tmp_id"]

    # Создаём начальные инжекторы с валидным extractor_script
    async with db_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO templates_users_extractors (tmp_id, flatten_array_cursor, extractor_script) VALUES ($1, $2, $3)",
            tmp_id,
            "cursor_to_delete",
            "def transform(user_obj):\n    return user_obj['to_delete']",
        )

    # Передаём пустой список
    response = await client.put(f"/api/v1/private/templates/{tmp_id}/user_injectors", json={"user_injectors": []})

    assert response.status_code == 200

    # Проверяем что все инжекторы удалены
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM templates_users_extractors WHERE tmp_id = $1", tmp_id)
        assert count == 0


@pytest.mark.asyncio
async def test_update_user_injectors_nonexistent_template(client: AsyncClient, db_seed):
    """Обновление инжекторов несуществующего шаблона возвращает 404"""
    response = await client.put("/api/v1/private/templates/9999/user_injectors", json={"user_injectors": []})

    assert response.status_code == 404
    data = response.json()
    assert data["detail"]["success"] is False
    assert data["detail"]["message"] == "Шаблон с таким tmp_id не существует"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bad_script", "test_node_constants"),
    [
        ("def transform(user_obj):\n    return {'id': user_obj['user_uuid']}", None),
        ("def transform(users):\n    return {'static': 1}", None),
        ("def transform(users):\n    return []", {}),
    ],
)
async def test_update_user_injectors_rejects_non_batch_extractor(
    client: AsyncClient, proto_template_seed, db_pool, bad_script, test_node_constants
):
    """Несовместимый с пакетным контрактом экстрактор отклоняется с 422 до записи в БД."""
    tmp_id = proto_template_seed["tmp_id"]
    payload: dict[str, object] = {
        "user_injectors": [
            {
                "flatten_array_cursor": "inbounds___0___settings___clients",
                "extractor_script": bad_script,
                "libs": None,
            }
        ]
    }
    if test_node_constants is not None:
        payload["test_constant_node_data_obj"] = test_node_constants

    response = await client.put(f"/api/v1/private/templates/{tmp_id}/user_injectors", json=payload)

    assert response.status_code == 422
    async with db_pool.acquire() as conn:
        count = await conn.fetchval("SELECT COUNT(*) FROM templates_users_extractors WHERE tmp_id = $1", tmp_id)
        assert count == 0


@pytest.mark.asyncio
async def test_update_user_injectors_handles_custom_node_params_and_time_lib(
    client: AsyncClient, proto_template_seed, db_pool
):
    """Экстрактор с произвольным параметром ноды и библиотекой time из политики ноды проходит проверку."""
    tmp_id = proto_template_seed["tmp_id"]
    custom_script = (
        "def transform(users):\n    return [{'custom': u['node_custom_param'], 'ts': int(time.time())} for u in users]"
    )

    # Без явных test_constant_node_data_obj отсутствие произвольного ключа ноды не даёт ложный 422.
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": custom_script,
                    "libs": "time",
                }
            ]
        },
    )
    assert response.status_code == 200

    # С явно переданными test_constant_node_data_obj без нужного ключа — 422.
    response_missing = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": custom_script,
                    "libs": "time",
                }
            ],
            "test_constant_node_data_obj": {},
        },
    )
    assert response_missing.status_code == 422

    # С явно переданными test_constant_node_data_obj с нужным ключом — 200.
    response_explicit = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": custom_script,
                    "libs": "time",
                }
            ],
            "test_constant_node_data_obj": {"node_custom_param": "ok"},
        },
    )
    assert response_explicit.status_code == 200


@pytest.mark.asyncio
async def test_update_user_injectors_rejects_oversized_and_async_scripts(client: AsyncClient, proto_template_seed):
    """Слишком большой исходник режется по размеру до IPC, а async transform — исполнителем."""
    tmp_id = proto_template_seed["tmp_id"]
    oversized = "def transform(users):\n    return list(users)\n#" + ("a" * (256 * 1024 + 10))
    resp_size = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": oversized,
                    "libs": None,
                }
            ]
        },
    )
    assert resp_size.status_code == 422

    resp_async = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "async def transform(users):\n    return list(users)",
                    "libs": None,
                }
            ]
        },
    )
    assert resp_async.status_code == 422


@pytest.mark.asyncio
async def test_update_user_injectors_node_only_libs_and_init_error_and_layer_priority(
    client: AsyncClient, proto_template_seed, physical_node_seed, db_pool
):
    """Проверяет: node-only libs (grpc), отказ на KeyError инициализации и приоритет констант шаблона."""
    tmp_id = proto_template_seed["tmp_id"]

    # 1. Библиотека grpc разрешена политикой ноды (reinar-node-templates): валидный батч проходит, битый — 422.
    resp_grpc_ok = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "def transform(users):\n    return [{'id': u['user_uuid']} for u in users]",
                    "libs": "grpc",
                }
            ]
        },
    )
    assert resp_grpc_ok.status_code == 200

    resp_grpc_bad = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "def transform(user_obj):\n    return {'id': user_obj['user_uuid']}",
                    "libs": "grpc",
                }
            ]
        },
    )
    assert resp_grpc_bad.status_code == 422

    resp_forbidden_lib = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "def transform(users):\n    return list(users)",
                    "libs": "grpc,requests",
                }
            ]
        },
    )
    assert resp_forbidden_lib.status_code == 422

    # 2. KeyError на верхнем уровне скрипта (ошибка инициализации) не маскируется под нехватку тестовых данных.
    resp_init_err = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "BROKEN = {}['init_key']\ndef transform(users):\n    return list(users)",
                    "libs": None,
                }
            ]
        },
    )
    assert resp_init_err.status_code == 422

    # 3. Синтетический node_sni='example.com' не перекрывает реальный node_sni из constant_user_data_obj,
    # даже если у зарегистрированной виртуальной ноды есть другие constant_node_data_obj без node_sni.
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET constant_user_data_obj = $1::jsonb WHERE id = $2",
            {"node_sni": "real.example.org"},
            tmp_id,
        )
        await conn.execute(
            """
            INSERT INTO nodes_protocols (
                node_id, tmp_id, title, metrics_port, proto_port, reg_status, constant_node_data_obj
            )
            VALUES ($1, $2, 'test-vnode-layer', 10085, 443, 2, '{"node_hash_salt": "real-salt"}'::jsonb)
            """,
            physical_node_seed["node_id_1"],
            tmp_id,
        )

    strict_domain_script = (
        "def transform(users):\n"
        "    if any(u['node_sni'] != 'real.example.org' or u['node_hash_salt'] != 'real-salt' for u in users):\n"
        "        raise ValueError('wrong layer')\n"
        "    return [{'id': u['user_uuid']} for u in users]"
    )
    resp_layers = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": strict_domain_script,
                    "libs": None,
                }
            ]
        },
    )
    assert resp_layers.status_code == 200


@pytest.mark.asyncio
async def test_update_user_injectors_accepts_base_runner_libs_and_rejects_required_kwonly(
    client: AsyncClient, proto_template_seed
):
    """Экстракторы с базовыми библиотеками исполнителя принимаются, а обязательные kw-only параметры — отклоняются."""
    tmp_id = proto_template_seed["tmp_id"]

    for libs in ("orjson", "asyncio,jmespath,flatten_json"):
        resp_ok = await client.put(
            f"/api/v1/private/templates/{tmp_id}/user_injectors",
            json={
                "user_injectors": [
                    {
                        "flatten_array_cursor": "inbounds___0___settings___clients",
                        "extractor_script": "def transform(users):\n    return [{'id': u['user_uuid']} for u in users]",
                        "libs": libs,
                    }
                ]
            },
        )
        assert resp_ok.status_code == 200, f"libs={libs}: {resp_ok.text}"

    # С node-only библиотекой grpc статическая проверка обязана отклонять обязательный kw-only параметр.
    resp_kwonly = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "inbounds___0___settings___clients",
                    "extractor_script": "def transform(users, *, formatting):\n    return list(users)",
                    "libs": "grpc",
                }
            ]
        },
    )
    assert resp_kwonly.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bad_prepare_script", "test_config_link"),
    [
        (
            "def prepare_sub(user_obj, config_link, n_address, n_title):\n    return {'config_link': {'default': config_link}}",
            None,
        ),
        (
            "def prepare_sub(user_obj, config_link='', n_address='', n_title=''):\n    res = {'config_link': {'default': config_link}}\n    return res",
            None,
        ),
        (
            "def prepare_sub(rows):\n    res = {'config_link': {'default': 'vless://x'}}\n    return res",
            "vless://00000000-0000-4000-8000-000000000001@vpn.example.test:443#Test",
        ),
        ("def prepare_sub(rows, *, mode):\n    return list(rows)", None),
        (
            "def prepare_sub(rows):\n    return ['vless://example' for row in rows]",
            "vless://00000000-0000-4000-8000-000000000001@vpn.example.test:443#Test",
        ),
        (
            "def prepare_sub(rows):\n    return [None if index == 0 else {'conf': 42} for index, row in enumerate(rows)]",
            "vless://00000000-0000-4000-8000-000000000001@vpn.example.test:443#Test",
        ),
    ],
)
async def test_update_template_rejects_legacy_prepare_sub_before_db_write(
    client: AsyncClient, proto_template_seed, db_pool, bad_prepare_script, test_config_link
):
    """PUT /private/templates/{tmp_id} отклоняет несовместимый prepare_sub с 422 до записи в БД."""
    tmp_id = proto_template_seed["tmp_id"]
    async with db_pool.acquire() as conn:
        before = await conn.fetchval("SELECT sub_prepare_script FROM proto_templates WHERE id = $1", tmp_id)

    payload: dict[str, object] = {"sub_prepare_script": bad_prepare_script}
    if test_config_link is not None:
        payload["test_config_link"] = test_config_link
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json=payload,
    )

    assert response.status_code == 422
    async with db_pool.acquire() as conn:
        after = await conn.fetchval("SELECT sub_prepare_script FROM proto_templates WHERE id = $1", tmp_id)
        assert after == before


@pytest.mark.asyncio
async def test_update_template_accepts_batch_prepare_sub_and_checks_sub_libs(
    client: AsyncClient, proto_template_seed, db_pool
):
    """PUT /private/templates/{tmp_id} принимает пакетный prepare_sub с библиотеками sub и отклоняет запрещённые."""
    tmp_id = proto_template_seed["tmp_id"]
    batch_script = "def prepare_sub(rows):\n    return [{'config_link': {'default': r['config_link']}} for r in rows]\n"

    resp_ok = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": batch_script, "sub_required_libs": ["urllib", "ast", "random", "orjson"]},
    )
    assert resp_ok.status_code == 200, resp_ok.text
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT sub_prepare_script, sub_required_libs FROM proto_templates WHERE id = $1",
            tmp_id,
        )
        assert row["sub_prepare_script"] == batch_script
        assert row["sub_required_libs"] == "urllib,ast,random,orjson"

    resp_bad_lib = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": batch_script, "sub_required_libs": "requests"},
    )
    assert resp_bad_lib.status_code == 422


@pytest.mark.asyncio
async def test_update_prepare_sub_uses_saved_location(client, virtual_node_seed, db_pool):
    tmp_id = virtual_node_seed["tmp_id"]
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            UPDATE nodes_protocols
            SET config_link = 'wg://example?peer=server', title = 'Нода 1',
                constant_node_data_obj = '{"peer": "server"}'::jsonb
            WHERE id = $1
            """,
            virtual_node_seed["vnode_id_1"],
        )
    script = (
        "def prepare_sub(rows):\n"
        "    for row in rows:\n"
        "        if row['config_link'] != 'wg://example?peer=' + row['user_obj']['peer']:\n"
        "            raise ValueError('link')\n"
        "        if row['n_address'] != 'vnode1.example.com' or row['n_title'] != '%D0%9D%D0%BE%D0%B4%D0%B0%201':\n"
        "            raise ValueError('location')\n"
        "    return [{'conf': 'profile'} for row in rows]\n"
    )
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": script},
    )
    assert response.status_code == 200, response.text


_NONE_ON_KEY_ERROR_SCRIPT = (
    "def prepare_sub(rows):\n"
    "    out = []\n"
    "    for row in rows:\n"
    "        try:\n"
    "            out.append({'config_link': {'default': row['config_link'] + '&flow=' + row['user_obj']['flow']}})\n"
    "        except KeyError:\n"
    "            out.append(None)\n"
    "    return out\n"
)


async def _register_location(db_pool, vnode_id: int, constant_node_data_obj: dict | None = None) -> None:
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE nodes_protocols SET config_link = 'vless://u@vnode1.example.com:443?type=tcp', "
            "constant_node_data_obj = $2::jsonb WHERE id = $1",
            vnode_id,
            {} if constant_node_data_obj is None else constant_node_data_obj,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "script",
    [
        "def prepare_sub(rows):\n    return [None for row in rows]\n",
        _NONE_ON_KEY_ERROR_SCRIPT,
    ],
)
async def test_update_prepare_sub_rejects_none_for_every_probe_of_registered_location(
    client, virtual_node_seed, db_pool, script
):
    """Зарегистрированная локация, получившая None во всех пробах, не даёт сохранить скрипт."""
    tmp_id = virtual_node_seed["tmp_id"]
    await _register_location(db_pool, virtual_node_seed["vnode_id_1"])
    async with db_pool.acquire() as conn:
        before = await conn.fetchval("SELECT sub_prepare_script FROM proto_templates WHERE id = $1", tmp_id)

    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json={"sub_prepare_script": script})

    assert response.status_code == 422, response.text
    assert "None" in response.json()["detail"]["message"]
    async with db_pool.acquire() as conn:
        after = await conn.fetchval("SELECT sub_prepare_script FROM proto_templates WHERE id = $1", tmp_id)
    assert after == before


@pytest.mark.asyncio
async def test_update_prepare_sub_accepts_explicit_skip_for_registered_location(client, virtual_node_seed, db_pool):
    """Пустой словарь — штатный пропуск локации, а не ошибка, поэтому скрипт сохраняется."""
    tmp_id = virtual_node_seed["tmp_id"]
    await _register_location(db_pool, virtual_node_seed["vnode_id_1"])
    script = "def prepare_sub(rows):\n    return [{} for row in rows]\n"

    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json={"sub_prepare_script": script})

    assert response.status_code == 200, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("saved_user_data", "changes"),
    [
        (
            {"constant_user_data_obj": '{"flow": "xtls-rprx-vision"}'},
            {"constant_user_data_obj": {"encryption": "none"}},
        ),
        (
            {"required_user_data_obj": '{"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}", "flow": "x"}'},
            {"required_user_data_obj": {"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}"}},
        ),
    ],
)
async def test_update_user_data_revalidates_saved_prepare_sub(
    client, virtual_node_seed, db_pool, saved_user_data, changes
):
    """Частичный PUT данных пользователя не должен ломать действующий prepare_sub для сохранённых заготовок."""
    tmp_id = virtual_node_seed["tmp_id"]
    field = next(iter(saved_user_data))
    await _register_location(db_pool, virtual_node_seed["vnode_id_1"])
    async with db_pool.acquire() as conn:
        await conn.execute(
            f"UPDATE proto_templates SET sub_prepare_script = $2, {field} = $3::jsonb WHERE id = $1",
            tmp_id,
            _NONE_ON_KEY_ERROR_SCRIPT,
            saved_user_data[field],
        )
        before = await conn.fetchval(f"SELECT {field} FROM proto_templates WHERE id = $1", tmp_id)

    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json=changes)

    assert response.status_code == 422, response.text
    async with db_pool.acquire() as conn:
        after = await conn.fetchval(f"SELECT {field} FROM proto_templates WHERE id = $1", tmp_id)
    assert after == before

    # То же изменение принимается, если константа ноды продолжает давать скрипту flow.
    await _register_location(db_pool, virtual_node_seed["vnode_id_1"], {"flow": "xtls-rprx-vision"})
    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json=changes)
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_update_prepare_sub_with_omitted_libraries_uses_saved_dependencies(client, proto_template_seed, db_pool):
    tmp_id = proto_template_seed["tmp_id"]
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE proto_templates SET sub_required_libs = 'base64' WHERE id = $1", tmp_id)
    script = (
        "from base64 import b64encode\n"
        "def prepare_sub(rows):\n"
        "    return [{'conf': b64encode(b'profile').decode()} for row in rows]\n"
    )
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": script, "sub_required_libs": None},
    )
    assert response.status_code == 422, response.text
    response = await client.put(f"/api/v1/private/templates/{tmp_id}", json={"sub_prepare_script": script})
    assert response.status_code == 200, response.text
    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT sub_prepare_script, sub_required_libs FROM proto_templates WHERE id = $1", tmp_id
        )
    assert row["sub_prepare_script"] == script
    assert row["sub_required_libs"] == "base64"


@pytest.mark.asyncio
async def test_concurrent_prepare_script_and_lib_updates_validate_saved_pair(
    client, proto_template_seed, db_pool, monkeypatch
):
    tmp_id = proto_template_seed["tmp_id"]
    url = f"/api/v1/private/templates/{tmp_id}"
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET sub_required_libs = 'base64', sub_prepare_script = $2 WHERE id = $1",
            tmp_id,
            "def prepare_sub(rows):\n    return [{'conf': 'profile'} for row in rows]",
        )

    script = (
        "from base64 import b64encode\n"
        "def prepare_sub(rows):\n"
        "    return [{'conf': b64encode(b'profile').decode()} for row in rows]"
    )
    runner = client.app.state.template_runner
    run = runner.run
    validating = asyncio.Event()
    resume = asyncio.Event()

    async def hold_first_update(source, *args, **kwargs):
        if source == script and kwargs.get("validate") is True:
            validating.set()
            await resume.wait()
        return await run(source, *args, **kwargs)

    monkeypatch.setattr(runner, "run", hold_first_update)
    first = asyncio.create_task(client.put(url, json={"sub_prepare_script": script}))
    try:
        await asyncio.wait_for(validating.wait(), timeout=3)
        second = asyncio.create_task(client.put(url, json={"sub_required_libs": ""}))
        try:
            await asyncio.wait_for(asyncio.shield(second), timeout=0.5)
        except TimeoutError:
            pass
    finally:
        resume.set()
        first_response = await first
    second_response = await second
    assert first_response.status_code == 200, first_response.text
    assert second_response.status_code == 422, second_response.text


@pytest.mark.asyncio
async def test_update_injectors_uses_registered_node_library_policy(client, virtual_node_seed):
    tmp_id = virtual_node_seed["tmp_id"]
    client.app.state.cmd_center_aiohttp.json_data = {"allowed_packages": ["operator_package"]}
    url = f"/api/v1/private/templates/{tmp_id}/user_injectors"
    body = {
        "user_injectors": [
            {
                "flatten_array_cursor": "clients",
                "extractor_script": (
                    "import operator_package\n"
                    "def transform(users):\n"
                    "    return [operator_package.convert(user) for user in users]"
                ),
                "libs": "operator_package",
            },
            {
                "flatten_array_cursor": "stats",
                "extractor_script": "def transform(users):\n    return [user['user_sub_id'] for user in users]",
            },
        ],
    }
    response = await client.put(url, json=body)
    assert response.status_code == 200, response.text
    body["user_injectors"][1]["extractor_script"] = "def transform(users):\n    return list(users)"
    response = await client.put(url, json=body)
    assert response.status_code == 200, response.text
    client.app.state.cmd_center_aiohttp.json_data = {"allowed_packages": []}
    response = await client.put(url, json=body)
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
async def test_update_injectors_checks_standard_node_libs_against_registered_policy(client, virtual_node_seed):
    """Штатный пакет ноды отклоняется, если зарегистрированная нода запущена без его --allow."""
    tmp_id = virtual_node_seed["tmp_id"]
    session = client.app.state.cmd_center_aiohttp
    url = f"/api/v1/private/templates/{tmp_id}/user_injectors"
    body = {
        "user_injectors": [
            {
                "flatten_array_cursor": "clients",
                "extractor_script": "def transform(users):\n    return [yaml.safe_dump({'id': u['user_uuid']}) for u in users]",
                "libs": "yaml",
            }
        ],
    }

    session.json_data = {"allowed_packages": ["json", "secrets"]}
    response = await client.put(url, json=body)
    assert response.status_code == 422, response.text
    assert "dependency_denied" in response.json()["detail"]["message"]
    assert any(call[0] == "GET" for call in session.calls)

    session.json_data = {"allowed_packages": ["json", "yaml"]}
    response = await client.put(url, json=body)
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_update_injectors_executes_extension_also_available_to_admin(client, virtual_node_seed):
    tmp_id = virtual_node_seed["tmp_id"]
    client.app.state.cmd_center_aiohttp.json_data = {"allowed_packages": ["urllib"]}
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(users):\n    result = 42\n    return result",
                    "libs": "urllib",
                }
            ],
        },
    )
    assert response.status_code == 422, response.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_script",
    [
        "import operator_package\ndef transform(users):\n    pass\n",
        "import operator_package\ndef transform(users):\n    return\n",
        "import operator_package\ndef transform(users):\n    def helper():\n        return [1]\n    pass\n",
        "import operator_package\ndef transform(users):\n    return ({},)\n",
    ],
)
async def test_update_injectors_rejects_node_only_extractor_without_return(client, virtual_node_seed, bad_script):
    """Статическая проверка для node-only библиотеки отклоняет transform(users) без возврата списка."""
    tmp_id = virtual_node_seed["tmp_id"]
    client.app.state.cmd_center_aiohttp.json_data = {"allowed_packages": ["operator_package"]}
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": bad_script,
                    "libs": "operator_package",
                }
            ],
        },
    )
    assert response.status_code == 422, response.text
    assert "invalid_batch_result" in response.json()["detail"]["message"]


@pytest.mark.asyncio
async def test_update_injectors_rejects_extra_optional_positional_arg_matching_seed(client, proto_template_seed):
    """PUT /user_injectors отклоняет transform(users, fallback=None) так же, как сид и исполнитель."""
    tmp_id = proto_template_seed["tmp_id"]
    response = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(users, fallback=None):\n    return list(users)\n",
                }
            ],
        },
    )
    assert response.status_code == 422, response.text
    assert "invalid_signature" in response.json()["detail"]["message"]


@pytest.mark.asyncio
async def test_update_injectors_rejects_missing_key_on_registered_nodes_without_synthetic_defaults(
    client, virtual_node_seed, physical_node_seed, db_pool
):
    """При наличии зарегистрированных нод проверяются реальные константы каждой ноды без синтетических подмен."""
    tmp_id = virtual_node_seed["tmp_id"]
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE nodes_protocols SET constant_node_data_obj = '{\"node_hash_salt\": \"real-salt\"}'::jsonb WHERE id = $1",
            virtual_node_seed["vnode_id_1"],
        )

    url = f"/api/v1/private/templates/{tmp_id}/user_injectors"

    # 1. Опечатка в имени константы реальной ноды без test_constant_node_data_obj должна отклоняться (422).
    resp_typo = await client.put(
        url,
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(users):\n    return [{'s': u['node_hash_saltt']} for u in users]\n",
                }
            ],
        },
    )
    assert resp_typo.status_code == 422, resp_typo.text
    assert "missing_input_key" in resp_typo.json()["detail"]["message"]

    # 2. Ключ из синтетических дефолтов (node_sni), отсутствующий у реальной ноды и шаблона, тоже отклоняется (422).
    resp_synthetic = await client.put(
        url,
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(users):\n    return [{'sni': u['node_sni']} for u in users]\n",
                }
            ],
        },
    )
    assert resp_synthetic.status_code == 422, resp_synthetic.text
    assert "missing_input_key" in resp_synthetic.json()["detail"]["message"]

    # 3. Корректный ключ реальной ноды проходит (200).
    salt_payload = {
        "user_injectors": [
            {
                "flatten_array_cursor": "clients",
                "extractor_script": "def transform(users):\n    return [{'s': u['node_hash_salt']} for u in users]\n",
            }
        ],
    }
    resp_ok = await client.put(url, json=salt_payload)
    assert resp_ok.status_code == 200, resp_ok.text

    # 4. Если вторая зарегистрированная нода не имеет node_hash_salt, сохранение отклоняется (422).
    async with db_pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO nodes_protocols (
                node_id, tmp_id, title, sub_node_address, config_path, reg_status, constant_node_data_obj
            )
            VALUES ($1, $2, 'VNode Without Salt', 'vnode3.example.com', '/etc/c3.json', 2, '{}'::jsonb)
            """,
            physical_node_seed["node_id_1"],
            tmp_id,
        )
    resp_second_missing = await client.put(url, json=salt_payload)
    assert resp_second_missing.status_code == 422, resp_second_missing.text
    assert "missing_input_key" in resp_second_missing.json()["detail"]["message"]


@pytest.mark.asyncio
async def test_update_template_uses_effective_sub_library_policy(
    client, virtual_node_seed, db_pool, tmp_path, monkeypatch
):
    """PUT /private/templates/{tmp_id} проверяет зависимости по фактической политике sub и не пропускает проверку молча."""
    from template_runner import TemplateClient
    from template_runner.server import TemplateServer
    from web.config_dir.config import env

    tmp_id = virtual_node_seed["tmp_id"]
    await _register_location(db_pool, virtual_node_seed["vnode_id_1"])
    url = f"/api/v1/private/templates/{tmp_id}"
    decimal_script = (
        "from decimal import Decimal\n"
        "def prepare_sub(rows):\n"
        "    return [{'conf': str(Decimal('1.5'))} for _ in rows]\n"
    )

    # 1. Пакет decimal разрешён ТОЛЬКО у исполнителя админки (без SUB_TEMPLATE_RUNNER_SOCKET и SUB_TEMPLATE_ALLOWED_LIBS):
    #    PUT обязан отклонить скрипт (422), иначе sub вернёт dependency_denied.
    sock_path = tmp_path / "admin_with_decimal.sock"
    server = TemplateServer(
        workers=1,
        queue_limit=4,
        permitted=frozenset({"yaml", "secrets", "time", "base64", "decimal"}),
        max_deadline=3,
    )
    listener = await server.start(sock_path)
    custom_client = TemplateClient(sock_path)
    original_runner = client.app.state.template_runner
    client.app.state.template_runner = custom_client
    try:
        resp_admin_only_decimal = await client.put(
            url,
            json={"sub_prepare_script": decimal_script, "sub_required_libs": "decimal"},
        )
        assert resp_admin_only_decimal.status_code == 422, resp_admin_only_decimal.text

        # 2. Если настроен SUB_TEMPLATE_ALLOWED_LIBS с пакетом, доступным и админке, проверка реально выполняется (200).
        monkeypatch.setattr(env, "sub_template_allowed_libs", "base64,decimal")
        resp_decimal_ok = await client.put(
            url,
            json={"sub_prepare_script": decimal_script, "sub_required_libs": "decimal"},
        )
        assert resp_decimal_ok.status_code == 200, resp_decimal_ok.text

        # Частичный PUT только констант шаблона с уже сохранённым decimal-скриптом также проходит.
        resp_constants = await client.put(url, json={"constant_user_data_obj": {"encryption": "none"}})
        assert resp_constants.status_code == 200, resp_constants.text

        # 3. Если SUB_TEMPLATE_ALLOWED_LIBS разрешает пакет, которого НЕТ у исполнителя админки (и нет сокета sub),
        #    скрипт НЕ сохраняется молча без динамической проверки — возвращается 503.
        monkeypatch.setattr(env, "sub_template_allowed_libs", "base64,fractions")
        fractions_script = (
            "from fractions import Fraction\n"
            "def prepare_sub(rows):\n"
            "    return [{'conf': str(Fraction(1, 2))} for _ in rows]\n"
        )
        resp_cannot_verify = await client.put(
            url,
            json={"sub_prepare_script": fractions_script, "sub_required_libs": "fractions"},
        )
        assert resp_cannot_verify.status_code == 503, resp_cannot_verify.text

        # 4. Если задан SUB_TEMPLATE_RUNNER_SOCKET, политика и динамический прогон идут напрямую через сокет sub-исполнителя.
        sub_sock_path = tmp_path / "direct_sub.sock"
        sub_server = TemplateServer(
            workers=1,
            queue_limit=4,
            permitted=frozenset({"fractions"}),
            max_deadline=3,
        )
        sub_listener = await sub_server.start(sub_sock_path)
        try:
            monkeypatch.setattr(env, "sub_template_allowed_libs", None)
            monkeypatch.setattr(env, "sub_template_runner_socket", str(sub_sock_path))
            resp_sub_sock_ok = await client.put(
                url,
                json={"sub_prepare_script": fractions_script, "sub_required_libs": "fractions"},
            )
            assert resp_sub_sock_ok.status_code == 200, resp_sub_sock_ok.text

            resp_sub_sock_denied = await client.put(
                url,
                json={
                    "sub_prepare_script": "def prepare_sub(rows):\n    return [{'conf': 'ok'} for _ in rows]\n",
                    "sub_required_libs": "base64",
                },
            )
            assert resp_sub_sock_denied.status_code == 422, resp_sub_sock_denied.text
            # Оба временных клиента закрыты, общий клиент web остаётся рабочим.
            import asyncio

            if sub_server.connections:
                _, pending = await asyncio.wait(tuple(sub_server.connections), timeout=2)
                assert not pending
            assert 'decimal' in await custom_client.allowed_packages(deadline_seconds=2)
        finally:
            sub_listener.close()
            await sub_server.aclose()
            await sub_listener.wait_closed()
    finally:
        client.app.state.template_runner = original_runner
        listener.close()
        await custom_client.aclose()
        await server.aclose()
        await listener.wait_closed()


@pytest.mark.asyncio
async def test_template_and_vnode_jsonb_columns_enforce_not_null_and_empty_dict_default(
    client, virtual_node_seed, db_pool
):
    """JSONB-поля суперобъекта и констант ноды имеют NOT NULL DEFAULT '{}'::jsonb в БД."""
    import asyncpg

    create_resp = await client.post(
        "/api/v1/private/templates/create", json={"title": "test-jsonb-defaults", "core_id": 1}
    )
    assert create_resp.status_code == 200
    created_id = create_resp.json()["template_id"]

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT required_user_data_obj, constant_user_data_obj, probe_data FROM proto_templates WHERE id = $1",
            created_id,
        )
        assert row["required_user_data_obj"] == {}
        assert row["constant_user_data_obj"] == {}
        assert row["probe_data"] == {}

        for table, column, rec_id in (
            ("proto_templates", "required_user_data_obj", created_id),
            ("proto_templates", "constant_user_data_obj", created_id),
            ("proto_templates", "probe_data", created_id),
            ("nodes_protocols", "constant_node_data_obj", virtual_node_seed["vnode_id_1"]),
        ):
            with pytest.raises(asyncpg.NotNullViolationError):
                await conn.execute(f"UPDATE {table} SET {column} = NULL WHERE id = $1", rec_id)


@pytest.mark.asyncio
async def test_update_template_accepts_json_prepare_sub_before_first_location_and_supports_test_config_link(
    client, proto_template_seed, monkeypatch
):
    """Новый шаблон без локаций с orjson.loads(config_link) не падает на фиктивной VLESS-ссылке и поддерживает test_config_link."""
    from web.api.templates import templates_api

    logged_messages: list[str] = []
    original_log_event = templates_api.log_event

    def capture_log(message, *args, **kwargs):
        logged_messages.append(message)
        return original_log_event(message, *args, **kwargs)

    monkeypatch.setattr(templates_api, "log_event", capture_log)

    tmp_id = proto_template_seed["tmp_id"]
    json_script = (
        "def prepare_sub(rows):\n"
        "    out = []\n"
        "    for row in rows:\n"
        "        data = orjson.loads(row['config_link'])\n"
        "        out.append({'conf': data['host']})\n"
        "    return out\n"
    )
    # 1. Без зарегистрированных локаций и без test_config_link статическая + init-проверка принимает валидный скрипт.
    resp_no_loc = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": json_script},
    )
    assert resp_no_loc.status_code == 200, resp_no_loc.text

    # 2. С явной JSON-заготовкой test_config_link выполняется полная динамическая проверка (200),
    #    а содержимое test_config_link и test_constant_node_data_obj не попадает в журнал.
    logged_messages.clear()
    resp_valid_probe = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": json_script,
            "test_config_link": '{"host": "secret-link-token-123"}',
            "test_constant_node_data_obj": {"api_secret": "secret-node-token-456"},
        },
    )
    assert resp_valid_probe.status_code == 200, resp_valid_probe.text
    joined_logs = "\n".join(logged_messages)
    assert "secret-link-token-123" not in joined_logs
    assert "secret-node-token-456" not in joined_logs

    # 3. С невалидной явной заготовкой динамическая проба честно отклоняется (422).
    resp_bad_probe = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": json_script, "test_config_link": "not-json"},
    )
    assert resp_bad_probe.status_code == 422, resp_bad_probe.text

    # 4. Отсутствующий ключ (KeyError -> missing_input_key) в явно переданной заготовке БЕЗ test_constant_node_data_obj тоже 422.
    resp_missing_key = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": json_script, "test_config_link": '{"other": "value"}'},
    )
    assert resp_missing_key.status_code == 422, resp_missing_key.text

    # 5. Контракт sub: один вызов prepare_sub получает строки одного подписчика (а не смешанных пользователей).
    single_sub_script = (
        "def prepare_sub(rows):\n"
        "    if len({r['user_obj']['user_uuid'] for r in rows}) != 1:\n"
        "        raise ValueError('mixed users')\n"
        "    data = orjson.loads(rows[0]['config_link'])\n"
        "    return [{'conf': data['host'] + ':' + rows[0]['user_obj']['user_uuid']} for _ in rows]\n"
    )
    resp_single_sub = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": single_sub_script, "test_config_link": '{"host": "vpn.example.test"}'},
    )
    assert resp_single_sub.status_code == 200, resp_single_sub.text

    # 6. Скрипт, падающий на пачке из одной локации (rows[1]), отклоняется 422 на явной пробе.
    needs_two_rows_script = "def prepare_sub(rows):\n    _ = rows[1]\n    return [{'conf': 'ok'} for _ in rows]\n"
    resp_two_rows = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": needs_two_rows_script, "test_config_link": '{"host": "vpn.example.test"}'},
    )
    assert resp_two_rows.status_code == 422, resp_two_rows.text

    # 7. Явная проба test_config_link без test_constant_node_data_obj не подставляет фиктивный node_sni (422),
    #    а с явно переданным test_constant_node_data_obj проходит (200).
    sni_script = "def prepare_sub(rows):\n    return [{'conf': r['user_obj']['node_sni']} for r in rows]\n"
    resp_no_synthetic_sni = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": sni_script, "test_config_link": "vless://example"},
    )
    assert resp_no_synthetic_sni.status_code == 422, resp_no_synthetic_sni.text

    resp_explicit_sni = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": sni_script,
            "test_config_link": "vless://example",
            "test_constant_node_data_obj": {"node_sni": "sni.example.test"},
        },
    )
    assert resp_explicit_sni.status_code == 200, resp_explicit_sni.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("extractor_script", "test_node_constants"),
    [
        ("def transform(users):\n    _ = users[0]\n    return [{'id': u['user_uuid']} for u in users]\n", None),
        (
            "def transform(users):\n    if not users:\n        raise KeyError('missing')\n    return [{'id': u['user_uuid']} for u in users]\n",
            None,
        ),
        (
            "def transform(users):\n    if not users:\n        return []\n    _ = users[1]\n    return [{'id': u['user_uuid']} for u in users]\n",
            {},
        ),
    ],
)
async def test_update_injectors_rejects_extractor_failing_on_empty_batch(
    client, proto_template_seed, extractor_script, test_node_constants
):
    """PUT /user_injectors отклоняет экстрактор, падающий на пустой пачке [] или на 1 пользователе."""
    tmp_id = proto_template_seed["tmp_id"]
    payload: dict[str, object] = {
        "user_injectors": [
            {
                "flatten_array_cursor": "clients",
                "extractor_script": extractor_script,
            }
        ]
    }
    if test_node_constants is not None:
        payload["test_constant_node_data_obj"] = test_node_constants
    resp = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json=payload,
    )
    assert resp.status_code == 422, resp.text


@pytest.mark.asyncio
async def test_update_injectors_accepts_default_empty_required_user_data_on_registered_node(client, virtual_node_seed):
    """Для нового шаблона с дефолтным required_user_data_obj={} на зарегистрированной ноде валидный экстрактор проходит."""
    tmp_id = virtual_node_seed["tmp_id"]
    resp = await client.put(
        f"/api/v1/private/templates/{tmp_id}/user_injectors",
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(users):\n    return [{'id': u['user_uuid']} for u in users]\n",
                }
            ]
        },
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_update_template_checks_null_config_link_location_and_rejects_whitespace_script(
    client, virtual_node_seed, db_pool
):
    """PUT /private/templates/{tmp_id} отклоняет пробельный sub_prepare_script и проверяет локации с config_link IS NULL."""
    tmp_id = virtual_node_seed["tmp_id"]
    # 1. Пробельный скрипт должен отклоняться до записи в БД (sub получил бы entrypoint_missing).
    resp_ws = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": "   "},
    )
    assert resp_ws.status_code == 422, resp_ws.text

    # 2. У virtual_node_seed vnode_id_1 зарегистрирована (reg_status=2) с config_link IS NULL:
    #    скрипт, требующий строку config_link, должен быть отклонён с 422.
    resp_requires_str = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": (
                "def prepare_sub(rows):\n    return [{'conf': row['config_link'].strip()} for row in rows]\n"
            )
        },
    )
    assert resp_requires_str.status_code == 422, resp_requires_str.text

    # 3. Скрипт, формирующий профиль при config_link is None, принимается (200).
    resp_handles_none = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": (
                "def prepare_sub(rows):\n    return [{'conf': row['config_link'] or row['n_address']} for row in rows]\n"
            )
        },
    )
    assert resp_handles_none.status_code == 200, resp_handles_none.text


@pytest.mark.asyncio
async def test_update_prepare_sub_validates_per_plan_location_batches(
    client, virtual_node_seed, proto_template_seed, physical_node_seed, sub_plan_seed, db_pool
):
    """PUT /private/templates/{tmp_id} проверяет prepare_sub на пачках отдельных тарифов (как в sub)."""
    tmp_id = virtual_node_seed["tmp_id"]
    vnode_1 = virtual_node_seed["vnode_id_1"]
    await _register_location(db_pool, vnode_1)
    async with db_pool.acquire() as conn:
        vnode_2 = await conn.fetchval(
            """
            INSERT INTO nodes_protocols (
                node_id, tmp_id, title, sub_node_address, config_path, config_link,
                reg_status, user_visible, constant_node_data_obj
            )
            VALUES ($1, $2, 'VNode Plan 2', 'vnode2p.example.com', '/etc/p2.json',
                    'vless://u@vnode2p.example.com:443?type=tcp', 2, true, '{}'::jsonb)
            RETURNING id
            """,
            physical_node_seed["node_id_1"],
            tmp_id,
        )
        # Разносим две локации одного шаблона по разным тарифам.
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($3, $4)",
            sub_plan_seed["plan_id_1"],
            vnode_1,
            sub_plan_seed["plan_id_2"],
            vnode_2,
        )

    # Скрипт ожидает >=2 локации в одной пачке — в каждом из тарифов локация одна, поэтому PUT обязан вернуть 422.
    resp_needs_two = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": (
                "def prepare_sub(rows):\n    _ = rows[1]\n    return [{'conf': r['config_link']} for r in rows]\n"
            )
        },
    )
    assert resp_needs_two.status_code == 422, resp_needs_two.text

    # Валидный скрипт, не зависящий от размера пачки, проходит 200.
    resp_ok = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": "def prepare_sub(rows):\n    return [{'conf': r['config_link']} for r in rows]\n"},
    )
    assert resp_ok.status_code == 200, resp_ok.text

    # Кейс с видимой и скрытой локациями одного шаблона в одном тарифе:
    # get_sub_links() отдаёт только видимую (1 строка), поэтому скрипт с rows[1] обязан отклоняться 422.
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE nodes_protocols SET user_visible = false WHERE id = $1", vnode_2)
        await conn.execute(
            "UPDATE vnodes_sub_plans SET sub_plan_id = $1 WHERE node_proto_id = $2",
            sub_plan_seed["plan_id_1"],
            vnode_2,
        )
    resp_hidden_in_plan = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={
            "sub_prepare_script": (
                "def prepare_sub(rows):\n    _ = rows[1]\n    return [{'conf': r['config_link']} for r in rows]\n"
            )
        },
    )
    assert resp_hidden_in_plan.status_code == 422, resp_hidden_in_plan.text

    # Кейс объединения локаций разных шаблонов с одинаковым (sub_prepare_script, sub_required_libs) в одном тарифе:
    # скрипт, падающий при len(rows) > 1, должен отклоняться 422.
    single_row_only_script = (
        "def prepare_sub(rows):\n"
        "    if len(rows) > 1:\n"
        "        raise ValueError('unexpected merged batch')\n"
        "    return [{'conf': r['config_link'] or 'ok'} for r in rows]\n"
    )
    tmp_id_2 = proto_template_seed["tmp_id_2"]
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET sub_prepare_script = $2, sub_required_libs = NULL, "
            "required_user_data_obj = '{}'::jsonb, constant_user_data_obj = '{}'::jsonb WHERE id = $1",
            tmp_id_2,
            single_row_only_script,
        )
        vnode_peer = await conn.fetchval(
            """
            INSERT INTO nodes_protocols (
                node_id, tmp_id, title, sub_node_address, config_path, config_link,
                reg_status, user_visible, constant_node_data_obj
            )
            VALUES ($1, $2, 'VNode Peer Template', 'peer.example.com', '/etc/peer.json',
                    'vless://u@peer.example.com:443?type=tcp', 2, true, '{}'::jsonb)
            RETURNING id
            """,
            physical_node_seed["node_id_1"],
            tmp_id_2,
        )
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2)",
            sub_plan_seed["plan_id_1"],
            vnode_peer,
        )
    resp_merged_templates = await client.put(
        f"/api/v1/private/templates/{tmp_id}",
        json={"sub_prepare_script": single_row_only_script},
    )
    assert resp_merged_templates.status_code == 422, resp_merged_templates.text


@pytest.mark.asyncio
async def test_template_probe_data_save_update_clear_and_validation(client: AsyncClient, proto_template_seed):
    """Сохранение, обновление и очистка probe_data через PUT /private/templates/{tmp_id}, плюс 422 на лишние поля."""
    tmp_id = proto_template_seed["tmp_id"]
    url = f"/api/v1/private/templates/{tmp_id}"

    # Сначала ставим валидный скрипт, чтобы probe_data можно было менять без конфликта с фикстурой bash-скрипта.
    prepare_script = (
        "def prepare_sub(rows):\n"
        "    return [{'config_link': {'default': r['config_link'] + '?k=' + r['user_obj']['node_key']}} for r in rows]\n"
    )
    probe_v1 = {
        "constant_node_data_obj": {"node_key": "alpha"},
        "config_link": "vless://u@vpn.example.test:443",
    }
    resp_save = await client.put(
        url,
        json={"sub_prepare_script": prepare_script, "probe_data": probe_v1},
    )
    assert resp_save.status_code == 200, resp_save.text
    assert (await client.get(url)).json()["template"]["probe_data"] == probe_v1

    # Обновляем probe_data: при нехватке ключа для действующего prepare_sub — 422, при валидном — 200.
    resp_bad_probe = await client.put(
        url,
        json={"probe_data": {"constant_node_data_obj": {}, "config_link": "vless://u@vpn.example.test:443"}},
    )
    assert resp_bad_probe.status_code == 422, resp_bad_probe.text
    assert (await client.get(url)).json()["template"]["probe_data"] == probe_v1

    probe_v2 = {
        "constant_node_data_obj": {"node_key": "beta"},
        "config_link": "vless://u@vpn2.example.test:443",
    }
    resp_update = await client.put(url, json={"probe_data": probe_v2})
    assert resp_update.status_code == 200, resp_update.text
    assert (await client.get(url)).json()["template"]["probe_data"] == probe_v2

    # Пропуск probe_data в PUT не затирает сохранённое значение.
    resp_omit = await client.put(url, json={"description": "keep probe"})
    assert resp_omit.status_code == 200, resp_omit.text
    assert (await client.get(url)).json()["template"]["probe_data"] == probe_v2

    # Очистка probe_data через {} (run_probe=None -> динамика пропускается).
    resp_clear = await client.put(url, json={"probe_data": {}})
    assert resp_clear.status_code == 200, resp_clear.text
    assert (await client.get(url)).json()["template"]["probe_data"] == {}

    # Лишнее поле в probe_data отклоняется схемой с 422.
    resp_extra = await client.put(url, json={"probe_data": {"unknown_field": 1}})
    assert resp_extra.status_code == 422, resp_extra.text


@pytest.mark.asyncio
async def test_update_template_run_probe_modes(client: AsyncClient, proto_template_seed):
    """Режимы run_probe (True, False, None) в PUT /private/templates/{tmp_id}."""
    tmp_id = proto_template_seed["tmp_id"]
    url = f"/api/v1/private/templates/{tmp_id}"
    valid_script = (
        "def prepare_sub(rows):\n"
        "    return [{'config_link': {'default': r['config_link'] + '?k=' + r['user_obj']['node_k']}} for r in rows]\n"
    )
    runtime_broken_script = "def prepare_sub(rows):\n    return ['not-a-dict' for _ in rows]\n"
    probe_data = {
        "constant_node_data_obj": {"node_k": "ok"},
        "config_link": "vless://u@vpn.example.test:443",
    }

    # 1. run_probe=True при пустом probe_data (и без локаций / test_config_link) -> 422.
    resp_true_empty = await client.put(url, json={"sub_prepare_script": valid_script, "run_probe": True})
    assert resp_true_empty.status_code == 422, resp_true_empty.text

    # 2. run_probe=None при пустом probe_data -> динамика пропущена, сохранение 200.
    resp_none_empty = await client.put(url, json={"sub_prepare_script": runtime_broken_script})
    assert resp_none_empty.status_code == 200, resp_none_empty.text

    # 3. run_probe=True с probe_data в том же PUT -> динамический прогон ловит сломанный скрипт (422) и принимает валидный (200).
    resp_true_broken = await client.put(
        url,
        json={"sub_prepare_script": runtime_broken_script, "probe_data": probe_data, "run_probe": True},
    )
    assert resp_true_broken.status_code == 422, resp_true_broken.text

    resp_true_ok = await client.put(
        url,
        json={"sub_prepare_script": valid_script, "probe_data": probe_data, "run_probe": True},
    )
    assert resp_true_ok.status_code == 200, resp_true_ok.text

    # 4. run_probe=False при заполненном probe_data -> динамика пропущена (200), но AST и политика библиотек обязательны (422).
    resp_false_runtime = await client.put(
        url,
        json={"sub_prepare_script": runtime_broken_script, "run_probe": False},
    )
    assert resp_false_runtime.status_code == 200, resp_false_runtime.text

    resp_false_bad_ast = await client.put(
        url,
        json={
            "sub_prepare_script": "def prepare_sub(user, link, addr, title):\n    return {'conf': link}\n",
            "run_probe": False,
        },
    )
    assert resp_false_bad_ast.status_code == 422, resp_false_bad_ast.text

    resp_false_bad_lib = await client.put(
        url,
        json={
            "sub_prepare_script": valid_script,
            "sub_required_libs": "requests",
            "run_probe": False,
        },
    )
    assert resp_false_bad_lib.status_code == 422, resp_false_bad_lib.text


@pytest.mark.asyncio
async def test_update_user_injectors_run_probe_modes_and_probe_data(client: AsyncClient, proto_template_seed, db_pool):
    """Режимы run_probe (True, False, None) и строгий пробинг по probe_data в PUT /private/templates/{tmp_id}/user_injectors."""
    tmp_id = proto_template_seed["tmp_id"]
    url = f"/api/v1/private/templates/{tmp_id}/user_injectors"
    needs_key_script = "def transform(users):\n    return [{'v': u['node_secret']} for u in users]\n"
    empty_return_script = "def transform(users):\n    return []\n"

    # 1. run_probe=True при пустом probe_data (и без нод / test_constant_node_data_obj) -> 422.
    resp_true_empty = await client.put(
        url,
        json={
            "user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": needs_key_script}],
            "run_probe": True,
        },
    )
    assert resp_true_empty.status_code == 422, resp_true_empty.text

    # 2. run_probe=None при пустом probe_data -> динамика на пользователях пропущена, сохранение 200.
    resp_none_empty = await client.put(
        url,
        json={"user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": needs_key_script}]},
    )
    assert resp_none_empty.status_code == 200, resp_none_empty.text

    # 3. Заполняем probe_data на шаблоне: run_probe=True/None проверяют строго без глотания missing_input_key.
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET probe_data = $2::jsonb WHERE id = $1",
            tmp_id,
            {"constant_node_data_obj": {"other_key": "x"}, "config_link": "vless://u@h:443"},
        )
    resp_missing_key = await client.put(
        url,
        json={
            "user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": needs_key_script}],
            "run_probe": True,
        },
    )
    assert resp_missing_key.status_code == 422, resp_missing_key.text
    assert "missing_input_key" in resp_missing_key.json()["detail"]["message"]

    # С подходящим probe_data — 200 для валидного и 422 для сломанного скрипта (return []).
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE proto_templates SET probe_data = $2::jsonb WHERE id = $1",
            tmp_id,
            {"constant_node_data_obj": {"node_secret": "s3cr3t"}, "config_link": "vless://u@h:443"},
        )
    resp_true_ok = await client.put(
        url,
        json={
            "user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": needs_key_script}],
            "run_probe": True,
        },
    )
    assert resp_true_ok.status_code == 200, resp_true_ok.text

    resp_true_bad = await client.put(
        url,
        json={
            "user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": empty_return_script}],
            "run_probe": True,
        },
    )
    assert resp_true_bad.status_code == 422, resp_true_bad.text

    # 4. run_probe=False -> динамика пропущена (return [] проходит 200), но AST и политика библиотек обязательны (422).
    resp_false_runtime = await client.put(
        url,
        json={
            "user_injectors": [{"flatten_array_cursor": "clients", "extractor_script": empty_return_script}],
            "run_probe": False,
        },
    )
    assert resp_false_runtime.status_code == 200, resp_false_runtime.text

    resp_false_bad_ast = await client.put(
        url,
        json={
            "user_injectors": [
                {
                    "flatten_array_cursor": "clients",
                    "extractor_script": "def transform(u):\n    return {'id': u['user_uuid']}\n",
                }
            ],
            "run_probe": False,
        },
    )
    assert resp_false_bad_ast.status_code == 422, resp_false_bad_ast.text

    resp_false_bad_lib = await client.put(
        url,
        json={
            "user_injectors": [
                {"flatten_array_cursor": "clients", "extractor_script": needs_key_script, "libs": "requests"}
            ],
            "run_probe": False,
        },
    )
    assert resp_false_bad_lib.status_code == 422, resp_false_bad_lib.text
