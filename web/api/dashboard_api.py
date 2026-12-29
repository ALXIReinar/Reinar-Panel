from typing import Literal

from fastapi import APIRouter, Query, Request

from web.data.postgres import PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.dashboard_schema import DashboardSummary, OrdersResponse, OutboxResponse
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private', tags=['Сводка и диагностика'])


@router.get('/dashboard/summary', response_model=DashboardSummary)
async def dashboard_summary(request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Оплаченные заказы за сутки учитываются по времени создания заказа."""
    summary = await db.dashboard.summary()
    log_event(f'Отдали сводку | admin_id: \033[32m{request.state.admin_id}\033[0m', request=request)
    return summary


@router.get('/orders/all', response_model=OrdersResponse)
async def get_orders(
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    last_id: int | None = Query(None, ge=1, le=2**63 - 1),
    limit: int = Query(50, ge=1, le=200),
):
    """Заказы по убыванию ID. Стоимость в копейках."""
    orders = await db.dashboard.orders(last_id, limit)
    log_event(f'Отдали заказы | admin_id: \033[32m{request.state.admin_id}\033[0m', request=request)
    return {'orders': orders}


@router.get('/outbox/all', response_model=OutboxResponse)
async def get_outbox(
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    last_id: int | None = Query(None, ge=1, le=2**63 - 1),
    limit: int = Query(50, ge=1, le=200),
    user_sub_id: int | None = Query(None, ge=1),
    node_proto_id: int | None = Query(None, ge=1),
    operation: int | None = Query(None, ge=1, le=2),
    is_retried: bool | None = Query(None),
    sort_dir: Literal['asc', 'desc'] = Query('asc'),
):
    """События, ожидающие обработки, с фильтрами и направлением сортировки по ID."""
    events = await db.dashboard.outbox(
        last_id,
        limit,
        user_sub_id=user_sub_id,
        node_proto_id=node_proto_id,
        operation=operation,
        is_retried=is_retried,
        sort_dir=sort_dir,
    )
    log_event(
        f'Отдали очередь синхронизации | count: \033[36m{len(events)}\033[0m; sort_dir: \033[35m{sort_dir}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'events': events}
