from aiohttp import ClientResponseError, ClientSession, ClientTimeout
from arq import ArqRedis
from yarl import URL

from template_runner import create_vpn_like_user
from web.arq_worker.data.postgres import PgSql
from web.arq_worker.depends_fabric import aiohttp_dep, arq_dep, pg_sql_dep
from web.arq_worker.utils.anything import CoreProtoActions, NodeUris
from web.arq_worker.utils.arq_logger_config import log_event


@pg_sql_dep
@arq_dep
@aiohttp_dep
async def bulk_action_users_by_node(
    ctx: dict,
    node_proto_id: int,
    private_ip: str,
    api_port: int,
    metrics_port: int,
    operation: int,
    users: list[dict],
    custom_params: dict | None = None,
    required_user_data_obj: dict | None = None,
    constant_user_data_obj: dict | None = None,
    constant_node_data_obj: dict | None = None,
    current_attempt: int = 1,
    db: PgSql = None,
    arq: ArqRedis = None,
    aio_http: ClientSession = None,
):
    log_event(
        f'\033[31m[ARQ Bulk Action]\033[0m Бульк \033[33m{CoreProtoActions.id2name[operation]}\033[0m юзеров из конфиг-файла ядра | action: \033[33m{operation}\033[0m; raw_users_len: \033[35m{len(users)}\033[0m; node_proto_id: \033[33m{node_proto_id}\033[0m; private_ip: \033[33m{private_ip}\033[0m; api_port: \033[35m{api_port}\033[0m'
    )

    requested_ids = [user['event_id'] for user in users]
    current_events = await db.outbox.get_current_events(requested_ids)
    current_events = [
        event for event in current_events if event['node_proto_id'] == node_proto_id and event['operation'] == operation
    ]
    if not current_events:
        return {'success': True, 'message': 'В пачке нет актуальных операций'}

    vpn_like_users = []
    revisions = {}
    outbox_event_ids = []
    for event in current_events:
        success, vpn_user = create_vpn_like_user(
            user_uuid=event['user_uuid'],
            user_sub_id=event['user_sub_id'],
            required_user_data_obj=required_user_data_obj,
            constant_user_data_obj=constant_user_data_obj or {},
            constant_node_data_obj=constant_node_data_obj or {},
        )
        if success:
            vpn_like_users.append(vpn_user)
            revisions[str(event['user_sub_id'])] = event['revision']
            outbox_event_ids.append(event['event_id'])

    "1.2. Если ни одного пользователя не создалось, не запускаем бульк"
    if not vpn_like_users:
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m Не удалось создать ни одного впн-пользователя для ядра | node_proto_id: \033[31m{node_proto_id}\033[0m; action: \033[33m{operation}\033[0m',
            level='CRITICAL',
        )
        return {'success': False, 'message': 'Нет впн-пользователей для ядра'}

    url = str(URL.build(scheme='http', host=str(private_ip), port=api_port, path=NodeUris.proto_core_bulk_action))
    json_body = {
        'node_proto_id': node_proto_id,
        'core_port': metrics_port,
        'custom_params': custom_params,
        'users': vpn_like_users,
        'revisions': revisions,
        'action': operation,
    }
    try:
        "2. Отправляем запрос на ноду, для изменений в впн-ядре"
        async with aio_http.put(url, json=json_body, timeout=ClientTimeout(total=60.0)) as resp:
            resp.raise_for_status()

        await db.core_proto_bulk.success_bulk_action_core_proto_users(outbox_event_ids)
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m Юзеры прошли процедуру(вставка/удаление) в конфиг-файла ядра | action: \033[33m{operation}\033[0m; users_len: \033[35m{len(users)}\033[0m; node_proto_id: \033[33m{node_proto_id}\033[0m; private_ip: \033[33m{private_ip}\033[0m; api_port: \033[35m{api_port}\033[0m'
        )
        return {'success': True, 'message': 'Пользователи бульк оперированы из впн инстанса'}
    except ClientResponseError as err:
        if 400 <= err.status < 500 and err.status not in (428, 429):
            await db.outbox.mark_dlq(outbox_event_ids, f'HTTP {err.status}: {err.message}')
            log_event(
                f'\033[31m[ARQ Bulk Action]\033[0m Невосстановимая 4xx ошибка от нод-клиента, события переведены в DLQ | action: \033[33m{operation}\033[0m; node_proto_id: \033[33m{node_proto_id}\033[0m; status: \033[31m{err.status}\033[0m; error: {err}',
                level='WARNING',
            )
            return {
                'success': False,
                'message': f'Не удалось прокинуть Бульк операцию пользователей в ядро. {err.status} от нод-клиента',
            }
        await db.outbox.record_last_error(outbox_event_ids, f'HTTP {err.status}: {err.message}')
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m HTTP ошибка | action: \033[33m{operation}\033[0m; node_proto_id: \033[33m{node_proto_id}\033[0m; operation: \033[36mbulk-{CoreProtoActions.id2name[operation]}\033[0m; status: \033[31m{err.status}\033[0m',
            level='ERROR',
        )

    except Exception as e:
        await db.outbox.record_last_error(outbox_event_ids, f'{type(e).__name__}: {e}')
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m Ошибка запроса на \033[33m{CoreProtoActions.id2name[operation]}\033[0m. Ретрай | action: \033[33m{operation}\033[0m; node_proto_id: \033[33m{node_proto_id}\033[0m; users_len: {len(users)}; error: \033[36m{e}\033[0m',
            level='ERROR',
        )

    "1. Retry: если есть failed ноды, отправляем повторную попытку"
    max_tries = 3
    if current_attempt < max_tries:
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m Планируем retry | action: \033[33m{operation}\033[0m; attempt: \033[33m{current_attempt + 1}/{max_tries}\033[0m; users_len: \033[33m{len(users)}\033[0m; node_proto_id: \033[36m{node_proto_id}\033[0m',
            level='WARNING',
        )

        "Повторяем задачу с экспоненциальной задержкой: 60, 120, 240 секунд"
        defer_seconds = 60 * (2**current_attempt)

        "2. Запуск новой задачи"
        await arq.enqueue_job(
            'bulk_action_users_by_node',
            node_proto_id,
            private_ip,
            api_port,
            metrics_port,
            operation,
            users,
            custom_params,
            required_user_data_obj,
            constant_user_data_obj,
            constant_node_data_obj,
            current_attempt + 1,  # Инкрементируем попытку
            _defer_by=defer_seconds,  # Откладываем выполнение
        )

    else:
        "3. Попытки кончились. Крона попробует снова"
        log_event(
            f'\033[31m[ARQ Bulk Action]\033[0m Бульк операция. Превышено количество попыток | action: \033[33m{operation}\033[0m; max_tries: {max_tries}; node_proto_id: \033[31m{node_proto_id}\033[0m',
            level='ERROR',
        )

    return {'success': True, 'message': 'Попытка бульк операции над пользователями', 'current_attempt': current_attempt}
