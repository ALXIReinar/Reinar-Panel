import asyncio  # noqa: I001
from starlette.requests import Request
from fastapi import APIRouter
from starlette.responses import JSONResponse

from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.node_config.handlers import list_backups, node_config_path, resolve_backup_path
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

router = APIRouter(prefix='/node/config', tags=['Config'])


@router.post('/read', summary="Прочитать конфигурационный файл")
async def read_config(body: ConfigReadSchema, buffer: CoreBuffersDep, request: Request):
    """
    Читает содержимое конфигурационного файла на ноде через ConfigWriteBuffer.
    Удаляет список пользователей из ответа (если exclude_users=True, по умолчанию True).
    """
    # Вне try: NodeNotRegisteredError должна дойти до глобального обработчика (428), а не стать 500
    meta = buffer.get_metadata(body.node_proto_id)
    node_config_path(body, meta, request)

    status_code, payload = await buffer.read_config_file(body.node_proto_id, exclude_users=body.exclude_users)
    if status_code != 200:
        return JSONResponse(status_code=status_code, content=payload)
    return ConfigReadResponseSchema.model_validate(payload)


@router.post('/write', summary="Записать конфигурационный файл")
async def write_config(body: ConfigWriteSchema, buffer: CoreBuffersDep, request: Request):
    """
    Записывает содержимое в конфигурационный файл на ноде через ConfigWriteBuffer.
    Переносит список пользователей из старого файла в новый — только если запрошено (transfer_users).
    Создаёт резервную копию перед записью.
    """
    # Вне try: NodeNotRegisteredError должна дойти до глобального обработчика (428), а не стать 500
    meta = buffer.get_metadata(body.node_proto_id)
    node_config_path(body, meta, request)

    status_code, payload = await buffer.write_config_file(
        body.node_proto_id,
        body.content,
        body.tmp_link,
        transfer_users=body.transfer_users,
    )
    if status_code != 200:
        log_event(
            f"Запись конфига отклонена | node_proto_id: \033[33m{body.node_proto_id}\033[0m; status: \033[31m{status_code}\033[0m",
            request=request,
            level='WARNING',
        )
        return JSONResponse(status_code=status_code, content=payload)

    return ConfigWriteResponseSchema.model_validate(payload)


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
    """Читает содержимое выбранного бэкапа через ConfigWriteBuffer (с вырезкой пользователей при exclude_users=True)."""
    meta = buffer.get_metadata(body.node_proto_id)
    file_path = node_config_path(body, meta, request)
    backup_file = await asyncio.to_thread(resolve_backup_path, str(file_path), body.node_proto_id, body.version_id)
    if backup_file is None:
        return JSONResponse(
            status_code=404,
            content={"success": False, "message": "Версия бэкапа не найдена", "path": body.path},
        )

    status_code, payload = await buffer.read_config_file(
        body.node_proto_id,
        exclude_users=body.exclude_users,
        source_file=backup_file,
        error_prefix='Ошибка чтения бэкапа',
        extra_payload={'version_id': body.version_id},
    )
    if status_code != 200:
        return JSONResponse(status_code=status_code, content=payload)
    return ConfigBackupReadResponseSchema.model_validate(payload)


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
