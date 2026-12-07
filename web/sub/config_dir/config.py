import logging  # noqa: I001
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import orjson
from aiohttp import ClientSession
from arq.connections import RedisSettings, ArqRedis
from asyncpg import Connection
from fastapi import Depends
from pydantic import field_validator, IPvAnyAddress, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv
from starlette.requests import Request

from node_client.template_runtime.client import TemplateClient
from web.sub.config_dir.env_modes import APP_MODE_CONFIG, AppMode, PayMode

env_files = os.getenv('ENV_FILE') or os.getenv('ENV_LOCAL_TEST_FILE') or 'web/sub/.env.sub.prod'
load_dotenv(env_files, override=True)
logging.critical(f'\033[35m{env_files}\033[0m | node_port: \033[32m{os.getenv("UVICORN_PORT")}\033[0m')

"Создаём директории"
WORKDIR = Path(__file__).resolve().parent.parent

LOG_DIR = WORKDIR / 'sub_logs'
ARQ_LOG_DIR = WORKDIR / 'arq_logs'

LOG_DIR.mkdir(parents=True, exist_ok=True)
ARQ_LOG_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    """Настройки Node Client"""

    # Postgresql
    pg_user: str
    pg_password: str
    pg_db: str
    pg_port: int
    pg_host: str
    pg_max_connections: int

    # Redis
    redis_password: str
    redis_host: str
    redis_port: int

    # Robokassa
    robo_shop_login: str
    robo_crypt_algorithm: Literal['sha256', 'md5']
    robo_passw_1: str
    robo_passw_2: str

    # ARQ Settings
    arq_queue_name: str
    arq_max_jobs: int
    arq_job_timeout: int

    uvicorn_port: int
    uvicorn_workers: int
    trusted_proxies: set[str] | str | list[str]
    action_on_core_proto_limit: int

    tg_bot_token: str | None = os.getenv('TG_BOT_TOKEN')
    lru_cache_max_size: int | None = os.getenv('LRU_CACHE_MAX_SIZE', 512)
    template_runner_socket: str = '/run/reinar-template/runner.sock'
    template_runner_deadline_seconds: float = Field(default=2, gt=0, allow_inf_nan=False)
    tg_bot_link: str
    tg_bot_service_private_ip: str | set[str] | list[str]  # коллекция для удобства разработки и проверки в сваггере

    app_mode: AppMode
    pay_mode: PayMode
    domain: str = Field(max_length=255)
    sub_link_bytes: int = Field(le=64, ge=16)
    subscription_update_interval: str
    post_processing_responses: bool

    model_config = SettingsConfigDict(extra='allow', env_file_encoding='utf-8')

    @field_validator('trusted_proxies', 'tg_bot_service_private_ip', mode='before')
    @classmethod
    def allowed_ips_validator(cls, v):
        raw_items = v.split(',') if isinstance(v, str) else v
        return set(str(IPvAnyAddress(ip.strip())) for ip in raw_items)


@lru_cache
def get_env_vars():
    return Settings()


env = get_env_vars()


async def get_template_client(request: Request) -> TemplateClient:
    return request.app.state.template_client


TemplateClientDep = Annotated[TemplateClient, Depends(get_template_client)]


"PostgreSQL"


async def init(conn: Connection):
    await conn.set_type_codec(
        'jsonb',
        encoder=lambda v: orjson.dumps(v).decode('utf-8'),
        decoder=orjson.loads,
        schema='pg_catalog',
    )
    await conn.set_type_codec(
        'json',
        encoder=lambda v: orjson.dumps(v).decode('utf-8'),
        decoder=orjson.loads,
        schema='pg_catalog',
    )


def get_pg_settings(envs: Settings):
    cfg = APP_MODE_CONFIG[envs.app_mode]
    host = getattr(envs, cfg["pg_host"])
    port = getattr(envs, cfg["pg_port"])

    return {"host": host, "port": port}


pool_settings = dict(
    user=env.pg_user,
    database=env.pg_db,
    password=env.pg_password,
    **get_pg_settings(env),
    command_timeout=60,
    init=init,
    max_size=env.pg_max_connections,  # connections on pool
)


"Redis"


def get_redis_settings(envs: Settings):
    cfg = APP_MODE_CONFIG[envs.app_mode]

    redis_conf = {
        'host': getattr(envs, cfg['redis_host']),
        'port': getattr(envs, cfg['redis_port']),
        'decode_responses': True,
    }
    if envs.app_mode != AppMode.LOCAL:
        redis_conf['password'] = envs.redis_password
    return redis_conf


redis_settings = get_redis_settings(env)


"ARQ для фоновых задач"


def get_arq_redis_settings():
    return RedisSettings(
        host=redis_settings['host'],
        port=redis_settings['port'],
        password=redis_settings.get('password'),
        database=0,
    )


def get_arq_worker_settings():
    return {
        'default_queue_name': env.arq_queue_name,
    }


async def get_arq_pool(request: Request) -> ArqRedis:
    return request.app.state.arq_pool


ArqDep = Annotated[ArqRedis, Depends(get_arq_pool)]


"AioHttp для вызова эндпоинтов админки"


def get_robo_aiohttp(request: Request) -> ClientSession:
    return request.app.state.robo_aiohttp


RoboAiohttpDep = Annotated[ClientSession, Depends(get_robo_aiohttp)]
