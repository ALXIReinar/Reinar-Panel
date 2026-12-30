import asyncio  # noqa: I001
import re
from aiohttp import ClientResponseError, ClientSession
from arq import ArqRedis
from asyncpg import Pool
from yarl import URL

from web.arq_worker.config import env
from web.arq_worker.data.postgres import PgSql
from web.arq_worker.depends_fabric import arq_dep, pg_sql_dep, aiohttp_dep
from web.arq_worker.utils.anything import NodeUris, CoreProtoActions
from web.arq_worker.utils.arq_logger_config import log_event


@pg_sql_dep
@arq_dep
async def traffic_sync_scheduler(ctx: dict, db: PgSql = None, arq: ArqRedis = None):
    """
    Крона синхронизации трафика
    Запускается: каждые 5 минут
    Запускает Task Chaining: находит ноды для сбора трафика, отправляет их далее в Arq
    """
    log_event('\033[36m[ARQ Metrics Collector]\033[0m Планировщик синхронизации трафика запущен')

    # Собираем метрики зарегистрированных виртуальных нод с настроенным портом на активных нод-клиентах.
    nodes = await db.metrics.get_all_nodes_for_metrics_cron()
    nodes = [dict(node) for node in nodes]

    if not nodes:
        log_event('\033[36m[ARQ Metrics Collector]\033[0m Нет активных нод для сбора метрик', level='ERROR')
        return {'success': True, 'nodes_count': 0}

    "Ставим задачу сбора метрик в очередь. Task Chaining"
    job = await arq.enqueue_job('collect_traffic_metrics', nodes)
    log_event(
        f'\033[36m[ARQ Metrics Collector]\033[0m Найдены ноды для сбора метрик. Task Chaining, depth: \033[35m0\033[0m. Задача поставлена в очередь | job_id: \033[33m{job.job_id}\033[0m; nodes_count: \033[32m{len(nodes)}\033[0m'
    )
    return {'success': True, 'job_id': job.job_id, 'nodes_count': len(nodes)}


@aiohttp_dep
@arq_dep
async def collect_traffic_metrics(ctx: dict, nodes: list[dict], aio_http: ClientSession = None, arq: ArqRedis = None):
    """
    Сбор метрик трафика с нод и обновление в БД

    Args:
        ctx: ARQ контекст (содержит pg_pool и aio_http из startup для декораторов)
        nodes: Список нод для сбора метрик
    """
    log_event(
        f'\033[36m[ARQ Metrics Collector]\033[0m Начало сбора метрик трафика | nodes_count: \033[32m{len(nodes)}\033[0m'
    )
    sem = asyncio.Semaphore(env.action_on_core_proto_limit)  # Батчинг по 8 нод
    success_count = 0
    polled_ok_count = 0
    error_count = 0

    async def worker(node: dict, pool: Pool):
        nonlocal success_count, polled_ok_count, error_count
        async with sem:
            try:
                "Запрашиваем метрики потребления с нод. Запрос вернёт готовые прибавки трафика"
                url = str(
                    URL.build(
                        scheme='http', host=str(node['private_ip']), port=node['api_port'], path=NodeUris.get_metrics
                    )
                )
                async with pool.acquire() as conn:
                    ack = await PgSql(conn).metrics.last_ack(node['id'])
                json_body = {
                    'ack': ack,
                    'node_proto_id': node['id'],
                    'metrics_port': node['metrics_port'],
                }
                async with aio_http.post(url, json=json_body, timeout=env.node_client_command_timeout) as resp:
                    resp.raise_for_status()
                    resp_data = await resp.json()

                "Обновляем трафик, если был"
                users_traffic = resp_data['users_traffic']
                batch_id = resp_data['batch_id']
                if batch_id and batch_id == ack:
                    # Повтор уже зафиксированной порции после потери подтверждения.
                    success_count += 1
                    polled_ok_count += 1
                    return
                if not re.fullmatch('[0-9a-f]{32}', batch_id) or resp_data['previous_ack'] != ack:
                    raise ValueError('Нарушена последовательность порций метрик')
                async with pool.acquire() as conn:
                    outbox_event_ids = await PgSql(conn).metrics.accept_batch(node['id'], ack, batch_id, users_traffic)
                polled_ok_count += 1
                if users_traffic:
                    if outbox_event_ids:
                        outbox_event_ids = [oe_id['id'] for oe_id in outbox_event_ids]
                        job = await arq.enqueue_job(
                            'bulk_delete_by_traffic_limit',
                            outbox_event_ids,
                        )
                        log_event(
                            f'\033[36m[ARQ Metrics Collector]\033[0m \033[34mTask Chaining, depth: \033[31m1\033[0m Запустили бульк-удаление для пользователей, превысивших лимит трафика | events_len: {len(outbox_event_ids)}',
                            job_id=job.job_id,
                        )

                    success_count += 1
                    log_event(
                        f'\033[36m[ARQ Metrics Collector]\033[0m Метрики обновлены | node_proto_id: \033[36m{node["id"]}\033[0m; users_count: \033[32m{len(users_traffic)}\033[0m'
                    )
                else:
                    log_event(
                        f'\033[36m[ARQ Metrics Collector]\033[0m Нет данных для обновления | node_proto_id: \033[33m{node["id"]}\033[0m',
                        level='WARNING',
                    )
            except ClientResponseError as e:
                error_count += 1
                log_event(
                    f'\033[36m[ARQ Metrics Collector]\033[0m Нода ответила с ошибкой, не удалось собрать метрики | status_code: \033[33m{e.status}\033[0m; response: \033[37m{e}\033[0m;node: \033[36m{repr(node)}\033[0m',
                    level='ERROR',
                )
            except Exception as e:
                error_count += 1
                log_event(
                    f'\033[36m[ARQ Metrics Collector]\033[0m Ошибка исполнения на админке, не удалось собрать метрики | error: \033[31m{e}\033[0m; node: \033[33m{repr(node)}\033[0m',
                    level='CRITICAL',
                )

    "Запускаем все воркеры"
    await asyncio.gather(*(worker(node, ctx['pg_pool']) for node in nodes))
    if polled_ok_count > 0:
        async with ctx['pg_pool'].acquire() as conn:
            await PgSql(conn).metrics.mark_stale_users_offline(env.effective_offline_threshold_minutes)
    log_event(
        f'\033[36m[ARQ Metrics Collector]\033[0m Сбор метрик завершён | success: \033[32m{success_count}\033[0m; errors: \033[31m{error_count}\033[0m'
    )
    return {'success': True, 'nodes_total': len(nodes), 'success_count': success_count, 'error_count': error_count}


@arq_dep
@pg_sql_dep
async def bulk_delete_by_traffic_limit(ctx: dict, outbox_event_ids: list, arq: ArqRedis = None, db: PgSql = None):
    log_event(
        f'\033[31m[ARQ Metrics Collector]\033[0m \033[34mTask Chaining, depth: \033[33m2\033[0m Собираем данные и группируем пользователей по нодаи для отправки delete бульк-запроса | outbox_events_fst10: \033[37m{outbox_event_ids[:10]}\033[0m',
        level='WARNING',
    )

    nodes_by_limited_users = await db.core_proto_bulk.get_meta_for_bulk(outbox_event_ids)
    users_to_delete = sum(len(vnode['users']) for vnode in nodes_by_limited_users)

    log_event(
        f'\033[31m[ARQ Metrics Collector]\033[0m Фон по удалению пользователей из ядер протоколов | total_deletes: \033[31m{users_to_delete}\033[0m'
    )

    sem = asyncio.Semaphore(env.action_on_core_proto_limit)

    async def enqueue_delete(vnode):
        async with sem:
            log_event(
                f'\033[31m[ARQ Metrics Collector]\033[0m Отправляем Бульк запрос на фоновое удаление пользователей из ядра | node_proto_id: \033[33m{vnode["node_proto_id"]}\033[0m'
            )
            job = await arq.enqueue_job(
                'bulk_action_users_by_node',
                vnode['node_proto_id'],
                vnode['private_ip'],
                vnode['api_port'],
                vnode['metrics_port'],
                CoreProtoActions.delete,
                vnode['users'],
                vnode['bulk_delete_script_custom_params'],
                vnode['required_user_data_obj'],
                vnode['constant_user_data_obj'],
                vnode['constant_node_data_obj'],
            )
            log_event(
                f'\033[31m[ARQ Metrics Collector]\033[0m \033[34mTask Chaining, depth: \033[32m3\033[0m бульк delete летит на ноду | node_proto_id: \033[33m{vnode["node_proto_id"]}\033[0m'
            )
            log_event(
                f'\033[31m[ARQ Metrics Collector]\033[0m Фоновая задача запущена | node_proto_id: \033[33m{vnode["node_proto_id"]}\033[0m',
                job_id=job.job_id,
            )

    "Размеренная параллельная обработка с ограничением через семафор"
    await asyncio.gather(*[enqueue_delete(vnode) for vnode in nodes_by_limited_users if len(vnode['users']) > 0])

    return {'success': True, 'message': 'Запущено Бульк удаление с нод', 'total_nodes': len(nodes_by_limited_users)}
