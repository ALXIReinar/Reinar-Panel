from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from starlette.requests import Request

from web.api.users.handlers import put_to_arq_bg_bulk, put_to_arq_bg_single
from web.config_dir.config import ArqDep
from web.data.postgres import PgSqlDep
from web.schemas.cookie_settings_schema import JWTCookieDep
from web.schemas.response_schema import MessageResponse
from web.schemas.user_schema import (
    BulkAssignPlanResponse,
    BulkAssignPlanSchema,
    CreatedUsersResponseSchema,
    SubscriptionBulkAction,
    SubscriptionsUpdated,
    UserBulkCreateSchema,
    UserBulkDeleteSchema,
    UserBulkUpdateSchema,
    UserResponseSchema,
    UsersDeleted,
    UsersResponseSchema,
    UserSubsUpdateSchema,
    UsersUpdated,
    UserUpdateSchema,
)
from web.utils.anything import CoreProtoActions
from web.utils.logger_config import log_event

router = APIRouter(prefix='/private/users', tags=['Users Management'])


@router.get('/all', response_model=UsersResponseSchema)
async def get_users(
    request: Request,
    db: PgSqlDep,
    _: JWTCookieDep,
    last_id: int | None = None,
    sort_by: Literal['asc', 'desc'] = 'desc',
    order_by: Literal['id', 'traffic', 'expire_date', 'registered_at'] = 'id',
    limit: int = Query(50, ge=1),
    offset: int = Query(0, ge=0),
    search: str | None = None,
    online_status: int | None = Query(None, ge=1, le=3),
    sub_plan_id: int | None = Query(None, ge=1, le=2_147_483_647),
    is_active: bool | None = None,
    is_limited: bool | None = None,
):
    """Получить список пользователей с пагинацией и серверной сортировкой."""
    total, users = await db.users.all(
        last_id,
        sort_by,
        limit,
        search,
        online_status,
        sub_plan_id,
        is_active,
        is_limited,
        order_by=order_by,
        offset=offset,
    )
    log_event(
        f'Отдали пользователей | records: {len(users)}; order_by: \033[36m{order_by}\033[0m; sort_by: \033[32m{sort_by}\033[0m; last_id: \033[35m{last_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'users': users, 'total': total}


@router.get('/{user_id}', response_model=UserResponseSchema)
async def get_user(user_id: int, request: Request, db: PgSqlDep, _: JWTCookieDep):
    user, subs = await db.users.get_by_id(user_id)
    if not user:
        log_event(
            f'Не удалось найти пользователя | user_id: \033[32m{user_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Пользователь не найден'})

    log_event(
        f'Выдали Extent Юзера | user_id: \033[32m{user_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {'success': True, 'user': user, 'subscriptions': subs}


@router.post('/bulk/add', response_model=CreatedUsersResponseSchema)
async def bulk_create_users(body: UserBulkCreateSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep):
    """Bulk создание пользователей с опциональной выдачей подписки (F-16)."""
    log_event(
        f'Bulk create пользователей | users_len: {len(body.users)}; sub_plan_id: \033[35m{body.sub_plan_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    users_data = [user.model_dump() for user in body.users]
    created_users = await db.users.bulk_create(users_data)

    assigned_count = 0
    job_ids = None
    if body.sub_plan_id is not None and created_users:
        try:
            assigned_count, event_ids = await db.users.bulk_assign_plan(
                [row['id'] for row in created_users],
                body.sub_plan_id,
                offer_id=body.offer_id,
                ttl_days=body.ttl_days,
                note=body.note,
            )
        except LookupError as exc:
            log_event(
                f'План или оффер не найден при bulk/add | error: \033[31m{exc}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
                request=request,
                level='WARNING',
            )
            raise HTTPException(status_code=404, detail={'success': False, 'message': str(exc)}) from exc
        if event_ids:
            try:
                job_ids = await put_to_arq_bg_bulk(arq, event_ids, CoreProtoActions.word_add)
            except Exception as exc:
                log_event(
                    f'Сбой постановки задачи ARQ после коммита (bulk/add): изменения зафиксированы, доставка через outbox | error: \033[31m{repr(exc)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
                    request=request,
                    level='ERROR',
                )

    log_event(
        f'Создано пользователей | created_users_len: {len(created_users)}; assigned_subs: \033[36m{assigned_count}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': f'Пользователи созданы!',  # noqa: F541
        'users': created_users,
        'assigned_subs_count': assigned_count,
        'arq_job_ids': job_ids,
    }


@router.post('/bulk/assign-plan', response_model=BulkAssignPlanResponse)
async def bulk_assign_plan(body: BulkAssignPlanSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep):
    """Массовое назначение тарифа выбранным пользователям (F-16)."""
    try:
        assigned_count, event_ids = await db.users.bulk_assign_plan(
            body.user_ids,
            body.sub_plan_id,
            offer_id=body.offer_id,
            ttl_days=body.ttl_days,
            note=body.note,
        )
    except LookupError as exc:
        log_event(
            f'План или оффер не найден при bulk/assign-plan | error: \033[31m{exc}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': str(exc)}) from exc

    job_ids = None
    if event_ids:
        try:
            job_ids = await put_to_arq_bg_bulk(arq, event_ids, CoreProtoActions.word_add)
        except Exception as exc:
            log_event(
                f'Сбой постановки задачи ARQ после коммита (bulk/assign-plan): изменения зафиксированы, доставка через outbox | error: \033[31m{repr(exc)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
                request=request,
                level='ERROR',
            )

    log_event(
        f'Массово выданы подписки | sub_plan_id: \033[35m{body.sub_plan_id}\033[0m; assigned: \033[32m{assigned_count}\033[0m; events: \033[33m{len(event_ids)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': 'Подписки назначены',
        'assigned_subs_count': assigned_count,
        'events_count': len(event_ids),
        'arq_job_ids': job_ids,
    }


@router.put('/bulk/update', response_model=UsersUpdated)
async def bulk_update_users(body: UserBulkUpdateSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep):
    """
    Bulk операции над пользователями:
    - activate: активация подписок
    - deactivate: деактивация подписок
    - reset_traffic: сброс дневного трафика
    """
    return await _bulk_action(body, request, db, arq)


@router.put('/subs/bulk/action', response_model=UsersUpdated)
async def bulk_update_subscriptions(
    body: SubscriptionBulkAction, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep
):
    return await _bulk_action(body, request, db, arq)


async def _bulk_action(
    body: UserBulkUpdateSchema | SubscriptionBulkAction, request: Request, db: PgSqlDep, arq: ArqDep
):
    ids = body.user_sub_ids if isinstance(body, SubscriptionBulkAction) else body.user_ids
    log_event(
        f'Bulk update пользователей | action: \033[35m{body.action}\033[0m; targets: {len(ids)}; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    "1. Исполняем 'action' на уровне данных"
    affected_subs, affected_event_ids = await db.users.bulk_update_action(
        ids, body.action, by_subscription=isinstance(body, SubscriptionBulkAction)
    )

    "2. Пробрасываем фоновую задачу на исполнение 'action' на ядрах"
    job_ids = None
    if affected_event_ids:  # Вызываем ARQ только если есть что исполнять на ядрах
        try:
            job_ids = await put_to_arq_bg_bulk(arq, affected_event_ids, body.action)
        except Exception as exc:
            log_event(
                f'Сбой постановки задачи ARQ после коммита (bulk/action): изменения зафиксированы, доставка через outbox | action: \033[35m{body.action}\033[0m; error: \033[31m{repr(exc)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
                request=request,
                level='ERROR',
            )

    log_event(
        f'Обновлено подписок: {affected_subs}; событий для ядер: {len(affected_event_ids)}. Закинули исполнение операции в фон | job_ids: \033[31m{job_ids}\033[0m; action: \033[32m{body.action}\033[0m; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
    )
    return {
        'success': True,
        'message': f'Bulk Операция ({body.action}) выполнена',
        'affected_count': affected_subs,  # подписки, а не события: событие создаётся на каждую ноду подписки
        'events_count': len(affected_event_ids),
        'arq_job_ids': job_ids,
    }


@router.delete('/bulk/delete', response_model=UsersDeleted)
async def bulk_delete_users(body: UserBulkDeleteSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep):
    """
    Bulk удаление пользователей
    """
    log_event(
        f'Bulk delete пользователей | count: {len(body.user_ids)}; admin_id: \033[31m{request.state.admin_id}\033[0m',
        request=request,
    )

    "1. Удаление на уровне данных"
    deleted_users, delete_events_ids = await db.users.bulk_delete(body.user_ids)

    "2. Удаление на впн-ядрах"
    job_ids: str | list[str] = []
    if delete_events_ids:  # Вызываем ARQ только если есть что удалять из ядер
        try:
            job_ids = await put_to_arq_bg_bulk(arq, delete_events_ids, CoreProtoActions.word_delete)
        except Exception as exc:
            log_event(
                f'Сбой постановки задачи ARQ после коммита (bulk/delete): изменения зафиксированы, доставка через outbox | error: \033[31m{repr(exc)}\033[0m; admin_id: \033[36m{request.state.admin_id}\033[0m',
                request=request,
                level='ERROR',
            )

    log_event(
        f'Удалено пользователей: {deleted_users}; событий для ядер: {len(delete_events_ids)}; admin_id: \033[32m{request.state.admin_id}\033[0m',
        request=request,
        level='WARNING',
    )
    return {
        'success': True,
        'message': 'Пользователи удалены!',
        'deleted_count': deleted_users,  # пользователи, а не события: событие создаётся на каждую ноду подписки
        'events_count': len(delete_events_ids),
        'arq_job_ids': job_ids,
    }


@router.put('/meta/{user_id}', response_model=MessageResponse)
async def edit_user(user_id: int, body: UserUpdateSchema, request: Request, db: PgSqlDep, _: JWTCookieDep):
    status_code, upd = await db.users.update(
        user_id=user_id,
        tg_username=body.tg_username,
        tg_id=body.tg_id,
        registered_at=body.registered_at,
        online_status=body.online_status,
    )
    if status_code == 400:
        log_event('Нет полей для обновления пользователя', request=request, level='WARNING')
        raise HTTPException(400, detail={'success': False, 'message': upd})
    if status_code == 409:
        log_event(
            f'Ограничение уникальности | err: \033[31m{upd}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(
            status_code=409, detail={'success': False, 'message': 'Ограничение уникальности', 'err': upd}
        )

    if not upd:
        log_event(
            f'Не удалось обновить пользователя, не существует | upd_body: \033[34m{repr(body)}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': 'Пользователь не существует'})

    return {'success': True, 'message': 'Пользователь обновлён'}


@router.put('/subs/{user_id}', response_model=SubscriptionsUpdated)
async def edit_user_sub(
    user_id: int, body: UserSubsUpdateSchema, request: Request, db: PgSqlDep, arq: ArqDep, _: JWTCookieDep
):
    try:
        user_subs_del, users_subs_add, users_sub_ids_upd = await db.users.edit_user_subs(
            user_id=user_id,
            upd_subs=body.user_subs_to_update,
            del_sub_ids=body.user_subs_to_delete,
            add_subs=body.user_subs_to_add,
        )
    except LookupError as exc:
        log_event(
            f'\033[35m[User Subs Editor]\033[0m Попытка назначить архивный или несуществующий план | user_id: \033[34m{user_id}\033[0m; error: \033[31m{exc}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
            request=request,
            level='WARNING',
        )
        raise HTTPException(status_code=404, detail={'success': False, 'message': str(exc)}) from exc
    add_jobs, del_jobs = [], []

    "Фоновая на удаления из впн-ядер"
    if user_subs_del:
        try:
            del_jobs = await put_to_arq_bg_single(arq, user_subs_del, CoreProtoActions.word_delete)
            log_event(
                f'\033[35m[User Subs Editor]\033[0m Отправка удаления впн-пользователей в фон | user_id: \033[34m{user_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
                request=request,
            )
        except Exception as exc:
            log_event(
                f'\033[35m[User Subs Editor]\033[0m Сбой постановки задачи ARQ после коммита (delete): изменения зафиксированы, доставка через outbox | user_id: \033[34m{user_id}\033[0m; error: \033[31m{repr(exc)}\033[0m',
                request=request,
                level='ERROR',
            )

    "Фоновая на вставку в впн-ядра"
    if users_subs_add:
        try:
            add_jobs = await put_to_arq_bg_single(arq, users_subs_add, CoreProtoActions.word_add)
            log_event(
                f'\033[35m[User Subs Editor]\033[0m Отправка вставок подписок пользователя в фон на впн-ядра | user_id: \033[34m{user_id}\033[0m; admin_id: \033[31m{request.state.admin_id}\033[0m',
                request=request,
            )
        except Exception as exc:
            log_event(
                f'\033[35m[User Subs Editor]\033[0m Сбой постановки задачи ARQ после коммита (add): изменения зафиксированы, доставка через outbox | user_id: \033[34m{user_id}\033[0m; error: \033[31m{repr(exc)}\033[0m',
                request=request,
                level='ERROR',
            )

    return {
        'success': True,
        'updated_subs_ids': users_sub_ids_upd,
        'added_subs_ids': [
            {'user_sub_id': user['user_sub_id'], 'sub_plan_id': user['sub_plan_id']}
            for node in users_subs_add
            for user in node['users']
        ],
        'deleted_subs_ids': [
            {'user_sub_id': user['user_sub_id'], 'sub_plan_id': user['sub_plan_id']}
            for node in user_subs_del
            for user in node['users']
        ],
        'add_jobs': add_jobs,
        'del_jobs': del_jobs,
    }
