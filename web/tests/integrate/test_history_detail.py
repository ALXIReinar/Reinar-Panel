import pytest


@pytest.mark.asyncio
async def test_history_filters(client, db_pool):
    await db_pool.execute("""INSERT INTO remote_execute_history (node_proto_id,status,command,created_at)
        VALUES (12, 2, 'Status', '2026-01-01T00:00:00Z'), (13, 3, 'version', '2026-02-01T00:00:00Z')""")
    for filters, expected in [
        ({"node_proto_id": 12}, ["Status"]),
        ({"status": 3}, ["version"]),
        ({"command": "TAT"}, ["Status"]),
        ({"date_from": "2026-01-02T00:00:00Z"}, ["version"]),
        ({"date_to": "2026-01-01T00:00:00Z"}, ["Status"]),
        ({"status": 2, "node_proto_id": 13}, []),
    ]:
        response = await client.get("/api/v1/private/cmd_center/history/all", params=filters)
        assert response.status_code == 200
        assert [r["command"] for r in response.json()["records"]] == expected


@pytest.mark.asyncio
async def test_history_detail(client, db_pool):
    record_id = await db_pool.fetchval(
        """INSERT INTO remote_execute_history (status, command, stdout, stderr, exception_text)
           VALUES (3, 'status', 'вывод', 'ошибка', 'исключение') RETURNING id"""
    )
    url = "/api/v1/private/cmd_center/history"
    try:
        response = await client.get(f"{url}/{record_id}")
        assert response.status_code == 200
        record = response.json()["record"]
        assert [record[key] for key in ("stdout", "stderr", "exception_text")] == ["вывод", "ошибка", "исключение"]
        assert (await client.get(f"{url}/-1")).status_code == 404
        assert (await client.get(f"{url}/all?sort_by=invalid")).status_code == 422
    finally:
        await db_pool.execute("DELETE FROM remote_execute_history WHERE id = $1", record_id)
