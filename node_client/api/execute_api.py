import asyncio  # noqa: I001
import copy
import shlex
import subprocess
from typing import Any
from fastapi import APIRouter, HTTPException, Request

from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.sandbox.core_api import call_core_api
from node_client.api.sandbox.script_runner import TemplateScript, invoke_script
from node_client.config import env
from node_client.schemas.execute_schema import (
    ExecuteCommandSchema,
    ExecuteResponseSchema,
    MetricsSchema,
)
from node_client.utils.logger_config import log_event
from template_runner.protocol import TemplateError

router = APIRouter(prefix='/node', tags=['Execute'])


@router.post('/execute', summary="Выполнить команду на ноде")
def execute_command(body: ExecuteCommandSchema):
    """
    Выполняет команду на ноде через subprocess.
    Timeout: 30 секунд по умолчанию
    """
    try:
        result = subprocess.run(
            body.command,
            # Эндпоинт намеренно выполняет shell-команды: админка шлёт только команды из whitelist_commands,
            # доступ к нод-клиенту — только из приватной сети (OnlyAdminAccessMiddleware)
            shell=True,  # nosemgrep
            capture_output=True,
            text=True,
            timeout=env.command_timeout,
        )
        return ExecuteResponseSchema(
            success=result.returncode == 0,
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.returncode,
            command=body.command,
        )
    except subprocess.TimeoutExpired:
        raise HTTPException(
            status_code=408,
            detail={
                "success": False,
                "message": f"Команда превысила timeout ({env.command_timeout}s)",
                "command": body.command,
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "message": f"Ошибка выполнения команды: {str(e)}", "command": body.command},
        )


@router.post('/metrics')
async def get_metrics(
    body: MetricsSchema,
    buffer: CoreBuffersDep,
    request: Request,
):
    """
    Сбор и парсинг метрик с впн-ядра виртуальной ноды.
    Все служебные данные (скрипты, команды) берутся из метаданных ноды.
    """
    async with buffer.metrics_locks.setdefault(body.node_proto_id, asyncio.Lock()):
        return await _collect_metrics(body, buffer, request)


async def _collect_metrics(body: MetricsSchema, buffer: CoreBuffersDep, request: Request) -> dict[str, Any]:
    meta = buffer.get_metadata(body.node_proto_id)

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
        local_state = buffer.local_state.get(body.node_proto_id, {})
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
            "users_traffic": traffic_consuming,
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
