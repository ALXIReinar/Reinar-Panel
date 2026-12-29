from typing import Literal

from asyncpg import ForeignKeyViolationError, UniqueViolationError
from fastapi import APIRouter, HTTPException, Query
from starlette.requests import Request

from web.config_dir.config import ArqDep
from web.data.postgres import PgSqlDep
from web.data.sql_queries.sub_plans_sql import OfferNotFoundError
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.response_schema import MessageResponse
from web.schemas.sub_plan_schema import (
    OfferCreate,
    OfferCreated,
    OfferDeleted,
    PlanCreated,
    PlanLocationsUpdated,
    PlanUpdated,
    SubPlanCreateSchema,
    SubPlanResponseSchema,
    SubPlansResponseSchema,
    SubPlanUpdateSchema,
    SubPlanVnodesSetSchema,
)
from web.utils.anything import CoreProtoActions
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/subscriptions/plans', tags=['Subscription Plans'])


@router.post('/create', response_model=PlanCreated)
async def create_sub_plan(body: SubPlanCreateSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Создание группы подписок"""
    plan_id = await db.sub_plans.create(body.title)
    if not plan_id:
        log_event(
            f'Подписка с таким названием уже существует | plan_name: \033[32m{body.title}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409, detail={'success': False, 'message': 'Подписка с таким именем уже существует'}
        )

    log_event(
        f'Группа подписок создана | plan_id: \033[32m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'message': 'Группа подписок создана', 'plan': plan_id}


@router.post('/{plan_id}/offers', status_code=201, response_model=OfferCreated)
async def create_offer(plan_id: int, body: OfferCreate, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Создание ценового предложения тарифа."""
    try:
        offer_id = await db.sub_plans.create_offer(plan_id, body)
        if offer_id is None:
            log_event(
                f'Группа подписок не найдена | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(status_code=404, detail={'success': False, 'message': 'Группа подписок не найдена'})
    except ForeignKeyViolationError as exc:
        log_event(
            f'Группа подписок не найдена | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=404, detail={'success': False, 'message': 'Группа подписок не найдена'}
        ) from exc
    except UniqueViolationError as exc:
        log_event(
            f'Позиция активного предложения занята | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409, detail={'success': False, 'message': 'Позиция активного предложения занята'}
        ) from exc

    log_event(
        f'Предложение создано | plan_id: \033[32m{plan_id}\033[0m; offer_id: \033[36m{offer_id}\033[0m',
        request=request,
    )
    return {'success': True, 'offer_id': offer_id}


@router.delete('/{plan_id}/offers/{offer_id}', response_model=OfferDeleted)
async def delete_offer(plan_id: int, offer_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Удаление предложения тарифа. Условия принятых заказов остаются в pay_orders."""
    try:
        deleted = await db.sub_plans.delete_offer(plan_id, offer_id)
    except ForeignKeyViolationError as exc:
        log_event(
            f'Предложение используется | plan_id: \033[31m{plan_id}\033[0m; offer_id: \033[31m{offer_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=409, detail={'success': False, 'message': 'Предложение используется'}) from exc
    if not deleted:
        log_event(
            f'Предложение не найдено | plan_id: \033[31m{plan_id}\033[0m; offer_id: \033[31m{offer_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Предложение не найдено'})

    log_event(
        f'Предложение удалено | plan_id: \033[32m{plan_id}\033[0m; offer_id: \033[36m{offer_id}\033[0m',
        request=request,
    )
    return {'success': True}


@router.put('/{plan_id}', response_model=PlanUpdated)
async def update_sub_plan(plan_id: int, body: SubPlanUpdateSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Атомарное обновление плана и его предложений. При пропуске offers меняется только план.

    Для лимитов traffic_limit_day_mb и traffic_limit_mb допустимы также прежние имена
    traffic_limit_day и traffic_limit_total. Пропуск сохраняет лимит, null или -1 снимает его.
    """
    # Обновляем основные поля группы
    try:
        offers_upd_count = await db.sub_plans.update(plan_id, body)
    except OfferNotFoundError as exc:
        log_event(
            f'Предложение не найдено в группе подписок | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=404, detail={'success': False, 'message': 'Предложение не найдено в группе подписок'}
        ) from exc
    except UniqueViolationError as exc:
        log_event(
            f'Название или позиция уже заняты | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409, detail={'success': False, 'message': 'Название или позиция уже заняты'}
        ) from exc
    if offers_upd_count is None:
        log_event(
            f'Группа подписок не найдена | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Группа подписок не найдена'})
    log_event(
        f'Группа подписок обновлена | plan_id: \033[32m{plan_id}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': 'Группа подписок обновлена',
        "offer_update_count": offers_upd_count,
    }


@router.delete('/{plan_id}', response_model=MessageResponse)
async def delete_sub_plan(plan_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Удаление группы подписок с сохранением связей"""
    log_event(
        f'Удаление группы подписок | plan_id: \033[35m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    await db.sub_plans.delete(plan_id)

    log_event(
        f'Группа подписок удалена | plan_id: \033[32m{plan_id}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
        level='WARNING',
    )
    return {'success': True, 'message': 'Группа подписок удалена'}


@router.get('/all', response_model=SubPlansResponseSchema)
async def get_all_sub_plans(
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    limit: int = 20,
    offset: int = 0,
    order_by: Literal['position', 'is_active', 'id'] = Query('position'),
    order_dir: Literal['asc', 'desc'] = Query('asc'),
):
    """
    Получить список всех групп подписок

    !Добавить флаг-возможность скрывать настройки конфига от пользователя!
    """
    plans = await db.sub_plans.all(limit, offset, order_by=order_by, order_dir=order_dir)
    log_event(
        f'Отдали список групп подписок | plans_len: \033[32m{len(plans)}\033[0m; order_by: \033[36m{order_by}\033[0m; order_dir: \033[35m{order_dir}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'plans': plans}


@router.get('/{plan_id}', response_model=SubPlanResponseSchema)
async def get_sub_plan(plan_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    """Получить одну группу подписок с привязанными виртуальными нодами"""
    plan = await db.sub_plans.get_by_id(plan_id)

    if not plan:
        log_event(
            f"Не нашли группу подписок | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail='Группа подписок не найдена')

    log_event(
        f'Отдали группу подписок | plan_id: \033[32m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'plan': plan}


@router.put('/{plan_id}/locations', response_model=PlanLocationsUpdated)
async def edit_vnodes_loadout(
    plan_id: int, body: SubPlanVnodesSetSchema, request: Request, db: PgSqlDep, _: JWTCookieDep, arq: ArqDep
):
    """
    Работаем от оутбокс айди.
    1. В эндпоинте выбираются все пользователи тарифного плана, фиксируются.
    2. В фон летят айди-метки
    3. В фоне всё распихивается как надо
    """
    changes = await db.sub_plans.edit_vnodes_set(plan_id, body.add_vnodes, body.remove_vnodes)
    if changes is None:
        log_event(
            f'Группа подписок не найдена | plan_id: \033[31m{plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Группа подписок не найдена'})
    attached, detached = changes
    add_job, del_job = None, None

    # Редачим связки локаций(виртуальные ноды) с тарифным планом
    if attached:
        try:
            job = await arq.enqueue_job('pointed_bulk_action', attached, CoreProtoActions.word_add)
            add_job = job.job_id if job is not None else None
            log_event(
                f"Закинули в фон вставку впн-пользователей на новые ноды(локации) | sub_plan_id: \033[35m{plan_id}\033[0m; job_id: \033[31m{add_job}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
                request=request,
            )
        except Exception as exc:
            log_event(
                f"Сбой постановки задачи ARQ после коммита (locations/add): изменения зафиксированы, доставка через outbox | sub_plan_id: \033[35m{plan_id}\033[0m; error: \033[31m{repr(exc)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m",
                request=request,
                level='ERROR',
            )

    if detached:
        try:
            job = await arq.enqueue_job('pointed_bulk_action', detached, CoreProtoActions.word_delete)
            del_job = job.job_id if job is not None else None
            log_event(
                f"Закинули в фон удаление впн-пользователей с только что удалённых локаций | sub_plan_id: \033[36m{plan_id}\033[0m; job_id: \033[31m{del_job}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
                request=request,
            )
        except Exception as exc:
            log_event(
                f"Сбой постановки задачи ARQ после коммита (locations/delete): изменения зафиксированы, доставка через outbox | sub_plan_id: \033[36m{plan_id}\033[0m; error: \033[31m{repr(exc)}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m",
                request=request,
                level='ERROR',
            )

    return {
        "success": True,
        "attach_job_id": add_job,
        "detach_job_id": del_job,
        "attache_job_id": add_job,
        "detache_job_id": del_job,
    }
