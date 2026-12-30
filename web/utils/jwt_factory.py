import hashlib
import secrets
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import jwt
from jwt import InvalidTokenError

from web.config_dir.config import env
from web.data.postgres import PgSqlDep
from web.schemas.admins_schema import TokenPayloadSchema
from web.utils.anything import Constants, TokenTypes
from web.utils.logger_config import log_event


def hash_refresh_token(raw_token: str) -> str:
    """Детерминированный SHA-256 хэш refresh_token для хранения и поиска в БД."""
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def set_jwt_encode(payload: dict[str, Any]):
    encoded = jwt.encode(payload=payload, key=env.JWTs.private_key, algorithm=env.JWTs.algorithm)
    return encoded


def get_jwt_decode_payload(
    encoded_jwt: str, public_key: str | None = None, verify_exp: bool = False, audience: str | None = None
):
    try:
        decoded = jwt.decode(
            jwt=encoded_jwt,
            key=public_key or env.JWTs.public_key,
            algorithms=[env.JWTs.algorithm],
            audience=audience,
            options={'verify_exp': verify_exp},
            leeway=10,
        )
    except InvalidTokenError:
        decoded = 401
    return decoded


def add_ttl_limit(data: dict, token_ttl: TokenTypes | str):
    created_at = datetime.now(UTC)
    ttl = env.JWTs.ttl_aT
    token_key = str(token_ttl)
    if Constants.token_types[token_key] == TokenTypes.refresh_token:
        ttl = env.JWTs.ttl_rT
    elif Constants.token_types[token_key] == TokenTypes.ws_token:
        ttl = env.JWTs.ttl_wT
    expired_at = created_at + ttl

    data.update(iat=created_at, exp=expired_at)
    return data


async def issue_token(
    payload: dict,
    token: TokenTypes | str,
    db: PgSqlDep = None,
    session_id: str | None = None,
    client: TokenPayloadSchema = None,
):
    if Constants.token_types[token] == TokenTypes.refresh_token:
        assert session_id is not None
        # Уникальный jti и привязка к session_id исключают коллизию refresh_token при логине в одну секунду
        rT = add_ttl_limit({**payload, 's_id': session_id, 'jti': str(uuid4())}, token)
        raw_rT = set_jwt_encode(rT)
        rt_hash = hash_refresh_token(raw_rT)
        await db.auth.make_session(
            session_id,
            int(payload['sub']),
            rT['iat'],
            rT['exp'],
            client.user_agent,
            client.ip,
            rt_hash,
            device_id=client.device_id,
            device_label=client.device_label,
        )
        return raw_rT
    elif Constants.token_types[token] == TokenTypes.access_token:
        at_payload = {**payload}
        at_payload['s_id'] = session_id if not at_payload.get('s_id') else at_payload['s_id']
        aT = add_ttl_limit(at_payload, token)
        return set_jwt_encode(aT)
    wT = add_ttl_limit({**payload}, token)
    return set_jwt_encode(wT)


async def issue_aT_rT(db: PgSqlDep, token_schema: TokenPayloadSchema):
    session_id = await db.auth.check_exist_session(token_schema.id, token_schema.device_id)
    if session_id:
        session_id = session_id['session_id']
        log_event('Существующая сессия: user_id: %s; s_id: %s; ip: %s', token_schema.id, session_id, token_schema.ip)
    else:
        session_id = str(uuid4())
        log_event(
            'Новая сессия | user_id: %s; user_agent: %s; ip: %s',
            token_schema.id,
            token_schema.user_agent,
            token_schema.ip,
        )

    frame_token = {
        'sub': str(token_schema.id),
    }
    hashed_rT = await issue_token(frame_token, 'refresh_token', db=db, session_id=session_id, client=token_schema)
    encoded_aT = await issue_token(frame_token, 'access_token', session_id=session_id)
    log_event('Выданы aT, rT токены для %s', repr(token_schema), level='WARNING')
    return encoded_aT, hashed_rT


async def reissue_aT(access_token: dict, refresh_token: str | None, db: PgSqlDep):
    if not refresh_token:
        return 401

    sub, s_id = access_token.get('sub'), access_token.get('s_id')
    if s_id is None or sub is None:
        return 401

    db_rT = await db.auth.get_actual_rt(int(sub), access_token['s_id'])
    rt_hash = hash_refresh_token(refresh_token)

    if db_rT and secrets.compare_digest(db_rT['refresh_token'], rt_hash):
        # рефреш_токен СОВПАЛ с выданным и ещё НЕ ИСТЁК
        log_event(f"Выпущен новый access_token | s_id: {s_id}; user_id: {sub}")
        new_access_token = await issue_token({'sub': sub, 's_id': s_id}, 'access_token')
        return new_access_token

    if db_rT is None:
        log_event(f"refresh_token истёк или подменён | s_id: {s_id}; user_id: {sub}", level="CRITICAL")
    # рефреш_токен ИСТЁК / НЕ СОВПАЛ / ОТОЗВАН
    return 401


async def reissue_aT_by_rt(refresh_token: str | None, db: PgSqlDep):
    """Перевыпускает access_token по refresh_token, когда браузер удалил истёкшую 15-минутную куку access_token."""
    if not refresh_token:
        return 401

    rt_hash = hash_refresh_token(refresh_token)
    session = await db.auth.get_session_by_rt(rt_hash)
    if session and secrets.compare_digest(session['refresh_token'], rt_hash):
        admin_id = int(session['admin_id'])
        session_id = str(session['session_id'])
        log_event(f"Выпущен новый access_token по refresh_token | s_id: {session_id}; user_id: {admin_id}")
        new_access_token = await issue_token({'sub': str(admin_id), 's_id': session_id}, 'access_token')
        return new_access_token, admin_id, session_id

    log_event("refresh_token истёк или не найден при отсутствии access_token", level="CRITICAL")
    return 401
