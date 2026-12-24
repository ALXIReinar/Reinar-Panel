from contextlib import asynccontextmanager  # noqa: I001

import uvicorn
from aiohttp import ClientSession, ClientTimeout
from arq import create_pool as create_arq_pool
from asyncpg import create_pool
from fastapi import FastAPI
from redis.asyncio import Redis
from starlette.middleware.cors import CORSMiddleware

from template_runner.client import TemplateClient
from web.api import main_router
from web.api.middleware import ASGILoggingMiddleware, AuthUXASGIMiddleware
from web.config_dir.config import env, pool_settings, redis_settings, get_arq_redis_settings, get_arq_worker_settings
from web.utils.anything import node_client_headers


@asynccontextmanager
async def lifespan(web_app):
    """Lifecycle manager для FastAPI"""

    "Соединение с БД"
    web_app.state.pg_pool = await create_pool(**pool_settings)

    "AioHttp для взаимодействия с Нодами"
    web_app.state.cmd_center_aiohttp = ClientSession(
        timeout=ClientTimeout(total=30.0),
        headers=node_client_headers(),
    )

    "Соедиение с Redis"
    web_app.state.redis = Redis(**redis_settings)
    "ARQ пул для фоновых задач"
    web_app.state.arq_pool = await create_arq_pool(get_arq_redis_settings(), **get_arq_worker_settings())
    web_app.state.template_runner = TemplateClient(env.template_runner_socket)
    try:
        yield
    finally:
        await web_app.state.template_runner.aclose()
        await web_app.state.pg_pool.close()
        await web_app.state.cmd_center_aiohttp.close()
        await web_app.state.redis.aclose()
        await web_app.state.arq_pool.close()


app = FastAPI(
    # docs_url='/api/docs',
    # openapi_url='/api/openapi.json',
    lifespan=lifespan,
)

app.include_router(main_router)


"Миддлвари (LIFO: последняя добавленная выполняется первой)"
app.add_middleware(AuthUXASGIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[f"http://127.0.0.1:{env.uvicorn_port}", f"http://localhost:{env.uvicorn_port}", env.domain],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)
app.add_middleware(ASGILoggingMiddleware)

if __name__ == '__main__':
    # uvicorn.run('web.main:app', host="0.0.0.0", port=env.uvicorn_port, log_config=None, workers=env.uvicorn_workers)
    uvicorn.run(
        'web.main:app',
        proxy_headers=False,  # Сохраняем адрес соединения. X-Forwarded-For разбирает middleware.
        host="0.0.0.0",  # Так как используется "network_mode: host", 0.0.0.0 будет принимать любые соединения
        port=env.uvicorn_port,
        workers=env.uvicorn_workers,
    )
