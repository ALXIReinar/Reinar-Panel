from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Path, Query, Response
from starlette.requests import Request

from web.sub.api.handlers.prepare_func import (
    create_vpn_like_user,
    urlsafe_address,
)
from web.sub.api.handlers.subscription_response import SubMetaFormats
from web.sub.config_dir.logger_config import log_event
from web.sub.data.postgres import PgSqlDep
from web.sub.sandbox.script_executor import ScriptExecutor
from web.sub.schemas.sub_robo_schema import SubUrlSchema
from web.sub.schemas.subscription_schema import ConfLocation, PreparedLocation, SubscriptionFormat, SupportedVPNClients

router = APIRouter(prefix='/api/v1/public', tags=['Subscriptions Service'])


@router.get(
    '/sub/{b64_id}',
    response_class=Response,
    responses={200: {'model': list[ConfLocation], 'content': {'text/plain': {'schema': {'type': 'string'}}}}},
)
async def sub(
    params: Annotated[SubUrlSchema, Path()],
    db: PgSqlDep,
    request: Request,
    output_format: Annotated[SubscriptionFormat | None, Query(alias='format')] = None,
) -> Response:
    """Выдаёт совместимые локации активной подписки.

    Явный format имеет приоритет над User-Agent. По умолчанию используется Happ.
    Для клиентов со ссылками возвращает список URI в Base64.
    Для conf (алиас amneziawg) возвращает JSON-массив с ID, названием и исходным текстом
    .conf каждой локации. Фронтенд может показать текст для копирования, построить QR-код,
    скачать отдельный файл или собрать ZIP со всеми профилями.
    """
    user_agent = request.headers.get('user-agent', '').strip().casefold().partition('/')[0]
    subscription_client = output_format or user_agent
    if subscription_client not in SupportedVPNClients.formats:
        subscription_client = SupportedVPNClients.happ
    sub_meta, config_data = await db.sub.get_sub_links(params.b64_id)

    if not sub_meta:
        log_event(
            'Подписка приостановлена или не найдена',
            request=request,
            level='WARNING',
        )
        return SubMetaFormats.transform_to_client_format(
            subscription_client=subscription_client,
            sub_meta=None,
            locations=[],
        )

    locations: list[ConfLocation] = []
    errors: list[int] = []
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
                f'Не удалось сформировать суперобъект | node_proto_id: \033[35m{proto_user_conf["node_proto_id"]}\033[0m',
                request=request,
                level='WARNING',
            )
            errors.append(proto_user_conf['sub_node_id'])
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
        )

        if not success:
            log_event(
                f'Не смогли выдать локацию из подписки | user_id: \033[34m{sub_meta["user_id"]}\033[0m; sub_id: \033[33m{sub_meta["sub_plan_id"]}\033[0m; node_proto_id: \033[35m{proto_user_conf["node_proto_id"]}\033[0m; vnodes_sub_plans_id: {proto_user_conf["sub_node_id"]}',
                request=request,
                level='CRITICAL',
            )
            errors.append(proto_user_conf['sub_node_id'])
            continue

        try:
            config = PreparedLocation.model_validate(res).for_client(subscription_client)
            if config:
                locations.append(
                    {'sub_node_id': proto_user_conf['sub_node_id'], 'title': proto_user_conf['title'], 'config': config}
                )
        except ValueError:
            log_event(
                f'Некорректный результат скрипта выдачи | sub_node_id: \033[35m{proto_user_conf["sub_node_id"]}\033[0m',
                request=request,
                level='ERROR',
            )
            errors.append(proto_user_conf['sub_node_id'])

    if errors:
        log_event(
            f'Не все конфиги удалось обработать | sub_node_ids: {errors}',
            request=request,
            level='WARNING',
        )

    return SubMetaFormats.transform_to_client_format(
        subscription_client=subscription_client,
        sub_meta=sub_meta,
        locations=locations,
        has_errors=bool(errors),
    )
