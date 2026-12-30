"""
Второстепенные помощники эндпоинтов физических и виртуальных нод
"""

from aiohttp import ClientError, ClientSession
from yarl import URL

from web.utils.anything import NodeUris, VnodeRegStatuses


async def push_reinit(
    aio_http: ClientSession,
    private_ip: str,
    api_port: int,
    node_proto_ids: list[int],
) -> tuple[int, dict]:
    """
    Просит нод-клиент физической ноды реинициализировать виртуальные ноды (POST /api/v1/server/node/reinit)

    Только приватный адрес (WireGuard): публичный адрес нужен лишь сервису подписок для ссылок пользователей,
    а командам админки нод-клиента в обход приватной сети ходить нельзя.

    Args:
        aio_http: сессия командного центра (NodeExecAiohttpDep)
        private_ip: приватный IP физической ноды
        api_port: порт нод-клиента
        node_proto_ids: ID виртуальных нод; пустой список = все ноды физической ноды

    Таймаут — сессии (30 с); короче — оборачивайте вызов в asyncio.timeout()

    Returns:
        tuple: (HTTP-статус ответа нод-клиента, тело ответа)

    Raises:
        aiohttp.ClientError, TimeoutError: нод-клиент недоступен или ответил не JSON
    """
    url = str(URL.build(scheme='http', host=str(private_ip), port=api_port, path=NodeUris.reinit))
    async with aio_http.post(url, json={'node_proto_ids': node_proto_ids}) as resp:
        try:
            payload = await resp.json()
        except (ClientError, ValueError):
            raw_text = await resp.text() if hasattr(resp, 'text') else ''
            payload = {'success': False, 'message': raw_text[:500] or f'HTTP {resp.status}'}
        if not isinstance(payload, dict):
            payload = {'success': False, 'message': str(payload)[:500]}
        return resp.status, payload


async def fetch_node_vitals(aio_http: ClientSession, private_ip: str, api_port: int) -> tuple[int, dict]:
    """Запрашивает системные виталы с нод-клиента (GET /api/v1/server/node/vitals)."""
    url = str(URL.build(scheme='http', host=str(private_ip), port=api_port, path=NodeUris.vitals))
    async with aio_http.get(url) as resp:
        return resp.status, await resp.json()


async def run_vnode_verification_checks(aio_http: ClientSession, vnode: dict) -> tuple[bool, list[dict]]:
    """Выполняет набор проверок работоспособности виртуальной ноды перед активацией (B-19)."""
    checks: list[dict] = []

    node_active_ok = bool(vnode.get('is_active')) and bool(vnode.get('private_ip'))
    checks.append(
        {
            'name': 'node_active',
            'ok': node_active_ok,
            'message': 'Физическая нода активна и имеет приватный IP'
            if node_active_ok
            else 'Физическая нода выключена или не задан приватный IP',
        }
    )

    registered_ok = vnode.get('reg_status') == VnodeRegStatuses.success
    checks.append(
        {
            'name': 'registered',
            'ok': registered_ok,
            'message': 'Виртуальная нода зарегистрирована (reg_status=2)'
            if registered_ok
            else f'Ожидался reg_status=2, текущий: {vnode.get("reg_status")}',
        }
    )

    config_meta_ok = bool(vnode.get('config_path')) and bool((vnode.get('config_link') or '').strip())
    checks.append(
        {
            'name': 'config_meta',
            'ok': config_meta_ok,
            'message': 'Заданы config_path и config_link'
            if config_meta_ok
            else 'Отсутствует config_path или config_link',
        }
    )

    if not node_active_ok:
        return False, checks

    private_ip = str(vnode['private_ip'])
    api_port = int(vnode['api_port'])

    # Проверка доступности нод-клиента (ping)
    ping_ok = False
    ping_msg = 'Нод-клиент не ответил'
    try:
        ping_url = str(URL.build(scheme='http', host=private_ip, port=api_port, path=NodeUris.ping))
        async with aio_http.get(ping_url) as resp:
            if resp.status == 200:
                payload = await resp.json()
                ping_ok = bool(payload.get('success'))
                ping_msg = 'Нод-клиент доступен' if ping_ok else 'Нод-клиент вернул неуспешный ping'
            else:
                ping_msg = f'Нод-клиент вернул HTTP {resp.status}'
    except (ClientError, TimeoutError, ValueError) as exc:
        ping_msg = f'Ошибка связи с нод-клиентом: {type(exc).__name__}'
    checks.append({'name': 'node_reachable', 'ok': ping_ok, 'message': ping_msg})

    # Проверка чтения конфиг-файла с нод-клиента
    if ping_ok and vnode.get('config_path'):
        cfg_ok = False
        cfg_msg = 'Не удалось прочитать конфиг-файл'
        try:
            cfg_url = str(URL.build(scheme='http', host=private_ip, port=api_port, path=NodeUris.get_config_file))
            async with aio_http.post(
                cfg_url,
                json={
                    'node_proto_id': vnode['node_proto_id'],
                    'path': vnode['config_path'],
                    'exclude_users': True,
                },
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    cfg_ok = bool(payload.get('success'))
                    cfg_msg = 'Конфиг-файл доступен для чтения' if cfg_ok else 'Нода отклонила чтение конфига'
                else:
                    cfg_msg = f'Ошибка чтения конфига: HTTP {resp.status}'
        except (ClientError, TimeoutError, ValueError) as exc:
            cfg_msg = f'Ошибка чтения конфига: {type(exc).__name__}'
        checks.append({'name': 'config_readable', 'ok': cfg_ok, 'message': cfg_msg})

    # Проверка метрик в dry_run, если задан metrics_port
    if ping_ok and vnode.get('metrics_port'):
        metrics_ok = False
        metrics_msg = 'Сбор метрик (dry_run) не прошёл'
        try:
            metrics_url = str(URL.build(scheme='http', host=private_ip, port=api_port, path=NodeUris.get_metrics))
            async with aio_http.post(
                metrics_url,
                json={
                    'node_proto_id': vnode['node_proto_id'],
                    'metrics_port': vnode['metrics_port'],
                    'ack': None,
                    'dry_run': True,
                },
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    metrics_ok = bool(payload.get('success'))
                    metrics_msg = 'Метрики (dry_run) успешно сняты' if metrics_ok else 'Неуспешный ответ метрик'
                else:
                    metrics_msg = f'Сбор метрик вернул HTTP {resp.status}'
        except (ClientError, TimeoutError, ValueError) as exc:
            metrics_msg = f'Ошибка dry_run метрик: {type(exc).__name__}'
        checks.append({'name': 'metrics_dry_run', 'ok': metrics_ok, 'message': metrics_msg})

    all_ok = all(item['ok'] for item in checks)
    return all_ok, checks
