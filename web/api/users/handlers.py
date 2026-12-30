import asyncio
from typing import Literal

from arq import ArqRedis

from web.config_dir.config import env
from web.utils.anything import CoreProtoActions
from web.utils.logger_config import log_event


async def put_to_arq_bg_bulk(
    arq: ArqRedis,
    outbox_event_ids: list[int],
    action: Literal['activate', 'deactivate', 'reset_traffic', 'add', 'delete'],
) -> str:
    """
    Все bulk-действия админки исполняются через зарегистрированную задачу
    `admin_request_bulk_action_users(action, outbox_event_ids)`:
    - add / activate / reset_traffic -> 'add' (SQL query_reset_traffic уже пишет ADD в outbox)
    - delete / deactivate -> 'delete'
    """
    action_simple = {
        'add': 'add',
        'activate': 'add',
        'reset_traffic': 'add',
        'delete': 'delete',
        'deactivate': 'delete',
    }
    normalized_action = action_simple[action]
    job = await arq.enqueue_job('admin_request_bulk_action_users', normalized_action, outbox_event_ids)
    return job.job_id


async def put_to_arq_bg_single(arq: ArqRedis, nodes_pack: list, action: Literal['add', 'delete']) -> list[str]:
    """
    Вставки и удаления требуют изменений на впн ядрах.

    :param nodes_pack: Список подписок, где каждая подписка содержит:
        - node_proto_id,
        - private_ip,
        - api_port,
        - ...

        - users: JSON массив [{user_sub_id, uuid, event_id}, ...]

    Так что параллельно раскидываем ноды. Они раскидают по пользователям всё это
    """
    sem = asyncio.Semaphore(env.node_metrics_queue_limit)

    async def worker(vnode: dict):
        async with sem:
            custom_params = (
                vnode['bulk_delete_script_custom_params']
                if action == 'delete'
                else vnode['bulk_add_script_custom_params']
            )
            op = {'add': CoreProtoActions.add, 'delete': CoreProtoActions.delete}[action]  # неизвестное — KeyError
            job = await arq.enqueue_job(
                'bulk_action_users_by_node',
                vnode['node_proto_id'],
                vnode['private_ip'],
                vnode['api_port'],
                vnode['metrics_port'],
                op,
                vnode['users'],
                custom_params,
                vnode['required_user_data_obj'],
                vnode['constant_user_data_obj'],
                vnode['constant_node_data_obj'],
            )
            log_event(
                f'\033[35m[User Subs Editor]\033[0m Отправили в фон \033[34m{action}\033[0m на ноду | node_proto_id: \033[33m{vnode["node_proto_id"]}\033[0m; users: \033[32m{vnode["users"]}\033[0m; job_id: \033[31m{job.job_id}\033[0m'
            )
            return job.job_id

    job_ids = await asyncio.gather(*(worker(vnode) for vnode in nodes_pack if len(vnode['users']) > 0))
    return job_ids
