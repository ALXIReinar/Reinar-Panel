import asyncio
import base64
from collections import defaultdict
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

from starlette.requests import Request

from template_runner import create_vpn_like_user
from web.sub.api.handlers.sub_batch import prepare_location_batch
from web.sub.config_dir.config import TemplateClientDep
from web.sub.config_dir.logger_config import log_event
from web.sub.schemas.subscription_schema import PreparedLocation, SupportedVPNClients
from web.sub.template_inputs import format_location_title, urlsafe_address


def error_messages_for_client(*messages: str):
    tmp = 'vless://00000000-0000-0000-0000-000000000000@127.0.0.1:443?encryption=none#{}'
    return [tmp.format(quote(msg)) for msg in messages]


def process2vpn_client_format(any_obj: str | list[str], description: str = None) -> str:
    if isinstance(any_obj, list):
        any_obj = '\n'.join(any_obj)
    if description is not None:
        any_obj = f"#note:{quote(description)}\n{any_obj}"
    return base64.b64encode(any_obj.encode()).decode()


def normalize_url(url: str) -> str:
    parsed = urlparse(url)

    query_params = parse_qsl(parsed.query, keep_blank_values=True)

    normalized_query = urlencode(query_params, quote_via=quote)

    return urlunparse(parsed._replace(query=normalized_query))


def _has_valid_format(prepared: list[tuple[Any, PreparedLocation]], name: str) -> bool:
    for _, location in prepared:
        config = location.for_client(name)
        if not config:
            continue
        if name == SupportedVPNClients.conf:
            return True
        try:
            normalize_url(config)
            return True
        except ValueError:
            continue
    return False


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
        n_flag, formatted_title = format_location_title(proto_user_conf['title'], proto_user_conf.get('country_code'))
        row = {
            'user_obj': user_super_obj,
            'config_link': proto_user_conf['config_link'],
            'n_address': urlsafe_address(proto_user_conf['node_address']),
            'n_title': quote(formatted_title),
            'n_flag': n_flag,
            'n_country_code': proto_user_conf.get('country_code'),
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
