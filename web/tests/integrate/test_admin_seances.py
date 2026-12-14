import httpx
import pytest
from fastapi import FastAPI

from web.api.auth_panel_api import router
from web.api.middleware import ASGILoggingMiddleware, AuthUXASGIMiddleware


@pytest.mark.asyncio
async def test_revoked_session_denies_unexpired_access_token(db_pool, db_seed):
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.pg_pool = db_pool
    app.add_middleware(AuthUXASGIMiddleware)
    app.add_middleware(ASGILoggingMiddleware)
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 5555))
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
        credentials = {"login": db_seed["admin_login"], "passw": db_seed["admin_pass"]}
        assert (await http.post("/api/v1/public/admins/login", json=credentials)).status_code == 200
        url = "/api/v1/private/admins/seances"
        session = (await http.post(url)).json()["seances"][0]
        assert session["is_current"]
        token = http.cookies["access_token"]
        assert (await http.delete(f"{url}/{session['session_id']}")).status_code == 200
        assert (await http.post(url, headers={"Cookie": f"access_token={token}"})).status_code == 401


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
        assert (await client.delete(f"{url}/old")).status_code == 404
        assert (await client.delete(f"{url}/second")).status_code == 200
        assert (await client.delete(f"{url}/second")).status_code == 404
        assert await db_pool.fetchval("SELECT EXISTS(SELECT 1 FROM sessions_admins WHERE admin_id=$1)", other)
    finally:
        await db_pool.execute("DELETE FROM admins WHERE id=$1", other)
