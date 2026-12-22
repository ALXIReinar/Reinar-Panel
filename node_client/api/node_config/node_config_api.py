import asyncio  # noqa: I001
from starlette.requests import Request
from fastapi import APIRouter
from starlette.responses import JSONResponse

from node_client.api.proto_core.write_behind_caching_file import (
    CoreBuffersDep,
    flatten_key2value,
)
from node_client.api.node_config.handlers import create_backup, list_backups, node_config_path, resolve_backup_path
from node_client.schemas.node_config_schema import (
    ConfigBackupItemSchema,
    ConfigBackupReadRequestSchema,
    ConfigBackupReadResponseSchema,
    ConfigBackupsRequestSchema,
    ConfigBackupsResponseSchema,
    ConfigReadSchema,
    ConfigReadResponseSchema,
    ConfigRollbackRequestSchema,
    ConfigRollbackResponseSchema,
    ConfigWriteSchema,
    ConfigWriteResponseSchema,
)
from node_client.utils.logger_config import log_event
from node_client.utils.tmp_url_render import generate_link_from_json
from template_runner.core.link import LinkTemplateError

router = APIRouter(prefix='/node/config', tags=['Config'])


@router.post('/read', summary="Прочитать конфигурационный файл")
async def read_config(body: ConfigReadSchema, buffer: CoreBuffersDep, request: Request):
    """
    Читает содержимое конфигурационного файла на ноде.
    Удаляет список пользователей из ответа (если exclude_users=True, по умолчанию True).
    """
    async with buffer.config_lock(body.node_proto_id):
        return await _read_current_config(body, buffer, request)


async def _read_current_config(body: ConfigReadSchema, buffer: CoreBuffersDep, request: Request):
    # Вне try: NodeNotRegisteredError должна дойти до глобального обработчика (428), а не стать 500
    meta = buffer.get_metadata(body.node_proto_id)
    file_path = node_config_path(body, meta, request)
    try:
        if not await asyncio.to_thread(file_path.exists):
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": "Файл не найден", "path": body.path},
            )
        if not await asyncio.to_thread(file_path.is_file):
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": "Указанный путь не является файлом", "path": body.path},
            )

        content = await asyncio.to_thread(file_path.read_text, encoding='utf-8')

        if body.exclude_users:
            json_content = await buffer.read_config_json(body.node_proto_id, content)
            for inj in meta.get('injectors', []):
                cursor = inj.get('flatten_array_cursor')
                if cursor:
                    flatten_key2value(json_content, cursor, delete_obj=True)
            content = (await buffer.dump_config(body.node_proto_id, json_content)).decode('utf-8')

        return ConfigReadResponseSchema(success=True, content=content, path=body.path)
    except PermissionError:
        log_event(
            f'Нет прав на чтение файла | node_proto_id: \033[33m{body.node_proto_id}\033[0m; file_path: \033[35m{body.path}\033[0m',
            request=request,
            level='WARNING',
        )
        return JSONResponse(
            status_code=403,
            content={"success": False, "message": "Нет прав для чтения файла", "path": body.path},
        )
    except UnicodeDecodeError:
        return JSONResponse(
            status_code=400,
            content={
                "success": False,
                "message": "Файл не является текстовым или имеет неподдерживаемую кодировку",
                "path": body.path,
            },
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"success": False, "message": f"Ошибка чтения файла: {str(e)}", "path": body.path},
        )


@router.post('/write', summary="Записать конфигурационный файл")
async def write_config(body: ConfigWriteSchema, buffer: CoreBuffersDep, request: Request):
    """
    Записывает содержимое в конфигурационный файл на ноде.
    Переносит список пользователей из старого файла в новый — только если запрошено (transfer_users).
    Создаёт резервную копию перед записью.
    """
    async with buffer.config_lock(body.node_proto_id):
        # Вне try: NodeNotRegisteredError должна дойти до глобального обработчика (428), а не стать 500
        meta = buffer.get_metadata(body.node_proto_id)
        file_path = node_config_path(body, meta, request)
        try:
            new_file_json = await buffer.read_config_json(body.node_proto_id, body.content)

            # Файловые операции — в отдельном потоке, чтобы не блокировать event loop нод-клиента
            file_existed = await asyncio.to_thread(file_path.exists)
            if file_existed and body.transfer_users:
                old_text = await asyncio.to_thread(file_path.read_text, encoding='utf-8')
                old_file_json = await buffer.read_config_json(body.node_proto_id, old_text)
                for inj in meta.get('injectors', []):
                    cursor = inj.get('flatten_array_cursor')
                    if cursor:
                        users_list = flatten_key2value(old_file_json, cursor)
                        flatten_key2value(new_file_json, cursor, new_last_obj=users_list, replace_last_obj=True)

            try:
                _, config_link = generate_link_from_json(body.tmp_link, new_file_json)
            except LinkTemplateError as exc:
                log_event('Отклонён URL-шаблон', request=request, level='WARNING')
                return JSONResponse(status_code=422, content={'success': False, 'message': str(exc)})

            if body.tmp_link and (not config_link or not config_link.strip()):
                log_event('Пустой результат подстановки URL-шаблона', request=request, level='WARNING')
                return JSONResponse(
                    status_code=422,
                    content={'success': False, 'message': 'URL-шаблон вернул пустую ссылку'},
                )

            if file_existed:
                backup_path = await create_backup(str(file_path), body.node_proto_id)
                if backup_path:
                    log_event(
                        f"Создан бэкап конфига | node_proto_id: \033[33m{body.node_proto_id}\033[0m; backup: \033[32m{backup_path}\033[0m",
                        request=request,
                        level='INFO',
                    )

            new_content = await buffer.dump_config(body.node_proto_id, new_file_json)
            await asyncio.to_thread(file_path.write_bytes, new_content)

            return ConfigWriteResponseSchema(
                success=True,
                message="Файл успешно записан",
                path=body.path,
                config_link=config_link,
            )
        except PermissionError:
            return JSONResponse(
                status_code=403,
                content={"success": False, "message": "Нет прав для записи файла", "path": body.path},
            )
        except Exception as e:
            return JSONResponse(
                status_code=500,
                content={"success": False, "message": f"Ошибка записи файла: {str(e)}", "path": body.path},
            )


@router.post('/backups', response_model=ConfigBackupsResponseSchema, summary="Список бэкапов конфига")
async def get_config_backups(body: ConfigBackupsRequestSchema, buffer: CoreBuffersDep, request: Request):
    """Возвращает метаданные доступных версий бэкапов конфиг-файла."""
    async with buffer.config_lock(body.node_proto_id):
        meta = buffer.get_metadata(body.node_proto_id)
        file_path = node_config_path(body, meta, request)
        backups = await list_backups(str(file_path), body.node_proto_id)
        return ConfigBackupsResponseSchema(
            success=True,
            path=body.path,
            backups=[ConfigBackupItemSchema.model_validate(item) for item in backups],
        )


@router.post('/backup/read', response_model=ConfigBackupReadResponseSchema, summary="Прочитать содержимое бэкапа")
async def read_config_backup(body: ConfigBackupReadRequestSchema, buffer: CoreBuffersDep, request: Request):
    """Читает содержимое выбранного бэкапа (с вырезкой пользователей при exclude_users=True) для diff на фронте."""
    async with buffer.config_lock(body.node_proto_id):
        meta = buffer.get_metadata(body.node_proto_id)
        file_path = node_config_path(body, meta, request)
        backup_file = await asyncio.to_thread(resolve_backup_path, str(file_path), body.node_proto_id, body.version_id)
        if backup_file is None:
            return JSONResponse(
                status_code=404,
                content={"success": False, "message": "Версия бэкапа не найдена", "path": body.path},
            )
        try:
            content = await asyncio.to_thread(backup_file.read_text, encoding='utf-8')
            if body.exclude_users:
                json_content = await buffer.read_config_json(body.node_proto_id, content)
                for inj in meta.get('injectors', []):
                    cursor = inj.get('flatten_array_cursor')
                    if cursor:
                        flatten_key2value(json_content, cursor, delete_obj=True)
                content = (await buffer.dump_config(body.node_proto_id, json_content)).decode('utf-8')
            return ConfigBackupReadResponseSchema(
                success=True,
                version_id=body.version_id,
                path=body.path,
                content=content,
            )
        except Exception as exc:
            return JSONResponse(
                status_code=500,
                content={"success": False, "message": f"Ошибка чтения бэкапа: {exc}", "path": body.path},
            )


@router.post('/rollback', response_model=ConfigRollbackResponseSchema, summary="Откат конфига по бэкапу")
async def rollback_config(body: ConfigRollbackRequestSchema, buffer: CoreBuffersDep, request: Request):
    """Восстанавливает выбранную версию бэкапа через ConfigWriteBuffer."""
    meta = buffer.get_metadata(body.node_proto_id)
    file_path = node_config_path(body, meta, request)
    backup_file = await asyncio.to_thread(resolve_backup_path, str(file_path), body.node_proto_id, body.version_id)
    if backup_file is None:
        return JSONResponse(
            status_code=404,
            content={"success": False, "message": "Версия бэкапа не найдена", "path": body.path},
        )

    status_code, payload = await buffer.rollback_config_file(
        body.node_proto_id,
        backup_file,
        body.tmp_link,
        transfer_users=body.transfer_users,
    )
    if status_code != 200:
        log_event(
            f"Откат конфига отклонён | node_proto_id: \033[33m{body.node_proto_id}\033[0m; status: \033[31m{status_code}\033[0m",
            request=request,
            level='WARNING',
        )
        return JSONResponse(status_code=status_code, content=payload)

    log_event(
        f"Выполнен откат конфига | node_proto_id: \033[33m{body.node_proto_id}\033[0m; version_id: \033[32m{body.version_id}\033[0m",
        request=request,
    )
    return ConfigRollbackResponseSchema.model_validate(payload)
