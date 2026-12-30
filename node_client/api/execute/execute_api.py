import asyncio  # noqa: I001
import copy
import subprocess
from hashlib import sha256
from uuid import uuid4
from fastapi import APIRouter, HTTPException, Request

from node_client.api.execute.handlers import _collect_metrics, decode_stream, run_shell_with_pgroup_timeout
from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.sandbox.script_runner import TemplateScript
from node_client.config import env
from node_client.schemas.execute_schema import (
    ExecuteCommandSchema,
    ExecuteResponseSchema,
    MetricsBatch,
    MetricsSchema,
)

router = APIRouter(prefix='/node', tags=['Execute'])


@router.post('/execute', summary="Выполнить команду на ноде", response_model=ExecuteResponseSchema)
def execute_command(body: ExecuteCommandSchema):
    """
    Выполняет команду на ноде в отдельной группе процессов.
    При превышении timeout убивает всю группу и возвращает HTTP 200 с timed_out=True и накопленным stdout/stderr.
    """
    try:
        result = run_shell_with_pgroup_timeout(body.command, env.command_timeout)
        return ExecuteResponseSchema(
            success=result.returncode == 0,
            stdout=result.stdout,
            stderr=result.stderr,
            exit_code=result.returncode,
            command=body.command,
            timed_out=False,
            message=None,
        )
    except subprocess.TimeoutExpired as exc:
        return ExecuteResponseSchema(
            success=False,
            stdout=decode_stream(exc.stdout),
            stderr=decode_stream(exc.stderr),
            exit_code=-1,
            command=body.command,
            timed_out=True,
            message=f"Команда превысила timeout ({env.command_timeout}s)",
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "message": f"Ошибка выполнения команды: {str(e)}", "command": body.command},
        ) from e


@router.post('/metrics/v2', response_model=MetricsBatch)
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
        node_id = body.node_proto_id
        meta = buffer.get_metadata(node_id)
        if body.dry_run:
            state = copy.deepcopy(buffer.local_state.get(node_id, {}))
            result = await _collect_metrics(body, buffer, request, state, meta)
            result['batch_id'] = uuid4().hex
            result['previous_ack'] = body.ack
            return MetricsBatch.model_validate(result).model_dump()

        saved = buffer.metrics_pending.get(node_id)
        saved_generation = saved[0] if saved else None
        if saved and body.ack != saved[1]['batch_id']:
            # Пустую базовую порцию первого запуска после рестарта перепривязываем на ack воркера.
            if saved[1]['previous_ack'] is None and not saved[1]['users_traffic'] and body.ack is not None:
                saved = None
            else:
                return saved[1]

        parser = meta.get('metrics_parser_code')
        source = parser.source if isinstance(parser, TemplateScript) else ''
        generation = sha256(f'{body.metrics_port}:{source}'.encode()).hexdigest()
        # Изменения парсера публикуются только после успешной проверки всей порции.
        state = (
            {}
            if saved_generation is not None and saved_generation != generation
            else copy.deepcopy(buffer.local_state.get(node_id, {}))
        )
        result = await _collect_metrics(body, buffer, request, state, meta)
        result['batch_id'] = uuid4().hex
        result['previous_ack'] = body.ack
        response = MetricsBatch.model_validate(result).model_dump()
        buffer.local_state[node_id] = state
        buffer.metrics_pending[node_id] = generation, response
        return response
