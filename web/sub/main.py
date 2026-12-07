from contextlib import asynccontextmanager

import uvicorn
from aiohttp import ClientSession
from arq import create_pool as create_arq_pool
from asyncpg import create_pool
from fastapi import FastAPI
from redis.asyncio import Redis

from node_client.template_runtime.client import TemplateClient
from web.sub.api import main_router
from web.sub.api.tg_routing import tg_router
from web.sub.config_dir.config import (
    env,
    get_arq_redis_settings,
    get_arq_worker_settings,
    pool_settings,
    redis_settings,
)


@asynccontextmanager
async def lifespan(web_app: FastAPI):
    """"""
    "Соединение с БД"
    web_app.state.pg_pool = await create_pool(**pool_settings)

    "AioHttp для Робокассы"
    web_app.state.robo_aiohttp = ClientSession()

    "Соедиение с Redis"
    web_app.state.redis = Redis(**redis_settings)

    "ARQ пул для фоновых задач"
    web_app.state.arq_pool = await create_arq_pool(get_arq_redis_settings(), **get_arq_worker_settings())
    template_client = TemplateClient(env.template_runner_socket)
    web_app.state.template_client = template_client
    try:
        yield
    finally:
        await template_client.aclose()
        await web_app.state.pg_pool.close()
        await web_app.state.robo_aiohttp.close()
        await web_app.state.redis.aclose()
        await web_app.state.arq_pool.close()


app = FastAPI(
    lifespan=lifespan,
    response_model=env.post_processing_responses,
    response_model_exclude_unset=env.post_processing_responses,
)

app.include_router(main_router)
app.include_router(tg_router)


if __name__ == '__main__':
    # uvicorn.run('web.sub.main:app', log_config=None, host="0.0.0.0", port=env.uvicorn_port, workers=env.uvicorn_workers)
    uvicorn.run('web.sub.main:app', host="0.0.0.0", port=env.uvicorn_port, workers=env.uvicorn_workers)
