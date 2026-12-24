import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from starlette.requests import Request

from template_runner.core.link import LinkTemplateError
from web.api.nodes.handlers import push_reinit, run_vnode_verification_checks
from web.config_dir.config import NodeExecAiohttpDep, TemplateClientDep, env
from web.data.postgres import PgPoolDep, PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.nodes_protocols_schema import (
    GlobalVNodeFilters,
    GlobalVNodeResponse,
    NodeProtocolResponseSchema,
    UpdateNodeProtoSchema,
    VNodeRegisterResultSchema,
    VNodeRegisterSchema,
    VNodeVerifyResponse,
)
from web.schemas.response_schema import MessageResponse
from web.utils.anything import AgentPeerDep, VnodeRegStatuses
from web.utils.config_renderer import generate_config_link_from_raw_content
from web.utils.logger_config import log_event

router = APIRouter(tags=['Virtual Nodes-Protocols Variations'])


@router.post('/server/nodes/protocols/register')
async def register_vnode(peer: AgentPeerDep, body: VNodeRegisterSchema, db: PgSqlDep, request: Request):
    """
    Регистрация виртуальной ноды (инстанса VPN-протокола на физическом сервере)

    Принимает tmp_id (ID шаблона протокола) через alias proto_id для обратной совместимости.
    Виртуальная нода создаётся со статусом 'pending' и требует подтверждения через /confirm.

    После миграции 8c7b68981995: nodes_protocols.tmp_id напрямую ссылается на proto_templates.id
    """
    success, vnode = await db.nodes_protocols.reserve_place(
        peer=peer,
        tmp_id=body.tmp_id,
        node_id=body.node_id,
        title=body.title,
        metrics_port=body.metrics_port,
        proto_port=body.proto_port,
        config_path=body.config_path,
        constant_node_data_obj=body.constant_node_data_obj,
        sub_node_address=body.sub_node_address,
        metrics_command=body.metrics_command,
        reload_core_command=body.reload_core_command,
    )
    if not success:
        log_event(
            f'Не удалось поставить на регистрацию виртуальную ноду. Физическая нода или шаблон не существуют | node_id: \033[33m{body.node_id}\033[0m; tmp_id: \033[34m{body.tmp_id}\033[0m; title: \033[31m{body.title}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=404, detail={'success': False, 'message': 'Такие node_id или tmp_id не найдены!'}
        )

    log_event(
        f'Забронировали место новой виртуальной ноде | node_id: \033[33m{body.node_id}\033[0m; node_proto_id: {vnode["id"]}\033[34m; title: \033[36m{body.title}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': 'Виртуальная нода поставлена на регистрацию',
        'node_proto_id': vnode['id'],
        'title': vnode['title'],
    }


@router.post('/server/nodes/protocols/confirm')
async def confirm_vnode(
    peer: AgentPeerDep,
    runner: TemplateClientDep,
    body: VNodeRegisterResultSchema,
    db: PgSqlDep,
    request: Request,
    aio_http: NodeExecAiohttpDep,
):
    """
    Подтверждение регистрации виртуальной ноды

    Обновляет статус виртуальной ноды (success/failed) и дополнительные параметры
    после завершения настройки на физическом сервере.

    При успешной регистрации выполняет первый рендеринг config_link из переданного содержимого конфиг-файла.
    """
    # TODO: оптимизировать. confirm_place должен вернуть метаданные для рендеринга ссылки. В идеале, учитывая status
    # Если == 2(success) - выдать, если 3 - не возвращать. Стоит составить 2 запроса; использовать CTE
    reg_status = int(body.status)
    async with db.conn.transaction():
        vnode = await db.nodes_protocols.confirm_place(
            peer=peer,
            node_proto_id=body.node_proto_id,
            title=body.title,
            constant_node_data_obj=body.constant_node_data_obj,
            status=reg_status,
            reload_core_command=body.reload_core_command,
            metrics_command=body.metrics_command,
            config_path=body.config_path,
            service_name=body.service_name,
        )
        if not vnode:
            log_event(
                f'Виртуальная нода не найдена | node_proto_id: \033[33m{body.node_proto_id}\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена!'})

        # UPDATE удерживает строку виртуальной ноды, FOR SHARE — физической до commit.
        node_info = await db.nodes_protocols.get_node_for_file_edit(body.node_proto_id)
        if reg_status == VnodeRegStatuses.success and body.config_content is not None:
            try:
                if not node_info or not node_info['url_tmp']:
                    raise ValueError('В шаблоне виртуальной ноды отсутствует URL')
                config_link = await generate_config_link_from_raw_content(
                    raw_config_content=body.config_content,
                    url_template=node_info['url_tmp'],
                    config2json_script=node_info['config2json_script'],
                    conf_converter_libs=node_info['conf_converter_libs'],
                    runner=runner,
                    script_deadline=env.template_runner_deadline_seconds,
                )
                if not config_link.strip():
                    raise ValueError('Шаблон вернул пустую конфиг-ссылку')
            except Exception as e:
                log_event(
                    f'Ошибка первого рендеринга конфиг-ссылки | node_proto_id: \033[31m{body.node_proto_id}\033[0m; error: \033[33m{type(e).__name__}\033[0m',
                    request=request,
                    level='ERROR',
                )
                raise HTTPException(
                    status_code=422,
                    detail={
                        'success': False,
                        'message': str(e)
                        if isinstance(e, LinkTemplateError)
                        else 'Не удалось сформировать конфиг-ссылку',
                    },
                ) from e
            await db.nodes_protocols.update_config_link(body.node_proto_id, config_link)

    log_event(
        f'Статус регистрации сохранён | node_proto_id: \033[33m{body.node_proto_id}\033[0m; status: \033[36m{reg_status}\033[0m',
        request=request,
    )

    "Если регистрация успешна - вызываем реинициализацию на нод-клиенте (best-effort, таймаут 5с)"
    # Best-effort: ошибка push не отменяет подтверждение — скрипт установки ноды ждёт ответа confirm.
    # Без push нода включится при следующем старте нод-клиента или точечной реинициализацией (POST /private/nodes/{id}/reinit)
    if reg_status == VnodeRegStatuses.success:
        try:
            node_data = node_info
            if node_data and node_data['private_ip'] and node_data['api_port']:
                async with asyncio.timeout(5):
                    status, _ = await push_reinit(
                        aio_http, node_data['private_ip'], node_data['api_port'], [body.node_proto_id]
                    )
                log_event(
                    f'Push реинициализации на нод-клиент | node_proto_id: \033[32m{body.node_proto_id}\033[0m; status: \033[33m{status}\033[0m',
                    request=request,
                    level='INFO' if status == 200 else 'WARNING',
                )
            elif node_data:
                # Публичный адрес не используем: команды админки ходят к нод-клиенту только по приватной сети
                log_event(
                    f'Push реинициализации пропущен: у физической ноды не задан приватный IP | node_proto_id: \033[33m{body.node_proto_id}\033[0m',
                    request=request,
                    level='WARNING',
                )
        except Exception as e:
            log_event(
                f'Не удалось отправить push реинициализации на нод-клиент | node_proto_id: \033[33m{body.node_proto_id}\033[0m; error: {repr(e)}',
                request=request,
                level='WARNING',
            )

    return {'success': True, 'message': 'Виртуальная нода сменила статус регистрации'}


@router.get(
    '/private/nodes/protocols/all',
    summary="Получить виртуальные ноды всех серверов",
    response_model=GlobalVNodeResponse,
)
async def get_all_node_protocols_api(
    q_params: Annotated[GlobalVNodeFilters, Query()],
    request: Request,
    db: PgSqlDep,
    pool: PgPoolDep,
    _: JWTCookieDep,
):
    protocols, total, summary = await db.nodes_protocols.get_all_protocols(pool, **q_params.model_dump())
    log_event(
        f'Отдали список виртуальных нод | count: \033[32m{len(protocols)}\033[0m; total: \033[36m{total}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'protocols': protocols, 'total': total, 'summary': summary}


@router.get(
    '/private/nodes/protocols/{np_id}',
    summary="Получить виртуальную ноду с данными шаблона",
    response_model=NodeProtocolResponseSchema,
)
async def get_node_protocol_api(np_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """
    Возвращает данные виртуальной ноды включая информацию о привязанном шаблоне протокола.

    Связь: nodes_protocols.tmp_id -> proto_templates.id (прямая, без промежуточных таблиц)
    """
    node_protocol = await db.nodes_protocols.get_node_protocol(np_id)
    if not node_protocol:
        log_event(
            f"Виртуальная нода не найдена | np_id: \033[34m{np_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})

    log_event(
        f'Отдали Виртуальную ноду-протокол | node_proto_id: \033[32m{np_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'node_protocol': node_protocol}


@router.put('/private/nodes/protocols/{np_id}', summary="Обновить виртуальную ноду", response_model=MessageResponse)
async def update_node_protocol_api(
    np_id: int, body: UpdateNodeProtoSchema, db: PgSqlDep, request: Request, _: JWTCookieDep
):
    """
    Позволяет изменять все свойства виртуальной ноды (инстанса протокола на сервере)

    1. На фронте при вызове этого эндпоинта фиксировать, передаются ли metrics_port или proto_port.
    Если передаются, то предлагать изменить конфиг (если да, вызов эндпоинта чтения конфиг-файла)

    2. Также использовать этот эндпоинт при создании "Контроля уникальности портов":
    Достаточно просто вносить поля с портами и vnode ID(node_proto_id)

    3. Подумать над тем, чтобы ставить user_visible = False автоматически. Чтобы активировать ноду,
    необходимо какой-то тест прогнать. Можно политику безопасности предложить, удобно для провайдеров
    """
    log_event(
        f"Обновление виртуальной ноды | node_proto_id: \033[35m{np_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
        request=request,
    )

    status_code, message = await db.nodes_protocols.update_node_protocol(
        metrics_command=body.metrics_command,
        np_id=np_id,
        config_path=body.config_path,
        title=body.title,
        metrics_port=body.metrics_port,
        proto_port=body.proto_port,
        sub_node_address=body.sub_node_address,
        user_visible=body.user_visible,
        constant_node_data_obj=body.constant_node_data_obj,
        reload_core_command=body.reload_core_command,
    )

    "Некорректный запрос обновления"
    if status_code == 400:
        log_event(
            f"Некорректный запрос обновления виртуальной ноды | node_proto_id: \033[31m{np_id}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m",
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=400, detail={'success': False, 'message': message})

    "Конфликт портов на сервере"
    if status_code == 409:
        log_event(
            f"Конфликт портов при обновлении | node_proto_id: \033[33m{np_id}\033[0m; proto_port: \033[35m{body.proto_port}\033[0m; metrics_port: \033[32m{body.metrics_port}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=409, detail={'success': False, 'message': message})

    "Нода не найдена"
    if status_code == 404:
        log_event(
            f"Виртуальная нода не найдена | node_proto_id: \033[31m{np_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': message})

    updated_fields = sorted(body.model_fields_set)
    log_event(
        f"Виртуальная нода обновлена | node_proto_id: \033[32m{np_id}\033[0m; updated_fields: \033[36m{updated_fields}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
        request=request,
    )
    return {'success': True, 'message': message}


@router.post(
    '/private/nodes/protocols/{np_id}/verify',
    summary="Диагностическая проверка виртуальной ноды (информационный блок)",
    response_model=VNodeVerifyResponse,
)
async def verify_vnode_api(
    np_id: int,
    db: PgSqlDep,
    aio_http: NodeExecAiohttpDep,
    request: Request,
    _: JWTCookieDep,
):
    """Прогоняет проверки ноды (БД, ping, чтение конфига, dry_run метрик) и возвращает диагностику без блокировки user_visible."""
    vnode = await db.nodes_protocols.get_node_protocol(np_id)
    if not vnode:
        log_event(
            f'Виртуальная нода не найдена для /verify | node_proto_id: \033[31m{np_id}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})

    all_ok, checks = await run_vnode_verification_checks(aio_http, dict(vnode))
    saved = await db.nodes_protocols.set_verification_status(np_id, all_ok)

    log_event(
        f'Диагностика виртуальной ноды завершена | node_proto_id: \033[32m{np_id}\033[0m; ok: \033[35m{all_ok}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
        request=request,
        level='INFO' if all_ok else 'WARNING',
    )
    return {
        'success': all_ok,
        'is_verified': bool(saved['is_verified']),
        'verified_at': saved['verified_at'],
        'user_visible': saved['user_visible'],
        'checks': checks,
    }


@router.delete('/private/nodes/protocols/{np_id}', summary="Удалить виртуальную ноду", response_model=MessageResponse)
async def delete_node_protocol_api(np_id: int, db: PgSqlDep, request: Request, _: JWTCookieDep):
    """
    Удаляет виртуальную ноду (инстанс VPN-протокола).

    Не удаляет шаблон протокола - только конкретный инстанс на сервере.
    """
    await db.nodes_protocols.delete_node_protocol(np_id)
    log_event(
        f"Удалён протокол с ноды | np_id: \033[31m{np_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
        request=request,
        level='WARNING',
    )
    return {'success': True, 'message': 'Виртуальная нода удалена'}
