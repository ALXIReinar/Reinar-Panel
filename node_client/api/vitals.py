import asyncio
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep

router = APIRouter(prefix='/node', tags=['Vitals'])


class NodeVitalsSchema(BaseModel):
    success: bool = True
    cpu_pct: float
    ram_pct: float
    ram_used_mb: int
    ram_total_mb: int
    uptime_sec: int
    load_avg: list[float]
    online_peers: int
    vnodes_count: int


def _read_cpu_times() -> tuple[int, int]:
    """Читает суммарные и idle-тики CPU из /proc/stat."""
    try:
        first_line = Path('/proc/stat').read_text(encoding='utf-8').splitlines()[0]
        parts = [int(x) for x in first_line.split()[1:]]
        idle = parts[3] + (parts[4] if len(parts) > 4 else 0)
        return sum(parts), idle
    except Exception:
        return 0, 0


def _read_meminfo() -> tuple[int, int, float]:
    """Читает RAM (used_mb, total_mb, ram_pct) из /proc/meminfo."""
    try:
        info: dict[str, int] = {}
        for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
            if ':' not in line:
                continue
            key, rest = line.split(':', 1)
            tokens = rest.strip().split()
            if tokens:
                info[key] = int(tokens[0])
        total_kb = info.get('MemTotal', 0)
        avail_kb = info.get('MemAvailable', info.get('MemFree', 0))
        used_kb = max(0, total_kb - avail_kb)
        total_mb = total_kb // 1024
        used_mb = used_kb // 1024
        pct = round((used_kb / total_kb) * 100.0, 2) if total_kb > 0 else 0.0
        return used_mb, total_mb, pct
    except Exception:
        return 0, 0, 0.0


def _read_uptime() -> int:
    try:
        raw = Path('/proc/uptime').read_text(encoding='utf-8').split()[0]
        return int(float(raw))
    except Exception:
        return 0


def _read_loadavg() -> list[float]:
    try:
        parts = Path('/proc/loadavg').read_text(encoding='utf-8').split()[:3]
        return [round(float(x), 2) for x in parts]
    except Exception:
        return [0.0, 0.0, 0.0]


async def collect_vitals(buffer: Any) -> dict[str, Any]:
    """Собирает системные виталы сервера и число пиров из буфера нод-клиента."""
    t1, i1 = await asyncio.to_thread(_read_cpu_times)
    await asyncio.sleep(0.05)
    t2, i2 = await asyncio.to_thread(_read_cpu_times)
    delta_total = t2 - t1
    delta_idle = i2 - i1
    cpu_pct = round(((delta_total - delta_idle) / delta_total) * 100.0, 2) if delta_total > 0 else 0.0
    cpu_pct = max(0.0, min(100.0, cpu_pct))

    ram_used_mb, ram_total_mb, ram_pct = await asyncio.to_thread(_read_meminfo)
    uptime_sec = await asyncio.to_thread(_read_uptime)
    load_avg = await asyncio.to_thread(_read_loadavg)

    unique_peers: set[str] = set()
    for users_map in getattr(buffer, 'buffer_storage', {}).values():
        if isinstance(users_map, dict):
            unique_peers.update(str(k) for k in users_map.keys())
    vnodes_count = len(getattr(buffer, 'node_meta', {}))

    return {
        'success': True,
        'cpu_pct': cpu_pct,
        'ram_pct': ram_pct,
        'ram_used_mb': ram_used_mb,
        'ram_total_mb': ram_total_mb,
        'uptime_sec': uptime_sec,
        'load_avg': load_avg,
        'online_peers': len(unique_peers),
        'vnodes_count': vnodes_count,
    }


@router.get('/vitals', response_model=NodeVitalsSchema, summary='Системные виталы физической ноды')
async def get_node_vitals(buffer: CoreBuffersDep):
    return await collect_vitals(buffer)


@router.get('/metrics/prometheus', response_class=PlainTextResponse, summary='Prometheus-метрики ноды')
async def get_prometheus_metrics(buffer: CoreBuffersDep):
    v = await collect_vitals(buffer)
    lines = [
        '# HELP reinar_node_cpu_percent CPU usage percentage',
        '# TYPE reinar_node_cpu_percent gauge',
        f"reinar_node_cpu_percent {v['cpu_pct']}",
        '# HELP reinar_node_ram_percent RAM usage percentage',
        '# TYPE reinar_node_ram_percent gauge',
        f"reinar_node_ram_percent {v['ram_pct']}",
        '# HELP reinar_node_ram_used_bytes RAM used in bytes',
        '# TYPE reinar_node_ram_used_bytes gauge',
        f"reinar_node_ram_used_bytes {v['ram_used_mb'] * 1024 * 1024}",
        '# HELP reinar_node_ram_total_bytes Total RAM in bytes',
        '# TYPE reinar_node_ram_total_bytes gauge',
        f"reinar_node_ram_total_bytes {v['ram_total_mb'] * 1024 * 1024}",
        '# HELP reinar_node_uptime_seconds System uptime in seconds',
        '# TYPE reinar_node_uptime_seconds gauge',
        f"reinar_node_uptime_seconds {v['uptime_sec']}",
        '# HELP reinar_node_online_peers Unique VPN peers across virtual nodes',
        '# TYPE reinar_node_online_peers gauge',
        f"reinar_node_online_peers {v['online_peers']}",
        '# HELP reinar_node_vnodes_count Registered virtual nodes on this host',
        '# TYPE reinar_node_vnodes_count gauge',
        f"reinar_node_vnodes_count {v['vnodes_count']}",
    ]
    return PlainTextResponse('\n'.join(lines) + '\n', media_type='text/plain; version=0.0.4; charset=utf-8')
