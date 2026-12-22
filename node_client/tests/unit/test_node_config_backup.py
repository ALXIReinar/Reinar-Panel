import asyncio
import os
import threading
from pathlib import Path

import pytest

from node_client.api.node_config import handlers


@pytest.mark.asyncio
async def test_backup_and_cleanup_off_event_loop(tmp_path, monkeypatch):
    monkeypatch.setattr(handlers.env, "backup_dir", str(tmp_path))
    monkeypatch.setattr(handlers, "_last_cleanup_time", 0)
    source = tmp_path / "config.json"
    source.write_bytes(b"{}")
    expired = tmp_path / "old.backup"
    expired.touch()
    os.utime(expired, (1, 1))
    threads = []
    copy = handlers.shutil.copy2
    unlink = Path.unlink

    def track_copy(src, dest):
        threads.append(threading.get_ident())
        return copy(src, dest)

    def track_unlink(path):
        threads.append(threading.get_ident())
        unlink(path)

    monkeypatch.setattr(handlers.shutil, "copy2", track_copy)
    monkeypatch.setattr(Path, "unlink", track_unlink)
    backup = await handlers.create_backup(str(source))
    assert await asyncio.to_thread(Path(backup).read_bytes) == b"{}"
    assert not expired.exists()
    assert len(threads) == 2 and threading.get_ident() not in threads
    expired.touch()
    os.utime(expired, (1, 1))
    await handlers.create_backup(str(source))
    assert expired.exists()
