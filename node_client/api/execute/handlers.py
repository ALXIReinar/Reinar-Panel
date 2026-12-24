import asyncio
import copy
import os
import shlex
import signal
import subprocess
from typing import Any

from fastapi import HTTPException
from starlette.requests import Request

from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.sandbox.core_api import call_core_api
from node_client.api.sandbox.script_runner import TemplateScript, invoke_script
from node_client.config import env
from node_client.schemas.execute_schema import MetricsSchema
from node_client.utils.logger_config import log_event
from template_runner import TemplateError


async def _collect_metrics(
    body: MetricsSchema, buffer: CoreBuffersDep, request: Request, local_state: dict, meta: dict
) -> dict[str, Any]:

    source: str | None = None
    raw: Any = None
    first_error: str | None = None

    # 1. Попытка получить метрики через API-скрипт ядра
    api_script = meta.get('api_metrics_script')
    if api_script:
        try:
            log_event(
                f"\033[35m[Metrics]\033[0m Сбор метрик API-скриптом | node_proto_id: \033[33m{body.node_proto_id}\033[0m",
                request=request,
            )
            raw = await call_core_api(api_script, '127.0.0.1', body.metrics_port)
            source = "api"
        except Exception as e:
            first_error = str(e)
            log_event(
                f"\033[35m[Metrics]\033[0m Ошибка API-скрипта сбора метрик | err: {e}",
                request=request,
                level='WARNING',
            )

    # 2. CLI-fallback строго при raw is None
    metrics_command = meta.get('metrics_command')
    if raw is None and metrics_command:
        cli_context = f"metrics_source: \033[34mcli\033[0m; node_proto_id: \033[33m{body.node_proto_id}\033[0m"
        try:
            # Внутри try: кривой шаблон команды ({port} вместо {}) — это 502 с причиной, а не голый 500
            cmd_str = metrics_command.format(body.metrics_port)
            log_event(
                f"\033[35m[Metrics]\033[0m Сбор метрик | {cli_context}",
                request=request,
            )
            # В отдельном потоке: синхронный subprocess.run блокировал бы event loop всего нод-клиента
            # (воркеры буфера, другие запросы) на время команды — до COMMAND_TIMEOUT
            proc_res = await asyncio.to_thread(
                subprocess.run,
                shlex.split(cmd_str),
                capture_output=True,
                text=True,
                timeout=env.command_timeout,
            )
            if proc_res.returncode == 0:
                raw = proc_res.stdout
                source = "cli"
            else:
                cli_err = f"CLI завершилась с кодом {proc_res.returncode}"
                first_error = first_error or cli_err
                log_event(
                    f"\033[35m[Metrics]\033[0m {cli_err} | {cli_context}",
                    request=request,
                    level='WARNING',
                )
        except Exception as e:
            cli_err = f"Ошибка вызова CLI ({type(e).__name__})"
            first_error = first_error or cli_err
            log_event(
                f"\033[35m[Metrics]\033[0m {cli_err} | {cli_context}",
                request=request,
                level='WARNING',
            )

    if raw is None:
        err_msg = first_error or "Метрики не получены (нет доступных скриптов или команд)"
        log_event(
            f"\033[35m[Metrics]\033[0m Не удалось собрать метрики: {err_msg}",
            request=request,
            level='ERROR',
        )
        raise HTTPException(status_code=502, detail={"success": False, "error": err_msg})

    # 3. Парсинг метрик
    parser_func = meta.get('metrics_parser_code')
    if not parser_func:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "error": "Парсер метрик не настроен для данной ноды"},
        )

    try:
        vpn_users = copy.deepcopy(buffer.buffer_storage.get(body.node_proto_id, {}))
        if isinstance(parser_func, TemplateScript):
            parsed_res = await parser_func.parse_metrics(raw, vpn_users, local_state)
        else:
            parsed_res = await invoke_script(parser_func, raw, vpn_users, local_state)

        if isinstance(parsed_res, tuple) and len(parsed_res) == 2:
            traffic_consuming, troubles = parsed_res
            if troubles:
                detail = f": {troubles}" if source == "api" else ""
                log_event(
                    f"\033[35m[Metrics]\033[0m Замечания при парсинге{detail} | "
                    f"metrics_source: \033[34m{source}\033[0m; node_proto_id: \033[33m{body.node_proto_id}\033[0m",
                    request=request,
                    level='WARNING',
                )
        else:
            traffic_consuming = parsed_res

        # source — чем сняты метрики (api/cli); fallback_reason — почему API-скрипт не сработал и взята CLI
        log_event(
            f'\033[35m[Metrics]\033[0m Ответ со статистикой трафика отдан | metrics_source: \033[34m{source}\033[0m; node_proto_id: \033[33m{body.node_proto_id}\033[0m',
            request=request,
        )
        return {
            "success": True,
            "users_traffic": [] if traffic_consuming == {} else traffic_consuming,
            "source": source,
            "fallback_reason": first_error,
        }

    except Exception as e:
        error = str(e) if source == "api" else type(e).__name__
        detail = f" ({e.detail})" if isinstance(e, TemplateError) and e.detail else ""
        log_event(
            f"\033[35m[Metrics]\033[0m Ошибка парсера метрик ({error}{detail}) | metrics_source: \033[34m{source}\033[0m; node_proto_id: \033[33m{body.node_proto_id}\033[0m",
            request=request,
            level='ERROR',
        )
        raise HTTPException(
            status_code=500, detail={"success": False, "error": f"Failed to parse stats: {error}"}
        ) from e


def decode_stream(data: str | bytes | None) -> str:
    if data is None:
        return ''
    if isinstance(data, bytes):
        return data.decode('utf-8', errors='replace')
    return str(data)


def run_shell_with_pgroup_timeout(command: str, timeout: int) -> subprocess.CompletedProcess[str]:
    """Запускает команду без shell (argv через shlex.split) в отдельной группе процессов; при таймауте убивает группу."""
    args = shlex.split(command)
    if not args:
        raise ValueError("Пустая команда")
    try:
        proc = subprocess.Popen(
            args,
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        return subprocess.CompletedProcess(command, 127, '', f'Command not found: {args[0]} ({exc})')
    try:
        out, err = proc.communicate(timeout=timeout)
        return subprocess.CompletedProcess(command, proc.returncode, out, err)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            out, err = proc.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            out, err = '', ''
        raise subprocess.TimeoutExpired(cmd=command, timeout=timeout, output=out, stderr=err) from None
