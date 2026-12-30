import ast
import re
from urllib.parse import quote

import orjson
from aiohttp import ClientError, ClientSession, ClientTimeout
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.requests import Request
from yarl import URL

from template_runner import (
    TemplateClient,
    TemplateError,
    create_vpn_like_user,
    load_library_policy,
)
from web.config_dir.config import env
from web.schemas.templates_schema import UserInjector
from web.sub.schemas.subscription_schema import PreparedLocation
from web.sub.template_inputs import urlsafe_address
from web.utils.anything import _BUILTIN_RUNTIME_TOKENS, _EXTRACTOR_PROBE_USERS, NodeUris, TemplateStatuses
from web.utils.logger_config import log_event


def _extract_probe_data(template: dict) -> tuple[dict | None, str | None]:
    """Извлекает (constant_node_data_obj, config_link) из proto_templates.probe_data."""
    raw = template['probe_data']
    node_constants = raw.get('constant_node_data_obj')
    config_link = raw.get('config_link')
    return (
        node_constants if isinstance(node_constants, dict) else None,
        config_link if isinstance(config_link, str) else None,
    )


async def _run_single_link_prepare_probe(
    exec_runner: TemplateClient,
    script: str,
    normalized_libs: str | None,
    template: dict,
    config_link: str,
    node_constants: dict,
) -> None:
    """Прогоняет prepare_sub по одной тестовой заготовке (test_config_link или probe_data)."""
    required_tpl = template['required_user_data_obj']
    constant_user = template['constant_user_data_obj']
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
            'config_link': config_link,
            'n_address': 'vpn.example.test',
            'n_title': 'Test',
            'n_flag': '🌐',
            'n_country_code': None,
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
        digest = orjson.dumps(item, option=orjson.OPT_SORT_KEYS)
        if digest not in seen:
            seen.add(digest)
            unique.append(item)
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
    node_allowed_libs: frozenset[str] | None = None,
    run_probe: bool | None = None,
) -> None:
    if not injectors:
        return
    effective_node_allowed_libs = (
        node_allowed_libs if node_allowed_libs is not None else load_library_policy().role_allowed('node')
    )
    probe_node_constants, _ = _extract_probe_data(template)
    # Приоритет источников: зарегистрированные ноды -> явные test_constant_node_data_obj -> probe_data.
    raw_constant_sets: list[dict] = []
    if registered_node_constants:
        raw_constant_sets.extend(registered_node_constants)
    if explicit_node_constants is not None:
        raw_constant_sets.append(explicit_node_constants)
    if not raw_constant_sets and probe_node_constants is not None:
        raw_constant_sets.append(probe_node_constants)
    constant_sets = _deduplicate_constant_sets(raw_constant_sets)

    admin_allowed_libs = await _fetch_runner_allowed_packages(
        runner, unavailable_message='Исполнитель шаблонов недоступен'
    )

    # Статическая проверка и политика библиотек выполняются всегда (даже при run_probe=False).
    for index, injector in enumerate(injectors):
        declared = _declared_libraries(injector.libs)
        if not declared <= effective_node_allowed_libs:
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
        try:
            await runner.run(
                injector.extractor_script,
                'transform',
                [],
                libraries=None,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate='static',
            )
        except TemplateError as error:
            if error.code in {'unavailable', 'overloaded'}:
                raise HTTPException(
                    status_code=503,
                    detail={'success': False, 'message': f'Исполнитель шаблонов недоступен ({error.code})'},
                ) from None
            detail = f' ({error.detail})' if error.detail else ''
            log_event(
                f'Экстрактор не прошёл статическую проверку пакетного контракта | tmp_id: \033[35m{tmp_id}\033[0m; '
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

    if run_probe is False:
        return

    if run_probe is True and not constant_sets:
        log_event(
            f'Динамическая проверка экстракторов невозможна: нет данных пробинга | tmp_id: \033[35m{tmp_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=422,
            detail={
                'success': False,
                'message': (
                    'Динамическая проверка экстракторов невозможна: задайте probe_data, '
                    'test_constant_node_data_obj или зарегистрируйте виртуальную ноду'
                ),
            },
        )

    probe_batches: list[list[dict]] = []
    if constant_sets:
        required_tpl = template['required_user_data_obj']
        constant_user = template['constant_user_data_obj']
        for node_constants in constant_sets:
            batch: list[dict] = []
            for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
                ok, user_obj = create_vpn_like_user(
                    user_uuid,
                    user_sub_id,
                    required_tpl,
                    constant_user,
                    node_constants,
                )
                if not ok or not isinstance(user_obj, dict):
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

    for index, injector in enumerate(injectors):
        declared = _declared_libraries(injector.libs)
        uses_node_only_lib = not declared <= admin_allowed_libs
        if uses_node_only_lib:
            continue
        normalized_libs = ','.join(injector.libs) if isinstance(injector.libs, list) else injector.libs
        try:
            # Проверяем инициализацию и пустую пачку [] (например, при удалении последнего пользователя с ноды).
            await runner.run(
                injector.extractor_script,
                'transform',
                [[]],
                libraries=normalized_libs,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
            )
            for probe_batch in probe_batches:
                # Проверяем и одноэлементную пачку (когда в буфере ноды один пользователь), и полную пачку.
                for sample_batch in (probe_batch[:1], probe_batch):
                    await runner.run(
                        injector.extractor_script,
                        'transform',
                        [sample_batch],
                        libraries=normalized_libs,
                        deadline_seconds=env.template_runner_deadline_seconds,
                        batch=True,
                    )
        except TemplateError as error:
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
    run_probe: bool | None = None,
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
            policy = load_library_policy()
            if env.sub_template_allowed_libs is not None:
                sub_allowed_libs = policy.base | frozenset(_declared_libraries(env.sub_template_allowed_libs))
            else:
                sub_allowed_libs = policy.role_allowed('sub')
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
        if run_probe is not False and not declared <= exec_allowed_libs:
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
        probe_node_constants, probe_config_link = _extract_probe_data(template)
        try:
            # Статическая AST-проверка выполняется всегда (даже при run_probe=False).
            await exec_runner.run(
                script,
                'prepare_sub',
                [],
                libraries=None,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate='static',
            )
            if run_probe is False:
                return
            await exec_runner.run(
                script,
                'prepare_sub',
                [],
                libraries=normalized_libs,
                deadline_seconds=env.template_runner_deadline_seconds,
                batch=True,
                validate=True,
            )
            has_dynamic_source = bool(locations) or (test_config_link is not None) or (probe_config_link is not None)
            if run_probe is True and not has_dynamic_source:
                log_event(
                    f'Динамическая проверка prepare_sub невозможна: нет данных пробинга | tmp_id: \033[35m{tmp_id}\033[0m',
                    request=request,
                    level='WARNING',
                )
                raise HTTPException(
                    status_code=422,
                    detail={
                        'success': False,
                        'message': (
                            'Динамическая проверка prepare_sub невозможна: задайте probe_data, '
                            'test_config_link или зарегистрируйте локацию'
                        ),
                    },
                )
            if locations:
                # Формируем пачки по правилам рабочего sub (видимость + ключ группировки).
                own_required_tpl = template['required_user_data_obj']
                own_constant_user = template['constant_user_data_obj']
                for group in _group_locations_by_plan(locations, peer_locations):
                    probe_batches = []
                    for user_uuid, user_sub_id in _EXTRACTOR_PROBE_USERS:
                        rows = []
                        for location in group:
                            is_peer = location.get('tmp_id') not in (None, tmp_id)
                            req_tpl = location['required_user_data_obj'] if is_peer else own_required_tpl
                            const_user = location['constant_user_data_obj'] if is_peer else own_constant_user
                            ok, user_obj = create_vpn_like_user(
                                user_uuid,
                                user_sub_id,
                                req_tpl,
                                const_user,
                                location['constant_node_data_obj'],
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
                                        'n_flag': '🌐',
                                        'n_country_code': None,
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
                node_constants = (
                    test_constant_node_data_obj
                    if test_constant_node_data_obj is not None
                    else (probe_node_constants if probe_node_constants is not None else {})
                )
                await _run_single_link_prepare_probe(
                    exec_runner, script, normalized_libs, template, test_config_link, node_constants
                )
            elif not locations and probe_config_link is not None:
                node_constants = (
                    test_constant_node_data_obj
                    if test_constant_node_data_obj is not None
                    else (probe_node_constants if probe_node_constants is not None else {})
                )
                await _run_single_link_prepare_probe(
                    exec_runner, script, normalized_libs, template, probe_config_link, node_constants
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


_DOUBLE_BRACE_RE = re.compile(r'\{\{[^{}]*\}\}')
_SINGLE_BRACE_TOKEN_RE = re.compile(r'(?<!\{)\{([A-Za-z_][A-Za-z0-9_]*)(?:[!:.][^}]*)?\}(?!\})')


def _extract_script_format_kwargs(script: str | None) -> set[str]:
    """Извлекает имена keyword-аргументов вызовов .format(...) из sub_prepare_script."""
    if not script:
        return set()
    try:
        tree = ast.parse(script)
    except SyntaxError:
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'format':
            for kw in node.keywords:
                if kw.arg:
                    names.add(kw.arg)
    return names


def _collect_runtime_placeholder_warnings(
    url_tmp: str | None,
    required_user_data_obj: dict | None,
    constant_user_data_obj: dict | None,
    sub_prepare_script: str | None,
) -> list[dict[str, str]]:
    """Собирает неблокирующие предупреждения для неизвестных {token} в url_tmp."""
    if not url_tmp:
        return []
    stripped = _DOUBLE_BRACE_RE.sub('', url_tmp)
    found_tokens = list(dict.fromkeys(_SINGLE_BRACE_TOKEN_RE.findall(stripped)))
    if not found_tokens:
        return []

    known: set[str] = set(_BUILTIN_RUNTIME_TOKENS)
    if isinstance(required_user_data_obj, dict):
        known.update(required_user_data_obj.keys())
    if isinstance(constant_user_data_obj, dict):
        known.update(constant_user_data_obj.keys())
    known.update(_extract_script_format_kwargs(sub_prepare_script))

    warnings: list[dict[str, str]] = []
    for token in found_tokens:
        if token not in known:
            warnings.append(
                {
                    'field': 'url_tmp',
                    'token': token,
                    'message': f"Неизвестный runtime-плейсхолдер '{{{token}}}' не найден в параметрах шаблона и prepare_sub",
                }
            )
    return warnings


def _require_editable_template(data):
    if not data:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Шаблон не найден'})
    # Плохой тон: if data['template']['status'] == 1:
    if data['template']['status'] == TemplateStatuses.system:
        raise HTTPException(
            status_code=403, detail={'success': False, 'message': 'Системный шаблон защищён от изменений'}
        )
