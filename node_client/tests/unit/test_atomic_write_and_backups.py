"""TDD-тесты для #10 и #12: атомарная запись без EXDEV, права 0600 на конфигах/state, бэкапы не в /tmp с 0700/0600."""

import asyncio
import os
import stat
from pathlib import Path
from unittest.mock import patch

import pytest

from node_client.api.node_config import handlers
from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer
from node_client.config import Settings


@pytest.mark.asyncio
async def test_write_config_atomic_uses_same_parent_dir_fsync_and_0600(tmp_path):
    """Временный файл создаётся в каталоге цели (исключает EXDEV), вызывается fsync, права итогового файла 0600."""
    target = tmp_path / "xray.json"
    replaced_pairs: list[tuple[Path, Path]] = []
    fsync_called = False

    real_replace = os.replace
    real_fsync = os.fsync

    def track_replace(src, dst):
        replaced_pairs.append((Path(src), Path(dst)))
        return real_replace(src, dst)

    def track_fsync(fd):
        nonlocal fsync_called
        fsync_called = True
        return real_fsync(fd)

    with (
        patch("node_client.api.proto_core.write_behind_caching_file.os.replace", side_effect=track_replace),
        patch("node_client.api.proto_core.write_behind_caching_file.os.fsync", side_effect=track_fsync),
    ):
        await ConfigWriteBuffer._write_config_atomic(str(target), b'{"ok": true}')

    assert len(replaced_pairs) == 1
    src_path, dst_path = replaced_pairs[0]
    assert src_path.parent == target.parent, "tmp-файл должен быть в той же ФС (parent цели), не в /tmp"
    assert dst_path == target
    assert fsync_called is True
    assert target.read_bytes() == b'{"ok": true}'
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


@pytest.mark.asyncio
async def test_write_user_state_atomic_and_0600(tmp_path):
    """Файл .state.json пишется атомарно в ту же директорию с правами 0600."""
    buf = ConfigWriteBuffer()
    cfg = tmp_path / "core.json"
    await buf._write_user_state(str(cfg), {"u1": {"user_uuid": "u1"}}, {"1": 1}, pending=True)
    state_file = tmp_path / "core.json.state.json"
    assert state_file.exists()
    assert stat.S_IMODE(state_file.stat().st_mode) == 0o600


def test_default_backup_dir_not_in_tmp():
    """Дефолтный backup_dir не должен находиться в /tmp."""
    default_dir = Settings.model_fields["backup_dir"].default
    assert isinstance(default_dir, str)
    assert not default_dir.startswith("/tmp")


@pytest.mark.asyncio
async def test_create_backup_enforces_0700_dir_and_0600_file(tmp_path, monkeypatch):
    """Каталог бэкапов получает права 0700, файл бэкапа — 0600 (даже если исходный файл был 0644)."""
    backup_dir = tmp_path / "secure_backups"
    monkeypatch.setattr(handlers.env, "backup_dir", str(backup_dir))
    monkeypatch.setattr(handlers, "_last_cleanup_time", 0)

    src = tmp_path / "xray.json"
    src.write_text('{"secret": "key"}', encoding="utf-8")
    os.chmod(src, 0o644)

    backup_path_str = await handlers.create_backup(str(src), node_proto_id=7)
    backup_path = Path(backup_path_str)
    assert await asyncio.to_thread(backup_path.exists)
    assert stat.S_IMODE((await asyncio.to_thread(backup_dir.stat)).st_mode) == 0o700
    assert stat.S_IMODE((await asyncio.to_thread(backup_path.stat)).st_mode) == 0o600
