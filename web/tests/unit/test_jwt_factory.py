from datetime import UTC, datetime, timedelta

import jwt
import pytest

from web.utils import jwt_factory


class DummyAuth:
    def __init__(self):
        self.sessions = {}
        self.made_session_args = None
        self.actual_rt = None

    async def make_session(self, session_id, sub, iat, exp, ua, ip, hashed_rT, device_id=None, device_label=None):
        self.made_session_args = (session_id, sub, iat, exp, ua, ip, hashed_rT, device_id, device_label)
        self.sessions[session_id] = hashed_rT

    async def check_exist_session(self, admin_id, device_id):
        if not device_id:
            return None
        for s_id in self.sessions:
            return {"session_id": s_id}
        return None

    async def get_actual_rt(self, sub, s_id):
        return self.actual_rt


class DummyDb:
    def __init__(self, auth: DummyAuth):
        self.auth = auth


@pytest.fixture
def jwt_mod():
    return jwt_factory


def test_set_and_get_jwt_decode_payload_success(jwt_mod):
    payload = {"foo": "bar"}
    token = jwt_mod.set_jwt_encode(payload)
    decoded = jwt_mod.get_jwt_decode_payload(token)
    assert decoded["foo"] == "bar"


def test_get_jwt_decode_payload_invalid(jwt_mod):
    decoded = jwt_mod.get_jwt_decode_payload("invalid.token.value")
    assert decoded == 401


def test_get_jwt_decode_payload_immature_iat_returns_401(jwt_mod):
    future = datetime.now(UTC) + timedelta(minutes=5)
    token = jwt_mod.set_jwt_encode({"sub": "1", "iat": future, "exp": future + timedelta(minutes=10)})
    decoded = jwt_mod.get_jwt_decode_payload(token)
    assert decoded == 401


def test_add_ttl_limit_sets_exp(jwt_mod):
    base = {}
    res = jwt_mod.add_ttl_limit(base, "access_token")
    assert "iat" in res and "exp" in res
    assert res["iat"].tzinfo == UTC
    assert res["exp"].tzinfo == UTC
    assert res["exp"] > res["iat"]


@pytest.mark.asyncio
async def test_issue_token_refresh(jwt_mod):
    auth = DummyAuth()
    db = DummyDb(auth)
    payload = {"sub": "1"}
    client = type("C", (), {"user_agent": "ua", "ip": "127.0.0.1", "device_id": None, "device_label": None})
    raw_rt = await jwt_mod.issue_token(payload, "refresh_token", db=db, session_id="sess1", client=client)
    assert isinstance(raw_rt, str) and raw_rt != auth.sessions["sess1"]
    assert auth.sessions["sess1"] == jwt_mod.hash_refresh_token(raw_rt)
    assert auth.made_session_args[0] == "sess1"


@pytest.mark.asyncio
async def test_issue_token_access_sets_sid(jwt_mod):
    token = await jwt_mod.issue_token({"sub": "1", "role": "r"}, "access_token", session_id="sess2")
    decoded = jwt.decode(token, jwt_mod.env.JWTs.public_key, algorithms=[jwt_mod.env.JWTs.algorithm], leeway=10)
    assert decoded["s_id"] == "sess2"


@pytest.mark.asyncio
async def test_issue_aT_rT_existing_session(jwt_mod):
    auth = DummyAuth()
    auth.sessions["sess-existing"] = "stub-hash"
    db = DummyDb(auth)
    token_schema = type(
        "TS", (), {"id": 1, "user_agent": "ua", "ip": "127.0.0.1", "device_id": "dev-1", "device_label": None}
    )
    aT, rT = await jwt_mod.issue_aT_rT(db, token_schema)
    decoded = jwt.decode(aT, jwt_mod.env.JWTs.public_key, algorithms=[jwt_mod.env.JWTs.algorithm], leeway=10)
    assert decoded["sub"] == "1"
    assert decoded["s_id"]
    assert isinstance(rT, str) and rT != auth.sessions["sess-existing"]
    assert auth.sessions["sess-existing"] == jwt_mod.hash_refresh_token(rT)


@pytest.mark.asyncio
async def test_reissue_aT_success(jwt_mod):
    auth = DummyAuth()
    auth.actual_rt = {"refresh_token": jwt_mod.hash_refresh_token("stored")}
    db = DummyDb(auth)
    access = {"sub": "1", "s_id": "sess3", "role": "methodist"}
    new_at = await jwt_mod.reissue_aT(access, "stored", db)
    decoded = jwt.decode(new_at, jwt_mod.env.JWTs.public_key, algorithms=[jwt_mod.env.JWTs.algorithm], leeway=10)
    assert decoded["sub"] == "1"
    assert decoded["s_id"] == "sess3"


@pytest.mark.asyncio
async def test_reissue_aT_invalid(jwt_mod):
    auth = DummyAuth()
    auth.actual_rt = None
    db = DummyDb(auth)
    access = {"sub": "1", "s_id": "sess3"}
    res = await jwt_mod.reissue_aT(access, "mismatch", db)
    assert res == 401
