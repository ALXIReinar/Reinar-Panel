from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from fastapi import FastAPI

from web.api.auth_panel_api import router
from web.api.middleware import ASGILoggingMiddleware, AuthUXASGIMiddleware
from web.config_dir.config import env
from web.schemas.cookie_settings_schema import AccToken, RtToken


@pytest.mark.asyncio
async def test_access_token_cookie_max_age_is_15m_and_silent_refresh_works_without_at(db_pool, db_seed):
    """A-1: AccToken.max_age=900; при удалении истёкшей куки access_token браузером middleware перевыпускает aT по rT."""
    assert AccToken().max_age == 900
    assert RtToken().max_age == 15_552_000

    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.pg_pool = db_pool
    app.add_middleware(AuthUXASGIMiddleware)
    app.add_middleware(ASGILoggingMiddleware)
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 5555))
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
        creds = {"login": db_seed["admin_login"], "passw": db_seed["admin_pass"]}
        login_resp = await http.post("/api/v1/public/admins/login", json=creds)
        assert login_resp.status_code == 200
        set_cookies = login_resp.headers.get_list("set-cookie")
        acc_header = next(h for h in set_cookies if h.startswith("access_token="))
        assert "Max-Age=900" in acc_header

        session = (await http.post("/api/v1/private/admins/seances")).json()["seances"][0]
        rt = http.cookies["refresh_token"]

        # 1. Браузер удалил куку access_token после 15 минут — передан только refresh_token
        resp_missing_at = await http.get(
            "/api/v1/private/admins/profile",
            headers={"Cookie": f"refresh_token={rt}"},
        )
        assert resp_missing_at.status_code == 200
        reissued_headers = resp_missing_at.headers.get_list("set-cookie")
        assert any(h.startswith("access_token=") and "Max-Age=900" in h for h in reissued_headers)

        # 2. Если передан просроченный access_token + валидный refresh_token — тоже перевыпуск
        past = datetime.now(UTC) - timedelta(minutes=30)
        expired_at = jwt.encode(
            {
                "sub": str(db_seed["admin_id"]),
                "s_id": session["session_id"],
                "iat": int(past.timestamp()) - 900,
                "exp": int(past.timestamp()),
            },
            env.JWTs.private_key,
            algorithm=env.JWTs.algorithm,
        )
        resp_expired_at = await http.get(
            "/api/v1/private/admins/profile",
            headers={"Cookie": f"access_token={expired_at}; refresh_token={rt}"},
        )
        assert resp_expired_at.status_code == 200
        assert any(
            h.startswith("access_token=") and "Max-Age=900" in h for h in resp_expired_at.headers.get_list("set-cookie")
        )

        # 3. Без access_token и с битым refresh_token -> 401
        resp_bad = await http.get(
            "/api/v1/private/admins/profile",
            headers={"Cookie": "refresh_token=invalid_rt"},
        )
        assert resp_bad.status_code == 401


@pytest.mark.asyncio
async def test_device_id_prevents_duplicate_sessions_on_ua_upgrade(db_pool, db_seed):
    """C-5: повторный логин с тем же device_id при новом минорном UA обновляет сессию без дубля."""
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.state.pg_pool = db_pool
    app.add_middleware(AuthUXASGIMiddleware)
    app.add_middleware(ASGILoggingMiddleware)
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 5555))
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as http:
        creds = {"login": db_seed["admin_login"], "passw": db_seed["admin_pass"]}
        ua_v1 = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.1 Safari/537.36"
        ua_v2 = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/132.0.0.5 Safari/537.36"

        r1 = await http.post("/api/v1/public/admins/login", json=creds, headers={"User-Agent": ua_v1})
        assert r1.status_code == 200
        device_id = http.cookies.get("device_id")
        assert device_id

        seances_1 = (await http.post("/api/v1/private/admins/seances")).json()["seances"]
        assert len(seances_1) == 1
        assert seances_1[0]["device_id"] == device_id
        assert seances_1[0]["device_label"] == "Chrome · Windows"
        first_sid = seances_1[0]["session_id"]

        r2 = await http.post("/api/v1/public/admins/login", json=creds, headers={"User-Agent": ua_v2})
        assert r2.status_code == 200
        assert http.cookies.get("device_id") == device_id

        seances_2 = (await http.post("/api/v1/private/admins/seances")).json()["seances"]
        assert len(seances_2) == 1
        assert seances_2[0]["session_id"] == first_sid
        assert seances_2[0]["device_label"] == "Chrome · Windows"
        assert "132.0.0.5" in (seances_2[0]["user_agent"] or "")

        # Logout не удаляет device_id
        out = await http.put("/api/v1/private/admins/logout")
        assert out.status_code == 200
        assert http.cookies.get("device_id") == device_id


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
