import asyncio

from fastapi import APIRouter, HTTPException
from starlette.requests import Request

from template_runner import load_library_policy
from web.api.templates.handlers import (
    _collect_runtime_placeholder_warnings,
    _declared_libraries,
    _fetch_node_library_policy,
    _require_editable_template,
    _validate_sub_prepare_script,
    _validate_user_injectors,
)
from web.config_dir.config import NodeExecAiohttpDep, TemplateClientDep
from web.data.postgres import PgPoolDep, PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.response_schema import MessageResponse
from web.schemas.templates_schema import (
    AddTmpSchema,
    EditUserInjectorsSchema,
    GetTmpSchema,
    TemplateCreated,
    TemplateResponseSchema,
    TemplatesResponseSchema,
    TemplateUpdated,
    UpdateTmpSchema,
)
from web.utils.logger_config import log_event

router = APIRouter(tags=['Proto Templates'], prefix='/private/templates')


@router.get('/all', response_model=TemplatesResponseSchema)
async def get_all_templates(params: GetTmpSchema, request: Request, db: PgSqlDep, pool: PgPoolDep, _: JWTCookieDep):
    templates, total, counts_by_core = await db.proto_templates.get_all(
        pool,
        params.last_id,
        params.sort_by,
        params.limit,
        search=params.search,
        core_id=params.core_id,
        status=params.status,
        is_accepted=params.is_accepted,
    )
    log_event(
        f'Отдали список шаблонов | tmp_len: \033[32m{len(templates)}\033[0m; total: \033[36m{total}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'templates': templates, 'total': total, 'counts_by_core': counts_by_core}


@router.get('/{tmp_id}', response_model=TemplateResponseSchema)
async def get_tmp_by_id(tmp_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Получить шаблон по ID с привязанными spec параметрами"""
    result = await db.proto_templates.get_by_id(tmp_id)
    if not result:
        log_event(
            f'Шаблон не найден | tmp_id: \033[31m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail='Шаблон не найден')
    log_event(
        f'Отдали шаблон | tmp_id: \033[32m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, **result}


@router.post('/create', response_model=TemplateCreated)
async def add_template(body: AddTmpSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Создать новый шаблон конфиг-ссылки"""
    log_event(
        f'Создание шаблона | title: \033[35m{body.title}\033[0m; core_id: \033[36m{body.core_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    status_code, message, template_id = await db.proto_templates.create(body.title, body.core_id)
    if status_code == 404:
        log_event(
            f'VPN-ядро не найдено при создании шаблона | core_id: \033[33m{body.core_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': message})
    "Шаблон с таким именем уже существует"
    if status_code == 409:
        log_event(
            f'Конфликт при создании шаблона | title: \033[33m{body.title}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=409, detail={'success': False, 'message': message})
    log_event(
        f'Шаблон создан | tmp_id: \033[32m{template_id}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': message, 'template_id': template_id}


@router.put('/{tmp_id}', response_model=TemplateUpdated)
async def update_template(
    runner: TemplateClientDep, tmp_id: int, body: UpdateTmpSchema, request: Request, db: PgSqlDep, _: JWTCookieDep
):
    log_event(
        f'Обновление шаблона | tmp_id: \033[35m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    proposed_libs = body.sub_required_libs
    if isinstance(proposed_libs, list):
        proposed_libs = ','.join(proposed_libs)
    proposed_probe_data = body.probe_data.model_dump(exclude_none=True) if body.probe_data is not None else None
    async with db.conn.transaction():
        template_data = await db.proto_templates.get_by_id(tmp_id, for_update=True)
        _require_editable_template(template_data)
        has_prepare_script_update = body.sub_prepare_script != 0
        has_sub_libs_update = proposed_libs != 0
        # Изменение шаблона суперобъекта меняет вход действующего prepare_sub, поэтому тоже требует проверки.
        has_user_data_update = body.required_user_data_obj is not None or body.constant_user_data_obj is not None
        has_probe_data_update = proposed_probe_data is not None
        has_probe_input = (
            body.test_config_link is not None
            or body.test_constant_node_data_obj is not None
            or has_probe_data_update
            or body.run_probe is True
        )
        if has_prepare_script_update or has_sub_libs_update or has_user_data_update or has_probe_input:
            effective_template = dict(template_data['template'])
            if body.required_user_data_obj is not None:
                effective_template['required_user_data_obj'] = body.required_user_data_obj
            if body.constant_user_data_obj is not None:
                effective_template['constant_user_data_obj'] = body.constant_user_data_obj
            if proposed_probe_data is not None:
                effective_template['probe_data'] = proposed_probe_data
            effective_script = (
                body.sub_prepare_script if has_prepare_script_update else effective_template.get('sub_prepare_script')
            )
            if isinstance(effective_script, str):
                raw_libs = proposed_libs if has_sub_libs_update else effective_template.get('sub_required_libs')
                effective_libs: list[str] | str | None = raw_libs if isinstance(raw_libs, (str, list)) else None
                locations = [
                    dict(location)
                    for location in await db.proto_templates.get_registered_subscription_locations(tmp_id)
                ]
                visible_plan_ids = sorted(
                    {
                        loc['sub_plan_id']
                        for loc in locations
                        if loc.get('sub_plan_id') is not None and loc.get('user_visible') and loc.get('node_is_active')
                    }
                )
                normalized_effective_libs = (
                    ','.join(effective_libs) if isinstance(effective_libs, list) else effective_libs
                )
                peer_locations = [
                    dict(peer)
                    for peer in await db.proto_templates.get_peer_plan_locations(
                        tmp_id, visible_plan_ids, effective_script, normalized_effective_libs
                    )
                ]
                await _validate_sub_prepare_script(
                    runner,
                    request,
                    tmp_id,
                    effective_template,
                    effective_script,
                    effective_libs,
                    locations=locations,
                    peer_locations=peer_locations,
                    test_config_link=body.test_config_link,
                    test_constant_node_data_obj=body.test_constant_node_data_obj,
                    run_probe=body.run_probe,
                )

        status_code, message = await db.proto_templates.update(
            tmp_id=tmp_id,
            title=body.title,
            url_tmp=body.url_tmp,
            required_user_data_obj=body.required_user_data_obj,
            constant_user_data_obj=body.constant_user_data_obj,
            proto_python_lib=body.proto_python_lib,
            sub_prepare_script=body.sub_prepare_script,
            sub_required_libs=proposed_libs,
            api_bulk_delete_user_script=body.api_bulk_delete_user_script,
            api_bulk_add_user_script=body.api_bulk_add_user_script,
            metrics_parser_code=body.metrics_parser_code,
            metrics_command=body.metrics_command,
            bulk_delete_script_custom_params=body.bulk_delete_script_custom_params,
            bulk_add_script_custom_params=body.bulk_add_script_custom_params,
            api_metrics_script=body.api_metrics_script,
            json2config_script=body.json2config_script,
            config2json_script=body.config2json_script,
            conf_converter_libs=body.conf_converter_libs,
            cli_cmds=[cmd.model_dump() for cmd in body.cli_cmds] if body.cli_cmds is not None else None,
            description=body.description,
            is_accepted=body.is_accepted,
            probe_data=proposed_probe_data,
            core_id=body.core_id,
        )
    "Шаблон не найден"
    if status_code == 404:
        log_event(
            f'Шаблон или ядро не найдены | tmp_id: \033[31m{tmp_id}\033[0m; message: \033[33m{message}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': message})

    effective_after = dict(template_data['template'])
    if body.url_tmp is not None:
        effective_after['url_tmp'] = body.url_tmp
    if body.required_user_data_obj is not None:
        effective_after['required_user_data_obj'] = body.required_user_data_obj
    if body.constant_user_data_obj is not None:
        effective_after['constant_user_data_obj'] = body.constant_user_data_obj
    if body.sub_prepare_script != 0:
        effective_after['sub_prepare_script'] = body.sub_prepare_script
    warnings = _collect_runtime_placeholder_warnings(
        effective_after.get('url_tmp'),
        effective_after.get('required_user_data_obj'),
        effective_after.get('constant_user_data_obj'),
        effective_after.get('sub_prepare_script'),
    )

    changed_fields = sorted(body.model_fields_set - {'test_config_link', 'test_constant_node_data_obj', 'run_probe'})
    log_event(
        f'Шаблон обновлён | tmp_id: \033[32m{tmp_id}\033[0m; fields: \033[37m{", ".join(changed_fields) or "-"}\033[0m; warnings: \033[33m{len(warnings)}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': message, 'warnings': warnings}


@router.put('/{tmp_id}/user_injectors', response_model=MessageResponse)
async def update_user_injectors(
    runner: TemplateClientDep,
    tmp_id: int,
    body: EditUserInjectorsSchema,
    db: PgSqlDep,
    request: Request,
    _: JWTCookieDep,
    aio_http: NodeExecAiohttpDep,
):
    log_event(
        f'Изменение инжекторов шаблона | state_injectors_len: \033[33m{len(body.user_injectors)}\033[0m; tmp_id: \033[35m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    template_data = await db.proto_templates.get_by_id(tmp_id)
    if not template_data:
        log_event(
            f'Не удалось обновить инжекторы шаблона. Не существует! | state_injectors_len: \033[35m{len(body.user_injectors)}\033[0m; tmp_id: \033[34m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m'
        )
        raise HTTPException(
            status_code=404, detail={'success': False, 'message': "Шаблон с таким tmp_id не существует"}
        )

    _require_editable_template(template_data)
    registered_node_constants = (
        await db.proto_templates.get_registered_node_constants(tmp_id) if body.user_injectors else []
    )
    # Политика из YAML применяется только к шаблону без зарегистрированных нод.
    # Если ноды есть, каждая небазовая зависимость сверяется с пересечением их активных политик.
    policy = load_library_policy()
    node_allowed_libs = policy.role_allowed('node')
    if any(_declared_libraries(injector.libs) - policy.base for injector in body.user_injectors):
        runner_nodes = await db.proto_templates.get_registered_runner_nodes(tmp_id)
        if runner_nodes:
            policies = await asyncio.gather(
                *(_fetch_node_library_policy(aio_http, node['private_ip'], node['api_port']) for node in runner_nodes)
            )
            node_allowed_libs = policy.base | frozenset(set.intersection(*policies))
    await _validate_user_injectors(
        runner,
        request,
        tmp_id,
        dict(template_data['template']),
        body.user_injectors,
        explicit_node_constants=body.test_constant_node_data_obj,
        registered_node_constants=registered_node_constants,
        node_allowed_libs=node_allowed_libs,
        run_probe=body.run_probe,
    )

    async with db.conn.transaction():
        _require_editable_template(await db.proto_templates.get_by_id(tmp_id, for_update=True))
        res = await db.proto_templates.edit_user_injectors(tmp_id, body.user_injectors)
    if not res:
        log_event(
            f'Не удалось обновить инжекторы шаблона. Не существует! | state_injectors_len: \033[35m{len(body.user_injectors)}\033[0m; tmp_id: \033[34m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m'
        )
        raise HTTPException(
            status_code=404, detail={'success': False, 'message': "Шаблон с таким tmp_id не существует"}
        )

    log_event(
        f'Обновили инжекторы шаблона! | state_injectors_len: \033[33m{len(body.user_injectors)}\033[0m; tmp_id: \033[36m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': 'Инжекторы обновлены'}


@router.delete('/{tmp_id}', response_model=MessageResponse)
async def delete_template(tmp_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Удалить шаблон конфиг-ссылки"""
    log_event(
        f'Удаление шаблона | tmp_id: \033[35m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    async with db.conn.transaction():
        _require_editable_template(await db.proto_templates.get_by_id(tmp_id, for_update=True))
        status_code, message = await db.proto_templates.delete(tmp_id)
    "Этого шаблона не существует"
    if status_code == 404:
        log_event(
            f'Шаблон не найден | tmp_id: \033[31m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': message})

    "Этот шаблон используется какими-то из протоколов"
    if status_code == 409:
        log_event(
            f'Невозможно удалить шаблон (используется) | tmp_id: \033[33m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=409, detail={'success': False, 'message': message})

    log_event(
        f'Шаблон удалён | tmp_id: \033[32m{tmp_id}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
        level='WARNING',
    )
    return {'success': True, 'message': message}
