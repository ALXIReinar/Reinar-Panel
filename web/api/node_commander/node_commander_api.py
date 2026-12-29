from typing import Annotated  # noqa: I001

from aiohttp import ClientResponseError, ClientError
from fastapi import APIRouter, HTTPException
from fastapi.params import Query
from starlette.requests import Request
from yarl import URL

from web.schemas.node_commander_schema import (
    CommandExecuted,
    ConfigBackupReadResponse,
    ConfigBackupsResponse,
    ConfigRead,
    ConfigRollbackRequest,
    ConfigRollbackResponse,
    ConfigWritten,
    CoreActionQueued,
    ExecCMDNodeSchema,
    ReadConfigSchema,
    UserCoreProtoActionSchema,
    WriteConfigSchema,
)
from web.config_dir.config import NodeExecAiohttpDep, ArqDep, env
from web.data.postgres import PgSqlDep
from web.data.redis_storage import RedisDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.utils.anything import NodeUris, ExecHistoryStatuses, CoreProtoActions, ip_in_networks
from web.data.redis_storage import CommandWhitelistCache
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/cmd_center', tags=['Command Center Admin2Node'])


@router.post('/remote_execute', response_model=CommandExecuted)
async def execute_cmd_on_node(
    body: ExecCMDNodeSchema,
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    aio_http: NodeExecAiohttpDep,
    redis: RedisDep,
):
    """Выполнение команды на удалённой ноде с валидацией"""
    node_info = await db.nodes_protocols.get_node_for_config_file(body.node_proto_id)
    if node_info is None:
        log_event(
            f'Виртуальная нода не найдена при remote_execute | node_proto_id: \033[31m{body.node_proto_id}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})

    target_ip = str(node_info['private_ip']) if node_info['private_ip'] else ''
    target_port = node_info['api_port']
    if not target_ip or not target_port or not ip_in_networks(target_ip, env.nodes_private_network):
        log_event(
            f'Запрещённый адрес ноды при remote_execute | node_proto_id: \033[31m{body.node_proto_id}\033[0m; private_ip: \033[33m{target_ip}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=400,
            detail={'success': False, 'message': 'Приватный IP ноды не задан или не входит в NODES_PRIVATE_NETWORK'},
        )

    log_event(
        f'Исполняем команду на ноде | node_proto_id: \033[32m{body.node_proto_id}\033[0m; private_ip: \033[33m{target_ip}\033[0m; api_port: \033[35m{target_port}\033[0m; cmd: \033[36m{body.cmd}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    "Проверка по белому списку"
    if not await CommandWhitelistCache.is_whitelisted(body.cmd, redis, db):
        log_event(
            f'Команда не прошла по Whitelist | node_proto_id: \033[32m{body.node_proto_id}\033[0m; cmd: \033[36m{body.cmd}\033[0m; base_cmd: \033[37m{body.cmd}\033[0m; private_ip: \033[33m{target_ip}\033[0m; api_port: \033[35m{target_port}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': f'Команда {body.cmd} вне белого списка'}
        )

    "Фиксируем запрос на удалённое исполнение команды"
    action_id = await db.remote_command_history.save_action(body.node_proto_id, target_ip, target_port, body.cmd)

    "Отправка команды на ноду"
    url = str(URL.build(scheme='http', host=target_ip, port=target_port, path=NodeUris.exec_cmd))
    try:
        async with aio_http.post(url, json={'command': body.cmd}) as resp:
            resp.raise_for_status()
            status_code = resp.status
            resp_data = await resp.json()

        timed_out = bool(resp_data.get('timed_out', False))
        message = resp_data.get('message') or ''
        stdout = resp_data.get('stdout') or ''
        stderr = resp_data.get('stderr') or ''
        cmd_success = bool(resp_data.get('success', False))
        exit_code = resp_data.get('exit_code')
        history_status = ExecHistoryStatuses.failed_on_node if timed_out else ExecHistoryStatuses.success
        await db.remote_command_history.update_action(
            action_id=action_id,
            status=history_status,
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            status_code=status_code,
            node_success=cmd_success,
            exception_text=message if timed_out else None,
        )
        log_event(
            f'Результат команды на ноде | node_proto_id: \033[32m{body.node_proto_id}\033[0m; cmd_success: \033[33m{cmd_success}\033[0m; timed_out: \033[35m{timed_out}\033[0m; status_code: \033[37m{status_code}\033[0m; stdout: {stdout[:30]}; stderr: {stderr[:30]}',
            request=request,
            level='WARNING' if timed_out else 'INFO',
        )
        return {
            'success': cmd_success,
            'stdout': stdout,
            'stderr': stderr,
            'timed_out': timed_out,
            'message': message,
        }

    except ClientResponseError as e:
        await db.remote_command_history.update_action(
            action_id=action_id, status=ExecHistoryStatuses.failed_on_node, status_code=e.status, exception_text=repr(e)
        )
        log_event(
            f'Нода ответила, что-то пошло не так | status_code: \033[33m{e.status}\033[0m; response: \033[37m{repr(e)}\033[0m; node_id: \033[31m{body.node_proto_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(status_code=400, detail={'success': False, 'message': 'Ошибка исполнения на ноде'})

    except Exception as e:
        await db.remote_command_history.update_action(
            action_id=action_id, status=ExecHistoryStatuses.failed_on_admin, status_code=500, exception_text=str(e)
        )
        log_event(
            f'Ошибка на админке | error: {str(e)}; node_proto_id: \033[32m{body.node_proto_id}\033[0m; private_ip: \033[31m{target_ip}\033[0m; api_port: \033[33m{target_port}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(status_code=500, detail=f"Ошибка исполнения на админке")  # noqa: F541


@router.get('/config_file/read', response_model=ConfigRead)
async def config_file_read(
    q_params: Annotated[ReadConfigSchema, Query()],
    request: Request,
    db: PgSqlDep,
    aio_http: NodeExecAiohttpDep,
    _: JWTCookieDep,
):
    log_event(
        f'Пробуем считать конфиг-файл с ноды | node_proto_id: \033[32m{q_params.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    node_info = await db.nodes_protocols.get_node_for_config_file(q_params.node_proto_id)

    "Виртуальной ноды не существует"
    if node_info is None:
        log_event(
            f'Виртуальной ноды не существует | node_proto_id: \033[32m{q_params.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})

    "Не указан путь к файлу"
    if node_info['config_path'] is None:
        log_event(
            f'Путь к файлу не указан, не можем прочесть конфиг | node_proto_id: \033[32m{q_params.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Путь к конфиг-файлу протокола не указан!'}
        )

    "Запрашиваем файл с ноды"
    try:
        url = str(
            URL.build(
                scheme='http',
                host=str(node_info['private_ip']),
                port=node_info['api_port'],
                path=NodeUris.get_config_file,
            )
        )
        json_body = {
            'node_proto_id': q_params.node_proto_id,
            'path': node_info['config_path'],
            # Нод-клиент вырезает пользователей по курсорам из метаданных ноды. Прежний контракт админки:
            # без flatten_json_users_key конфиг отдаётся целиком, с ним — без пользователей
            'exclude_users': bool(q_params.flatten_json_users_key),
        }
        async with aio_http.post(url, json=json_body) as resp:
            resp.raise_for_status()
            resp_data = await resp.json()

        log_event(
            f'Нода прислала конфиг-файл | node_proto_id: \033[32m{q_params.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )
        return {
            'success': True,
            'file_content': resp_data['content'],
            'message': 'Получен конфиг-файл от ноды',
            'active_subs_count': node_info['active_subs_count'],
        }

    except ClientError as e:
        log_event(
            f'Нода ответила, что-то пошло не так | response: \033[37m{repr(e)}\033[0m; node_proto_id: \033[31m{q_params.node_proto_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=400,
            detail={'success': False, 'message': 'Ошибка исполнения на ноде', "err_message": str(repr(e))},
        )

    except Exception as e:
        log_event(
            f'Ошибка исполнения на админке, не удалось прочесть файл | error: \033[31m{e}\033[0m; node_proto_id: \033[33m{q_params.node_proto_id}\033[0m',
            request=request,
            level='CRITICAL',
        )
        raise HTTPException(status_code=500, detail="Ошибка исполнения на админке")


@router.put('/config_file/write', response_model=ConfigWritten)
async def config_file_write(
    body: WriteConfigSchema, request: Request, db: PgSqlDep, aio_http: NodeExecAiohttpDep, _: JWTCookieDep
):
    """
    Подстановка {{ключ}}. При подстановке конфиг-файла в шаблон-ссылку бракованные ключи(опечатка/не существует) БУДУТ ПРОИГНОРИРОВАНЫ

    Касаемо шаблонов. Всё больше поводов сделать систему шаблонов такой, что
    пока шаблон не пройдёт системные проверки, он не будет допущен в прод(его не будет в выпадашке при настройке протоколов)
    """
    log_event(
        f'Пробуем записать конфиг-файл на ноду | node_proto_id: \033[32m{body.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    node_info = await db.nodes_protocols.get_node_for_config_file(body.node_proto_id)

    "Виртуальной ноды не существует"
    if node_info is None:
        log_event(
            f'Виртуальной ноды не существует | node_proto_id: \033[32m{body.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})

    "Не указан путь к файлу"
    if node_info['config_path'] is None:
        log_event(
            f'Путь к файлу не указан, не можем записать конфиг | node_proto_id: \033[32m{body.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Путь к конфиг-файлу протокола не указан!'}
        )

    "Запись файла на ноде"
    try:
        url = str(
            URL.build(
                scheme='http',
                host=str(node_info['private_ip']),
                port=node_info['api_port'],
                path=NodeUris.write_config_file,
            )
        )
        json_body = {
            'node_proto_id': body.node_proto_id,
            'tmp_link': node_info['url_tmp'],
            'path': node_info['config_path'],
            'content': body.file_content,
            # Прежний контракт админки: пользователи из старого файла переносятся, только если передан ключ
            'transfer_users': bool(body.flatten_json_users_key),
        }
        "Успешная запись вернёт обновлённую конфиг ссылку"
        async with aio_http.post(url, json=json_body) as resp:
            if resp.status == 422:
                log_event('Нода отклонила шаблон при записи конфига', request=request, level='WARNING')
                raise HTTPException(
                    status_code=422,
                    detail={
                        'success': False,
                        'message': 'Нода отклонила URL-шаблон. Проверьте подстановки и длину ссылки.',
                    },
                )
            resp.raise_for_status()
            resp_json = await resp.json()
            new_config_link = resp_json.get('config_link')

        "Сохраняем новую конфиг-ссылку, если шаблон её сформировал"
        if new_config_link is not None:
            await db.nodes_protocols.update_config_link(body.node_proto_id, new_config_link)
        log_event(
            f'Нода записала конфиг-файл | node_proto_id: \033[32m{body.node_proto_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )

        return {
            'success': True,
            'message': 'Конфиг-файл ноды обновился, ссылка переопределена',
            "tip": "Перезагрузите ядро, чтобы изменения вступили в силу",
            "sub_ready_link": new_config_link,
        }

    except HTTPException:
        raise  # Пробрасываем HTTPException без изменений
    except ClientError as e:
        log_event(
            f'Нода ответила, что-то пошло не так | response: \033[37m{repr(e)}\033[0m; node_proto_id: \033[31m{body.node_proto_id}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Ошибка исполнения на ноде', "err_message": repr(e)}
        )

    except Exception as e:
        log_event(
            f'Ошибка исполнения на админке, не удалось записать файл | error: \033[31m{e}\033[0m; node_proto_id: \033[33m{body.node_proto_id}\033[0m',
            request=request,
            level='CRITICAL',
        )
        raise HTTPException(status_code=500, detail="Ошибка исполнения на админке")


@router.get('/config_file/backups', response_model=ConfigBackupsResponse, summary='Список бэкапов конфига с ноды')
async def config_file_backups(
    node_proto_id: int,
    request: Request,
    db: PgSqlDep,
    aio_http: NodeExecAiohttpDep,
    _: JWTCookieDep,
):
    node_info = await db.nodes_protocols.get_node_for_config_file(node_proto_id)
    if node_info is None:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})
    if node_info['config_path'] is None:
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Путь к конфиг-файлу протокола не указан!'}
        )

    url = str(
        URL.build(
            scheme='http',
            host=str(node_info['private_ip']),
            port=node_info['api_port'],
            path=NodeUris.config_backups,
        )
    )
    try:
        async with aio_http.post(url, json={'node_proto_id': node_proto_id, 'path': node_info['config_path']}) as resp:
            resp.raise_for_status()
            resp_data = await resp.json()
    except ClientError as exc:
        log_event(
            f'Ошибка запроса бэкапов с ноды | node_proto_id: \033[31m{node_proto_id}\033[0m; error: \033[33m{repr(exc)}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=502,
            detail={'success': False, 'message': 'Не удалось получить список бэкапов с ноды', 'err_message': repr(exc)},
        ) from exc

    log_event(
        f'Получен список бэкапов конфига | node_proto_id: \033[32m{node_proto_id}\033[0m; count: \033[36m{len(resp_data["backups"])}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'node_proto_id': node_proto_id,
        'path': resp_data['path'],
        'backups': resp_data['backups'],
    }


@router.get(
    '/config_file/backups/{version_id}',
    response_model=ConfigBackupReadResponse,
    summary='Прочитать содержимое выбранного бэкапа конфига с ноды (для diff на фронте)',
)
async def config_file_backup_read(
    version_id: str,
    node_proto_id: int,
    request: Request,
    db: PgSqlDep,
    aio_http: NodeExecAiohttpDep,
    _: JWTCookieDep,
    exclude_users: bool = True,
):
    node_info = await db.nodes_protocols.get_node_for_config_file(node_proto_id)
    if node_info is None:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})
    if node_info['config_path'] is None:
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Путь к конфиг-файлу протокола не указан!'}
        )

    url = str(
        URL.build(
            scheme='http',
            host=str(node_info['private_ip']),
            port=node_info['api_port'],
            path=NodeUris.config_backup_read,
        )
    )
    try:
        async with aio_http.post(
            url,
            json={
                'node_proto_id': node_proto_id,
                'path': node_info['config_path'],
                'version_id': version_id,
                'exclude_users': exclude_users,
            },
        ) as resp:
            if resp.status == 404:
                raise HTTPException(
                    status_code=404, detail={'success': False, 'message': 'Выбранная версия бэкапа не найдена на ноде'}
                )
            resp.raise_for_status()
            resp_data = await resp.json()
    except HTTPException:
        raise
    except ClientError as exc:
        log_event(
            f'Ошибка чтения бэкапа с ноды | node_proto_id: \033[31m{node_proto_id}\033[0m; version_id: \033[33m{version_id}\033[0m; error: \033[35m{repr(exc)}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=502,
            detail={'success': False, 'message': 'Не удалось прочитать бэкап с ноды', 'err_message': repr(exc)},
        ) from exc

    log_event(
        f'Прочитан бэкап конфига | node_proto_id: \033[32m{node_proto_id}\033[0m; version_id: \033[36m{version_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': 'Получено содержимое бэкапа',
        'node_proto_id': node_proto_id,
        'version_id': resp_data['version_id'],
        'path': resp_data['path'],
        'file_content': resp_data['content'],
    }


@router.post('/config_file/rollback', response_model=ConfigRollbackResponse, summary='Откат конфига по бэкапу на ноде')
async def config_file_rollback(
    body: ConfigRollbackRequest,
    request: Request,
    db: PgSqlDep,
    aio_http: NodeExecAiohttpDep,
    _: JWTCookieDep,
):
    node_info = await db.nodes_protocols.get_node_for_config_file(body.node_proto_id)
    if node_info is None:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Виртуальная нода не найдена'})
    if node_info['config_path'] is None:
        raise HTTPException(
            status_code=400, detail={'success': False, 'message': 'Путь к конфиг-файлу протокола не указан!'}
        )

    url = str(
        URL.build(
            scheme='http',
            host=str(node_info['private_ip']),
            port=node_info['api_port'],
            path=NodeUris.config_rollback,
        )
    )
    payload = {
        'node_proto_id': body.node_proto_id,
        'path': node_info['config_path'],
        'version_id': body.version_id,
        'tmp_link': node_info['url_tmp'] or '',
        'transfer_users': bool(body.flatten_json_users_key),
    }
    try:
        async with aio_http.post(url, json=payload) as resp:
            if resp.status == 404:
                raise HTTPException(
                    status_code=404, detail={'success': False, 'message': 'Выбранная версия бэкапа не найдена на ноде'}
                )
            if resp.status == 422:
                raise HTTPException(
                    status_code=422,
                    detail={'success': False, 'message': 'Нода отклонила URL-шаблон при откате конфига'},
                )
            resp.raise_for_status()
            resp_json = await resp.json()
    except HTTPException:
        raise
    except ClientError as exc:
        log_event(
            f'Ошибка отката конфига на ноде | node_proto_id: \033[31m{body.node_proto_id}\033[0m; error: \033[33m{repr(exc)}\033[0m',
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=502,
            detail={'success': False, 'message': 'Ошибка отката конфига на ноде', 'err_message': repr(exc)},
        ) from exc

    new_config_link = resp_json['config_link']
    if new_config_link is not None:
        await db.nodes_protocols.update_config_link(body.node_proto_id, new_config_link)

    log_event(
        f'Конфиг откачен к бэкапу | node_proto_id: \033[32m{body.node_proto_id}\033[0m; version_id: \033[36m{body.version_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': resp_json['message'],
        'tip': 'Перезагрузите ядро, чтобы изменения вступили в силу',
        'sub_ready_link': new_config_link,
        'restored_version_id': resp_json['restored_version_id'],
    }


@router.post('/core_protocol/user/action', response_model=CoreActionQueued)
async def add_user(body: UserCoreProtoActionSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep):
    """
    WARNING. Упростить SQL запрос. Должен передавать только легкие метаданные и id.
    Сейчас через брокер гоняются в том числе текстовые скрипты-шаблоны

    Добавление/Удаление пользователя с конкретной ноды.
    1. Метаданные по ноде, Outbox запись
    2. Закидываем задачу в фон
    """
    log_event(
        f'Операция над пользователем на ноде | node_proto_id: \033[32m{body.node_proto_id}\033[0m; action: \033[35m{body.action}\033[0m; uuid: \033[36m{body.uuid}\033[0m; user_sub_id: \033[35m{body.user_sub_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    "Мета для операции на ноде. Оутбокс фиксация"
    vnode = await db.nodes_protocols.get_core_proto_deps_by_user_sub(
        user_uuid=body.uuid, user_sub_id=body.user_sub_id, node_proto_id=body.node_proto_id, operation=body.action
    )

    "Если SQL фильтрация "
    if not vnode:
        log_event(
            f'\033[35m[Node Command Center]\033[0m Не удалось отправить пользователя на вставку | node_proto_id: \033[33m{body.node_proto_id}\033[0m; action: \033[35m{body.action}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409,
            detail={
                'success': False,
                'message': 'Эта виртуальная нода находится на выключенной физической ноде. Или такой виртуальной ноды не существует. Вставка невозможна',
            },
        )

    "Апи бульк формата. Так что формат соблюдаем"
    users = [{"user_sub_id": body.user_sub_id, "uuid": body.uuid, "event_id": vnode['event_id']}]
    custom_params = (
        vnode['bulk_delete_script_custom_params'] if body.action == 'delete' else vnode['bulk_add_script_custom_params']
    )
    op = CoreProtoActions.delete if body.action == 'delete' else CoreProtoActions.add

    "Кидаем в фон"
    job = await arq.enqueue_job(
        'bulk_action_users_by_node',
        vnode['node_proto_id'],
        vnode['private_ip'],
        vnode['api_port'],
        vnode['metrics_port'],
        op,
        users,
        custom_params,
        vnode['required_user_data_obj'],
        vnode['constant_user_data_obj'],
        vnode['constant_node_data_obj'],
    )
    log_event(
        f'\033[35m[Node Command Center]\033[0m Отправили в фон \033[34m{body.action}\033[0m на ноду | node_proto_id: \033[33m{body.node_proto_id}\033[0m; uuid: \033[32m{body.uuid}\033[0m; job_id: \033[31m{job.job_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    return {'success': True, 'message': 'Пользователь обрабатывается в фоновой очереди', 'job_id': job.job_id}
