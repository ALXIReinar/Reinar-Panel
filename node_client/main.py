import uvicorn  # noqa: I001
from contextlib import asynccontextmanager
from aiohttp import ClientSession, ClientTimeout
from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import JSONResponse

from node_client.api import main_router
from node_client.api.middleware import OnlyAdminAccessMiddleware
from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer
from node_client.config import env
from node_client.exceptions import NodeNotRegisteredError, NodeStateCorruptedError
from template_runner.client import TemplateClient


@asynccontextmanager
async def lifespan(web_app: FastAPI):
    """"""
    "Глобальные объекты на всё время жизни нод-клиента: буфер записи и HTTP-сессия к админке"
    runner = TemplateClient(env.template_runner_socket)
    web_app.state.core_buffer = ConfigWriteBuffer(
        max_batch=env.write_buffer_size, timeout=env.write_buffer_interval, runner=runner
    )
    web_app.state.admin_aiohttp = ClientSession(timeout=ClientTimeout(total=30))

    try:
        "Запрашиваем данные у админки и регистрируем все виртуальные ноды"
        # Внутри try: при ошибке инициализации воркеры уже зарегистрированных нод и сессия всё равно закрываются
        await web_app.state.core_buffer.phys_node_sys_init(web_app.state.admin_aiohttp)
        yield
    finally:
        try:
            await web_app.state.core_buffer.stop()
        finally:
            await runner.aclose()
            await web_app.state.admin_aiohttp.close()


app = FastAPI(lifespan=lifespan)

app.include_router(main_router)
app.add_middleware(OnlyAdminAccessMiddleware)


@app.exception_handler(NodeNotRegisteredError)
async def node_not_registered_handler(request: Request, exc: NodeNotRegisteredError):
    """Глобальный обработчик: нода не зарегистрирована → 428 Precondition Required"""
    return JSONResponse(
        status_code=428,
        content={
            "success": False,
            "message": "нода не зарегистрирована в нод-клиенте, выполните реинициализацию",
            "node_proto_id": exc.node_proto_id,
        },
    )


@app.exception_handler(NodeStateCorruptedError)
async def node_state_corrupted_handler(request: Request, exc: NodeStateCorruptedError):
    """Глобальный обработчик: повреждён .state.json ноды → 503 Service Unavailable"""
    return JSONResponse(
        status_code=503,
        content={
            "success": False,
            "message": f"Состояние ноды повреждено ({exc.reason}), мутации заблокированы",
            "node_proto_id": exc.node_proto_id,
        },
    )


if __name__ == '__main__':
    uvicorn.run('node_client.main:app', host=env.node_bind_host, port=env.node_port, workers=1)
