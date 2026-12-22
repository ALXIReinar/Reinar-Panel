"""Интеграционные тесты Волны 4 для справочника ядер (B-1), фильтров шаблонов (B-2) и предупреждений плейсхолдеров (H-06)."""

import pytest


@pytest.mark.asyncio
async def test_cores_list_and_create(client, db_pool):
    """B-1: GET /cores отдаёт системные ядра, POST /cores создаёт кастомное ядро и блокирует дубликат slug."""
    resp = await client.get("/api/v1/private/cores")
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    slugs = {c["slug"] for c in data["cores"]}
    assert {"xray", "singbox", "amneziawg", "hysteria"} <= slugs
    assert all(
        c["is_system"] is True for c in data["cores"] if c["slug"] in {"xray", "singbox", "amneziawg", "hysteria"}
    )

    try:
        create_resp = await client.post("/api/v1/private/cores", json={"slug": "TrojanGo", "title": "Trojan-Go"})
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created["success"] is True
        assert created["core"]["slug"] == "trojango"
        assert created["core"]["title"] == "Trojan-Go"
        assert created["core"]["is_system"] is False

        dup = await client.post("/api/v1/private/cores", json={"slug": "trojango", "title": "Dup"})
        assert dup.status_code == 409
    finally:
        await db_pool.execute("DELETE FROM nodes_cores WHERE slug = 'trojango'")


@pytest.mark.asyncio
async def test_templates_create_requires_core_id_and_returns_core_fields(client, db_pool):
    """B-1: POST /templates/create требует core_id; list и detail отдают core_id и core_title."""
    missing = await client.post("/api/v1/private/templates/create", json={"title": "no-core-tmp"})
    assert missing.status_code == 422

    bad_core = await client.post("/api/v1/private/templates/create", json={"title": "bad-core-tmp", "core_id": 9999})
    assert bad_core.status_code == 404

    try:
        created = await client.post("/api/v1/private/templates/create", json={"title": "custom-hy2-test", "core_id": 4})
        assert created.status_code == 200
        tmp_id = created.json()["template_id"]

        detail = (await client.get(f"/api/v1/private/templates/{tmp_id}")).json()["template"]
        assert detail["core_id"] == 4
        assert detail["core_title"] == "Hysteria2"

        upd = await client.put(f"/api/v1/private/templates/{tmp_id}", json={"core_id": 2})
        assert upd.status_code == 200
        detail_after = (await client.get(f"/api/v1/private/templates/{tmp_id}")).json()["template"]
        assert detail_after["core_id"] == 2
        assert detail_after["core_title"] == "Sing-box"
    finally:
        await db_pool.execute("DELETE FROM proto_templates WHERE title = 'custom-hy2-test'")


@pytest.mark.asyncio
async def test_templates_all_server_search_filters_and_counts(client, db_pool):
    """B-2: GET /templates/all фильтрует по search (* -> %), core_id, status, is_accepted и отдаёт total + counts_by_core."""
    resp = await client.get(
        "/api/v1/private/templates/all", params={"search": "xray-*reality*", "status": 1, "limit": 50}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == len(data["templates"])
    assert data["total"] >= 3
    assert all("reality" in t["title"] and t["core_id"] == 1 and t["core_title"] == "Xray" for t in data["templates"])
    assert data["counts_by_core"].get("1") == data["total"]

    # С фильтром core_id counts_by_core сохраняет фасеты по остальным фильтрам
    by_core = await client.get("/api/v1/private/templates/all", params={"core_id": 4, "status": 1, "limit": 50})
    assert by_core.status_code == 200
    body = by_core.json()
    assert body["total"] == 4
    assert all(t["core_id"] == 4 for t in body["templates"])
    assert body["counts_by_core"].get("1") == 17
    assert body["counts_by_core"].get("4") == 4


@pytest.mark.asyncio
async def test_template_update_returns_runtime_placeholder_warnings(client, db_pool):
    """H-06: PUT /templates/{id} возвращает warnings для неизвестных {token}, не блокируя сохранение."""
    created = await client.post("/api/v1/private/templates/create", json={"title": "warn-tmp-test", "core_id": 1})
    assert created.status_code == 200
    tmp_id = created.json()["template_id"]
    try:
        resp = await client.put(
            f"/api/v1/private/templates/{tmp_id}",
            json={
                "url_tmp": "vless://{user_uuid}@{n_address}:{{inbounds___0___port}}?fp={unknown_fp}&x={mystery}#{n_title}",
                "required_user_data_obj": {"user_uuid": "{USER_UUID}", "user_sub_id": "{USER_SUB_ID}"},
                "constant_user_data_obj": {},
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["success"] is True
        tokens = {w["token"] for w in body["warnings"]}
        assert tokens == {"unknown_fp", "mystery"}
        assert all(w["field"] == "url_tmp" and w["message"] for w in body["warnings"])
    finally:
        await db_pool.execute("DELETE FROM proto_templates WHERE id = $1", tmp_id)
