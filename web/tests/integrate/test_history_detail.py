import pytest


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
