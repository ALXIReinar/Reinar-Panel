import logging  # noqa: I001
from aiohttp import ClientSession
from arq import cron, create_pool as create_arq_pool
from asyncpg import create_pool

from web.arq_worker.config import (
    env,
    get_arq_redis_settings,
    get_arq_worker_settings,
    node_client_headers,
    pool_settings,
)
from web.arq_worker.funcs.admin_actions import admin_request_bulk_action_users
from web.arq_worker.funcs.cron_tasks import run_rT_cleaner
from web.arq_worker.funcs.metrics_collector import (
    collect_traffic_metrics,
    bulk_delete_by_traffic_limit,
    traffic_sync_scheduler,
)
from web.arq_worker.funcs.outbox_cleaner import retry_stuck_core_proto_actions
from web.arq_worker.funcs.pointed_bulk_actions import pointed_bulk_action
from web.arq_worker.funcs.sub_revocator import revoke_sub_plan_by_expire
from web.arq_worker.funcs.bulk_action_on_core_proto import bulk_action_users_by_node
from web.arq_worker.funcs.tg_sub_sender import send_sub_link_tg_user
from web.arq_worker.funcs.traffic_reset import reset_day_user_traffic
from web.arq_worker.funcs.action_on_user_core_proto import action_on_core_proto_by_sub_plan


async def startup(ctx: dict):
    logging.warning('[ARQ Worker] Инициализация ресурсов...')
    "PostgreSQL пул"
    ctx['pg_pool'] = await create_pool(**pool_settings)
    "AioHttp сессия для запросов к нодам (с X-Node-Secret) и отдельная чистая сессия для Telegram Bot API"
    ctx['aio_http'] = ClientSession(headers=node_client_headers() or None)
    ctx['tg_http'] = ClientSession()

    "ArqRedis"
    ctx['arq_redis'] = await create_arq_pool(get_arq_redis_settings(), **get_arq_worker_settings())

    logging.warning('[ARQ Worker] Инициализация завершена!')


async def shutdown(ctx: dict):
    logging.warning('[ARQ Worker] Остановка воркера, закрытие ресурсов...')

    if 'pg_pool' in ctx:
        await ctx['pg_pool'].close()

    if 'aio_http' in ctx:
        await ctx['aio_http'].close()

    if 'tg_http' in ctx:
        await ctx['tg_http'].close()

    if 'arq_redis' in ctx:
        await ctx['arq_redis'].close()

    logging.warning('[ARQ Worker] Остановка завершена!')


def _metrics_sync_cron_kwargs(interval_seconds: int) -> dict:
    """Строит параметры arq.cron для traffic_sync_scheduler из интервала в секундах."""
    if interval_seconds < 60:
        if 60 % interval_seconds != 0:
            raise ValueError(
                f'METRICS_SYNC_INTERVAL_SECONDS={interval_seconds} < 60 должен делить 60 без остатка (например, 15, 20, 30)'
            )
        return {'second': set(range(0, 60, interval_seconds))}
    if interval_seconds % 60 != 0 or 3600 % interval_seconds != 0:
        raise ValueError(
            f'METRICS_SYNC_INTERVAL_SECONDS={interval_seconds} >= 60 должен быть кратен 60 и делить 3600 без остатка (3600 / 60, 120, 300 = 60, 30, 12)'
        )
    step_minutes = interval_seconds // 60
    return {'minute': set(range(0, 60, step_minutes)), 'second': 0}


def _outbox_retry_cron_kwargs(interval_minutes: int) -> dict:
    """Строит параметры arq.cron для retry_stuck_core_proto_actions из интервала в минутах."""
    if 60 % interval_minutes != 0:
        raise ValueError(
            f'OUTBOX_RETRY_INTERVAL_MINUTES={interval_minutes} должен быть делить 60 без остатка (например, 5, 10, 15)'
        )
    return {'minute': set(range(0, 60, interval_minutes)), 'second': 0}


class WorkerSettings:
    """Настройки ARQ воркера"""

    redis_settings = get_arq_redis_settings()

    # Импорты задач
    functions = [
        action_on_core_proto_by_sub_plan,
        collect_traffic_metrics,
        bulk_delete_by_traffic_limit,
        bulk_action_users_by_node,
        admin_request_bulk_action_users,
        send_sub_link_tg_user,
        pointed_bulk_action,
    ]
    # Cron задачи
    cron_jobs = [
        # Истёкшие подписки
        cron(revoke_sub_plan_by_expire, hour={0}, minute={0}, unique=True),
        # cron(revoke_sub_plan_by_expire, minute=set(i for i in range(61) if i % 2 != 0), unique=True),
        # Обнуляем трафик, возвращаем пользователей в ядра
        cron(reset_day_user_traffic, hour={0}, minute={8}, unique=True),
        # cron(reset_day_user_traffic, minute=set(i for i in range(61) if i % 2 == 0), unique=True),
        # Ретраим Outbox залипшие операции (интервал задаётся OUTBOX_RETRY_INTERVAL_MINUTES, по умолчанию 5 мин)
        cron(
            retry_stuck_core_proto_actions,
            **_outbox_retry_cron_kwargs(env.outbox_retry_interval_minutes),
            unique=True,
        ),
        # cron(retry_stuck_core_proto_actions, minute=set(i for i in range(61) if i % 2 != 0), unique=True),
        # Сбор трафика, удаление из ядер протоколов (интервал задаётся METRICS_SYNC_INTERVAL_SECONDS, по умолчанию 300 с)
        cron(traffic_sync_scheduler, **_metrics_sync_cron_kwargs(env.metrics_sync_interval_seconds), unique=True),
        # Очистка просроченных refresh токенов (13 и 28 числа в 01:02)
        cron(run_rT_cleaner, day={13, 28}, hour=1, minute=2, unique=True),
    ]
    # Lifecycle hooks
    on_startup = startup
    on_shutdown = shutdown
    # Настройки производительности
    max_jobs = env.arq_max_jobs
    job_timeout = env.arq_job_timeout
    # Логирование
    log_results = True
    # Имя очереди
    queue_name = env.arq_queue_name
