import asyncio
from collections import defaultdict
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Path, Query, Response
from starlette.requests import Request

from web.sub.api.handlers.prepare_func import (
    create_vpn_like_user,
    urlsafe_address,
)
from web.sub.api.handlers.sub_batch import prepare_location_batch
from web.sub.api.handlers.subscription_response import SubMetaFormats
from web.sub.config_dir.config import TemplateClientDep, env
from web.sub.config_dir.logger_config import log_event
from web.sub.data.postgres import PgSqlDep
from web.sub.schemas.sub_robo_schema import SubUrlSchema
from web.sub.schemas.subscription_schema import (
    ConfLocation,
    PreparedLocation,
    SubscriptionFormat,
    SubscriptionMeta,
    SupportedVPNClients,
)
from web.sub.template_inputs import bracket_uri_host

router = APIRouter(prefix='/api/v1/public', tags=['Subscriptions Service'])


@router.get(
    '/sub/{b64_id}',
    response_class=Response,
    responses={200: {'model': list[ConfLocation], 'content': {'text/plain': {'schema': {'type': 'string'}}}}},
)
async def sub(
    params: Annotated[SubUrlSchema, Path()],
    db: PgSqlDep,
    template_client: TemplateClientDep,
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

    prepared, has_errors = await _prepare_locations(sub_meta, config_data, template_client, request)
    locations: list[ConfLocation] = []
    for row, location in prepared:
        config = location.for_client(subscription_client)
        if config:
            if SupportedVPNClients.formats[subscription_client] != SupportedVPNClients.conf:
                config = bracket_uri_host(config, row['node_address'])
            locations.append({'sub_node_id': row['sub_node_id'], 'title': row['title'], 'config': config})

    return SubMetaFormats.transform_to_client_format(
        subscription_client=subscription_client, sub_meta=sub_meta, locations=locations, has_errors=has_errors
    )


@router.get('/sub/{b64_id}/meta', response_model=SubscriptionMeta)
async def subscription_meta(
    params: Annotated[SubUrlSchema, Path()],
    db: PgSqlDep,
    template_client: TemplateClientDep,
    request: Request,
    response: Response,
):
    """Вернуть состояние подписки и доступные варианты выдачи без содержимого конфигов."""
    meta, rows = await db.sub.get_sub_links(params.b64_id, include_unavailable=True)
    if not meta:
        log_event('Подписка не найдена', request=request, level='WARNING')
        raise HTTPException(
            404, detail={'success': False, 'message': 'Подписка не найдена'}, headers={'Cache-Control': 'no-store'}
        )
    response.headers['Cache-Control'] = 'no-store'
    prepared, _ = await _prepare_locations(meta, rows, template_client, request)
    formats = [
        name
        for name in ('happ', 'hiddify', 'karing', 'conf')
        if any(location.for_client(name) for _, location in prepared)
    ]
    log_event(f'Отдали сведения о подписке | status: \033[32m{meta["status"]}\033[0m', request=request)
    return {
        'status': meta['status'],
        'plan_title': meta['title'],
        'announce': meta['description'],
        'traffic': {
            'used_mb': meta['used_mb'],
            'limit_mb': meta['used_mb_limit'],
            'used_day_mb': meta['used_day_mb'],
            'limit_day_mb': meta['traffic_limit_day'],
            'infinite': meta['infinite_traffic'],
        },
        'expire_date': meta['expire_date'],
        'infinite_expire': meta['infinite_expire'],
        'tg_bot_link': env.tg_bot_link,
        'available_formats': formats,
    }


async def _prepare_locations(sub_meta, config_data, template_client: TemplateClientDep, request: Request):
    batches: dict[tuple[str, str | None], list[tuple[int, dict]]] = defaultdict(list)
    for index, proto_user_conf in enumerate(config_data):
        source = proto_user_conf['sub_prepare_script']
        if source is None:
            continue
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
            continue

        key = (source, proto_user_conf['required_libs'])
        row = {
            'user_obj': user_super_obj,
            'config_link': proto_user_conf['config_link'],
            'n_address': urlsafe_address(proto_user_conf['node_address']),
            'n_title': quote(proto_user_conf['title']),
        }
        batches[key].append((index, row))

    results: dict[int, Any] = {}
    batch_tasks: list[asyncio.Task[dict[int, Any]]] = []
    async with asyncio.TaskGroup() as group:
        for (source, libraries), batch in batches.items():
            batch_tasks.append(
                group.create_task(prepare_location_batch(template_client, source, libraries, batch, request))
            )
    for task in batch_tasks:
        results.update(task.result())

    prepared = []
    errors: list[int] = []
    for index, proto_user_conf in enumerate(config_data):
        res = results.get(index)
        if res is None:
            errors.append(proto_user_conf['sub_node_id'])
            continue

        try:
            prepared.append((proto_user_conf, PreparedLocation.model_validate(res)))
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

    return prepared, bool(errors)
