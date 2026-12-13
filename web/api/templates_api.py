import asyncio
import base64
from urllib.parse import quote

import orjson
from aiohttp import ClientError, ClientSession, ClientTimeout
from fastapi import APIRouter, HTTPException
from pydantic import ValidationError
from starlette.requests import Request
from yarl import URL

from template_runner import BASE_ALLOWED_PACKAGES, TemplateClient, TemplateError
from web.config_dir.config import NodeExecAiohttpDep, env
from web.data.postgres import PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.response_schema import MessageResponse
from web.schemas.templates_schema import (
    AddTmpSchema,
    EditUserInjectorsSchema,
    GetTmpSchema,
    TemplateCreated,
    TemplateResponseSchema,
    TemplatesResponseSchema,
    UpdateTmpSchema,
    UserInjector,
)
from web.sub.schemas.subscription_schema import PreparedLocation
from web.sub.template_inputs import create_vpn_like_user, urlsafe_address
from web.utils.anything import NodeUris
from web.utils.logger_config import log_event

router = APIRouter(tags=['Proto Templates'], prefix='/private/templates')

_EXTRACTOR_PROBE_NODE_DEFAULTS = {
    'node_public_key': base64.b64encode(bytes(range(32))).decode('ascii'),
    'node_hash_salt': 'extractor-validation-salt',
    'node_psk_salt': 'extractor-validation-psk',
    'node_ipv4_subnet': '172.31.0.0/16',
    'node_ipv6_subnet': 'fd42:7265:696e::/64',
    'node_hop_start': 10000,
    'node_hop_end': 10002,
    'node_proto_port': 443,
    'node_sni': 'example.com',
    'node_method': '2022-blake3-aes-256-gcm',
    'node_ss_method': '2022-blake3-aes-256-gcm',
    'sub_link_fp': 'chrome',
    'sub_link_grpc_mode': 'multi',
}
_EXTRACTOR_PROBE_USERS = (
    ('00000000-0000-4000-8000-000000000001', '1'),
    ('00000000-0000-4000-8000-000000000002', '2'),
)
_COMMON_NODE_EXTRA_LIBS = frozenset(
    {'yaml', 'secrets', 'hashlib', 'uuid', 'base64', 'ipaddress', 'cryptography', 'time'}
)
_NODE_ONLY_PERMITTED_LIBS = frozenset({'grpc', 'xtlsapi', 'google'})
_NODE_RUNNER_ALLOWED_LIBS = BASE_ALLOWED_PACKAGES | _COMMON_NODE_EXTRA_LIBS | _NODE_ONLY_PERMITTED_LIBS
# Штатный список библиотек исполнителя подписок (см. web/sub/docker-compose.yml и web/sub/api/CLAUDE.md).
_DEFAULT_SUB_RUNNER_ALLOWED_LIBS = BASE_ALLOWED_PACKAGES | frozenset(
    {'base64', 'urllib', 'cryptography', 'hashlib', 'uuid', 'ipaddress', 'ast', 'random'}
)


def _decode_jsonb_mapping(raw: object) -> dict | None:
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = orjson.loads(raw)
        except orjson.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _as_dict(raw: object) -> dict:
    decoded = _decode_jsonb_mapping(raw)
    return decoded if decoded is not None else {}


def _build_extractor_probe_batch(template: dict) -> list[dict]:
    """Собирает синтетическую пробу экстрактора для шаблона без зарегистрированных нод."""
    required_tpl = _as_dict(template.get('required_user_data_obj'))
    constant_user = _as_dict(template.get('constant_user_data_obj'))
    batch: list[dict] = []
    for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
        resolved = {
            key: (user_uuid if val == '{USER_UUID}' else user_sub_id if val == '{USER_SUB_ID}' else val)
            for key, val in required_tpl.items()
        }
        # Синтетические значения только как самый нижний слой: не перекрывают константы шаблона.
        row = {
            **_EXTRACTOR_PROBE_NODE_DEFAULTS,
            **resolved,
            **constant_user,
            'user_uuid': user_uuid,
            'user_sub_id': user_sub_id,
        }
        batch.append(row)
    return batch


def _group_locations_by_plan(
    locations: list[dict],
    peer_locations: list[dict] | None = None,
) -> list[list[dict]]:
    """
    Формирует проверочные пачки по тем же фильтрам и ключу группировки, что у рабочего sub:
    видимые локации активных нод объединяются по sub_plan_id (включая локации других шаблонов
    с одинаковыми исходником и библиотеками); скрытые, неактивные и непривязанные локации идут по одной.
    """
    by_plan: dict[int, list[dict]] = {}
    standalone: list[list[dict]] = []
    for location in locations:
        plan_id = location.get('sub_plan_id')
        is_visible_active = bool(location.get('user_visible', True)) and bool(location.get('node_is_active', True))
        if plan_id is not None and is_visible_active:
            by_plan.setdefault(plan_id, []).append(location)
        else:
            standalone.append([location])
    for peer in peer_locations or ():
        plan_id = peer.get('sub_plan_id')
        if plan_id in by_plan:
            by_plan[plan_id].append(peer)
    unique_groups: list[list[dict]] = []
    seen_keys: set[tuple[int, ...]] = set()
    for group in (*by_plan.values(), *standalone):
        ordered = sorted(group, key=lambda item: item['id'])
        key = tuple(item['id'] for item in ordered)
        if key not in seen_keys:
            seen_keys.add(key)
            unique_groups.append(ordered)
    return unique_groups


def _declared_libraries(libs: list[str] | str | None) -> set[str]:
    items = libs if isinstance(libs, list) else (libs or '').split(',')
    return {name.strip().partition('.')[0] for name in items if name.strip()}


def _deduplicate_constant_sets(constant_sets: list[dict]) -> list[dict]:
    unique: list[dict] = []
    seen: set[bytes] = set()
    for item in constant_sets:
        normalized = _as_dict(item)
        digest = orjson.dumps(normalized, option=orjson.OPT_SORT_KEYS)
        if digest not in seen:
            seen.add(digest)
            unique.append(normalized)
    return unique


async def _fetch_runner_allowed_packages(runner: TemplateClient, *, unavailable_message: str) -> frozenset[str]:
    try:
        return frozenset(await runner.allowed_packages(deadline_seconds=env.template_runner_deadline_seconds))
    except TemplateError as error:
        raise HTTPException(
            status_code=503,
            detail={'success': False, 'message': f'{unavailable_message} ({error.code})'},
        ) from None


async def _fetch_node_library_policy(aio_http: ClientSession, private_ip: str | None, api_port: int | None) -> set[str]:
    try:
        if not private_ip or api_port is None:
            raise ValueError
        url = URL.build(scheme='http', host=private_ip, port=api_port, path=NodeUris.template_library_policy)
        async with aio_http.get(
            url, timeout=ClientTimeout(total=env.template_runner_deadline_seconds), allow_redirects=False
        ) as response:
            if response.status != 200:
                raise ValueError
            policy = await response.json()
        packages = policy.get('allowed_packages') if isinstance(policy, dict) else None
        if not isinstance(packages, list) or not all(isinstance(package, str) for package in packages):
            raise ValueError
        return set(packages)
    except (ClientError, TimeoutError, ValueError):
        raise HTTPException(
            status_code=503,
            detail={'success': False, 'message': 'Не удалось получить политику библиотек исполнителя ноды'},
        ) from None


async def _validate_user_injectors(
    request: Request,
    tmp_id: int,
    template: dict,
    injectors: list[UserInjector],
    *,
    explicit_node_constants: dict | None = None,
    registered_node_constants: list[dict] | None = None,
    node_allowed_libs: frozenset[str] = _NODE_RUNNER_ALLOWED_LIBS,
) -> None:
    if not injectors:
        return
    runner = getattr(request.app.state, 'template_runner', None)
    if runner is None:
        raise HTTPException(
            status_code=503,
            detail={'success': False, 'message': 'Исполнитель шаблонов недоступен'},
        )
    raw_real_sets: list[dict] = []
    if explicit_node_constants is not None:
        raw_real_sets.append(explicit_node_constants)
    if registered_node_constants:
        raw_real_sets.extend(registered_node_constants)
    real_constant_sets = _deduplicate_constant_sets(raw_real_sets)
    strict_keys = bool(real_constant_sets)
    if real_constant_sets:
        # Для реальных нод и явно переданных констант собираем вход по правилам ARQ (bulk_action_users_by_node):
        # required_user_data_obj проверяется строго (SQL NULL не подменяется), константы при NULL -> {}.
        required_tpl = _decode_jsonb_mapping(template.get('required_user_data_obj'))
        constant_user = _decode_jsonb_mapping(template.get('constant_user_data_obj')) or {}
        probe_batches = []
        for node_constants in real_constant_sets:
            batch = []
            for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
                ok, user_obj = create_vpn_like_user(
                    user_uuid,
                    user_sub_id,
                    required_tpl,
                    constant_user,
                    node_constants,
                )
                if not ok:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            'success': False,
                            'message': (
                                'Не удалось собрать суперобъект пользователя для проверки экстракторов '
                                '(required_user_data_obj не задан или некорректен)'
                            ),
                        },
                    )
                batch.append(user_obj)
            probe_batches.append(batch)
    else:
        probe_batches = [_build_extractor_probe_batch(template)]
    admin_allowed_libs = await _fetch_runner_allowed_packages(
        runner, unavailable_message='Исполнитель шаблонов недоступен'
    )
    for index, injector in enumerate(injectors):
        declared = _declared_libraries(injector.libs)
        if not declared <= node_allowed_libs:
            log_event(
                f'Экстрактор запросил недопустимую политикой ноды библиотеку | tmp_id: \033[35m{tmp_id}\033[0m; '
                f'index: \033[33m{index}\033[0m; code: \033[31mdependency_denied\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(
                status_code=422,
                detail={
                    'success': False,
                    'message': f'Инжектор #{index} не прошёл проверку пакетного контракта transform(users): dependency_denied',
                },
            )
        uses_node_only_lib = not declared <= admin_allowed_libs
        empty_batch_checked = False
        try:
            # Статическая проверка выполняется всегда, чтобы правила сохранения совпадали с сидом и нодой.
            await runner.run(
                injector.extractor_script,
                'transform',
                [],
                libraries=None,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate='static',
            )
            if not uses_node_only_lib:
                # Проверяем пустую пачку [] (например, при удалении последнего пользователя с ноды).
                await runner.run(
                    injector.extractor_script,
                    'transform',
                    [[]],
                    libraries=injector.libs,
                    deadline_seconds=env.template_runner_deadline_seconds,
                    batch=True,
                )
                empty_batch_checked = True
                for probe_batch in probe_batches:
                    # Проверяем и одноэлементную пачку (когда в буфере ноды один пользователь), и полную пачку.
                    for sample_batch in (probe_batch[:1], probe_batch):
                        await runner.run(
                            injector.extractor_script,
                            'transform',
                            [sample_batch],
                            libraries=injector.libs,
                            deadline_seconds=env.template_runner_deadline_seconds,
                            batch=True,
                        )
        except TemplateError as error:
            if error.code == 'missing_input_key' and not strict_keys and empty_batch_checked:
                # Допускается только на непустой синтетической пробе при отсутствии реальных нод и test_constant_node_data_obj.
                continue
            if error.code in {'unavailable', 'overloaded'}:
                raise HTTPException(
                    status_code=503,
                    detail={'success': False, 'message': f'Исполнитель шаблонов недоступен ({error.code})'},
                ) from None
            detail = f' ({error.detail})' if error.detail else ''
            log_event(
                f'Экстрактор не прошёл проверку пакетного контракта | tmp_id: \033[35m{tmp_id}\033[0m; '
                f'index: \033[33m{index}\033[0m; code: \033[31m{error.code}\033[0m{detail}',
                request=request,
                level='WARNING',
            )
            raise HTTPException(
                status_code=422,
                detail={
                    'success': False,
                    'message': f'Инжектор #{index} не прошёл проверку пакетного контракта transform(users): {error.code}{detail}',
                },
            ) from None


async def _validate_sub_prepare_script(
    request: Request,
    tmp_id: int,
    template: dict,
    script: str,
    libs: list[str] | str | None,
    *,
    locations: list[dict],
    peer_locations: list[dict] | None = None,
    test_config_link: str | None = None,
    test_constant_node_data_obj: dict | None = None,
) -> None:
    runner = getattr(request.app.state, 'template_runner', None)
    if runner is None:
        raise HTTPException(
            status_code=503,
            detail={'success': False, 'message': 'Исполнитель шаблонов недоступен'},
        )
    sub_runner: TemplateClient | None = None
    try:
        if env.sub_template_runner_socket:
            sub_runner = TemplateClient(env.sub_template_runner_socket)
            sub_allowed_libs = await _fetch_runner_allowed_packages(
                sub_runner, unavailable_message='Исполнитель подписок недоступен'
            )
            exec_runner = sub_runner
            exec_allowed_libs = sub_allowed_libs
        else:
            exec_allowed_libs = await _fetch_runner_allowed_packages(
                runner, unavailable_message='Исполнитель шаблонов недоступен'
            )
            if env.sub_template_allowed_libs is not None:
                sub_allowed_libs = BASE_ALLOWED_PACKAGES | frozenset(_declared_libraries(env.sub_template_allowed_libs))
            else:
                sub_allowed_libs = _DEFAULT_SUB_RUNNER_ALLOWED_LIBS
            exec_runner = runner

        declared = _declared_libraries(libs)
        if not declared <= sub_allowed_libs:
            log_event(
                f'Скрипт подписки запросил недопустимую политикой sub библиотеку | tmp_id: \033[35m{tmp_id}\033[0m; '
                f'code: \033[31mdependency_denied\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(
                status_code=422,
                detail={
                    'success': False,
                    'message': 'Скрипт подготовки подписки не прошёл проверку пакетного контракта prepare_sub(rows): dependency_denied',
                },
            )
        if not declared <= exec_allowed_libs:
            log_event(
                f'Невозможно проверить скрипт подписки: зависимости политики sub отсутствуют у исполнителя админки | '
                f'tmp_id: \033[35m{tmp_id}\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(
                status_code=503,
                detail={
                    'success': False,
                    'message': (
                        'Невозможно проверить скрипт подготовки подписки: зависимости разрешены политикой sub, '
                        'но отсутствуют у исполнителя админки; задайте SUB_TEMPLATE_RUNNER_SOCKET или разрешите '
                        'пакеты исполнителю админки'
                    ),
                },
            )
        normalized_libs = ','.join(libs) if isinstance(libs, list) else libs
        try:
            # Статическая и инициализационная проверки выполняются всегда, включая новые шаблоны без локаций.
            await exec_runner.run(
                script,
                'prepare_sub',
                [],
                libraries=None,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate='static',
            )
            await exec_runner.run(
                script,
                'prepare_sub',
                [],
                libraries=normalized_libs,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate=True,
            )
            if locations:
                # Сохраняем SQL NULL как None и формируем пачки по правилам рабочего sub (видимость + ключ группировки).
                own_required_tpl = _decode_jsonb_mapping(template.get('required_user_data_obj'))
                own_constant_user = _decode_jsonb_mapping(template.get('constant_user_data_obj'))
                for group in _group_locations_by_plan(locations, peer_locations):
                    probe_batches = []
                    for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
                        rows = []
                        for location in group:
                            is_peer = location.get('tmp_id') not in (None, tmp_id)
                            req_tpl = (
                                _decode_jsonb_mapping(location.get('required_user_data_obj'))
                                if is_peer
                                else own_required_tpl
                            )
                            const_user = (
                                _decode_jsonb_mapping(location.get('constant_user_data_obj'))
                                if is_peer
                                else own_constant_user
                            )
                            ok, user_obj = create_vpn_like_user(
                                user_uuid,
                                user_sub_id,
                                req_tpl,
                                const_user,
                                _decode_jsonb_mapping(location['constant_node_data_obj']),
                            )
                            if not ok:
                                if is_peer:
                                    # Как в sub_api.py: битый суперобъект соседней локации пропускается до вызова скрипта.
                                    continue
                                raise TemplateError('invalid_value')
                            rows.append(
                                (
                                    location,
                                    {
                                        'user_obj': user_obj,
                                        'config_link': location['config_link'],
                                        'n_address': urlsafe_address(location['node_address']),
                                        'n_title': quote(location['title']),
                                    },
                                )
                            )
                        probe_batches.append(rows)
                    own_confirmed = {loc['id']: False for loc in group if loc.get('tmp_id') in (None, tmp_id)}
                    for paired_rows in probe_batches:
                        batch_locs = [loc for loc, _ in paired_rows]
                        batch_inputs = [payload for _, payload in paired_rows]
                        results = await exec_runner.run(
                            script,
                            'prepare_sub',
                            [batch_inputs],
                            libraries=normalized_libs,
                            deadline_seconds=env.template_runner_deadline_seconds,
                            batch=True,
                        )
                        for index, item in enumerate(results):
                            if item is not None:
                                try:
                                    PreparedLocation.model_validate(item)
                                except ValidationError:
                                    raise TemplateError('invalid_batch_result', detail=f'элемент #{index}') from None
                                loc_id = batch_locs[index]['id']
                                if loc_id in own_confirmed:
                                    own_confirmed[loc_id] = True
                    # None по контракту отмечает ошибку локации: локация без валидного результата
                    # во всех пробах своего тарифа пропадёт из подписок после сохранения.
                    failed_locations = [str(loc_id) for loc_id, confirmed in own_confirmed.items() if not confirmed]
                    if failed_locations:
                        raise TemplateError(
                            'invalid_batch_result',
                            detail=f'локации #{", #".join(failed_locations)} вернули None во всех пробах',
                        )
            if test_config_link is not None:
                # Явная проба собирает user_obj строго по правилам sub без фиктивных констант.
                required_tpl = _decode_jsonb_mapping(template.get('required_user_data_obj'))
                constant_user = _decode_jsonb_mapping(template.get('constant_user_data_obj'))
                node_constants = test_constant_node_data_obj if test_constant_node_data_obj is not None else {}
                any_confirmed = False
                for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
                    ok, user_obj = create_vpn_like_user(
                        user_uuid,
                        user_sub_id,
                        required_tpl,
                        constant_user,
                        node_constants,
                    )
                    if not ok:
                        raise TemplateError('invalid_value')
                    # В рабочем sub один вызов получает локации одного подписчика, а не смешанных пользователей.
                    probe_row = {
                        'user_obj': user_obj,
                        'config_link': test_config_link,
                        'n_address': 'vpn.example.test',
                        'n_title': 'Test',
                    }
                    results = await exec_runner.run(
                        script,
                        'prepare_sub',
                        [[probe_row]],
                        libraries=normalized_libs,
                        deadline_seconds=env.template_runner_deadline_seconds,
                        batch=True,
                    )
                    item = results[0]
                    if item is not None:
                        try:
                            PreparedLocation.model_validate(item)
                        except ValidationError:
                            raise TemplateError('invalid_batch_result', detail='элемент #0') from None
                        any_confirmed = True
                if not any_confirmed:
                    raise TemplateError(
                        'invalid_batch_result',
                        detail='тестовая заготовка вернула None во всех пробах',
                    )
        except TemplateError as error:
            if error.code in {'unavailable', 'overloaded'}:
                raise HTTPException(
                    status_code=503,
                    detail={'success': False, 'message': f'Исполнитель шаблонов недоступен ({error.code})'},
                ) from None
            detail = f' ({error.detail})' if error.detail else ''
            log_event(
                f'Скрипт подготовки подписки не прошёл проверку пакетного контракта | tmp_id: \033[35m{tmp_id}\033[0m; '
                f'code: \033[31m{error.code}\033[0m{detail}',
                request=request,
                level='WARNING',
            )
            raise HTTPException(
                status_code=422,
                detail={
                    'success': False,
                    'message': f'Скрипт подготовки подписки не прошёл проверку пакетного контракта prepare_sub(rows): {error.code}{detail}',
                },
            ) from None
    finally:
        if sub_runner is not None:
            await sub_runner.aclose()


@router.get('/all', response_model=TemplatesResponseSchema)
async def get_all_templates(params: GetTmpSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    templates = await db.proto_templates.get_all(params.last_id, params.sort_by, params.limit)
    log_event(
        f'Отдали список шаблонов | tmp_len: \033[32m{len(templates)}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'templates': templates}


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
        f'Создание шаблона | title: \033[35m{body.title}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    status_code, message, template_id = await db.proto_templates.create(body.title)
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


def _require_editable_template(data):
    if not data:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Шаблон не найден'})
    if data['template']['status'] == 1:
        raise HTTPException(
            status_code=403, detail={'success': False, 'message': 'Системный шаблон защищён от изменений'}
        )


@router.put('/{tmp_id}', response_model=MessageResponse)
async def update_template(tmp_id: int, body: UpdateTmpSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    log_event(
        f'Обновление шаблона | tmp_id: \033[35m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    proposed_libs = body.sub_required_libs
    if isinstance(proposed_libs, list):
        proposed_libs = ','.join(proposed_libs)
    async with db.conn.transaction():
        template_data = await db.proto_templates.get_by_id(tmp_id, for_update=True)
        _require_editable_template(template_data)
        has_prepare_script_update = body.sub_prepare_script != 0
        has_sub_libs_update = proposed_libs != 0
        # Изменение шаблона суперобъекта меняет вход действующего prepare_sub, поэтому тоже требует проверки.
        has_user_data_update = body.required_user_data_obj is not None or body.constant_user_data_obj is not None
        has_probe_input = body.test_config_link is not None or body.test_constant_node_data_obj is not None
        if has_prepare_script_update or has_sub_libs_update or has_user_data_update or has_probe_input:
            effective_template = dict(template_data['template'])
            if body.required_user_data_obj is not None:
                effective_template['required_user_data_obj'] = body.required_user_data_obj
            if body.constant_user_data_obj is not None:
                effective_template['constant_user_data_obj'] = body.constant_user_data_obj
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
                    request,
                    tmp_id,
                    effective_template,
                    effective_script,
                    effective_libs,
                    locations=locations,
                    peer_locations=peer_locations,
                    test_config_link=body.test_config_link,
                    test_constant_node_data_obj=body.test_constant_node_data_obj,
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
        )
    "Шаблон не найден"
    if status_code == 404:
        log_event(
            f'Шаблон не найден | tmp_id: \033[31m{tmp_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': message})

    changed_fields = sorted(body.model_fields_set - {'test_config_link', 'test_constant_node_data_obj'})
    log_event(
        f'Шаблон обновлён | tmp_id: \033[32m{tmp_id}\033[0m; '
        f'fields: \033[37m{", ".join(changed_fields) or "-"}\033[0m; '
        f'admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': message}


@router.put('/{tmp_id}/user_injectors', response_model=MessageResponse)
async def update_user_injectors(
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
    # Статический список штатных пакетов нод применяется только к шаблону без зарегистрированных нод.
    # Если ноды есть, каждая небазовая зависимость сверяется с пересечением их активных политик.
    node_allowed_libs = _NODE_RUNNER_ALLOWED_LIBS
    if any(_declared_libraries(injector.libs) - BASE_ALLOWED_PACKAGES for injector in body.user_injectors):
        runner_nodes = await db.proto_templates.get_registered_runner_nodes(tmp_id)
        if runner_nodes:
            policies = await asyncio.gather(
                *(_fetch_node_library_policy(aio_http, node['private_ip'], node['api_port']) for node in runner_nodes)
            )
            node_allowed_libs = BASE_ALLOWED_PACKAGES | frozenset(set.intersection(*policies))
    await _validate_user_injectors(
        request,
        tmp_id,
        dict(template_data['template']),
        body.user_injectors,
        explicit_node_constants=body.test_constant_node_data_obj,
        registered_node_constants=registered_node_constants,
        node_allowed_libs=node_allowed_libs,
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
