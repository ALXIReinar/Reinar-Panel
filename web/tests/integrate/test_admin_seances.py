import pytest


@pytest.mark.asyncio
async def test_active_admin_seances(client, db_pool, db_seed):
    url = "/api/v1/private/admins/seances"
    other = await db_pool.fetchval("INSERT INTO admins (login, passw) VALUES ('other-session-test', 'x') RETURNING id")
    try:
        await db_pool.executemany(
            """INSERT INTO sessions_admins (session_id, admin_id, iat, exp, refresh_token, ip)
               VALUES ($1::text, $2, now(), now() + $3 * interval '1 day', $1::text, '127.0.0.1')""",
            [(sid, db_seed["admin_id"], days) for sid, days in [("test-session", 1), ("second", 1), ("old", -1)]]
            + [("foreign", other, 1)],
        )
        sessions = (await client.post(url)).json()["seances"]
        assert len(sessions) == 2
        assert {s["session_id"]: s["is_current"] for s in sessions} == {"test-session": True, "second": False}
        assert (await client.delete(f"{url}/foreign")).status_code == 404
        assert (await client.delete(f"{url}/second")).status_code == 200
        assert (await client.delete(f"{url}/second")).status_code == 404
        assert await db_pool.fetchval("SELECT EXISTS(SELECT 1 FROM sessions_admins WHERE admin_id=$1)", other)
    finally:
        await db_pool.execute("DELETE FROM admins WHERE id=$1", other)
