from fastapi import APIRouter, HTTPException, Request

from node_client.api.execute.execute_api import router as execute_router
from node_client.api.proto_core.write_behind_caching_file import CoreBuffersDep
from node_client.api.reinit_api import router as reinit_router
from node_client.api.vitals import router as vitals_router
from node_client.config import env
from node_client.utils.logger_config import log_event
from template_runner import TemplateError

from .node_config.node_config_api import router as node_config_router
from .proto_core.proto_core_users_api import router as proto_core_users_router

main_router = APIRouter(prefix='/api/v1/server')

main_router.include_router(execute_router)
main_router.include_router(node_config_router)
main_router.include_router(proto_core_users_router)
main_router.include_router(reinit_router)
main_router.include_router(vitals_router)


@main_router.get('/node/ping')
async def health_check():
    return {"success": True, "message": "pong", "service": env.node_title, "version": "0.1"}


@main_router.get('/node/template-library-policy')
async def get_template_library_policy(request: Request, core_buffer: CoreBuffersDep) -> dict[str, list[str]]:
    try:
        if core_buffer.runner is None:
            raise TemplateError('unavailable')
        allowed = await core_buffer.runner.allowed_packages(deadline_seconds=env.template_runner_deadline_seconds)
    except TemplateError as error:
        log_event(
            f'Не удалось получить политику библиотек | code: \033[31m{error.code}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=503, detail='Исполнитель шаблонов недоступен') from None
    return {'allowed_packages': allowed}
