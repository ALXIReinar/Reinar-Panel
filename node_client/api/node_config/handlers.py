import asyncio
import os
import shutil
import stat
import time
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from starlette.requests import Request

from node_client.config import env
from node_client.schemas.node_config_schema import (
    ConfigBackupReadRequestSchema,
    ConfigBackupsRequestSchema,
    ConfigReadSchema,
    ConfigRollbackRequestSchema,
    ConfigWriteSchema,
)
from node_client.utils.logger_config import log_event

_last_cleanup_time = 0


def _backup_dir() -> Path:
    return Path(env.backup_dir)


async def create_backup(filepath: str, node_proto_id: int | None = None) -> str:
    """
    Создаёт резервную копию файла конфигурации.

    Args:
        filepath: Путь к файлу конфигурации
        node_proto_id: Опциональный ID виртуальной ноды для исключения коллизий имён

    Returns:
        Путь к созданному бэкапу (или пустая строка, если файл не существует)
    """
    backup = await asyncio.to_thread(_copy_backup, filepath, node_proto_id)
    if backup:
        await cleanup_old_backups_throttled()
    return backup


def _copy_backup(filepath: str, node_proto_id: int | None = None) -> str:
    backup_dir = _backup_dir()
    backup_dir.mkdir(parents=True, exist_ok=True, mode=stat.S_IRWXU)
    os.chmod(backup_dir, stat.S_IRWXU)

    source_path = Path(filepath)
    if not source_path.exists():
        return ""

    timestamp_ms = int(time.time() * 1000)
    prefix = f"np{node_proto_id}_" if node_proto_id is not None else ""
    backup_name = f"{prefix}{source_path.name}_{timestamp_ms}.backup"
    backup_path = backup_dir / backup_name

    # Копируем файл с сохранением метаданных и ограничиваем права до 0600
    shutil.copy2(filepath, backup_path)
    os.chmod(backup_path, 0o600)

    return str(backup_path)


def _allowed_backup_prefixes(filepath: str, node_proto_id: int) -> tuple[str, str]:
    base_name = Path(filepath).name
    return (f"np{node_proto_id}_{base_name}_", f"{base_name}_")


def _list_backups_sync(filepath: str, node_proto_id: int) -> list[dict]:
    backup_dir = _backup_dir()
    if not backup_dir.exists():
        return []
    prefixes = _allowed_backup_prefixes(filepath, node_proto_id)
    candidates = [
        p for p in backup_dir.iterdir() if p.is_file() and p.name.endswith(".backup") and p.name.startswith(prefixes)
    ]
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    items: list[dict] = []
    for backup_file in candidates[: env.backup_max_list]:
        try:
            st = backup_file.stat()
            items.append(
                {
                    'version_id': backup_file.name,
                    'filename': backup_file.name,
                    'created_at': datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
                    'size_bytes': int(st.st_size),
                }
            )
        except Exception as exc:
            log_event(f"Ошибка чтения метаданных бэкапа {backup_file.name}: {exc}", level='WARNING')
    return items


async def list_backups(filepath: str, node_proto_id: int) -> list[dict]:
    """Возвращает список метаданных доступных бэкапов конфига (diff строится на фронте)."""
    return await asyncio.to_thread(_list_backups_sync, filepath, node_proto_id)


def resolve_backup_path(filepath: str, node_proto_id: int, version_id: str) -> Path | None:
    """Безопасно проверяет и возвращает путь к выбранному бэкапу внутри backup_dir."""
    if not version_id or Path(version_id).name != version_id or not version_id.endswith(".backup"):
        return None
    if not version_id.startswith(_allowed_backup_prefixes(filepath, node_proto_id)):
        return None
    backup_dir = _backup_dir()
    if not backup_dir.exists():
        return None
    backup_root = backup_dir.resolve()
    candidate = (backup_dir / version_id).resolve()
    if candidate.parent != backup_root or not candidate.is_file():
        return None
    return candidate


async def cleanup_old_backups_throttled():
    """Очистка с throttling - не чаще раза в backup_cleanup_interval_seconds."""
    global _last_cleanup_time

    current_time = time.time()
    if current_time - _last_cleanup_time < env.backup_cleanup_interval_seconds:
        return

    _last_cleanup_time = current_time
    await cleanup_old_backups()


async def cleanup_old_backups():
    """Удаляет бэкапы старше backup_retention_days дней."""
    await asyncio.to_thread(_cleanup_old_backups)


def _cleanup_old_backups():
    backup_dir = _backup_dir()
    if not backup_dir.exists():
        return

    cutoff_time = time.time() - (env.backup_retention_days * 86400)
    deleted_count = 0

    for backup_file in backup_dir.glob("*.backup"):
        try:
            if backup_file.stat().st_mtime < cutoff_time:
                backup_file.unlink()
                deleted_count += 1
        except Exception as e:
            log_event(f"Ошибка при удалении бэкапа {backup_file}: {e}", level='WARNING')

    if deleted_count > 0:
        log_event(f"Удалено старых бэкапов: {deleted_count}", level='INFO')


def node_config_path(
    body: ConfigReadSchema
    | ConfigWriteSchema
    | ConfigBackupsRequestSchema
    | ConfigBackupReadRequestSchema
    | ConfigRollbackRequestSchema,
    meta: dict,
    request: Request,
) -> Path:
    filepath = meta['filepath']
    if body.path != filepath:
        log_event(
            f'Путь конфига не совпадает с метаданными ноды | node_proto_id: \033[33m{body.node_proto_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=400,
            detail={'success': False, 'message': 'Путь к конфигу не совпадает с метаданными ноды'},
        )
    return Path(filepath)
