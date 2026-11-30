from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path
from starlette.requests import Request

from web.sub.api.handlers.prepare_func import (
    create_vpn_like_user,
    error_messages_for_client,
    normalize_url,
    process2vpn_client_format,
    urlsafe_address,
)
from web.sub.api.handlers.subscription_response import SubMetaFormats
from web.sub.config_dir.config import env
from web.sub.config_dir.logger_config import log_event
from web.sub.data.postgres import PgSqlDep
from web.sub.sandbox.script_executor import ScriptExecutor
from web.sub.schemas.sub_robo_schema import SubUrlSchema

router = APIRouter(prefix='/api/v1/public', tags=['Subscriptions Service'])


@router.get('/sub/{b64_id}')
async def sub(params: Annotated[SubUrlSchema, Path()], db: PgSqlDep, request: Request):
    """
    Подумать над тем, чтобы передавать список локаций в скрипт обработки конфиг-ссылок перед выдачей пользователю

    В соображениях производительности
    Лучше 100 ссылок обработать за один запуск sandbox, чем 100 раз запускать эту самую песочницу
    """
    subscription_client = request.headers.get('user-agent', '').strip().casefold().partition('/')[0]
    sub_meta, config_data = await db.sub.get_sub_links(params.b64_id)

    "Подписка пользователя деактивирована/не существует"
    if not sub_meta:
        messages = error_messages_for_client(
            'Вы израсходовали лимит трафика за день. Обновите ваш план',
            f'Продлить подписку в нашем боте {env.tg_bot_link}',
        )
        log_event(
            f'Подписка приостановлена/не найдена | b64_id: \033[31m{params.b64_id}\033[0m',
            request=request,
            level='WARNING',
        )
        return SubMetaFormats.transform_to_client_format(
            subscription_client=subscription_client,
            sub_meta=None,
            locations_b64=process2vpn_client_format(messages),
        )

    "Обрабатываем каждую ссылку через кастомный скрипт"
    ready_config_links, errors = [], []
    for proto_user_conf in config_data:
        ok, user_super_obj = create_vpn_like_user(
            user_uuid=sub_meta['user_uuid'],
            user_sub_id=sub_meta['user_sub_id'],
            required_user_data_obj=proto_user_conf['required_user_data_obj'],
            constant_user_data_obj=proto_user_conf['constant_user_data_obj'],
            constant_node_data_obj=proto_user_conf['constant_node_data_obj'],
        )
        if not ok:
            log_event(
                f'Не удалось Сформировать суперобъект из шаблонов | err: {user_super_obj}; node_proto_id: \033[35m{proto_user_conf["node_proto_id"]}\033[0m; req_u_data_obj: {proto_user_conf["required_user_data_obj"]}; const_u_data_obj: {proto_user_conf["constant_user_data_obj"]}; const_node_data_obj: {proto_user_conf["constant_node_data_obj"]}',
                request=request,
                level='WARNING',
            )
            errors.append((500, "Не удалось сформировать суперобъект"))
            continue

        success, res = await ScriptExecutor.executing_link_processing(
            sub_prepare_script=proto_user_conf['sub_prepare_script'],
            required_libs=proto_user_conf['required_libs'],
            user_obj=user_super_obj,
            config_link={
                "conf_url": proto_user_conf['config_link'],
                "n_address": urlsafe_address(proto_user_conf['node_address']),
                "n_title": quote(proto_user_conf['title']),
            },
            subscription_client=subscription_client,
        )

        "Исключение при обработке. Или ссылки для пользователя"
        if not success:
            log_event(
                f'Не смогли выдать локацию из подписки | user_id: \033[34m{sub_meta["user_id"]}\033[0m; sub_id: \033[33m{sub_meta["sub_plan_id"]}\033[0m; node_proto_id: \033[35m{proto_user_conf["node_proto_id"]}\033[0m; vnodes_sub_plans_id: {proto_user_conf["sub_node_id"]}',
                request=request,
                level='CRITICAL',
            )
            errors.append(res)
        else:
            "Сохраняем успешно обработанную ссылку для подключения пользователя"
            urlencoded_link = normalize_url(res)
            ready_config_links.append(urlencoded_link)

    if errors:
        log_event(
            f'Не все конфиги удалось обработать | user_uuid: \033[35m{sub_meta["user_uuid"]}\033[0m; errors: \033[37m{errors}\033[0m',
            level='WARNING',
        )

    "В случае, если ни одна локация не сгенерировалась"
    if not ready_config_links:
        ready_config_links = error_messages_for_client(
            'Приносим свои извинения за технические неполадки', 'Мы уже знаем об этом и решаем проблему'
        )

    return SubMetaFormats.transform_to_client_format(
        subscription_client=subscription_client,
        sub_meta=sub_meta,
        locations_b64=process2vpn_client_format(ready_config_links),
    )
