from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, Response
from starlette.requests import Request

from web.sub.api.handlers.prepare_func import _has_valid_format, _prepare_locations
from web.sub.api.handlers.subscription_response import SubMetaFormats
from web.sub.config_dir.config import TemplateClientDep, env
from web.sub.config_dir.logger_config import log_event
from web.sub.data.postgres import PgSqlDep
from web.sub.schemas.sub_robo_schema import SubUrlSchema
from web.sub.schemas.subscription_schema import (
    ConfLocation,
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
    formats = [name for name in SubMetaFormats.client_formats if _has_valid_format(prepared, name)]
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
