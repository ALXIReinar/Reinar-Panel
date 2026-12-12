from typing import Any

from starlette.requests import Request

from template_runner import TemplateClient, TemplateError
from web.sub.config_dir.config import env
from web.sub.config_dir.logger_config import log_event


async def prepare_location_batch(
    client: TemplateClient,
    source: str,
    libraries: str | None,
    batch: list[tuple[int, dict]],
    request: Request,
) -> dict[int, Any]:
    rows = [row for _, row in batch]
    try:
        results = await client.run(
            source,
            'prepare_sub',
            [rows],
            libraries=libraries,
            deadline_seconds=env.template_runner_deadline_seconds,
            batch=True,
        )
    except TemplateError as error:
        detail = f'; детали: {error.detail}' if error.detail else ''
        log_event(
            f'Сбой исполнения скрипта подписки | код: \033[31m{error.code}\033[0m{detail}; локаций: \033[35m{len(batch)}\033[0m',
            request=request,
            level='ERROR',
        )
        return {}
    return {index: value for (index, _), value in zip(batch, results, strict=True)}
