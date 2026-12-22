from fastapi import APIRouter, HTTPException
from starlette.requests import Request

from web.data.postgres import PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.cores_schema import CoreCreatedResponseSchema, CoreCreateSchema, CoresResponseSchema
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/cores', tags=['VPN Cores'])


@router.get('', response_model=CoresResponseSchema)
async def list_cores(request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Справочник VPN-ядер для фильтров, селектов и бейджей."""
    cores = await db.nodes_cores.get_all()
    log_event(
        f'Отдали список VPN-ядер | count: \033[32m{len(cores)}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'cores': cores}


@router.post('', status_code=201, response_model=CoreCreatedResponseSchema)
async def create_core(body: CoreCreateSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Создать пользовательское VPN-ядро."""
    core = await db.nodes_cores.create(body.slug, body.title)
    if core is None:
        log_event(
            f'Конфликт slug VPN-ядра | slug: \033[33m{body.slug}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409,
            detail={'success': False, 'message': 'Ядро с таким slug уже существует'},
        )

    log_event(
        f'Создано VPN-ядро | core_id: \033[32m{core["id"]}\033[0m; slug: \033[36m{body.slug}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'core': core}
