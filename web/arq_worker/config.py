import logging  # noqa: I001
import os
from functools import lru_cache
from pathlib import Path

import orjson
from arq.connections import RedisSettings
from asyncpg import Connection
from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from web.arq_worker.utils.env_modes import AppMode


env_files = os.getenv('ENV_FILE') or 'web/arq_worker/.env.arq.prod'
load_dotenv(env_files, override=True)
logging.critical(f'\033[35m{env_files}\033[0m | app_mode: \033[32m{os.getenv("APP_MODE")}\033[0m')

"Создаём директории"
WORKDIR = Path(__file__).resolve().parent

ARQ_LOG_DIR = WORKDIR / 'arq_logs'

ARQ_LOG_DIR.mkdir(parents=True, exist_ok=True)


class Settings(BaseSettings):
    pg_user: str
    pg_password: str
    pg_max_connections: int
    pg_db: str
    pg_port: int
    pg_host: str

    redis_password: str
    redis_host: str
    redis_port: int

    tg_bot_token: str | None = os.getenv('TG_BOT_TOKEN')
    sub_service_domain: str | None = os.getenv('SUB_SERVICE_DOMAIN')
    app_mode: AppMode

    # ARQ Settings
    arq_queue_name: str
    arq_max_jobs: int
    arq_job_timeout: int
    action_on_core_proto_limit: int
    node_client_command_timeout: int = 120
    # Интервал запуска traffic_sync_scheduler в секундах (по умолчанию 300 с = 5 мин; локально для sweep — 30 с).
    metrics_sync_interval_seconds: int = Field(default=300, gt=0)
    # Порог перевода пользователя из online в offline (в минутах). По умолчанию: интервал крона метрик + 1 мин (= 6 мин).
    user_offline_threshold_minutes: int | None = Field(default=None, gt=0)
    # Интервал запуска retry_stuck_core_proto_actions в минутах (по умолчанию 5 мин) и лимит попыток до DLQ.
    outbox_retry_interval_minutes: int = Field(default=5, gt=0, le=60)
    outbox_max_retries: int = Field(default=20, gt=0)
    node_client_secret: str
    model_config = SettingsConfigDict(extra='allow', env_file_encoding='utf-8')

    @property
    def effective_offline_threshold_minutes(self) -> int:
        if self.user_offline_threshold_minutes is not None:
            return self.user_offline_threshold_minutes
        return max(1, (self.metrics_sync_interval_seconds + 59) // 60) + 1


@lru_cache
def get_env_vars():
    return Settings()


env = get_env_vars()


def node_client_headers() -> dict[str, str]:
    """Заголовки авторизации для запросов к node_client."""
    return {'X-Node-Secret': env.node_client_secret}


"Redis"


def get_redis_settings(envs: Settings):
    redis_conf = {
        'host': envs.redis_host,
        'port': envs.redis_port,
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


pool_settings = dict(
    user=env.pg_user,
    database=env.pg_db,
    password=env.pg_password,
    host=env.pg_host,
    port=env.pg_port,
    command_timeout=60,
    init=init,
    max_size=env.pg_max_connections,  # connections on pool
)
