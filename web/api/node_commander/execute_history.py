from typing import Literal

from fastapi import APIRouter, HTTPException
from starlette.requests import Request

from web.data.postgres import PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.node_commander_schema import CommandDetailResponse, CommandHistoryResponseSchema
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/cmd_center/history', tags=['Command Center History'])


@router.get('/all', response_model=CommandHistoryResponseSchema)
async def exec_history_all(
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    last_id: int | None = None,
    sort_by: Literal['asc', 'desc'] = 'desc',
    limit: int = 20,
):
    records = await db.remote_command_history.get_history_all(last_id, sort_by, limit)
    log_event(f'Отдали Историю команд | admin_id: \033[31m{request.state.admin_id}\033[0m')
    return {'records': records}


@router.get('/{record_id}', response_model=CommandDetailResponse)
async def history_detail(record_id: int, db: PgSqlDep, _: JWTCookieDep):
    record = await db.remote_command_history.get_by_id(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Запись истории не найдена'})
    return {'record': record}
