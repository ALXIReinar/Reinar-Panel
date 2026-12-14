from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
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
    limit: int = Query(20, ge=1),
    node_proto_id: int | None = Query(None, ge=1, le=2_147_483_647),
    status: int | None = Query(None, ge=1, le=4),
    command: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    """Границы включительные. Даты без часового пояса считаются UTC."""
    if date_from and date_from.tzinfo is None:
        date_from = date_from.replace(tzinfo=UTC)
    if date_to and date_to.tzinfo is None:
        date_to = date_to.replace(tzinfo=UTC)
    if date_from and date_to and date_from > date_to:
        log_event('Неверный период истории команд', request=request, level='WARNING')
        raise HTTPException(400, detail={'success': False, 'message': 'Начало периода позже конца'})
    records = await db.remote_command_history.get_history_all(
        last_id, sort_by, limit, node_proto_id, status, command, date_from, date_to
    )
    log_event(f'Отдали Историю команд | admin_id: \033[31m{request.state.admin_id}\033[0m', request=request)
    return {'records': records}


@router.get('/{record_id}', response_model=CommandDetailResponse)
async def history_detail(record_id: int, db: PgSqlDep, _: JWTCookieDep):
    record = await db.remote_command_history.get_by_id(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Запись истории не найдена'})
    return {'record': record}
