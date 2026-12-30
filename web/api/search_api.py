from fastapi import APIRouter, Query
from starlette.requests import Request

from web.data.postgres import PgPoolDep, PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.search_schema import GlobalSearchResponse
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/search', tags=['Global Search'])


@router.get('', response_model=GlobalSearchResponse, summary='Объединённый поиск для Command Palette (Ctrl+K)')
async def global_search(
    request: Request,
    db: PgSqlDep,
    pool: PgPoolDep,
    _: JWTCookieDep,
    q: str = Query(..., min_length=1, max_length=100),
    limit: int = Query(5, ge=1, le=20),
):
    cleaned = q.strip()
    if not cleaned:
        return {'success': True, 'instances': [], 'nodes': [], 'users': [], 'plans': [], 'templates': []}
    result = await db.search.search_all(pool, cleaned, limit)
    log_event(
        f'Выполнен глобальный поиск | q: \033[36m{cleaned[:32]}\033[0m; limit: \033[33m{limit}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, **result}
