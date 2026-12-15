from urllib.parse import quote

import orjson
from aiohttp import ClientError, ClientSession, ClientTimeout
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request
from yarl import URL

from template_runner import BASE_ALLOWED_PACKAGES, TemplateClient, TemplateError
from web.api.templates.anything import (
    _DEFAULT_SUB_RUNNER_ALLOWED_LIBS,
    _EXTRACTOR_PROBE_NODE_DEFAULTS,
    _EXTRACTOR_PROBE_USERS,
    _NODE_RUNNER_ALLOWED_LIBS,
    TemplateStatuses,
)
from web.config_dir.config import env
from web.schemas.templates_schema import UserInjector
from web.sub.schemas.subscription_schema import PreparedLocation
from web.sub.template_inputs import create_vpn_like_user, urlsafe_address
from web.utils.anything import NodeUris
from web.utils.logger_config import log_event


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
    runner: TemplateClient,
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
    runner: TemplateClient,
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


def _require_editable_template(data):
    if not data:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Шаблон не найден'})
    # Плохой тон: if data['template']['status'] == 1:
    if data['template']['status'] == TemplateStatuses.system:
        raise HTTPException(
            status_code=403, detail={'success': False, 'message': 'Системный шаблон защищён от изменений'}
        )
